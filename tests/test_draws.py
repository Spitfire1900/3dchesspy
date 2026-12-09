from chess3d import draws
from chess3d.engine import Color, Game, GameState, PieceType
from chess3d.standard.engine import Game as StandardGame
from chess3d.startrek.engine import TriDGame

KINGS = [
    (PieceType.KING, Color.WHITE, (1, 0, 0)),
    (PieceType.KING, Color.BLACK, (1, 7, 7)),
    (PieceType.PRINCE, Color.WHITE, (0, 0, 0)),
    (PieceType.PRINCE, Color.BLACK, (0, 7, 7)),
]
SHUFFLE = (((1, 0, 0), (1, 0, 1)), ((1, 7, 7), (1, 7, 6)))


def _play(game, frm, to):
    game.apply_move(game.find_move(game.grid[frm], to))


def _shuffle(game):
    for frm, to in SHUFFLE:
        _play(game, frm, to)
    for frm, to in SHUFFLE:
        _play(game, to, frm)


def test_3dc_threefold_repetition_and_undo():
    game = Game()
    game.setup(KINGS)
    _shuffle(game)
    _shuffle(game)
    assert game.state is GameState.DRAW and game.state_reason == 'threefold repetition'
    assert game.undo_move() and game.state is GameState.PLAYING
    assert game.halfmove_clock == 7


def test_3dc_fifty_move_rule():
    game = Game()
    game.setup(KINGS)
    game.halfmove_clock = Game.QUIET_LIMIT - 1
    _play(game, (1, 0, 0), (1, 0, 1))
    assert game.state is GameState.DRAW and game.state_reason == 'fifty-move rule'


def _standard(fen):
    game = StandardGame()
    game.set_fen(fen)
    return game


def test_computer_declines_a_live_game_and_takes_a_dead_or_lost_one():
    for game in (Game(), StandardGame(), TriDGame()):
        assert not draws.accepts(game, Color.BLACK)
    dead = _standard('4k3/8/8/8/8/8/8/R3K2r w - - 20 60')
    assert draws.dead_position(dead) and draws.accepts(dead, Color.BLACK)
    behind = _standard('4k3/8/8/8/8/8/8/Q3K3 w - - 0 60')
    assert draws.accepts(behind, Color.BLACK) and not draws.accepts(behind, Color.WHITE)
    assert not draws.dead_position(behind)


def test_cooldown_after_a_declined_offer():
    # Offered after ply 20 and declined: the next five computer turns stay quiet.
    assert draws.may_offer(20, None)
    assert not any(draws.may_offer(ply, 20) for ply in range(22, 31, 2))
    assert draws.may_offer(32, 20)


def test_agreed_draw_ends_the_game():
    game = TriDGame()
    draws.agree(game)
    assert game.state is GameState.DRAW and game.state_reason == 'by agreement'
    assert game.legal_board_moves() == []
