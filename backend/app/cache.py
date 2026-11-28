"""Response cache: the same question within the TTL returns the stored answer instead of a new LLM call."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any


def make_key(*parts: Any) -> str:
    blob = json.dumps(parts, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()


class ResponseCache:
    def __init__(self, ttl_s: int, path: Path | None = None, clock=time.time) -> None:
        self._ttl = ttl_s
        self._path = path
        self._clock = clock
        self._data: dict[str, tuple[float, Any]] = {}
        if path and path.exists():
            try:
                self._data = {k: (v[0], v[1]) for k, v in json.loads(path.read_text()).items()}
            except (ValueError, TypeError):
                self._data = {}

    def get(self, key: str) -> Any | None:
        hit = self._data.get(key)
        if not hit:
            return None
        stored_at, value = hit
        if self._clock() - stored_at > self._ttl:
            self._data.pop(key, None)
            return None
        return value

    def set(self, key: str, value: Any) -> None:
        self._data[key] = (self._clock(), value)
        self._prune()
        if self._path:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(self._data, default=str))

    def _prune(self) -> None:
        now = self._clock()
        for k in [k for k, (ts, _) in self._data.items() if now - ts > self._ttl]:
            del self._data[k]
