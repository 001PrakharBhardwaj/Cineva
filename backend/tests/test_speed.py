"""Slow motion, speed ramps, freeze frames, steadying, faces followed by the crop, pop-up captions and sound:
noise taken out, music that dips under speech, and whooshes."""
import json

import numpy as np
import pytest

from app import config, db, ffmpeg, media, render
from app.ai import speed as sp
from app.ai.montage import plan_montage
from app.ai.request import apply, describe, finish, fit, rules_request
from app.ai.titles import spans
from app.media import FrameInfo
from app.schema import Caption, Clip, EditPlan, Music, Options, Word
from app.validate import validate_plan
from tests.test_revise import NAMES, change, montage, song, talking, video  # noqa: F401  (fixtures)
from tests.test_server import client, clip, wait  # noqa: F401  (fixtures)


def lively(name, seconds):
    """A video with movement in it, so slow motion and ramps have something to choose from."""
    a = video(name, seconds)
    for i, f in enumerate(a.frames):
        f.motion = 4 + 8 * (i % 5 == 0)
    return a


def beat_cuts(plan):
    """Every cut lands on a beat of the song, measured in the finished video."""
    beats = np.array(plan.music.beats) - plan.music.start
    at = np.cumsum([c.seconds() for c in plan.clips if c.enabled])[:-1]
    return all(np.min(np.abs(beats - t)) < 0.04 for t in at)


# ---- the clip's clock

def test_speed_changes_how_long_a_clip_lasts():
    slow = Clip(id="a", source="v", start=2, end=3, speed=0.5)
    assert slow.seconds() == 2 and slow.out_at(2.5) == 1
    ramp = Clip(id="b", source="v", start=0, end=2.6, speed=2, speed_to=0.6)
    assert ramp.seconds() == pytest.approx(2.0)
    assert ramp.out_at(0) == 0 and ramp.out_at(2.6) == pytest.approx(2.0)
    assert ramp.out_at(1.3) < 1.0  # the fast start gets through half the footage in under half the time
    held = Clip(id="c", source="v", start=0, end=1, hold=1.5, speed=2)
    assert held.seconds() == 2.0 and held.played() == 0.5


def test_titles_and_captions_follow_the_speed():
    plan = EditPlan(width=320, height=180, fps=30, clips=[Clip(id="c1", source="v", start=0, end=2, speed=0.5),
                                                          Clip(id="c2", source="v", start=2, end=4)],
                    captions=[Caption(id="t", source="v", words=[Word(text="later", start=2.5, end=2.9)])])
    assert spans(plan)[1] == ("c2", 4.0, 6.0)
    lines = render.caption_lines(plan)
    assert lines[0][0] == pytest.approx(4.5)  # 4 s of slow first clip, then half a second in


def test_slow_ramped_and_frozen_clips_render_at_the_planned_length(tmp_path):
    src = tmp_path / "v.mp4"
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=8", "-f", "lavfi", "-i", "sine=f=300:d=8",
                "-c:v", "libx264", "-c:a", "aac", "-shortest", src])
    m = {"v.mp4": media.probe(src)}
    clips = [Clip(id="c1", source="v.mp4", start=1, end=2, speed=0.5),
             Clip(id="c2", source="v.mp4", start=3, end=5.6, speed=2, speed_to=0.6, transition="whip",
                  transition_seconds=0.3),
             Clip(id="c3", source="v.mp4", start=6, end=7, speed=2, hold=1, steady=True,
                  path=[(6, 0.2, 0.5), (7, 0.8, 0.5)], transition="dissolve", transition_seconds=0.3)]
    plan = EditPlan(width=180, height=320, fps=30, clips=clips, clean_sound=True, sound_effects=True)
    validate_plan(plan, m)
    render.render(plan, tmp_path, m, tmp_path / "out.mp4")
    assert media.probe(tmp_path / "out.mp4").duration == pytest.approx(2 + 2 + 1.5, abs=0.08)


def test_a_photo_has_no_speed():
    from app.validate import PlanError
    m = {"p.jpg": media.Media(kind="photo", duration=0, width=100, height=100, fps=0, has_audio=False)}
    with pytest.raises(PlanError, match="no speed"):
        validate_plan(EditPlan(width=100, height=100, fps=30, clips=[Clip(id="c", source="p.jpg", start=0, end=2,
                                                                          speed=0.5)]), m)


# ---- montages

def test_highlights_slow_down_the_best_moments_and_ramp_the_lively_ones_on_the_beat():
    items, s = [lively("01.mp4", 40), lively("02.mp4", 40)], song()
    plan = plan_montage(items, s, Options(mode="montage", length=24, preset="highlights"))
    slow = [c for c in plan.clips if c.speed < 1 and not c.speed_to]
    ramps = [c for c in plan.clips if c.speed_to]
    assert slow and ramps and beat_cuts(plan)
    assert all(c.speed == 0.6 for c in slow)  # 30 fps footage slows a little less than half
    assert any("slow motion" in n for n in plan.notes) and any("speed ramps" in n for n in plan.notes)
    validate_plan(plan, {a.source: a.media for a in items} | {s.source: s.media})
    plain = plan_montage(items, s, Options(mode="montage", length=24))
    assert all(c.speed == 1 and not c.speed_to for c in plain.clips)
    asked = plan_montage(items, s, Options(mode="montage", length=24, preset="highlights", slow_motion=False))
    assert not any(c.speed < 1 and not c.speed_to for c in asked.clips)


def test_footage_filmed_at_60_slows_to_half_speed():
    a = lively("01.mp4", 30)
    a.media = a.media.model_copy(update={"fps": 60})
    plan = plan_montage([a], song(), Options(mode="montage", length=12, slow_motion=True))
    assert {c.speed for c in plan.clips if c.speed < 1} == {0.5}


def test_shaky_shots_are_steadied():
    a = video("01.mp4", 30)
    for f in a.frames:
        f.motion = 14  # a hand-held camera, not quite shaking
    plan = plan_montage([a], song(), Options(mode="montage", length=12))
    assert all(c.steady for c in plan.clips) and any("steadied" in n for n in plan.notes)
    assert not any(c.steady for c in plan_montage([a], song(), Options(mode="montage", length=12, steady=False)).clips)


def test_the_crop_follows_a_moving_face():
    frames = [FrameInfo(t, (0.2 + 0.1 * t, 0.4), 120, 300) for t in np.arange(0.25, 6, 0.5)]
    path = sp.track(frames, 1, 4)
    assert len(path) >= 6 and path[0][1] < path[-1][1]
    still = [FrameInfo(t, (0.5, 0.4), 120, 300) for t in np.arange(0.25, 6, 0.5)]
    assert sp.track(still, 1, 4) == []
    expr = render.path_expr([(0, 10), (1, 50)], 0, 40)
    assert expr.startswith("clip(") and ",0.0,40.0)" in expr


# ---- requests

@pytest.mark.parametrize("text, field, want", [
    ("add slow motion", "slow_motion", True), ("no slow mo please", "slow_motion", False),
    ("speed ramps on the drops", "speed_ramps", True), ("without speed ramps", "speed_ramps", False),
    ("end on a freeze frame", "freeze_end", True),
    ("play it at 1.5x speed", "speed", 1.5), ("speed it up", "speed", 1.25), ("back to normal speed", "speed", 1.0),
    ("word by word captions", "caption_style", "pop"), ("one word at a time", "caption_style", "word"),
    ("tiktok style captions", "caption_style", "pop"), ("plain captions", "caption_style", "line"),
    ("add whoosh sound effects", "sound_effects", True), ("no sound effects", "sound_effects", False),
    ("remove the background noise", "clean_sound", True), ("clean up the audio", "clean_sound", True),
    ("stabilise the shaky clips", "steady", True), ("don't stabilize", "steady", False),
])
def test_reads_speed_caption_and_sound_requests(text, field, want):
    assert getattr(rules_request(text), field) == want


def test_aspect_ratios_are_not_read_as_speeds():
    assert rules_request("9x16 reel").speed is None and rules_request("2x zoom").speed is None


def test_what_does_not_suit_the_kind_of_video_is_said():
    r = fit(rules_request("slow motion and sound effects"), "talking")
    assert r.slow_motion is None and r.sound_effects is None
    assert any("slow motion" in u for u in r.unsupported) and any("sound effects" in u for u in r.unsupported)
    m = fit(rules_request("speed it up, pop captions"), "montage")
    assert m.speed is None and m.pace == "fast" and m.caption_style is None
    o = apply(fit(rules_request("slow motion, whooshes, steady"), "montage"), Options(mode="montage"))
    assert (o.slow_motion, o.sound_effects, o.steady) == (True, True, True)
    text = describe(fit(rules_request("play it at 1.5x, clean up the audio, freeze frame at the end"), "talking"), "talking")[0]
    assert "1.5× speed" in text and "background noise" in text and "freeze frame" in text


def test_a_talking_video_can_play_faster_and_freeze_at_the_end():
    plan = EditPlan(width=320, height=180, fps=30, clips=[Clip(id="c1", source="v", start=0, end=4),
                                                          Clip(id="c2", source="v", start=4, end=8)])
    finish(plan, rules_request("play at 2x speed and end on a freeze frame"))
    assert [c.speed for c in plan.clips] == [2, 2] and plan.clips[-1].hold == sp.FREEZE


# ---- changes

def test_slow_motion_and_ramps_on_named_shots_keep_the_beat(montage):
    plan, ctx = montage
    ctx.items = [lively(a.source, a.media.duration) for a in ctx.items]
    out = change(plan, ctx, "make shot 2 slow motion")
    assert out.done == ["put shot 2 in slow motion"] and out.plan.clips[1].speed == 0.6 and beat_cuts(out.plan)
    out = change(out.plan, ctx, "speed ramp on shot 3")
    assert out.plan.clips[2].speed_to and beat_cuts(out.plan)
    out = change(out.plan, ctx, "normal speed for shot 2")
    assert out.plan.clips[1].speed == 1 and out.plan.clips[2].speed_to and beat_cuts(out.plan)
    out = change(out.plan, ctx, "no speed ramps")
    assert not any(c.speed_to for c in out.plan.clips) and out.done == ["took the speed ramps out"]
    out = change(out.plan, ctx, "add slow motion")
    assert any(c.speed < 1 for c in out.plan.clips) and out.done[0].startswith("added slow motion to shot")
    assert out.options.slow_motion is True
    out = change(out.plan, ctx, "freeze the last shot")
    assert out.plan.clips[-1].hold == sp.FREEZE
    out = change(out.plan, ctx, "add sound effects and stabilise shot 1")
    assert out.plan.sound_effects and out.plan.clips[0].steady


def test_shortening_a_slow_shot_counts_its_length_in_the_video(montage):
    plan, ctx = montage
    ctx.items = [lively(a.source, a.media.duration) for a in ctx.items]
    out = change(plan, ctx, "slow motion on shot 2")
    before = out.plan.clips[1].seconds()
    out = change(out.plan, ctx, "make shot 2 longer")
    assert out.plan.clips[1].seconds() > before and out.plan.clips[1].speed == 0.6 and beat_cuts(out.plan)


def test_talking_video_speed_and_caption_style_can_be_changed():
    plan, ctx = talking()
    out = change(plan, ctx, "play it at 1.5x and use pop captions")
    assert {c.speed for c in out.plan.clips} == {1.5} and out.plan.caption_style == "pop"
    assert "made it play at 1.5× speed" in out.done
    out = change(out.plan, ctx, "make shot 1 slow motion")
    assert out.plan is None and any("voice" in x for x in out.not_done)


# ---- captions and sound

def test_pop_captions_show_a_few_words_at_a_time_in_capitals():
    words = [Word(text=w, start=i * 0.3, end=i * 0.3 + 0.25) for i, w in enumerate("this is how pop captions look".split())]
    plan = EditPlan(width=1080, height=1920, fps=30, clips=[Clip(id="c", source="v", start=0, end=3)],
                    captions=[Caption(id="t", source="v", words=words)], caption_style="pop")
    lines = render.caption_lines(plan)
    shown = [l[2].split("}", 1)[1].replace("{\\1c&H4DD2FF&}", "").replace("{\\1c&HFFFFFF&}", "") for l in lines]
    assert len(lines) == 6 and "THIS" in shown[0] and "HOW" in shown[0] and "POP" not in shown[0]
    assert "POP CAPTIONS" in shown[3] and "LOOK" not in shown[3]  # at most 16 letters in a group
    assert r"\fscx72" in lines[0][2] and r"\fscx72" not in lines[1][2]  # a group pops in once, on its first word
    one = render.caption_lines(plan.model_copy(update={"caption_style": "word"}))
    assert all(len(l[2].split("}", 1)[1].replace("{\\1c&HFFFFFF&}", "").split()) == 1 for l in one)


def test_sound_effects_land_on_moving_transitions_ramps_and_beat_zooms():
    clips = [Clip(id="a", source="v", start=0, end=2), Clip(id="b", source="v", start=2, end=4, transition="whip"),
             Clip(id="c", source="v", start=4, end=6, transition="dissolve", punches=[0.5]),
             Clip(id="d", source="v", start=6, end=8.6, speed=2, speed_to=0.6)]
    plan = EditPlan(width=320, height=180, fps=30, clips=clips, sound_effects=True)
    assert render.effect_moments(plan, clips) == [(2.0, "whoosh"), (4.5, "hit"), (6.0, "whoosh")]
    w = render.whoosh()
    assert np.argmax(np.abs(w)) / render.AUDIO_RATE == pytest.approx(0.38, abs=0.06)


def test_a_talking_video_can_have_a_song_that_dips_under_the_voice(client, clip, tmp_path):
    song_file = tmp_path / "song.mp3"
    ffmpeg.run(["-f", "lavfi", "-i", "sine=f=440:d=10", song_file])
    with open(clip, "rb") as v, open(song_file, "rb") as m:
        r = client.post("/api/projects", files={"file": ("me.mp4", v), "music": ("song.mp3", m)},
                        data={"options": json.dumps({"mode": "talking", "aspect": "16:9"})})
    assert r.status_code == 201, r.text
    id = r.json()["id"]
    p = wait(client, id)
    assert p["status"] == "ready", p["error"]
    assert p["name"] == "me" and [f["kind"] for f in p["files"]] == ["video", "music"]
    plan = db.plan(id)["plan"]
    assert plan["music"]["volume"] == 0.35 and plan["duck"] and plan["clean_sound"]
    assert media.probe(config.PROJECTS / id / "result.mp4").has_audio
    r = client.post(f"/api/projects/{id}/revise", json={"request": "remove the music"})
    assert r.status_code == 202
    assert wait(client, id)["status"] == "ready" and db.plan(id)["plan"]["music"] is None
