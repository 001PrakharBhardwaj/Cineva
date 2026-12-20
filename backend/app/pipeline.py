"""Runs the steps of the blueprint in order, one job at a time."""
import json
import logging
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, db, media, speech
from .ai import Analysis, choose_provider
from .ffmpeg import FFmpegError
from .render import render
from .schema import EditPlan, Media, Options
from .validate import validate_plan

log = logging.getLogger(__name__)
queue = ThreadPoolExecutor(1)  # video work fills the whole computer, so jobs take turns


def analyse(src: Path, o: Options, stage=lambda name, f: None) -> Analysis:
    work = src.parent / "analysis"
    work.mkdir(exist_ok=True)
    try:
        stage("Reading the video", 0.02)
        info = media.probe(src)
        if info.duration < 0.5:
            raise media.MediaError("This video is too short to edit")
        a = Analysis(source=src.name, media=info)
        # These three do not depend on each other, so they run side by side.
        stage("Looking at the picture", 0.05)
        with ThreadPoolExecutor(2) as pool:
            scenes = pool.submit(media.detect_scenes, src)
            frames = pool.submit(lambda: media.look_at_frames(
                media.extract_frames(src, work / "frames", info.duration)))
            if info.has_audio:
                stage("Listening to the speech", 0.08)
                audio = media.extract_audio(src, work / "audio.pcm")
                a.quiet = media.quiet_ranges(media.loudness(audio), 0.3)
                a.words, a.language = speech.transcribe(
                    audio, o.language, lambda f: stage("Listening to the speech", 0.08 + 0.42 * f))
            a.scenes, a.frames = scenes.result(), frames.result()
        return a
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _run(id: str, plan_first: bool) -> None:
    def stage(name: str, f: float):
        db.update(id, stage=name, progress=round(f, 3))

    p = db.project(id)
    if p is None:
        return
    folder, t, timings = config.PROJECTS / id, time.perf_counter(), p["timings"] or {}
    try:
        if plan_first:
            o = Options.model_validate(p["options"])
            a = analyse(folder / p["source"], o, stage)
            db.update(id, media=a.media.model_dump_json())
            timings["analyse"] = round(time.perf_counter() - t, 1)
            t = time.perf_counter()
            stage("Planning the edit", 0.52)
            plan = choose_provider().create_edit_plan(a, o)
            validate_plan(plan, {p["source"]: a.media})
            number, info = db.save_plan(id, plan.model_dump_json()), a.media
            timings["plan"] = round(time.perf_counter() - t, 1)
            t = time.perf_counter()
        else:
            saved = db.plan(id)
            plan, number = EditPlan.model_validate(saved["plan"]), saved["number"]
            info = Media.model_validate(p["media"])
        stage("Making the video", 0.55)
        render(plan, folder, {p["source"]: info}, folder / "result.mp4",
               lambda f: stage("Making the video", 0.55 + 0.45 * f))
        timings["render"] = round(time.perf_counter() - t, 1)
        db.update(id, status="ready", stage="Ready", progress=1, rendered=number, timings=json.dumps(timings))
    except Exception as e:
        log.exception("Project %s failed", id)
        if isinstance(e, FFmpegError):
            message = "The video could not be made. FFmpeg said: " + str(e)[-300:]
        elif isinstance(e, (ValueError, RuntimeError)):
            message = str(e)
        else:
            message = "Something went wrong. The server window shows the details."
        db.update(id, status="failed", error=message)


def submit(id: str, plan_first: bool):
    return queue.submit(_run, id, plan_first)
