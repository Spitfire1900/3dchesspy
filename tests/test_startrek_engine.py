"""Tests for the Star Trek Tri-D chess rules engine."""

import pytest

from chess3d.engine import Color, GameState, MoveKind, PieceType
from chess3d.startrek.engine import (
    ATTACK_BOARDS,
    MAIN_BOARDS,
    BoardMove,
    TriDGame,
)

W, B = Color.WHITE, Color.BLACK
T = PieceType


def position(*pieces, to_move=W, pins=None) -> TriDGame:
    """Kings far apart on attack boards unless the test supplies its own."""
    game = TriDGame()
    game.setup(pieces, to_move, pins)
    return game


def kings(wk=(1, 1, 0), bk=(3, 8, 3)):
    return [(T.KING, W, wk), (T.KING, B, bk)]


def targets(game, pos):
    return {m.to for m in game.legal_moves(game.grid[pos])}


# ------------------------------------------------------------------ setup


def test_square_counts():
    game = TriDGame()
    assert len(game.squares) == 3 * 16 + 4 * 4
    assert set(MAIN_BOARDS) == {'L1', 'L2', 'L3'} and len(ATTACK_BOARDS) == 4


def test_starting_position():
    game = TriDGame()
    assert len(game.pieces) == 32
    for color in (W, B):
        mine = [p for p in game.pieces if p.color is color]
        counts = {t: sum(p.type is t for p in mine) for t in T}
        assert counts[T.PAWN] == 8 and counts[T.ROOK] == 2 and counts[T.KNIGHT] == 2
        assert counts[T.BISHOP] == 2 and counts[T.QUEEN] == 1 and counts[T.KING] == 1
    assert all(p.pos in game.squares for p in game.pieces)
    assert game.kings[W].pos == (1, 1, 2) and game.kings[B].pos == (3, 8, 2)
    assert game.to_move is W and not game.in_check


def test_overlapping_ranks():
    game = TriDGame()
    assert game.board_of((1, 4, 0)) == 'L1' and game.board_of((2, 4, 0)) == 'L2'
    assert game.board_of((1, 5, 0)) is None  # L1 stops at rank 4
    assert game.board_of((0, 0, 0)) == 'WQL' and game.board_of((4, 9, 3)) == 'BKL'


# ------------------------------------------------------------------ pieces


def test_pawn_forward_changes_level_in_overlap():
    game = position(*kings(), (T.PAWN, W, (1, 2, 1)))
    assert targets(game, (1, 2, 1)) == {(1, 3, 1), (2, 3, 1)}


def test_pawn_single_step_only_and_captures():
    game = position(
        *kings(wk=(0, 0, 3)), (T.PAWN, W, (1, 1, 1)), (T.PAWN, B, (1, 2, 2)), (T.PAWN, B, (1, 2, 1))
    )
    assert targets(game, (1, 1, 1)) == {(1, 2, 2)}  # blocked ahead, may capture diagonally


def test_pawn_black_moves_down():
    game = position(*kings(), (T.PAWN, B, (3, 6, 0)), to_move=B)
    assert targets(game, (3, 6, 0)) == {(3, 5, 0), (2, 5, 0)}


def test_pawn_promotion():
    game = position(*kings(wk=(1, 1, 0), bk=(3, 5, 3)), (T.PAWN, W, (3, 7, 1)))
    moves = game.legal_moves(game.grid[(3, 7, 1)])
    assert all(m.kind is MoveKind.PROMOTION for m in moves)
    move = next(m for m in moves if m.to == (3, 8, 1))
    game.apply_move(move, T.QUEEN)
    assert game.grid[(3, 8, 1)].type is T.QUEEN
    game.undo_move()
    assert game.grid[(3, 7, 1)].type is T.PAWN
    with pytest.raises(ValueError):
        game.apply_move(move, T.KING)


def test_black_promotes_on_rank_one():
    game = position(*kings(wk=(1, 4, 0), bk=(3, 8, 3)), (T.PAWN, B, (1, 2, 3)), to_move=B)
    move = game.find_move(game.grid[(1, 2, 3)], (1, 1, 3))
    assert move is not None and move.kind is MoveKind.PROMOTION


def test_rook_slides_and_levels():
    game = position(*kings(wk=(1, 1, 3)), (T.ROOK, W, (1, 1, 0)))
    reach = targets(game, (1, 1, 0))
    assert {(1, 1, 1), (1, 1, 2)} <= reach and (1, 1, 3) not in reach  # own king blocks
    assert {(1, 2, 0), (1, 3, 0), (1, 4, 0), (2, 3, 0), (2, 4, 0), (2, 5, 0), (2, 6, 0)} <= reach
    assert (3, 5, 0) in reach  # L1 -> L2 -> L3 through the overlaps
    assert (1, 2, 1) not in reach  # no diagonals


def test_rook_vertical_through_stack():
    game = position(*kings(), (T.ROOK, W, (1, 3, 1)))
    assert {(2, 3, 1)} <= targets(game, (1, 3, 1))
    game = position(*kings(), (T.ROOK, W, (1, 3, 1)), (T.PAWN, B, (2, 3, 1)))
    assert (2, 3, 1) in targets(game, (1, 3, 1))  # capture upward


def test_rook_blocked_by_piece_in_path():
    game = position(*kings(wk=(1, 1, 3)), (T.ROOK, W, (1, 1, 0)), (T.PAWN, B, (1, 1, 2)))
    reach = targets(game, (1, 1, 0))
    assert (1, 1, 2) in reach and (1, 1, 3) not in reach
    game = position(*kings(wk=(1, 4, 3)), (T.ROOK, W, (1, 1, 0)), (T.PAWN, W, (1, 3, 0)))
    reach = targets(game, (1, 1, 0))
    assert (1, 2, 0) in reach and (1, 3, 0) not in reach  # own pawn blocks the L1 file


def test_bishop_diagonals():
    game = position(*kings(wk=(1, 1, 3)), (T.BISHOP, W, (1, 1, 0)))
    reach = targets(game, (1, 1, 0))
    assert {(1, 2, 1), (1, 3, 2), (1, 4, 3)} <= reach
    assert (1, 1, 1) not in reach and (1, 2, 0) not in reach


def test_bishop_changes_level():
    game = position(*kings(wk=(1, 1, 3)), (T.BISHOP, W, (1, 2, 0)))
    reach = targets(game, (1, 2, 0))
    assert (2, 3, 1) in reach and (2, 4, 2) in reach and (2, 5, 3) in reach


def test_queen_combines_rook_and_bishop():
    game = position(*kings(wk=(1, 1, 3)), (T.QUEEN, W, (1, 2, 1)))
    reach = targets(game, (1, 2, 1))
    assert {(1, 2, 0), (1, 3, 1), (1, 3, 2), (1, 1, 0), (1, 1, 2)} <= reach
    assert (1, 3, 0) in reach and (1, 4, 3) in reach


def test_knight_l_shape():
    game = position(*kings(wk=(1, 1, 3)), (T.KNIGHT, W, (1, 2, 1)))
    reach = targets(game, (1, 2, 1))
    assert {(1, 1, 3), (1, 3, 3), (1, 4, 0), (1, 4, 2)} - {(1, 1, 3)} <= reach
    assert (1, 2, 3) not in reach and (1, 3, 1) not in reach
    # at the overlap it may land on the neighbouring level too
    game = position(*kings(wk=(1, 1, 3)), (T.KNIGHT, W, (1, 3, 1)))
    assert {(1, 5 - 1, 3), (2, 4, 3), (2, 5, 0), (2, 5, 2)} <= targets(game, (1, 3, 1))


def test_king_steps_including_vertical():
    game = position(*kings(wk=(1, 3, 1)))
    reach = targets(game, (1, 3, 1))
    assert (2, 3, 1) in reach and (1, 4, 2) in reach and (2, 4, 0) in reach
    assert (1, 3, 3) not in reach


def test_no_castling_or_double_step():
    game = TriDGame()
    pawn = game.grid[(1, 2, 0)]
    assert {m.to for m in game.legal_moves(pawn)} == {(1, 3, 0), (2, 3, 0)}


# ------------------------------------------------------------ check / mate


def test_check_pins_and_must_resolve():
    game = position(
        (T.KING, W, (1, 1, 0)),
        (T.ROOK, B, (1, 4, 0)),
        (T.KING, B, (3, 8, 3)),
        (T.BISHOP, W, (1, 2, 1)),
        to_move=W,
    )
    assert game.in_check
    # the bishop is the only other piece: it must block or capture on the a-file
    for move in game.legal_moves(game.grid[(1, 2, 1)]):
        assert move.to[2] == 0
    for move in game.legal_moves(game.grid[(1, 1, 0)]):
        assert move.to[2] != 0 or move.to == (1, 4, 0)


def test_cannot_move_into_check():
    game = position(*kings(wk=(1, 1, 0)), (T.ROOK, B, (1, 4, 1)))
    reach = targets(game, (1, 1, 0))
    assert (1, 1, 1) not in reach and (1, 2, 1) not in reach and (1, 1, 0) not in reach


def test_checkmate_detected():
    game = position(
        (T.KING, W, (1, 1, 0)),
        (T.KING, B, (4, 9, 0)),
        (T.QUEEN, W, (3, 6, 1)),
        (T.QUEEN, W, (3, 7, 2)),
        (T.ROOK, W, (2, 5, 3)),
    )
    mates = []
    for piece in list(game.pieces):
        for move in game.legal_moves(piece):
            game.apply_move(move, T.QUEEN)
            if game.state is GameState.WHITE_WINS:
                assert game.in_check and game.state_reason == 'checkmate'
                assert all(not game.legal_moves(p) for p in game.pieces if p.color is B)
                mates.append(move)
            game.undo_move()
            assert game.state is GameState.PLAYING
    assert mates


def test_stalemate_is_a_draw(monkeypatch):
    # Real stalemates are rare in Tri-D (so many squares, and a lone king can slide its
    # attack board), so exercise the verdict logic directly.
    game = position(*kings(), (T.ROOK, W, (1, 1, 1)))
    game.to_move = B
    monkeypatch.setattr(game, '_has_any_legal_move', lambda color: False)
    game._update_state()
    assert game.state is GameState.DRAW and game.state_reason == 'stalemate'


def test_fifty_move_draw():
    game = position(*kings(wk=(1, 1, 3), bk=(3, 8, 3)), (T.ROOK, W, (1, 1, 0)))
    white = [((1, 1, 0), (1, 1, 1)), ((1, 1, 1), (1, 1, 0))]
    black = [((3, 8, 3), (3, 8, 2)), ((3, 8, 2), (3, 8, 3))]
    for i in range(100):
        assert game.state is GameState.PLAYING
        frm, to = (white if game.to_move is W else black)[(i // 2) % 2]
        game.apply_move(game.find_move(game.grid[frm], to))
    assert game.state is GameState.DRAW and 'capture' in game.state_reason
    game.undo_move()
    assert game.state is GameState.PLAYING


# ------------------------------------------------------------ attack boards


def test_attack_board_home_moves():
    game = TriDGame()
    # Both white boards carry two pieces at the start: immovable.
    assert game.legal_board_moves() == []


def test_vacant_attack_board_slides_and_pieces_ride():
    game = position(
        *kings(wk=(1, 1, 0), bk=(3, 8, 3)),
        (T.PAWN, W, (0, 1, 2)),
        pins={'WQL': 0, 'WKL': 0, 'BQL': 0, 'BKL': 0},
    )
    moves = [m for m in game.legal_board_moves() if m.board == 'WKL']
    assert [m.to_pin for m in moves] == [1]
    game.apply_move(moves[0])
    assert game.grid[(0, 3, 2)].type is T.PAWN  # the lone pawn rides along
    assert (0, 3, 2) in game.squares and (0, 1, 2) not in game.squares
    assert game.to_move is B
    game.undo_move()
    assert game.grid[(0, 1, 2)].type is T.PAWN and game.pins['WKL'] == 0


def test_attack_board_with_enemy_piece_cannot_be_moved_by_other_side():
    game = position(
        *kings(),
        (T.PAWN, B, (0, 1, 2)),
        to_move=W,
    )
    assert all(m.board != 'WKL' for m in game.legal_board_moves())
    game.to_move = B
    assert any(m.board == 'WKL' for m in game.legal_board_moves())


def test_attack_board_with_two_pieces_is_fixed():
    game = position(*kings(), (T.PAWN, W, (0, 1, 2)), (T.PAWN, W, (0, 0, 3)))
    assert all(m.board != 'WKL' for m in game.legal_board_moves())


def test_attack_board_pin_limits():
    game = position(*kings(), pins={'WQL': 2})
    boards = {(m.board, m.to_pin) for m in game.legal_board_moves()}
    assert ('WQL', 1) in boards and ('WQL', 3) not in boards
    assert ('BQL', 1) in boards and ('BQL', -1) not in boards


def test_pieces_reach_through_moved_attack_board():
    game = position(
        *kings(wk=(1, 1, 0), bk=(3, 8, 3)),
        (T.ROOK, W, (1, 2, 3)),
        pins={'WKL': 1},
    )
    # attack board now at ranks 2-3 under L1: rook may step down onto it
    assert (0, 2, 3) in targets(game, (1, 2, 3))
    assert game.board_of((0, 2, 3)) == 'WKL'


def test_board_move_may_not_expose_king():
    # A king riding a vacant... lone-king board: moving away must stay safe.
    game = position(
        (T.KING, W, (0, 0, 0)),
        (T.KING, B, (3, 8, 3)),
        (T.ROOK, B, (0, 3, 1)),
        to_move=W,
    )
    # WQL carries only the white king; sliding it up puts the king on rank 2 next to nothing,
    # but the black rook on rank 3 would then hit it along the file only if aligned.
    for move in game.legal_board_moves():
        game.apply_move(move)
        assert not game.in_check_color(W)
        game.undo_move()


def test_undo_restores_everything():
    game = TriDGame()
    before = {pos: id(p) for pos, p in game.grid.items()}
    pawn = game.grid[(1, 2, 1)]
    game.apply_move(game.find_move(pawn, (2, 3, 1)))
    assert game.to_move is B and pawn.pos == (2, 3, 1)
    assert game.undo_move()
    assert {pos: id(p) for pos, p in game.grid.items()} == before
    assert game.to_move is W and not pawn.has_moved
    assert not game.undo_move()


def test_ai_adapter_plays_legal_moves():
    from chess3d.startrek.ai import LEVELS, choose_move

    game = TriDGame()
    for level in LEVELS[:5]:
        frm, to, promo = choose_move(game, level, seed=3)
        assert game.find_move(game.grid[frm], to) is not None
    assert BoardMove  # exported for the UI
