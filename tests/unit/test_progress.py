import hashlib
import os
from dataclasses import replace

from client.progress import FileIdentity, ProgressStore, find_verified_prefix

IDENTITY = FileIdentity("f", "ab" * 32, total_size=2500, chunk_size=1024)


def test_save_and_load(tmp_path):
    store = ProgressStore(tmp_path / "out.bin.progress")
    store.save(IDENTITY, 2048)
    assert store.load(IDENTITY) == 2048


def test_rejects_progress_of_another_version(tmp_path):
    store = ProgressStore(tmp_path / "out.bin.progress")
    store.save(IDENTITY, 2048)
    assert store.load(replace(IDENTITY, file_hash="cd" * 32)) is None


def test_rejects_garbage(tmp_path):
    path = tmp_path / "out.bin.progress"
    path.write_text("this is not json")
    assert ProgressStore(path).load(IDENTITY) is None


def test_rejects_misaligned_offset(tmp_path):
    store = ProgressStore(tmp_path / "out.bin.progress")
    store.save(IDENTITY, 1000)
    assert store.load(IDENTITY) is None


def test_end_of_file_is_valid_even_with_partial_last_chunk(tmp_path):
    store = ProgressStore(tmp_path / "out.bin.progress")
    store.save(IDENTITY, 2500)
    assert store.load(IDENTITY) == 2500


def test_find_verified_prefix(tmp_path):
    data = os.urandom(2500)
    hashes = [hashlib.sha256(data[i:i + 1024]).digest() for i in range(0, 2500, 1024)]
    path = tmp_path / "out.bin"

    path.write_bytes(data[:2048] + bytes(452))   # last chunk never arrived (zeros)
    assert find_verified_prefix(path, 1024, 2500, hashes) == 2048

    path.write_bytes(data)                       # complete
    assert find_verified_prefix(path, 1024, 2500, hashes) == 2500

    path.write_bytes(bytes(2500))                # nothing downloaded yet
    assert find_verified_prefix(path, 1024, 2500, hashes) == 0