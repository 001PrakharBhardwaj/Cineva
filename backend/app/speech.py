"""Speech to text with word timings, on this computer."""
from functools import lru_cache

import numpy as np

from . import config
from .schema import Word


@lru_cache(maxsize=1)
def _model():
    from faster_whisper import WhisperModel
    if not (config.WHISPER_DIR / "model.bin").exists():
        raise RuntimeError("The speech model is missing. Run setup.bat first.")
    return WhisperModel(str(config.WHISPER_DIR), device="cpu", compute_type="int8")


def transcribe(audio: np.ndarray, language: str | None, progress=lambda f: None) -> tuple[list[Word], str]:
    segments, info = _model().transcribe(audio, language=language, word_timestamps=True, vad_filter=True,
                                         condition_on_previous_text=False)
    total = len(audio) / 16000
    words = []
    for s in segments:
        for w in s.words or []:
            if w.word.strip():
                words.append(Word(text=w.word.strip()[:80], start=round(max(w.start, 0), 3),
                                  end=round(max(w.end, w.start, 0), 3)))
        progress(min(s.end / total, 1))
    return words, info.language
