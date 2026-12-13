"""Playback pacing and shared payload budget, independent of gRPC."""
from __future__ import annotations

import asyncio
import math
import time


class Pacer:
    def __init__(self, rate: float, burst: int = 0, clock=time.monotonic):
        if not math.isfinite(rate) or rate <= 0 or burst < 0:
            raise ValueError("rate must be positive and burst nonnegative")
        self.rate = rate
        self.burst = burst
        self.clock = clock
        self.started = clock()

    def delay(self, sent: int) -> float:
        return max(0.0, (sent - self.burst) / self.rate - (self.clock() - self.started))


class Bandwidth:
    """A global token bucket plus a shared download bucket.

    Playback reserves its sustained rate. Downloads use the unreserved rate.
    Both modes consume the global bucket, including playback startup bursts.
    All methods run on one asyncio event loop.
    """
    def __init__(self, capacity: float, max_streams: int = 50,
                 quantum: int = 64 * 1024, clock=time.monotonic):
        if not math.isfinite(capacity) or capacity <= 0 or max_streams < 1 or quantum < 1:
            raise ValueError("capacity, max_streams and quantum must be positive")
        self.capacity = capacity
        self.max_streams = max_streams
        self.quantum = quantum
        self.clock = clock
        self._streams: dict[object, float] = {}
        self._tokens = float(quantum)
        self._download_tokens = float(quantum)
        self._updated = clock()
        self._changed = asyncio.Condition()

    @property
    def spectators(self) -> int:
        return len(self._streams)

    @property
    def download_rate(self) -> float:
        return max(0.0, self.capacity - sum(self._streams.values()))

    def reserve(self, rate: float) -> object | None:
        if not math.isfinite(rate) or rate <= 0:
            raise ValueError("stream rate must be positive")
        self._refill()
        if self.spectators >= self.max_streams or rate > self.download_rate:
            return None
        token = object()
        self._streams[token] = rate
        # Do not let old download credits bypass the newly reserved capacity.
        self._download_tokens = 0.0
        return token

    async def release(self, token: object) -> None:
        async with self._changed:
            self._refill()
            self._streams.pop(token, None)
            self._changed.notify_all()

    def _refill(self) -> None:
        now = self.clock()
        elapsed = max(0.0, now - self._updated)
        self._tokens = min(self.quantum, self._tokens + elapsed * self.capacity)
        self._download_tokens = min(
            self.quantum, self._download_tokens + elapsed * self.download_rate)
        self._updated = now

    async def consume(self, size: int, *, download: bool = False) -> None:
        while size > 0:
            amount = min(size, self.quantum)
            async with self._changed:
                while True:
                    self._refill()
                    rate = self.download_rate
                    delay = max(0.0, (amount - self._tokens) / self.capacity)
                    if download:
                        if rate == 0:
                            await self._changed.wait()
                            continue
                        delay = max(delay, (amount - self._download_tokens) / rate)
                    if delay <= 0:
                        self._tokens -= amount
                        if download:
                            self._download_tokens -= amount
                        break
                    try:
                        await asyncio.wait_for(self._changed.wait(), delay)
                    except asyncio.TimeoutError:
                        pass
            size -= amount
