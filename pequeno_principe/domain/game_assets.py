from dataclasses import dataclass


@dataclass(frozen=True)
class AssetKey:
    kind: str
    id: str
