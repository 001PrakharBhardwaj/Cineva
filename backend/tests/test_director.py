"""The effects director: effects placed by the song's structure, and shots played backwards."""
import numpy as np
import pytest

from app import ffmpeg, media
from app.ai.director import direct
from app.ai.request import fit, rules_request
from app.ai.revise import read_change, revise
from app.ai.transitions import dress
from app.render import render
from app.schema import Clip, EditPlan, Music
from app.validate import validate_plan
from tests.test_revise import NAMES, montage  # noqa: F401  (fixture)

PERIOD = 0.5


def song_music(start=0.0) -> Music:
    """Calm for 16 beats, building, a drop at beat 24 (12 s), loud after, hitting hard on every 4th beat."""
    n = 80
    energy = [0.15] * 16 + list(np.linspace(0.3, 0.5, 8)) + [0.95] * (n - 24)
    hits = [0.95 if i % 4 == 3 else 0.3 for i in range(n)]
    return Music(source="song.mp3", start=start, beats=[i * PERIOD for i in range(n)], energy=energy, hits=hits)


def plan_of(intensity: str) -> EditPlan:
    clips = [Clip(id=f"c{i + 1}", source="a.mp4", start=i * 2.0, end=i * 2.0 + 2.0) for i in range(10)]
    return EditPlan(width=180, height=320, fps=30, clips=clips, music=song_music(), intensity=intensity,
                    show_captions=False)


def test_the_drop_gets_its_effects():
    p = plan_of("bold")
    notes = direct(p, p.clips)
    assert 12.0 in p.flashes and 12.0 in p.jolts and p.colour_from == 12.0
    assert not p.strobes and any("drop" in n for n in notes)
    assert p.leaks and all(t < 12 for t in p.leaks)  # light leaks only where the song is calm
    punches = [sum(1 for _ in c.punches) for c in p.clips]
    assert sum(punches) >= 3


def test_more_intensity_more_effects():
    counts = {}
    for level in ("subtle", "bold", "extreme"):
        p = plan_of(level)
        direct(p, p.clips)
        counts[level] = (len(p.jolts), sum(len(c.punches) for c in p.clips), len(p.strobes))
    assert counts["subtle"] <= counts["bold"] <= counts["extreme"]
    assert counts["extreme"][2] == 2 and counts["subtle"][2] == 0
    p = plan_of("subtle")
    direct(p, p.clips)
    assert p.colour_from is None and not p.leaks


def test_off_or_no_song_means_no_effects():
    p = plan_of("off")
    direct(p, p.clips)
    assert not (p.flashes or p.jolts or p.leaks or p.strobes) and p.colour_from is None
    p = plan_of("bold")
    p.music.energy = []
    direct(p, p.clips)
    assert not p.flashes


def test_effects_follow_the_shots_after_a_change():
    p = plan_of("bold")
    p.clips[0].enabled = False  # the video is shorter, but the song still starts where it did
    dress(p, {})
    assert p.colour_from == 12.0


@pytest.mark.parametrize("text, value", [("extreme effects", "extreme"), ("go crazy with the effects", None),
                                         ("insane effects", "extreme"), ("subtle effects", "subtle"),
                                         ("no effects", "off"), ("bold effects", "bold")])
def test_reads_intensity(text, value):
    if value:
        assert rules_request(text).intensity == value


def test_reads_glow_and_talking_videos_have_no_song_effects():
    assert rules_request("dreamy glow").glow is True
    assert rules_request("no glow").glow is False
    r = fit(rules_request("extreme effects"), "talking")
    assert r.intensity is None and r.unsupported


def test_change_requests_set_effects_and_play_backwards(montage):
    plan, ctx = montage
    out = revise(plan, read_change("play shot 2 backwards", NAMES), ctx)
    assert [c for c in out.plan.clips if c.enabled][1].reverse
    back = revise(out.plan, read_change("play shot 2 forwards", NAMES), ctx)
    assert not [c for c in back.plan.clips if c.enabled][1].reverse
    glow = revise(plan, read_change("add a glow", NAMES), ctx)
    assert glow.plan.glow and glow.done == ["added a soft glow"]


def test_effects_render(tmp_path):
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=12", "-f", "lavfi", "-i", "sine=f=300:d=12",
                "-c:v", "libx264", "-c:a", "aac", tmp_path / "a.mp4"])
    ffmpeg.run(["-f", "lavfi", "-i", "sine=f=500:d=40", "-c:a", "libmp3lame", tmp_path / "song.mp3"])
    found = {"a.mp4": media.probe(tmp_path / "a.mp4"), "song.mp3": media.probe_music(tmp_path / "song.mp3")}
    clips = [Clip(id=f"c{i + 1}", source="a.mp4", start=i * 2.0, end=i * 2.0 + 2.0, reverse=i == 1) for i in range(5)]
    p = EditPlan(width=180, height=320, fps=30, clips=clips, music=song_music(start=6.0), intensity="extreme",
                 glow=True, show_captions=False)
    dress(p, found)
    assert p.colour_from == 6.0 and p.strobes and p.leaks
    validate_plan(p, found)
    render(p, tmp_path, found, tmp_path / "out.mp4")
    assert abs(media.probe(tmp_path / "out.mp4").duration - 10) < 0.1
    ffmpeg.run(["-ss", 4.0, "-i", tmp_path / "out.mp4", "-frames:v", 1, "-f", "rawvideo", "-pix_fmt", "rgb24", tmp_path / "f.raw"])
    img = np.fromfile(tmp_path / "f.raw", np.uint8).reshape(320, 180, 3).astype(int)
    assert np.abs(img[..., 0] - img[..., 2]).mean() < 12  # black and white before the drop
