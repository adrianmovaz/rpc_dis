"""gRPC servicer: translates protobuf requests into catalog operations."""
from __future__ import annotations

import asyncio
import logging
import time

import grpc
from distribution.v1 import distribution_pb2 as pb
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from server.catalog import Catalog, CatalogEntry
from server.scheduler import Scheduler
from server.pacer import Bandwidth, Pacer

log = logging.getLogger(__name__)


class DistributionServicer(pb_grpc.DistributionServicer):
    def __init__(self, catalog: Catalog, max_downloads: int = 2,
                 queue_interval_s: float = 5.0, capacity_bytes_s: float = 11_250_000,
                 max_streams: int = 50, pacing_factor: float = 1.25,
                 burst_seconds: float = 3.0) -> None:
        self.catalog = catalog
        self.scheduler = Scheduler(max_downloads)
        self.queue_interval_s = queue_interval_s
        self.bandwidth = Bandwidth(capacity_bytes_s, max_streams)
        if pacing_factor < 1 or burst_seconds < 0:
            raise ValueError("pacing factor must be >= 1 and burst seconds >= 0")
        self.pacing_factor = pacing_factor
        self.burst_seconds = burst_seconds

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
        ticket = self.scheduler.enter()
        log.info("download start: %s file=%s from=%d", who, entry.file_id, offset)
        try:
            while not ticket.active:
                yield pb.DownloadEvent(queued=pb.Queued(
                    position=self.scheduler.position(ticket), waiting=self.scheduler.waiting))
                try:
                    await asyncio.wait_for(asyncio.shield(ticket.ready), self.queue_interval_s)
                except asyncio.TimeoutError:
                    pass
            while offset < entry.total_size:
                # Shape in small messages internally, preserving Download's
                # manifest-sized chunks on the wire.
                await self.bandwidth.consume(
                    min(entry.chunk_size, entry.total_size - offset), download=True)
                data = entry.read(offset, entry.chunk_size)
                yield pb.DownloadEvent(chunk=pb.Chunk(offset=offset, data=data))
                offset += len(data)
            completed = True
        finally:
            self.scheduler.release(ticket)
            sent_mb = (offset - request.from_offset) / 1e6
            elapsed = time.monotonic() - started
            speed = sent_mb / elapsed if elapsed > 0 else 0.0
            status = "done" if completed else "stopped early"
            log.info("download %s: %s file=%s %.1f MB in %.1fs (%.1f MB/s)",
                     status, who, entry.file_id, sent_mb, elapsed, speed)

    async def Play(self, request, context):
        entry = await self._entry_or_abort(request.file_id, context)
        await self._validate_offset(entry, request.from_offset, context)
        if entry.bitrate_bps <= 0 or entry.total_size == 0:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION,
                                "file is not enabled for playback")
        rate = entry.bitrate_bps / 8 * self.pacing_factor
        token = self.bandwidth.reserve(rate)
        if token is None:
            await context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED,
                                "no playback capacity; try again later")
        offset = request.from_offset
        sent = 0
        # Long MP4s can have several MiB of headers before the first frame.
        # Send those promptly and allow at least one full verification block;
        # the global bandwidth bucket still limits every byte of this burst.
        burst = max(4 * 1024 * 1024, entry.chunk_size,
                    int(entry.bitrate_bps / 8 * self.burst_seconds))
        pacer = Pacer(rate, burst)
        who = request.student_id or context.peer()
        log.info("play start: %s file=%s spectators=%d", who, entry.file_id,
                 self.bandwidth.spectators)
        try:
            while offset < entry.total_size:
                # Never cross a verification-block boundary in one message.
                size = min(256 * 1024, entry.chunk_size - offset % entry.chunk_size,
                           entry.total_size - offset)
                await asyncio.sleep(pacer.delay(sent + size))
                await self.bandwidth.consume(size)
                data = entry.read(offset, size)
                yield pb.Chunk(offset=offset, data=data)
                offset += len(data)
                sent += len(data)
        finally:
            await self.bandwidth.release(token)
            log.info("play stopped: %s file=%s bytes=%d spectators=%d", who,
                     entry.file_id, sent, self.bandwidth.spectators)

    async def _entry_or_abort(self, file_id: str, context) -> CatalogEntry:
        entry = self.catalog.get(file_id)
        if entry is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, f"unknown file_id: {file_id!r}")
        return entry

    @staticmethod
    async def _validate_offset(entry: CatalogEntry, offset: int, context) -> None:
        # The end of the file is always valid ("I already have everything"), even when
        # the file size is not a multiple of chunk_size.
        aligned = offset % entry.chunk_size == 0 or offset == entry.total_size
        if offset > entry.total_size or not aligned:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                f"from_offset must be a multiple of {entry.chunk_size} "
                f"or equal to {entry.total_size}")
