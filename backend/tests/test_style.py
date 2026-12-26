"""Phase 4: learn the style of a reference video and copy it onto the user's footage."""
import json
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config, ffmpeg, media, speech
from app.ai.montage import plan_montage
from app.ai.rules import RulesProvider
from app.media import FrameInfo, probe, probe_music
from app.render import render
from app.schema import Caption, Clip, EditPlan, Grade, Music, Options, Word
from app.style import Colour, Style, analyse_reference, apply, colour_of, finish, grade, nearest_aspect
from tests.test_montage import photo, song, video
from tests.test_planning import analysis


@pytest.fixture(scope="module")
def refs(tmp_path_factory):
    """Reference videos with a known style, made by the editor's own renderer."""
    d = tmp_path_factory.mktemp("refs")
    ffmpeg.run(["-f", "lavfi", "-i", "mandelbrot=s=640x360:r=25", "-t", 20, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                d / "a.mp4"])
    ffmpeg.run(["-f", "lavfi", "-i", "gradients=s=640x360:r=25:d=20:speed=0.03:c0=#2050a0:c1=#e0c080:seed=7", "-c:v", "libx264",
                "-pix_fmt", "yuv420p", d / "b.mp4"])
    beat = "0.8*sin(2*PI*55*t)*exp(-12*mod(t,0.5))+0.15*sin(2*PI*7000*t)*exp(-60*mod(t+0.25,0.5))"
    ffmpeg.run(["-f", "lavfi", "-i", f"aevalsrc='{beat}':s=44100:d=30", "-c:a", "libmp3lame", d / "song.mp3"])
    m = {"a.mp4": probe(d / "a.mp4"), "b.mp4": probe(d / "b.mp4"), "song.mp3": probe_music(d / "song.mp3")}

    def cuts(times):
        out = []
        for i, (s, e) in enumerate(zip(times, times[1:])):
            src = "ab"[i % 2] + ".mp4"
            out.append(Clip(id=f"c{i}", source=src, start=round(s % 15, 3), end=round(s % 15 + e - s, 3), volume=0))
        return out

    reel = cuts(list(np.arange(0, 12.01, 0.5)))
    caps = [Caption(id=f"t{i}", source=c.source, words=[Word(text=w, start=c.start + j * 0.2, end=c.start + j * 0.2 + 0.2)
            for j, w in enumerate(["SO", "MUCH", "FUN"][i % 3:] + ["NOW"])]) for i, c in enumerate(reel)]
    # 24 frames a second, so each half-second shot is a whole number of frames and the cuts stay on the beat.
    render(EditPlan(width=360, height=640, fps=24, clips=reel, captions=caps, caption_size="large",
                    caption_position="top", grade=Grade(warmth=0.25, saturation=1.4),
                    music=Music(source="song.mp3")), d, m, d / "reel.mp4")
    film = cuts([0, 4, 8, 12])
    film[0].fade_in = film[-1].fade_out = True
    render(EditPlan(width=640, height=360, fps=25, clips=film, show_captions=False, look="black_and_white"),
           d, m, d / "film.mp4")
    rng = np.random.default_rng(1)
    jumpy = cuts(list(np.cumsum(np.r_[0, rng.uniform(0.37, 1.13, 14)])))
    render(EditPlan(width=360, height=640, fps=25, clips=jumpy, show_captions=False, music=Music(source="song.mp3")),
           d, m, d / "off_beat.mp4")
    return d


def test_fast_warm_reel_is_read(refs, tmp_path):
    s = analyse_reference(refs / "reel.mp4", tmp_path / "w")
    assert (s.aspect, round(s.shot_seconds, 1), s.cuts) == ("9:16", 0.5, 23)
    assert (s.captions, s.caption_position, s.caption_size) == (True, "top", "large")
    assert s.on_beat and 110 < s.tempo < 130
    sources = [analyse_reference(refs / f, tmp_path / "w").colour.warmth for f in ("a.mp4", "b.mp4")]
    assert s.colour.warmth > max(sources) + 10 and not s.fade_in  # the reel was warmed
    assert not (tmp_path / "w").exists()


def test_slow_black_and_white_film_is_read(refs, tmp_path):
    s = analyse_reference(refs / "film.mp4", tmp_path / "w")
    assert (s.aspect, round(s.shot_seconds), s.captions) == ("16:9", 4, False)
    assert s.colour.saturation < 14 and s.fade_in and s.fade_out


def test_cuts_off_the_beat_are_not_called_on_the_beat(refs, tmp_path):
    s = analyse_reference(refs / "off_beat.mp4", tmp_path / "w")
    assert s.cuts >= 10 and not s.on_beat and not s.captions


def test_a_plain_video_has_no_captions(refs, tmp_path):
    s = analyse_reference(refs / "a.mp4", tmp_path / "w")
    assert not s.captions and s.cuts == 0 and s.tempo is None


def test_grade_moves_colour_towards_the_reference():
    mine = Colour(brightness=110, contrast=40, saturation=100, warmth=0)
    warm = grade(Colour(brightness=140, contrast=60, saturation=150, warmth=40), mine)
    assert warm.brightness > 0.1 and warm.contrast == 1.5 and warm.saturation == 1.5 and warm.warmth > 0.2
    assert grade(Colour(110, 40, 5, 0), mine).saturation == 0  # black and white
    assert grade(Colour(110, 40, 100, -400), mine).warmth == -0.3  # never too far
    assert colour_of([FrameInfo(0, None, 100, 1, 0, 50, 10, 30), FrameInfo(1, None, 120, 1, 0, 70, 30, 50),
                      FrameInfo(2, None, 140, 1, 0, 90, 50, 70)]) == Colour(120, 50, 70, 30)


def test_nearest_aspect():
    assert [nearest_aspect(w, h) for w, h in [(1080, 1920), (1440, 1080), (1000, 1000), (3840, 1600)]] == \
           ["9:16", "1:1", "1:1", "16:9"]


def style(**kw):
    base = dict(duration=24, aspect="9:16", shot_seconds=0.9, cuts=25, colour=Colour(130, 60, 160, 40),
                captions=True, caption_position="middle", caption_size="small")
    return Style(**{**base, **kw})


def test_style_sets_shape_pace_length_and_captions():
    m = apply(style(), Options(mode="montage", aspect="16:9", length=60, pace="relaxed"))
    assert (m.aspect, m.length, m.shot_seconds, m.pace) == ("9:16", 24, 0.9, "fast")
    t = apply(style(captions=False, shot_seconds=5), Options(captions=True))
    assert (t.captions, t.pace, t.length) == (False, "relaxed", 30)


def test_long_shots_without_music_fill_the_length():
    from app.ai.montage import shot_lengths
    for want in (0.8, 4.0):
        frames, _ = shot_lengths(12, "normal", None, 30, want)
        assert abs(sum(frames) / 30 - 12) <= want / 2


def test_montage_shots_follow_the_reference_length():
    items = [video("a.mp4", 60), video("b.mp4", 60)]
    o = apply(style(), Options(mode="montage"))
    plan = finish(plan_montage(items, song(), o), style(), [f for a in items for f in a.frames], "montage")
    lengths = [c.end - c.start for c in plan.clips[1:-1]]
    assert 0.9 <= np.median(lengths) <= 1.1  # two beats of a 120 BPM song is the nearest to 0.9 s
    assert plan.grade.warmth > 0 and plan.grade.saturation > 1 and plan.clips[0].fade_in
    assert plan.notes[0].startswith("Style copied from the reference: vertical, shots of about 0.9 seconds")
    assert any("montages don't have captions" in n for n in plan.notes)


def test_talking_video_changes_framing_as_often_as_the_reference():
    words = [Word(text=f"word{i}" + ("." if i % 3 == 2 else ""), start=i * 0.6, end=i * 0.6 + 0.5) for i in range(30)]
    a = analysis(words=words, quiet=[], media=analysis().media.model_copy(update={"duration": 18.2}))
    plain = RulesProvider().create_edit_plan(a, Options())
    copied = RulesProvider().create_edit_plan(a, apply(style(shot_seconds=1.5), Options()))
    assert len(copied.clips) > len(plain.clips)
    copied = finish(copied, style(shot_seconds=1.5), a.frames, "talking")
    assert (copied.caption_position, copied.caption_size) == ("middle", "small")


# Through the server.

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "editor.db")
    monkeypatch.setattr(speech, "transcribe", lambda *a: ([Word(text="Hi.", start=0.2, end=0.8)], "en"))
    from app import pipeline
    from app.main import app
    monkeypatch.setattr(pipeline, "choose_provider", RulesProvider)
    with TestClient(app) as c:
        yield c


def wait(client, id):
    for _ in range(1200):
        p = client.get(f"/api/projects/{id}").json()
        if p["status"] != "working":
            return p
        time.sleep(0.1)
    raise AssertionError("timed out")


def test_montage_copies_a_reference_through_the_server(client, refs):
    send = lambda opts: client.post("/api/projects", files=[
        ("files", ("a.mp4", open(refs / "a.mp4", "rb"))), ("files", ("b.mp4", open(refs / "b.mp4", "rb"))),
        ("reference", ("my favourite reel.mp4", open(refs / "film.mp4", "rb")))],
        data={"options": json.dumps({"mode": "montage", "aspect": "9:16", "reference": "reference.mp4", **opts})})
    p = send({})
    assert p.status_code == 201, p.text
    p = wait(client, p.json()["id"])
    assert p["status"] == "ready", p["error"]
    assert p["options"]["reference"] == "reference.mp4" and p["options"]["reference_name"] == "my favourite reel.mp4"
    plan = client.get(f"/api/projects/{p['id']}/plan").json()["plan"]
    out = media.probe(config.PROJECTS / p["id"] / "result.mp4")
    assert (out.width, out.height) == (1920, 1080)  # the reference is wide, so the form's vertical gave way
    assert plan["grade"]["saturation"] == 0 and "black and white" in plan["notes"][0]
    assert 11 < out.duration < 13.5  # as long as the 12-second reference
    assert client.get(f"/api/projects/{p['id']}/files/reference.mp4").status_code == 200

    p = wait(client, send({"prompt": "square, 10 seconds"}).json()["id"])  # a written request beats the reference
    out = media.probe(config.PROJECTS / p["id"] / "result.mp4")
    assert (out.width, out.height) == (1080, 1080) and out.duration < 13


def test_talking_video_with_a_reference(client, refs):
    with open(refs / "a.mp4", "rb") as f, open(refs / "reel.mp4", "rb") as r:
        p = client.post("/api/projects", files={"file": ("me.mp4", f), "reference": ("reel.mp4", r)})
    p = wait(client, p.json()["id"])
    assert p["status"] == "ready", p["error"]
    plan = client.get(f"/api/projects/{p['id']}/plan").json()["plan"]
    assert (plan["caption_position"], plan["caption_size"]) == ("top", "large") and plan["grade"]["warmth"] > 0


def test_reference_must_be_a_video(client, refs):
    with open(refs / "a.mp4", "rb") as f, open(refs / "song.mp3", "rb") as r:
        p = client.post("/api/projects", files={"file": ("me.mp4", f), "reference": ("song.mp3", r)})
    assert p.status_code == 415 and "reference" in p.json()["detail"]
