"""Phase 5: changing a finished edit with a request in plain words."""
import json

import numpy as np
import pytest

from app import saved
from app.ai.base import Analysis
from app.ai.montage import Song, plan_montage
from app.ai.revise import Context, read_change, revise
from app.ai.rules import RulesProvider
from app.media import FrameInfo
from app.schema import Caption, Clip, EditPlan, Media, Options, Word
from app.validate import validate_plan

NAMES = {"01.mp4": "beach.mp4", "02.mp4": "party.mp4", "03.jpg": "IMG_2041.jpg", "music.mp3": "song.mp3"}


@pytest.mark.parametrize("text, expected", [
    ("shorten the intro", {"changes": [{"action": "shorten", "where": "intro"}]}),
    ("Replace the last clip", {"changes": [{"action": "replace", "where": "shot", "number": -1, "ordinal": True}]}),
    ("move shot 3 to the start", {"changes": [{"action": "move_first", "where": "shot", "number": 3}]}),
    ("start with shot four", {"changes": [{"action": "move_first", "where": "shot", "number": 4}]}),
    ("swap shot 2 and 5", {"changes": [{"action": "swap", "where": "shot", "number": 2, "other": 5}]}),
    ("swap the first and last shot", {"changes": [{"action": "swap", "where": "shot", "number": 1, "ordinal": True,
                                                   "other": -1, "other_ordinal": True}]}),
    ("put the second shot last", {"changes": [{"action": "move_last", "where": "shot", "number": 2, "ordinal": True}]}),
    ("make shot 2 longer by 2 seconds", {"changes": [{"action": "lengthen", "where": "shot", "number": 2, "seconds": 2.0}]}),
    ("cut the first 3 seconds", {"changes": [{"action": "remove", "where": "intro", "seconds": 3.0}]}),
    ("cut the bit at 0:12", {"changes": [{"action": "remove", "where": "at", "seconds": 12.0}]}),
    ("cut the part where I say thanks for watching",
     {"changes": [{"action": "remove", "where": "about", "text": "thanks for watching"}]}),
    ('cut "so yeah"', {"changes": [{"action": "remove", "where": "about", "text": "so yeah"}]}),
    ("remove beach", {"changes": [{"action": "remove", "where": "file", "text": "01.mp4"}]}),
    ("bring back the intro", {"changes": [{"action": "restore", "where": "intro"}]}),
    ("the ending drags", {"changes": [{"action": "shorten", "where": "ending"}]}),
    ("the last shot is boring", {"changes": [{"action": "improve", "where": "shot", "number": -1, "ordinal": True}]}),
    ("make it 20 seconds", {"settings": {"length": 20}}),
    ("make it shorter", {"length_step": -1}),
    ("make it warmer, and faster", {"settings": {"pace": "fast", "look": "warm"}}),
    ("no zooms please", {"settings": {"zooms": False}}),
    ("start with the best shot", {"settings": {"open_with_best": True}}),
    ("music quieter", {"music": "quieter"}),
    ("remove the music", {"music": "off"}),
    ("make the captions bigger and move them to the top",
     {"settings": {"captions": True, "caption_position": "top"}, "caption_step": 1}),
    ("warmer colours and no zooms", {"settings": {"look": "warm", "zooms": False}}),
    ("bigger captions and a warmer look", {"settings": {"captions": True, "look": "warm"}, "caption_step": 1}),
    ("undo", {"undo": True}),
    ("hello there", {"unread": ["hello there"]}),
])
def test_reads_change_requests(text, expected):
    assert read_change(text, NAMES).model_dump(exclude_defaults=True) == expected


def test_several_changes_in_one_request():
    r = read_change("Shorten the intro, replace the last shot and make the music louder", NAMES)
    assert [c.action for c in r.changes] == ["shorten", "replace"] and r.music == "louder"


# ---- montages

def video(name, seconds, brightness=120, good_from=0.0):
    frames = [FrameInfo(t, None, brightness if t >= good_from else 15, 300, 5) for t in np.arange(0.25, seconds, 0.5)]
    return Analysis(source=name, media=Media(duration=seconds, width=1920, height=1080, fps=30, has_audio=True),
                    frames=frames)


def song(bpm=120, seconds=60):
    beats = list(np.round(np.arange(0.3, seconds, 60 / bpm), 3))
    return Song("music.mp3", Media(kind="music", duration=seconds, width=0, height=0, fps=0, has_audio=True), beats)


@pytest.fixture
def montage():
    items, s = [video("01.mp4", 30), video("02.mp4", 30)], song()
    o = Options(mode="montage", length=12)
    plan = plan_montage(items, s, o)
    media = {a.source: a.media for a in items} | {s.source: s.media}
    ctx = Context(mode="montage", media=media, options=o, names=NAMES, items=items, song=s, first_music=plan.music,
                  replan=lambda changed: plan_montage(items, s, changed))
    return plan, ctx


def change(plan, ctx, text):
    out = revise(plan, read_change(text, ctx.names), ctx)
    if out.plan is not None:
        validate_plan(out.plan, ctx.media)
    return out


def on_beat(plan):
    """Every cut lands on a beat of the song."""
    beats = np.array(plan.music.beats) - plan.music.start
    at = np.cumsum([c.end - c.start for c in plan.clips if c.enabled])[:-1]
    return all(np.min(np.abs(beats - t)) < 0.04 for t in at)


def test_shorten_the_intro_keeps_cuts_on_the_beat(montage):
    plan, ctx = montage
    out = change(plan, ctx, "shorten the intro")
    first, new = plan.clips[0], out.plan.clips[0]
    assert new.end - new.start < first.end - first.start and on_beat(out.plan)
    assert [c.id for c in out.plan.clips[1:]] == [c.id for c in plan.clips[1:]]  # nothing else moved
    assert out.plan.clips[1:] == plan.clips[1:]
    assert out.plan.notes[0].startswith("Changed: shortened shot 1")


def test_replace_the_last_shot_uses_unused_footage(montage):
    plan, ctx = montage
    out = change(plan, ctx, "replace the last shot")
    old, new = plan.clips[-1], out.plan.clips[-1]
    assert (new.source, new.start) != (old.source, old.start)
    assert abs((new.end - new.start) - (old.end - old.start)) < 1e-3 and new.fade_out
    used = [(c.source, c.start, c.end) for c in out.plan.clips[:-1]]
    assert not any(src == new.source and s < new.end and new.start < e for src, s, e in used)
    assert "swapped shot" in out.done[0]
    # Footage the user cut is not brought back as a replacement.
    cut = change(plan, ctx, "remove beach")
    out = change(cut.plan, ctx, "replace the last shot")
    assert out.plan.clips[-1].source != "01.mp4"


def test_moves_and_swaps(montage):
    plan, ctx = montage
    ids = [c.id for c in plan.clips]
    out = change(plan, ctx, "move shot 3 to the start")
    assert [c.id for c in out.plan.clips] == [ids[2], ids[0], ids[1], *ids[3:]]
    assert out.plan.clips[0].fade_in and not out.plan.clips[1].fade_in and on_beat(out.plan)
    out = change(plan, ctx, "swap the first and last shot")
    assert out.plan.clips[0].id == ids[-1] and out.plan.clips[-1].id == ids[0]
    out = change(plan, ctx, "move the last shot to the end")
    assert out.plan is None and out.not_done == [f"shot {len(ids)} is already last"]
    out = change(plan, ctx, "the second shot is boring")
    assert out.plan.clips[1].source != plan.clips[1].source or out.plan.clips[1].start != plan.clips[1].start


def test_cut_and_bring_back(montage):
    plan, ctx = montage
    out = change(plan, ctx, "remove shot 2")
    assert not out.plan.clips[1].enabled and out.done == ["cut shot 2"]
    back = change(out.plan, ctx, "bring back shot 2")
    assert back.plan.clips[1].enabled


def test_music_and_sound(montage):
    plan, ctx = montage
    off = change(plan, ctx, "no music")
    assert off.plan.music is None and all(c.volume == 1 for c in off.plan.clips)
    on = change(off.plan, ctx, "put the music back")
    assert on.plan.music == plan.music and all(c.volume == 0.25 for c in on.plan.clips)
    quiet = change(plan, ctx, "music quieter")
    assert quiet.plan.music.volume < plan.music.volume


def test_a_new_length_plans_again_but_keeps_choices(montage):
    plan, ctx = montage
    looked = change(plan, ctx, "cinematic look").plan
    out = change(looked, ctx, "make it 20 seconds")
    total = sum(c.end - c.start for c in out.plan.clips if c.enabled)
    assert 18 <= total <= 21 and out.plan.look == "cinematic" and out.options.length == 20 and on_beat(out.plan)


def test_what_cannot_be_done_is_said(montage):
    plan, ctx = montage
    out = change(plan, ctx, "shot 40 should go")
    assert out.plan is None and "there is no shot 40" in out.not_done[0]
    out = change(plan, ctx, "play it backwards")
    assert out.plan is None and any("whole video backwards" in x for x in out.not_done)
    out = change(plan, ctx, "remove beach and remove party")
    assert out.plan is not None and any(c.enabled for c in out.plan.clips)
    assert "that would leave nothing in the video" in out.not_done


# ---- talking videos

def talking():
    said = [("Hi everyone, welcome back.", 0.2), ("Today I show you how to fix a bike chain.", 2.5),
            ("First, flip the bike over.", 6.0), ("Thanks for watching, see you next time.", 9.0)]
    captions, clips, at = [], [], 0.0
    for i, (text, start) in enumerate(said):
        words = text.split()
        step = 0.3
        ws = [Word(text=w, start=round(start + j * step, 2), end=round(start + (j + 1) * step - 0.05, 2))
              for j, w in enumerate(words)]
        captions.append(Caption(id=f"t{i + 1}", source="source.mp4", words=ws))
        end = ws[-1].end + 0.15
        clips.append(Clip(id=f"c{2 * i + 1}", source="source.mp4", start=round(max(0, start - 0.15), 2), end=round(end, 2)))
        nxt = said[i + 1][1] - 0.15 if i + 1 < len(said) else 12.0
        clips.append(Clip(id=f"c{2 * i + 2}", source="source.mp4", start=round(end, 2), end=round(nxt, 2),
                          kind="silence", enabled=False))
    plan = EditPlan(width=720, height=1280, fps=30, clips=clips, captions=captions)
    media = {"source.mp4": Media(duration=12, width=1280, height=720, fps=30, has_audio=True)}
    return plan, Context(mode="talking", media=media, options=Options(), names={"source.mp4": "me.mp4"})


def visible_words(plan):
    return [w.text for cap in plan.captions for w in cap.words
            if any(c.enabled and c.start <= (w.start + w.end) / 2 < c.end for c in plan.clips)]


def test_cut_the_intro_of_a_talking_video():
    plan, ctx = talking()
    out = change(plan, ctx, "cut the intro")
    assert visible_words(out.plan)[:3] == ["Today", "I", "show"]
    assert "opening sentence" in out.done[0]


def test_cut_the_part_where_i_say():
    plan, ctx = talking()
    out = change(plan, ctx, "cut the part where I say flip the bike")
    words = visible_words(out.plan)
    assert "flip" not in words and "Today" in words and "Thanks" in words
    back = change(out.plan, ctx, "bring back the part where I say flip the bike")
    assert "flip" in visible_words(back.plan)


def test_talking_captions_and_length():
    plan, ctx = talking()
    out = change(plan, ctx, "make the captions bigger and put them at the top")
    assert out.plan.caption_size == "large" and out.plan.caption_position == "top"
    out = change(plan, ctx, "make it 5 seconds")  # the greeting and sign-off go first
    words = visible_words(out.plan)
    assert "Hi" not in words and "Thanks" not in words and "chain." in words
    assert out.options.trim_to == 5


def test_talking_refuses_reordering():
    plan, ctx = talking()
    out = change(plan, ctx, "move the last part to the start")
    assert out.plan is None and "moving parts of a talking video" in out.not_done[0]


def test_analysis_is_kept_and_read_back(tmp_path):
    a = video("01.mp4", 4)
    a.words = [Word(text="hi", start=0.1, end=0.4)]
    a.quiet, a.scenes = [(1.0, 2.0)], [1.5]
    a.frames[0].face = (0.4, 0.5)
    saved.save(tmp_path, [a], song())
    items, s = saved.load(tmp_path)
    assert items[0] == a and s.beats == song().beats
    (tmp_path / saved.FILE).write_text("{broken", encoding="utf-8")
    assert saved.load(tmp_path) is None
    assert json.loads(json.dumps(RulesProvider().read_change("undo", {}).model_dump()))["undo"]
