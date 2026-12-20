import json

import httpx
import numpy as np
import pytest
from pydantic import ValidationError

from app.ai.base import Analysis
from app.ai.ollama import OllamaProvider
from app.ai.rules import RulesProvider
from app.media import HOP, FrameInfo, loudness, quiet_ranges
from app.render import caption_lines, escape, frames_of
from app.schema import EditPlan, Media, Options, Word
from app.validate import PlanError, validate_plan

MEDIA = Media(duration=12, width=1920, height=1080, fps=30, has_audio=True)


def word(t, s, e):
    return Word(text=t, start=s, end=e)


def analysis(**kw):
    base = dict(source="a.mp4", media=MEDIA, quiet=[(0, 1), (3, 5), (10.5, 12)], words=[
        word("Hello", 1, 1.5), word("there.", 1.6, 2.9), word("Um,", 5.1, 5.4), word("this", 5.6, 6),
        word("matters", 6.1, 7), word("most.", 7.1, 10.4)], frames=[FrameInfo(2, (0.8, 0.3), 120, 90)])
    return Analysis(**{**base, **kw})


def plan(a=None, **o):
    a = a or analysis()
    p = RulesProvider().create_edit_plan(a, Options(**o))
    validate_plan(p, {a.source: a.media})
    return p


def test_parts_cover_the_video_without_gaps_or_overlaps():
    for pace in ("relaxed", "normal", "fast"):
        c = plan(pace=pace).clips
        assert c[0].start == 0 and c[-1].end == 12
        assert all(x.end == y.start for x, y in zip(c, c[1:]))


def test_pauses_and_fillers_are_cut_but_speech_is_kept():
    p = plan()
    kept = [c for c in p.clips if c.enabled]
    for w in analysis().words:
        inside = any(c.start <= w.start and w.end <= c.end + 0.001 for c in kept)
        assert inside == (w.text != "Um,") or w.text == "most."
    assert "Um," not in [w.text for c in p.captions for w in c.words]
    assert "Um," in [w.text for c in plan(remove_fillers=False).captions for w in c.words]


def test_scraps_around_a_filler_are_removed():
    a = analysis(quiet=[(0, 1), (3, 5), (5.5, 6.2), (10.5, 12)], words=[
        word("Hello", 1, 2.9), word("um", 5.15, 5.3), word("bye", 6.3, 10.4)])
    assert all(c.end - c.start > 0.7 for c in plan(a).clips if c.enabled)


def test_faster_pace_gives_a_shorter_video():
    def length(pace):
        return sum(c.end - c.start for c in plan(pace=pace).clips if c.enabled)
    assert length("fast") < length("normal") < length("relaxed")


def test_every_caption_word_lands_inside_a_kept_part():
    a = analysis(words=[word("Hi", 1, 2), word("stretched", 2.9, 4.8), word("end", 6, 7)])
    p = plan(a)
    kept = [c for c in p.clips if c.enabled]
    for w in (w for c in p.captions for w in c.words):
        assert any(c.start <= (w.start + w.end) / 2 <= c.end for c in kept)


def test_noisy_recording_falls_back_to_word_gaps():
    p = plan(analysis(quiet=[]))
    assert any(not c.enabled for c in p.clips) and any("noisy" in n for n in p.notes)


def test_no_sound_keeps_everything():
    a = analysis(media=MEDIA.model_copy(update={"has_audio": False}), quiet=[], words=[])
    p = plan(a)
    assert sum(c.end - c.start for c in p.clips if c.enabled) == 12 and not p.captions


@pytest.mark.parametrize("aspect,size", [("9:16", (1080, 1920)), ("16:9", (1920, 1080)), ("1:1", (1080, 1080)),
                                         ("original", (1920, 1080))])
def test_output_shapes(aspect, size):
    p = plan(aspect=aspect)
    assert (p.width, p.height) == size


def test_crop_follows_the_face():
    assert all(c.focus_x == 0.8 for c in plan().clips)


@pytest.mark.parametrize("change", [
    lambda p: p.clips[0].__setattr__("end", 99), lambda p: p.clips[0].__setattr__("source", "other.mp4"),
    lambda p: p.clips[0].__setattr__("end", 0), lambda p: [c.__setattr__("enabled", False) for c in p.clips],
    lambda p: p.clips[1].__setattr__("id", p.clips[0].id), lambda p: p.__setattr__("width", 1081)])
def test_bad_plans_are_refused(change):
    p = plan()
    change(p)
    with pytest.raises(PlanError):
        validate_plan(p, {"a.mp4": MEDIA})


def test_unknown_effects_and_wild_numbers_are_refused():
    d = plan().model_dump()
    for bad in ({"explosion": True}, {"zoom": {"start": 9, "end": 1}}, {"start": float("nan")}):
        with pytest.raises(ValidationError):
            EditPlan.model_validate({**d, "clips": [{**d["clips"][0], **bad}]})


def test_captions_follow_the_output_timeline():
    p = plan()
    lines = caption_lines(p)
    total = sum(frames_of(c, p.fps) / p.fps for c in p.clips if c.enabled)
    assert lines[0][0] < 0.3 and lines[-1][1] <= total + 0.001
    assert all(a[1] <= b[0] + 0.001 for a, b in zip(lines, lines[1:]))


def test_caption_text_cannot_inject_commands():
    assert escape("{\\fs200}hi\nyou") == "(/fs200)hi you"


def test_quiet_detection_on_a_generated_signal():
    r = np.random.default_rng(0)
    level = np.r_[np.full(16000, .2), np.full(16000, .002), np.full(16000, .2)]
    (s, e), = quiet_ranges(loudness((r.normal(size=48000) * level).astype(np.float32)), 0.3)
    assert abs(s - 1) <= 2 * HOP and abs(e - 2) <= 2 * HOP


def ollama(monkeypatch, content):
    def post(url, **kw):
        return httpx.Response(200, json={"message": {"content": content}}, request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx, "post", post)
    return OllamaProvider().create_edit_plan(analysis(), Options())


def test_local_model_picks_become_zooms(monkeypatch):
    p = ollama(monkeypatch, json.dumps({"scores": [
        {"sentence": 0, "score": 1}, {"sentence": 1, "score": 5}, {"sentence": 500, "score": 5}]}))
    assert [" ".join(w.text for w in c.words) for c in p.captions if c.highlight] == ["this matters most."]
    assert any(c.zoom.end > c.zoom.start for c in p.clips)
    validate_plan(p, {"a.mp4": MEDIA})


@pytest.mark.parametrize("content", ["not json", "{}", '{"scores": "all"}'])
def test_nonsense_from_the_model_falls_back_to_rules(monkeypatch, content):
    p = ollama(monkeypatch, content)
    assert p.planned_by == "rules" and "did not answer" in p.notes[-1]
