"""Cinematic edits: cuts that follow the song's energy, the way music videos are cut.

Where the song is calm, shots last a couple of seconds; as it builds they get shorter; where it is loudest they
change on every beat, and on the hardest hits a beat breaks into a burst of very quick shots (a few frames each).
Just before the drop, the moment the song is at its strongest after building up, the picture goes black for a
moment, and the drop comes in on a new shot.
"""
import numpy as np

from ..schema import Clip, Zoom
from .base import Analysis
from .presets import Taste

CALM, BUSY = 0.35, 0.7  # the quietest 35% of the song is calm, the loudest 30% intense (it is measured against itself)
SECONDS = {"calm": 2.2, "build": 1.4, "busy": 0.9}  # about how long a shot lasts in each; bursts bring the speed
OPENING = 1.5  # the first shot sets the scene
HIT = 0.72  # a beat that hits at least this hard, in an intense part, may break into a burst
BURST_GAP = 3.0  # seconds between bursts at least
BURST_FRAME = 0.13  # seconds each shot of a burst lasts, about four frames
MIN_RISE = 0.18  # how much louder the song must get for a moment to count as a drop
BURST_TASTE = Taste(face=0.1, sharp=0.6, shake_from=30, shake=0.4, action=0.4)  # bursts want sharp movement


def smooth(v: np.ndarray, n: int = 4) -> np.ndarray:
    if len(v) < n:
        return v
    return np.convolve(np.pad(v, (n // 2, n - 1 - n // 2), mode="edge"), np.ones(n) / n, mode="valid")


def find_drop(energy: np.ndarray) -> tuple[int, float]:
    """The beat where the song gets most louder than it was: the next four beats against the eight before."""
    best, rise = -1, 0.0
    for i in range(8, len(energy) - 4):
        r = float(energy[i:i + 4].mean() - energy[i - 8:i].mean())
        if r > rise:
            best, rise = i, r
    return best, rise


def plan_cuts(beats: list[float], energy: list[float], hits: list[float], target: float, duration: float,
              fps: int, begin: float | None = None) -> tuple[list[int], float, list[tuple[int, float]], tuple[float, float] | None]:
    """Shot lengths in frames, where in the song the video starts, the shots that end in a burst (with how many
    seconds the burst takes), and when the picture goes black before the drop (seconds of the video)."""
    b = np.array(beats)
    raw = np.array(energy, float)
    e = smooth(raw)
    h = np.array(hits, float)
    period = float(np.median(np.diff(b)))
    drop, rise = find_drop(raw)  # the averages in find_drop smooth it already; more would move the drop early
    has_drop = drop > 0 and rise >= MIN_RISE
    s0 = 0
    if begin is not None:  # the part of the song the user chose
        s0 = min(int(np.searchsorted(b, begin - 0.01)), len(b) - 2)
    elif has_drop:  # the drop comes about two fifths of the way in: time to build up to it, time after
        s0 = int(np.searchsorted(b, b[drop] - 0.4 * target))
        while s0 > 0 and b[-1] - b[s0] < target:
            s0 -= 1
    calm, busy = np.quantile(e, CALM), np.quantile(e, BUSY)
    start = float(b[s0])
    cuts, bursts, last_burst, i = [start], [], -99.0, s0
    while b[i] - start < target - 0.01 and i < len(b) - 1:
        level = e[i]
        kind = "calm" if level < calm else "build" if level < busy else "busy"
        secs = max(SECONDS[kind], OPENING) if i == s0 else SECONDS[kind]
        n = max(1, round(secs / period))
        if has_drop and i < drop < i + n:
            n = drop - i  # the drop comes in on a new shot
        j = min(i + n, len(b) - 1)
        length = b[j] - b[i]
        if (kind != "calm" and float(h[i:j].max()) >= HIT and b[i] - last_burst >= BURST_GAP and i != s0
                and not (has_drop and j == drop) and length >= 3 * BURST_FRAME):
            bursts.append((len(cuts) - 1, round(min(period, length), 3)))  # the shot's last beat breaks up
            last_burst = b[i]
        cuts.append(float(b[j]))
        i = j
    end = min(cuts[-1], duration)
    if len(cuts) > 2 and end - cuts[-2] < 1.2:  # a short last shot looks like a mistake: it joins the one before
        cuts.pop(-2)
        bursts = [(k, s) for k, s in bursts if k < len(cuts) - 1]
    rel = np.array(cuts) - start
    frames = [int(n) for n in np.diff(np.round(rel * fps).astype(int))]
    black = None
    if has_drop and start < b[drop] < cuts[-1]:
        at = float(b[drop]) - start
        black = (round(at - min(0.6, 1.3 * period), 3), round(at, 3))
    return frames, round(start, 3), bursts, black


def add_bursts(clips: list[Clip], bursts: list[tuple[int, float]], items: dict[str, Analysis], fps: int,
               score_range, best_window) -> int:
    """Break the end of each chosen shot into a burst of very quick shots from the other videos. Returns how many
    bursts were made. Each burst takes exactly the time it replaces, so every later cut stays where it was."""
    videos = [s for s, a in items.items() if a.media.kind == "video"]
    if len(videos) < 2:
        return 0
    taken: dict[str, list[tuple[float, float]]] = {s: [(c.start, c.end) for c in clips if c.source == s] for s in videos}
    made, extra = 0, {}
    for k, secs in bursts:
        if k >= len(clips):
            continue
        c = clips[k]
        if c.speed_to or items[c.source].media.kind != "video":
            continue
        whole = c.seconds() - secs < 0.35  # a short shot becomes the burst itself, its own footage first
        if whole:
            secs = c.seconds()
        count = int(np.clip(round(secs / BURST_FRAME), 3, 6))
        total = round(secs * fps)
        sizes = [total // count + (1 if j < total % count else 0) for j in range(count)]
        others = [s for s in videos if s != c.source] or videos
        shots = []
        for j, n in enumerate(sizes):
            if whole and j == 0:
                continue
            pool = others + [c.source]  # the shot's own video joins in, but never twice in a row
            src = pool[(made + j) % len(pool)]
            found = best_window(items[src], n / fps, taken[src], score_range, BURST_TASTE)
            if found is None:
                break
            s, e, _ = found
            taken[src].append((s, e))
            shots.append(Clip(id="b", source=src, start=round(s, 4), end=round(s + n / fps, 4), zoom=Zoom(),
                              volume=c.volume, focus_x=0.5, focus_y=0.5))
        if len(shots) < (2 if whole else 3):
            continue
        used = sum(sizes[1:1 + len(shots)]) if whole else sum(sizes[:len(shots)])
        c.end = round(c.end - used / fps * c.speed, 4)
        extra[k] = shots
        made += 1
    for k in sorted(extra, reverse=True):
        clips[k + 1:k + 1] = extra[k]
    return made
