"""Build the sample videos in test_media from voice.wav and face.jpg."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.config import STORE
from app.ffmpeg import run

T = STORE / "test_media"
SCENE = ("color=0x35506b:s=1920x1080:r=30[b];[0:v]scale=-2:900[f];"
         "[b][f]overlay=x='1100+12*sin(t)':y='180+6*cos(1.3*t)':shortest=1,format=yuv420p")
X = ["-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac"]
img, voice = ["-loop", 1, "-framerate", 30, "-i", T / "face.jpg"], ["-i", T / "voice.wav"]

run([*img, *voice, "-filter_complex", SCENE, *X, "-shortest", T / "talking.mp4"])
run([*img, *voice, "-filter_complex", SCENE + "[v];[1:a]aresample=48000[s];anoisesrc=a=0.02:r=48000[n];"
     "[s][n]amix=2:duration=first[a]", "-map", "[v]", "-map", "[a]", *X, "-shortest", T / "noisy.mp4"])
run(["-f", "lavfi", "-i", "testsrc2=s=720x1280:r=25:d=6", *X, T / "silent_portrait.mp4"])
run(["-display_rotation", 90, "-i", T / "talking.mp4", "-t", 8, "-c", "copy", T / "rotated.mov"])
print("Made", *sorted(p.name for p in T.glob("*.m*")))
