"""Checks that need to know the real files, run before every render."""
from .schema import EditPlan, Media

MIN_CLIP = 0.08
TOLERANCE = 0.05
MAX_PHOTO = 20.0  # seconds one photo may stay on screen


class PlanError(ValueError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("; ".join(problems[:5]))


def validate_plan(plan: EditPlan, media: dict[str, Media]) -> None:
    bad = []
    if plan.width % 2 or plan.height % 2:
        bad.append("Output width and height must be even numbers")
    ids = [c.id for c in plan.clips]
    if len(ids) != len(set(ids)):
        bad.append("Two clips share the same id")
    for c in plan.clips:
        m = media.get(c.source)
        if m is None:
            bad.append(f"Clip {c.id} uses a missing file: {c.source}")
        elif m.kind == "music":
            bad.append(f"Clip {c.id} uses the music file as a picture")
        elif m.kind == "photo" and (c.start != 0 or c.end > MAX_PHOTO):
            bad.append(f"Clip {c.id} shows a photo for longer than {MAX_PHOTO:.0f}s")
        elif m.kind == "video" and c.end > m.duration + TOLERANCE:
            bad.append(f"Clip {c.id} ends at {c.end:.2f}s but the video is {m.duration:.2f}s long")
        if m is not None and m.kind == "photo" and (c.speed != 1 or c.speed_to):
            bad.append(f"Clip {c.id} is a photo, which has no speed to change")
        if c.end - c.start < MIN_CLIP:
            bad.append(f"Clip {c.id} is too short or ends before it starts")
    on = [c for c in plan.clips if c.enabled]
    for prev, c in zip(on, on[1:]):
        if c.transition != "cut" and c.transition_seconds > 0.5 * min(prev.seconds(), c.seconds()) + 1e-6:
            bad.append(f"The transition into clip {c.id} is longer than half a shot")
    if not any(c.enabled for c in plan.clips):
        bad.append("Nothing is left in the video: keep at least one part")
    for cap in plan.captions:
        if cap.source not in media:
            bad.append(f"Caption {cap.id} uses a missing file: {cap.source}")
        if any(w.end < w.start for w in cap.words):
            bad.append(f"Caption {cap.id} has a word that ends before it starts")
    tids = [t.id for t in plan.titles]
    if len(tids) != len(set(tids)):
        bad.append("Two titles share the same id")
    for kind in ("opening", "ending"):
        if sum(t.kind == kind for t in plan.titles) > 1:
            bad.append(f"There is more than one {kind} title")
    for t in plan.titles:
        if t.kind == "text" and t.clip not in ids:
            bad.append(f"Text “{t.text}” is on a clip that does not exist")
        if t.kind != "text" and t.clip is not None:
            bad.append(f"The {t.kind} title cannot belong to a clip")
    if plan.music:
        m = media.get(plan.music.source)
        if m is None or m.kind != "music":
            bad.append(f"The music file is missing: {plan.music.source}")
        elif plan.music.start >= m.duration:
            bad.append("The music starts after the song has ended")
    if bad:
        raise PlanError(bad)
