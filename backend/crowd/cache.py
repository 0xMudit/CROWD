"""Small Redis-backed JSON cache with safe fallback.

Caching is used for advisory ML responses and other low-risk computed values.
It must never be used for authorization, bid acceptance, settlement, or payment state.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from crowd.config import settings

logger = logging.getLogger(__name__)
_client = None
_unavailable = False


def _client_or_none():
    global _client, _unavailable
    if _unavailable or not settings.redis_url:
        return None
    if _client is not None:
        return _client
    try:
        import redis

        _client = redis.Redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=0.2,
            socket_timeout=0.2,
        )
        _client.ping()
        return _client
    except Exception:  # noqa: BLE001 - cache is optional and must never break requests
        _unavailable = True
        logger.info("Redis cache unavailable; continuing without cache")
        return None


def cache_get_json(key: str) -> Any | None:
    client = _client_or_none()
    if client is None:
        return None
    try:
        value = client.get(key)
        return json.loads(value) if value else None
    except Exception:
        logger.debug("Redis cache get failed", exc_info=True)
        return None


def cache_set_json(key: str, value: Any, ttl_seconds: int | None = None) -> None:
    client = _client_or_none()
    if client is None:
        return
    try:
        client.setex(
            key,
            ttl_seconds or settings.ml_cache_ttl_seconds,
            json.dumps(value, separators=(",", ":"), default=str),
        )
    except Exception:
        logger.debug("Redis cache set failed", exc_info=True)


def cache_delete(key: str) -> None:
    client = _client_or_none()
    if client is None:
        return
    try:
        client.delete(key)
    except Exception:
        logger.debug("Redis cache delete failed", exc_info=True)
