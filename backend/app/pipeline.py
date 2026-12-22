"""Runs the steps of the blueprint in order, one job at a time."""
import json
import logging
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, db, media, speech, style
from .ai import Analysis, choose_provider
from .ai.montage import Song
from .ai.request import Request, apply, describe, finish, fit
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


def media_of(p: dict) -> dict[str, Media]:
    """Every file of a project and what inspection found in it."""
    if not p["media"]:
        return {}
    if p["files"]:
        return {k: Media.model_validate(v) for k, v in p["media"].items()}
    return {p["source"]: Media.model_validate(p["media"])}


def analyse_montage(folder: Path, files: list[dict], stage=lambda name, f: None):
    """Look at every video and photo, and find the beat of the song."""
    items, song = [], None
    work = folder / "analysis"
    work.mkdir(exist_ok=True)
    try:
        for n, f in enumerate(files):
            path, share = folder / f["file"], (0.05 + 0.45 * n / len(files), 0.45 / len(files))
            if f["kind"] == "music":
                stage("Finding the beat of the song", share[0])
                song = Song(f["file"], media.probe_music(path), media.beats(path, work))
                continue
            stage(f"Looking at file {n + 1} of {len(files)}", share[0])
            if f["kind"] == "photo":
                h, w = media.read_image(path).shape[:2]
                info = Media(kind="photo", duration=0, width=w, height=h, fps=0, has_audio=False)
                items.append(Analysis(source=f["file"], media=info, frames=media.look_at_frames([(0.0, path)])))
                continue
            try:
                info = media.probe(path)
            except media.MediaError as e:
                raise media.MediaError(f"{f['name']}: {e}") from e
            frames_dir = work / f"frames{n}"
            with ThreadPoolExecutor(2) as pool:
                scenes = pool.submit(media.detect_scenes, path)
                frames = media.look_at_frames(media.extract_frames(path, frames_dir, info.duration))
                items.append(Analysis(source=f["file"], media=info, scenes=scenes.result(), frames=frames))
            shutil.rmtree(frames_dir, ignore_errors=True)
        return items, song
    finally:
        shutil.rmtree(work, ignore_errors=True)


def read(o: Options, provider, stage) -> tuple[Options, Request | None]:
    """Turn the user's request, if any, into settings. The form's choices are used for anything it does not say."""
    if not o.prompt or not o.prompt.strip():
        return o, None
    stage("Reading your request", 0.51)
    r = fit(provider.read_request(o.prompt), o.mode)
    return apply(r, o), r


def study(folder: Path, o: Options, stage) -> tuple[Options, "style.Style | None"]:
    """Learn the style of the reference video, if there is one. The form's choices give way to it."""
    if not o.reference:
        return o, None
    st = style.analyse_reference(folder / o.reference, folder / "reference_work",
                                 lambda name, f: stage("Studying the reference video", 0.5))
    return style.apply(st, o), st


def styled(plan: EditPlan, st, frames, mode) -> EditPlan:
    return style.finish(plan, st, frames, mode) if st else plan


def finished(plan: EditPlan, r: Request | None, mode) -> EditPlan:
    if r is not None:
        plan = finish(plan, r)
        plan.notes = describe(r, mode) + plan.notes
    return plan


def _run(id: str, plan_first: bool) -> None:
    def stage(name: str, f: float):
        db.update(id, stage=name, progress=round(f, 3))

    p = db.project(id)
    if p is None:
        return
    folder, t, timings = config.PROJECTS / id, time.perf_counter(), p["timings"] or {}
    try:
        if plan_first and p["files"]:
            o = Options.model_validate(p["options"])
            items, song = analyse_montage(folder, p["files"], stage)
            found = {a.source: a.media for a in items} | ({song.source: song.media} if song else {})
            db.update(id, media=json.dumps({k: v.model_dump() for k, v in found.items()}))
            timings["analyse"] = round(time.perf_counter() - t, 1)
            t = time.perf_counter()
            provider = choose_provider()
            o, st = study(folder, o, stage)
            o, request = read(o, provider, stage)
            stage("Planning the edit", 0.52)
            plan = provider.create_montage_plan(items, song, o)
            plan = finished(styled(plan, st, [f for a in items for f in a.frames], o.mode), request, o.mode)
            validate_plan(plan, found)
            number, all_media = db.save_plan(id, plan.model_dump_json()), found
            timings["plan"] = round(time.perf_counter() - t, 1)
            t = time.perf_counter()
        elif plan_first:
            o = Options.model_validate(p["options"])
            a = analyse(folder / p["source"], o, stage)
            db.update(id, media=a.media.model_dump_json())
            timings["analyse"] = round(time.perf_counter() - t, 1)
            t = time.perf_counter()
            provider = choose_provider()
            o, st = study(folder, o, stage)
            o, request = read(o, provider, stage)
            stage("Planning the edit", 0.52)
            plan = finished(styled(provider.create_edit_plan(a, o), st, a.frames, o.mode), request, o.mode)
            validate_plan(plan, {p["source"]: a.media})
            number, all_media = db.save_plan(id, plan.model_dump_json()), {p["source"]: a.media}
            timings["plan"] = round(time.perf_counter() - t, 1)
            t = time.perf_counter()
        else:
            saved = db.plan(id)
            plan, number = EditPlan.model_validate(saved["plan"]), saved["number"]
            all_media = media_of(p)
        stage("Making the video", 0.55)
        render(plan, folder, all_media, folder / "result.mp4",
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
