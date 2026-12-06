"""Computer opponent for Tri-D chess: reuses the 3Dc alpha-beta search and levels
with a Tri-D static evaluation (the engines share the same API)."""

from __future__ import annotations

from chess3d.ai import LEVELS, Choice, Level, snapshot
from chess3d.ai import choose_move as _choose_move
from chess3d.engine import Color, PieceType

__all__ = ['LEVELS', 'Level', 'choose_move', 'evaluate', 'snapshot']

_VALUE = {
    PieceType.PAWN: 1.0,
    PieceType.KNIGHT: 3.0,
    PieceType.BISHOP: 3.2,
    PieceType.ROOK: 5.0,
    PieceType.QUEEN: 9.0,
    PieceType.KING: 20.0,
}


def evaluate(game, color: Color) -> float:
    """Material, pawn advancement (the overall rank 1-8 run) and a pull to the middle."""
    score = 0.0
    for piece in game.pieces:
        if piece.captured:
            continue
        value = _VALUE[piece.type]
        layer, rank, file = piece.pos
        if piece.type is PieceType.PAWN:
            run = rank if piece.color is Color.WHITE else 9 - rank
            value += 0.05 * run
        elif piece.type is not PieceType.KING:
            value += 0.03 * (3 - abs(layer - 2)) + 0.02 * (2 - abs(file - 1.5))
        score += value if piece.color is color else -value
    return score


def choose_move(game, level: Level, seed: int | None = None) -> Choice | None:
    return _choose_move(game, level, seed, evaluate_fn=evaluate)
