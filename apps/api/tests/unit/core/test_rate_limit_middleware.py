"""Rate limit token bucket 中间件测试，覆盖限流桶补充和请求隔离契约。"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.rate_limit import RateLimitMiddleware, RateLimitRule, TokenBucket


def test_token_bucket_allows_initial_burst() -> None:
    bucket = TokenBucket(capacity=3.0, refill_rate_per_sec=0.0, tokens=3.0)
    assert bucket.try_consume() is True
    assert bucket.try_consume() is True
    assert bucket.try_consume() is True
    assert bucket.try_consume() is False


def test_token_bucket_refills_over_time() -> None:
    import time

    bucket = TokenBucket(capacity=2.0, refill_rate_per_sec=10.0, tokens=0.0)
    assert bucket.try_consume() is False
    time.sleep(0.15)  # 至少 1.5 token 补充
    assert bucket.try_consume() is True


def _build_test_app(rules: list[RateLimitRule]) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware, rules=rules, enabled=True)

    @app.post("/api/test/limited")
    def limited() -> dict:
        return {"ok": True}

    @app.get("/api/test/limited")
    def limited_read() -> dict:
        return {"ok": True}

    @app.post("/api/test/free")
    def free() -> dict:
        return {"ok": True}

    return app


def test_post_exceeds_bucket_returns_429() -> None:
    rules = [RateLimitRule(path_prefix="/api/test/limited", capacity=2.0, refill_per_sec=0.0)]
    app = _build_test_app(rules)
    with TestClient(app) as client:
        # 不同 actor 共享桶？我们的实现是 (actor, prefix)，所以同一 actor 限制
        r1 = client.post("/api/test/limited", headers={"X-Actor-Id": "actor-1"})
        r2 = client.post("/api/test/limited", headers={"X-Actor-Id": "actor-1"})
        r3 = client.post("/api/test/limited", headers={"X-Actor-Id": "actor-1"})
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r3.status_code == 429
        body = r3.json()
        assert body["error"] == "RATE_LIMITED"
        assert "Retry-After" in r3.headers


def test_different_actors_have_separate_buckets() -> None:
    rules = [RateLimitRule(path_prefix="/api/test/limited", capacity=1.0, refill_per_sec=0.0)]
    app = _build_test_app(rules)
    with TestClient(app) as client:
        r1 = client.post("/api/test/limited", headers={"X-Actor-Id": "actor-A"})
        r2 = client.post("/api/test/limited", headers={"X-Actor-Id": "actor-B"})
        assert r1.status_code == 200
        assert r2.status_code == 200  # 不同 actor 不互相干扰


def test_get_requests_are_not_rate_limited() -> None:
    rules = [RateLimitRule(path_prefix="/api/test/limited", capacity=1.0, refill_per_sec=0.0)]
    app = _build_test_app(rules)
    with TestClient(app) as client:
        for _ in range(5):
            resp = client.get("/api/test/limited", headers={"X-Actor-Id": "x"})
            assert resp.status_code == 200


def test_unmatched_path_passes_through() -> None:
    rules = [RateLimitRule(path_prefix="/api/test/limited", capacity=1.0, refill_per_sec=0.0)]
    app = _build_test_app(rules)
    with TestClient(app) as client:
        for _ in range(5):
            resp = client.post("/api/test/free", headers={"X-Actor-Id": "x"})
            assert resp.status_code == 200
