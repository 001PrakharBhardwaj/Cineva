"""Slow motion, speed ramps, freeze frames and steadying, chosen for a montage.

Every shot keeps the length the beat gave it, so the cuts stay on the beat: a shot in slow motion shows less
footage, played slower; a speed ramp shows more, rushing in and slowing down onto the cut. Slow motion goes on
the best moments, ramps on the shots with the most movement. A kind of video decides whether either is used,
unless the user said.
"""
import numpy as np

from ..schema import Clip, Media, Options
from .base import Analysis
from .presets import taste

SLOW = {"travel", "birthday", "highlights", "viral"}  # kinds of video that slow their best moments down
RAMPS = {"promo", "highlights", "viral"}
VELOCITY = {"viral"}  # kinds of video whose ramps go on every few shots (a velocity edit), not on a few
RAMP = (2.0, 0.6)  # a ramp starts at double speed and ends at a little over half
MIN_SLOW, MIN_RAMP = 1.0, 1.0  # shorter shots are over before the change of speed can be seen
FREEZE = 1.5  # seconds the last frame is held, when asked for
STEADY_FROM = 12  # movement between samples above this is a hand-held camera worth steadying
GAP = 0.15


def wants(o: Options, flag: str, kinds: set[str]) -> bool:
    v = getattr(o, flag)
    return v if v is not None else o.preset in kinds


def slow_factor(m: Media) -> float:
    """Footage filmed at 50 or 60 frames a second slows to half speed smoothly; at 30, a little less far."""
    return 0.5 if m.fps >= 47 else 0.6


def best_moment(a: Analysis, s: float, e: float, scores: np.ndarray) -> float:
    times = np.array([f.time for f in a.frames])
    inside = (times >= s) & (times <= e)
    if not inside.any():
        return (s + e) / 2
    motion = np.array([f.motion for f in a.frames])
    # Something happening is what slow motion is for: movement counts as well as a good picture.
    value = scores + 0.02 * np.clip(motion, 0, 25)
    return float(times[inside][np.argmax(value[inside])])


def movement(a: Analysis, s: float, e: float) -> float:
    m = [f.motion for f in a.frames if s <= f.time <= e]
    return float(np.median(m)) if m else 0.0


def slow_down(c: Clip, a: Analysis, scores: np.ndarray) -> None:
    """The clip in slow motion, the same length in the video, centred on its best moment."""
    length = c.seconds()
    f = slow_factor(a.media)
    need = length * f
    centre = best_moment(a, c.start, c.end, scores)
    s = float(np.clip(centre - need / 2, c.start, c.end - need))
    c.start, c.end, c.speed, c.speed_to = round(s, 4), round(s + need, 4), f, None


def free_after(c: Clip, a: Analysis, others: list[Clip], need: float) -> tuple[float, float] | None:
    """A stretch of `need` seconds starting at or before the clip, overlapping no other shot of the same file."""
    lo, hi = 0.4, a.media.duration - 0.4
    taken = [(o.start, o.end) for o in others if o is not c and o.source == c.source]
    for s in [c.start] + [c.start - d for d in np.arange(0.2, need, 0.2)]:
        e = s + need
        if s >= lo and e <= hi and not any(s < te + GAP and ts - GAP < e for ts, te in taken):
            return float(s), float(e)
    return None


def ramp(c: Clip, a: Analysis, others: list[Clip]) -> bool:
    """The clip as a speed ramp, the same length in the video. False when there is not enough footage."""
    length = c.seconds()
    need = length * sum(RAMP) / 2
    span = free_after(c, a, others, need)
    if span is None:
        return False
    c.start, c.end = round(span[0], 4), round(span[1], 4)
    c.speed, c.speed_to = RAMP
    return True


def normal(c: Clip, m: Media) -> None:
    """The clip back at normal speed, the same length in the video."""
    length = c.played()
    centre = (c.start + c.end) / 2
    s = float(np.clip(centre - length / 2, 0, max(0.0, m.duration - length)))
    c.start, c.end, c.speed, c.speed_to = round(s, 4), round(min(s + length, m.duration), 4), 1.0, None


def plan(clips: list[Clip], items: dict[str, Analysis], value: list[float], o: Options, scores_of) -> list[str]:
    """Slow motion, ramps and steadying for a fresh montage. Returns notes for the user."""
    notes = []
    videos = [i for i, c in enumerate(clips) if items[c.source].media.kind == "video"]
    if wants(o, "slow_motion", SLOW):
        n = max(1, min(3, round(len(videos) / 6)))
        picked = sorted((i for i in videos if clips[i].seconds() >= MIN_SLOW), key=lambda i: -value[i])[:n]
        for i in picked:
            slow_down(clips[i], items[clips[i].source], scores_of(items[clips[i].source]))
        if picked:
            notes.append("The best moment is in slow motion." if len(picked) == 1
                         else f"The {len(picked)} best moments are in slow motion.")
        elif o.slow_motion:
            notes.append("No shot was long enough for slow motion.")
    if wants(o, "speed_ramps", RAMPS):
        n = max(1, round(len(videos) / 3)) if o.preset in VELOCITY else max(1, min(3, round(len(videos) / 5)))
        free = [i for i in videos[1:-1] if clips[i].speed == 1 and clips[i].seconds() >= MIN_RAMP]
        free.sort(key=lambda i: -movement(items[clips[i].source], clips[i].start, clips[i].end))
        done = 0
        for i in free:
            if done >= n:
                break
            if not any(clips[j].speed_to for j in (i - 1, i + 1) if 0 <= j < len(clips)):
                done += ramp(clips[i], items[clips[i].source], clips)
        if done:
            notes.append("1 shot rushes in and slows down onto the cut (a speed ramp)." if done == 1
                         else f"{done} shots rush in and slow down onto the cut (speed ramps).")
        elif o.speed_ramps:
            notes.append("There was not enough footage around the shots for speed ramps.")
    if o.steady is not False:
        # Movement is what highlights are made of: only steady what moves more than that kind of video expects.
        limit = max(STEADY_FROM, 0.8 * taste(o.preset).shake_from)
        shaky = [c for c in clips if items[c.source].media.kind == "video"
                 and (o.steady or movement(items[c.source], c.start, c.end) > limit)]
        for c in shaky:
            c.steady = True
        if shaky:
            notes.append("1 hand-held shot was steadied." if len(shaky) == 1 else f"{len(shaky)} hand-held shots were steadied.")
    return notes


def track(frames, s: float, e: float) -> list[tuple[float, float, float]]:
    """Where a face moves across the shot, for the crop to follow. Empty when it stays put (or there is none)."""
    found = [(f.time, *f.face) for f in frames if f.face and s - 0.3 <= f.time <= e + 0.3]
    if len(found) < 3:
        return []
    xs, ys = [p[1] for p in found], [p[2] for p in found]
    if max(xs) - min(xs) < 0.08 and max(ys) - min(ys) < 0.08:
        return []
    return [(round(t, 3), round(x, 3), round(y, 3)) for t, x, y in found][:80]
