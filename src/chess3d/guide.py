"""Beginner-facing teaching content for 3Dc Chess (pure data, no UI imports).

Two things live here:

* ``HELP_SECTIONS`` -- the sectioned help manual (one page per topic).
* ``PIECE_GUIDE`` -- one :class:`PieceLesson` per piece type.  The piece card
  shows ``role`` / ``glance`` / ``reach`` at a glance; its *Learn more* button
  opens the full lesson (``moves`` / ``special`` / ``tips``).

Keeping the text out of ``app.py`` lets it be unit-tested against the rules
engine and edited without touching any rendering code.
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass

from chess3d.engine import PieceType


@dataclass(frozen=True, slots=True)
class PieceLesson:
    name: str
    role: str  # one-line "what is this piece for"
    glance: tuple[str, ...]  # 2-3 short lines for the piece card
    reach: str  # which boards it can visit
    like: str  # the familiar piece it resembles ('' if none)
    moves: tuple[str, ...]  # how it moves
    special: tuple[str, ...]  # special rules / quirks
    tips: tuple[str, ...]  # beginner advice


PIECE_GUIDE: dict[PieceType, PieceLesson] = {
    PieceType.KING: PieceLesson(
        name='King',
        role='Your most important piece - lose it and you lose.',
        glance=(
            'Steps one square in any of',
            'the 26 directions around it.',
            'Checkmate it to win.',
        ),
        reach='Any board',
        like='Chess king, but in 3D',
        moves=(
            'Moves exactly one square - but in 3D every square has up to 26 neighbours: '
            '8 on its own board, and 9 on the board above and 9 on the board below.',
            'It may step onto the board above or below, straight up/down or diagonally.',
        ),
        special=(
            'Castling: if the king and a rook on the Y board have never moved, the squares '
            'between are empty, and the king is not in check and does not cross or land on '
            'an attacked square, the king slides two files toward the rook and the rook '
            'hops over it. Castling only happens on the Y (middle) board.',
            'A king may never move into check. If it is attacked and cannot escape, block '
            'or capture the attacker: that is checkmate.',
        ),
        tips=(
            'Danger comes from all three boards. A queen or bishop two boards away can '
            'attack along a 3D diagonal - check all levels before you relax.',
            'Castle early; the middle board is the busiest.',
            'You can also win without ever checkmating: capture both enemy princes.',
        ),
    ),
    PieceType.QUEEN: PieceLesson(
        name='Queen',
        role='The strongest piece: long range in every direction.',
        glance=(
            'Slides any distance in 26',
            'directions, with equal steps',
            'on every axis it moves along.',
        ),
        reach='Any board',
        like='Chess queen, but in 3D',
        moves=(
            'Slides in a straight line any distance, as long as the path is clear. '
            'Straight lines include files, ranks, up/down, and every diagonal.',
            'Diagonals must be "true": the queen takes the same number of steps on '
            'each axis it uses. Two squares across + two squares up is fine; '
            'two across + one up is not.',
            'It captures the first enemy piece in its way and cannot jump.',
        ),
        special=(
            'Example: from Zd4 the queen can reach Xb2 (2 boards up, 2 files over, '
            '2 ranks down: equal steps) but not Xe6.',
            'Only the Y board starts with a queen. The X and Z boards have a Princess '
            'instead, which is locked to its board.',
        ),
        tips=(
            'Do not bring your queen out alone too early - it is the piece you most '
            'want to protect.',
            'Remember its vertical reach: it can attack a piece on another board that '
            'looks nowhere near it from above.',
        ),
    ),
    PieceType.BISHOP: PieceLesson(
        name='Bishop',
        role='A diagonal slider that can change boards.',
        glance=(
            'Slides on diagonals - flat',
            'on its board or true 3D',
            'diagonals to other boards.',
        ),
        reach='Any board (3D diagonals)',
        like='Chess bishop, plus 3D diagonals',
        moves=(
            'Flat diagonals: slides diagonally on its own board, like a normal bishop.',
            '3D diagonals: slides one board up/down for every square it moves '
            'diagonally (equal steps on all three axes), so it can swap boards.',
            'It slides any distance, cannot jump, and captures the first enemy piece it meets.',
        ),
        special=(
            'Because 3D diagonals link the boards, a bishop is far less boxed-in than '
            'in normal chess.',
            'Only the Y board starts with bishops. On X and Z the equivalent is the '
            'Abbey, which never leaves its board.',
        ),
        tips=(
            'Bishops love long open diagonals - and in 3D they usually exist.',
            'A bishop attacks along diagonals a rook cannot; use the pair together.',
        ),
    ),
    PieceType.KNIGHT: PieceLesson(
        name='Knight',
        role='A jumper: the only piece that hops over others on its board.',
        glance=(
            'L-shaped jump: 2 + 1 squares.',
            'Jumps over pieces.',
            'Never changes board.',
        ),
        reach='Own board only',
        like='Chess knight',
        moves=(
            'Moves two squares one way and one square across (an "L"), jumping over '
            'anything in between.',
            'The knight stays on its own board. It does not use the vertical axis at all.',
        ),
        special=(
            'It can be blocked only by a friendly piece on its landing square.',
            'On the Y board the knights guard the middle. On the X and Z boards the '
            'equivalent piece is the Cannon, which jumps between boards.',
        ),
        tips=(
            'Knights are strongest near the centre of their board - corners limit them.',
            'A knight cannot give check to a king on another board.',
        ),
    ),
    PieceType.ROOK: PieceLesson(
        name='Rook',
        role='A straight-line slider with vertical reach.',
        glance=(
            'Files, ranks and straight up',
            'or down, plus vertical',
            'diagonals (e.g. Ya1 - Za2).',
        ),
        reach='Any board (via vertical lines)',
        like='Chess rook, plus vertical movement',
        moves=(
            'Slides any distance along a file, a rank, or straight up/down through the '
            'boards, as long as the path is clear.',
            'It can also take a vertical diagonal: one board up/down while moving along '
            'a single file or rank by the same number of squares (such as Ya1 to Za2).',
        ),
        special=('Used in castling (Y board only), and only if it has never moved.',),
        tips=(
            "The rook's straight-up moves are easy to miss: watch the squares directly "
            'above and below a rook.',
            'Keep rooks behind your pawns until files open.',
        ),
    ),
    PieceType.PAWN: PieceLesson(
        name='Pawn',
        role='The foot soldier: weak alone, but it can promote.',
        glance=(
            'Forward one (two from start).',
            'Captures diagonally ahead.',
            'Promotes on the far rank.',
        ),
        reach='Own board only',
        like='Chess pawn',
        moves=(
            'Moves one square straight forward onto an empty square, or two squares '
            'from its starting position if both are empty.',
            'Captures one square diagonally forward. It never captures straight ahead.',
            'Pawns never change boards. Each board has its own set of eight pawns per side.',
        ),
        special=(
            'En passant: if an enemy pawn double-steps past your pawn, you may capture '
            'it as if it had moved one square - but only on the very next turn.',
            'Promotion: on reaching the far rank of its own board a pawn becomes a '
            'Queen, Rook, Bishop, Knight, Princess, Galley, Abbey or Cannon (never a '
            'King or Prince). A picker appears when it happens.',
        ),
        tips=(
            'Promotion is the strongest idea in the game - 24 pawns each side means '
            'a lot of potential queens.',
            'Advance pawns in pairs so they protect each other.',
        ),
    ),
    PieceType.PRINCE: PieceLesson(
        name='Prince',
        role='A king-like piece you may sacrifice - but guard it.',
        glance=(
            'Moves one step like a king,',
            'on its own board only.',
            'Never in check.',
        ),
        reach='Own board only',
        like='King (flat)',
        moves=('Moves exactly one square in any of the 8 directions - on its own board.',),
        special=(
            'A prince is never in check and can be captured like any other piece.',
            'WIN CONDITION: capture both enemy princes (one on the X board, one on '
            'the Z board) and you win, even without checkmate.',
            'Both sides therefore play with two extra "kings": protect your own princes.',
        ),
        tips=(
            'Do not forget your princes while your attention is on the king.',
            'Trading for an enemy prince is often worth more than it looks.',
        ),
    ),
    PieceType.PRINCESS: PieceLesson(
        name='Princess',
        role="The X and Z boards' queen, locked to its board.",
        glance=(
            'Moves like a queen,',
            'on its own board only.',
        ),
        reach='Own board only',
        like='Queen (flat)',
        moves=(
            'Slides any distance along a file, rank or diagonal of its own board, '
            'like a normal chess queen, as long as the path is clear.',
            'It cannot move up or down to another board.',
        ),
        special=('A pawn may promote to a Princess (allowed on any board).',),
        tips=(
            'Because it cannot leave its board, it is best used to attack or defend '
            'the princes on that board.',
        ),
    ),
    PieceType.ABBEY: PieceLesson(
        name='Abbey',
        role="The X and Z boards' bishop, locked to its board.",
        glance=(
            'Moves like a bishop,',
            'on its own board only.',
        ),
        reach='Own board only',
        like='Bishop (flat)',
        moves=(
            'Slides any distance along a diagonal on its own board, as long as the '
            'path is clear. It cannot jump.',
            'It never moves up or down to another board.',
        ),
        special=('Stays on the same colour of square, exactly like a normal chess bishop.',),
        tips=('A pair of abbeys cover both square colours - keep them together.',),
    ),
    PieceType.CANNON: PieceLesson(
        name='Cannon',
        role='A 3D jumper that always changes boards.',
        glance=(
            'Knight-like jump that always',
            'changes board: 3 along one',
            'axis, 2-and-1 on the others.',
        ),
        reach='Always another board',
        like='Knight, in 3D',
        moves=(
            'Jumps three squares along a file or a rank, then two squares and one '
            'square across the remaining two axes (the other horizontal axis and the '
            'boards).',
            'Because it must use the board axis, every move lands on a different board. '
            'It jumps over anything in between.',
        ),
        special=(
            'It can reach pieces on another board that no slider can see, which makes it '
            'a good surprise attacker.',
        ),
        tips=(
            'Think of it as a knight that is always trading floors. A cannon can never '
            'attack something on its own board.',
            'Use the gold markers to see where it can land.',
        ),
    ),
    PieceType.GALLEY: PieceLesson(
        name='Galley',
        role="The X and Z boards' rook, locked to its board.",
        glance=(
            'Moves like a rook,',
            'on its own board only.',
        ),
        reach='Own board only',
        like='Rook (flat)',
        moves=(
            'Slides any distance along a file or rank of its own board, as long as the '
            'path is clear.',
            'It cannot move up or down to another board.',
        ),
        special=('Unlike the Y board rook, the galley is not used for castling.',),
        tips=('Put galleys on open files of their board.',),
    ),
}


@dataclass(frozen=True, slots=True)
class HelpSection:
    key: str
    title: str
    body: tuple[str, ...]  # paragraphs; '- ' starts a bullet


HELP_SECTIONS: tuple[HelpSection, ...] = (
    HelpSection(
        'start',
        'Quick Start',
        (
            'You can start playing right now: White moves first.',
            '- Left-click one of your pieces.',
            '- Glowing squares show every legal move. Click one to move.',
            "- Then it is the other player's turn (two players share this window).",
            "Click any piece - even the other side's - to see what it is in the "
            'Piece Card on the right. Press "Learn more" there for a full lesson.',
            'Stuck? Press Undo in the bottom bar, or H to reopen this help.',
        ),
    ),
    HelpSection(
        'goal',
        'The Goal',
        (
            'There are two ways to win:',
            '- Checkmate the enemy King.',
            '- Capture both of the enemy Princes (one on the X board, one on the Z board).',
            'A draw happens by stalemate (the side to move has no legal move but its '
            'king is not in check) or by agreement. As house rules, which the original '
            '3Dc does not have, a position seen three times or fifty moves by each side '
            'without a capture or pawn move are drawn too.',
            'Offer Draw in the bottom bar proposes a draw at any time. The computer may '
            'turn it down, and may offer one itself when neither side is getting anywhere.',
            'Princes are never "in check" - they may simply be captured.',
            'The game tells you when a king is in check ("CHECK!" next to the turn '
            'chip). You must resolve a check on your very next move.',
        ),
    ),
    HelpSection(
        'boards',
        'The Three Boards',
        (
            'There are three 8x8 boards stacked like floors of a building. Each has its own glow:',
            '- X (top) - gold. Z (bottom) - green. Y (middle) - blue.',
            'Squares are named with the board letter, file letter and rank number: '
            '"Yd1" is the middle board, file d, rank 1.',
            'The Y board is a normal chess army (King, Queen, Rooks, Bishops, Knights, '
            'eight pawns). The X and Z boards hold the extra nobility: Prince, Princess, '
            'Abbeys, Cannons, Galleys and pawns.',
            'Each side has 48 pieces. White starts at rank 1, Black at rank 8.',
            'Left side minimaps show each board flat, with tiny piece icons, in case '
            'something is hidden behind another piece in the 3D view.',
        ),
    ),
    HelpSection(
        'moving',
        'Selecting & Moving',
        (
            '- Left-click a piece to select it (it floats and glows blue).',
            '- Green: an empty square on the same board.',
            '- Gold: a square on another board (a light beam shows the connection).',
            '- Red halo: a capturable enemy piece.',
            'Click a highlighted square to move there. Click anywhere else (or '
            'another of your pieces) to change your mind.',
            'Hidden behind another piece? Click the same spot again to cycle through '
            'the stacked pieces, or click the piece in a minimap.',
            'A destination hidden behind a piece? Right-click it to move straight '
            '"through". Left-click works too unless one of your own pieces is in front.',
            'Click an enemy piece (with nothing selected) to just look at it - nothing moves.',
        ),
    ),
    HelpSection(
        'pieces',
        'The Pieces',
        (
            'Eleven kinds of piece, grouped by family. Click a name below for the '
            'full lesson (with a picture).',
            '- Royals: King, Prince',
            '- Sliders: Queen, Bishop, Rook, Princess, Abbey, Galley',
            '- Jumpers: Knight, Cannon',
            '- Soldiers: Pawn',
            'Quick rule of thumb: Princess/Abbey/Galley/Prince are the flat versions of '
            'Queen/Bishop/Rook/King. The Cannon is a 3D knight.',
        ),
    ),
    HelpSection(
        'special',
        'Special Moves',
        (
            '- Castling: king and rook (Y board, both unmoved, clear between, king '
            'never in or through check). The king slides two files toward the rook.',
            '- En passant: capture a pawn that has just double-stepped past you, '
            'right after it happens.',
            '- Promotion: a pawn reaching the far rank of its own board turns into '
            'Queen, Rook, Bishop, Knight, Princess, Galley, Abbey or Cannon. A picker '
            'appears; never King or Prince.',
            '- Check and checkmate: you cannot make a move that leaves your own king '
            'attacked. If every move does, it is checkmate.',
            'Illegal moves simply do not light up - you cannot make one by accident.',
        ),
    ),
    HelpSection(
        'view',
        'Camera & Controls',
        (
            '- Right-drag: orbit. Scroll: zoom. Middle-drag: pan. R: reset the view.',
            '- Left-click a minimap cell: select / move, same as the 3D board.',
            '- H: open or close this help. Esc: close panels (or quit).',
            '- Bottom bar: New Game, Undo, Settings, Help, Quit.',
            'Settings let you turn off move animations, cross-board light beams and '
            'pulsing highlights if you find them distracting.',
        ),
    ),
    HelpSection(
        'tips',
        'Beginner Tips',
        (
            '- Start with what you know: the Y board plays like regular chess.',
            '- Learn the Cannon and Queen early - they are the surprising ones.',
            '- Check ALL three boards for attackers before every move, especially near your King.',
            '- Watch for gold markers: a "safe-looking" piece may be attackable from '
            'another board.',
            '- Protect your Princes - losing both loses the game.',
            '- Use Undo freely while you are learning.',
            '- Use the minimaps to check the full position without rotating the camera.',
        ),
    ),
)


#: Families, in the order the Pieces help page lists them.
PIECE_ORDER: tuple[PieceType, ...] = (
    PieceType.KING,
    PieceType.QUEEN,
    PieceType.BISHOP,
    PieceType.KNIGHT,
    PieceType.ROOK,
    PieceType.PAWN,
    PieceType.PRINCE,
    PieceType.PRINCESS,
    PieceType.ABBEY,
    PieceType.CANNON,
    PieceType.GALLEY,
)


def wrap(paragraphs: tuple[str, ...] | list[str], width: int) -> str:
    """Wrap ``paragraphs`` to ``width`` columns.

    '- ' bullets get a hanging indent; paragraphs are separated by a blank line,
    except between consecutive one-line bullets, which stay a tight list."""
    out: list[str] = []
    prev_tight_bullet = False
    for para in paragraphs:
        bullet = para.startswith('- ')
        lines = textwrap.wrap(para, width, subsequent_indent='   ' if bullet else '') or ['']
        if out and not (bullet and prev_tight_bullet):
            out.append('')
        out.extend(lines)
        prev_tight_bullet = bullet and len(lines) == 1
    return '\n'.join(out)


def lesson_sections(lesson: PieceLesson) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """The named, non-empty sections of a full piece lesson, in display order."""
    sections = (
        ('How it moves', tuple(f'- {m}' for m in lesson.moves)),
        ('Special rules', tuple(f'- {s}' for s in lesson.special)),
        ('Tips', tuple(f'- {t}' for t in lesson.tips)),
    )
    return tuple((title, body) for title, body in sections if body)
