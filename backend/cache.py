"""Redis caching for read-heavy API responses.

Pattern: cache-aside.
    data = cache.get_or_set("exams:student", builder_fn)
Writes call cache.invalidate("exams") so stale lists are never served for more
than one request. Every entry also has an expiry (CACHE_TIMEOUT seconds).

If Redis is not running (e.g. quick local testing) it falls back to an
in-process dictionary with the same expiry rules, so the app still works.
"""
import json
import time

try:
    import redis  # redis-py
except ImportError:  # pragma: no cover
    redis = None


class Cache:
    def __init__(self):
        self.client = None
        self.timeout = 120
        self._mem = {}
        self.backend = "memory"

    def init_app(self, app):
        self.timeout = app.config["CACHE_TIMEOUT"]
        if redis is not None and not app.config.get("TESTING"):
            try:
                client = redis.Redis.from_url(app.config["REDIS_URL"], socket_connect_timeout=1)
                client.ping()
                self.client, self.backend = client, "redis"
            except Exception:
                self.client = None
        app.logger.info("Cache backend: %s", self.backend)

    def get(self, key):
        if self.client:
            raw = self.client.get(key)
            return json.loads(raw) if raw else None
        item = self._mem.get(key)
        if item and item[0] > time.time():
            return json.loads(item[1])  # a fresh copy each time, like Redis
        self._mem.pop(key, None)
        return None

    def set(self, key, value, timeout=None):
        timeout = timeout or self.timeout
        if self.client:
            self.client.setex(key, timeout, json.dumps(value))
        else:
            self._mem[key] = (time.time() + timeout, json.dumps(value))

    def get_or_set(self, key, builder, timeout=None):
        value = self.get(key)
        if value is None:
            value = builder()
            self.set(key, value, timeout)
        return value

    def invalidate(self, *prefixes):
        for prefix in prefixes:
            if self.client:
                for k in self.client.scan_iter(f"{prefix}*"):
                    self.client.delete(k)
            else:
                for k in [k for k in self._mem if k.startswith(prefix)]:
                    del self._mem[k]


cache = Cache()
