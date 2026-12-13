"""gRPC servicer: translates protobuf requests into catalog operations."""
from __future__ import annotations

import logging
import time

import grpc
from distribution.v1 import distribution_pb2 as pb
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from server.catalog import Catalog, CatalogEntry

log = logging.getLogger(__name__)


class DistributionServicer(pb_grpc.DistributionServicer):
    def __init__(self, catalog: Catalog) -> None:
        self.catalog = catalog

    async def ListFiles(self, request, context):
        return pb.ListFilesResponse(files=[
            pb.FileInfo(
                file_id=e.file_id,
                total_size=e.total_size,
                bitrate_bps=e.bitrate_bps,
                description=e.description,
            )
            for e in self.catalog.entries()
        ])

    async def GetManifest(self, request, context):
        entry = await self._entry_or_abort(request.file_id, context)
        return pb.Manifest(
            file_id=entry.file_id,
            total_size=entry.total_size,
            chunk_size=entry.chunk_size,
            hashes=entry.chunk_hashes,
            file_hash=entry.file_hash,
            bitrate_bps=entry.bitrate_bps,
        )

    async def Download(self, request, context):
        entry = await self._entry_or_abort(request.file_id, context)
        await self._validate_offset(entry, request.from_offset, context)

        who = request.student_id or context.peer()
        offset = request.from_offset
        started = time.monotonic()
        completed = False
        log.info("download start: %s file=%s from=%d", who, entry.file_id, offset)
        try:
            while offset < entry.total_size:
                data = entry.read(offset, entry.chunk_size)
                yield pb.DownloadEvent(chunk=pb.Chunk(offset=offset, data=data))
                offset += len(data)
            completed = True
        finally:
            sent_mb = (offset - request.from_offset) / 1e6
            elapsed = time.monotonic() - started
            speed = sent_mb / elapsed if elapsed > 0 else 0.0
            status = "done" if completed else "stopped early"
            log.info("download %s: %s file=%s %.1f MB in %.1fs (%.1f MB/s)",
                     status, who, entry.file_id, sent_mb, elapsed, speed)

    async def Play(self, request, context):
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Play is implemented in phase 4")

    async def _entry_or_abort(self, file_id: str, context) -> CatalogEntry:
        entry = self.catalog.get(file_id)
        if entry is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, f"unknown file_id: {file_id!r}")
        return entry

    @staticmethod
    async def _validate_offset(entry: CatalogEntry, offset: int, context) -> None:
        if offset % entry.chunk_size != 0 or offset > entry.total_size:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                f"from_offset must be a multiple of {entry.chunk_size} "
                f"and at most {entry.total_size}")