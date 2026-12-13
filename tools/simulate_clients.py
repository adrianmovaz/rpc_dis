"""CLI load probe. Run with PYTHONPATH=generated:. python tools/simulate_clients.py."""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import tempfile
import time
from pathlib import Path

from distribution.v1 import distribution_pb2 as pb

from client.connection import RetryPolicy, create_channel
from client.download import download_file, _check_manifest
from client.playback import verified_blocks
from distribution.v1 import distribution_pb2_grpc as pb_grpc


async def simulate(server: str, file_id: str, clients: int, *, mode: str = "download",
                   play_file_id: str | None = None, output: Path,
                   timeout: float = 3600) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()

    async def client(index):
        kind = "play" if mode == "play" or (mode == "mixed" and index % 2 == 0) else "download"
        record = {"client": index, "mode": kind}
        began = time.monotonic()
        try:
            async with asyncio.timeout(timeout):
                async with create_channel(server) as channel:
                    stub = pb_grpc.DistributionStub(channel)
                    if kind == "download":
                        result = await download_file(stub, file_id, output / f"client-{index}.bin",
                                                     policy=RetryPolicy(max_attempts=10))
                        record.update(bytes=result.downloaded_bytes, attempts=result.attempts)
                    else:
                        manifest = await stub.GetManifest(
                            pb.ManifestRequest(file_id=play_file_id or file_id), timeout=10)
                        _check_manifest(manifest)
                        if not manifest.bitrate_bps:
                            raise ValueError("playback file has no bitrate")
                        received = 0
                        playback_end = None
                        startup = None
                        stalls = 0
                        blocks = verified_blocks(stub, manifest)
                        try:
                            async for data in blocks:
                                now = time.monotonic()
                                if startup is None:
                                    startup = now - began
                                    playback_end = now
                                elif now > playback_end + 0.1:
                                    stalls += 1
                                playback_end = max(now, playback_end) + len(data) * 8 / manifest.bitrate_bps
                                received += len(data)
                                # Model a consumer with a bounded buffer (~2 blocks).
                                await asyncio.sleep(max(0, playback_end - time.monotonic()
                                                        - 2 * manifest.chunk_size * 8 / manifest.bitrate_bps))
                        finally:
                            await blocks.aclose()
                        record.update(bytes=received, startup_s=startup, modeled_stalls=stalls)
            record["ok"] = True
        except Exception as error:
            record.update(ok=False, error=f"{type(error).__name__}: {error}")
        record["elapsed_s"] = time.monotonic() - began
        return record

    results = await asyncio.gather(*(client(i) for i in range(clients)))
    elapsed = time.monotonic() - started
    return {"server": server, "mode": mode, "clients": clients,
            "elapsed_s": elapsed, "successful": sum(r["ok"] for r in results),
            "bytes": sum(r.get("bytes", 0) for r in results),
            "note": "Playback uses a buffer model; it does not decode audio/video or validate the physical LAN.",
            "results": results}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Measure concurrent gRPC transfers")
    parser.add_argument("--server", default="localhost:50051")
    parser.add_argument("--file-id", required=True)
    parser.add_argument("--play-file-id", help="playback version when mode=mixed")
    parser.add_argument("--mode", choices=("download", "play", "mixed"), default="download")
    parser.add_argument("--clients", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=3600, help="seconds per client")
    parser.add_argument("--output", type=Path, help="retain downloaded copies here; default: temporary directory")
    parser.add_argument("--report", type=Path, help="also save the JSON report")
    args = parser.parse_args(argv)
    if args.clients < 1 or not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("clients and timeout must be positive")
    with tempfile.TemporaryDirectory(prefix="rpc-load-") as temporary:
        report = asyncio.run(simulate(args.server, args.file_id, args.clients, mode=args.mode,
                                      play_file_id=args.play_file_id,
                                      output=args.output or Path(temporary), timeout=args.timeout))
    payload = json.dumps(report, indent=2)
    print(payload)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload + "\n")
    return 0 if report["successful"] == args.clients else 1


if __name__ == "__main__":
    raise SystemExit(main())
