"""Computer opponent for 3Dc: a small alpha-beta searcher over the rules engine.

The search always runs on a private copy of the game, so it is safe to call
from a worker thread while the UI keeps reading the live game.
"""

from __future__ import annotations

import copy
import random
import time
from dataclasses import dataclass

from .engine import PROMOTABLE, Color, Game, GameState, Move, MoveKind, PieceType, Pos

_VALUE = {
    PieceType.PAWN: 1.0,
    PieceType.KNIGHT: 3.0,
    PieceType.CANNON: 3.0,
    PieceType.BISHOP: 3.2,
    PieceType.ABBEY: 3.2,
    PieceType.ROOK: 5.0,
    PieceType.GALLEY: 5.0,
    PieceType.PRINCE: 4.0,
    PieceType.PRINCESS: 8.0,
    PieceType.QUEEN: 9.0,
    PieceType.KING: 20.0,
}
_WIN = 10_000.0
_BEST_PROMOTION = max((t for t in PROMOTABLE), key=lambda t: _VALUE[t])


@dataclass(frozen=True)
class Level:
    name: str
    depth: int  # search plies (0 = no search, random moves)
    seconds: float  # soft time budget per move
    noise: float  # evaluation jitter, in pawns, so weaker levels vary and blunder
    capture_bias: float = 0.0  # depth 0 only: chance of preferring a capture


#: Eight numbered levels, like Lichess / Chess Titans: 1 is a beginner, 8 the strongest.
LEVELS = (
    Level('1', 0, 0.0, 0.0, 0.0),
    Level('2', 0, 0.0, 0.0, 0.8),
    Level('3', 1, 1.0, 1.5),
    Level('4', 1, 2.0, 0.6),
    Level('5', 2, 3.0, 0.4),
    Level('6', 2, 4.0, 0.1),
    Level('7', 3, 5.0, 0.15),
    Level('8', 3, 8.0, 0.0),
)

#: A move as plain data: (from, to, promotion type or None).
Choice = tuple[Pos, Pos, PieceType | None]


class _Timeout(Exception):
    pass


def snapshot(game: Game) -> Game:
    """A history-free deep copy that can be searched independently."""
    history, game.history = game.history, []
    try:
        return copy.deepcopy(game)
    finally:
        game.history = history


def evaluate(game: Game, color: Color) -> float:
    """Static score from ``color``'s point of view (material plus advancement)."""
    score = 0.0
    for piece in game.pieces:
        if piece.captured:
            continue
        value = _VALUE[piece.type]
        if piece.type is PieceType.PAWN:
            rank = piece.pos[1] if piece.color is Color.WHITE else 7 - piece.pos[1]
            value += 0.04 * rank
        else:
            # gentle pull toward the middle of the files and ranks
            value += 0.02 * (6 - abs(piece.pos[1] - 3.5) - abs(piece.pos[2] - 3.5))
        score += value if piece.color is color else -value
    return score


def _ordered(game: Game, color: Color) -> list[tuple[Move, PieceType | None]]:
    moves: list[tuple[float, Move, PieceType | None]] = []
    for piece in game.pieces:
        if piece.color is not color or piece.captured:
            continue
        for move in game.legal_moves(piece):
            if move.kind is MoveKind.EN_PASSANT:
                gain = 1.0
            else:
                victim = game.grid.get(move.to)
                gain = _VALUE[victim.type] * 10 - _VALUE[piece.type] if victim else 0.0
            promo = _BEST_PROMOTION if move.kind is MoveKind.PROMOTION else None
            if promo:
                gain += 50
            moves.append((gain, move, promo))
    moves.sort(key=lambda m: -m[0])
    return [(m, p) for _, m, p in moves]


def _negamax(
    game, depth, alpha, beta, ply, color, deadline, evaluate_fn=None, ordered_fn=None
) -> float:
    if time.monotonic() > deadline:
        raise _Timeout
    if game.state is GameState.DRAW:
        return 0.0
    if game.state is not GameState.PLAYING:
        return -(_WIN - ply)  # side to move has lost
    if depth == 0:
        return (evaluate_fn or evaluate)(game, color)
    best = -_WIN
    for move, promo in (ordered_fn or _ordered)(game, color):
        game.apply_move(move, promo)
        try:
            score = -_negamax(
                game,
                depth - 1,
                -beta,
                -alpha,
                ply + 1,
                color.other,
                deadline,
                evaluate_fn,
                ordered_fn,
            )
        finally:
            game.undo_move()
        best = max(best, score)
        alpha = max(alpha, score)
        if alpha >= beta:
            break
    return best


def choose_move(
    game: Game, level: Level, seed: int | None = None, evaluate_fn=None, ordered_fn=None
) -> Choice | None:
    """Pick a move for the side to move on ``game`` (which is left unchanged).

    ``game`` may be any engine with the :class:`Game` API; ``evaluate_fn(game, color)``
    overrides the static evaluation and ``ordered_fn(game, color)`` the move list, as
    ``(move, promotion)`` pairs (both used by the Tri-D variant).
    """
    rng = random.Random(seed)
    work = snapshot(game)
    color = work.to_move
    moves = (ordered_fn or _ordered)(work, color)
    if not moves:
        return None

    def result(move: Move, promo: PieceType | None) -> Choice:
        return (move.frm, move.to, promo)

    if level.depth == 0:
        # Random, optionally biased toward captures.
        captures = [
            m for m in moves if (victim := work.grid.get(m[0].to)) and victim.color is not color
        ]
        pool = captures if captures and rng.random() < level.capture_bias else moves
        return result(*rng.choice(pool))

    deadline = time.monotonic() + level.seconds
    best = moves[0]
    # Iterative deepening: keep the last fully-searched depth if time runs out.
    for depth in range(1, level.depth + 1):
        scored: list[tuple[float, int]] = []
        try:
            alpha = -_WIN
            for i, (move, promo) in enumerate(moves):
                work.apply_move(move, promo)
                try:
                    s = -_negamax(
                        work,
                        depth - 1,
                        -_WIN,
                        -alpha,
                        1,
                        color.other,
                        deadline,
                        evaluate_fn,
                        ordered_fn,
                    )
                finally:
                    work.undo_move()
                s += rng.uniform(-level.noise, level.noise) if level.noise else 0.0
                scored.append((s, i))
                alpha = max(alpha, s - level.noise)  # keep near-best moves exact enough
        except _Timeout:
            break
        scored.sort(key=lambda t: -t[0])
        best = moves[scored[0][1]]
        moves = [moves[i] for _, i in scored]  # best first for the next depth
    return result(*best)
