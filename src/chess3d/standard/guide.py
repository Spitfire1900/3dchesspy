"""Beginner-facing text for Standard Chess (pure data, no UI imports).

Same shapes as :mod:`chess3d.guide` (``HelpSection`` / ``PieceLesson``) so the
front-end's help manual and piece card can show either mode's text.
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
        glance=('Steps one square in any', 'direction. Checkmate it', 'to win the game.'),
        reach='',
        like='',
        moves=('Moves exactly one square: forward, back, sideways or diagonally.',),
        special=(
            'Castling: if neither the king nor the rook has moved, the squares between them '
            'are empty, and the king is not in check and does not cross or land on an '
            'attacked square, the king slides two squares toward the rook and the rook hops '
            'over it. Click the king, then the square two files away.',
            'A king may never move into check. If it is attacked and cannot escape, block '
            'or capture the attacker: that is checkmate.',
        ),
        tips=('Castle early to tuck the king away.', 'Keep pawns in front of your king.'),
    ),
    PieceType.QUEEN: PieceLesson(
        name='Queen',
        role='The strongest piece: long range in every direction.',
        glance=('Slides any distance along', 'files, ranks and diagonals.', 'Cannot jump.'),
        reach='',
        like='',
        moves=(
            'Slides in a straight line any distance, as long as the path is clear: along a '
            'file, a rank or a diagonal.',
            'It captures the first enemy piece in its way and cannot jump.',
        ),
        special=('A pawn that reaches the far rank usually becomes a new queen.',),
        tips=(
            'Do not bring your queen out too early; it is the piece you most want to protect.',
            'Before moving it, check that the new square is not attacked.',
        ),
    ),
    PieceType.ROOK: PieceLesson(
        name='Rook',
        role='A powerful slider on files and ranks.',
        glance=('Slides any distance along', 'files and ranks.', 'Takes part in castling.'),
        reach='',
        like='',
        moves=('Slides any number of squares forward, back or sideways, but cannot jump.',),
        special=('Castling moves a rook next to the king as part of a single move.',),
        tips=('Rooks love open files.', 'Two rooks on the same file or rank protect each other.'),
    ),
    PieceType.BISHOP: PieceLesson(
        name='Bishop',
        role='A diagonal slider that keeps to one colour.',
        glance=('Slides any distance on', 'diagonals, always staying', 'on the same colour.'),
        reach='',
        like='',
        moves=('Slides any number of squares diagonally, but cannot jump.',),
        special=('Each bishop stays on the colour it started on; the pair covers both.',),
        tips=('Bishops thrive on long open diagonals.', 'Keep the bishop pair if you can.'),
    ),
    PieceType.KNIGHT: PieceLesson(
        name='Knight',
        role='The only piece that jumps.',
        glance=('Moves in an L: two squares', 'one way, one the other.', 'May jump over pieces.'),
        reach='',
        like='',
        moves=(
            'Jumps two squares along a file or rank and then one square at right angles '
            '(an L shape). It ignores anything standing in between.',
        ),
        special=('A knight always lands on a square of the opposite colour.',),
        tips=('Knights are strongest near the centre.', 'Watch for knight forks.'),
    ),
    PieceType.PAWN: PieceLesson(
        name='Pawn',
        role='The foot soldier: small, but it can become a queen.',
        glance=(
            'Steps forward one square',
            '(two from its start). Captures',
            'one step diagonally.',
        ),
        reach='',
        like='',
        moves=(
            'Moves one square straight forward onto an empty square; from its starting '
            'square it may advance two.',
            'Captures one square diagonally forward. It never captures straight ahead.',
        ),
        special=(
            'En passant: if an enemy pawn advances two squares and lands beside your pawn, '
            'you may capture it as if it had moved one, but only on the very next move.',
            'Promotion: a pawn that reaches the far rank becomes a queen, rook, bishop or '
            'knight of your choice.',
        ),
        tips=('Pawns cannot move backward, so advance them with care.',),
    ),
}

HELP_SECTIONS: tuple[HelpSection, ...] = (
    HelpSection(
        'start',
        'Quick Start',
        (
            'White moves first.',
            '- Left-click one of your pieces.',
            '- Glowing squares show every legal move. Click one to move.',
            "- Then it is the other side's turn (two players share this window, or pick a "
            'CPU level in the bottom bar).',
            "Click any piece - even the other side's - to see what it is in the Piece Card on "
            'the right. Stuck? Press Undo in the bottom bar, or H to reopen this help.',
        ),
    ),
    HelpSection(
        'goal',
        'The Goal',
        (
            'Checkmate the enemy king: attack it so that it cannot escape, block or capture '
            'its way out of the attack.',
            'A game is drawn by stalemate (no legal move, but not in check), by insufficient '
            'material, by the fifty-move rule (50 moves by each side without a capture or a '
            'pawn move) or by threefold repetition of a position.',
            'Players may also agree a draw: press Offer Draw in the bottom bar. The '
            'computer may turn it down, and may offer one itself when neither side is '
            'getting anywhere.',
        ),
    ),
    HelpSection(
        'pieces',
        'The Pieces',
        (
            'Each side has a king, a queen, two rooks, two bishops, two knights and eight '
            'pawns. Pick a piece below for a full lesson, or click one on the board and '
            'press Learn more.',
        ),
    ),
    HelpSection(
        'special',
        'Special Moves',
        (
            '- Castling: click the king, then the square two files toward a rook.',
            '- En passant: capture a pawn that has just advanced two squares, as if it had '
            'advanced one.',
            '- Promotion: a pawn reaching the last rank asks what it should become.',
        ),
    ),
    HelpSection(
        'controls',
        'Camera & Controls',
        (
            '- Right-drag orbits the camera; the scroll wheel zooms; middle-drag pans.',
            '- R (or Home) returns to the reference view.',
            '- Right-click a destination to move "through" a piece standing in front of it.',
            '- Esc closes a window; Esc on the board leaves the game.',
        ),
    ),
)
