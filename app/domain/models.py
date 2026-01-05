from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class PaperMeta(BaseModel):
    title: str
    authors: str
    url: str


class AssetSourceUrl(BaseModel):
    kind: Literal["url"]
    url: str


class AssetSourceUpload(BaseModel):
    kind: Literal["upload"]
    file: str


AssetSource = AssetSourceUrl | AssetSourceUpload


class PdfCropAsset(BaseModel):
    type: Literal["pdf_crop"]
    source: AssetSource
    page: int = Field(ge=1)
    bbox: tuple[float, float, float, float] = Field(description="[x0,y0,x1,y1] (0..1), origin top-left")
    label: str | None = None
    number: str | None = None


class ImageAsset(BaseModel):
    type: Literal["image"]
    path: str


Asset = PdfCropAsset | ImageAsset


class Timing(BaseModel):
    pre_ms: int = 200
    post_ms: int = 300


Speaker = Literal["zundamon", "metan", "tsumugi"]

SceneTag = Literal["導入", "概要", "出題", "考慮時間", "模範解答", "閉め"]


class Scene(BaseModel):
    id: str
    tag: SceneTag | None = None
    left_character: Speaker | None = None
    right_character: Speaker | None = None
    enabled: bool = True
    show_sidebar_card: bool = True
    sidebar_card_mode: Literal["list", "current", "blank"] = "list"
    sidebar_question_index: int | None = None
    sidebar_question_short: str = ""
    sidebar_headline: str = ""
    speaker: Speaker
    dialogue: str
    body_tex: str = ""
    timing: Timing = Field(default_factory=Timing)


class Segments(BaseModel):
    preview_from_scene_id: str | None = None
    preview_until_scene_id: str | None = None
    final_from_scene_id: str | None = None
    final_until_scene_id: str | None = None


class Script(BaseModel):
    paper: PaperMeta
    assets: dict[str, Asset] = Field(default_factory=dict)
    questions: list[str] = Field(default_factory=list)
    scenes: list[Scene]
    segments: Segments = Field(default_factory=Segments)
