"""Playlist logic of the ambient music (no audio device needed)."""

import random

from chess3d.sound import CROSSFADE, Ambience, Track

LENGTH = 300.0


class FakeClip:
    def __init__(self) -> None:
        self.volume = 0.0
        self.time = 0.0
        self.playing = False
        self.length = LENGTH

    def play(self) -> None:
        self.playing = True

    def pause(self) -> None:
        self.playing = False

    def resume(self) -> None:
        self.playing = True

    def stop(self, destroy: bool = True) -> None:
        assert not destroy, 'a cached clip must survive to be played again'
        self.playing = False
        self.time = 0.0


def run(amb: Ambience, clips: dict, seconds: float, step: float = 0.5) -> list[str]:
    """Advance the fake clock; return the order in which tracks became current."""
    order = [amb.current]
    t = 0.0
    while t < seconds:
        amb.update(step)
        if amb.current != order[-1]:
            order.append(amb.current)
        t += step
    return order


def make(seed: int, packs=('a', 'b', 'c')):
    clips = {p: FakeClip() for p in packs}
    amb = Ambience(packs=packs, loader=clips.get, rng=random.Random(seed))
    amb.start()
    return amb, clips


def test_every_track_plays_before_any_repeats_and_never_back_to_back():
    for seed in range(30):
        amb, clips = make(seed)
        order = run(amb, clips, LENGTH * 3 * 4)
        assert len(order) >= 10
        for i in range(0, len(order) - 2, 3):
            assert sorted(order[i : i + 3]) == ['a', 'b', 'c'], (seed, order)
        assert all(x != y for x, y in zip(order, order[1:], strict=False)), (seed, order)


def test_crossfade_is_equal_power_and_swaps_cleanly():
    amb, clips = make(1)
    first = amb.current
    run(amb, clips, LENGTH - CROSSFADE / 2)  # halfway through the fade
    second = amb.upcoming
    assert second is not None and second != first
    assert clips[first].volume > 0 and clips[second].volume > 0
    power = clips[first].volume ** 2 + clips[second].volume ** 2
    assert abs(power - amb.volume**2) < 0.02
    run(amb, clips, CROSSFADE)
    assert amb.current == second and amb.upcoming is None
    assert not clips[first].playing and clips[second].volume == amb.volume


def test_single_pack_loops_and_missing_packs_are_skipped():
    amb, clips = make(0, packs=('a',))
    order = run(amb, clips, LENGTH * 2)
    assert set(order) == {'a'}
    clips = {'a': FakeClip(), 'b': None}
    amb = Ambience(packs=('a', 'b'), loader=clips.get, rng=random.Random(0))
    amb.start()
    assert amb.current == 'a'


def test_stopping_twice_pauses_once():
    amb, clips = make(0)
    clip = clips[amb.current]
    calls = []
    clip.pause = lambda: calls.append('pause')
    clip.resume = lambda: calls.append('resume')
    amb.stop()
    amb.stop()
    amb.start()
    amb.start()
    assert calls == ['pause', 'resume']


class FakeSound:
    """Stands in for a Panda3D AudioSound: records the times it is played from."""

    def __init__(self) -> None:
        self.time = 0.0
        self.played_from: list[float] = []

    def set_time(self, t: float) -> None:
        self.time = t

    def get_time(self) -> float:
        return self.time

    def play(self) -> None:
        self.played_from.append(self.time)

    def stop(self) -> None:
        self.time = 0.0


def test_track_resumes_where_it_was_paused():
    track = Track.__new__(Track)  # skip loading a real clip
    track._sound, track._resume_at = FakeSound(), None
    track.play()
    track._sound.time = 42.123  # some way into the track
    track.pause()
    track.resume()
    track.resume()  # nothing paused any more: no second restart
    track.stop()
    track.resume()
    assert track._sound.played_from == [0.0, 42.123]
