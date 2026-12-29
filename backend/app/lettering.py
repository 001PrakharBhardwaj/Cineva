"""Cineva's font library: free fonts (Open Font License or Apache) that come with the editor, so every computer
draws the same letters in the editor, the finished video and the website demo.

The fonts are in fonts/files; fonts/fonts.json describes them, measured when they were added:
  family  the name the caption renderer (libass) knows the font by
  wide    how wide an average letter is, compared with the font's size
  cap     how tall a capital is, compared with the font's size
  em      the browser's font size for the same letters, compared with the renderer's
Each font's licence is in fonts/licences.
"""
import json
from dataclasses import dataclass
from pathlib import Path

FOLDER = Path(__file__).parent / "fonts"
FILES = FOLDER / "files"
CLASSIC_CAP = 0.62  # a capital of the classic lettering (Arial) at size 1: library fonts are sized to match it
GROUPS = ["Bold", "Clean", "Elegant", "Script", "Handwritten", "Fun", "Retro", "Hindi"]


@dataclass(frozen=True)
class Font:
    id: str
    name: str
    group: str
    family: str
    file: str
    bold: bool
    italic: bool
    wide: float
    cap: float
    em: float
    hindi: bool

    @property
    def grow(self) -> float:
        """How much larger this font is set than the classic lettering, so their capitals are the same height."""
        return CLASSIC_CAP / self.cap

    def tags(self, size: float) -> str:
        """Caption-file commands that draw text in this font, with capitals as tall as classic lettering of this size."""
        return rf"\fn{self.family}\b{int(self.bold)}\i{int(self.italic)}\fs{size * self.grow:.0f}"


def _load() -> dict[str, Font]:
    data = json.loads((FOLDER / "fonts.json").read_text(encoding="utf-8"))
    keep = {k for k in Font.__dataclass_fields__}
    return {d["id"]: Font(**{k: v for k, v in d.items() if k in keep}) for d in data}


LIBRARY = _load()


def font(id: str | None) -> Font | None:
    return LIBRARY.get(id) if id else None


def listing() -> list[dict]:
    """The fonts for the editor's font picker, grouped."""
    return [{"id": f.id, "name": f.name, "group": f.group, "file": f.file, "em": f.em, "cap": f.cap, "wide": f.wide, "hindi": f.hindi}
            for g in GROUPS for f in LIBRARY.values() if f.group == g]


COMMON = {"great", "black", "permanent", "press", "shadows", "titan", "dancing", "dm", "fredoka"}  # too ordinary alone


def find(words: str) -> Font | None:
    """A font named in a request: "in Pacifico", "Bebas Neue font"."""
    low = " " + words.lower() + " "
    best = None
    for f in LIBRARY.values():
        first = f.name.lower().split()[0]
        for name in {f.name.lower(), f.family.lower(), *([first] if first not in COMMON else [])}:
            if len(name) >= 4 and f" {name}" in low and (best is None or len(name) > best[0]):
                best = (len(name), f)
    return best[1] if best else None
