"""Cinematic edits: cuts by the song's energy, bursts of quick shots, black before the drop, widescreen bars."""
import numpy as np

from app import ffmpeg, media
from app.ai import cinematic as cine
from app.ai.montage import Song, best_window, plan_montage, sharp_range
from app.ai.request import apply, fit, rules_request
from app.ai.revise import read_change, revise
from app.render import pic_size, render
from app.schema import Clip, EditPlan, Options
from app.validate import validate_plan
from tests.test_montage import song, video
from tests.test_revise import NAMES, montage  # noqa: F401  (fixture)

PERIOD = 0.5


def shape(n=120):
    """A song that is calm for 40 beats, builds for 20, drops hard at beat 60 and stays loud, hitting on every 8th."""
    beats = [round(i * PERIOD, 3) for i in range(n)]
    energy = [0.15] * 40 + list(np.linspace(0.3, 0.55, 20)) + [0.95] * (n - 60)
    hits = [0.9 if i % 8 == 7 else 0.3 for i in range(n)]
    return beats, [round(float(x), 3) for x in energy], hits


def test_cuts_follow_the_energy_and_go_black_before_the_drop():
    beats, energy, hits = shape()
    frames, start, bursts, black = cine.plan_cuts(beats, energy, hits, 24.0, 60.0, 30)
    cuts = start + np.cumsum([0, *frames]) / 30
    drop = beats[60]
    assert any(abs(c - drop) < 0.02 for c in cuts)  # the drop comes in on a new shot
    assert black and abs(black[1] - (drop - start)) < 0.01 and black[1] - black[0] <= 0.61
    lengths = np.diff(cuts)
    before = lengths[cuts[:-1] < drop - 3]
    after = lengths[cuts[:-1] >= drop]
    assert before.mean() > after.mean()  # calm before, quicker after
    assert bursts and all(cuts[k] >= beats[38] for k, _ in bursts)  # never in the calm part
    assert abs(sum(frames) / 30 - 24) < 2.5
    for t in cuts:
        assert min(abs(t - b) for b in beats) < 0.02  # every cut is on a beat


def test_a_flat_song_has_no_drop():
    beats = [round(i * PERIOD, 3) for i in range(100)]
    frames, start, bursts, black = cine.plan_cuts(beats, [0.5] * 100, [0.3] * 100, 20.0, 50.0, 30)
    assert black is None and not bursts and start == 0.0 and sum(frames) > 0


def cinematic_plan(**more):
    items, s = [video("a.mp4", 40), video("b.mp4", 40), video("c.mp4", 40)], song()
    beats, energy, hits = shape(len(s.beats))
    s = Song(s.source, s.media, s.beats, energy=energy[:len(s.beats)], hits=hits[:len(s.beats)])
    o = Options(mode="montage", preset="cinematic", length=24, **more)
    return plan_montage(items, s, o), {a.source: a.media for a in items} | {s.source: s.media}, items


def test_bursts_keep_every_later_cut_in_place():
    plan, found, items = cinematic_plan()
    validate_plan(plan, found)
    on = [c for c in plan.clips if c.enabled]
    quick = [c for c in on if c.seconds() < 0.2]
    assert len(quick) >= 3 and any("burst" in n for n in plan.notes)
    assert len({c.id for c in on}) == len(on)
    plain, _, _ = cinematic_plan(energy_cuts=False)
    assert not [c for c in plain.clips if c.seconds() < 0.2] and not plain.blackouts


def test_add_bursts_on_a_short_shot_uses_the_shot_itself():
    items = {a.source: a for a in [video("a.mp4", 30), video("b.mp4", 30)]}
    clips = [Clip(id="c1", source="a.mp4", start=2, end=3), Clip(id="c2", source="b.mp4", start=5, end=5.5)]
    before = sum(c.seconds() for c in clips)
    made = cine.add_bursts(clips, [(1, 0.5)], items, 30, sharp_range(list(items.values())), best_window)
    assert made == 1 and len(clips) >= 4 and abs(sum(c.seconds() for c in clips) - before) < 0.05


def test_reads_cinematic_requests():
    r = fit(rules_request("make a cinematic edit"), "montage")
    o = apply(r, Options(mode="montage"))
    assert o.preset == "cinematic" and o.letterbox and o.energy_cuts and r.look == "teal_night"
    assert rules_request("add black bars").letterbox is True
    assert rules_request("no bars").letterbox is False
    assert rules_request("quick bursts and black before the drop").energy_cuts is True
    assert rules_request("30 seconds, cinematic").look == "cinematic"  # a look, not the kind of video


def test_widescreen_bars_render(tmp_path):
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=4", "-c:v", "libx264", tmp_path / "a.mp4"])
    found = {"a.mp4": media.probe(tmp_path / "a.mp4")}
    plan = EditPlan(width=180, height=320, fps=30, clips=[Clip(id="c1", source="a.mp4", start=0, end=3)],
                    show_captions=False, letterbox=True, blackouts=[(1.0, 1.5)], look="teal_night")
    assert pic_size(plan) == (180, 74)
    render(plan, tmp_path, found, tmp_path / "out.mp4")
    out = media.probe(tmp_path / "out.mp4")
    assert (out.width, out.height) == (180, 320)
    ffmpeg.run(["-ss", 0.5, "-i", tmp_path / "out.mp4", "-frames:v", 1, "-f", "rawvideo", "-pix_fmt", "gray", tmp_path / "f.raw"])
    img = np.fromfile(tmp_path / "f.raw", np.uint8).reshape(320, 180)
    assert img[:100].mean() < 20 and img[-100:].mean() < 20 and img[140:180].mean() > 40  # bars, picture between
    ffmpeg.run(["-ss", 1.2, "-i", tmp_path / "out.mp4", "-frames:v", 1, "-f", "rawvideo", "-pix_fmt", "gray", tmp_path / "g.raw"])
    assert np.fromfile(tmp_path / "g.raw", np.uint8).mean() < 25  # the black before the drop


def test_change_requests_add_bars(montage):
    plan, ctx = montage
    out = revise(plan, read_change("add widescreen bars", NAMES), ctx)
    assert out.plan.letterbox and out.done == ["added widescreen bars"]
    assert not revise(out.plan, read_change("remove the black bars", NAMES), ctx).plan.letterbox
