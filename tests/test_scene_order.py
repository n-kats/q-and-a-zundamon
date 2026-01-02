from app.domain.models import Scene
from app.domain.scene_order import reorder_scenes_by_ids


def test_reorder_scenes_by_ids_reorders() -> None:
    scenes = [
        Scene(id="a", speaker="zundamon", dialogue="a"),
        Scene(id="b", speaker="zundamon", dialogue="b"),
        Scene(id="c", speaker="zundamon", dialogue="c"),
    ]
    out = reorder_scenes_by_ids(scenes=scenes, ordered_ids=["c", "a", "b"])
    assert [s.id for s in out] == ["c", "a", "b"]


def test_reorder_scenes_by_ids_rejects_missing_id() -> None:
    scenes = [
        Scene(id="a", speaker="zundamon", dialogue="a"),
        Scene(id="b", speaker="zundamon", dialogue="b"),
    ]
    try:
        reorder_scenes_by_ids(scenes=scenes, ordered_ids=["a", "nope"])
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_reorder_scenes_by_ids_rejects_duplicate_id() -> None:
    scenes = [
        Scene(id="a", speaker="zundamon", dialogue="a"),
        Scene(id="b", speaker="zundamon", dialogue="b"),
    ]
    try:
        reorder_scenes_by_ids(scenes=scenes, ordered_ids=["a", "a"])
        assert False, "expected ValueError"
    except ValueError:
        pass

