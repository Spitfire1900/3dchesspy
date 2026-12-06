"""Tests for the computer opponent."""

from chess3d.ai import LEVELS, choose_move, snapshot
from chess3d.engine import Color, Game, PieceType
from test_engine import add, clear_board


def test_every_level_returns_a_legal_move():
    game = Game()
    for level in LEVELS:
        frm, to, promo = choose_move(game, level, seed=1)
        assert game.find_move(game.grid[frm], to) is not None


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


def test_hard_takes_free_queen():
    game = Game()
    clear_board(game)
    add(game, PieceType.ROOK, Color.WHITE, (1, 3, 0))
    add(game, PieceType.QUEEN, Color.BLACK, (1, 3, 5))
    frm, to, _ = choose_move(game, LEVELS[5], seed=1)
    assert to == (1, 3, 5)
