"""Phase 3: turn a request in plain words into settings the editor understands.

Two readers fill the same form. Fixed rules catch clear words ("30 seconds", "warm", "no captions"),
and the local model, when it is running, fills in what is said less directly ("keep it snappy").
The rules win where both answer, because they cannot misread a number. Whatever is asked for
that the editor cannot do yet is listed, so the user is told instead of it being silently skipped.
"""
import re
from typing import Literal

from pydantic import BaseModel, Field

from ..schema import Aspect, CaptionPosition, CaptionSize, EditPlan, Look, Options, Pace, Preset, TransitionStyle
from . import presets
from .titles import TimedText, add_text, clock, extract, set_title


class Request(BaseModel):
    """What the user asked for. None means they did not say."""
    preset: Preset | None = Field(None, description="The kind of video: travel, vlog, birthday (or party), promo "
                                  "(an ad), highlights (sport or action)")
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
    transitions: TransitionStyle | None = Field(None, description="How shots give way to each other")
    beat_zooms: bool | None = Field(None, description="Quick zooms on strong beats of the music")
    title: str | None = Field(None, max_length=80, description="Opening title, exactly as written")
    subtitle: str | None = Field(None, max_length=80)
    end_text: str | None = Field(None, max_length=80, description="Words shown at the end")
    texts: list[TimedText] = Field([], max_length=8)  # text at moments of the finished video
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
    (r"\b(glitch|spin|3d|cube|page[\s-]?turn|morph|flash|light[\s-]?leak) transitions?",
     "that kind of transition (dissolves, fades through black, slides, wipes, zooms and whips are available)"),
    (r"\blogo\b|watermark", "logos and watermarks"),
    (r"stickers?|emojis?|\bgifs?\b", "stickers and emoji"),
    (r"sound effects?|\bsfx\b|whoosh", "sound effects"),
    (r"voice[\s-]*over|narrat", "voice-over"),
    (r"(landscape|sunset|beach|mountain|food|people|crowd|sky|city|car|dog|cat|water)s? (shots?|scenes?|clips?|views?)",
     "choosing shots by what is in them (the editor judges sharpness, light and steadiness, not content)"),
]


TRANSITION_NAMES = {"auto": "transitions chosen for the pace", "none": "straight cuts, no transitions",
                    "between": "dissolves between files only",
                    "smooth": "smooth dissolves", "dynamic": "lively transitions", "fade_black": "fades through black",
                    "slide": "slide transitions", "zoom": "zoom transitions", "whip": "whip transitions"}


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
    # Words to show on screen first, as typed. They are then taken out, so a title such as
    # "Fast and Furious" is never read as asking for a fast pace.
    found, prompt = extract(prompt)
    t = " " + re.sub(r"\s+", " ", prompt.lower().replace("’", "'")) + " "
    r = Request(length=seconds(t), preset=presets.detect(t), title=found.title, subtitle=found.subtitle,
                end_text=found.end_text, texts=found.texts)
    if found.asked_without_words:
        r.unsupported.append("a title without its words (write them in quotes, for example: title “Goa 2026”)")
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
    if said(t, no + r" (any )?(zooms?|zooming)\b(?!\s*(transitions?|punch|on the beat))|don't zoom(?!\s*(transitions?|on the beat))"):
        r.zooms = False
    elif said(t, r"\bzoom(?!\s*(transitions?|punch|on the beat|between))"):
        r.zooms = True
    r.transitions = transitions(t)
    if said(t, r"\b(no|without( the)?|don't( add| want)?) (beat zooms?|zoom punch(es)?|(zoom|punch)\w*( in)? (on|to|with) the "
               r"(beats?|drops?))"):
        r.beat_zooms = False
    elif said(t, r"\b(zoom|punch)\w*( in)? (on|to|with) the (beats?|drops?)|\bbeat zooms?|\bzoom punch(es)?"):
        r.beat_zooms = True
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


def transitions(t: str) -> TransitionStyle | None:
    """The kind of transitions asked for, if any."""
    word = r"transitions?"
    if said(t, r"\b(no|without|remove|drop|skip|hard|just|only|straight|plain|simple) (the |any |fancy )?(" + word +
            r"|cuts)\b|\b(" + word + r") (off|out)\b"):
        return "none"
    if said(t, r"\b(smooth|soft|gentle|subtle|slow|calm|blend\w*)\b[\w\s]{0,12}\b" + word +
            r"|\bdissolves?\b|\bcross[\s-]?fad(e|es|ing)\b"):
        return "smooth"
    if said(t, r"\b(fade|dip)s? (to|through|into) black\b[\w\s]{0,15}\b(" + word + r"|between)|\bblack " + word +
            r"|\bdips? to black\b"):
        return "fade_black"
    if said(t, r"\bzoom " + word + r"|\bzoom (in )?between"):
        return "zoom"
    if said(t, r"\bwhip|\bswipe"):
        return "whip"
    if said(t, r"\b(slide|sliding|wipe)\w* " + word):
        return "slide"
    if said(t, r"\b" + word + r"\b"):
        return "dynamic"
    return None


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
                                 "open_with_best": r.open_with_best, "transitions": r.transitions,
                                 "beat_zooms": r.beat_zooms}.items()
               if v is not None}
    if r.zooms is False and r.beat_zooms is None:
        changes["beat_zooms"] = False
    if r.preset:
        changes["preset"] = r.preset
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
    if r.title:
        set_title(plan, "opening", r.title, r.subtitle)
    if r.end_text:
        set_title(plan, "ending", r.end_text)
    for x in r.texts:
        add_text(plan, x.text, x.at)
    return plan


def fit(r: Request, mode: Literal["talking", "montage"], length: bool = True) -> Request:
    """Fill in what a named preset chooses, then drop answers that mean nothing for this kind of video, and say so.
    length=False leaves the preset's length out, for a change to a video that already has one."""
    r = r.model_copy(update={"unsupported": list(r.unsupported)})
    if r.preset and not presets.fits(r.preset, mode):
        r.unsupported.append(f"a {presets.PRESETS[r.preset]['title'].lower()} video from one talking video "
                             "(make a montage of clips and photos instead)")
        r.preset = None
    if r.preset:
        for k, v in presets.choices(r.preset, mode).items():
            if getattr(r, k) is None and (length or k != "length"):
                setattr(r, k, v)
    if mode == "montage":
        if r.captions:
            r.unsupported.append("captions in montages")
        r.captions = r.caption_size = r.caption_position = r.remove_fillers = None
    else:
        if r.open_with_best:
            r.unsupported.append("moving the best moment of a talking video to the start")
        if r.keep_sound is False:
            r.unsupported.append("music under a talking video")
        if r.beat_zooms:
            r.unsupported.append("zooms on the beat in a talking video (it has no music)")
        r.open_with_best = r.keep_sound = r.beat_zooms = None
    return r


def describe(r: Request, mode: Literal["talking", "montage"]) -> list[str]:
    parts = []
    if r.preset and r.preset != "none":
        parts.append(f"a {presets.PRESETS[r.preset]['title'].lower()} video")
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
    if r.transitions:
        parts.append(TRANSITION_NAMES[r.transitions])
    if r.beat_zooms is not None:
        parts.append("zooms on the beat" if r.beat_zooms else "no zooms on the beat")
    if r.title:
        parts.append(f"the title “{r.title}”" + (f" with “{r.subtitle}” under it" if r.subtitle else ""))
    if r.end_text:
        parts.append(f"“{r.end_text}” at the end")
    parts += [f"“{x.text}” at {clock(x.at)}" for x in r.texts]
    out = [f"From your request: {', '.join(parts)}." if parts else
           "Nothing in your request matched a setting the editor has, so the form's choices were used."]
    if r.unsupported:
        out.append("Not possible yet: " + "; ".join(r.unsupported) + ".")
    return out
