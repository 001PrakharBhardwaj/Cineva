"""The local web server. It only answers requests from this computer."""
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import psutil
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import config, db, pipeline
from .ai.ollama import OllamaProvider
from .schema import EditPlan, Media, Options
from .validate import PlanError, validate_plan

VIDEO_TYPES = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}


@asynccontextmanager
async def lifespan(_):
    db.init()
    yield


app = FastAPI(title="AI video editor", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


def find(id: str) -> dict:
    p = db.project(id)
    if p is None:
        raise HTTPException(404, "This project does not exist")
    return p


@app.get("/api/system")
def system():
    ollama = OllamaProvider()
    models = ollama.models()
    return {"ollama_running": models is not None, "model": ollama.model, "model_ready": ollama.model in (models or []),
            "speech_ready": (config.WHISPER_DIR / "model.bin").exists(),
            "free_disk_gb": round(psutil.disk_usage(str(config.DATA)).free / 1e9, 1)}


@app.get("/api/projects")
def list_projects():
    return db.projects()


@app.post("/api/projects", status_code=201)
def create_project(file: UploadFile = File(), options: str = Form("{}")):
    name = Path(file.filename or "video").name
    ext = Path(name).suffix.lower()
    if ext not in VIDEO_TYPES:
        raise HTTPException(415, f"Please choose a video file ({', '.join(sorted(VIDEO_TYPES))})")
    try:
        opts = Options.model_validate_json(options)
    except ValidationError as e:
        raise HTTPException(422, "These options are not valid") from e
    if file.size and shutil.disk_usage(config.DATA).free < file.size * 4 + 1_000_000_000:
        raise HTTPException(507, "There is not enough free disk space for this video")
    id = uuid.uuid4().hex[:12]
    folder = config.PROJECTS / id
    folder.mkdir()
    source = "source" + ext
    try:
        with open(folder / source, "wb") as out:
            shutil.copyfileobj(file.file, out, 1 << 20)
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    db.add_project(id, name, source, opts.model_dump_json())
    pipeline.submit(id, plan_first=True)
    return db.project(id)


@app.get("/api/projects/{id}")
def get_project(id: str):
    return find(id)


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
def change_plan(id: str, plan: EditPlan):
    """Save a new version of the plan and make the video again. Older versions are kept."""
    p = find(id)
    if not p["media"]:
        raise HTTPException(409, "This project has no plan to change yet")
    try:
        validate_plan(plan, {p["source"]: Media.model_validate(p["media"])})
    except PlanError as e:
        raise HTTPException(422, str(e)) from e
    if not db.claim(id):
        raise HTTPException(409, "This video is still being made")
    db.save_plan(id, plan.model_dump_json())
    pipeline.submit(id, plan_first=False)
    return db.project(id)


@app.post("/api/projects/{id}/retry", status_code=202)
def retry(id: str):
    p = find(id)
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


if config.FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True))
