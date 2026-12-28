"""Ready-made kinds of video (presets), and several talking videos joined into one."""
import json

import httpx
import numpy as np
import pytest

from app import config, media
from app.ai import presets
from app.ai.montage import best_window, frame_scores, plan_montage, sharp_range
from app.ai.ollama import OllamaProvider
from app.ai.request import apply, describe, fit, rules_request
from app.ai.revise import Context, read_change, revise
from app.ai.rules import RulesProvider
from app.ai.transitions import choose, dress
from app.media import FrameInfo
from app.schema import Options
from app.validate import validate_plan
from tests.test_montage import song, video
from tests.test_planning import analysis
from tests.test_revise import NAMES, montage  # noqa: F401  (fixture)
from tests.test_server import client, clip, wait  # noqa: F401  (fixtures)


@pytest.mark.parametrize("text, preset", [
    ("a travel video from our trip to Goa", "travel"), ("road trip with friends", "travel"),
    ("birthday party montage", "birthday"), ("our wedding day", "birthday"),
    ("a promo for my cafe", "promo"), ("an ad for our new shoes", "promo"),
    ("football highlights", "highlights"), ("best bits of the match", "highlights"),
    ("my weekly vlog", "vlog"), ("30 seconds, cinematic", None), ("add some cool transitions", None),
])
def test_reads_the_kind_of_video(text, preset):
    assert rules_request(text).preset == preset


def test_a_preset_fills_choices_but_the_request_wins():
    r = fit(rules_request("birthday video, fast, no zooms on the beat"), "montage")
    assert (r.preset, r.pace, r.look, r.transitions, r.beat_zooms) == ("birthday", "fast", "warm", "smooth", False)
    o = apply(r, Options(mode="montage"))
    assert o.preset == "birthday" and o.length == 45 and o.open_with_best and o.pace == "fast"
    assert "a birthday or party video" in describe(r, "montage")[0]
    promo = apply(fit(rules_request("a promo for my bakery"), "montage"), Options(mode="montage"))
    assert (promo.length, promo.pace, promo.transitions, promo.keep_sound) == (15, "fast", "dynamic", False)


def test_presets_that_need_a_montage_are_refused_for_a_talking_video():
    r = fit(rules_request("make a travel video"), "talking")
    assert r.preset is None and r.look is None and "travel video" in r.unsupported[0]
    vlog = fit(rules_request("my vlog"), "talking")
    assert (vlog.preset, vlog.pace, vlog.caption_size, vlog.transitions) == ("vlog", "fast", "large", "between")
    assert vlog.beat_zooms is None and vlog.open_with_best is None


def test_every_preset_is_listed_for_the_page():
    listed = {p["name"]: p for p in presets.listing()}
    assert set(listed) == {"travel", "vlog", "birthday", "promo", "highlights", "viral", "lyric", "cinematic"}
    assert "talking" in listed["vlog"] and "talking" not in listed["travel"]
    for p in listed.values():
        for mode in ("talking", "montage"):
            if mode in p:
                fit(rules_request(""), mode)  # the choices are valid request settings
                Options(mode=mode, **{k: v for k, v in p[mode].items() if k in Options.model_fields})


def moving_video():
    """Steady but empty for 10 seconds, then 10 seconds where something moves."""
    a = video("a.mp4", 20)
    for f in a.frames:
        f.motion = 3 if f.time < 10 else 18
    return a


def test_highlights_prefer_movement_and_travel_prefers_steady_shots():
    a = moving_video()
    rng = sharp_range([a])
    plain = best_window(a, 3, [], rng)
    action = best_window(a, 3, [], rng, presets.taste("highlights"))
    steady = best_window(a, 3, [], rng, presets.taste("travel"))
    assert plain[0] < 10 and steady[0] < 10 and action[0] > 9.5


def test_parties_prefer_faces():
    frames = [FrameInfo(0, None, 125, 300, 5), FrameInfo(0.5, (0.5, 0.4), 125, 300, 5)]
    rng = (0.0, 10.0)
    plain, party = frame_scores(frames, rng), frame_scores(frames, rng, presets.taste("birthday"))
    assert party[1] - party[0] > plain[1] - plain[0] > 0
    travel = frame_scores(frames, rng, presets.taste("travel"))
    assert travel[1] == travel[0]


def test_promos_open_and_close_on_the_strongest_shots():
    items = [video(f"{n}.mp4", 12, brightness=b) for n, b in zip("abcde", (80, 125, 90, 118, 70))]
    s = song()
    plain = plan_montage(items, s, Options(mode="montage", length=20, open_with_best=True))
    promo = plan_montage(items, s, Options(mode="montage", length=20, open_with_best=True, preset="promo"))
    assert promo.clips[0].source == "b.mp4" and plain.clips[0].source == "b.mp4"
    assert promo.clips[-1].source in ("b.mp4", "d.mp4") and plain.clips[-1].source == "e.mp4"
    assert any("next strongest" in n for n in promo.notes)
    lengths = lambda p: sorted(round(c.seconds(), 3) for c in p.clips)
    assert lengths(promo) == lengths(plain)  # only the order changed, so every cut is still on a beat
    validate_plan(promo, {a.source: a.media for a in items} | {s.source: s.media})


# ---- several talking videos

def two_talks(**o):
    a, b = analysis(source="a.mp4"), analysis(source="b.mp4")
    plan = RulesProvider().create_talks_plan([a, b], Options(**o), ["intro.mp4", "tips.mp4"])
    found = {"a.mp4": a.media, "b.mp4": b.media}
    return plan, found, [a, b]


def test_talking_videos_are_joined_in_order():
    plan, found, _ = two_talks()
    single = RulesProvider().create_edit_plan(analysis(), Options())
    assert [c.source for c in plan.clips] == ["a.mp4"] * len(single.clips) + ["b.mp4"] * len(single.clips)
    assert len({c.id for c in plan.clips}) == len(plan.clips) and len({c.id for c in plan.captions}) == len(plan.captions)
    assert len(plan.captions) == 2 * len(single.captions)
    assert plan.notes == single.notes  # the same remark about both files is made once
    plan.transitions, plan.beat_zooms = choose(Options(), "talking", False, files=2)
    assert plan.transitions == "between"
    dress(plan, found)
    on = [c for c in plan.clips if c.enabled]
    joins = [c for prev, c in zip(on, on[1:]) if prev.source != c.source]
    assert [c.transition for c in joins] == ["dissolve"]
    assert all(c.transition == "cut" for c in on if c not in joins)
    validate_plan(plan, found)
    assert choose(Options(), "talking", False, files=1)[0] == "none"


def test_shortening_judges_every_file():
    plan, found, _ = two_talks(trim_to=8)
    kept = {(c.source, round(c.start, 1)): c.enabled for c in plan.clips if c.kind == "keep"}
    # "Hello there." is small talk in both files, so it goes from both; what matters stays in both.
    for src in ("a.mp4", "b.mp4"):
        hello = [c for c in plan.clips if c.source == src and c.kind == "keep" and c.start < 2]
        matters = [c for c in plan.clips if c.source == src and c.kind == "keep" and c.start <= 6.5 < c.end]
        assert hello and not any(c.enabled for c in hello) and all(c.enabled for c in matters), kept
    validate_plan(plan, found)


def test_local_model_scores_sentences_of_each_file(monkeypatch):
    def post(url, **kw):  # only file a's key sentence is strong
        content = json.dumps({"scores": [{"sentence": 1, "score": 5}]})
        return httpx.Response(200, json={"message": {"content": content}}, request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx, "post", post)
    a, b = analysis(source="a.mp4"), analysis(source="b.mp4")
    plan = OllamaProvider().create_talks_plan([a, b], Options())
    lit = [cap.source for cap in plan.captions if cap.highlight]
    assert lit == ["a.mp4"]  # the sentences of the two files were not run together
    assert all(c.zoom.end == c.zoom.start for c in plan.clips if c.source == "b.mp4" and c.zoom.end > 1.15)


def joined_context():
    plan, found, items = two_talks()
    plan.transitions = "between"
    names = {"a.mp4": "intro.mp4", "b.mp4": "tips.mp4"}
    ctx = Context(mode="talking", media=found, options=Options(), names=names, items=items,
                  replan=lambda o: RulesProvider().create_talks_plan(items, o, list(names.values())))
    return dress(plan, found), ctx


def test_a_whole_file_can_be_moved():
    plan, ctx = joined_context()
    out = revise(plan, read_change("put tips.mp4 first", ctx.names), ctx)
    assert out.plan is not None and out.done == ["moved tips.mp4 to the start"]
    order = list(dict.fromkeys(c.source for c in out.plan.clips))
    assert order == ["b.mp4", "a.mp4"]
    joins = [c for p, c in zip(out.plan.clips, out.plan.clips[1:]) if p.source != c.source and c.enabled and p.enabled]
    assert all(c.transition == "dissolve" for c in joins)
    validate_plan(out.plan, ctx.media)
    again = revise(out.plan, read_change("put tips.mp4 first", ctx.names), ctx)
    assert again.plan is None and "already first" in again.not_done[0]
    parts = revise(plan, read_change("move the last part to the start", ctx.names), ctx)
    assert parts.plan is None and "a whole file can be moved" in parts.not_done[0]


def test_change_to_another_kind_of_video(montage):
    plan, ctx = montage
    out = revise(plan, read_change("make it a birthday video", ctx.names), ctx)
    assert out.options.preset == "birthday" and out.plan.look == "warm" and out.plan.transitions == "smooth"
    assert out.options.length == ctx.options.length  # a change keeps the length the video has
    assert "the birthday or party style" in out.done[0]
    validate_plan(out.plan, ctx.media)
    assert read_change("cut the party scene", NAMES).settings.preset is None
    assert read_change("remove party.mp4", NAMES).settings.preset is None
    assert read_change("turn this into a travel video", NAMES).settings.preset == "travel"


def test_upload_several_talking_videos(client, clip):  # noqa: F811
    assert {p["name"] for p in client.get("/api/presets").json()} >= {"vlog", "travel"}
    with open(clip, "rb") as f1, open(clip, "rb") as f2:
        r = client.post("/api/projects", files=[("files", ("hello.mp4", f1)), ("files", ("again.mp4", f2))],
                        data={"options": json.dumps({"mode": "talking", "preset": "vlog", "caption_size": "large"})})
    assert r.status_code == 201, r.text
    p = wait(client, r.json()["id"])
    assert p["status"] == "ready", p["error"]
    assert [f["name"] for f in p["files"]] == ["hello.mp4", "again.mp4"] and p["name"] == "hello + 1 more"
    plan = client.get(f"/api/projects/{p['id']}/plan").json()["plan"]
    assert {c["source"] for c in plan["clips"]} == {"01.mp4", "02.mp4"} and plan["caption_size"] == "large"
    assert plan["transitions"] == "between" and any(c["transition"] == "dissolve" for c in plan["clips"])
    assert 4.2 < media.probe(config.PROJECTS / p["id"] / "result.mp4").duration < 5.2
    with open(clip, "rb") as f:
        bad = client.post("/api/projects", files=[("files", ("a.mp4", f)), ("files", ("b.jpg", b"x"))],
                          data={"options": json.dumps({"mode": "talking"})})
    assert bad.status_code == 415 and "b.jpg is not a video" in bad.json()["detail"]
