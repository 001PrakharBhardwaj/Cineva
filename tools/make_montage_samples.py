"""Build test material for montages in test_media/montage: clips, photos and a 120 BPM song.

The clips are made by FFmpeg, so they are free to use. One is dark and one shakes, to check
that the editor avoids them.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.config import STORE
from app.ffmpeg import run

T = STORE / "test_media" / "montage"
T.mkdir(parents=True, exist_ok=True)
X = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
SOUND = ["-f", "lavfi", "-i", "anoisesrc=a=0.05:c=brown:r=48000"]

run(["-f", "lavfi", "-i", "mandelbrot=s=1280x720:r=30", *SOUND, "-t", 12, *X, "-c:a", "aac", T / "01_sunset.mp4"])
run(["-f", "lavfi", "-i", "life=s=640x360:r=30:mold=10:ratio=0.2:death_color=#4a6a8a:life_color=#f0c060,"
     "scale=1280:720:flags=neighbor", *SOUND, "-t", 9, *X, "-c:a", "aac", T / "02_market.mp4"])
# Two shots in one file: a hard cut at 5 seconds.
run(["-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=30:d=5", "-f", "lavfi", "-i",
     "gradients=s=1080x1920:r=30:d=6:speed=0.02", "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]",
     "-map", "[v]", *X, T / "03_phone_portrait.mp4"])
run(["-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=8,eq=brightness=-0.8", *X, T / "04_dark_night.mp4"])
# A camera shaking hard: a big picture, cropped at a different place every frame.
run(["-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=6,crop=1280:720:x='320+300*sin(t*19)':y='180+170*sin(t*27)'",
     *X, T / "05_shaky.mp4"])
run(["-f", "lavfi", "-i", "gradients=s=1600x1200:c0=#f0a030:c1=#3060c0:n=2:seed=4", "-frames:v", 1,
     "-update", 1, T / "06_photo.png"])
face = STORE / "test_media" / "face.jpg"
if face.exists():
    run(["-i", face, "-frames:v", 1, "-update", 1, T / "07_portrait.jpg"])
# 120 BPM: a kick on every beat and a hat between them, over a soft chord.
beat = ("0.8*sin(2*PI*55*t)*exp(-12*mod(t,0.5))"
        "+0.15*sin(2*PI*7000*t)*exp(-60*mod(t+0.25,0.5))"
        "+0.12*(sin(2*PI*220*t)+sin(2*PI*277*t)+sin(2*PI*330*t))")
run(["-f", "lavfi", "-i", f"aevalsrc='0.6*({beat})|0.6*({beat})':s=44100:d=45", "-c:a", "libmp3lame",
     "-q:a", 4, T / "song_120bpm.mp3"])
print("Made", *sorted(p.name for p in T.iterdir()))
