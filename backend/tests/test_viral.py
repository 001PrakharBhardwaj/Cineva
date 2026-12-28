"""The viral reel edit: camera shake on the beat, white flashes, glitches, film and tape looks, velocity ramps."""
import pytest

from app import ffmpeg, media
from app.ai import presets
from app.ai.montage import plan_montage
from app.ai.request import apply, fit, rules_request
from app.ai.revise import read_change, revise
from app.ai.transitions import dress
from app.pipeline import finished
from app.render import LOOKS, beat_effects, effect_moments, render
from app.schema import Clip, EditPlan, Options
from app.validate import validate_plan
from tests.test_montage import song, video
from tests.test_revise import NAMES, montage  # noqa: F401  (fixture)


@pytest.mark.parametrize("text, preset", [("make a viral reel", "viral"), ("an instagram edit of our trip", "viral"),
                                          ("velocity edit", "viral"), ("trending reel please", "viral"),
                                          ("a reel of my trip", "travel")])
def test_viral_requests_pick_the_preset(text, preset):
    assert rules_request(text).preset == preset


@pytest.mark.parametrize("text, field, value", [
    ("add camera shake", "shake", True), ("shake on the beat", "shake", True), ("no camera shake", "shake", False),
    ("flash transitions", "transitions", "flash"), ("glitch effects between shots", "transitions", "glitch"),
    ("viral transitions", "transitions", "viral"), ("vintage film grain", "look", "film"), ("vhs look", "look", "vhs"),
    ("teal and orange colours", "look", "teal_orange"), ("cinematic", "look", "cinematic")])
def test_reads_viral_words(text, field, value):
    assert getattr(rules_request(text), field) == value


def test_fixing_shake_still_means_steadying():
    r = rules_request("fix the camera shake")
    assert r.steady is True and r.shake is None


def test_shake_is_for_montages():
    r = fit(rules_request("add camera shake"), "talking")
    assert r.shake is None and any("camera shake" in u for u in r.unsupported)


def viral_plan():
    items, s = [video("a.mp4", 30), video("b.mp4", 30), video("c.mp4", 30)], song()
    r = fit(rules_request("make a viral reel"), "montage")
    o = apply(r, Options(mode="montage"))
    found = {a.source: a.media for a in items} | {s.source: s.media}
    plan = finished(plan_montage(items, s, o), r, o, found)
    return plan, found, o


def test_viral_preset_fills_the_whole_style():
    plan, found, o = viral_plan()
    assert o.preset == "viral" and o.length == 15 and o.pace == "fast"
    assert plan.transitions == "viral" and plan.shake and plan.beat_zooms and plan.sound_effects
    assert plan.look == "vivid"
    on = [c for c in plan.clips if c.enabled]
    kinds = {c.transition for c in on[1:]}
    assert {"flash", "glitch", "cut"} <= kinds
    assert sum(1 for c in on if c.speed_to) >= 2  # a velocity edit ramps every few shots
    validate_plan(plan, found)
    shakes, glitches = beat_effects(plan, on)
    assert shakes and glitches
    assert all(b - a >= 0.3 for a, b in zip(shakes, shakes[1:]))  # jolts never run into each other
    kinds = {k for _, k in effect_moments(plan, on)}
    assert {"glitch", "hit"} <= kinds


def test_viral_transitions_only_flash_and_glitch_on_the_beat_pattern():
    plan, _, _ = viral_plan()
    on = [c for c in plan.clips if c.enabled]
    for i, c in enumerate(on[1:], 1):
        want = "flash" if i % 4 == 0 else "glitch" if i % 4 == 2 else "cut"
        assert c.transition in (want, "cut")  # a shot too short for its transition gets a cut


def test_change_requests_add_and_remove_shake(montage):
    plan, ctx = montage
    out = revise(plan, read_change("add camera shake", NAMES), ctx)
    assert out.plan.shake and out.done == ["added camera shake on the beat"]
    off = revise(out.plan, read_change("no camera shake", NAMES), ctx)
    assert not off.plan.shake
    fl = revise(plan, read_change("flash transitions", NAMES), ctx)
    assert fl.plan.transitions == "flash" and any(c.transition == "flash" for c in fl.plan.clips)
    look = revise(plan, read_change("make it look vintage", NAMES), ctx)
    assert look.plan.look == "film"


def test_new_looks_are_known():
    assert {"film", "vhs", "teal_orange"} <= set(LOOKS)


def test_shake_flash_and_glitch_render(tmp_path):
    for name, src in [("a.mp4", "testsrc2"), ("b.mp4", "smptebars")]:
        ffmpeg.run(["-f", "lavfi", "-i", f"{src}=s=320x180:r=30:d=4", "-f", "lavfi", "-i", "sine=f=300:d=4",
                    "-c:v", "libx264", "-c:a", "aac", tmp_path / name])
    found = {f: media.probe(tmp_path / f) for f in ("a.mp4", "b.mp4")}
    clips = [Clip(id="c1", source="a.mp4", start=0, end=1.5, punches=[0.6]),
             Clip(id="c2", source="b.mp4", start=0.0, end=1.5, transition="flash", transition_seconds=0.3),
             Clip(id="c3", source="a.mp4", start=2, end=3.5, transition="glitch", transition_seconds=0.2),
             Clip(id="c4", source="b.mp4", start=2, end=3.0)]
    plan = EditPlan(width=180, height=320, fps=30, clips=clips, show_captions=False, shake=True, sound_effects=True,
                    look="film")
    validate_plan(plan, found)
    shakes, glitches = beat_effects(plan, clips)
    assert shakes == [0.6, 1.5, 4.5] and glitches  # the punch, the first cut, the third cut
    render(plan, tmp_path, found, tmp_path / "out.mp4")
    out = media.probe(tmp_path / "out.mp4")
    assert abs(out.duration - 5.5) < 0.05 and out.has_audio
    for look in ("vhs", "teal_orange"):
        plan.look = look
        render(plan, tmp_path, found, tmp_path / f"{look}.mp4")


def test_every_preset_still_fits_its_modes():
    assert presets.fits("viral", "montage") and presets.fits("viral", "talking")
    assert presets.choices("viral", "talking")["caption_style"] == "word"
