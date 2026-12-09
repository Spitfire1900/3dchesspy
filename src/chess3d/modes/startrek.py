"""Star Trek Tri-Dimensional Chess game mode (Promenade look).

Entry-point contract (for the home screen and the CLI)
======================================================

``launch_startrek(app=None, on_exit=None) -> StarTrekMode``

* ``app``: the host's :class:`ursina.Ursina` instance (or any object; it is only
  used to ``run()`` when this mode is the program's main loop).  Pass ``None`` to
  have the mode create the Ursina application itself (``python -m chess3d --mode
  startrek``).  When an Ursina app already exists it is reused untouched.
* ``on_exit``: optional zero-argument callable.  When given, Esc and the
  *Menu* button call ``mode.stop()`` then ``on_exit()`` (the home screen shows
  itself again).  When omitted they quit the application.
* Returns a started :class:`StarTrekMode`.  The mode drives itself through a
  private entity (per-frame ``update`` and ``input`` are delivered by Ursina), so
  the host needs no wiring and does not have to forward events.
* ``mode.stop()`` tears everything down: every entity the mode created (scene,
  HUD, pieces, markers) is destroyed, the ambient music is paused, and the window
  colour, camera lens and default font are restored.  Calling it twice is safe.
* ``mode.run()`` starts the Ursina main loop (standalone use only).

The rules live in :mod:`chess3d.startrek.engine` (pure Python, see its docstring
for the rule set and how unclear points are read); this module is the 3D front-end and
reuses the 3Dc front-end (:class:`chess3d.app.Chess3D`) for the HUD, input,
highlights, undo and CPU plumbing.
"""

from __future__ import annotations

import os
import sys
import threading
from math import atan, cos, degrees, radians, sin, tan
from pathlib import Path
from time import monotonic

from ursina import (
    Button,
    Entity,
    Text,
    Vec2,
    Vec3,
    application,
    camera,
    color,
    destroy,
    invoke,
    mouse,
    scene,
    window,
)
from ursina.prefabs.sky import Sky
from ursina.shaders.unlit_shader import unlit_shader

from chess3d import app as base
from chess3d import display
from chess3d.app import (
    CAPTURE_MARKER,
    CHECK_SQUARE,
    FLOOR_Y,
    FRAME_EDGE_RGB,
    FRAME_RGB,
    LEVEL_MARKER,
    MINI_DARK,
    MINI_LIGHT,
    MOVE_MARKER,
    SELECT_CORE,
    SELECT_HALO,
    TEXT_DIM,
    Chess3D,
    _asset,
    _glow,
)
from chess3d.engine import Color, GameState, Move, MoveKind, PieceType
from chess3d.shaders import set_camera_position, studio_shader
from chess3d.startrek.ai import choose_move as cpu_choose_move
from chess3d.startrek.ai import snapshot as cpu_snapshot
from chess3d.startrek.engine import (
    ATTACK_BOARDS,
    MAIN_BOARDS,
    PROMOTABLE,
    BoardMove,
    TriDGame,
    pin_base,
)
from chess3d.startrek.guide import HELP_SECTIONS, PIECE_GUIDE, PIECE_ORDER
from chess3d.startrek.tutorial import FINISHED, LESSONS

GAP = 2.3  # vertical spacing between layers (main boards are two apart)
PIECE_SCALE = 0.8
WINDOW_TITLE = 'PROMENADE // STAR TREK TRI-DIMENSIONAL CHESS'

# Camera: a diagonal view of the six-layer tower, white's end toward the viewer.
CAM_CENTER = Vec3(0.0, 6.5, 0.0)
CAM_YAW = 248.0
CAM_PITCH = 22.0
CAM_DIST = 47.0
MIN_DIST, MAX_DIST = 30.0, 90.0
PITCH_MIN, PITCH_MAX = 8.0, 70.0
HORIZONTAL_FOV = 16.0
VERTICAL_FOV = 21.5

# Per-board inlay tint (stays in the Promenade language): the three main levels
# borrow the 3Dc crimson / teal / gold inlays, the attack boards are silver
# (White) and violet (Black).
BOARD_RGB: dict[str, tuple] = {
    'W': (FRAME_RGB[0], FRAME_EDGE_RGB[0]),
    'N': (FRAME_RGB[1], FRAME_EDGE_RGB[1]),
    'B': (FRAME_RGB[2], FRAME_EDGE_RGB[2]),
    'WQL': ((200, 208, 232), (238, 242, 255)),
    'WKL': ((200, 208, 232), (238, 242, 255)),
    'BQL': ((128, 104, 226), (190, 172, 255)),
    'BKL': ((128, 104, 226), (190, 172, 255)),
}
BOARD_ACCENT = {
    'W': color.rgb32(255, 150, 150),
    'N': color.rgb32(120, 235, 216),
    'B': color.rgb32(255, 210, 110),
}
SQ_TINT = 0.30


def _tint(rgb, k=SQ_TINT):
    return color.rgb32(*(int(255 * (1 - k) + c * k) for c in rgb))


def _center(base: tuple[int, int, int], size: int) -> Vec3:
    """World centre of a board from its (layer, lowest rank, lowest file)."""
    layer, rank0, file0 = base
    return Vec3(file0 + (size - 1) / 2 - 2.5, layer * GAP, rank0 + (size - 1) / 2 - 4.5)


def _world_center(game: TriDGame, name: str) -> Vec3:
    return _center(game.board_base(name), 4 if name in MAIN_BOARDS else 2)


class _Driver(Entity):
    """Invisible entity that receives Ursina's per-frame update/input for the mode."""

    def __init__(self, chess) -> None:
        super().__init__(name='startrek_driver')
        self._chess = chess

    def update(self) -> None:
        self._chess.update()

    def input(self, key: str) -> None:
        self._chess.input(key)


class StarTrekChess(Chess3D):
    """Tri-D front-end: subclasses the 3Dc one, replacing geometry and HUD pieces."""

    # the 3Dc light beams assume its level spacing, so neither they nor the option exist here
    BEAMS = False
    SETTINGS_ROWS = tuple(row for row in Chess3D.SETTINGS_ROWS if row[0] != 'guides')

    TITLE_TEXT = 'PROMENADE  //  DEEP SPACE 9  \u00b7  TRI-DIMENSIONAL CHESS'
    HELP_TITLE = 'Star Trek Tri-D Chess - Help'
    CARD_INTRO = (
        'New to Tri-D? Click a piece,',
        'then a glowing square. Slide',
        'attack boards via the diamonds.',
    )
    PROMOTION_CHOICES = PROMOTABLE
    HELP_SECTIONS = HELP_SECTIONS
    PIECE_GUIDE = PIECE_GUIDE
    PIECE_ORDER = PIECE_ORDER
    TUTORIAL_LESSONS = LESSONS
    TUTORIAL_FINISHED = FINISHED

    def __init__(self, on_exit=None) -> None:  # noqa: D107 - deliberately no super().__init__
        self.on_exit = on_exit
        self.game = TriDGame()
        self.selected = None
        self.inspected = None
        self.selected_moves: dict[tuple, Move] = {}
        self.pending_promotion = None
        self.board_choice: str | None = None  # attack board being moved
        self.cpu_level = None
        self.cpu_sides = (Color.BLACK,)
        self.tutorial = None
        self._tut_wait = False
        self._cpu_job = 0
        self._cpu_result: list = []
        self._cpu_busy = False
        self._cpu_started = 0.0
        self.piece_entities: dict[int, Entity] = {}
        self._pulse = 0.0
        self._cycle_spot = None
        self._cycle_info = None
        self._rmb_down = None
        self._rmb_dragging = False
        self._mmb_last = None
        self._reset_view(apply=False)
        self.sound = base.SoundBank()
        self.ambience = base.Ambience()

    # ------------------------------------------------------------- lifecycle

    def build(self) -> None:
        self._build_scene()
        self._build_ui()
        self._rebuild_piece_entities()
        self._apply_camera()
        self.ambience.start()

    # ------------------------------------------------------------------ scene

    def _world(self, pos) -> Vec3:
        layer, rank, file = pos
        return Vec3(file - 2.5, layer * GAP, rank - 4.5)

    def _make_piece_entity(self, piece):
        root = super()._make_piece_entity(piece)
        root.scale = PIECE_SCALE
        return root

    def _build_scene(self) -> None:
        Sky(texture=_asset('sky_gradient.png'))
        Entity(
            model='plane',
            texture=_asset('floor.png'),
            scale=(60, 1, 60),
            position=(0, FLOOR_Y, 0),
            shader=unlit_shader,
        )
        for scale, rgba in (
            (46, (90, 120, 230, 120)),
            (22, (170, 205, 255, 170)),
            (8, (240, 248, 255, 200)),
        ):
            _glow(
                Entity(
                    model='quad',
                    texture=_asset('glow.png'),
                    color=color.rgba32(*rgba),
                    scale=scale,
                    position=(-6.0, 12.0, 40.0),
                    billboard=True,
                ),
                order=1,
            )
        self.boards = Entity(name='boards')
        self.squares: dict[tuple, Entity] = {}
        self.board_holders: dict[str, Entity] = {}
        self.board_cells: dict[str, list[Entity]] = {}
        for name in (*MAIN_BOARDS, *ATTACK_BOARDS):
            self._build_board(name)
        self._build_handles()
        self._place_boards(animate=False)

        def pooled(model_scale, rgba, tex, order, count=1):
            made = [
                _glow(
                    Entity(
                        parent=self.boards,
                        model='plane',
                        enabled=False,
                        scale=model_scale,
                        color=rgba,
                        texture=_asset(tex),
                    ),
                    order=order,
                    xray=True,
                )
                for _ in range(count)
            ]
            return made if count > 1 else made[0]

        self.markers = pooled((0.98, 1, 0.98), MOVE_MARKER, 'marker_glow.png', 30, 128)
        self.select_marker = pooled((1.04, 1, 1.04), SELECT_HALO, 'marker_glow.png', 31)
        self.select_core = pooled((1.7, 1, 1.7), SELECT_CORE, 'glow.png', 29)
        self.guide_columns: list[Entity] = []
        # outlines of the pins the chosen attack board may move to
        self.pin_targets = pooled((2.2, 1, 2.2), LEVEL_MARKER, 'marker_glow.png', 32, 5)
        for outline in self.pin_targets:
            outline.board_move = None

    def _build_board(self, name: str) -> None:
        game = self.game
        size = 4 if name in MAIN_BOARDS else 2
        rgb, edge_rgb = BOARD_RGB[name]
        slab_w = size + 0.4
        half = slab_w / 2
        holder = Entity(parent=self.boards, position=_world_center(game, name))
        self.board_holders[name] = holder

        thick = 0.7 if name in MAIN_BOARDS else 0.22  # keep pieces below visible
        slab = Entity(
            parent=holder,
            model='cube',
            color=color.white,
            texture=_asset('slab_stone.png'),
            scale=(slab_w, thick, slab_w),
            position=(0, -0.2 - thick / 2, 0),
            shader=studio_shader,
        )
        slab.texture_scale = (1, 1)
        for key, val in (('gloss', 40.0), ('spec_amount', 0.25), ('reflectivity', 0.12)):
            slab.set_shader_input(key, val)
        slab.set_shader_input('rim_amount', 0.25)
        slab.set_shader_input('exposure', 1.15)

        for sx in (-1, 1):
            for horizontal in (True, False):
                rail_scale = (
                    (slab_w + 0.1, 0.24, 0.24) if horizontal else (0.24, 0.24, slab_w + 0.1)
                )
                lay_scale = (
                    (slab_w - 0.34, 0.03, 0.07) if horizontal else (0.07, 0.03, slab_w - 0.34)
                )
                off, lay_off = sx * (half + 0.02), sx * (half - 0.24)
                rail_pos = Vec3(0, -0.1, off) if horizontal else Vec3(off, -0.1, 0)
                lay_pos = Vec3(0, -0.015, lay_off) if horizontal else Vec3(lay_off, -0.015, 0)
                self._brass_in(holder, model='cube', scale=rail_scale, position=rail_pos)
                inlay = Entity(
                    parent=holder,
                    model='cube',
                    color=color.rgba32(*edge_rgb, 255),
                    scale=lay_scale,
                    position=lay_pos,
                    shader=unlit_shader,
                )
                inlay.set_depth_write(True)
                _glow(
                    Entity(
                        parent=holder,
                        model='cube',
                        color=color.rgba32(*rgb, 120),
                        scale=(
                            lay_scale[0] + (0.0 if horizontal else 0.34),
                            0.30,
                            lay_scale[2] + (0.34 if horizontal else 0.0),
                        ),
                        position=lay_pos,
                        texture=_asset('glow_square.png'),
                    ),
                    order=3,
                )
        for sx in (-1, 1):
            for sz in (-1, 1):
                self._brass_in(
                    holder,
                    model='sphere',
                    scale=0.30,
                    position=(sx * (half + 0.02), -0.02, sz * (half + 0.02)),
                )

        cells = []
        for index, pos in enumerate(game.board_squares(name)):
            lr, lf = divmod(index, size)
            light = (pos[1] + pos[2]) % 2 == 1  # same colour on every overlapping square
            tex = f'{"light" if light else "dark"}_{(pos[0] * 7 + lr * 13 + lf * 5) % 4}.png'
            square = Entity(
                parent=holder,
                model='cube',
                scale=(1, 0.2, 1),
                color=_tint(rgb),
                collider='box',
                position=(lf - (size - 1) / 2, -0.1, lr - (size - 1) / 2),
                texture=_asset('squares', tex),
                shader=studio_shader,
            )
            square.set_shader_input('gloss', 90.0)
            square.set_shader_input('spec_amount', 0.40)
            square.set_shader_input('reflectivity', 0.16 if light else 0.34)
            square.set_shader_input('rim_amount', 0.0)
            square.set_shader_input('exposure', 1.40 if light else 1.30)
            square.square = pos
            square.base_color = _tint(rgb)
            cells.append(square)
        self.board_cells[name] = cells
        if name in MAIN_BOARDS:  # warm pool of board light on the deck under W
            if name == 'W':
                _glow(
                    Entity(
                        parent=self.boards,
                        model='plane',
                        texture=_asset('glow.png'),
                        color=color.rgba32(*rgb, 90),
                        scale=(13, 1, 13),
                        position=(0, FLOOR_Y + 0.02, holder.z),
                    ),
                    order=2,
                )

    def _brass_in(self, parent, **kwargs) -> Entity:
        part = self._brass(**kwargs)
        part.parent = parent
        return part

    def _build_handles(self) -> None:
        """A diamond beside each attack board: click it to see where it can go."""
        self.handles: dict[str, Entity] = {}
        for name in ATTACK_BOARDS:
            diamond = self._brass(model='cube', scale=(0.6, 0.2, 0.6), rotation_y=45)
            diamond.collider = 'box'
            diamond.color = color.rgba32(*(int(c * 255) for c in LEVEL_MARKER))
            diamond.board_name = name
            diamond.enabled = False
            self.handles[name] = diamond

    def _place_boards(self, animate: bool = True) -> None:
        """Move attack boards to their current pins and re-point square entities."""
        game = self.game
        self.squares.clear()
        for name, holder in self.board_holders.items():
            target = _world_center(game, name)
            if animate and self.settings.get('animations', True) and holder.enabled:
                if (holder.position - target).length() > 0.01:
                    holder.animate_position(target, duration=0.32, curve=base.curve.in_out_cubic)
            else:
                holder.position = target
            for entity, pos in zip(self.board_cells[name], game.board_squares(name), strict=True):
                entity.square = pos
                self.squares[pos] = entity

    def _computer_plays(self, side: Color) -> bool:
        return bool(self.cpu_level) and self.tutorial is None and side in self.cpu_sides

    def _refresh_handles(self) -> None:
        game = self.game
        available: set[str] = set()
        if (
            not self._computer_plays(game.to_move)
            and not self._tut_wait
            and self.pending_promotion is None
        ):
            available = {move.board for move in game.legal_board_moves()}
        for name, handle in self.handles.items():
            handle.enabled = name in available
            center = _world_center(game, name)
            side = -1 if game.pins[name].startswith('QL') else 1
            handle.position = Vec3(side * 3.6, center.y + 0.45, center.z)

    def _choose_board(self, name: str) -> None:
        """Show the pins an attack board may move to (or hide them again)."""
        again = self.board_choice == name
        self._clear_selection()
        if again:
            self.sound.play('deselect')
            return
        self.board_choice = name
        moves = [m for m in self.game.legal_board_moves() if m.board == name]
        for outline, move in zip(self.pin_targets, moves, strict=False):
            outline.board_move = move
            outline.position = _center(pin_base(move.to), 2) + Vec3(0, 0.04, 0)
            outline.enabled = True
        self.handles[name].color = color.white
        self.sound.play('select')
        self.status_text.text = f'Move board {self.game.pins[name]}: pick an outline'

    def _clear_selection(self) -> None:
        super()._clear_selection()
        if self.board_choice is not None:
            self.handles[self.board_choice].color = color.rgba32(
                *(int(c * 255) for c in LEVEL_MARKER)
            )
            self.board_choice = None
            self.status_text.text = self._status_string()
        for outline in self.pin_targets:
            outline.enabled = False
            outline.board_move = None

    def _marker_color(self, piece, target):
        move = self.selected_moves.get(target)
        if move is not None and move.kind is MoveKind.CASTLE:
            return LEVEL_MARKER  # the king-side target is your own rook
        if move is not None and move.kind is MoveKind.EN_PASSANT:
            return CAPTURE_MARKER
        return super()._marker_color(piece, target)

    def _sync(self) -> None:
        self._place_boards()
        super()._sync()
        for entity in self.piece_entities.values():
            entity.scale = PIECE_SCALE
        self._refresh_handles()

    # ---------------------------------------------------------------- camera

    def _reset_view(self, apply: bool = True) -> None:
        self.cam_yaw = CAM_YAW
        self.cam_pitch = CAM_PITCH
        self.cam_dist = CAM_DIST
        self.cam_target = Vec3(CAM_CENTER)
        if apply:
            self._apply_camera()

    def _drive_camera(self) -> None:
        pos = Vec2(mouse.position[0], mouse.position[1])
        if self._rmb_down is not None:
            if not self._rmb_dragging and (pos - self._rmb_down).length() > 0.012:
                self._rmb_dragging = True
                self._rmb_down = pos
            elif self._rmb_dragging:
                d = pos - self._rmb_down
                self._rmb_down = pos
                self.cam_yaw += d.x * 220.0
                self.cam_pitch = min(PITCH_MAX, max(PITCH_MIN, self.cam_pitch - d.y * 170.0))
                self._apply_camera()
        if self._mmb_last is not None:
            d = pos - self._mmb_last
            self._mmb_last = pos
            if d.length() > 0:
                yaw = radians(self.cam_yaw)
                right = Vec3(-cos(yaw), 0, sin(yaw))
                fwd = Vec3(-sin(yaw), 0, -cos(yaw))
                scale = self.cam_dist * 0.4
                self.cam_target = self.cam_target - right * d.x * scale - fwd * d.y * scale
                lim = 4.0 + 0.1 * self.cam_dist
                self.cam_target.x = min(
                    CAM_CENTER.x + lim, max(CAM_CENTER.x - lim, self.cam_target.x)
                )
                self.cam_target.z = min(
                    CAM_CENTER.z + lim, max(CAM_CENTER.z - lim, self.cam_target.z)
                )
                self.cam_target.y = CAM_CENTER.y
                self._apply_camera()

    def _apply_camera(self) -> None:
        aspect = window.aspect_ratio
        t_h = tan(radians(HORIZONTAL_FOV) / 2)
        t_v = tan(radians(VERTICAL_FOV) / 2)
        camera.fov = degrees(2 * atan(max(t_h, t_v * aspect)))
        yaw, pitch = radians(self.cam_yaw), radians(self.cam_pitch)
        offset = Vec3(sin(yaw) * cos(pitch), sin(pitch), cos(yaw) * cos(pitch)) * self.cam_dist
        camera.position = self.cam_target + offset
        camera.rotation = (self.cam_pitch, self.cam_yaw - 180.0, 0)
        set_camera_position(camera.position)

    # -------------------------------------------------------------------- HUD

    def _leave(self) -> None:
        if self.on_exit:
            self.on_exit()
        else:
            application.quit()

    def _cpu_changed(self) -> None:
        super()._cpu_changed()
        self._refresh_handles()

    # -- minimaps: one 4x4 per main level, plus one panel for the four attack boards

    def _build_minimaps(self) -> None:
        self.minimap_cells: dict[str, list[Entity]] = {}
        self.minimap_dots: dict[str, list[Entity]] = {}
        self.minimap_sel = Entity(parent=camera.ui, enabled=False)
        self.pin_labels: dict[str, Text] = {}
        panel_w, panel_h, pitch = 0.29, 0.16, 0.18
        x_center = window.top_left.x + 0.03 + panel_w / 2
        order = ('B', 'N', 'W', 'ATTACK')
        for i, name in enumerate(order):
            y_center = 0.27 - i * pitch
            border = (
                color.rgb32(*BOARD_RGB[name][1])
                if name in MAIN_BOARDS
                else color.rgb32(210, 214, 240)
            )
            panel = self._panel(Vec2(x_center, y_center), (panel_w, panel_h), border=border)
            if name in MAIN_BOARDS:
                Text(
                    parent=panel,
                    text=name,
                    origin=(0, 0),
                    position=(-0.115, 0),
                    scale=1.8,
                    color=BOARD_ACCENT[name],
                )
                groups = [(name, 4, -0.052, 0.052)]
            else:
                groups = [
                    (n, 2, -0.115 + k * 0.062, 0.012)
                    for k, n in enumerate(('WQL', 'WKL', 'BQL', 'BKL'))
                ]
            for board, size, gx0, gy_top in groups:
                cell = 0.026 if size == 4 else 0.030
                cells, dots = [], []
                for lr in range(size):
                    for lf in range(size):
                        gx = gx0 + lf * cell + cell / 2
                        gy = gy_top - (size - 1 - lr) * cell - cell / 2
                        cell_ent = Entity(
                            parent=panel,
                            model='quad',
                            color=MINI_LIGHT if (lr + lf) % 2 else MINI_DARK,
                            scale=(cell - 0.002, cell - 0.002),
                            position=(gx, gy),
                            collider='box',
                        )
                        cell_ent.square = None
                        cell_ent.base_color = cell_ent.color
                        cells.append(cell_ent)
                        dot = Entity(
                            parent=panel,
                            model='quad',
                            enabled=False,
                            scale=(cell * 0.85, cell * 1.05),
                            position=(gx, gy + 0.001, -0.01),
                        )
                        dots.append(dot)
                if size == 2:
                    self.pin_labels[board] = Text(
                        parent=panel,
                        text=self.game.pins[board],
                        origin=(0, 0),
                        position=(gx0 + cell, gy_top - 2 * cell - 0.02),
                        scale=0.62,
                        color=TEXT_DIM,
                    )
                self.minimap_cells[board] = cells
                self.minimap_dots[board] = dots

    def _update_minimaps(self) -> None:
        game = self.game
        check_pos = None
        if game.state is GameState.PLAYING and game.in_check:
            king = game.kings[game.to_move]
            if not king.captured:
                check_pos = king.pos
        for name, label in self.pin_labels.items():
            label.text = game.pins[name]
            label.color = BOARD_ACCENT.get(name, TEXT_DIM)
        for name, cells in self.minimap_cells.items():
            positions = game.board_squares(name)
            for cell, dot, pos in zip(cells, self.minimap_dots[name], positions, strict=True):
                cell.square = pos
                base_c = cell.base_color
                if pos == check_pos:
                    base_c = CHECK_SQUARE
                if self.selected is not None and pos in self.selected_moves:
                    tint = self._marker_color(self.selected, pos)
                    base_c = color.rgb(
                        base_c[0] * 0.35 + tint[0] * 0.65,
                        base_c[1] * 0.35 + tint[1] * 0.65,
                        base_c[2] * 0.35 + tint[2] * 0.65,
                    )
                if self.selected is not None and pos == self.selected.pos:
                    base_c = color.rgb(
                        0.47 * 0.5 + base_c[0] * 0.5, 0.75 * 0.5 + base_c[1] * 0.5, 1.0
                    )
                cell.color = base_c
                piece = game.grid.get(pos)
                dot.enabled = piece is not None
                if piece is not None:
                    side = 'white' if piece.color is Color.WHITE else 'black'
                    dot.texture = _asset('previews', f'{piece.type.value}_{side}.png')
                    dot.color = color.white

    # -------------------------------------------------------------- play flow

    def _handle_click(self, hovered, through: bool = False) -> None:
        if (
            self.pending_promotion is not None
            or self._modal_open()
            or self._cpu_busy
            or self._tut_wait
        ):
            return
        name = getattr(hovered, 'board_name', None)
        if name is not None:
            if hovered.enabled:
                self._choose_board(name)
            return
        if self.board_choice is not None and not isinstance(hovered, Button):
            outlines = {o.board_move.to: o for o in self.pin_targets if o.enabled}
            pin = self._footprint_under_cursor({p: o.position for p, o in outlines.items()}, 1.1)
            if pin is not None:
                self._play_board_move(outlines[pin].board_move)
                return
            self._clear_selection()
        # Castling king side targets your own rook, which would otherwise be selected.
        if self.selected is not None and not isinstance(hovered, Button):
            target = getattr(hovered, 'square', None) or self._target_under_cursor()
            move = self.selected_moves.get(target)
            piece = getattr(hovered, 'piece', None)
            if move is None and piece is not None:
                move = self.selected_moves.get(piece.pos)
            if move is not None and move.kind is MoveKind.CASTLE:
                self._play_move(move)
                return
        super()._handle_click(hovered, through)

    def _play_move(self, move, promotion=None) -> None:
        if isinstance(move, BoardMove):
            self._play_board_move(move, promotion)
        else:
            super()._play_move(move, promotion)

    def _play_board_move(self, move: BoardMove, promotion=None) -> None:
        pawns = self.game.promotions(move)
        if pawns and promotion is None:
            if self._computer_plays(pawns[0].color):
                promotion = PieceType.QUEEN
            else:  # the pawn's owner chooses, whoever moved the board
                self._clear_selection()
                self.pending_promotion = move
                self.promo_panel.enabled = True
                self._refresh_handles()
                self.sound.play('ui_click')
                return
        self.game.apply_move(move, promotion)
        self._sync()
        state = self.game.state
        if state is GameState.DRAW:
            event = 'draw'
        elif state is not GameState.PLAYING:
            event = 'win'
        elif self.game.in_check:
            event = 'check'
        elif pawns:
            event = 'promote'
        else:
            event = 'move_cross'
        self.sound.play(event)
        if self.tutorial is not None:
            self._tut_after_move(move)
            return
        self._cpu_maybe_move()

    def _tut_after_move(self, move) -> None:
        super()._tut_after_move(move)
        self._refresh_handles()  # none while a solved lesson waits for Next

    def _cpu_maybe_move(self) -> None:
        game = self.game
        if (
            self.cpu_level is None
            or self.tutorial is not None
            or self.pending_promotion is not None
            or self._cpu_busy
            or game.state is not GameState.PLAYING
            or game.to_move not in self.cpu_sides
        ):
            return
        self._clear_selection()
        self._cpu_busy = True
        self._cpu_started = monotonic()
        job, level = self._cpu_job, self.cpu_level
        snap = cpu_snapshot(game)

        def work() -> None:
            try:
                choice = cpu_choose_move(snap, level)
            except Exception:  # noqa: BLE001 - never wedge the game on an AI bug
                choice = None
            self._cpu_result.append((job, choice))

        threading.Thread(target=work, daemon=True).start()
        self._sync()

    def _cpu_poll(self) -> None:
        """Attack-board replies name pins instead of squares."""
        result = self._cpu_result[0] if self._cpu_result else None
        if not result or not result[1] or not isinstance(result[1][0], str):
            super()._cpu_poll()
            return
        if monotonic() - self._cpu_started < base.CPU_MIN_DELAY:
            return
        job, (frm, to, _promo) = self._cpu_result.pop(0)
        if job != self._cpu_job:
            return
        self._cpu_busy = False
        for move in self.game.legal_board_moves():
            if (move.frm, move.to) == (frm, to):
                self._play_board_move(move)
                return
        self._sync()

    def _on_new_game(self) -> None:
        self._tut_close()
        if self.pending_promotion is not None:
            self.promo_panel.enabled = False
            self.pending_promotion = None
        self._cpu_cancel()
        self.game.reset()
        self._rebuild_piece_entities()
        self._sync()
        self.sound.play('new_game')

    def _smoke_select(self) -> None:
        mover = max(self.game.pieces, key=lambda p: len(self.game.legal_moves(p)))
        self._select(mover)


class StarTrekMode:
    """Handle returned by :func:`launch_startrek`; see the module docstring."""

    def __init__(self, app=None, on_exit=None) -> None:
        self.app = app
        self.on_exit = on_exit
        self.chess: StarTrekChess | None = None
        self._driver: Entity | None = None
        self._before: set = set()
        self._saved: dict = {}

    def start(self) -> StarTrekMode:
        if self.chess is not None:
            return self
        if application.base is None:
            self.app = display.open_window(WINDOW_TITLE)
        application.asset_folder = Path(
            getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[3])
        )
        self._saved = {
            'window_color': window.color,
            'font': Text.default_font,
            'fov': camera.fov,
            'pos': Vec3(camera.position),
            'rot': Vec3(camera.rotation),
        }
        window.color = color.rgb32(24, 10, 22)
        Text.default_font = base.FONT_PATH
        self._before = set(scene.entities)
        self.chess = StarTrekChess(on_exit=self._exit if self.on_exit else None)
        self.chess.build()
        self._driver = _Driver(self.chess)
        smoke = os.environ.get('CHESS3D_SMOKE')
        if smoke:
            invoke(self.chess._smoke_shutdown, delay=max(0.5, float(smoke)))
        self.chess._sync()
        return self

    def _exit(self) -> None:
        self.stop()
        if self.on_exit:
            self.on_exit()

    def stop(self) -> None:
        chess = self.chess
        if chess is None:
            return
        self.chess = None
        chess._cpu_cancel()
        chess.ambience.stop()
        for entity in list(scene.entities):
            if entity not in self._before:
                destroy(entity)
        self._driver = None
        saved = self._saved
        window.color = saved['window_color']
        Text.default_font = saved['font']
        camera.fov = saved['fov']
        camera.position = saved['pos']
        camera.rotation = saved['rot']

    def run(self) -> None:
        assert self.chess is not None, 'call start() first'
        if os.environ.get('CHESS3D_SMOKE'):
            self.chess._smoke_select()
        (self.app or application.base).run()


def launch_startrek(app=None, on_exit=None) -> StarTrekMode:
    """Start Star Trek Tri-D chess; see the module docstring for the contract."""
    return StarTrekMode(app, on_exit).start()


def launch_from_home(home_app, tutorial: bool = False):
    """Home-screen registry entry: run on the home screen's window; returns the teardown."""
    mode = launch_startrek(home_app.app, on_exit=home_app.home.show)
    if tutorial:
        mode.chess._tut_start()
    return mode.stop
