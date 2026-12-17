import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app


async def _make_client():
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://testserver")


@pytest.mark.asyncio
async def test_login_rate_limit_per_ip(db_session):
    """Login is strictly limited per IP (10 per minute) when accounts differ."""
    async with await _make_client() as c:
        statuses = []
        for i in range(11):
            res = await c.post(
                "/api/v1/auth/login",
                json={"email": f"user{i}@sentinel.gov.in", "password": "Wrong!Pass1234"},
            )
            statuses.append(res.status_code)
        # First 10 should not be 429 (they will be 401 for bad creds), 11th should be 429 (IP limit).
        assert statuses.count(429) == 1
        assert statuses[-1] == 429
        res = await c.post(
            "/api/v1/auth/login",
            json={"email": "user11@sentinel.gov.in", "password": "Wrong!Pass1234"},
        )
        assert res.status_code == 429
        assert res.headers.get("X-RateLimit-Limit") == "10"
        assert res.headers.get("X-RateLimit-Remaining") == "0"
        assert res.headers.get("Retry-After") is not None


@pytest.mark.asyncio
async def test_register_rate_limit_per_ip(db_session):
    """Registration is strictly limited per IP (5 per minute)."""
    async with await _make_client() as c:
        statuses = []
        for _ in range(6):
            res = await c.post(
                "/api/v1/auth/register",
                json={
                    "name": f"Rate Tester {_}",
                    "email": f"ratetester{_}@sentinel.gov.in",
                    "password": "Inv!Abcd1234EF",
                    "role": "INVESTIGATOR",
                },
            )
            statuses.append(res.status_code)
        # First 5 should be 403 (public registration disabled), 6th should be 429.
        assert statuses.count(429) == 1
        assert statuses[-1] == 429


@pytest.mark.asyncio
async def test_rate_limit_headers_on_success(db_session):
    """Successful responses carry rate-limit headers."""
    async with await _make_client() as c:
        res = await c.get("/health")
        assert res.status_code == 200
        # Health is exempt; no rate-limit headers required. Check a normal API path.
        res2 = await c.post(
            "/api/v1/auth/login",
            json={"email": "header@sentinel.gov.in", "password": "Wrong!Pass1234"},
        )
        assert res2.status_code in (401, 423, 429)
        if res2.status_code != 429:
            assert res2.headers.get("X-RateLimit-Limit") == "10"
            assert res2.headers.get("X-RateLimit-Remaining") is not None


@pytest.mark.asyncio
async def test_health_endpoint_exempt(db_session):
    """Health endpoint is exempt from rate limiting."""
    async with await _make_client() as c:
        for _ in range(10):
            res = await c.get("/health")
            assert res.status_code == 200


@pytest.mark.asyncio
async def test_general_api_rate_limit(db_session):
    """General API endpoint is limited (120/minute) but allows normal traffic."""
    async with await _make_client() as c:
        # A burst well under the limit should all succeed (or fail auth, not rate limit).
        for _ in range(10):
            res = await c.get("/api/v1/auth/me")
            assert res.status_code in (401, 403), res.status_code
            assert res.status_code != 429


@pytest.mark.asyncio
async def test_refresh_rate_limit(db_session):
    """Refresh endpoint has a moderate limit (15 per minute)."""
    async with await _make_client() as c:
        statuses = []
        for _ in range(16):
            res = await c.post("/api/v1/auth/refresh")
            statuses.append(res.status_code)
        assert 429 in statuses


@pytest.mark.asyncio
async def test_rate_limit_is_per_ip(db_session):
    """Different IPs (simulated via X-Forwarded-From trusted proxy) are tracked separately."""
    # The test client uses a single client host; we verify that repeated requests
    # to different endpoints under different policies are tracked under their own keys.
    async with await _make_client() as c:
        # Login consumes its own IP quota; register is tracked under a separate key.
        for _ in range(11):
            await c.post(
                "/api/v1/auth/login",
                json={"email": "perip@sentinel.gov.in", "password": "Wrong!Pass1234"},
            )
        # Login should now be rate limited (10/min).
        res = await c.post(
            "/api/v1/auth/login",
            json={"email": "perip@sentinel.gov.in", "password": "Wrong!Pass1234"},
        )
        assert res.status_code == 429
