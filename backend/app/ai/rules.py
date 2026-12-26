"""Plans an edit with fixed rules. Always available, and the base the local model improves on."""
import re

import numpy as np

from ..schema import Caption, Clip, EditPlan, Options, Word, Zoom
from ..validate import MIN_CLIP
from .base import Analysis
from .speed import track

PACE = {  # shortest pause to cut, and breathing room left on each side of speech
    "relaxed": (0.9, 0.25),
    "normal": (0.55, 0.14),
    "fast": (0.35, 0.08),
}
FILLERS = {"um", "umm", "uh", "uhh", "uhm", "erm", "er", "hmm", "mhm"}
PUNCH = 1.14
MAX_SHOT = 7.0  # change the framing at least this often


def clean(word: str) -> str:
    return re.sub(r"[^\w']", "", word).lower()


def output_size(a: Analysis, aspect: str) -> tuple[int, int]:
    m = a.media
    short = min(1080, max(720, min(m.width, m.height)))
    ratio = {"9:16": 9 / 16, "16:9": 16 / 9, "1:1": 1.0, "original": m.width / m.height}[aspect]
    w, h = (short, short / ratio) if ratio <= 1 else (short * ratio, short)
    fit = min(1, 3840 / max(w, h))
    return round(w * fit / 2) * 2, round(h * fit / 2) * 2


def removals(a: Analysis, o: Options) -> list[tuple[float, float, str]]:
    min_pause, pad = PACE[o.pace]
    end = a.media.duration
    quiet = a.quiet
    if not quiet and a.words:  # noisy recording: fall back to gaps between words
        stops = [0.0] + [w.end for w in a.words]
        starts = [w.start for w in a.words] + [end]
        quiet = list(zip(stops, starts))
    cuts = []
    for s, e in quiet:
        if e - s < min_pause:
            continue
        s = 0.0 if s < 0.05 else s + pad
        e = end if e > end - 0.05 else e - pad
        cuts.append((s, e, "silence"))
    if o.remove_fillers:
        cuts += [(w.start, w.end, "filler") for w in a.words if clean(w.text) in FILLERS]
    merged: list[tuple[float, float, str]] = []
    for s, e, k in sorted(cuts):
        if merged and s <= merged[-1][1] + 0.1:
            ps, pe, pk = merged[-1]
            merged[-1] = (ps, max(pe, e), "silence" if "silence" in (pk, k) else k)
        elif e - s >= MIN_CLIP:
            merged.append((s, e, k))
    return merged


def segments(a: Analysis, o: Options) -> list[tuple[float, float, str]]:
    """Cover the whole video with kept and removed parts, in order."""
    end, at, out = a.media.duration, 0.0, []
    for s, e, k in removals(a, o):
        s, e = max(s, at), min(e, end)
        if s - at < MIN_CLIP:  # no sliver of video between two cuts
            s = at
        if end - e < MIN_CLIP:
            e = end
        if e - s < MIN_CLIP:
            continue
        if s > at:
            out.append((at, s, "keep"))
        out.append((s, e, k))
        at = e
    if end - at >= MIN_CLIP:
        out.append((at, end, "keep"))
    out = drop_scraps(out, a.words)
    return out if any(k == "keep" for *_, k in out) else [(0.0, end, "keep")]


def drop_scraps(parts, words: list[Word]):
    """Remove short leftovers between cuts that hold no real word, such as a breath beside an "um"."""
    mids = [(w.start + w.end) / 2 for w in words if clean(w.text) not in FILLERS]
    if not mids:
        return parts
    out = []
    for s, e, k in parts:
        if k == "keep" and e - s < 0.7 and len(parts) > 1 and not any(s <= m <= e for m in mids):
            k = "silence"
        if out and k != "keep" and out[-1][2] != "keep":
            out[-1] = (out[-1][0], e, "silence")
        else:
            out.append((s, e, k))
    return out


def split_long(parts, words: list[Word], longest: float = MAX_SHOT):
    """Split long kept parts where a sentence or phrase ends, so the framing can change there."""
    out = []
    shortest = min(2.0, longest / 2)
    for s, e, k in parts:
        while k == "keep" and e - s > longest:
            ends = [w for w in words if s + shortest < w.end < min(s + longest, e - shortest * 0.75)]
            stops = [w for w in ends if w.text[-1] in ".?!,;:।"] or ends
            if not stops:
                break
            out.append((s, stops[-1].end, k))
            s = stops[-1].end
        out.append((s, e, k))
    return out


def snap_words(words: list[Word], parts, fillers: bool) -> list[Word]:
    """Whisper can stretch a word over a pause. Move such words onto the speech next to it."""
    keeps = [(s, e) for s, e, k in parts if k == "keep"]
    out = []
    for w in words:
        if fillers and clean(w.text) in FILLERS:
            continue
        mid = (w.start + w.end) / 2
        if not any(s <= mid < e for s, e in keeps):
            s, e = min(keeps, key=lambda r: max(r[0] - mid, mid - r[1]))
            length = min(0.25, e - s)
            w = Word(text=w.text, start=s, end=s + length) if mid < s else Word(text=w.text, start=e - length, end=e)
        out.append(w)
    return out


def group_captions(words: list[Word], source: str, wide: bool) -> list[Caption]:
    max_words, max_chars = (7, 38) if wide else (4, 20)
    groups: list[list[Word]] = []
    for w in words:
        g = groups[-1] if groups else None
        if (g is None or len(g) >= max_words or len(" ".join(x.text for x in g)) + len(w.text) >= max_chars
                or w.start - g[-1].end > 0.6 or g[-1].text[-1] in ".?!।"):
            groups.append([w])
        else:
            g.append(w)
    return [Caption(id=f"t{i + 1}", source=source, words=g) for i, g in enumerate(groups)]



def focus(a: Analysis, s: float, e: float) -> tuple[float, float]:
    every = [f.face for f in a.frames if f.face]
    near = [f.face for f in a.frames if f.face and s - 0.5 <= f.time <= e + 0.5] or every
    if not near:
        return 0.5, 0.5
    x, y = np.median(np.array(near), axis=0)
    return round(float(x), 3), round(float(y), 3)


def notes(a: Analysis) -> list[str]:
    out = []
    if not a.media.has_audio:
        out.append("This video has no sound, so no captions or pause cuts were made.")
    elif not a.words:
        out.append("No speech was found, so there are no captions.")
    elif not a.quiet:
        out.append("The background is noisy or constant, so pauses were found from the words instead.")
    if a.frames:
        if np.median([f.brightness for f in a.frames]) < 50:
            out.append("The footage is dark. More light would improve the result.")
        if np.median([f.sharpness for f in a.frames]) < 15:
            out.append("The footage looks soft or out of focus.")
        if not any(f.face for f in a.frames):
            out.append("No face was found, so the crop stays in the centre.")
    return out


LEEWAY = 0.5  # seconds over the asked length that are not worth cutting a sentence for
SMALL_TALK = re.compile(r"\b(hi|hello|hey|welcome|subscribe|like and|follow (me|us)|comment below|thanks for watching|"
                        r"thank you for watching|see you|bye|my name is|in this video)\b", re.I)


def importance_by_rules(sentence_text: str) -> int:
    """Without a local model only greetings and sign-offs can be judged as less important."""
    return 1 if SMALL_TALK.search(sentence_text) else 3


def shorten(plan: EditPlan, scored: list[tuple[str, float, float, int]], target: float, can_judge: bool) -> None:
    """Cut the least important spoken parts until the video fits in target seconds.

    scored holds (source, start, end, importance) for every sentence, in source seconds.
    """
    on = lambda: [c for c in plan.clips if c.enabled]
    kept = sum(c.end - c.start for c in on())
    if kept <= target + LEEWAY:
        return

    def value(c: Clip) -> int:
        inside = [v for src, s, e, v in scored if src == c.source and c.start <= (s + e) / 2 < c.end]
        return max(inside) if inside else 3

    dropped = 0
    while kept > target + LEEWAY and len(on()) > 1:
        least = min(value(c) for c in on())
        if not can_judge and least >= 3:  # without a model, only greetings and sign-offs are known to matter less
            break
        same = [c for c in on() if value(c) == least]
        # Among equally important parts, cut the shortest one that is enough, so no more is lost than needed.
        enough = [c for c in same if kept - (c.end - c.start) <= target + LEEWAY]
        c = min(enough, key=lambda c: c.end - c.start) if enough else max(same, key=lambda c: c.end - c.start)
        c.enabled = False
        kept -= c.end - c.start
        dropped += 1
    if dropped:
        plan.notes.append(f"To fit {target:.0f} seconds, {dropped} less important part(s) were cut. "
                          "Tick them again in the list to bring them back.")
    if kept > target + LEEWAY:
        plan.notes.append(f"The video is {kept:.0f} seconds, longer than the {target:.0f} you asked for. "
                          + ("" if can_judge else "With the local AI model running, the editor can judge which sentences "
                             "matter least and cut more."))


def spans(captions: list[Caption]) -> list[tuple[str, float, float, list[Caption]]]:
    """Every sentence: (source, start, end, its captions)."""
    from .ollama import sentences
    return [(s[0].source, s[0].words[0].start, s[-1].words[-1].end, s) for s in sentences(captions)]


def join(plans: list[EditPlan], names: list[str] | None = None) -> EditPlan:
    """Several talking videos, one after another, as one plan. The first file sets the size."""
    if len(plans) == 1:
        return plans[0]
    first = plans[0]
    clips = [c for p in plans for c in p.clips]
    captions = [cap for p in plans for cap in p.captions]
    for i, c in enumerate(clips):
        c.id = f"c{i + 1}"
    for i, cap in enumerate(captions):
        cap.id = f"t{i + 1}"
    notes = []
    for n, p in enumerate(plans):
        for note in p.notes:
            # Say which file a remark is about, unless it is true of every file.
            if all(note in q.notes for q in plans):
                if note not in notes:
                    notes.append(note)
            else:
                notes.append(f"{names[n] if names else f'File {n + 1}'}: {note}")
    return EditPlan(width=first.width, height=first.height, fps=max(p.fps for p in plans),
                    show_captions=first.show_captions, clips=clips, captions=captions, notes=notes)


class RulesProvider:
    name = "rules"

    def create_edit_plan(self, a: Analysis, o: Options) -> EditPlan:
        return self.create_talks_plan([a], o)

    def create_talks_plan(self, items: list[Analysis], o: Options, names: list[str] | None = None) -> EditPlan:
        """One or more talking videos, each cut for pauses and joined in order, then judged as one video."""
        plan = join([self.cut_talk(a, o) for a in items], names)
        return self.judge(plan, o)

    def judge(self, plan: EditPlan, o: Options) -> EditPlan:
        """Shorten to the asked length. Without a local model only greetings and sign-offs can be judged."""
        if o.trim_to:
            from .ollama import say
            shorten(plan, [(src, s, e, importance_by_rules(say(caps))) for src, s, e, caps in spans(plan.captions)],
                    o.trim_to, can_judge=False)
        return plan

    def cut_talk(self, a: Analysis, o: Options) -> EditPlan:
        w, h = output_size(a, o.aspect)
        # A reference that cuts often makes the framing change often too.
        longest = float(np.clip(o.shot_seconds * 1.5, 2.5, MAX_SHOT)) if o.shot_seconds else MAX_SHOT
        parts = split_long(segments(a, o), a.words, longest)
        clips, close = [], False
        for i, (s, e, k) in enumerate(parts):
            x, y = focus(a, s, e)
            level = PUNCH if o.zooms and close and k == "keep" else 1.0
            if k == "keep" and e - s >= 1.2:  # alternate, but never flicker on very short parts
                close = not close
            clips.append(Clip(id=f"c{i + 1}", source=a.source, start=round(s, 3), end=round(e, 3), kind=k,
                              enabled=k == "keep", zoom=Zoom(start=level, end=level), focus_x=x, focus_y=y,
                              path=track(a.frames, s, e) if e - s >= 2.5 else []))
        return EditPlan(width=w, height=h, fps=max(24, min(30, round(a.media.fps))), show_captions=o.captions,
                        clips=clips, captions=group_captions(snap_words(a.words, parts, o.remove_fillers),
                                                             a.source, w > h), notes=notes(a))

    def create_montage_plan(self, items: list[Analysis], song, o: Options) -> EditPlan:
        from .montage import plan_montage
        return plan_montage(items, song, o)

    def read_request(self, prompt: str):
        from .request import rules_request
        return rules_request(prompt)

    def analyse_frames(self, frames):
        raise NotImplementedError("Describing frames needs a local vision model, which is not installed")

    def read_change(self, text: str, names: dict[str, str]):
        from .revise import read_change
        return read_change(text, names)
