"""Titles and text on the picture."""
import json
import re

import pytest

from app import config, media
from app.ai.request import describe, finish, rules_request
from app.ai.revise import read_change, revise
from app.ai.titles import add_text, extract, retarget, set_title, shown
from app.pipeline import finished
from app.render import title_lines, write_captions
from app.schema import Clip, EditPlan, Options, Title
from app.validate import PlanError, validate_plan
from tests.test_revise import montage  # noqa: F401  (fixture)
from tests.test_server import client, clip, upload, wait  # noqa: F401  (fixtures)


@pytest.mark.parametrize("text, want, rest", [
    ('30 seconds, title "Goa 2026", cinematic', {"title": "Goa 2026"}, "30 seconds, , cinematic"),
    ('add a title “Happy Birthday Riya!” with subtitle "Turning 21"', {"title": "Happy Birthday Riya!", "subtitle": "Turning 21"}, ""),
    ("fast, titled Summer in Goa, 20 seconds", {"title": "Summer in Goa"}, "fast, , 20 seconds"),
    ('end with "Visit us at Cafe Lila"', {"end_text": "Visit us at Cafe Lila"}, ""),
    ("end card 'Open daily 8am'", {"end_text": "Open daily 8am"}, ""),
    ('add the text "Day 2" at 0:12', {"texts": [{"text": "Day 2", "at": 12.0}]}, ""),
    ('put "Sunset" at 8 seconds', {"texts": [{"text": "Sunset", "at": 8.0}]}, ""),
    ('at 1:05 show "The market"', {"texts": [{"text": "The market", "at": 65.0}]}, ""),
    ('change the title to "Goa 2027"', {"title": "Goa 2027"}, ""),
    ('remove the text "Day 2"', {"drop": ["day 2"]}, ""),
    ("remove the title", {"drop": ["opening"]}, "remove the title"),
    ("remove the end card", {"drop": ["ending"]}, "remove the end card"),
    ("add a title", {"asked_without_words": True}, "add a title"),
    ('cut the part where I say "thanks for watching"', {}, 'cut the part where I say "thanks for watching"'),
])
def test_reads_words_to_show_as_typed(text, want, rest):
    found, left = extract(text)
    assert {k: v for k, v in found.model_dump().items() if v} == want
    assert left == rest


def test_title_words_are_not_read_as_settings():
    r = rules_request('title "Fast and Furious", calm, 30 seconds')
    assert r.title == "Fast and Furious" and r.pace == "relaxed" and r.length == 30
    r = rules_request('sub-title "Black and white memories" with title "Us"')
    assert r.look is None and r.captions is None and r.subtitle == "Black and white memories"
    assert "a title without its words" in " ".join(rules_request("add slow motion and a title").unsupported)


def plan(n=3, seconds=4.0):
    return EditPlan(width=1080, height=1920, fps=30,
                    clips=[Clip(id=f"c{i + 1}", source="a.mp4", start=i * 10, end=i * 10 + seconds) for i in range(n)])


def test_titles_are_placed_on_the_finished_video():
    p = plan()
    r = rules_request('title "Goa 2026" subtitle "A family trip", end with "Thanks", add the text "Beach" at 0:05')
    finish(p, r)
    when = {t.text: (round(s, 2), round(e, 2)) for t, s, e in shown(p)}
    opening = next(t for t in p.titles if t.kind == "opening")
    assert opening.sub == "A family trip" and when["Goa 2026"] == (0, 3)
    assert when["Thanks"] == (8.5, 12) and when["Beach"] == (5, 7.5)
    beach = next(t for t in p.titles if t.text == "Beach")
    assert (beach.clip, beach.offset) == ("c2", 1.0)
    assert "the title “Goa 2026” with “A family trip” under it" in describe(r, "montage")[0]
    p.clips.insert(0, p.clips.pop(1))  # the shot moves first: its text moves with it
    assert {t.text: round(s, 2) for t, s, _ in shown(p)}["Beach"] == 1
    p.clips[0].enabled = False  # cut: its text is hidden, the rest stays
    assert "Beach" not in {t.text for t, *_ in shown(p)} and len(shown(p)) == 2
    validate_plan(p, {"a.mp4": _media()})


def _media():
    from app.schema import Media
    return Media(duration=60, width=1920, height=1080, fps=30, has_audio=True)


def test_bad_titles_are_refused():
    p = plan()
    p.titles = [Title(id="x1", kind="text", text="Hi", clip="c9")]
    with pytest.raises(PlanError, match="does not exist"):
        validate_plan(p, {"a.mp4": _media()})
    p.titles = [Title(id="x1", kind="opening", text="A"), Title(id="x2", kind="opening", text="B")]
    with pytest.raises(PlanError, match="more than one opening"):
        validate_plan(p, {"a.mp4": _media()})
    with pytest.raises(ValueError):
        Title(id="x1", text="")


def test_title_text_cannot_inject_commands_and_long_titles_shrink(tmp_path):
    p = plan()
    set_title(p, "opening", r"Hi {\b1\pos(0,0)} there")
    add_text(p, "A much much longer line of text for the screen", 5)
    lines = title_lines(p)
    assert len(lines) == 2 and r"{\b1" not in lines[0][2] and "(/b1/pos(0,0))" in lines[0][2]
    size = lambda line: float(re.search(r"\\fs(\d+)", line[2]).group(1))
    assert size(lines[1]) < size(lines[0])
    assert write_captions(p, tmp_path / "c.ass")  # no captions, but titles: the file is written
    assert not write_captions(plan(), tmp_path / "d.ass")
    p.title_style = "elegant"
    assert r"\fnGeorgia" in title_lines(p)[0][2]


def test_replanning_keeps_text_at_the_same_moment():
    old = plan()
    set_title(old, "opening", "Goa")
    add_text(old, "Beach", 5)
    new = plan(n=6, seconds=2.0)
    retarget(old, new)
    beach = next(t for t in new.titles if t.text == "Beach")
    assert (beach.clip, beach.offset) == ("c3", 1.0) and any(t.kind == "opening" for t in new.titles)


def test_form_titles_and_lettering_from_the_preset():
    p = finished(plan(), None, Options(mode="montage", preset="birthday", title=" Happy birthday! ", subtitle="21",
                                       end_text="Love, Mum"), {"a.mp4": _media()})
    assert p.title_style == "elegant"
    assert [(t.kind, t.text, t.sub) for t in p.titles] == [("opening", "Happy birthday!", "21"), ("ending", "Love, Mum", None)]
    p = finished(plan(), None, Options(title_style="minimal"), {"a.mp4": _media()})
    assert p.title_style == "minimal" and p.titles == []


def change(plan, ctx, text):
    out = revise(plan, read_change(text, ctx.names), ctx)
    if out.plan is not None:
        validate_plan(out.plan, ctx.media)
    return out


def test_titles_by_change_request(montage):  # noqa: F811
    plan, ctx = montage
    out = change(plan, ctx, 'add the title "Goa 2026" and end with "See you soon"')
    assert out.done == ["added the title “Goa 2026”", "ended the video with “See you soon”"]
    out = change(out.plan, ctx, 'change the title to "Goa 2027", add the text "Day 2" at 0:03')
    assert "changed the title to “Goa 2027”" in out.done and "added the text “Day 2” at 0:03.0" in out.done
    day = next(t for t in out.plan.titles if t.text == "Day 2")
    out = change(out.plan, ctx, "make the titles elegant and move them to the top")
    assert out.plan.title_style == "elegant" and all(t.position == "top" for t in out.plan.titles)
    out = change(out.plan, ctx, "make it 20 seconds")  # a fresh plan: titles kept, text at the same moment
    assert {t.text for t in out.plan.titles} == {"Goa 2027", "See you soon", "Day 2"} and out.plan.title_style == "elegant"
    assert abs({t.text: s for t, s, _ in shown(out.plan)}["Day 2"] - 3) < 0.05
    out = change(out.plan, ctx, 'remove the text "Day 2" and remove the end card')
    assert [t.text for t in out.plan.titles] == ["Goa 2027"]
    nothing = change(out.plan, ctx, 'remove the text "Nope"')
    assert nothing.plan is None and "there is no text “nope” in the video" in nothing.not_done
    late = change(out.plan, ctx, 'add the text "Late" at 5:00')
    assert late.plan is None and "the video is only" in late.not_done[0]
    assert day.clip is not None


def test_titles_from_the_form_through_the_server(client, clip):  # noqa: F811
    with open(clip, "rb") as f:
        r = client.post("/api/projects", files={"file": ("me.mp4", f)},
                        data={"options": json.dumps({"title": "Hello there", "end_text": "Bye!", "title_style": "minimal"})})
    p = wait(client, r.json()["id"])
    assert p["status"] == "ready", p["error"]
    plan = client.get(f"/api/projects/{p['id']}/plan").json()["plan"]
    assert [t["text"] for t in plan["titles"]] == ["Hello there", "Bye!"] and plan["title_style"] == "minimal"
    assert media.probe(config.PROJECTS / p["id"] / "result.mp4").duration > 2
    plan["titles"].append({"id": "x9", "kind": "text", "text": "Lost", "clip": "nope"})
    assert client.put(f"/api/projects/{p['id']}/plan", json=plan).status_code == 422
    names = {x["name"] for x in client.get("/api/presets").json()}
    assert all(x["hints"]["title"] for x in client.get("/api/presets").json()) and "promo" in names
