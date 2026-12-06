"""Shared Redis client."""

from redis.asyncio import Redis

from app.core.config import get_settings

_client: Redis | None = None


def get_redis() -> Redis:
    global _client
    if _client is None:
        _client = Redis.from_url(get_settings().redis_url, decode_responses=True,
                                 socket_connect_timeout=2, socket_timeout=2, health_check_interval=30)
    return _client


def blocking_redis(block_ms: int) -> Redis:
    """A dedicated client for blocking reads (XREADGROUP BLOCK).

    The shared client fails fast (2 s socket timeout) for request handling; a
    blocking read waits longer than that by design, so it needs its own
    connection whose timeout exceeds the block time.
    """
    return Redis.from_url(get_settings().redis_url, decode_responses=True,
                          socket_connect_timeout=2, socket_timeout=block_ms / 1000 + 5,
                          health_check_interval=30)


async def close_redis() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
    _client = None
