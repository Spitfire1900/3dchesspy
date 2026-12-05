"""Sound effects: one folder of WAVs per sound pack under ``assets/sounds/``.

A pack provides one file per event name in :data:`EVENTS` (``move.wav`` ...).
Missing files are skipped silently, and ``move_cross`` falls back to ``move``.
The pack is chosen by ``DEFAULT_PACK`` or the ``CHESS3D_SOUND_PACK`` env var.
"""

from __future__ import annotations

import os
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

    def play(self, event: str) -> None:
        if not self.enabled:
            return
        clip = self._clip(event)
        if clip is None and event == 'move_cross':
            clip = self._clip('move')
        if clip is None:
            return
        clip.volume = self.volume
        clip.play(start=0)


DEFAULT_AMBIENCE = 'bajoran'
AMBIENCE_VOLUMES = (0.15, 0.3, 0.5, 0.75)


class Ambience:
    """One long, seamlessly looping background track (music plus room tone).

    The file lives at ``assets/music/<pack>/ambience.wav`` (about five minutes,
    so the loop is rarely noticed) and plays beside the sound effects. The pack
    is chosen by ``DEFAULT_AMBIENCE`` or the ``CHESS3D_AMBIENCE_PACK`` env var.
    A missing file just means silence.
    """

    def __init__(self, pack: str | None = None) -> None:
        self.pack = pack or os.environ.get('CHESS3D_AMBIENCE_PACK', DEFAULT_AMBIENCE)
        self.enabled = True
        self.volume = 0.3
        self._audio = None
        self._started = False

    def _load(self):
        if self._audio is None:
            from ursina import Audio, application

            rel = Path('assets') / 'music' / self.pack / 'ambience.wav'
            if (Path(application.asset_folder) / rel).exists():
                self._audio = Audio(rel.as_posix(), loop=True, autoplay=False, auto_destroy=False)
        return self._audio

    def start(self) -> None:
        audio = self._load()
        if audio is None or not self.enabled:
            return
        audio.volume = self.volume
        if self._started:
            audio.resume()
        else:
            audio.play()
            self._started = True

    def stop(self) -> None:
        if self._audio is not None and self._started:
            self._audio.pause()

    def set_enabled(self, on: bool) -> None:
        self.enabled = on
        self.start() if on else self.stop()

    def set_volume(self, volume: float) -> None:
        self.volume = volume
        if self._audio is not None:
            self._audio.volume = volume
