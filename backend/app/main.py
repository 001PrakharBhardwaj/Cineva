"""The local web server. It only answers requests from this computer."""
import json
import logging
import os
import shutil
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import psutil
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import config, db, ffmpeg, media, pipeline, privacy
from .ai import presets
from . import lettering
from .ai.ollama import OllamaProvider
from .ai.transitions import dress
from .schema import EditPlan, Options
from .validate import PlanError, validate_plan

VIDEO_TYPES = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
MUSIC_TYPES = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus"}
MAX_FILES = 60
MAX_TALKS = 20  # each talking video is listened to in full, so fewer are allowed


log = logging.getLogger(__name__)
CLEAN_EVERY = 3600  # seconds between checks for projects past the keep time
last_clean = 0.0


@asynccontextmanager
async def lifespan(_):
    db.init()
    clean()
    yield


app = FastAPI(title="AI video editor", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.exception_handler(Exception)
async def unexpected(request: Request, e: Exception):
    """A bug should give the page a plain message, not a broken response."""
    log.exception("Request %s %s failed", request.method, request.url.path)
    return JSONResponse({"detail": "Something went wrong in the editor. The black server window shows the details."},
                        status_code=500)


def clean() -> None:
    global last_clean
    last_clean = time.monotonic()
    try:
        privacy.delete_old()
    except Exception:  # tidying must never stop the editor working
        log.exception("Could not delete old projects")


def find(id: str) -> dict:
    p = db.project(id)
    if p is None:
        raise HTTPException(404, "This project does not exist")
    return p


def changeable(p: dict) -> None:
    if p["originals_deleted"]:
        raise HTTPException(409, "The original files of this video were deleted, so it can't be changed any more")


@app.get("/api/presets")
def list_presets():
    """Ready-made kinds of video, and the choices each one makes."""
    return presets.listing()


@app.get("/api/fonts")
def list_fonts():
    """The font library, for the font picker."""
    return lettering.listing()


@app.get("/api/fonts/{file}")
def font_file(file: str):
    f = next((f for f in lettering.LIBRARY.values() if f.file == file), None)
    if f is None:
        raise HTTPException(404, "No such font")
    return FileResponse(lettering.FILES / f.file, media_type="font/ttf", headers={"Cache-Control": "max-age=604800"})


@app.get("/api/system")
def system():
    ollama = OllamaProvider()
    models = ollama.models()
    return {"ollama_running": models is not None, "model": ollama.model, "model_ready": ollama.model in (models or []),
            "speech_ready": (config.WHISPER_DIR / "model.bin").exists(),
            "free_disk_gb": round(psutil.disk_usage(str(config.DATA)).free / 1e9, 1)}


@app.get("/api/projects")
def list_projects():
    if time.monotonic() - last_clean > CLEAN_EVERY:
        clean()
    return db.projects()


@app.delete("/api/projects", status_code=204)
def delete_all(confirm: str = ""):
    """Delete every project. The page must send confirm=all, so this is never done by accident."""
    if confirm != "all":
        raise HTTPException(422, "Send confirm=all to delete every project")
    busy = [p["name"] for p in db.projects() if p["status"] == "working"]
    if busy:
        raise HTTPException(409, f"Wait for “{busy[0]}” to finish, or stop it, before deleting everything")
    for p in db.projects():
        if privacy.remove_folder(config.PROJECTS / p["id"]):
            db.delete(p["id"])
    if db.projects():
        raise HTTPException(409, "Some files are still in use. Close any open videos and try again")


class Settings(BaseModel):
    keep_days: int = Field(ge=0, le=365)


@app.get("/api/settings")
def get_settings():
    return privacy.storage()


@app.put("/api/settings")
def put_settings(s: Settings):
    if s.keep_days not in privacy.KEEP_CHOICES:
        raise HTTPException(422, "Choose one of the offered times")
    db.set_setting("keep_days", str(s.keep_days))
    clean()
    return privacy.storage()


@app.post("/api/shutdown", status_code=202)
def shutdown():
    """Close the editor, as closing its window does. The reply is sent first."""
    for p in db.projects():
        if p["status"] == "working":
            pipeline.stop(p["id"])
    threading.Timer(0.5, lambda: os._exit(0)).start()
    return {"closing": True}


def save(upload: UploadFile, path: Path) -> None:
    with open(path, "wb") as out:
        shutil.copyfileobj(upload.file, out, 1 << 20)


def ext_of(upload: UploadFile) -> str:
    return Path(upload.filename or "").suffix.lower()


@app.post("/api/projects", status_code=201)
def create_project(file: UploadFile | None = File(None), files: list[UploadFile] | None = File(None),
                   music: UploadFile | None = File(None), reference: UploadFile | None = File(None),
                   options: str = Form("{}")):
    """A talking video sends one file. A montage sends several videos and photos, and maybe a song.
    Either can add a reference video whose style is copied."""
    try:
        opts = Options.model_validate_json(options)
    except ValidationError as e:
        raise HTTPException(422, "These options are not valid") from e
    opts = opts.model_copy(update={"reference": None, "reference_name": None})  # only the server names files
    if reference is not None and not reference.filename:
        reference = None
    if reference is not None and ext_of(reference) not in VIDEO_TYPES:
        raise HTTPException(415, f"The style reference must be a video ({', '.join(sorted(VIDEO_TYPES))})")
    if opts.mode == "talking":
        # One video, or several that are joined in the order sent.
        uploads = [f for f in ([file] if file else []) + (files or []) if f.filename]
        if not uploads:
            raise HTTPException(422, "Choose a video")
        if len(uploads) > MAX_TALKS:
            raise HTTPException(422, f"Choose at most {MAX_TALKS} talking videos")
        if music is not None and not music.filename:
            music = None
        if music is not None and ext_of(music) not in MUSIC_TYPES:
            raise HTTPException(415, f"Please choose a music file ({', '.join(sorted(MUSIC_TYPES))})")
        wrong = [f.filename for f in uploads if ext_of(f) not in VIDEO_TYPES]
        if wrong:
            raise HTTPException(415, f"{Path(wrong[0]).name} is not a video. Please choose video files "
                                     f"({', '.join(sorted(VIDEO_TYPES))})")
    else:
        uploads = [f for f in (files or []) + ([file] if file else []) if f.filename]
        if not uploads:
            raise HTTPException(422, "Choose some videos or photos")
        if len(uploads) > MAX_FILES:
            raise HTTPException(422, f"Choose at most {MAX_FILES} files")
        wrong = [f.filename for f in uploads if ext_of(f) not in VIDEO_TYPES | PHOTO_TYPES]
        if wrong:
            raise HTTPException(415, f"{Path(wrong[0]).name} is not a video or photo this editor can use")
        if music is not None and ext_of(music) not in MUSIC_TYPES:
            raise HTTPException(415, f"Please choose a music file ({', '.join(sorted(MUSIC_TYPES))})")
    size = sum(f.size or 0 for f in uploads + [x for x in (music, reference) if x])
    if shutil.disk_usage(config.DATA).free < size * 4 + 1_000_000_000:
        raise HTTPException(507, "There is not enough free disk space for these files")
    id = uuid.uuid4().hex[:12]
    folder = config.PROJECTS / id
    folder.mkdir()
    try:
        if opts.mode == "talking" and len(uploads) == 1 and music is None:
            one = uploads[0]
            name, source, listed = Path(one.filename or "video").name, "source" + ext_of(one), None
            save(one, folder / source)
        elif opts.mode == "talking":
            listed = []
            for i, f in enumerate(uploads, 1):
                save(f, folder / f"{i:02}{ext_of(f)}")
                listed.append({"file": f"{i:02}{ext_of(f)}", "name": Path(f.filename).name, "kind": "video"})
            first = Path(listed[0]["name"]).stem
            name, source = first if len(uploads) == 1 else f"{first} + {len(uploads) - 1} more", listed[0]["file"]
            if music is not None:  # a song under the talking
                save(music, folder / ("music" + ext_of(music)))
                listed.append({"file": "music" + ext_of(music), "name": Path(music.filename).name, "kind": "music"})
        else:
            listed = []
            for i, f in enumerate(uploads, 1):
                ext, original = ext_of(f), Path(f.filename).name
                if ext in PHOTO_TYPES:
                    raw = folder / f"upload{ext}"
                    save(f, raw)
                    try:
                        media.save_photo(raw, folder / f"{i:02}.jpg")
                    except media.MediaError as e:
                        raise HTTPException(415, f"{original}: {e}") from e
                    finally:
                        raw.unlink(missing_ok=True)
                    listed.append({"file": f"{i:02}.jpg", "name": original, "kind": "photo"})
                else:
                    save(f, folder / f"{i:02}{ext}")
                    listed.append({"file": f"{i:02}{ext}", "name": original, "kind": "video"})
            if music is not None:
                save(music, folder / ("music" + ext_of(music)))
                listed.append({"file": "music" + ext_of(music), "name": Path(music.filename).name, "kind": "music"})
            first = Path(listed[0]["name"]).stem
            name = first if len(uploads) == 1 else f"{first} + {len(uploads) - 1} more"
            source = listed[0]["file"]
        if reference is not None:
            kept = "reference" + ext_of(reference)
            save(reference, folder / kept)
            opts = opts.model_copy(update={"reference": kept, "reference_name": Path(reference.filename).name[:200]})
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    db.add_project(id, name, source, opts.model_dump_json(), json.dumps(listed) if listed is not None else None)
    pipeline.submit(id, plan_first=True)
    return db.project(id)


@app.get("/api/projects/{id}")
def get_project(id: str):
    return find(id)


class Rename(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@app.patch("/api/projects/{id}")
def rename(id: str, body: Rename):
    find(id)
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(422, "Give the video a name")
    db.update(id, name=name)
    return db.project(id)


@app.post("/api/projects/{id}/stop", status_code=202)
def stop(id: str):
    """Stop what is being made. A change goes back to the last finished video; a new video can be tried again."""
    if find(id)["status"] != "working":
        raise HTTPException(409, "Nothing is being made for this video")
    pipeline.stop(id)
    db.update(id, stage="Stopping")
    return db.project(id)


@app.post("/api/projects/{id}/delete-originals")
def delete_originals(id: str):
    p = find(id)
    if p["status"] == "working":
        raise HTTPException(409, "Wait for this video to finish first")
    if not (config.PROJECTS / id / "result.mp4").exists():
        raise HTTPException(409, "There is no finished video to keep. Delete the whole project instead")
    try:
        privacy.delete_originals(p)
    except OSError as e:
        raise HTTPException(409, "A file is still in use. Close the video and try again") from e
    return db.project(id)


SHAPES = Literal["same", "9:16", "16:9", "1:1"]
QUALITIES = Literal["standard", "best", "small"]


class Export(BaseModel):
    shape: SHAPES = "same"
    quality: QUALITIES = "standard"


def export_files(id: str) -> list[dict]:
    folder = config.PROJECTS / id / "exports"
    if not folder.exists():
        return []
    out = []
    for f in sorted(folder.glob("*.mp4")):
        shape, _, quality = f.stem.partition("-")
        out.append({"file": f.name, "shape": shape.replace("x", ":"), "quality": quality, "bytes": f.stat().st_size})
    return out


@app.get("/api/projects/{id}/exports")
def list_exports(id: str):
    find(id)
    return export_files(id)


@app.post("/api/projects/{id}/exports", status_code=202)
def export(id: str, body: Export):
    """Make the finished video again in another shape or quality. Each one is kept until the next change."""
    p = find(id)
    changeable(p)
    if not p["rendered"] or not (config.PROJECTS / id / "result.mp4").exists():
        raise HTTPException(409, "Make the video first")
    if body.shape == "same" and body.quality == "standard":
        raise HTTPException(422, "That is the video you already have: download it")
    if not db.claim(id):
        raise HTTPException(409, "This video is still being made")
    pipeline.submit_export(id, body.shape, body.quality)
    return db.project(id)


@app.get("/api/projects/{id}/exports/{file}")
def download_export(id: str, file: str):
    p = find(id)
    if file not in [e["file"] for e in export_files(id)]:
        raise HTTPException(404, "There is no such export")
    name = f"{Path(p['name']).stem}-{Path(file).stem}.mp4"
    return FileResponse(config.PROJECTS / id / "exports" / file, filename=name, headers={"Cache-Control": "no-store"})


@app.delete("/api/projects/{id}", status_code=204)
def delete_project(id: str):
    p = find(id)
    if p["status"] == "working":
        raise HTTPException(409, "Wait for this video to finish before deleting it")
    try:
        shutil.rmtree(config.PROJECTS / p["id"])
    except FileNotFoundError:
        pass
    except OSError as e:
        raise HTTPException(409, "A file is still in use. Close the video and try again") from e
    db.delete(id)


@app.get("/api/projects/{id}/plan")
def get_plan(id: str, number: int | None = None):
    find(id)
    saved = db.plan(id, number)
    if saved is None:
        raise HTTPException(404, "There is no edit plan yet")
    return {**saved, "history": db.plan_history(id)}


@app.put("/api/projects/{id}/plan", status_code=202)
def change_plan(id: str, plan: EditPlan, back_to: int | None = None):
    """Save a new version of the plan and make the video again. Older versions are kept.

    back_to says the plan is an older version being brought back, for the history list."""
    p = find(id)
    changeable(p)
    if not p["media"]:
        raise HTTPException(409, "This project has no plan to change yet")
    plan = dress(plan, pipeline.media_of(p))  # transitions and beat zooms follow the shots where they now are
    try:
        validate_plan(plan, pipeline.media_of(p))
    except PlanError as e:
        raise HTTPException(422, str(e)) from e
    if not db.claim(id):
        raise HTTPException(409, "This video is still being made")
    db.save_plan(id, plan.model_dump_json(), f"Back to version {back_to}" if back_to else "Your own changes")
    db.update(id, reply=None)
    pipeline.submit(id, plan_first=False)
    return db.project(id)


class ChangeRequest(BaseModel):
    request: str = Field(min_length=1, max_length=600)


@app.post("/api/projects/{id}/revise", status_code=202)
def revise(id: str, body: ChangeRequest):
    """Phase 5: change the edit with a request in plain words, such as "shorten the intro"."""
    p = find(id)
    text = " ".join(body.request.split())
    if not text:
        raise HTTPException(422, "Write what you would like changed")
    changeable(p)
    if not p["media"] or db.plan(id) is None:
        raise HTTPException(409, "This video has no edit to change yet")
    before = (p["status"], p["error"])
    if not db.claim(id):
        raise HTTPException(409, "This video is still being made")
    db.update(id, stage="Reading your change")
    pipeline.submit_change(id, text, before)
    return db.project(id)


@app.post("/api/projects/{id}/retry", status_code=202)
def retry(id: str):
    p = find(id)
    changeable(p)
    if p["status"] != "failed" or not db.claim(id):
        raise HTTPException(409, "Only a failed project can be tried again")
    pipeline.submit(id, plan_first=db.plan(id) is None)
    return db.project(id)


@app.get("/api/projects/{id}/{which}.video")
def video(id: str, which: str, download: bool = False):
    p = find(id)
    if which not in ("source", "result"):
        raise HTTPException(404, "Unknown video")
    path = config.PROJECTS / p["id"] / (p["source"] if which == "source" else "result.mp4")
    if not path.exists():
        raise HTTPException(404, "This video is not ready yet")
    name = Path(p["name"]).stem + "-edited.mp4"
    return FileResponse(path, filename=name if download else None, headers={"Cache-Control": "no-store"})


def project_file(p: dict, file: str) -> Path:
    """Only files the project lists can be asked for, so a request cannot reach anything else."""
    names = [f["file"] for f in p["files"]] if p["files"] else [p["source"]]
    if p["options"].get("reference"):
        names.append(p["options"]["reference"])
    if file not in names:
        raise HTTPException(404, "This project has no such file")
    return config.PROJECTS / p["id"] / file


@app.get("/api/projects/{id}/files/{file}")
def original_file(id: str, file: str):
    return FileResponse(project_file(find(id), file), headers={"Cache-Control": "no-store"})


@app.get("/api/projects/{id}/thumb/{file}")
def thumbnail(id: str, file: str, t: float = 0):
    """A small picture of one moment of a file, made once and kept."""
    path = project_file(find(id), file)
    photo = path.suffix == ".jpg"
    t = 0.0 if photo else max(0.0, round(t, 1))
    out = path.parent / "thumbs" / f"{path.stem}-{t:.1f}.jpg"
    if not out.exists():
        out.parent.mkdir(exist_ok=True)
        seek = [] if photo else ["-ss", f"{t:.1f}"]  # seeking in a photo gives no picture at all
        try:
            ffmpeg.run([*seek, "-i", path, "-frames:v", 1, "-update", 1,
                        "-vf", "scale=240:240:force_original_aspect_ratio=decrease", "-q:v", 5, out], stoppable=False)
        except ffmpeg.FFmpegError as e:
            raise HTTPException(404, "No picture there") from e
        if not out.exists():
            raise HTTPException(404, "No picture there")
    return FileResponse(out)


if config.FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True))
