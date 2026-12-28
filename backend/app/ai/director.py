"""The effects director: places effects where the song asks for them, the way effects-heavy edits are made.

Editors of music videos and "edits" map the song first: its calm parts, its build-ups and its drop. They hold
things back while it builds and release them exactly on the drop: the colour comes in, the picture flashes and
jolts, the zooms punch on the hardest hits. A strobe can flicker into the drop. Calm parts get softer effects,
such as a warm light leak drifting across a cut. More effects is not better everywhere: they follow the song.

The director runs every time the plan is dressed (after every change), so the effects follow the shots and stay
on the song wherever the cuts move. It needs the song's loudness and hits per beat (Music.energy and .hits).
"""
import numpy as np

from ..schema import Clip, EditPlan
from .cinematic import MIN_RISE, find_drop, smooth

# For each intensity: punches on hits at least this hard, at least this far apart (seconds); jolts likewise;
# whether the colour comes in on the drop; extra flashes as the song gets loud; light leaks in calm parts; a strobe
# into the drop.
RULES = {
    "subtle": {"punch": (0.9, 2.5), "jolt": None, "reveal": False, "flashes": False, "leaks": False, "strobe": False},
    "bold": {"punch": (0.75, 1.0), "jolt": (0.82, 1.6), "reveal": True, "flashes": True, "leaks": True, "strobe": False},
    "extreme": {"punch": (0.6, 0.5), "jolt": (0.68, 0.8), "reveal": True, "flashes": True, "leaks": True, "strobe": True},
}
PUNCH_CLEAR = 0.3  # a punch needs this long inside its shot after it
LEAK_GAP = 5.0  # seconds between light leaks at least
FLASH_GAP = 6.0


def clear(p: EditPlan) -> None:
    p.flashes, p.jolts, p.strobes, p.leaks, p.colour_from = [], [], [], [], None


def spaced(times, gap: float) -> list[float]:
    out = []
    for t in sorted(times):
        if not out or t - out[-1] >= gap:
            out.append(round(float(t), 3))
    return out


def direct(p: EditPlan, on: list[Clip]) -> list[str]:
    """Place the effects for the plan's intensity. Returns what was done, for the notes."""
    clear(p)
    m = p.music
    if p.intensity == "off" or not m or len(m.beats) < 16 or len(m.energy) != len(m.beats):
        return []
    rules = RULES[p.intensity]
    total = sum(c.seconds() for c in on)
    beats = np.array(m.beats) - m.start
    raw = np.array(m.energy, float)
    level, hits = smooth(raw), np.array(m.hits if len(m.hits) == len(m.beats) else [0.0] * len(m.beats), float)
    inside = (beats >= 0.25) & (beats <= total - 0.4)
    if not inside.any():
        return []
    period = float(np.median(np.diff(m.beats)))
    lo, hi = float(level.min()), float(level.max())
    # Measured against the song's own range: a song that is loud nearly throughout still has its few calm parts.
    loud, calm = lo + 0.65 * (hi - lo), lo + 0.35 * (hi - lo)
    done = []

    drop, rise = find_drop(raw)
    t_drop = float(beats[drop]) if drop > 0 and rise >= MIN_RISE else None
    if t_drop is not None and not (1.0 <= t_drop <= total - 1.0):
        t_drop = None
    if t_drop is not None:
        p.flashes.append(round(t_drop, 3))
        p.jolts.append(round(t_drop, 3))
        if rules["reveal"] and 2.5 <= t_drop <= 0.75 * total:
            p.colour_from = round(t_drop, 3)  # held back while it builds, released on the drop
            done.append("black and white until the drop, where the colour comes in")
        blacked = any(abs(b - t_drop) < 0.05 for _, b in p.blackouts)
        if rules["strobe"] and not blacked:
            step = period / 4
            p.strobes = [(round(t_drop - period + k * 2 * step, 3), round(t_drop - period + k * 2 * step + step, 3))
                         for k in range(2)]
            done.append("a strobe flickers into the drop")
        done.append("a flash and a jolt on the drop")

    strong = [(float(beats[i]), float(hits[i]), float(level[i])) for i in np.flatnonzero(inside)]
    threshold, gap = rules["punch"]
    punches = spaced([t for t, h, lv in strong if h >= threshold and lv >= calm], gap)
    if rules["jolt"]:
        jt, jg = rules["jolt"]
        others = [t for t, h, lv in strong if h >= jt and lv >= loud and (t_drop is None or abs(t - t_drop) >= jg)]
        p.jolts = sorted(spaced(others, jg) + p.jolts)
    if rules["flashes"]:  # the start of each loud stretch after a quieter one
        starts = [float(beats[i]) for i in np.flatnonzero(inside)[1:] if level[i] >= loud and level[i - 1] < loud]
        keep = [t for t in starts if t_drop is None or abs(t - t_drop) >= FLASH_GAP / 2]  # the drop keeps its own
        p.flashes = sorted(spaced(keep, FLASH_GAP)[:19] + p.flashes)
    if rules["leaks"]:
        at, cuts = 0.0, []
        for c in on:
            if at > 0.5:
                cuts.append(at)
            at += c.seconds()
        quiet = [t for t in cuts if level[min(len(level) - 1, int(np.searchsorted(beats, t)))] <= calm]
        p.leaks = spaced(quiet, LEAK_GAP)[:6]
        if p.leaks:
            done.append(f"{len(p.leaks)} warm light leak{'s' if len(p.leaks) > 1 else ''} in the calm parts")
    p.jolts = p.jolts[:80]
    n = place_punches(on, punches)
    if n:
        done.append(f"zoom punches on the song's {n} hardest hits")
    return done


def place_punches(on: list[Clip], times: list[float]) -> int:
    """Put punches at these moments of the video, in the shots they fall in, clear of the transitions."""
    at, n = 0.0, 0
    for i, c in enumerate(on):
        length = c.seconds()
        lead = c.transition_seconds / 2 + 0.15 if c.transition not in ("cut", "glitch") else 0.0
        nxt = on[i + 1] if i + 1 < len(on) else None
        tail = (nxt.transition_seconds / 2 if nxt and nxt.transition not in ("cut", "glitch") else 0) + PUNCH_CLEAR
        mine = [round(t - at, 3) for t in times if at + lead - 0.01 <= t < at + length - tail]
        if mine:
            c.punches = sorted(set(c.punches) | set(mine))[:40]
            n += len(mine)
        at += length
    return n
