"""The server from upload to finished video, with speech recognition replaced by a fixed transcript."""
import time

import pytest
from fastapi.testclient import TestClient

from app import config, db, ffmpeg, media, speech
from app.schema import Word


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "editor.db")
    words = [Word(text="Hello", start=0.1, end=0.9), Word(text="again", start=3.1, end=3.9)]
    monkeypatch.setattr(speech, "transcribe", lambda *a: (words, "en"))
    from app import pipeline
    from app.ai import RulesProvider
    from app.main import app
    monkeypatch.setattr(pipeline, "choose_provider", RulesProvider)
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    """Four seconds: tone, two seconds of silence, tone."""
    p = tmp_path_factory.mktemp("clip") / "clip.mp4"
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=320x180:r=24:d=4", "-f", "lavfi", "-i",
                "aevalsrc='if(between(t,1,3),0,0.3*sin(2*PI*300*t))':d=4", "-c:v", "libx264", "-c:a", "aac", p])
    return p


def wait(client, id):
    for _ in range(300):
        p = client.get(f"/api/projects/{id}").json()
        if p["status"] != "working":
            return p
        time.sleep(0.1)
    raise AssertionError("timed out")


def upload(client, path, name="my clip.mp4", **kw):
    with open(path, "rb") as f:
        return client.post("/api/projects", files={"file": (name, f)}, **kw)


def test_upload_edit_change_and_delete(client, clip):
    r = upload(client, clip)
    assert r.status_code == 201
    id = r.json()["id"]
    p = wait(client, id)
    assert p["status"] == "ready", p["error"]
    out = config.PROJECTS / id / "result.mp4"
    first = media.probe(out)
    assert (first.width, first.height) == (720, 1280) and first.has_audio and 2 < first.duration < 2.6
    assert not (config.PROJECTS / id / "work").exists() and not (config.PROJECTS / id / "analysis").exists()

    plan = client.get(f"/api/projects/{id}/plan").json()["plan"]
    for c in plan["clips"]:
        c["enabled"] = True
    plan["captions"][0]["words"][0]["text"] = "नमस्ते {\\b1}"
    assert client.put(f"/api/projects/{id}/plan", json=plan).status_code == 202
    assert wait(client, id)["rendered"] == 2
    assert abs(media.probe(out).duration - 4) < 0.15
    assert client.get(f"/api/projects/{id}/plan?number=1").json()["plan"] != plan

    r = client.get(f"/api/projects/{id}/result.video?download=true")
    assert r.status_code == 200 and "my%20clip-edited.mp4" in r.headers["content-disposition"]
    assert client.get(f"/api/projects/{id}/result.video", headers={"Range": "bytes=0-9"}).status_code == 206

    plan["clips"][0]["end"] = 500
    assert client.put(f"/api/projects/{id}/plan", json=plan).status_code == 422
    assert db.plan(id)["number"] == 2  # the refused plan was not saved

    assert client.delete(f"/api/projects/{id}").status_code == 204
    assert not (config.PROJECTS / id).exists() and client.get(f"/api/projects/{id}").status_code == 404


def test_broken_video_gives_a_clear_message(client, tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"this is not a video" * 100)
    p = wait(client, upload(client, bad).json()["id"])
    assert p["status"] == "failed" and "could not be opened" in p["error"]


def test_bad_requests_are_refused(client, clip):
    assert upload(client, clip, name="notes.txt").status_code == 415
    assert upload(client, clip, data={"options": '{"aspect":"2:1"}'}).status_code == 422
    assert client.get("/api/projects", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/api/projects/..%2F..%2Feditor/source.video").status_code == 404


def test_file_name_cannot_choose_the_path(client, clip):
    id = upload(client, clip, name="../../../evil.mp4").json()["id"]
    assert (config.PROJECTS / id / "source.mp4").exists() and db.project(id)["name"] == "evil.mp4"
    wait(client, id)


def test_interrupted_work_is_marked_failed(client):
    db.add_project("x", "a.mp4", "source.mp4", "{}")
    db.init()
    assert db.project("x")["status"] == "failed"


def test_change_requests_in_plain_words(client, clip):
    id = upload(client, clip).json()["id"]
    assert wait(client, id)["status"] == "ready"
    assert (config.PROJECTS / id / "analysis.json").exists()  # kept for later changes
    out = config.PROJECTS / id / "result.mp4"
    before = media.probe(out).duration

    assert client.post(f"/api/projects/{id}/revise", json={"request": "Cut the intro"}).status_code == 202
    p = wait(client, id)
    assert p["status"] == "ready" and p["rendered"] == 2, p["error"]
    assert p["reply"]["version"] == 2 and "opening sentence" in p["reply"]["done"][0]
    assert media.probe(out).duration < before - 0.5

    assert client.post(f"/api/projects/{id}/revise", json={"request": "blue elephants"}).status_code == 202
    p = wait(client, id)
    assert p["status"] == "ready" and p["rendered"] == 2 and p["reply"]["version"] is None
    assert "could not tell" in p["reply"]["not_done"][0]

    assert client.post(f"/api/projects/{id}/revise", json={"request": "undo"}).status_code == 202
    p = wait(client, id)
    assert p["rendered"] == 3 and p["reply"]["done"] == ["went back to version 1"]
    assert db.plan(id)["plan"] == db.plan(id, 1)["plan"]
    assert abs(media.probe(out).duration - before) < 0.1

    assert client.post(f"/api/projects/{id}/revise", json={"request": " "}).status_code == 422
    assert client.post(f"/api/projects/{id}/revise", json={"request": "x" * 601}).status_code == 422
    assert client.post("/api/projects/nothing/revise", json={"request": "undo"}).status_code == 404
