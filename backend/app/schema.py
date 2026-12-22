"""The edit plan: the contract between deciding an edit and performing it.

All times are seconds in the SOURCE video. The renderer works out output times,
so a clip can be switched on or off without rewriting the captions.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Aspect = Literal["9:16", "16:9", "1:1", "original"]
Pace = Literal["relaxed", "normal", "fast"]
# Colour treatments the renderer knows. "none" leaves the picture as it was filmed.
Look = Literal["none", "warm", "cool", "cinematic", "bright", "moody", "black_and_white", "vivid"]
CaptionSize = Literal["small", "medium", "large"]
CaptionPosition = Literal["bottom", "middle", "top"]


class Strict(BaseModel):
    # Unknown keys are refused, so a model cannot invent an effect that is silently ignored.
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Options(Strict):
    mode: Literal["talking", "montage"] = "talking"
    aspect: Aspect = "9:16"
    captions: bool = True
    zooms: bool = True
    remove_fillers: bool = True
    pace: Pace = "normal"
    language: str | None = Field(None, pattern=r"^[a-z]{2,3}$")
    length: int = Field(30, ge=5, le=600)  # montage: wanted length in seconds
    keep_sound: bool = True  # montage with music: keep the clips' own sound, quietly, under it
    prompt: str | None = Field(None, max_length=600)  # what the user asked for, in their own words
    trim_to: int | None = Field(None, ge=5, le=3600)  # talking: make the video at most this long
    open_with_best: bool = False  # montage: start with the strongest shot


class Media(Strict):
    """What inspection found in a source file. Photos have no duration; music has no picture."""
    kind: Literal["video", "photo", "music"] = "video"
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
    volume: float = Field(1.0, ge=0, le=2)  # the clip's own sound
    fade_in: bool = False  # from black
    fade_out: bool = False  # to black


class Word(Strict):
    text: str = Field(max_length=80)
    start: float = Field(ge=0)
    end: float


class Caption(Strict):
    id: str
    source: str
    words: list[Word] = Field(min_length=1)
    highlight: bool = False


class Music(Strict):
    source: str
    start: float = Field(0, ge=0)  # where in the song the video begins
    volume: float = Field(1.0, ge=0, le=2)
    beats: list[float] = Field([], max_length=20000)  # song times, kept so changes can stay on the beat


class EditPlan(Strict):
    version: Literal[1] = 1
    width: int = Field(ge=64, le=3840)
    height: int = Field(ge=64, le=3840)
    fps: int = Field(ge=10, le=60)
    show_captions: bool = True
    clips: list[Clip] = Field(min_length=1, max_length=3000)
    captions: list[Caption] = []
    music: Music | None = None
    look: Look = "none"
    caption_size: CaptionSize = "medium"
    caption_position: CaptionPosition = "bottom"
    planned_by: str = "rules"
    notes: list[str] = []
