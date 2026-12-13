"""Catalog: the files the server can distribute, loaded from their manifests."""
from __future__ import annotations

import json
import logging
import math
import mmap
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Optional

log = logging.getLogger(__name__)

MANIFEST_SUFFIX = ".manifest.json"
SUPPORTED_MANIFEST_VERSION = 1


class CatalogError(Exception):
    """A manifest or its media file is invalid."""


@dataclass
class CatalogEntry:
    file_id: str
    path: Path
    total_size: int
    chunk_size: int
    bitrate_bps: int
    description: str
    file_hash: bytes
    chunk_hashes: list[bytes]
    _file: Optional[BinaryIO] = field(default=None, repr=False)
    _mm: Optional[mmap.mmap] = field(default=None, repr=False)

    def read(self, offset: int, size: int) -> bytes:
        """Return up to `size` bytes starting at `offset` (fewer at the end of the file)."""
        if self._mm is None:  # empty file: there is nothing to read
            return b""
        return self._mm[offset:offset + size]

    def close(self) -> None:
        if self._mm is not None:
            self._mm.close()
        if self._file is not None:
            self._file.close()


def load_entry(manifest_path: Path) -> CatalogEntry:
    """Load one manifest, validate it against its media file and map the file in memory."""
    data = json.loads(manifest_path.read_text())

    if data.get("manifest_version") != SUPPORTED_MANIFEST_VERSION:
        raise CatalogError(f"unsupported manifest_version {data.get('manifest_version')!r}")

    media_path = manifest_path.with_name(data["file_name"])
    if not media_path.is_file():
        raise CatalogError(f"media file {media_path.name} not found")

    stat = media_path.stat()
    if stat.st_size != data["total_size"]:
        raise CatalogError(
            f"{media_path.name} is {stat.st_size} bytes but the manifest says "
            f"{data['total_size']}; regenerate the manifest")
    if stat.st_mtime_ns != data["mtime_ns"]:
        raise CatalogError(f"{media_path.name} changed; regenerate its manifest")

    chunk_size = data["chunk_size"]
    if chunk_size <= 0:
        raise CatalogError("chunk_size must be positive")
    chunk_hashes = [bytes.fromhex(h) for h in data["chunk_hashes"]]
    file_hash = bytes.fromhex(data["file_hash"])
    if len(file_hash) != 32 or any(len(h) != 32 for h in chunk_hashes):
        raise CatalogError("invalid SHA-256 hash")
    expected_chunks = math.ceil(data["total_size"] / chunk_size)
    if len(chunk_hashes) != expected_chunks:
        raise CatalogError(f"expected {expected_chunks} chunk hashes, found {len(chunk_hashes)}")

    f = media_path.open("rb")
    try:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) if stat.st_size > 0 else None
    except Exception:
        f.close()
        raise

    return CatalogEntry(
        file_id=data["file_id"],
        path=media_path,
        total_size=data["total_size"],
        chunk_size=chunk_size,
        bitrate_bps=data.get("bitrate_bps", 0),
        description=data.get("description", ""),
        file_hash=file_hash,
        chunk_hashes=chunk_hashes,
        _file=f,
        _mm=mm,
    )


class Catalog:
    def __init__(self, entries: dict[str, CatalogEntry]) -> None:
        self._entries = entries

    @classmethod
    def load(cls, media_dir: Path) -> "Catalog":
        """Load every *.manifest.json in media_dir. Invalid ones are logged and skipped."""
        entries: dict[str, CatalogEntry] = {}
        for manifest_path in sorted(media_dir.glob(f"*{MANIFEST_SUFFIX}")):
            try:
                entry = load_entry(manifest_path)
            except (CatalogError, KeyError, ValueError, OSError) as e:
                log.error("skipping %s: %s", manifest_path.name, e)
                continue
            if entry.file_id in entries:
                log.error("skipping %s: duplicate file_id %r", manifest_path.name, entry.file_id)
                entry.close()
                continue
            entries[entry.file_id] = entry
            log.info("loaded %s: %s (%.2f GB, %d chunks)", entry.file_id, entry.path.name,
                     entry.total_size / 1e9, len(entry.chunk_hashes))
        return cls(entries)

    def get(self, file_id: str) -> Optional[CatalogEntry]:
        return self._entries.get(file_id)

    def entries(self) -> list[CatalogEntry]:
        return list(self._entries.values())

    def close(self) -> None:
        for entry in self._entries.values():
            entry.close()
