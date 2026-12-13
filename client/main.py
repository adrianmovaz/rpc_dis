"""Command line client.

    python -m client.main list
    python -m client.main download movie-original --dest movie.mp4
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time
import uuid
from pathlib import Path

import grpc
from distribution.v1 import distribution_pb2 as pb
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from client.download import DownloadError, Progress, download_file

DEFAULT_SERVER = "localhost:50051"
ID_FILE = Path.home() / ".distribution_id"
LIST_TIMEOUT_S = 10


def get_student_id() -> str:
    """A random id created on first use and reused afterwards (only for server logs)."""
    try:
        student_id = ID_FILE.read_text().strip()
        if student_id:
            return student_id
    except FileNotFoundError:
        pass
    student_id = str(uuid.uuid4())
    ID_FILE.write_text(student_id)
    return student_id


class ProgressPrinter:
    """Prints one updating line with percentage and speed (at most twice per second)."""

    def __init__(self) -> None:
        self._last_print = 0.0

    def __call__(self, p: Progress) -> None:
        if p.queue_position:
            print(f"\r  waiting in line: position {p.queue_position}      ", end="", flush=True)
            return
        now = time.monotonic()
        finished = p.done_bytes >= p.total_bytes
        if now - self._last_print < 0.5 and not finished:
            return
        self._last_print = now
        pct = 100 * p.done_bytes / p.total_bytes if p.total_bytes else 100.0
        speed = p.done_bytes / 1e6 / p.elapsed_s if p.elapsed_s > 0 else 0.0
        print(f"\r  {pct:5.1f}%  {p.done_bytes / 1e6:,.0f} / {p.total_bytes / 1e6:,.0f} MB"
              f"  {speed:6.1f} MB/s", end="", flush=True)


# noinspection string-format
async def cmd_list(stub: pb_grpc.DistributionStub) -> None:
    response = await stub.ListFiles(pb.ListFilesRequest(), timeout=LIST_TIMEOUT_S)
    if not response.files:
        print("no files available")
        return
    print(f"{'FILE ID':<20} {'SIZE':>10}  {'STREAM':<6}  DESCRIPTION")
    for f in response.files:
        streamable = "yes" if f.bitrate_bps else "no"
        print(f"{f.file_id:<20} {f.total_size / 1e9:>7.2f} GB  {streamable:<6}  {f.description}")


async def cmd_download(stub: pb_grpc.DistributionStub, file_id: str, dest: Path) -> None:
    print(f"downloading {file_id} -> {dest}")
    result = await download_file(stub, file_id, dest, get_student_id(), ProgressPrinter())
    print(f"\ndone: {result.total_bytes / 1e6:,.0f} MB in {result.elapsed_s:.0f}s, verified OK")


async def run(args: argparse.Namespace) -> int:
    async with grpc.aio.insecure_channel(args.server) as channel:
        stub = pb_grpc.DistributionStub(channel)
        try:
            if args.command == "list":
                await cmd_list(stub)
            elif args.command == "download":
                dest = args.dest or Path(f"{args.file_id}.mp4")
                await cmd_download(stub, args.file_id, dest)
        except grpc.aio.AioRpcError as e:
            print(f"\nserver error: {e.code().name}: {e.details()}", file=sys.stderr)
            return 1
        except DownloadError as e:
            print(f"\ndownload failed: {e}", file=sys.stderr)
            return 1
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Movie distribution client")
    parser.add_argument("--server", default=DEFAULT_SERVER, help="host:port of the server")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("list", help="list the available files")

    download = commands.add_parser("download", help="download a file")
    download.add_argument("file_id")
    download.add_argument("--dest", type=Path, help="where to save it (default: <file_id>.mp4)")

    args = parser.parse_args(argv)
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())