"""Inspection: metadata, sampled frames, scenes, loudness, faces and picture quality."""
import re
from dataclasses import dataclass
from pathlib import Path

import av
import cv2
import numpy as np

from . import config, ffmpeg
from .schema import Media

RATE = 16000
HOP = 0.02  # seconds per loudness reading


class MediaError(ValueError):
    pass


def probe(path: Path) -> Media:
    try:
        with av.open(str(path)) as f:
            if not f.streams.video:
                raise MediaError("This file has no video in it")
            v = f.streams.video[0]
            if v.duration and v.time_base:
                duration = float(v.duration * v.time_base)
            elif f.duration:
                duration = f.duration / av.time_base
            else:
                raise MediaError("Could not read how long this video is")
            fps = float(v.average_rate or v.guessed_rate or 30)
            has_audio = bool(f.streams.audio)
    except av.FFmpegError as e:
        raise MediaError("This file could not be opened as a video") from e
    # Decode one frame with FFmpeg: it applies phone rotation, which the raw metadata does not.
    first = path.parent / "first.jpg"
    try:
        ffmpeg.run(["-i", path, "-frames:v", 1, "-update", 1, first])
        h, w = read_image(first).shape[:2]
    except (ffmpeg.FFmpegError, OSError) as e:
        raise MediaError("This video's picture could not be read") from e
    finally:
        first.unlink(missing_ok=True)
    return Media(duration=round(duration, 3), width=w, height=h, fps=fps, has_audio=has_audio)


def save_photo(src: Path, out: Path) -> Media:
    """Copy a photo upright (phones store the turn separately), at most 4K, as a JPEG."""
    try:
        img = read_image(src)  # applies the phone's rotation
    except OSError as e:
        raise MediaError("This file could not be opened as a photo") from e
    h, w = img.shape[:2]
    scale = min(1, 3840 / max(w, h))
    if scale < 1:
        img = cv2.resize(img, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    h, w = img.shape[:2]
    if w < 64 or h < 64:
        raise MediaError("This photo is too small")
    ok, data = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 94])
    if not ok:
        raise MediaError("This photo could not be saved")
    data.tofile(out)
    return Media(kind="photo", duration=0, width=w, height=h, fps=0, has_audio=False)


def probe_music(path: Path) -> Media:
    try:
        with av.open(str(path)) as f:
            if not f.streams.audio:
                raise MediaError("This music file has no sound in it")
            a = f.streams.audio[0]
            duration = float(a.duration * a.time_base) if a.duration and a.time_base else (f.duration or 0) / av.time_base
    except av.FFmpegError as e:
        raise MediaError("This music file could not be opened") from e
    if duration < 3:
        raise MediaError("This music is too short to use")
    return Media(kind="music", duration=round(duration, 3), width=0, height=0, fps=0, has_audio=True)


def beats(path: Path, work: Path) -> list[float]:
    """Times of the beats in a song, in seconds."""
    return song_beats(path, work)[0]


def song_beats(path: Path, work: Path) -> tuple[list[float], list[float], list[float]]:
    """The beats of a song, and for each beat how loud the song is from it to the next (0 to 1 across the song) and
    how hard it hits (the strongest drum or note onset in it, 0 to 1): what a cinematic edit cuts by."""
    import librosa
    rate = 22050
    raw = work / "music.pcm"
    ffmpeg.run(["-i", path, "-vn", "-ac", 1, "-ar", rate, "-t", 900, "-f", "s16le", raw])
    y = np.fromfile(raw, np.int16).astype(np.float32) / 32768
    raw.unlink()
    if len(y) < rate or np.abs(y).max() < 1e-3:
        return [], [], []
    hop = 512
    onset = librosa.onset.onset_strength(y=y, sr=rate, hop_length=hop)
    _, found = librosa.beat.beat_track(onset_envelope=onset, sr=rate, hop_length=hop, units="time", trim=False)
    times = [round(float(t), 3) for t in found]
    if not times:
        return [], [], []
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    level = 20 * np.log10(rms + 1e-6)
    frame = lambda t: min(len(level) - 1, int(t * rate / hop))
    edges = [frame(t) for t in times] + [len(level)]
    loud = np.array([float(np.mean(level[a:max(a + 1, b)])) for a, b in zip(edges, edges[1:])])
    hits = np.array([float(np.max(onset[a:max(a + 1, b)])) for a, b in zip(edges, edges[1:])])
    scale = lambda v: np.clip((v - np.percentile(v, 5)) / max(1e-6, np.percentile(v, 95) - np.percentile(v, 5)), 0, 1)
    return times, [round(float(x), 3) for x in scale(loud)], [round(float(x), 3) for x in scale(hits)]


def read_image(path: Path) -> np.ndarray:
    # cv2.imread cannot open Windows paths with non-English letters.
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise OSError(f"Could not read {path.name}")
    return img


def extract_audio(path: Path, out: Path) -> np.ndarray:
    ffmpeg.run(["-i", path, "-vn", "-ac", 1, "-ar", RATE, "-af", "aresample=async=1:first_pts=0",
                "-f", "s16le", out])
    return np.fromfile(out, np.int16).astype(np.float32) / 32768


def extract_frames(path: Path, folder: Path, duration: float) -> list[tuple[float, Path]]:
    """Sample at most ~240 small frames, however long the video is."""
    folder.mkdir(exist_ok=True)
    rate = min(2.0, 240 / max(duration, 1))
    ffmpeg.run(["-i", path, "-vf", f"fps={rate:.5f},scale=640:640:force_original_aspect_ratio=decrease",
                "-q:v", 4, folder / "%05d.jpg"])
    return [((i + 0.5) / rate, p) for i, p in enumerate(sorted(folder.glob("*.jpg")))]


def detect_scenes(path: Path) -> list[float]:
    """Times where the picture cuts to a different shot."""
    from scenedetect import ContentDetector, detect
    return [round(s.seconds if hasattr(s, "seconds") else s.get_seconds(), 3)
            for s, _ in detect(str(path), ContentDetector(), show_progress=False)][1:]


def find_cuts(path: Path, threshold: float = 0.2) -> list[float]:
    """Every hard cut, from FFmpeg's picture-change score. It finds cuts between shots of similar colour,
    which colour-based scene detection misses, so it is used for edited reference videos."""
    out = ffmpeg.run(["-i", path, "-map", "0:v:0", "-vf", f"select='gt(scene,{threshold})',metadata=print:file=-",
                      "-f", "null", "-"])
    return [round(float(t), 3) for t in re.findall(r"pts_time:([\d.]+)", out)]


def loudness(audio: np.ndarray) -> np.ndarray:
    n = int(RATE * HOP)
    frames = audio[: len(audio) // n * n].reshape(-1, n)
    return 20 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-6)


def quiet_ranges(db: np.ndarray, min_len: float) -> list[tuple[float, float]]:
    """Quiet stretches, judged against this recording's own background noise."""
    if len(db) < 10:
        return []
    floor, loud = np.percentile(db, 10), np.percentile(db, 95)
    if loud < -55:  # an effectively silent track says nothing about where speech is
        return []
    if loud - floor < 10:  # steady noise or music: loudness cannot separate speech from pauses
        return []
    quiet = db < max(floor + 0.3 * (loud - floor), loud - 45)
    edges = np.flatnonzero(np.diff(np.r_[0, quiet.astype(np.int8), 0]))
    return [(a * HOP, b * HOP) for a, b in zip(edges[::2], edges[1::2]) if (b - a) * HOP >= min_len]


@dataclass
class FrameInfo:
    time: float
    face: tuple[float, float] | None  # centre, as fractions of width and height
    brightness: float
    sharpness: float
    motion: float = 0.0  # how much the picture changed since the last sample, 0 to 255
    saturation: float = 0.0  # mean colour strength, 0 (grey) to 255
    warmth: float = 0.0  # mean red minus blue, -255 (blue) to 255 (orange)
    contrast: float = 0.0  # spread of brightness


def look_at_frames(frames: list[tuple[float, Path]]) -> list[FrameInfo]:
    det = None
    if config.FACE_MODEL.exists():
        det = cv2.FaceDetectorYN.create(str(config.FACE_MODEL), "", (320, 320), 0.7)
    out, before = [], None
    for t, p in frames:
        img = read_image(p)
        h, w = img.shape[:2]
        face = None
        if det is not None:
            det.setInputSize((w, h))
            found = det.detect(img)[1]
            if found is not None:
                x, y, fw, fh = max(found, key=lambda f: f[2] * f[3])[:4]
                face = (float(np.clip((x + fw / 2) / w, 0, 1)), float(np.clip((y + fh / 2) / h, 0, 1)))
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
        motion = float(np.abs(small - before).mean()) if before is not None else 0.0
        before = small
        b, _, r = cv2.split(img.astype(np.float32))
        out.append(FrameInfo(t, face, float(gray.mean()), float(cv2.Laplacian(gray, cv2.CV_64F).var()), motion,
                             float(cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[..., 1].mean()), float((r - b).mean()),
                             float(gray.std())))
    return out
