"""Phase 6: stopping work, exports, version history, privacy controls and reusing rendered pieces."""
import time

import pytest

from app import config, db, ffmpeg, media, pipeline, render
from tests.test_server import client, clip, upload, wait  # noqa: F401  (fixtures)


def ready(client, clip):
    id = upload(client, clip).json()["id"]
    assert wait(client, id)["status"] == "ready"
    return id


def test_stop_ends_ffmpeg_at_once(tmp_path):
    ffmpeg.should_stop = lambda: True
    try:
        t = time.perf_counter()
        with pytest.raises(ffmpeg.Stopped):
            ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=1920x1080:d=600", tmp_path / "long.mp4"])
        assert time.perf_counter() - t < 3
        ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=64x64:d=0.2", "-frames:v", 1, tmp_path / "thumb.jpg"], stoppable=False)
    finally:
        ffmpeg.should_stop = None


def test_stopping_a_change_keeps_the_last_video(client, clip, monkeypatch):
    id = ready(client, clip)

    def slow(plan, folder, all_media, out, progress, **kw):
        while True:  # stands in for a long render; progress stops it once Stop is pressed
            progress(0.5)
            time.sleep(0.05)

    monkeypatch.setattr(pipeline, "render", slow)
    assert client.post(f"/api/projects/{id}/stop").status_code == 409  # nothing running yet
    assert client.post(f"/api/projects/{id}/revise", json={"request": "warm look"}).status_code == 202
    time.sleep(0.3)
    assert client.post(f"/api/projects/{id}/stop").status_code == 202
    p = wait(client, id)
    assert p["status"] == "ready" and p["rendered"] == 1 and p["error"] is None
    assert db.plan(id)["number"] == 1  # the stopped version was forgotten
    assert p["reply"]["not_done"] == ["you stopped it, so nothing was changed"]


def test_stopping_a_new_video_can_be_tried_again(client, clip, monkeypatch):
    real = pipeline.analyse

    def stopped_while_analysing(src, *a, **kw):
        pipeline.stop(src.parent.name)  # the project's folder is named by its id
        return real(src, *a, **kw)

    monkeypatch.setattr(pipeline, "analyse", stopped_while_analysing)
    id = upload(client, clip).json()["id"]
    p = wait(client, id)
    assert p["status"] == "failed" and "Stopped" in p["error"]
    monkeypatch.setattr(pipeline, "analyse", real)
    assert client.post(f"/api/projects/{id}/retry").status_code == 202
    assert wait(client, id)["status"] == "ready"


def test_exports(client, clip):
    id = ready(client, clip)
    assert client.post(f"/api/projects/{id}/exports", json={"shape": "same", "quality": "standard"}).status_code == 422
    assert client.post(f"/api/projects/{id}/exports", json={"shape": "2:1"}).status_code == 422
    assert client.post(f"/api/projects/{id}/exports", json={"shape": "16:9", "quality": "small"}).status_code == 202
    p = wait(client, id)
    assert p["status"] == "ready" and p["rendered"] == 1
    files = client.get(f"/api/projects/{id}/exports").json()
    assert files == [{"file": "16x9-small.mp4", "shape": "16:9", "quality": "small", "bytes": files[0]["bytes"]}]
    m = media.probe(config.PROJECTS / id / "exports" / "16x9-small.mp4")
    assert (m.width, m.height) == (1280, 720)
    r = client.get(f"/api/projects/{id}/exports/16x9-small.mp4")
    assert r.status_code == 200 and "my%20clip-16x9-small.mp4" in r.headers["content-disposition"]
    assert client.get(f"/api/projects/{id}/exports/..%2Feditor.db").status_code == 404
    # A new version makes the exports out of date, so they are removed.
    assert client.post(f"/api/projects/{id}/revise", json={"request": "black and white"}).status_code == 202
    wait(client, id)
    assert client.get(f"/api/projects/{id}/exports").json() == []


def test_history_labels_and_rename(client, clip):
    id = ready(client, clip)
    client.post(f"/api/projects/{id}/revise", json={"request": "cool look"})
    wait(client, id)
    plan = client.get(f"/api/projects/{id}/plan?number=1").json()["plan"]
    assert client.put(f"/api/projects/{id}/plan?back_to=1", json=plan).status_code == 202
    wait(client, id)
    labels = [h["label"] for h in client.get(f"/api/projects/{id}/plan").json()["history"]]
    assert labels == ["Back to version 1", "gave it a cool look", "First edit"]
    assert client.patch(f"/api/projects/{id}", json={"name": "  Holiday   reel "}).json()["name"] == "Holiday reel"
    assert client.patch(f"/api/projects/{id}", json={"name": "   "}).status_code == 422


def test_delete_originals_keeps_the_finished_video(client, clip):
    id = ready(client, clip)
    folder = config.PROJECTS / id
    assert client.post(f"/api/projects/{id}/delete-originals").status_code == 200
    assert sorted(f.name for f in folder.iterdir()) == ["result.mp4"]
    p = client.get(f"/api/projects/{id}").json()
    assert p["originals_deleted"] == 1
    assert client.get(f"/api/projects/{id}/result.video").status_code == 200
    assert client.get(f"/api/projects/{id}/source.video").status_code == 404
    assert client.post(f"/api/projects/{id}/revise", json={"request": "warm"}).status_code == 409
    assert client.post(f"/api/projects/{id}/exports", json={"shape": "1:1"}).status_code == 409


def test_old_projects_are_deleted_when_asked(client, clip):
    id = ready(client, clip)
    s = client.get("/api/settings").json()
    assert s["keep_days"] == 0 and s["projects"][id] > 0 and s["total"] >= s["projects"][id]
    assert client.put("/api/settings", json={"keep_days": 12}).status_code == 422
    with db.connect() as c:
        c.execute("UPDATE projects SET created='2020-01-01T00:00:00Z' WHERE id=?", (id,))
    assert client.get(f"/api/projects/{id}").status_code == 200  # kept: no limit chosen
    assert client.put("/api/settings", json={"keep_days": 30}).json()["keep_days"] == 30
    assert client.get(f"/api/projects/{id}").status_code == 404 and not (config.PROJECTS / id).exists()


def test_delete_everything_needs_confirming(client, clip):
    ready(client, clip)
    assert client.delete("/api/projects").status_code == 422
    assert client.delete("/api/projects?confirm=all").status_code == 204
    assert client.get("/api/projects").json() == []


def test_unchanged_clips_are_not_rendered_again(client, clip, monkeypatch):
    id = ready(client, clip)
    made = []
    real = render.render_clip
    monkeypatch.setattr(render, "render_clip", lambda c, *a: (made.append(c.id), real(c, *a)))
    client.post(f"/api/projects/{id}/revise", json={"request": "vivid look and music louder"})
    assert wait(client, id)["rendered"] == 2 and made == []  # a colour change reuses every piece
    client.post(f"/api/projects/{id}/revise", json={"request": "no zooms"})
    p = wait(client, id)
    assert p["status"] == "ready"
    pieces = list((config.PROJECTS / id / "pieces").glob("*.mkv"))
    assert len(pieces) == len([c for c in db.plan(id)["plan"]["clips"] if c["enabled"]])  # old ones pruned


def test_unexpected_errors_give_a_plain_message(client, monkeypatch):
    def broken():
        raise KeyError("bug")
    monkeypatch.setattr(db, "projects", broken)
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/projects")
    assert r.status_code == 500 and "Something went wrong" in r.json()["detail"]
