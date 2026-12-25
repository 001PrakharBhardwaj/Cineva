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
CACHE_VERSION = 2  # raise when render_clip changes, so old pieces are not reused
XFADE = {"dissolve": "fade", "fade_black": "fadeblack", "slide": "slideleft", "wipe": "smoothleft", "zoom": "zoomin",
         "whip": "hblur"}  # FFmpeg's names for each transition
PUNCH, PUNCH_IN, PUNCH_OUT = 0.1, 0.07, 0.23  # a beat zoom: how far, and seconds to push in and to come back
WORKERS = max(1, min(3, (os.cpu_count() or 2) // 4))


def even(x: float) -> int:
    return max(2, int(x // 2) * 2)


def frames_of(c: Clip, fps: int) -> int:
    return max(1, round((c.end - c.start) * fps))


def punches(c: Clip, fps: int, head: int) -> str:
    """Extra zoom for the beat zooms: a quick push in and back, at each punch."""
    up, down = max(1, round(PUNCH_IN * fps)), max(1, round(PUNCH_OUT * fps))
    terms = []
    for t in c.punches:
        f = head + round(t * fps)
        terms.append(f"{PUNCH}*if(between(on,{f},{f + up}),(on-{f})/{up},"
                     f"if(between(on,{f + up},{f + up + down}),1-(on-{f + up})/{down},0))")
    return "+" + "+".join(terms) if terms else ""


def video_filter(c: Clip, m: Media, p: EditPlan, head: int = 0, tail: int = 0, pad: int = 0) -> str:
    """head and tail are extra frames before and after the clip, overlapped by transitions.
    pad of them are a held first frame, where the video has no footage before the clip."""
    W, H, n = p.width, p.height, frames_of(c, p.fps)
    total = head + n + tail
    ratio = W / H
    cw, ch = min(m.width, m.height * ratio), min(m.height, m.width / ratio)
    still = c.zoom.start == c.zoom.end and not c.punches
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
              f"zoompan=z='{a}+({b - a:.4f})*on/{total}{punches(c, p.fps, head)}'"
              f":x='(iw-iw/zoom)*{fx:.4f}':y='(ih-ih/zoom)*{fy:.4f}':d=1:s={W}x{H}:fps={p.fps}"]
    f += ["setsar=1", "format=yuv420p"]
    if pad:
        f.insert(1, f"tpad=start_mode=clone:start={pad}")
    f.append(f"tpad=stop_mode=clone:stop_duration={tail / p.fps + 1:.3f}")
    fade, start, end = min(FADE, n / p.fps / 3), head / p.fps, (head + n) / p.fps
    if c.fade_in:
        f.append(f"fade=t=in:st={start:.3f}:d={fade:.3f}")
    if c.fade_out:
        f.append(f"fade=t=out:st={end - fade:.3f}:d={fade:.3f}")
    return ",".join(f)


def render_clip(c: Clip, src: Path, m: Media, p: EditPlan, out: Path, head: int = 0, tail: int = 0) -> None:
    """One clip as a piece of video. Its sound is the clip alone; its picture has head and tail frames
    more, for the transitions on either side to overlap."""
    n = frames_of(c, p.fps)
    length = n / p.fps
    total = head + n + tail
    pad, offset = 0, 0.0  # frames to hold where the footage starts too late; where the clip's sound starts
    if m.kind == "photo":  # a still picture, shown for as long as the clip lasts
        args = ["-loop", 1, "-framerate", p.fps, "-t", f"{total / p.fps + 0.5:.3f}", "-i", src]
    else:
        want = c.start - head / p.fps
        start = max(0.0, want)
        pad, offset = round((start - want) * p.fps), c.start - start
        args = ["-ss", f"{start:.3f}", "-t", f"{c.end - start + tail / p.fps + 0.5:.3f}", "-i", src]
    if not m.has_audio:
        args += ["-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo"]
    # A few milliseconds of fade remove the click a hard audio cut makes; fades to black take longer.
    fin = min(FADE if c.fade_in else 0.012, length / 4)
    fout = min(FADE if c.fade_out else 0.012, length / 4)
    audio = (f"aresample={AUDIO_RATE}:async=1:first_pts=0,aformat=channel_layouts=stereo,apad,"
             f"atrim={offset:.6f}:{offset + length:.6f},asetpts=PTS-STARTPTS,volume={c.volume:.3f},"
             f"afade=t=in:d={fin:.4f},afade=t=out:st={length - fout:.4f}:d={fout:.4f}")
    args += ["-map", "0:v:0", "-map", "0:a:0" if m.has_audio else "1:a:0",
             "-vf", video_filter(c, m, p, head, tail, pad), "-af", audio, "-frames:v", total, "-threads", 4, "-c:v", "libx264", "-preset", "ultrafast", "-crf", 14,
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


# Lettering of titles: font, bold, italic, letter spacing, size compared with the bold style, and how wide a
# letter is compared with its height (to keep a long title on the screen).
TITLE_FONTS = {"bold": ("Arial Black", -1, 0, 1, 1.0, 0.72), "elegant": ("Georgia", 0, -1, 1, 1.0, 0.55),
               "minimal": ("Segoe UI Light", 0, 0, 4, 0.9, 0.6)}


def title_lines(p: EditPlan) -> list[tuple[float, float, str]]:
    """Every title as a line of the caption file: placed, sized to fit, fading in with a slight grow."""
    from .ai.titles import shown
    font, bold, italic, spacing, scale, wide = TITLE_FONTS[p.title_style]
    short, tall = min(p.width, p.height), p.height > p.width
    out = []
    for t, s, e in shown(p):
        want = short * (0.13 if tall else 0.11) * scale * (0.6 if t.kind == "text" else 1)
        fit = lambda letters: 0.88 * p.width / (max(letters, 1) * wide + spacing * letters / 40)
        words, lines = escape(t.text), [escape(t.text)]
        if fit(len(words)) < 0.8 * want and " " in words:
            # Too long for one line at a good size: two balanced lines read better than small letters.
            gaps = [i for i, ch in enumerate(words) if ch == " "]
            cut = min(gaps, key=lambda i: abs(i - len(words) / 2))
            lines = [words[:cut], words[cut + 1:]]
        size = max(short * (0.06 if t.kind != "text" else 0.045), min(want, fit(max(map(len, lines)))))
        sub = max(short * 0.045, size * 0.5)
        y = {"top": 0.2 if tall else 0.17, "middle": 0.5, "bottom": 0.7 if tall else 0.8}[t.position] * p.height
        fade = min(350, round((e - s) * 1000 / 4))
        # Thin letters get a soft glow instead of a hard outline, which looks dirty on them.
        edge = (rf"\bord{size * 0.05:.1f}\shad{size * 0.04:.1f}\4a&H80&" if bold or italic
                else rf"\bord{size * 0.05:.1f}\3a&H60&\blur{size * 0.08:.1f}\shad0")
        tags = (rf"{{\an5\pos({p.width / 2:.0f},{y:.0f})\fn{font}\b{1 if bold else 0}\i{1 if italic else 0}"
                rf"\fsp{spacing}\fs{size:.0f}{edge}"
                rf"\fad({fade},{fade})\fscx94\fscy94\t(0,{fade * 2},\fscx100\fscy100)}}")
        text = tags + r"\N".join(lines)
        if t.sub:
            text += rf"\N{{\fs{sub:.0f}\b0\fsp{spacing + 1}\bord{sub * 0.06:.1f}}}" + escape(t.sub)
        out.append((s, e, text))
    return out


def write_captions(p: EditPlan, path: Path) -> bool:
    """The captions and titles, as one file for the renderer. False when there is nothing to show."""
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
    lines = caption_lines(p) if p.show_captions and p.captions else []
    titles = title_lines(p)
    if not lines and not titles:
        return False
    body = "".join(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Default,,0,0,0,,{t}\n" for s, e, t in lines)
    body += "".join(f"Dialogue: 1,{ass_time(s)},{ass_time(e)},Default,,0,0,0,,{t}\n" for s, e, t in titles)
    path.write_text(head + body, encoding="utf-8")
    return True


def piece_name(c: Clip, m: Media, p: EditPlan, head: int, tail: int) -> str:
    """A name that changes whenever anything that shapes this clip's rendered piece changes."""
    clip = c.model_dump(exclude={"id", "enabled", "kind", "transition", "transition_seconds"})
    what = {"v": CACHE_VERSION, "clip": clip, "media": m.model_dump(), "size": [p.width, p.height, p.fps],
            "handles": [head, tail]}
    return hashlib.sha1(json.dumps(what, sort_keys=True).encode()).hexdigest()[:20] + ".mkv"


def join(clips: list[Clip], names: list[str], heads: list[int], tails: list[int], fps: int):
    """Inputs and filters that join the pieces, with a transition wherever a clip has one."""
    args = [x for n in names for x in ("-i", f"../pieces/{n}")]
    # Every piece on the same clock first: xfade refuses inputs whose time units differ.
    graph = [f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS[p{i}]" for i in range(len(clips))]
    acc, length = "[p0]", heads[0] + frames_of(clips[0], fps) + tails[0]
    for i in range(1, len(clips)):
        frames = heads[i] + frames_of(clips[i], fps) + tails[i]
        if heads[i]:
            d = 2 * heads[i]
            graph.append(f"{acc}[p{i}]xfade=transition={XFADE[clips[i].transition]}:duration={d / fps:.6f}"
                         f":offset={(length - d) / fps:.6f}[x{i}]")
            length += frames - d
        else:
            graph.append(f"{acc}[p{i}]concat=n=2:v=1:a=0,settb=AVTB[x{i}]")
            length += frames
        acc = f"[x{i}]"
    graph.append(f"{acc}null[joined]")
    graph.append("".join(f"[{i}:a]" for i in range(len(clips))) + f"concat=n={len(clips)}:v=0:a=1[sound]")
    return args, graph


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
        # Each transition is centred on its cut: the shot before it runs on by half of it, the shot after
        # starts half of it early. The video keeps its length, so cuts stay on the beat and captions in place.
        half = [0] + [max(1, round(c.transition_seconds * p.fps / 2)) if c.transition != "cut" else 0
                      for c in clips[1:]]
        heads, tails = half, half[1:] + [0]
        names = [piece_name(c, media[c.source], p, h, t) for c, h, t in zip(clips, heads, tails)]
        todo = {n: (c, h, t) for n, c, h, t in zip(names, clips, heads, tails) if not (pieces / n).exists()}

        def make(c: Clip, name: str, head: int, tail: int):
            tmp = work / ("new-" + name)
            render_clip(c, folder / c.source, media[c.source], p, tmp, head, tail)
            os.replace(tmp, pieces / name)

        with ThreadPoolExecutor(WORKERS) as pool:
            jobs = [pool.submit(make, c, n, h, t) for n, (c, h, t) in todo.items()]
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
        total = sum(frames_of(c, p.fps) for c in clips) / p.fps
        if any(half):
            args, graph = join(clips, names, heads, tails, p.fps)
        else:  # only cuts: the pieces simply follow each other
            (work / "list.txt").write_text("".join(f"file '../pieces/{n}'\n" for n in names))
            args, graph = ["-f", "concat", "-safe", 0, "-i", "list.txt"], ["[0:v]null[joined]", "[0:a]anull[sound]"]
        song = len(args) // 2 if any(half) else 1  # the input number the song will have
        short, preset, crf, audio_rate = QUALITY[quality]
        picture = [f for f in (grade_filter(p.grade), LOOKS[p.look]) if f]
        if write_captions(p, work / "captions.ass"):  # captions and titles go on after the look, so they keep their colours
            picture.append("ass=captions.ass")
        if short and min(p.width, p.height) > short:  # a smaller file to share: shrink after the captions
            k = short / min(p.width, p.height)
            picture.append(f"scale={even(p.width * k)}:{even(p.height * k)}:flags=bicubic")
        graph.append("[joined]" + ",".join([*picture, "format=yuv420p"]) + "[v]")
        sound = "[sound]"
        if p.music:
            # The song is cut to the video's length and fades out with it; the clips' sound plays under it.
            args += ["-ss", f"{p.music.start:.3f}", "-i", folder / p.music.source]
            fade = min(MUSIC_FADE, total / 3)
            graph.append(f"[{song}:a]aresample={AUDIO_RATE},aformat=channel_layouts=stereo,apad,atrim=0:{total:.4f},"
                         f"volume={p.music.volume:.3f},afade=t=out:st={total - fade:.4f}:d={fade:.4f}[m]")
            graph.append("[sound][m]amix=inputs=2:duration=first:normalize=0[mix]")
            sound = "[mix]"
        if p.music or any(media[c.source].has_audio and c.volume > 0 for c in clips):
            graph.append(f"{sound}loudnorm=I=-16:TP=-1.5:LRA=11,aresample={AUDIO_RATE}[a]")
        else:
            graph.append(f"{sound}anull[a]")
        args += ["-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]"]
        ffmpeg.run([*args, "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", audio_rate, "-movflags", "+faststart", "out.mp4"], cwd=work)
        os.replace(work / "out.mp4", out)
        progress(1.0)
    finally:
        shutil.rmtree(work, ignore_errors=True)
