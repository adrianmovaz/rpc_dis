import asyncio

import pytest

from server.pacer import Bandwidth, Pacer


def test_pacer_accounts_for_burst_and_elapsed_time():
    now = [10.0]
    pacer = Pacer(100, burst=200, clock=lambda: now[0])
    assert pacer.delay(200) == 0
    assert pacer.delay(300) == 1
    now[0] += 0.75
    assert pacer.delay(300) == 0.25
    now[0] += 2
    assert pacer.delay(300) == 0


async def test_admission_sums_different_bitrates_and_releases():
    bandwidth = Bandwidth(1000, max_streams=2)
    first = bandwidth.reserve(600)
    assert first is not None
    assert bandwidth.reserve(401) is None
    second = bandwidth.reserve(400)
    assert second is not None and bandwidth.download_rate == 0
    assert bandwidth.reserve(1) is None
    await bandwidth.release(first)
    await bandwidth.release(first)
    assert bandwidth.download_rate == 600
    assert bandwidth.reserve(600) is not None


async def test_download_waits_until_playback_releases_capacity():
    bandwidth = Bandwidth(1_000_000)
    token = bandwidth.reserve(1_000_000)
    task = asyncio.create_task(bandwidth.consume(100, download=True))
    await asyncio.sleep(0.01)
    assert not task.done()
    await bandwidth.release(token)
    await asyncio.wait_for(task, 1)


async def test_download_and_global_buckets_limit_aggregate_bytes():
    now = [0.0]
    bandwidth = Bandwidth(100, quantum=100, clock=lambda: now[0])
    bandwidth.reserve(60)
    now[0] = 1
    bandwidth._refill()
    assert bandwidth._tokens == 100
    assert bandwidth._download_tokens == 40
    await bandwidth.consume(40, download=True)
    await bandwidth.consume(60)
    assert bandwidth._tokens == bandwidth._download_tokens == 0
