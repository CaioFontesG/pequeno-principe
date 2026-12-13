import time
from collections import OrderedDict


class TtlCache:
    def __init__(self, ttl, maxsize=256, clock=time.monotonic):
        if ttl <= 0 or maxsize <= 0:
            raise ValueError("Cache inválido")
        self.ttl, self.maxsize, self.clock = ttl, maxsize, clock
        self._items = OrderedDict()

    def __len__(self):
        return len(self._items)

    def get(self, key, default=None):
        item = self._items.get(key)
        if item is None:
            return default
        expires, value = item
        if expires <= self.clock():
            del self._items[key]
            return default
        self._items.move_to_end(key)
        return value

    def put(self, key, value):
        self._items[key] = (self.clock() + self.ttl, value)
        self._items.move_to_end(key)
        while len(self._items) > self.maxsize:
            self._items.popitem(last=False)

    def remove_if(self, predicate):
        for key in list(self._items):
            if predicate(key):
                del self._items[key]
