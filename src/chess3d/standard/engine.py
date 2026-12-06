"""Pure rules engine for standard (FIDE) chess; no UI dependencies.

The :class:`Game` deliberately mirrors the public API of the 3Dc engine
(:class:`chess3d.engine.Game`) so the computer opponent (:mod:`chess3d.ai`) and
the Ursina front-end can drive either one.  Squares are still addressed as
``(level, rank, file)`` triples, with ``level`` always ``0`` (one board): rank 0
is White's back rank, file 0 the a-file, so ``a1 == (0, 0, 0)``.

Implemented rules: all piece moves, castling (both sides, with the usual
"not out of / through / into check" conditions), en passant, promotion (queen,
rook, bishop, knight), check, checkmate and stalemate, plus the automatic draws
by insufficient material, the fifty-move rule (100 half-moves without a pawn
move or capture) and threefold repetition.
"""

from __future__ import annotations

from chess3d.engine import Color, GameState, Move, MoveKind, Piece, PieceType, Pos

RANKS = 8
FILES = 8

#: Pieces a pawn may promote to.
PROMOTABLE = (
    PieceType.QUEEN,
    PieceType.ROOK,
    PieceType.BISHOP,
    PieceType.KNIGHT,
)

_FEN_TYPES = {
    'k': PieceType.KING,
    'q': PieceType.QUEEN,
    'r': PieceType.ROOK,
    'b': PieceType.BISHOP,
    'n': PieceType.KNIGHT,
    'p': PieceType.PAWN,
}
_FEN_LETTERS = {t: c for c, t in _FEN_TYPES.items()}
_SAN_LETTERS = {
    PieceType.KING: 'K',
    PieceType.QUEEN: 'Q',
    PieceType.ROOK: 'R',
    PieceType.BISHOP: 'B',
    PieceType.KNIGHT: 'N',
}

START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

_KNIGHT_STEPS = ((1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1))
_ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
_DIAG = ((1, 1), (1, -1), (-1, 1), (-1, -1))
_KING_STEPS = _ORTHO + _DIAG
_RAYS = {
    PieceType.ROOK: _ORTHO,
    PieceType.BISHOP: _DIAG,
    PieceType.QUEEN: _KING_STEPS,
}


def square_name(pos: Pos) -> str:
    """``(0, 0, 0)`` -> ``'a1'``."""
    return 'abcdefgh'[pos[2]] + str(pos[1] + 1)


def parse_square(name: str) -> Pos:
    """``'e4'`` -> ``(0, 3, 4)``."""
    return (0, int(name[1]) - 1, 'abcdefgh'.index(name[0]))


class _Record:
    """Bookkeeping required to undo one applied move."""

    __slots__ = (
        'move',
        'captured',
        'was_moved',
        'rook_was_moved',
        'promoted_to',
        'last_double_before',
        'to_move_before',
        'clock_before',
        'key',
    )


class Game:
    """Full game state plus move generation, legality and undo."""

    def __init__(self) -> None:
        self.reset()

    # ------------------------------------------------------------------ setup

    def reset(self) -> None:
        """Set up the 32 pieces in the standard starting position."""
        self.set_fen(START_FEN)

    def set_fen(self, fen: str) -> None:
        """Load a position from FEN (castling rights and en passant included)."""
        fields = fen.split()
        placement, side, castling, ep = fields[:4]
        self.grid: dict[Pos, Piece] = {}
        self.pieces: list[Piece] = []
        self.kings: dict[Color, Piece] = {}
        self.history: list[_Record] = []
        self.state = GameState.PLAYING
        self.state_reason = ''
        self.halfmove_clock = int(fields[4]) if len(fields) > 4 else 0
        self.fullmove = int(fields[5]) if len(fields) > 5 else 1
        for rank_index, row in enumerate(placement.split('/')):
            rank, file = 7 - rank_index, 0
            for ch in row:
                if ch.isdigit():
                    file += int(ch)
                    continue
                color = Color.WHITE if ch.isupper() else Color.BLACK
                self._add(_FEN_TYPES[ch.lower()], color, (0, rank, file))
                file += 1
        for piece in self.pieces:  # castling rights live in the has_moved flags
            rank = 0 if piece.color is Color.WHITE else 7
            if piece.type is PieceType.PAWN:
                piece.has_moved = piece.pos[1] != (1 if piece.color is Color.WHITE else 6)
            elif piece.type is PieceType.KING:
                right = 'KQ' if piece.color is Color.WHITE else 'kq'
                piece.has_moved = piece.pos != (0, rank, 4) or not any(c in castling for c in right)
            elif piece.type is PieceType.ROOK:
                letter = {0: 'Q', 7: 'K'}.get(piece.pos[2], '')
                if piece.color is Color.BLACK:
                    letter = letter.lower()
                piece.has_moved = piece.pos[1] != rank or not letter or letter not in castling
        self.to_move = Color.WHITE if side == 'w' else Color.BLACK
        self.last_double: Pos | None = None
        if ep != '-':
            target = parse_square(ep)
            self.last_double = (
                0,
                target[1] + (-1 if self.to_move is Color.WHITE else 1),
                target[2],
            )
        self.in_check = self.in_check_color(self.to_move)
        self._key_counts: dict = {}
        self._count_key(self._position_key(), 1)

    def to_fen(self) -> str:
        rows = []
        for rank in range(7, -1, -1):
            row, empty = '', 0
            for file in range(8):
                piece = self.grid.get((0, rank, file))
                if piece is None:
                    empty += 1
                    continue
                row += str(empty) if empty else ''
                empty = 0
                letter = _FEN_LETTERS[piece.type]
                row += letter.upper() if piece.color is Color.WHITE else letter
            rows.append(row + (str(empty) if empty else ''))
        wk, wq, bk, bq = self._castle_rights()
        castling = (
            ('K' if wk else '') + ('Q' if wq else '') + ('k' if bk else '') + ('q' if bq else '')
        )
        ep = self._ep_square()
        return ' '.join(
            (
                '/'.join(rows),
                'w' if self.to_move is Color.WHITE else 'b',
                castling or '-',
                square_name(ep) if ep else '-',
                str(self.halfmove_clock),
                str(self.fullmove + len(self.history) // 2),
            )
        )

    def _add(self, type_: PieceType, color: Color, pos: Pos) -> Piece:
        piece = Piece(type_, color, pos)
        self.pieces.append(piece)
        self.grid[pos] = piece
        if type_ is PieceType.KING:
            self.kings[color] = piece
        return piece

    # ----------------------------------------------------------- public moves

    def legal_moves(self, piece: Piece) -> list[Move]:
        """All fully legal moves for ``piece`` in the current position."""
        if self.state is not GameState.PLAYING:
            return []
        if piece.captured or piece.color is not self.to_move:
            return []
        return [move for move in self._pseudo_moves(piece) if self._is_legal(move)]

    def all_legal_moves(self) -> list[Move]:
        """Every legal move for the side to move (promotions appear once each)."""
        if self.state is not GameState.PLAYING:
            return []
        out: list[Move] = []
        for piece in list(self.pieces):
            if piece.color is self.to_move and not piece.captured:
                out.extend(m for m in self._pseudo_moves(piece) if self._is_legal(m))
        return out

    def find_move(self, piece: Piece, to: Pos) -> Move | None:
        """The legal move of ``piece`` to square ``to``, if any."""
        for move in self.legal_moves(piece):
            if move.to == to:
                return move
        return None

    def apply_move(self, move: Move, promotion: PieceType | None = None) -> None:
        """Play ``move`` (supplying the promotion type for promotion moves)."""
        if self.state is not GameState.PLAYING:
            raise RuntimeError('game is over')
        if move.kind is MoveKind.PROMOTION and promotion not in PROMOTABLE:
            raise ValueError(f'invalid promotion: {promotion!r}')
        self._push(move, promotion)
        self._update_state()

    def undo_move(self) -> bool:
        """Take back the last move.  Returns False when there is none."""
        if not self.history:
            return False
        self._pop()
        self.state = GameState.PLAYING
        self.state_reason = ''
        self.in_check = self.in_check_color(self.to_move)
        return True

    def in_check_color(self, color: Color) -> bool:
        """Is ``color``'s king currently attacked?"""
        king = self.kings.get(color)
        if king is None or king.captured:
            return False
        return self._attacked(king.pos, color.other)

    def perft(self, depth: int) -> int:
        """Count leaf nodes of the legal-move tree (move-generator test aid)."""
        if depth == 0:
            return 1
        total = 0
        for piece in list(self.pieces):
            if piece.color is not self.to_move or piece.captured:
                continue
            for move in self._pseudo_moves(piece):
                if not self._is_legal(move):
                    continue
                promos = PROMOTABLE if move.kind is MoveKind.PROMOTION else (None,)
                if depth == 1:
                    total += len(promos)
                    continue
                for promo in promos:
                    self._push(move, promo, track=False)
                    total += self.perft(depth - 1)
                    self._pop(track=False)
        return total

    # -------------------------------------------------------------- notation

    def san(self, move: Move, promotion: PieceType | None = None) -> str:
        """Standard algebraic notation for a legal ``move`` of the current position."""
        piece = move.piece
        if move.kind is MoveKind.CASTLE:
            text = 'O-O' if move.to[2] == 6 else 'O-O-O'
        else:
            capture = move.to in self.grid or move.kind is MoveKind.EN_PASSANT
            dest = square_name(move.to)
            if piece.type is PieceType.PAWN:
                text = (square_name(move.frm)[0] + 'x' if capture else '') + dest
                if move.kind is MoveKind.PROMOTION:
                    text += '=' + _SAN_LETTERS.get(promotion or PieceType.QUEEN, 'Q')
            else:
                rivals = [
                    p
                    for p in self.pieces
                    if p is not piece
                    and p.type is piece.type
                    and p.color is piece.color
                    and not p.captured
                    and any(m.to == move.to for m in self.legal_moves(p))
                ]
                where = ''
                if rivals:
                    name = square_name(move.frm)
                    if all(r.pos[2] != move.frm[2] for r in rivals):
                        where = name[0]
                    elif all(r.pos[1] != move.frm[1] for r in rivals):
                        where = name[1]
                    else:
                        where = name
                text = _SAN_LETTERS[piece.type] + where + ('x' if capture else '') + dest
        self.apply_move(move, promotion if move.kind is MoveKind.PROMOTION else None)
        if self.state is GameState.WHITE_WINS or self.state is GameState.BLACK_WINS:
            text += '#'
        elif self.in_check:
            text += '+'
        self.undo_move()
        return text

    def san_history(self) -> list[str]:
        """SAN of every move played so far (replayed on a scratch game)."""
        scratch = Game()
        scratch.set_fen(self._start_fen())
        out = []
        for record in self.history:
            piece = scratch.grid[record.move.frm]
            move = scratch.find_move(piece, record.move.to)
            out.append(scratch.san(move, record.promoted_to))
            scratch.apply_move(move, record.promoted_to)
        return out

    def _start_fen(self) -> str:
        return START_FEN  # this front-end only plays from the standard start

    # --------------------------------------------------------- move structure

    def _pseudo_moves(self, piece: Piece):
        """All geometrically valid moves ignoring king safety."""
        kind = piece.type
        grid = self.grid
        _, rank, file = piece.pos
        if kind is PieceType.PAWN:
            yield from self._pawn_moves(piece)
            return
        if kind is PieceType.KNIGHT or kind is PieceType.KING:
            steps = _KNIGHT_STEPS if kind is PieceType.KNIGHT else _KING_STEPS
            for dr, df in steps:
                r, f = rank + dr, file + df
                if 0 <= r < 8 and 0 <= f < 8:
                    occupant = grid.get((0, r, f))
                    if occupant is None or occupant.color is not piece.color:
                        yield Move(piece, piece.pos, (0, r, f))
            if kind is PieceType.KING:
                yield from self._castle_moves(piece)
            return
        for dr, df in _RAYS[kind]:
            r, f = rank + dr, file + df
            while 0 <= r < 8 and 0 <= f < 8:
                occupant = grid.get((0, r, f))
                if occupant is None:
                    yield Move(piece, piece.pos, (0, r, f))
                else:
                    if occupant.color is not piece.color:
                        yield Move(piece, piece.pos, (0, r, f))
                    break
                r += dr
                f += df

    def _pawn_moves(self, piece: Piece):
        _, rank, file = piece.pos
        grid = self.grid
        dr = 1 if piece.color is Color.WHITE else -1
        last_rank = 7 if piece.color is Color.WHITE else 0
        r = rank + dr
        if not 0 <= r < 8:
            return
        one = (0, r, file)
        if one not in grid:
            kind = MoveKind.PROMOTION if r == last_rank else MoveKind.NORMAL
            yield Move(piece, piece.pos, one, kind=kind)
            if not piece.has_moved:
                two = (0, rank + 2 * dr, file)
                if two not in grid:
                    yield Move(piece, piece.pos, two)
        for df in (-1, 1):
            f = file + df
            if not 0 <= f < 8:
                continue
            to = (0, r, f)
            occupant = grid.get(to)
            if occupant is not None:
                if occupant.color is not piece.color:
                    kind = MoveKind.PROMOTION if r == last_rank else MoveKind.NORMAL
                    yield Move(piece, piece.pos, to, kind=kind)
            elif self.last_double == (0, rank, f):
                victim = grid.get((0, rank, f))
                if (
                    victim is not None
                    and victim.type is PieceType.PAWN
                    and victim.color is not piece.color
                ):
                    yield Move(
                        piece,
                        piece.pos,
                        to,
                        kind=MoveKind.EN_PASSANT,
                        captured_at=(0, rank, f),
                    )

    def _castle_moves(self, king: Piece):
        """Castling: the king slides two files toward an unmoved rook."""
        rank = 0 if king.color is Color.WHITE else 7
        if king.has_moved or king.pos != (0, rank, 4):
            return
        enemy = king.color.other
        if self._attacked(king.pos, enemy):
            return
        for rook_file, king_to, rook_to, between in (
            (7, 6, 5, (5, 6)),
            (0, 2, 3, (1, 2, 3)),
        ):
            rook = self.grid.get((0, rank, rook_file))
            if rook is None or rook.type is not PieceType.ROOK or rook.color is not king.color:
                continue
            if rook.has_moved or any((0, rank, f) in self.grid for f in between):
                continue
            if self._attacked((0, rank, rook_to), enemy) or self._attacked(
                (0, rank, king_to), enemy
            ):
                continue
            yield Move(
                king,
                king.pos,
                (0, rank, king_to),
                kind=MoveKind.CASTLE,
                rook_from=(0, rank, rook_file),
                rook_to=(0, rank, rook_to),
            )

    # -------------------------------------------------------------- legality

    def _is_legal(self, move: Move) -> bool:
        """Does ``move`` leave the mover's own king safe?"""
        record = self._do_apply(move)
        color = move.piece.color
        safe = not self._attacked(self.kings[color].pos, color.other)
        self._do_undo(move, record)
        return safe

    def _attacked(self, pos: Pos, by: Color) -> bool:
        """Is ``pos`` attacked by any piece of colour ``by``?  (Scans outward.)"""
        grid = self.grid
        _, rank, file = pos
        # pawns attack one rank forward, so look one rank back toward their home
        pr = rank - 1 if by is Color.WHITE else rank + 1
        if 0 <= pr < 8:
            for df in (-1, 1):
                p = grid.get((0, pr, file + df))
                if p is not None and p.color is by and p.type is PieceType.PAWN:
                    return True
        for dr, df in _KNIGHT_STEPS:
            p = grid.get((0, rank + dr, file + df))
            if p is not None and p.color is by and p.type is PieceType.KNIGHT:
                return True
        for dr, df in _KING_STEPS:
            p = grid.get((0, rank + dr, file + df))
            if p is not None and p.color is by and p.type is PieceType.KING:
                return True
        for rays, slider in ((_ORTHO, PieceType.ROOK), (_DIAG, PieceType.BISHOP)):
            for dr, df in rays:
                r, f = rank + dr, file + df
                while 0 <= r < 8 and 0 <= f < 8:
                    p = grid.get((0, r, f))
                    if p is not None:
                        if p.color is by and (p.type is slider or p.type is PieceType.QUEEN):
                            return True
                        break
                    r += dr
                    f += df
        return False

    def _has_any_legal_move(self, color: Color) -> bool:
        for piece in self.pieces:
            if piece.color is not color or piece.captured:
                continue
            for move in self._pseudo_moves(piece):
                if self._is_legal(move):
                    return True
        return False

    # ------------------------------------------------------- apply / undo core

    def _do_apply(self, move: Move, promotion: PieceType | None = None) -> _Record:
        record = _Record()
        record.move = move
        record.captured = None
        record.was_moved = move.piece.has_moved
        record.rook_was_moved = None
        record.promoted_to = None
        del self.grid[move.frm]
        if move.kind is MoveKind.EN_PASSANT:
            victim = self.grid.pop(move.captured_at)
            victim.captured = True
            record.captured = victim
        else:
            victim = self.grid.pop(move.to, None)
            if victim is not None:
                victim.captured = True
                record.captured = victim
        if move.kind is MoveKind.CASTLE:
            rook = self.grid.pop(move.rook_from)
            record.rook_was_moved = rook.has_moved
            self.grid[move.rook_to] = rook
            rook.pos = move.rook_to
            rook.has_moved = True
        move.piece.pos = move.to
        move.piece.has_moved = True
        self.grid[move.to] = move.piece
        if move.kind is MoveKind.PROMOTION and promotion is not None:
            move.piece.type = promotion
            record.promoted_to = promotion
        return record

    def _do_undo(self, move: Move, record: _Record) -> None:
        del self.grid[move.to]
        piece = move.piece
        if record.promoted_to is not None:
            piece.type = PieceType.PAWN
        piece.pos = move.frm
        piece.has_moved = record.was_moved
        self.grid[move.frm] = piece
        if move.kind is MoveKind.CASTLE:
            rook = self.grid.pop(move.rook_to)
            self.grid[move.rook_from] = rook
            rook.pos = move.rook_from
            rook.has_moved = record.rook_was_moved
        if record.captured is not None:
            victim = record.captured
            victim.captured = False
            self.grid[victim.pos] = victim

    def _push(self, move: Move, promotion: PieceType | None = None, track: bool = True) -> None:
        record = self._do_apply(move, promotion)
        record.last_double_before = self.last_double
        record.to_move_before = self.to_move
        record.clock_before = self.halfmove_clock
        record.key = None
        self.history.append(record)
        if move.piece.type is PieceType.PAWN or record.captured is not None or record.promoted_to:
            self.halfmove_clock = 0
        else:
            self.halfmove_clock += 1
        if move.kind is MoveKind.NORMAL and self._is_pawn_double(move):
            self.last_double = move.to
        else:
            self.last_double = None
        self.to_move = self.to_move.other
        if track:
            record.key = self._position_key()
            self._count_key(record.key, 1)

    @staticmethod
    def _is_pawn_double(move: Move) -> bool:
        return move.piece.type is PieceType.PAWN and abs(move.to[1] - move.frm[1]) == 2

    def _pop(self, track: bool = True) -> None:
        record = self.history.pop()
        if track and record.key is not None:
            self._count_key(record.key, -1)
        self._do_undo(record.move, record)
        self.to_move = record.to_move_before
        self.last_double = record.last_double_before
        self.halfmove_clock = record.clock_before

    # ------------------------------------------------------------ repetition

    def _castle_rights(self) -> tuple[bool, bool, bool, bool]:
        out = []
        for color, rank in ((Color.WHITE, 0), (Color.BLACK, 7)):
            king = self.grid.get((0, rank, 4))
            ok = king is not None and king.type is PieceType.KING and king.color is color
            ok = ok and not king.has_moved
            for file in (7, 0):
                rook = self.grid.get((0, rank, file))
                out.append(
                    bool(
                        ok
                        and rook is not None
                        and rook.type is PieceType.ROOK
                        and rook.color is color
                        and not rook.has_moved
                    )
                )
        return out[0], out[1], out[2], out[3]

    def _ep_square(self) -> Pos | None:
        """The en-passant target square, only if a legal capture onto it exists."""
        if self.last_double is None:
            return None
        _, rank, file = self.last_double
        for df in (-1, 1):
            pawn = self.grid.get((0, rank, file + df))
            if pawn is not None and pawn.type is PieceType.PAWN and pawn.color is self.to_move:
                for move in self._pawn_moves(pawn):
                    if move.kind is MoveKind.EN_PASSANT and self._is_legal(move):
                        behind = rank - 1 if self.to_move is Color.BLACK else rank + 1
                        return (0, behind, file)
        return None

    def _position_key(self):
        placement = frozenset((p.pos, p.type, p.color) for p in self.grid.values())
        return (placement, self.to_move, self._castle_rights(), self._ep_square())

    def _count_key(self, key, delta: int) -> None:
        n = self._key_counts.get(key, 0) + delta
        if n:
            self._key_counts[key] = n
        else:
            self._key_counts.pop(key, None)

    # ---------------------------------------------------------------- state

    def _insufficient_material(self) -> bool:
        others = [p for p in self.grid.values() if p.type is not PieceType.KING]
        if not others:
            return True
        if any(p.type not in (PieceType.BISHOP, PieceType.KNIGHT) for p in others):
            return False
        if len(others) == 1:
            return True
        if all(p.type is PieceType.BISHOP for p in others):
            return len({(p.pos[1] + p.pos[2]) % 2 for p in others}) == 1
        return False

    def _update_state(self) -> None:
        self.in_check = self.in_check_color(self.to_move)
        if not self._has_any_legal_move(self.to_move):
            if self.in_check:
                winner = self.to_move.other
                self.state = GameState.WHITE_WINS if winner is Color.WHITE else GameState.BLACK_WINS
                self.state_reason = 'checkmate'
            else:
                self._draw('stalemate')
        elif self._insufficient_material():
            self._draw('insufficient material')
        elif self.halfmove_clock >= 100:
            self._draw('fifty-move rule')
        elif self._key_counts.get(self._position_key(), 0) >= 3:
            self._draw('threefold repetition')

    def _draw(self, reason: str) -> None:
        self.state = GameState.DRAW
        self.state_reason = reason
