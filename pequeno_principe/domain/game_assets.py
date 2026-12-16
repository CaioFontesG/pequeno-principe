from dataclasses import dataclass


@dataclass(frozen=True)
class AssetKey:
    """Chave de asset: `lol_champion` ou `tft_unit` (character_id/apiName)."""

    kind: str
    id: str
