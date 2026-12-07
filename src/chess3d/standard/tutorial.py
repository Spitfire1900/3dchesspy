"""Standard chess tutorial: one small position per rule (pure data, no UI)."""

from __future__ import annotations

from chess3d.engine import GameState, MoveKind
from chess3d.tutorial import Lesson


def _lands_on(square: str):
    target = (0, int(square[1]) - 1, 'abcdefgh'.index(square[0]))
    return lambda game, move: move.to == target


def _is_kind(kind: MoveKind):
    return lambda game, move: move.kind is kind


def _is_mate(game, move) -> bool:
    return game.state in (GameState.WHITE_WINS, GameState.BLACK_WINS)


# Each position keeps a pawn or two on the board so it never counts as a dead draw.
LESSONS: tuple[Lesson, ...] = (
    Lesson(
        title='The pawn',
        text=(
            'Click a white pawn: the glowing squares show where it can go.',
            'A pawn steps forward. On its first move it may go two squares.',
            'Goal: push the e-pawn two squares.',
        ),
        fen='7k/p7/8/8/8/8/P3P3/7K w - - 0 1',
        goal=_lands_on('e4'),
        retry='That works, but try the two-square step with the e-pawn.',
        done='Pawns capture diagonally, one square forward.',
    ),
    Lesson(
        title='The rook',
        text=(
            'The rook slides in straight lines until something blocks it.',
            'Goal: capture the black knight.',
        ),
        fen='7k/p2n4/8/8/8/8/P2R4/7K w - - 0 1',
        goal=_lands_on('d7'),
        retry='Safe move, but the knight is straight up the file.',
        done='Captured! You take a piece by moving onto its square.',
    ),
    Lesson(
        title='The bishop',
        text=(
            'The bishop slides along diagonals and never changes colour.',
            'Goal: capture the black knight.',
        ),
        fen='7k/p7/8/6n1/8/8/P7/2B4K w - - 0 1',
        goal=_lands_on('g5'),
        retry='Bishops only travel diagonally. Aim for the knight.',
        done="Diagonals are the bishop's road.",
    ),
    Lesson(
        title='The knight',
        text=(
            'The knight jumps in an L: two squares one way, one the other.',
            'It leaps over anything in the way.',
            'Goal: capture the black pawn beside your own pawn.',
        ),
        fen='7k/p7/3Pp3/4P3/3N4/8/P7/7K w - - 0 1',
        goal=_lands_on('e6'),
        retry='Close. Count two up and one across from the knight.',
        done='Nothing blocks a knight.',
    ),
    Lesson(
        title='The queen',
        text=(
            'The queen slides like a rook and a bishop combined.',
            'Goal: capture the black rook.',
        ),
        fen='7k/pr6/8/8/8/5Q2/P7/7K w - - 0 1',
        goal=_lands_on('b7'),
        retry='Look along the long diagonal from your queen.',
        done='The queen is your strongest piece.',
    ),
    Lesson(
        title='Castling',
        text=(
            'Once per game the king may move two squares toward a rook,',
            'and the rook hops over it. Neither may have moved before.',
            'Goal: click the king and castle.',
        ),
        fen='4k3/p7/8/8/8/8/P4PPP/4K2R w K - 0 1',
        goal=_is_kind(MoveKind.CASTLE),
        retry='Move the king two squares toward the rook.',
        done='Your king is tucked away and the rook is in play.',
    ),
    Lesson(
        title='En passant',
        text=(
            'A pawn that just advanced two squares past your pawn',
            'can be captured as if it had moved only one.',
            "Black's d-pawn just did that. Goal: take it.",
        ),
        fen='7k/p7/8/3pP3/8/8/P7/7K w - d6 0 1',
        goal=_is_kind(MoveKind.EN_PASSANT),
        retry='Move your e-pawn diagonally behind the black pawn.',
        done='En passant is only allowed on the very next move.',
    ),
    Lesson(
        title='Promotion',
        text=(
            'A pawn that reaches the far rank becomes a stronger piece.',
            'Goal: promote your pawn.',
        ),
        fen='7k/1P6/8/7p/8/8/P7/7K w - - 0 1',
        goal=_is_kind(MoveKind.PROMOTION),
        retry='Push the pawn that is one step from the end.',
        done='A queen is usually the best choice.',
    ),
    Lesson(
        title='Checkmate',
        text=(
            'Check means the king is attacked. Checkmate means it cannot',
            'escape, block or capture, and the game is over.',
            'Goal: give checkmate in one move.',
        ),
        fen='6k1/5ppp/8/8/8/8/1P6/R6K w - - 0 1',
        goal=_is_mate,
        retry='Not mate yet. The black king is boxed in on its back rank.',
        done='Checkmate! That is how a game is won.',
    ),
)

FINISHED = (
    'Tutorial complete!',
    'Use New Game for a full match, or the CPU button to play the computer.',
)
