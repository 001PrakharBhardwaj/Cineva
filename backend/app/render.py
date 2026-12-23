"""Performs an edit plan with FFmpeg. Makes no editing decisions."""
import hashlib
import json
import os
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import ffmpeg
from .schema import Clip, EditPlan, Media

AUDIO_RATE = 48000
FADE = 0.4  # seconds of a fade to or from black
MUSIC_FADE = 2.0
LOOKS = {  # colour treatments, applied to the finished picture
    "none": "",
    "warm": "colorbalance=rs=0.09:gs=0.02:bs=-0.1:rm=0.07:bm=-0.07:rh=0.04:bh=-0.04,eq=saturation=1.1",
    "cool": "colorbalance=rs=-0.05:bs=0.07:rm=-0.04:bm=0.05,eq=saturation=0.95",
    "cinematic": "eq=contrast=1.1:saturation=0.88,colorbalance=rs=-0.05:bs=0.06:rh=0.06:gh=0.02:bh=-0.05,vignette=PI/5",
    "bright": "eq=brightness=0.05:contrast=1.04:saturation=1.1:gamma=1.08",
    "moody": "eq=brightness=-0.05:contrast=1.15:saturation=0.75,vignette=PI/4",
    "black_and_white": "hue=s=0,eq=contrast=1.15",
    "vivid": "eq=saturation=1.35:contrast=1.06",
}
def grade_filter(g) -> str:
    """FFmpeg filters for a colour grade copied from a reference video."""
    if g is None:
        return ""
    w = g.warmth
    return (f"eq=brightness={g.brightness:.3f}:contrast={g.contrast:.3f}:saturation={g.saturation:.3f},"
            f"colorbalance=rs={w * 0.6:.3f}:bs={-w * 0.6:.3f}:rm={w:.3f}:bm={-w:.3f}:rh={w * 0.4:.3f}:bh={-w * 0.4:.3f}")


CAPTION_SCALE = {"small": 0.75, "medium": 1.0, "large": 1.3}
# Final encoding: (largest short side or None, x264 preset, quality CRF, audio bitrate)
QUALITY = {"standard": (None, "veryfast", 20, "160k"), "best": (None, "medium", 17, "192k"),
           "small": (720, "veryfast", 26, "128k")}
CACHE_VERSION = 1  # raise when render_clip changes, so old pieces are not reused
WORKERS = max(1, min(3, (os.cpu_count() or 2) // 4))


def even(x: float) -> int:
    return max(2, int(x // 2) * 2)


def frames_of(c: Clip, fps: int) -> int:
    return max(1, round((c.end - c.start) * fps))


def video_filter(c: Clip, m: Media, p: EditPlan) -> str:
    W, H, n = p.width, p.height, frames_of(c, p.fps)
    ratio = W / H
    cw, ch = min(m.width, m.height * ratio), min(m.height, m.width / ratio)
    still = c.zoom.start == c.zoom.end
    z = c.zoom.start if still else 1.0
    cw, ch = cw / z, ch / z
    x = min(max(c.focus_x * m.width - cw / 2, 0), m.width - cw)
    y = min(max(c.focus_y * m.height - ch * 0.42, 0), m.height - ch)
    f = [f"fps={p.fps}", f"crop={even(cw)}:{even(ch)}:{int(x)}:{int(y)}"]
    if still:
        f.append(f"scale={W}:{H}:flags=bicubic:out_range=tv")
    else:
        # zoompan moves in whole pixels, so work at double size to keep the push smooth.
        fx, fy = (c.focus_x * m.width - x) / cw, (c.focus_y * m.height - y) / ch
        a, b = c.zoom.start, c.zoom.end
        f += [f"scale={W * 2}:{H * 2}:flags=bicubic:out_range=tv",
              f"zoompan=z='{a}+({b - a:.4f})*on/{n}':x='(iw-iw/zoom)*{fx:.4f}':y='(ih-ih/zoom)*{fy:.4f}'"
              f":d=1:s={W}x{H}:fps={p.fps}"]
    f += ["setsar=1", "format=yuv420p", "tpad=stop_mode=clone:stop_duration=1"]
    fade, length = min(FADE, n / p.fps / 3), n / p.fps
    if c.fade_in:
        f.append(f"fade=t=in:d={fade:.3f}")
    if c.fade_out:
        f.append(f"fade=t=out:st={length - fade:.3f}:d={fade:.3f}")
    return ",".join(f)


def render_clip(c: Clip, src: Path, m: Media, p: EditPlan, out: Path) -> None:
    n = frames_of(c, p.fps)
    length = n / p.fps
    if m.kind == "photo":  # a still picture, shown for as long as the clip lasts
        args = ["-loop", 1, "-framerate", p.fps, "-t", f"{length + 0.5:.3f}", "-i", src]
    else:
        args = ["-ss", f"{c.start:.3f}", "-t", f"{c.end - c.start + 0.5:.3f}", "-i", src]
    if not m.has_audio:
        args += ["-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo"]
    # A few milliseconds of fade remove the click a hard audio cut makes; fades to black take longer.
    fin = min(FADE if c.fade_in else 0.012, length / 4)
    fout = min(FADE if c.fade_out else 0.012, length / 4)
    audio = (f"aresample={AUDIO_RATE}:async=1:first_pts=0,aformat=channel_layouts=stereo,apad,"
             f"atrim=0:{length:.6f},volume={c.volume:.3f},"
             f"afade=t=in:d={fin:.4f},afade=t=out:st={length - fout:.4f}:d={fout:.4f}")
    args += ["-map", "0:v:0", "-map", "0:a:0" if m.has_audio else "1:a:0", "-vf", video_filter(c, m, p),
             "-af", audio, "-frames:v", n, "-threads", 4, "-c:v", "libx264", "-preset", "ultrafast", "-crf", 14,
             "-c:a", "pcm_s16le", out]
    ffmpeg.run(args)


def ass_time(t: float) -> str:
    cs = max(0, round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def escape(text: str) -> str:
    # Braces and backslashes are commands in the caption format.
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def caption_lines(p: EditPlan) -> list[tuple[float, float, str]]:
    """Place each caption on the output timeline, with the spoken word lit up."""
    spans, at = [], 0.0
    for c in p.clips:
        if c.enabled:
            spans.append((c, at))
            at += frames_of(c, p.fps) / p.fps
    total, shown = at, []
    for cap in p.captions:
        words = []
        for w in cap.words:
            mid = (w.start + w.end) / 2
            for c, offset in spans:
                if c.source == cap.source and c.start <= mid <= c.end:
                    words.append((offset + max(w.start, c.start) - c.start, offset + min(w.end, c.end) - c.start, w.text))
                    break
        if words:
            shown.append((sorted(words, key=lambda x: x[0]), cap.highlight))
    shown.sort(key=lambda s: s[0][0][0])
    out = []
    for i, (words, strong) in enumerate(shown):
        limit = shown[i + 1][0][0][0] if i + 1 < len(shown) else total
        last = min(words[-1][1] + 0.35, limit)
        colour = r"\1c&H4DD2FF&" if not strong else r"\1c&H66FF7A&"
        for j, (s, _, _) in enumerate(words):
            e = words[j + 1][0] if j + 1 < len(words) else last
            if e - s < 0.01:
                continue
            text = " ".join(f"{{{colour}}}{escape(t)}{{\\r}}" if k == j else escape(t)
                            for k, (_, _, t) in enumerate(words))
            out.append((s, e, text))
    return out


def write_captions(p: EditPlan, path: Path) -> None:
    short, tall = min(p.width, p.height), p.height > p.width
    size = round(short * (0.085 if tall else 0.065) * CAPTION_SCALE[p.caption_size])
    # ASS alignment: 2 is bottom centre, 5 middle, 8 top. Vertical videos keep clear of the app buttons.
    align = {"bottom": 2, "middle": 5, "top": 8}[p.caption_position]
    margin = round(p.height * ((0.24 if tall else 0.07) if align == 2 else (0.14 if tall else 0.07) if align == 8 else 0))
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {p.width}
PlayResY: {p.height}
WrapStyle: 0

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Default,Arial,{size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,{size * 0.07:.1f},0,{align},{round(p.width * .07)},{round(p.width * .07)},{margin},1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    body = "".join(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Default,,0,0,0,,{t}\n" for s, e, t in caption_lines(p))
    path.write_text(head + body, encoding="utf-8")


def piece_name(c: Clip, m: Media, p: EditPlan) -> str:
    """A name that changes whenever anything that shapes this clip's rendered piece changes."""
    what = {"v": CACHE_VERSION, "clip": c.model_dump(exclude={"id", "enabled", "kind"}), "media": m.model_dump(),
            "size": [p.width, p.height, p.fps]}
    return hashlib.sha1(json.dumps(what, sort_keys=True).encode()).hexdigest()[:20] + ".mkv"


def render(p: EditPlan, folder: Path, media: dict[str, Media], out: Path, progress=lambda f: None,
           quality: str = "standard", prune: bool = True) -> None:
    """Render clip by clip, so long videos never have to fit in memory.

    Each clip's piece is kept in "pieces", so after a change only the clips that changed are made again.
    prune removes pieces this render did not use.
    """
    work, pieces = folder / "work", folder / "pieces"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    pieces.mkdir(exist_ok=True)
    try:
        clips = [c for c in p.clips if c.enabled]
        names = [piece_name(c, media[c.source], p) for c in clips]
        todo = {n: c for n, c in zip(names, clips) if not (pieces / n).exists()}

        def make(c: Clip, name: str):
            tmp = work / ("new-" + name)
            render_clip(c, folder / c.source, media[c.source], p, tmp)
            os.replace(tmp, pieces / name)

        with ThreadPoolExecutor(WORKERS) as pool:
            jobs = [pool.submit(make, c, n) for n, c in todo.items()]
            try:
                for done, j in enumerate(as_completed(jobs), 1):
                    j.result()
                    progress(0.8 * done / len(jobs))
            except BaseException:
                pool.shutdown(cancel_futures=True)
                raise
        progress(0.8)
        if prune:
            for old in pieces.glob("*.mkv"):
                if old.name not in names:
                    old.unlink(missing_ok=True)
        (work / "list.txt").write_text("".join(f"file '../pieces/{n}'\n" for n in names))
        total = sum(frames_of(c, p.fps) for c in clips) / p.fps
        args, graph = ["-f", "concat", "-safe", 0, "-i", "list.txt"], []
        short, preset, crf, audio_rate = QUALITY[quality]
        picture = [f for f in (grade_filter(p.grade), LOOKS[p.look]) if f]
        if p.show_captions and p.captions:  # captions go on after the look, so they keep their colours
            write_captions(p, work / "captions.ass")
            picture.append("ass=captions.ass")
        if short and min(p.width, p.height) > short:  # a smaller file to share: shrink after the captions
            k = short / min(p.width, p.height)
            picture.append(f"scale={even(p.width * k)}:{even(p.height * k)}:flags=bicubic")
        graph.append("[0:v]" + ",".join([*picture, "format=yuv420p"]) + "[v]")
        sound = "[0:a]"
        if p.music:
            # The song is cut to the video's length and fades out with it; the clips' sound plays under it.
            args += ["-ss", f"{p.music.start:.3f}", "-i", folder / p.music.source]
            fade = min(MUSIC_FADE, total / 3)
            graph.append(f"[1:a]aresample={AUDIO_RATE},aformat=channel_layouts=stereo,apad,atrim=0:{total:.4f},"
                         f"volume={p.music.volume:.3f},afade=t=out:st={total - fade:.4f}:d={fade:.4f}[m]")
            graph.append("[0:a][m]amix=inputs=2:duration=first:normalize=0[mix]")
            sound = "[mix]"
        if p.music or any(media[c.source].has_audio and c.volume > 0 for c in clips):
            graph.append(f"{sound}loudnorm=I=-16:TP=-1.5:LRA=11,aresample={AUDIO_RATE}[a]")
        else:
            graph.append(f"{sound}anull[a]")
        args += ["-filter_complex_threads", os.cpu_count() or 4, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]"]
        ffmpeg.run([*args, "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", audio_rate, "-movflags", "+faststart", "out.mp4"], cwd=work)
        os.replace(work / "out.mp4", out)
        progress(1.0)
    finally:
        shutil.rmtree(work, ignore_errors=True)
