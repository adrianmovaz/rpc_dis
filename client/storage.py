"""Shared file safety for downloads and optional playback copies (Unix clients)."""
from __future__ import annotations

import asyncio
import fcntl
from contextlib import contextmanager
from pathlib import Path


async def run_io(function, *args):
    """Finish a worker before cancellation can close the file it is using."""
    task = asyncio.create_task(asyncio.to_thread(function, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


@contextmanager
def destination_lock(dest: Path):
    dest = dest.resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Keep this inode: unlinking a flock file can let a third writer bypass it.
    with dest.with_name(dest.name + ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise OSError(f"destination is already in use: {dest}") from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
