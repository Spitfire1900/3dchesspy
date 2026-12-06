"""Standard Chess mode: one 8x8 board, 32 pieces, full FIDE rules.

Entry-point contract (for the home screen and ``python -m chess3d --mode standard``)
-----------------------------------------------------------------------------------

``launch_standard(app=None, *, host_module=None, on_exit=None) -> StandardChess3D``

* ``app`` -- the running :class:`ursina.Ursina` instance.  Pass ``None`` to
  create one (stand-alone launch); the caller then calls ``mode.run()``.
* ``host_module`` -- the module Ursina polls for ``update``/``input`` (default
  ``sys.modules['__main__']``).  The mode installs its own handlers there and
  puts back whatever was there before when it stops.
* ``on_exit`` -- optional zero-argument callback.  When given, Esc on the bare
  board and the Menu button stop the mode and then call it (so the home screen
  can rebuild itself); without it those actions quit the application.

The call builds the whole scene and HUD immediately, so the mode is *running*
when it returns.  ``mode.stop()`` tears it down cleanly and is idempotent: it
cancels any CPU search, stops the ambient music, restores the host hooks and the
camera, and destroys every Ursina entity created since the mode was launched
(entities that existed beforehand, e.g. the home screen's, are left alone).
Only one mode should be running at a time.

Rules live in :mod:`chess3d.standard.engine` (no UI imports).  The HUD, sounds,
CPU opponent (:mod:`chess3d.ai` works on either engine), click-to-move, undo,
promotion picker, orbit camera and R-reset are shared with the 3Dc front-end:
:class:`StandardChess3D` subclasses :class:`chess3d.app.Chess3D` and only
overrides what differs between the games.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from ursina import Text, Ursina, Vec2, Vec3, camera, scene, window

from chess3d.app import (
    BRASS_TEXT,
    CAPTURE_MARKER,
    CHECK_SQUARE,
    MOVE_MARKER,
    SELECT_HALO,
    TEXT_DIM,
    TEXT_MAIN,
    Chess3D,
)
from chess3d.engine import Move, PieceType
from chess3d.shaders import set_camera_position
from chess3d.standard.engine import PROMOTABLE, Game
from chess3d.standard.guide import HELP_SECTIONS, PIECE_GUIDE, PIECE_ORDER

__all__ = ['StandardChess3D', 'launch_standard']

MOVE_ROWS = 24  # full-move rows shown in the move list


class StandardChess3D(Chess3D):
    """The 3Dc front-end re-skinned for a single standard board."""

    HOME_SCREEN = False
    TITLE = 'PROMENADE // DEEP SPACE 9  STANDARD CHESS'
    TITLE_TEXT = 'PROMENADE  //  DEEP SPACE 9  ·  STANDARD CHESS'
    HELP_TITLE = 'Standard Chess - Help'
    CARD_INTRO = ('Click any piece to see how', 'it moves, then a glowing', 'square to play.')
    LEVELS = (0,)
    FRAME_COLOR = 2  # latinum-gold inlay
    PROMOTION_CHOICES = PROMOTABLE
    HELP_SECTIONS = HELP_SECTIONS
    PIECE_GUIDE = PIECE_GUIDE
    PIECE_ORDER = PIECE_ORDER
    CAM_CENTER = Vec3(0.0, 0.8, 0.0)
    CAM_YAW = 214.0
    CAM_PITCH = 38.0
    CAM_DIST = 36.0
    MIN_DIST = 20.0
    MAX_DIST = 64.0
    HORIZONTAL_FOV = 29.6
    VERTICAL_FOV = 16.5
    LEGEND_ENTRIES = (
        (SELECT_HALO, 'Selected piece'),
        (MOVE_MARKER, 'Valid move'),
        (CAPTURE_MARKER, 'Capture'),
        (CHECK_SQUARE, 'King in check'),
    )
    SETTINGS_ROWS = tuple(row for row in Chess3D.SETTINGS_ROWS if row[0] != 'guides')

    def __init__(
        self,
        host_module=None,
        app: Ursina | None = None,
        on_exit: Callable[[], None] | None = None,
    ) -> None:
        self.host_module = host_module or sys.modules['__main__']
        self.on_exit = on_exit
        self._stopped = False
        self._san: list[str] = []
        self._saved_hooks = {
            name: getattr(self.host_module, name, None) for name in ('update', 'input')
        }
        if app is None:
            app = Ursina(
                title=self.TITLE,
                borderless=False,
                fullscreen=False,
                development_mode=False,
                vsync=True,
            )
        # Everything created from here on belongs to the mode and is destroyed by stop().
        self._baseline = set(scene.entities)
        self._saved_camera = (
            Vec3(camera.position),
            Vec3(camera.rotation),
            camera.fov,
            window.color,
        )
        super().__init__(self.host_module, app=app)

    # ------------------------------------------------------------ overrides

    def _new_game(self) -> Game:
        return Game()

    def _is_light_square(self, pos) -> bool:
        return (pos[1] + pos[2]) % 2 == 1  # a1 is dark

    def _build_tutorial(self) -> None:
        """No tutorial in this mode (the 3Dc lessons teach the 3D pieces)."""

    def _build_right_bar(self, right: Vec2, divider) -> None:
        if self.on_exit is None:
            bar = self._panel(Vec2(right.x - 0.03 - 0.4 / 2, -0.449), (0.4, 0.056))
            self._bar_button(bar, 'Help', 'help', -0.085, 0.17, self._toggle_help)
            divider(bar, 0.0)
            self._bar_button(bar, 'Quit', 'quit', 0.1, 0.17, self._quit)
            return
        bar = self._panel(Vec2(right.x - 0.03 - 0.5 / 2, -0.449), (0.5, 0.056))
        self._bar_button(bar, 'Help', 'help', -0.155, 0.16, self._toggle_help)
        divider(bar, -0.07)
        self._bar_button(bar, 'Menu', 'refresh', 0.0, 0.14, self._leave)
        divider(bar, 0.08)
        self._bar_button(bar, 'Quit', 'quit', 0.17, 0.14, self._quit)

    def _quit(self) -> None:
        from ursina import application

        application.quit()

    def _leave(self) -> None:
        if self.on_exit is None:
            self._quit()
            return
        callback = self.on_exit
        self.stop()
        callback()

    # The left column holds the move list instead of three minimaps.

    def _build_minimaps(self) -> None:
        w, h = 0.29, 0.70
        x_center = window.top_left.x + 0.03 + w / 2
        panel = self._panel(Vec2(x_center, 0.0), (w, h))
        Text(
            parent=panel,
            text='MOVES',
            origin=(0, 0.5),
            position=(0, h / 2 - 0.018),
            scale=1.0,
            color=BRASS_TEXT,
        )
        self._glyph_rule(panel, 0, h / 2 - 0.058, 0.22)
        top = h / 2 - 0.085
        self.move_cols = []
        for x, align in ((-0.12, -0.5), (-0.065, -0.5), (0.04, -0.5)):
            self.move_cols.append(
                Text(
                    parent=panel,
                    text='',
                    origin=(align, 0.5),
                    position=(x, top),
                    scale=0.72,
                    color=TEXT_MAIN,
                    line_height=1.02,
                )
            )
        self.move_cols[0].color = TEXT_DIM
        self._shown_moves = -1

    def _update_minimaps(self) -> None:
        history = self.game.history
        if len(history) == self._shown_moves:
            return
        self._shown_moves = len(history)
        del self._san[len(history) :]
        if len(self._san) < len(history):  # moves not made through _play_move
            self._san = self.game.san_history()
        rows = (len(self._san) + 1) // 2
        first = max(0, rows - MOVE_ROWS)
        numbers, whites, blacks = [], [], []
        for row in range(first, rows):
            numbers.append(f'{row + 1}.')
            whites.append(self._san[2 * row])
            blacks.append(self._san[2 * row + 1] if 2 * row + 1 < len(self._san) else '')
        for text, lines in zip(self.move_cols, (numbers, whites, blacks), strict=True):
            text.text = '\n'.join(lines)

    def _play_move(self, move: Move, promotion: PieceType | None = None) -> None:
        self._san.append(self.game.san(move, promotion))
        super()._play_move(move, promotion)

    def _on_new_game(self) -> None:
        self._san = []
        self._shown_moves = -1
        super()._on_new_game()

    # --------------------------------------------------------------- teardown

    def stop(self) -> None:
        """Tear the mode down: see the module docstring.  Safe to call twice."""
        if self._stopped:
            return
        self._stopped = True
        self._cpu_cancel()
        try:
            self.ambience.stop()
        except Exception:  # noqa: BLE001 - audio problems must not block teardown
            pass
        for name, handler in self._saved_hooks.items():
            if handler is None:
                if hasattr(self.host_module, name):
                    delattr(self.host_module, name)
            else:
                setattr(self.host_module, name, handler)
        from ursina import destroy

        for entity in list(scene.entities):
            if entity not in self._baseline and entity in scene.entities:
                destroy(entity)
        position, rotation, fov, window_color = self._saved_camera
        camera.position, camera.rotation, camera.fov = position, rotation, fov
        set_camera_position(camera.position)
        window.color = window_color


def launch_standard(
    app: Ursina | None = None,
    *,
    host_module=None,
    on_exit: Callable[[], None] | None = None,
) -> StandardChess3D:
    """Start Standard Chess and return the running mode (see the module docstring)."""
    return StandardChess3D(host_module, app=app, on_exit=on_exit)


def launch_from_home(home_app) -> Callable[[], None]:
    """Home-screen registry entry: run the mode on the home screen's window.

    Returns the teardown callable the home screen invokes before it reopens.
    """
    home_app.ambience.stop()  # the mode brings its own music
    mode = launch_standard(home_app.app, on_exit=home_app.home.show)

    def teardown() -> None:
        mode.stop()
        home_app.ambience.start()

    return teardown
