"""Sound effects: one folder of WAVs per sound pack under ``assets/sounds/``.

A pack provides one file per event name in :data:`EVENTS` (``move.wav`` ...).
Missing files are skipped silently, and ``move_cross`` falls back to ``move``.
The pack is chosen by ``DEFAULT_PACK`` or the ``CHESS3D_SOUND_PACK`` env var.
"""

from __future__ import annotations

import math
import os
import random
from pathlib import Path

DEFAULT_PACK = 'bajoran'

EVENTS = (
    'select',  # pick up one of your pieces
    'deselect',  # drop the selection / click empty space
    'move',  # a quiet move on the same board
    'move_cross',  # a move that changes board level
    'capture',
    'castle',
    'promote',
    'check',
    'win',  # game over with a winner
    'draw',
    'undo',
    'new_game',
    'ui_click',  # buttons and toggles
    'invalid',  # illegal target / blocked input
)

VOLUMES = (0.25, 0.5, 0.75, 1.0)


class SoundBank:
    def __init__(self, pack: str | None = None) -> None:
        self.pack = pack or os.environ.get('CHESS3D_SOUND_PACK', DEFAULT_PACK)
        self.enabled = True
        self.volume = 0.75
        self._clips: dict[str, object] = {}

    def _clip(self, event: str):
        if event not in self._clips:
            from ursina import Audio, application

            rel = Path('assets') / 'sounds' / self.pack / f'{event}.wav'
            clip = None
            if (Path(application.asset_folder) / rel).exists():
                clip = Audio(rel.as_posix(), autoplay=False, auto_destroy=False)
            self._clips[event] = clip
        return self._clips[event]

    def play(self, event: str, gain: float = 1.0) -> None:
        if not self.enabled:
            return
        clip = self._clip(event)
        if clip is None and event == 'move_cross':
            clip = self._clip('move')
        if clip is None:
            return
        clip.volume = self.volume * gain
        clip.play(start=0)


AMBIENCE_PACKS = ('quarks', 'shrine', 'nightcycle')
AMBIENCE_VOLUMES = (0.15, 0.3, 0.5, 0.75)
CROSSFADE = 12.0  # seconds over which one track fades into the next


class Track:
    """One ambience track, decoded whole into memory and played from there.

    Ursina's ``Audio`` lets Panda3D *stream* files this long (over the 1 MB
    ``audio-preload-threshold``), and Panda 1.10's WAV stream seeks to
    ``time * byte_rate`` without rounding to a whole sample: about half of all
    resumes land on an odd byte, and the 16-bit samples then play byte-swapped,
    as loud white noise, until the track is stopped. Resuming is exactly that seek
    (the home screen pauses its music while another mode runs), so these tracks are
    loaded as samples, which OpenAL seeks by sample frame. ``Audio.resume`` would
    also reload the clip by name, falling back to streaming, so pausing is done
    here: ``volume``, ``length``, ``play``, ``pause``, ``resume`` and ``stop``
    mirror the parts of ``Audio`` that :class:`Ambience` uses.
    """

    def __init__(self, path: Path) -> None:
        from panda3d.core import AudioManager, Filename
        from ursina.audio import _audio_manager  # ursina updates it every frame

        self._sound = _audio_manager.get_sound(
            Filename.from_os_specific(str(path)), False, AudioManager.SM_sample
        )
        self._volume = 1.0
        self._resume_at: float | None = None

    @property
    def length(self) -> float:
        return self._sound.length()

    @property
    def volume(self) -> float:
        return self._volume

    @volume.setter
    def volume(self, value: float) -> None:
        from ursina.audio import Audio, audio_groups

        self._volume = value  # scaled like an Audio clip in the default 'sfx' group
        self._sound.set_volume(value * Audio.volume_multiplier * audio_groups.sfx.volume_multiplier)

    def play(self) -> None:
        self._resume_at = None
        self._sound.set_time(0.0)
        self._sound.play()

    def pause(self) -> None:
        self._resume_at = self._sound.get_time()
        self._sound.stop()

    def resume(self) -> None:
        if self._resume_at is None:
            return
        self._sound.set_time(self._resume_at)
        self._resume_at = None
        self._sound.play()

    def stop(self, destroy: bool = True) -> None:  # noqa: ARG002 - Audio's signature
        self._resume_at = None
        self._sound.stop()


class Ambience:
    """Shuffled playlist of long ambient tracks with seamless crossfades.

    Each pack provides ``assets/music/<pack>/ambience.wav`` (about five minutes of
    music plus room tone). Tracks are drawn from a shuffled "bag": every pack
    plays once before any plays again, and the first track of a new round is
    never the one that just finished. About ``CROSSFADE`` seconds before a
    track ends the next one starts and the two are cross-faded (equal power).
    Set ``CHESS3D_AMBIENCE_PACK=<pack>`` to loop a single pack (dev aid).
    Missing files are skipped; with no files at all the game stays silent.
    """

    def __init__(self, packs=None, loader=None, rng=None) -> None:
        forced = os.environ.get('CHESS3D_AMBIENCE_PACK')
        self.packs = tuple(packs or ((forced,) if forced else AMBIENCE_PACKS))
        self.enabled = True
        self.volume = 0.3
        self.current = None  # pack name now playing
        self.upcoming = None  # pack name fading in
        self._loader = loader or self._load_audio
        self._rng = rng or random.Random()
        self._clips: dict[str, object] = {}
        self._bag: list[str] = []
        self._last: str | None = None
        self._started = False
        self._paused = False
        self._elapsed = 0.0  # seconds into the current track
        self._next_elapsed = 0.0

    @staticmethod
    def _load_audio(pack: str):
        from ursina import application

        path = Path(application.asset_folder) / 'assets' / 'music' / pack / 'ambience.wav'
        return Track(path) if path.exists() else None

    def _clip(self, pack: str):
        if pack not in self._clips:
            self._clips[pack] = self._loader(pack)
        return self._clips[pack]

    def _available(self) -> list[str]:
        return [p for p in self.packs if self._clip(p) is not None]

    def pick_next(self) -> str | None:
        """Next pack: shuffled bag, never repeating the track that just played."""
        available = self._available()
        if not available:
            return None
        if len(available) == 1:
            return available[0]
        if not self._bag:
            self._bag = available[:]
            self._rng.shuffle(self._bag)
            if self._bag[0] == self._last:  # don't open a new round with a repeat
                j = self._rng.randrange(1, len(self._bag))
                self._bag[0], self._bag[j] = self._bag[j], self._bag[0]
        pack = self._bag.pop(0)
        self._last = pack
        return pack

    def _begin(self, pack: str, volume: float) -> None:
        clip = self._clip(pack)
        clip.volume = volume
        clip.play()

    def start(self) -> None:
        if not self.enabled:
            return
        if self._started:
            if self._paused:
                self._paused = False
                for pack in (self.current, self.upcoming):
                    if pack is not None:
                        self._clip(pack).resume()
            return
        pack = self.pick_next()
        if pack is None:
            return
        self._started = True
        self.current = pack
        self._begin(pack, self.volume)

    def stop(self) -> None:
        if not self._started or self._paused:
            return  # pausing a stopped clip would lose its place in the track
        self._paused = True
        for pack in (self.current, self.upcoming):
            if pack is not None:
                self._clip(pack).pause()

    def set_enabled(self, on: bool) -> None:
        self.enabled = on
        self.start() if on else self.stop()

    def set_volume(self, volume: float) -> None:
        self.volume = volume
        if self.current is not None and self.upcoming is None:
            self._clip(self.current).volume = volume

    def update(self, dt: float = 0.0) -> None:
        """Call every frame: starts the next track near the end and cross-fades.

        Track position is counted from the frame times, not read back from the
        audio device, so it also works where the clip clock does not advance.
        """
        if not self.enabled or self.current is None:
            return
        clip = self._clip(self.current)
        self._elapsed += dt
        remaining = clip.length - self._elapsed
        if self.upcoming is None:
            if remaining > CROSSFADE:
                return
            pack = self.pick_next()
            if pack is None:
                return
            if pack == self.current:  # single-pack playlist: just loop it
                self._begin(pack, self.volume)
                self._elapsed = 0.0
                return
            self.upcoming = pack
            self._begin(pack, 0.0)
            self._next_elapsed = 0.0
            return
        nxt = self._clip(self.upcoming)
        self._next_elapsed += dt
        if remaining <= 0.05:  # old track is done: hand over
            clip.stop(destroy=False)
            clip.volume = self.volume
            nxt.volume = self.volume
            self.current, self.upcoming = self.upcoming, None
            self._elapsed = self._next_elapsed
            return
        progress = min(1.0, max(0.0, 1.0 - remaining / CROSSFADE))
        clip.volume = self.volume * math.cos(progress * math.pi / 2)
        nxt.volume = self.volume * math.sin(progress * math.pi / 2)
