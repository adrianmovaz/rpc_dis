"""Verified, bounded playback through mpv stdin, with an optional resumable copy."""
from __future__ import annotations

import asyncio
import hashlib
import time
from contextlib import nullcontext, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from distribution.v1 import distribution_pb2 as pb

from client.download import (DownloadError, ProtocolError, CorruptChunkError,
                             MANIFEST_TIMEOUT_S, SYNC_EVERY_CHUNKS,
                             _check_manifest, _check_free_space, _hash_file, _sync)
from client.progress import FileIdentity, ProgressStore
from client.storage import destination_lock, run_io


@dataclass
class PlaybackResult:
    received_bytes: int
    total_bytes: int
    completed: bool
    elapsed_s: float


async def verified_blocks(stub, manifest, student_id: str = ""):
    """Validate offsets, lengths and hashes before emitting a verification block."""
    call = stub.Play(pb.PlayRequest(file_id=manifest.file_id, student_id=student_id))
    offset = 0
    buffer = bytearray()
    try:
        async for chunk in call:
            expected = min(manifest.chunk_size - len(buffer), manifest.total_size - offset)
            if (chunk.offset != offset or not 0 < len(chunk.data) <= min(256 * 1024, expected)):
                raise ProtocolError(f"invalid playback chunk at offset {chunk.offset}")
            buffer.extend(chunk.data)
            offset += len(chunk.data)
            if len(buffer) == manifest.chunk_size or offset == manifest.total_size:
                data = bytes(buffer)
                index = (offset - len(data)) // manifest.chunk_size
                if await run_io(lambda block: hashlib.sha256(block).digest(), data) != manifest.hashes[index]:
                    raise CorruptChunkError(index)
                yield data
                buffer.clear()
        if offset != manifest.total_size or buffer:
            raise DownloadError(f"playback stream ended early: {offset}/{manifest.total_size}")
    finally:
        call.cancel()


async def play_file(stub, file_id: str, save: Path | None = None,
                    student_id: str = "", player: Sequence[str] = ("mpv",),
                    on_progress=None) -> PlaybackResult:
    manifest = await stub.GetManifest(pb.ManifestRequest(file_id=file_id),
                                      timeout=MANIFEST_TIMEOUT_S)
    _check_manifest(manifest)
    if not manifest.bitrate_bps or not manifest.total_size:
        raise DownloadError("file is not enabled for playback")
    with destination_lock(save) if save is not None else nullcontext():
        if save is not None:
            if save.exists():
                raise DownloadError(f"destination exists: {save}; use download to complete it")
            _check_free_space(save, manifest.total_size)
        process = await asyncio.create_subprocess_exec(
            *player, "--no-config", "--cache=yes", "--keep-open=no", "--", "-",
            stdin=asyncio.subprocess.PIPE)
        started = time.monotonic()
        waiter = asyncio.create_task(process.wait())
        receiver = None
        received = 0
        store = ProgressStore.for_destination(save) if save is not None else None
        identity = FileIdentity(manifest.file_id, manifest.file_hash.hex(),
                                manifest.total_size, manifest.chunk_size)
        f = None

        async def receive():
            nonlocal received
            blocks = verified_blocks(stub, manifest, student_id)
            try:
                async for data in blocks:
                    if f is not None:
                        await run_io(f.write, data)
                    received += len(data)
                    if f is not None and (received // manifest.chunk_size) % SYNC_EVERY_CHUNKS == 0:
                        await run_io(_sync, f)
                        await run_io(store.save, identity, received)
                    process.stdin.write(data)
                    await process.stdin.drain()
                    if on_progress:
                        on_progress(received, manifest.total_size)
            finally:
                await blocks.aclose()

        try:
            if save is not None:
                f = save.open("xb")
                f.truncate(manifest.total_size)
                await run_io(store.save, identity, 0)
            receiver = asyncio.create_task(receive())
            done, _ = await asyncio.wait((receiver, waiter), return_when=asyncio.FIRST_COMPLETED)
            if receiver in done:
                await receiver
                process.stdin.close()
                with suppress(BrokenPipeError, ConnectionResetError):
                    await process.stdin.wait_closed()
                if f is not None:
                    await run_io(_sync, f)
                    if await run_io(_hash_file, save) != manifest.file_hash:
                        raise DownloadError("saved playback file failed final verification")
                    store.delete()
                await waiter  # let the player finish consuming its buffer
            if process.returncode not in (0, None):
                raise DownloadError(f"player exited with status {process.returncode}")
            return PlaybackResult(received, manifest.total_size,
                                   receiver.done() and not receiver.cancelled()
                                   and received == manifest.total_size,
                                   time.monotonic() - started)
        except (BrokenPipeError, ConnectionResetError) as error:
            raise DownloadError("player closed its input") from error
        finally:
            if receiver is not None:
                receiver.cancel()
                await asyncio.gather(receiver, return_exceptions=True)
            try:
                if f is not None:
                    try:
                        await run_io(_sync, f)
                        # Successful verification already removed the sidecar.
                        if store.path.exists():
                            await run_io(store.save, identity, received)
                    finally:
                        f.close()
            finally:
                process.stdin.close()
                if process.returncode is None:
                    with suppress(ProcessLookupError):
                        process.terminate()
                    try:
                        await asyncio.wait_for(asyncio.shield(waiter), 3)
                    except asyncio.TimeoutError:
                        with suppress(ProcessLookupError):
                            process.kill()
                await waiter
