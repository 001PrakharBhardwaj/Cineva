"""Lyric edits: the song's words on the picture as they are sung, and shots that change with its lines.

The lyrics are heard in the song by the same speech model that writes captions. Singing over music is harder
to hear than speech, so the user may also paste the lyrics: they are then shown exactly as written (in their own
spelling, such as Hinglish), and the model's hearing is only used to time them.
"""
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from ..schema import Lyric, Word

LINE_WORDS, LINE_LETTERS = 4, 26  # a line is broken after this many words or letters: lyric edits show a few at a time
PAUSE = 0.55  # a gap this long in the singing starts a new line
PER_WORD = 0.38  # seconds a word lasts, where nothing else tells
LISTEN_FOR = 75  # seconds of song heard after the video's length, when the lyrics were not pasted
WHOLE_SONG = 300  # pasted lyrics are timed against at most this much of the song
HEADER = re.compile(r"^\s*[\[(].*[\])]\s*$")  # [Chorus], (Verse 2)


def heard_lines(phrases: list[list[Word]]) -> list[list[Word]]:
    """The model's phrases as lines short enough to read in one look."""
    out = []
    for phrase in phrases:
        line = []
        for w in phrase:
            letters = sum(len(x.text) + 1 for x in line) + len(w.text)
            if line and (len(line) >= LINE_WORDS or letters > LINE_LETTERS or w.start - line[-1].end > PAUSE):
                out.append(line)
                line = []
            line.append(w)
        if line:
            out.append(line)
    return out


def written_lines(text: str) -> list[list[str]]:
    """Pasted lyrics as lines of words: section names and empty lines left out, long lines halved."""
    out = []
    for raw in text.replace("\r", "").split("\n"):
        if not raw.strip() or HEADER.match(raw):
            continue
        words = raw.split()[:40]
        out += halves(words)
    return out[:600]


def halves(words: list[str]) -> list[list[str]]:
    """A long line split into balanced parts of at most LINE_WORDS words: "Chand dekhe / kayi armaan leke"."""
    if len(words) <= LINE_WORDS and sum(len(w) + 1 for w in words) <= LINE_LETTERS + 4:
        return [words]
    cut = (len(words) + 1) // 2 if len(words) > 1 else 1
    if len(words) > 1:
        cut = min(range(1, len(words)), key=lambda j: abs(sum(len(w) for w in words[:j]) - sum(len(w) for w in words[j:])))
        cut = max(cut, len(words) - LINE_WORDS)
    return halves(words[:cut]) + halves(words[cut:]) if len(words) > 1 else [words]


def token(word: str) -> str:
    """A word as compared: no accents, capitals or punctuation."""
    plain = unicodedata.normalize("NFKD", word.lower())
    return "".join(ch for ch in plain if ch.isalnum())


def timed(written: list[list[str]], heard: list[Word]) -> list[float]:
    """When each written word is sung. Words the model heard the same are anchors; the rest are spread between
    them by their length. With no anchors at all (lyrics in another script than the model wrote), the written
    words are spread over the heard singing by their share of the letters."""
    flat = [w for line in written for w in line]
    if not flat or not heard:
        return []
    a, b = [token(w) for w in flat], [token(w.text) for w in heard]
    anchors = {}
    for block in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(block.size):
            if a[block.a + k]:
                anchors[block.a + k] = heard[block.b + k].start
    weight = np.array([max(1, len(t)) for t in a], float)
    at = np.concatenate([[0.0], np.cumsum(weight)])[:-1]  # letters sung before each written word
    if len(anchors) >= max(2, 0.25 * len(flat)):
        keys = sorted(anchors)
        times = [anchors[k] for k in keys]
        for i in range(1, len(times)):  # a stray match out of order would make time run backwards
            times[i] = max(times[i], times[i - 1])
        x = np.array([at[k] for k in keys])
        rate = PER_WORD / max(1.0, float(np.mean(weight)))  # seconds per letter outside the anchors
        out = np.interp(at, x, times)
        out = np.where(at < x[0], times[0] - (x[0] - at) * rate, out)
        out = np.where(at > x[-1], times[-1] + (at - x[-1]) * rate, out)
    else:
        hw = np.array([max(1, len(t)) for t in b], float)
        hat = np.concatenate([[0.0], np.cumsum(hw)])
        starts = np.array([w.start for w in heard] + [heard[-1].end])
        out = np.interp(at / weight.sum() * hw.sum(), hat, starts)
    return [round(max(0.0, float(t)), 3) for t in out]


def from_written(written: list[list[str]], starts: list[float], heard: list[Word]) -> list[Lyric]:
    ends_heard = {w.start: w.end for w in heard}
    out, i = [], 0
    for line in written:
        words = []
        for j, text in enumerate(line):
            s = starts[i + j]
            nxt = starts[i + j + 1] if i + j + 1 < len(starts) else s + PER_WORD
            e = ends_heard.get(s, min(nxt, s + 0.9)) if j + 1 == len(line) else max(s + 0.05, min(nxt, s + 0.9))
            words.append(Word(text=text[:80], start=s, end=round(max(e, s + 0.05), 3)))
        i += len(line)
        out.append(Lyric(id=f"l{len(out) + 1}", words=words))
    return out


def lyrics_from(phrases: list[list[Word]], pasted: str | None) -> list[Lyric]:
    """The lines to show: as pasted and timed by what was heard, or as heard."""
    heard = [w for p in phrases for w in p]
    written = written_lines(pasted) if pasted and pasted.strip() else []
    if written and heard:
        return from_written(written, timed(written, heard), heard)
    return [Lyric(id=f"l{i + 1}", words=line) for i, line in enumerate(heard_lines(phrases))][:600]


def song_audio(path: Path, out: Path, seconds: float) -> np.ndarray:
    """The song at the speech model's rate, with the bass and the cymbals turned down: the voice stands out."""
    from .. import ffmpeg
    ffmpeg.run(["-i", path, "-vn", "-t", f"{seconds:.1f}", "-ac", 1, "-ar", 16000,
                "-af", "highpass=f=140,lowpass=f=6000,dynaudnorm=f=150", "-f", "s16le", out])
    return np.fromfile(out, np.int16).astype(np.float32) / 32768


def find(path: Path, work: Path, language: str | None, pasted: str | None, length: float, duration: float,
         progress=lambda f: None) -> tuple[list[Lyric], str | None]:
    """The song's lyrics, timed. Only the part of the song a video of this length can use is heard, unless
    lyrics were pasted: they may start anywhere, so the whole song is heard to time them."""
    from .. import speech
    seconds = min(duration, WHOLE_SONG if pasted and pasted.strip() else length + LISTEN_FOR)
    work.mkdir(parents=True, exist_ok=True)
    raw = work / "song16k.pcm"
    try:
        audio = song_audio(path, raw, seconds)
    finally:
        raw.unlink(missing_ok=True)
    if len(audio) < 16000:
        return [], language
    lang = language or speech.language_of(audio)
    prompt = " ".join(pasted.split()[:60]) if pasted and pasted.strip() else None
    phrases = speech.transcribe_song(audio, lang, prompt, progress)
    return lyrics_from(phrases, pasted), lang


def cuts(lines: list[Lyric], beats: list[float], target: float, duration: float, fps: int,
         want: float) -> tuple[list[int], float]:
    """Shot lengths in frames, and where in the song the video starts: it opens just before the singing, every
    new line brings a new shot (on the nearest beat when one is close), long gaps are cut on the beat, and the
    video ends after the line it reaches, never in the middle of one."""
    first = lines[0].words[0].start
    beat = np.array(beats) if beats else np.array([])
    lead = 0.3
    start = max(0.0, first - lead)
    if len(beat):
        before = beat[(beat <= start) & (beat >= start - 1.2)]
        if len(before):
            start = float(before[-1])
    end = start + target
    for line in lines:  # the line that is being sung at the end is sung to its last word
        s, e = line.words[0].start, line.words[-1].end
        if s < end < e + 0.6 and e + 0.6 - end < 6:
            end = e + 0.6
    end = min(end, duration)
    rel = beat - start if len(beat) else np.array([])

    def snap(t: float) -> float:
        if len(rel):
            near = rel[np.argmin(np.abs(rel - t))]
            if abs(near - t) <= 0.18:
                return float(near)
        return t

    total = end - start
    marks = sorted({round(snap(line.words[0].start - start - 0.05), 3) for line in lines
                    if 0.8 < line.words[0].start - start < total - 0.8})
    points = [0.0]
    for m in marks:
        if m - points[-1] >= 1.0:
            points.append(m)
    points.append(total)
    longest = max(3.5, 2 * want)
    out = [points[0]]
    for a, b in zip(points, points[1:]):  # an instrumental stretch gets shots of about the usual length
        if b - a > longest:
            n = int(round((b - a) / want))
            for k in range(1, n):
                t = snap(a + k * (b - a) / n)
                if t - out[-1] >= 1.0 and b - t >= 1.0:
                    out.append(t)
        out.append(b)
    frames = np.round(np.array(out) * fps).astype(int)
    return [int(n) for n in np.diff(frames) if n > 0], round(start, 3)


def shown(lines: list[Lyric], start: float, total: float) -> list[tuple[float, float, list[tuple[float, str]]]]:
    """The lines inside the video, in seconds of the video: (appears, goes, [(word appears, word)])."""
    inside = [l for l in lines if l.words[-1].end > start and l.words[0].start < start + total]
    out = []
    for i, line in enumerate(inside):
        s = max(0.0, line.words[0].start - start - 0.12)
        nxt = inside[i + 1].words[0].start - start - 0.15 if i + 1 < len(inside) else total
        e = min(total, max(line.words[-1].end - start + 0.9, s + 1.2), max(nxt, s + 0.4))
        if e - s >= 0.3:
            out.append((s, e, [(max(s, w.start - start), w.text) for w in line.words]))
    return out
