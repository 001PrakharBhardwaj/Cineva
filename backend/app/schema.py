"""The edit plan: the contract between deciding an edit and performing it.

All times are seconds in the SOURCE video. The renderer works out output times,
so a clip can be switched on or off without rewriting the captions.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Aspect = Literal["9:16", "16:9", "1:1", "original"]


class Strict(BaseModel):
    # Unknown keys are refused, so a model cannot invent an effect that is silently ignored.
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Options(Strict):
    aspect: Aspect = "9:16"
    captions: bool = True
    zooms: bool = True
    remove_fillers: bool = True
    pace: Literal["relaxed", "normal", "fast"] = "normal"
    language: str | None = Field(None, pattern=r"^[a-z]{2,3}$")


class Media(Strict):
    """What inspection found in a source file."""
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool


class Zoom(Strict):
    """Scale at the start and end of a clip. 1.0 is no zoom."""
    start: float = Field(1.0, ge=1, le=1.6)
    end: float = Field(1.0, ge=1, le=1.6)


class Clip(Strict):
    id: str
    source: str
    start: float = Field(ge=0)
    end: float
    enabled: bool = True
    kind: Literal["keep", "silence", "filler"] = "keep"
    zoom: Zoom = Zoom()
    focus_x: float = Field(0.5, ge=0, le=1)
    focus_y: float = Field(0.5, ge=0, le=1)


class Word(Strict):
    text: str = Field(max_length=80)
    start: float = Field(ge=0)
    end: float


class Caption(Strict):
    id: str
    source: str
    words: list[Word] = Field(min_length=1)
    highlight: bool = False


class EditPlan(Strict):
    version: Literal[1] = 1
    width: int = Field(ge=64, le=3840)
    height: int = Field(ge=64, le=3840)
    fps: int = Field(ge=10, le=60)
    show_captions: bool = True
    clips: list[Clip] = Field(min_length=1, max_length=3000)
    captions: list[Caption] = []
    planned_by: str = "rules"
    notes: list[str] = []
