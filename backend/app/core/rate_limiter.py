import logging
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import settings

logger = logging.getLogger("sentinel.ratelimit")

try:
    import redis.asyncio as redis_async  # type: ignore[import-not-found]
    from redis.exceptions import AuthenticationError as RedisAuthenticationError  # type: ignore[import-not-found]
    _HAS_REDIS_CLIENT = True
except Exception:
    redis_async = None
    RedisAuthenticationError = ()  # type: ignore[assignment,misc]
    _HAS_REDIS_CLIENT = False

# Atomic sliding-window Lua script shared across all backend workers.
# Returns {allowed (0|1), remaining, reset_ms}.
_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, '-inf', now_ms - window_ms)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  local reset_ms = window_ms
  if oldest and #oldest >= 2 then
    reset_ms = math.max(0, tonumber(oldest[2]) + window_ms - now_ms)
  end
  redis.call('PEXPIRE', key, window_ms)
  return {0, 0, reset_ms}
end

redis.call('ZADD', key, now_ms, member)
redis.call('PEXPIRE', key, window_ms)
local remaining = math.max(0, limit - (count + 1))
return {1, remaining, window_ms}
"""


@dataclass
class _Window:
    hits: List[float] = field(default_factory=list)


class RateLimiter:
    """Sliding-window, in-memory rate limiter with bounded bucket memory.

    Serves single-worker development/testing and safe degraded fallback when
    Redis is temporarily unreachable and RATE_LIMIT_FAIL_CLOSED is false.
    """

    def __init__(self, max_buckets: int = 4096) -> None:
        self._buckets: Dict[str, _Window] = defaultdict(_Window)
        self._max_buckets = max(128, int(max_buckets))

    def _prune_buckets(self, now: float, window_seconds: float) -> None:
        cutoff = now - max(window_seconds, 60.0)
        expired_keys = [k for k, w in self._buckets.items() if not w.hits or w.hits[-1] <= cutoff]
        for k in expired_keys:
            self._buckets.pop(k, None)
        if len(self._buckets) >= self._max_buckets:
            # Evict least-recently-hit entries to bound worker memory under rotating IPs.
            overflow = len(self._buckets) - self._max_buckets + 1
            ordered = sorted(self._buckets.items(), key=lambda kv: kv[1].hits[-1] if kv[1].hits else 0.0)
            for k, _ in ordered[:overflow]:
                self._buckets.pop(k, None)

    def check(
        self,
        key: str,
        limit: int,
        window_seconds: float,
    ) -> Tuple[bool, int, float]:
        """Return (allowed, remaining, reset_in_seconds) for the given key."""
        now = time.monotonic()
        if key not in self._buckets and len(self._buckets) >= self._max_buckets:
            self._prune_buckets(now, window_seconds)
        window = self._buckets[key]
        cutoff = now - window_seconds
        window.hits = [t for t in window.hits if t > cutoff]
        remaining = max(0, limit - len(window.hits))
        if remaining <= 0:
            oldest = window.hits[0] if window.hits else now
            reset = max(0.0, oldest + window_seconds - now)
            return False, 0, reset
        window.hits.append(now)
        remaining = max(0, limit - len(window.hits))
        reset = window_seconds
        return True, remaining, reset

    def reset_key(self, key: str) -> None:
        self._buckets.pop(key, None)

    def clear(self) -> None:
        self._buckets.clear()


class DistributedRateLimiter:
    """Coordinates Redis-backed atomic sliding windows with explicit fallback/fail-closed policy.

    Never silently disables rate limiting when Redis is unavailable:
    - If RATE_LIMIT_FAIL_CLOSED is true, requests are rejected with HTTP 503.
    - Otherwise, requests fall back to the bounded in-memory RateLimiter and
      degraded state is surfaced on /health/ready and rate-limited logs.
    """

    def __init__(self, fallback: RateLimiter, redis_client: Any = None) -> None:
        self._fallback = fallback
        self._redis_client = redis_client
        self._redis_client_managed: bool = False
        self._script_sha: Optional[str] = None
        self._last_error: Optional[str] = None
        self._last_error_logged_at: float = 0.0
        self._last_secret_reload_at: float = 0.0
        self._degraded: bool = False
        self._fallback_hits: int = 0

    def set_redis_client(self, client: Any) -> None:
        self._redis_client = client
        self._redis_client_managed = False
        self._script_sha = None
        self._last_error = None
        self._degraded = False

    def _should_use_redis(self) -> bool:
        mode = (settings.RATE_LIMIT_BACKEND or "auto").lower()
        if mode == "memory":
            return False
        if mode == "redis":
            return True
        return bool(self._redis_client is not None or settings.REDIS_URL)

    def _get_or_init_redis_client(self) -> Any:
        if self._redis_client is not None:
            return self._redis_client
        try:
            redis_url = settings.resolved_redis_url()
        except Exception as exc:
            self._record_degraded(exc)
            return None
        if not redis_url or not _HAS_REDIS_CLIENT:
            return None
        timeout = max(0.2, float(settings.RATE_LIMIT_REDIS_TIMEOUT_SECONDS))
        self._redis_client = redis_async.from_url(
            redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=timeout,
            socket_timeout=timeout,
        )
        self._redis_client_managed = True
        return self._redis_client

    async def _reload_redis_client_for_rotation(self, failed_client: Any) -> Any:
        """Reloads Redis credentials from REDIS_PASSWORD_FILE once per cooldown after auth failure.

        Supports zero-downtime secret rotation without logging credential material or
        creating reconnect storms when credentials are genuinely misconfigured.
        """
        if not self._redis_client_managed or not settings.REDIS_PASSWORD_FILE or not _HAS_REDIS_CLIENT:
            return None
        now = time.monotonic()
        if self._last_secret_reload_at and (now - self._last_secret_reload_at) < 2.0:
            return None
        self._last_secret_reload_at = now
        try:
            redis_url = settings.resolved_redis_url()
        except Exception as exc:
            self._record_degraded(exc)
            return None
        if not redis_url:
            return None
        timeout = max(0.2, float(settings.RATE_LIMIT_REDIS_TIMEOUT_SECONDS))
        new_client = redis_async.from_url(
            redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=timeout,
            socket_timeout=timeout,
        )
        self._redis_client = new_client
        self._redis_client_managed = True
        self._script_sha = None
        logger.info("Reloaded Redis client credentials from REDIS_PASSWORD_FILE after authentication error.")
        aclose = getattr(failed_client, "aclose", None)
        if callable(aclose):
            try:
                await aclose()
            except Exception:
                pass
        return new_client

    def _record_degraded(self, exc: Exception) -> None:
        self._degraded = True
        self._last_error = type(exc).__name__
        now = time.monotonic()
        if now - self._last_error_logged_at >= 30.0:
            self._last_error_logged_at = now
            logger.warning(
                "Redis rate limiter unavailable (%s); fail_closed=%s.",
                self._last_error,
                bool(settings.RATE_LIMIT_FAIL_CLOSED),
            )

    async def check_async(
        self,
        key: str,
        limit: int,
        window_seconds: float,
    ) -> Tuple[bool, int, float, str, bool]:
        """Return (allowed, remaining, reset_seconds, backend_used, unavailable)."""
        if not self._should_use_redis():
            allowed, remaining, reset = self._fallback.check(key, limit, window_seconds)
            return allowed, remaining, reset, "memory", False

        client = self._get_or_init_redis_client()
        if client is None:
            reason = "redis_client_missing" if not _HAS_REDIS_CLIENT else "redis_url_missing"
            self._record_degraded(RuntimeError(reason))
            if settings.RATE_LIMIT_FAIL_CLOSED:
                return False, 0, 1.0, "redis_unavailable", True
            self._fallback_hits += 1
            allowed, remaining, reset = self._fallback.check(key, limit, window_seconds)
            return allowed, remaining, reset, "memory_fallback", False

        prefix = (settings.RATE_LIMIT_REDIS_KEY_PREFIX or "sentinel:rl").strip(":")
        redis_key = f"{prefix}:{key}"
        now_ms = int(time.time() * 1000)
        window_ms = max(1000, int(window_seconds * 1000))
        member = f"{now_ms}-{uuid.uuid4().hex[:10]}"
        try:
            try:
                res = await client.eval(
                    _SLIDING_WINDOW_LUA,
                    1,
                    redis_key,
                    str(now_ms),
                    str(window_ms),
                    str(int(limit)),
                    member,
                )
            except RedisAuthenticationError:
                reloaded = await self._reload_redis_client_for_rotation(client)
                if reloaded is None:
                    raise
                res = await reloaded.eval(
                    _SLIDING_WINDOW_LUA,
                    1,
                    redis_key,
                    str(now_ms),
                    str(window_ms),
                    str(int(limit)),
                    member,
                )
            allowed_flag, remaining_val, reset_ms = int(res[0]), int(res[1]), int(res[2])
            self._degraded = False
            self._last_error = None
            return bool(allowed_flag), max(0, remaining_val), max(0.0, reset_ms / 1000.0), "redis", False
        except Exception as exc:
            self._record_degraded(exc)
            if settings.RATE_LIMIT_FAIL_CLOSED:
                return False, 0, 1.0, "redis_unavailable", True
            self._fallback_hits += 1
            allowed, remaining, reset = self._fallback.check(key, limit, window_seconds)
            return allowed, remaining, reset, "memory_fallback", False

    async def get_health(self) -> Dict[str, Any]:
        mode = (settings.RATE_LIMIT_BACKEND or "auto").lower()
        redis_configured = bool(settings.REDIS_URL or self._redis_client is not None)
        status_label = "HEALTHY"
        redis_reachable: Optional[bool] = None

        if self._should_use_redis():
            client = self._get_or_init_redis_client()
            if client is None:
                redis_reachable = False
                status_label = "DEGRADED"
            else:
                try:
                    try:
                        await client.ping()
                    except RedisAuthenticationError:
                        reloaded = await self._reload_redis_client_for_rotation(client)
                        if reloaded is None:
                            raise
                        await reloaded.ping()
                    redis_reachable = True
                    self._degraded = False
                except Exception as exc:
                    redis_reachable = False
                    self._record_degraded(exc)
                    status_label = "DEGRADED"
        elif mode == "memory":
            status_label = "HEALTHY"

        return {
            "status": status_label,
            "configured_mode": mode,
            "redis_client_installed": _HAS_REDIS_CLIENT,
            "redis_configured": redis_configured,
            "redis_reachable": redis_reachable,
            "fail_closed": bool(settings.RATE_LIMIT_FAIL_CLOSED),
            "degraded_fallback_active": self._degraded,
            "fallback_request_count": self._fallback_hits,
            "active_memory_buckets": len(self._fallback._buckets),
            "last_error_type": self._last_error,
        }


# Shared singletons for the process (tests clear rate_limiter._buckets directly).
rate_limiter = RateLimiter()
distributed_rate_limiter = DistributedRateLimiter(rate_limiter)


def _client_ip_from_request(request: Request) -> Optional[str]:
    """Resolve the client IP, honouring X-Forwarded-For only from trusted proxies.

    Mirrors app.api.deps.get_client_ip so rate limiting uses the same trust
    boundary and cannot be bypassed by spoofed X-Forwarded-For headers.
    """
    client_host = request.client.host if request.client else None
    trusted = set(settings.TRUSTED_PROXY_IPS or [])
    if client_host and client_host in trusted:
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()
    return client_host


RATE_LIMIT_POLICIES: List[Tuple[str, int, float]] = [
    # (path_prefix, limit, window_seconds)
    ("/api/v1/auth/login", 10, 60.0),
    ("/api/v1/auth/verify-email-otp", 15, 60.0),
    ("/api/v1/auth/resend-email-otp", 5, 60.0),
    ("/api/v1/auth/verify-mfa", 10, 60.0),
    ("/api/v1/auth/register", 5, 60.0),
    ("/api/v1/auth/signup", 5, 60.0),
    ("/api/v1/auth/forgot-password", 5, 60.0),
    ("/api/v1/auth/reset-password", 10, 60.0),
    ("/api/v1/auth/refresh", 15, 60.0),
    ("/api/v1/auth/logout", 15, 60.0),
    ("/api/v1/auth/mfa/", 8, 60.0),
    ("/api/v1/auth/", 30, 60.0),
    ("/api/", 240, 60.0),
]


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Applies per-IP sliding-window rate limits (Redis when enabled, bounded memory otherwise).

    Exempts health, readiness, and docs endpoints. Returns HTTP 429 with
    X-RateLimit-* headers when exceeded, or HTTP 503 when fail-closed and Redis is down.
    """

    EXEMPT_PATHS = {"/health", "/health/ready", "/docs", "/redoc", "/openapi.json", "/"}

    def __init__(self, app: Callable) -> None:
        super().__init__(app)

    def _policy_for_path(self, path: str) -> Optional[Tuple[str, int, float]]:
        matched: Optional[Tuple[str, int, float]] = None
        for prefix, limit, window in RATE_LIMIT_POLICIES:
            if path.startswith(prefix):
                if matched is None or len(prefix) > len(matched[0]):
                    matched = (prefix, limit, window)
        return matched

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if request.method.upper() == "OPTIONS":
            return await call_next(request)

        path = request.url.path
        if path in self.EXEMPT_PATHS:
            return await call_next(request)

        policy = self._policy_for_path(path)
        if policy is None:
            return await call_next(request)

        matched_prefix, limit, window_seconds = policy
        ip = _client_ip_from_request(request) or "unknown"
        # Key by matched policy prefix so endpoints sharing numeric limits keep independent quotas.
        policy_key = f"rl:ip:{ip}:{matched_prefix}:{limit}:{int(window_seconds)}"

        allowed, remaining, reset, backend_used, unavailable = await distributed_rate_limiter.check_async(
            policy_key, limit, window_seconds
        )
        if unavailable:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"detail": "Rate limiting service temporarily unavailable. Please retry shortly."},
                headers={"Retry-After": "1", "X-RateLimit-Backend": backend_used},
            )
        if not allowed:
            return self._rate_limited_response(limit, reset, backend_used)

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Reset"] = str(int(reset))
        response.headers["X-RateLimit-Backend"] = backend_used
        return response

    @staticmethod
    def _rate_limited_response(limit: int, reset: float, backend_used: str) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={
                "detail": "Too many requests. Please try again later.",
                "retry_after_seconds": int(reset) + 1,
            },
            headers={
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(int(reset)),
                "Retry-After": str(int(reset) + 1),
                "X-RateLimit-Backend": backend_used,
            },
        )
