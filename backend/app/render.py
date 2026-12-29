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
    # Old film: blacks lifted and whites dimmed a little, warm, with moving grain and dark corners.
    "film": "curves=all='0/0.06 0.5/0.52 1/0.94',colorbalance=rs=0.05:bs=-0.04:rh=0.05:bh=-0.05,"
            "eq=saturation=0.88:contrast=1.04,noise=alls=10:allf=t+u,vignette=PI/5",
    # A home video tape: colours bleed apart, soft and over-saturated, with noise.
    "vhs": "rgbashift=rh=4:bh=-4,eq=saturation=1.3:contrast=0.94:brightness=0.02,gblur=sigma=0.7,"
           "noise=alls=16:allf=t+u,vignette=PI/6",
    # The blockbuster grade: blue-green shadows, orange skin and highlights.
    "teal_orange": "colorbalance=rs=-0.09:gs=0.02:bs=0.11:rh=0.09:gh=0.02:bh=-0.09,eq=contrast=1.08:saturation=1.12",
    # Cold night: deep blacks, blue-green shadows and light, little colour, as in music videos shot at night.
    "teal_night": "eq=contrast=1.16:brightness=-0.035:saturation=0.72:gamma=0.95,"
                  "colorbalance=rs=-0.12:gs=0.02:bs=0.07:rm=-0.09:gm=0.03:bm=0.05:rh=-0.05:gh=0.02:bh=0.03,vignette=PI/4.5",
    # Night in the city: deep blacks, lights pushed towards red and magenta.
    "neon": "eq=contrast=1.12:brightness=-0.03:saturation=1.18,colorbalance=rs=0.07:gs=-0.05:bs=0.06:rm=0.05:gm=-0.04:bm=0.05,"
            "vignette=PI/5",
}
def grade_filter(g) -> str:
    """FFmpeg filters for a colour grade copied from a reference video."""
    if g is None:
        return ""
    w = g.warmth
    return (f"eq=brightness={g.brightness:.3f}:contrast={g.contrast:.3f}:saturation={g.saturation:.3f},"
            f"colorbalance=rs={w * 0.6:.3f}:bs={-w * 0.6:.3f}:rm={w:.3f}:bm={-w:.3f}:rh={w * 0.4:.3f}:bh={-w * 0.4:.3f}")


def adjust_filter(a) -> str:
    """FFmpeg filters for the user's own adjustments: each slider from -1 (or 0) to 1, 0 changing nothing."""
    if a is None or a.plain():
        return ""
    f = []
    if a.exposure or a.contrast or a.saturation:
        f.append(f"eq=brightness={a.exposure * 0.1:.3f}:gamma={2 ** (a.exposure * 0.7):.3f}"
                 f":contrast={1 + a.contrast * 0.45:.3f}:saturation={1 + a.saturation:.3f}")
    if a.vibrance:
        f.append(f"vibrance=intensity={a.vibrance * 0.9:.3f}")
    if a.warmth or a.tint:
        w, t = a.warmth, a.tint
        f.append(f"colorbalance=rs={w * 0.06:.3f}:bs={-w * 0.06:.3f}:rm={w * 0.12 + t * 0.05:.3f}:gm={-t * 0.1:.3f}"
                 f":bm={-w * 0.12 + t * 0.05:.3f}:rh={w * 0.04:.3f}:bh={-w * 0.04:.3f}")
    if a.shadows or a.highlights or a.fade:
        black, white = a.fade * 0.2, 1 - a.fade * 0.04
        low, high = 0.25 + a.shadows * 0.1 + a.fade * 0.08, 0.75 + a.highlights * 0.1
        f.append(f"curves=all='0/{black:.3f} 0.25/{low:.3f} 0.75/{min(high, 0.99):.3f} 1/{white:.3f}'")
    if a.sharpen:
        f.append(f"unsharp=5:5:{a.sharpen * 1.4:.2f}")
    if a.vignette:
        f.append(f"vignette=angle={0.25 + a.vignette * 0.7:.3f}")
    if a.grain:
        f.append(f"noise=alls={round(4 + a.grain * 26)}:allf=t+u")
    return ",".join(f)


def shot_effect(effect: str, W: int, H: int) -> list[str]:
    """Filters for a shot's own effect, at the video's size."""
    k = max(3, round(W * 0.008))
    return {
        "none": [],
        "black_and_white": ["hue=s=0", "eq=contrast=1.12"],
        "sepia": ["colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131"],
        "rgb_split": [f"rgbashift=rh=-{k}:bh={k}"],
        # Soft light blooming around everything, a little hazy.
        "dreamy": ["format=gbrp", "split[dra][drb]", f"[drb]scale={even(W / 4)}:{even(H / 4)},gblur=sigma={max(2, W // 160)},"
                   f"scale={W}:{H}[drc]", "[dra][drc]blend=all_mode=screen:all_opacity=0.5", "format=yuv420p"],
        "blur": [f"gblur=sigma={max(2, W // 90)}"],
        "pixelate": [f"scale={even(W / 28)}:{even(H / 28)}:flags=area", f"scale={W}:{H}:flags=neighbor"],
        "negative": ["negate"],
        # Two colours: deep purple shadows, pink light.
        "duotone": ["hue=s=0", "format=gbrp", "lutrgb=r='40+val*0.85':g='18+val*0.47':b='90+val*0.6'", "format=yuv420p"],
        "mirror": ["split[mra][mrb]", "[mrb]crop=iw/2:ih:0:0,hflip[mrc]", "[mra][mrc]overlay=x=main_w/2:y=0"],
    }[effect]


def fitted(fit: str, W: int, H: int) -> list[str]:
    """The whole picture inside a W by H frame, over a blurred, darkened copy of itself or black."""
    if fit == "black":
        return [f"scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2",
                f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black"]
    return ["split[fta][ftb]",
            f"[ftb]scale={even(W / 4)}:{even(H / 4)}:force_original_aspect_ratio=increase,crop={even(W / 4)}:{even(H / 4)},"
            f"gblur=sigma={max(4, W // 60)},eq=brightness=-0.08:saturation=0.9,scale={W}:{H}[ftc]",
            f"[fta]scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2[ftd]",
            "[ftc][ftd]overlay=x=(main_w-overlay_w)/2:y=(main_h-overlay_h)/2"]


CAPTION_SCALE = {"small": 0.75, "medium": 1.0, "large": 1.3}
# Final encoding: (largest short side or None, x264 preset, quality CRF, audio bitrate)
QUALITY = {"standard": (None, "veryfast", 20, "160k"), "best": (None, "medium", 17, "192k"),
           "small": (720, "veryfast", 26, "128k")}
CACHE_VERSION = 3  # raise when render_clip changes, so old pieces are not reused
XFADE = {"dissolve": "fade", "fade_black": "fadeblack", "slide": "slideleft", "wipe": "smoothleft", "zoom": "zoomin",
         "whip": "hblur", "flash": "fadewhite"}  # FFmpeg's names for each transition
OVERLAPS = set(XFADE)  # transitions that blend two shots; a glitch is a cut, hit by an effect
SHAKE_SECONDS, GLITCH_SECONDS = 0.32, 0.16  # how long a jolt of the camera, and a glitch, last
FLASH_SECONDS, LEAK_SECONDS = 0.28, 1.1  # how long a flash and a light leak last
SHAKE_CROP = 0.92  # the shaking picture is cropped in this far, so its edges never show
PUNCH, PUNCH_IN, PUNCH_OUT = 0.1, 0.07, 0.23  # a beat zoom: how far, and seconds to push in and to come back
WORKERS = max(1, min(3, (os.cpu_count() or 2) // 4))


def even(x: float) -> int:
    return max(2, int(x // 2) * 2)


WIDESCREEN = 2.39  # the shape of the picture between widescreen bars, as in cinema


def pic_size(p: EditPlan) -> tuple[int, int]:
    """The size of the moving picture: the whole frame, or with widescreen bars the strip between them."""
    if p.letterbox and p.width / p.height < WIDESCREEN - 0.05:
        return p.width, even(p.width / WIDESCREEN)
    return p.width, p.height


def frames_of(c: Clip, fps: int) -> int:
    return max(1, round(c.seconds() * fps))


def punches(c: Clip, fps: int, head: int) -> str:
    """Extra zoom for the beat zooms: a quick push in and back, at each punch."""
    up, down = max(1, round(PUNCH_IN * fps)), max(1, round(PUNCH_OUT * fps))
    terms = []
    for t in c.punches:
        f = head + round(t * fps)
        terms.append(f"{PUNCH}*if(between(on,{f},{f + up}),(on-{f})/{up},"
                     f"if(between(on,{f + up},{f + up + down}),1-(on-{f + up})/{down},0))")
    return "+" + "+".join(terms) if terms else ""


def tempo(speed: float) -> list[str]:
    """atempo filters for a speed: each one takes 0.5 to 2."""
    out = []
    while speed > 2.0001:
        out.append("atempo=2")
        speed /= 2
    while speed < 0.4999:
        out.append("atempo=0.5")
        speed /= 0.5
    if abs(speed - 1) > 1e-3:
        out.append(f"atempo={speed:.4f}")
    return out


class Timing:
    """Where a piece's footage starts, and how source seconds become seconds of the piece.

    The piece starts `lead` source seconds before the clip (footage for a transition), at the clip's first
    speed; after the clip its last speed carries on (footage for the next transition)."""

    def __init__(self, c: Clip, start: float):
        self.c, self.start, self.lead = c, start, c.start - start
        self.s0, self.s1 = c.speed, c.speed_to or c.speed

    def piece_time(self, t: float) -> float:
        """Seconds into the piece at which source time t is shown (before any held first frames)."""
        c, u = self.c, t - self.start
        if u <= self.lead:
            return u / self.s0
        if t <= c.end:
            return self.lead / self.s0 + c.out_at(t)
        return self.lead / self.s0 + c.played() + (t - c.end) / self.s1

    def setpts(self) -> str:
        """The same mapping as an FFmpeg expression of the frame's source time T."""
        c = self.c
        if not c.speed_to or abs(self.s1 - self.s0) < 1e-6:
            return f"setpts=(PTS-STARTPTS)/{self.s0:.6f}"
        a, n, T = self.lead, c.end - c.start, c.played()
        k = (self.s1 - self.s0) / T
        x = "((PTS-STARTPTS)*TB)"  # the frame's source seconds since the piece starts
        head = a / self.s0
        ramp = f"{head:.6f}+(sqrt({self.s0 * self.s0:.6f}+2*{k:.6f}*({x}-{a:.6f}))-{self.s0:.6f})/{k:.6f}"
        tail = f"{head + T:.6f}+({x}-{a + n:.6f})/{self.s1:.6f}"
        return f"setpts='if(lte({x},{a:.6f}),{x}/{self.s0:.6f},if(lte({x},{a + n:.6f}),{ramp},{tail}))/TB'"


def path_expr(points: list[tuple[float, float]], lo: float, hi: float) -> str:
    """A crop position that moves in straight lines between (piece time, position) points."""
    pts = sorted(points)
    expr = f"{pts[-1][1]:.1f}"
    for (t0, v0), (t1, v1) in reversed(list(zip(pts, pts[1:]))):
        if t1 - t0 < 1e-3:
            continue
        expr = f"if(lt(t,{t1:.3f}),{v0:.1f}+({v1 - v0:.1f})*(t-{t0:.3f})/{t1 - t0:.3f},{expr})"
    expr = f"if(lt(t,{pts[0][0]:.3f}),{pts[0][1]:.1f},{expr})"
    return f"clip({expr},{lo:.1f},{hi:.1f})"


def smooth_path(path: list[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    """Faces are found twice a second, a little unsteadily: average each point with its neighbours."""
    if len(path) < 3:
        return list(path)
    out = []
    for i, (t, _, _) in enumerate(path):
        near = path[max(0, i - 1):i + 2]
        out.append((t, sum(p[1] for p in near) / len(near), sum(p[2] for p in near) / len(near)))
    return out


def video_filter(c: Clip, m: Media, p: EditPlan, head: int = 0, tail: int = 0, pad: int = 0,
                 timing: Timing | None = None, trf: str | None = None) -> str:
    """head and tail are extra frames before and after the clip, overlapped by transitions.
    pad of them are a held first frame, where the video has no footage before the clip."""
    (W, H), n = pic_size(p), frames_of(c, p.fps)
    total = head + n + tail
    ratio = W / H
    cw, ch = min(m.width, m.height * ratio), min(m.height, m.width / ratio)
    still = c.zoom.start == c.zoom.end and not c.punches
    z = c.zoom.start if still else 1.0
    cw, ch = cw / z, ch / z
    x = min(max(c.focus_x * m.width - cw / 2, 0), m.width - cw)
    y = min(max(c.focus_y * m.height - ch * 0.42, 0), m.height - ch)
    f = []
    if trf:
        # Steadied against the camera's own shake; optzoom crops in just enough to hide the moving edges.
        f.append(f"vidstabtransform=input={trf}:smoothing=12:optzoom=1:interpol=bicubic,unsharp=5:5:0.4")
    slow = 1.0
    if timing is not None:
        f.append(timing.setpts())
        slow = min(timing.s0, timing.s1)
        if c.hold:
            f.append(f"trim=end={timing.lead / timing.s0 + c.played():.4f}")  # the rest is the frozen frame
    # Slowed footage has fewer frames than the video needs: blend between them rather than repeat them.
    f.append(f"framerate=fps={p.fps}" if m.kind == "video" and m.fps * slow < p.fps * 0.9 else f"fps={p.fps}")
    if pad:
        f.append(f"tpad=start_mode=clone:start={pad}")
    xs, ys = f"{int(x)}", f"{int(y)}"
    # Whole, not cropped: only where the shot's shape is not already the video's.
    whole = c.fit != "fill" and abs(m.width / m.height - ratio) > 0.02
    if whole:
        a, b = (c.zoom.start, c.zoom.end) if not still else (1.0, 1.0)
        if still:
            f += fitted(c.fit, W, H)
            if z > 1:
                f.append(f"crop={even(W / z)}:{even(H / z)},scale={W}:{H}:flags=bicubic")
        else:
            f += fitted(c.fit, W * 2, H * 2)
            f.append(f"zoompan=z='{a}+({b - a:.4f})*on/{total}{punches(c, p.fps, head)}'"
                     f":x='(iw-iw/zoom)*0.5':y='(ih-ih/zoom)*0.5':d=1:s={W}x{H}:fps={p.fps}")
    elif c.path and timing is not None and m.kind == "video":
        # Follow the face: the crop moves between the points where it was found.
        pts = smooth_path(c.path)
        shift = pad / p.fps
        xs = "'" + path_expr([(shift + timing.piece_time(t), px * m.width - cw / 2) for t, px, _ in pts], 0, m.width - cw) + "'"
        ys = "'" + path_expr([(shift + timing.piece_time(t), py * m.height - ch * 0.42) for t, _, py in pts], 0, m.height - ch) + "'"
    if whole:
        pass
    elif still:
        f.append(f"crop={even(cw)}:{even(ch)}:{xs}:{ys}")
        f.append(f"scale={W}:{H}:flags=bicubic:out_range=tv")
    else:
        f.append(f"crop={even(cw)}:{even(ch)}:{xs}:{ys}")
        # zoompan moves in whole pixels, so work at double size to keep the push smooth.
        fx, fy = (c.focus_x * m.width - x) / cw, (c.focus_y * m.height - y) / ch
        if c.path:
            fx, fy = 0.5, 0.42  # the crop already follows the face
        a, b = c.zoom.start, c.zoom.end
        f += [f"scale={W * 2}:{H * 2}:flags=bicubic:out_range=tv",
              f"zoompan=z='{a}+({b - a:.4f})*on/{total}{punches(c, p.fps, head)}'"
              f":x='(iw-iw/zoom)*{fx:.4f}':y='(ih-ih/zoom)*{fy:.4f}':d=1:s={W}x{H}:fps={p.fps}"]
    if c.mirror:
        f.append("hflip")
    f += shot_effect(c.effect, W, H)
    if c.reverse:  # played backwards: the frames, already at the video's size, in the opposite order
        f.append("reverse")
    f += ["setsar=1", "format=yuv420p"]
    f.append(f"tpad=stop_mode=clone:stop_duration={(tail + round(c.hold * p.fps)) / p.fps + 1:.3f}")
    fade, start, end = min(FADE, n / p.fps / 3), head / p.fps, (head + n) / p.fps
    if c.fade_in:
        f.append(f"fade=t=in:st={start:.3f}:d={fade:.3f}")
    if c.fade_out:
        f.append(f"fade=t=out:st={end - fade:.3f}:d={fade:.3f}")
    # A filter starting with a [label] begins a new chain of the graph (the effects that blend copies of the shot).
    return "".join((";" if x.startswith("[") else ",") + x for x in f)[1:]


def render_clip(c: Clip, src: Path, m: Media, p: EditPlan, out: Path, head: int = 0, tail: int = 0) -> None:
    """One clip as a piece of video. Its sound is the clip alone; its picture has head and tail frames
    more, for the transitions on either side to overlap."""
    n = frames_of(c, p.fps)
    length = n / p.fps
    total = head + n + tail
    src, work = Path(src).resolve(), Path(out).resolve().parent
    pad, offset, timing, trf = 0, 0.0, None, None  # frames to hold where the footage starts too late; where the clip's sound starts
    if m.kind == "photo":  # a still picture, shown for as long as the clip lasts
        args = ["-loop", 1, "-framerate", p.fps, "-t", f"{total / p.fps + 0.5:.3f}", "-i", src]
    else:
        s0, s1 = c.speed, c.speed_to or c.speed
        want = c.start - head / p.fps * s0
        start = max(0.0, want)
        pad, offset = round((start - want) / s0 * p.fps), c.start - start
        timing = Timing(c, start)
        after = 0.0 if c.hold else tail / p.fps * s1
        read = ["-ss", f"{start:.3f}", "-t", f"{c.end - start + after + 0.5:.3f}", "-i", src]
        args = read
        if c.steady:
            trf = Path(out).stem.removeprefix("new-")[:20] + ".trf"
            ffmpeg.run([*read, "-map", "0:v:0", "-vf", f"vidstabdetect=shakiness=6:accuracy=9:result={trf}",
                        "-f", "null", "-"], cwd=work)
    if not m.has_audio:
        args += ["-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo"]
    # A few milliseconds of fade remove the click a hard audio cut makes; fades to black take longer.
    fin = min(FADE if c.fade_in else 0.012, length / 4)
    fout = min(FADE if c.fade_out else 0.012, length / 4)
    played = c.end - c.start if m.kind == "video" else length
    volume = 0.0 if c.speed_to else c.volume  # a ramp's sound would warble: it plays silent
    speed = tempo(c.speed) if m.kind == "video" and not c.speed_to else []
    audio = ",".join([f"aresample={AUDIO_RATE}:async=1:first_pts=0,aformat=channel_layouts=stereo,apad",
                      f"atrim={offset:.6f}:{offset + played:.6f},asetpts=PTS-STARTPTS", *speed,
                      *(["areverse"] if c.reverse else []),
                      f"apad,atrim=0:{length:.6f},asetpts=PTS-STARTPTS,volume={volume:.3f}",
                      f"afade=t=in:d={fin:.4f},afade=t=out:st={length - fout:.4f}:d={fout:.4f}"])
    args += ["-map", "0:v:0", "-map", "0:a:0" if m.has_audio else "1:a:0",
             "-vf", video_filter(c, m, p, head, tail, pad, timing, trf), "-af", audio, "-frames:v", total,
             "-threads", 4, "-c:v", "libx264", "-preset", "ultrafast", "-crf", 14, "-c:a", "pcm_s16le", out.resolve()]
    try:
        ffmpeg.run(args, cwd=work)
    finally:
        if trf:
            (work / trf).unlink(missing_ok=True)


def ass_time(t: float) -> str:
    cs = max(0, round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def escape(text: str) -> str:
    # Braces and backslashes are commands in the caption format.
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def caption_px(p: EditPlan) -> int:
    short, tall = min(p.width, p.height), p.height > p.width
    return round(short * (0.085 if tall else 0.065) * CAPTION_SCALE[p.caption_size])


POP_WORDS, POP_LETTERS = 3, 16  # a "pop" caption shows at most this many words, or letters
HIGHLIGHT, STRONG = r"\1c&H4DD2FF&", r"\1c&H66FF7A&"  # the spoken word: yellow, or green in a highlight


def lit(p: EditPlan, strong: bool) -> str:
    """The colour of the word being said."""
    if strong:
        return STRONG
    return rf"\1c{ass_colour(p.caption_highlight)}" if p.caption_highlight else HIGHLIGHT


def caption_place(p: EditPlan) -> str:
    """Where the user dragged the captions to, as a command; empty where they stay in their position."""
    if p.caption_x is None and p.caption_y is None:
        return ""
    x = (p.caption_x if p.caption_x is not None else 0.5) * p.width
    y = (p.caption_y if p.caption_y is not None else 0.5) * p.height
    return rf"{{\an5\pos({x:.0f},{y:.0f})}}"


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
                    words.append((offset + c.out_at(max(w.start, c.start)), offset + c.out_at(min(w.end, c.end)), w.text))
                    break
        if words:
            shown.append((sorted(words, key=lambda x: x[0]), cap.highlight))
    shown.sort(key=lambda s: s[0][0][0])
    if p.caption_style != "line":
        return pop_lines(p, shown, total)
    out, place = [], caption_place(p)
    for i, (words, strong) in enumerate(shown):
        limit = shown[i + 1][0][0][0] if i + 1 < len(shown) else total
        last = min(words[-1][1] + 0.35, limit)
        colour = lit(p, strong)
        for j, (s, _, _) in enumerate(words):
            e = words[j + 1][0] if j + 1 < len(words) else last
            if e - s < 0.01:
                continue
            text = " ".join(f"{{{colour}}}{escape(t)}{{\\r}}" if k == j else escape(t)
                            for k, (_, _, t) in enumerate(words))
            out.append((s, e, place + text))
    return out


def pop_lines(p: EditPlan, shown, total: float) -> list[tuple[float, float, str]]:
    """Captions a few words at a time ("pop") or one word at a time ("word"), big and in capitals. Each group
    pops in as its first word is said, and the spoken word is lit up."""
    from .lettering import font as library_font
    one = p.caption_style == "word"
    size = round(caption_px(p) * (1.45 if one else 1.2))
    lib = library_font(p.caption_font)
    # Capitals in Arial bold are about 0.7 of their height wide: a group fits on one line of the picture.
    wide = lib.wide * lib.grow * 1.25 if lib else 0.7
    letters = min(POP_LETTERS, max(7, int(p.width * 0.86 / (size * wide))))
    plain = ass_colour(p.caption_color) if p.caption_color else "&HFFFFFF&"
    place = caption_place(p)
    groups = []  # (words, strong, end of the caption)
    for i, (words, strong) in enumerate(shown):
        limit = shown[i + 1][0][0][0] if i + 1 < len(shown) else total
        group = []
        for w in words:
            used = sum(len(t) + 1 for _, _, t in group) + len(w[2])
            if group and (one or len(group) >= POP_WORDS or used > letters or w[0] - group[-1][1] > 0.6):
                groups.append((group, strong, limit))
                group = []
            group.append(w)
        if group:
            groups.append((group, strong, limit))
    out = []
    for g, (words, strong, limit) in enumerate(groups):
        nxt = groups[g + 1][0][0][0] if g + 1 < len(groups) else total
        end = min(words[-1][1] + 0.35, limit, nxt)
        colour = lit(p, strong)
        letter = lib.tags(size) if lib else rf"\fs{size}\b1"
        style = rf"{letter}\bord{size * 0.08:.1f}\shad{size * 0.04:.1f}"
        for j, (s, _, _) in enumerate(words):
            e = words[j + 1][0] if j + 1 < len(words) else end
            if e - s < 0.01:
                continue
            pop = r"\fscx72\fscy72\t(0,90,\fscx106\fscy106)\t(90,150,\fscx100\fscy100)" if j == 0 else ""
            text = " ".join(f"{{{colour}}}{escape(t.upper())}{{\\1c{plain}}}" if k == j else escape(t.upper())
                            for k, (_, _, t) in enumerate(words))
            out.append((s, e, place + "{" + style + pop + "}" + text))
    return out


# Lettering of titles: font, bold, italic, letter spacing, size compared with the bold style, and how wide a
# letter is compared with its height (to keep a long title on the screen).
TITLE_FONTS = {"bold": ("Arial Black", -1, 0, 1, 1.0, 0.72), "elegant": ("Georgia", 0, -1, 1, 1.0, 0.55),
               "minimal": ("Segoe UI Light", 0, 0, 4, 0.9, 0.6)}


BOXED = "\x01"  # a text line starting with this is drawn on a box: the renderer gives it the Box style


def ass_colour(hex_: str) -> str:
    """#rrggbb as the caption format writes it: &Hbbggrr&."""
    h = hex_.lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def text_edge(effect: str, size: float, colour: str, thin: bool) -> str:
    """What sets text off from the picture: a shadow, an outline, a glow of its own colour, a neon tube, a box."""
    if effect == "auto":
        effect = "glow_soft" if thin else "auto"
    return {
        # The classic lettering: a dark edge and a soft shadow; thin letters get a soft dark glow instead.
        "auto": rf"\bord{size * 0.05:.1f}\shad{size * 0.04:.1f}\4a&H80&",
        "glow_soft": rf"\bord{size * 0.05:.1f}\3a&H60&\blur{size * 0.08:.1f}\shad0",
        "shadow": rf"\bord0\shad{size * 0.07:.1f}\4c&H000000&\4a&H50&",
        "outline": rf"\bord{size * 0.08:.1f}\3c&H000000&\3a&H00&\shad0",
        "glow": rf"\bord{size * 0.1:.1f}\3c{colour}\3a&H70&\blur{size * 0.14:.1f}\shad0",
        "neon": rf"\bord{size * 0.07:.1f}\3c{colour}\3a&H30&\blur{size * 0.2:.1f}\shad0\1c&HFFFFFF&",
        "box": rf"\bord{size * 0.28:.1f}\3c&H000000&\3a&H55&\shad0",
        "none": r"\bord0\shad0",
    }[effect]


def text_motion(anim: str, x: float, y: float, s: float, e: float, W: int, H: int) -> str:
    """How text comes on and goes off, as caption-file commands placed at (x, y)."""
    span = round((e - s) * 1000)
    fade = min(350, span // 4)
    at = rf"\pos({x:.0f},{y:.0f})"
    return {
        "fade": rf"{at}\fad({fade},{fade})\fscx94\fscy94\t(0,{fade * 2},\fscx100\fscy100)",
        "pop": rf"{at}\fad(60,{fade})\fscx40\fscy40\t(0,170,\fscx112\fscy112)\t(170,270,\fscx100\fscy100)",
        "rise": rf"\move({x:.0f},{y + H * 0.05:.0f},{x:.0f},{y:.0f},0,450)\fad({fade},{fade})",
        "slide": rf"\move({x - W * 0.25:.0f},{y:.0f},{x:.0f},{y:.0f},0,380)\fad(200,{fade})",
        "typewriter": rf"{at}\fad(0,{fade})",
        "zoom": rf"{at}\fad({fade},{fade})\fscx190\fscy190\blur8\t(0,420,0.6,\fscx100\fscy100\blur0)",
        "blur": rf"{at}\fad({fade},{fade})\blur25\t(0,500,\blur0)",
        "bounce": rf"\move({x:.0f},{y - H * 0.12:.0f},{x:.0f},{y:.0f},0,260)\fad(80,{fade})"
                  rf"\t(260,340,\fscx112\fscy86)\t(340,460,\fscx100\fscy100)",
        "none": at,
    }[anim]


def typed(lines: list[str], span: float) -> list[str]:
    """Each letter appears in turn, as if typed, within the first third of the time the text shows (at most 1.6 s)."""
    letters = sum(len(l) for l in lines)
    step = min(1600, span * 1000 / 3) / max(letters, 1)
    out, k = [], 0
    for line in lines:
        chars = []
        for ch in line:
            d = round(k * step)
            chars.append(rf"{{\alpha&HFF&\t({d},{d + 1},\alpha&H00&)}}{ch}")
            k += 1
        out.append("".join(chars))
    return out


def title_lines(p: EditPlan) -> list[tuple[float, float, str]]:
    """Every title as a line of the caption file: placed, sized to fit, in its lettering, coming on as chosen."""
    from .ai.titles import shown
    from .lettering import font as library_font
    short, tall = min(p.width, p.height), p.height > p.width
    out = []
    for t, s, e in shown(p):
        lib = library_font(t.font or p.title_font)
        cfont, bold, italic, spacing, scale, wide = TITLE_FONTS[p.title_style]
        if lib:
            cfont, bold, italic, spacing, scale, wide = lib.family, 0, 0, 0, 1.0, lib.wide * lib.grow
        want = short * (0.13 if tall else 0.11) * scale * (0.6 if t.kind == "text" else 1) * t.size
        fit = lambda letters: 0.88 * p.width / (max(letters, 1) * wide + spacing * letters / 40)
        words, lines = escape(t.text), [escape(t.text)]
        if fit(len(words)) < 0.8 * want and " " in words:
            # Too long for one line at a good size: two balanced lines read better than small letters.
            gaps = [i for i, ch in enumerate(words) if ch == " "]
            cut = min(gaps, key=lambda i: abs(i - len(words) / 2))
            lines = [words[:cut], words[cut + 1:]]
        size = max(short * (0.06 if t.kind != "text" else 0.045) * min(1, t.size), min(want, fit(max(map(len, lines)))))
        sub = max(short * 0.045, size * 0.5)
        x = (t.x if t.x is not None else 0.5) * p.width
        y = (t.y if t.y is not None else {"top": 0.2 if tall else 0.17, "middle": 0.5,
                                          "bottom": 0.7 if tall else 0.8}[t.position]) * p.height
        colour = ass_colour(t.color) if t.color else "&HFFFFFF&"
        edge = text_edge(t.effect, size, colour, not (bold or italic or lib))
        letters = lib.tags(size) if lib else rf"\fn{cfont}\b{1 if bold else 0}\i{1 if italic else 0}\fs{size:.0f}"
        turn = rf"\frz{-t.angle:.1f}" if t.angle else ""
        tags = (rf"{{\an5{text_motion(t.animation, x, y, s, e, p.width, p.height)}{letters}\fsp{spacing}"
                rf"\1c{colour}{edge}{turn}}}")
        if t.animation == "typewriter":
            lines = typed(lines, e - s)
        text = (BOXED if t.effect == "box" else "") + tags + r"\N".join(lines)
        if t.sub:
            subtext = escape(t.sub)
            subfont = rf"\fn{lib.family}\fs{sub * lib.grow:.0f}" if lib else rf"\fs{sub:.0f}"
            text += rf"\N{{{subfont}\b0\fsp{spacing + 1}\bord{sub * 0.06:.1f}}}" + subtext
        out.append((s, e, text))
    return out


# Lyrics: the font, whether bold, how wide a letter is compared with its height, and letter spacing.
LYRIC_FONTS = {"elegant": ("Georgia", 0, 0.5, 0), "bold": ("Arial Black", 1, 0.68, 0), "minimal": ("Segoe UI Light", 0, 0.5, 3)}
def swash_font() -> tuple[str, float]:
    """A script with flourishes, for the first letter of an elegant line and the big word of an accent, and how
    much larger it is set to match the line. French Script comes with Office; Gabriola with every Windows."""
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    return ("French Script MT", 1.75) if (fonts / "FRSCRIPT.TTF").exists() else ("Gabriola", 1.6)


def title_case(text: str) -> str:
    return " ".join(w[:1].upper() + w[1:] for w in text.split(" "))
SMALL_FONT = "Segoe UI"  # the small line under a big word
# Colours as the caption format writes them (blue, green, red). "mix" takes turns.
LYRIC_COLOURS = {"white": ["&HFFFFFF&"], "pink": ["&HC86EFF&"], "gold": ["&H6BC8F5&"], "blue": ["&HFFD27F&"],
                 "mix": ["&HFFFFFF&", "&HC86EFF&"]}
ACCENT = {"white": "&HC86EFF&", "pink": "&HC86EFF&", "gold": "&H6BC8F5&", "blue": "&HFFD27F&", "mix": "&HC86EFF&"}


def subject_x(c: Clip, m: Media, p: EditPlan) -> float | None:
    """Where the person is across the finished picture, 0 at the left; None when no face was found."""
    if m.kind == "music" or (not c.path and c.focus_x == 0.5 and c.focus_y == 0.5):
        return None
    fx = sum(pt[1] for pt in c.path) / len(c.path) if c.path else c.focus_x
    pw, ph = pic_size(p)
    cw = min(m.width, m.height * pw / ph)
    x0 = min(max(fx * m.width - cw / 2, 0), m.width - cw)
    return (fx * m.width - x0) / cw


def lyric_side(p: EditPlan, media: dict[str, Media] | None, spans, t: float) -> str:
    """The empty side of the picture at time t: away from the person, below a person in the middle, or the middle
    when there is nobody."""
    if p.lyric_position != "auto":
        return p.lyric_position
    shot = next((c for at, c, _ in reversed(spans) if at <= t + 1e-6), None)
    x = subject_x(shot, media[shot.source], p) if shot and media and shot.source in media else None
    if x is None:
        return "center"
    return "left" if x > 0.56 else "right" if x < 0.44 else "under"


def lyric_lines(p: EditPlan, media: dict[str, Media] | None = None) -> list[tuple[float, float, str]]:
    """The song's lines as they are sung, in the style of lyric edits: each in the empty space beside the person,
    its words fading in one by one, some stacked a word to a row, some led by one big word in a flowing script."""
    from .ai.lyrics import shown
    if not (p.show_lyrics and p.lyrics and p.music):
        return []
    clips = [c for c in p.clips if c.enabled]
    spans = cut_times(p, clips)
    total = sum(frames_of(c, p.fps) for c in clips) / p.fps
    from .lettering import font as library_font
    font, bold, wide, spacing = LYRIC_FONTS[p.lyric_style]
    swash, grow = swash_font()
    lib = library_font(p.lyric_font)
    if lib:  # the user's font for every word, the big word of an accent too; no flowing capitals
        font, bold, wide, spacing = lib.family, int(lib.bold), lib.wide * lib.grow, 0
        swash, grow = lib.family, 1.0
    sized = (lambda n: n * lib.grow) if lib else (lambda n: n)
    colours = LYRIC_COLOURS[p.lyric_color]
    W, H, tall = p.width, p.height, p.height > p.width
    base = min(W, H) * (0.09 if tall else 0.1)
    lines = shown(p.lyrics, p.music.start, total)
    out = []
    for i, (s, e, words) in enumerate(lines):
        side = lyric_side(p, media, spans, (s + e) / 2)
        texts = [escape(t.upper() if p.lyric_style == "bold" else title_case(t) if p.lyric_style == "elegant" else t)
                 for _, t in words]
        last = i == len(lines) - 1
        kind = "line"
        if len(words) >= 2 and len(texts[0]) >= 3 and (i % 4 == 3 or (last and len(lines) > 2)):
            kind = "accent"  # one big word with the rest of the line small under it
        elif side in ("left", "right") and len(words) <= 5 and i % 2 == 0:
            kind = "stack"  # a word to a row, down the empty side
        if p.lyric_x is not None or p.lyric_y is not None:
            side = "center"  # every line sits where the user put it, so none is stacked down a side
        room = W * (0.42 if side in ("left", "right") else 0.84)
        colour = colours[i % len(colours)]
        edge = rf"\bord{base * 0.035:.1f}\3c&H000000&\3a&HA0&\shad0"
        fade = round(min(350, (e - s) * 250))

        def reveal(k: int, final: str = "&H00&") -> str:
            if p.lyric_reveal == "line" or k == 0 and words[0][0] <= s + 0.15:
                return rf"\alpha{final}"
            d = round((words[k][0] - s) * 1000)
            return rf"\alpha&HFF&\blur6\t({d},{d + 320},\alpha{final}\blur0.6)"

        if kind == "accent":
            small = base * 0.6
            rest = " ".join(texts[1:])
            big = min(base * 2.7, room / max(1, len(texts[0]) * 0.45))
            small = min(small, room / max(1, len(rest) * 0.5))
            body = (rf"{{\fn{swash if p.lyric_style == 'elegant' or lib else font}\b{bold}\fs{sized(big):.0f}\1c{ACCENT[p.lyric_color]}"
                    rf"{reveal(0, '&H40&')}}}{texts[0]}\N")
            body += " ".join(rf"{{\fn{SMALL_FONT}\b0\fs{small:.0f}\1c&HFFFFFF&\fsp1{reveal(k)}}}{t}"
                             for k, t in enumerate(texts[1:], 1))
            size = big
        else:
            rows = [[k] for k in range(len(texts))] if kind == "stack" else [list(range(len(texts)))]
            if kind == "line" and sum(len(t) + 1 for t in texts) * base * wide > room and len(texts) > 1:
                cut = min(range(1, len(texts)), key=lambda j: abs(sum(len(t) for t in texts[:j]) - sum(len(t) for t in texts[j:])))
                rows = [list(range(cut)), list(range(cut, len(texts)))]
            letters = max(sum(len(texts[k]) + 1 for k in row) for row in rows)
            size = min(base * (1.08 if kind == "stack" else 1.0), room / max(1, letters * wide + spacing * letters / 30))
            parts = []
            for r, row in enumerate(rows):
                words_in = []
                for k in row:
                    t = texts[k]
                    tag = rf"{{\fn{font}\b{bold}\fs{sized(size):.0f}\fsp{spacing}\1c{colour}{reveal(k)}}}"
                    if not lib and k == 0 and p.lyric_style == "elegant" and len(t) > 1 and "A" <= t[0] <= "Z":  # a flowing capital
                        tag += rf"{{\fn{swash}\fs{size * grow:.0f}}}{t[0]}{{\fn{font}\fs{size:.0f}}}"
                        t = t[1:]
                    words_in.append(tag + t)
                parts.append(" ".join(words_in))
            body = r"\N".join(parts)
        align, x, y = {"left": (4, W * 0.07, H * (0.47 if tall else 0.5)),
                       "right": (6, W * 0.93, H * (0.47 if tall else 0.5)),
                       "center": (5, W / 2, H * (0.58 if tall else 0.6)),
                       "under": (5, W / 2, H * (0.7 if tall else 0.76)),
                       "bottom": (2, W / 2, H * (0.78 if tall else 0.9))}[side]
        if p.lyric_x is not None or p.lyric_y is not None:  # where the user dragged the lyrics to
            align, x, y = 5, (p.lyric_x if p.lyric_x is not None else 0.5) * W, (p.lyric_y if p.lyric_y is not None else 0.5) * H
        drift = size * 0.25
        head = (rf"{{\an{align}\move({x:.0f},{y + drift:.0f},{x:.0f},{y:.0f},0,600){edge}"
                rf"\fad(0,{fade})\q2}}")
        out.append((s, e, head + body))
    return out


def copy_fonts(p: EditPlan, folder: Path) -> bool:
    """The library fonts the plan's text uses, copied where the renderer finds them. False when it uses none."""
    from .lettering import FILES, font
    ids = {p.caption_font if p.show_captions else None, p.lyric_font if p.show_lyrics else None, p.title_font,
           *(t.font for t in p.titles)}
    used = [f for f in map(font, ids) if f]
    if used:
        folder.mkdir(exist_ok=True)
        for f in used:
            shutil.copyfile(FILES / f.file, folder / f.file)
    return bool(used)


def write_captions(p: EditPlan, path: Path, media: dict[str, Media] | None = None) -> bool:
    """The captions and titles, as one file for the renderer. False when there is nothing to show."""
    tall = p.height > p.width
    size = caption_px(p)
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
Style: Box,Arial,{size},&H00FFFFFF,&H00FFFFFF,&H55000000,&H80000000,0,0,0,0,100,100,0,0,3,{size * 0.2:.1f},0,5,0,0,0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    from .lettering import font as library_font
    lib = library_font(p.caption_font)
    face, fsize, fbold = (lib.family, round(size * lib.grow), int(lib.bold)) if lib else ("Arial", size, -1)
    colour = "&H00" + ass_colour(p.caption_color)[2:-1] if p.caption_color else "&H00FFFFFF"
    head = head.replace(f"Style: Default,Arial,{size},&H00FFFFFF,", f"Style: Default,{face},{fsize},{colour},")
    head = head.replace(f",&H80000000,-1,0,0,0,", f",&H80000000,{fbold},0,0,0,")
    lines = caption_lines(p) if p.show_captions and p.captions else []
    titles = title_lines(p)
    sung = lyric_lines(p, media)
    if not lines and not titles and not sung:
        return False
    body = "".join(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Default,,0,0,0,,{t}\n" for s, e, t in lines)
    body += "".join(f"Dialogue: 1,{ass_time(s)},{ass_time(e)},{'Box' if t.startswith(BOXED) else 'Default'},,0,0,0,,"
                    f"{t.removeprefix(BOXED)}\n" for s, e, t in titles)
    body += "".join(f"Dialogue: 2,{ass_time(s)},{ass_time(e)},Default,,0,0,0,,{t}\n" for s, e, t in sung)
    path.write_text(head + body, encoding="utf-8")
    return True


def piece_name(c: Clip, m: Media, p: EditPlan, head: int, tail: int) -> str:
    """A name that changes whenever anything that shapes this clip's rendered piece changes."""
    clip = c.model_dump(mode="json", exclude={"id", "enabled", "kind", "transition", "transition_seconds"})
    # 0 and 0.0 are the same setting: numbers are written one way, so a saved plan names the same piece.
    clip = json.loads(json.dumps(clip), parse_int=float)
    what = {"v": CACHE_VERSION, "clip": clip, "media": m.model_dump(), "size": [*pic_size(p), p.fps],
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


def speaks(p: EditPlan, media: dict[str, Media]) -> bool:
    """Whether someone talks in the video: it has words, and their sound is heard."""
    return bool(p.captions) and any(c.enabled and c.volume >= 0.5 and media[c.source].has_audio for c in p.clips)


WHOOSHED = {"whip", "zoom", "slide", "wipe"}  # transitions that move, and so sound like something


def cut_times(p: EditPlan, clips: list[Clip]) -> list[tuple[float, Clip, int]]:
    """Each clip's start in seconds of the finished video, with the clip and its place."""
    out, at = [], 0.0
    for i, c in enumerate(clips):
        out.append((at, c, i))
        at += frames_of(c, p.fps) / p.fps
    return out


def beat_effects(p: EditPlan, clips: list[Clip]) -> tuple[list[float], list[float]]:
    """When the camera jolts and when the picture glitches, in seconds of the finished video.

    A shaking edit jolts on every other hard cut (the cuts are on the beat) and on every beat zoom; a glitch
    transition glitches across its cut."""
    shakes, glitches = [], []
    for at, c, i in cut_times(p, clips):
        if i and c.transition == "glitch":
            glitches.append(max(0.0, at - GLITCH_SECONDS / 3))
        if p.shake:
            if i and c.transition in ("cut", "glitch", "flash") and i % 2 == 1:
                shakes.append(at)
            shakes += [at + t for t in c.punches]
    shakes = sorted(shakes + list(p.jolts))
    kept = []
    for t in shakes:  # two jolts on top of each other read as one long wobble
        if not kept or t - kept[-1] >= SHAKE_SECONDS:
            kept.append(round(t, 3))
    return kept[:60], [round(t, 3) for t in glitches][:60]


def windows(times: list[float], length: float, fading: bool = True) -> str:
    """An expression of t: from 1 down to 0 across each window (or 1 throughout it), 0 outside them."""
    if fading:
        return "+".join(f"if(between(t,{a:.3f},{a + length:.3f}),1-(t-{a:.3f})/{length:.3f},0)" for a in times)
    return "+".join(f"between(t,{a:.3f},{a + length:.3f})" for a in times)


def effect_graph(p: EditPlan, shakes: list[float], glitches: list[float], src: str, dst: str) -> list[str]:
    """Filters that shake and glitch the joined picture at their moments."""
    graph, now = [], src
    if shakes or glitches:
        # The jolt: a slightly cropped copy, pushed about quickly, shown over the picture while it shakes.
        jolt = []
        if shakes:
            jolt.append(windows(shakes, SHAKE_SECONDS))
        if glitches:
            jolt.append(f"0.7*({windows(glitches, GLITCH_SECONDS)})")
        amp = "(" + "+".join(jolt) + ")"
        on = "+".join(x for x in (windows(shakes, SHAKE_SECONDS, False), windows(glitches, GLITCH_SECONDS, False)) if x)
        graph += [f"{now}split=2[fxbase][fxcopy]",
                  f"[fxcopy]crop=w=iw*{SHAKE_CROP}:h=ih*{SHAKE_CROP}"
                  f":x='(iw-ow)/2*(1+min(1,{amp})*sin(t*71))':y='(ih-oh)/2*(1+min(1,{amp})*cos(t*53))',"
                  "scale={}:{}:flags=bicubic,setsar=1[fxshaken]".format(*pic_size(p)),
                  f"[fxbase][fxshaken]overlay=enable='{on}'[fxjolted]"]
        now = "[fxjolted]"
    if glitches:
        # Colours torn apart and a burst of static, for a split second.
        k = max(4, round(p.width * 0.018))
        on = windows(glitches, GLITCH_SECONDS, False)
        graph.append(f"{now}rgbashift=rh=-{k}:bh={k}:gv={k // 3}:enable='{on}',"
                     f"noise=alls=45:allf=t:enable='{on}'[fxglitched]")
        now = "[fxglitched]"
    graph.append(f"{now}null{dst}")
    return graph


def effect_moments(p: EditPlan, clips: list[Clip]) -> list[tuple[float, str]]:
    """When each sound effect lands, in seconds of the finished video: a whoosh on every moving transition and
    into every speed ramp, a soft thump on every beat zoom."""
    out, at = [], 0.0
    for i, c in enumerate(clips):
        if i and (c.transition in WHOOSHED or c.speed_to):
            out.append((at, "whoosh"))
        if i and c.transition == "flash":
            out.append((at, "hit"))
        if i and c.transition == "glitch":
            out.append((at, "glitch"))
        out += [(at + t, "hit") for t in c.punches]
        at += frames_of(c, p.fps) / p.fps
    return sorted(out)[:200]


def whoosh(rate: int = AUDIO_RATE):
    """Air rushing past: noise whose pitch sweeps up and back down, loudest at 0.38 seconds."""
    import numpy as np
    n = int(0.6 * rate)
    t = np.arange(n) / rate
    noise = np.random.default_rng(7).standard_normal(n)
    cutoff = 500 + 3500 * np.exp(-((t - 0.38) / 0.12) ** 2)  # Hz, highest at the peak
    k = 1 - np.exp(-2 * np.pi * cutoff / rate)
    from scipy.signal import lfilter
    band, z = np.empty(n), np.zeros(1)
    for i in range(0, n, 128):  # a lowpass whose cutoff moves (in short steps), less a slower one: a sweeping band
        g = k[i]
        band[i:i + 128], z = lfilter([g], [1, g - 1], noise[i:i + 128], zi=z)
    band -= np.convolve(band, np.ones(40) / 40, mode="same")
    env = np.where(t < 0.38, (t / 0.38) ** 2.5, np.exp(-(t - 0.38) / 0.07))
    out = band * env
    return 0.35 * out / (np.abs(out).max() + 1e-9)


def hit(rate: int = AUDIO_RATE):
    """A soft low thump, like a bass drum heard from the next room."""
    import numpy as np
    n = int(0.3 * rate)
    t = np.arange(n) / rate
    pitch = 45 + 50 * np.exp(-t / 0.03)
    wave = np.sin(2 * np.pi * np.cumsum(pitch) / rate) * np.exp(-t / 0.08)
    return 0.3 * wave


def glitch_sound(rate: int = AUDIO_RATE):
    """A digital stutter: a few clipped, crushed bursts of noise and buzz."""
    import numpy as np
    n = int(0.18 * rate)
    t = np.arange(n) / rate
    rng = np.random.default_rng(11)
    noise = np.round(rng.standard_normal(n) * 3) / 3  # crushed to a few levels
    buzz = np.sign(np.sin(2 * np.pi * 180 * t))
    gate = (np.floor(t / 0.03) % 2 == 0).astype(float)  # chopped into stutters
    wave = (0.6 * noise + 0.4 * buzz) * gate * np.exp(-t / 0.09)
    return 0.22 * wave / (np.abs(wave).max() + 1e-9)


def write_effects(path: Path, moments: list[tuple[float, str]], total: float) -> None:
    """One sound track holding every effect at its moment, so the mix needs only one more input."""
    import wave as wav
    import numpy as np
    track = np.zeros(int((total + 1) * AUDIO_RATE))
    sounds = {"whoosh": (whoosh(), 0.38), "hit": (hit(), 0.0), "glitch": (glitch_sound(), 0.0)}
    for t, kind in moments:
        sound, peak = sounds[kind]
        start = int((t - peak) * AUDIO_RATE)
        a, b = max(0, start), min(len(track), start + len(sound))
        if b > a:
            track[a:b] += sound[a - start:b - start]
    pcm = (np.clip(track, -1, 1) * 32767).astype("<i2")
    with wav.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(AUDIO_RATE)
        f.writeframes(pcm.tobytes())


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
        half = [0] + [max(1, round(c.transition_seconds * p.fps / 2)) if c.transition in OVERLAPS else 0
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
        short, preset, crf, audio_rate = QUALITY[quality]
        bw, bh = pic_size(p)
        graded = [f for f in (grade_filter(p.grade), LOOKS[p.look], adjust_filter(p.adjust)) if f]
        if p.colour_from:  # black and white while the song builds; the colour comes in on the drop
            graded.insert(0, f"hue=s=0:enable='lt(t,{p.colour_from:.3f})'")
        dark = [*p.blackouts, *p.strobes]
        if dark:  # moments of black: before the drop, or a strobe flickering into it
            on = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in dark)
            graded.insert(0, f"drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='{on}'")
        picture = []
        if p.flashes:  # a burst of white light that fades within a quarter of a second
            picture.append(f"eq=eval=frame:brightness='min(0.85,0.85*({windows(p.flashes, FLASH_SECONDS)}))'")
        if bh < p.height:  # widescreen bars: the strip sits in the middle of a black frame
            picture.append(f"pad={p.width}:{p.height}:0:{(p.height - bh) // 2 // 2 * 2}:black")
        if write_captions(p, work / "captions.ass", media):  # captions and titles go on after the look, so they keep their colours
            picture.append("ass=captions.ass" + (":fontsdir=fonts" if copy_fonts(p, work / "fonts") else ""))
        if short and min(p.width, p.height) > short:  # a smaller file to share: shrink after the captions
            k = short / min(p.width, p.height)
            picture.append(f"scale={even(p.width * k)}:{even(p.height * k)}:flags=bicubic")
        shakes, glitches = beat_effects(p, clips)
        if shakes or glitches:  # the jolts and glitches go on before the look, so a grain or grade covers them too
            graph += effect_graph(p, shakes, glitches, "[joined]", "[hit]")
            joined = "[hit]"
        else:
            joined = "[joined]"
        graph.append(joined + (",".join(graded) or "null") + "[graded]")
        now = "[graded]"
        if p.glow:  # the bright parts bleed soft light around them
            # Blurred at a quarter of the size, which looks the same for a soft glow and takes a sixteenth of the work.
            sigma = max(2, round(bw * 0.0045))
            graph += [f"{now}format=gbrp,split[glowa][glowb]",
                      f"[glowb]scale={even(bw / 4)}:{even(bh / 4)},gblur=sigma={sigma},scale={bw}:{bh}:flags=bilinear[glowc]",
                      "[glowa][glowc]blend=all_mode=screen:all_opacity=0.38,format=yuv420p[glowed]"]
            now = "[glowed]"
        if p.leaks:  # warm light drifting across, swelling and fading around each moment
            k = args.count("-i")
            # The light is made small and smooth, faded in and out there (cheap at that size), then enlarged.
            sw, sh = even(bw / 8), even(bh / 8)
            args += ["-f", "lavfi", "-i", f"gradients=s={sw}x{sh}:c0=0xff7a1f:c1=0x2a0800:c2=0xffb347:c3=0x000000"
                                          f":nb_colors=4:speed=0.02:r={p.fps}:d={total + 1:.2f}"]
            env = "+".join(f"if(between(T,{a - LEAK_SECONDS / 2:.3f},{a + LEAK_SECONDS / 2:.3f}),"
                           f"0.8*sin(PI*(T-{a - LEAK_SECONDS / 2:.3f})/{LEAK_SECONDS}),0)" for a in p.leaks)
            graph += [f"[{k}:v]format=gbrp,geq=r='r(X,Y)*({env})':g='g(X,Y)*({env})':b='b(X,Y)*({env})',"
                      f"scale={bw}:{bh}:flags=bicubic,setsar=1[leak]", f"{now}format=gbrp[leakbase]",
                      "[leakbase][leak]blend=all_mode=screen:shortest=1,format=yuv420p[leaked]"]
            now = "[leaked]"
        graph.append(now + ",".join([*picture, "format=yuv420p"]) + "[v]")
        sound = "[sound]"
        if p.clean_sound:
            # Rumble and hum below the voice go, then steady hiss, learnt from the recording as it plays.
            graph.append("[sound]highpass=f=75,afftdn=nr=14:nf=-42:tn=1[clean]")
            sound = "[clean]"
        if p.music:
            # The song is cut to the video's length and fades out with it; the clips' sound plays under it.
            song = args.count("-i")
            args += ["-ss", f"{p.music.start:.3f}", "-i", folder / p.music.source]
            fade = min(MUSIC_FADE, total / 3)
            graph.append(f"[{song}:a]aresample={AUDIO_RATE},aformat=channel_layouts=stereo,apad,atrim=0:{total:.4f},"
                         f"volume={p.music.volume:.3f},afade=t=out:st={total - fade:.4f}:d={fade:.4f}[m]")
            if p.duck and speaks(p, media):
                # The song dips while someone talks and comes back up in the pauses.
                graph.append(f"{sound}asplit=2[voice][key]")
                graph.append("[m][key]sidechaincompress=threshold=0.025:ratio=8:attack=20:release=450[ducked]")
                graph.append("[voice][ducked]amix=inputs=2:duration=first:normalize=0[mix]")
            else:
                graph.append(f"{sound}[m]amix=inputs=2:duration=first:normalize=0[mix]")
            sound = "[mix]"
        if p.sound_effects:
            moments = effect_moments(p, clips)
            if moments:
                write_effects(work / "effects.wav", moments, total)
                fx = args.count("-i")
                args += ["-i", "effects.wav"]
                graph.append(f"{sound}[{fx}:a]amix=inputs=2:duration=first:normalize=0[withfx]")
                sound = "[withfx]"
        if p.music or p.sound_effects or any(media[c.source].has_audio and c.volume > 0 for c in clips):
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
