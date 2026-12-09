"""Tri-D chess tutorial: small positions on the stacked boards (pure data, no UI).

Squares are named as in :func:`chess3d.startrek.engine.sq`.
"""

from __future__ import annotations

from chess3d.engine import Color, MoveKind, PieceType
from chess3d.startrek.engine import BoardMove, sq
from chess3d.tutorial import Lesson

W, B = Color.WHITE, Color.BLACK
P = PieceType

# Both kings and a black pawn, kept clear of the lesson squares.
_BASE = (
    (P.KING, W, sq('d1W')),
    (P.KING, B, sq('d8B')),
    (P.PAWN, B, sq('d7B')),
)


def _lands_on(square):
    return lambda game, move: getattr(move, 'to', None) == square


def _on_layer(layer: int):
    return lambda game, move: not isinstance(move, BoardMove) and move.to[0] == layer


def _moves_board(board: str):
    return lambda game, move: isinstance(move, BoardMove) and move.board == board


def _castles(game, move) -> bool:
    return move.kind is MoveKind.CASTLE


def _gives_check(game, move) -> bool:
    return game.in_check


def _lesson(base=_BASE, **kwargs) -> Lesson:
    return Lesson(base=base, **kwargs)


LESSONS: tuple[Lesson, ...] = (
    _lesson(
        title='Stacked boards',
        text=(
            'Three 4x4 boards overlap like stairs: W, N and B.',
            'Seen from above a move is ordinary chess, and you choose',
            'the level to land on.',
            'Goal: move your rook onto N (the middle board).',
        ),
        pieces=((P.ROOK, W, sq('a1W')),),
        goal=_on_layer(2),
        retry='Pick a glowing square on the middle board.',
        done='Pieces change level while moving, no separate turn needed.',
    ),
    _lesson(
        title='The pawn',
        text=(
            'On its first move a pawn may step two squares.',
            'It can be captured en passant if it does.',
            'Goal: take the double step onto the middle board.',
        ),
        pieces=((P.PAWN, W, sq('b2W')),),
        goal=_lands_on(sq('b4N')),
        retry='Go two squares ahead, to the higher square.',
        done='The far rank depends on the file; see Help for promotion.',
    ),
    _lesson(
        title='The bishop',
        text=(
            'Bishops follow diagonals seen from above.',
            'Goal: capture the black knight with your bishop.',
        ),
        pieces=((P.BISHOP, W, sq('a2W')), (P.KNIGHT, B, sq('c4N'))),
        goal=_lands_on(sq('c4N')),
        retry='Follow the diagonal up to the middle board.',
        done='A diagonal can climb levels as it goes.',
    ),
    _lesson(
        title='The knight',
        text=(
            'The knight jumps its usual L, over any pieces,',
            'and lands on any level.',
            'Goal: capture the black pawn on the middle board.',
        ),
        pieces=(
            (P.KNIGHT, W, sq('b2W')),
            (P.PAWN, W, sq('b3W')),
            (P.PAWN, W, sq('c3W')),
            (P.PAWN, B, sq('c4N')),
        ),
        goal=_lands_on(sq('c4N')),
        retry='Count two forward and one across.',
        done='Nothing blocks a knight.',
    ),
    _lesson(
        title='The queen',
        text=(
            'The queen slides far, but a piece on any level blocks the',
            'whole line. No piece moves straight up or down.',
            'Goal: capture the black rook on B (the top board).',
        ),
        pieces=((P.QUEEN, W, sq('b2W')), (P.ROOK, B, sq('b6B'))),
        goal=_lands_on(sq('b6B')),
        retry='The rook is straight ahead of your queen.',
        done='One move can cross the whole stack.',
    ),
    _lesson(
        title='Attack boards',
        text=(
            'A small board holding at most one piece can move to a nearby',
            'pin. That uses your turn. Click its diamond, then a',
            'glowing outline.',
            'Goal: move the board that carries your pawn.',
        ),
        pieces=((P.PAWN, W, sq('a1QL1')),),
        goal=_moves_board('WQL'),
        retry='Move the low board with your pawn on it.',
        done='A carried pawn loses its double step.',
    ),
    _lesson(
        base=((P.KING, W, sq('d0KL1')), (P.KING, B, sq('d8B'))),
        title='Castling',
        text=(
            'On the king side, king and rook swap places.',
            'Goal: castle. Click the king, then the gold rook square.',
        ),
        pieces=((P.ROOK, W, sq('e0KL1')),),
        goal=_castles,
        retry='Select the king and choose the square the rook is on.',
        done='Neither may have moved, and you cannot castle out of check.',
    ),
    _lesson(
        title='Check',
        text=(
            'Attacking the enemy king is check. Checkmate wins.',
            'Goal: move your rook so that it attacks the black king.',
        ),
        pieces=((P.ROOK, W, sq('a5B')),),
        goal=_gives_check,
        retry='Not check yet. Line the rook up with the king along a rank.',
        done='Check! Black would have to answer it at once.',
    ),
)

FINISHED = (
    'Tutorial complete!',
    'Use New Game for a full match, or the CPU button to play the computer.',
)
