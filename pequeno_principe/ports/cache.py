from collections.abc import Callable
from typing import Protocol


class Cache(Protocol):
    def get(self, key, default=None): ...

    def put(self, key, value): ...

    def remove_if(self, predicate: Callable): ...
