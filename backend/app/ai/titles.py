"""Titles and text on the picture: an opening title, closing words, and text at chosen moments.

The words come from the form, from a written request (title "Goa 2026"), or from a change request
(change the title to "Goa 2027", add the text "Day 2" at 0:12). Words people want shown must keep their
capitals, so they are read from the request as typed, before anything else lowercases it, and the
phrases that held them are taken out, so "Fast and Furious" in a title never makes the cuts fast.
"""
import re

from pydantic import BaseModel, Field

from ..schema import EditPlan, Title

QUOTE = r"[\"“”]([^\"“”]{1,80})[\"“”]|(?<![\w'])'([^']{1,80})'(?![\w'])"
TIME = r"(?:(\d{1,2}):(\d{2}(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(?:s|secs?|seconds?)\b)"
VERB = r"(?:(?:please |also |and )?(?:add|put|use|show|write|set|make|change|rename|update|give it|call it|name it)\s+(?:it\s+)?(?:with\s+)?(?:a |an |the )?)?"
SAYING = r"\s*(?:saying|that says|which says|reading|with|of|to|as|:|-)?\s*"


class TimedText(BaseModel):
    text: str = Field(min_length=1, max_length=80)
    at: float = Field(ge=0, le=3600)  # seconds into the finished video


class Found(BaseModel):
    """Words to show that a request named. None means it named none."""
    title: str | None = None
    subtitle: str | None = None
    end_text: str | None = None
    texts: list[TimedText] = []
    drop: list[str] = []  # "opening", "ending", "all", or the words of one text, lowercased
    asked_without_words: bool = False


def _q(m: re.Match, first: int) -> str:
    return " ".join((m.group(first) or m.group(first + 1) or "").split())


def _time(m: re.Match, first: int) -> float:
    mins, secs, plain = m.group(first), m.group(first + 1), m.group(first + 2)
    return int(mins) * 60 + float(secs) if mins is not None else float(plain)


PATTERNS = [  # (what, pattern); the quoted words are always groups 1 and 2
    ("drop", r"\b(?:remove|delete|drop|take out|get rid of|hide|lose)\s+(?:the\s+)?(?:text\s+|title\s+|words?\s+)?(?:" + QUOTE + ")"),
    ("subtitle", r"\b(?:and\s+)?(?:with\s+)?(?:a\s+|the\s+)?sub[\s-]?(?:title|heading|line)" + SAYING + "(?:" + QUOTE + ")"),
    ("end_text", VERB + r"\b(?:end(?:ing)?|closing|final)\s+(?:card|text|title|screen|words?|message|line)" + SAYING + "(?:" + QUOTE + ")"),
    ("end_text", r"\b(?:end|finish|close)\w*(?:\s+the\s+video|\s+it)?\s+with\s+(?:the\s+)?(?:text|words?|card|message|line)?\s*(?:" + QUOTE + ")"),
    ("text_at", VERB + r"\b(?:text|words?|caption|title|label)?" + SAYING + "(?:" + QUOTE + r")\s*(?:at|from)\s+" + TIME),
    ("at_text", r"\bat\s+" + TIME + r",?\s+(?:show|put|add|write)\s+(?:the\s+)?(?:text|words?)?\s*(?:" + QUOTE + ")"),
    ("title", VERB + r"\b(?:opening\s+)?(?:title|heading|name)(?:d)?" + SAYING + "(?:" + QUOTE + ")"),
    ("title", r"\b(?:call|name)\s+it\s+(?:" + QUOTE + ")"),
    ("title", r"\btitled\s+([A-Za-z0-9][^,.;!?\"“”]{0,60}?)()(?=\s*(?:[,.;!?]|$|\s+and\s))"),
]


def extract(text: str) -> tuple[Found, str]:
    """The titles and text a request names, and the request with those phrases taken out."""
    found, rest = Found(), text
    for what, pattern in PATTERNS:
        while True:
            m = re.search(pattern, rest, re.I)
            if not m:
                break
            if what == "drop":
                found.drop.append(_q(m, 1).lower())
            elif what == "subtitle":
                found.subtitle = _q(m, 1)
            elif what == "end_text":
                found.end_text = _q(m, 1)
            elif what == "text_at":
                found.texts.append(TimedText(text=_q(m, 1), at=_time(m, 3)))
            elif what == "at_text":
                found.texts.append(TimedText(text=_q(m, 4), at=_time(m, 1)))
            elif found.title is None:
                found.title = _q(m, 1)
            rest = rest[:m.start()] + " " + rest[m.end():]
    low = rest.lower()
    if re.search(r"\b(remove|delete|drop|no|take out|get rid of|hide|without|lose)\s+(?:the\s+|any\s+)?(?:opening\s+)?titles?\b", low):
        found.drop.append("all" if re.search(r"\btitles\b|\ball\b", low) else "opening")
    if re.search(r"\b(remove|delete|drop|no|take out|get rid of|hide|lose)\s+(?:the\s+)?(?:end|ending|closing|final)\s+"
                 r"(?:card|text|title|screen|words?|message)", low):
        found.drop.append("ending")
    if re.search(r"\b(remove|delete|drop|take out|get rid of|hide|lose)\s+(?:all\s+)?(?:the\s+)?(?:text overlays?|on[\s-]screen text|all (?:the )?text)\b", low):
        found.drop.append("all")
    if (not (found.title or found.end_text or found.texts or found.drop)
            and re.search(r"\b(add|put|want|with|give it)\s+(?:a\s+|an\s+|some\s+)?(?:opening\s+|end\s+)?(?:title|text overlay|end card)\b", low)):
        found.asked_without_words = True
    return found, re.sub(r"\s+", " ", rest).strip()


# ---------------------------------------------------------------- the timeline

def spans(plan: EditPlan) -> list[tuple[str, float, float]]:
    """(clip id, start, end) of every clip that is in the video, in seconds of the finished video."""
    out, at = [], 0.0
    for c in plan.clips:
        if c.enabled:
            length = max(1, round((c.end - c.start) * plan.fps)) / plan.fps
            out.append((c.id, at, at + length))
            at += length
    return out


def length_of(plan: EditPlan) -> float:
    s = spans(plan)
    return s[-1][2] if s else 0.0


def shown(plan: EditPlan) -> list[tuple[Title, float, float]]:
    """Every title that is visible, with when it shows. Text on a cut clip is hidden."""
    total, starts = length_of(plan), {cid: s for cid, s, _ in spans(plan)}
    out = []
    for t in plan.titles:
        if t.kind == "opening":
            s = 0.0
        elif t.kind == "ending":
            s = max(0.0, total - t.seconds)
        elif t.clip in starts:
            s = starts[t.clip] + t.offset
        else:
            continue
        e = min(total, s + t.seconds)
        if e - s >= 0.3:
            out.append((t, s, e))
    return out


def place(plan: EditPlan, at: float) -> tuple[str, float]:
    """The clip shown at this moment of the finished video, and how far into it."""
    s = spans(plan)
    at = min(max(0.0, at), s[-1][2] - 0.01)
    for cid, start, end in s:
        if start <= at < end:
            return cid, round(at - start, 3)
    return s[-1][0], 0.0


def new_id(plan: EditPlan) -> str:
    used = {t.id for t in plan.titles}
    n = 1
    while f"x{n}" in used:
        n += 1
    return f"x{n}"


def set_title(plan: EditPlan, kind: str, text: str, sub: str | None = None, seconds: float | None = None) -> str:
    """Put in the opening or ending title, replacing one there. Returns "added" or "changed"."""
    old = next((t for t in plan.titles if t.kind == kind), None)
    total = length_of(plan)
    seconds = seconds or min(3.0 if kind == "opening" else 3.5, max(1.0, total / 3))
    if old:
        old.text = text
        if sub is not None:
            old.sub = sub or None
        return "changed"
    plan.titles.append(Title(id=new_id(plan), kind=kind, text=text, sub=sub or None, seconds=round(seconds, 2)))
    return "added"


def add_text(plan: EditPlan, text: str, at: float, seconds: float = 2.5) -> Title:
    cid, offset = place(plan, at)
    t = Title(id=new_id(plan), kind="text", text=text, clip=cid, offset=offset, seconds=seconds,
              position="bottom" if plan.captions and plan.show_captions else "middle")
    if t.position == "bottom":  # captions are at the bottom: keep clear of them
        t.position = "top" if plan.caption_position == "bottom" else "bottom"
    plan.titles.append(t)
    return t


def retarget(old: EditPlan, new: EditPlan) -> None:
    """Keep the old plan's titles on a freshly made plan. Text goes to whatever is shown at the same moment."""
    when = {t.id: s for t, s, _ in shown(old)}
    new.titles = []
    for t in old.titles:
        t = t.model_copy()
        if t.kind == "text":
            if t.id not in when or not spans(new):
                continue
            t.clip, t.offset = place(new, when[t.id])
        new.titles.append(t)


def clock(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"
