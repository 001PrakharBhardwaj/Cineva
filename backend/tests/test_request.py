"""Phase 3: requests in plain words change length, pace, captions and look."""
import json
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config, ffmpeg, media, speech
from app.ai.ollama import OllamaProvider
from app.ai.request import Request, apply, describe, fit, merge, rules_request
from app.ai.rules import RulesProvider
from app.render import LOOKS, write_captions
from app.schema import EditPlan, Options, Word
from tests.test_montage import photo, song, video
from tests.test_planning import analysis

CASES = {
    "Make a 30-second cinematic travel reel": dict(length=30, look="cinematic", aspect="9:16"),
    "keep it short and snappy, under a minute, for youtube": dict(length=60, pace="fast", aspect="16:9"),
    "black and white, slow and calm, no zooms": dict(look="black_and_white", pace="relaxed", zooms=False),
    "energetic and colourful, like a tiktok": dict(pace="fast", look="vivid", aspect="9:16"),
    "remove the ums but no captions please, about 45s": dict(length=45, captions=False, remove_fillers=True),
    "make it as warm as possible with big captions at the top": dict(look="warm", caption_size="large",
                                                                     caption_position="top", length=None),
    "just the music, square video, 15 seconds": dict(keep_sound=False, aspect="1:1", length=15),
    "half a minute, bright and airy, captions in the middle": dict(length=30, look="bright", caption_position="middle"),
    "two minutes, start with the best shot": dict(length=120, open_with_best=True),
    "a dark moody look, 1 min": dict(look="moody", length=60),
    "fast-forward through the boring bits": dict(pace=None),
    "a landscape shot of the hills, wide video": dict(aspect="16:9"),
    "make it look nice": dict(length=None, pace=None, look=None, aspect=None),
}


@pytest.mark.parametrize("prompt", CASES)
def test_rules_read_requests(prompt):
    r = rules_request(prompt)
    for field, want in CASES[prompt].items():
        assert getattr(r, field) == want, (field, r)


def test_things_that_cannot_be_done_are_named():
    r = rules_request("play the clips in reverse, a title and a logo, dark warm look")
    text = " ".join(r.unsupported)
    assert "backwards" in text and "a title without its words" in text and "logos" in text and "mixing colour looks" in text
    assert r.look == "warm"


def test_rules_win_and_the_model_fills_gaps():
    rules = Request(length=30, pace="fast")
    model = Request(length=90, pace="relaxed", look="warm", unsupported=["slow motion", "x" * 300])
    r = merge(rules, model)
    assert (r.length, r.pace, r.look) == (30, "fast", "warm") and len(r.unsupported[1]) == 80


def test_request_changes_the_options_for_each_kind_of_video():
    r = Request(length=40, pace="fast", captions=False, look="cool", open_with_best=True, keep_sound=False)
    talking = apply(fit(r, "talking"), Options())
    assert (talking.trim_to, talking.length, talking.pace, talking.captions) == (40, 30, "fast", False)
    montage = apply(fit(r, "montage"), Options(mode="montage"))
    assert (montage.length, montage.trim_to, montage.open_with_best, montage.keep_sound) == (40, None, True, False)
    notes = describe(fit(Request(captions=True, open_with_best=True), "talking"), "talking")
    assert "captions" in notes[0] and "best moment" in notes[1]
    assert "captions in montages" in describe(fit(Request(captions=True), "montage"), "montage")[-1]
    assert "Nothing in your request" in describe(Request(), "talking")[0]


def test_model_only_answers_pace_and_look(monkeypatch):
    from app.ai.ollama import Reading
    o = OllamaProvider()
    monkeypatch.setattr(o, "ask", lambda prompt, schema: Reading(pace="fast", look="not mentioned"))
    r = o.read_request("a gym edit, 20 seconds, no captions")
    assert (r.pace, r.look, r.length, r.captions) == ("fast", None, 20, False)
    called = []
    monkeypatch.setattr(o, "ask", lambda *a: called.append(1))
    assert o.read_request("fast and warm").look == "warm" and not called  # the rules already answered both


def test_talking_video_is_shortened_by_cutting_what_matters_least(monkeypatch):
    words = [Word(text=t, start=s, end=s + 0.8) for t, s in [("Hello", 0.2), ("everyone.", 1.0), ("Profits", 3.0),
             ("doubled", 3.8), ("this", 4.6), ("year.", 5.4), ("We", 7.5), ("hired", 8.3), ("staff.", 9.1),
             ("Please", 11.0), ("subscribe.", 11.8)]]
    a = analysis(words=words, quiet=[], media=analysis().media.model_copy(update={"duration": 12.8}))
    full = RulesProvider().create_edit_plan(a, Options(pace="relaxed"))
    kept = lambda p: sum(c.end - c.start for c in p.clips if c.enabled)

    by_rules = RulesProvider().create_edit_plan(a, Options(pace="relaxed", trim_to=8))
    assert kept(by_rules) < kept(full)
    on = " ".join(w.text for c in by_rules.captions for w in c.words
                  if any(x.enabled and x.start <= w.start < x.end for x in by_rules.clips))
    assert "Profits" in on and "subscribe" not in on  # only small talk is cut without the model

    o = OllamaProvider()
    monkeypatch.setattr(o, "score", lambda lines: [1 if "subscribe" in l or "Hello" in l else 5 if "Profits" in l else 2
                                                   for l in lines])
    by_model = o.create_edit_plan(a, Options(pace="relaxed", trim_to=5))
    on = [c for c in by_model.clips if c.enabled]
    assert kept(by_model) <= 5.5 and any(c.start <= 3.5 < c.end for c in on)  # the profit sentence stays
    assert any("less important" in n for n in by_model.notes)


def test_montage_can_open_with_its_best_shot():
    items = [video("dull.mp4", 20, brightness=80), photo("p.jpg"), video("sharp.mp4", 20)]
    from app.ai.montage import plan_montage
    plain = plan_montage(items, song(), Options(mode="montage", length=20))
    best = plan_montage(items, song(), Options(mode="montage", length=20, open_with_best=True))
    assert plain.clips[0].source == "dull.mp4" and best.clips[0].source != "dull.mp4"
    assert best.clips[0].fade_in and best.clips[-1].fade_out and sum(c.fade_in for c in best.clips) == 1


def test_caption_size_and_position(tmp_path):
    base = dict(width=1080, height=1920, fps=30, clips=[{"id": "a", "source": "s", "start": 0, "end": 2}],
                captions=[{"id": "t", "source": "s", "words": [{"text": "hi", "start": 0, "end": 1}]}])
    styles = {}
    for size, where in [("medium", "bottom"), ("large", "top"), ("small", "middle")]:
        write_captions(EditPlan(**base, caption_size=size, caption_position=where), tmp_path / "c.ass")
        style = next(l for l in (tmp_path / "c.ass").read_text(encoding="utf-8").splitlines() if l.startswith("Style:"))
        f = style.split(",")
        styles[size] = (int(f[2]), int(f[18]))
    assert styles["large"][0] > styles["medium"][0] > styles["small"][0]
    assert [styles[s][1] for s in ("medium", "large", "small")] == [2, 8, 5]


# Through the server, with real files.

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "editor.db")
    words = [Word(text="Hello", start=0.1, end=0.9), Word(text="again.", start=3.1, end=3.9)]
    monkeypatch.setattr(speech, "transcribe", lambda *a: (words, "en"))
    from app import pipeline
    from app.main import app
    monkeypatch.setattr(pipeline, "choose_provider", RulesProvider)
    with TestClient(app) as c:
        yield c


def colour(path):
    """Mean red, green and blue of the middle frame, and how grey it is."""
    out = path.parent / "frame.png"
    ffmpeg.run(["-ss", 1, "-i", path, "-frames:v", 1, "-update", 1, out])
    img = media.read_image(out).astype(float)
    b, g, r = img[..., 0].mean(), img[..., 1].mean(), img[..., 2].mean()
    return r, g, b, float(np.abs(img[..., 2] - img[..., 0]).mean())


def test_prompts_change_the_finished_video(client, tmp_path):
    clip = tmp_path / "clip.mp4"
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=640x360:r=24:d=4,eq=saturation=0.35", "-f", "lavfi", "-i", "sine=f=300:d=4",
                "-c:v", "libx264", "-c:a", "aac", clip])
    made = {}
    for prompt in ["", "black and white, square, no captions", "wide video", "warm look, wide video, big captions at the top"]:
        with open(clip, "rb") as f:
            r = client.post("/api/projects", files={"file": ("clip.mp4", f)},
                            data={"options": json.dumps({"prompt": prompt})})
        id = r.json()["id"]
        for _ in range(300):
            p = client.get(f"/api/projects/{id}").json()
            if p["status"] != "working":
                break
            time.sleep(0.1)
        assert p["status"] == "ready", p["error"]
        plan = client.get(f"/api/projects/{id}/plan").json()["plan"]
        out = config.PROJECTS / id / "result.mp4"
        made[prompt] = (plan, media.probe(out), colour(out))
    plain, bw, wide, warm = made[""], made["black and white, square, no captions"], made["wide video"], made[
        "warm look, wide video, big captions at the top"]
    assert (plain[1].width, plain[1].height) == (720, 1280) and plain[0]["look"] == "none"
    assert (bw[1].width, bw[1].height) == (720, 720) and not bw[0]["show_captions"] and bw[0]["look"] == "black_and_white"
    assert bw[2][3] < 3 < plain[2][3]  # no colour left
    assert (warm[1].width, warm[1].height) == (1280, 720) and warm[0]["caption_size"] == "large"
    assert warm[2][0] - warm[2][2] > wide[2][0] - wide[2][2] + 5  # the same picture, but redder and less blue
    assert warm[0]["notes"][0] == "From your request: wide, warm look, large captions at the top."


def test_every_look_renders():
    assert set(LOOKS) == {"none", "warm", "cool", "cinematic", "bright", "moody", "black_and_white", "vivid", "film", "vhs", "teal_orange", "neon", "teal_night"}
