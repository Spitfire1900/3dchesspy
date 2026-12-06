"""Engine-agnostic game session: selection, click handling, promotion, undo.

This is the click-to-move interaction logic that the desktop app (Ursina) and
the browser build share in spirit: a front-end does the *picking* (which piece
or square is under the cursor, which legal-move marker is hit) and hands the
result to :class:`Controller`, which decides what the click means, updates the
:class:`~chess3d.engine.Game`, plays sound events and returns a plain-data
:meth:`~Controller.snapshot` for the renderer.  No engine or JS imports.
"""

from __future__ import annotations

from chess3d.ai import LEVELS as CPU_LEVELS
from chess3d.ai import Level, snapshot as cpu_snapshot
from chess3d.engine import PROMOTABLE, Color, Game, GameState, Move, MoveKind, Piece, PieceType, Pos
from chess3d.guide import PIECE_GUIDE, wrap
from chess3d.layout import PIECE_NAMES, marker_kind, move_event, status_string
from chess3d.tutorial import FINISHED as TUTORIAL_FINISHED
from chess3d.tutorial import LESSONS as TUTORIAL_LESSONS

#: Which colours the computer plays, in the order the side button cycles them.
SIDE_CHOICES = (
    ('White', (Color.WHITE,)),
    ('Black', (Color.BLACK,)),
    ('Both', (Color.WHITE, Color.BLACK)),
)

EMPTY_CARD_HINT = (
    'New to 3Dc? Click any piece',
    'to see how it moves, then a',
    'glowing square to play.',
)


class _NoSound:
    def play(self, event: str) -> None:
        pass


class Controller:
    def __init__(self, sound=None) -> None:
        self.game = Game()
        self.sound = sound or _NoSound()
        self.selected: Piece | None = None
        self.inspected: Piece | None = None  # enemy piece being looked at (no moves)
        self.selected_moves: dict[Pos, Move] = {}
        self.pending_promotion: Move | None = None
        self.cycle_info: tuple[int, int] | None = None
        self._cycle_stack_ids: tuple[int, ...] = ()
        self.last_move: dict | None = None  # for animation: {'id', 'from', 'to'}
        self._piece_ids = {id(p): i for i, p in enumerate(self.game.pieces)}
        self.epoch = 0  # bumped whenever the set of pieces is replaced
        # Computer opponent (the search itself runs wherever the front-end likes).
        self.cpu_level: Level | None = None  # None = computer off (two humans)
        self.cpu_sides: tuple[Color, ...] = (Color.BLACK,)
        self.cpu_job = 0  # bumped to discard a search that is no longer wanted
        self.cpu_busy = False
        self.cpu_position: Game | None = None  # history-free copy the search works on
        # Tutorial: lesson index while it runs, plus the coach panel's state.
        self.tutorial: int | None = None
        self.tut_wait = False
        self.tut_feedback = ''
        self.tut_ok = False

    def _renumber(self) -> None:
        self._piece_ids = {id(p): i for i, p in enumerate(self.game.pieces)}
        self.epoch += 1

    # ------------------------------------------------------------- lookups
    def piece_id(self, piece: Piece) -> int:
        return self._piece_ids[id(piece)]

    def piece_by_id(self, index: int) -> Piece | None:
        pieces = self.game.pieces
        return pieces[index] if 0 <= index < len(pieces) else None

    # -------------------------------------------------------------- clicks
    def click(
        self,
        piece_id: int | None = None,
        square: Pos | None = None,
        target: Pos | None = None,
        stack: list[int] | None = None,
        same_spot: bool = False,
        through: bool = False,
        front_is_button: bool = False,
    ) -> None:
        """One mouse click.

        ``piece_id``/``square``: the nearest thing under the cursor (None for
        both: empty space).  ``target``: legal destination whose marker is under
        the cursor.  ``stack``: ids of pieces along the line of sight, nearest
        first.  ``same_spot``: the cursor has not moved since the last click.
        ``through``: right-click (always goes through to a marker).
        """
        if self.pending_promotion is not None or self.cpu_busy or self.tut_wait:
            return  # promotion picker, computer's turn, lesson solved: clicks do nothing
        piece = self.piece_by_id(piece_id) if piece_id is not None else None
        if piece is None and square is None:
            if self.selected is not None:
                self.sound.play('deselect')
            self.clear_selection()
            return
        if target is not None and target in self.selected_moves:
            front = piece or (self.game.grid.get(square) if square else None)
            own_front = (
                front is not None
                and front.color is self.game.to_move
                and front is not self.selected
            )
            if through or not own_front:
                self.try_move(target)
                return
        if piece is None and square is not None:
            piece = self.game.grid.get(square)  # a square holding a piece acts as that piece
        if piece is not None:
            if piece.color is self.game.to_move:
                self._select_with_cycling(piece, stack or [], same_spot)
            elif self.selected is not None:
                self.try_move(piece.pos)
            else:
                self.inspect(piece)
            return
        if square is not None:
            self.try_move(square)

    def _select_with_cycling(self, piece: Piece, stack_ids: list[int], same_spot: bool) -> None:
        """Select ``piece``; clicking the same spot again steps to the next of your
        pieces behind it along the line of sight, so occluded pieces stay reachable."""
        stack = [
            p
            for p in (self.piece_by_id(i) for i in dict.fromkeys(stack_ids))
            if p is not None and p.color is self.game.to_move
        ]
        info = None
        if len(stack) > 1 and stack[0] is piece:
            if same_spot and self.selected in stack:
                piece = stack[(stack.index(self.selected) + 1) % len(stack)]
            info = (stack.index(piece) + 1, len(stack))
        self.select(piece)
        self.cycle_info = info

    # ----------------------------------------------------------- selection
    def select(self, piece: Piece) -> None:
        self.clear_selection()
        if self.game.state is not GameState.PLAYING:
            return
        self.selected = piece
        self.sound.play('select')
        self.selected_moves = {move.to: move for move in self.game.legal_moves(piece)}

    def inspect(self, piece: Piece) -> None:
        """Look at a piece that cannot move now (the opponent's): the card shows
        what it is, but no moves are offered."""
        self.clear_selection()
        self.inspected = piece
        self.cycle_info = None

    def clear_selection(self) -> None:
        self.selected = None
        self.inspected = None
        self.selected_moves = {}
        self.cycle_info = None

    def marker_kind(self, target: Pos) -> str:
        assert self.selected is not None
        return marker_kind(self.game, self.selected, target)

    # --------------------------------------------------------------- moves
    def try_move(self, target: Pos) -> None:
        if self.selected is None:
            return
        move = self.selected_moves.get(tuple(target))
        if move is None:
            self.clear_selection()
            self.sound.play('invalid')
            return
        if move.kind is MoveKind.PROMOTION:
            self.pending_promotion = move
            self.sound.play('ui_click')
            return
        self._play_move(move)

    def choose_promotion(self, piece_type: PieceType) -> None:
        if self.pending_promotion is None or piece_type not in PROMOTABLE:
            return
        move, self.pending_promotion = self.pending_promotion, None
        self._play_move(move, promotion=piece_type)

    def _play_move(self, move: Move, promotion: PieceType | None = None) -> None:
        capture = self.game.grid.get(move.to) is not None or move.captured_at is not None
        cross = move.to[0] != move.frm[0]
        self.last_move = {'id': self.piece_id(move.piece), 'from': move.frm, 'to': move.to}
        self.game.apply_move(move, promotion=promotion)
        self.clear_selection()
        self.sound.play(move_event(self.game, move, capture, cross))
        if self.tutorial is not None:
            self._tut_after_move(move)
            return
        self.cpu_maybe_move()

    def undo(self) -> None:
        if self.pending_promotion is not None or self.cpu_busy or self.tutorial is not None:
            return
        # Against the computer, undo takes back the reply and your own move.
        steps = (
            2
            if self.cpu_level
            and len(self.cpu_sides) == 1
            and self.game.to_move not in self.cpu_sides
            else 1
        )
        undone = False
        for _ in range(steps):
            if self.game.history and self.game.undo_move():
                undone = True
        if undone:
            self.last_move = None
            self.clear_selection()
            self.sound.play('undo')
            self.cpu_maybe_move()

    def new_game(self) -> None:
        self.tutorial = None
        self.tut_wait = False
        self.pending_promotion = None
        self.cpu_cancel()
        self.game.reset()
        self._renumber()
        self.last_move = None
        self.clear_selection()
        self.sound.play('new_game')

    # ------------------------------------------------------------ computer
    def cycle_cpu_level(self) -> None:
        """Off -> level 1 .. 8 -> Off."""
        options = (None, *CPU_LEVELS)
        self.cpu_level = options[(options.index(self.cpu_level) + 1) % len(options)]
        self._cpu_changed()

    def cycle_cpu_side(self) -> None:
        sides = [value for _, value in SIDE_CHOICES]
        self.cpu_sides = sides[(sides.index(self.cpu_sides) + 1) % len(sides)]
        self._cpu_changed()

    def _cpu_changed(self) -> None:
        self.sound.play('ui_click')
        self.cpu_cancel()
        self.cpu_maybe_move()

    def cpu_cancel(self) -> None:
        self.cpu_job += 1
        self.cpu_busy = False
        self.cpu_position = None

    def cpu_maybe_move(self) -> None:
        """When it is the computer's turn, ask the front-end to start a search
        (``cpu_busy`` / ``cpu_position`` / ``cpu_job`` describe the request)."""
        game = self.game
        if (
            self.cpu_level is None
            or self.tutorial is not None
            or self.cpu_busy
            or game.state is not GameState.PLAYING
            or game.to_move not in self.cpu_sides
        ):
            return
        self.clear_selection()
        self.cpu_job += 1  # every search gets its own number
        self.cpu_busy = True
        self.cpu_position = cpu_snapshot(game)

    def cpu_finish(self, job: int, choice: tuple | None) -> None:
        """Apply the search result (``(from, to, promotion type or None)``)."""
        if job != self.cpu_job or not self.cpu_busy:
            return  # a stale search: the game moved on
        self.cpu_busy = False
        self.cpu_position = None
        if choice is None:
            return
        frm, to, promo = choice
        piece = self.game.grid.get(frm)
        move = self.game.find_move(piece, to) if piece is not None else None
        if move is not None:
            self._play_move(move, promotion=promo)

    # ------------------------------------------------------------ tutorial
    def tut_start(self) -> None:
        self.cpu_cancel()
        self.pending_promotion = None
        self.tut_load(0)

    def tut_load(self, index: int) -> None:
        self.tutorial = index
        self.tut_wait = False
        TUTORIAL_LESSONS[index].setup(self.game)
        self._renumber()
        self.last_move = None
        self.clear_selection()
        self.tut_feedback = ''
        self.tut_ok = False

    def tut_next(self) -> None:
        if self.tutorial is None:
            return
        if self.tutorial + 1 < len(TUTORIAL_LESSONS):
            self.tut_load(self.tutorial + 1)
        else:
            self.new_game()

    def tut_exit(self) -> None:
        if self.tutorial is not None:
            self.new_game()

    def _tut_after_move(self, move: Move) -> None:
        """Judge a move made during the tutorial (called after it was applied)."""
        lesson = TUTORIAL_LESSONS[self.tutorial]
        if lesson.goal(self.game, move):
            self.tut_wait = True
            self.tut_feedback = lesson.done
            self.tut_ok = True
            return
        self.game.undo_move()  # wrong answer: put it back and let them retry
        self.last_move = None
        self.tut_feedback = lesson.retry
        self.tut_ok = False

    def tutorial_state(self) -> dict | None:
        if self.tutorial is None:
            return None
        lesson = TUTORIAL_LESSONS[self.tutorial]
        last = self.tutorial + 1 >= len(TUTORIAL_LESSONS)
        finished = self.tut_wait and last
        return {
            'title': 'Tutorial complete' if finished else lesson.title,
            'progress': f'Lesson {self.tutorial + 1} of {len(TUTORIAL_LESSONS)}',
            'body': list(TUTORIAL_FINISHED if finished else lesson.text),
            'feedback': self.tut_feedback,
            'ok': self.tut_ok,
            'solved': self.tut_wait,
            'next_label': 'Finish' if last else 'Next',
        }

    def status(self) -> str:
        game = self.game
        if game.state is GameState.PLAYING:
            side = 'White' if game.to_move is Color.WHITE else 'Black'
            if self.tutorial is not None:
                return f'Tutorial {self.tutorial + 1}/{len(TUTORIAL_LESSONS)}'
            if self.cpu_busy:
                return f'{side} (computer) is thinking...'
        return status_string(game)

    # ------------------------------------------------------------ snapshot
    def card(self) -> dict:
        piece = self.selected or self.inspected
        if piece is None:
            return {'empty': True, 'role': '\n'.join(EMPTY_CARD_HINT), 'more': 'Open help guide'}
        lesson = PIECE_GUIDE[piece.type]
        white = piece.color is Color.WHITE
        owner = 'White' if white else 'Black'
        hint = ''
        if self.cycle_info is not None:
            index, total = self.cycle_info
            hint = f'Click again: next piece behind ({index}/{total})'
        return {
            'empty': False,
            'title': PIECE_NAMES[piece.type],
            'side': f'{owner} piece' + (' (not your turn)' if piece is self.inspected else ''),
            'white': white,
            'type': piece.type.value,
            'hint': hint,
            'role': wrap((lesson.role,), 34),
            'glance': list(lesson.glance),
            'reach': f'Boards: {lesson.reach}',
            'more': f'Learn more: {lesson.name}',
        }

    def snapshot(self) -> dict:
        game = self.game
        over = game.state is not GameState.PLAYING
        check_square = None
        if not over and game.in_check:
            king = game.kings[game.to_move]
            if not king.captured:
                check_square = list(king.pos)
        selected = self.selected or self.inspected
        return {
            'pieces': [
                {
                    'id': i,
                    'type': p.type.value,
                    'color': p.color.value,
                    'pos': list(p.pos),
                    'captured': p.captured,
                }
                for i, p in enumerate(game.pieces)
            ],
            'status': self.status(),
            'over': over,
            'check': not over and game.in_check,
            'to_move': game.to_move.value,
            'check_square': check_square,
            'selected': self.piece_id(selected) if selected is not None else None,
            'inspecting': self.selected is None and self.inspected is not None,
            'targets': [{'pos': list(t), 'kind': self.marker_kind(t)} for t in self.selected_moves]
            if self.selected is not None
            else [],
            'promotion': self.pending_promotion is not None,
            'promotables': [p.value for p in PROMOTABLE],
            'card': self.card(),
            'last_move': (
                {
                    'id': self.last_move['id'],
                    'from': list(self.last_move['from']),
                    'to': list(self.last_move['to']),
                }
                if self.last_move
                else None
            ),
            'can_undo': bool(game.history) and not self.cpu_busy and self.tutorial is None,
            'epoch': self.epoch,
            'cpu': {
                'level': self.cpu_level.name if self.cpu_level else None,
                'label': f'CPU Lv {self.cpu_level.name}' if self.cpu_level else 'CPU Off',
                'side_label': 'As '
                + next(n for n, v in SIDE_CHOICES if v == self.cpu_sides),
                'busy': self.cpu_busy,
                'job': self.cpu_job,
            },
            'tutorial': self.tutorial_state(),
        }
