"""The CPU opponent playing standard chess (chess3d.ai works on either engine)."""

from chess3d.ai import LEVELS, choose_move, snapshot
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


def test_search_leaves_game_untouched():
    game = Game()
    choose_move(game, LEVELS[4], seed=1)
    assert game.to_fen() == Game().to_fen() and not game.history


def test_snapshot_is_independent():
    game = Game()
    copy_ = snapshot(game)
    assert copy_.grid[(0, 0, 0)] is not game.grid[(0, 0, 0)]


def test_takes_a_free_queen():
    game = make('4k3/8/8/3q4/8/8/8/3RK3 w - - 0 1')
    frm, to, _ = choose_move(game, LEVELS[5], seed=1)
    assert square_name(to) == 'd5'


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


def test_cpu_vs_cpu_game_finishes_legally():
    game = Game()
    for _ in range(60):
        if game.state is not GameState.PLAYING:
            break
        frm, to, promo = choose_move(game, LEVELS[1], seed=len(game.history))
        move = game.find_move(game.grid[frm], to)
        assert move is not None
        game.apply_move(move, promo)
