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


def language_of(audio: np.ndarray) -> str:
    """The language sung or spoken, from the first half minute (the words themselves are not written out)."""
    _, info = _model().transcribe(audio[:16000 * 30], language=None)
    return info.language


def transcribe_song(audio: np.ndarray, language: str, prompt: str | None = None,
                    progress=lambda f: None) -> list[list[Word]]:
    """The sung words of a song, one list per phrase the model heard.

    Singing over music is harder than speech: the voice-activity filter would throw singing away, so it is off,
    and phrases that look made up over the instruments (one sound over and over) are left out. With a prompt
    (the lyrics as the user wrote them) the model writes the words that way, and every word's time is kept."""
    segments, _ = _model().transcribe(audio, language=language, word_timestamps=True, vad_filter=False,
                                      condition_on_previous_text=False, initial_prompt=prompt or None)
    total = len(audio) / 16000
    phrases = []
    for s in segments:
        progress(min(s.end / total, 1))
        texts = [w.word.strip() for w in s.words or [] if w.word.strip()]
        if s.avg_logprob < -1.0 or s.compression_ratio > 2.4 or (len(texts) > 6 and len(set(texts)) <= len(texts) / 4):
            continue
        words = [Word(text=w.word.strip()[:80], start=round(max(w.start, 0), 3), end=round(max(w.end, w.start, 0), 3))
                 for w in s.words or [] if w.word.strip() and (prompt or w.probability >= 0.1)]
        if words:
            phrases.append(words)
    return phrases
