"""Headless tests for the Tri-D mode plumbing (no window needed)."""

import pytest

from chess3d.__main__ import _requested_mode
from chess3d.engine import PieceType
from chess3d.startrek.engine import PROMOTABLE, TriDGame
from chess3d.startrek.guide import PIECE_ROLE


def test_mode_flag(monkeypatch):
    monkeypatch.delenv('CHESS3D_MODE', raising=False)
    assert _requested_mode([]) == '3dc'
    assert _requested_mode(['--mode', 'startrek']) == 'startrek'
    assert _requested_mode(['--mode=startrek']) == 'startrek'
    monkeypatch.setenv('CHESS3D_MODE', 'startrek')
    assert _requested_mode([]) == 'startrek'
    with pytest.raises(SystemExit):
        _requested_mode(['--mode', 'nope'])


def test_every_piece_has_a_card():
    game = TriDGame()
    assert {p.type for p in game.pieces} <= set(PIECE_ROLE)
    assert set(PROMOTABLE) <= set(PIECE_ROLE)
    assert PieceType.PRINCE not in PIECE_ROLE
