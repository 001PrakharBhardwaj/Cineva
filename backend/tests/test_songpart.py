"""Which part of the song a video uses: the best part by default, its beginning, or a time the user chose."""
import numpy as np
import pytest

from app.ai.montage import Song, plan_montage
from app.ai.request import rules_request
from app.ai.revise import read_change, revise
from app.ai.songpart import best_start, chosen_start
from app.schema import Media, Options
from tests.test_montage import video
from tests.test_revise import NAMES, montage  # noqa: F401  (fixture)

PERIOD = 0.5


def shaped_song(n=360) -> Song:
    """Three minutes: a quiet intro, a verse, a loud chorus from 60 s to 90 s, then a verse again."""
    beats = [round(i * PERIOD, 3) for i in range(n)]
    energy = [0.1 if b < 20 else 0.95 if 60 <= b < 90 else 0.45 for b in beats]
    return Song("song.mp3", Media(kind="music", duration=n * PERIOD, width=0, height=0, fps=0, has_audio=True),
                beats, energy=energy, hits=[0.4] * n)


def test_the_best_part_is_the_loudest_stretch_starting_where_it_lifts():
    s = shaped_song()
    assert best_start(s.beats, s.energy, 20.0, s.media.duration) == pytest.approx(60.0, abs=1.0)
    assert best_start(s.beats, [], 20.0, s.media.duration) == 0.0  # no measure of the song: its start


def test_a_chosen_start_moves_to_a_beat_and_leaves_room():
    s = shaped_song()
    o = Options(mode="montage", song_start=65.2)
    assert chosen_start(s.beats, s.energy, o, 20, s.media.duration) == 65.0
    o = Options(mode="montage", song_start=179)
    assert chosen_start(s.beats, s.energy, o, 20, s.media.duration) <= 160.0
    assert chosen_start(s.beats, s.energy, Options(mode="montage", song_part="start"), 20, s.media.duration) == 0.0
    assert chosen_start(s.beats, s.energy, Options(mode="montage"), 20, s.media.duration, default="auto") is None


def test_montages_use_the_best_part_unless_told():
    items = [video("a.mp4", 40), video("b.mp4", 40)]
    s = shaped_song()
    best = plan_montage(items, s, Options(mode="montage", length=20))
    assert best.music.start == pytest.approx(60.0, abs=1.0)
    first = plan_montage(items, s, Options(mode="montage", length=20, song_part="start"))
    assert first.music.start == 0.0
    mine = plan_montage(items, s, Options(mode="montage", length=20, song_start=100.3))
    assert mine.music.start == 100.5 or mine.music.start == 100.0
    at = np.cumsum([c.seconds() for c in mine.clips if c.enabled])[:-1] + mine.music.start
    assert all(min(abs(t - b) for b in s.beats) < 0.04 for t in at)  # still cut on the beat


@pytest.mark.parametrize("text, part, at", [("start the song at 1:05", None, 65), ("use the chorus", "best", None),
                                            ("music from 0:30", None, 30), ("use the song from the beginning", "start", None),
                                            ("start the song at 45 seconds", None, 45)])
def test_reads_the_part_of_the_song(text, part, at):
    r = rules_request(text)
    assert r.song_part == part and r.song_start == at and r.length is None


def test_change_requests_move_the_song(montage):
    plan, ctx = montage
    out = revise(plan, read_change("start the song at 0:04", NAMES), ctx)
    assert out.plan.music.start == pytest.approx(4.0, abs=0.6) and out.options.song_start == 4.0
    later = revise(out.plan, read_change("use a later part of the song", NAMES), ctx)
    assert later.plan.music.start > out.plan.music.start
    begin = revise(later.plan, read_change("use the song from the beginning", NAMES), ctx)
    assert begin.plan.music.start < 1.0
