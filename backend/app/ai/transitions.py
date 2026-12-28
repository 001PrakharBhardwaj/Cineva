"""Transitions between shots, and quick zooms on strong beats.

The plan names a style ("smooth", "dynamic", ...) and this module turns it into a transition for every cut
and zoom punches inside shots. It is run again after every change, so transitions follow the shots when they
are cut, moved or swapped. A transition is centred on its cut, so the video's length, its cuts on the beat
and its captions stay exactly where they were.
"""
import numpy as np

from ..schema import Clip, EditPlan, Media, Options, Transition

# Seconds each transition lasts when the shots on both sides are long enough.
LENGTH: dict[Transition, float] = {"dissolve": 0.6, "fade_black": 0.8, "slide": 0.35, "wipe": 0.45, "zoom": 0.35,
                                   "whip": 0.25, "flash": 0.3, "glitch": 0.2}
SHORTEST = 0.15  # a transition shorter than this looks like a glitch: it becomes a cut
SHARE = 0.4  # a transition takes at most this share of the shorter shot beside it
DYNAMIC = ["zoom", "whip", "slide"]  # taken in turn at the bigger moments of a lively edit
PUNCH_SECONDS = 0.3  # a beat zoom lasts this long, so none starts this close to a cut


def choose(o: Options, mode: str, music: bool, files: int = 1) -> tuple[str, bool]:
    """The style and beat zooms the planner uses when the user left them to it."""
    style = o.transitions
    if style == "auto":
        if mode == "talking":
            # Cuts inside speech are expected; anything softer looks like a mistake. Where one recording
            # gives way to the next, a dissolve says "new scene".
            style = "between" if files > 1 else "none"
        else:
            style = "smooth" if o.pace == "relaxed" or (o.shot_seconds or 0) >= 2.5 else "dynamic"
    zooms = o.beat_zooms if o.beat_zooms is not None else (mode == "montage" and music and o.pace != "relaxed"
                                                           and (o.shot_seconds or 2.0) < 2.5)
    return style, bool(zooms and mode == "montage")


def viral(i: int) -> Transition:
    """Trending reels: hard cuts on the beat, a white flash on every fourth (the start of a bar), a glitch between."""
    return "flash" if i % 4 == 0 else "glitch" if i % 4 == 2 else "cut"


def kind_for(style: str, i: int, prev: Clip, c: Clip, photos: set[str], shortest: float) -> Transition:
    if style == "none":
        return "cut"
    if style == "smooth":
        return "dissolve"
    if style == "between":
        return "dissolve" if prev.source != c.source else "cut"
    if style in LENGTH:
        return style
    if style == "viral":
        return viral(i)
    # dynamic: mostly cuts, which keep the energy; a moving transition every fourth cut; soft between
    # a photo and a video, and between long calm shots.
    if prev.source in photos or c.source in photos:
        return "dissolve"
    if i % 4 == 0:
        return DYNAMIC[(i // 4 - 1) % len(DYNAMIC)]
    if shortest >= 2.5:
        return "dissolve"
    return "cut"


def dress(plan: EditPlan, media: dict[str, Media]) -> EditPlan:
    """Give every cut a transition and every shot its beat zooms, from the plan's style."""
    on = [c for c in plan.clips if c.enabled]
    for c in plan.clips:
        c.transition, c.punches = "cut", []
    photos = {k for k, m in media.items() if m.kind == "photo"}
    style = plan.transitions if plan.transitions != "auto" else "none"
    for i in range(1, len(on)):
        prev, c = on[i - 1], on[i]
        shortest = min(prev.seconds(), c.seconds())
        kind = kind_for(style, i, prev, c, photos, shortest)
        seconds = min(LENGTH.get(kind, 0.0), SHARE * shortest)
        if kind != "cut" and seconds >= SHORTEST:
            c.transition, c.transition_seconds = kind, round(seconds, 3)
    if plan.beat_zooms and plan.music and len(plan.music.beats) >= 8:
        punch(plan, on)
    from .director import direct
    direct(plan, on)  # effects placed by the song, for the plan's intensity
    return plan


def punch(plan: EditPlan, on: list[Clip]) -> None:
    """Quick zooms on every fourth beat inside a shot, clear of transitions. A shot that starts with a plain
    cut on such a beat can punch in right on the cut, as quick reels do."""
    beats = np.array(plan.music.beats) - plan.music.start
    strong = beats[beats >= -0.01][::4]
    at = 0.0
    for i, c in enumerate(on):
        length = c.seconds()
        lead = c.transition_seconds / 2 + 0.2 if c.transition not in ("cut", "glitch") else (0.0 if i else 0.2)
        nxt = on[i + 1] if i + 1 < len(on) else None
        tail = (nxt.transition_seconds / 2 if nxt and nxt.transition not in ("cut", "glitch") else 0) + PUNCH_SECONDS + 0.05
        c.punches = [max(0.0, round(float(b - at), 3)) for b in strong if at + lead - 0.01 <= b < at + length - tail][:40]
        at += length
