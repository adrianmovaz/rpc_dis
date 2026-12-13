import asyncio

import pytest

from server.scheduler import Scheduler


async def test_fifo_cancel_waiter_and_release_once():
    scheduler = Scheduler(1)
    first, second, third = [scheduler.enter() for _ in range(3)]
    assert first.active and not second.active and not third.active
    assert scheduler.position(third) == 2
    scheduler.release(second)
    assert second.ready.cancelled()
    assert scheduler.position(third) == 1
    scheduler.release(first)
    scheduler.release(first)
    await third.ready
    assert third.active and scheduler.active == 1
    scheduler.release(third)
    assert scheduler.active == scheduler.waiting == 0


async def test_timeout_does_not_cancel_admission():
    scheduler = Scheduler(1)
    first, second = scheduler.enter(), scheduler.enter()
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(asyncio.shield(second.ready), 0.001)
    scheduler.release(first)
    await second.ready
    scheduler.release(second)


async def test_cancel_after_admission_releases_slot():
    scheduler = Scheduler(1)
    first, second, third = [scheduler.enter() for _ in range(3)]
    scheduler.release(first)
    scheduler.release(second)
    assert third.active and scheduler.active == 1
    scheduler.release(third)
