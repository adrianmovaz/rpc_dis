"""FIFO admission with explicit, idempotent release; no gRPC dependency."""
from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass


@dataclass(eq=False)
class Ticket:
    ready: asyncio.Future
    active: bool = False
    released: bool = False


class Scheduler:
    def __init__(self, limit: int = 2) -> None:
        if limit < 1:
            raise ValueError("download concurrency must be positive")
        self.limit = limit
        self.active = 0
        self._waiting: deque[Ticket] = deque()

    @property
    def waiting(self) -> int:
        return len(self._waiting)

    def enter(self) -> Ticket:
        ticket = Ticket(asyncio.get_running_loop().create_future())
        self._waiting.append(ticket)
        self._dispatch()
        return ticket

    def position(self, ticket: Ticket) -> int:
        return list(self._waiting).index(ticket) + 1

    def release(self, ticket: Ticket) -> None:
        if ticket.released:
            return
        ticket.released = True
        if ticket.active:
            ticket.active = False
            self.active -= 1
        else:
            self._waiting.remove(ticket)
            ticket.ready.cancel()
        self._dispatch()

    def _dispatch(self) -> None:
        while self.active < self.limit and self._waiting:
            ticket = self._waiting.popleft()
            if ticket.ready.cancelled():
                ticket.released = True
                continue
            ticket.active = True
            self.active += 1
            ticket.ready.set_result(None)
