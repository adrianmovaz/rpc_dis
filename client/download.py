"""Download a file chunk by chunk, verifying every chunk and resuming after failures."""
from __future__ import annotations

import asyncio
import hashlib
import math
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable, Optional

import grpc
from distribution.v1 import distribution_pb2 as pb
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from client.connection import Backoff, RetriesExhausted, RetryPolicy, is_retryable
from client.progress import FileIdentity, ProgressStore, find_verified_prefix
from client.storage import destination_lock, run_io

MANIFEST_TIMEOUT_S = 10
HASH_READ_SIZE = 8 * 1024 * 1024
SYNC_EVERY_CHUNKS = 16       # every 16 MiB: data to disk, then save progress
MAX_CORRUPT_RETRIES = 3      # same chunk corrupted 3 times in a row -> give up


class DownloadError(Exception):
    """The download could not be completed correctly."""


class CorruptChunkError(DownloadError):
    def __init__(self, index: int) -> None:
        super().__init__(f"chunk {index} failed hash verification")
        self.index = index


class ProtocolError(DownloadError):
    """The server sent something that does not match the contract."""


@dataclass
class Progress:
    done_bytes: int
    total_bytes: int
    elapsed_s: float
    start_offset: int = 0      # where this run started (resume point)
    queue_position: int = 0    # > 0 while waiting in line (phase 3)


@dataclass
class RetryInfo:
    attempt: int
    delay_s: float
    reason: str


@dataclass
class DownloadResult:
    file_id: str
    path: Path
    total_bytes: int
    downloaded_bytes: int      # bytes received in this run (less than total if resumed)
    elapsed_s: float
    attempts: int


ProgressCallback = Callable[[Progress], None]
RetryCallback = Callable[[RetryInfo], None]


@dataclass
class _State:
    """What survives from one attempt to the next."""
    started: float
    offset: int = 0                       # verified bytes on disk
    session_start: Optional[int] = None   # offset where this run began
    attempts: int = 0


async def download_file(
    stub: pb_grpc.DistributionStub,
    file_id: str,
    dest: Path,
    student_id: str = "",
    on_progress: Optional[ProgressCallback] = None,
    on_retry: Optional[RetryCallback] = None,
    policy: RetryPolicy = RetryPolicy(),
) -> DownloadResult:
    with destination_lock(dest):
        return await _download(stub, file_id, dest, student_id, on_progress, on_retry, policy)


async def _download(stub, file_id, dest, student_id, on_progress, on_retry, policy):
    backoff = Backoff(policy)
    state = _State(started=time.monotonic())
    corrupt_index: Optional[int] = None
    corrupt_count = 0

    while True:
        state.attempts += 1
        offset_before = state.offset
        try:
            return await _attempt(stub, file_id, dest, student_id, state, on_progress)

        except CorruptChunkError as e:
            corrupt_count = corrupt_count + 1 if e.index == corrupt_index else 1
            corrupt_index = e.index
            if corrupt_count >= MAX_CORRUPT_RETRIES:
                raise
            delay, reason = 0.0, str(e)

        except grpc.aio.AioRpcError as e:
            if not is_retryable(e):
                raise
            if state.offset > offset_before:
                backoff.reset()  # it was making progress: start the waits over
            try:
                delay = backoff.next_delay()
            except RetriesExhausted:
                raise DownloadError(f"gave up after {state.attempts} attempt(s): "
                                    f"{e.code().name}: {e.details()}") from e
            reason = f"{e.code().name}: {e.details()}"

        if on_retry:
            on_retry(RetryInfo(state.attempts, delay, reason))
        await asyncio.sleep(delay)


async def _attempt(stub, file_id, dest, student_id, state, on_progress) -> DownloadResult:
    manifest = await stub.GetManifest(pb.ManifestRequest(file_id=file_id),
                                      timeout=MANIFEST_TIMEOUT_S)
    _check_manifest(manifest)
    identity = FileIdentity(file_id=manifest.file_id, file_hash=manifest.file_hash.hex(),
                            total_size=manifest.total_size, chunk_size=manifest.chunk_size)
    store = ProgressStore.for_destination(dest)

    offset = await run_io(_resume_offset, dest, manifest, identity, store)
    state.offset = offset
    if state.session_start is None:
        state.session_start = offset

    dest.parent.mkdir(parents=True, exist_ok=True)
    _check_free_space(dest, manifest.total_size - offset)

    fresh = not (dest.exists() and dest.stat().st_size == manifest.total_size)
    with dest.open("wb" if fresh else "r+b") as f:
        if fresh:
            f.truncate(manifest.total_size)
        try:
            if offset < manifest.total_size:
                await _receive_chunks(stub, manifest, student_id, f, state, store,
                                      identity, on_progress)
        finally:
            # Golden rule: data to disk first, then the progress that describes it.
            await run_io(_sync, f)
            await run_io(store.save, identity, state.offset)

    if state.offset != manifest.total_size:
        raise DownloadError(f"stream ended early: {state.offset} of "
                            f"{manifest.total_size} bytes")

    file_digest = await run_io(_hash_file, dest)
    if file_digest != manifest.file_hash:
        raise DownloadError("final file hash does not match the manifest")
    store.delete()

    return DownloadResult(file_id, dest, manifest.total_size,
                          manifest.total_size - state.session_start,
                          time.monotonic() - state.started, state.attempts)


async def _receive_chunks(stub, manifest, student_id, f, state, store, identity, on_progress):
    request = pb.DownloadRequest(file_id=manifest.file_id, student_id=student_id,
                                 from_offset=state.offset)
    unsynced = 0

    call = stub.Download(request)
    try:
        async for event in call:
            kind = event.WhichOneof("event")

            if kind == "queued":
                _report(on_progress, state, manifest, queue_position=event.queued.position)
                continue
            if kind != "chunk":
                raise ProtocolError(f"unexpected event type: {kind!r}")

            chunk = event.chunk
            if state.offset >= manifest.total_size:
                raise ProtocolError("received a chunk after the end of the file")
            if chunk.offset != state.offset:
                raise ProtocolError(f"expected offset {state.offset}, got {chunk.offset}")
            expected_len = min(manifest.chunk_size, manifest.total_size - chunk.offset)
            if len(chunk.data) != expected_len:
                raise ProtocolError(f"chunk at {chunk.offset} has {len(chunk.data)} bytes, "
                                    f"expected {expected_len}")

            index = chunk.offset // manifest.chunk_size
            if await run_io(_sha256, chunk.data) != manifest.hashes[index]:
                raise CorruptChunkError(index)

            await run_io(_write_at, f, chunk.offset, chunk.data)
            state.offset += len(chunk.data)

            unsynced += 1
            if unsynced >= SYNC_EVERY_CHUNKS:
                await run_io(_sync, f)
                await run_io(store.save, identity, state.offset)
                unsynced = 0

            _report(on_progress, state, manifest)

    finally:
        call.cancel()


def _resume_offset(dest: Path, manifest, identity: FileIdentity, store: ProgressStore) -> int:
    """Where to continue: saved progress if valid, otherwise scan the existing file."""
    if not dest.exists() or dest.stat().st_size != manifest.total_size:
        store.delete()
        return 0
    # A sidecar describes a previous write; the destination may have been edited
    # since then. Reverify the prefix before trusting it, even with valid progress.
    saved = store.load(identity)
    hashes = list(manifest.hashes)
    if saved is not None:
        hashes = hashes[:math.ceil(saved / manifest.chunk_size)]
    return find_verified_prefix(dest, manifest.chunk_size, manifest.total_size,
                                hashes)


def _report(on_progress, state, manifest, queue_position: int = 0) -> None:
    if on_progress:
        on_progress(Progress(state.offset, manifest.total_size,
                             time.monotonic() - state.started,
                             start_offset=state.session_start or 0,
                             queue_position=queue_position))


def _check_manifest(manifest: pb.Manifest) -> None:
    if manifest.chunk_size <= 0:
        raise ProtocolError("manifest has an invalid chunk_size")
    expected = math.ceil(manifest.total_size / manifest.chunk_size)
    if len(manifest.hashes) != expected:
        raise ProtocolError(f"manifest has {len(manifest.hashes)} hashes, expected {expected}")
    if len(manifest.file_hash) != 32 or any(len(h) != 32 for h in manifest.hashes):
        raise ProtocolError("manifest contains an invalid SHA-256 hash")


def _check_free_space(dest: Path, needed: int) -> None:
    free = shutil.disk_usage(dest.parent).free
    if free < needed:
        raise DownloadError(f"not enough disk space: need {needed / 1e9:.2f} GB, "
                            f"have {free / 1e9:.2f} GB")


def _sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def _write_at(f: BinaryIO, offset: int, data: bytes) -> None:
    f.seek(offset)
    f.write(data)


def _sync(f: BinaryIO) -> None:
    f.flush()
    os.fsync(f.fileno())


def _hash_file(path: Path) -> bytes:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(HASH_READ_SIZE):
            h.update(block)
    return h.digest()
