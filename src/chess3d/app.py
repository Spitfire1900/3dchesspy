"""Single-window Ursina front-end for the 3Dc rules engine.

The original Xaw ``3dchess`` opens four windows (a muster window plus one
window per board); this front-end packs everything into a single window with
the three boards stacked vertically in one scene:

* Left-click a piece of the side to move, then click a highlighted square.
* Right-drag orbits the camera, the scroll wheel zooms.
* Undo / New game buttons plus an in-window promotion picker.
"""

from __future__ import annotations

import os
from functools import partial
from math import cos, radians, sin

from ursina import (
    BoxCollider,
    Button,
    Entity,
    Text,
    Ursina,
    Vec2,
    Vec3,
    application,
    camera,
    color,
    destroy,
    held_keys,
    invoke,
    mouse,
    time,
    window,
)
from ursina.lights import DirectionalLight
from ursina.shaders.basic_lighting_shader import basic_lighting_shader

from chess3d.engine import PROMOTABLE, Color, Game, GameState, Move, MoveKind, Piece, PieceType
from chess3d.pieces3d import build_piece_mesh

LEVEL_GAP = 2.4  # compact vertical spacing between board planes
BOARD_DX = 0.0  # boards share the same x-axis alignment
BOARD_DZ = 7.0  # depth offset: exactly one square of rear-edge overlap
BOARD_NAMES = ('Z (bottom)', 'Y (middle)', 'X (top)')

LIGHT_SQUARE = color.rgb32(232, 213, 176)
DARK_SQUARE = color.rgb32(58, 62, 70)
FRAME_TINTS = (
    color.rgb32(90, 255, 140),  # Z board: green glow
    color.rgb32(70, 200, 255),  # Y board: cyan glow
    color.rgb32(255, 190, 70),  # X board: amber glow
)
CHECK_SQUARE = color.rgb32(190, 60, 55)
SELECT_MARKER = color.rgba32(80, 200, 255, 255)
MOVE_MARKER = color.rgba32(70, 255, 150, 235)
LEVEL_MARKER = color.rgba32(255, 210, 70, 235)  # targets on another board
CAPTURE_MARKER = color.rgba32(255, 90, 90, 245)


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


class Chess3D:
    """The game: three stacked boards, click-to-move, all in one window."""

    def __init__(self, host_module) -> None:
        # Ursina calls __main__.update()/__main__.input() every frame/event;
        # expose our bound methods there before the engine starts.
        host_module.update = self.update
        host_module.input = self.input

        self.app = Ursina(
            title='3Dc - 3D Chess',
            borderless=False,
            fullscreen=False,
            development_mode=False,
            vsync=True,
        )
        window.color = color.rgb32(62, 66, 74)

        self.game = Game()
        self.selected: Piece | None = None
        self.selected_moves: dict[tuple, Move] = {}
        self.pending_promotion: Move | None = None
        self.piece_entities: dict[int, Entity] = {}

        # Camera rig.  The boards cascade diagonally toward the far corner;
        # the default view is from the opposite front corner, like the
        # reference layout.  Ursina's camera.fov is horizontal, so keep a
        # moderate fixed value even on the wide desktop window; this keeps
        # each board broad enough to inspect.
        self.cam_center = Vec3(BOARD_DX, LEVEL_GAP - 0.6, BOARD_DZ)
        self.cam_yaw = 235.0
        self.cam_pitch = 38.0
        self.cam_dist = 48.0
        self.horizontal_fov = 68.0
        self._default_rig = (self.cam_yaw, self.cam_pitch, self.cam_dist)
        self._last_mouse = (mouse.x, mouse.y)
        self._drag_orbit = False
        self._pulse = 0.0

        self._build_scene()
        self._build_ui()
        self._rebuild_piece_entities()

        smoke = os.environ.get('CHESS3D_SMOKE')
        if smoke:
            invoke(self._smoke_shutdown, delay=max(0.5, float(smoke)))

    # ------------------------------------------------------------------ scene

    def _world(self, pos: tuple[int, int, int]) -> Vec3:
        """Board coordinates (level, rank, file) to world position.

        The levels cascade diagonally: each board is shifted toward the
        far corner (a-file side) and raised, slightly overlapping the one
        below, like the reference layout.
        """
        level, rank, file = pos
        return Vec3(
            3.5 - file + level * BOARD_DX,
            level * LEVEL_GAP,
            rank - 3.5 + level * BOARD_DZ,
        )

    def _square_world(self, pos: tuple[int, int, int]) -> Vec3:
        world = self._world(pos)
        world.y -= 0.1  # square centres sit just below the playing plane
        return world

    def _build_scene(self) -> None:
        sun = DirectionalLight(shadows=False)
        sun.position = Vec3(10, 24, -8)
        sun.look_at(Vec3(0.4, -3, -1))  # mostly down, angled from the front
        sun.color = color.rgb32(255, 250, 238)

        self.squares: dict[tuple, Entity] = {}
        self.square_colors: dict[tuple, object] = {}
        for level in range(3):
            # Colour-coded frame so the three boards are easy to tell apart.
            Entity(
                model='cube',
                color=FRAME_TINTS[level],
                scale=(8.6, 0.16, 8.6),
                position=(level * BOARD_DX, level * LEVEL_GAP - 0.32, level * BOARD_DZ),
            )
            # Glowing corner pillars link each board to the one below.
            if level:
                for sx in (-1, 1):
                    for sz in (-1, 1):
                        Entity(
                            model='cube',
                            color=FRAME_TINTS[level],
                            scale=(0.07, LEVEL_GAP, 0.07),
                            position=(
                                level * BOARD_DX + sx * 4.3,
                                (level - 0.5) * LEVEL_GAP,
                                level * BOARD_DZ + sz * 4.3,
                            ),
                        )
            for rank in range(8):
                for file in range(8):
                    pos = (level, rank, file)
                    base = LIGHT_SQUARE if (rank + file) % 2 == 0 else DARK_SQUARE
                    square = Entity(
                        model='cube',
                        scale=(1, 0.2, 1),
                        color=base,
                        collider='box',
                        position=self._square_world(pos),
                    )
                    square.shader = basic_lighting_shader
                    square.square = pos
                    square.base_color = base
                    self.squares[pos] = square
                    self.square_colors[pos] = base

        # Pooled move/capture markers (no colliders: clicks pass through).
        self.markers = [
            Entity(model='cube', enabled=False, scale=(1.0, 0.06, 1.0), color=MOVE_MARKER)
            for _ in range(96)
        ]
        self.select_marker = Entity(
            model='cube', enabled=False, scale=(1.0, 0.06, 1.0), color=SELECT_MARKER
        )
        self.guide_columns: list[Entity] = []

    def _make_piece_entity(self, piece: Piece) -> Entity:
        root = Entity(
            position=self._world(piece.pos),
            rotation_y=0 if piece.color is Color.WHITE else 180,
            enabled=not piece.captured,
        )
        root.piece = piece
        root.mesh_type = piece.type
        root.collider = BoxCollider(root, center=Vec3(0, 0.5, 0), size=Vec3(0.85, 1.05, 0.85))
        build_piece_mesh(root, piece.type, piece.color)
        for child in root.children:
            child.shader = basic_lighting_shader
        return root

    def _rebuild_piece_entities(self) -> None:
        for entity in self.piece_entities.values():
            destroy(entity)
        self.piece_entities = {
            id(piece): self._make_piece_entity(piece) for piece in self.game.pieces
        }

    # -------------------------------------------------------------------- UI

    def _build_ui(self) -> None:
        self.status_text = Text(
            parent=camera.ui,
            text='',
            origin=(-1, 1),
            position=window.top_left + Vec2(0.01, -0.01),
            scale=1.1,
        )
        self.captured_text = Text(
            parent=camera.ui,
            text='',
            origin=(-1, 1),
            position=window.top_left + Vec2(0.01, -0.06),
            scale=0.8,
            color=color.rgb32(190, 190, 200),
        )
        Text(
            parent=camera.ui,
            text='X top, Y middle, Z bottom | blue: selected, green/gold: move, '
            'red: capture | drag / arrows: rotate | scroll: zoom | R: reset view',
            origin=(-1, 1),
            position=window.bottom_left + Vec2(0.01, 0.05),
            scale=0.75,
            color=color.rgb32(160, 160, 175),
        )

        undo = Button(
            parent=camera.ui,
            text='Undo',
            scale=(0.16, 0.055),
            position=window.top_right + Vec2(-0.2, -0.05),
        )
        undo.on_click = self._on_undo
        new_game = Button(
            parent=camera.ui,
            text='New game',
            scale=(0.16, 0.055),
            position=window.top_right + Vec2(-0.2, -0.12),
        )
        new_game.on_click = self._on_new_game

        reset_view = Button(
            parent=camera.ui,
            text='Reset view',
            scale=(0.16, 0.055),
            position=window.top_right + Vec2(-0.2, -0.19),
        )
        reset_view.on_click = self._reset_camera

        self.promo_panel = Entity(
            parent=camera.ui,
            model='quad',
            color=color.rgba32(14, 14, 26, 235),
            scale=(1.05, 0.36),
            enabled=False,
        )
        Text(
            parent=self.promo_panel,
            text='Promote the pawn to:',
            origin=(0, 0),
            position=(0, 0.12),
            scale=1.1,
        )
        for index, piece_type in enumerate(PROMOTABLE):
            button = Button(
                parent=self.promo_panel,
                text=piece_type.value.capitalize(),
                scale=(0.21, 0.07),
                position=(-0.36 + (index % 4) * 0.24, 0.0 - (index // 4) * 0.09),
            )
            button.on_click = partial(self._choose_promotion, piece_type)

    # ------------------------------------------------------------ interaction

    def _reset_camera(self) -> None:
        """Return to the default framing of the whole cascade."""
        self.cam_yaw, self.cam_pitch, self.cam_dist = self._default_rig
        self._apply_camera()

    def input(self, key: str) -> None:
        if key == 'scroll up':
            self.cam_dist = _clamp(self.cam_dist * 0.92, 8, 42)
        elif key == 'scroll down':
            self.cam_dist = _clamp(self.cam_dist / 0.92, 8, 42)
        elif key == 'left mouse down':
            # Dragging the empty background orbits the camera; dragging a
            # piece or square never rotates.
            self._drag_orbit = mouse.hovered_entity is None
            self._handle_click(mouse.hovered_entity)
        elif key == 'left mouse up':
            self._drag_orbit = False
        elif key == 'r':
            self._reset_camera()
        elif key == 'escape':
            application.quit()

    def _handle_click(self, hovered) -> None:
        if self.pending_promotion is not None:
            return  # the promotion picker is modal
        if hovered is None:
            self._clear_selection()
            return
        piece = getattr(hovered, 'piece', None)
        square = getattr(hovered, 'square', None)
        if piece is not None:
            if piece.color is self.game.to_move:
                self._select(piece)
            elif self.selected is not None:
                self._try_move(piece.pos)
            return
        if square is not None:
            self._try_move(square)

    def _select(self, piece: Piece) -> None:
        self._clear_selection()
        if self.game.state is not GameState.PLAYING:
            return
        self.selected = piece
        self.selected_moves = {move.to: move for move in self.game.legal_moves(piece)}
        self.select_marker.position = self._world(piece.pos) + Vec3(0, 0.04, 0)
        self.select_marker.enabled = True
        for index, (target, _move) in enumerate(self.selected_moves.items()):
            if index >= len(self.markers):
                break
            marker = self.markers[index]
            marker_color = self._marker_color(piece, target)
            marker.position = self._world(target) + Vec3(0, 0.04, 0)
            marker.base_color = marker_color
            marker.color = marker_color
            # Captures glow as a wider halo so the marker stays visible
            # around the foot of the piece being taken.
            marker.scale = (1.3, 0.05, 1.3) if marker_color is CAPTURE_MARKER else (1.0, 0.06, 1.0)
            marker.enabled = True
            if target[0] != piece.pos[0]:
                # A translucent vertical guide column links a cross-board
                # destination to the selected piece's level.
                column = Entity(
                    model='cube',
                    color=color.rgba32(140, 255, 190, 95),
                    scale=(0.14, abs(target[0] - piece.pos[0]) * LEVEL_GAP, 0.14),
                    position=(
                        marker.position.x,
                        (target[0] + piece.pos[0]) * LEVEL_GAP / 2,
                        marker.position.z,
                    ),
                )
                self.guide_columns.append(column)

    def _marker_color(self, piece: Piece, target: tuple):
        """Green: empty square on the same board; gold: level change;
        red: capture."""
        if target in self.game.grid:
            return CAPTURE_MARKER
        if target[0] != piece.pos[0]:
            return LEVEL_MARKER
        return MOVE_MARKER

    def _try_move(self, target: tuple) -> None:
        if self.selected is None:
            return
        move = self.selected_moves.get(target)
        if move is None:
            self._clear_selection()
            return
        if move.kind is MoveKind.PROMOTION:
            self.pending_promotion = move
            self.promo_panel.enabled = True
            return
        self.game.apply_move(move)
        self._sync()

    def _choose_promotion(self, piece_type: PieceType) -> None:
        if self.pending_promotion is None:
            return
        self.game.apply_move(self.pending_promotion, promotion=piece_type)
        self.pending_promotion = None
        self.promo_panel.enabled = False
        self._sync()

    def _clear_selection(self) -> None:
        self.selected = None
        self.selected_moves = {}
        self.select_marker.enabled = False
        for marker in self.markers:
            marker.enabled = False
        for column in self.guide_columns:
            destroy(column)
        self.guide_columns = []

    def _on_undo(self) -> None:
        if self.pending_promotion is not None:
            return
        if self.game.undo_move():
            self._sync()

    def _on_new_game(self) -> None:
        if self.pending_promotion is not None:
            self.promo_panel.enabled = False
            self.pending_promotion = None
        self.game.reset()
        self._rebuild_piece_entities()
        self._sync()

    # ----------------------------------------------------------------- state

    def _sync(self) -> None:
        """Mirror engine state into the scene after any change."""
        for piece, entity in self._piece_entity_pairs():
            entity.enabled = not piece.captured
            entity.position = self._world(piece.pos)
            if entity.mesh_type is not piece.type:  # promotion changed the piece
                for child in list(entity.children):
                    destroy(child)
                build_piece_mesh(entity, piece.type, piece.color)
                for child in entity.children:
                    child.shader = basic_lighting_shader
                entity.mesh_type = piece.type

        for square in self.squares.values():
            square.color = square.base_color
        if self.game.state is GameState.PLAYING and self.game.in_check:
            king = self.game.kings[self.game.to_move]
            if not king.captured:
                self.squares[king.pos].color = CHECK_SQUARE

        self._clear_selection()
        self.status_text.text = self._status_string()
        self.captured_text.text = self._captured_string()

    def _piece_entity_pairs(self):
        for piece in self.game.pieces:
            entity = self.piece_entities.get(id(piece))
            if entity is not None:
                yield piece, entity

    def _status_string(self) -> str:
        game = self.game
        if game.state is GameState.WHITE_WINS:
            return f'White wins - {game.state_reason}!'
        if game.state is GameState.BLACK_WINS:
            return f'Black wins - {game.state_reason}!'
        if game.state is GameState.DRAW:
            return f'Draw - {game.state_reason}.'
        side = 'White' if game.to_move is Color.WHITE else 'Black'
        if game.in_check:
            return f'{side} to move - CHECK!'
        return f'{side} to move'

    def _captured_string(self) -> str:
        parts = []
        for side in (Color.WHITE, Color.BLACK):
            taken = [
                piece.type.value
                for piece in self.game.pieces
                if piece.color is side and piece.captured
            ]
            name = 'White' if side is Color.WHITE else 'Black'
            parts.append(f"{name}'s losses: {', '.join(taken) if taken else '-'}")
        return '   |   '.join(parts)

    # ---------------------------------------------------------------- camera

    def update(self) -> None:
        if mouse.right or (mouse.left and self._drag_orbit):
            dx = mouse.x - self._last_mouse[0]
            dy = mouse.y - self._last_mouse[1]
            self.cam_yaw += dx * 160
            self.cam_pitch = _clamp(self.cam_pitch - dy * 110, 12, 82)
        self._last_mouse = (mouse.x, mouse.y)

        # Arrow keys rotate the whole scene.
        yaw_input = held_keys['right arrow'] - held_keys['left arrow']
        pitch_input = held_keys['up arrow'] - held_keys['down arrow']
        if yaw_input:
            self.cam_yaw += yaw_input * 100 * time.dt
        if pitch_input:
            self.cam_pitch = _clamp(self.cam_pitch - pitch_input * 70 * time.dt, 12, 82)

        # Breathe the movement highlights so they read as guiding glows.
        self._pulse += time.dt * 3.0
        pulse = 0.94 + 0.06 * sin(self._pulse)
        self.select_marker.scale = (pulse, 0.06, pulse)
        alpha_pulse = 0.9 + 0.1 * sin(self._pulse)
        for marker in self.markers:
            if marker.enabled:
                base = marker.base_color
                marker.color = color.rgba32(
                    int(base[0] * 255),
                    int(base[1] * 255),
                    int(base[2] * 255),
                    int(base[3] * 255 * alpha_pulse),
                )

        self._apply_camera()

    def _apply_camera(self) -> None:
        # ursina's camera.fov is a horizontal fov; derive it from the desired
        # vertical fov so the whole board stack fits whatever the aspect is.
        if camera.fov != self.horizontal_fov:
            camera.fov = self.horizontal_fov

        yaw = radians(self.cam_yaw)
        pitch = radians(self.cam_pitch)
        offset = (
            Vec3(
                sin(yaw) * cos(pitch),
                sin(pitch),
                cos(yaw) * cos(pitch),
            )
            * self.cam_dist
        )
        camera.position = self.cam_center + offset
        camera.look_at(self.cam_center)

    # ------------------------------------------------------------------ misc

    def _smoke_shutdown(self) -> None:
        """CHESS3D_SMOKE support: screenshot + quit, for headless testing."""
        try:
            from panda3d.core import Filename

            base = application.base
            shot = os.environ.get('CHESS3D_SMOKE_SHOT', 'chess3d_smoke.png')
            if base is not None and base.win is not None:
                base.win.saveScreenshot(Filename(shot))
        except Exception:  # noqa: BLE001 - best effort only
            pass
        application.quit()

    def run(self) -> None:
        self._sync()
        if os.environ.get('CHESS3D_SMOKE'):
            # Select after the initial sync, which clears any selection.
            mover = max(self.game.pieces, key=lambda p: len(self.game.legal_moves(p)))
            self._select(mover)
        self.app.run()
