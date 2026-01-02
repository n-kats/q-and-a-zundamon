from __future__ import annotations

import pytest

from tools.psd_export import iter_psd_layers_with_paths, select_psd_layers
from tools.psd_export import compute_effective_visibility


class FakeLayer:
    def __init__(
        self,
        name: str,
        *,
        children: list[FakeLayer] | None = None,
        visible: bool = True,
        bbox: tuple[int, int, int, int] | None = None,
    ) -> None:
        self.name = name
        self.visible = visible
        self.bbox = bbox
        self._children = children

    def is_group(self) -> bool:
        return self._children is not None

    def __iter__(self):
        return iter(self._children or [])


def test_iter_psd_layers_with_paths_includes_groups_and_children() -> None:
    root = [
        FakeLayer(
            "GroupA",
            children=[
                FakeLayer("Leaf1"),
                FakeLayer("Leaf2"),
            ],
        ),
        FakeLayer("TopLeaf"),
    ]

    paths = [p for p, _l in iter_psd_layers_with_paths(root)]
    assert paths == ["GroupA", "GroupA/Leaf1", "GroupA/Leaf2", "TopLeaf"]


def test_select_psd_layers_by_name_or_path() -> None:
    root = [
        FakeLayer("GroupA", children=[FakeLayer("Leaf1")]),
        FakeLayer("TopLeaf"),
    ]

    (p1, _l1) = select_psd_layers(root, ["TopLeaf"])[0]
    assert p1 == "TopLeaf"

    (p2, _l2) = select_psd_layers(root, ["GroupA/Leaf1"])[0]
    assert p2 == "GroupA/Leaf1"


def test_select_psd_layers_ambiguous_name_errors() -> None:
    root = [
        FakeLayer("GroupA", children=[FakeLayer("Same")]),
        FakeLayer("GroupB", children=[FakeLayer("Same")]),
    ]

    with pytest.raises(ValueError, match="ambiguous"):
        select_psd_layers(root, ["Same"])


def test_select_psd_layers_not_found_errors() -> None:
    root = [FakeLayer("A"), FakeLayer("B")]
    with pytest.raises(ValueError, match="not found"):
        select_psd_layers(root, ["C"])


def test_select_psd_layers_strict_does_not_fallback_to_name() -> None:
    root = [FakeLayer("GroupA", children=[FakeLayer("Leaf1")])]
    with pytest.raises(ValueError, match="not found"):
        select_psd_layers(root, ["Leaf1"], allow_name_match=False)


def test_compute_effective_visibility_considers_hidden_ancestors() -> None:
    root = [
        FakeLayer(
            "GroupA",
            visible=False,
            children=[
                FakeLayer("Leaf1", visible=True),
                FakeLayer("Leaf2", visible=False),
            ],
        ),
        FakeLayer("TopLeaf", visible=True),
    ]

    eff = compute_effective_visibility(root)
    assert eff["GroupA"] is False
    assert eff["GroupA/Leaf1"] is False
    assert eff["GroupA/Leaf2"] is False
    assert eff["TopLeaf"] is True
