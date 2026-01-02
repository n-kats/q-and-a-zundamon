from __future__ import annotations

import argparse
import json
import shlex
from pathlib import Path

from PIL import Image

def _is_group(layer: object) -> bool:
    is_group = getattr(layer, "is_group", None)
    if callable(is_group):
        try:
            return bool(is_group())
        except Exception:
            return False
    return False


def iter_psd_layers_with_paths(root_layers: object) -> list[tuple[str, object]]:
    out: list[tuple[str, object]] = []

    def walk(layers: object, prefix: str) -> None:
        for layer in layers:  # type: ignore[assignment]
            name = str(getattr(layer, "name", ""))
            path = f"{prefix}/{name}" if prefix else name
            out.append((path, layer))
            if _is_group(layer):
                walk(layer, path)

    walk(root_layers, "")
    return out


def compute_effective_visibility(root_layers: object) -> dict[str, bool]:
    items = iter_psd_layers_with_paths(root_layers)
    eff: dict[str, bool] = {}
    for path, layer in items:
        visible = bool(getattr(layer, "visible", True))
        parent = "" if "/" not in path else path.rsplit("/", 1)[0]
        parent_visible = True if not parent else bool(eff.get(parent, True))
        eff[path] = visible and parent_visible
    return eff


def select_psd_layers(root_layers: object, selectors: list[str], *, allow_name_match: bool = True) -> list[tuple[str, object]]:
    layers = iter_psd_layers_with_paths(root_layers)
    by_path: dict[str, object] = {p: l for p, l in layers}

    selected: list[tuple[str, object]] = []
    for sel in selectors:
        if sel in by_path:
            selected.append((sel, by_path[sel]))
            continue

        if not allow_name_match:
            raise ValueError(f'layer not found: "{sel}" (use --list-layers)')

        if "/" in sel:
            raise ValueError(f'layer not found: "{sel}" (use --list-layers)')

        matches = [(p, l) for p, l in layers if str(getattr(l, "name", "")) == sel]
        if not matches:
            raise ValueError(f'layer not found: "{sel}" (use --list-layers)')
        if len(matches) > 1:
            paths = ", ".join(p for p, _l in matches[:10])
            more = "" if len(matches) <= 10 else f" (+{len(matches) - 10} more)"
            raise ValueError(f'layer name is ambiguous: "{sel}" matches {paths}{more} (use full path)')
        selected.append(matches[0])

    return selected


def bbox_to_tuple(bbox: object) -> tuple[int, int, int, int] | None:
    if bbox is None:
        return None
    if all(hasattr(bbox, k) for k in ("x1", "y1", "x2", "y2")):
        return (int(getattr(bbox, "x1")), int(getattr(bbox, "y1")), int(getattr(bbox, "x2")), int(getattr(bbox, "y2")))
    try:
        xs = list(bbox)  # type: ignore[arg-type]
    except Exception:
        return None
    if len(xs) != 4:
        return None
    try:
        return (int(xs[0]), int(xs[1]), int(xs[2]), int(xs[3]))
    except Exception:
        return None


def parse_index_selection(expr: str, *, max_index: int) -> list[int]:
    expr = expr.strip()
    if not expr:
        return []

    parts = [p.strip() for p in expr.split(",") if p.strip()]
    out: set[int] = set()
    for part in parts:
        if "-" in part:
            a_str, b_str = [x.strip() for x in part.split("-", 1)]
            a = int(a_str)
            b = int(b_str)
            lo = min(a, b)
            hi = max(a, b)
            for i in range(lo, hi + 1):
                if i < 1 or i > max_index:
                    raise ValueError(f"index out of range: {i}")
                out.add(i)
        else:
            i = int(part)
            if i < 1 or i > max_index:
                raise ValueError(f"index out of range: {i}")
            out.add(i)
    return sorted(out)


def _open_psd(path: Path):
    if not path.exists():
        raise FileNotFoundError(path)
    from psd_tools import PSDImage

    return PSDImage.open(path)

def _composite_psd(
    psd: object,
    *,
    selected_layer_paths: list[str] | None,
) -> Image.Image:
    all_layers = iter_psd_layers_with_paths(psd)
    by_path: dict[str, object] = {p: l for p, l in all_layers}
    effective_visible_by_path = compute_effective_visibility(psd)

    def _ancestors(p: str) -> list[str]:
        parts = [x for x in p.split("/") if x]
        out: list[str] = []
        for i in range(1, len(parts)):
            out.append("/".join(parts[:i]))
        return out

    if selected_layer_paths is not None:
        for _p, layer in all_layers:
            try:
                setattr(layer, "visible", False)
            except Exception:
                pass

        selected = list(select_psd_layers(psd, list(selected_layer_paths)))
        selected_paths = [p for p, _l in selected]
        # Never force-enable layers that are not visible in the PSD.
        selected_paths = [p for p in selected_paths if bool(effective_visible_by_path.get(p, True))]

        for p in selected_paths:
            for a in _ancestors(p):
                layer = by_path.get(a)
                if layer is not None:
                    try:
                        setattr(layer, "visible", True)
                    except Exception:
                        pass
            layer = by_path.get(p)
            if layer is not None:
                try:
                    setattr(layer, "visible", True)
                except Exception:
                    pass

    comp = psd.composite()
    if comp is None:
        raise RuntimeError("PSD has no composite image")
    return comp.convert("RGBA")


def _write_export_config(
    *,
    out_path: Path,
    visible_layers: list[str],
) -> None:
    cfg = {"visible_layers": visible_layers}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def _cmd_config(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="psd_export.py config", description="Generate an export config JSON from a PSD.")
    parser.add_argument("--in", dest="in_path", required=True, help="Input PSD path")
    parser.add_argument("-o", "--out", dest="out_path", required=True, help="Output config JSON path")
    parser.add_argument(
        "-c",
        "--config",
        dest="base_config_path",
        help="Existing export config JSON (used as initial values; takes precedence over PSD visibility)",
    )
    parser.add_argument("--select", action="append", default=[], help='Preselect a layer (repeatable; use "/" paths)')
    parser.add_argument("--select-visible-leaves", action="store_true", help="Preselect visible non-group layers")
    args = parser.parse_args(argv)

    in_path = Path(args.in_path)
    out_path = Path(args.out_path)

    base_cfg: dict[str, object] | None = None
    if args.base_config_path:
        base_cfg_path = Path(args.base_config_path)
        base_cfg = json.loads(base_cfg_path.read_text(encoding="utf-8"))

    selected_layers: list[str] = []
    psd = _open_psd(in_path)
    items = iter_psd_layers_with_paths(psd)
    effective_visible_by_path = compute_effective_visibility(psd)

    if base_cfg is not None and isinstance(base_cfg.get("visible_layers"), list):
        selected_layers = [str(x) for x in base_cfg.get("visible_layers") or []]
    elif base_cfg is not None and isinstance(base_cfg.get("selected_layers"), list):
        selected_layers = [str(x) for x in base_cfg.get("selected_layers") or []]
    else:
        # PSD initial visibility as baseline selection
        for path, layer in items:
            if _is_group(layer):
                continue
            if bool(effective_visible_by_path.get(path, True)):
                selected_layers.append(path)
        selected_layers = sorted(set(selected_layers))

        # Optional extra preselect, only when not using a base config
        if args.select:
            selected_layers = sorted(set(selected_layers + list(args.select)))
        if args.select_visible_leaves:
            for path, layer in items:
                if _is_group(layer):
                    continue
                if not bool(effective_visible_by_path.get(path, True)):
                    continue
                selected_layers.append(path)
            selected_layers = sorted(set(selected_layers))

    visible_only_filter = False

    # Build a path-index for interactive browsing.
    all_items: list[tuple[str, bool, bool]] = []
    all_leaves: list[str] = []
    is_group_by_path: dict[str, bool] = {}

    for path, layer in items:
        is_g = _is_group(layer)
        all_items.append((path, is_g, bool(effective_visible_by_path.get(path, True))))
        is_group_by_path[path] = is_g
        if not is_g:
            all_leaves.append(path)

    if not all_items:
        raise SystemExit("no layers available for selection")

    all_leaves.sort()
    selected_leaf_set: set[str] = set(selected_layers)

    def _current_leaves() -> list[str]:
        return list(all_leaves)

    def _descendant_leaves(prefix: str) -> list[str]:
        leaves = _current_leaves()
        if not prefix:
            return list(leaves)
        pref = prefix + "/"
        return [p for p in leaves if p.startswith(pref)]

    def _children(prefix: str) -> list[str]:
        out: set[str] = set()
        if not prefix:
            for p, _is_g, _vis in all_items:
                if "/" not in p:
                    out.add(p)
            return sorted(out)
        pref = prefix + "/"
        for p, _is_g, _vis in all_items:
            if not p.startswith(pref):
                continue
            rest = p[len(pref) :]
            if not rest:
                continue
            if "/" in rest:
                child = pref + rest.split("/", 1)[0]
            else:
                child = p
            out.add(child)
        return sorted(out)

    def _parent(p: str) -> str:
        if "/" not in p:
            return ""
        return p.rsplit("/", 1)[0]

    def _toggle_group(prefix: str) -> None:
        for leaf in _descendant_leaves(prefix):
            if leaf in selected_leaf_set:
                selected_leaf_set.remove(leaf)
            else:
                selected_leaf_set.add(leaf)

    def _select_all(prefix: str, *, visible_only: bool) -> None:
        for leaf in _descendant_leaves(prefix):
            if visible_only and not bool(effective_visible_by_path.get(leaf, True)):
                continue
            selected_leaf_set.add(leaf)

    def _clear(prefix: str) -> None:
        for leaf in _descendant_leaves(prefix):
            selected_leaf_set.discard(leaf)

    def _count_selected_under(prefix: str) -> int:
        desc = _descendant_leaves(prefix)
        return sum(1 for p in desc if p in selected_leaf_set)

    def _count_visible_under(prefix: str) -> int:
        desc = _descendant_leaves(prefix)
        return sum(1 for p in desc if bool(effective_visible_by_path.get(p, True)))

    def _root_groups() -> list[str]:
        groups_out: set[str] = set()
        for leaf in _current_leaves():
            if "/" in leaf:
                groups_out.add(leaf.split("/", 1)[0])
        return sorted(groups_out)

    def _root_leaves() -> list[str]:
        return [p for p in _current_leaves() if "/" not in p]

    def _leaves_under_group(group: str) -> list[str]:
        pref = group + "/"
        return [p for p in _current_leaves() if p.startswith(pref)]

    groups: list[str] = []
    root_leaf_items: list[str] = []
    group_index = 0
    stage: str = "root_leaves"

    def _rebuild_view(*, keep_group: str | None = None) -> None:
        nonlocal groups, root_leaf_items, group_index, stage
        groups = _root_groups()
        root_leaf_items = _root_leaves()
        if stage == "root_leaves" and not root_leaf_items:
            stage = "groups"
        if stage == "groups":
            if keep_group and keep_group in groups:
                group_index = groups.index(keep_group)
            else:
                group_index = min(group_index, max(0, len(groups) - 1))

    _rebuild_view()

    while True:
        selected_total = len(selected_leaf_set)
        print()

        if stage == "root_leaves":
            print(f"== PSD layers: (root leaves)  (selected leaves: {selected_total}) ==")
            print("Commands: numbers=toggle, n=next, a=select all, v=select visible, c=clear, q=finish")

            for i, p in enumerate(root_leaf_items, start=1):
                mark = "x" if p in selected_leaf_set else " "
                print(f"{i:4d}. [{mark}] {p}")

            raw = input("> ").strip()
            cmd = raw.lower()
            if cmd == "q":
                break
            if cmd == "n":
                stage = "groups"
                group_index = 0
                continue
            if cmd == "a":
                _select_all("", visible_only=False)
                continue
            if cmd == "v":
                _select_all("", visible_only=True)
                continue
            if cmd == "c":
                _clear("")
                continue
            if cmd == "":
                continue

            try:
                idxs = parse_index_selection(cmd, max_index=len(root_leaf_items))
            except Exception as e:
                print(f"invalid selection: {e}")
                continue
            for idx in idxs:
                leaf_path = root_leaf_items[idx - 1]
                if leaf_path in selected_leaf_set:
                    selected_leaf_set.remove(leaf_path)
                else:
                    selected_leaf_set.add(leaf_path)
            continue

        if stage == "groups":
            if not groups:
                break

            # Skip groups that have no leaves (after filters)
            while group_index < len(groups) and not _leaves_under_group(groups[group_index]):
                group_index += 1
            if group_index >= len(groups):
                break

            group = groups[group_index]
            group_leaves = _leaves_under_group(group)

            print(f"== PSD layers: {group}  ({group_index + 1}/{len(groups)})  (selected leaves: {selected_total}) ==")
            print("Commands: numbers=toggle, n=next, p=prev, a=select all, v=select visible, c=clear, q=finish")

            for i, p in enumerate(group_leaves, start=1):
                rel = p[len(group) + 1 :]
                mark = "x" if p in selected_leaf_set else " "
                print(f"{i:4d}. [{mark}] {rel}")

            raw = input("> ").strip()
            cmd = raw.lower()
            if cmd == "q":
                break
            if cmd == "n":
                group_index = min(group_index + 1, len(groups))
                continue
            if cmd == "p":
                group_index = max(0, group_index - 1)
                continue
            if cmd == "a":
                _select_all(group, visible_only=False)
                continue
            if cmd == "v":
                _select_all(group, visible_only=True)
                continue
            if cmd == "c":
                _clear(group)
                continue
            if cmd == "":
                continue

            try:
                idxs = parse_index_selection(cmd, max_index=len(group_leaves))
            except Exception as e:
                print(f"invalid selection: {e}")
                continue
            for idx in idxs:
                pth = group_leaves[idx - 1]
                if pth in selected_leaf_set:
                    selected_leaf_set.remove(pth)
                else:
                    selected_leaf_set.add(pth)
            continue

        raise SystemExit("internal error: unknown selection stage")

    selected_layers = sorted(selected_leaf_set)

    _write_export_config(
        out_path=out_path,
        visible_layers=selected_layers,
    )
    return 0


def _cmd_export(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="psd_export.py export", description="Export PNG(s) from a PSD using a config JSON.")
    parser.add_argument("--in", dest="in_path", required=True, help="Input PSD path")
    parser.add_argument("-c", "--config", dest="config_path", required=True, help="Export config JSON path")
    parser.add_argument("-o", "--out", dest="out_path", required=True, help="Output PNG path")
    parser.add_argument("--json", action="store_true", help="Print JSON results to stdout")
    args = parser.parse_args(argv)

    cfg_path = Path(args.config_path)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    in_path = Path(args.in_path)
    selected_layers = cfg.get("visible_layers")
    if selected_layers is None:
        selected_layers = cfg.get("selected_layers") or []

    psd = _open_psd(in_path)
    effective_visible_by_path = compute_effective_visibility(psd)
    # Build a mapping to update visibility by layer path (and capture original visibility).
    all_layers = iter_psd_layers_with_paths(psd)
    by_path: dict[str, object] = {p: l for p, l in all_layers}
    original_visible: dict[str, bool] = {p: bool(getattr(l, "visible", True)) for p, l in all_layers}

    # Hide everything, then enable selected layers + their ancestor groups.
    for _p, layer in all_layers:
        try:
            setattr(layer, "visible", False)
        except Exception:
            pass

    def _ancestors(p: str) -> list[str]:
        parts = [x for x in p.split("/") if x]
        out: list[str] = []
        for i in range(1, len(parts)):
            out.append("/".join(parts[:i]))
        return out

    selected = list(select_psd_layers(psd, list(selected_layers), allow_name_match=False))
    selected_paths = [p for p, _l in selected]
    # Baseline behavior: never force-enable layers that are not visible in the PSD.
    selected_paths = [p for p in selected_paths if bool(effective_visible_by_path.get(p, True))]

    for p in selected_paths:
        for a in _ancestors(p):
            layer = by_path.get(a)
            if layer is not None:
                try:
                    setattr(layer, "visible", True)
                except Exception:
                    pass
        layer = by_path.get(p)
        if layer is not None:
            try:
                setattr(layer, "visible", True)
            except Exception:
                pass

    comp = psd.composite()
    if comp is None:
        raise RuntimeError("PSD has no composite image")
    rgba = comp.convert("RGBA")

    out_path = Path(args.out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rgba.save(out_path, format="PNG")

    payload = {
        "out_path": str(out_path),
        "width": rgba.width,
        "height": rgba.height,
        "visible_layers": selected_paths,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        generate_command = shlex.join(
            ["python", "tools/psd_export.py", "export", "--in", str(in_path), "-c", str(cfg_path), "-o", str(out_path)]
        )
        print(str(out_path))
        print(generate_command)
    return 0


def main() -> int:
    import sys

    if len(sys.argv) >= 2 and sys.argv[1] in {"config", "export"}:
        sub = sys.argv[1]
        argv = sys.argv[2:]
        if sub == "config":
            return _cmd_config(argv)
        if sub == "export":
            return _cmd_export(argv)

    parser = argparse.ArgumentParser(description="Export PNG from a PSD (optional layer selection; emits commands).")
    parser.add_argument("--in", dest="in_path", required=True, help="Input PSD path")
    parser.add_argument("--out", dest="out_path", help="Output PNG path")
    parser.add_argument("--list-layers", action="store_true", help="List layers and exit")
    parser.add_argument("--layer", action="append", default=[], help='Layer selector (repeatable; use "/" paths)')
    parser.add_argument("--json", action="store_true", help="Print JSON to stdout")
    args = parser.parse_args()

    in_path = Path(args.in_path)
    if in_path.suffix.lower() != ".psd":
        raise SystemExit("only PSD inputs are supported")

    psd = _open_psd(in_path)

    if args.list_layers:
        items = []
        effective_visible_by_path = compute_effective_visibility(psd)
        for path, layer in iter_psd_layers_with_paths(psd):
            visible = bool(effective_visible_by_path.get(path, True))
            bbox = bbox_to_tuple(getattr(layer, "bbox", None))
            items.append(
                {
                    "path": path,
                    "name": str(getattr(layer, "name", "")),
                    "visible": visible,
                    "is_group": _is_group(layer),
                    "bbox": bbox,
                }
            )

        if args.json:
            print(json.dumps({"layers": items}, ensure_ascii=False))
        else:
            for it in items:
                v = "V" if it["visible"] else " "
                g = "G" if it["is_group"] else "L"
                bbox = it["bbox"]
                bbox_txt = "" if bbox is None else f" bbox={bbox}"
                print(f"[{v}][{g}] {it['path']}{bbox_txt}")
        return 0

    out_path = Path(args.out_path) if args.out_path else None
    if out_path is None:
        raise SystemExit("--out is required")

    rgba = _composite_psd(psd, selected_layer_paths=list(args.layer) if args.layer else None)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rgba.save(out_path, format="PNG")

    cmd = ["uv", "run", "python", "tools/psd_export.py", "--in", str(in_path)]
    for p in args.layer:
        cmd += ["--layer", p]
    cmd += ["--out", str(out_path)]
    generate_command = shlex.join(cmd)
    if args.json:
        print(
            json.dumps(
                {
                    "out_path": str(out_path),
                    "width": rgba.width,
                    "height": rgba.height,
                    "selected_layers": list(args.layer) if args.layer else None,
                },
                ensure_ascii=False,
            )
        )
    else:
        print(str(out_path))
        print(generate_command)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
