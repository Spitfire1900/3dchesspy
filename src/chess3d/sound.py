"""Sound effects: one folder of WAVs per sound pack under ``assets/sounds/``.

A pack provides one file per event name in :data:`EVENTS` (``move.wav`` ...).
Missing files are skipped silently, and ``move_cross`` falls back to ``move``.
The pack is chosen by ``DEFAULT_PACK`` or the ``CHESS3D_SOUND_PACK`` env var.
"""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_PACK = 'promenade'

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
