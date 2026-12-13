"""Optional real media test: requires ffmpeg, ffprobe and mpv on PATH."""
import asyncio
import shutil

import grpc
import pytest
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from client.playback import play_file
from server.catalog import Catalog
from server.servicer import DistributionServicer


async def command(*args, env=None):
    process = await asyncio.create_subprocess_exec(*args, env=env,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    output, _ = await process.communicate()
    assert process.returncode == 0, output.decode(errors="replace")


@pytest.mark.media
@pytest.mark.skipif(not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe", "mpv")),
                    reason="install ffmpeg, ffprobe and mpv to validate real playback")
async def test_prepared_mp4_decodes_in_mpv_before_transfer_finishes(tmp_path):
    import os
    import sys

    source = tmp_path / "input.mp4"
    await command("ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
        "-t", "12", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(source))
    media = tmp_path / "media"
    await command("bash", "tools/prepare_video.sh", str(source), str(media),
                  env={**os.environ, "PYTHON": sys.executable})
    marker = tmp_path / "decoded.txt"
    script = tmp_path / "observe.lua"
    # A positive time-pos comes from mpv's playback clock, not merely reception.
    script.write_text('mp.observe_property("time-pos", "number", function(_, value)\n'
        ' if value and value > 0 then\n'
        f'  local f = io.open([[{marker}]], "w")\n'
        '  f:write(tostring(value)); f:close()\n end\nend)\n')
    catalog = Catalog.load(media)
    assert len(catalog.entries()) == 2
    assert catalog.get("movie-original").bitrate_bps == 0
    server = grpc.aio.server()
    pb_grpc.add_DistributionServicer_to_server(DistributionServicer(catalog), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    progress = []

    async def observe_start():
        while not marker.exists():
            await asyncio.sleep(0.01)
        return bool(progress and progress[-1][0] < progress[-1][1])

    observer = asyncio.create_task(observe_start())
    saved = tmp_path / "saved.mp4"
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            result = await asyncio.wait_for(play_file(pb_grpc.DistributionStub(channel),
                "movie-720p", save=saved,
                player=("mpv", "--vo=null", "--ao=null", "--terminal=no", f"--script={script}"),
                on_progress=lambda received, total: progress.append((received, total))), 35)
        assert result.completed and marker.exists()
        assert await asyncio.wait_for(observer, 1), "mpv did not start playback before the last block"
        assert saved.read_bytes() == (media / "movie_720p.mp4").read_bytes()
    finally:
        observer.cancel()
        await asyncio.gather(observer, return_exceptions=True)
        await server.stop(None)
        catalog.close()
