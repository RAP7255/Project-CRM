import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.rate_limit import SlidingWindowLimiter


def test_limiter_allows_up_to_the_limit_then_blocks():
    limiter = SlidingWindowLimiter()
    for _ in range(3):
        allowed, retry_after, used = limiter.check("auth:test", 3, 60)
        assert allowed is True
        assert retry_after == 0
    assert used == 3

    allowed, retry_after, used = limiter.check("auth:test", 3, 60)
    assert allowed is False
    assert used == 3
    assert 0 < retry_after <= 60


def test_limiter_isolates_buckets_and_client_keys():
    limiter = SlidingWindowLimiter()
    assert limiter.check("auth:one", 1, 60)[0] is True
    assert limiter.check("auth:one", 1, 60)[0] is False
    # A different key and a different bucket remain available.
    assert limiter.check("auth:two", 1, 60)[0] is True
    assert limiter.check("api:one", 1, 60)[0] is True


def test_limiter_window_slides(monkeypatch):
    import app.core.rate_limit as module

    clock = {"now": 1000.0}
    monkeypatch.setattr(module.time, "monotonic", lambda: clock["now"])

    limiter = SlidingWindowLimiter()
    assert limiter.check("api:window", 2, 10)[0] is True
    assert limiter.check("api:window", 2, 10)[0] is True
    assert limiter.check("api:window", 2, 10)[0] is False

    clock["now"] += 11
    assert limiter.check("api:window", 2, 10)[0] is True
