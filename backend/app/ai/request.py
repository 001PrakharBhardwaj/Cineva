"""Phase 3: turn a request in plain words into settings the editor understands.

Two readers fill the same form. Fixed rules catch clear words ("30 seconds", "warm", "no captions"),
and the local model, when it is running, fills in what is said less directly ("keep it snappy").
The rules win where both answer, because they cannot misread a number. Whatever is asked for
that the editor cannot do yet is listed, so the user is told instead of it being silently skipped.
"""
import re
from typing import Literal

from pydantic import BaseModel, Field

from ..schema import Aspect, CaptionPosition, CaptionSize, EditPlan, Look, Options, Pace


class Request(BaseModel):
    """What the user asked for. None means they did not say."""
    length: int | None = Field(None, ge=5, le=600, description="Wanted length of the video in seconds")
    pace: Pace | None = Field(None, description="fast = quick cuts, relaxed = long calm shots")
    aspect: Aspect | None = Field(None, description="9:16 vertical for reels, 16:9 wide for YouTube, 1:1 square")
    captions: bool | None = Field(None, description="Whether to show captions or subtitles")
    caption_size: CaptionSize | None = None
    caption_position: CaptionPosition | None = None
    zooms: bool | None = Field(None, description="Whether to add zooms")
    look: Look | None = Field(None, description="Colour treatment of the picture")
    remove_fillers: bool | None = Field(None, description="Whether to cut um and uh")
    keep_sound: bool | None = Field(None, description="Whether to keep the clips' own sound under the music")
    open_with_best: bool | None = Field(None, description="Start the video with its strongest shot")
    unsupported: list[str] = Field([], max_length=6, description="Things asked for that none of these fields cover")


NUMBERS = {"five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45,
           "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90, "one": 1, "two": 2, "three": 3, "four": 4,
           "a": 1, "an": 1, "half a": 0.5}
NUMBER = r"(\d+(?:\.\d+)?|" + "|".join(sorted(map(re.escape, NUMBERS), key=len, reverse=True)) + ")"

# Checked in this order; the first that matches is the look. Words that only set brightness come last.
LOOKS: list[tuple[Look, str]] = [
    ("black_and_white", r"black\s*(and|&|n)\s*white|\bb\s*&\s*w\b|\bb/w\b|monochrome|gr[ae]yscale"),
    ("cinematic", r"cinematic|\bfilmic\b|movie look|film look|teal and orange"),
    ("warm", r"\bwarm|golden|sunset tones?|orange tones?"),
    ("cool", r"\bcool (look|tones?|colou?rs?)|\bcold (look|tones?)|blue tones?|\bicy\b"),
    ("vivid", r"vivid|vibrant|colou?rful|saturated|punchy colou?rs?|colou?rs? pop"),
    ("moody", r"\bmoody|\bdark (look|tones?|mood|feel|vibe)|\bdark\b(?! (night|room|footage|clip|video))|gloomy|dramatic"),
    ("bright", r"\bbright|\bairy\b|light and airy|sunny look"),
]
NOT_YET = [  # things people ask for that the editor cannot do yet, and how to say so
    (r"slow[\s-]*mo(tion)?", "slow motion"),
    (r"speed(ed)? up|time[\s-]*lapse|fast[\s-]*forward|\bspeed ramp", "speed changes"),
    (r"\breverse\b|\brewind\b", "playing clips backwards"),
    (r"\b(wipe|glitch|whip|spin|slide|zoom) transitions?|\btransitions?\b", "special transitions (cuts and fades are used)"),
    (r"\btitles?\b|text overlay|\blogo\b|watermark", "titles, text overlays and logos"),
    (r"stickers?|emojis?|\bgifs?\b", "stickers and emoji"),
    (r"sound effects?|\bsfx\b|whoosh", "sound effects"),
    (r"voice[\s-]*over|narrat", "voice-over"),
    (r"(landscape|sunset|beach|mountain|food|people|crowd|sky|city|car|dog|cat|water)s? (shots?|scenes?|clips?|views?)",
     "choosing shots by what is in them (the editor judges sharpness, light and steadiness, not content)"),
]


def seconds(text: str) -> int | None:
    m = (re.search(r"\b" + NUMBER + r"[\s-]*(secs?|seconds?|mins?|minutes?)\b", text)
         or re.search(r"\b(\d+(?:\.\d+)?)(s|m)\b", text))  # "30s", "2m"
    if not m:
        return None
    n = float(m.group(1)) if m.group(1)[0].isdigit() else NUMBERS[m.group(1)]
    value = n * 60 if m.group(2).startswith("m") else n
    return int(min(600, max(5, round(value))))


def said(text: str, pattern: str) -> bool:
    return re.search(pattern, text) is not None


def rules_request(prompt: str) -> Request:
    t = " " + re.sub(r"\s+", " ", prompt.lower().replace("’", "'")) + " "
    r = Request(length=seconds(t))
    if said(t, r"\b(fast(?![\s-]*forward)|quick|snappy|energetic|hype|upbeat|rapid|tiktok style)\b"):
        r.pace = "fast"
    elif said(t, r"\b(slow|calm|relaxed|chill|gentle|peaceful|laid[\s-]back|easy[\s-]going)\b") and not said(t, r"slow[\s-]*mo"):
        r.pace = "relaxed"
    if said(t, r"\b(vertical|portrait|reels?|shorts|tiktok|stor(y|ies)|9[:x]16)\b"):
        r.aspect = "9:16"
    elif said(t, r"\b(youtube|widescreen|horizontal|16[:x]9)\b|\bwide\b|\blandscape\b(?! (shot|scene|clip|view))"):
        r.aspect = "16:9"
    elif said(t, r"\bsquare\b|\b1[:x]1\b|instagram post"):
        r.aspect = "1:1"
    no = r"(no|without|remove|drop|hide|turn off|don't (add|use|want)|skip)"
    if said(t, no + r" (any )?(captions?|subtitles?|subs|text)\b"):
        r.captions = False
    elif said(t, r"\b(captions?|subtitles?|subs)\b"):
        r.captions = True
    if said(t, r"\b(big|bigger|large|larger|huge|bold) (captions?|subtitles?|text)"):
        r.caption_size = "large"
    elif said(t, r"\b(small|smaller|subtle|tiny) (captions?|subtitles?|text)"):
        r.caption_size = "small"
    if said(t, r"(captions?|subtitles?|text) (at|on|in) the top|\btop (captions?|subtitles?)"):
        r.caption_position = "top"
    elif said(t, r"(captions?|subtitles?|text) (at|in) the (middle|cent(er|re))|\b(middle|cent(er|re)d?) (captions?|subtitles?)"):
        r.caption_position = "middle"
    elif said(t, r"(captions?|subtitles?|text) (at|on) the bottom"):
        r.caption_position = "bottom"
    if said(t, no + r" (any )?(zooms?|zooming)\b|don't zoom"):
        r.zooms = False
    elif said(t, r"\bzoom"):
        r.zooms = True
    looks = [name for name, pattern in LOOKS if said(t, pattern)]
    if looks:
        r.look = looks[0]
        if len(looks) > 1:
            r.unsupported.append(f"mixing colour looks (only one is used: {looks[0].replace('_', ' ')})")
    elif said(t, r"natural|no filter|as filmed|original colou?rs?"):
        r.look = "none"
    if said(t, r"keep (the )?(ums?|uhs?|fillers?)|leave (in )?(the )?(ums?|uhs?)"):
        r.remove_fillers = False
    elif said(t, r"(cut|remove|drop) (the )?(ums?|uhs?|fillers?|filler words)"):
        r.remove_fillers = True
    if said(t, r"(only|just) (the )?(music|song)|mute (the )?(clips?|videos?|original)|no (original|background|ambient) (sound|audio)"):
        r.keep_sound = False
    elif said(t, r"keep (the )?(original|natural|ambient|background) (sound|audio)"):
        r.keep_sound = True
    if said(t, r"(start|open|begin)\w* with (the|my|our)? ?(best|strongest|most \w+)|best (shot|moment|part|clip) first|\bhook\b|strong (opening|start)"):
        r.open_with_best = True
    for pattern, what in NOT_YET:
        if said(t, pattern) and what not in r.unsupported:
            r.unsupported.append(what)
    return r


def merge(rules: Request, model: Request | None) -> Request:
    """The rules' answers, with gaps filled from the model's."""
    if model is None:
        return rules
    out = rules.model_copy()
    for name in Request.model_fields:
        if name != "unsupported" and getattr(out, name) is None:
            setattr(out, name, getattr(model, name))
    extra = [u.strip()[:80] for u in model.unsupported if u.strip()][:3]
    out.unsupported = rules.unsupported + [u for u in extra if u.lower() not in " ".join(rules.unsupported).lower()]
    return out


def apply(r: Request, o: Options) -> Options:
    """Options with the request's answers on top of what was chosen in the form."""
    changes = {k: v for k, v in {"pace": r.pace, "aspect": r.aspect, "captions": r.captions, "zooms": r.zooms,
                                 "remove_fillers": r.remove_fillers, "keep_sound": r.keep_sound,
                                 "open_with_best": r.open_with_best}.items()
               if v is not None}
    if r.length:
        changes["length" if o.mode == "montage" else "trim_to"] = r.length
    return o.model_copy(update=changes)


def finish(plan: EditPlan, r: Request) -> EditPlan:
    """Settings that live on the plan rather than in the options."""
    if r.look:
        plan.look = r.look
    if r.caption_size:
        plan.caption_size = r.caption_size
    if r.caption_position:
        plan.caption_position = r.caption_position
    return plan


def fit(r: Request, mode: Literal["talking", "montage"]) -> Request:
    """Drop answers that mean nothing for this kind of video, and say so."""
    r = r.model_copy(update={"unsupported": list(r.unsupported)})
    if mode == "montage":
        if r.captions:
            r.unsupported.append("captions in montages")
        r.captions = r.caption_size = r.caption_position = r.remove_fillers = None
    else:
        if r.open_with_best:
            r.unsupported.append("moving the best moment of a talking video to the start")
        if r.keep_sound is False:
            r.unsupported.append("music under a talking video")
        r.open_with_best = r.keep_sound = None
    return r


def describe(r: Request, mode: Literal["talking", "montage"]) -> list[str]:
    parts = []
    if r.length:
        parts.append(f"{'about' if mode == 'montage' else 'at most'} {r.length} seconds")
    if r.pace:
        parts.append(f"{r.pace} pace")
    if r.aspect:
        parts.append({"9:16": "vertical", "16:9": "wide", "1:1": "square", "original": "original shape"}[r.aspect])
    if r.look:
        parts.append("no colour change" if r.look == "none" else f"{r.look.replace('_', ' ')} look")
    if r.captions is False:
        parts.append("no captions")
    elif r.captions or r.caption_size or r.caption_position:
        where = f" at the {r.caption_position}" if r.caption_position else ""
        parts.append(f"{r.caption_size + ' ' if r.caption_size else ''}captions{where}")
    if r.zooms is not None:
        parts.append("zooms" if r.zooms else "no zooms")
    if r.remove_fillers is not None:
        parts.append("“um” and “uh” cut" if r.remove_fillers else "“um” and “uh” kept")
    if r.keep_sound is not None:
        parts.append("clips' own sound kept" if r.keep_sound else "music only")
    if r.open_with_best:
        parts.append("strongest shot first")
    out = [f"From your request: {', '.join(parts)}." if parts else
           "Nothing in your request matched a setting the editor has, so the form's choices were used."]
    if r.unsupported:
        out.append("Not possible yet: " + "; ".join(r.unsupported) + ".")
    return out
