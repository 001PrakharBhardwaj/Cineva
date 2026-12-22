"""Phase 4: measure how a reference video is edited, and copy that style onto the user's own footage.

Only measurable things are copied: how long shots last, the shape, the colour, whether there are
captions and where, whether cuts land on the beat, and fades at the start and end. The reference's
footage, music and logos are never used in the result.
"""
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from . import ffmpeg, media
from .media import FrameInfo
from .schema import Aspect, CaptionPosition, CaptionSize, EditPlan, Grade, Options


@dataclass
class Colour:
    brightness: float
    contrast: float
    saturation: float
    warmth: float


@dataclass
class Style:
    duration: float
    aspect: Aspect
    shot_seconds: float
    cuts: int
    colour: Colour
    captions: bool = False
    caption_position: CaptionPosition = "bottom"
    caption_size: CaptionSize = "medium"
    tempo: float | None = None
    on_beat: bool = False
    fade_in: bool = False
    fade_out: bool = False
    notes: list[str] = field(default_factory=list)


def colour_of(frames: list[FrameInfo]) -> Colour:
    """The typical colour of a set of frames. Medians, so one odd frame does not decide."""
    pick = lambda name: float(np.median([getattr(f, name) for f in frames])) if frames else 0.0
    return Colour(pick("brightness"), pick("contrast"), pick("saturation"), pick("warmth"))


def nearest_aspect(w: int, h: int) -> Aspect:
    ratio = w / h
    return min((("9:16", 9 / 16), ("1:1", 1.0), ("16:9", 16 / 9)), key=lambda a: abs(np.log(ratio / a[1])))[0]


def text_band(img: np.ndarray):
    """Where burned-in caption text is in a frame: (centre, line height) as fractions of the frame height,
    and the text found, or None.

    Caption text is bright letters with a dark outline or shadow, packed tightly along a line.
    Each row of the picture is checked for many bright-to-dark changes close together.
    """
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    s, v = hsv[..., 1], hsv[..., 2]
    hue = hsv[..., 0]
    bright = (v > 185) & ((s < 70) | ((hue >= 15) & (hue <= 40) & (s > 90)))  # white or yellow letters
    dark = cv2.dilate((v < 70).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    text = (bright & dark).astype(np.int8)
    changes = (np.abs(np.diff(text, axis=1)) > 0).sum(axis=1)  # letters make many edges per row
    rows = np.convolve(changes >= max(10, w // 60), np.ones(5) / 5, mode="same") > 0.5
    if rows.sum() < h * 0.015 or rows.sum() > h * 0.3:  # captions fill a few lines, not the whole picture
        return None
    edges = np.flatnonzero(np.diff(np.r_[0, rows.astype(np.int8), 0]))
    bands = [(a, b) for a, b in zip(edges[::2], edges[1::2])]
    a, b = max(bands, key=lambda ab: ab[1] - ab[0])
    if (b - a) > h * 0.3:  # a whole patterned picture, not a line of text
        return None
    # Captions of two lines sit close together: take the block around the tallest band.
    block = [(x, y) for x, y in bands if x < b + h * 0.08 and y > a - h * 0.08]
    a, b = min(x for x, _ in block), max(y for _, y in block)
    xs = np.flatnonzero(text[a:b].any(axis=0))
    if not len(xs) or abs((xs[0] + xs[-1]) / 2 / w - 0.5) > 0.1:  # captions are centred
        return None
    line = (b - a) / h / max(1, len(block))
    if line * h / min(h, w) > 0.13:  # taller than any caption line
        return None
    return (a + b) / 2 / h, line, text[a:b]


def changing(masks: list[np.ndarray]) -> bool:
    """Captions show different words over time. A logo or a pattern in the picture stays the same."""
    small = [cv2.resize(m.astype(np.float32), (48, 6), interpolation=cv2.INTER_AREA) > 0.15 for m in masks]
    differ = [(x & y).sum() / max(1, (x | y).sum()) < 0.6 for x, y in zip(small, small[1:])]
    return sum(differ) >= 2 and float(np.mean(differ)) >= 0.08


def brightness_at(path: Path, t: float, out: Path) -> float | None:
    try:
        ffmpeg.run(["-ss", f"{max(0.0, t):.3f}", "-i", path, "-frames:v", 1, "-update", 1, "-vf", "scale=160:-2", out])
        return float(cv2.cvtColor(media.read_image(out), cv2.COLOR_BGR2GRAY).mean())
    except (ffmpeg.FFmpegError, OSError):
        return None


def analyse_reference(path: Path, work: Path, stage=lambda name, f: None) -> Style:
    """Measure a reference video."""
    info = media.probe(path)
    if info.duration < 2:
        raise media.MediaError("The reference video is too short to learn a style from")
    work.mkdir(parents=True, exist_ok=True)
    try:
        stage("Studying the reference video", 0.02)
        found = np.array(media.find_cuts(path))
        # A shaking or flashing picture changes as much as a cut, but many times a second. Real cuts stand alone.
        alone = [t for t in found if (np.abs(found - t) < 0.25).sum() == 1]
        scenes = [float(t) for t in alone if 0.2 < t < info.duration - 0.2]
        frames = media.extract_frames(path, work / "frames", info.duration)
        looked = media.look_at_frames(frames)
        lengths = np.diff([0.0, *scenes, info.duration])
        style = Style(duration=info.duration, aspect=nearest_aspect(info.width, info.height),
                      shot_seconds=float(np.clip(np.median(lengths), 0.3, 15)), cuts=len(scenes),
                      colour=colour_of([f for f in looked if f.brightness > 20]))

        found = [b for _, p in frames if (b := text_band(media.read_image(p))) is not None]
        if len(found) >= max(3, 0.25 * len(frames)) and changing([m for *_, m in found]):
            centre, height = np.median([c for c, _, _ in found]), np.median([x for _, x, _ in found])
            style.captions = True
            style.caption_position = "top" if centre < 0.38 else "middle" if centre < 0.62 else "bottom"
            size = height * info.height / min(info.width, info.height)  # line height against the short side
            # Measured on the editor's own captions: small about 0.046, medium 0.061, large 0.072.
            style.caption_size = "small" if size < 0.053 else "large" if size > 0.067 else "medium"

        if info.has_audio:
            beats = np.array(media.beats(path, work))
            if len(beats) >= 8:
                style.tempo = float(60 / np.median(np.diff(beats)))
                if len(scenes) >= 4:
                    style.on_beat = on_beat(np.array(scenes), beats)

        bright = float(np.median([f.brightness for f in looked])) if looked else 0.0
        first, last = brightness_at(path, 0.02, work / "a.jpg"), brightness_at(path, info.duration - 0.06, work / "b.jpg")
        style.fade_in = first is not None and first < min(25, bright / 3)
        style.fade_out = last is not None and last < min(25, bright / 3)
        return style
    finally:
        shutil.rmtree(work, ignore_errors=True)


def on_beat(cuts: np.ndarray, beats: np.ndarray) -> bool:
    """Whether cuts follow the music's rhythm.

    Each cut's place within its half-beat is worked out from the beats around it. Cuts that follow the
    rhythm all sit at the same place, even when the beat finder locked onto the off-beat; random cuts
    are spread evenly. The half-beat is used because editors cut on beats and between them.
    """
    inside = cuts[(cuts > beats[0]) & (cuts < beats[-1])]
    if len(inside) < 4:
        return False
    i = np.searchsorted(beats, inside) - 1
    phase = (inside - beats[i]) / (beats[i + 1] - beats[i]) * 2 % 1  # 0 to 1 within a half-beat
    together = abs(np.mean(np.exp(2j * np.pi * phase)))  # 1 when every cut is at the same place, near 0 at random
    return bool(together >= 0.75)


def grade(ref: Colour, mine: Colour) -> Grade:
    """A colour correction that moves the user's footage towards the reference's colour."""
    if ref.saturation < 14:  # a black-and-white reference
        sat = 0.0
    else:
        sat = float(np.clip(ref.saturation / max(mine.saturation, 8), 0.4, 1.8))
    return Grade(brightness=round(float(np.clip((ref.brightness - mine.brightness) / 255, -0.2, 0.2)), 3),
                 contrast=round(float(np.clip(ref.contrast / max(mine.contrast, 5), 0.7, 1.5)), 3),
                 saturation=round(sat, 3),
                 warmth=round(float(np.clip((ref.warmth - mine.warmth) / 255 * 1.5, -0.3, 0.3)), 3))


def pace_for(seconds: float) -> str:
    return "fast" if seconds < 1.6 else "relaxed" if seconds > 3.5 else "normal"


def apply(s: Style, o: Options) -> Options:
    """Options with the reference's style. A written request, read afterwards, can still change them."""
    update = {"aspect": s.aspect, "shot_seconds": round(s.shot_seconds, 2), "pace": pace_for(s.shot_seconds)}
    if o.mode == "montage":
        update["length"] = int(np.clip(round(s.duration), 5, 180))
    else:
        update["captions"] = s.captions
    return o.model_copy(update=update)


def finish(plan: EditPlan, s: Style, footage: list[FrameInfo], mode: str) -> EditPlan:
    """Settings that live on the plan: colour, caption style and fades."""
    if footage:
        plan.grade = grade(s.colour, colour_of(footage))
    if mode == "talking" and s.captions:
        plan.caption_position, plan.caption_size = s.caption_position, s.caption_size
    on = [c for c in plan.clips if c.enabled]
    if on:
        on[0].fade_in = s.fade_in or (mode == "montage")
        on[-1].fade_out = s.fade_out or (mode == "montage")
    plan.notes = describe(s, plan, mode) + plan.notes
    return plan


def describe(s: Style, plan: EditPlan, mode: str) -> list[str]:
    shape = {"9:16": "vertical", "16:9": "wide", "1:1": "square", "original": "its shape"}[s.aspect]
    g = plan.grade
    colour = []
    if g:
        if g.saturation == 0:
            colour.append("black and white")
        else:
            if g.warmth > 0.04:
                colour.append("warmer")
            elif g.warmth < -0.04:
                colour.append("cooler")
            if g.saturation > 1.15:
                colour.append("more colourful")
            elif g.saturation < 0.85:
                colour.append("softer colours")
        if g.contrast > 1.12:
            colour.append("more contrast")
        elif g.contrast < 0.9:
            colour.append("less contrast")
        if g.brightness > 0.04:
            colour.append("brighter")
        elif g.brightness < -0.04:
            colour.append("darker")
    parts = [shape, f"shots of about {s.shot_seconds:.1f} seconds",
             "colour " + ", ".join(colour) if colour else "similar colour"]
    if mode == "talking":
        parts.append(f"{s.caption_size} captions at the {s.caption_position}" if s.captions else "no captions")
    else:
        parts.append(f"about {int(np.clip(round(s.duration), 5, 180))} seconds long")
    out = ["Style copied from the reference: " + ", ".join(parts) + "."]
    if s.on_beat and mode == "montage" and not plan.music:
        out.append("The reference cuts on the beat of its music. Its music is not used: add your own song to cut on the beat too.")
    if s.captions and mode == "montage":
        out.append("The reference has captions, but montages don't have captions yet.")
    if mode == "talking" and s.cuts >= 4 and s.shot_seconds < 2.5:
        out.append("The reference cuts very often. A talking video only cuts where pauses are, so it changes framing more often instead.")
    return out
