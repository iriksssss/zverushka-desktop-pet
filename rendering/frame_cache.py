# -*- coding: utf-8 -*-
"""Ограниченный LRU-кэш готовых процедурных кадров."""
from collections import OrderedDict


class FrameCache:
    def __init__(self, capacity=128):
        self.capacity = max(8, int(capacity))
        self._items = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key):
        value = self._items.get(key)
        if value is None:
            self.misses += 1
            return None
        self._items.move_to_end(key)
        self.hits += 1
        return value.copy()

    def put(self, key, value):
        self._items[key] = value.copy()
        self._items.move_to_end(key)
        while len(self._items) > self.capacity:
            self._items.popitem(last=False)

    def clear(self):
        self._items.clear()
        self.hits = 0
        self.misses = 0

    def __len__(self):
        return len(self._items)
