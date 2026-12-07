"""The CPU opponent playing standard chess (chess3d.ai works on either engine)."""

from types import SimpleNamespace

from chess3d import ai
from chess3d.ai import LEVELS, choose_move
from chess3d.engine import GameState, PieceType
from chess3d.standard.engine import Game, parse_square, square_name


def make(fen: str) -> Game:
    game = Game()
    game.set_fen(fen)
    return game


def test_every_level_returns_a_legal_move():
    game = Game()
    for level in LEVELS:
        frm, to, _ = choose_move(game, level, seed=1)
        assert game.find_move(game.grid[frm], to) is not None


def test_finds_mate_in_one():
    game = make('6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1')
    frm, to, promo = choose_move(game, LEVELS[5], seed=1)
    game.apply_move(game.find_move(game.grid[frm], to), promo)
    assert game.state is GameState.WHITE_WINS


def test_promotes_to_a_queen():
    game = make('4k3/P7/8/8/8/8/8/4K3 w - - 0 1')
    frm, to, promo = choose_move(game, LEVELS[5], seed=1)
    assert (square_name(frm), square_name(to)) == ('a7', 'a8') and promo is PieceType.QUEEN


def test_no_move_when_game_is_over():
    game = make('6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1')
    game.apply_move(game.find_move(game.grid[parse_square('a1')], parse_square('a8')), None)
    assert choose_move(game, LEVELS[2], seed=1) is None


def test_time_cap_keeps_the_last_finished_depth(monkeypatch):
    game = make('4k3/8/4p3/3p4/8/8/8/3QK3 w - - 0 1')  # d5 is a defended pawn
    clock, calls = [0.0], [0]
    monkeypatch.setattr(ai, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    depth_one = len(game.all_legal_moves())  # one evaluation per root move

    def evaluate(work, color):
        calls[0] += 1
        if calls[0] == depth_one + 20:  # run out of time partway through depth 2
            clock[0] = 2.0
        return ai.evaluate(work, color)

    frm, to, _ = choose_move(game, ai.Level('timed', 2, 1.0, 0.0), evaluate_fn=evaluate)
    # depth 1 grabs the pawn; a finished depth 2, or a half-finished one, would not
    assert (square_name(frm), square_name(to)) == ('d1', 'd5')
