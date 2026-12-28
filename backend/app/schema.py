"""The edit plan: the contract between deciding an edit and performing it.

All times are seconds in the SOURCE video. The renderer works out output times,
so a clip can be switched on or off without rewriting the captions.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Aspect = Literal["9:16", "16:9", "1:1", "original"]
Pace = Literal["relaxed", "normal", "fast"]
# Colour treatments the renderer knows. "none" leaves the picture as it was filmed.
Look = Literal["none", "warm", "cool", "cinematic", "bright", "moody", "black_and_white", "vivid", "film", "vhs",
               "teal_orange", "neon", "teal_night"]
CaptionSize = Literal["small", "medium", "large"]
CaptionPosition = Literal["bottom", "middle", "top"]
# "line" shows the sentence with the spoken word lit up; "pop" shows a few words at a time, big, popping in as
# they are said (the style of Reels and Shorts); "word" shows one word at a time.
CaptionStyle = Literal["line", "pop", "word"]
# How one shot gives way to the next. "cut" is no transition. "flash" cuts through a burst of white; "glitch" is a
# cut hit by a split-second digital glitch (colours torn apart, the picture jolted), as in viral reels.
Transition = Literal["cut", "dissolve", "fade_black", "slide", "wipe", "zoom", "whip", "flash", "glitch"]
# The plan's choice of transitions. "auto" lets the planner choose from the pace and the music.
# "between" keeps cuts inside each file and dissolves where one file gives way to the next.
TitleStyle = Literal["bold", "elegant", "minimal"]  # the lettering of titles
# "viral" is the style of trending reels: hard cuts on the beat, white flashes on the big beats, glitches between.
TransitionStyle = Literal["auto", "none", "between", "smooth", "dynamic", "fade_black", "slide", "zoom", "whip", "flash",
                          "glitch", "viral"]
# Ready-made kinds of video. A preset fills the form's choices and changes which moments are judged best.
Preset = Literal["none", "travel", "vlog", "birthday", "promo", "highlights", "viral", "lyric", "cinematic"]
# Lyrics of the song on the picture, in a montage: their lettering, colour, where they sit, and how they appear.
# "mix" colours the lines white and pink in turn; "auto" puts each line in the empty space beside the person.
LyricStyle = Literal["elegant", "bold", "minimal"]
LyricColor = Literal["mix", "white", "pink", "gold", "blue"]
LyricPosition = Literal["auto", "left", "right", "center", "bottom"]
LyricReveal = Literal["word", "line"]
# How many effects the song's structure gets: punches on its hits, jolts, flashes and a colour reveal on the drop,
# light leaks in calm parts, a strobe into the drop. "off" leaves effects to the other settings.
Intensity = Literal["off", "subtle", "bold", "extreme"]


class Strict(BaseModel):
    # Unknown keys are refused, so a model cannot invent an effect that is silently ignored.
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Options(Strict):
    mode: Literal["talking", "montage"] = "talking"
    preset: Preset = "none"
    aspect: Aspect = "9:16"
    captions: bool = True
    zooms: bool = True
    remove_fillers: bool = True
    pace: Pace = "normal"
    language: str | None = Field(None, pattern=r"^[a-z]{2,3}$")
    length: int = Field(30, ge=5, le=600)  # montage: wanted length in seconds
    keep_sound: bool = True  # montage with music: keep the clips' own sound, quietly, under it
    prompt: str | None = Field(None, max_length=600)  # what the user asked for, in their own words
    trim_to: int | None = Field(None, ge=5, le=3600)  # talking: make the video at most this long
    open_with_best: bool = False  # montage: start with the strongest shot
    transitions: TransitionStyle = "auto"
    beat_zooms: bool | None = None  # quick zoom punches on strong beats; None lets the planner choose
    look: Look | None = None  # colour look chosen in the form or by a preset; a request or reference wins
    caption_size: CaptionSize | None = None
    caption_style: CaptionStyle | None = None  # None: what suits the preset
    slow_motion: bool | None = None  # montage: slow down the best moments; None lets the planner choose
    speed_ramps: bool | None = None  # montage: shots that rush in and slow down onto the cut
    steady: bool | None = None  # steady shaky shots; None steadies the shakiest
    clean_sound: bool | None = None  # take out hiss and hum; None does it for talking videos
    sound_effects: bool | None = None  # whooshes on transitions; None adds them to lively montages
    shake: bool | None = None  # montage: the camera jolts on the beat; None lets the preset choose
    lyrics: bool | None = None  # montage: find the song's lyrics, show them as sung and cut on their lines
    lyrics_text: str | None = Field(None, max_length=6000)  # the lyrics as the user wrote them, for their spelling
    lyric_style: LyricStyle | None = None
    lyric_color: LyricColor | None = None
    letterbox: bool | None = None  # widescreen bars: the picture is a wide strip across the frame
    energy_cuts: bool | None = None  # montage: cut by the song's energy, with bursts and a black pause before the drop
    intensity: Intensity | None = None  # montage with a song: effects placed by the song; None: the preset's
    # Which part of the song: "best" is its strongest stretch, "start" its beginning; song_start (seconds) is a part
    # the user chose and wins over both. None: what suits the edit (the best part; a lyric edit's first sung line).
    song_part: Literal["best", "start"] | None = None
    song_start: float | None = Field(None, ge=0, le=3600)
    glow: bool | None = None  # a soft glow on the bright parts of the picture
    title: str | None = Field(None, max_length=80)  # opening title, as typed in the form
    subtitle: str | None = Field(None, max_length=80)
    end_text: str | None = Field(None, max_length=80)  # closing words, such as a shop's address
    title_style: TitleStyle | None = None  # None: what suits the preset
    shot_seconds: float | None = Field(None, ge=0.3, le=15)  # how long a shot lasts, when copied from a reference
    reference: str | None = Field(None, pattern=r"^reference\.[a-z0-9]{2,5}$")  # set by the server, never the page
    reference_name: str | None = Field(None, max_length=200)


class Media(Strict):
    """What inspection found in a source file. Photos have no duration; music has no picture."""
    kind: Literal["video", "photo", "music"] = "video"
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool


class Zoom(Strict):
    """Scale at the start and end of a clip. 1.0 is no zoom."""
    start: float = Field(1.0, ge=1, le=1.6)
    end: float = Field(1.0, ge=1, le=1.6)


class Clip(Strict):
    id: str
    source: str
    start: float = Field(ge=0)
    end: float
    enabled: bool = True
    kind: Literal["keep", "silence", "filler"] = "keep"
    zoom: Zoom = Zoom()
    focus_x: float = Field(0.5, ge=0, le=1)
    focus_y: float = Field(0.5, ge=0, le=1)
    volume: float = Field(1.0, ge=0, le=2)  # the clip's own sound
    fade_in: bool = False  # from black
    fade_out: bool = False  # to black
    transition: Transition = "cut"  # how the previous shot gives way to this one
    transition_seconds: float = Field(0.5, ge=0.1, le=1.5)
    punches: list[float] = Field([], max_length=40)  # quick zooms, in seconds from the clip's start
    # Speed: 0.5 plays at half speed (slow motion), 2 at double. With speed_to the speed changes smoothly from
    # speed to speed_to across the clip (a speed ramp); a ramped clip plays without its own sound.
    speed: float = Field(1.0, ge=0.25, le=4)
    speed_to: float | None = Field(None, ge=0.25, le=4)
    hold: float = Field(0.0, ge=0, le=5)  # seconds the last frame is frozen after the clip
    steady: bool = False  # steady a shaky shot (the picture is cropped in a little)
    # Where the crop follows a moving face: (source time, x, y), x and y as fractions. Empty: focus_x, focus_y.
    path: list[tuple[float, float, float]] = Field([], max_length=80)
    reverse: bool = False  # the shot plays backwards (a rewind)

    def played(self) -> float:
        """Seconds of the source footage, as they last in the finished video, before any freeze."""
        n = self.end - self.start
        return n * 2 / (self.speed + self.speed_to) if self.speed_to else n / self.speed

    def seconds(self) -> float:
        """How long the clip lasts in the finished video."""
        return self.played() + self.hold

    def out_at(self, t: float) -> float:
        """Seconds after the clip starts at which source time t is shown."""
        u = min(max(t, self.start), self.end) - self.start
        if not self.speed_to or abs(self.speed_to - self.speed) < 1e-6:
            return u / self.speed
        # Speed changes evenly over the clip's played time T: source time = s0*x + (s1-s0)*x*x/(2T).
        s0, s1, T = self.speed, self.speed_to, self.played()
        k = (s1 - s0) / T
        return (-s0 + (s0 * s0 + 2 * k * u) ** 0.5) / k


class Word(Strict):
    text: str = Field(max_length=80)
    start: float = Field(ge=0)
    end: float


class Caption(Strict):
    id: str
    source: str
    words: list[Word] = Field(min_length=1)
    highlight: bool = False


class Title(Strict):
    """Text on the picture. An opening title starts the video, an ending closes it, and other text sits on one
    clip, so it moves with that clip when shots are moved, and is hidden while the clip is cut."""
    id: str
    kind: Literal["opening", "ending", "text"] = "text"
    text: str = Field(min_length=1, max_length=80)
    sub: str | None = Field(None, max_length=80)  # a smaller second line
    clip: str | None = None  # for "text": the clip it is shown on
    offset: float = Field(0, ge=0, le=600)  # for "text": seconds after that clip starts
    seconds: float = Field(2.5, ge=0.5, le=10)
    position: CaptionPosition = "middle"


class Lyric(Strict):
    """One sung line of the song. Times are seconds of the SONG, so the line stays with its words when the video
    starts at another point of the song."""
    id: str
    words: list[Word] = Field(min_length=1, max_length=40)


class Music(Strict):
    source: str
    start: float = Field(0, ge=0)  # where in the song the video begins
    volume: float = Field(1.0, ge=0, le=2)
    beats: list[float] = Field([], max_length=20000)  # song times, kept so changes can stay on the beat
    energy: list[float] = Field([], max_length=20000)  # per beat, how loud the song is (0 to 1)
    hits: list[float] = Field([], max_length=20000)  # per beat, how hard it hits (0 to 1)


class Grade(Strict):
    """A colour correction, worked out so the user's footage looks like a reference video."""
    brightness: float = Field(0, ge=-0.3, le=0.3)
    contrast: float = Field(1, ge=0.5, le=2)
    saturation: float = Field(1, ge=0, le=2.5)
    warmth: float = Field(0, ge=-0.4, le=0.4)  # above 0 more orange, below 0 more blue


class EditPlan(Strict):
    version: Literal[1] = 1
    width: int = Field(ge=64, le=3840)
    height: int = Field(ge=64, le=3840)
    fps: int = Field(ge=10, le=60)
    show_captions: bool = True
    clips: list[Clip] = Field(min_length=1, max_length=3000)
    captions: list[Caption] = []
    music: Music | None = None
    look: Look = "none"
    grade: Grade | None = None
    caption_size: CaptionSize = "medium"
    caption_position: CaptionPosition = "bottom"
    caption_style: CaptionStyle = "line"
    clean_sound: bool = False  # take hiss and hum out of the clips' own sound
    duck: bool = True  # music goes quieter while someone speaks
    sound_effects: bool = False  # whooshes on transitions and speed ramps
    shake: bool = False  # the picture jolts on beat cuts and beat zooms, as in viral reels
    lyrics: list[Lyric] = Field([], max_length=600)  # the whole song's lines; those in the video are shown
    show_lyrics: bool = False
    lyric_style: LyricStyle = "elegant"
    lyric_color: LyricColor = "mix"
    lyric_position: LyricPosition = "auto"
    lyric_reveal: LyricReveal = "word"
    letterbox: bool = False  # the picture is a 2.39:1 strip, with black bars above and below
    blackouts: list[tuple[float, float]] = Field([], max_length=10)  # seconds of the video when the picture is black
    intensity: Intensity = "off"
    glow: bool = False
    # Placed by the effects director from the song (ai/director.py), again after every change: seconds of the video.
    flashes: list[float] = Field([], max_length=60)  # a burst of white light
    jolts: list[float] = Field([], max_length=80)  # the camera jolts
    strobes: list[tuple[float, float]] = Field([], max_length=40)  # moments of black, flickering
    leaks: list[float] = Field([], max_length=30)  # a warm light leak drifts across
    colour_from: float | None = None  # black and white until this moment, then colour (on the drop)
    transitions: TransitionStyle = "none"  # the style the clips' transitions were chosen from
    beat_zooms: bool = False
    titles: list[Title] = Field([], max_length=20)
    title_style: TitleStyle = "bold"
    planned_by: str = "rules"
    notes: list[str] = []
