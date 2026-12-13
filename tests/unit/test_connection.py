import grpc
import pytest

from client.connection import Backoff, RetriesExhausted, RetryPolicy, is_retryable

NO_JITTER = lambda: 0.5  # 2 * 0.5 - 1 = 0 -> exactly the base delay  # noqa: E731


def test_delays_grow_and_cap():
    backoff = Backoff(RetryPolicy(initial_delay_s=0.5, max_delay_s=4), rng=NO_JITTER)
    assert [backoff.next_delay() for _ in range(6)] == [0.5, 1, 2, 4, 4, 4]


def test_jitter_stays_within_bounds():
    policy = RetryPolicy(initial_delay_s=1, jitter=0.2)
    assert Backoff(policy, rng=lambda: 0.0).next_delay() == pytest.approx(0.8)
    assert Backoff(policy, rng=lambda: 1.0).next_delay() == pytest.approx(1.2)


def test_max_attempts():
    backoff = Backoff(RetryPolicy(max_attempts=2), rng=NO_JITTER)
    backoff.next_delay()
    backoff.next_delay()
    with pytest.raises(RetriesExhausted):
        backoff.next_delay()


def test_reset_starts_over():
    backoff = Backoff(RetryPolicy(initial_delay_s=0.5), rng=NO_JITTER)
    backoff.next_delay()
    backoff.next_delay()
    backoff.reset()
    assert backoff.next_delay() == 0.5


def test_no_overflow_after_many_attempts():
    backoff = Backoff(RetryPolicy(max_delay_s=30), rng=NO_JITTER)
    for _ in range(5000):
        delay = backoff.next_delay()
    assert delay == 30


def rpc_error(code):
    return grpc.aio.AioRpcError(code, grpc.aio.Metadata(), grpc.aio.Metadata())


def test_retryable_codes():
    assert is_retryable(rpc_error(grpc.StatusCode.UNAVAILABLE))
    assert is_retryable(rpc_error(grpc.StatusCode.RESOURCE_EXHAUSTED))
    assert not is_retryable(rpc_error(grpc.StatusCode.NOT_FOUND))
    assert not is_retryable(rpc_error(grpc.StatusCode.INVALID_ARGUMENT))
    assert not is_retryable(ValueError("not an RPC error"))