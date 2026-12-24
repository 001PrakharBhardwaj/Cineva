"""The replaceable AI layer. The rest of the app only knows this interface."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ..media import FrameInfo
from ..schema import EditPlan, Media, Options, Word


@dataclass
class Analysis:
    source: str
    media: Media
    words: list[Word] = field(default_factory=list)
    language: str = ""
    quiet: list[tuple[float, float]] = field(default_factory=list)
    scenes: list[float] = field(default_factory=list)
    frames: list[FrameInfo] = field(default_factory=list)


class AIProvider(Protocol):
    name: str

    def create_edit_plan(self, analysis: Analysis, options: Options) -> EditPlan: ...

    # Phase 2: several videos and photos, with an optional song.
    def create_montage_plan(self, items: list[Analysis], song, options: Options) -> EditPlan: ...

    # Several talking videos, each cut for pauses, joined in order. names are what the user called the files.
    def create_talks_plan(self, items: list[Analysis], options: Options, names: list[str] | None = None) -> EditPlan: ...

    # Phase 3: a request in plain words, read into settings.
    def read_request(self, prompt: str): ...

    # Phase 5: a change request, read into changes to parts of the plan (applied in revise.py).
    def read_change(self, text: str, names: dict[str, str]): ...

    # Describing frames needs a local vision model, which is not installed.
    def analyse_frames(self, frames: list[Path]) -> list[str]: ...
