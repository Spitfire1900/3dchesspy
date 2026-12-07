"""Star Trek Tri-Dimensional Chess game mode (Promenade look).

Entry-point contract (for the home screen and the CLI)
======================================================

``launch_startrek(app=None, on_exit=None) -> StarTrekMode``

* ``app``: the host's :class:`ursina.Ursina` instance (or any object; it is only
  used to ``run()`` when this mode is the program's main loop).  Pass ``None`` to
  have the mode create the Ursina application itself (``python -m chess3d --mode
  startrek``).  When an Ursina app already exists it is reused untouched.
* ``on_exit``: optional zero-argument callable.  When given, the bottom-right
  button reads *Menu* and Esc / the button call ``mode.stop()`` then ``on_exit()``
  (the home screen shows itself again).  When omitted they quit the application.
* Returns a started :class:`StarTrekMode`.  The mode drives itself through a
  private entity (per-frame ``update`` and ``input`` are delivered by Ursina), so
  the host needs no wiring and does not have to forward events.
* ``mode.stop()`` tears everything down: every entity the mode created (scene,
  HUD, pieces, markers) is destroyed, the ambient music is paused, and the window
  colour, camera lens and default font are restored.  Calling it twice is safe.
* ``mode.run()`` starts the Ursina main loop (standalone use only).

The rules live in :mod:`chess3d.startrek.engine` (pure Python, see its docstring
for the rule set and simplifications); this module is the 3D front-end and
reuses the 3Dc front-end (:class:`chess3d.app.Chess3D`) for the HUD, input,
highlights, undo and CPU plumbing.
"""

from __future__ import annotations

import os
import sys
import threading
from functools import partial
from math import atan, cos, degrees, radians, sin, tan
from pathlib import Path
from time import monotonic

from ursina import (
    Entity,
    Text,
    Ursina,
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
from chess3d.app import (
    BRASS_TEXT,
    BUTTON_FILL,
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
    TEXT_MAIN,
    Chess3D,
    _asset,
    _glow,
)
from chess3d.engine import Color, GameState, Move
from chess3d.guide import wrap
from chess3d.shaders import set_camera_position, studio_shader
from chess3d.startrek.ai import choose_move as cpu_choose_move
from chess3d.startrek.ai import snapshot as cpu_snapshot
from chess3d.startrek.engine import (
    ATTACK_BOARDS,
    MAIN_BOARDS,
    PROMOTABLE,
    BoardMove,
    TriDGame,
)
from chess3d.startrek.guide import HELP_BODY, HELP_TITLE, PIECE_ROLE
from chess3d.startrek.tutorial import FINISHED, LESSONS

GAP = 3.0  # vertical spacing between layers
PIECE_SCALE = 0.85
TITLE = 'STAR FLEET  //  TRI-DIMENSIONAL CHESS'
WINDOW_TITLE = 'PROMENADE // STAR TREK TRI-DIMENSIONAL CHESS'

# Camera: a diagonal view of the five-layer tower, white's end toward the viewer.
CAM_CENTER = Vec3(0.0, 5.6, 0.0)
CAM_YAW = 215.0
CAM_PITCH = 34.0
CAM_DIST = 55.0
MIN_DIST, MAX_DIST = 30.0, 90.0
PITCH_MIN, PITCH_MAX = 8.0, 70.0
HORIZONTAL_FOV = 16.0
VERTICAL_FOV = 21.5

# Per-board inlay tint (stays in the Promenade language): the three main levels
# borrow the 3Dc crimson / teal / gold inlays, the attack boards are silver
# (White) and violet (Black).
BOARD_RGB: dict[str, tuple] = {
    'L1': (FRAME_RGB[0], FRAME_EDGE_RGB[0]),
    'L2': (FRAME_RGB[1], FRAME_EDGE_RGB[1]),
    'L3': (FRAME_RGB[2], FRAME_EDGE_RGB[2]),
    'WQL': ((200, 208, 232), (238, 242, 255)),
    'WKL': ((200, 208, 232), (238, 242, 255)),
    'BQL': ((128, 104, 226), (190, 172, 255)),
    'BKL': ((128, 104, 226), (190, 172, 255)),
}
BOARD_LABEL = {'L1': 'L1', 'L2': 'L2', 'L3': 'L3'}
BOARD_ACCENT = {
    'L1': color.rgb32(255, 150, 150),
    'L2': color.rgb32(120, 235, 216),
    'L3': color.rgb32(255, 210, 110),
}
SQ_TINT = 0.30


def _tint(rgb, k=SQ_TINT):
    return color.rgb32(*(int(255 * (1 - k) + c * k) for c in rgb))


def _world_center(game: TriDGame, name: str) -> Vec3:
    layer, rank0, file0 = game.board_base(name)
    size = 4 if name in MAIN_BOARDS else 2
    return Vec3(file0 + (size - 1) / 2 - 1.5, layer * GAP, rank0 + (size - 1) / 2 - 4.5)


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

    # the 3Dc light beams assume its level spacing, so that option is not offered here
    SETTINGS_ROWS = tuple(row for row in Chess3D.SETTINGS_ROWS if row[0] != 'guides')

    TUTORIAL_LESSONS = LESSONS
    TUTORIAL_FINISHED = FINISHED

    def __init__(self, on_exit=None) -> None:  # noqa: D107 - deliberately no super().__init__
        self.on_exit = on_exit
        self.game = TriDGame()
        self.selected = None
        self.inspected = None
        self.selected_moves: dict[tuple, Move] = {}
        self.pending_promotion = None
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
        return Vec3(file - 1.5, layer * GAP, rank - 4.5)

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
        self._build_posts()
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

        self.markers = pooled((0.98, 1, 0.98), MOVE_MARKER, 'marker_glow.png', 30, 96)
        self.select_marker = pooled((1.04, 1, 1.04), SELECT_HALO, 'marker_glow.png', 31)
        self.select_core = pooled((1.7, 1, 1.7), SELECT_CORE, 'glow.png', 29)
        self.guide_columns: list[Entity] = []

    def _build_board(self, name: str) -> None:
        game = self.game
        size = 4 if name in MAIN_BOARDS else 2
        rgb, edge_rgb = BOARD_RGB[name]
        slab_w = size + 0.4
        half = slab_w / 2
        holder = Entity(parent=self.boards, position=_world_center(game, name))
        self.board_holders[name] = holder

        slab = Entity(
            parent=holder,
            model='cube',
            color=color.white,
            texture=_asset('slab_stone.png'),
            scale=(slab_w, 0.7, slab_w),
            position=(0, -0.55, 0),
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
            light = (lr + lf) % 2 == 0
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
        if name in MAIN_BOARDS:  # warm pool of board light on the deck under L1
            if name == 'L1':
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

    def _build_posts(self) -> None:
        """Four brass pins running the height of the tower, like the prop's uprights."""
        top = 4 * GAP + 1.2
        for sx in (-1, 1):
            for z in (5.7,):
                x = sx * 3.15
                height = top + 1.0
                cy = (top - 1.0) / 2
                self._brass(model='cube', scale=(0.22, height, 0.22), position=(x, cy, z))
                Entity(
                    parent=self.boards,
                    model='cube',
                    color=color.rgba32(*FRAME_EDGE_RGB[2], 235),
                    scale=(0.045, height, 0.045),
                    position=(x, cy, z - 0.13),
                    shader=unlit_shader,
                )
                self._brass(model='sphere', scale=0.36, position=(x, top, z))

    def _build_handles(self) -> None:
        """Diamond handles beside each attack board: click to slide it along its pins."""
        self.handles: dict[tuple[str, int], Entity] = {}
        for name in ATTACK_BOARDS:
            for rank_dir in (-1, 1):
                rgb = LEVEL_MARKER if rank_dir > 0 else color.rgba32(70, 220, 200, 235)
                diamond = self._brass(
                    model='cube', scale=(0.55, 0.18, 0.55), rotation_y=45, position=(0, 0, 0)
                )
                diamond.collider = 'box'
                diamond.color = color.rgba32(*(int(c * 255) for c in rgb))
                diamond.board_move = None
                diamond.enabled = False
                self.handles[(name, rank_dir)] = diamond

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

    def _refresh_handles(self) -> None:
        game = self.game
        human = self.tutorial is not None or not (self.cpu_level and game.to_move in self.cpu_sides)
        human = human and not self._tut_wait
        available: dict[tuple[str, int], BoardMove] = {}
        if human and game.state is GameState.PLAYING and self.pending_promotion is None:
            for move in game.legal_board_moves():
                pins = ATTACK_BOARDS[move.board][2]
                direction = 1 if pins[move.to_pin] > pins[move.frm_pin] else -1
                available[(move.board, direction)] = move
        for (name, direction), handle in self.handles.items():
            move = available.get((name, direction))
            handle.board_move = move
            handle.enabled = move is not None
            if move is None:
                continue
            center = _world_center(game, name)
            side = -1 if ATTACK_BOARDS[name][1] == 0 else 1
            handle.position = Vec3(side * 2.75, center.y + 0.05, center.z + direction * 0.55)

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

    def _build_ui(self) -> None:
        left, right = window.top_left, window.top_right
        self._build_logo(left)
        Text(
            parent=camera.ui,
            text=TITLE,
            origin=(0, 0.5),
            position=Vec2(0, 0.49),
            scale=1.25,
            color=BRASS_TEXT,
        )
        self._glyph_rule(camera.ui, 0, 0.445, 0.5)
        self.status_text = Text(
            parent=camera.ui,
            text='',
            origin=(-0.5, 0.5),
            position=Vec2(left.x + 0.135, 0.447),
            scale=1.0,
            color=TEXT_MAIN,
        )
        self.turn_dot = Entity(
            parent=camera.ui,
            model='circle',
            position=Vec2(left.x + 0.118, 0.4365),
            scale=0.016,
            color=color.rgb32(244, 236, 214),
        )
        self._build_minimaps()
        self._build_piece_card()
        self._build_legend(right)
        self._build_bottom_bars(left, right)

        self.promo_panel = self._panel(Vec2(0, 0), (0.85, 0.24), alpha=240)
        Text(
            parent=self.promo_panel,
            text='Promote the pawn to:',
            origin=(0, 0),
            position=(0, 0.075),
            scale=1.1,
            color=TEXT_MAIN,
        )
        for index, piece_type in enumerate(PROMOTABLE):
            button = base.Button(
                parent=self.promo_panel,
                text=piece_type.value.capitalize(),
                scale=(0.18, 0.07),
                position=(-0.30 + index * 0.20, -0.02),
                color=BUTTON_FILL,
            )
            button.text_entity.color = TEXT_MAIN
            button.on_click = partial(self._choose_promotion, piece_type)
        self.promo_panel.enabled = False

        self.lesson_panel = Entity(parent=camera.ui, enabled=False)
        self._build_help()
        self._build_settings()
        self._build_tutorial()
        self._anchor_ui()

    def _toggle_lesson(self) -> None:
        self.lesson_panel.enabled = False

    def _build_help(self) -> None:
        w, h = self.HELP_W, self.HELP_H
        self.help_panel = self._panel(Vec2(0, 0), (w, h), alpha=252, modal=True)
        Text(
            parent=self.help_panel,
            text=HELP_TITLE,
            origin=(-0.5, 0.5),
            position=(-w / 2 + 0.04, h / 2 - 0.035),
            scale=1.5,
            color=TEXT_MAIN,
        )
        Text(
            parent=self.help_panel,
            text=wrap(HELP_BODY, 100),
            origin=(-0.5, 0.5),
            position=(-w / 2 + 0.04, h / 2 - 0.10),
            scale=0.78,
            color=TEXT_MAIN,
        )
        close = self._nav_button(
            self.help_panel, 'Close', (0, -h / 2 + 0.05), (0.2, 0.05), self._toggle_help
        )
        close.color = color.rgba32(176, 122, 40, 255)
        self.help_panel.enabled = False

    def _bar_divider(self, parent, x) -> None:
        for sy in (-1, 1):
            Entity(
                parent=parent,
                model='quad',
                color=base.PANEL_EDGE,
                scale=(0.002, 0.011),
                position=(x, sy * 0.0115),
            )
        self._glyph(parent, x, 0, 0.011)

    def _build_bottom_bars(self, left, right) -> None:
        divider = self._bar_divider
        left_bar = self._bottom_bar(left, 0.9)
        self._bar_button(left_bar, 'New Game', 'refresh', -0.355, 0.19, self._on_new_game)
        divider(left_bar, -0.26)
        self._bar_button(left_bar, 'Undo', 'undo', -0.19, 0.14, self._on_undo)
        divider(left_bar, -0.12)
        self.cpu_level_button = self._bar_button(
            left_bar, 'CPU Off', 'cpu', -0.025, 0.19, self._cycle_cpu_level
        )
        divider(left_bar, 0.07)
        self.cpu_side_button = self._bar_button(
            left_bar, 'As Black', 'side', 0.165, 0.19, self._cycle_cpu_side
        )
        divider(left_bar, 0.26)
        self._bar_button(left_bar, 'Settings', 'gear', 0.355, 0.19, self._toggle_settings)

        right_bar = self._bottom_bar(right, 0.5)
        self._bar_button(right_bar, 'Tutorial', 'lesson', -0.15, 0.18, self._tut_start)
        divider(right_bar, -0.055)
        self._bar_button(right_bar, 'Help', 'help', 0.02, 0.13, self._toggle_help)
        divider(right_bar, 0.09)
        label, icon = ('Menu', 'home') if self.on_exit else ('Quit', 'quit')
        self._bar_button(right_bar, label, icon, 0.17, 0.14, self._leave)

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
        panel_w, panel_h, pitch = 0.29, 0.165, 0.185
        x_center = window.top_left.x + 0.03 + panel_w / 2
        order = ('L3', 'L2', 'L1', 'ATTACK')
        for i, name in enumerate(order):
            y_center = 0.285 - i * pitch
            border = (
                color.rgb32(*FRAME_EDGE_RGB[int(name[1]) - 1])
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
                            color=MINI_DARK if (lr + lf) % 2 else MINI_LIGHT,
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
                    Text(
                        parent=panel,
                        text=board,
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

    def _update_piece_card(self) -> None:
        piece = self.selected or self.inspected
        if piece is None:
            self.card_title.text = 'Click a piece'
            self.card_side.text = ''
            self.card_hint.text = ''
            self.card_preview.enabled = False
            self.card_preview_frame.enabled = False
            self.card_role.text = '\n'.join(
                (
                    'New to Tri-D? Click a piece,',
                    'then a glowing square. Slide',
                    'attack boards via the diamonds.',
                )
            )
            for line in self.card_moves:
                line.text = ''
            self.card_reach.text = ''
            self.card_more.text = 'Open help'
            return
        white = piece.color is Color.WHITE
        side = 'white' if white else 'black'
        role, *glance = PIECE_ROLE[piece.type]
        self.card_title.text = base.PIECE_NAMES[piece.type]
        self.card_title.color = color.rgb32(244, 216, 162) if white else color.rgb32(176, 132, 168)
        self.card_side.text = (
            ('White' if white else 'Black')
            + ' piece'
            + (' (not your turn)' if piece is self.inspected else '')
        )
        self.card_hint.text = ''
        self.card_preview.texture = _asset('previews', f'{piece.type.value}_{side}.png')
        self.card_preview.enabled = True
        self.card_preview_frame.enabled = True
        self.card_role.text = role
        for i, line in enumerate(self.card_moves):
            line.text = glance[i] if i < len(glance) else ''
        board = self.game.board_of(piece.pos)
        self.card_reach.text = f'On board: {board}'
        self.card_more.text = 'Open help'

    def _on_card_more(self) -> None:
        self.help_panel.enabled = True

    # -------------------------------------------------------------- play flow

    def _handle_click(self, hovered, through: bool = False) -> None:
        move = getattr(hovered, 'board_move', None)
        if move is not None:
            if (
                self.pending_promotion is None
                and not self._modal_open()
                and not self._cpu_busy
                and not self._tut_wait
                and hovered.enabled
            ):
                self._play_board_move(move)
            return
        super()._handle_click(hovered, through)

    def _play_board_move(self, move: BoardMove) -> None:
        self.game.apply_move(move)
        self._sync()
        state = self.game.state
        if state is GameState.DRAW:
            event = 'draw'
        elif state is not GameState.PLAYING:
            event = 'win'
        elif self.game.in_check:
            event = 'check'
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

    def input(self, key: str) -> None:
        if key == 'escape' and not self._modal_open() and self.tutorial is None:
            self._leave()
            return
        super().input(key)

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
            self.app = Ursina(
                title=WINDOW_TITLE,
                borderless=False,
                fullscreen=False,
                development_mode=False,
                vsync=True,
            )
            try:
                from panda3d.core import WindowProperties

                props = WindowProperties()
                props.set_min_size(960, 600)
                application.base.win.request_properties(props)
            except Exception:  # noqa: BLE001 - cosmetic only
                pass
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
