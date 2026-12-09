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
        glance=('One square in any', 'direction, on any level.', 'May castle.'),
        reach='All levels',
        like='',
        moves=(
            'One square in any direction seen from above, landing on any level there.',
            'It cannot move straight up or down.',
        ),
        special=(
            'Castling needs an unmoved king and rook on the same rank with nothing between '
            'them. King side they swap places; queen side the king goes beside the rook and '
            "the rook takes the king's square.",
            'You cannot castle on your first turn, out of check or into check. A king or rook '
            'carried by an attack board counts as moved.',
            'A king may never move into check. If it is attacked and cannot escape, that '
            'is checkmate.',
        ),
        tips=('Check follows files, ranks and diagonals through every level.',),
    ),
    PieceType.QUEEN: PieceLesson(
        name='Queen',
        role='The strongest piece: long range in every direction.',
        glance=('Rook and bishop slides;', 'lands on any level.'),
        reach='All levels',
        like='',
        moves=(
            'Slides along files, ranks and diagonals seen from above, and lands on any '
            'level at the destination.',
            'A piece on any level blocks the line beyond it.',
            'It cannot move straight up or down.',
        ),
        special=('A pawn that reaches the far rank can become a new queen.',),
        tips=('A piece above or below a square still shuts the line through it.',),
    ),
    PieceType.ROOK: PieceLesson(
        name='Rook',
        role='A powerful slider on files and ranks.',
        glance=('Slides along files and', 'ranks; lands on any', 'level.'),
        reach='All levels',
        like='',
        moves=(
            'Slides along a file or rank seen from above and lands on any level there.',
            'A piece on any level blocks the line beyond it.',
        ),
        special=('An unmoved rook may castle with its king.',),
        tips=('An open file is open only if every level on it is empty.',),
    ),
    PieceType.BISHOP: PieceLesson(
        name='Bishop',
        role='A diagonal raider.',
        glance=('Slides diagonally;', 'lands on any level.'),
        reach='All levels',
        like='',
        moves=(
            'Slides diagonally as seen from above and lands on any level there.',
            'A piece on any level blocks the diagonal beyond it.',
        ),
        special=(),
        tips=('Attack boards extend the diagonals onto files z and e.',),
    ),
    PieceType.KNIGHT: PieceLesson(
        name='Knight',
        role='The jumper.',
        glance=('Chess L-jump, landing', 'on any level.'),
        reach='All levels',
        like='',
        moves=(
            'Jumps in an L as seen from above: two squares one way and one to the side.',
            'It lands on any level there and ignores pieces in between.',
        ),
        special=(),
        tips=('Blocked lines never stop a knight.',),
    ),
    PieceType.PAWN: PieceLesson(
        name='Pawn',
        role="Marches toward the enemy's end of the stack.",
        glance=('One step forward (two', 'at first); captures', 'diagonally.'),
        reach='All levels',
        like='',
        moves=(
            'One square forward, or two on its first move if the way is clear.',
            'Captures one square diagonally forward.',
            'It lands on any level at the destination.',
        ),
        special=(
            'En passant: a pawn that just stepped two can be taken on the square it passed.',
            'Promotes to Queen, Rook, Bishop or Knight on rank 8 (files b, c) or rank 9 '
            '(files z, e); Black on rank 1 or 0.',
            'On files a and d the far rank is 9 (0) while an attack board hangs over that '
            'corner, else 8 (1). A pawn waiting there promotes when the board leaves.',
            'A pawn carried by an attack board loses its double step.',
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
            '- Stalemate, a position repeated three times and king against king are draws.',
            '- So are fifty moves each without a capture or a pawn move.',
            'Players may also agree a draw: press Offer Draw in the bottom bar. The '
            'computer may turn it down, and may offer one itself when neither side is '
            'getting anywhere.',
            "These are Jens Meder's tournament rules.",
        ),
    ),
    HelpSection(
        'boards',
        'The Boards',
        (
            'Three 4x4 main boards overlap when seen from above: W (crimson inlay) holds '
            'ranks 1-4, N (teal) ranks 3-6 and B (gold) ranks 5-8, on files a-d.',
            'Four 2x2 attack boards (silver = White, violet = Black) hang from pins at the '
            'corners of the main boards and add files z and e.',
            "Pins are QL1-QL6 (z/a side) and KL1-KL6 (d/e side), counted from White's end.",
        ),
    ),
    HelpSection(
        'moving',
        'Selecting & Moving',
        (
            'Click a piece, then a highlighted square.',
            'Pieces move as in chess seen from above and you choose the level to land on. '
            'A piece on any level blocks a line, and no move goes straight up or down.',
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
            'A board holding at most one piece may move as your whole turn.',
            '- You control it if your piece is on it, or if it is empty and your colour.',
            '- It goes to a free pin one or two numbers away on its side, or straight '
            'across to the other side.',
            '- Only an empty board may move backward.',
            '- Click the diamond beside a board, then a glowing outline.',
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
