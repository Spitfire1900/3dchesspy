"""Tests for the Star Trek Tri-D chess rules engine (Meder's tournament rules)."""

import pytest

from chess3d.engine import Color, GameState, MoveKind, PieceType
from chess3d.startrek.engine import (
    ATTACK_BOARDS,
    PINS,
    BoardMove,
    TriDGame,
    adjacent_pins,
    sq,
)

W, B = Color.WHITE, Color.BLACK
T = PieceType


def position(*pieces, to_move=W, pins=None, kings=('b1W', 'b8B')) -> TriDGame:
    """Pieces as (type, color, square name); a ``kings`` entry of None is omitted."""
    game = TriDGame()
    all_pieces = [(T.KING, c, s) for c, s in zip((W, B), kings, strict=True) if s]
    game.setup([(t, c, sq(s)) for t, c, s in (*all_pieces, *pieces)], to_move, pins)
    return game


def at(game, name):
    return game.grid.get(sq(name))


def targets(game, name):
    return {m.to for m in game.legal_moves(at(game, name))}


def squares(*names):
    return {sq(n) for n in names}


def play(game, frm, to, promotion=None):
    move = game.find_move(at(game, frm), sq(to))
    assert move is not None, f'{frm}-{to} is not legal'
    game.apply_move(move, promotion)
    return move


def board_targets(game, board):
    return {m.to for m in game.legal_board_moves() if m.board == board}


# ------------------------------------------------------------------ setup


def test_starting_position():
    game = TriDGame()
    assert len(game.pieces) == len(game.grid) == 32
    expected = {
        'z0QL1': T.ROOK, 'a0QL1': T.QUEEN, 'd0KL1': T.KING, 'e0KL1': T.ROOK,
        'z1QL1': T.PAWN, 'a1QL1': T.PAWN, 'd1KL1': T.PAWN, 'e1KL1': T.PAWN,
        'a1W': T.KNIGHT, 'b1W': T.BISHOP, 'c1W': T.BISHOP, 'd1W': T.KNIGHT,
        'a2W': T.PAWN, 'b2W': T.PAWN, 'c2W': T.PAWN, 'd2W': T.PAWN,
    }  # fmt: skip
    for name, kind in expected.items():
        assert (at(game, name).type, at(game, name).color) == (kind, W), name
    assert at(game, 'd9KL6').type is T.KING and at(game, 'a9QL6').type is T.QUEEN
    assert at(game, 'a8B').type is T.KNIGHT and at(game, 'a7B').type is T.PAWN
    assert game.to_move is W and not game.in_check


def test_sample_game_from_the_rules():
    """Meder's sample game; '4. ... a6S' is a typo on the page for a5N."""
    game = TriDGame()
    for frm, to in (
        ('b2W', 'b4N'), ('b7B', 'b5B'),
        ('c2W', 'c3W'), ('a7B', 'a6N'),
        ('a1W', 'c2W'), ('c7B', 'c6B'),
        ('a2W', 'a3N'), ('a8QL6', 'a6B'),
        ('a1QL1', 'a3W'), ('b8B', 'd6N'),
        ('b1W', 'a2W'), ('a8B', 'c7B'),
        ('a0QL1', 'b1W'), ('a9QL6', 'b8B'),
        ('d1W', 'b2W'), ('z9QL6', 'a9QL6'),
        ('z0QL1', 'a0QL1'),
    ):  # fmt: skip
        play(game, frm, to)
    castle = play(game, 'd9KL6', 'e9KL6')  # 9... 0-0
    assert castle.kind is MoveKind.CASTLE
    assert at(game, 'e9KL6').type is T.KING and at(game, 'd9KL6').type is T.ROOK
    for frm, to in (
        ('a0QL1', 'a1W'), ('d8B', 'b7B'),
        ('c2W', 'd4W'), ('a6N', 'a5B'),
        ('b2W', 'd3N'), ('d7B', 'd6B'),
        ('d4W', 'c6B'), ('b8B', 'a8B'),
        ('c6B', 'a5N'), ('b7B', 'a5N'),
        ('b4N', 'a5N'), ('a5B', 'a4W'),
        ('d3N', 'b4N'), ('a6B', 'a5B'),
        ('b4N', 'd3N'),
    ):  # fmt: skip
        play(game, frm, to)
    assert game.state is GameState.PLAYING


# ------------------------------------------------------------------ pieces


def test_rook_chooses_levels_but_never_moves_straight_up():
    game = position((T.ROOK, W, 'a3W'), kings=('d1W', 'd8B'))
    reach = targets(game, 'a3W')
    assert squares('a4W', 'a4N', 'a5N', 'a5B', 'a8B', 'b3N', 'd3W') <= reach
    assert sq('a3N') not in reach


def test_a_piece_blocks_the_line_on_every_level():
    game = position((T.ROOK, W, 'a2W'), (T.PAWN, B, 'a4N'), kings=('d1W', 'd8B'))
    reach = targets(game, 'a2W')
    assert squares('a3W', 'a3N', 'a4W', 'a4N') <= reach  # beside, below or capturing
    assert not reach & squares('a5N', 'a5B', 'a6N')


def test_bishop_and_knight():
    game = position((T.BISHOP, W, 'a2W'), (T.KNIGHT, W, 'c2W'), (T.PAWN, W, 'c3W'))
    assert squares('b3W', 'b3N', 'c4W', 'c4N', 'd5B') <= targets(game, 'a2W')
    assert squares('a3W', 'a3N', 'b4N', 'd4W', 'e1KL1') - squares('e1KL1') <= targets(game, 'c2W')


def test_attack_ignores_level_but_not_the_same_square():
    game = position((T.ROOK, B, 'b4N'), kings=('b3W', 'd8B'))
    assert game.in_check  # down the b-file, whatever the level
    game = position((T.ROOK, B, 'b3N'), kings=('b3W', 'd8B'))
    assert not game.in_check  # directly overhead is not a line of attack


# ------------------------------------------------------------------ pawns


def test_pawn_double_step_only_from_start():
    game = TriDGame()
    assert squares('b3W', 'b3N', 'b4W', 'b4N') == targets(game, 'b2W')
    game = position((T.PAWN, W, 'b3W'))
    assert squares('b4W', 'b4N') == targets(game, 'b3W')


def test_en_passant_with_choice_of_level():
    game = position((T.PAWN, B, 'c4W'), (T.PAWN, W, 'b2W'), kings=('d1W', 'd8B'))
    play(game, 'b2W', 'b4N')
    moves = [m for m in game.legal_moves(at(game, 'c4W')) if m.kind is MoveKind.EN_PASSANT]
    assert {m.to for m in moves} == squares('b3W', 'b3N')
    pawn = at(game, 'b4N')
    game.apply_move(moves[0])
    assert pawn.captured and at(game, 'b4N') is None
    game.undo_move()
    assert at(game, 'b4N') is pawn and not pawn.captured
    play(game, 'd8B', 'd7B')  # the chance lasts one move only
    play(game, 'd1W', 'd2W')
    assert all(m.kind is not MoveKind.EN_PASSANT for m in game.legal_moves(at(game, 'c4W')))


def test_promotion_rank_depends_on_file_and_corner_boards():
    # QL6 hangs over a8: file a promotes on rank 9; with it gone, on rank 8
    game = position((T.PAWN, W, 'a7B'), kings=('d1W', 'c6B'))
    assert game.find_move(at(game, 'a7B'), sq('a8B')).kind is MoveKind.NORMAL
    game = position((T.PAWN, W, 'a7B'), kings=('d1W', 'c6B'), pins={'BQL': 'QL4'})
    assert game.find_move(at(game, 'a7B'), sq('a8B')).kind is MoveKind.PROMOTION
    game = position((T.PAWN, W, 'b7B'), kings=('d1W', 'd6B'))
    move = play(game, 'b7B', 'b8B', T.QUEEN)
    assert move.kind is MoveKind.PROMOTION and at(game, 'b8B').type is T.QUEEN
    game.undo_move()
    assert at(game, 'b7B').type is T.PAWN


def test_waiting_pawn_promotes_when_the_corner_board_leaves():
    game = position((T.PAWN, W, 'a8B'), kings=('d1W', 'd6B'), to_move=B)
    move = next(m for m in game.legal_board_moves() if (m.frm, m.to) == ('QL6', 'QL5'))
    assert [p.pos for p in game.promotions(move)] == [sq('a8B')]
    with pytest.raises(ValueError):
        game.apply_move(move)
    game.apply_move(move, T.ROOK)
    assert at(game, 'a8B').type is T.ROOK
    game.undo_move()
    assert at(game, 'a8B').type is T.PAWN and game.pins['BQL'] == 'QL6'


def test_board_move_may_not_promote_a_pawn_that_would_give_check():
    # a knight on a8 would attack c7, so Black cannot take the board away
    game = position((T.PAWN, W, 'a8B'), kings=('d1W', 'c7B'), to_move=B)
    assert 'QL5' not in board_targets(game, 'BQL')


def test_carried_pawn_loses_double_step_and_may_promote():
    game = position((T.PAWN, W, 'a1QL1'), kings=('d2W', 'd8B'))
    game.apply_move(BoardMove('WQL', 'QL1', 'QL3'))
    assert at(game, 'a3QL3').has_moved
    game = position((T.PAWN, W, 'z7QL4'), kings=('d2W', 'd8B'), pins={'WQL': 'QL4', 'BQL': 'QL2'})
    move = next(m for m in game.legal_board_moves() if (m.frm, m.to) == ('QL4', 'QL6'))
    game.apply_move(move, T.QUEEN)
    assert at(game, 'z9QL6').type is T.QUEEN


# --------------------------------------------------------------- castling


def castling_position(*extra, **kwargs):
    return position(
        (T.ROOK, W, 'e0KL1'), (T.ROOK, W, 'z0QL1'), *extra, kings=('d0KL1', 'b8B'), **kwargs
    )


def castles(game):
    return {m.to: m for m in game.legal_moves(game.kings[W]) if m.kind is MoveKind.CASTLE}


def test_castling_both_sides():
    game = castling_position()
    assert set(castles(game)) == squares('e0KL1', 'a0QL1')
    game.apply_move(castles(game)[sq('a0QL1')])
    assert at(game, 'a0QL1').type is T.KING and at(game, 'd0KL1').type is T.ROOK
    assert at(game, 'z0QL1') is None
    game.undo_move()
    assert at(game, 'd0KL1').type is T.KING and at(game, 'z0QL1').type is T.ROOK
    assert set(castles(game)) == squares('e0KL1', 'a0QL1')


def test_castling_blocked_attacked_or_first_move():
    assert not castles(TriDGame())  # not as the first move
    assert set(castles(castling_position((T.QUEEN, W, 'a0QL1')))) == squares('e0KL1')
    assert not castles(castling_position((T.ROOK, B, 'd5B')))  # in check
    assert set(castles(castling_position((T.ROOK, B, 'a5B')))) == squares('e0KL1')
    game = position(kings=('d0KL1', 'b8B'))
    game.apply_move(BoardMove('WKL', 'KL1', 'KL3'))
    assert game.kings[W].has_moved  # a carried king has moved


# ------------------------------------------------------------ attack boards


def test_adjacent_pins_match_the_rules():
    counts = {pin: len(adjacent_pins(pin)) for pin in PINS}
    assert [counts[f'QL{n}'] for n in range(1, 7)] == [3, 4, 5, 5, 4, 3]
    assert set(adjacent_pins('QL3')) == {'QL1', 'QL2', 'QL4', 'QL5', 'KL3'}
    assert set(adjacent_pins('QL6')) == {'QL4', 'QL5', 'KL6'}


def test_empty_board_may_go_backward_only_its_owner_moves_it():
    pins = {'WQL': 'QL3'}
    assert board_targets(position(pins=pins), 'WQL') == {'QL1', 'QL2', 'QL4', 'QL5', 'KL3'}
    assert not board_targets(position(pins=pins, to_move=B), 'WQL')


def test_occupied_board_moves_forward_or_sideways_for_its_rider():
    game = position((T.PAWN, W, 'a2QL3'), pins={'WQL': 'QL3'})
    assert board_targets(game, 'WQL') == {'QL2', 'QL4', 'QL5', 'KL3'}
    game = position((T.PAWN, B, 'a2QL3'), pins={'WQL': 'QL3'}, to_move=B)
    assert board_targets(game, 'WQL') == {'QL1', 'KL3'}  # forward for Black is downward
    game.apply_move(BoardMove('WQL', 'QL3', 'KL3'))
    assert at(game, 'e2KL3').type is T.PAWN and sq('a2QL3') not in game.squares
    game = position((T.PAWN, W, 'a1QL1'), (T.PAWN, W, 'z1QL1'))
    assert not board_targets(game, 'WQL')  # two riders hold a board in place
    assert 'KL1' not in board_targets(position(), 'WQL')  # the other board is there


def test_board_move_may_not_expose_king():
    # carried from a1 to a3 the king would stand on the rook's rank
    game = position((T.ROOK, B, 'd3N'), kings=('a1QL1', 'd8B'))
    assert not game.in_check
    assert 'QL3' not in board_targets(game, 'WQL') and 'QL2' in board_targets(game, 'WQL')


# ------------------------------------------------------------ results


def test_checkmate_detected():
    game = position((T.QUEEN, W, 'b5B'), (T.ROOK, W, 'e9KL6'), kings=('b6N', 'd8KL6'))
    assert not game.in_check
    play(game, 'b5B', 'e8KL6')
    assert game.state is GameState.WHITE_WINS and game.state_reason == 'checkmate'
    assert not game.legal_board_moves()
    game.undo_move()
    assert game.state is GameState.PLAYING


def test_threefold_repetition():
    game = TriDGame()
    cycle = (('a1W', 'b3W'), ('a8B', 'b6B'), ('b3W', 'a1W'), ('b6B', 'a8B'))
    for frm, to in cycle * 2:
        assert game.state is GameState.PLAYING
        play(game, frm, to)
    assert game.state is GameState.DRAW and 'repetition' in game.state_reason
    game.undo_move()
    assert game.state is GameState.PLAYING


def test_fifty_move_draw(monkeypatch):
    game = position((T.ROOK, W, 'a1W'))
    keys = iter(range(1000))
    monkeypatch.setattr(game, '_position_key', lambda: next(keys))  # never repeats
    cycle = (('a1W', 'a2W'), ('b8B', 'c8B'), ('a2W', 'a1W'), ('c8B', 'b8B'))
    for frm, to in cycle * 25:
        assert game.state is GameState.PLAYING
        play(game, frm, to)
    assert game.state is GameState.DRAW and 'capture' in game.state_reason


def test_bare_kings_draw():
    game = position((T.PAWN, B, 'b2W'), kings=('a2W', 'd8B'))
    play(game, 'a2W', 'b2W')
    assert game.state is GameState.DRAW and 'kings' in game.state_reason


# ------------------------------------------------------------ undo / computer


def test_random_games_stay_consistent_and_undo_completely():
    import random

    def snapshot(game):
        return (
            {pos: (id(p), p.type, p.has_moved) for pos, p in game.grid.items()},
            dict(game.pins),
            dict(game.turns),
            game.to_move,
            game.en_passant,
        )

    for seed in range(6):
        rng = random.Random(seed)
        game = TriDGame()
        trail = []
        while game.state is GameState.PLAYING and len(trail) < 80:
            options = [m for p in game.pieces for m in game.legal_moves(p)]
            options += game.legal_board_moves()
            trail.append(snapshot(game))
            game.apply_move(rng.choice(options), T.QUEEN)
            assert set(game.grid) <= game.squares
            assert all(game.grid[p.pos] is p for p in game.pieces if not p.captured)
            assert len(set(game.pins.values())) == len(ATTACK_BOARDS)
            assert not game.in_check_color(game.to_move.other)
        while trail:
            game.undo_move()
            assert snapshot(game) == trail.pop()


def test_ai_adapter_plays_legal_moves_including_boards():
    from chess3d.startrek.ai import LEVELS, _ordered, choose_move

    game = TriDGame()
    assert any(isinstance(m, BoardMove) for m, _ in _ordered(position(), W))
    for level in LEVELS[:5]:
        frm, to, _promo = choose_move(game, level, seed=3)
        if isinstance(frm, str):
            assert any((m.frm, m.to) == (frm, to) for m in game.legal_board_moves())
        else:
            assert game.find_move(game.grid[frm], to) is not None
