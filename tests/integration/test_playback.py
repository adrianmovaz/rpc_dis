import asyncio
import os
import sys
import time
from contextlib import asynccontextmanager

import grpc
import pytest
from distribution.v1 import distribution_pb2 as pb
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from client.download import download_file, CorruptChunkError
from client.playback import play_file, verified_blocks
from client.progress import ProgressStore
from server.catalog import Catalog
from server.servicer import DistributionServicer
from tools.generate_manifest import build_manifest, write_json_atomic

CHUNK = 64 * 1024


@pytest.fixture
def media(tmp_path):
    directory = tmp_path / "media"
    directory.mkdir()
    source = directory / "sample.bin"
    source.write_bytes(os.urandom(12 * CHUNK + 123))
    write_json_atomic(directory / "sample.bin.manifest.json",
                      build_manifest(source, "sample", CHUNK, bitrate_bps=4_000_000))
    return directory


@asynccontextmanager
async def serving(media, cls=DistributionServicer, **kwargs):
    catalog = Catalog.load(media)
    servicer = cls(catalog, **kwargs)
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


class SlowPlayback(DistributionServicer):
    async def Play(self, request, context):
        async for chunk in super().Play(request, context):
            await asyncio.sleep(0.02)
            yield chunk


def player_script(tmp_path, body):
    path = tmp_path / "player.py"
    path.write_text("import sys\n" + body)
    return (sys.executable, str(path))


async def wait_for(predicate):
    async with asyncio.timeout(2):
        while not predicate():
            await asyncio.sleep(0.005)


async def test_verified_playback_and_saved_copy(media, tmp_path):
    captured = tmp_path / "captured.bin"
    player = player_script(tmp_path,
        f"from pathlib import Path\nPath({str(captured)!r}).write_bytes(sys.stdin.buffer.read())\n")
    saved = tmp_path / "copy.bin"
    async with serving(media) as (stub, servicer):
        result = await play_file(stub, "sample", save=saved, player=player)
        await wait_for(lambda: servicer.bandwidth.spectators == 0)
    assert result.completed
    assert captured.read_bytes() == saved.read_bytes() == (media / "sample.bin").read_bytes()
    assert not ProgressStore.for_destination(saved).path.exists()


async def test_closing_player_cancels_rpc_and_copy_can_resume(media, tmp_path):
    player = player_script(tmp_path, "sys.stdin.buffer.read(1)\n")
    saved = tmp_path / "copy.bin"
    async with serving(media, SlowPlayback) as (stub, servicer):
        result = await asyncio.wait_for(play_file(stub, "sample", save=saved, player=player), 3)
        assert not result.completed
        assert 0 < result.received_bytes < result.total_bytes
        await wait_for(lambda: servicer.bandwidth.spectators == 0)
        assert ProgressStore.for_destination(saved).path.exists()
        await download_file(stub, "sample", saved)
    assert saved.read_bytes() == (media / "sample.bin").read_bytes()


async def test_missing_player_does_not_create_output(media, tmp_path):
    saved = tmp_path / "copy.bin"
    async with serving(media) as (stub, _):
        with pytest.raises(FileNotFoundError):
            await play_file(stub, "sample", save=saved, player=("/missing/mpv",))
    assert not saved.exists()


async def test_admission_and_cancel_release_capacity(media):
    async with serving(media, SlowPlayback, max_streams=1) as (stub, servicer):
        call = stub.Play(pb.PlayRequest(file_id="sample"))
        assert (await call.read()).data
        denied = stub.Play(pb.PlayRequest(file_id="sample"))
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await denied.read()
        assert error.value.code() == grpc.StatusCode.RESOURCE_EXHAUSTED
        call.cancel()
        await wait_for(lambda: servicer.bandwidth.spectators == 0)
        replacement = stub.Play(pb.PlayRequest(file_id="sample"))
        assert (await replacement.read()).data
        replacement.cancel()


class CorruptPlayback(DistributionServicer):
    async def Play(self, request, context):
        async for chunk in super().Play(request, context):
            chunk.data = bytes([chunk.data[0] ^ 1]) + chunk.data[1:]
            yield chunk


async def test_corruption_is_rejected_before_reaching_player(media):
    async with serving(media, CorruptPlayback) as (stub, _):
        manifest = await stub.GetManifest(pb.ManifestRequest(file_id="sample"))
        with pytest.raises(CorruptChunkError):
            async for _ in verified_blocks(stub, manifest):
                pytest.fail("corrupt block was emitted")


async def test_fifo_wait_notifications_and_cancellation(media):
    async with serving(media, max_downloads=1, queue_interval_s=0.01) as (stub, servicer):
        blocker = servicer.scheduler.enter()
        first = stub.Download(pb.DownloadRequest(file_id="sample"))
        assert (await first.read()).queued.position == 1
        second = stub.Download(pb.DownloadRequest(file_id="sample"))
        assert (await second.read()).queued.position == 2
        # A notification timeout must not cancel the admission future.
        assert (await first.read()).queued.position == 1
        first.cancel()
        await wait_for(lambda: servicer.scheduler.waiting == 1)
        # Already-buffered notifications can still describe the old position.
        async with asyncio.timeout(1):
            while (await second.read()).queued.position != 1:
                pass
        servicer.scheduler.release(blocker)
        chunks = []
        while True:
            event = await second.read()
            if event is grpc.aio.EOF:
                break
            if event.WhichOneof("event") == "chunk":
                chunks.append(event.chunk.data)
        assert b"".join(chunks) == (media / "sample.bin").read_bytes()
        await wait_for(lambda: servicer.scheduler.active == 0)


async def test_destination_lock_prevents_two_writers(media, tmp_path):
    from client.storage import destination_lock

    dest = tmp_path / "copy.bin"
    async with serving(media) as (stub, _):
        with destination_lock(dest):
            with pytest.raises(OSError, match="already in use"):
                await download_file(stub, "sample", dest)


async def test_mixed_transfers_respect_aggregate_payload_budget(media, tmp_path):
    capacity = 1_000_000
    async with serving(media, capacity_bytes_s=capacity) as (stub, servicer):
        async def playback():
            received = 0
            async for chunk in stub.Play(pb.PlayRequest(file_id="sample")):
                received += len(chunk.data)
            return received

        began = time.monotonic()
        played, downloaded = await asyncio.gather(
            playback(), download_file(stub, "sample", tmp_path / "copy.bin"))
        elapsed = time.monotonic() - began
        expected_bytes = 2 * (media / "sample.bin").stat().st_size
        assert played + downloaded.downloaded_bytes == expected_bytes
        minimum = (expected_bytes - servicer.bandwidth.quantum) / capacity
        assert elapsed >= minimum - 0.05


async def test_low_bitrate_playback_delivers_headers_without_sustained_rate_wait(tmp_path):
    # A long MP4 may need several MiB of headers before it can start decoding.
    # At 1.3 Mbps, the old three-second burst delayed the third block by 13 s.
    source = tmp_path / "headers.mp4"
    source.write_bytes(b"x" * (5 * 1024 * 1024))
    write_json_atomic(tmp_path / "headers.mp4.manifest.json",
                      build_manifest(source, "headers", 1024 * 1024,
                                     bitrate_bps=1_300_000))
    async with serving(tmp_path) as (stub, servicer):
        manifest = await stub.GetManifest(pb.ManifestRequest(file_id="headers"))
        blocks = verified_blocks(stub, manifest)
        try:
            async with asyncio.timeout(3):
                for _ in range(3):
                    assert len(await anext(blocks)) == manifest.chunk_size
        finally:
            await blocks.aclose()
        await wait_for(lambda: servicer.bandwidth.spectators == 0)
