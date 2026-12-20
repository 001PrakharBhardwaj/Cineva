"""Checks that need to know the real files, run before every render."""
from .schema import EditPlan, Media

MIN_CLIP = 0.08
TOLERANCE = 0.05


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
        elif c.end > m.duration + TOLERANCE:
            bad.append(f"Clip {c.id} ends at {c.end:.2f}s but the video is {m.duration:.2f}s long")
        if c.end - c.start < MIN_CLIP:
            bad.append(f"Clip {c.id} is too short or ends before it starts")
    if not any(c.enabled for c in plan.clips):
        bad.append("Nothing is left in the video: keep at least one part")
    for cap in plan.captions:
        if cap.source not in media:
            bad.append(f"Caption {cap.id} uses a missing file: {cap.source}")
        if any(w.end < w.start for w in cap.words):
            bad.append(f"Caption {cap.id} has a word that ends before it starts")
    if bad:
        raise PlanError(bad)
