"""Build reference videos with a known style in test_media/references, to check that styles are copied.

Run make_montage_samples.py first. Each reference is made by the editor's own renderer from a plan
whose style is known, so what the style analyser finds can be compared with the truth:

  fast_warm_reel.mp4    vertical, 0.5 s shots cut on the beat of a 120 BPM song, warm and colourful, big captions at the top
  slow_bw_film.mp4      wide, 4 s shots, black and white, no captions, fades in and out
  talking_captions.mp4  vertical, the talking sample with medium captions at the bottom
"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.config import STORE
from app.media import probe, probe_music
from app.render import render
from app.schema import Caption, Clip, EditPlan, Grade, Music, Word

M = STORE / "test_media" / "montage"
OUT = STORE / "test_media" / "references"
OUT.mkdir(parents=True, exist_ok=True)
work = OUT / "work"
shutil.rmtree(work, ignore_errors=True)
work.mkdir()
for f in ["01_sunset.mp4", "02_market.mp4", "03_phone_portrait.mp4", "song_120bpm.mp3"]:
    shutil.copy(M / f, work / f)
media = {f: probe(work / f) for f in ["01_sunset.mp4", "02_market.mp4", "03_phone_portrait.mp4"]}
media["song_120bpm.mp3"] = probe_music(work / "song_120bpm.mp3")
videos = list(media)[:3]


def shots(seconds: float, count: int, first_beat: float = 0.0) -> list[Clip]:
    out, at = [], {v: 0.5 for v in videos}
    for i in range(count):
        v = videos[i % 3]
        if at[v] + seconds > media[v].duration - 0.3:
            at[v] = 0.5
        out.append(Clip(id=f"c{i}", source=v, start=round(at[v], 3), end=round(at[v] + seconds, 3)))
        at[v] += seconds + 0.4
    return out


def captions(clips: list[Clip], lines: list[str]) -> list[Caption]:
    """One caption per shot, timed in that shot's own source seconds."""
    out = []
    for i, (c, text) in enumerate(zip(clips, lines * len(clips))):
        words = text.split()
        step = (c.end - c.start) / len(words)
        out.append(Caption(id=f"t{i}", source=c.source, words=[
            Word(text=w, start=c.start + j * step, end=c.start + (j + 1) * step) for j, w in enumerate(words)]))
    return out


# 1. Fast warm reel. The song's kicks are every 0.5 s from 0, so 0.5 s shots cut on every beat. Only the song is heard.
reel = shots(0.5, 30)
for c in reel:
    c.volume = 0
plan = EditPlan(width=720, height=1280, fps=30, clips=reel, captions=captions(reel, ["BIG DAY OUT", "LETS GO", "SO GOOD"]),
                caption_size="large", caption_position="top", grade=Grade(warmth=0.25, saturation=1.4, contrast=1.1),
                music=Music(source="song_120bpm.mp3", start=0, volume=1.0))
render(plan, work, media, OUT / "fast_warm_reel.mp4")

# 2. Slow black-and-white film.
film = shots(4.0, 5)
film[0].fade_in = film[-1].fade_out = True
render(EditPlan(width=1280, height=720, fps=30, clips=film, show_captions=False, look="black_and_white"),
       work, media, OUT / "slow_bw_film.mp4")

# 3. A talking video with ordinary captions.
talk = STORE / "test_media" / "talking.mp4"
if talk.exists():
    shutil.copy(talk, work / "talking.mp4")
    media["talking.mp4"] = probe(work / "talking.mp4")
    lines = ["Hello everyone and welcome", "Today I want to share", "the one habit that changed", "my whole year"]
    clip = [Clip(id=f"k{i}", source="talking.mp4", start=1.5 + i * 3.5, end=1.5 + (i + 1) * 3.5) for i in range(4)]
    render(EditPlan(width=720, height=1280, fps=30, clips=clip, captions=captions(clip, lines)),
           work, media, OUT / "talking_captions.mp4")

shutil.rmtree(work, ignore_errors=True)
print("Made", *sorted(p.name for p in OUT.iterdir()))
