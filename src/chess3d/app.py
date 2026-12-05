"""Single-window Ursina front-end for the 3Dc rules engine.

The original Xaw ``3dchess`` opens four windows (a muster window plus one
window per board); this front-end packs everything into a single window
with the three boards stacked vertically in one scene, framed by a FIXED
camera that reproduces the reference viewport (no orbiting or zooming):

* Left-click a piece of the side to move, then click a highlighted square.
* The left panels carry one minimap per board; the right card shows the
  selected piece's movement; the bottom bars hold the main controls.
"""

from __future__ import annotations

import os
import sys
from functools import partial
from math import cos, radians, sin
from pathlib import Path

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
    invoke,
    mouse,
    time,
    window,
)
from ursina.lights import AmbientLight, DirectionalLight
from ursina.prefabs.sky import Sky
from ursina.shaders.lit_with_shadows_shader import lit_with_shadows_shader
from ursina.shaders.unlit_shader import unlit_shader

from chess3d.engine import PROMOTABLE, Color, Game, GameState, Move, MoveKind, Piece, PieceType
from chess3d.pieces3d import build_piece_mesh

# Softer, cleaner shadows than ursina's defaults: a little more depth bias
# kills the acne around piece bases, and a wider blur reads as soft light.
lit_with_shadows_shader.default_input['shadow_bias'] = 0.003
lit_with_shadows_shader.default_input['shadow_blur'] = 0.008

# --------------------------------------------------------------- fixed camera
# The reference look: a symmetric corner view through a moderate lens, so
# the three boards keep near-identical perspective.  The camera never moves.
CAM_CENTER = Vec3(-0.6, 0.55, 5.9)
CAM_YAW = 219.0
CAM_PITCH = 23.5
CAM_DIST = 35.5
HORIZONTAL_FOV = 46.8

LEVEL_GAP = 2.1  # vertical spacing between board planes
BOARD_DX = 0.0  # boards share the same x-axis alignment
BOARD_DZ = 5.6  # depth offset: the rear of each lower board tucks under the next
BOARD_NAMES = ('Z - Bottom Board', 'Y - Middle Board', 'X - Top Board')

# ------------------------------------------------------------ scene palette
FRAME_RGB = (
    (116, 209, 63),  # Z board: lime glow
    (35, 125, 250),  # Y board: electric blue glow
    (244, 183, 55),  # X board: gold glow
)
FRAME_EDGE_RGB = (
    (190, 255, 145),
    (150, 225, 255),
    (255, 232, 145),
)
CHECK_SQUARE = color.rgb32(190, 60, 55)
SELECT_HALO = color.rgba32(0, 145, 255, 150)
SELECT_CORE = color.rgba32(215, 240, 255, 220)
MOVE_MARKER = color.rgba32(70, 255, 60, 215)
LEVEL_MARKER = color.rgba32(255, 205, 40, 225)
CAPTURE_MARKER = color.rgba32(255, 70, 70, 235)
GUIDE_BEAM = color.rgba32(110, 215, 255, 70)

TEXT_MAIN = color.rgb32(216, 225, 241)
TEXT_DIM = color.rgb32(140, 155, 185)
LABEL_TEXT = color.rgb32(180, 195, 220)
ACCENT_TEXT = (
    color.rgb32(140, 220, 90),
    color.rgb32(90, 160, 255),
    color.rgb32(244, 183, 55),
)
PANEL_EDGE = color.rgba32(70, 130, 255, 220)

PIECE_NAMES = {
    PieceType.KING: 'King',
    PieceType.QUEEN: 'Queen',
    PieceType.BISHOP: 'Bishop',
    PieceType.KNIGHT: 'Knight',
    PieceType.ROOK: 'Rook',
    PieceType.PAWN: 'Pawn',
    PieceType.PRINCE: 'Prince',
    PieceType.PRINCESS: 'Princess',
    PieceType.ABBEY: 'Abbey (Bishop)',
    PieceType.CANNON: 'Cannon (Knight)',
    PieceType.GALLEY: 'Galley (Rook)',
}
MOVE_HINTS = {
    PieceType.KING: ('One step, 26 directions', 'Castles on its own board'),
    PieceType.QUEEN: ('Slides, equal steps on', 'every axis it moves in'),
    PieceType.BISHOP: ('Diagonals, 2D and true 3D', 'May change boards'),
    PieceType.KNIGHT: ('L-shape jump', 'Never changes board'),
    PieceType.ROOK: ('Files, ranks and levels', 'plus vertical diagonals'),
    PieceType.PAWN: ('Forward; double-step start', 'Diagonal capture; promotes'),
    PieceType.PRINCE: ('Moves like the king', 'Own board; never in check'),
    PieceType.PRINCESS: ('Moves like the queen', 'Locked to its own board'),
    PieceType.ABBEY: ('Moves like the bishop', 'Locked to its own board'),
    PieceType.CANNON: (
        'Knight-like jumps, always',
        'changing board: 3 along one',
        'axis, 2-and-1 on the others',
    ),
    PieceType.GALLEY: ('Moves like the rook', 'Locked to its own board'),
}


def _asset(*parts: str) -> str:
    """Path of a bundled asset relative to the game root (source tree or
    PyInstaller bundle); ursina resolves textures via application.asset_folder."""
    return (Path('assets') / Path(*parts)).as_posix()


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


class Chess3D:
    """The game: three stacked boards, click-to-move, one fixed camera."""

    def __init__(self, host_module) -> None:
        # Ursina calls __main__.update()/__main__.input() every frame/event;
        # expose our bound methods there before the engine starts.
        host_module.update = self.update
        host_module.input = self.input

        self.app = Ursina(
            title='3Dc Chess',
            borderless=False,
            fullscreen=False,
            development_mode=False,
            vsync=True,
        )
        window.color = color.rgb32(16, 24, 40)
        # Textures resolve under application.asset_folder; point it at the
        # project root (or the PyInstaller bundle) instead of src/chess3d.
        application.asset_folder = Path(
            getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[2])
        )

        self.game = Game()
        self.selected: Piece | None = None
        self.selected_moves: dict[tuple, Move] = {}
        self.pending_promotion: Move | None = None
        self.piece_entities: dict[int, Entity] = {}
        self._pulse = 0.0

        self._build_scene()
        self._build_ui()
        self._rebuild_piece_entities()
        self._apply_camera()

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

    def _piece_world(self, pos: tuple[int, int, int]) -> Vec3:
        # Pieces sit a hair above the playing plane so their bases never
        # z-fight with the squares (and self-shadow acne at the contact
        # line disappears).
        return self._world(pos) + Vec3(0, 0.025, 0)

    def _build_scene(self) -> None:
        Sky(texture=_asset('sky_gradient.png'))

        Entity(  # glossy dark floor with a faint grid, far below the boards
            model='plane',
            texture=_asset('floor.png'),
            scale=(80, 1, 80),
            position=(0, -2.0, 7.0),
            shader=unlit_shader,
        )

        # Key light: warm sun from above and camera-left, casting soft
        # shadows; plus a cool blue fill and a low ambient so the shadowed
        # sides stay readable.
        self.sun = DirectionalLight(shadows=True, shadow_map_resolution=Vec2(4096, 4096))
        self.sun.position = Vec3(-26, 34, -4)
        self.sun.look_at(Vec3(0, 2.4, 7))
        self.sun.color = color.rgb32(225, 215, 195)
        fill = DirectionalLight(shadows=False)
        fill.position = Vec3(30, 14, -12)
        fill.look_at(Vec3(0, 2.4, 7))
        fill.color = color.rgb32(80, 115, 180)
        # Cool rim light from the camera side so dark pieces keep readable
        # silhouettes against the boards.
        rim = DirectionalLight(shadows=False)
        rim.position = Vec3(-25, 18, -30)
        rim.look_at(Vec3(0, 2.4, 7))
        rim.color = color.rgb32(130, 170, 220)
        AmbientLight(color=color.rgb32(50, 57, 72))

        # Everything board-related hangs under one root so the shadow map
        # bounds stay tight around the cascade.
        self.boards = Entity(name='boards')

        self.squares: dict[tuple, Entity] = {}
        for level in range(3):
            # Smoky translucent glass slab with four thin glowing rim beams,
            # echoing the glass-board look of the reference scene.
            Entity(
                parent=self.boards,
                model='cube',
                color=color.rgba32(*FRAME_RGB[level], 45),
                scale=(8.3, 0.8, 8.3),
                position=(level * BOARD_DX, level * LEVEL_GAP - 0.6, level * BOARD_DZ),
                shader=unlit_shader,
            )
            edge = color.rgb32(*FRAME_EDGE_RGB[level])
            for sx in (-1, 1):
                Entity(  # beams along the file edges
                    parent=self.boards,
                    model='cube',
                    color=edge,
                    scale=(8.44, 0.06, 0.08),
                    position=(
                        level * BOARD_DX,
                        level * LEVEL_GAP - 0.23,
                        level * BOARD_DZ + sx * 4.11,
                    ),
                    shader=unlit_shader,
                )
                Entity(  # beams along the rank edges
                    parent=self.boards,
                    model='cube',
                    color=edge,
                    scale=(0.08, 0.06, 8.44),
                    position=(
                        level * BOARD_DX + sx * 4.11,
                        level * LEVEL_GAP - 0.23,
                        level * BOARD_DZ,
                    ),
                    shader=unlit_shader,
                )
            # Glass columns rising from the board below into this one.
            if level:
                for sx in (-1, 1):
                    cx = level * BOARD_DX + sx * 4.15
                    cz = level * BOARD_DZ - 4.15
                    for scale, col in (
                        ((0.34, LEVEL_GAP - 0.3, 0.34), color.rgba32(*FRAME_RGB[level], 60)),
                        ((0.12, LEVEL_GAP - 0.3, 0.12), color.rgba32(*FRAME_EDGE_RGB[level], 215)),
                    ):
                        Entity(
                            parent=self.boards,
                            model='cube',
                            color=col,
                            scale=scale,
                            position=(cx, level * LEVEL_GAP - LEVEL_GAP / 2 - 0.6, cz),
                            shader=unlit_shader,
                        )
            for rank in range(8):
                for file in range(8):
                    pos = (level, rank, file)
                    name = 'light' if (rank + file) % 2 == 0 else 'dark'
                    variant = (level * 7 + rank * 13 + file * 5) % 4
                    square = Entity(
                        parent=self.boards,
                        model='cube',
                        scale=(1, 0.2, 1),
                        color=color.white,
                        collider='box',
                        position=self._square_world(pos),
                        texture=_asset('squares', f'{name}_{variant}.png'),
                        shader=lit_with_shadows_shader,
                    )
                    square.square = pos
                    square.base_color = color.white
                    self.squares[pos] = square

        # Pooled move/capture markers: flat luminous rings slightly above
        # the squares (no colliders: clicks pass through, no shadow casting).
        self.markers = [
            Entity(
                parent=self.boards,
                model='plane',
                enabled=False,
                scale=(0.98, 1, 0.98),
                color=MOVE_MARKER,
                texture=_asset('marker_ring.png'),
                shader=unlit_shader,
            )
            for _ in range(96)
        ]
        for marker in self.markers:
            marker.hide(0b0001)
        self.select_marker = Entity(
            parent=self.boards,
            model='plane',
            enabled=False,
            scale=(1.04, 1, 1.04),
            color=SELECT_HALO,
            texture=_asset('marker_ring.png'),
            shader=unlit_shader,
        )
        self.select_marker.hide(0b0001)
        self.select_core = Entity(
            parent=self.boards,
            model='plane',
            enabled=False,
            scale=(0.44, 1, 0.44),
            color=SELECT_CORE,
            shader=unlit_shader,
        )
        self.select_core.hide(0b0001)
        self.guide_columns: list[Entity] = []

    def _make_piece_entity(self, piece: Piece) -> Entity:
        # Knights and cannons turn three-quarter to the camera so their
        # profiles read clearly; everything else faces straight ahead.
        profile_yaw = {PieceType.KNIGHT: -45.0, PieceType.CANNON: -45.0}.get(piece.type, 0.0)
        root = Entity(
            parent=self.boards,
            position=self._piece_world(piece.pos),
            rotation_y=profile_yaw + (0 if piece.color is Color.WHITE else 180),
            enabled=not piece.captured,
        )
        root.piece = piece
        root.mesh_type = piece.type
        root.collider = BoxCollider(root, center=Vec3(0, 1.0, 0), size=Vec3(0.85, 2.3, 0.85))
        build_piece_mesh(root, piece.type, piece.color)
        self._decorate_piece(root)
        return root

    def _decorate_piece(self, root: Entity) -> None:
        """Real key/fill/rim lighting for the piece parts, but never in the
        shadow map: that removes self-shadow acne from the lathe bases while
        a soft blob under the piece reads as the contact shadow."""
        for child in root.children:
            child.shader = lit_with_shadows_shader
            child.hide(0b0001)  # invisible to the sun's shadow camera only
        Entity(
            parent=root,
            model='plane',
            scale=(0.52, 1, 0.52),
            position=(0, -0.02, 0),
            texture=_asset('blob_shadow.png'),
            color=color.white,
            shader=unlit_shader,
        ).hide(0b0001)

    def _rebuild_piece_entities(self) -> None:
        for entity in self.piece_entities.values():
            destroy(entity)
        self.piece_entities = {
            id(piece): self._make_piece_entity(piece) for piece in self.game.pieces
        }
        self.sun.update_bounds(self.boards)

    # -------------------------------------------------------------------- UI

    def _panel(self, position, scale, alpha=215, border=None) -> Entity:
        """Translucent navy panel edged with thin border beams.

        Returns an UNSCALED root at ``position``; parent content to the
        root so children are laid out in UI units instead of being
        squashed by the panel scale, and toggling ``root.enabled`` hides
        the borders along with everything else.
        """
        root = Entity(parent=camera.ui, position=position)
        w, h = scale
        t = 0.004
        for sx, sy, sw, sh in (
            (0, h / 2 + t / 2, w + 2 * t, t),
            (0, -h / 2 - t / 2, w + 2 * t, t),
            (w / 2 + t / 2, 0, t, h),
            (-w / 2 - t / 2, 0, t, h),
        ):
            Entity(
                parent=root,
                model='quad',
                color=border or PANEL_EDGE,
                scale=(sw, sh),
                position=(sx, sy),
            )
        Entity(parent=root, model='quad', color=color.rgba32(8, 16, 34, alpha), scale=scale)
        return root

    def _build_ui(self) -> None:
        left = window.top_left
        right = window.top_right

        self._build_logo(left)
        Text(  # title block, top-left like the reference
            parent=camera.ui,
            text='3Dc Chess',
            origin=(-0.5, 0.5),
            position=Vec2(left.x + 0.19, 0.487),
            scale=2.2,
            color=TEXT_MAIN,
        )
        Text(
            parent=camera.ui,
            text='Three Boards. 26 Directions.',
            origin=(-0.5, 0.5),
            position=Vec2(left.x + 0.19, 0.424),
            scale=1.0,
            color=TEXT_DIM,
        )
        self.status_text = Text(
            parent=camera.ui,
            text='',
            origin=(-0.5, 0.5),
            position=Vec2(left.x + 0.19, 0.393),
            scale=0.9,
            color=TEXT_MAIN,
        )

        self._build_minimaps()
        self._build_piece_card()
        self._build_legend(right)
        self._build_bottom_bars(left, right)

        # Promotion picker, restyled to match.
        self.promo_panel = self._panel(Vec2(0, 0), (1.05, 0.36), alpha=240)
        Text(
            parent=self.promo_panel,
            text='Promote the pawn to:',
            origin=(0, 0),
            position=(0, 0.12),
            scale=1.1,
            color=TEXT_MAIN,
        )
        for index, piece_type in enumerate(PROMOTABLE):
            button = Button(
                parent=self.promo_panel,
                text=piece_type.value.capitalize(),
                scale=(0.21, 0.07),
                position=(-0.36 + (index % 4) * 0.24, 0.0 - (index // 4) * 0.09),
                color=color.rgba32(24, 40, 80, 255),
            )
            button.text_entity.color = TEXT_MAIN
            button.on_click = partial(self._choose_promotion, piece_type)
        self.promo_panel.enabled = False

        self._build_help()

    def _build_logo(self, left: Vec2) -> None:
        """Tiny three-level cascade mark beside the title."""
        logo = Entity(parent=camera.ui, position=Vec2(left.x + 0.035, 0.437))
        cell = 0.014
        for i, level in enumerate((0, 1, 2)):  # cascade up and to the right
            bx, by = i * 0.028, i * 0.024
            for rank in range(2):
                for file in range(2):
                    Entity(
                        parent=logo,
                        model='quad',
                        color=color.rgb32(90, 78, 66)
                        if (rank + file) % 2
                        else color.rgb32(198, 176, 142),
                        scale=(cell, cell),
                        position=(bx + file * cell, by - rank * cell),
                    )
            Entity(  # accent underline in the level's glow colour
                parent=logo,
                model='quad',
                color=color.rgb32(*FRAME_EDGE_RGB[level]),
                scale=(cell * 2 + 0.006, 0.004),
                position=(bx + cell / 2, by - 2 * cell - 0.004),
            )

    def _build_minimaps(self) -> None:
        """One small navy panel per board, with a live 8x8 minimap."""
        self.minimap_cells: dict[int, dict[tuple, Entity]] = {}
        self.minimap_dots: dict[int, dict[tuple, Entity]] = {}
        self.minimap_sel: dict[int, Entity] = {}
        panel_w, panel_h = 0.29, 0.235
        cell = 0.020
        for level in (2, 1, 0):  # X top, then Y, then Z
            y_center = 0.25 - (2 - level) * 0.25
            x_center = window.top_left.x + 0.03 + panel_w / 2
            panel = self._panel(
                Vec2(x_center, y_center),
                (panel_w, panel_h),
                border=color.rgb32(*FRAME_EDGE_RGB[level]),
            )
            Text(
                parent=panel,
                text=BOARD_NAMES[level],
                origin=(-0.5, 0.5),
                position=(-panel_w / 2 + 0.015, panel_h / 2 - 0.015),
                scale=1.0,
                color=ACCENT_TEXT[level],
            )
            Entity(  # header separator
                parent=panel,
                model='quad',
                color=PANEL_EDGE,
                scale=(panel_w - 0.03, 0.004),
                position=(0, panel_h / 2 - 0.042),
            )
            cells, dots = {}, {}
            grid_top = panel_h / 2 - 0.055
            for rank in range(8):
                for file in range(8):
                    gx = -0.08 + file * cell + cell / 2
                    gy = grid_top - (7 - rank) * cell - cell / 2
                    base = (
                        color.rgb32(90, 78, 66) if (rank + file) % 2 else color.rgb32(198, 176, 142)
                    )
                    cells[(rank, file)] = Entity(
                        parent=panel,
                        model='quad',
                        color=base,
                        scale=(cell, cell),
                        position=(gx, gy),
                    )
                    dots[(rank, file)] = Entity(
                        parent=panel,
                        model='circle',
                        enabled=False,
                        scale=(0.013, 0.013),
                        position=(gx, gy, -0.01),
                    )
            for rank in range(8):  # rank numbers down the left edge
                Text(
                    parent=panel,
                    text=str(rank + 1),
                    origin=(0, 0),
                    position=(-0.098, grid_top - (7 - rank) * cell - cell / 2),
                    scale=0.7,
                    color=LABEL_TEXT,
                )
            for file in range(8):  # file letters along the bottom
                Text(
                    parent=panel,
                    text='abcdefgh'[file],
                    origin=(0, 0),
                    position=(-0.08 + file * cell + cell / 2, grid_top - 8 * cell - 0.012),
                    scale=0.7,
                    color=LABEL_TEXT,
                )
            selection = Entity(parent=panel, enabled=False, position=(0, 0, -0.005))
            Entity(  # translucent fill keeps the piece dot readable
                parent=selection,
                model='quad',
                color=color.rgba32(0, 145, 255, 110),
                scale=(cell, cell),
            )
            for sx, sy, sw, sh in (
                (0, cell / 2 + 0.002, cell + 0.008, 0.004),
                (0, -cell / 2 - 0.002, cell + 0.008, 0.004),
                (cell / 2 + 0.002, 0, 0.004, cell + 0.008),
                (-cell / 2 - 0.002, 0, 0.004, cell + 0.008),
            ):
                Entity(
                    parent=selection,
                    model='quad',
                    color=color.rgb32(120, 200, 255),
                    scale=(sw, sh),
                    position=(sx, sy),
                )
            self.minimap_sel[level] = selection
            self.minimap_cells[level] = cells
            self.minimap_dots[level] = dots

    def _build_piece_card(self) -> None:
        """Right-hand card describing the selected piece."""
        x_center = window.top_right.x - 0.03 - 0.15
        card = self._panel(Vec2(x_center, 0.29), (0.30, 0.36))
        self.card_title = Text(
            parent=card,
            text='Click a piece',
            origin=(-0.5, 0.5),
            position=(-0.135, 0.155),
            scale=1.15,
            color=TEXT_MAIN,
        )
        self.card_side = Text(
            parent=card,
            text='',
            origin=(-0.5, 0.5),
            position=(-0.135, 0.127),
            scale=0.8,
            color=TEXT_DIM,
        )
        self.card_preview_frame = Entity(  # thin frame around the preview
            parent=card,
            model='quad',
            enabled=False,
            color=PANEL_EDGE,
            scale=(0.152, 0.197),
            position=(0, 0.015, 0.005),
        )
        self.card_preview = Entity(
            parent=card,
            model='quad',
            enabled=False,
            scale=(0.14, 0.185),
            position=(0, 0.015),
        )
        Text(
            parent=card,
            text='Moves:',
            origin=(-0.5, 0.5),
            position=(-0.135, -0.088),
            scale=0.8,
            color=TEXT_DIM,
        )
        self.card_moves = [
            Text(
                parent=card,
                text='',
                origin=(-0.5, 0.5),
                position=(-0.135, -0.109 - i * 0.020),
                scale=0.6,
                color=TEXT_MAIN,
            )
            for i in range(3)
        ]

    def _build_legend(self, right: Vec2) -> None:
        x_center = right.x - 0.03 - 0.15
        legend = self._panel(Vec2(x_center, 0.005), (0.30, 0.22))
        Text(
            parent=legend,
            text='Legend',
            origin=(-0.5, 0.5),
            scale=0.9,
            position=(-0.135, 0.085),
            color=TEXT_DIM,
        )
        entries = (
            (SELECT_HALO, 'Selected piece'),
            (MOVE_MARKER, 'Valid move'),
            (LEVEL_MARKER, 'Other board'),
            (CAPTURE_MARKER, 'Capture'),
        )
        for i, (swatch, label) in enumerate(entries):
            y = 0.035 - i * 0.042
            Entity(
                parent=legend,
                model='quad',
                color=color.rgba32(
                    int(swatch[0] * 255), int(swatch[1] * 255), int(swatch[2] * 255), 255
                ),
                scale=(0.02, 0.016),
                position=(-0.12, y, -0.01),
            )
            Text(
                parent=legend,
                text=label,
                origin=(-0.5, 0.5),
                scale=0.8,
                position=(-0.10, y),
                color=TEXT_MAIN,
            )

    def _build_bottom_bars(self, left: Vec2, right: Vec2) -> None:
        bar_color = color.rgba32(24, 40, 80, 255)

        left_bar = self._panel(Vec2(left.x + 0.03 + 0.676 / 2, -0.449), (0.676, 0.052))
        new_game = Button(
            parent=left_bar,
            text='New Game',
            color=bar_color,
            scale=(0.30, 0.045),
            position=(-0.17, 0),
        )
        new_game.text_entity.color = TEXT_MAIN
        new_game.on_click = self._on_new_game
        undo = Button(
            parent=left_bar,
            text='Undo',
            color=bar_color,
            scale=(0.22, 0.045),
            position=(0.17, 0),
        )
        undo.text_entity.color = TEXT_MAIN
        undo.on_click = self._on_undo
        Entity(
            parent=left_bar, model='quad', color=PANEL_EDGE, scale=(0.004, 0.03), position=(0, 0)
        )

        right_bar = self._panel(Vec2(right.x - 0.03 - 0.492 / 2, -0.449), (0.492, 0.052))
        help_button = Button(
            parent=right_bar,
            text='Help',
            color=bar_color,
            scale=(0.20, 0.045),
            position=(-0.12, 0),
        )
        help_button.text_entity.color = TEXT_MAIN
        help_button.on_click = self._toggle_help
        quit_button = Button(
            parent=right_bar,
            text='Quit',
            color=bar_color,
            scale=(0.20, 0.045),
            position=(0.12, 0),
        )
        quit_button.text_entity.color = TEXT_MAIN
        quit_button.on_click = application.quit

    def _build_help(self) -> None:
        self.help_panel = self._panel(Vec2(0, 0), (0.9, 0.46), alpha=240)
        lines = (
            ('3Dc Chess - Help', TEXT_MAIN, 1.3),
            ('Left-click one of your pieces, then a highlighted square.', TEXT_DIM, 0.85),
            ('Blue: selected   Green: move   Gold: other board   Red: capture', TEXT_MAIN, 0.85),
            ('Win by checkmating the enemy king or capturing both princes.', TEXT_DIM, 0.85),
            ('The Y board plays standard chess; X and Z add the extra nobility:', TEXT_DIM, 0.85),
            (
                'prince, princess, abbey, cannon and galley - all locked to their board.',
                TEXT_DIM,
                0.85,
            ),
        )
        for i, (line, col, scale) in enumerate(lines):
            Text(
                parent=self.help_panel,
                text=line,
                origin=(0, 0.5),
                position=(0, 0.16 - i * 0.05),
                scale=scale,
                color=col,
            )
        close = Button(
            parent=self.help_panel,
            text='Close',
            color=color.rgba32(24, 40, 80, 255),
            scale=(0.2, 0.05),
            position=(0, -0.17),
        )
        close.text_entity.color = TEXT_MAIN
        close.on_click = self._toggle_help
        self.help_panel.enabled = False

    def _toggle_help(self) -> None:
        self.help_panel.enabled = not self.help_panel.enabled

    # ------------------------------------------------------------ interaction

    def input(self, key: str) -> None:
        if key == 'left mouse down':
            self._handle_click(mouse.hovered_entity)
        elif key == 'h':
            self._toggle_help()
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
        self.select_marker.position = self._world(piece.pos) + Vec3(0, 0.02, 0)
        self.select_marker.enabled = True
        self.select_core.position = self._world(piece.pos) + Vec3(0, 0.03, 0)
        self.select_core.enabled = True
        for index, (target, _move) in enumerate(self.selected_moves.items()):
            if index >= len(self.markers):
                break
            marker = self.markers[index]
            marker_color = self._marker_color(piece, target)
            marker.position = self._world(target) + Vec3(0, 0.02, 0)
            marker.base_color = marker_color
            marker.color = marker_color
            # Captures glow as a wider halo so the marker stays visible
            # around the foot of the piece being taken.
            marker.scale = (1.3, 1, 1.3) if marker_color is CAPTURE_MARKER else (0.98, 1, 0.98)
            marker.enabled = True
            if target[0] != piece.pos[0]:
                # A translucent vertical guide beam links a cross-board
                # destination to the selected piece's level.
                column = Entity(
                    parent=self.boards,
                    model='cube',
                    color=GUIDE_BEAM,
                    scale=(0.14, abs(target[0] - piece.pos[0]) * LEVEL_GAP, 0.14),
                    position=(
                        marker.position.x,
                        (target[0] + piece.pos[0]) * LEVEL_GAP / 2,
                        marker.position.z,
                    ),
                    shader=unlit_shader,
                )
                column.hide(0b0001)
                self.guide_columns.append(column)
        self._update_piece_card()
        self._update_minimaps()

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
        self.select_core.enabled = False
        for marker in self.markers:
            marker.enabled = False
        for column in self.guide_columns:
            destroy(column)
        self.guide_columns = []
        self._update_piece_card()
        self._update_minimaps()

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
            entity.position = self._piece_world(piece.pos)
            if entity.mesh_type is not piece.type:  # promotion changed the piece
                for child in list(entity.children):
                    destroy(child)
                build_piece_mesh(entity, piece.type, piece.color)
                self._decorate_piece(entity)
                entity.mesh_type = piece.type

        for square in self.squares.values():
            square.color = square.base_color
        if self.game.state is GameState.PLAYING and self.game.in_check:
            king = self.game.kings[self.game.to_move]
            if not king.captured:
                self.squares[king.pos].color = CHECK_SQUARE

        self._update_piece_card()
        self._update_minimaps()
        self.status_text.text = self._status_string()

    def _piece_entity_pairs(self):
        for piece in self.game.pieces:
            entity = self.piece_entities.get(id(piece))
            if entity is not None:
                yield piece, entity

    def _update_piece_card(self) -> None:
        piece = self.selected
        if piece is None:
            self.card_title.text = 'Click a piece'
            self.card_title.color = TEXT_MAIN
            self.card_side.text = ''
            self.card_preview.enabled = False
            self.card_preview_frame.enabled = False
            for line in self.card_moves:
                line.text = ''
            return
        white = piece.color is Color.WHITE
        side = 'white' if white else 'black'
        self.card_title.text = PIECE_NAMES[piece.type]
        self.card_title.color = color.rgb32(244, 216, 162) if white else color.rgb32(120, 135, 160)
        self.card_side.text = 'White piece' if white else 'Black piece'
        self.card_preview.texture = _asset('previews', f'{piece.type.value}_{side}.png')
        self.card_preview.enabled = True
        self.card_preview_frame.enabled = True
        for line, hint in zip(self.card_moves, MOVE_HINTS[piece.type], strict=False):
            line.text = f'- {hint}'

    def _update_minimaps(self) -> None:
        for level in range(3):
            cells = self.minimap_cells[level]
            dots = self.minimap_dots[level]
            selection = self.minimap_sel[level]
            selection.enabled = False
            check_cell = None
            if self.game.state is GameState.PLAYING and self.game.in_check:
                king = self.game.kings[self.game.to_move]
                if not king.captured and king.pos[0] == level:
                    check_cell = (king.pos[1], king.pos[2])
            for (rank, file), cell in cells.items():
                base = color.rgb32(90, 78, 66) if (rank + file) % 2 else color.rgb32(198, 176, 142)
                if check_cell == (rank, file):
                    base = CHECK_SQUARE
                cell.color = base
                piece = self.game.grid.get((level, rank, file))
                dot = dots[(rank, file)]
                dot.enabled = piece is not None
                if piece is not None:
                    dot.color = (
                        color.rgb32(240, 225, 190)
                        if piece.color is Color.WHITE
                        else color.rgb32(24, 28, 36)
                    )
            if self.selected is not None and self.selected.pos[0] == level:
                gx = -0.08 + self.selected.pos[2] * 0.02 + 0.02 / 2
                gy = 0.0625 - (7 - self.selected.pos[1]) * 0.02 - 0.02 / 2
                selection.position = (gx, gy, -0.005)
                selection.enabled = True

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

    # ----------------------------------------------------------------- update

    def update(self) -> None:
        # Breathe the movement highlights so they read as guiding glows.
        self._pulse += time.dt * 3.0
        pulse = 0.94 + 0.06 * sin(self._pulse)
        self.select_marker.scale = (1.04 * pulse, 1, 1.04 * pulse)
        self.select_core.scale = (0.44 * pulse, 1, 0.44 * pulse)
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

    # ---------------------------------------------------------------- camera

    def _apply_camera(self) -> None:
        """Place the fixed camera.  There is no orbiting or zooming: the
        framing always matches the reference viewport."""
        camera.fov = HORIZONTAL_FOV
        yaw = radians(CAM_YAW)
        pitch = radians(CAM_PITCH)
        offset = (
            Vec3(
                sin(yaw) * cos(pitch),
                sin(pitch),
                cos(yaw) * cos(pitch),
            )
            * CAM_DIST
        )
        camera.position = CAM_CENTER + offset
        camera.look_at(CAM_CENTER)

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
