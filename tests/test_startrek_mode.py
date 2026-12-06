"""Headless tests for the Tri-D mode plumbing (no window needed)."""

from chess3d.engine import PieceType
from chess3d.startrek.engine import PROMOTABLE, TriDGame
from chess3d.startrek.guide import PIECE_ROLE


def test_every_piece_has_a_card():
    game = TriDGame()
    assert {p.type for p in game.pieces} <= set(PIECE_ROLE)
    assert set(PROMOTABLE) <= set(PIECE_ROLE)
    assert PieceType.PRINCE not in PIECE_ROLE
