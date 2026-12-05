"""Rate limits shared by every API worker (Redis fixed window per minute).

Used on endpoints reachable without a session (sign-in, second factor, invitations, password reset).
If Redis is unavailable the request is allowed and the degradation is logged: the per-account
lockout in PostgreSQL still protects passwords, and sign-in must keep working without Redis
(docs/RELIABILITY.md, *Platform services*).
"""

import time

from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.errors import TooManyRequests
from app.core.logging import emit
from app.core.redis import get_redis

WINDOW_SECONDS = 60


async def hit(bucket: str, key: str, limit: int) -> None:
    if limit <= 0:
        return
    window = int(time.time() // WINDOW_SECONDS)
    redis_key = f"rl:{bucket}:{key}:{window}"
    try:
        r = get_redis()
        async with r.pipeline(transaction=True) as pipe:
            pipe.incr(redis_key)
            pipe.expire(redis_key, WINDOW_SECONDS + 5)
            count, _ = await pipe.execute()
    except RedisError as exc:
        emit("system.ratelimit.degraded", bucket=bucket, **{"error.type": type(exc).__name__})
        return
    if count > limit:
        raise TooManyRequests(retry_after=WINDOW_SECONDS - int(time.time()) % WINDOW_SECONDS + 1)


async def auth_limit(client_ip: str) -> None:
    await hit("auth", client_ip, get_settings().auth_rate_per_minute)
