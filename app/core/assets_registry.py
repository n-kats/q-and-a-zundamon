from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, Field


class AssetRegistryItem(BaseModel):
    name: str = Field(min_length=1)
    path: str = Field(min_length=1)
    url: str = Field(min_length=1)
    license: str = ""
    note: str = ""
    generate_command: str | None = None


AssetRegistry = dict[str, list[AssetRegistryItem]]


def load_assets_registry(path: str | Path) -> AssetRegistry:
    p = Path(path)
    if not p.exists():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("assets registry must be an object at top-level")

    out: AssetRegistry = {}
    for creator, items in data.items():
        if not isinstance(creator, str) or not creator.strip():
            raise ValueError("assets registry keys (creator) must be non-empty strings")
        if not isinstance(items, list):
            raise ValueError(f"assets registry[{creator!r}] must be a list")
        out[creator] = [AssetRegistryItem.model_validate(item) for item in items]
    return out


def index_assets_registry_by_name(registry: AssetRegistry) -> dict[str, tuple[str, AssetRegistryItem]]:
    by_name: dict[str, tuple[str, AssetRegistryItem]] = {}
    for creator, items in registry.items():
        for item in items:
            by_name[item.name] = (creator, item)
    return by_name


_ASSET_MACRO_RE = re.compile(r"""\\Asset\{([^}]+)\}""")


def find_asset_macro_names(body_tex: str) -> set[str]:
    names: set[str] = set()
    for m in _ASSET_MACRO_RE.finditer(body_tex or ""):
        name = (m.group(1) or "").strip()
        if name:
            names.add(name)
    return names
