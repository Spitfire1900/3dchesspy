"""Pure rules engine for Star Trek Tri-Dimensional Chess ("Tri-D chess").

No UI dependencies.  The API intentionally mirrors :class:`chess3d.engine.Game`
(``grid``, ``pieces``, ``kings``, ``legal_moves``, ``find_move``, ``apply_move``,
``undo_move``, ``history``, ``state`` ...) and reuses its ``Piece``, ``Move``,
``Color`` and ``GameState`` types, so the same click-to-move front-end and the
same alpha-beta searcher can drive both games.

Rule set chosen
===============

Franz Joseph's *Star Fleet Technical Manual* (1975) drew the board and the
starting positions but left the rules vague ("each piece moves exactly the same
as in conventional chess except that such moves have tridimensional freedom to
the extent of available consecutive squares").  The fullest published rules are
the *Federation Standard Tri-D Chess Rules* (Andrew Bartmess, 1976), which this
module follows in spirit; the booklet itself is not reproduced anywhere free, so
the places where it (or the Charles Roth summary) is ambiguous are settled below
and every such choice is listed under *Simplifications*.

Geometry
--------

* Seven boards: three fixed **main levels** (L1, L2, L3), each 4x4 (files a-d),
  and four movable 2x2 **attack boards** (WQL, WKL for White; BQL, BKL for
  Black; "Q" boards cover files a-b, "K" boards files c-d).
* Ranks are numbered 0-9 over the whole stack.  Main levels overlap in plan
  view: L1 holds ranks 1-4, L2 ranks 3-6, L3 ranks 5-8.  White's attack boards
  start under the stack on ranks 0-1, Black's on top of it on ranks 8-9.
* A square is ``(layer, rank, file)``; layers are 0 (White attack boards),
  1, 2, 3 (L1-L3) and 4 (Black attack boards).  Squares are *adjacent* when
  they are neighbours in plan view (rank/file differ by at most one) **and**
  their layers differ by at most one, or when they are stacked in the same
  rank/file cell on consecutive layers.

Moves
-----

* Every piece moves as in orthodox chess seen from above, with "tridimensional
  freedom": each step of a slide may land on any existing square on the same
  layer or the layer above/below, so overlapping ranks let pieces change level
  along the way.  Sliding pieces are blocked by the first piece they meet.
  The rook and queen (and king, one step) can also move straight up/down
  through stacked squares.  The knight jumps its plan-view L and may land on any
  layer within one of its own.
* Pawns advance one square forward (never two), capture one square diagonally
  forward, both to any layer within one of their own.  No en passant, no
  castling (Standard Rules).
* A pawn reaching rank 8 (White) or rank 1 (Black) promotes to a queen, rook,
  bishop or knight.
* Check, checkmate and stalemate as in orthodox chess.  A hundred half-moves
  without a capture or a pawn move is drawn (so computer-vs-computer ends).

Attack boards
-------------

Franz Joseph: attack boards "may be moved to one adjacent pin position at a
time, provided they are either vacant or occupied by only one of the player's
pawns, and such action constitutes a move in regular turn".  Here each attack
board has three pin positions along its file pair (White's: ranks 0-1, 2-3, 4-5
at layer 0; Black's: ranks 8-9, 6-7, 4-5 at layer 4) and moves to a neighbouring
pin as the player's whole turn.  A board may be moved by a player when it is
vacant, or when it carries exactly one piece and that piece is the mover's
(this follows the Standard Rules in letting any single piece ride along; the
manual names only pawns).  A board carrying two or more pieces cannot be moved.
Moving a board may not leave the mover's king in check.

Simplifications (documented deviations)
---------------------------------------

* Only the forward/backward pin slide of attack boards is modelled: three pins
  per board instead of every corner pin of every level, and no board rotation or
  "inverted" pin positions (the physical inverted pins just flip the board).
* Promotion is limited to queen/rook/bishop/knight; no promotion-only-to-
  captured-pieces restriction.
* The computer opponent only moves pieces; it never relocates an attack board
  (humans can).

Starting position
-----------------

White: WQL a0 rook, b0 knight, a1/b1 pawns; WKL c0 knight, d0 rook, c1/d1
pawns; L1 rank 1 bishop-queen-king-bishop on a-d, rank 2 four pawns.  Black
mirrors it on ranks 9/8 and L3 ranks 8/7 (queen on b, king on c).  L2 is empty.
"""

from __future__ import annotations

from dataclasses import dataclass

from chess3d.engine import Color, GameState, Move, MoveKind, Piece, PieceType, Pos

FILES = 4
LAYERS = 5
MAX_RANK = 9
QUIET_LIMIT = 100  # half-moves without capture/pawn move before a draw

#: Main levels: name -> (layer, lowest rank).
MAIN_BOARDS = {'L1': (1, 1), 'L2': (2, 3), 'L3': (3, 5)}
#: Attack boards: name -> (owner, lowest file, pin base ranks, layer).
ATTACK_BOARDS = {
    'WQL': (Color.WHITE, 0, (0, 2, 4), 0),
    'WKL': (Color.WHITE, 2, (0, 2, 4), 0),
    'BQL': (Color.BLACK, 0, (8, 6, 4), 4),
    'BKL': (Color.BLACK, 2, (8, 6, 4), 4),
}

PROMOTABLE = (PieceType.QUEEN, PieceType.ROOK, PieceType.BISHOP, PieceType.KNIGHT)

_ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
_DIAG = ((1, 1), (1, -1), (-1, 1), (-1, -1))
_KNIGHT = ((1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1))

_BACK = (PieceType.BISHOP, PieceType.QUEEN, PieceType.KING, PieceType.BISHOP)


def promotion_rank(color: Color) -> int:
    return 8 if color is Color.WHITE else 1


@dataclass(slots=True)
class BoardMove:
    """Sliding an attack board to a neighbouring pin position."""

    board: str
    frm_pin: int
    to_pin: int


@dataclass(slots=True)
class _Record:
    move: Move | BoardMove
    captured: Piece | None
    was_moved: bool
    promoted: bool
    to_move_before: Color
    quiet: bool


class TriDGame:
    """Full game state plus move generation, legality and undo."""

    def __init__(self) -> None:
        self.reset()

    # ------------------------------------------------------------------ setup

    def reset(self) -> None:
        self.pins: dict[str, int] = dict.fromkeys(ATTACK_BOARDS, 0)
        self._refresh_squares()
        self.grid: dict[Pos, Piece] = {}
        self.pieces: list[Piece] = []
        self.kings: dict[Color, Piece] = {}
        self.history: list[_Record] = []
        self.to_move = Color.WHITE
        self.state = GameState.PLAYING
        self.state_reason = ''
        self.in_check = False
        T = PieceType
        for color, rook_n in ((Color.WHITE, 0), (Color.BLACK, 9)):
            first_pawn = 1 if color is Color.WHITE else 8
            for f, kind in ((0, T.ROOK), (1, T.KNIGHT), (2, T.KNIGHT), (3, T.ROOK)):
                self._add(kind, color, (0 if color is Color.WHITE else 4, rook_n, f))
                self._add(T.PAWN, color, (0 if color is Color.WHITE else 4, first_pawn, f))
            back = 1 if color is Color.WHITE else 8
            layer = 1 if color is Color.WHITE else 3
            pawn_rank = 2 if color is Color.WHITE else 7
            for f, kind in enumerate(_BACK):
                self._add(kind, color, (layer, back, f))
                self._add(T.PAWN, color, (layer, pawn_rank, f))

    def setup(self, pieces, to_move: Color = Color.WHITE, pins: dict[str, int] | None = None):
        """Replace the position with ``pieces`` ((type, color, pos) triples)."""
        self.reset()
        self.grid.clear()
        self.pieces.clear()
        self.kings.clear()
        if pins:
            self.pins.update(pins)
            self._refresh_squares()
        for type_, color, pos in pieces:
            self._add(type_, color, pos)
        self.to_move = to_move
        self.in_check = self.in_check_color(to_move)

    def _add(self, type_: PieceType, color: Color, pos: Pos) -> Piece:
        piece = Piece(type_, color, pos)
        self.pieces.append(piece)
        self.grid[pos] = piece
        if type_ is PieceType.KING:
            self.kings[color] = piece
        return piece

    # ----------------------------------------------------------------- boards

    def board_base(self, name: str) -> tuple[int, int, int]:
        """(layer, lowest rank, lowest file) of a main or attack board right now."""
        if name in MAIN_BOARDS:
            layer, rank = MAIN_BOARDS[name]
            return layer, rank, 0
        _owner, file0, pins, layer = ATTACK_BOARDS[name]
        return layer, pins[self.pins[name]], file0

    def board_squares(self, name: str) -> list[Pos]:
        """Squares of a board in local order (rank-major)."""
        layer, rank0, file0 = self.board_base(name)
        size = 4 if name in MAIN_BOARDS else 2
        return [(layer, rank0 + r, file0 + f) for r in range(size) for f in range(size)]

    def _refresh_squares(self) -> None:
        squares: set[Pos] = set()
        for name in (*MAIN_BOARDS, *ATTACK_BOARDS):
            squares.update(self.board_squares(name))
        self.squares = squares

    def board_of(self, pos: Pos) -> str | None:
        for name in (*MAIN_BOARDS, *ATTACK_BOARDS):
            if pos in self.board_squares(name):
                return name
        return None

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
        """Attack-board slides the side to move may make."""
        if self.state is not GameState.PLAYING:
            return []
        return [m for m in self._pseudo_board_moves(self.to_move) if self._is_legal(m)]

    def apply_move(self, move: Move | BoardMove, promotion: PieceType | None = None) -> None:
        if self.state is not GameState.PLAYING:
            raise RuntimeError('game is over')
        if isinstance(move, Move) and move.kind is MoveKind.PROMOTION:
            if promotion not in PROMOTABLE:
                raise ValueError(f'invalid promotion: {promotion!r}')
        record = self._do_apply(move, promotion)
        record.to_move_before = self.to_move
        self.history.append(record)
        self.to_move = self.to_move.other
        self._update_state()

    def undo_move(self) -> bool:
        if not self.history:
            return False
        record = self.history.pop()
        self._do_undo(record)
        self.to_move = record.to_move_before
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

    def _step(self, pos: Pos, dr: int, df: int) -> list[Pos]:
        layer, rank, file = pos
        r, f = rank + dr, file + df
        return [(z, r, f) for z in (layer, layer + 1, layer - 1) if (z, r, f) in self.squares]

    def _slide(self, piece: Piece, dr: int, df: int, out: set[Pos]) -> None:
        frontier = {piece.pos}
        seen = set()
        while frontier:
            nxt = set()
            for pos in frontier:
                for q in self._step(pos, dr, df):
                    if q in seen:
                        continue
                    seen.add(q)
                    occ = self.grid.get(q)
                    if occ is None:
                        out.add(q)
                        nxt.add(q)
                    elif occ.color is not piece.color:
                        out.add(q)
            frontier = nxt

    def _vertical(self, piece: Piece, out: set[Pos], limit: int = 99) -> None:
        layer, rank, file = piece.pos
        for sz in (1, -1):
            z = layer
            for _ in range(limit):
                z += sz
                q = (z, rank, file)
                if q not in self.squares:
                    break
                occ = self.grid.get(q)
                if occ is None:
                    out.add(q)
                elif occ.color is not piece.color:
                    out.add(q)
                    break
                else:
                    break

    def _reach(self, piece: Piece) -> set[Pos]:
        """Squares a non-pawn piece may move to / capture on (ignoring check)."""
        out: set[Pos] = set()
        kind = piece.type
        if kind in (PieceType.ROOK, PieceType.QUEEN):
            for d in _ORTHO:
                self._slide(piece, *d, out)
            self._vertical(piece, out)
        if kind in (PieceType.BISHOP, PieceType.QUEEN):
            for d in _DIAG:
                self._slide(piece, *d, out)
        if kind is PieceType.KING:
            for d in _ORTHO + _DIAG:
                for q in self._step(piece.pos, *d):
                    occ = self.grid.get(q)
                    if occ is None or occ.color is not piece.color:
                        out.add(q)
            self._vertical(piece, out, limit=1)
        if kind is PieceType.KNIGHT:
            for d in _KNIGHT:
                for q in self._step(piece.pos, *d):
                    occ = self.grid.get(q)
                    if occ is None or occ.color is not piece.color:
                        out.add(q)
        return out

    def _pawn_dir(self, piece: Piece) -> int:
        return 1 if piece.color is Color.WHITE else -1

    def _pawn_attacks(self, piece: Piece) -> set[Pos]:
        dr = self._pawn_dir(piece)
        out: set[Pos] = set()
        for df in (-1, 1):
            out.update(self._step(piece.pos, dr, df))
        return out

    def _pawn_moves(self, piece: Piece):
        dr = self._pawn_dir(piece)
        promo = promotion_rank(piece.color)
        targets = [q for q in self._step(piece.pos, dr, 0) if q not in self.grid]
        for df in (-1, 1):
            for q in self._step(piece.pos, dr, df):
                occ = self.grid.get(q)
                if occ is not None and occ.color is not piece.color:
                    targets.append(q)
        for q in targets:
            reaches = q[1] >= promo if piece.color is Color.WHITE else q[1] <= promo
            kind = MoveKind.PROMOTION if reaches else MoveKind.NORMAL
            yield Move(piece, piece.pos, q, kind=kind)

    def _pseudo_moves(self, piece: Piece):
        if piece.type is PieceType.PAWN:
            yield from self._pawn_moves(piece)
        else:
            for q in sorted(self._reach(piece)):
                yield Move(piece, piece.pos, q)

    def _pseudo_board_moves(self, color: Color):
        for name, (_owner, _f0, pins, _z) in ATTACK_BOARDS.items():
            on_board = [self.grid[s] for s in self.board_squares(name) if s in self.grid]
            if len(on_board) > 1 or (on_board and on_board[0].color is not color):
                continue
            here = self.pins[name]
            for to in (here - 1, here + 1):
                if 0 <= to < len(pins):
                    yield BoardMove(name, here, to)

    # -------------------------------------------------------------- legality

    def _is_legal(self, move: Move | BoardMove) -> bool:
        color = self.to_move
        record = self._do_apply(move)
        safe = not self._attacked(self.kings[color].pos, color.other)
        self._do_undo(record)
        return safe

    def _attacked(self, pos: Pos, by: Color) -> bool:
        for piece in self.pieces:
            if piece.color is not by or piece.captured:
                continue
            if piece.type is PieceType.PAWN:
                if pos in self._pawn_attacks(piece):
                    return True
            elif pos in self._reach(piece):
                return True
        return False

    def _has_any_legal_move(self, color: Color) -> bool:
        for piece in self.pieces:
            if piece.color is not color or piece.captured:
                continue
            for move in self._pseudo_moves(piece):
                if self._is_legal(move):
                    return True
        return any(self._is_legal(m) for m in self._pseudo_board_moves(color))

    # ------------------------------------------------------- apply / undo core

    def _shift_board(self, name: str, pin: int) -> None:
        old = self.board_squares(name)
        carried = [self.grid.pop(s) for s in old if s in self.grid]
        delta = ATTACK_BOARDS[name][2][pin] - ATTACK_BOARDS[name][2][self.pins[name]]
        self.pins[name] = pin
        self._refresh_squares()
        for piece in carried:
            layer, rank, file = piece.pos
            piece.pos = (layer, rank + delta, file)
            self.grid[piece.pos] = piece

    def _do_apply(self, move: Move | BoardMove, promotion: PieceType | None = None) -> _Record:
        if isinstance(move, BoardMove):
            self._shift_board(move.board, move.to_pin)
            return _Record(move, None, False, False, Color.WHITE, quiet=True)
        piece = move.piece
        record = _Record(move, None, piece.has_moved, False, Color.WHITE, quiet=True)
        del self.grid[move.frm]
        victim = self.grid.pop(move.to, None)
        if victim is not None:
            victim.captured = True
            record.captured = victim
            record.quiet = False
        if piece.type is PieceType.PAWN:
            record.quiet = False
        piece.pos = move.to
        piece.has_moved = True
        self.grid[move.to] = piece
        if move.kind is MoveKind.PROMOTION and promotion is not None:
            piece.type = promotion
            record.promoted = True
        return record

    def _do_undo(self, record: _Record) -> None:
        move = record.move
        if isinstance(move, BoardMove):
            self._shift_board(move.board, move.frm_pin)
            return
        piece = move.piece
        del self.grid[move.to]
        if record.promoted:
            piece.type = PieceType.PAWN
        piece.pos = move.frm
        piece.has_moved = record.was_moved
        self.grid[move.frm] = piece
        if record.captured is not None:
            victim = record.captured
            victim.captured = False
            self.grid[victim.pos] = victim

    # ---------------------------------------------------------------- state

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
        if len(self.history) >= QUIET_LIMIT and all(r.quiet for r in self.history[-QUIET_LIMIT:]):
            self.state = GameState.DRAW
            self.state_reason = 'no capture or pawn move in 50 moves'
