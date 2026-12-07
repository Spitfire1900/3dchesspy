"""Game-mode registry: the home screen lists modes from this data.

A mode is a title, a tagline, some spec lines and a *lazily imported* launch
callable (``module:function``).  Missing modules or unimplemented stubs never
crash the menu; they report availability ``'missing'`` / ``'soon'`` instead.

Launch contract: ``launch(app, tutorial=False)`` takes over the window (the home screen has
already hidden the 3Dc scene) and may return a zero-argument teardown callable;
the home screen calls it before it re-opens.  With ``tutorial`` the mode starts
in its tutorial.  A mode module that is still a stub
sets ``IMPLEMENTED = False``.

``python -m chess3d --mode <id>`` or ``CHESS3D_MODE=<id>`` skips the home screen.
"""

from __future__ import annotations

import importlib
import os
from collections.abc import Callable
from dataclasses import dataclass, field

READY, SOON, MISSING = 'ready', 'soon', 'missing'


@dataclass(frozen=True)
class Mode:
    id: str
    title: str
    tagline: str
    module: str
    func: str
    accent: tuple[int, int, int]  # inlay colour used for the row marker
    specs: tuple[tuple[str, str], ...] = field(default_factory=tuple)

    def _resolve(self):
        try:
            module = importlib.import_module(self.module)
            return module, getattr(module, self.func)
        except (ImportError, AttributeError):
            return None

    def load(self) -> Callable | None:
        """Import the launch callable (None when the module/attribute is missing)."""
        found = self._resolve()
        return found and found[1]

    def availability(self) -> str:
        found = self._resolve()
        if found is None:
            return MISSING
        return READY if getattr(found[0], 'IMPLEMENTED', True) else SOON


MODES: tuple[Mode, ...] = (
    Mode(
        '3dc',
        '3Dc',
        'Three glass boards, one war.',
        'chess3d.modes.classic',
        'launch_3dc',
        (246, 184, 62),
        (
            ('PLAYERS', '2, or vs computer'),
            ('BOARDS', '3 × 8×8, stacked'),
            ('PIECES', '48 a side, incl. Prince'),
            ('DIFFICULTY', 'CPU levels 1–8'),
        ),
    ),
    Mode(
        'standard',
        'Standard Chess',
        'The classic duel on a single board.',
        'chess3d.modes.standard',
        'launch_from_home',
        (44, 190, 176),
        (
            ('PLAYERS', '2, or vs computer'),
            ('BOARDS', '1 × 8×8'),
            ('PIECES', '16 a side'),
            ('DIFFICULTY', 'Gentle to hard'),
        ),
    ),
    Mode(
        'startrek',
        'Star Trek 3D Chess',
        'Tiered decks and movable attack boards.',
        'chess3d.modes.startrek',
        'launch_from_home',
        (214, 52, 66),
        (
            ('PLAYERS', '2, or vs computer'),
            ('BOARDS', '3 tiers + 4 attack'),
            ('PIECES', '16 a side'),
            ('DIFFICULTY', 'Advanced'),
        ),
    ),
)
MODE_IDS = tuple(m.id for m in MODES)


def get(mode_id: str) -> Mode | None:
    return next((m for m in MODES if m.id == mode_id), None)


def requested_mode(env: dict | None = None) -> str | None:
    """Mode id forced by CHESS3D_MODE (set from ``--mode`` too), else None."""
    value = (env if env is not None else os.environ).get('CHESS3D_MODE', '').strip().lower()
    return value if value in MODE_IDS else None
