"""Tri-D chess tutorial: small positions on the stacked boards (pure data, no UI).

Squares are ``(layer, rank, file)``; see :mod:`chess3d.startrek.engine`.
"""

from __future__ import annotations

from chess3d.engine import Color, PieceType
from chess3d.startrek.engine import BoardMove
from chess3d.tutorial import Lesson

W, B = Color.WHITE, Color.BLACK
P = PieceType

# Both kings and a black pawn, kept clear of the lesson squares.
_BASE = (
    (P.KING, W, (1, 1, 3)),
    (P.KING, B, (3, 8, 3)),
    (P.PAWN, B, (3, 7, 3)),
)


def _lands_on(square):
    return lambda game, move: getattr(move, 'to', None) == square


def _on_layer(layer: int):
    return lambda game, move: not isinstance(move, BoardMove) and move.to[0] == layer


def _slides(board: str):
    return lambda game, move: isinstance(move, BoardMove) and move.board == board


def _gives_check(game, move) -> bool:
    return game.in_check


def _lesson(**kwargs) -> Lesson:
    return Lesson(base=_BASE, **kwargs)


LESSONS: tuple[Lesson, ...] = (
    _lesson(
        title='Stacked boards',
        text=(
            'Three 4x4 levels overlap like stairs: L1, L2 and L3.',
            'Where they overlap, a move can step up or down a level.',
            'Goal: move your rook up to L2 (the middle board).',
        ),
        pieces=((P.ROOK, W, (1, 1, 0)),),
        goal=_on_layer(2),
        retry='Pick a glowing square on the middle board.',
        done='Pieces change level while moving, no separate turn needed.',
    ),
    _lesson(
        title='The pawn',
        text=(
            'A pawn steps one square forward, never two.',
            'It may go level, up one, or down one.',
            'Goal: step the pawn up onto L2.',
        ),
        pieces=((P.PAWN, W, (1, 2, 1)),),
        goal=_lands_on((2, 3, 1)),
        retry='Choose the square above, on the middle board.',
        done='There is no en passant or castling in Tri-D.',
    ),
    _lesson(
        title='The bishop',
        text=(
            'Seen from above, pieces move as in ordinary chess.',
            'Goal: capture the black knight with your bishop.',
        ),
        pieces=((P.BISHOP, W, (1, 2, 0)), (P.KNIGHT, B, (2, 4, 2))),
        goal=_lands_on((2, 4, 2)),
        retry='Follow the diagonal up to the middle board.',
        done='A diagonal can climb levels as it goes.',
    ),
    _lesson(
        title='The knight',
        text=(
            'The knight jumps its usual L, over any pieces,',
            'and may land one level higher or lower.',
            'Goal: capture the black pawn on L2.',
        ),
        pieces=(
            (P.KNIGHT, W, (1, 3, 1)),
            (P.PAWN, W, (1, 4, 1)),
            (P.PAWN, W, (1, 4, 2)),
            (P.PAWN, B, (2, 5, 2)),
        ),
        goal=_lands_on((2, 5, 2)),
        retry='Count two forward and one across, then look a level up.',
        done='Nothing blocks a knight.',
    ),
    _lesson(
        title='The queen',
        text=(
            'The queen slides as far as the squares run, across levels.',
            'Goal: capture the black rook on L3 (the top board).',
        ),
        pieces=((P.QUEEN, W, (1, 2, 1)), (P.ROOK, B, (3, 6, 1))),
        goal=_lands_on((3, 6, 1)),
        retry='The rook is straight ahead of your queen, two levels up.',
        done='One move can cross the whole stack.',
    ),
    _lesson(
        title='Attack boards',
        text=(
            'The small 2x2 boards can slide, carrying at most one piece.',
            'That uses your turn. Click a diamond beside a board.',
            'Goal: slide your queen-side board (WQL) forward.',
        ),
        pieces=((P.PAWN, W, (0, 1, 0)),),
        goal=_slides('WQL'),
        retry='Use the diamond beside the low board carrying your pawn.',
        done='Attack boards open up new lines of attack.',
    ),
    _lesson(
        title='Check',
        text=(
            'Attacking the enemy king is check. Checkmate wins.',
            'Goal: move your rook so that it attacks the black king.',
        ),
        pieces=((P.ROOK, W, (3, 5, 0)),),
        goal=_gives_check,
        retry='Not check yet. Line the rook up with the king along a rank.',
        done='Check! Black would have to answer it at once.',
    ),
)

FINISHED = (
    'Tutorial complete!',
    'Use New Game for a full match, or the CPU button to play the computer.',
)
