"""Server entry point.

    python -m server.main --media-dir media
"""
from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path

import grpc
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from server.catalog import Catalog
from server.servicer import DistributionServicer

DEFAULT_HOST = "[::]"        # all interfaces (IPv6 and, on most systems, IPv4 too)
DEFAULT_PORT = 50051
SHUTDOWN_GRACE_S = 5         # seconds to let active calls finish when stopping

log = logging.getLogger("server")


async def serve(host: str, port: int, media_dir: Path) -> None:
    catalog = Catalog.load(media_dir)
    if not catalog.entries():
        log.warning("no files loaded from %s", media_dir)

    server = grpc.aio.server()
    pb_grpc.add_DistributionServicer_to_server(DistributionServicer(catalog), server)
    address = f"{host}:{port}"
    server.add_insecure_port(address)
    await server.start()
    log.info("listening on %s with %d file(s)", address, len(catalog.entries()))

    try:
        await server.wait_for_termination()
    finally:
        log.info("shutting down...")
        await server.stop(SHUTDOWN_GRACE_S)
        catalog.close()


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Movie distribution server")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--media-dir", type=Path, default=Path("media"))
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=args.log_level.upper(),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    try:
        asyncio.run(serve(args.host, args.port, args.media_dir))
    except KeyboardInterrupt:
        pass  # Ctrl+C: the finally block in serve() already shut down cleanly


if __name__ == "__main__":
    main()