"""Tests for the computer opponent."""

from chess3d.ai import LEVELS, choose_move, snapshot
from chess3d.engine import Color, Game


def test_search_leaves_game_untouched():
    game = Game()
    before = {pos: id(p) for pos, p in game.grid.items()}
    choose_move(game, LEVELS[2], seed=1)
    assert {pos: id(p) for pos, p in game.grid.items()} == before
    assert game.to_move is Color.WHITE and not game.history


def test_snapshot_is_independent():
    game = Game()
    copy_ = snapshot(game)
    assert copy_.grid[(1, 0, 0)] is not game.grid[(1, 0, 0)]
