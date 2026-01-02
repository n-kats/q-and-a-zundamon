from __future__ import annotations

import pytest

from tools.psd_export import parse_index_selection


def test_parse_index_selection_single() -> None:
    assert parse_index_selection("1", max_index=3) == [1]


def test_parse_index_selection_list_and_ranges() -> None:
    assert parse_index_selection("1,3-5,2", max_index=10) == [1, 2, 3, 4, 5]


def test_parse_index_selection_reversed_range() -> None:
    assert parse_index_selection("5-3", max_index=10) == [3, 4, 5]


def test_parse_index_selection_empty() -> None:
    assert parse_index_selection("   ", max_index=10) == []


def test_parse_index_selection_out_of_range() -> None:
    with pytest.raises(ValueError, match="out of range"):
        parse_index_selection("2", max_index=1)
