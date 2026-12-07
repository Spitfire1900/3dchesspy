"""The 3Dc tutorial, and the :class:`Lesson` type every mode's tutorial uses.

Pure data (no UI imports), like :mod:`chess3d.guide`.  Each :class:`Lesson`
sets up a tiny position, tells the player what to do, and says what counts as
success.  The opponent never moves in the tutorial; every lesson is White to
move and starts fresh, so nothing can go wrong for good.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from chess3d.engine import Color, Game, Move, PieceType, Pos

W, B = Color.WHITE, Color.BLACK
P = PieceType

# Every lesson shares these so the game rules (kings, princes) stay satisfied.
# Kings sit in opposite corners of the bottom board and the princes in the
# corners of the top board, away from the lesson squares.
_BASE: tuple[tuple[PieceType, Color, Pos], ...] = (
    (P.KING, W, (0, 0, 7)),
    (P.PRINCE, W, (2, 0, 6)),
    (P.PRINCE, W, (2, 0, 7)),
    (P.KING, B, (0, 7, 0)),
    (P.PRINCE, B, (2, 7, 0)),
    (P.PRINCE, B, (2, 7, 1)),
)

Goal = Callable[[Game, Move], bool]


def _lands_on(*squares: Pos) -> Goal:
    return lambda game, move: move.to in squares


def _on_level(level: int) -> Goal:
    return lambda game, move: move.to[0] == level


def _gives_check(game: Game, move: Move) -> bool:
    return game.in_check


@dataclass(frozen=True)
class Lesson:
    title: str
    text: tuple[str, ...]  # short lines shown in the tutorial panel
    goal: Goal
    retry: str  # shown when a legal move misses the goal
    done: str  # shown when the goal is reached
    pieces: tuple[tuple[PieceType, Color, Pos], ...] = ()
    base: tuple[tuple[PieceType, Color, Pos], ...] = _BASE  # on the board in every lesson
    fen: str = ''  # standard chess describes the whole position this way instead

    def setup(self, game) -> None:
        if self.fen:
            game.set_fen(self.fen)
        else:
            game.setup(self.base + self.pieces)


LESSONS: tuple[Lesson, ...] = (
    Lesson(
        title='The pawn',
        text=(
            'Click the white pawn: green dots show where it can go.',
            'A pawn steps forward. On its first move it may leap two squares.',
            'Goal: push it two squares forward.',
        ),
        pieces=((P.PAWN, W, (1, 1, 3)),),
        goal=_lands_on((1, 3, 3)),
        retry='That works, but try the two-square leap this time.',
        done='Pawns are slow but they are the heart of the army.',
    ),
    Lesson(
        title='The rook',
        text=(
            'The rook slides in straight lines until something blocks it.',
            'It can also go straight up or down to another board.',
            'Goal: capture the black pawn (red halo).',
        ),
        pieces=((P.ROOK, W, (1, 2, 0)), (P.PAWN, B, (1, 6, 0))),
        goal=_lands_on((1, 6, 0)),
        retry='Safe move, but look for the pawn with the red halo.',
        done='Captured! You take a piece by moving onto its square.',
    ),
    Lesson(
        title='The bishop',
        text=(
            'The bishop slides along diagonals.',
            'Goal: capture the black knight.',
        ),
        pieces=((P.BISHOP, W, (1, 1, 1)), (P.KNIGHT, B, (1, 4, 4))),
        goal=_lands_on((1, 4, 4)),
        retry='Bishops only travel diagonally. Aim for the knight.',
        done="Diagonals are the bishop's road.",
    ),
    Lesson(
        title='The knight',
        text=(
            'The knight jumps in an L: two squares one way, one the other.',
            'It leaps over anything in the way, friend or foe.',
            'Goal: capture the black pawn.',
        ),
        pieces=(
            (P.KNIGHT, W, (1, 3, 3)),
            (P.PAWN, W, (1, 4, 3)),
            (P.PAWN, W, (1, 4, 4)),
            (P.PAWN, B, (1, 5, 4)),
        ),
        goal=_lands_on((1, 5, 4)),
        retry='Close. Count two forward and one across to reach the pawn.',
        done='Nothing blocks a knight.',
    ),
    Lesson(
        title='Between the boards',
        text=(
            'This is 3D chess: three boards stacked on top of each other.',
            'Rooks, queens and kings can move up and down between boards.',
            'Goal: send the rook to the top (X) board.',
        ),
        pieces=((P.ROOK, W, (1, 3, 3)),),
        goal=_on_level(2),
        retry='Gold dots mark squares on another board. Pick one on the top board.',
        done='Gold squares always lead to a different board.',
    ),
    Lesson(
        title='The queen',
        text=(
            'The queen is the strongest piece: she slides in every direction,',
            'including diagonally through the boards.',
            'Goal: capture the black rook two boards above her.',
        ),
        pieces=((P.QUEEN, W, (0, 3, 3)), (P.ROOK, B, (2, 5, 5))),
        goal=_lands_on((2, 5, 5)),
        retry='Follow the 3D diagonal: two boards up, two ranks, two files.',
        done='A queen can strike from a different board entirely.',
    ),
    Lesson(
        title='Check',
        text=(
            'When a piece attacks the enemy king, that is check.',
            'The king must then escape, block or capture the attacker.',
            'Goal: move the rook so it attacks the black king.',
        ),
        pieces=((P.ROOK, W, (0, 3, 3)),),
        goal=_gives_check,
        retry='Not check yet. Line the rook up with the king along a rank or file.',
        done='Check! Win by checkmate (no escape), or by capturing both enemy princes.',
    ),
)

FINISHED = (
    'Tutorial complete!',
    'Use New Game for a full match, or Settings to play the computer.',
)
