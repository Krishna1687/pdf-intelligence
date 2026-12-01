"""Bounded in-memory caches. No PDF text or questions are written to logs/disk."""
from collections import OrderedDict
from copy import deepcopy
from threading import RLock
from time import monotonic
import json


class BoundedCache:
    def __init__(self, entries=64, bytes_limit=4 * 1024 * 1024, ttl=300):
        self.entries, self.bytes_limit, self.ttl = entries, bytes_limit, ttl
        self.data = OrderedDict()
        self.bytes = 0
        self.lock = RLock()

    def get(self, key):
        with self.lock:
            item = self.data.pop(key, None)
            if item is None:
                return None
            value, size, expires = item
            if expires < monotonic():
                self.bytes -= size
                return None
            self.data[key] = item
            return deepcopy(value)

    def put(self, key, value):
        size = len(json.dumps(value, ensure_ascii=False).encode('utf-8')) + len(repr(key).encode('utf-8'))
        if size > self.bytes_limit:
            return
        with self.lock:
            old = self.data.pop(key, None)
            if old:
                self.bytes -= old[1]
            self.data[key] = (deepcopy(value), size, monotonic() + self.ttl)
            self.bytes += size
            while len(self.data) > self.entries or self.bytes > self.bytes_limit:
                _, removed = self.data.popitem(last=False)
                self.bytes -= removed[1]

    def clear(self):
        with self.lock:
            self.data.clear()
            self.bytes = 0


embeddings = BoundedCache(128, 4 * 1024 * 1024)
retrieval = BoundedCache(64, 2 * 1024 * 1024)
metadata = BoundedCache(32, 4 * 1024 * 1024)
extractions = BoundedCache(64, 2 * 1024 * 1024)
learning = BoundedCache(24, 8 * 1024 * 1024, ttl=900)
semantic_learning = BoundedCache(16, 8 * 1024 * 1024, ttl=900)
quiz_banks = BoundedCache(16, 8 * 1024 * 1024, ttl=900)
_revision = 0
_revision_lock = RLock()


def revision():
    with _revision_lock:
        return _revision


def invalidate():
    global _revision
    with _revision_lock:
        _revision += 1
        for cache in (embeddings, retrieval, metadata, extractions, learning, semantic_learning, quiz_banks):
            cache.clear()
