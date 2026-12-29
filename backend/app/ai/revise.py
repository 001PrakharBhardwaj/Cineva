"""Phase 5: change a finished edit with a request in plain words.

"Shorten the intro", "replace the last shot", "make the captions bigger". A request is read into small
changes, each naming one part of the video and what to do with it, and only those parts of the plan
change: everything else, hand edits included, stays as it was. Settings such as the look reuse the
phase 3 reader. Changing the pace, or a montage's length, needs a fresh plan, which is made from the
analysis kept when the video was first made.
"""
import logging
import re
from dataclasses import dataclass, field
from typing import Callable, Literal

import numpy as np
from pydantic import BaseModel, Field

from .. import lettering
from ..schema import CaptionPosition, Clip, EditPlan, Media, Music, Options, TitleStyle, Zoom
from ..validate import MAX_PHOTO, MIN_CLIP
from . import montage as mt
from .base import Analysis
from .request import NUMBERS, Request, fit, look_name, rules_request, said
from .rules import LEEWAY, PUNCH, importance_by_rules, shorten
from .transitions import dress
from . import presets
from . import titles as tt
from . import speed as sp

log = logging.getLogger(__name__)

# "improve" is a complaint such as "the last shot is boring": other footage in a montage, less talk in a talking video.
Action = Literal["remove", "shorten", "lengthen", "restore", "replace", "improve", "move_first", "move_last",
                 "move_earlier", "move_later", "swap", "slow", "ramp", "normal_speed", "freeze", "steady",
                 "reverse", "forwards"]
Where = Literal["intro", "ending", "shot", "about", "file", "at"]
SIZES = ["small", "medium", "large"]
SCRAP = 0.25  # a piece of a part shorter than this is not worth keeping on its own


class Change(BaseModel):
    """One change to one part of the video."""
    action: Action
    where: Where
    number: int | None = None  # shot or part, from 1; below 0 counts from the end (-1 is the last)
    ordinal: bool = False  # "the second shot" counts what is in the video now; "shot 2" counts the list
    other: int | None = None  # the second shot of a swap
    other_ordinal: bool = False
    text: str | None = Field(None, max_length=120)  # words that are said, or a file
    seconds: float | None = Field(None, gt=0, le=600)  # how much; for "at", when in the video


class Revision(BaseModel):
    """Everything a change request asks for."""
    undo: bool = False
    changes: list[Change] = []
    settings: Request = Request()
    caption_step: int = 0  # 1 bigger, -1 smaller
    music: Literal["on", "off", "louder", "quieter"] | None = None
    sound: Literal["louder", "quieter"] | None = None  # the clips' own sound
    length_step: int = 0  # -1 shorter, 1 longer, when no length is given
    song_shift: int = 0  # -1 an earlier part of the song, 1 a later one
    drop_titles: list[str] = []  # "opening", "ending", "all", or the words of one text, lowercased
    title_style: TitleStyle | None = None
    title_position: CaptionPosition | None = None
    fonts: dict[str, str] = {}  # "titles", "captions", "lyrics" or "all": a font of the library
    title_color: str | None = None
    unread: list[str] = []  # parts of the request nothing understood

    def empty(self) -> bool:
        s = self.settings
        return not (self.undo or self.changes or self.caption_step or self.music or self.sound or self.length_step
                    or self.drop_titles or self.title_style or self.title_position or self.fonts or self.title_color
                    or s.unsupported
                    or any(getattr(s, k) not in (None, []) for k in Request.model_fields if k != "unsupported"))


# ---------------------------------------------------------------- reading

SMALL = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "eleven": 11, "twelve": 12}
ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
           "ninth": 9, "tenth": 10, "last": -1, "final": -1, "penultimate": -2}
UNIT = r"(?:shots?|clips?|parts?|scenes?|photos?|pictures?|pics?|images?|videos?|bits?|sections?|moments?|cuts?)"
NUM = r"(\d{1,4}|" + "|".join(SMALL) + r")"
ORD = r"(second[\s-]+(?:to[\s-]+)?last|" + "|".join(ORDINAL) + r")"
AMOUNT = r"(\d+(?:\.\d+)?|half a|an?|" + "|".join(SMALL) + r")"
SECS = r"\s*(?:s|secs?|seconds?)\b"
VERBS = (r"(?:cut|remove|delete|drop|shorten|trim|make|move|put|replace|swap|switch|bring|add|use|start|end|open|"
         r"close|finish|change|turn|give|keep|lengthen|extend|get|take|lose|skip|mute|set|hold|show|hide|undo|"
         r"stabili[sz]e|steady|freeze|slow|speed|play|clean|ramp|reverse|rewind)")
# Words that start a new setting after "and": "bigger captions and warmer colours", "warm and no zooms".
SETTING = (r"(?:no|less|more|bigger|smaller|larger|warmer|cooler|colder|brighter|darker|louder|quieter|softer|faster|"
           r"slower|shorter|longer|the (?:captions?|subtitles?|music|song|colou?rs?|look|zooms?))")
UNDO = r"^(undo|go back|revert|change it back|put it back the way it was|previous version)\b|\bundo (that|the last|it|my)\b"
SAYS = r"(?:say|said|says|saying|mention\w*|talk\w* about|speak\w* about)"

ACTIONS: list[tuple[Action, str]] = [  # checked in this order
    ("forwards", r"\bforwards?\b|\bnot (backwards|in reverse|reversed)\b|\bun-?reverse"),
    ("reverse", r"\bbackwards?\b|\breverse[ds]?\b|\brewind|\bin reverse\b"),
    ("normal_speed", r"\b(normal|original|regular|real[\s-]time|usual) speed\b|\b(no|without|not in|take (out )?the) "
                     r"(more )?(slow[\s-]*mo\w*|speed[\s-]*ramps?|ramps?)\b|\bun-?slow|\bspeed (it )?back up\b"),
    ("slow", r"\bslow[\s-]*mo|\bslow (it |that |this |them )?down\b|\bin slow\b"),
    ("ramp", r"\bspeed[\s-]*ramp|\bramp\b"),
    ("freeze", r"\bfreeze|\bfrozen\b|\bhold (on )?the last frame"),
    ("steady", r"\bstabili[sz]|\bsteady|\bsteadier|\bless shaky|\b(fix|remove|reduce|smooth( out)?)( the)? (camera )?shak"),
    ("improve", r"\b(boring|dull|bad|ugly|blurry|weak|meh|awful|terrible|not great|not good|hate|don'?t like|"
                r"doesn'?t work|looks off)\b"),
    ("restore", r"\b(bring|put|add|get) (it |them |that |this )?back\b|\brestore|\breinstate|\bun-?cut|\bun-?delete|"
                r"\bre-?add|\bkeep\b|\bdon'?t cut\b"),
    ("replace", r"\breplace|\bswap\b|\bchange\b|\bdifferent\b|\banother\b|\bsomething else\b|\bnew (shot|clip)|\binstead\b"),
    ("shorten", r"\bshort|\btrim|\btighten|\bcut (it |that |this )?down|\bless long|\btoo long|\bquicker|\bfaster|"
                r"\breduce|\bsnappier|\bdrags?\b"),
    ("lengthen", r"\blong|\bextend|\bhold\b|\bmore time\b|\bslower|\bstay\b|\btoo short|\bmore of\b"),
    ("remove", r"\bcut|\bremove|\bdelete|\bdrop|\bget rid|\blose\b|\bskip|\btake (it |that |this )?out|\bwithout|"
               r"\bno\b|\bdon'?t (want|need|like)|\bditch|\bkill|\b(should|has to|needs to|must) go\b"),
]


def number(word: str) -> float:
    if word[0].isdigit():
        return float(word)
    return SMALL.get(word) or NUMBERS.get(word, 1)


def ordinal(word: str) -> int:
    return -2 if word.startswith("second") and "last" in word else ORDINAL[word]


def amount(t: str) -> float | None:
    """How many seconds to add or take away: "by 2 seconds", "3 seconds shorter"."""
    m = (re.search(r"\bby (?:about |around |roughly )?" + AMOUNT + SECS, t)
         or re.search(r"\b" + AMOUNT + SECS + r" (?:shorter|longer|less|more|off)\b", t))
    return min(600.0, number(m.group(1))) if m else None


def normalise(text: str) -> str:
    t = text.lower().replace("’", "'").replace("‘", "'")
    t = re.sub(r"\s+", " ", t).strip()
    return re.sub(r"^(please |can you |could you |would you |i want you to |i'd like you to |i want to )+", "", t)


def clauses(t: str) -> list[str]:
    parts = re.split(r"\s*(?:[;!?\n]+|\.(?=\s|$)|,\s*(?:and\s+|then\s+)?|\s+and\s+then\s+|\s+then\s+|"
                     r"\s+and\s+(?=(?:also\s+)?(?:" + VERBS + "|" + SETTING + r")\b))\s*", t)
    return [p.strip(" .,") for p in parts if p and p.strip(" .,")]


def quoted(t: str) -> str | None:
    m = (re.search(r"[\"“”]([^\"“”]{2,100})[\"“”]", t) or re.search(r"(?:^|\s)'([^']{2,100})'(?:\s|$)", t))
    return m.group(1).strip() if m else None


def find_target(t: str, names: dict[str, str]) -> dict | None:
    """Which part of the video a clause is about, or None for the whole video."""
    m = re.search(r"\bat (\d{1,2}):(\d{2}(?:\.\d)?)\b", t)
    if m:
        return {"where": "at", "seconds": max(0.01, int(m.group(1)) * 60 + float(m.group(2)))}
    m = re.search(r"\b(?:at|around) (?:the )?(\d+(?:\.\d+)?)" + SECS + r"(?! (?:shorter|longer|less|more|off))", t)
    if m and not re.search(r"\b(by|first|last|opening|closing|final) (?:about |around )?" + re.escape(m.group(1)), t):
        return {"where": "at", "seconds": max(0.01, float(m.group(1)))}
    m = re.search(r"\b(?:first|opening|starting) " + AMOUNT + SECS, t)
    if m:
        return {"where": "intro", "seconds": number(m.group(1)), "range": True}
    m = re.search(r"\b(?:last|final|closing) " + AMOUNT + SECS, t)
    if m:
        return {"where": "ending", "seconds": number(m.group(1)), "range": True}
    words = quoted(t)
    if words:
        return {"where": "about", "text": words}
    m = (re.search(r"\b(?:part|bit|section|sentence|line|moment)s? (?:about|on|where (?:i|we|you|he|she|they) " + SAYS +
                   r"|that says|saying|with) (.{2,100})$", t)
         or re.search(r"\bwhere (?:i|we|you|he|she|they) " + SAYS + r" (.{2,100})$", t))
    if m:
        return {"where": "about", "text": m.group(1).strip(" .,'\"")}
    m = re.search(r"\b" + UNIT + r" (?:number |no\.? ?|#)?" + NUM + r"\b", t) or re.search(r"#(\d{1,4})\b", t)
    if m:
        return {"where": "shot", "number": int(number(m.group(1)))}
    m = re.search(r"\b" + ORD + r" (?:one\b|" + UNIT + ")", t)
    if m:
        return {"where": "shot", "number": ordinal(m.group(1)), "ordinal": True}
    for file, name in names.items():
        stem = re.sub(r"\.[a-z0-9]{2,5}$", "", name.lower())
        if len(stem) >= 3 and (stem in t or name.lower() in t):
            return {"where": "file", "text": file}
    if said(t, r"\b(intro|introduction|opening|beginning|start)\b"):
        return {"where": "intro"}
    if said(t, r"\b(ending|end|outro|conclusion|closing|close|sign[\s-]?off)\b"):
        return {"where": "ending"}
    return None


def shot_target(t: str, names) -> dict | None:
    """A target where the word "shot" may be left out: "swap the first and the last"."""
    tgt = find_target(t, names)
    if tgt is None and re.search(r"\b" + ORD + r"\b", t):
        tgt = find_target(t + " shot", names)
    if tgt is None and re.fullmatch(r"(?:the )?" + NUM, t.strip()):
        tgt = {"where": "shot", "number": int(number(t.strip().removeprefix("the ")))}
    return tgt


def change(action: Action, tgt: dict, t: str) -> Change:
    tgt = dict(tgt)
    tgt.pop("range", None)
    if action == "shorten" and tgt.get("seconds") and tgt["where"] in ("intro", "ending"):
        action = "remove"  # "shorten the intro by 2 seconds" takes the first 2 seconds away
    how_much = amount(t)
    if how_much and tgt["where"] != "at" and not tgt.get("seconds"):
        tgt["seconds"] = how_much
    return Change(action=action, **tgt)


COLOURS = {"white": "#ffffff", "black": "#111111", "yellow": "#ffd400", "gold": "#f5c86b", "golden": "#f5c86b",
           "red": "#ff3b3b", "pink": "#ff6ec8", "orange": "#ff8a1f", "green": "#3ddc84", "blue": "#3fa9ff",
           "purple": "#a259ff", "cyan": "#2de2e6"}


def read_font(c: str, rev: Revision) -> bool:
    """A font of the library named for the titles, the captions, the lyrics, or all text: "captions in Bangers"."""
    f = lettering.find(c)
    if not f or not said(c, r"\bfonts?\b|\btype ?face\b|\bletter(ing|s)?\b|\btitles?\b|\bcaptions?\b|\bsubtitles?\b"
                                r"|\blyrics?\b|\btext\b|\bwords\b|\bheading\b|\bwritten\b"):
        return False
    targets = [k for k, pattern in [("captions", r"\b(captions?|subtitles?)\b"), ("lyrics", r"\blyrics?\b"),
                                    ("titles", r"\btitles?\b|\btext\b|\bheading\b")] if said(c, pattern)]
    for t in targets or ["all"]:
        rev.fonts[t] = f.id
    return True


def read_settings(c: str, rev: Revision) -> bool:
    """Captions, music, sound, colour and zooms are not parts of the video. True when the clause was one of them."""
    def take(r: Request):
        for k in Request.model_fields:
            v = getattr(r, k)
            if k == "unsupported":
                rev.settings.unsupported += [u for u in v if u not in rev.settings.unsupported]
            elif v is not None:
                setattr(rev.settings, k, v)

    if read_font(c, rev):
        return True
    if said(c, r"\btitles?\b|\bend (card|text|screen)\b|\btext overlays?\b|\ball (the )?text\b|\bon[\s-]screen text\b"):
        m = re.search(r"\b(" + "|".join(COLOURS) + r")\b", c)
        if m and said(c, r"\b(make|turn|colou?r|change|in)\b"):
            rev.title_color = COLOURS[m.group(1)]
        for pattern, style in [(r"\b(elegant|classy|fancy|serif|italic|wedding|script)\b", "elegant"),
                               (r"\b(simple|minimal|clean|plain|thin|light)\b", "minimal"),
                               (r"\b(bold|strong|punchy|thick|heavy)\b", "bold")]:
            if said(c, pattern):
                rev.title_style = style
                break
        m = re.search(r"\b(?:to|at|on|in) the (top|middle|cent(?:er|re)|bottom)\b|\b(higher|up|lower|down)\b", c)
        if m:
            word = m.group(1) or m.group(2)
            rev.title_position = {"higher": "top", "up": "top", "lower": "bottom", "down": "bottom"}.get(
                word, "middle" if word.startswith("cent") else word)
        if not (rev.title_style or rev.title_position or rev.drop_titles or rev.settings.title or rev.settings.end_text
                or rev.settings.texts or rev.settings.unsupported or rev.title_color):
            rev.unread.append(c)
        return True
    if said(c, r"\b(later|earlier|next|previous|different|another|other) (part|bit|section) of the (song|music|track)"):
        rev.song_shift = -1 if said(c, r"\b(earlier|previous)\b") else 1
        return True
    tune = plain_request(c)
    if tune.song_part or tune.song_start is not None:
        take(tune)
        return True
    bars = plain_request(c)
    if bars.letterbox is not None or bars.energy_cuts is not None or bars.intensity or bars.glow is not None:
        take(bars)
        return True
    if said(c, r"\blyric"):
        r = plain_request(c)
        if r.lyrics is None:
            rev.unread.append(c)
        take(r)
        return True
    if said(c, r"\btransitions?\b|\bdissolves?\b|\bcross[\s-]?fad|\bbeat zooms?|\bzoom punch|\bon the beats?\b|"
               r"\bdips? to black|\bflash(es)?\b|\bglitch") or plain_request(c).shake is not None:
        r = plain_request(c)
        if r.transitions is None and r.beat_zooms is None and r.shake is None:
            rev.unread.append(c)
        take(r)
        return True
    if said(c, r"\b(captions?|subtitles?|subs)\b"):
        r = plain_request(c)
        if said(c, r"\b(bigger|larger|increase|grow|enlarge)\b"):
            rev.caption_step, r.caption_size = 1, None
        elif said(c, r"\b(smaller|tinier|decrease|shrink|reduce)\b"):
            rev.caption_step, r.caption_size = -1, None
        if said(c, r"\b(to|at|on) the top\b|\b(up|higher)\b"):
            r.caption_position = "top"
        elif said(c, r"\b(to|at|in) the (middle|cent(er|re))\b"):
            r.caption_position = "middle"
        elif said(c, r"\b(to|at|on) the bottom\b|\b(down|lower)\b"):
            r.caption_position = "bottom"
        if r.captions is None and said(c, r"\b(add|show|turn on|bring back|put back|want)\b"):
            r.captions = True
        if not (r.captions is not None or r.caption_size or r.caption_position or rev.caption_step):
            rev.unread.append(c)
        take(r)
        return True
    if said(c, r"\b(music|song|track|soundtrack)\b"):
        r = plain_request(c)
        if said(c, r"\b(no|remove|drop|without|turn off|mute|lose|delete|cut|take out|get rid of|switch off)\b"):
            rev.music = "off"
        elif said(c, r"\b(louder|up|higher|increase|more|boost)\b"):
            rev.music = "louder"
        elif said(c, r"\b(quieter|softer|lower|down|decrease|less|reduce)\b"):
            rev.music = "quieter"
        elif said(c, r"\b(add|back|turn on|use|keep|want|switch on)\b"):
            rev.music = "on"
        elif r.keep_sound is None:
            rev.unread.append(c)
        take(r)
        return True
    if said(c, r"\b(original|own|natural|ambient|background) (sound|audio|noise)\b|\b(voice|voices|speech|talking|"
               r"audio|sound|volume)\b"):
        r = plain_request(c)
        if r.sound_effects is not None or r.clean_sound is not None:  # "add sound effects", "clean up the audio"
            take(r)
            return True
        if said(c, r"\b(louder|up|higher|increase|boost|more)\b"):
            rev.sound = "louder"
        elif said(c, r"\b(quieter|softer|lower|down|decrease|less|reduce)\b"):
            rev.sound = "quieter"
        elif r.keep_sound is None and not r.unsupported:
            return False
        take(r)
        return True
    for word, look in [(r"\bwarmer\b", "warm"), (r"\b(cooler|colder|bluer)\b", "cool"), (r"\bbrighter\b", "bright"),
                       (r"\b(darker|moodier)\b", "moody"), (r"\bmore (colou?rful|saturated|vivid|vibrant)\b", "vivid")]:
        if said(c, word):
            rev.settings.look = look
            break
    else:
        look = None
    if said(c, r"\b(less|fewer|no|remove|without|stop|don'?t|turn off) (the |any )?zoom|\bstop zooming\b"):
        rev.settings.zooms = False
    elif said(c, r"\b(more|add|put back|bring back) (the |some )?zoom"):
        rev.settings.zooms = True
    elif look is None:
        return False
    return True


def read_moves(c: str, rev: Revision, names) -> bool:
    m = re.search(r"\b(?:swap|switch|exchange|flip) (.+?) (?:and|with|for) (.+)$", c)
    if m:
        a, b = shot_target(m.group(1), names), shot_target(m.group(2), names)
        if a and b and a["where"] == b["where"] == "shot":
            rev.changes.append(Change(action="swap", where="shot", number=a["number"], ordinal=a.get("ordinal", False),
                                      other=b["number"], other_ordinal=b.get("ordinal", False)))
            return True
    for pattern, action in [
        (r"\b(?:move|put|place|bring|take|shift) (.+?) (?:to|at|in) (?:the )?(?:very )?(?:start|beginning|front|top)\b", "move_first"),
        (r"\b(?:move|put|place|bring|take|shift) (.+?) (?:first)\b", "move_first"),
        (r"\b(?:move|put|place|bring|take|shift) (.+?) (?:to|at) (?:the )?(?:very )?(?:end|back|bottom)\b", "move_last"),
        (r"\b(?:move|put|place|bring|take|shift) (.+?) (?:last)\b$", "move_last"),
        (r"\b(?:start|open|begin|kick off)(?: the video| it)? with (.+)$", "move_first"),
        (r"\b(?:end|finish|close)(?: the video| it)? with (.+)$", "move_last"),
        (r"\b(?:move|shift|put) (.+?) (?:earlier|up|forward|sooner|before)\b", "move_earlier"),
        (r"\b(?:move|shift|put) (.+?) (?:later|down|backwards?|back|after)\b", "move_later"),
    ]:
        m = re.search(pattern, c)
        if not m:
            continue
        if action in ("move_first", "move_last") and said(m.group(1), r"\b(best|strongest|most|nicest|coolest)\b"):
            return False  # "start with the best shot": a setting the phase 3 reader knows
        tgt = shot_target(m.group(1), names)
        if tgt:
            tgt.pop("range", None)
            rev.changes.append(Change(action=action, **tgt))
            return True
    return False


def plain_request(c: str) -> Request:
    """A clause read as settings. A kind of video is only taken when asked for in so many words (see wants_preset):
    "cut the party scene" names a part, it does not ask for a party video."""
    r = rules_request(c)
    r.preset = r.title = r.subtitle = r.end_text = None  # titles were read from the request as typed
    r.texts = []
    return r


PRESET_ASK = (r"\b(make|turn|change|edit|redo|remake|re-make|style|do)\b.{0,20}\b(it|this|the video|the edit|everything)\b"
              r"|\b(more |look |feel )?like an? |\binto an? |\b(style|vibe|feel|version|mode)\b")


def wants_preset(c: str):
    """The kind of video a clause asks to change to, such as "make it a travel video"."""
    return presets.detect(c) if said(c, PRESET_ASK) else None


def read_clause(c: str, rev: Revision, names: dict[str, str]) -> None:
    preset = wants_preset(c)
    if preset:
        rev.settings.preset = preset
        return
    if plain_request(c).open_with_best:  # "start with the best shot" is a setting, not a part
        rev.settings.open_with_best = True
        return
    if read_settings(c, rev) or read_moves(c, rev, names):
        return
    tgt = find_target(c, names)
    if tgt:
        action = next((a for a, pattern in ACTIONS if said(c, pattern)), None)
        if action is None and tgt.get("range"):
            action = "remove"
        if action is None:
            rev.unread.append(c)
        else:
            rev.changes.append(change(action, tgt, c))
        return
    # No part named: the whole video.
    r = plain_request(c)
    if r.length is None:
        if said(c, r"\b(shorter|shorten|tighten|trim|too long|cut (it )?down|less long)\b"):
            rev.length_step = -1
        elif said(c, r"\b(longer|lengthen|extend|too short)\b"):
            rev.length_step = 1
    if r.pace is None and r.speed is None:
        if said(c, r"\b(faster|quicker|snappier|more energetic|punchier|more cuts)\b"):
            r.pace = "fast"
        elif said(c, r"\b(slower|calmer|more relaxed|slow (it )?down|fewer cuts)\b"):
            r.pace = "relaxed"
    before = rev.model_dump()
    for k in Request.model_fields:
        v = getattr(r, k)
        if k == "unsupported":
            rev.settings.unsupported += [u for u in v if u not in rev.settings.unsupported]
        elif v is not None:
            setattr(rev.settings, k, v)
    if rev.model_dump() == before and not rev.length_step:
        rev.unread.append(c)


def read_change(text: str, names: dict[str, str]) -> Revision:
    """Read a change request with fixed rules. names maps each file to what the user called it."""
    # Words to show on screen keep their capitals, so they are read before the rest is lowercased.
    found, text = tt.extract(text)
    rev = Revision(drop_titles=found.drop)
    rev.settings.title, rev.settings.subtitle, rev.settings.end_text = found.title, found.subtitle, found.end_text
    rev.settings.texts = found.texts
    if found.asked_without_words:
        rev.settings.unsupported.append("a title without its words (write them in quotes, for example: "
                                        "change the title to “Goa 2026”)")
    t = normalise(text)
    if not t and not rev.empty():
        return rev
    if said(t, UNDO):
        rev.undo = True
        return rev
    subject = None
    for c in clauses(t):
        # "make the captions bigger and move them to the top": "them" is still the captions.
        if subject and said(c, r"\b(them|they|it|those)\b") and not said(c, r"\b(captions?|subtitles?|music|song|titles?)\b"):
            c = re.sub(r"\b(them|they|it|those)\b", subject, c, count=1)
        m = re.search(r"\b(captions?|subtitles?|music|song|titles?)\b", c)
        subject = m.group(1) if m else None
        read_clause(c, rev, names)
    return rev


# ---------------------------------------------------------------- applying

@dataclass
class Context:
    """What applying a change needs to know besides the plan."""
    mode: Literal["talking", "montage"]
    media: dict[str, Media]
    options: Options
    names: dict[str, str] = field(default_factory=dict)
    items: list[Analysis] | None = None  # the analysis kept from when the video was first made
    song: mt.Song | None = None
    first_music: Music | None = None  # the song as first planned, to switch the music back on
    judge: Callable[[list[str]], list[int]] | None = None  # importance 1 to 5 of sentences, from the local model
    replan: Callable[[Options], EditPlan] | None = None


@dataclass
class Outcome:
    plan: EditPlan | None  # None when nothing could be changed
    options: Options
    done: list[str]
    not_done: list[str]


def clock(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"


class Editing:
    def __init__(self, plan: EditPlan, ctx: Context):
        self.old, self.p, self.ctx = plan, plan.model_copy(deep=True), ctx
        self.o = ctx.options
        self.montage = ctx.mode == "montage"
        self.done: list[str] = []
        self.not_done: list[str] = []
        self.option_changes: dict = {}

    # --- the timeline

    def on(self) -> list[Clip]:
        return [c for c in self.p.clips if c.enabled]

    def length(self) -> float:
        return sum(c.seconds() for c in self.on())

    def timeline(self) -> list[tuple[Clip, float, float]]:
        out, at = [], 0.0
        for c in self.on():
            out.append((c, at, at + c.seconds()))
            at += c.seconds()
        return out

    def is_photo(self, c: Clip) -> bool:
        return self.ctx.media[c.source].kind == "photo"

    def period(self) -> float | None:
        beats = self.p.music.beats if self.p.music else []
        return float(np.median(np.diff(beats))) if len(beats) >= 8 else None

    def on_beat(self, seconds: float) -> float:
        """With music, lengths change by whole beats, so every later cut stays on the beat."""
        per = self.period()
        return max(1, round(seconds / per)) * per if per else seconds

    def name(self, c: Clip) -> str:
        if self.montage:
            return f"shot {self.p.clips.index(c) + 1}"
        for x, s, _ in self.timeline():
            if x is c:
                return f"the part at {clock(s)}"
        return "that part"

    def new_id(self, base: str) -> str:
        ids, k = {c.id for c in self.p.clips}, 2
        while f"{base}-{k}" in ids:
            k += 1
        return f"{base}-{k}"

    def shot(self, n: int, counted_on: bool) -> Clip | None:
        """A shot by its number in the list, or a part by its place in the video."""
        if self.montage and n > 0 and not counted_on:
            pool, total = self.p.clips, f"the list has {len(self.p.clips)}"
        else:
            pool = [c for c in self.on() if self.montage or c.kind == "keep"]
            total = f"the video has {len(pool)}"
        i = n - 1 if n > 0 else len(pool) + n
        if not 0 <= i < len(pool):
            word = "shot" if self.montage else "part"
            self.not_done.append(f"there is no {word} {n if n > 0 else 'that far from the end'}: {total}")
            return None
        return pool[i]

    # --- talking videos: sentences and words

    def words(self, source: str):
        return sorted((w for cap in self.p.captions if cap.source == source for w in cap.words), key=lambda w: w.start)

    def sentences(self) -> list[tuple[str, float, float, str, bool]]:
        """(source, start, end, text, still in the video) for every sentence."""
        from .ollama import say, sentences
        out = []
        for s in sentences(self.p.captions):
            words = [w for cap in s for w in cap.words]
            src = s[0].source
            seen = any(c.source == src and c.start <= (w.start + w.end) / 2 < c.end for c in self.on() for w in words)
            out.append((src, words[0].start, words[-1].end, say(s), seen))
        return out

    def gap_before(self, source: str, t: float) -> float:
        ends = [w.end for w in self.words(source) if w.end <= t + 0.01]
        return (max(ends) + t) / 2 if ends and max(ends) < t else (0.0 if not ends else t)

    def gap_after(self, source: str, t: float) -> float:
        starts = [w.start for w in self.words(source) if w.start >= t - 0.01]
        return (min(starts) + t) / 2 if starts and min(starts) > t else (float("inf") if not starts else t)

    def snap(self, source: str, t: float) -> float:
        """Move a cut that lands inside a word to the nearer edge of that word."""
        for w in self.words(source):
            if w.start < t < w.end:
                return w.start if t - w.start < w.end - t else w.end
        return t

    # --- cutting

    def cut_span(self, c: Clip, s: float, e: float) -> float:
        """Take source seconds s to e out of one part. Returns the seconds removed."""
        s, e = max(s, c.start), min(e, c.end)
        if e - s < MIN_CLIP:
            return 0.0
        length = c.end - c.start
        if self.is_photo(c):
            left = length - (e - s)
            if left < SCRAP:
                c.enabled = False
                return length
            c.end = round(left, 4)
            return e - s
        before, after = s - c.start >= SCRAP, c.end - e >= SCRAP
        if not before and not after:
            c.enabled = False
            return length
        if before and after:
            tail = c.model_copy(update={"id": self.new_id(c.id), "start": round(e, 4), "fade_in": False})
            c.end, c.fade_out = round(s, 4), False
            self.p.clips.insert(self.p.clips.index(c) + 1, tail)
            return e - s
        if before:
            removed, c.end = c.end - s, round(s, 4)
        else:
            removed, c.start = e - c.start, round(e, 4)
        return removed

    def cut_output(self, a: float, b: float) -> float:
        """Take output seconds a to b out of the video."""
        removed = 0.0
        for c, s, e in self.timeline():
            lo, hi = max(a, s), min(b, e)
            if hi - lo <= 0.01:
                continue
            src_lo, src_hi = c.start + lo - s, c.start + hi - s
            if not self.montage:
                src_lo, src_hi = self.snap(c.source, src_lo), self.snap(c.source, src_hi)
            removed += self.cut_span(c, src_lo, src_hi)
        return removed

    def cut_source(self, source: str, s: float, e: float) -> float:
        return sum(self.cut_span(c, s, e) for c in list(self.on()) if c.source == source and c.start < e and c.end > s)

    def leaves_something(self, undo_to: list[Clip]) -> bool:
        if self.on():
            return True
        self.p.clips = undo_to
        self.not_done.append("that would leave nothing in the video")
        return False

    # --- one change

    def apply(self, ch: Change) -> None:
        before = [c.model_copy() for c in self.p.clips]
        handler = getattr(self, f"do_{ch.action}")
        handler(ch)
        self.leaves_something(before)

    def parts(self, ch: Change) -> list[Clip] | None:
        """The parts a change is about."""
        if ch.where == "shot":
            c = self.shot(ch.number or 1, ch.ordinal)
            return [c] if c else None
        if ch.where == "file":
            mine = [c for c in self.p.clips if c.source == ch.text]
            if not mine:
                self.not_done.append(f"{self.ctx.names.get(ch.text, ch.text)} is not used in the video")
            return mine or None
        if ch.where == "at":
            for c, s, e in self.timeline():
                if s <= ch.seconds < e:
                    return [c]
            self.not_done.append(f"the video is only {clock(self.length())} long")
            return None
        on = [c for c in self.on() if self.montage or c.kind == "keep"] or self.on()
        if ch.where == "intro":
            return [on[0]]
        if ch.where == "ending":
            return [on[-1]]
        return None

    def spoken(self, ch: Change, want_seen: bool | None = True):
        """The sentence spans a talking-video change is about: (source, start, end, text)."""
        said_ = self.sentences()
        if ch.where in ("intro", "ending"):
            seen = [s for s in said_ if s[4]]
            if not seen:
                return []
            return [seen[0] if ch.where == "intro" else seen[-1]]
        if ch.where == "about":
            words = [w for w in re.findall(r"[\w']+", (ch.text or "").lower()) if w not in ("the", "a", "an")]
            if not words:
                return []
            found = []
            for s in said_:
                have = re.findall(r"[\w']+", s[3].lower())
                if all(any(h.startswith(w) or w.startswith(h) and len(h) >= 3 for h in have) for w in words):
                    if want_seen is None or s[4] == want_seen:
                        found.append(s)
            return found
        return []

    def do_remove(self, ch: Change) -> None:
        if ch.seconds and ch.where in ("intro", "ending"):
            n = self.on_beat(ch.seconds) if self.montage else ch.seconds
            total = self.length()
            if n >= total - 0.3:
                self.not_done.append(f"the video is only {total:.1f} seconds long")
                return
            got = self.cut_output(0, n) if ch.where == "intro" else self.cut_output(total - n, total)
            self.done.append(f"cut the {'first' if ch.where == 'intro' else 'last'} {got:.1f} seconds")
            return
        if not self.montage and ch.where in ("intro", "ending", "about"):
            spans = self.spoken(ch)
            if not spans:
                if ch.where == "about":
                    self.not_done.append(f"nothing said in the video matches “{ch.text}”")
                    return
            else:
                got = 0.0
                for src, s, e, text, _ in spans:
                    lo = 0.0 if ch.where == "intro" else self.gap_before(src, s)
                    hi = float("inf") if ch.where == "ending" else self.gap_after(src, e)
                    got += self.cut_source(src, lo, hi)
                what = {"intro": "the opening sentence", "ending": "the closing sentence"}.get(
                    ch.where, f"the part where you say “{ch.text}”" if len(spans) == 1 else f"{len(spans)} parts that say “{ch.text}”")
                self.done.append(f"cut {what} ({got:.1f} seconds)")
                return
        if ch.where == "about":
            self.not_done.append("choosing shots by what is in them (the editor judges sharpness, light and steadiness, not content)")
            return
        parts = self.parts(ch)
        if not parts:
            return
        if all(not c.enabled for c in parts):
            self.not_done.append(f"{self.name(parts[0])} is already cut")
            return
        names = [self.name(c) for c in parts if c.enabled]
        for c in parts:
            c.enabled = False
        self.done.append("cut " + (names[0] if len(names) == 1 else
                                   f"every shot from {self.ctx.names.get(ch.text, ch.text)}" if ch.where == "file" else
                                   ", ".join(names)))

    def do_restore(self, ch: Change) -> None:
        if not self.montage and ch.where == "about":
            spans = self.spoken(ch, want_seen=False)
            if not spans:
                self.not_done.append(f"there is no cut part that says “{ch.text}”" if self.spoken(ch, None) == []
                                     else f"the part that says “{ch.text}” is already in the video")
                return
            back = [c for c in self.p.clips if not c.enabled and c.kind == "keep"
                    and any(c.source == src and c.start < e and c.end > s for src, s, e, *_ in spans)]
            for c in back:
                c.enabled = True
            self.done.append(f"brought back the part where you say “{ch.text}”")
            return
        if ch.where in ("intro", "ending"):
            back = self.neighbours(ch.where, every=True)
            if not back:
                self.not_done.append(f"nothing was cut {'before the start' if ch.where == 'intro' else 'after the end'}")
                return
            for c in back:
                c.enabled = True
            self.done.append(f"brought back {sum(c.end - c.start for c in back):.1f} seconds at the "
                             f"{'start' if ch.where == 'intro' else 'end'}")
            return
        parts = self.parts(ch)
        if not parts:
            return
        if all(c.enabled for c in parts):
            self.not_done.append(f"{self.name(parts[0])} is already in the video")
            return
        for c in parts:
            c.enabled = True
        self.done.append(f"brought back {self.name(parts[0]) if len(parts) == 1 else f'{len(parts)} shots'}")

    def neighbours(self, where: str, every: bool) -> list[Clip]:
        """Cut parts just before the start or just after the end of what is in the video."""
        clips = self.p.clips if where == "intro" else self.p.clips[::-1]
        out = []
        for c in clips:
            if c.enabled:
                break
            if c.kind == "keep" or self.montage:
                out.append(c)
        if not every:
            out = out[:1]
        return out if where == "intro" else out[::-1]

    def do_shorten(self, ch: Change) -> None:
        if not self.montage:
            if ch.where in ("intro", "ending"):
                self.do_remove(ch)  # a talking video's intro is shortened by cutting its opening sentence
            elif ch.where == "about":
                self.not_done.append("shortening a sentence (you can cut it instead)")
            else:
                parts = self.parts(ch)
                if parts:
                    self.not_done.append(f"shortening {self.name(parts[0])} (you can cut it instead)")
            return
        parts = self.parts(ch)
        if not parts:
            return
        for c in parts:
            length = c.seconds() - c.hold
            per = self.period()
            shortest = max(per or 0.0, 0.5)
            take = self.on_beat(ch.seconds or length * 0.4)
            if length - take < shortest - 1e-6:
                take = length - shortest
                if per:
                    take = np.floor(take / per + 1e-6) * per
            if take < 0.05:
                self.not_done.append(f"{self.name(c)} is already as short as it can be")
                continue
            self.resize(c, length - take)
            self.done.append(f"shortened {self.name(c)} from {length:.1f} to {c.played():.1f} seconds")

    def do_lengthen(self, ch: Change) -> None:
        if not self.montage:
            if ch.where in ("intro", "ending"):
                back = self.neighbours(ch.where, every=False)
                if back:
                    back[0].enabled = True
                    self.done.append(f"brought back {back[0].end - back[0].start:.1f} seconds at the "
                                     f"{'start' if ch.where == 'intro' else 'end'}")
                    return
            self.not_done.append("making a part of a talking video longer than what was said (cut parts can be ticked back)")
            return
        parts = self.parts(ch)
        if not parts:
            return
        for c in parts:
            length = c.seconds() - c.hold
            add = self.on_beat(ch.seconds or max(length * 0.5, 0.5))
            got = self.resize(c, length + add)
            if got <= length + 0.05:
                self.not_done.append(f"{self.name(c)} cannot be longer: " +
                                     ("a photo stays at most 20 seconds" if self.is_photo(c) else "its file has no more footage"))
                continue
            self.done.append(f"made {self.name(c)} longer, from {length:.1f} to {got:.1f} seconds")

    def resize(self, c: Clip, new: float) -> float:
        """Give a shot a new length in the video, keeping its middle where it was. Returns the length it got."""
        m = self.ctx.media[c.source]
        if m.kind == "photo":
            c.end = round(min(new, MAX_PHOTO), 4)
            return c.end
        rate = (c.end - c.start) / c.played()  # seconds of footage for each second in the video
        per = self.period()
        if new * rate > m.duration and per:
            new = np.floor(m.duration / rate / per) * per
        n = min(new * rate, m.duration)
        s = min(max(0.0, (c.start + c.end) / 2 - n / 2), m.duration - n)
        c.start, c.end = round(s, 4), round(s + n, 4)
        return c.played()

    def video_volume(self) -> float:
        videos = [c.volume for c in self.p.clips if not self.is_photo(c)]
        if videos:
            return max(videos)
        return (mt.UNDER_MUSIC if self.o.keep_sound else 0.0) if self.p.music else 1.0

    def do_replace(self, ch: Change) -> None:
        if not self.montage:
            self.not_done.append("replacing parts of a talking video (it would jump in the middle of speech)")
            return
        items = self.ctx.items
        if not items:
            self.not_done.append("replacing shots in a video made before this version of the editor (make it again)")
            return
        parts = self.parts(ch)
        if not parts:
            return
        rng = mt.sharp_range(items)
        for c in parts:
            length = c.played()
            # Shots cut by the user are not wanted, and neither is a file all of whose shots were cut.
            taken = [(x.source, x.start, x.end) for x in self.p.clips]
            dropped = {x.source for x in self.p.clips} - {x.source for x in self.on()}
            best = None
            for a in items:
                if a.source in dropped:
                    continue
                if a.media.kind == "photo":
                    if any(x.source == a.source for x in self.on()) or length > MAX_PHOTO:
                        continue
                    v = float(mt.frame_scores(a.frames, rng, presets.taste(self.o.preset)).mean()) if a.frames else 0.0
                    found = (v + 0.15, a, 0.0, length)
                else:
                    w = mt.best_window(a, length, [(s, e) for src, s, e in taken if src == a.source], rng,
                                       presets.taste(self.o.preset))
                    if w is None or w[1] - w[0] < length - 0.01:
                        continue
                    found = (w[2] + (0.15 if a.source != c.source else 0.0), a, w[0], w[1])
                if best is None or found[0] > best[0]:
                    best = found
            if best is None:
                self.not_done.append(f"there is no unused footage left to swap {self.name(c)} for")
                continue
            _, a, s, e = best
            was_photo, photo = self.is_photo(c), a.media.kind == "photo"
            label = self.name(c)
            c.source, c.start, c.end = a.source, round(s, 4), round(e, 4)
            c.speed, c.speed_to, c.steady = 1.0, None, False
            c.focus_x, c.focus_y = mt.focus_in(a.frames, -1, 1) if photo else mt.focus_in(a.frames, s, e)
            c.path = [] if photo else sp.track(a.frames, s, e)
            if photo:
                c.volume, c.zoom = 0.0, Zoom(start=1.0, end=mt.DRIFT) if self.o.zooms else Zoom()
            else:
                c.volume = self.video_volume()
                if was_photo:
                    c.zoom = Zoom(start=1.0, end=mt.PUSH) if self.o.zooms else Zoom()
            name = self.ctx.names.get(a.source, a.source)
            self.done.append(f"swapped {label} for {'the photo' if photo else 'a part of'} {name}"
                             + ("" if photo else f" ({clock(s)} to {clock(e)})"))

    def reorder_check(self) -> bool:
        if self.montage:
            return True
        several = len({c.source for c in self.p.clips}) > 1
        self.not_done.append("moving parts of a talking video around (what you say would be out of order)"
                             + ("; a whole file can be moved, for example “put the second file first”" if several else ""))
        return False

    def move_file(self, ch: Change, to: int) -> None:
        """In a video joined from several talking videos, a whole file can go first or last."""
        mine = [c for c in self.p.clips if c.source == ch.text]
        name = self.ctx.names.get(ch.text or "", ch.text)
        if not mine:
            self.not_done.append(f"{name} is not in this video")
            return
        order = list(dict.fromkeys(c.source for c in self.on()))
        if order and order[0 if to == 0 else -1] == ch.text:
            self.not_done.append(f"{name} is already {'first' if to == 0 else 'last'}")
            return
        rest = [c for c in self.p.clips if c.source != ch.text]
        self.p.clips = mine + rest if to == 0 else rest + mine
        self.done.append(f"moved {name} to the {'start' if to == 0 else 'end'}")

    def do_improve(self, ch: Change) -> None:
        if self.montage:
            self.do_replace(ch)
        else:
            self.do_shorten(ch)

    def do_move_first(self, ch: Change) -> None:
        self.move(ch, 0)

    def do_move_last(self, ch: Change) -> None:
        self.move(ch, len(self.p.clips) - 1)

    def move(self, ch: Change, to: int) -> None:
        if not self.montage and ch.where == "file" and len({c.source for c in self.p.clips}) > 1:
            self.move_file(ch, to)
            return
        if not self.reorder_check():
            return
        parts = self.parts(ch)
        if not parts:
            return
        c = parts[0]
        label = self.name(c)
        on = self.on()
        if c.enabled and c is (on[0] if to == 0 else on[-1]):
            self.not_done.append(f"{label} is already {'first' if to == 0 else 'last'}")
            return
        self.p.clips.remove(c)
        self.p.clips.insert(to, c)
        c.enabled = True
        self.done.append(f"moved {label} to the {'start' if to == 0 else 'end'}")

    def do_move_earlier(self, ch: Change) -> None:
        self.step(ch, -1)

    def do_move_later(self, ch: Change) -> None:
        self.step(ch, 1)

    def step(self, ch: Change, by: int) -> None:
        if not self.reorder_check():
            return
        parts = self.parts(ch)
        if not parts:
            return
        c = parts[0]
        on = self.on()
        if c not in on:
            self.not_done.append(f"{self.name(c)} is cut, so it has no place to move from")
            return
        j = on.index(c) + by
        if not 0 <= j < len(on):
            self.not_done.append(f"{self.name(c)} is already {'first' if by < 0 else 'last'}")
            return
        label = self.name(c)
        a, b = self.p.clips.index(c), self.p.clips.index(on[j])
        self.p.clips[a], self.p.clips[b] = self.p.clips[b], self.p.clips[a]
        self.done.append(f"moved {label} one place {'earlier' if by < 0 else 'later'}")

    def do_swap(self, ch: Change) -> None:
        if not self.reorder_check():
            return
        a, b = self.shot(ch.number or 1, ch.ordinal), self.shot(ch.other or 1, ch.other_ordinal)
        if a is None or b is None:
            return
        if a is b:
            self.not_done.append("those are the same shot")
            return
        la, lb = self.name(a), self.name(b)
        i, j = self.p.clips.index(a), self.p.clips.index(b)
        self.p.clips[i], self.p.clips[j] = b, a
        self.done.append(f"swapped {la} and {lb}")

    # --- settings

    def set_length(self, target: float) -> None:
        kept = self.length()
        if self.montage:
            return
        if kept > target + LEEWAY:
            from .ollama import say, sentences
            said_ = sentences(self.p.captions)
            texts = [say(s) for s in said_]
            values, can_judge = [importance_by_rules(t) for t in texts], False
            if self.ctx.judge and texts:
                try:
                    values = [0 if r == 1 else v for r, v in zip(values, self.ctx.judge(texts))]
                    can_judge = True
                except Exception as e:  # the local model failing must not stop the change
                    log.warning("Local model could not judge sentences: %s", e)
            scored = [(s[0].source, s[0].words[0].start, s[-1].words[-1].end, v) for s, v in zip(said_, values)]
            notes = len(self.p.notes)
            on = self.on()
            rate = sum(c.end - c.start for c in on) / max(kept, 1e-6)  # footage per second of video
            shorten(self.p, scored, target * rate, can_judge)
            extra = self.p.notes[notes:]
            del self.p.notes[notes:]
            now = self.length()
            if now < kept - 0.05:
                self.done.append(f"made it {now:.0f} seconds by cutting the parts that matter least")
            if now > target + LEEWAY:
                self.not_done.append(f"getting under {target:.0f} seconds without cutting important parts"
                                     if can_judge or now < kept - 0.05 else (extra[-1] if extra else "making it that short"))
        elif kept < target - LEEWAY:
            back = [c for c in self.p.clips if not c.enabled and c.kind == "keep"]
            added = 0
            for c in back:
                if kept + c.seconds() <= target + LEEWAY:
                    c.enabled = True
                    kept += c.seconds()
                    added += 1
            if added:
                self.done.append(f"brought back {added} cut part(s), so it is now {kept:.0f} seconds")
            else:
                self.not_done.append(f"making it {target:.0f} seconds: it already has everything that was said"
                                     if not back else f"making it {target:.0f} seconds without going over")
        else:
            self.not_done.append(f"it is already about {kept:.0f} seconds")
        self.option_changes["trim_to"] = int(target)

    def titles(self, rev: Revision) -> None:
        """Opening title, closing words and text at moments. Text is placed on what is shown at that moment now,
        so it moves with that shot if other changes in the same request move it."""
        s, p = rev.settings, self.p
        names = {"opening": "the title", "ending": "the closing words"}
        for what in rev.drop_titles:
            if what == "all":
                if p.titles:
                    p.titles = []
                    self.done.append("took out all the titles and text")
                else:
                    self.not_done.append("there are no titles or text to take out")
            elif what in names:
                gone = [t for t in p.titles if t.kind == what]
                if gone:
                    p.titles = [t for t in p.titles if t.kind != what]
                    self.done.append(f"took out {names[what]} “{gone[0].text}”")
                else:
                    self.not_done.append(f"there is no {'title' if what == 'opening' else 'closing text'} to take out")
            else:
                gone = [t for t in p.titles if t.text.lower() == what or (t.sub or "").lower() == what]
                if gone:
                    p.titles = [t for t in p.titles if t not in gone]
                    self.done.append(f"took out the text “{gone[0].text}”")
                else:
                    self.not_done.append(f"there is no text “{what}” in the video")
        if s.title:
            how = tt.set_title(p, "opening", s.title, s.subtitle)
            self.done.append(f"added the title “{s.title}”" if how == "added" else f"changed the title to “{s.title}”")
        elif s.subtitle:
            opening = next((t for t in p.titles if t.kind == "opening"), None)
            if opening:
                opening.sub = s.subtitle
                self.done.append(f"put “{s.subtitle}” under the title")
            else:
                self.not_done.append("a line under the title needs a title (for example: title “Goa 2026”)")
        if s.end_text:
            how = tt.set_title(p, "ending", s.end_text)
            self.done.append(f"ended the video with “{s.end_text}”" if how == "added"
                             else f"changed the closing words to “{s.end_text}”")
        total = tt.length_of(p)
        for x in s.texts:
            if x.at > total:
                self.not_done.append(f"text at {clock(x.at)} (the video is only {clock(total)} long)")
                continue
            tt.add_text(p, x.text, x.at)
            self.done.append(f"added the text “{x.text}” at {clock(x.at)}")
        if rev.title_style and (rev.title_style != p.title_style or p.title_font or any(t.font for t in p.titles)):
            p.title_style, p.title_font = rev.title_style, None
            for t in p.titles:
                t.font = None
            self.done.append(f"changed the titles to the {rev.title_style} lettering")
        elif rev.title_style:
            self.not_done.append(f"the titles already use the {rev.title_style} lettering")
        if rev.title_position:
            moving = [t for t in p.titles if t.position != rev.title_position]
            if not p.titles:
                self.not_done.append("there are no titles to move")
            elif moving:
                for t in moving:
                    t.position = rev.title_position
                self.done.append(f"moved the titles to the {rev.title_position}")
            else:
                self.not_done.append(f"the titles are already at the {rev.title_position}")
            for t in p.titles:  # a position asked for in words replaces one dragged by hand
                t.x = t.y = None
        if rev.title_color:
            if p.titles:
                for t in p.titles:
                    t.color = rev.title_color
                name = next(k for k, v in COLOURS.items() if v == rev.title_color)
                self.done.append(f"made the titles {name}")
            else:
                self.not_done.append("there are no titles to colour")
        for target, fid in rev.fonts.items():
            f = lettering.LIBRARY[fid]
            parts = []
            if target in ("titles", "all") and p.titles:
                p.title_font = fid
                for t in p.titles:
                    t.font = None
                parts.append("titles")
            if target in ("captions", "all") and p.captions and p.show_captions:
                p.caption_font = fid
                parts.append("captions")
            if target in ("lyrics", "all") and p.show_lyrics:
                p.lyric_font = fid
                parts.append("lyrics")
            if target == "titles" and not p.titles:
                p.title_font = fid  # titles added later use it
                parts.append("titles")
            if parts:
                self.done.append(f"set the {' and '.join(parts)} in {f.name}")
            else:
                self.not_done.append(f"{f.name}: there is no {'text' if target == 'all' else target} to set in it")

    def settings(self, rev: Revision) -> None:
        s, p = rev.settings, self.p
        if s.aspect and (p.width, p.height) != self.size(s.aspect):
            p.width, p.height = self.size(s.aspect)
            self.option_changes["aspect"] = s.aspect
            self.done.append({"9:16": "made it vertical", "16:9": "made it wide", "1:1": "made it square",
                              "original": "gave it the shape of your footage"}[s.aspect])
        if s.look and s.look != p.look:
            p.look = s.look
            self.done.append("took the colour look off" if s.look == "none" else f"gave it a {look_name(s.look)} look")
        elif s.look:
            self.not_done.append(f"it already has the {look_name(s.look)} look")
        if not self.montage:
            if s.captions is not None and s.captions != p.show_captions:
                p.show_captions = s.captions
                self.option_changes["captions"] = s.captions
                self.done.append("turned captions on" if s.captions else "turned captions off")
            size = s.caption_size
            if rev.caption_step:
                i = SIZES.index(p.caption_size) + rev.caption_step
                if 0 <= i < len(SIZES):
                    size = SIZES[i]
                else:
                    self.not_done.append(f"the captions are already as {'big' if rev.caption_step > 0 else 'small'} as they go")
            if size and size != p.caption_size:
                p.caption_size = size
                self.done.append(f"made the captions {size}")
            if s.caption_position and s.caption_position != p.caption_position:
                p.caption_position = s.caption_position
                self.done.append(f"moved the captions to the {s.caption_position}")
            if (size or s.caption_position) and not p.show_captions:
                p.show_captions = True
                self.done.append("turned captions on")
            if s.remove_fillers is not None:
                fillers = [c for c in p.clips if c.kind == "filler"]
                for c in fillers:
                    c.enabled = not s.remove_fillers
                self.option_changes["remove_fillers"] = s.remove_fillers
                if fillers:
                    self.done.append(("cut" if s.remove_fillers else "brought back") + f" {len(fillers)} “um” and “uh”")
                else:
                    self.not_done.append("no “um” or “uh” was found")
        elif rev.caption_step or s.caption_size or s.caption_position:
            self.not_done.append("captions in montages")
        if s.zooms is not None:
            self.zooms(s.zooms)
        if s.transitions and s.transitions != p.transitions:
            p.transitions = s.transitions
            self.option_changes["transitions"] = s.transitions
            from .request import TRANSITION_NAMES
            self.done.append("took the transitions out: straight cuts" if s.transitions == "none"
                             else f"used {TRANSITION_NAMES[s.transitions]}")
        elif s.transitions:
            self.not_done.append("it already has those transitions")
        if s.beat_zooms is not None:
            if not self.montage or not p.music:
                self.not_done.append("zooms on the beat need a montage with music")
            elif s.beat_zooms != p.beat_zooms:
                p.beat_zooms = s.beat_zooms
                self.option_changes["beat_zooms"] = s.beat_zooms
                self.done.append("added zooms on the beat" if s.beat_zooms else "took out the zooms on the beat")
        if s.zooms is False and p.beat_zooms:
            p.beat_zooms = False
        if s.shake is not None:
            if not self.montage:
                self.not_done.append("camera shake in a talking video (it goes on the beat of a montage)")
            elif s.shake == p.shake:
                self.not_done.append("it already shakes on the beat" if s.shake else "it has no camera shake")
            else:
                p.shake = s.shake
                self.option_changes["shake"] = s.shake
                self.done.append("added camera shake on the beat" if s.shake else "took the camera shake out")
        if self.montage or self.p.music or self.ctx.first_music:
            self.sound(rev, s)
        if self.montage and s.open_with_best:
            self.open_with_best()
        self.speeds(s)
        if s.intensity:
            if not self.montage or not p.music:
                self.not_done.append("effects that follow a song need a montage with a song")
            elif s.intensity != "off" and not p.music.energy:
                self.not_done.append("effects that follow the song (this video was made before Cineva measured songs: "
                                     "make it again)")
            elif s.intensity == p.intensity:
                self.not_done.append(f"it already has {s.intensity} effects" if s.intensity != "off" else "it has no effects")
            else:
                p.intensity = s.intensity
                self.option_changes["intensity"] = s.intensity
                self.done.append("took the effects out" if s.intensity == "off"
                                 else f"used {s.intensity} effects that follow the song")
        if s.glow is not None:
            if s.glow == p.glow:
                self.not_done.append("it already glows" if s.glow else "it has no glow")
            else:
                p.glow = s.glow
                self.option_changes["glow"] = s.glow
                self.done.append("added a soft glow" if s.glow else "took the glow off")
        if s.letterbox is not None:
            if s.letterbox == p.letterbox:
                self.not_done.append("it already has widescreen bars" if s.letterbox else "it has no widescreen bars")
            else:
                p.letterbox = s.letterbox
                self.option_changes["letterbox"] = s.letterbox
                self.done.append("added widescreen bars" if s.letterbox else "took the widescreen bars off")
        if s.lyrics is not None or s.lyric_style or s.lyric_color or s.lyric_position or s.lyric_reveal:
            self.lyric_settings(s)
        self.finish_sound(s)

    def values(self) -> Callable[[Clip], float]:
        """How good a shot's footage is, as the montage planner judges it."""
        items = {a.source: a for a in self.ctx.items or []}
        rng = mt.sharp_range(list(items.values())) if items else (0.0, 1.0)

        def value(c: Clip) -> float:
            a = items.get(c.source)
            if a is None or not a.frames:
                return -9
            scores = mt.frame_scores(a.frames, rng, presets.taste(self.o.preset))
            if a.media.kind == "photo":
                return float(scores.mean())
            return mt.window_value(np.array([f.time for f in a.frames]), scores, np.array(a.scenes), c.start, c.end)
        return value

    def scores_of(self):
        items = list(self.ctx.items or [])
        rng = mt.sharp_range(items) if items else (0.0, 1.0)
        return lambda a: mt.frame_scores(a.frames, rng, presets.taste(self.o.preset))

    def lyric_settings(self, s: Request) -> None:
        p = self.p
        if not self.montage or not p.music:
            self.not_done.append("song lyrics need a montage with a song")
            return
        if s.lyrics is False:
            self.option_changes["lyrics"] = False
            if p.show_lyrics:
                p.show_lyrics = False
                self.done.append("took the lyrics off")
            else:
                self.not_done.append("it shows no lyrics")
            return
        if not p.lyrics:
            self.not_done.append("the song's lyrics were not found when the video was made (make it again as a lyric "
                                 "edit, and paste the lyrics for the best result)")
            return
        bits = []
        if not p.show_lyrics:
            p.show_lyrics = True
            self.option_changes["lyrics"] = True
            bits.append("showed the song's lyrics")
        if s.lyric_color and s.lyric_color != p.lyric_color:
            p.lyric_color = s.lyric_color
            bits.append("white and pink lyrics" if s.lyric_color == "mix" else f"made the lyrics {s.lyric_color}")
        if s.lyric_style and s.lyric_style != p.lyric_style:
            p.lyric_style = s.lyric_style
            bits.append(f"gave the lyrics {s.lyric_style} lettering")
        if s.lyric_position and s.lyric_position != p.lyric_position:
            p.lyric_position = s.lyric_position
            bits.append("put the lyrics beside the person in each shot" if s.lyric_position == "auto"
                        else f"put the lyrics {'in the middle' if s.lyric_position == 'center' else 'on the ' + s.lyric_position}")
        if s.lyric_reveal and s.lyric_reveal != p.lyric_reveal:
            p.lyric_reveal = s.lyric_reveal
            bits.append("lyrics appear word by word as they are sung" if s.lyric_reveal == "word"
                        else "lyrics appear a whole line at a time")
        if bits:
            self.done += bits
        else:
            self.not_done.append("the lyrics already look like that")

    def speeds(self, s: Request) -> None:
        """Slow motion, speed ramps, a freeze at the end, the whole video's speed, and steadying."""
        p, items = self.p, {a.source: a for a in self.ctx.items or []}
        for flag, test, name in [("slow_motion", lambda c: c.speed < 1 and not c.speed_to, "slow motion"),
                                 ("speed_ramps", lambda c: bool(c.speed_to), "speed ramps")]:
            want = getattr(s, flag)
            if want is None:
                continue
            self.option_changes[flag] = want
            have = [c for c in self.on() if test(c)]
            if not want:
                if not have:
                    self.not_done.append(f"there are no {name} to take out" if name.endswith("s")
                                         else f"there is no {name} to take out")
                    continue
                for c in have:
                    sp.normal(c, self.ctx.media[c.source])
                self.done.append(f"took the {name} out")
                continue
            if have:
                self.not_done.append(f"it already has {name} (name a shot to add more)")
                continue
            if not items or any(c.source not in items for c in self.on()):
                self.not_done.append(f"{name} in a video made before this version of the editor (make it again)")
                continue
            on = self.on()
            value = self.values()
            o = self.o.model_copy(update={"slow_motion": flag == "slow_motion", "speed_ramps": flag == "speed_ramps",
                                          "steady": False})
            notes = sp.plan(on, items, [value(c) for c in on], o, self.scores_of())
            changed = [c for c in on if test(c)]
            if changed:
                self.done.append(f"added {name} to " + ", ".join(self.name(c) for c in changed))
            else:
                self.not_done.append(notes[0].rstrip(".").lower() if notes else f"no shot suits {name}")
        if s.freeze_end is not None:
            on = self.on()
            if s.freeze_end:
                if on[-1].hold:
                    self.not_done.append("the last frame is already frozen")
                else:
                    on[-1].hold = sp.FREEZE
                    self.done.append(f"froze the last frame for {sp.FREEZE:g} seconds")
            elif any(c.hold for c in p.clips):
                for c in p.clips:
                    c.hold = 0
                self.done.append("took the freeze frame out")
            else:
                self.not_done.append("there is no freeze frame to take out")
        if s.speed is not None and not self.montage:
            now = {c.speed for c in self.on()}
            if now == {s.speed}:
                self.not_done.append("it already plays at that speed" if s.speed != 1 else "it already plays at normal speed")
            else:
                for c in p.clips:
                    c.speed, c.speed_to = s.speed, None
                self.done.append("put it back to normal speed" if s.speed == 1 else f"made it play at {s.speed:g}× speed")
        if s.steady is not None:
            videos = [c for c in p.clips if not self.is_photo(c)]
            self.option_changes["steady"] = s.steady
            if all(c.steady == s.steady for c in videos):
                self.not_done.append("the shots are already steadied" if s.steady else "no shot is being steadied")
            else:
                for c in videos:
                    c.steady = s.steady
                self.done.append("steadied the shaky shots" if s.steady else "stopped steadying the shots")

    def finish_sound(self, s: Request) -> None:
        """Caption style, noise removal and sound effects."""
        p = self.p
        if s.caption_style and not self.montage:
            self.option_changes["caption_style"] = s.caption_style
            if s.caption_style == p.caption_style:
                self.not_done.append("the captions already look like that")
            else:
                p.caption_style = s.caption_style
                p.show_captions = True
                self.done.append({"line": "showed the captions a whole sentence at a time",
                                  "pop": "made the captions pop up a few words at a time",
                                  "word": "made the captions show one word at a time"}[s.caption_style])
        if s.clean_sound is not None:
            self.option_changes["clean_sound"] = s.clean_sound
            if p.clean_sound == s.clean_sound:
                self.not_done.append("the background noise is already being taken out" if s.clean_sound
                                     else "the sound is already left as recorded")
            else:
                p.clean_sound = s.clean_sound
                self.done.append("took out background noise, hiss and hum" if s.clean_sound else "left the sound as recorded")
        if s.sound_effects is not None:
            self.option_changes["sound_effects"] = s.sound_effects
            if p.sound_effects == s.sound_effects:
                self.not_done.append("it already has sound effects" if s.sound_effects else "it has no sound effects")
            else:
                p.sound_effects = s.sound_effects
                self.done.append("added whooshes on the moving transitions and speed ramps, and thumps on the beat zooms"
                                 if s.sound_effects else "took the sound effects out")

    def do_slow(self, ch: Change) -> None:
        self.change_speed(ch, "slow")

    def do_ramp(self, ch: Change) -> None:
        self.change_speed(ch, "ramp")

    def do_normal_speed(self, ch: Change) -> None:
        self.change_speed(ch, "normal")

    def change_speed(self, ch: Change, how: str) -> None:
        if not self.montage and how != "normal":
            self.not_done.append("slow motion and speed ramps in a talking video (they would slow the voice down)")
            return
        parts = self.parts(ch)
        if not parts:
            return
        items = {a.source: a for a in self.ctx.items or []}
        for c in parts:
            label, m = self.name(c), self.ctx.media[c.source]
            if m.kind == "photo":
                self.not_done.append(f"{label} is a photo, which has no speed to change")
                continue
            if how == "normal":
                if c.speed == 1 and not c.speed_to:
                    self.not_done.append(f"{label} already plays at normal speed")
                    continue
                sp.normal(c, m)
                self.done.append(f"put {label} back to normal speed")
                continue
            a = items.get(c.source)
            if a is None:
                self.not_done.append(f"changing the speed of {label} in a video made before this version of the editor")
                continue
            if c.seconds() < 0.6:
                self.not_done.append(f"{label} is too short to change its speed")
                continue
            if c.speed != 1 or c.speed_to:
                sp.normal(c, m)
            if how == "slow":
                sp.slow_down(c, a, self.scores_of()(a))
                self.done.append(f"put {label} in slow motion")
            elif sp.ramp(c, a, self.p.clips):
                self.done.append(f"gave {label} a speed ramp")
            else:
                self.not_done.append(f"a speed ramp on {label}: its file has no more footage around it")

    def do_freeze(self, ch: Change) -> None:
        parts = self.parts(ch)
        if not parts:
            return
        c = parts[-1]
        if c.hold:
            self.not_done.append(f"the end of {self.name(c)} is already frozen")
            return
        c.hold = sp.FREEZE
        self.done.append(f"froze the last frame of {self.name(c)} for {sp.FREEZE:g} seconds")

    def do_reverse(self, ch: Change) -> None:
        for c in self.parts(ch) or []:
            if self.is_photo(c):
                self.not_done.append(f"{self.name(c)} is a photo: it has no movement to play backwards")
            elif c.reverse:
                self.not_done.append(f"{self.name(c)} already plays backwards")
            elif c.seconds() > 6:
                self.not_done.append(f"{self.name(c)} is too long to play backwards (6 seconds at most)")
            else:
                c.reverse = True
                self.done.append(f"{self.name(c)} plays backwards")

    def do_forwards(self, ch: Change) -> None:
        for c in self.parts(ch) or []:
            if c.reverse:
                c.reverse = False
                self.done.append(f"{self.name(c)} plays forwards again")
            else:
                self.not_done.append(f"{self.name(c)} already plays forwards")

    def do_steady(self, ch: Change) -> None:
        parts = self.parts(ch)
        if not parts:
            return
        for c in parts:
            if self.is_photo(c):
                self.not_done.append(f"{self.name(c)} is a photo: it does not shake")
            elif c.steady:
                self.not_done.append(f"{self.name(c)} is already steadied")
            else:
                c.steady = True
                self.done.append(f"steadied {self.name(c)}")

    def size(self, aspect) -> tuple[int, int]:
        return size_for(self.p, self.ctx.media, self.ctx.mode, aspect)

    def zooms(self, on: bool) -> None:
        self.option_changes["zooms"] = on
        if not on:
            if all(c.zoom == Zoom() for c in self.p.clips):
                self.not_done.append("there are no zooms to take out")
                return
            for c in self.p.clips:
                c.zoom = Zoom()
            self.done.append("took out the zooms")
            return
        if any(c.zoom != Zoom() for c in self.p.clips if c.enabled):
            self.not_done.append("it already has zooms")
            return
        close = False
        for i, c in enumerate(self.on()):
            if self.montage:
                level = mt.DRIFT if self.is_photo(c) else mt.PUSH
                c.zoom = Zoom(start=1.0, end=level) if i % 2 == 0 else Zoom(start=level, end=1.0) if self.is_photo(c) else Zoom()
            elif c.kind == "keep":
                c.zoom = Zoom(start=PUNCH, end=PUNCH) if close else Zoom()
                if c.end - c.start >= 1.2:
                    close = not close
        self.done.append("added zooms")

    def sound(self, rev: Revision, s: Request) -> None:
        p = self.p
        if rev.music == "off":
            if p.music is None:
                self.not_done.append("there is no music to take out")
            else:
                p.music = None
                for c in p.clips:
                    if not self.is_photo(c):
                        c.volume = 1.0
                self.done.append("took the music out")
        elif rev.music == "on":
            song = self.ctx.first_music
            if p.music:
                self.not_done.append("the music is already on")
            elif song is None:
                self.not_done.append("adding music to a video made without a song (make a new one with a song)")
            else:
                p.music = song
                if self.montage:
                    for c in p.clips:
                        if not self.is_photo(c):
                            c.volume = mt.UNDER_MUSIC if self.o.keep_sound else 0.0
                self.done.append("put the music back")
        elif rev.music in ("louder", "quieter"):
            if p.music is None:
                self.not_done.append("there is no music to make " + rev.music)
            else:
                before = p.music.volume
                p.music.volume = round(float(np.clip(before * (1.4 if rev.music == "louder" else 1 / 1.4), 0.1, 2)), 3)
                if p.music.volume == before:
                    self.not_done.append(f"the music is already as {'loud' if rev.music == 'louder' else 'quiet'} as it goes")
                else:
                    self.done.append(f"made the music {rev.music}")
        keep = s.keep_sound if self.montage else None
        if keep is not None:
            self.option_changes["keep_sound"] = keep
            if p.music is None:
                self.not_done.append("the clips' own sound is all there is without music")
            else:
                for c in p.clips:
                    if not self.is_photo(c):
                        c.volume = mt.UNDER_MUSIC if keep else 0.0
                self.done.append("kept the clips' own sound under the music" if keep else "muted the clips: only the music plays")
        if rev.sound and self.montage:
            videos = [c for c in p.clips if not self.is_photo(c)]
            if not videos:
                self.not_done.append("photos have no sound")
                return
            for c in videos:
                c.volume = round(float(np.clip(max(c.volume, 0.15) * 1.6 if rev.sound == "louder" else c.volume / 1.6, 0, 2)), 3)
            self.done.append(f"made the clips' own sound {rev.sound}")

    def open_with_best(self) -> None:
        items = {a.source: a for a in self.ctx.items or []}
        on = self.on()
        if not items or len(on) < 2:
            self.not_done.append("finding the strongest shot in a video made before this version of the editor"
                                 if not items else "there is only one shot")
            return
        rng = mt.sharp_range(list(items.values()))

        def value(c: Clip) -> float:
            a = items.get(c.source)
            if a is None or not a.frames:
                return -9
            scores = mt.frame_scores(a.frames, rng, presets.taste(self.o.preset))
            if a.media.kind == "photo":
                return float(scores.mean())
            return mt.window_value(np.array([f.time for f in a.frames]), scores, np.array(a.scenes), c.start, c.end)

        best = max(on, key=value)
        self.option_changes["open_with_best"] = True  # a later fresh plan starts with its best shot too
        if best is on[0]:
            self.not_done.append("the strongest shot is already first")
            return
        label = self.name(best)
        self.p.clips.remove(best)
        self.p.clips.insert(0, best)
        self.done.append(f"moved the strongest shot ({label}) to the start")

    # --- a fresh plan, for the pace or a montage's length

    def replan(self, rev: Revision) -> None:
        s, o = rev.settings, self.o
        update = {}
        if s.preset and s.preset != o.preset:
            update["preset"] = s.preset
        elif s.preset:
            self.not_done.append(f"it is already a {presets.PRESETS[s.preset]['title'].lower()} video")
        if s.pace and s.pace != o.pace:
            update |= {"pace": s.pace, "shot_seconds": None}
        if self.montage and s.energy_cuts is not None:
            from .montage import wants_energy
            if s.energy_cuts != wants_energy(o):
                update["energy_cuts"] = s.energy_cuts
            else:
                self.not_done.append("the cuts already follow the song's energy" if s.energy_cuts
                                     else "the cuts are already even, on the beat")
        elif s.pace and o.shot_seconds and self.montage:
            update |= {"shot_seconds": None}
        song_asked = s.song_part or s.song_start is not None or rev.song_shift
        if song_asked and not self.p.music:
            self.not_done.append("choosing a part of the song (this video has no song)")
        elif song_asked and not self.montage:  # a song under a talking video: it only starts elsewhere
            m = self.p.music
            m.start = 0.0 if s.song_part == "start" else round(max(0.0, s.song_start if s.song_start is not None
                                                                   else m.start + 20 * rev.song_shift), 3)
            if s.song_part == "best":
                self.not_done.append("finding the best part of a song under a talking video (give a time instead, "
                                     "for example: start the song at 1:05)")
            else:
                self.done.append(f"the song now starts at {clock(m.start)}")
        elif song_asked:
            if s.song_start is not None:
                update |= {"song_start": float(s.song_start), "song_part": None}
            elif s.song_part:
                update |= {"song_start": None, "song_part": s.song_part}
            else:
                step = max(5.0, 0.75 * self.length()) * rev.song_shift
                update |= {"song_start": round(max(0.0, self.p.music.start + step), 3), "song_part": None}
        if self.montage:
            total = self.length()
            length = s.length or (round(total * (0.7 if rev.length_step < 0 else 1.35)) if rev.length_step else None)
            if length:
                update["length"] = int(np.clip(length, 5, 600))
        if not update:
            if s.pace:
                self.not_done.append(f"the pace is already {s.pace}")
            return
        if self.ctx.replan is None or not self.ctx.items:
            self.not_done.append("changing the pace or length of a video made before this version of the editor "
                                 "(make it again)")
            return
        fresh = self.ctx.replan(o.model_copy(update=update))
        carry(self.p, fresh, self.montage)
        self.p = fresh
        self.option_changes |= update
        self.o = o.model_copy(update=update)  # the rest of the change works with the new settings
        bits = []
        if "preset" in update:
            bits.append(f"the {presets.PRESETS[update['preset']]['title'].lower()} style")
        if "pace" in update:
            bits.append(f"a {update['pace']} pace")
        if "song_part" in update:
            fresh_start = fresh.music.start if fresh.music else 0.0
            bits.append("the best part of the song" if update["song_part"] == "best" else
                        "the song from its beginning" if update["song_part"] == "start" else
                        f"the song from {clock(fresh_start)}")
        if "energy_cuts" in update:
            bits.append("cuts that follow the song's energy" if update["energy_cuts"] else "even cuts on the beat")
        if "length" in update:
            bits.append(f"about {sum(c.seconds() for c in fresh.clips if c.enabled):.0f} seconds")
        self.done.append("re-made the edit with " + " and ".join(bits) +
                         (" (the shots were chosen again)" if self.montage else " (cut parts were worked out again)"))

    def finish(self) -> None:
        """The first part fades in and the last fades out, as before the change."""
        old = [c for c in self.old.clips if c.enabled]
        fade_in = old[0].fade_in if old else self.montage
        fade_out = old[-1].fade_out if old else self.montage
        for c in self.p.clips:
            c.fade_in = c.fade_out = False
        on = self.on()
        if on:
            on[0].fade_in, on[-1].fade_out = fade_in, fade_out
        dress(self.p, self.ctx.media)


def size_for(plan: EditPlan, media: dict[str, Media], mode: str, aspect: str) -> tuple[int, int]:
    """The output size a plan would have in another shape, worked out as when it was planned."""
    first = media[plan.clips[0].source]
    if mode == "montage":
        return mt.output_size(first, aspect)
    from .rules import output_size
    return output_size(Analysis(source=plan.clips[0].source, media=first), aspect)


def carry(old: EditPlan, new: EditPlan, montage: bool) -> None:
    """Settings chosen on the old plan that a fresh plan should keep."""
    new.look, new.grade = old.look, old.grade
    new.transitions, new.beat_zooms, new.shake = old.transitions, old.beat_zooms, old.shake
    new.letterbox, new.intensity, new.glow = old.letterbox, old.intensity, old.glow
    if old.lyrics:  # lines the user corrected stay corrected
        new.lyrics = old.lyrics
    new.show_lyrics = old.show_lyrics and bool(new.lyrics)
    new.lyric_style, new.lyric_color = old.lyric_style, old.lyric_color
    new.lyric_position, new.lyric_reveal = old.lyric_position, old.lyric_reveal
    new.title_style, new.title_font, new.adjust = old.title_style, old.title_font, old.adjust
    new.caption_font, new.caption_color, new.caption_highlight = old.caption_font, old.caption_color, old.caption_highlight
    new.caption_x, new.caption_y = old.caption_x, old.caption_y
    new.lyric_font, new.lyric_x, new.lyric_y = old.lyric_font, old.lyric_x, old.lyric_y
    tt.retarget(old, new)
    new.caption_size, new.caption_position, new.show_captions = old.caption_size, old.caption_position, old.show_captions
    new.caption_style, new.clean_sound, new.duck, new.sound_effects = (old.caption_style, old.clean_sound, old.duck,
                                                                       old.sound_effects)
    old_on, new_on = [c for c in old.clips if c.enabled], [c for c in new.clips if c.enabled]
    if old_on and new_on and old_on[-1].hold:
        new_on[-1].hold = old_on[-1].hold
    new.notes = [n for n in old.notes]
    if montage:
        if old.music is None:
            new.music = None
            for c in new.clips:
                if c.volume > 0:
                    c.volume = 1.0
        elif new.music:
            new.music.volume = old.music.volume
        return
    new.music = old.music  # a song under a talking video stays
    speeds = {c.speed for c in old.clips if not c.speed_to}
    if len(speeds) == 1 and speeds != {1.0}:  # the whole video played faster or slower
        rate = next(iter(speeds))
        for c in new.clips:
            c.speed = rate
    # Fixed caption words survive when the same caption is made again.
    fixed = {(cap.source, round(cap.words[0].start, 2), len(cap.words)): cap for cap in old.captions}
    for cap in new.captions:
        was = fixed.get((cap.source, round(cap.words[0].start, 2), len(cap.words)))
        if was:
            for w, x in zip(cap.words, was.words):
                w.text = x.text


def revise(plan: EditPlan, rev: Revision, ctx: Context) -> Outcome:
    """Apply a change request to a plan. Only what the request names changes."""
    e = Editing(plan, ctx)
    s = fit(rev.settings, ctx.mode, length=False)
    rev = rev.model_copy(update={"settings": s})
    e.not_done += list(s.unsupported)
    e.titles(rev)
    e.replan(rev)
    if not e.montage and (s.length or rev.length_step):
        e.set_length(s.length or e.length() * (0.75 if rev.length_step < 0 else 1.3))
    e.settings(rev)
    for ch in rev.changes:
        e.apply(ch)
    e.not_done += [f"“{u}” (I could not tell what to change)" for u in rev.unread]
    e.not_done = list(dict.fromkeys(e.not_done))
    if not e.done:
        return Outcome(None, ctx.options, [], e.not_done)
    e.finish()
    e.p.notes = [n for n in e.p.notes if not n.startswith("Changed: ")]
    e.p.notes.insert(0, "Changed: " + "; ".join(e.done) + ".")
    options = ctx.options.model_copy(update=e.option_changes)
    return Outcome(e.p, options, e.done, e.not_done)
