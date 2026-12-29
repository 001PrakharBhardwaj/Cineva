"""The font library, text styling and placement, picture adjustments and shot effects."""
import pytest
from pydantic import ValidationError

from app import lettering
from app.render import adjust_filter, ass_colour, caption_lines, fitted, shot_effect, title_lines, video_filter, write_captions
from app.schema import Adjust, Caption, Clip, EditPlan, Media, Title, Word
from tests.test_revise import change, talking


def plan(**kw):
    return EditPlan(width=1080, height=1920, fps=30, **({"clips": [Clip(id="c1", source="a.mp4", start=0, end=6)]} | kw))


def test_every_font_of_the_library_is_there_with_its_licence():
    assert len(lettering.LIBRARY) >= 40
    for f in lettering.LIBRARY.values():
        assert (lettering.FILES / f.file).stat().st_size > 10_000
        assert f.group in lettering.GROUPS and 0.1 < f.cap < 1 and 0.1 < f.wide < 1
    assert len(list((lettering.FOLDER / "licences").iterdir())) == len(lettering.LIBRARY)
    assert {f.id for f in lettering.LIBRARY.values() if f.group == "Hindi"} >= {"yatra", "rozha", "kalam", "tiro"}
    assert [x["id"] for x in lettering.listing()][0] == "anton"


@pytest.mark.parametrize("words, want", [("captions in Bangers", "bangers"), ("use the bebas neue font", "bebas"),
                                         ("title in great vibes", "great_vibes"), ("make it black and white", None),
                                         ("Playfair Display titles", "playfair"), ("permanent marker lettering", "marker")])
def test_fonts_are_found_by_name(words, want):
    f = lettering.find(words)
    assert (f.id if f else None) == want


def test_unknown_fonts_and_colours_are_refused():
    with pytest.raises(ValidationError):
        Title(id="t", text="Hi", font="comic_sans")
    with pytest.raises(ValidationError):
        Title(id="t", text="Hi", color="pink")
    with pytest.raises(ValidationError):
        plan(caption_font="nope")


def test_a_title_in_a_library_font_is_drawn_where_it_was_dragged():
    t = Title(id="t1", kind="opening", text="Summer", font="pacifico", color="#ff6ec8", x=0.25, y=0.8, angle=10,
              animation="rise", effect="glow")
    (s, e, text), = title_lines(plan(titles=[t]))
    f = lettering.LIBRARY["pacifico"]
    assert rf"\fn{f.family}" in text and r"\1c&HC86EFF&" in text and r"\frz-10.0" in text
    assert r"\move(270,1632,270,1536,0,450)" in text and r"\blur" in text
    assert ass_colour("#123456") == "&H563412&"


def test_classic_lettering_stays_as_it_was():
    (_, _, text), = title_lines(plan(titles=[Title(id="t1", kind="opening", text="Summer")], title_style="elegant"))
    assert r"\fnGeorgia" in text and r"\pos(540,960)" in text


def test_typewriter_and_box_text():
    t = Title(id="t1", kind="opening", text="Hey", animation="typewriter", effect="box", seconds=3)
    (_, _, text), = title_lines(plan(titles=[t]))
    assert text.startswith("\x01") and text.count(r"\alpha&HFF&") == 3


def test_the_caption_file_carries_fonts_colours_and_a_box_style(tmp_path):
    p = plan(titles=[Title(id="t1", kind="opening", text="Hey", effect="box", font="anton")],
             caption_font="bangers", caption_color="#ffd400")
    p.captions = [Caption(id="k1", source="a.mp4", words=[Word(text="hello", start=1, end=1.5)])]
    assert write_captions(p, tmp_path / "c.ass")
    ass = (tmp_path / "c.ass").read_text(encoding="utf-8")
    assert "Style: Default,Bangers," in ass and ",&H0000D4FF," in ass
    assert "Style: Box," in ass and ",Box,,0,0,0,,{" in ass


def test_captions_can_be_moved_and_recoloured():
    p = plan(caption_x=0.5, caption_y=0.3, caption_highlight="#ff3b6b", caption_style="pop", caption_font="anton")
    p.captions = [Caption(id="k1", source="a.mp4", words=[Word(text="hello", start=1, end=1.5), Word(text="you", start=1.6, end=2)])]
    lines = caption_lines(p)
    assert all(t.startswith(r"{\an5\pos(540,576)}") for _, _, t in lines)
    assert r"\1c&H6B3BFF&" in lines[0][2] and r"\fnAnton" in lines[0][2]


def test_adjustments_become_filters():
    assert adjust_filter(Adjust()) == ""
    f = adjust_filter(Adjust(exposure=0.5, contrast=0.4, warmth=0.5, shadows=0.3, fade=0.5, sharpen=0.5, vignette=1, grain=1))
    for part in ("eq=brightness=0.050", "colorbalance=rs=0.030", "curves=all='0/0.100", "unsharp=5:5:0.70", "vignette=angle=0.950",
                 "noise=alls=30"):
        assert part in f


def test_shot_effects_and_fitting_join_into_one_graph():
    m = Media(duration=10, width=1920, height=1080, fps=30, has_audio=True)
    p = plan()
    c = Clip(id="c1", source="a.mp4", start=0, end=4, effect="dreamy", mirror=True, fit="blur")
    vf = video_filter(c, m, p)
    assert "split[fta][ftb];[ftb]scale" in vf and "[ftc][ftd]overlay" in vf and ",hflip,format=gbrp,split[dra][drb];[drb]" in vf
    assert "crop=" not in vf.split("[ftc][ftd]")[0].split("[ftb]")[0]
    assert all(shot_effect(e, 1080, 1920) is not None for e in ("none", "mirror", "duotone", "pixelate", "negative"))
    assert fitted("black", 1080, 1920)[-1].startswith("pad=1080:1920")
    same = Media(duration=10, width=1080, height=1920, fps=30, has_audio=True)  # already the video's shape: cropped as ever
    assert "split[fta]" not in video_filter(c, same, p)


def test_fonts_and_colours_by_request():
    p, ctx = talking()
    p.titles = [Title(id="x1", kind="opening", text="Bike fix", font="anton")]
    out = change(p, ctx, "captions in Bangers")
    assert out.plan.caption_font == "bangers" and "set the captions in Bangers" in out.done
    out = change(out.plan, ctx, "use the great vibes font for the title")
    assert out.plan.title_font == "great_vibes" and out.plan.titles[0].font is None
    out = change(out.plan, ctx, "make the title pink")
    assert out.plan.titles[0].color == "#ff6ec8" and "made the titles pink" in out.done
    out = change(out.plan, ctx, "bold titles")
    assert out.plan.title_font is None and out.plan.title_style == "bold"


def test_fonts_named_when_making_the_video():
    from app.ai.request import describe, finish, rules_request
    r = rules_request("30 seconds, titles in Pacifico, black and white")
    assert (r.font, r.font_on, r.look) == ("pacifico", "titles", "black_and_white")
    p = finish(plan(), r)
    assert p.title_font == "pacifico" and p.caption_font is None
    assert "titles in the Pacifico font" in " ".join(describe(r, "montage"))
    assert rules_request("make it satisfying").font is None


def test_the_editor_knows_the_same_fonts():
    import json
    from pathlib import Path
    page = Path(__file__).resolve().parents[2] / "frontend" / "src" / "fonts.json"
    assert json.loads(page.read_text(encoding="utf-8")) == lettering.listing()
