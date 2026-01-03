from __future__ import annotations

from ..core.assets_registry import AssetRegistry, index_assets_registry_by_name
from ..domain.models import Scene
from .tex_slides import tex_escape


def build_asset_credit_scenes(*, used_asset_names: set[str], registry: AssetRegistry) -> list[Scene]:
    if not used_asset_names:
        return []

    by_name = index_assets_registry_by_name(registry)
    unknown: list[str] = []

    creator_order = list(registry.keys())
    lines_by_creator: dict[str, list[str]] = {creator: [] for creator in creator_order}

    for name in sorted(used_asset_names):
        hit = by_name.get(name)
        if hit is None:
            unknown.append(name)
            continue
        creator, item = hit
        label = tex_escape(item.name)
        url = tex_escape(item.url)
        license_text = tex_escape(item.license).strip()
        note = tex_escape(item.note).strip()
        extra: list[str] = []
        if license_text:
            extra.append(f"ライセンス: {license_text}")
        if note:
            extra.append(note)
        suffix = (r"\quad " + r" / ".join(extra)) if extra else ""
        lines_by_creator.setdefault(creator, []).append(rf"{label}（\url{{{url}}}）{suffix}")

    scenes: list[Scene] = []
    for creator in creator_order:
        lines = lines_by_creator.get(creator) or []
        if not lines:
            continue
        creator_tex = tex_escape(creator)
        items_tex = "\n".join([rf"\item {line}" for line in lines]) or r"\item （なし）"
        body_tex = "\n".join(
            [
                r"\centering {\LARGE 素材クレジット}\par\bigskip",
                rf"{{\Large {creator_tex}}}\par\bigskip",
                r"\raggedright",
                r"\begin{itemize}",
                items_tex,
                r"\end{itemize}",
            ]
        )
        scenes.append(
            Scene(
                id=f"credits_{len(scenes) + 1}",
                speaker="zundamon",
                dialogue="素材のクレジットなのだ。",
                body_tex=body_tex,
            )
        )

    if unknown:
        items_tex = "\n".join([rf"\item {tex_escape(n)}" for n in unknown])
        body_tex = "\n".join(
            [
                r"\centering {\LARGE 素材クレジット}\par\bigskip",
                r"{\Large （未登録）}\par\bigskip",
                r"\raggedright",
                r"\begin{itemize}",
                items_tex,
                r"\end{itemize}",
            ]
        )
        scenes.append(
            Scene(
                id=f"credits_{len(scenes) + 1}",
                speaker="zundamon",
                dialogue="素材のクレジットなのだ。",
                body_tex=body_tex,
            )
        )
    return scenes
