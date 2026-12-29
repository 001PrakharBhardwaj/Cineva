"""Runs the steps of the blueprint in order, one job at a time."""
import json
import logging
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from . import config, db, ffmpeg, media, saved, speech, style
from .ai import Analysis, choose_provider
from .ai import lyrics as lyr
from .ai.montage import Song, wants_lyrics
from .ai.request import Request, apply, describe, finish, fit
from .ai.revise import Context, revise, size_for
from .ai import presets
from .ai.titles import set_title
from .ai.transitions import choose, dress
from .ffmpeg import FFmpegError, Stopped
from .render import render
from .schema import EditPlan, Media, Music, Options
from .validate import validate_plan

log = logging.getLogger(__name__)
queue = ThreadPoolExecutor(1)  # video work fills the whole computer, so jobs take turns
stopping: set[str] = set()  # projects whose job the user asked to stop
FIRST_LABEL = "First edit"


@contextmanager
def job(id: str):
    """While a project's job runs, pressing Stop ends its FFmpeg and its next step."""
    ffmpeg.should_stop = lambda: id in stopping
    try:
        if id in stopping:
            raise Stopped()
        yield
    finally:
        ffmpeg.should_stop = None
        stopping.discard(id)


def step(id: str, name: str, f: float) -> None:
    """Show progress, and stop here if the user asked."""
    if id in stopping:
        raise Stopped()
    db.update(id, stage=name, progress=round(f, 3))


def stop(id: str) -> None:
    stopping.add(id)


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
                times, energy, hits = media.song_beats(path, work)
                song = Song(f["file"], media.probe_music(path), times, energy=energy, hits=hits)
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


TALK_MUSIC = 0.35  # a song under a talking video plays at this level


def analyse_talks(folder: Path, files: list[dict], o: Options, stage) -> list[Analysis]:
    """Look at and listen to every talking video, one after another."""
    items = []
    for n, f in enumerate(files):
        def part(name: str, x: float, n=n):
            stage(f"{name} (file {n + 1} of {len(files)})", 0.5 * (n + x / 0.5) / len(files))
        try:
            items.append(analyse(folder / f["file"], o, part))
        except media.MediaError as e:
            raise media.MediaError(f"{f['name']}: {e}") from e
    return items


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


def finished(plan: EditPlan, r: Request | None, o: Options, found: dict) -> EditPlan:
    # The form's (or a preset's) colour and caption size, unless a reference set them; a request wins over both.
    if o.look and plan.grade is None:
        plan.look = o.look
    if o.caption_size and o.mode == "talking" and not o.reference:
        plan.caption_size = o.caption_size
    plan.title_style = o.title_style or presets.lettering(o.preset)
    plan.title_font, plan.caption_font, plan.lyric_font = o.title_font, o.caption_font, o.lyric_font
    if o.title and o.title.strip():
        set_title(plan, "opening", o.title.strip(), (o.subtitle or "").strip() or None)
    if o.end_text and o.end_text.strip():
        set_title(plan, "ending", o.end_text.strip())
    if r is not None:
        plan = finish(plan, r)
        plan.notes = describe(r, o.mode) + plan.notes
    plan.transitions, plan.beat_zooms = choose(o, o.mode, plan.music is not None, len({c.source for c in plan.clips}))
    talking = o.mode == "talking"
    if talking and not o.reference:
        plan.caption_style = o.caption_style or presets.choices(o.preset, "talking").get("caption_style", "line")
    plan.clean_sound = o.clean_sound if o.clean_sound is not None else talking
    plan.sound_effects = bool(o.sound_effects if o.sound_effects is not None
                              else not talking and plan.transitions in ("dynamic", "viral") and plan.music is not None)
    plan.shake = bool(o.shake) and not talking
    if not talking and plan.music:
        # Effects that follow the song. Left to Cineva, a quick edit gets bold ones, a normal one subtle ones.
        plan.intensity = o.intensity or {"fast": "bold", "normal": "subtle"}.get(o.pace, "off")
    plan.glow = bool(o.glow)
    if o.letterbox is not None:
        plan.letterbox = o.letterbox
    if o.lyric_style:
        plan.lyric_style = o.lyric_style
    if o.lyric_color:
        plan.lyric_color = o.lyric_color
    if talking and o.steady:
        for c in plan.clips:
            c.steady = True
    return dress(plan, found)


def _run(id: str, plan_first: bool) -> None:
    def stage(name: str, f: float):
        step(id, name, f)

    p = db.project(id)
    if p is None:
        return
    folder, t, timings = config.PROJECTS / id, time.perf_counter(), p["timings"] or {}
    try:
        with job(id):
            if plan_first and p["files"] and p["options"].get("mode") == "talking":
                o = Options.model_validate(p["options"])
                videos = [f for f in p["files"] if f["kind"] == "video"]
                song = next((f for f in p["files"] if f["kind"] == "music"), None)
                items = analyse_talks(folder, videos, o, stage)
                found = {a.source: a.media for a in items}
                if song:
                    found[song["file"]] = media.probe_music(folder / song["file"])
                db.update(id, media=json.dumps({k: v.model_dump() for k, v in found.items()}))
                timings["analyse"] = round(time.perf_counter() - t, 1)
                t = time.perf_counter()
                provider = choose_provider()
                o, st = study(folder, o, stage)
                o, request = read(o, provider, stage)
                keep(id, folder, o, items, None)
                stage("Planning the edit", 0.52)
                plan = provider.create_talks_plan(items, o, [f["name"] for f in videos])
                if song:  # quietly under the voice, and quieter still while someone speaks
                    plan.music = Music(source=song["file"], volume=TALK_MUSIC, start=o.song_start or 0.0)
                plan = finished(styled(plan, st, [f for a in items for f in a.frames], o.mode), request, o, found)
                validate_plan(plan, found)
                number, all_media = db.save_plan(id, plan.model_dump_json(), FIRST_LABEL), found
                timings["plan"] = round(time.perf_counter() - t, 1)
                t = time.perf_counter()
            elif plan_first and p["files"]:
                o = Options.model_validate(p["options"])
                items, song = analyse_montage(folder, p["files"], stage)
                found = {a.source: a.media for a in items} | ({song.source: song.media} if song else {})
                db.update(id, media=json.dumps({k: v.model_dump() for k, v in found.items()}))
                timings["analyse"] = round(time.perf_counter() - t, 1)
                t = time.perf_counter()
                provider = choose_provider()
                o, st = study(folder, o, stage)
                o, request = read(o, provider, stage)
                listen(folder, song, o, stage)
                keep(id, folder, o, items, song)
                stage("Planning the edit", 0.52)
                plan = provider.create_montage_plan(items, song, o)
                plan = finished(styled(plan, st, [f for a in items for f in a.frames], o.mode), request, o, found)
                validate_plan(plan, found)
                number, all_media = db.save_plan(id, plan.model_dump_json(), FIRST_LABEL), found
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
                keep(id, folder, o, [a], None)
                stage("Planning the edit", 0.52)
                plan = finished(styled(provider.create_edit_plan(a, o), st, a.frames, o.mode), request, o,
                                {p["source"]: a.media})
                validate_plan(plan, {p["source"]: a.media})
                number, all_media = db.save_plan(id, plan.model_dump_json(), FIRST_LABEL), {p["source"]: a.media}
                timings["plan"] = round(time.perf_counter() - t, 1)
                t = time.perf_counter()
            else:
                saved = db.plan(id)
                plan, number = EditPlan.model_validate(saved["plan"]), saved["number"]
                all_media = media_of(p)
            make(id, plan, number, folder, all_media, timings, t)
    except Exception as e:
        failed(id, e)


def listen(folder: Path, song: Song | None, o: Options, stage) -> None:
    """For a lyric edit: hear the song's lyrics, and time them (or the pasted ones) to the singing."""
    if not song or song.heard or not wants_lyrics(o):
        return
    stage("Listening to the lyrics", 0.51)
    song.lyrics, _ = lyr.find(folder / song.source, folder / "analysis", o.language, o.lyrics_text, o.length,
                              song.media.duration, lambda f: stage("Listening to the lyrics", 0.51))
    song.heard = True
    shutil.rmtree(folder / "analysis", ignore_errors=True)


def keep(id: str, folder: Path, o: Options, items: list[Analysis], song: Song | None) -> None:
    """Keep the analysis, and the settings in force after the reference and the request, for later changes."""
    saved.save(folder, items, song)
    db.update(id, options=o.model_dump_json())


def make(id: str, plan: EditPlan, number: int, folder: Path, all_media: dict, timings: dict, t: float) -> None:
    step(id, "Making the video", 0.55)
    render(plan, folder, all_media, folder / "result.mp4", lambda f: step(id, "Making the video", 0.55 + 0.45 * f))
    shutil.rmtree(folder / "exports", ignore_errors=True)  # they show an older version
    timings["render"] = round(time.perf_counter() - t, 1)
    db.update(id, status="ready", stage="Ready", progress=1, rendered=number, timings=json.dumps(timings))


def failed(id: str, e: Exception) -> None:
    if isinstance(e, Stopped):
        p = db.project(id)
        if p and p["rendered"] and (config.PROJECTS / id / "result.mp4").exists():
            # The last finished video is still there: go back to it as if nothing had been asked.
            db.drop_plans_after(id, p["rendered"])
            db.update(id, status="ready", stage="Ready", progress=1, error=None)
        else:
            db.update(id, status="failed", error="Stopped before the video was finished. Press Try again to start over.")
        return
    log.exception("Project %s failed", id)
    if isinstance(e, FFmpegError):
        message = "The video could not be made. FFmpeg said: " + str(e)[-300:]
    elif isinstance(e, (ValueError, RuntimeError)):
        message = str(e)
    else:
        message = "Something went wrong. The server window shows the details."
    db.update(id, status="failed", error=message)


def context(p: dict, plan: EditPlan, provider) -> Context:
    """Everything a change request may need, from what was kept when the video was made."""
    folder = config.PROJECTS / p["id"]
    o = Options.model_validate(p["options"])
    kept = saved.load(folder)
    items, song = kept if kept else (None, None)
    names = {f["file"]: f["name"] for f in p["files"]} if p["files"] else {p["source"]: p["name"]}
    first = db.plan(p["id"], 1)
    music = EditPlan.model_validate(first["plan"]).music if first else None

    def replan(changed: Options) -> EditPlan:
        if o.mode == "montage":
            return provider.create_montage_plan(items, song, changed)
        return provider.create_talks_plan(items, changed, [names.get(a.source, a.source) for a in items])

    return Context(mode=o.mode, media=media_of(p), options=o, names=names, items=items, song=song,
                   first_music=music or plan.music, judge=getattr(provider, "importance", None),
                   replan=replan if items else None)


def _revise(id: str, text: str, before: tuple[str, str | None]) -> None:
    """Read a change request, apply it to the latest plan and make the video again."""
    p, t = db.project(id), time.perf_counter()
    if p is None:
        return
    reply = {"request": text, "done": [], "not_done": [], "version": None}
    try:
        with job(id):
            step(id, "Reading your change", 0.1)
            latest = db.plan(id)
            plan = EditPlan.model_validate(latest["plan"])
            provider = choose_provider()
            names = {f["file"]: f["name"] for f in p["files"]} if p["files"] else {p["source"]: p["name"]}
            rev = provider.read_change(text, names)
            options = None
            if rev.undo:
                if latest["number"] <= 1:
                    new, reply["not_done"] = None, ["there is no earlier version to go back to"]
                else:
                    new = EditPlan.model_validate(db.plan(id, latest["number"] - 1)["plan"])
                    reply["done"] = [f"went back to version {latest['number'] - 1}"]
            elif rev.empty():
                new, reply["not_done"] = None, [f"“{text}” (I could not tell what to change)"]
            else:
                step(id, "Changing the edit", 0.3)
                out = revise(plan, rev, context(p, plan, provider))
                new, options, reply["done"], reply["not_done"] = out.plan, out.options, out.done, out.not_done
            if new is None:
                db.update(id, status=before[0], error=before[1], stage="Ready", progress=1, reply=json.dumps(reply))
                return
            all_media = media_of(p)
            validate_plan(new, all_media)
            number = db.save_plan(id, new.model_dump_json(), "; ".join(reply["done"]))
            reply["version"] = number
            db.update(id, reply=json.dumps(reply), **({"options": options.model_dump_json()} if options else {}))
            make(id, new, number, config.PROJECTS / id, all_media, p["timings"] or {}, t)
    except Exception as e:
        if isinstance(e, Stopped):
            reply |= {"done": [], "not_done": [], "version": None, "stopped": True}
            db.update(id, reply=json.dumps(reply))
        failed(id, e)


EXPORT_NAMES = {"same": "same shape", "9:16": "vertical", "16:9": "wide", "1:1": "square"}


def _export(id: str, shape: str, quality: str) -> None:
    """Make the finished video again in another shape or quality, beside the main one."""
    p = db.project(id)
    if p is None:
        return
    try:
        with job(id):
            step(id, "Exporting", 0.05)
            plan = EditPlan.model_validate(db.plan(id, p["rendered"])["plan"])
            all_media = media_of(p)
            if shape != "same":
                plan.width, plan.height = size_for(plan, all_media, p["options"]["mode"], shape)
            folder = config.PROJECTS / id
            (folder / "exports").mkdir(exist_ok=True)
            render(plan, folder, all_media, folder / "exports" / f"{shape.replace(':', 'x')}-{quality}.mp4",
                   lambda f: step(id, "Exporting", 0.05 + 0.95 * f), quality=quality, prune=False)
            db.update(id, status="ready", stage="Ready", progress=1)
    except Exception as e:
        if isinstance(e, Stopped):
            db.update(id, status="ready", stage="Ready", progress=1)
            return
        failed(id, e)


def submit(id: str, plan_first: bool):
    stopping.discard(id)  # a Stop pressed as an earlier job ended must not stop this one
    return queue.submit(_run, id, plan_first)


def submit_export(id: str, shape: str, quality: str):
    stopping.discard(id)  # a Stop pressed as an earlier job ended must not stop this one
    return queue.submit(_export, id, shape, quality)


def submit_change(id: str, text: str, before: tuple[str, str | None]):
    stopping.discard(id)  # a Stop pressed as an earlier job ended must not stop this one
    return queue.submit(_revise, id, text, before)
