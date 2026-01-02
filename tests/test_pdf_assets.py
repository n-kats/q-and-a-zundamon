import pytest

from app.rendering.pdf_assets import bbox_to_pixels


def test_bbox_to_pixels_basic() -> None:
    left, top, right, bottom = bbox_to_pixels((0.1, 0.2, 0.9, 0.8), width=1000, height=500)
    assert (left, top, right, bottom) == (100, 100, 900, 400)


@pytest.mark.parametrize(
    "bbox",
    [
        (0.5, 0.5, 0.5, 0.6),  # zero width
        (0.5, 0.5, 0.6, 0.5),  # zero height
        (0.7, 0.2, 0.3, 0.8),  # inverted x
        (0.2, 0.9, 0.8, 0.1),  # inverted y
    ],
)
def test_bbox_to_pixels_rejects_invalid(bbox: tuple[float, float, float, float]) -> None:
    with pytest.raises(ValueError):
        bbox_to_pixels(bbox, width=1000, height=500)
