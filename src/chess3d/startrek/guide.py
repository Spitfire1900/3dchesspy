"""Short help text for Tri-D chess (pure data, no UI imports)."""

from chess3d.engine import PieceType

PIECE_ROLE = {
    PieceType.KING: (
        'Lose it and you lose.',
        'One step in any direction,',
        'up or down a level too.',
    ),
    PieceType.QUEEN: (
        'Your most mobile piece.',
        'Rook + bishop slides; may',
        'change level along the way.',
    ),
    PieceType.ROOK: (
        'Long files, ranks, lifts.',
        'Slides along ranks and files',
        'and straight up/down.',
    ),
    PieceType.BISHOP: (
        'Diagonal raider.',
        'Slides diagonally, hopping',
        'between overlapping boards.',
    ),
    PieceType.KNIGHT: ('The jumper.', 'Chess L-jump, landing on', 'any level within one step.'),
    PieceType.PAWN: (
        "Marches on Black's (or White's) end.",
        'One step forward, captures',
        'diagonally; promotes on rank 8/1.',
    ),
}

HELP_TITLE = 'Star Trek Tri-D Chess - Help'

HELP_BODY = (
    'Three 4x4 main levels (gold, teal, crimson inlay) overlap in plan: L1 holds ranks '
    '1-4, L2 ranks 3-6, L3 ranks 5-8. Four 2x2 attack boards (silver = White, violet = '
    'Black) start at the ends of the stack.',
    '- Pieces move as in chess seen from above, but every step may land on the same '
    'level or the one above/below. Where two levels overlap, a piece can climb as it '
    'slides. Rooks and queens also move straight up/down.',
    '- Pawns take one step (no double step, no en passant), capture diagonally and '
    'promote to Queen, Rook, Bishop or Knight on rank 8 (White) or rank 1 (Black).',
    '- No castling. Check, checkmate and stalemate work as in chess.',
    '- Attack boards: a vacant board, or one carrying a single piece of yours, may be '
    'slid one pin position as your whole turn. Click a glowing diamond beside the board '
    '(gold = toward Black, teal = toward White). Boards with two or more pieces are '
    'fixed. The computer never moves attack boards.',
    '- Camera: right-drag orbits, scroll zooms, middle-drag pans, R resets. Click a '
    'piece, then a highlighted square.',
)
