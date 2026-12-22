"""缓存层：Redis 可选，未启用或连接失败时自动降级为进程内缓存。"""

from __future__ import annotations

import json
import time
from contextlib import suppress
from typing import Any

from app.config import settings

try:
    import redis as redis_lib
except ImportError:
    redis_lib = None


class Cache:
    def __init__(self) -> None:
        self._memory: dict[str, tuple[float, str]] = {}
        self._client = None
        if settings.use_redis and redis_lib:
            try:
                self._client = redis_lib.from_url(settings.redis_url, socket_connect_timeout=2)
                self._client.ping()
            except Exception as exc:
                print(f"[Cache] Redis 不可用，已降级为内存缓存：{exc}")
                self._client = None

    @property
    def backend(self) -> str:
        return "redis" if self._client else "memory"

    def set(self, key: str, value: Any, ttl: int = 3600) -> None:
        raw = json.dumps(value, ensure_ascii=False, default=str)
        if self._client:
            try:
                self._client.setex(key, ttl, raw)
                return
            except Exception:
                pass
        self._memory[key] = (time.time() + ttl, raw)

    def get(self, key: str) -> Any | None:
        raw: str | None = None
        if self._client:
            try:
                value = self._client.get(key)
                raw = value.decode("utf-8") if value else None
            except Exception:
                raw = None
        if raw is None:
            item = self._memory.get(key)
            if item and item[0] > time.time():
                raw = item[1]
            elif item:
                self._memory.pop(key, None)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except Exception:
            return None

    def delete(self, key: str) -> None:
        if self._client:
            with suppress(Exception):  # Redis 删除失败不影响本地缓存清理
                self._client.delete(key)
        self._memory.pop(key, None)


cache = Cache()
