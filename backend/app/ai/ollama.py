"""Uses a local model through Ollama to pick the moments worth stressing.

The model never writes timestamps. It scores numbered sentences, and code turns the
best ones into zooms and highlights, so a wrong answer cannot break a render.
"""
import json
import logging
from typing import Literal

import httpx
from pydantic import BaseModel

from .. import config
from ..schema import Caption, EditPlan, Options, Zoom
from .base import Analysis
from .request import Request, merge, rules_request
from .titles import extract
from .revise import Change, Revision, read_change
from .rules import RulesProvider, importance_by_rules, shorten, spans

log = logging.getLogger(__name__)
BATCH = 40
PROMPT = """You edit short talking videos. Score how much each numbered sentence matters to a viewer who wants the point of the video.

5 = the core idea itself: what the video teaches, shows or reveals, or a surprising fact or result
4 = a key detail that supports the core idea, such as how it works or why it matters
3 = useful context or a setup line
2 = calls to action, "try it", "let me know", "tell me", wrap-ups
1 = greetings, introductions, filler, small talk, "like and subscribe"

Judge what each sentence says, not where it comes. Score every sentence, in order.

"""
READ = """A user describes the video they want. Choose the editing pace and colour look that suit it.

If the request names a mood, occasion or style, choose what suits it. For example: a gym or sports edit suits
fast; a meditation, wedding or nature video suits relaxed; an old movie suits black_and_white; a horror or night
mood suits moody; summer or nostalgia suits warm; a party or kids' event suits vivid.
If the request gives no mood, occasion or style for one of them, answer "not mentioned" for that one.
Requests such as "make it look nice" or "30 seconds for Instagram" say nothing about pace or look.

pace: fast, relaxed, normal, or not mentioned.
look: warm, cool, cinematic, bright, moody, black_and_white, vivid, none (natural colours), or not mentioned.

Request: """


CHANGE = """A user watched a video edit and asks for a change. Turn the request into steps.

action: remove (cut it), shorten, lengthen, restore (bring a cut part back), replace (use other footage),
improve (the user dislikes it but does not say how to fix it), move_first, move_last, or nothing when the
request is not about one part of the video.
part: intro (the opening), ending, shot (a numbered shot or part), words (the part where some words are said).
shot: the shot's number, -1 for the last one, 0 when not said.
words: the words said in that part, or "" when not said.
seconds: how many seconds, or 0 when not said.

Request: """


class Step(BaseModel):
    action: Literal["nothing", "remove", "shorten", "lengthen", "restore", "replace", "improve", "move_first", "move_last"]
    part: Literal["intro", "ending", "shot", "words"]
    shot: int
    words: str
    seconds: float


class Steps(BaseModel):
    steps: list[Step]


class Reading(BaseModel):
    """What the model is asked. "not mentioned" is a real choice, which small models handle better than null."""
    pace: Literal["not mentioned", "fast", "relaxed", "normal"]
    look: Literal["not mentioned", "none", "warm", "cool", "cinematic", "bright", "moody", "black_and_white", "vivid"]


class Score(BaseModel):
    sentence: int
    score: int


class Scores(BaseModel):
    scores: list[Score]


def sentences(captions: list[Caption]) -> list[list[Caption]]:
    """Join captions back into sentences: small models judge fragments badly."""
    out: list[list[Caption]] = [[]]
    for c in captions:
        gap = out[-1] and (c.source != out[-1][-1].source or c.words[0].start - out[-1][-1].words[-1].end > 1)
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

    def ask(self, prompt: str, schema: type[BaseModel]):
        r = httpx.post(f"{self.url}/api/chat", timeout=300, json={
            "model": self.model, "stream": False, "think": False, "format": schema.model_json_schema(),
            "options": {"temperature": 0, "num_ctx": 4096}, "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
        return schema.model_validate(json.loads(r.json()["message"]["content"]))

    def score(self, lines: list[str]) -> list[int]:
        """Importance of every line, 1 to 5. Lines the model skipped count as 3."""
        scores = self.ask(PROMPT + "\n".join(f"{i}: {line}" for i, line in enumerate(lines)), Scores).scores
        out = [3] * len(lines)
        for s in scores:
            if 0 <= s.sentence < len(lines):
                out[s.sentence] = min(5, max(1, s.score))
        return out

    def pick(self, lines: list[str]) -> list[int]:
        """The most important lines: at most one in four, best first."""
        scores = self.score(lines)
        good = [i for i, v in enumerate(scores) if v >= 4]
        return sorted(good, key=lambda i: (-scores[i], i))[:max(1, len(lines) // 4)]

    def importance(self, lines: list[str]) -> list[int]:
        out = []
        for at in range(0, len(lines), BATCH):
            out += self.score(lines[at:at + BATCH])
        return out

    def read_change(self, text: str, names: dict[str, str]) -> Revision:
        """Rules first. The model is asked only about the parts of the request the rules could not read."""
        rev = read_change(text, names)
        if not rev.unread:
            return rev
        unread = " and ".join(rev.unread)
        try:
            steps = self.ask(CHANGE + unread.replace("\n", " ")[:600], Steps).steps[:4]
            setting = self.read_request(unread)
        except (httpx.HTTPError, ValueError, KeyError) as e:
            log.warning("Local model could not read the change, using rules only: %s", e)
            return rev
        found = []
        for st in steps:
            if st.action == "nothing" or (st.part == "shot" and not -50 <= st.shot <= 3000):
                continue
            where = {"words": "about"}.get(st.part, st.part)
            if (where == "shot" and st.shot == 0) or (where == "about" and not st.words.strip()):
                continue
            found.append(Change(action=st.action, where=where, number=st.shot if where == "shot" else None,
                                ordinal=where == "shot" and st.shot < 0, text=st.words.strip()[:120] or None,
                                seconds=st.seconds if 0 < st.seconds <= 600 else None))
        rev.changes += found
        if setting.pace or setting.look:
            rev.settings.pace = rev.settings.pace or setting.pace
            rev.settings.look = rev.settings.look or setting.look
        if found or setting.pace or setting.look:
            rev.unread = []
        return rev

    def read_request(self, prompt: str) -> Request:
        rules = rules_request(prompt)
        if rules.pace and rules.look:
            return rules
        try:
            # Words meant for a title are taken out first: "Fast and Furious" is not a pace.
            a = self.ask(READ + extract(prompt)[1].replace("\n", " ")[:600], Reading)
        except (httpx.HTTPError, ValueError, KeyError) as e:
            log.warning("Local model could not read the request, using rules only: %s", e)
            return rules
        return merge(rules, Request(pace=None if a.pace == "not mentioned" else a.pace,
                                    look=None if a.look == "not mentioned" else a.look))

    def judge(self, plan: EditPlan, o: Options) -> EditPlan:
        """Score every sentence with the local model: the strongest are highlighted and zoomed, and the
        weakest go first when the video must be shorter."""
        if not plan.captions:
            if o.trim_to:
                shorten(plan, [], o.trim_to, can_judge=False)
            return plan
        said = spans(plan.captions)
        try:
            scores = []
            for at in range(0, len(said), BATCH):
                scores += self.score([say(caps) for *_, caps in said[at:at + BATCH]])
        except (httpx.HTTPError, ValueError, KeyError) as e:
            log.warning("Local model failed, using rules only: %s", e)
            plan = super().judge(plan, o)
            plan.notes.append("The local AI model did not answer properly, so this edit uses rules only.")
            return plan
        good = [i for i, v in enumerate(scores) if v >= 4]
        chosen = [said[i] for i in sorted(good, key=lambda i: (-scores[i], i))[:max(1, len(said) // 4)]]
        if o.trim_to:
            # Greetings and sign-offs go first, below anything the model scored: a small model sometimes
            # rates a key point as low as small talk.
            ranked = [0 if importance_by_rules(say(caps)) == 1 else v for (*_, caps), v in zip(said, scores)]
            shorten(plan, [(src, s, e, v) for (src, s, e, _), v in zip(said, ranked)], o.trim_to, can_judge=True)
        for src, s, e, caps in chosen:
            for cap in caps:
                cap.highlight = True
            mid = (s + e) / 2
            for c in plan.clips:
                if o.zooms and c.enabled and c.source == src and c.start <= mid < c.end:
                    c.zoom = Zoom(start=1.0, end=1.18)
        plan.planned_by = self.name
        return plan
