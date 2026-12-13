"""Remember how much of a download is verified, so it can resume after a failure."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional, Sequence

PROGRESS_SUFFIX = ".progress"


@dataclass(frozen=True)
class FileIdentity:
    """One exact version of a file. Saved progress is only valid for the same version."""
    file_id: str
    file_hash: str   # hex
    total_size: int
    chunk_size: int


class ProgressStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._tmp = path.with_name(path.name + ".tmp")

    @classmethod
    def for_destination(cls, dest: Path) -> "ProgressStore":
        return cls(dest.with_name(dest.name + PROGRESS_SUFFIX))

    def load(self, identity: FileIdentity) -> Optional[int]:
        """Saved verified offset, or None if missing, unreadable or for another version."""
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict) or data.get("identity") != asdict(identity):
            return None
        offset = data.get("verified_offset")
        if not isinstance(offset, int) or not 0 <= offset <= identity.total_size:
            return None
        if offset % identity.chunk_size != 0 and offset != identity.total_size:
            return None
        return offset

    def save(self, identity: FileIdentity, verified_offset: int) -> None:
        """Atomic and durable: write a temp file, fsync it, then rename it over the old one."""
        with self._tmp.open("w") as f:
            json.dump({"identity": asdict(identity), "verified_offset": verified_offset}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(self._tmp, self.path)

    def delete(self) -> None:
        self.path.unlink(missing_ok=True)
        self._tmp.unlink(missing_ok=True)


def find_verified_prefix(path: Path, chunk_size: int, total_size: int,
                         chunk_hashes: Sequence[bytes]) -> int:
    """Hash the file from the start; return where the first wrong (or missing) chunk begins."""
    offset = 0
    with path.open("rb") as f:
        for expected in chunk_hashes:
            data = f.read(chunk_size)
            if not data or hashlib.sha256(data).digest() != expected:
                break
            offset += len(data)
    return min(offset, total_size)