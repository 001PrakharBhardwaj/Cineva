"""The analysis of a project's files, kept next to them so later changes need not look at the files again.

Phase 5 uses it to swap a shot for unused footage, or to plan again at another pace or length.
"""
import json
from pathlib import Path

from .ai.base import Analysis
from .ai.montage import Song
from .media import FrameInfo
from .schema import Lyric, Media, Word

FILE = "analysis.json"


def _frame(f: FrameInfo) -> list:
    return [f.time, list(f.face) if f.face else None, f.brightness, f.sharpness, f.motion, f.saturation, f.warmth,
            f.contrast]


def _analysis(a: Analysis) -> dict:
    return {"source": a.source, "media": a.media.model_dump(), "words": [w.model_dump() for w in a.words],
            "language": a.language, "quiet": a.quiet, "scenes": a.scenes, "frames": [_frame(f) for f in a.frames]}


def save(folder: Path, items: list[Analysis], song: Song | None) -> None:
    data = {"version": 1, "items": [_analysis(a) for a in items],
            "song": {"source": song.source, "media": song.media.model_dump(), "beats": song.beats,
                     "lyrics": [x.model_dump() for x in song.lyrics], "heard": song.heard,
                     "energy": song.energy, "hits": song.hits} if song else None}
    (folder / FILE).write_text(json.dumps(data, separators=(",", ":"), default=float), encoding="utf-8")


def load(folder: Path) -> tuple[list[Analysis], Song | None] | None:
    """What was saved, or None for a project made before it was kept."""
    path = folder / FILE
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = [Analysis(source=a["source"], media=Media.model_validate(a["media"]),
                          words=[Word.model_validate(w) for w in a["words"]], language=a["language"],
                          quiet=[tuple(q) for q in a["quiet"]], scenes=a["scenes"],
                          frames=[FrameInfo(f[0], tuple(f[1]) if f[1] else None, *f[2:]) for f in a["frames"]])
                 for a in data["items"]]
        s = data["song"]
        song = Song(s["source"], Media.model_validate(s["media"]), s["beats"],
                    [Lyric.model_validate(x) for x in s.get("lyrics", [])], s.get("heard", False),
                    s.get("energy", []), s.get("hits", [])) if s else None
        return items, song
    except (ValueError, KeyError, TypeError):
        return None
