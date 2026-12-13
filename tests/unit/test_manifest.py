import hashlib
from pathlib import Path

import pytest

from tools.generate_manifest import build_manifest


def write(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


def test_size_is_exact_multiple_of_chunk(tmp_path):
    data = bytes(range(256)) * 16  # 4096 bytes
    m = build_manifest(write(tmp_path / "f.bin", data), "f", chunk_size=1024)

    assert m["total_size"] == 4096
    assert len(m["chunk_hashes"]) == 4
    assert m["chunk_hashes"][1] == hashlib.sha256(data[1024:2048]).hexdigest()
    assert m["file_hash"] == hashlib.sha256(data).hexdigest()


def test_last_chunk_is_partial(tmp_path):
    data = b"x" * 2500
    m = build_manifest(write(tmp_path / "f.bin", data), "f", chunk_size=1024)

    assert len(m["chunk_hashes"]) == 3
    assert m["chunk_hashes"][-1] == hashlib.sha256(b"x" * 452).hexdigest()


def test_empty_file(tmp_path):
    m = build_manifest(write(tmp_path / "f.bin", b""), "f", chunk_size=1024)

    assert m["chunk_hashes"] == []
    assert m["file_hash"] == hashlib.sha256(b"").hexdigest()


def test_invalid_chunk_size(tmp_path):
    with pytest.raises(ValueError):
        build_manifest(write(tmp_path / "f.bin", b"abc"), "f", chunk_size=0)