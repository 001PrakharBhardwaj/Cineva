"""Ready-made kinds of video: travel, vlog, birthday, promo, highlights and viral reels.

A preset does two things. It fills in the choices a person would otherwise have to know to make (pace,
transitions, colour, zooms on the beat, length), and it changes what counts as a good moment: a travel video
wants steady, sharp scenery, a birthday wants faces, highlights want movement. Anything the user chooses in
the form or writes in a request still wins over the preset.
"""
import re
from dataclasses import dataclass

from ..schema import Preset


@dataclass(frozen=True)
class Taste:
    """How sampled frames are scored in a montage. The defaults are the plain montage's."""
    face: float = 0.15  # added when a face is in the picture
    sharp: float = 0.5
    shake_from: float = 15  # movement between samples above this counts as shaking
    shake: float = 0.8  # how much shaking costs
    action: float = 0.0  # reward for movement below the shaking level: something is happening


PLAIN = Taste()
TASTES: dict[str, Taste] = {
    "travel": Taste(face=0.0, sharp=0.6, shake=1.0),  # scenery: sharp and steady matter, faces do not
    "vlog": Taste(face=0.35),
    "birthday": Taste(face=0.4, shake_from=20),  # people, even when the camera moves a little
    "promo": Taste(sharp=0.65, shake=1.1),  # clean, sharp product shots
    "highlights": Taste(face=0.1, shake_from=28, shake=0.5, action=0.3),  # the moments where things happen
    "viral": Taste(face=0.25, shake_from=24, shake=0.6, action=0.25),  # people and movement: what stops a scroll
    "lyric": Taste(face=0.3, shake_from=26, shake=0.4),
    "cinematic": Taste(face=0.15, sharp=0.6, shake=0.9, action=0.2),  # clean, sharp shots with something moving  # people, and the hand-held feel is part of the look
}
END_STRONG = {"promo", "highlights", "viral"}  # the second best shot closes the video

# What each preset chooses, per kind of video. Keys are request settings (see request.Request).
PRESETS: dict[str, dict] = {
    "travel": {
        "title": "Travel", "blurb": "Scenery first: steady, sharp shots, slow motion, smooth dissolves and vivid colour.",
        "lettering": "elegant", "hints": {"title": "Goa 2026", "subtitle": "A family trip"},
        "montage": {"pace": "normal", "transitions": "smooth", "look": "vivid", "beat_zooms": False,
                    "open_with_best": True, "length": 30, "slow_motion": True, "steady": True},
    },
    "vlog": {
        "title": "Vlog", "blurb": "People talking: quick pace, big pop-up captions, clean sound.",
        "lettering": "bold", "hints": {"title": "Day 1 in Goa", "end_text": "See you tomorrow!"},
        "talking": {"pace": "fast", "captions": True, "caption_size": "large", "zooms": True,
                    "remove_fillers": True, "transitions": "between",
                    "caption_style": "pop", "clean_sound": True},
        "montage": {"pace": "normal", "transitions": "dynamic", "keep_sound": True, "beat_zooms": False,
                    "length": 45},
    },
    "birthday": {
        "title": "Birthday or party", "blurb": "Faces and smiles first, warm colour, soft dissolves, zooms on the beat.",
        "lettering": "elegant", "hints": {"title": "Happy birthday, Riya!", "subtitle": "21 today"},
        "montage": {"pace": "normal", "transitions": "smooth", "look": "warm", "beat_zooms": True,
                    "open_with_best": True, "keep_sound": True, "length": 45, "slow_motion": True},
    },
    "promo": {
        "title": "Promo or ad", "blurb": "Short and punchy: fast cuts, speed ramps, whooshes, bright colour, best shots first and last.",
        "lettering": "bold", "hints": {"title": "Cafe Lila", "end_text": "Open daily, 8am to 10pm"},
        "montage": {"pace": "fast", "transitions": "dynamic", "look": "bright", "beat_zooms": True,
                    "open_with_best": True, "keep_sound": False, "length": 15, "speed_ramps": True,
                    "sound_effects": True, "intensity": "bold"},
    },
    "highlights": {
        "title": "Highlights", "blurb": "Sport or action: slow motion, speed ramps and whooshes, best moments first and last.",
        "lettering": "bold", "hints": {"title": "Season highlights"},
        "montage": {"pace": "fast", "transitions": "dynamic", "look": "cinematic", "beat_zooms": True,
                    "open_with_best": True, "length": 30, "slow_motion": True, "speed_ramps": True,
                    "sound_effects": True, "intensity": "bold"},
    },
    "viral": {
        "title": "Viral reel", "blurb": "The trending reel edit: the best moment first as a hook, hard cuts on the beat, "
                                       "velocity ramps, camera shake, white flashes and glitches, punchy colour.",
        "lettering": "bold", "hints": {"title": "Wait for it…"},
        "talking": {"pace": "fast", "captions": True, "caption_size": "large", "zooms": True,
                    "remove_fillers": True, "transitions": "none", "caption_style": "word", "clean_sound": True},
        "montage": {"pace": "fast", "transitions": "viral", "look": "vivid", "beat_zooms": True,
                    "open_with_best": True, "keep_sound": False, "length": 15, "slow_motion": True,
                    "speed_ramps": True, "sound_effects": True, "shake": True, "intensity": "extreme"},
    },
    "lyric": {
        "title": "Lyric edit", "blurb": "The song's words appear as they are sung, word by word, in elegant lettering "
                                       "beside you; a new shot comes with every line. Paste the lyrics for exact words.",
        "lettering": "elegant", "hints": {"title": "Night rides"},
        "montage": {"pace": "normal", "transitions": "none", "look": "cinematic", "beat_zooms": False,
                    "open_with_best": False, "keep_sound": False, "length": 20, "slow_motion": False,
                    "speed_ramps": False, "steady": False, "sound_effects": False, "lyrics": True, "intensity": "off"},
    },
    "cinematic": {
        "title": "Cinematic", "blurb": "Cut like a music video: widescreen bars, a cold night look, long shots where the "
                                      "song is calm, bursts of very quick shots on its hardest hits, and a moment of "
                                      "black just before the drop.",
        "lettering": "elegant", "hints": {"title": "Midnight run"},
        "montage": {"pace": "normal", "transitions": "none", "look": "teal_night", "beat_zooms": False,
                    "open_with_best": False, "keep_sound": False, "length": 30, "slow_motion": True,
                    "speed_ramps": False, "sound_effects": False, "letterbox": True,
                    "energy_cuts": True, "intensity": "subtle"},
    },
}

# Request words for each preset, checked in this order.
WORDS: list[tuple[Preset, str]] = [
    ("cinematic", r"\bcinematic (edit|reel|video|montage|style|cut)s?\b|\bmusic[\s-]video\b|\bmovie[\s-]style\b|"
                  r"\b(film|movie) trailer\b|\btrailer[\s-](edit|style)"),
    ("lyric", r"\blyric(al)? (edit|video|reel)s?\b|\b(with|show|add|put)( the)?( song'?s?)? lyrics\b|\blyrics (edit|video|on (the )?(screen|video))"),
    ("viral", r"\bviral\b|\btrending\b|\bvelocity edit|\b(insta(gram)?|tiktok|capcut)[\s-]*(style )?(edit|reel)s?\b|"
              r"\b(an?|my) edit\b|\bedit (like|that goes) (the )?(viral|trend)"),
    ("birthday", r"\bbirthday|\bbday\b|\bparty\b|\bcelebrat|\banniversary|\bwedding"),
    ("promo", r"\bpromo(tion(al)?)?\b|\badvert|\b(an|my|our) ad\b|\bad (video|reel)|\bcommercial\b|\bproduct (video|reel|launch)"),
    ("highlights", r"\bhighlights?\b|\bbest bits\b|\b(sports?|game|match|action) (video|reel|edit|montage)"),
    ("travel", r"\btravel|\btrip\b|\bholiday|\bvacation|\bjourney\b|\broad ?trip"),
    ("vlog", r"\bvlog|\bday in (the|my) life|\bdaily video"),
]


def detect(text: str) -> Preset | None:
    """The kind of video a request asks for, if it names one."""
    for name, pattern in WORDS:
        if re.search(pattern, text):
            return name
    return None


def fits(preset: str, mode: str) -> bool:
    return preset == "none" or mode in PRESETS[preset]


def choices(preset: str, mode: str) -> dict:
    """What the preset chooses for this kind of video, or nothing."""
    return dict(PRESETS.get(preset, {}).get(mode, {}))


def taste(preset: str) -> Taste:
    return TASTES.get(preset, PLAIN)


def lettering(preset: str) -> str:
    """The title lettering that suits the kind of video."""
    return PRESETS.get(preset, {}).get("lettering", "bold")


def listing() -> list[dict]:
    """For the page: every preset, what it chooses for each kind of video, and example titles."""
    return [{"name": k, "title": v["title"], "blurb": v["blurb"], "lettering": v["lettering"], "hints": v["hints"],
             **{m: v[m] for m in ("talking", "montage") if m in v}} for k, v in PRESETS.items()]
