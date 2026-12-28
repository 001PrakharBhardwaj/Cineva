"""Transitions between shots and zooms on the beat."""
import numpy as np
import pytest

from app import ffmpeg, media
from app.ai.montage import plan_montage
from app.ai.request import fit, rules_request
from app.ai.revise import read_change, revise
from app.ai.transitions import choose, dress
from app.render import render
from app.schema import Clip, EditPlan, Options
from app.validate import validate_plan
from tests.test_montage import photo, song, video
from tests.test_revise import NAMES, montage  # noqa: F401  (fixture)


@pytest.mark.parametrize("text, style", [
    ("smooth transitions", "smooth"), ("use crossfades between shots", "smooth"), ("dissolve between clips", "smooth"),
    ("no transitions, just hard cuts", "none"), ("only cuts", "none"), ("zoom transitions", "zoom"),
    ("whip transitions please", "whip"), ("slide transitions", "slide"), ("fade to black between shots", "fade_black"),
    ("add some cool transitions", "dynamic"), ("30 seconds, cinematic", None), ("fade out at the end", None),
])
def test_reads_transitions(text, style):
    assert rules_request(text).transitions == style


def test_zoom_words_do_not_mix_up():
    r = rules_request("zoom transitions and zoom on the beat")
    assert r.transitions == "zoom" and r.beat_zooms and r.zooms is None
    assert rules_request("no zoom transitions").zooms is None
    assert rules_request("no zooms").zooms is False
    assert rules_request("no beat zooms").beat_zooms is False
    assert rules_request("no zooms on the beat").beat_zooms is False
    assert rules_request("don't zoom on the beat").beat_zooms is False
    assert rules_request("don't zoom on the beat").zooms is None
    assert "zooms on the beat in a talking video (it has no music)" in fit(rules_request("beat zooms"), "talking").unsupported
    assert rules_request("glitch transitions").transitions == "glitch"
    assert rules_request("cube transitions").unsupported


def test_planner_chooses_from_the_pace():
    assert choose(Options(mode="montage", pace="relaxed"), "montage", True) == ("smooth", False)
    assert choose(Options(mode="montage", pace="fast"), "montage", True) == ("dynamic", True)
    assert choose(Options(mode="montage", pace="fast"), "montage", False) == ("dynamic", False)
    assert choose(Options(mode="montage", shot_seconds=3.5), "montage", True) == ("smooth", False)  # a calm reference
    assert choose(Options(), "talking", False) == ("none", False)
    assert choose(Options(mode="montage", transitions="whip", beat_zooms=False), "montage", True) == ("whip", False)


def planned(pace="normal", style="dynamic", zooms=True, items=None):
    items = items or [video("a.mp4", 30), video("b.mp4", 30), photo("p.jpg")]
    s = song()
    plan = plan_montage(items, s, Options(mode="montage", length=24, pace=pace))
    plan.transitions, plan.beat_zooms = style, zooms
    found = {a.source: a.media for a in items} | {s.source: s.media}
    return dress(plan, found), found


def test_dynamic_mixes_cuts_and_moving_transitions():
    plan, found = planned()
    on = [c for c in plan.clips if c.enabled]
    kinds = [c.transition for c in on[1:]]
    assert on[0].transition == "cut" and "cut" in kinds and set(kinds) & {"zoom", "whip", "slide"}
    for prev, c in zip(on, on[1:]):
        if "p.jpg" in (prev.source, c.source):
            assert c.transition == "dissolve"
        if c.transition != "cut":
            assert c.transition_seconds <= 0.4 * min(prev.end - prev.start, c.end - c.start) + 1e-9
    validate_plan(plan, found)


def test_beat_zooms_land_on_strong_beats_inside_shots():
    plan, _ = planned()
    beats = np.array(plan.music.beats) - plan.music.start
    at, hits = 0.0, 0
    for c in [c for c in plan.clips if c.enabled]:
        for t in c.punches:
            assert (0.2 <= t or (t == 0 and c.transition == "cut")) and t <= c.end - c.start - 0.3
            assert np.min(np.abs(beats - (at + t))) < 0.01  # on a beat of the song
            hits += 1
        at += c.end - c.start
    assert hits > 0
    plan.beat_zooms = False
    assert not any(c.punches for c in dress(plan, {}).clips)


def test_no_transitions_and_smooth():
    plan, _ = planned(style="none", zooms=False)
    assert all(c.transition == "cut" and not c.punches for c in plan.clips)
    plan, _ = planned(pace="relaxed", style="smooth")
    assert all(c.transition == "dissolve" for c in plan.clips if c.enabled and c is not plan.clips[0])


def test_change_requests_set_transitions(montage):
    plan, ctx = montage
    out = revise(plan, read_change("smooth transitions", NAMES), ctx)
    assert out.plan.transitions == "smooth" and out.done == ["used smooth dissolves"]
    assert all(c.transition == "dissolve" for c in out.plan.clips[1:] if c.enabled)
    moved = revise(out.plan, read_change("move shot 4 to the start", NAMES), ctx).plan
    assert moved.clips[0].transition == "cut" and moved.clips[1].transition == "dissolve"  # they follow the shots
    validate_plan(moved, ctx.media)
    cuts = revise(out.plan, read_change("no transitions", NAMES), ctx).plan
    assert all(c.transition == "cut" for c in cuts.clips)
    beat = revise(plan, read_change("zoom on the beat", NAMES), ctx)
    assert beat.plan.beat_zooms and any(c.punches for c in beat.plan.clips)


def test_transitions_keep_the_length_and_render(tmp_path):
    for name, src in [("a.mp4", "testsrc2"), ("b.mp4", "smptebars")]:
        ffmpeg.run(["-f", "lavfi", "-i", f"{src}=s=320x180:r=30:d=4", "-f", "lavfi", "-i", "sine=f=300:d=4",
                    "-c:v", "libx264", "-c:a", "aac", tmp_path / name])
    found = {f: media.probe(tmp_path / f) for f in ("a.mp4", "b.mp4")}
    clips = [Clip(id="c1", source="a.mp4", start=0, end=1.5, punches=[0.6]),
             Clip(id="c2", source="b.mp4", start=0.0, end=1.5, transition="dissolve", transition_seconds=0.5),
             Clip(id="c3", source="a.mp4", start=2, end=3.5, transition="whip", transition_seconds=0.3),
             Clip(id="c4", source="b.mp4", start=2, end=3.0)]  # a cut after a transition
    plan = EditPlan(width=180, height=320, fps=30, clips=clips, show_captions=False)
    validate_plan(plan, found)
    render(plan, tmp_path, found, tmp_path / "out.mp4")
    out = media.probe(tmp_path / "out.mp4")
    assert abs(out.duration - 5.5) < 0.05 and out.has_audio
    plan.clips[1].transition_seconds = 1.0  # longer than half a shot
    with pytest.raises(ValueError):
        validate_plan(plan, found)


def test_fast_cuts_faster_than_normal():
    from app.ai.montage import shot_lengths
    fast, _ = shot_lengths(20, "fast", song(bpm=120), 30)
    normal, _ = shot_lengths(20, "normal", song(bpm=120), 30)
    assert np.median(fast) == 30 and np.median(normal) == 60  # 2 beats against 4, at half a second a beat


def test_fast_edits_punch_in_on_the_cut():
    plan, _ = planned(pace="fast")
    on = [c for c in plan.clips if c.enabled]
    assert any(c.punches[:1] == [0.0] and c.transition == "cut" for c in on[1:])
    assert not on[0].punches or on[0].punches[0] >= 0.2  # never on the opening fade
