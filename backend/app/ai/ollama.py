"""Uses a local model through Ollama to pick the moments worth stressing.

The model never writes timestamps. It scores numbered sentences, and code turns the
best ones into zooms and highlights, so a wrong answer cannot break a render.
"""
import json
import logging

import httpx
from pydantic import BaseModel

from .. import config
from ..schema import Caption, EditPlan, Options, Zoom
from .base import Analysis
from .rules import RulesProvider

log = logging.getLogger(__name__)
BATCH = 40
PROMPT = """You edit short talking videos. Score how much each numbered sentence matters to a viewer.

5 = the one thing they will remember: a surprising fact, a big result, strong emotion, the punchline
4 = a key point
3 = useful detail
2 = background
1 = greetings, filler, small talk, "like and subscribe"

Most sentences are 1 to 3. Score every sentence, in order.

"""


class Score(BaseModel):
    sentence: int
    score: int


class Scores(BaseModel):
    scores: list[Score]


def sentences(captions: list[Caption]) -> list[list[Caption]]:
    """Join captions back into sentences: small models judge fragments badly."""
    out: list[list[Caption]] = [[]]
    for c in captions:
        gap = out[-1] and c.words[0].start - out[-1][-1].words[-1].end > 1
        if gap or len(out[-1]) >= 10:
            out.append([])
        out[-1].append(c)
        if c.words[-1].text[-1] in ".?!।":
            out.append([])
    return [s for s in out if s]


def say(sentence: list[Caption]) -> str:
    return " ".join(w.text for c in sentence for w in c.words)


class OllamaProvider(RulesProvider):
    def __init__(self, url: str = config.OLLAMA_URL, model: str = config.OLLAMA_MODEL):
        self.url, self.model, self.name = url, model, f"ollama:{model}"

    def models(self) -> list[str] | None:
        """Installed models, or None when Ollama is not running."""
        try:
            r = httpx.get(f"{self.url}/api/tags", timeout=httpx.Timeout(2, connect=0.5))
            r.raise_for_status()
            return [m["name"] for m in r.json()["models"]]
        except (httpx.HTTPError, ValueError, KeyError):
            return None

    def available(self) -> bool:
        return self.model in (self.models() or [])

    def pick(self, lines: list[str]) -> list[int]:
        """The most important lines: at most one in four, best first."""
        prompt = PROMPT + "\n".join(f"{i}: {line}" for i, line in enumerate(lines))
        r = httpx.post(f"{self.url}/api/chat", timeout=300, json={
            "model": self.model, "stream": False, "think": False, "format": Scores.model_json_schema(),
            "options": {"temperature": 0, "num_ctx": 4096}, "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
        scores = Scores.model_validate(json.loads(r.json()["message"]["content"])).scores
        good = {s.sentence: s.score for s in scores if 0 <= s.sentence < len(lines) and s.score >= 4}
        return sorted(good, key=lambda i: (-good[i], i))[:max(1, len(lines) // 4)]

    def create_edit_plan(self, a: Analysis, o: Options) -> EditPlan:
        plan = super().create_edit_plan(a, o)
        if not plan.captions:
            return plan
        said = sentences(plan.captions)
        try:
            chosen = []
            for at in range(0, len(said), BATCH):
                part = said[at:at + BATCH]
                chosen += [part[i] for i in self.pick([say(s) for s in part])]
        except (httpx.HTTPError, ValueError, KeyError) as e:
            log.warning("Local model failed, using rules only: %s", e)
            plan.notes.append("The local AI model did not answer properly, so this edit uses rules only.")
            return plan
        for sentence in chosen:
            for cap in sentence:
                cap.highlight = True
            mid = (sentence[0].words[0].start + sentence[-1].words[-1].end) / 2
            for c in plan.clips:
                if o.zooms and c.enabled and c.start <= mid < c.end:
                    c.zoom = Zoom(start=1.0, end=1.18)
        plan.planned_by = self.name
        return plan
