"""Redis-backed rate limiter for login endpoint protection."""

import logging

import redis.asyncio as aioredis
from fastapi import HTTPException, Request, status

from app.config import settings

logger = logging.getLogger(__name__)


class RateLimiter:
    """Fixed-window rate limiter backed by Redis.

    Tracks request counts per IP using Redis INCR with TTL.
    Fails open (allows request) if Redis is unavailable.
    """

    def __init__(
        self,
        redis_url: str,
        max_requests: int,
        window_seconds: int,
        prefix: str = "rate_limit:login",
    ):
        self.redis_url = redis_url
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.prefix = prefix
        self._redis: aioredis.Redis | None = None

    async def _get_redis(self) -> aioredis.Redis:
        """Get or create Redis connection."""
        if self._redis is None:
            self._redis = aioredis.from_url(
                self.redis_url, decode_responses=True
            )
        return self._redis

    def _get_key(self, ip: str) -> str:
        """Build Redis key for the given IP."""
        return f"{self.prefix}:{ip}"

    async def is_allowed(self, ip: str) -> tuple[bool, int]:
        """Check if a request from this IP is within the rate limit.

        Args:
            ip: Client IP address.

        Returns:
            Tuple of (is_allowed, seconds_until_window_expires).
        """
        try:
            redis = await self._get_redis()
            key = self._get_key(ip)

            # Increment counter
            count = await redis.incr(key)

            # Set TTL on first request in window
            if count == 1:
                await redis.expire(key, self.window_seconds)

            # Get TTL for Retry-After header
            ttl = await redis.ttl(key)
            if ttl < 0:
                ttl = self.window_seconds

            return count <= self.max_requests, ttl

        except Exception as e:
            # Fail open: if Redis is unavailable, allow the request
            logger.warning(
                "Rate limiter Redis error (failing open): %s", str(e)
            )
            return True, 0

    async def close(self) -> None:
        """Close Redis connection."""
        if self._redis:
            await self._redis.close()
            self._redis = None


# Global rate limiter instance
_rate_limiter: RateLimiter | None = None


def get_rate_limiter() -> RateLimiter:
    """Get or create the global rate limiter instance."""
    global _rate_limiter
    if _rate_limiter is None:
        _rate_limiter = RateLimiter(
            redis_url=settings.redis_url,
            max_requests=settings.login_rate_limit_max,
            window_seconds=settings.login_rate_limit_window_minutes * 60,
        )
    return _rate_limiter


def get_client_ip(request: Request) -> str:
    """Extract client IP from request, considering X-Forwarded-For."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def check_login_rate_limit(request: Request) -> None:
    """FastAPI dependency that enforces rate limiting on the login endpoint.

    Raises HTTPException 429 if the rate limit is exceeded.
    """
    limiter = get_rate_limiter()
    ip = get_client_ip(request)

    allowed, retry_after = await limiter.is_allowed(ip)

    if not allowed:
        logger.warning(
            "SECURITY: Rate limit exceeded | ip=%s | endpoint=%s",
            ip,
            request.url.path,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
