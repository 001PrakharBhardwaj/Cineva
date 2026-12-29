"""Phase 3: turn a request in plain words into settings the editor understands.

Two readers fill the same form. Fixed rules catch clear words ("30 seconds", "warm", "no captions"),
and the local model, when it is running, fills in what is said less directly ("keep it snappy").
The rules win where both answer, because they cannot misread a number. Whatever is asked for
that the editor cannot do yet is listed, so the user is told instead of it being silently skipped.
"""
import re
from typing import Literal

from pydantic import BaseModel, Field

from ..schema import (Aspect, CaptionPosition, CaptionSize, CaptionStyle, EditPlan, Look, LyricColor, LyricPosition,
                      Intensity, LyricReveal, LyricStyle, Options, Pace, Preset, TransitionStyle)
from .. import lettering
from . import presets
from .speed import FREEZE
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
    slow_motion: bool | None = Field(None, description="Slow motion on the best moments")
    speed_ramps: bool | None = Field(None, description="Shots that rush in and slow down onto the cut")
    shake: bool | None = Field(None, description="Camera shake on the beat, as in viral reels")
    lyrics: bool | None = Field(None, description="Show the song's lyrics on the video as they are sung")
    lyric_style: LyricStyle | None = None
    lyric_color: LyricColor | None = None
    lyric_position: LyricPosition | None = None
    lyric_reveal: LyricReveal | None = None
    letterbox: bool | None = Field(None, description="Widescreen black bars above and below the picture")
    energy_cuts: bool | None = Field(None, description="Cut by the song's energy: long calm shots, quick bursts on "
                                     "hard hits, black before the drop")
    intensity: Intensity | None = Field(None, description="How many effects follow the song: off, subtle, bold, extreme")
    glow: bool | None = Field(None, description="A soft dreamy glow on the bright parts")
    song_part: Literal["best", "start"] | None = Field(None, description="Which part of the song: its best part "
                                                       "(chorus, drop) or its beginning")
    song_start: float | None = Field(None, ge=0, le=3600, description="Second of the song where the video starts")
    font: str | None = Field(None, max_length=40, description="A font for the text, by its name")
    font_on: Literal["all", "titles", "captions", "lyrics"] | None = None
    freeze_end: bool | None = Field(None, description="Freeze the last frame at the end")
    speed: float | None = Field(None, ge=0.5, le=2, description="Play the whole video faster or slower, such as 1.5")
    caption_style: CaptionStyle | None = Field(None, description="line = the sentence; pop = a few big words at a "
                                               "time; word = one word at a time")
    sound_effects: bool | None = Field(None, description="Whooshes on transitions")
    clean_sound: bool | None = Field(None, description="Take background noise, hiss and hum out")
    steady: bool | None = Field(None, description="Steady shaky footage")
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
    ("teal_night", r"\bteal night|\bcold (night )?(look|tones?|grade)|\bmusic[\s-]video (look|colou?rs?|grade)|"
                   r"\bdark teal|\bcyan (look|tones?)"),
    ("neon", r"\bneon\b|night (city )?(look|vibe|colou?rs?)|\bcyberpunk"),
    ("vhs", r"\bvhs\b|camcorder|\b(90s|y2k|retro tape|home video) (look|style|vibe|feel)"),
    ("film", r"film grain|\bgrainy\b|\bgrain\b|vintage|old film|\b(retro|analog(ue)?|35 ?mm|kodak|film camera) (look|style|vibe|feel|film)?"),
    ("teal_orange", r"teal (and|&|n) orange|orange (and|&|n) teal|blockbuster (look|colou?rs?|grade)|hollywood (look|colou?rs?|grade)"),
    ("black_and_white", r"black\s*(and|&|n)\s*white|\bb\s*&\s*w\b|\bb/w\b|monochrome|gr[ae]yscale"),
    ("cinematic", r"cinematic|\bfilmic\b|movie look|film look"),
    ("warm", r"\bwarm|golden|sunset tones?|orange tones?"),
    ("cool", r"\bcool (look|tones?|colou?rs?)|\bcold (look|tones?)|blue tones?|\bicy\b"),
    ("vivid", r"vivid|vibrant|colou?rful|saturated|punchy colou?rs?|colou?rs? pop"),
    ("moody", r"\bmoody|\bdark (look|tones?|mood|feel|vibe)|\bdark\b(?! (night|room|footage|clip|video))|gloomy|dramatic"),
    ("bright", r"\bbright|\bairy\b|light and airy|sunny look"),
]
NOT_YET = [  # things people ask for that the editor cannot do yet, and how to say so
    (r"time[\s-]*lapse|fast[\s-]*forward", "time-lapses"),
    (r"\breverse\b|\brewind\b|\bplay\w* (it |them |the \w+ )?backwards?\b", "playing the whole video backwards (name a shot instead, for example: play shot 2 backwards)"),
    (r"\b(spin|3d|cube|page[\s-]?turn|morph|light[\s-]?leak) transitions?",
     "that kind of transition (dissolves, fades through black, slides, wipes, zooms, whips, flashes and glitches are available)"),
    (r"\blogo\b|watermark", "logos and watermarks"),
    (r"stickers?|emojis?|\bgifs?\b", "stickers and emoji"),
    (r"voice[\s-]*over|narrat", "voice-over"),
    (r"(landscape|sunset|beach|mountain|food|people|crowd|sky|city|car|dog|cat|water)s? (shots?|scenes?|clips?|views?)",
     "choosing shots by what is in them (the editor judges sharpness, light and steadiness, not content)"),
]


def look_name(look: str) -> str:
    return {"teal_orange": "teal and orange", "vhs": "VHS tape"}.get(look, look.replace("_", " "))


TRANSITION_NAMES = {"auto": "transitions chosen for the pace", "none": "straight cuts, no transitions",
                    "between": "dissolves between files only",
                    "smooth": "smooth dissolves", "dynamic": "lively transitions", "fade_black": "fades through black",
                    "slide": "slide transitions", "zoom": "zoom transitions", "whip": "whip transitions",
                    "flash": "white flash transitions", "glitch": "glitch transitions",
                    "viral": "viral-style cuts with flashes and glitches on the beat"}


SONG = r"(?:song|music|track|audio|soundtrack)"
CLOCK = r"(\d{1,2}):(\d{2})|(\d+(?:\.\d+)?)\s*(?:s|secs?|seconds?)\b"


def song_words(t: str) -> tuple[str | None, float | None, str]:
    """Which part of the song is asked for: a time ("start the song at 1:05"), its best part ("use the chorus"),
    or its beginning. Returns the part, the time, and the text without the words that said so."""
    m = (re.search(r"\b(?:start|begin|play|use|cut)\w*(?: the)? " + SONG + r"(?: (?:part|bit))? (?:at|from)(?: the)? (?:" + CLOCK + r")"
                   r"(?: (?:mark|point|of it|in))?", t)
         or re.search(r"\b" + SONG + r" (?:from|starting at|at) (?:" + CLOCK + r")", t)
         or re.search(r"\b(?:from|at) (?:" + CLOCK + r") (?:of|in|into) the " + SONG, t))
    if m:
        mins, secs, plain = m.group(1), m.group(2), m.group(3)
        at = int(mins) * 60 + int(secs) if mins is not None else float(plain)
        return None, float(min(3600, at)), t[:m.start()] + " " + t[m.end():]
    m = re.search(r"\b(?:use|with|from|start (?:at|with|on)|play|pick|take|only)( the)? (chorus|hook|drop|best part|"
                  r"catch(?:y|iest) part|strongest part|main part|loudest part|peak)\b(?: of the " + SONG + r")?|"
                  r"\b(?:the )?" + SONG + r"'?s? (chorus|hook|drop|best part)\b|\bbest part of the " + SONG, t)
    if m:
        return "best", None, t[:m.start()] + " " + t[m.end():]
    m = re.search(r"\b(?:from|at) the (?:very )?(?:start|beginning) of the " + SONG + r"|\b" + SONG +
                  r" from the (?:very )?(?:start|beginning)|\buse the (?:song'?s )?intro\b", t)
    if m:
        return "start", None, t[:m.start()] + " " + t[m.end():]
    return None, None, t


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


FONT_WORDS = (r"\bfonts?\b|\btype ?face\b|\bletter(ing|s)?\b|\btitles?\b|\bcaptions?\b|\bsubtitles?\b|\blyrics?\b"
              r"|\btext\b|\bheading\b|\bwritten\b")


def rules_request(prompt: str) -> Request:
    # Words to show on screen first, as typed. They are then taken out, so a title such as
    # "Fast and Furious" is never read as asking for a fast pace.
    found, prompt = extract(prompt)
    t = " " + re.sub(r"\s+", " ", prompt.lower().replace("’", "'")) + " "
    part, at, t = song_words(t)  # read and taken out first: "start the song at 45 seconds" is not a length
    r = Request(song_part=part, song_start=at, length=seconds(t), preset=presets.detect(t), title=found.title, subtitle=found.subtitle,
                end_text=found.end_text, texts=found.texts)
    if found.asked_without_words:
        r.unsupported.append("a title without its words (write them in quotes, for example: title “Goa 2026”)")
    if said(t, r"\b(fast(?![\s-]*forward)|quick|snappy|energetic|hype|upbeat|rapid|tiktok style)\b"):
        r.pace = "fast"
    elif said(t, r"\b(slow|calm|relaxed|chill|gentle|peaceful|laid[\s-]back|easy[\s-]going)\b") and not said(t, r"slow[\s-]*mo"):
        r.pace = "relaxed"
    if said(t, r"\b(vertical|portrait|reels?|shorts|tiktok|stor(y|ies)|9[:x]16)\b"):
        r.aspect = "9:16"
    elif said(t, r"\b(youtube|widescreen(?![\s-]bars?)|horizontal|16[:x]9)\b|\bwide\b|\blandscape\b(?! (shot|scene|clip|view))"):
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
            r.unsupported.append(f"mixing colour looks (only one is used: {look_name(looks[0])})")
    elif said(t, r"natural|no filter|as filmed|original colou?rs?"):
        r.look = "none"
    if r.preset == "cinematic" and r.look == "cinematic":
        r.look = None  # "a cinematic edit" names the kind of video; its own look (teal night) goes with it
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
    speeds(t, r, no)
    named = lettering.find(t)
    if named and said(t, FONT_WORDS):
        r.font = named.id
        r.font_on = next((k for k, pattern in [("captions", r"\b(captions?|subtitles?)\b"), ("lyrics", r"\blyrics?\b"),
                                               ("titles", r"\btitles?\b|\bheading\b")] if said(t, pattern)), "all")
    for pattern, what in NOT_YET:
        if said(t, pattern) and what not in r.unsupported:
            r.unsupported.append(what)
    return r


def speeds(t: str, r: Request, no: str) -> None:
    """Speed, caption style and sound: the settings added after the first release of the request reader."""
    not_ = r"\b(no|without|remove|drop|stop|turn off|take out|lose|don't( add| want| use| do)?|skip|less)( the| any)? "
    if said(t, not_ + r"slow[\s-]*mo"):
        r.slow_motion = False
    elif said(t, r"slow[\s-]*mo(tion)?\b|\bslowed[\s-]down (moments?|shots?|parts?)"):
        r.slow_motion = True
    if said(t, not_ + r"(speed[\s-]*)?ramps?\b"):
        r.speed_ramps = False
    elif said(t, r"\bspeed[\s-]*ramp|\bramp(ed|ing|s)?( the)? speed|\bvelocity( edit)?"):
        r.speed_ramps = True
    if said(t, not_ + r"freeze"):
        r.freeze_end = False
    elif said(t, r"\bfreeze[\s-]*frame|\bfreeze (on |at )?the (end|last)|\b(end|finish) on a (still|freeze)|\bfreeze (it|the video) at the end"):
        r.freeze_end = True
    m = re.search(r"\b(\d(?:\.\d+)?)\s*x\b(?! ?\d)", t)
    if m and said(t, r"\b(speed|play|faster|slower|playback)\b|\b\d(\.\d+)?\s*x speed"):
        r.speed = min(2.0, max(0.5, float(m.group(1))))
    elif said(t, r"\b(normal|original|regular|real[\s-]time) speed\b"):
        r.speed = 1.0
    elif said(t, r"\bspeed (it |the video |everything |the talking |him |her |me )?up\b|\bplay (it |the video )?faster\b"):
        r.speed = 1.25
    if said(t, r"\bone word at a time|\bsingle[\s-]word (captions?|subtitles?)|(?<!by )\bword captions?\b"):
        r.caption_style = "word"
    elif said(t, r"\bword[\s-]by[\s-]word|\b(pop|popping|animated|bouncy|dynamic|tiktok|reels?|shorts|hormozi|karaoke)"
                 r"[\s-]*(style )?(captions?|subtitles?|subs)\b|\b(captions?|subtitles?) that pop"):
        r.caption_style = "pop"
    elif said(t, r"\b(classic|normal|plain|regular|full[\s-]sentence|simple|sentence) (captions?|subtitles?)"):
        r.caption_style = "line"
    if said(t, not_ + r"(sound effects?|sfx|whoosh)"):
        r.sound_effects = False
    elif said(t, r"\bsound effects?|\bsfx\b|\bwhoosh"):
        r.sound_effects = True
    if said(t, r"\b(remove|reduce|clean( up)?|cut( out)?|get rid of|fix|lose|less|take out|filter( out)?|kill)( the| any)? "
               r"(background |wind |room |fan |traffic )?(noise|hiss|hum|buzz(ing)?|static)\b|\bnoise (removal|reduction|"
               r"cancel\w*)|\bclean(er)? (up )?(the )?(sound|audio|voice)|\bdenois|\bcrisp(er)? (audio|sound|voice)"):
        r.clean_sound = True
    lyric_words(t, r)
    if said(t, r"\b(no|without|remove|drop|lose|take (off|out)|don't (add|want|use))( the| any)? (black |widescreen |cinema |movie |film )?bars"):
        r.letterbox = False
    elif said(t, r"\b(cinematic|cinema|widescreen|wide[\s-]screen|black|movie|film) bars?\b|\bletter[\s-]?box"):
        r.letterbox = True
    fx = r"(special )?(effects?|fx|vfx)"
    if said(t, r"\b(no|without|zero|skip the|turn off the)( any)? " + fx + r"\b"):
        r.intensity = "off"
    elif said(t, r"\b(extreme|insane|crazy|intense|heavy|max(imum)?|over[\s-]the[\s-]top|lots of|loads of|tons of|full) "
                 + fx + r"|\b(go|goes) (all out|crazy|wild|hard)\b|\bas many effects|\bhigh[\s-]intensity|\beffects? heavy"):
        r.intensity = "extreme"
    elif said(t, r"\b(bold|strong|more|big|punchy) " + fx + r"\b"):
        r.intensity = "bold"
    elif said(t, r"\b(subtle|light|few|minimal|soft|a (few|bit of)|some|less) " + fx + r"\b"):
        r.intensity = "subtle"
    if said(t, r"\b(no|without|remove|lose|turn off)( the)? (glow|bloom)"):
        r.glow = False
    elif said(t, r"\bglow(y|ing)?\b|\bdreamy\b|\bbloom\b|\bhazy\b"):
        r.glow = True
    if said(t, r"\b(even|steady|regular) cuts\b|\bno (fast |quick )?bursts"):
        r.energy_cuts = False
    elif said(t, r"\bcut\w* (it )?(to|with|by) the (song'?s |music'?s )?energy|\b(fast|quick|rapid)[\s-]?(fire )?(cut )?bursts?|"
                 r"\brapid[\s-]fire cuts|\b(pause|black|blackout|go black) (before|on|at) the drop|\bfollow\w* the "
                 r"(song'?s |music'?s )?(energy|build)"):
        r.energy_cuts = True
    shaking = r"(camera |screen |beat |zoom )?shak(e|es|ing)\b(?!n)( effects?| on the beats?)?"
    if said(t, not_ + shaking + r"( effects?)|\b(no|without|stop the) (camera |screen |beat )shak"):
        r.shake = False
    elif said(t, r"\b(add|with|some|more|use|want|put|plus|and|give it)( a| the| some)? " + shaking +
               r"|\bshak(e|es|ing) (on|to|with) the (beats?|music|drops?)|\b(camera|screen|beat|zoom)[\s-]shake"):
        if not said(t, r"\b(fix|remove|reduce|smooth( out)?|less|without)( the)? (camera )?shak"):
            r.shake = True
    if said(t, r"\b(don't|do not|no) (stabili[sz]|steady)"):
        r.steady = False
    elif said(t, r"\bstabili[sz]|\bsteady|\bsteadier|\bless shaky|\b(fix|remove|reduce|smooth( out)?)( the)? (camera )?shak"):
        r.steady = True


def lyric_words(t: str, r: Request) -> None:
    """Lyrics on the video, and how they look."""
    if not said(t, r"\blyric"):
        return
    if said(t, r"\b(no|without|remove|drop|hide|turn off|take out|lose|don't (show|add|want))( the| any)?( song'?s?)? lyrics"):
        r.lyrics = False
        return
    r.lyrics = True
    for colour, pattern in [("mix", r"\b(white|pink) (and|&|n) (white|pink)\b"), ("pink", r"\bpink|\bmagenta|\brose"), ("gold", r"\bgold|\byellow"),
                            ("blue", r"\bblue|\bcyan"), ("white", r"\bwhite\b"), ("mix", r"\b(mix|mixed|both colou?rs)")]:
        if said(t, pattern):
            r.lyric_color = colour
            break
    for where, pattern in [("left", r"\bleft\b"), ("right", r"\bright\b(?! (now|away))"), ("bottom", r"\bbottom|\bbelow\b"),
                           ("center", r"\b(middle|cent(er|re)d?)\b"), ("auto", r"\bbeside|\bnext to|\bempty (space|side)|\bautomatic")]:
        if said(t, pattern):
            r.lyric_position = where
            break
    for style, pattern in [("elegant", r"\b(elegant|fancy|classy|serif|script|aesthetic)\b"), ("bold", r"\b(bold|big|strong|loud|caps)\b"),
                           ("minimal", r"\b(minimal|simple|thin|clean|plain)\b")]:
        if said(t, pattern):
            r.lyric_style = style
            break
    if said(t, r"\b(whole|full|entire) lines?\b|\bline by line|\ba line at a time"):
        r.lyric_reveal = "line"
    elif said(t, r"\bword[\s-]by[\s-]word|\bone word at a time|\bas (they are|it is|they're) sung"):
        r.lyric_reveal = "word"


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
    if said(t, r"\bviral (style )?(" + word + r"|cuts)|\btrending " + word):
        return "viral"
    if said(t, r"\b(white )?flash(es|y)?\b[\w\s]{0,10}\b(" + word + r"|cuts?|between)|\bflash (on|to) white"):
        return "flash"
    if said(t, r"\bglitch(es|y)?\b"):
        return "glitch"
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
                                 "beat_zooms": r.beat_zooms, "slow_motion": r.slow_motion,
                                 "speed_ramps": r.speed_ramps, "caption_style": r.caption_style,
                                 "sound_effects": r.sound_effects, "clean_sound": r.clean_sound,
                                 "steady": r.steady, "shake": r.shake, "lyrics": r.lyrics,
                                 "lyric_style": r.lyric_style, "lyric_color": r.lyric_color,
                                 "letterbox": r.letterbox, "energy_cuts": r.energy_cuts, "intensity": r.intensity,
                                 "glow": r.glow, "song_part": r.song_part, "song_start": r.song_start}.items()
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
    on = [c for c in plan.clips if c.enabled]
    if r.freeze_end and on:
        on[-1].hold = FREEZE
    if r.lyric_position:
        plan.lyric_position = r.lyric_position
    if r.lyric_reveal:
        plan.lyric_reveal = r.lyric_reveal
    if r.speed and r.speed != 1:
        for c in plan.clips:
            c.speed, c.speed_to = r.speed, None
    named = lettering.LIBRARY.get(r.font or "") or lettering.find(r.font or "")
    if named:
        on = r.font_on or "all"
        if on in ("all", "titles"):
            plan.title_font = named.id
        if on in ("all", "captions"):
            plan.caption_font = named.id
        if on in ("all", "lyrics"):
            plan.lyric_font = named.id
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
        if r.captions or r.caption_style:
            r.unsupported.append("captions in montages")
        if r.speed and r.speed != 1 and r.pace is None:
            r.pace = "fast" if r.speed > 1 else "relaxed"  # a montage is cut to the music: quicker cuts, not faster footage
        r.captions = r.caption_size = r.caption_position = r.remove_fillers = r.caption_style = r.speed = None
    else:
        if r.slow_motion or r.speed_ramps:
            r.unsupported.append("slow motion and speed ramps in a talking video (they would slow the voice down: "
                                 "ask for it to play faster or slower instead)")
        if r.sound_effects:
            r.unsupported.append("sound effects in a talking video (they go on moving transitions, which it has none of)")
        if r.shake:
            r.unsupported.append("camera shake in a talking video (it goes on the beat of a montage's music)")
        if r.lyrics:
            r.unsupported.append("song lyrics in a talking video (make a montage with a song: a lyric edit)")
        r.slow_motion = r.speed_ramps = r.sound_effects = r.shake = None
        r.lyrics = r.lyric_style = r.lyric_color = r.lyric_position = r.lyric_reveal = None
        if r.energy_cuts:
            r.unsupported.append("cutting a talking video by a song's energy (it is cut where the speaker pauses)")
        if r.intensity and r.intensity != "off":
            r.unsupported.append("effects placed by a song in a talking video (they follow a montage's music)")
        r.energy_cuts = r.intensity = None
        if r.open_with_best:
            r.unsupported.append("moving the best moment of a talking video to the start")
        if r.keep_sound is False:
            r.unsupported.append("muting the voice of a talking video")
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
        parts.append("no colour change" if r.look == "none" else f"{look_name(r.look)} look")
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
    if r.slow_motion is not None:
        parts.append("slow motion on the best moments" if r.slow_motion else "no slow motion")
    if r.speed_ramps is not None:
        parts.append("speed ramps" if r.speed_ramps else "no speed ramps")
    if r.shake is not None:
        parts.append("camera shake on the beat" if r.shake else "no camera shake")
    if r.song_start is not None:
        parts.append(f"the song from {clock(r.song_start)}")
    elif r.song_part:
        parts.append("the best part of the song" if r.song_part == "best" else "the song from its beginning")
    if r.intensity:
        parts.append("no effects" if r.intensity == "off" else f"{r.intensity} effects that follow the song")
    if r.glow is not None:
        parts.append("a soft glow" if r.glow else "no glow")
    if r.letterbox is not None:
        parts.append("widescreen bars" if r.letterbox else "no widescreen bars")
    if r.energy_cuts is not None:
        parts.append("cuts that follow the song's energy" if r.energy_cuts else "even cuts on the beat")
    if r.lyrics is not None:
        parts.append(("the song's lyrics" + (f" in {r.lyric_color}" if r.lyric_color and r.lyric_color != "mix" else "")
                      + (f" on the {r.lyric_position}" if r.lyric_position in ("left", "right") else ""))
                     if r.lyrics else "no lyrics")
    if r.freeze_end:
        parts.append("a freeze frame at the end")
    named = lettering.LIBRARY.get(r.font or "")
    if named:
        parts.append(f"{'text' if (r.font_on or 'all') == 'all' else r.font_on} in the {named.name} font")
    if r.speed:
        parts.append("normal speed" if r.speed == 1 else f"played at {r.speed:g}× speed")
    if r.caption_style:
        parts.append({"line": "whole-sentence captions", "pop": "pop-up captions, a few words at a time",
                      "word": "captions one word at a time"}[r.caption_style])
    if r.sound_effects is not None:
        parts.append("sound effects" if r.sound_effects else "no sound effects")
    if r.clean_sound:
        parts.append("background noise taken out")
    if r.steady is not None:
        parts.append("shaky shots steadied" if r.steady else "no steadying")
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
