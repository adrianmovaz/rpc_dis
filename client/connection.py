from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable, Optional

import grpc

# Comprueba la conexión cada 30 s durante una llamada; espera respuesta hasta 10 s.
CLIENT_OPTIONS = [
    ("grpc.keepalive_time_ms", 30_000),
    ("grpc.keepalive_timeout_ms", 10_000),
    ("grpc.keepalive_permit_without_calls", 0),
    ("grpc.http2.max_pings_without_data", 0),
]

RETRYABLE_CODES = frozenset({
    grpc.StatusCode.UNAVAILABLE,
    grpc.StatusCode.RESOURCE_EXHAUSTED,
    grpc.StatusCode.CANCELLED,
    grpc.StatusCode.ABORTED,
    grpc.StatusCode.DEADLINE_EXCEEDED,  # Solo las consultas de lectura tienen un tiempo límite.
})

MAX_EXPONENT = 64  # Evita desbordamientos tras muchos reintentos.


def create_channel(address: str) -> grpc.aio.Channel:
    return grpc.aio.insecure_channel(address, options=CLIENT_OPTIONS)


def is_retryable(error: BaseException) -> bool:
    return isinstance(error, grpc.aio.AioRpcError) and error.code() in RETRYABLE_CODES


class RetriesExhausted(Exception):
    """Se agotaron los reintentos."""


@dataclass(frozen=True)
class RetryPolicy:
    initial_delay_s: float = 0.5
    max_delay_s: float = 30.0
    multiplier: float = 2.0
    jitter: float = 0.2  # Variación aleatoria de ±20 %.
    max_attempts: Optional[int] = None  # None permite reintentar hasta que el usuario lo detenga.


class Backoff:
    """Aumenta la espera entre reintentos con una variación aleatoria."""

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