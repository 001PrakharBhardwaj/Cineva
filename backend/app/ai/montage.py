"""Plans a montage from several videos and photos, cut on the beat of a song when there is one.

Steps: score every sampled frame for picture quality, decide how long each shot lasts (from the
beat, or from the pace), share the shots out between the files in the order the user gave, then
pick the best stretch of each video for its shots. The first shot fades in and the last fades out.
"""
from dataclasses import dataclass, field

import numpy as np

from ..media import FrameInfo
from ..schema import Clip, EditPlan, Lyric, Media, Music, Options, Zoom
from .base import Analysis
from .presets import END_STRONG, PLAIN, Taste, taste as taste_of
from . import cinematic as cine, lyrics as lyr, songpart, speed

SHOT = {"relaxed": 3.2, "normal": 2.2, "fast": 1.3}  # seconds a shot lasts with no music
EDGE = 0.4  # never use the very start or end of a recording: the camera is still being steadied
MIN_SHOT = 0.6
POOR = 0.15  # a file whose better moments score below this is left out when there is other footage
UNDER_MUSIC = 0.25  # level of the clips' own sound under a song
PUSH = 1.08  # slow zoom on video shots
DRIFT = 1.14  # slow zoom on photos


@dataclass
class Song:
    source: str
    media: Media
    beats: list[float]
    lyrics: list[Lyric] = field(default_factory=list)  # found only for a lyric edit
    heard: bool = False  # whether the song was listened to for lyrics (it may have none)
    energy: list[float] = field(default_factory=list)  # per beat: how loud, 0 to 1 (see media.song_beats)
    hits: list[float] = field(default_factory=list)  # per beat: how hard it hits, 0 to 1


def wants_energy(o: Options) -> bool:
    return o.energy_cuts if o.energy_cuts is not None else o.preset == "cinematic"


def wants_lyrics(o: Options) -> bool:
    return o.lyrics if o.lyrics is not None else o.preset == "lyric"


def frame_scores(frames: list[FrameInfo], sharp_range: tuple[float, float], taste: Taste = PLAIN) -> np.ndarray:
    """0 to 1 for each sampled frame. Sharp, well lit, steady pictures score high; faces help.
    A preset's taste changes the weights: faces for a party, movement for highlights."""
    if not frames:
        return np.zeros(0)
    lo, hi = sharp_range
    sharp = np.clip((np.log1p([f.sharpness for f in frames]) - lo) / max(hi - lo, 1e-6), 0, 1)
    b = np.array([f.brightness for f in frames])
    light = np.clip(1 - np.abs(b - 125) / 110, 0, 1)
    # A walking camera changes the picture by about 10 to 20 between samples; a shaking one by far more.
    motion = np.array([f.motion for f in frames])
    shake = np.clip((motion - taste.shake_from) / 25, 0, 1)
    action = np.clip((motion - 4) / max(taste.shake_from - 4, 1), 0, 1) * (1 - shake)
    dark = np.clip((55 - b) / 30, 0, 1)
    face = np.array([taste.face if f.face else 0 for f in frames])
    score = (taste.sharp * sharp + 0.35 * light + face + taste.action * action - taste.shake * shake
             - 0.5 * dark)
    score[(b < 20) | (b > 240)] -= 1  # too dark or blown out to show
    return score


def sharp_range(items: list[Analysis]) -> tuple[float, float]:
    values = np.log1p([f.sharpness for a in items for f in a.frames]) if any(a.frames for a in items) else [0, 1]
    return float(np.percentile(values, 5)), float(np.percentile(values, 95))


def output_size(first: Media, aspect: str) -> tuple[int, int]:
    short = 1080
    ratio = {"9:16": 9 / 16, "16:9": 16 / 9, "1:1": 1.0, "original": first.width / first.height}[aspect]
    w, h = (short, short / ratio) if ratio <= 1 else (short * ratio, short)
    fit = min(1, 3840 / max(w, h))
    return round(w * fit / 2) * 2, round(h * fit / 2) * 2


def usable(a: Analysis) -> float:
    return max(0.0, a.media.duration - 2 * EDGE) if a.media.kind == "video" else 0.0


def shot_lengths(target: float, pace: str, song: Song | None, fps: int,
                 want: float | None = None, begin: float | None = None) -> tuple[list[int], float]:
    """Length of every shot in frames, and where in the song the video starts.

    With a song, every cut lands on a beat: shots last a whole number of beats, and the first
    and last shots last twice as long, to open and close the video calmly.
    """
    want = want or SHOT[pace]
    if song and len(song.beats) >= 8:
        first = int(np.searchsorted(song.beats, (begin or 0.0) - 0.01)) if begin is not None else 0
        first = min(first, len(song.beats) - 8)
        start = song.beats[first]
        grid = [b - start for b in song.beats[first:]]
        target = min(target, song.media.duration - start)
        period = float(np.median(np.diff(grid)))
        per = max(1, round(want / period))
        if per > 2:
            per = 2 * (per // 2)  # an even number of beats, never longer than asked: 3 becomes 2, not 4
        calm = per * period < 2.5  # long shots are calm enough already: no longer opening or ending
        cuts, i = [0.0], 0
        while cuts[-1] < target - 0.01:
            step = 2 * per if len(cuts) == 1 and calm else per
            if i + step >= len(grid):
                break
            i += step
            cuts.append(grid[i])
        if calm and len(cuts) > 3 and target - cuts[-1] < 0.01:  # let the closing shot last longer too
            cuts.pop(-2)
        frames = np.round(np.array(cuts) * fps).astype(int)
        return [int(n) for n in np.diff(frames) if n > 0], start
    calm = want < 2.5  # quick shots get a longer opening and ending, half a shot each
    count = max(1, round((target - want) / want if calm else target / want))
    lengths = [want] * count
    if calm:
        lengths[0] = lengths[-1] = want * 1.5
    frames = np.round(np.cumsum([0, *lengths]) * fps).astype(int)
    return [int(n) for n in np.diff(frames)], 0.0


def share(items: list[Analysis], slots: int) -> list[int]:
    """How many shots each file gets: one per photo, the rest by how much usable video each has."""
    photos = [i for i, a in enumerate(items) if a.media.kind == "photo"]
    videos = [i for i, a in enumerate(items) if a.media.kind == "video" and usable(a) >= MIN_SHOT]
    counts = [0] * len(items)
    if videos and len(photos) >= slots:  # too many photos: leave room for the videos
        keep = max(0, slots - len(videos))
        photos = [photos[round(j * len(photos) / keep)] for j in range(keep)] if keep else []
    elif len(photos) > slots:
        photos = [photos[round(j * len(photos) / slots)] for j in range(slots)]
    for i in photos:
        counts[i] = 1
    left = slots - len(photos)
    if videos and left > 0:
        size = np.array([usable(items[i]) for i in videos])
        exact = left * size / size.sum()
        n = np.maximum(1, np.floor(exact)).astype(int) if left >= len(videos) else np.zeros(len(videos), int)
        while n.sum() > left:
            n[np.argmax(n)] -= 1
        for j in np.argsort(-(exact - n)):
            if n.sum() >= left:
                break
            n[j] += 1
        for i, k in zip(videos, n):
            counts[i] = int(k)
    return counts


def window_value(times: np.ndarray, scores: np.ndarray, cuts: np.ndarray, s: float, e: float) -> float:
    """How good the stretch s to e of a video is: its frames' scores, less a penalty for crossing a scene cut."""
    inside = scores[(times >= s) & (times <= e)] if len(times) else np.zeros(0)
    if not len(inside) and len(times):
        inside = scores[[np.argmin(np.abs(times - (s + e) / 2))]]
    quality = float(inside.mean() if len(inside) else 0) + 0.3 * float(inside.min() if len(inside) else 0)
    crosses = bool(len(cuts) and ((cuts > s + 0.1) & (cuts < e - 0.1)).any())
    return quality - 0.35 * crosses


def usable_range(a: Analysis) -> tuple[float, float]:
    lo, hi = EDGE, a.media.duration - EDGE
    return (lo, hi) if hi - lo >= MIN_SHOT else (0.0, a.media.duration)


def best_window(a: Analysis, length: float, taken: list[tuple[float, float]], score_range, taste: Taste = PLAIN):
    """The best stretch of one video of this length that overlaps none of the taken ones, or None."""
    times, scores, cuts = (np.array([f.time for f in a.frames]), frame_scores(a.frames, score_range, taste),
                           np.array(a.scenes))
    lo, hi = usable_range(a)
    if hi - lo < length - 1e-6:
        lo, hi = 0.0, a.media.duration
    best = None
    for s in np.arange(lo, hi - length + 1e-6, 0.2):
        e = s + length
        if any(s < te + 0.15 and ts - 0.15 < e for ts, te in taken):
            continue
        v = window_value(times, scores, cuts, s, e)
        if best is None or v > best[2]:
            best = (float(s), float(e), v)
    return best


def pick_windows(a: Analysis, lengths: list[float], score_range, taste: Taste = PLAIN) -> list[tuple[float, float, float]]:
    """The best stretch of the video for each shot, in the video's own order, never overlapping."""
    times = np.array([f.time for f in a.frames])
    scores = frame_scores(a.frames, score_range, taste)
    lo, hi = usable_range(a)
    cuts = np.array(a.scenes)
    k, out, taken = len(lengths), [], []
    for j, length in enumerate(lengths):
        length = min(length, hi - lo)
        region = (lo + (hi - lo) * j / k, lo + (hi - lo) * (j + 1) / k)
        best = None
        for s in np.arange(lo, hi - length + 1e-6, 0.2):
            e = s + length
            if any(s < te + 0.15 and ts - 0.15 < e for ts, te in taken):
                continue
            centre = (s + e) / 2
            near = 0.25 if region[0] <= centre <= region[1] else -0.1 * abs(centre - sum(region) / 2) / (hi - lo)
            value = window_value(times, scores, cuts, s, e) + near
            if best is None or value > best[2]:
                best = (float(s), float(e), value)
        if best is None:
            break
        taken.append(best[:2])
        out.append(best)
    return sorted(out)


def focus_in(frames: list[FrameInfo], s: float, e: float) -> tuple[float, float]:
    faces = [f.face for f in frames if f.face and s - 0.3 <= f.time <= e + 0.3]
    if not faces:
        return 0.5, 0.5
    x, y = np.median(np.array(faces), axis=0)
    return round(float(x), 3), round(float(y), 3)


def plan_montage(items: list[Analysis], song: Song | None, o: Options) -> EditPlan:
    if not items:
        raise ValueError("Add at least one video or photo")
    score_range, taste = sharp_range(items), taste_of(o.preset)
    quality = {a.source: float(np.percentile(frame_scores(a.frames, score_range, taste), 75)) if a.frames else 0.0
               for a in items}
    # Photos are chosen on purpose, and a clear sky has no fine detail, so only an unusable photo is left out.
    unusable = lambda a: (a.media.kind == "photo" and bool(a.frames) and not 20 <= a.frames[0].brightness <= 240)
    poor = [a for a in items if unusable(a) or (a.media.kind == "video" and quality[a.source] < POOR)]
    if len(poor) < len(items):
        items = [a for a in items if a not in poor]
    else:
        poor = []
    fps = 30
    w, h = output_size(items[0].media, o.aspect)
    shot = o.shot_seconds or SHOT[o.pace]
    footage = sum(usable(a) for a in items) + shot * 1.2 * sum(a.media.kind == "photo" for a in items)
    target = max(3.0, min(float(o.length), footage))
    sung = song.lyrics if song and wants_lyrics(o) else []
    bursts, black = [], None
    energetic = bool(song and wants_energy(o) and len(song.beats) >= 16 and len(song.energy) == len(song.beats))
    begin = None
    if song:  # the part of the song: chosen, its beginning, its best part, or what suits the kind of edit
        default = "best" if not (sung or energetic) else "auto"
        begin = songpart.chosen_start(song.beats, song.energy, o, target, song.media.duration, default)
    if sung:  # a lyric edit: a new shot with every new line
        later = [l for l in sung if begin is None or l.words[0].start >= begin - 0.3]
        frames, song_start = lyr.cuts(later or sung, song.beats, target, song.media.duration, fps, shot)
    elif energetic:  # a cinematic edit: long shots where the song is calm, bursts where it hits hardest
        frames, song_start, bursts, black = cine.plan_cuts(song.beats, song.energy, song.hits, target,
                                                           song.media.duration, fps, begin)
    else:
        frames, song_start = shot_lengths(target, o.pace, song, fps, o.shot_seconds, begin)
    counts = share(items, len(frames))

    clips, at, notes, value = [], 0, [], []
    for a, n in zip(items, counts):
        if n == 0:
            continue
        mine = frames[at:at + n]
        at += n
        if a.media.kind == "photo":
            s, e = 0.0, mine[0] / fps
            x, y = focus_in(a.frames, -1, 1)
            zoom = (Zoom(start=1.0, end=DRIFT) if len(clips) % 2 == 0 else Zoom(start=DRIFT, end=1.0)) if o.zooms else Zoom()
            clips.append(Clip(id=f"c{len(clips) + 1}", source=a.source, start=0, end=round(e, 4), zoom=zoom,
                              focus_x=x, focus_y=y, volume=0))
            value.append(quality[a.source])
            continue
        for s, e, v in pick_windows(a, [m / fps for m in mine], score_range, taste):
            value.append(v)
            x, y = focus_in(a.frames, s, e)
            zoom = Zoom(start=1.0, end=PUSH) if o.zooms and len(clips) % 2 == 0 else Zoom()
            clips.append(Clip(id=f"c{len(clips) + 1}", source=a.source, start=round(s, 4), end=round(e, 4),
                              zoom=zoom, focus_x=x, focus_y=y, volume=1.0, path=speed.track(a.frames, s, e)))
    if not clips:
        raise ValueError("None of these files had anything usable in them")
    by_source = {a.source: a for a in items}
    if bursts and len(clips) == len(frames):
        made = cine.add_bursts(clips, bursts, by_source, fps, score_range, best_window)
        old = iter(value)  # burst shots are never the "best shot": they are too short to be
        value = [0.0 if c.id == "b" else next(old) for c in clips]
        for i, c in enumerate(clips):
            c.id = f"c{i + 1}"
        if made:
            notes.append(f"{made} hard hit{'s' if made > 1 else ''} of the song break{'' if made > 1 else 's'} into a "
                         "burst of very quick shots.")
    if energetic:
        notes.append("The cuts follow the song's energy: long shots where it is calm, quicker as it builds.")
        if black:
            notes.append("The picture goes black for a moment just before the drop.")
    elif o.energy_cuts and song:
        notes.append("The song is too short or has no clear beat, so the cuts follow its beat evenly instead.")
    if o.open_with_best and len(clips) > 1 and not sung:  # in a lyric edit the shots follow the song's lines
        # Every shot lasts whole beats, so moving one keeps the cuts on the beat.
        best = int(np.argmax(value))
        clips.insert(0, clips.pop(best))
        value.insert(0, value.pop(best))
        notes.append("The strongest shot was moved to the start.")
        if o.preset in END_STRONG and len(clips) > 2:
            # Promos and highlights close on a high point too: the next strongest shot goes last.
            second = 1 + int(np.argmax(value[1:-1])) if len(clips) > 3 else None
            if second is not None and value[second] > value[-1]:
                clips.append(clips.pop(second))
                value.append(value.pop(second))
                notes.append("The next strongest shot was moved to the end.")
    notes += speed.plan(clips, by_source, value, o, lambda a: frame_scores(a.frames, score_range, taste))
    clips[0].fade_in = clips[-1].fade_out = True

    music = None
    if song:
        music = Music(source=song.source, start=round(song_start, 3), beats=song.beats[:20000],
                      energy=song.energy[:20000] if len(song.energy) == len(song.beats) else [],
                      hits=song.hits[:20000] if len(song.hits) == len(song.beats) else [])
        for c in clips:
            c.volume = UNDER_MUSIC if o.keep_sound else 0.0
        if len(song.beats) < 8:
            notes.append("No clear beat was found in the song, so the cuts follow the pace you chose instead.")
    else:
        notes.append("No music was added. Add a song to have the cuts land on its beat.")
    if wants_lyrics(o):
        if not song:
            notes.append("Add a song to show its lyrics.")
        elif sung:
            notes.append("The song's lyrics appear as they are sung, and the shots change with its lines.")
        elif song.heard:
            notes.append("No singing could be heard in the song, so there are no lyrics. Paste the lyrics "
                         "to have them shown.")
    if poor:
        notes.append(f"{len(poor)} file(s) were left out because they are too dark, blurry or shaky.")
    used = {c.source for c in clips}
    skipped = [a.source for a in items if a.source not in used]
    if skipped:
        notes.append(f"{len(skipped)} of your files did not fit in a {o.length}-second video and were left out.")
    total = sum(c.seconds() for c in clips)
    if total < o.length - 1:
        notes.append(f"The video is {total:.0f} seconds long: that is all the good footage there was"
                     + (" or all of the song." if song else "."))
    dark = [a for a in items if a.frames and np.median([f.brightness for f in a.frames]) < 45]
    if dark:
        notes.append(f"{len(dark)} file(s) are dark. The brightest parts of them were used.")
    return EditPlan(width=w, height=h, fps=fps, show_captions=False, clips=clips, music=music,
                    planned_by="rules", notes=notes, lyrics=song.lyrics if song else [], show_lyrics=bool(sung),
                    blackouts=[black] if black else [])
