"""Phase 2: montages from several videos and photos, cut to the beat of a song."""
import json
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config, ffmpeg, media
from app.ai.base import Analysis
from app.ai.montage import Song, plan_montage, share, shot_lengths
from app.media import FrameInfo
from app.schema import Clip, EditPlan, Media, Music, Options
from app.validate import PlanError, validate_plan

FPS = 30


def video(name, seconds, brightness=120, motion=5, scenes=()):
    frames = [FrameInfo(t, None, brightness, 300, motion) for t in np.arange(0.25, seconds, 0.5)]
    return Analysis(source=name, media=Media(duration=seconds, width=1920, height=1080, fps=30, has_audio=True),
                    frames=frames, scenes=list(scenes))


def photo(name):
    return Analysis(source=name, media=Media(kind="photo", duration=0, width=1200, height=1600, fps=0, has_audio=False),
                    frames=[FrameInfo(0, (0.5, 0.3), 130, 300)])


def song(bpm=120, seconds=60, first=0.3):
    beats = list(np.round(np.arange(first, seconds, 60 / bpm), 3))
    return Song("music.mp3", Media(kind="music", duration=seconds, width=0, height=0, fps=0, has_audio=True), beats)


def media_of(items, s=None):
    return {a.source: a.media for a in items} | ({s.source: s.media} if s else {})


def test_cuts_land_on_beats():
    s = song()
    frames, start = shot_lengths(20, "normal", s, FPS)
    assert start == s.beats[0]
    cuts = np.cumsum(frames) / FPS + start
    beats = np.array(s.beats)
    assert all(np.abs(beats - c).min() <= 0.5 / FPS + 1e-6 for c in cuts)
    assert frames[0] == frames[-1] == 2 * frames[1]  # calm opening and ending
    assert 19 <= sum(frames) / FPS <= 23


def test_pace_changes_shot_length():
    fast, _ = shot_lengths(30, "fast", song(), FPS)
    relaxed, _ = shot_lengths(30, "relaxed", song(), FPS)
    assert np.median(fast) < np.median(relaxed)
    none, start = shot_lengths(30, "normal", None, FPS)
    assert start == 0 and abs(sum(none) / FPS - 30) < 2.5


def test_every_photo_gets_a_shot_and_videos_share_the_rest():
    items = [video("a.mp4", 40), photo("p1.jpg"), video("b.mp4", 10), photo("p2.jpg")]
    counts = share(items, 12)
    assert counts[1] == counts[3] == 1 and sum(counts) == 12 and counts[0] > counts[2] >= 1
    crowded = share([video("a.mp4", 40)] + [photo(f"p{i}.jpg") for i in range(20)], 8)
    assert crowded[0] >= 1 and sum(crowded) == 8


def test_montage_plan_is_valid_and_keeps_the_given_order():
    items = [video("01.mp4", 30, scenes=[12]), photo("02.jpg"), video("03.mp4", 20)]
    s = song()
    plan = plan_montage(items, s, Options(mode="montage", length=24, aspect="9:16"))
    validate_plan(plan, media_of(items, s))
    order = [c.source for c in plan.clips]
    assert order == sorted(order) and set(order) == {"01.mp4", "02.jpg", "03.mp4"}
    assert (plan.width, plan.height) == (1080, 1920) and plan.music.start == s.beats[0]
    assert plan.clips[0].fade_in and plan.clips[-1].fade_out
    assert all(c.volume == 0.25 for c in plan.clips)
    for a in plan.clips:  # shots from one video never overlap
        for b in plan.clips:
            if a is not b and a.source == b.source and a.source.endswith(".mp4"):
                assert a.end <= b.start or b.end <= a.start
    assert 22 <= sum(c.end - c.start for c in plan.clips) <= 28


def test_poor_footage_is_left_out_when_there_is_better():
    items = [video("good.mp4", 30), video("dark.mp4", 30, brightness=12), video("shaky.mp4", 30, motion=120)]
    plan = plan_montage(items, None, Options(mode="montage", length=20))
    assert {c.source for c in plan.clips} == {"good.mp4"}
    assert any("left out" in n for n in plan.notes) and any("No music" in n for n in plan.notes)
    alone = plan_montage([video("dark.mp4", 30, brightness=12)], None, Options(mode="montage", length=10))
    assert alone.clips  # something is better than nothing


def test_plain_photos_are_kept_but_black_ones_are_not():
    smooth = photo("sky.jpg")
    smooth.frames[0].sharpness = 0.5  # no fine detail at all
    black = photo("black.jpg")
    black.frames[0].brightness = 5
    plan = plan_montage([video("a.mp4", 20), smooth, black], None, Options(mode="montage", length=12))
    assert {c.source for c in plan.clips} == {"a.mp4", "sky.jpg"}


def test_short_footage_gives_a_shorter_video():
    plan = plan_montage([video("a.mp4", 6)], None, Options(mode="montage", length=60))
    assert sum(c.end - c.start for c in plan.clips) < 7 and any("all the good footage" in n for n in plan.notes)


def test_validation_of_photos_and_music():
    m = {"v.mp4": Media(duration=10, width=640, height=360, fps=30, has_audio=True),
         "p.jpg": Media(kind="photo", duration=0, width=800, height=600, fps=0, has_audio=False),
         "music.mp3": Media(kind="music", duration=30, width=0, height=0, fps=0, has_audio=True)}
    ok = EditPlan(width=640, height=360, fps=30, clips=[Clip(id="a", source="p.jpg", start=0, end=3)],
                  music=Music(source="music.mp3"))
    validate_plan(ok, m)
    for clip, music in [(Clip(id="a", source="p.jpg", start=0, end=60), None),
                        (Clip(id="a", source="music.mp3", start=0, end=3), None),
                        (Clip(id="a", source="v.mp4", start=0, end=3), Music(source="v.mp4")),
                        (Clip(id="a", source="v.mp4", start=0, end=3), Music(source="music.mp3", start=40))]:
        with pytest.raises(PlanError):
            validate_plan(EditPlan(width=640, height=360, fps=30, clips=[clip], music=music), m)


# Through the server, with real files.

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "editor.db")
    from app import pipeline
    from app.ai import RulesProvider
    from app.main import app
    monkeypatch.setattr(pipeline, "choose_provider", RulesProvider)
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    d = tmp_path_factory.mktemp("montage")
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=6", "-f", "lavfi", "-i", "sine=f=300:d=6",
                "-c:v", "libx264", "-c:a", "aac", d / "clip.mp4"])
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=360x640:r=30:d=5", "-c:v", "libx264", d / "portrait.mov"])
    ffmpeg.run(["-f", "lavfi", "-i", "gradients=s=800x600", "-frames:v", 1, "-update", 1, d / "photo.png"])
    beat = "0.8*sin(2*PI*55*t)*exp(-12*mod(t,0.5))"
    ffmpeg.run(["-f", "lavfi", "-i", f"aevalsrc='{beat}':s=44100:d=20", "-c:a", "libmp3lame", d / "song.mp3"])
    return d


def wait(client, id):
    for _ in range(1200):
        p = client.get(f"/api/projects/{id}").json()
        if p["status"] != "working":
            return p
        time.sleep(0.1)
    raise AssertionError("timed out")


def send(client, paths, music=None, **options):
    up = [("files", (p.name, open(p, "rb"))) for p in paths]
    if music:
        up.append(("music", (music.name, open(music, "rb"))))
    try:
        return client.post("/api/projects", files=up,
                           data={"options": json.dumps({"mode": "montage", "length": 8, **options})})
    finally:
        for _, (_, f) in up:
            f.close()


def test_montage_from_upload_to_video(client, files):
    r = send(client, [files / "clip.mp4", files / "photo.png", files / "portrait.mov"], files / "song.mp3", aspect="1:1", length=12)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["name"] == "clip + 2 more" and [f["kind"] for f in p["files"]] == ["video", "photo", "video", "music"]
    p = wait(client, p["id"])
    assert p["status"] == "ready", p["error"]
    assert p["footage"] == pytest.approx(11, abs=0.2)
    out = media.probe(config.PROJECTS / p["id"] / "result.mp4")
    assert (out.width, out.height) == (1080, 1080) and out.has_audio and 8 < out.duration < 13
    plan = client.get(f"/api/projects/{p['id']}/plan").json()["plan"]
    assert plan["music"]["source"] == "music.mp3" and len(plan["music"]["beats"]) > 20
    assert {c["source"] for c in plan["clips"]} == {"01.mp4", "02.jpg", "03.mov"}

    # Reorder and drop a shot, as the editor page does.
    plan["clips"] = plan["clips"][::-1]
    plan["clips"][0]["enabled"] = False
    assert client.put(f"/api/projects/{p['id']}/plan", json=plan).status_code == 202
    assert wait(client, p["id"])["rendered"] == 2

    assert client.get(f"/api/projects/{p['id']}/files/02.jpg").status_code == 200
    assert client.get(f"/api/projects/{p['id']}/thumb/01.mp4?t=1.5").headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/projects/{p['id']}/thumb/02.jpg?t=2").status_code == 200
    for bad in ("..%2Feditor.db", "result.mp4", "nothing.mp4"):
        assert client.get(f"/api/projects/{p['id']}/files/{bad}").status_code == 404


def test_montage_without_music_keeps_the_clips_sound(client, files):
    p = wait(client, send(client, [files / "clip.mp4"]).json()["id"])
    assert p["status"] == "ready", p["error"]
    plan = client.get(f"/api/projects/{p['id']}/plan").json()["plan"]
    assert plan["music"] is None and all(c["volume"] == 1 for c in plan["clips"])


def test_montage_uploads_are_checked(client, files, tmp_path):
    assert send(client, []).status_code == 422
    notes = tmp_path / "notes.txt"
    notes.write_text("hello")
    assert send(client, [notes]).status_code == 415
    assert send(client, [files / "clip.mp4"], music=files / "photo.png").status_code == 415
    fake = tmp_path / "fake.jpg"
    fake.write_bytes(b"not a picture" * 50)
    r = send(client, [fake])
    assert r.status_code == 415 and "fake.jpg" in r.json()["detail"]
    assert not any((config.PROJECTS).iterdir())  # nothing half made is left behind
