"""Pure rules engine for Star Trek Tri-Dimensional Chess ("Tri-D chess").

No UI dependencies.  The API intentionally mirrors :class:`chess3d.engine.Game`
(``grid``, ``pieces``, ``kings``, ``legal_moves``, ``find_move``, ``apply_move``,
``undo_move``, ``history``, ``state`` ...) and reuses its ``Piece``, ``Move``,
``Color`` and ``GameState`` types, so the same click-to-move front-end and the
same alpha-beta searcher can drive both games.

Rule set: Jens Meder's *Tournament Rules for Three-Dimensional Chess*
(https://meder.spacechess.org/3dschach/chess3d.htm).  Article numbers below
refer to it.

Geometry (Art. 2)
-----------------

* Seen from above there are six files (z, a, b, c, d, e) and ten ranks (0-9).
* Three fixed 4x4 main boards, files a-d: **W** (ranks 1-4), **N** (3-6) and
  **B** (5-8).
* Four movable 2x2 attack boards.  Each hangs on a **pin** at a corner of a main
  board: ``QL1``-``QL6`` on the z/a side, ``KL1``-``KL6`` on the d/e side.  Pins
  1 and 2 are the near and far corners of W, 3 and 4 of N, 5 and 6 of B.  A
  board covers the corner square and the three squares diagonally outward of it.
* A square is ``(layer, rank, file)`` with file 0 = z ... 5 = e.  Layers are the
  height: 0 = W, 1 = attack boards on W, 2 = N, 3 = on N, 4 = B, 5 = on B.
  :func:`sq` converts notation such as ``'a1W'`` or ``'z0QL1'``.

Moves (Art. 3)
--------------

* Pieces move as on a flat board seen from above and choose which level to land
  on.  A piece on any level blocks the line at every level.  No move may stay on
  the same file and rank, or end where there is no board.
* Pawns: one step, or two on their first move; diagonal captures; en passant.
  The furthest rank is 8 (White) / 1 (Black) on files b-c, 9 / 0 on files z and
  e, and on files a and d it is 9 / 0 while an attack board overhangs that far
  corner and 8 / 1 otherwise.  A pawn left waiting on that corner promotes when
  the board leaves.
* Castling with a rook on the same rank: kingside the two exchange places,
  queenside the king goes beside the rook and the rook to the king's square.
* An attack board holding at most one piece may move, as a whole turn, to a free
  adjacent pin.  Whoever's piece is on it controls it; an empty board belongs to
  its original owner.  Only an empty board may move backward.

How this engine reads the unclear points
----------------------------------------

* "Adjacent pin" (3.6) is the same side with a pin number 1 or 2 away, or the
  same number on the other side.  This yields the 3 / 4 / 5 neighbours the
  article counts.  Forward and backward are judged by rank, so QL3 to QL2 is
  forward for White.
* A board keeps its orientation, so a carried piece keeps its place on it.
* A king or rook carried by a board has moved (no castling), as the article says
  for a carried pawn's double step.  A carried pawn that arrives on the furthest
  rank promotes.
* "Castling is illegal as first move" (3.5): not on your first turn.
* A board move that would promote the opponent's waiting pawn is illegal if a
  new queen or knight there would leave the mover in check.
* Draw claims are applied automatically (threefold repetition, fifty moves).
  The only dead position detected is king against king.  Draws by agreement
  are offered through the front-end (:mod:`chess3d.draws`).  Clock, arbiter and
  resignation articles are not implemented.
"""

from __future__ import annotations

from dataclasses import dataclass

from chess3d.engine import Color, GameState, Move, MoveKind, Piece, PieceType, Pos

FILE_NAMES = 'zabcde'
MAX_RANK = 9
MAX_FILE = 5
QUIET_LIMIT = 100  # half-moves without capture/pawn move before a draw

#: Main boards: name -> (layer, lowest rank).  All cover files a-d (1-4).
MAIN_BOARDS = {'W': (0, 1), 'N': (2, 3), 'B': (4, 5)}
#: Attack boards: name -> (original owner, starting pin).
ATTACK_BOARDS = {
    'WQL': (Color.WHITE, 'QL1'),
    'WKL': (Color.WHITE, 'KL1'),
    'BQL': (Color.BLACK, 'QL6'),
    'BKL': (Color.BLACK, 'KL6'),
}
#: Pin number -> (layer of the attack board, rank of the main-board corner).
_PIN_LEVEL = {1: (1, 1), 2: (1, 4), 3: (3, 3), 4: (3, 6), 5: (5, 5), 6: (5, 8)}
PINS = tuple(f'{side}{n}' for side in ('QL', 'KL') for n in _PIN_LEVEL)


def pin_base(pin: str) -> tuple[int, int, int]:
    """(layer, lowest rank, lowest file) of an attack board hanging on ``pin``."""
    number = int(pin[2])
    layer, corner = _PIN_LEVEL[number]
    # Odd pins are near corners (the board sticks out toward White), even pins far ones.
    return layer, corner - 1 if number % 2 else corner, 0 if pin[0] == 'Q' else 4


def _block(base: tuple[int, int, int], size: int) -> tuple[Pos, ...]:
    layer, rank0, file0 = base
    return tuple((layer, rank0 + r, file0 + f) for r in range(size) for f in range(size))


_PIN_SQUARES = {pin: _block(pin_base(pin), 2) for pin in PINS}
_MAIN_SQUARES = {name: _block((z, r, 1), 4) for name, (z, r) in MAIN_BOARDS.items()}


def sq(name: str) -> Pos:
    """``'a1W'`` / ``'z0QL1'`` -> ``(layer, rank, file)``."""
    file, rank, level = FILE_NAMES.index(name[0]), int(name[1]), name[2:]
    if level in MAIN_BOARDS:
        pos = (MAIN_BOARDS[level][0], rank, file)
        valid = pos in _MAIN_SQUARES[level]
    else:
        pos = (pin_base(level)[0], rank, file)
        valid = pos in _PIN_SQUARES[level]
    if not valid:
        raise ValueError(f'no such square: {name}')
    return pos


def pawn_direction(color: Color) -> int:
    return 1 if color is Color.WHITE else -1


def adjacent_pins(pin: str) -> list[str]:
    side, number = pin[:2], int(pin[2])
    other = 'KL' if side == 'QL' else 'QL'
    near = [f'{side}{n}' for n in _PIN_LEVEL if 0 < abs(n - number) <= 2]
    return [*near, f'{other}{number}']


PROMOTABLE = (PieceType.QUEEN, PieceType.ROOK, PieceType.BISHOP, PieceType.KNIGHT)

_ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
_DIAG = ((1, 1), (1, -1), (-1, 1), (-1, -1))
_KNIGHT = ((1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1))


def _start_position():
    T = PieceType
    for color, back, second, pawns, main_layer, attack_layer in (
        (Color.WHITE, 0, 1, 2, 0, 1),
        (Color.BLACK, 9, 8, 7, 4, 5),
    ):
        for file, kind in ((0, T.ROOK), (1, T.QUEEN), (4, T.KING), (5, T.ROOK)):
            yield kind, color, (attack_layer, back, file)
            yield T.PAWN, color, (attack_layer, second, file)
        for file, kind in enumerate((T.KNIGHT, T.BISHOP, T.BISHOP, T.KNIGHT), start=1):
            yield kind, color, (main_layer, second, file)
            yield T.PAWN, color, (main_layer, pawns, file)


START_POSITION = tuple(_start_position())
_HOME = frozenset(START_POSITION)


@dataclass(slots=True)
class BoardMove:
    """Moving an attack board to another pin.  Pins are unique, so ``frm`` and
    ``to`` identify the move (the computer opponent relies on that)."""

    board: str
    frm: str
    to: str
    kind = MoveKind.NORMAL


@dataclass(slots=True)
class _Record:
    move: Move | BoardMove
    to_move: Color
    en_passant: tuple | None
    captured: Piece | None
    moved_flags: list[tuple[Piece, bool]]
    carried: list[tuple[Piece, Pos]]
    promoted: list[Piece]
    quiet: bool = True


class TriDGame:
    """Full game state plus move generation, legality and undo."""

    def __init__(self) -> None:
        self.reset()

    # ------------------------------------------------------------------ setup

    def reset(self) -> None:
        self._clear({name: start for name, (_owner, start) in ATTACK_BOARDS.items()})
        for type_, color, pos in START_POSITION:
            self._add(type_, color, pos)
        self._positions = [self._position_key()]

    def setup(self, pieces, to_move: Color = Color.WHITE, pins: dict[str, str] | None = None):
        """Replace the position with ``pieces`` ((type, color, pos) triples).

        It is treated as mid-game: a piece off its starting square has moved."""
        start = {name: pin for name, (_owner, pin) in ATTACK_BOARDS.items()}
        self._clear(start | (pins or {}))
        self.turns = {Color.WHITE: 1, Color.BLACK: 1}
        for type_, color, pos in pieces:
            if pos not in self.squares:
                raise ValueError(f'no board at {pos}')
            self._add(type_, color, pos).has_moved = (type_, color, pos) not in _HOME
        self.to_move = to_move
        self.in_check = self.in_check_color(to_move)
        self._positions = [self._position_key()]

    def _clear(self, pins: dict[str, str]) -> None:
        self.pins = pins
        self._refresh_squares()
        self.grid: dict[Pos, Piece] = {}
        self.pieces: list[Piece] = []
        self.kings: dict[Color, Piece] = {}
        self.history: list[_Record] = []
        self.turns = {Color.WHITE: 0, Color.BLACK: 0}
        #: ((rank, file) crossed, pawn) right after a double step.
        self.en_passant: tuple | None = None
        self.to_move = Color.WHITE
        self.state = GameState.PLAYING
        self.state_reason = ''
        self.in_check = False

    def _add(self, type_: PieceType, color: Color, pos: Pos) -> Piece:
        piece = Piece(type_, color, pos)
        self.pieces.append(piece)
        self.grid[pos] = piece
        if type_ is PieceType.KING:
            self.kings[color] = piece
        return piece

    @property
    def halfmove_clock(self) -> int:
        """Half-moves since the last capture or pawn move."""
        count = 0
        for record in reversed(self.history):
            if not record.quiet:
                break
            count += 1
        return count

    # ----------------------------------------------------------------- boards

    def board_base(self, name: str) -> tuple[int, int, int]:
        """(layer, lowest rank, lowest file) of a main or attack board right now."""
        if name in MAIN_BOARDS:
            layer, rank = MAIN_BOARDS[name]
            return layer, rank, 1
        return pin_base(self.pins[name])

    def board_squares(self, name: str) -> tuple[Pos, ...]:
        """Squares of a board in local order (rank-major)."""
        if name in MAIN_BOARDS:
            return _MAIN_SQUARES[name]
        return _PIN_SQUARES[self.pins[name]]

    def _refresh_squares(self) -> None:
        squares: set[Pos] = set()
        for name in (*MAIN_BOARDS, *ATTACK_BOARDS):
            squares.update(self.board_squares(name))
        self.squares = squares
        #: (rank, file) -> the squares stacked there.
        self.columns: dict[tuple[int, int], list[Pos]] = {}
        for pos in sorted(squares):
            self.columns.setdefault((pos[1], pos[2]), []).append(pos)

    def board_of(self, pos: Pos) -> str | None:
        for name in (*MAIN_BOARDS, *ATTACK_BOARDS):
            if pos in self.board_squares(name):
                return name
        return None

    def riders(self, name: str) -> list[Piece]:
        return [self.grid[s] for s in self.board_squares(name) if s in self.grid]

    def controller(self, name: str) -> Color:
        """Who may move an attack board that holds at most one piece."""
        riders = self.riders(name)
        return riders[0].color if riders else ATTACK_BOARDS[name][0]

    # ------------------------------------------------------------- public API

    def legal_moves(self, piece: Piece) -> list[Move]:
        if self.state is not GameState.PLAYING:
            return []
        if piece.captured or piece.color is not self.to_move:
            return []
        return [m for m in self._pseudo_moves(piece) if self._is_legal(m)]

    def find_move(self, piece: Piece, to: Pos) -> Move | None:
        for move in self.legal_moves(piece):
            if move.to == to:
                return move
        return None

    def legal_board_moves(self) -> list[BoardMove]:
        """Attack-board moves the side to move may make."""
        if self.state is not GameState.PLAYING:
            return []
        return [m for m in self._pseudo_board_moves(self.to_move) if self._is_legal(m)]

    def promotions(self, move: BoardMove) -> list[Piece]:
        """Pawns that this board move promotes (their owner picks the piece)."""
        record = self._do_apply(move)
        pawns = self._due_promotions(record)
        self._do_undo(record)
        return pawns

    def apply_move(self, move: Move | BoardMove, promotion: PieceType | None = None) -> None:
        if self.state is not GameState.PLAYING:
            raise RuntimeError('game is over')
        if isinstance(move, BoardMove):
            needed = bool(self.promotions(move))
        else:
            needed = move.kind is MoveKind.PROMOTION
        if needed and promotion not in PROMOTABLE:
            raise ValueError(f'invalid promotion: {promotion!r}')
        record = self._do_apply(move, promotion if needed else None)
        self.history.append(record)
        self.turns[self.to_move] += 1
        self.to_move = self.to_move.other
        self._positions.append(self._position_key())
        self._update_state()

    def undo_move(self) -> bool:
        if not self.history:
            return False
        record = self.history.pop()
        self._positions.pop()
        self._do_undo(record)
        self.to_move = record.to_move
        self.turns[self.to_move] -= 1
        self.state = GameState.PLAYING
        self.state_reason = ''
        self.in_check = self.in_check_color(self.to_move)
        return True

    def in_check_color(self, color: Color) -> bool:
        king = self.kings.get(color)
        if king is None or king.captured:
            return False
        return self._attacked(king.pos, color.other)

    # ------------------------------------------------------------ generation

    def _column(self, rank: int, file: int):
        return self.columns.get((rank, file), ())

    def _occupants(self, rank: int, file: int) -> list[Piece]:
        return [self.grid[s] for s in self._column(rank, file) if s in self.grid]

    def _landings(self, piece: Piece, rank: int, file: int) -> list[Pos]:
        """Squares above (rank, file) not held by a piece of the same colour."""
        out = []
        for pos in self._column(rank, file):
            occ = self.grid.get(pos)
            if occ is None or occ.color is not piece.color:
                out.append(pos)
        return out

    def _reach(self, piece: Piece) -> list[Pos]:
        """Squares a non-pawn piece may move to / capture on (ignoring check)."""
        _layer, rank, file = piece.pos
        kind = piece.type
        out: list[Pos] = []
        if kind in (PieceType.KING, PieceType.KNIGHT):
            for dr, df in _KNIGHT if kind is PieceType.KNIGHT else _ORTHO + _DIAG:
                out += self._landings(piece, rank + dr, file + df)
            return out
        directions = {
            PieceType.ROOK: _ORTHO,
            PieceType.BISHOP: _DIAG,
            PieceType.QUEEN: _ORTHO + _DIAG,
        }[kind]
        for dr, df in directions:
            r, f = rank + dr, file + df
            while 0 <= r <= MAX_RANK and 0 <= f <= MAX_FILE:
                out += self._landings(piece, r, f)
                if self._occupants(r, f):  # blocks every level
                    break
                r, f = r + dr, f + df
        return out

    def is_furthest(self, color: Color, rank: int, file: int) -> bool:
        """Is (rank, file) far enough for a pawn of ``color`` to promote?"""
        if file in (2, 3):
            last = 8
        elif file in (0, MAX_FILE):
            last = 9
        else:
            corner = ('QL' if file == 1 else 'KL') + ('6' if color is Color.WHITE else '1')
            last = 9 if corner in self.pins.values() else 8
        return rank >= last if color is Color.WHITE else rank <= MAX_RANK - last

    def _pawn_moves(self, piece: Piece):
        _layer, rank, file = piece.pos
        dr = pawn_direction(piece.color)

        def move(to, kind=MoveKind.NORMAL, **extra):
            if kind is MoveKind.NORMAL and self.is_furthest(piece.color, to[1], to[2]):
                kind = MoveKind.PROMOTION
            return Move(piece, piece.pos, to, kind=kind, **extra)

        for to in self._column(rank + dr, file):
            if to not in self.grid:
                yield move(to)
        if not piece.has_moved and not self._occupants(rank + dr, file):
            for to in self._column(rank + 2 * dr, file):
                if to not in self.grid:
                    yield move(to)
        for df in (-1, 1):
            for to in self._column(rank + dr, file + df):
                occ = self.grid.get(to)
                if occ is not None:
                    if occ.color is not piece.color:
                        yield move(to)
                elif self.en_passant is not None:
                    crossed, victim = self.en_passant
                    if crossed == (to[1], to[2]) and victim.color is not piece.color:
                        yield move(to, MoveKind.EN_PASSANT, captured_at=victim.pos)

    def _castling_moves(self, king: Piece):
        if king.has_moved or not self.turns[king.color]:
            return
        _layer, rank, file = king.pos
        for rook in self.pieces:
            if (
                rook.type is not PieceType.ROOK
                or rook.color is not king.color
                or rook.captured
                or rook.has_moved
                or rook.pos[1] != rank
            ):
                continue
            low, high = sorted((file, rook.pos[2]))
            if any(self._occupants(rank, f) for f in range(low + 1, high)):
                continue
            if rook.pos[2] > file:  # kingside: they exchange places
                to = rook.pos
            else:  # queenside: the king goes beside the rook
                to = (rook.pos[0], rank, rook.pos[2] + 1)
                if to not in self.squares or to in self.grid:
                    continue
            if self._attacked(king.pos, king.color.other):
                return
            yield Move(
                king, king.pos, to, kind=MoveKind.CASTLE, rook_from=rook.pos, rook_to=king.pos
            )

    def _pseudo_moves(self, piece: Piece):
        if piece.type is PieceType.PAWN:
            yield from self._pawn_moves(piece)
            return
        for to in self._reach(piece):
            yield Move(piece, piece.pos, to)
        if piece.type is PieceType.KING:
            yield from self._castling_moves(piece)

    def _pseudo_board_moves(self, color: Color):
        taken = set(self.pins.values())
        for name, here in self.pins.items():
            riders = self.riders(name)
            if len(riders) > 1 or self.controller(name) is not color:
                continue
            for to in adjacent_pins(here):
                if to in taken:
                    continue
                advance = _PIN_LEVEL[int(to[2])][1] - _PIN_LEVEL[int(here[2])][1]
                if riders and advance * pawn_direction(color) < 0:
                    continue  # only an empty board may go backward
                yield BoardMove(name, here, to)

    # -------------------------------------------------------------- legality

    def _is_legal(self, move: Move | BoardMove) -> bool:
        color = self.to_move
        record = self._do_apply(move)
        king = self.kings[color]
        safe = not self._attacked(king.pos, color.other)
        if safe and isinstance(move, BoardMove):
            for pawn in self._due_promotions(record):
                if pawn.color is color:
                    continue
                for choice in (PieceType.QUEEN, PieceType.KNIGHT):
                    pawn.type = choice
                    safe = safe and not self._attacked(king.pos, color.other)
                pawn.type = PieceType.PAWN
        self._do_undo(record)
        return safe

    def _attacked(self, pos: Pos, by: Color) -> bool:
        """Only the file and rank matter: an attacker picks its landing level."""
        _layer, rank, file = pos
        for dr, df in _ORTHO + _DIAG:
            diagonal = bool(dr and df)
            slider = PieceType.BISHOP if diagonal else PieceType.ROOK
            r, f, distance = rank + dr, file + df, 1
            while 0 <= r <= MAX_RANK and 0 <= f <= MAX_FILE:
                occupants = self._occupants(r, f)
                for piece in occupants:
                    if piece.color is not by:
                        continue
                    if piece.type is PieceType.QUEEN or piece.type is slider:
                        return True
                    if distance == 1 and piece.type is PieceType.KING:
                        return True
                    if (
                        distance == 1
                        and diagonal
                        and piece.type is PieceType.PAWN
                        and dr == -pawn_direction(by)
                    ):
                        return True
                if occupants:
                    break
                r, f, distance = r + dr, f + df, distance + 1
        return any(
            piece.color is by and piece.type is PieceType.KNIGHT
            for dr, df in _KNIGHT
            for piece in self._occupants(rank + dr, file + df)
        )

    def _has_any_legal_move(self, color: Color) -> bool:
        for piece in self.pieces:
            if piece.color is not color or piece.captured:
                continue
            for move in self._pseudo_moves(piece):
                if self._is_legal(move):
                    return True
        return any(self._is_legal(m) for m in self._pseudo_board_moves(color))

    # ------------------------------------------------------- apply / undo core

    def _shift_board(self, name: str, pin: str, riders: list[tuple[Piece, Pos]]) -> None:
        """Re-hang a board on ``pin``; ``riders`` are (piece, new square)."""
        for piece, _to in riders:
            del self.grid[piece.pos]
        self.pins[name] = pin
        self._refresh_squares()
        for piece, to in riders:
            piece.pos = to
            self.grid[to] = piece

    def _due_promotions(self, record: _Record) -> list[Piece]:
        """After a board move: carried or waiting pawns now on their furthest rank."""
        pawns = [piece for piece, _frm in record.carried]
        left = record.move.frm
        if left[2] in '16':  # a far corner was vacated: is a pawn waiting on it?
            file = 1 if left[0] == 'Q' else 4
            color, corner = (
                (Color.WHITE, (4, 8, file)) if left[2] == '6' else (Color.BLACK, (0, 1, file))
            )
            waiting = self.grid.get(corner)
            if waiting is not None and waiting.color is color and waiting not in pawns:
                pawns.append(waiting)
        return [
            p
            for p in pawns
            if p.type is PieceType.PAWN and self.is_furthest(p.color, p.pos[1], p.pos[2])
        ]

    def _do_apply(self, move: Move | BoardMove, promotion: PieceType | None = None) -> _Record:
        record = _Record(move, self.to_move, self.en_passant, None, [], [], [])
        self.en_passant = None
        if isinstance(move, BoardMove):
            old, new = _PIN_SQUARES[move.frm], _PIN_SQUARES[move.to]
            riders = [(self.grid[s], t) for s, t in zip(old, new, strict=True) if s in self.grid]
            for piece, _to in riders:
                record.carried.append((piece, piece.pos))
                record.moved_flags.append((piece, piece.has_moved))
                piece.has_moved = True
                if piece.type is PieceType.PAWN:
                    record.quiet = False
            self._shift_board(move.board, move.to, riders)
            if promotion is not None:
                for pawn in self._due_promotions(record):
                    pawn.type = promotion
                    record.promoted.append(pawn)
                    record.quiet = False
            return record

        piece = move.piece
        record.moved_flags.append((piece, piece.has_moved))
        del self.grid[move.frm]
        if move.kind is MoveKind.CASTLE:
            rook = self.grid.pop(move.rook_from)
            record.moved_flags.append((rook, rook.has_moved))
            rook.pos = move.rook_to
            rook.has_moved = True
            self.grid[rook.pos] = rook
        else:
            victim = self.grid.pop(move.captured_at or move.to, None)
            if victim is not None:
                victim.captured = True
                record.captured = victim
                record.quiet = False
        piece.pos = move.to
        piece.has_moved = True
        self.grid[move.to] = piece
        if piece.type is PieceType.PAWN:
            record.quiet = False
            if abs(move.to[1] - move.frm[1]) == 2:
                crossed = ((move.to[1] + move.frm[1]) // 2, move.to[2])
                self.en_passant = (crossed, piece)
        if promotion is not None:
            piece.type = promotion
            record.promoted.append(piece)
        return record

    def _do_undo(self, record: _Record) -> None:
        move = record.move
        self.en_passant = record.en_passant
        for pawn in record.promoted:
            pawn.type = PieceType.PAWN
        if isinstance(move, BoardMove):
            self._shift_board(move.board, move.frm, record.carried)
        else:
            piece = move.piece
            del self.grid[move.to]
            if move.kind is MoveKind.CASTLE:
                rook = self.grid.pop(move.rook_to)
                rook.pos = move.rook_from
                self.grid[rook.pos] = rook
            piece.pos = move.frm
            self.grid[move.frm] = piece
            if record.captured is not None:
                victim = record.captured
                victim.captured = False
                self.grid[victim.pos] = victim
        for piece, flag in record.moved_flags:
            piece.has_moved = flag

    # ---------------------------------------------------------------- state

    def _position_key(self) -> tuple:
        """What must match for a position to count as repeated (Art. 9.2)."""
        rights = (PieceType.PAWN, PieceType.ROOK, PieceType.KING)
        pieces = frozenset(
            (p.pos, p.type, p.color, p.type in rights and not p.has_moved)
            for p in self.grid.values()
        )
        capturable = self.en_passant is not None and any(
            move.kind is MoveKind.EN_PASSANT
            for piece in self.grid.values()
            if piece.color is self.to_move and piece.type is PieceType.PAWN
            for move in self._pawn_moves(piece)
        )
        crossed = self.en_passant[0] if capturable else None
        return self.to_move, tuple(sorted(self.pins.items())), pieces, crossed

    def _update_state(self) -> None:
        self.in_check = self.in_check_color(self.to_move)
        if not self._has_any_legal_move(self.to_move):
            if self.in_check:
                winner = self.to_move.other
                self.state = GameState.WHITE_WINS if winner is Color.WHITE else GameState.BLACK_WINS
                self.state_reason = 'checkmate'
            else:
                self.state = GameState.DRAW
                self.state_reason = 'stalemate'
            return
        if all(p.type is PieceType.KING for p in self.grid.values()):
            reason = 'only the kings remain'
        elif self._positions.count(self._positions[-1]) >= 3:
            reason = 'threefold repetition'
        elif self.halfmove_clock >= QUIET_LIMIT:
            reason = 'no capture or pawn move in 50 moves'
        else:
            return
        self.state = GameState.DRAW
        self.state_reason = reason
