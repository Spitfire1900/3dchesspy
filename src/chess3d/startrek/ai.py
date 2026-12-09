"""Computer opponent for Tri-D chess: reuses the 3Dc alpha-beta search and levels
with a Tri-D static evaluation and a move list that includes attack-board moves."""

from __future__ import annotations

from chess3d.ai import LEVELS, Choice, Level, snapshot
from chess3d.ai import choose_move as _choose_move
from chess3d.engine import Color, MoveKind, PieceType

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
        _layer, rank, file = piece.pos
        if piece.type is PieceType.PAWN:
            run = rank if piece.color is Color.WHITE else 9 - rank
            value += 0.05 * run
        elif piece.type is not PieceType.KING:
            value += 0.02 * (7 - abs(rank - 4.5) - abs(file - 2.5))
        score += value if piece.color is color else -value
    return score


def _ordered(game, color: Color) -> list:
    """(move, promotion) pairs, the most forcing first."""
    scored = []
    for piece in game.pieces:
        if piece.color is not color or piece.captured:
            continue
        for move in game.legal_moves(piece):
            gain = 0.0
            if move.kind is MoveKind.EN_PASSANT:
                gain = 9.0
            elif move.kind is MoveKind.CASTLE:
                gain = 0.5
            elif (victim := game.grid.get(move.to)) is not None:
                gain = _VALUE[victim.type] * 10 - _VALUE[piece.type]
            promo = PieceType.QUEEN if move.kind is MoveKind.PROMOTION else None
            scored.append((gain + (50 if promo else 0), move, promo))
    for move in game.legal_board_moves():
        pawns = game.promotions(move)
        promo = PieceType.QUEEN if pawns else None
        gain = 50 if pawns and pawns[0].color is color else -1.0
        scored.append((gain, move, promo))
    scored.sort(key=lambda entry: -entry[0])
    return [(move, promo) for _, move, promo in scored]


def choose_move(game, level: Level, seed: int | None = None) -> Choice | None:
    """``(from, to, promotion)``; for an attack-board move ``from``/``to`` are pin names."""
    return _choose_move(game, level, seed, evaluate_fn=evaluate, ordered_fn=_ordered)
