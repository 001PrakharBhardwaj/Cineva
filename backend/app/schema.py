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
# How one shot gives way to the next. "cut" is no transition.
Transition = Literal["cut", "dissolve", "fade_black", "slide", "wipe", "zoom", "whip"]
# The plan's choice of transitions. "auto" lets the planner choose from the pace and the music.
# "between" keeps cuts inside each file and dissolves where one file gives way to the next.
TitleStyle = Literal["bold", "elegant", "minimal"]  # the lettering of titles
TransitionStyle = Literal["auto", "none", "between", "smooth", "dynamic", "fade_black", "slide", "zoom", "whip"]
# Ready-made kinds of video. A preset fills the form's choices and changes which moments are judged best.
Preset = Literal["none", "travel", "vlog", "birthday", "promo", "highlights"]


class Strict(BaseModel):
    # Unknown keys are refused, so a model cannot invent an effect that is silently ignored.
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Options(Strict):
    mode: Literal["talking", "montage"] = "talking"
    preset: Preset = "none"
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
    transitions: TransitionStyle = "auto"
    beat_zooms: bool | None = None  # quick zoom punches on strong beats; None lets the planner choose
    look: Look | None = None  # colour look chosen in the form or by a preset; a request or reference wins
    caption_size: CaptionSize | None = None
    title: str | None = Field(None, max_length=80)  # opening title, as typed in the form
    subtitle: str | None = Field(None, max_length=80)
    end_text: str | None = Field(None, max_length=80)  # closing words, such as a shop's address
    title_style: TitleStyle | None = None  # None: what suits the preset
    shot_seconds: float | None = Field(None, ge=0.3, le=15)  # how long a shot lasts, when copied from a reference
    reference: str | None = Field(None, pattern=r"^reference\.[a-z0-9]{2,5}$")  # set by the server, never the page
    reference_name: str | None = Field(None, max_length=200)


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
    transition: Transition = "cut"  # how the previous shot gives way to this one
    transition_seconds: float = Field(0.5, ge=0.1, le=1.5)
    punches: list[float] = Field([], max_length=40)  # quick zooms, in seconds from the clip's start


class Word(Strict):
    text: str = Field(max_length=80)
    start: float = Field(ge=0)
    end: float


class Caption(Strict):
    id: str
    source: str
    words: list[Word] = Field(min_length=1)
    highlight: bool = False


class Title(Strict):
    """Text on the picture. An opening title starts the video, an ending closes it, and other text sits on one
    clip, so it moves with that clip when shots are moved, and is hidden while the clip is cut."""
    id: str
    kind: Literal["opening", "ending", "text"] = "text"
    text: str = Field(min_length=1, max_length=80)
    sub: str | None = Field(None, max_length=80)  # a smaller second line
    clip: str | None = None  # for "text": the clip it is shown on
    offset: float = Field(0, ge=0, le=600)  # for "text": seconds after that clip starts
    seconds: float = Field(2.5, ge=0.5, le=10)
    position: CaptionPosition = "middle"


class Music(Strict):
    source: str
    start: float = Field(0, ge=0)  # where in the song the video begins
    volume: float = Field(1.0, ge=0, le=2)
    beats: list[float] = Field([], max_length=20000)  # song times, kept so changes can stay on the beat


class Grade(Strict):
    """A colour correction, worked out so the user's footage looks like a reference video."""
    brightness: float = Field(0, ge=-0.3, le=0.3)
    contrast: float = Field(1, ge=0.5, le=2)
    saturation: float = Field(1, ge=0, le=2.5)
    warmth: float = Field(0, ge=-0.4, le=0.4)  # above 0 more orange, below 0 more blue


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
    grade: Grade | None = None
    caption_size: CaptionSize = "medium"
    caption_position: CaptionPosition = "bottom"
    transitions: TransitionStyle = "none"  # the style the clips' transitions were chosen from
    beat_zooms: bool = False
    titles: list[Title] = Field([], max_length=20)
    title_style: TitleStyle = "bold"
    planned_by: str = "rules"
    notes: list[str] = []
