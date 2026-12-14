"""Measure local, verified playback startup with real mpv and null outputs.

Run with PYTHONPATH=generated:. and the existing virtual environment.
This checks mpv's playback clock, not visible output or the physical LAN.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import suppress
import json
from pathlib import Path
import tempfile
import time

import grpc
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from client.playback import play_file
from server.catalog import Catalog
from server.servicer import DistributionServicer


async def measure(args):
    catalog = Catalog.load(args.media_dir)
    server = grpc.aio.server()
    service = DistributionServicer(catalog, capacity_bytes_s=args.capacity_mbps * 1e6 / 8)
    pb_grpc.add_DistributionServicer_to_server(service, server)
    task = None
    try:
        entry = catalog.get(args.file_id)
        if entry is None:
            raise ValueError(f"file not found: {args.file_id}")
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()
        with tempfile.TemporaryDirectory(prefix="rpc-startup-") as directory:
            marker = Path(directory) / "started.txt"
            script = Path(directory) / "observe.lua"
            script.write_text(
                'local recorded = false\n'
                'mp.observe_property("time-pos", "number", function(_, value)\n'
                ' if not recorded and value and value > 0 then\n'
                f'  local f = assert(io.open([[{marker}]], "w"))\n'
                '  f:write(tostring(value)); f:close(); recorded = true\n'
                ' end\nend)\n')
            metrics = {}
            received = 0
            started = time.monotonic()

            def elapsed():
                return round(time.monotonic() - started, 4)

            class MeasuredStub:
                def __init__(self, stub):
                    self.stub = stub

                def GetManifest(self, *a, **kw):
                    return self.stub.GetManifest(*a, **kw)

                def Play(self, request):
                    call = self.stub.Play(request)

                    class Stream:
                        def cancel(self):
                            call.cancel()

                        async def __aiter__(self):
                            nonlocal received
                            async for chunk in call:
                                metrics.setdefault("first_message_s", elapsed())
                                received += len(chunk.data)
                                if received >= entry.chunk_size:
                                    metrics.setdefault("first_block_received_s", elapsed())
                                yield chunk

                    return Stream()

            async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
                task = asyncio.create_task(play_file(
                    MeasuredStub(pb_grpc.DistributionStub(channel)), args.file_id,
                    player=("mpv", "--vo=null", "--ao=null", "--terminal=no",
                            f"--script={script}")))
                try:
                    async with asyncio.timeout(args.timeout):
                        while not marker.exists():
                            if task.done():
                                await task
                                raise RuntimeError("mpv exited before playback was observed")
                            await asyncio.sleep(0.01)
                    metrics["playback_clock_started_s"] = elapsed()
                    metrics["playback_position_s"] = float(marker.read_text())
                    metrics["received_bytes_at_start"] = received
                finally:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
        return {
            "file_id": args.file_id,
            "total_bytes": entry.total_size,
            "chunk_size": entry.chunk_size,
            "capacity_mbps": args.capacity_mbps,
            "metrics": metrics,
            "note": "Local mpv with null outputs; playback clock polled every 10 ms. "
                    "Does not validate visible frames, audible sound or the physical LAN.",
        }
    finally:
        await server.stop(None)
        catalog.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media-dir", type=Path, default=Path("media"))
    parser.add_argument("--file-id", default="movie-720p")
    parser.add_argument("--capacity-mbps", type=float, default=90)
    parser.add_argument("--timeout", type=float, default=40)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = asyncio.run(measure(args))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
