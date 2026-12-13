#!/usr/bin/env python3
"""Generate the manifest (per-chunk SHA-256 hashes) for a media file.

Usage:
    python tools/generate_manifest.py media/movie_720p.mp4 --file-id movie-720p --bitrate 1300000
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

DEFAULT_CHUNK_SIZE = 1024 * 1024  # 1 MiB
MANIFEST_VERSION = 1

ProgressCallback = Callable[[int, int], None]  # (chunks_done, chunks_total)


def build_manifest(
    path: Path,
    file_id: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    bitrate_bps: int = 0,
    description: str = "",
    on_progress: Optional[ProgressCallback] = None,
) -> dict:
    """Read the file once and compute the hash of every chunk and of the whole file."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    stat = path.stat()
    total_chunks = math.ceil(stat.st_size / chunk_size)
    file_hash = hashlib.sha256()
    chunk_hashes: list[str] = []

    with path.open("rb") as f:
        while chunk := f.read(chunk_size):
            chunk_hashes.append(hashlib.sha256(chunk).hexdigest())
            file_hash.update(chunk)
            if on_progress and len(chunk_hashes) % 64 == 0:
                on_progress(len(chunk_hashes), total_chunks)

    return {
        "manifest_version": MANIFEST_VERSION,
        "file_id": file_id,
        "file_name": path.name,
        "description": description,
        "total_size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,   # lets the server detect a stale manifest
        "chunk_size": chunk_size,
        "bitrate_bps": bitrate_bps,
        "file_hash": file_hash.hexdigest(),
        "chunk_hashes": chunk_hashes,
    }


def probe_bitrate(path: Path) -> Optional[int]:
    """Average bitrate in bits/s using ffprobe, or None if it cannot be determined."""
    if shutil.which("ffprobe") is None:
        return None
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=bit_rate,duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        return None
    fmt = json.loads(result.stdout or "{}").get("format", {})
    if fmt.get("bit_rate") not in (None, "N/A"):
        return int(fmt["bit_rate"])
    duration = float(fmt.get("duration") or 0)
    return int(path.stat().st_size * 8 / duration) if duration > 0 else None


def write_json_atomic(path: Path, data: dict) -> None:
    """Write to a temp file and rename it, so a crash never leaves a half-written manifest."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, path)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a chunk manifest for a file.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--file-id", required=True, help='e.g. "movie-720p"')
    parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE)
    parser.add_argument("--bitrate", type=int, default=None,
                        help="bits/s used for pacing (default: detected with ffprobe)")
    parser.add_argument("--description", default="")
    parser.add_argument("-o", "--output", type=Path,
                        help="output path (default: <file>.manifest.json)")
    args = parser.parse_args(argv)

    if not args.file.is_file():
        print(f"error: {args.file} is not a file", file=sys.stderr)
        return 1

    bitrate = args.bitrate
    if bitrate is None:
        bitrate = probe_bitrate(args.file)
        if bitrate is None:
            print("warning: bitrate not detected; using 0 (streaming disabled for this file)",
                  file=sys.stderr)
            bitrate = 0

    def show_progress(done: int, total: int) -> None:
        print(f"\r  hashing: {done}/{total} chunks", end="", file=sys.stderr, flush=True)

    manifest = build_manifest(args.file, args.file_id, args.chunk_size,
                              bitrate, args.description, show_progress)
    print(file=sys.stderr)

    output = args.output or args.file.with_name(args.file.name + ".manifest.json")
    write_json_atomic(output, manifest)

    print(f"manifest: {output}")
    print(f"  file_id:   {manifest['file_id']}")
    print(f"  size:      {manifest['total_size']:,} bytes")
    print(f"  chunks:    {len(manifest['chunk_hashes'])} x {manifest['chunk_size']:,} bytes")
    print(f"  bitrate:   {manifest['bitrate_bps']:,} bps")
    print(f"  file hash: {manifest['file_hash']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())