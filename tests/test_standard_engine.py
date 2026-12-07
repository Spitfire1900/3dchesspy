"""Rules tests for the standard-chess engine."""

import pytest

from chess3d.engine import GameState, MoveKind, PieceType
from chess3d.standard.engine import (
    PROMOTABLE,
    START_FEN,
    Game,
    parse_square,
    square_name,
)

KIWIPETE = 'r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1'
POSITION3 = '8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1'
POSITION4 = 'r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1'
POSITION5 = 'rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8'


def make(fen: str) -> Game:
    game = Game()
    game.set_fen(fen)
    return game


def play(game: Game, *moves: str) -> None:
    """Play moves given as 'e2e4' (or 'e7e8q' for promotions)."""
    for text in moves:
        frm, to = parse_square(text[:2]), parse_square(text[2:4])
        move = game.find_move(game.grid[frm], to)
        assert move is not None, f'illegal move {text}'
        promo = None
        if move.kind is MoveKind.PROMOTION:
            promo = {'q': PieceType.QUEEN, 'r': PieceType.ROOK, 'b': PieceType.BISHOP}.get(
                text[4], PieceType.KNIGHT
            )
        game.apply_move(move, promo)


def dests(game: Game, square: str) -> set[str]:
    return {square_name(m.to) for m in game.legal_moves(game.grid[parse_square(square)])}


# ------------------------------------------------------------------ setup


def test_fen_round_trip():
    for fen in (KIWIPETE, POSITION3, POSITION4, POSITION5):
        assert make(fen).to_fen() == fen


# ------------------------------------------------------------------ perft


def test_perft_start():
    assert Game().perft(3) == 8902


def test_perft_kiwipete():
    assert make(KIWIPETE).perft(3) == 97862


@pytest.mark.parametrize(
    'fen,counts',
    [
        (POSITION3, (14, 191, 2812)),
        (POSITION4, (6, 264, 9467)),
        (POSITION5, (44, 1486)),
    ],
)
def test_perft_special_positions(fen, counts):
    game = make(fen)
    for depth, nodes in enumerate(counts, start=1):
        assert game.perft(depth) == nodes


# ------------------------------------------------------------ castling


def test_castling_both_sides():
    game = make('r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1')
    assert {'g1', 'c1'} <= dests(game, 'e1')
    play(game, 'e1g1')
    assert game.grid[parse_square('f1')].type is PieceType.ROOK
    assert game.grid[parse_square('g1')].type is PieceType.KING
    assert 'c8' in dests(game, 'e8')
    assert 'g8' not in dests(game, 'e8')  # the rook now on f1 covers f8
    play(game, 'e8c8')
    assert game.grid[parse_square('d8')].type is PieceType.ROOK


def test_castling_not_out_of_through_or_into_check():
    # in check from the rook on e8
    assert 'g1' not in dests(make('4r2k/8/8/8/8/8/8/R3K2R w KQ - 0 1'), 'e1')
    # f1 attacked
    assert 'g1' not in dests(make('5r1k/8/8/8/8/8/8/R3K2R w KQ - 0 1'), 'e1')
    # g1 attacked
    assert 'g1' not in dests(make('6rk/8/8/8/8/8/8/R3K2R w KQ - 0 1'), 'e1')
    # d1 attacked blocks queenside; b1 attacked does not
    assert 'c1' not in dests(make('3r3k/8/8/8/8/8/8/R3K2R w KQ - 0 1'), 'e1')
    assert 'c1' in dests(make('1r5k/8/8/8/8/8/8/R3K2R w KQ - 0 1'), 'e1')


def test_castling_rights_lost_after_moves():
    game = make('r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1')
    play(game, 'h1h2', 'a8a7', 'h2h1', 'a7a8')
    assert 'g1' not in dests(game, 'e1') and 'c1' in dests(game, 'e1')
    assert game.to_fen().split()[2] == 'Qk'


# ---------------------------------------------------------- en passant


def test_en_passant_capture_and_expiry():
    game = Game()
    play(game, 'e2e4', 'a7a6', 'e4e5', 'd7d5')
    ep = game.find_move(game.grid[parse_square('e5')], parse_square('d6'))
    assert ep is not None and ep.kind is MoveKind.EN_PASSANT
    victim = game.grid[parse_square('d5')]
    game.apply_move(ep)
    assert victim.captured and parse_square('d5') not in game.grid
    game.undo_move()
    assert not victim.captured and game.grid[parse_square('d5')] is victim

    play(game, 'a2a3', 'a6a5')  # the chance is gone after a tempo
    assert 'd6' not in dests(game, 'e5')


# ------------------------------------------------------------ promotion


def test_promotion_choices_and_effect():
    game = make('4k3/P7/8/8/8/8/8/4K3 w - - 0 1')
    move = game.find_move(game.grid[parse_square('a7')], parse_square('a8'))
    assert move.kind is MoveKind.PROMOTION
    with pytest.raises(ValueError):
        game.apply_move(move)
    with pytest.raises(ValueError):
        game.apply_move(move, PieceType.KING)
    assert set(PROMOTABLE) == {
        PieceType.QUEEN,
        PieceType.ROOK,
        PieceType.BISHOP,
        PieceType.KNIGHT,
    }
    game.apply_move(move, PieceType.KNIGHT)
    assert move.piece.type is PieceType.KNIGHT
    game.undo_move()
    assert move.piece.type is PieceType.PAWN


# --------------------------------------------------------- check & mate


def test_check_detection_and_forced_response():
    game = make('4k3/8/8/8/8/8/4r3/4K3 w - - 0 1')
    assert game.in_check
    assert dests(game, 'e1') == {'d1', 'f1', 'e2'}  # the undefended rook may be taken
    assert not make(START_FEN).in_check


def test_fools_mate():
    game = Game()
    play(game, 'f2f3', 'e7e5', 'g2g4', 'd8h4')
    assert game.state is GameState.BLACK_WINS and game.state_reason == 'checkmate'
    assert game.in_check
    assert game.all_legal_moves() == []


def test_stalemate():
    game = make('7k/5Q2/8/8/8/8/8/K7 w - - 0 1')
    play(game, 'f7g6')
    assert game.state is GameState.DRAW and game.state_reason == 'stalemate'


def test_moves_refused_after_game_over():
    game = Game()
    play(game, 'f2f3', 'e7e5', 'g2g4', 'd8h4')
    assert game.legal_moves(game.grid[parse_square('a2')]) == []
    stale = Game()  # a move taken from a live position is still refused
    move = stale.all_legal_moves()[0]
    with pytest.raises(RuntimeError):
        game.apply_move(move)


def test_undo_after_mate_restores_play():
    game = Game()
    play(game, 'f2f3', 'e7e5', 'g2g4', 'd8h4')
    assert game.undo_move()
    assert game.state is GameState.PLAYING and not game.in_check
    assert game.to_fen().startswith('rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b')


# ------------------------------------------------------------- draws


@pytest.mark.parametrize(
    'fen,expected',
    [
        ('4k3/8/8/8/8/8/8/4K3 w - - 0 1', True),
        ('4k3/8/8/8/8/8/8/3BK3 w - - 0 1', True),
        ('4kb2/8/8/8/8/8/8/2B1K3 w - - 0 1', True),  # same-coloured bishops
        ('4kb2/8/8/8/8/8/8/3BK3 w - - 0 1', False),  # opposite-coloured bishops
        ('4k3/8/8/8/8/8/8/2NNK3 w - - 0 1', False),
        ('4k3/8/8/8/8/8/P7/4K3 w - - 0 1', False),
    ],
)
def test_insufficient_material(fen, expected):
    game = make(fen)
    assert game._insufficient_material() is expected


def test_insufficient_material_draw_by_capture():
    game = make('4k3/8/8/8/8/8/3p4/3NK3 w - - 0 1')
    play(game, 'e1d2')  # king takes the last pawn; K+N vs K is dead
    assert game.state is GameState.DRAW and game.state_reason == 'insufficient material'


def test_fifty_move_rule():
    game = make('4k3/8/8/8/8/8/8/R3K3 w - - 98 80')
    play(game, 'a1a2')
    assert game.state is GameState.PLAYING and game.halfmove_clock == 99
    play(game, 'e8d8')
    assert game.state is GameState.DRAW and game.state_reason == 'fifty-move rule'


def test_fifty_move_clock_resets_on_pawn_move_and_capture():
    game = make('4k3/p7/8/8/8/8/P7/R3K3 w - - 40 1')
    play(game, 'a2a3')
    assert game.halfmove_clock == 0
    play(game, 'e8d8', 'a1a2')
    assert game.halfmove_clock == 2
    game.undo_move()
    assert game.halfmove_clock == 1


def test_checkmate_beats_fifty_move_rule():
    game = make('6k1/5ppp/8/8/8/8/8/R3K3 w - - 99 80')
    play(game, 'a1a8')
    assert game.state is GameState.WHITE_WINS


def test_threefold_repetition():
    game = Game()
    shuffle = ('g1f3', 'g8f6', 'f3g1', 'f6g8')
    play(game, *shuffle)
    assert game.state is GameState.PLAYING  # second occurrence
    play(game, *shuffle[:3])
    assert game.state is GameState.PLAYING
    play(game, shuffle[3])
    assert game.state is GameState.DRAW and game.state_reason == 'threefold repetition'


def test_repetition_undo_keeps_counts_consistent():
    game = Game()
    shuffle = ('g1f3', 'g8f6', 'f3g1', 'f6g8')
    play(game, *shuffle, *shuffle[:3])
    game.undo_move()
    game.undo_move()
    play(game, 'g8f6', 'f3g1', 'f6g8')
    assert game.state is GameState.DRAW


def test_repetition_requires_same_castling_rights():
    game = make('r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1')
    # moving a rook out and back loses the right, so the position differs from the first
    play(game, 'h1h2', 'h8h7', 'h2h1', 'h7h8', 'h1h2', 'h8h7', 'h2h1', 'h7h8')
    assert game.state is GameState.PLAYING


# ------------------------------------------------------------ notation


def test_san():
    game = Game()
    play(game, 'e2e4', 'e7e5', 'g1f3', 'b8c6', 'f1b5', 'a7a6')
    assert game.san_history() == ['e4', 'e5', 'Nf3', 'Nc6', 'Bb5', 'a6']
    assert game.to_fen().startswith('r1bqkbnr/1ppp1ppp/p1n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R w')


def test_san_special_moves():
    game = make('r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1')
    move = game.find_move(game.grid[parse_square('e1')], parse_square('g1'))
    assert game.san(move) == 'O-O'
    move = game.find_move(game.grid[parse_square('e1')], parse_square('c1'))
    assert game.san(move) == 'O-O-O'
    move = game.find_move(game.grid[parse_square('a1')], parse_square('a8'))
    assert game.san(move) == 'Rxa8+'
    assert game.to_fen() == 'r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1'  # san() leaves no trace


def test_san_disambiguation_and_promotion_and_mate():
    game = make('4k3/8/8/8/8/8/4K3/R6R w - - 0 1')
    move = game.find_move(game.grid[parse_square('a1')], parse_square('d1'))
    assert game.san(move) == 'Rad1'
    game = make('4k3/P7/8/8/8/8/8/4K3 w - - 0 1')
    move = game.find_move(game.grid[parse_square('a7')], parse_square('a8'))
    assert game.san(move, PieceType.QUEEN) == 'a8=Q+'
    game = make('6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1')
    move = game.find_move(game.grid[parse_square('a1')], parse_square('a8'))
    assert game.san(move) == 'Ra8#'
