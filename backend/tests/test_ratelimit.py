import pytest
from fastapi import HTTPException

from app.core.ratelimit import RateLimiter


class FakeClock:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def limiter(clock):
    return RateLimiter(clock=clock)


def test_allows_up_to_limit(limiter):
    for _ in range(3):
        limiter.check("ip:1", limit=3, window_sec=60)  # no exception


def test_over_limit_raises_429_with_retry_after(limiter, clock):
    for _ in range(3):
        limiter.check("ip:1", limit=3, window_sec=60)
    clock.t += 10
    with pytest.raises(HTTPException) as e:
        limiter.check("ip:1", limit=3, window_sec=60)
    assert e.value.status_code == 429
    # oldest hit expires 50 s from now
    assert e.value.headers["Retry-After"] == "50"


def test_retry_after_is_at_least_one(limiter, clock):
    limiter.check("k", limit=1, window_sec=60)
    clock.t += 59.9
    with pytest.raises(HTTPException) as e:
        limiter.check("k", limit=1, window_sec=60)
    assert int(e.value.headers["Retry-After"]) >= 1


def test_allows_again_after_window(limiter, clock):
    for _ in range(3):
        limiter.check("ip:1", limit=3, window_sec=60)
    clock.t += 60
    limiter.check("ip:1", limit=3, window_sec=60)  # oldest hits expired


def test_sliding_window_not_fixed(limiter, clock):
    limiter.check("k", limit=2, window_sec=60)  # t=1000
    clock.t += 30
    limiter.check("k", limit=2, window_sec=60)  # t=1030
    clock.t += 31  # t=1061: first hit gone, second still counts
    limiter.check("k", limit=2, window_sec=60)
    with pytest.raises(HTTPException):
        limiter.check("k", limit=2, window_sec=60)


def test_rejected_calls_do_not_extend_the_block(limiter, clock):
    limiter.check("k", limit=1, window_sec=60)
    for _ in range(5):
        clock.t += 10
        with pytest.raises(HTTPException):
            limiter.check("k", limit=1, window_sec=60)
    clock.t += 10  # 60 s after the only accepted hit
    limiter.check("k", limit=1, window_sec=60)


def test_keys_are_independent(limiter):
    limiter.check("a", limit=1, window_sec=60)
    limiter.check("b", limit=1, window_sec=60)
    with pytest.raises(HTTPException):
        limiter.check("a", limit=1, window_sec=60)


def test_expired_keys_are_dropped(limiter, clock):
    for i in range(100):
        limiter.check(f"ip:{i}", limit=5, window_sec=60)
    clock.t += 61
    limiter.check("fresh", limit=5, window_sec=60)
    limiter.prune()
    assert len(limiter) == 1


def test_memory_is_bounded(clock):
    limiter = RateLimiter(clock=clock, max_keys=10)
    for i in range(50):
        limiter.check(f"ip:{i}", limit=5, window_sec=60)
    assert len(limiter) <= 10


@pytest.mark.parametrize("limit,window", [(0, 60), (-1, 60), (1, 0)])
def test_bad_arguments_rejected(limiter, limit, window):
    with pytest.raises(ValueError):
        limiter.check("k", limit=limit, window_sec=window)
