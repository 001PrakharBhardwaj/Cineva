"""Download the free models and check that this computer can run the editor."""
import platform
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import psutil
from app import config, ffmpeg
from app.ai.ollama import OllamaProvider
from faster_whisper import download_model
from huggingface_hub import hf_hub_download

print(f"Computer: {platform.processor()}, {psutil.virtual_memory().total / 1e9:.0f} GB memory, "
      f"{shutil.disk_usage(config.STORE).free / 1e9:.0f} GB free")
config.MODELS.mkdir(parents=True, exist_ok=True)
if not (config.WHISPER_DIR / "model.bin").exists():
    print("Downloading the speech model (about 480 MB, once only)...")
    download_model(config.WHISPER_REPO, output_dir=str(config.WHISPER_DIR))
if not config.FACE_MODEL.exists():
    hf_hub_download("opencv/face_detection_yunet", config.FACE_MODEL.name, local_dir=str(config.MODELS))
import onnxruntime  # noqa: F401  fails here, with a clear reason, rather than during the first edit
ffmpeg.run(["-f", "lavfi", "-i", "color=d=0.1", "-f", "null", "-"])
o = OllamaProvider()
print("Speech model, face model and FFmpeg: ready")
print(f"Local AI ({o.model}): " + ("ready" if o.available() else "not installed, so edits will use built-in rules"))
