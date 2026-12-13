"""Server entry point.

    python -m server.main --media-dir media
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import math
import signal
from pathlib import Path

import grpc
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from server.catalog import Catalog
from server.servicer import DistributionServicer

DEFAULT_HOST = "[::]"
DEFAULT_PORT = 50051
DEFAULT_GRACE_S = 10.0

SERVER_OPTIONS = [
    ("grpc.keepalive_time_ms", 30_000),                             # ping clients every 30 s
    ("grpc.keepalive_timeout_ms", 10_000),                          # no answer in 10 s = dead
    ("grpc.http2.min_recv_ping_interval_without_data_ms", 20_000),  # accept pings every >= 20 s
    ("grpc.http2.max_pings_without_data", 0),                       # allow pings on idle streams
]

log = logging.getLogger("server")


async def serve(host: str, port: int, media_dir: Path, grace_s: float,
                max_downloads: int = 2, capacity_mbps: float = 90,
                max_streams: int = 50) -> None:
    catalog = Catalog.load(media_dir)
    if not catalog.entries():
        log.warning("no files loaded from %s", media_dir)

    server = grpc.aio.server(options=SERVER_OPTIONS)
    pb_grpc.add_DistributionServicer_to_server(
        DistributionServicer(catalog, max_downloads=max_downloads,
                             capacity_bytes_s=capacity_mbps * 1_000_000 / 8,
                             max_streams=max_streams), server)
    address = f"{host}:{port}"

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            pass  # Windows: Ctrl+C arrives as KeyboardInterrupt and still reaches `finally`

    try:
        bound_port = server.add_insecure_port(address)
        await server.start()
        log.info("listening on %s:%d with %d file(s)", host, bound_port, len(catalog.entries()))
        await stop.wait()
    finally:
        log.info("shutting down: waiting up to %.0fs for active calls...", grace_s)
        try:
            await server.stop(grace_s)
        finally:
            catalog.close()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(sig)
        log.info("stopped")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Movie distribution server")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--media-dir", type=Path, default=Path("media"))
    parser.add_argument("--grace", type=float, default=DEFAULT_GRACE_S,
                        help="seconds to let active calls finish when stopping")
    parser.add_argument("--log-level", default="INFO")
    parser.add_argument("--max-downloads", type=int, default=2)
    parser.add_argument("--capacity-mbps", type=float, default=90,
                        help="payload budget in Mbps; replace default with a measured value")
    parser.add_argument("--max-streams", type=int, default=50)
    args = parser.parse_args(argv)
    if (args.max_downloads < 1 or args.max_streams < 1 or args.grace < 0
            or not math.isfinite(args.grace) or not math.isfinite(args.capacity_mbps)
            or args.capacity_mbps <= 0):
        parser.error("limits must be positive and grace must be finite and nonnegative")

    logging.basicConfig(level=args.log_level.upper(),
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    try:
        asyncio.run(serve(args.host, args.port, args.media_dir, args.grace,
                          args.max_downloads, args.capacity_mbps, args.max_streams))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
