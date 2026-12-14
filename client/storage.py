from __future__ import annotations

import asyncio
import fcntl
from contextlib import contextmanager
from pathlib import Path


async def run_io(function, *args):
    """Espera al trabajo de disco antes de permitir que una cancelación cierre el archivo."""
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
    # No borres el archivo de bloqueo: otro proceso podría saltarse la protección.
    with dest.with_name(dest.name + ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise OSError(f"destination is already in use: {dest}") from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
