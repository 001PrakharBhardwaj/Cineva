"""Paths and settings.

Videos, models and tools live in STORE, not beside the code, because the code may sit in a
folder that OneDrive uploads. The .bat files use the same location.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STORE = Path.home() / "ai-video-editor"
DATA = STORE
PROJECTS = DATA / "projects"
MODELS = STORE / "models"
DB_PATH = DATA / "editor.db"
FRONTEND_DIST = STORE / "frontend" / "dist"

WHISPER_REPO = os.environ.get("EDITOR_WHISPER", "small")
WHISPER_DIR = MODELS / f"whisper-{WHISPER_REPO}"
FACE_MODEL = MODELS / "face_detection_yunet_2023mar.onnx"

OLLAMA_URL = os.environ.get("EDITOR_OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("EDITOR_OLLAMA_MODEL", "qwen3:4b")
