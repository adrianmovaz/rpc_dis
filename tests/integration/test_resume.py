import os
import asyncio
from contextlib import asynccontextmanager

import grpc
import pytest
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from client.connection import RetryPolicy
from client.download import DownloadError, download_file
from client.progress import ProgressStore
from server.catalog import Catalog
from server.servicer import DistributionServicer
from tools.generate_manifest import build_manifest, write_json_atomic

pytestmark = pytest.mark.asyncio

CHUNK = 64 * 1024
SIZE = 5 * CHUNK + 1234
FAST = RetryPolicy(initial_delay_s=0.01, max_delay_s=0.05)


class ScriptedServicer(DistributionServicer):
    """Test double that drops connections, corrupts chunks or fails on demand."""

    def __init__(self, catalog, drop_after_chunks=0, drops=0,
                 corrupt_chunk=0, corruptions=0, manifest_failures=0):
        super().__init__(catalog)
        self.download_offsets = []   # from_offset of every Download call
        self.drop_after_chunks, self.drops = drop_after_chunks, drops
        self.corrupt_chunk, self.corruptions = corrupt_chunk, corruptions
        self.manifest_failures = manifest_failures

    async def GetManifest(self, request, context):
        if self.manifest_failures > 0:
            self.manifest_failures -= 1
            await context.abort(grpc.StatusCode.UNAVAILABLE, "simulated outage")
        return await super().GetManifest(request, context)

    async def Download(self, request, context):
        self.download_offsets.append(request.from_offset)
        sent = 0
        async for event in super().Download(request, context):
            if self.corruptions > 0 and event.chunk.offset == self.corrupt_chunk * CHUNK:
                self.corruptions -= 1
                data = event.chunk.data
                event.chunk.data = bytes([data[0] ^ 0xFF]) + data[1:]
            yield event
            sent += 1
            if self.drops > 0 and sent == self.drop_after_chunks:
                self.drops -= 1
                await context.abort(grpc.StatusCode.UNAVAILABLE, "simulated connection drop")


@pytest.fixture
def media_dir(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    source = media / "sample.bin"
    source.write_bytes(os.urandom(SIZE))
    write_json_atomic(media / "sample.bin.manifest.json",
                      build_manifest(source, "sample", chunk_size=CHUNK))
    return media


@asynccontextmanager
async def serving(media_dir, **script):
    catalog = Catalog.load(media_dir)
    servicer = ScriptedServicer(catalog, **script)
    server = grpc.aio.server()
    pb_grpc.add_DistributionServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            yield pb_grpc.DistributionStub(channel), servicer
    finally:
        await server.stop(None)
        catalog.close()


def source_bytes(media_dir):
    return (media_dir / "sample.bin").read_bytes()


async def test_resumes_after_connection_drop(media_dir, tmp_path):
    dest = tmp_path / "out.bin"
    async with serving(media_dir, drop_after_chunks=2, drops=1) as (stub, servicer):
        result = await download_file(stub, "sample", dest, policy=FAST)

    assert servicer.download_offsets == [0, 2 * CHUNK]   # second call did not start over
    assert result.attempts == 2
    assert dest.read_bytes() == source_bytes(media_dir)


async def test_transient_corruption_is_retried(media_dir, tmp_path):
    dest = tmp_path / "out.bin"
    async with serving(media_dir, corrupt_chunk=2, corruptions=1) as (stub, servicer):
        await download_file(stub, "sample", dest, policy=FAST)

    assert servicer.download_offsets == [0, 2 * CHUNK]
    assert dest.read_bytes() == source_bytes(media_dir)


async def test_retries_while_server_is_unavailable(media_dir, tmp_path):
    retries = []
    async with serving(media_dir, manifest_failures=2) as (stub, _):
        await download_file(stub, "sample", tmp_path / "out.bin",
                            on_retry=retries.append, policy=FAST)

    assert len(retries) == 2


async def test_progress_survives_between_runs(media_dir, tmp_path):
    dest = tmp_path / "out.bin"
    async with serving(media_dir, drop_after_chunks=2, drops=1) as (stub, _):
        with pytest.raises(DownloadError):
            await download_file(stub, "sample", dest, policy=RetryPolicy(max_attempts=0))
    assert (tmp_path / "out.bin.progress").exists()

    async with serving(media_dir) as (stub, servicer):
        await download_file(stub, "sample", dest, policy=FAST)

    assert servicer.download_offsets == [2 * CHUNK]
    assert dest.read_bytes() == source_bytes(media_dir)
    assert not (tmp_path / "out.bin.progress").exists()


async def test_missing_progress_file_is_rebuilt_by_scanning(media_dir, tmp_path):
    dest = tmp_path / "out.bin"
    async with serving(media_dir, drop_after_chunks=2, drops=1) as (stub, _):
        with pytest.raises(DownloadError):
            await download_file(stub, "sample", dest, policy=RetryPolicy(max_attempts=0))
    (tmp_path / "out.bin.progress").unlink()

    async with serving(media_dir) as (stub, servicer):
        await download_file(stub, "sample", dest, policy=FAST)

    assert servicer.download_offsets == [2 * CHUNK]
    assert dest.read_bytes() == source_bytes(media_dir)


async def test_complete_file_is_not_downloaded_again(media_dir, tmp_path):
    dest = tmp_path / "out.bin"
    async with serving(media_dir) as (stub, _):
        await download_file(stub, "sample", dest, policy=FAST)

    async with serving(media_dir) as (stub, servicer):
        result = await download_file(stub, "sample", dest, policy=FAST)

    assert servicer.download_offsets == []
    assert result.downloaded_bytes == 0


async def test_not_found_is_not_retried(media_dir, tmp_path):
    async with serving(media_dir) as (stub, _):
        with pytest.raises(grpc.aio.AioRpcError) as err:
            await download_file(stub, "nope", tmp_path / "out.bin", policy=FAST)

    assert err.value.code() == grpc.StatusCode.NOT_FOUND


async def test_modified_file_with_valid_progress_is_repaired(media_dir, tmp_path):
    dest = tmp_path / "out.bin"
    async with serving(media_dir, drop_after_chunks=3, drops=1) as (stub, _):
        with pytest.raises(DownloadError):
            await download_file(stub, "sample", dest, policy=RetryPolicy(max_attempts=0))
    with dest.open("r+b") as f:
        f.seek(CHUNK + 17)
        f.write(b"changed")
    async with serving(media_dir) as (stub, servicer):
        await download_file(stub, "sample", dest, policy=FAST)
    assert servicer.download_offsets == [CHUNK]
    assert dest.read_bytes() == source_bytes(media_dir)


async def test_cancel_download_persists_progress_and_can_resume(media_dir, tmp_path):
    dest = tmp_path / "out.bin"
    task = None

    def cancel_after_progress(progress):
        if progress.done_bytes >= CHUNK:
            task.cancel()

    async with serving(media_dir) as (stub, _):
        task = asyncio.create_task(download_file(stub, "sample", dest,
                                                on_progress=cancel_after_progress))
        with pytest.raises(asyncio.CancelledError):
            await task
        assert ProgressStore.for_destination(dest).path.exists()
        await download_file(stub, "sample", dest, policy=FAST)
    assert dest.read_bytes() == source_bytes(media_dir)
