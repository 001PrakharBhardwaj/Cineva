"""Lyric edits: lyrics timed to the singing, shots that change with the lines, and the words on the picture."""
import numpy as np

from app import ffmpeg, media
from app.ai import lyrics as lyr
from app.ai.montage import Song, plan_montage
from app.ai.request import apply, fit, rules_request
from app.ai.revise import read_change, revise
from app.render import lyric_lines, render, write_captions
from app.schema import Clip, EditPlan, Lyric, Media, Music, Options, Word
from tests.test_montage import song, video
from tests.test_revise import NAMES, montage  # noqa: F401  (fixture)

# Made-up lines, sung one word every 0.4 seconds, a line every 2.5 seconds from 3 seconds into the song.
SUNG = ["raat ki roshni mein", "hum chalte rahe", "sheher ki galiyon se", "dil ki dhadkan tak", "yeh lamha hamara",
        "kabhi na ruke", "chalo phir se", "naya safar"]


def heard(start=3.0, gap=2.5) -> list[list[Word]]:
    return [[Word(text=w, start=round(start + i * gap + j * 0.4, 3), end=round(start + i * gap + j * 0.4 + 0.35, 3))
             for j, w in enumerate(line.split())] for i, line in enumerate(SUNG)]


def lines(start=3.0, gap=2.5) -> list[Lyric]:
    return [Lyric(id=f"l{i + 1}", words=p) for i, p in enumerate(heard(start, gap))]


def test_pasted_lines_are_split_and_cleaned():
    out = lyr.written_lines("[Chorus]\nRaat ki roshni mein hum chalte rahe saath\n\n(Verse 2)\nDil ki dhadkan")
    assert out == [["Raat", "ki", "roshni"], ["mein", "hum", "chalte"], ["rahe", "saath"], ["Dil", "ki", "dhadkan"]] or \
        all(len(x) <= lyr.LINE_WORDS for x in out)
    assert ["Dil", "ki", "dhadkan"] in out and not any("Chorus" in " ".join(x) for x in out)


def test_pasted_lyrics_keep_their_spelling_and_take_the_heard_times():
    pasted = "Raat Ki Roshni Mein\nHum Chalte Rahe\nSheher ki galiyon se"
    got = lyr.lyrics_from(heard(), pasted)
    assert [" ".join(w.text for w in l.words) for l in got] == ["Raat Ki Roshni Mein", "Hum Chalte Rahe", "Sheher ki galiyon se"]
    assert got[1].words[0].start == heard()[1][0].start  # anchored on what was heard
    assert all(a.start <= b.start for l in got for a, b in zip(l.words, l.words[1:]))


def test_lyrics_in_another_script_are_spread_over_the_singing():
    # The model wrote other words (another script, say): no anchors, so the pasted words share out the singing.
    other = [[Word(text="x" * len(w.text), start=w.start, end=w.end) for w in p] for p in heard()]
    got = lyr.lyrics_from(other, "\n".join(SUNG[:2]))
    starts = [w.start for l in got for w in l.words]
    assert starts == sorted(starts) and starts[0] == 3.0 and starts[-1] < heard()[-1][-1].end


def test_heard_lyrics_become_short_lines():
    got = lyr.lyrics_from(heard(), None)
    assert len(got) >= len(SUNG) and all(len(l.words) <= lyr.LINE_WORDS for l in got)


def test_shots_change_with_the_lines_and_end_after_a_line():
    beats = [round(0.5 * i, 3) for i in range(80)]
    frames, start = lyr.cuts(lines(), beats, 12.0, 40.0, 30, 2.2)
    assert 2.0 <= start <= 3.0  # just before the singing, on a beat
    cut_at = np.cumsum(frames)[:-1] / 30 + start
    line_starts = [l.words[0].start for l in lines()]
    for t in cut_at:
        assert min(abs(t - s) for s in line_starts) < 0.25  # every cut is where a line begins
    end = start + sum(frames) / 30
    assert not any(l.words[0].start < end - 0.05 < l.words[-1].end for l in lines())  # never mid-line


def test_lyric_montage_plans_cuts_on_lines():
    items, s = [video("a.mp4", 30), video("b.mp4", 30)], song()
    s = Song(s.source, s.media, s.beats, lines(), True)
    plan = plan_montage(items, s, Options(mode="montage", preset="lyric", length=15))
    assert plan.show_lyrics and len(plan.lyrics) == len(SUNG)
    assert any("lyrics appear" in n for n in plan.notes)
    plain = plan_montage(items, Song(s.source, s.media, s.beats), Options(mode="montage", preset="lyric", length=15))
    assert not plain.show_lyrics


def test_reads_lyric_requests():
    r = rules_request("make a lyric edit with pink lyrics on the left")
    assert r.preset == "lyric" and r.lyrics and r.lyric_color == "pink" and r.lyric_position == "left"
    assert rules_request("white and pink lyrics").lyric_color == "mix"
    assert rules_request("no lyrics").lyrics is False
    o = apply(fit(rules_request("lyric edit"), "montage"), Options(mode="montage"))
    assert o.preset == "lyric" and o.lyrics and o.transitions == "none"
    talk = fit(rules_request("show the lyrics"), "talking")
    assert talk.lyrics is None and any("lyrics" in u for u in talk.unsupported)


def sung_plan(**more) -> EditPlan:
    clips = [Clip(id="c1", source="a.mp4", start=0, end=3, focus_x=0.8, focus_y=0.4),
             Clip(id="c2", source="a.mp4", start=3, end=6, focus_x=0.2, focus_y=0.4),
             Clip(id="c3", source="a.mp4", start=6, end=9)]
    return EditPlan(**{"width": 320, "height": 180, "fps": 30, "clips": clips, "show_captions": False, "lyrics": lines(),
                       "show_lyrics": True, "music": Music(source="song.mp3", start=2.8), **more})


def test_lyrics_sit_beside_the_person_and_appear_word_by_word():
    found = {"a.mp4": Media(duration=20, width=1280, height=720, fps=30, has_audio=True)}
    out = lyric_lines(sung_plan(), found)
    assert len(out) >= 3
    assert r"\an4" in out[0][2]  # the person is on the right: the words go on the left
    assert r"\an6" in out[1][2]  # and on the right when the person is on the left
    assert r"\t(" in out[0][2] and r"\alpha&HFF&" in out[0][2]  # later words fade in as they are sung
    assert all(0 <= s < e <= 9 for s, e, _ in out)
    whole = lyric_lines(sung_plan(lyric_reveal="line", lyric_position="bottom"), found)
    assert r"\alpha&HFF&" not in whole[1][2] and r"\an2" in whole[0][2]
    assert lyric_lines(sung_plan(show_lyrics=False), found) == []


def test_change_requests_style_the_lyrics(montage):
    plan, ctx = montage
    off = revise(plan, read_change("pink lyrics", NAMES), ctx)
    assert off.plan is None or not off.plan.show_lyrics  # it was made without lyrics: nothing to show
    assert any("lyrics were not found" in x for x in off.not_done)
    plan.lyrics, plan.show_lyrics = lines(), True
    out = revise(plan, read_change("gold lyrics at the bottom", NAMES), ctx)
    assert out.plan.lyric_color == "gold" and out.plan.lyric_position == "bottom"
    gone = revise(out.plan, read_change("no lyrics", NAMES), ctx)
    assert not gone.plan.show_lyrics


def test_lyrics_render(tmp_path):
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=10", "-f", "lavfi", "-i", "sine=f=300:d=10",
                "-c:v", "libx264", "-c:a", "aac", tmp_path / "a.mp4"])
    ffmpeg.run(["-f", "lavfi", "-i", "sine=f=500:d=30", "-c:a", "libmp3lame", tmp_path / "song.mp3"])
    found = {"a.mp4": media.probe(tmp_path / "a.mp4"), "song.mp3": media.probe_music(tmp_path / "song.mp3")}
    plan = sung_plan()
    assert write_captions(plan, tmp_path / "c.ass", found)
    render(plan, tmp_path, found, tmp_path / "out.mp4")
    assert abs(media.probe(tmp_path / "out.mp4").duration - 9) < 0.1
