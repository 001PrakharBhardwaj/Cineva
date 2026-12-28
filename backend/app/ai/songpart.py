"""Which part of the song a montage uses.

A 20-second video uses a small part of a 3-minute song, and the start of a song is rarely its best part. Unless the
user says, Cineva takes the strongest stretch: the one where the song is loudest for the video's whole length, and
which starts where the song lifts (a chorus or a drop often begins there). The user may instead start from the
beginning, or at any second they choose.
"""
import numpy as np

from ..schema import Options
from .cinematic import smooth

LIFT = 0.35  # how much a window starting where the song gets louder is preferred
SNAP = 0.6  # a chosen start moves to a beat this close to it


def best_start(beats: list[float], energy: list[float], target: float, duration: float) -> float:
    """The song time of the strongest stretch of `target` seconds, starting on a beat."""
    b = np.array(beats)
    if len(b) < 16 or len(energy) != len(b):
        return float(b[0]) if len(b) else 0.0
    e = smooth(np.array(energy, float))
    best, value = float(b[0]), -1.0
    for i in range(len(b)):
        if b[i] + target > duration + 0.01:
            break
        j = max(i + 1, int(np.searchsorted(b, b[i] + target)))
        lift = max(0.0, float(e[i:i + 4].mean() - e[i - 4:i].mean())) if i >= 4 else 0.0
        v = float(e[i:j].mean()) + LIFT * lift
        if v > value + 1e-9:
            best, value = float(b[i]), v
    return best


def chosen_start(beats: list[float], energy: list[float], o: Options, target: float, duration: float,
                 default: str = "best") -> float | None:
    """Where the song starts for these settings, or None to leave it to the kind of edit (a lyric edit opens on
    its first sung line, a cinematic one builds to its drop)."""
    room = max(0.0, duration - min(target, duration))
    if o.song_start is not None:
        t = min(float(o.song_start), room)
        if beats:
            near = min(beats, key=lambda x: abs(x - t))
            if abs(near - t) <= SNAP and near <= room + 0.01:
                t = near
        return round(t, 3)
    part = o.song_part or default
    if part == "start":
        return float(beats[0]) if beats and beats[0] < 1.5 else 0.0
    if part == "best":
        return round(best_start(beats, energy, target, duration), 3)
    return None
