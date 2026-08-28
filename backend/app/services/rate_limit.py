"""Login rate limiting with Redis-backed fixed window"""
import hashlib
import logging
from redis.asyncio import Redis

logger = logging.getLogger(__name__)

# Constants
MAX_ATTEMPTS = 10
WINDOW_SECONDS = 60


class RateLimitExceeded(Exception):
    """Raised when rate limit is exceeded"""

    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__(f"Rate limit exceeded, retry after {retry_after} seconds")


async def check_login_rate_limit(email: str, redis: Redis) -> None:
    """
    Check login rate limit for normalized email.

    Raises RateLimitExceeded with retry_after if limit exceeded.
    Fails open (returns without raising) on Redis errors.
    """
    # Normalize and hash email
    normalized = email.strip().lower()
    email_hash = hashlib.sha256(normalized.encode()).hexdigest()
    key = f"ratelimit:login:{email_hash}"

    try:
        # Increment counter
        count = await redis.incr(key)

        # Check and repair TTL if missing
        ttl = await redis.ttl(key)
        if ttl < 0:
            await redis.expire(key, WINDOW_SECONDS)
            ttl = WINDOW_SECONDS

        # Check if limit exceeded
        if count > MAX_ATTEMPTS:
            retry_after = ttl if ttl > 0 else WINDOW_SECONDS
            raise RateLimitExceeded(retry_after)

    except RateLimitExceeded:
        # Re-raise our own exception (not a Redis failure)
        raise
    except Exception:
        # Redis failure: log warning and fail open
        logger.warning("Login rate limiter degraded, allowing authentication to proceed")
        return
