"""Draws by agreement: ending the game, and the computer's judgement about offers.

Works on any of the three engines (``grid``, ``halfmove_clock``, ``state``).  The
judgement is the same at every computer level.
"""

from __future__ import annotations

from .ai import _VALUE
from .engine import Color, GameState, PieceType

#: Material difference (in pawns) still counted as level.
LEVEL_MARGIN = 1.0
#: Material behind at which an offer is welcome (engines may set ``DRAW_MARGIN``).
BEHIND_MARGIN = 3.0
#: Non-king material per side that counts as little left to play with.
SPARSE = 13.0
#: Half-moves without a capture or pawn move: with little material, and with any amount.
STALLED, LONG_STALL = 16, 60
#: Turns the computer sits out after its offer is declined.
COOLDOWN = 5


def material(game, color: Color) -> float:
    return sum(
        _VALUE[p.type]
        for p in game.grid.values()
        if p.color is color and p.type is not PieceType.KING
    )


def dead_position(game) -> bool:
    """Level, and going nowhere: neither side looks likely to win."""
    white, black = material(game, Color.WHITE), material(game, Color.BLACK)
    if abs(white - black) > LEVEL_MARGIN:
        return False
    quiet = game.halfmove_clock
    return quiet >= LONG_STALL or (quiet >= STALLED and max(white, black) <= SPARSE)


def accepts(game, color: Color) -> bool:
    """Would the computer, playing ``color``, take a draw now?"""
    behind = material(game, color.other) - material(game, color)
    return behind >= getattr(game, 'DRAW_MARGIN', BEHIND_MARGIN) or dead_position(game)


def may_offer(ply: int, declined_ply: int | None) -> bool:
    """False for the computer's next ``COOLDOWN`` turns after a declined offer."""
    return declined_ply is None or ply - declined_ply > 2 * COOLDOWN


def agree(game) -> None:
    game.state = GameState.DRAW
    game.state_reason = 'by agreement'
