"""Channel creation, keepalive and retry policy for the client."""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable, Optional

import grpc

# Ping the server every 30 s while a call is active; no answer in 10 s = dead connection.
# The server accepts client pings every >= 20 s, so these values are compatible.
CLIENT_OPTIONS = [
    ("grpc.keepalive_time_ms", 30_000),
    ("grpc.keepalive_timeout_ms", 10_000),
    ("grpc.keepalive_permit_without_calls", 0),
    ("grpc.http2.max_pings_without_data", 0),
]

RETRYABLE_CODES = frozenset({
    grpc.StatusCode.UNAVAILABLE,         # server down, restarting or unreachable
    grpc.StatusCode.RESOURCE_EXHAUSTED,  # server busy
    grpc.StatusCode.CANCELLED,           # call cancelled by the server
    grpc.StatusCode.ABORTED,
    grpc.StatusCode.DEADLINE_EXCEEDED,   # only unary calls have deadlines; they are reads
})

MAX_EXPONENT = 64  # avoids float overflow after thousands of attempts


def create_channel(address: str) -> grpc.aio.Channel:
    return grpc.aio.insecure_channel(address, options=CLIENT_OPTIONS)


def is_retryable(error: BaseException) -> bool:
    return isinstance(error, grpc.aio.AioRpcError) and error.code() in RETRYABLE_CODES


class RetriesExhausted(Exception):
    """No attempts left."""


@dataclass(frozen=True)
class RetryPolicy:
    initial_delay_s: float = 0.5
    max_delay_s: float = 30.0
    multiplier: float = 2.0
    jitter: float = 0.2                  # +-20 % random variation
    max_attempts: Optional[int] = None   # None = keep retrying until the user stops it


class Backoff:
    """Exponential backoff with jitter: 0.5 s, 1 s, 2 s, 4 s ... up to max_delay_s."""

    def __init__(self, policy: RetryPolicy, rng: Callable[[], float] = random.random) -> None:
        self.policy = policy
        self._rng = rng
        self.attempt = 0

    def next_delay(self) -> float:
        p = self.policy
        if p.max_attempts is not None and self.attempt >= p.max_attempts:
            raise RetriesExhausted()
        base = min(p.max_delay_s,
                   p.initial_delay_s * p.multiplier ** min(self.attempt, MAX_EXPONENT))
        self.attempt += 1
        return base * (1 + p.jitter * (2 * self._rng() - 1))

    def reset(self) -> None:
        self.attempt = 0