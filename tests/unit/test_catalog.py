from server.catalog import Catalog
import os
from tools.generate_manifest import build_manifest, write_json_atomic


def make_media(directory, data=b"abc" * 1000, chunk_size=1024):
    source = directory / "f.bin"
    source.write_bytes(data)
    manifest = build_manifest(source, "f", chunk_size=chunk_size)
    write_json_atomic(directory / "f.bin.manifest.json", manifest)
    return source


def test_loads_valid_manifest(tmp_path):
    make_media(tmp_path)
    catalog = Catalog.load(tmp_path)
    entry = catalog.get("f")

    assert entry is not None
    assert entry.total_size == 3000
    assert len(entry.chunk_hashes) == 3
    catalog.close()


def test_read_returns_partial_last_chunk(tmp_path):
    make_media(tmp_path)
    catalog = Catalog.load(tmp_path)

    assert len(catalog.get("f").read(2048, 1024)) == 3000 - 2048
    catalog.close()


def test_skips_file_whose_size_changed(tmp_path):
    source = make_media(tmp_path)
    source.write_bytes(b"different size")
    catalog = Catalog.load(tmp_path)

    assert catalog.get("f") is None
    catalog.close()


def test_skips_same_sized_file_modified_after_manifest(tmp_path):
    source = make_media(tmp_path)
    original = source.stat()
    source.write_bytes(b"x" * original.st_size)
    os.utime(source, ns=(original.st_atime_ns, original.st_mtime_ns + 1_000_000_000))
    catalog = Catalog.load(tmp_path)
    assert catalog.get("f") is None
    catalog.close()
