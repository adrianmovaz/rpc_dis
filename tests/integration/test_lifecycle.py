import asyncio
import os
import re
import sys

import grpc
import pytest
from distribution.v1 import distribution_pb2 as pb
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from client.connection import RetryPolicy
from client.download import download_file
from tools.generate_manifest import build_manifest, write_json_atomic


async def launch(media, port=0, capacity=1):
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "server.main", "--host", "127.0.0.1",
        "--port", str(port), "--media-dir", str(media), "--grace", "0",
        "--capacity-mbps", str(capacity), stderr=asyncio.subprocess.PIPE,
        env={**os.environ, "PYTHONPATH": "generated:."})
    try:
        async with asyncio.timeout(5):
            while line := await process.stderr.readline():
                match = re.search(rb"listening on 127.0.0.1:(\d+)", line)
                if match:
                    return process, int(match[1])
            raise AssertionError("server exited before startup")
    except BaseException:
        if process.returncode is None:
            process.kill()
        await process.wait()
        raise


async def stop(process):
    if process.returncode is None:
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()


@pytest.fixture
def media(tmp_path):
    directory = tmp_path / "media"
    directory.mkdir()
    source = directory / "sample.bin"
    source.write_bytes(os.urandom(1024 * 1024 + 123))
    write_json_atomic(directory / "sample.bin.manifest.json",
                      build_manifest(source, "sample", chunk_size=64 * 1024))
    return directory


async def test_real_server_process_restart_resumes_download(media, tmp_path):
    process, port = await launch(media)
    processes = [process]
    killed = asyncio.Event()
    retries = []

    def progress(p):
        if p.done_bytes and not killed.is_set():
            process.kill()
            killed.set()

    async def restart():
        await killed.wait()
        await process.wait()
        replacement, _ = await launch(media, port, capacity=100)
        processes.append(replacement)

    restarter = asyncio.create_task(restart())
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            result = await asyncio.wait_for(download_file(
                pb_grpc.DistributionStub(channel), "sample", tmp_path / "out.bin",
                on_progress=progress, on_retry=retries.append,
                policy=RetryPolicy(initial_delay_s=0.05, max_delay_s=0.1, max_attempts=100)), 15)
        await restarter
        assert killed.is_set() and retries and result.attempts > 1
        assert (tmp_path / "out.bin").read_bytes() == (media / "sample.bin").read_bytes()
        await stop(processes[-1])
        logs = await processes[-1].stderr.read()
        offsets = re.findall(rb"download start: .* from=(\d+)", logs)
        assert offsets and int(offsets[0]) > 0, logs
    finally:
        restarter.cancel()
        await asyncio.gather(restarter, return_exceptions=True)
        for running in processes:
            await stop(running)


async def test_sigterm_stops_server_with_active_transfer(media):
    process, port = await launch(media)
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            call = pb_grpc.DistributionStub(channel).Download(pb.DownloadRequest(file_id="sample"))
            assert (await call.read()).chunk.data
            process.terminate()
            await asyncio.wait_for(process.wait(), 5)
            assert process.returncode == 0
            with pytest.raises(grpc.aio.AioRpcError) as error:
                while await call.read() is not grpc.aio.EOF:
                    pass
            assert error.value.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.CANCELLED)
    finally:
        await stop(process)
