"""Rules tests for the 3Dc engine, ported from the behaviour of 3dchess 0.8.1."""

import pytest

from chess3d.engine import (
    PROMOTABLE,
    Color,
    Game,
    GameState,
    MoveKind,
    Piece,
    PieceType,
)


@pytest.fixture()
def game() -> Game:
    return Game()


def clear_board(game: Game) -> None:
    """Empty the board, leaving two kings and the four princes far apart."""
    game.reset()
    game.grid.clear()
    game.pieces.clear()
    game.kings.clear()
    add(game, PieceType.KING, Color.WHITE, (1, 0, 3))
    add(game, PieceType.KING, Color.BLACK, (1, 7, 3))
    add(game, PieceType.PRINCE, Color.WHITE, (2, 7, 0))
    add(game, PieceType.PRINCE, Color.WHITE, (2, 7, 1))
    add(game, PieceType.PRINCE, Color.BLACK, (2, 0, 6))
    add(game, PieceType.PRINCE, Color.BLACK, (2, 0, 7))


def add(game: Game, piece_type: PieceType, color: Color, pos) -> Piece:
    piece = Piece(piece_type, color, pos)
    game.pieces.append(piece)
    game.grid[pos] = piece
    if piece_type is PieceType.KING:
        game.kings[color] = piece
    return piece


def targets(moves) -> set:
    return {move.to for move in moves}


def piece_at(game: Game, pos) -> Piece:
    piece = game.grid[pos]
    assert piece is not None
    return piece


# --------------------------------------------------------------------- setup


def test_initial_setup(game: Game) -> None:
    assert len(game.pieces) == 96
    assert len(game.grid) == 96

    counts = {}
    for piece in game.pieces:
        key = (piece.color, piece.type)
        counts[key] = counts.get(key, 0) + 1
    assert counts[(Color.WHITE, PieceType.PAWN)] == 24
    assert counts[(Color.BLACK, PieceType.PAWN)] == 24
    assert counts[(Color.WHITE, PieceType.KING)] == 1
    assert counts[(Color.WHITE, PieceType.PRINCE)] == 2
    assert counts[(Color.WHITE, PieceType.PRINCESS)] == 2
    assert counts[(Color.WHITE, PieceType.ABBEY)] == 4
    assert counts[(Color.WHITE, PieceType.CANNON)] == 4
    assert counts[(Color.WHITE, PieceType.GALLEY)] == 4
    assert counts[(Color.WHITE, PieceType.QUEEN)] == 1
    assert counts[(Color.WHITE, PieceType.ROOK)] == 2
    assert counts[(Color.WHITE, PieceType.KNIGHT)] == 2
    assert counts[(Color.WHITE, PieceType.BISHOP)] == 2

    # Y board: standard chess army (king on d, queen on e, like the C original).
    assert piece_at(game, (1, 0, 3)).type is PieceType.KING
    assert piece_at(game, (1, 0, 4)).type is PieceType.QUEEN
    assert piece_at(game, (1, 0, 0)).type is PieceType.ROOK
    assert piece_at(game, (1, 7, 3)).type is PieceType.KING
    assert piece_at(game, (1, 7, 4)).type is PieceType.QUEEN

    # X and Z boards: galley/cannon/abbey/prince/princess back ranks.
    for level in (0, 2):
        assert piece_at(game, (level, 0, 0)).type is PieceType.GALLEY
        assert piece_at(game, (level, 0, 1)).type is PieceType.CANNON
        assert piece_at(game, (level, 0, 2)).type is PieceType.ABBEY
        assert piece_at(game, (level, 0, 3)).type is PieceType.PRINCE
        assert piece_at(game, (level, 0, 4)).type is PieceType.PRINCESS
        assert piece_at(game, (level, 0, 7)).type is PieceType.GALLEY
        assert piece_at(game, (level, 7, 3)).type is PieceType.PRINCE
        assert piece_at(game, (level, 1, 4)).type is PieceType.PAWN
        assert piece_at(game, (level, 6, 4)).type is PieceType.PAWN

    assert game.to_move is Color.WHITE
    assert game.state is GameState.PLAYING


# ------------------------------------------------------------------- movement


def test_cannon_from_start(game: Game) -> None:
    """White's Zc1 cannon has exactly the four legal jumps at game start."""
    cannon = piece_at(game, (0, 0, 1))
    assert cannon.type is PieceType.CANNON
    # (2,1,4) is geometrically fine but occupied by White's own X-board pawn.
    assert targets(game.legal_moves(cannon)) == {
        (1, 2, 4),
        (1, 3, 3),
        (2, 3, 0),
        (2, 3, 2),
    }


def test_knight_stays_on_own_board(game: Game) -> None:
    knight = piece_at(game, (1, 0, 1))
    moves = game.legal_moves(knight)
    assert targets(moves) == {(1, 2, 0), (1, 2, 2)}
    assert all(move.to[0] == 1 for move in moves)


def test_rook_moves_in_vertical_plane(game: Game) -> None:
    clear_board(game)
    rook = add(game, PieceType.ROOK, Color.WHITE, (1, 3, 3))
    moves = targets(game.legal_moves(rook))
    assert (0, 3, 3) in moves  # straight down
    assert (2, 3, 3) in moves  # straight up
    assert (0, 2, 3) in moves  # vertical diagonal in the rank/level plane
    assert (2, 3, 4) in moves  # vertical diagonal in the file/level plane
    assert (1, 5, 3) in moves  # plain rank move
    assert (1, 3, 6) in moves  # plain file move
    assert (0, 2, 2) not in moves  # 3D diagonals belong to the bishop
    assert (0, 2, 4) not in moves  # ditto


def test_bishop_uses_true_3d_diagonals(game: Game) -> None:
    clear_board(game)
    bishop = add(game, PieceType.BISHOP, Color.WHITE, (1, 3, 3))
    moves = targets(game.legal_moves(bishop))
    assert (0, 2, 2) in moves  # perfect 3D diagonal
    assert (0, 2, 4) in moves  # ditto (one level down, one rank, one file)
    assert (2, 4, 4) in moves
    assert (0, 2, 3) not in moves  # vertical diagonals belong to the rook
    assert (1, 5, 5) in moves  # ordinary 2D diagonal
    # multi-level diagonal: Yd4 -> Xb2 must pass through Yc3.
    blocker = add(game, PieceType.PAWN, Color.BLACK, (1, 2, 2))
    assert (2, 1, 1) not in targets(game.legal_moves(bishop))
    blocker.captured = True
    del game.grid[(1, 2, 2)]


def test_king_has_26_directions(game: Game) -> None:
    clear_board(game)
    king = game.kings[Color.WHITE]
    king.pos = (1, 3, 3)
    game.grid.clear()
    game.grid[(1, 3, 3)] = king
    add(game, PieceType.KING, Color.BLACK, (1, 7, 3))
    moves = targets(game.legal_moves(king))
    assert len(moves) == 26
    assert (0, 2, 2) in moves and (2, 4, 4) in moves and (1, 4, 3) in moves


def test_level_locked_pieces(game: Game) -> None:
    clear_board(game)
    prince = add(game, PieceType.PRINCE, Color.WHITE, (1, 3, 3))
    abbey = add(game, PieceType.ABBEY, Color.WHITE, (1, 6, 2))
    galley = add(game, PieceType.GALLEY, Color.WHITE, (1, 6, 5))
    princess = add(game, PieceType.PRINCESS, Color.WHITE, (1, 7, 7))
    for piece in (prince, abbey, galley, princess):
        assert all(move.to[0] == 1 for move in game.legal_moves(piece))
    assert targets(game.legal_moves(prince)) == {
        (1, r, f) for r in (2, 3, 4) for f in (2, 3, 4) if (r, f) != (3, 3)
    }


def test_queen_moves_like_king_and_rook_and_bishop(game: Game) -> None:
    clear_board(game)
    queen = add(game, PieceType.QUEEN, Color.WHITE, (1, 3, 3))
    moves = targets(game.legal_moves(queen))
    assert (1, 3, 6) in moves  # file
    assert (0, 3, 3) in moves  # level
    assert (0, 2, 3) in moves  # rook's vertical diagonal
    assert (0, 2, 2) in moves  # bishop's 3D diagonal
    assert (2, 4, 4) in moves  # one level, one rank, one file
    assert (0, 5, 5) not in moves  # one level but two ranks: not a queen ray
    assert (1, 6, 6) in moves
    assert (2, 1, 1) not in moves  # one level but two ranks: not a queen ray

    # The 3Dc rule page example: from Zd4, Xb2 is reachable (two levels up,
    # two ranks and two files across) ...
    del game.grid[queen.pos]
    queen.pos = (0, 3, 3)
    game.grid[(0, 3, 3)] = queen
    moves = targets(game.legal_moves(queen))
    assert (2, 1, 1) in moves
    # ... but Zd4-Xe6 (two levels up, only one file across) is not.
    assert (2, 5, 4) not in moves


# ----------------------------------------------------------------------- pawns


def test_pawn_single_and_double(game: Game) -> None:
    pawn = piece_at(game, (1, 1, 3))
    assert targets(game.legal_moves(pawn)) == {(1, 2, 3), (1, 3, 3)}

    blocker = add(game, PieceType.GALLEY, Color.BLACK, (1, 2, 3))
    assert game.legal_moves(pawn) == []
    del game.grid[(1, 2, 3)]
    blocker.captured = True

    add(game, PieceType.GALLEY, Color.BLACK, (1, 2, 2))
    assert targets(game.legal_moves(pawn)) == {(1, 2, 2), (1, 2, 3), (1, 3, 3)}


def test_pawn_cannot_leave_own_board(game: Game) -> None:
    pawn = piece_at(game, (1, 1, 3))
    assert all(move.to[0] == 1 for move in game.legal_moves(pawn))


def test_en_passant_and_undo(game: Game) -> None:
    clear_board(game)
    white = add(game, PieceType.PAWN, Color.WHITE, (1, 4, 4))
    white.has_moved = True
    black = add(game, PieceType.PAWN, Color.BLACK, (1, 6, 5))
    game.to_move = Color.BLACK

    double = game.find_move(black, (1, 4, 5))
    assert double is not None
    game.apply_move(double)
    assert game.last_double == (1, 4, 5)

    game.to_move = Color.WHITE
    ep = game.find_move(white, (1, 5, 5))
    assert ep is not None and ep.kind is MoveKind.EN_PASSANT
    game.apply_move(ep)

    assert black.captured
    assert game.grid.get((1, 4, 5)) is None
    assert white.pos == (1, 5, 5)
    assert game.last_double is None

    game.undo_move()
    assert not black.captured
    assert game.grid.get((1, 4, 5)) is black
    assert white.pos == (1, 4, 4)
    assert game.last_double == (1, 4, 5)
    assert game.to_move is Color.WHITE


def test_pawn_promotion(game: Game) -> None:
    clear_board(game)
    pawn = add(game, PieceType.PAWN, Color.WHITE, (0, 6, 4))
    pawn.has_moved = True

    move = game.find_move(pawn, (0, 7, 4))
    assert move is not None and move.kind is MoveKind.PROMOTION

    game.apply_move(move, promotion=PieceType.CANNON)
    assert pawn.type is PieceType.CANNON
    assert pawn.pos == (0, 7, 4)
    game.to_move = Color.WHITE  # (test shortcut: give White the move again)
    assert game.legal_moves(pawn)  # now it moves like a cannon

    game.undo_move()
    assert pawn.type is PieceType.PAWN
    assert pawn.pos == (0, 6, 4)

    with pytest.raises(ValueError):
        game.apply_move(move, promotion=PieceType.KING)
    with pytest.raises(ValueError):
        game.apply_move(move, promotion=PieceType.PRINCE)


def test_promotable_piece_list() -> None:
    assert PieceType.KING not in PROMOTABLE
    assert PieceType.PRINCE not in PROMOTABLE
    assert PieceType.PAWN not in PROMOTABLE
    assert set(PROMOTABLE) == {
        PieceType.QUEEN,
        PieceType.ROOK,
        PieceType.BISHOP,
        PieceType.KNIGHT,
        PieceType.PRINCESS,
        PieceType.GALLEY,
        PieceType.ABBEY,
        PieceType.CANNON,
    }


# ------------------------------------------------------------------- castling


def test_castling(game: Game) -> None:
    # Clear the squares between king and rooks on the Y board.
    for pos in ((1, 0, 4), (1, 0, 5), (1, 0, 6), (1, 0, 1), (1, 0, 2)):
        game.grid[pos].captured = True
        del game.grid[pos]

    king = piece_at(game, (1, 0, 3))
    moves = {move.to: move for move in game.legal_moves(king)}
    assert (1, 0, 5) in moves and moves[(1, 0, 5)].kind is MoveKind.CASTLE
    assert (1, 0, 1) in moves and moves[(1, 0, 1)].kind is MoveKind.CASTLE

    game.apply_move(moves[(1, 0, 5)])
    assert king.pos == (1, 0, 5)
    assert game.grid[(1, 0, 4)].type is PieceType.ROOK  # rook jumped to d1
    assert game.grid[(1, 0, 4)].has_moved

    game.undo_move()
    assert king.pos == (1, 0, 3)
    assert game.grid[(1, 0, 7)].type is PieceType.ROOK
    assert not game.grid[(1, 0, 7)].has_moved


def test_castling_blocked(game: Game) -> None:
    for pos in ((1, 0, 4), (1, 0, 5)):  # leave the knight on g1 in place
        game.grid[pos].captured = True
        del game.grid[pos]
    king = piece_at(game, (1, 0, 3))
    moves = game.legal_moves(king)
    assert (1, 0, 5) not in targets(moves)


def test_castling_through_check() -> None:
    game = Game()
    clear_board(game)
    king = game.kings[Color.WHITE]
    add(game, PieceType.ROOK, Color.WHITE, (1, 0, 0))
    add(game, PieceType.ROOK, Color.WHITE, (1, 0, 7))
    add(game, PieceType.ROOK, Color.BLACK, (1, 4, 4))

    castles = {move.to for move in game.legal_moves(king) if move.kind is MoveKind.CASTLE}
    # The black rook covers e1, which the king crosses when castling kingside.
    assert castles == {(1, 0, 1)}

    attacker = game.grid.pop((1, 4, 4))
    attacker.pos = (1, 4, 2)
    game.grid[(1, 4, 2)] = attacker
    castles = {move.to for move in game.legal_moves(king) if move.kind is MoveKind.CASTLE}
    # Now the rook covers c1 instead, forbidding the queenside castle.
    assert castles == {(1, 0, 5)}


# ------------------------------------------------------------ check & endings


def test_pinned_pawn_is_frozen(game: Game) -> None:
    clear_board(game)
    king = game.kings[Color.WHITE]
    del game.grid[king.pos]
    king.pos = (1, 1, 0)
    game.grid[(1, 1, 0)] = king
    # Pawn pinned along the rank: it may not advance (that would leave the line).
    pawn = add(game, PieceType.PAWN, Color.WHITE, (1, 1, 3))
    add(game, PieceType.ROOK, Color.BLACK, (1, 1, 7))
    assert not game.in_check_color(Color.WHITE)
    assert game.legal_moves(pawn) == []

    # A pawn pinned along a file *can* advance, staying on the pin line.
    pawn2 = add(game, PieceType.PAWN, Color.WHITE, (2, 1, 0))
    add(game, PieceType.ROOK, Color.BLACK, (2, 4, 0))
    assert targets(game.legal_moves(pawn2)) == {(2, 2, 0), (2, 3, 0)}


def test_check_and_checkmate() -> None:
    game = Game()
    game.grid.clear()
    game.pieces.clear()
    game.kings.clear()
    add(game, PieceType.KING, Color.WHITE, (0, 0, 0))
    add(game, PieceType.PRINCE, Color.WHITE, (2, 6, 0))
    add(game, PieceType.PRINCE, Color.WHITE, (2, 6, 1))
    add(game, PieceType.ROOK, Color.BLACK, (0, 0, 7))  # checks along rank 1
    add(game, PieceType.ROOK, Color.BLACK, (0, 1, 0))
    add(game, PieceType.KING, Color.BLACK, (0, 2, 0))
    add(game, PieceType.ABBEY, Color.BLACK, (1, 1, 1))
    add(game, PieceType.ROOK, Color.BLACK, (1, 0, 4))
    add(game, PieceType.PRINCE, Color.BLACK, (2, 7, 5))
    add(game, PieceType.PRINCE, Color.BLACK, (2, 7, 6))

    assert game.in_check_color(Color.WHITE)
    assert not game._has_any_legal_move(Color.WHITE)  # noqa: SLF001 (test hook)
    game._update_state()  # noqa: SLF001
    assert game.state is GameState.BLACK_WINS
    assert game.state_reason == 'checkmate'
    assert game.legal_moves(game.kings[Color.WHITE]) == []


def test_capture_both_princes_wins() -> None:
    game = Game()
    game.grid.clear()
    game.pieces.clear()
    game.kings.clear()
    add(game, PieceType.KING, Color.WHITE, (1, 0, 3))
    add(game, PieceType.PRINCE, Color.WHITE, (1, 5, 0))
    add(game, PieceType.PRINCE, Color.WHITE, (1, 5, 7))
    add(game, PieceType.KING, Color.BLACK, (1, 7, 3))
    add(game, PieceType.PRINCE, Color.BLACK, (1, 7, 0))
    add(game, PieceType.PRINCE, Color.BLACK, (1, 7, 7))
    hunter = add(game, PieceType.QUEEN, Color.BLACK, (1, 6, 0))
    game.to_move = Color.BLACK

    first = game.find_move(hunter, (1, 5, 0))
    assert first is not None
    game.apply_move(first)
    assert game.state is GameState.PLAYING  # one prince is still alive

    game.to_move = Color.BLACK  # (test shortcut: keep giving Black the move)
    second = game.find_move(hunter, (1, 5, 7))
    assert second is not None
    game.apply_move(second)
    assert game.state is GameState.BLACK_WINS
    assert 'princes' in game.state_reason
    with pytest.raises(RuntimeError):
        game.apply_move(second)


def test_stalemate_is_a_draw() -> None:
    game = Game()
    game.grid.clear()
    game.pieces.clear()
    game.kings.clear()
    # White has only the king and two princes frozen in corners by its own
    # pawns; every white piece is immobile but the king is not in check.
    add(game, PieceType.KING, Color.WHITE, (0, 0, 0))
    add(game, PieceType.PRINCE, Color.WHITE, (2, 7, 0))
    add(game, PieceType.PRINCE, Color.WHITE, (2, 7, 7))
    for pos in ((2, 7, 1), (2, 6, 0), (2, 6, 1), (2, 7, 6), (2, 6, 6), (2, 6, 7)):
        add(game, PieceType.PAWN, Color.WHITE, pos)
    # Black owns the Z-escape box around the white king.
    add(game, PieceType.KING, Color.BLACK, (2, 2, 2))
    add(game, PieceType.ROOK, Color.BLACK, (1, 1, 1))  # defended by the king
    add(game, PieceType.ROOK, Color.BLACK, (1, 0, 3))
    add(game, PieceType.PRINCE, Color.BLACK, (2, 0, 3))
    add(game, PieceType.PRINCE, Color.BLACK, (2, 0, 4))

    game._update_state()  # noqa: SLF001
    assert not game.in_check_color(Color.WHITE)
    assert game.state is GameState.DRAW
    assert game.state_reason == 'stalemate'


def test_undo_restores_full_state(game: Game) -> None:
    pawn = piece_at(game, (1, 1, 4))
    move = game.find_move(pawn, (1, 3, 4))
    assert move is not None
    game.apply_move(move)

    assert pawn.has_moved
    assert game.last_double == (1, 3, 4)
    assert game.to_move is Color.BLACK

    assert game.undo_move()
    assert pawn.pos == (1, 1, 4)
    assert not pawn.has_moved
    assert game.to_move is Color.WHITE
    assert game.last_double is None
    assert (1, 3, 4) not in game.grid
    assert game.state is GameState.PLAYING
    assert not game.undo_move()


# ------------------------------------------------------------ teaching content


def test_guide_covers_every_piece_type():
    from chess3d.guide import PIECE_GUIDE, PIECE_ORDER, lesson_sections

    assert set(PIECE_GUIDE) == set(PieceType)
    assert set(PIECE_ORDER) == set(PieceType) and len(PIECE_ORDER) == len(PieceType)
    for lesson in PIECE_GUIDE.values():
        assert 2 <= len(lesson.glance) <= 3
        assert [title for title, _ in lesson_sections(lesson)] == [
            'How it moves',
            'Special rules',
            'Tips',
        ]


def test_guide_reach_matches_engine():
    """The 'Boards' claim shown on a piece card must agree with the rules."""
    from chess3d.guide import PIECE_GUIDE

    game = Game()
    for piece_type, lesson in PIECE_GUIDE.items():
        if piece_type is PieceType.PAWN:
            continue
        clear_board(game)
        probe = add(game, piece_type, Color.WHITE, (1, 3, 3))
        levels = {move.to[0] for move in game.legal_moves(probe)}
        if lesson.reach == 'Own board only':
            assert levels <= {1}, piece_type
        elif lesson.reach == 'Always another board':
            assert 1 not in levels, piece_type
        else:
            assert levels - {1}, piece_type


def test_help_sections_unique_and_wrapped():
    from chess3d.guide import HELP_SECTIONS, wrap

    keys = [section.key for section in HELP_SECTIONS]
    assert len(keys) == len(set(keys)) and 'pieces' in keys
    for section in HELP_SECTIONS:
        text = wrap(section.body, 84)
        assert all(len(line) <= 84 for line in text.splitlines())
        assert len(text.splitlines()) <= 22  # must fit the help panel body
