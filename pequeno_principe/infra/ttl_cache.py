import time
from collections import OrderedDict


class TtlCache:
    def __init__(self, ttl, maxsize=256, clock=time.monotonic):
        if ttl <= 0 or maxsize <= 0:
            raise ValueError("Cache inválido")
        self.ttl, self.maxsize, self.clock = ttl, maxsize, clock
        self._items = OrderedDict()

    def get(self, key):
        item = self._items.get(key)
        if item is None:
            return None
        expires, value = item
        if expires <= self.clock():
            del self._items[key]
            return None
        self._items.move_to_end(key)
        return value

    def put(self, key, value):
        self._items[key] = (self.clock() + self.ttl, value)
        self._items.move_to_end(key)
        while len(self._items) > self.maxsize:
            self._items.popitem(last=False)
