"""Download a file chunk by chunk, verifying every chunk against the manifest."""
from __future__ import annotations

import asyncio
import hashlib
import math
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable, Optional

from distribution.v1 import distribution_pb2 as pb
from distribution.v1 import distribution_pb2_grpc as pb_grpc

MANIFEST_TIMEOUT_S = 10
HASH_READ_SIZE = 8 * 1024 * 1024  # block size used to hash the final file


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
    queue_position: int = 0  # > 0 while waiting in line (phase 3)


@dataclass
class DownloadResult:
    file_id: str
    path: Path
    total_bytes: int
    elapsed_s: float


ProgressCallback = Callable[[Progress], None]


async def download_file(
    stub: pb_grpc.DistributionStub,
    file_id: str,
    dest: Path,
    student_id: str = "",
    on_progress: Optional[ProgressCallback] = None,
) -> DownloadResult:
    manifest = await stub.GetManifest(pb.ManifestRequest(file_id=file_id),
                                      timeout=MANIFEST_TIMEOUT_S)
    _check_manifest(manifest)

    dest.parent.mkdir(parents=True, exist_ok=True)
    _check_free_space(dest, manifest.total_size)

    started = time.monotonic()
    expected_offset = 0
    request = pb.DownloadRequest(file_id=file_id, student_id=student_id, from_offset=0)

    with dest.open("wb") as f:
        f.truncate(manifest.total_size)  # final size from the start (used for resuming in phase 2)

        async for event in stub.Download(request):
            kind = event.WhichOneof("event")

            if kind == "queued":
                if on_progress:
                    on_progress(Progress(expected_offset, manifest.total_size,
                                         time.monotonic() - started,
                                         queue_position=event.queued.position))
                continue
            if kind != "chunk":
                raise ProtocolError(f"unexpected event type: {kind!r}")

            chunk = event.chunk
            if chunk.offset != expected_offset:
                raise ProtocolError(f"expected offset {expected_offset}, got {chunk.offset}")

            expected_len = min(manifest.chunk_size, manifest.total_size - chunk.offset)
            if len(chunk.data) != expected_len:
                raise ProtocolError(f"chunk at {chunk.offset} has {len(chunk.data)} bytes, "
                                    f"expected {expected_len}")

            index = chunk.offset // manifest.chunk_size
            digest = await asyncio.to_thread(_sha256, chunk.data)
            if digest != manifest.hashes[index]:
                raise CorruptChunkError(index)

            await asyncio.to_thread(_write_at, f, chunk.offset, chunk.data)
            expected_offset += len(chunk.data)

            if on_progress:
                on_progress(Progress(expected_offset, manifest.total_size,
                                     time.monotonic() - started))

    if expected_offset != manifest.total_size:
        raise DownloadError(f"stream ended early: got {expected_offset} "
                            f"of {manifest.total_size} bytes")

    file_digest = await asyncio.to_thread(_hash_file, dest)
    if file_digest != manifest.file_hash:
        raise DownloadError("final file hash does not match the manifest")

    return DownloadResult(file_id, dest, manifest.total_size, time.monotonic() - started)


def _check_manifest(manifest: pb.Manifest) -> None:
    if manifest.chunk_size <= 0:
        raise ProtocolError("manifest has an invalid chunk_size")
    expected = math.ceil(manifest.total_size / manifest.chunk_size)
    if len(manifest.hashes) != expected:
        raise ProtocolError(f"manifest has {len(manifest.hashes)} hashes, expected {expected}")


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


def _hash_file(path: Path) -> bytes:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(HASH_READ_SIZE):
            h.update(block)
    return h.digest()