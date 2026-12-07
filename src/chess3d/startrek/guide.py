"""Beginner-facing text for Tri-D chess (pure data, no UI imports).

Same shapes as :mod:`chess3d.guide` (``HelpSection`` / ``PieceLesson``) so the
front-end's help manual, piece card and lessons are shared with the other modes.
"""

from __future__ import annotations

from chess3d.engine import PieceType
from chess3d.guide import HelpSection, PieceLesson

PIECE_ORDER = (
    PieceType.KING,
    PieceType.QUEEN,
    PieceType.ROOK,
    PieceType.BISHOP,
    PieceType.KNIGHT,
    PieceType.PAWN,
)

PIECE_GUIDE: dict[PieceType, PieceLesson] = {
    PieceType.KING: PieceLesson(
        name='King',
        role='Your most important piece - lose it and you lose.',
        glance=('Steps one square in any', 'direction, up or down a', 'level too.'),
        reach='All levels',
        like='',
        moves=(
            'One square in any direction seen from above, landing on the same level or '
            'the one above or below.',
            'It may also step straight up or down onto a stacked square.',
        ),
        special=(
            'There is no castling.',
            'A king may never move into check. If it is attacked and cannot escape, that '
            'is checkmate.',
        ),
        tips=('Watch the levels above and below your king, not just its own.',),
    ),
    PieceType.QUEEN: PieceLesson(
        name='Queen',
        role='The strongest piece: long range in every direction.',
        glance=('Rook and bishop slides;', 'may change level along', 'the way.'),
        reach='All levels',
        like='',
        moves=(
            'Slides along files, ranks and diagonals seen from above. Each step may land '
            'on the same level or the one above or below.',
            'It also slides straight up or down through stacked squares.',
            'The first piece in a path blocks it.',
        ),
        special=('A pawn that reaches the far rank can become a new queen.',),
        tips=('Before moving it, check every level for attackers on the new square.',),
    ),
    PieceType.ROOK: PieceLesson(
        name='Rook',
        role='A powerful slider on files, ranks and lifts.',
        glance=('Slides along files and', 'ranks, and straight up', 'or down.'),
        reach='All levels',
        like='',
        moves=(
            'Slides along a file or rank seen from above, changing level by at most one per step.',
            'It also slides straight up or down through stacked squares.',
        ),
        special=('There is no castling in Tri-D chess.',),
        tips=('Rooks are strongest where the boards overlap.',),
    ),
    PieceType.BISHOP: PieceLesson(
        name='Bishop',
        role='A diagonal raider.',
        glance=('Slides diagonally, hopping', 'between overlapping', 'boards.'),
        reach='All levels',
        like='',
        moves=(
            'Slides diagonally as seen from above. Each step may land on the same level '
            'or the one above or below.',
            'It cannot move straight up or down.',
        ),
        special=(),
        tips=('Use the overlapping ranks to slip a bishop up or down a level.',),
    ),
    PieceType.KNIGHT: PieceLesson(
        name='Knight',
        role='The jumper.',
        glance=('Chess L-jump, landing on', 'any level within one step.'),
        reach='All levels',
        like='',
        moves=(
            'Jumps in an L as seen from above: two squares one way and one to the side.',
            'It may land on its own level or the one above or below, and ignores pieces '
            'in between.',
        ),
        special=(),
        tips=('Knights are good defenders of attack boards.',),
    ),
    PieceType.PAWN: PieceLesson(
        name='Pawn',
        role="Marches toward the enemy's end of the stack.",
        glance=('One step forward, captures', 'diagonally; promotes on', 'rank 8 / 1.'),
        reach='All levels',
        like='',
        moves=(
            'One square forward, never two.',
            'Captures one square diagonally forward.',
            'Either may land on the same level or the one above or below.',
        ),
        special=(
            'Promotes to Queen, Rook, Bishop or Knight on rank 8 (White) or rank 1 (Black).',
            'There is no en passant.',
        ),
        tips=('Pawns never go back, so advance them with support.',),
    ),
}

HELP_SECTIONS: tuple[HelpSection, ...] = (
    HelpSection(
        'start',
        'Quick Start',
        (
            'You can start playing right now: White moves first.',
            '- Left-click one of your pieces.',
            '- Glowing squares show every legal move. Click one to move.',
            "- Then it is the other player's turn (two players share this window).",
            'Click any piece to see what it is in the Piece Card on the right. Press '
            '"Learn more" there for a full lesson.',
            'Stuck? Press Undo in the bottom bar, or H to reopen this help.',
        ),
    ),
    HelpSection(
        'goal',
        'The Goal',
        (
            'Checkmate the enemy King.',
            '- Check and stalemate work as in chess.',
            '- A hundred half-moves without a capture or a pawn move is a draw.',
        ),
    ),
    HelpSection(
        'boards',
        'The Boards',
        (
            'Three 4x4 main levels overlap when seen from above: L1 (crimson inlay) holds '
            'ranks 1-4, L2 (teal) ranks 3-6 and L3 (gold) ranks 5-8.',
            'Four 2x2 attack boards (silver = White, violet = Black) start at the ends '
            'of the stack.',
        ),
    ),
    HelpSection(
        'moving',
        'Selecting & Moving',
        (
            'Click a piece, then a highlighted square.',
            'Pieces move as in chess seen from above, but every step may land on the '
            'same level or the one above or below. Where two levels overlap, a piece can '
            'climb as it slides.',
        ),
    ),
    HelpSection(
        'pieces',
        'The Pieces',
        ('Pick a piece for its full lesson.',),
    ),
    HelpSection(
        'attack',
        'Attack Boards',
        (
            'A vacant board, or one carrying a single piece of yours, may be slid one pin '
            'position as your whole turn.',
            '- Click a glowing diamond beside the board (gold = toward Black, teal = '
            'toward White).',
            '- Boards with two or more pieces are fixed.',
            '- The computer never moves attack boards.',
        ),
    ),
    HelpSection(
        'controls',
        'Camera & Controls',
        (
            '- Right-drag orbits, scroll zooms, middle-drag pans, R resets the view.',
            '- H opens or closes this help.',
            '- Esc closes a window, then leaves to the menu.',
        ),
    ),
)
