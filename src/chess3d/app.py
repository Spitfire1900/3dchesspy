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
from math import atan, atan2, cos, degrees, hypot, radians, sin, tan
from pathlib import Path

from panda3d.core import ColorBlendAttrib
from PIL import Image
from ursina import (
    BoxCollider,
    Button,
    Entity,
    Text,
    Texture,
    Ursina,
    Vec2,
    Vec3,
    application,
    camera,
    color,
    curve,
    destroy,
    invoke,
    mouse,
    time,
    window,
)
from ursina.prefabs.sky import Sky
from ursina.shaders.unlit_shader import unlit_shader

from chess3d.engine import PROMOTABLE, Color, Game, GameState, Move, MoveKind, Piece, PieceType
from chess3d.guide import (
    HELP_SECTIONS,
    PIECE_GUIDE,
    PIECE_ORDER,
    lesson_sections,
    wrap,
)
from chess3d.pieces3d import build_piece_mesh
from chess3d.shaders import (
    KEY_DIR,
    glass_shader,
    glow_shader,
    set_camera_position,
    studio_shader,
)

# --------------------------------------------------------------- fixed camera
# The reference look: a symmetric corner view through a moderate lens, so
# the three boards keep near-identical perspective.  The camera never moves.
CAM_CENTER = Vec3(0.83, 2.89, 8.16)
CAM_YAW = 220.5
CAM_PITCH = 24.0
CAM_DIST = 57.5
MIN_DIST = 30.0
MAX_DIST = 85.0
PITCH_MIN = 15.0
PITCH_MAX = 70.0
HORIZONTAL_FOV = 29.6  # minimum horizontal extent
VERTICAL_FOV = 23.0  # minimum vertical extent (stack of 3 boards + margin)

WIDE_BODIES = {PieceType.KNIGHT, PieceType.CANNON, PieceType.GALLEY}
PIECE_SCALE = 1.2  # pieces are drawn bold: nearly a full square wide
SLAB = 8.4  # glass slab edge length (squares span 8)
FLOOR_Y = -2.3
# Horizontal direction shadows fall (away from the key light), unit length.
_sl = hypot(KEY_DIR[0], KEY_DIR[2])
SHADOW_DIR = (-KEY_DIR[0] / _sl, -KEY_DIR[2] / _sl)
PIECE_HEIGHT = {
    PieceType.PAWN: 0.95,
    PieceType.ROOK: 1.30,
    PieceType.KNIGHT: 1.45,
    PieceType.BISHOP: 1.70,
    PieceType.QUEEN: 2.05,
    PieceType.KING: 2.30,
    PieceType.PRINCE: 1.90,
    PieceType.PRINCESS: 1.85,
    PieceType.ABBEY: 1.75,
    PieceType.CANNON: 1.15,
    PieceType.GALLEY: 1.10,
}
LEVEL_GAP = 4.0  # vertical spacing between board planes
BOARD_DX = 0.68  # each level steps sideways...
BOARD_DZ = 7.32  # ...and back, so the cascade steps diagonally across the screen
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


def _asset(*parts: str) -> str:
    """Path of a bundled asset relative to the game root (source tree or
    PyInstaller bundle); ursina resolves textures via application.asset_folder."""
    return (Path('assets') / Path(*parts)).as_posix()


_WHITE: Texture | None = None


def _white_texture() -> Texture:
    global _WHITE
    if _WHITE is None:
        _WHITE = Texture(Image.new('RGBA', (4, 4), (255, 255, 255, 255)))
    return _WHITE


def _glow(entity: Entity, order: int = 20, depth_test: bool = True, xray: bool = False) -> Entity:
    """Make ``entity`` an additive, depth-read-only light sprite."""
    entity.shader = glow_shader
    entity.set_attrib(
        ColorBlendAttrib.make(
            ColorBlendAttrib.M_add, ColorBlendAttrib.O_one, ColorBlendAttrib.O_one
        )
    )
    entity.set_depth_write(False)
    if xray:
        entity.set_depth_test(False)
    entity.set_bin('fixed', order)
    return entity


def _soft(entity: Entity, order: int = 10) -> Entity:
    """Alpha-blended decal (soft shadows): drawn after opaque, never writes depth."""
    entity.set_depth_write(False)
    entity.set_bin('fixed', order)
    return entity


def apply_piece_material(root: Entity, white: bool) -> None:
    """Give every part of a piece the glossy ivory (white) or ebony (black) look."""
    for child in root.children:
        if getattr(child, 'is_pick', False):
            continue
        if child.texture is None:  # lathe meshes: an unbound sampler reads black
            child.texture = _white_texture()
        child.shader = studio_shader
        child.set_shader_input('gloss', 55.0 if white else 220.0)
        child.set_shader_input('spec_amount', 0.5 if white else 1.8)
        child.set_shader_input('reflectivity', 0.15 if white else 0.28)
        child.set_shader_input('rim_amount', 0.22 if white else 0.22)
        child.set_shader_input('exposure', 1.0 if white else 0.85)


_TEX_CACHE: dict = {}
PPU = 1600  # panel texture pixels per UI unit


def _panel_texture(
    w: float, h: float, border_rgb, alpha: int, glow: int = 70
) -> tuple[Texture, float]:
    """Rounded glassy navy panel with a luminous edge; returns (texture, margin in UI units)."""
    key = ('panel', round(w, 4), round(h, 4), tuple(border_rgb), alpha, glow)
    if key in _TEX_CACHE:
        return _TEX_CACHE[key]
    from PIL import ImageDraw, ImageFilter

    m = 22
    pw, ph = int(w * PPU), int(h * PPU)
    img = Image.new('RGBA', (pw + 2 * m, ph + 2 * m), (0, 0, 0, 0))
    radius = max(10, int(min(pw, ph) * 0.09))
    box = (m, m, m + pw, m + ph)
    halo = Image.new('RGBA', img.size, (0, 0, 0, 0))
    ImageDraw.Draw(halo).rounded_rectangle(box, radius, outline=(*border_rgb, glow * 3), width=6)
    halo = halo.filter(ImageFilter.GaussianBlur(7))
    img = Image.alpha_composite(img, halo)
    fill = Image.new('RGBA', img.size, (0, 0, 0, 0))
    grad = Image.new('RGBA', (1, ph))
    for y in range(ph):
        t = y / max(1, ph - 1)
        grad.putpixel(
            (0, y),
            (int(14 - 6 * t), int(26 - 10 * t), int(54 - 20 * t), int(alpha * (1 - 0.15 * t))),
        )
    fill.paste(grad.resize((pw, ph)), (m, m))
    mask = Image.new('L', img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius, fill=255)
    img = Image.alpha_composite(img, Image.composite(fill, Image.new('RGBA', img.size), mask))
    ImageDraw.Draw(img).rounded_rectangle(box, radius, outline=(*border_rgb, 235), width=3)
    tex = Texture(img)
    _TEX_CACHE[key] = (tex, m / PPU)
    return _TEX_CACHE[key]


def _icon_texture(name: str) -> Texture:
    """Small white line icons drawn procedurally (supersampled)."""
    if ('icon', name) in _TEX_CACHE:
        return _TEX_CACHE[('icon', name)]
    from math import pi

    from PIL import ImageDraw

    n, ss = 64, 4
    img = Image.new('RGBA', (n * ss, n * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c, w = n * ss / 2, 5 * ss
    white = (235, 242, 255, 255)
    if name in ('refresh', 'undo'):
        r = 22 * ss
        d.arc(
            (c - r, c - r, c + r, c + r),
            40 if name == 'refresh' else 20,
            330 if name == 'refresh' else 300,
            fill=white,
            width=w,
        )
        ax, ay = c + r * 0.77, c - r * 0.64
        d.polygon(
            [(ax - 10 * ss, ay - 8 * ss), (ax + 12 * ss, ay - 6 * ss), (ax + 4 * ss, ay + 14 * ss)],
            fill=white,
        )
    elif name == 'gear':
        for k in range(8):
            a = k * pi / 4
            x, y = c + 24 * ss * __import__('math').cos(a), c + 24 * ss * __import__('math').sin(a)
            d.ellipse((x - 6 * ss, y - 6 * ss, x + 6 * ss, y + 6 * ss), fill=white)
        d.ellipse((c - 20 * ss, c - 20 * ss, c + 20 * ss, c + 20 * ss), fill=white)
        d.ellipse((c - 9 * ss, c - 9 * ss, c + 9 * ss, c + 9 * ss), fill=(0, 0, 0, 0))
    elif name == 'help':
        d.ellipse(
            (c - 27 * ss, c - 27 * ss, c + 27 * ss, c + 27 * ss),
            outline=(110, 150, 255, 255),
            width=w,
        )
        d.arc((c - 11 * ss, c - 19 * ss, c + 11 * ss, c + 3 * ss), 180, 90, fill=white, width=w)
        d.line((c, c + 3 * ss, c, c + 8 * ss), fill=white, width=w)
        d.ellipse((c - 3 * ss, c + 14 * ss, c + 4 * ss, c + 21 * ss), fill=white)
    elif name == 'quit':
        d.rectangle((c - 24 * ss, c - 24 * ss, c + 4 * ss, c + 24 * ss), outline=white, width=w)
        d.line((c - 4 * ss, c, c + 26 * ss, c), fill=white, width=w)
        d.polygon(
            [(c + 28 * ss, c), (c + 14 * ss, c - 12 * ss), (c + 14 * ss, c + 12 * ss)], fill=white
        )
    tex = Texture(img.resize((n, n), Image.LANCZOS))
    _TEX_CACHE[('icon', name)] = tex
    return tex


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
        try:  # the HUD is laid out for roughly 16:10 and up; don't let it collapse
            from panda3d.core import WindowProperties

            props = WindowProperties()
            props.set_min_size(960, 600)
            application.base.win.request_properties(props)
        except Exception:  # noqa: BLE001 - cosmetic only
            pass
        # Textures resolve under application.asset_folder; point it at the
        # project root (or the PyInstaller bundle) instead of src/chess3d.
        application.asset_folder = Path(
            getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[2])
        )

        self.game = Game()
        self.selected: Piece | None = None
        self.inspected: Piece | None = None  # enemy piece being looked at (no moves)
        self.selected_moves: dict[tuple, Move] = {}
        self.pending_promotion: Move | None = None
        self.piece_entities: dict[int, Entity] = {}
        self._pulse = 0.0
        self._cycle_spot: Vec2 | None = None
        self._cycle_info: tuple[int, int] | None = None

        self._reset_view(apply=False)
        self._rmb_down: Vec2 | None = None
        self._rmb_dragging = False
        self._mmb_last: Vec2 | None = None

        self._build_scene()
        self._build_ui()
        self._rebuild_piece_entities()
        self._apply_camera()

        if os.environ.get('CHESS3D_PROBE'):  # dev aid: print window pixels of squares
            invoke(self._probe, delay=2.0)

        smoke = os.environ.get('CHESS3D_SMOKE')
        if smoke:
            invoke(self._smoke_shutdown, delay=max(0.5, float(smoke)))

    # ------------------------------------------------------------------ scene

    def _world(self, pos: tuple[int, int, int]) -> Vec3:
        """Board coordinates (level, rank, file) to world position.

        The levels cascade diagonally: each board is shifted toward the
        far corner and raised, slightly overlapping the one
        below, like the reference layout.
        """
        level, rank, file = pos
        return Vec3(
            file - 3.5 + level * BOARD_DX,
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
            position=(0, FLOOR_Y, 7.0),
            shader=unlit_shader,
        )

        # Everything board-related hangs under one root.
        self.boards = Entity(name='boards')

        self.squares: dict[tuple, Entity] = {}
        for level in range(3):
            self._build_board_frame(level)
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
                        shader=studio_shader,
                    )
                    square.set_shader_input('gloss', 140.0)
                    square.set_shader_input('spec_amount', 0.55)
                    square.set_shader_input('reflectivity', 0.55 if name == 'dark' else 0.28)
                    square.set_shader_input('rim_amount', 0.0)
                    square.set_shader_input('exposure', 1.45 if name == 'light' else 1.25)
                    square.square = pos
                    square.base_color = color.white
                    self.squares[pos] = square

        # Pooled move/capture markers: luminous neon tiles slightly above
        # the squares (no colliders: clicks pass through).
        self.markers = [
            _glow(
                Entity(
                    parent=self.boards,
                    model='plane',
                    enabled=False,
                    scale=(0.98, 1, 0.98),
                    color=MOVE_MARKER,
                    texture=_asset('marker_glow.png'),
                ),
                order=30,
                xray=True,
            )
            for _ in range(96)
        ]
        self.select_marker = _glow(
            Entity(
                parent=self.boards,
                model='plane',
                enabled=False,
                scale=(1.04, 1, 1.04),
                color=SELECT_HALO,
                texture=_asset('marker_glow.png'),
            ),
            order=31,
            xray=True,
        )
        self.select_core = _glow(
            Entity(
                parent=self.boards,
                model='plane',
                enabled=False,
                scale=(1.7, 1, 1.7),
                color=SELECT_CORE,
                texture=_asset('glow.png'),
            ),
            order=29,
        )
        self.guide_columns: list[Entity] = []

    def _build_board_frame(self, level: int) -> None:
        """Glass slab, neon rim beams, pillars and the light pool on the floor."""
        base_y = level * LEVEL_GAP
        cx, cz = level * BOARD_DX, level * BOARD_DZ
        rgb, edge_rgb = FRAME_RGB[level], FRAME_EDGE_RGB[level]
        half = SLAB / 2

        slab = Entity(
            parent=self.boards,
            model='cube',
            color=color.rgba32(*rgb, 38),
            scale=(SLAB, 0.8, SLAB),
            position=(cx, base_y - 0.6, cz),
            shader=glass_shader,
        )
        slab.set_shader_input('edge_color', Vec3(*(c / 255 for c in edge_rgb)))
        slab.set_shader_input('edge_power', 2.0)

        # Pool of coloured light on the floor, directly beneath the board.
        _glow(
            Entity(
                parent=self.boards,
                model='plane',
                texture=_asset('glow.png'),
                color=color.rgba32(*rgb, 120),
                scale=(15, 1, 15),
                position=(cx, FLOOR_Y + 0.02, cz),
            ),
            order=2,
            depth_test=True,
        )

        for y_off, thickness, alpha, halo in (
            (-0.2, 0.07, 255, 0.55),  # top rim: bright
            (-1.0, 0.05, 150, 0.30),  # underside rim: softer
        ):
            for sx in (-1, 1):
                for scale, pos in (
                    ((SLAB + 0.1, thickness, 0.09), (cx, cz + sx * half)),
                    ((0.09, thickness, SLAB + 0.1), (cx + sx * half, cz)),
                ):
                    if scale[0] > scale[2]:
                        position = Vec3(cx, base_y + y_off, pos[1])
                    else:
                        position = Vec3(pos[0], base_y + y_off, cz)
                    beam = Entity(
                        parent=self.boards,
                        model='cube',
                        color=color.rgba32(*edge_rgb, alpha),
                        scale=scale,
                        position=position,
                        shader=unlit_shader,
                    )
                    beam.set_depth_write(True)
                    # Additive bloom sleeve around the beam.
                    _glow(
                        Entity(
                            parent=self.boards,
                            model='cube',
                            color=color.rgba32(*rgb, int(255 * halo * 0.45)),
                            scale=(
                                scale[0] + (0.0 if scale[0] > scale[2] else 0.34),
                                thickness + 0.34,
                                scale[2] + (0.34 if scale[0] > scale[2] else 0.0),
                            ),
                            position=position,
                            texture=_asset('glow_square.png'),
                        ),
                        order=3,
                    )
        # Corner pillars joining this board to the one below it.
        if level:
            for sx in (-1, 1):
                px = cx + sx * half
                pz = cz - half
                height = LEVEL_GAP - 0.2
                pillar_y = base_y - LEVEL_GAP / 2 - 0.6
                Entity(
                    parent=self.boards,
                    model='cube',
                    color=color.rgba32(*rgb, 40),
                    scale=(0.30, height, 0.30),
                    position=(px, pillar_y, pz),
                    shader=glass_shader,
                ).set_shader_input('edge_color', Vec3(*(c / 255 for c in edge_rgb)))
                Entity(
                    parent=self.boards,
                    model='cube',
                    color=color.rgba32(*edge_rgb, 235),
                    scale=(0.08, height, 0.08),
                    position=(px, pillar_y, pz),
                    shader=unlit_shader,
                )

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
        root.scale = PIECE_SCALE
        root.piece = piece
        root.mesh_type = piece.type
        build_piece_mesh(root, piece.type, piece.color)
        self._decorate_piece(root)
        self._add_pick_colliders(root)
        return root

    def _add_pick_colliders(self, root: Entity) -> None:
        """Tight click targets: a flat disc for the base plus a slim body box
        sized to the piece, so tall boxes never swallow clicks meant for the
        pieces and squares behind them."""
        height = PIECE_HEIGHT[root.piece.type]
        wide = root.piece.type in WIDE_BODIES
        body_w = 0.66 if wide else 0.44
        for center, size in (
            (Vec3(0, 0.09, 0), Vec3(0.74, 0.18, 0.74)),
            (Vec3(0, 0.18 + (height - 0.18) / 2, 0), Vec3(body_w, height - 0.18, body_w)),
        ):
            pick = Entity(parent=root)
            pick.is_pick = True
            pick.piece = root.piece
            pick.collider = BoxCollider(pick, center=center, size=size)

    def _decorate_piece(self, root: Entity) -> None:
        """Glossy ivory / ebony material, plus a soft contact shadow stretched
        away from the key light (a cheap, driver-proof stand-in for shadow maps)."""
        apply_piece_material(root, root.piece.color is Color.WHITE)
        height = PIECE_HEIGHT[root.piece.type]
        shadow = Entity(
            parent=root,
            model='plane',
            texture=_asset('shadow_soft.png'),
            color=color.rgba32(0, 0, 8, 130),
            shader=unlit_shader,
        )
        shadow.is_shadow = True
        dx, dz = SHADOW_DIR
        shadow.world_rotation_y = degrees(atan2(dx, dz))
        shadow.scale = (0.78 + height * 0.10, 1, 0.80 + height * 0.80)
        shadow.world_position = root.world_position + Vec3(dx, 0.012 - 0.025, dz) * (
            0.12 + height * 0.30
        )
        _soft(shadow, order=10)

    def _rebuild_piece_entities(self) -> None:
        for entity in self.piece_entities.values():
            destroy(entity)
        self.piece_entities = {
            id(piece): self._make_piece_entity(piece) for piece in self.game.pieces
        }

    # -------------------------------------------------------------------- UI

    def _panel(self, position, scale, alpha=215, border=None, modal=False) -> Entity:
        """Rounded glass panel with a glowing edge.

        Returns an UNSCALED root at ``position``; parent content to the root
        so children are laid out in UI units, and toggling ``root.enabled``
        hides everything together.
        """
        root = Entity(parent=camera.ui, position=position)
        w, h = scale
        if modal:
            # Draw above the whole HUD, dim what is behind it and swallow clicks.
            root.z = -5
            Entity(
                parent=root,
                model='quad',
                color=color.rgba32(4, 8, 20, 225),
                scale=(4, 4),
                z=0.5,
                collider='box',
            )
        rgb = border if border is not None else (70, 130, 255)
        rgb = tuple(
            int(round(rgb[i] * 255)) if max(rgb[0], rgb[1], rgb[2]) <= 1.0 else int(rgb[i])
            for i in range(3)
        )
        tex, margin = _panel_texture(w, h, rgb, alpha)
        Entity(
            parent=root,
            model='quad',
            texture=tex,
            scale=(w + 2 * margin, h + 2 * margin),
            z=0.01,
        )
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
            position=Vec2(left.x + 0.215, 0.393),
            scale=1.0,
            color=TEXT_MAIN,
        )
        self.turn_dot = Entity(  # side-to-move chip beside the status line
            parent=camera.ui,
            model='circle',
            position=Vec2(left.x + 0.198, 0.382),
            scale=0.016,
            color=color.rgb32(244, 236, 214),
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

        self._build_lesson()
        self._build_help()
        self._build_settings()
        self._anchor_ui()

    def _anchor_ui(self) -> None:
        """Group edge-hugging HUD pieces under anchors so they can follow the
        window edges when the aspect ratio changes."""
        self._ui_ref_left = window.top_left.x
        self._ui_ref_right = window.top_right.x
        self._ui_left = Entity(parent=camera.ui)
        self._ui_right = Entity(parent=camera.ui)
        for child in list(camera.ui.children):
            if child in (self._ui_left, self._ui_right) or not isinstance(child, Entity):
                continue
            if child.x < -0.2:
                child.parent = self._ui_left
            elif child.x > 0.2:
                child.parent = self._ui_right
        self._layout_aspect = None
        self._relayout()

    def _relayout(self) -> None:
        aspect = window.aspect_ratio
        if aspect == self._layout_aspect:
            return
        self._layout_aspect = aspect
        self._ui_left.x = window.top_left.x - self._ui_ref_left
        self._ui_right.x = window.top_right.x - self._ui_ref_right
        self._apply_camera()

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
                        collider='box',
                    )
                    cells[(rank, file)].square = (level, rank, file)
                    dots[(rank, file)] = Entity(
                        parent=panel,
                        model='quad',
                        enabled=False,
                        scale=(0.0175, 0.022),
                        position=(gx, gy + 0.001, -0.01),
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
        """Right-hand card: a high-level summary of the selected / inspected piece,
        with a button that opens the full lesson (or the help when idle)."""
        x_center = window.top_right.x - 0.03 - 0.15
        card = self._panel(Vec2(x_center, 0.23), (0.30, 0.48))
        left_x = -0.135
        self.card_title = Text(
            parent=card,
            text='Click a piece',
            origin=(-0.5, 0.5),
            position=(left_x, 0.215),
            scale=1.15,
            color=TEXT_MAIN,
        )
        self.card_side = Text(
            parent=card,
            text='',
            origin=(-0.5, 0.5),
            position=(left_x, 0.187),
            scale=0.8,
            color=TEXT_DIM,
        )
        self.card_preview_frame = Entity(  # thin frame around the preview
            parent=card,
            model='quad',
            enabled=False,
            color=color.rgba32(10, 20, 44, 255),
            scale=(0.137, 0.177),
            position=(0, 0.085, 0.005),
        )
        self.card_preview = Entity(
            parent=card,
            model='quad',
            enabled=False,
            scale=(0.125, 0.165),
            position=(0, 0.085),
        )
        self.card_role = Text(  # one-line "what is it for"
            parent=card,
            text='',
            origin=(-0.5, 0.5),
            position=(left_x, -0.012),
            scale=0.66,
            color=color.rgb32(120, 200, 255),
        )
        self.card_moves = [  # the movement summary, a few short lines
            Text(
                parent=card,
                text='',
                origin=(-0.5, 0.5),
                position=(left_x, -0.07 - i * 0.021),
                scale=0.66,
                color=TEXT_MAIN,
            )
            for i in range(3)
        ]
        self.card_reach = Text(
            parent=card,
            text='',
            origin=(-0.5, 0.5),
            position=(left_x, -0.142),
            scale=0.66,
            color=TEXT_DIM,
        )
        self.card_more = Button(
            parent=card,
            text='Learn more',
            color=color.rgba32(30, 90, 200, 255),
            highlight_color=color.rgba32(60, 120, 230, 255),
            scale=(0.27, 0.036),
            position=(0, -0.188),
        )
        self.card_more.text_entity.color = TEXT_MAIN
        self.card_more.on_click = self._on_card_more
        self.card_hint = Text(  # "click again" cycling hint
            parent=card,
            text='',
            origin=(-0.5, 0.5),
            position=(left_x, -0.222),
            scale=0.55,
            color=color.rgb32(120, 200, 255),
        )

    def _build_legend(self, right: Vec2) -> None:
        x_center = right.x - 0.03 - 0.15
        legend = self._panel(Vec2(x_center, -0.135), (0.30, 0.24))
        Text(
            parent=legend,
            text='Legend',
            origin=(-0.5, 0.5),
            scale=0.9,
            position=(-0.135, 0.098),
            color=TEXT_DIM,
        )
        entries = (
            (SELECT_HALO, 'Selected piece'),
            (MOVE_MARKER, 'Valid move'),
            (LEVEL_MARKER, 'Other board'),
            (CAPTURE_MARKER, 'Capture'),
        )
        for i, (swatch, label) in enumerate(entries):
            y = 0.05 - i * 0.043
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

    def _bar_button(self, parent, label, icon, x, width, on_click) -> Button:
        button = Button(
            parent=parent,
            text='',
            color=color.rgba32(0, 0, 0, 0),
            highlight_color=color.rgba32(70, 120, 255, 70),
            pressed_color=color.rgba32(70, 120, 255, 120),
            scale=(width, 0.044),
            position=(x, 0),
        )
        Entity(
            parent=parent,
            model='quad',
            texture=_icon_texture(icon),
            scale=(0.032, 0.032),
            position=(x - width / 2 + 0.034, 0, -0.01),
        )
        Text(
            parent=parent,
            text=label,
            origin=(-0.5, 0),
            position=(x - width / 2 + 0.062, 0, -0.01),
            scale=1.05,
            color=TEXT_MAIN,
        )
        button.on_click = on_click
        return button

    def _build_bottom_bars(self, left: Vec2, right: Vec2) -> None:
        def divider(parent, x):
            Entity(
                parent=parent, model='quad', color=PANEL_EDGE, scale=(0.002, 0.03), position=(x, 0)
            )

        left_bar = self._panel(Vec2(left.x + 0.03 + 0.676 / 2, -0.449), (0.676, 0.056))
        self._bar_button(left_bar, 'New Game', 'refresh', -0.225, 0.215, self._on_new_game)
        divider(left_bar, -0.112)
        self._bar_button(left_bar, 'Undo', 'undo', -0.015, 0.18, self._on_undo)
        divider(left_bar, 0.078)
        self._bar_button(left_bar, 'Settings', 'gear', 0.2, 0.22, self._toggle_settings)

        right_bar = self._panel(Vec2(right.x - 0.03 - 0.492 / 2, -0.449), (0.492, 0.056))
        self._bar_button(right_bar, 'Help', 'help', -0.12, 0.2, self._toggle_help)
        divider(right_bar, 0.0)
        self._bar_button(right_bar, 'Quit', 'quit', 0.12, 0.2, application.quit)

    def _build_settings(self) -> None:
        self.settings = {'animations': True, 'guides': True, 'glow': True}
        self.settings_panel = self._panel(Vec2(0, 0.02), (0.56, 0.34), alpha=244)
        Text(
            parent=self.settings_panel,
            text='Settings',
            origin=(0, 0.5),
            position=(0, 0.14),
            scale=1.3,
            color=TEXT_MAIN,
        )
        rows = (
            ('animations', 'Animate moves'),
            ('guides', 'Cross-board light beams'),
            ('glow', 'Pulsing highlights'),
        )
        self.settings_buttons = {}
        for i, (key, label) in enumerate(rows):
            y = 0.065 - i * 0.07
            Text(
                parent=self.settings_panel,
                text=label,
                origin=(-0.5, 0),
                position=(-0.24, y),
                scale=1.0,
                color=TEXT_MAIN,
            )
            button = Button(
                parent=self.settings_panel,
                text='On',
                scale=(0.12, 0.045),
                position=(0.17, y),
                color=color.rgba32(30, 90, 200, 255),
            )
            button.on_click = partial(self._toggle_setting, key)
            self.settings_buttons[key] = button
        close = Button(
            parent=self.settings_panel,
            text='Close',
            color=color.rgba32(24, 40, 80, 255),
            scale=(0.2, 0.045),
            position=(0, -0.135),
        )
        close.on_click = self._toggle_settings
        self.settings_panel.enabled = False

    def _toggle_settings(self) -> None:
        self.settings_panel.enabled = not self.settings_panel.enabled

    def _toggle_setting(self, key: str) -> None:
        self.settings[key] = not self.settings[key]
        button = self.settings_buttons[key]
        button.text = 'On' if self.settings[key] else 'Off'
        button.color = (
            color.rgba32(30, 90, 200, 255) if self.settings[key] else color.rgba32(60, 66, 84, 255)
        )
        if key == 'guides' and self.selected is not None:
            piece = self.selected
            self._select(piece)

    # --------------------------------------------------------------- help
    # Both overlays are laid out for a 1.3 x 0.8 panel; the minimum window
    # (960x600, aspect 1.6) leaves 1.6 x 1.0 of UI space.

    HELP_W, HELP_H = 1.3, 0.8
    BODY_WRAP = 84  # characters per line at body text scale 0.85

    def _nav_button(self, parent, label, position, scale, on_click, tint=(24, 40, 80)) -> Button:
        button = Button(
            parent=parent,
            text=label,
            color=color.rgba32(*tint, 255),
            highlight_color=color.rgba32(60, 100, 200, 255),
            scale=scale,
            position=position,
        )
        button.text_entity.color = TEXT_MAIN
        button.on_click = on_click
        return button

    def _build_help(self) -> None:
        w, h = self.HELP_W, self.HELP_H
        self.help_panel = self._panel(Vec2(0, 0), (w, h), alpha=252, modal=True)
        panel = self.help_panel
        Text(
            parent=panel,
            text='3Dc Chess - Help',
            origin=(-0.5, 0.5),
            position=(-w / 2 + 0.04, h / 2 - 0.035),
            scale=1.5,
            color=TEXT_MAIN,
        )
        Text(
            parent=panel,
            text='New here? Close this and just play - White moves first. Reopen with H.',
            origin=(-0.5, 0.5),
            position=(-w / 2 + 0.04, h / 2 - 0.09),
            scale=0.75,
            color=TEXT_DIM,
        )
        self.help_tabs: list[Button] = []
        for i, section in enumerate(HELP_SECTIONS):
            tab = self._nav_button(
                panel,
                section.title,
                (-w / 2 + 0.04 + 0.16, 0.225 - i * 0.062),
                (0.32, 0.05),
                partial(self._set_help_section, i),
            )
            self.help_tabs.append(tab)
        self.help_heading = Text(
            parent=panel,
            text='',
            origin=(-0.5, 0.5),
            position=(-0.24, 0.25),
            scale=1.25,
            color=color.rgb32(244, 216, 162),
        )
        self.help_body = Text(
            parent=panel,
            text='',
            origin=(-0.5, 0.5),
            position=(-0.24, 0.2),
            scale=0.85,
            color=TEXT_MAIN,
        )
        # Piece buttons, shown on the "The Pieces" page only.
        self.help_piece_buttons: list[Button] = []
        for i, piece_type in enumerate(PIECE_ORDER):
            button = self._nav_button(
                panel,
                PIECE_GUIDE[piece_type].name,
                (-0.135 + (i % 4) * 0.215, -0.1 - (i // 4) * 0.06),
                (0.2, 0.05),
                partial(self._open_lesson, piece_type, True),
                tint=(30, 90, 200),
            )
            self.help_piece_buttons.append(button)
        self._nav_button(
            panel,
            'Previous',
            (-0.15, -h / 2 + 0.045),
            (0.22, 0.05),
            partial(self._step_help, -1),
        )
        self._nav_button(
            panel,
            'Next >',
            (0.1, -h / 2 + 0.045),
            (0.22, 0.05),
            partial(self._step_help, 1),
        )
        self._nav_button(
            panel,
            'Close',
            (0.45, -h / 2 + 0.045),
            (0.22, 0.05),
            self._toggle_help,
        )
        self._help_index = 0
        self._set_help_section(0)
        self.help_panel.enabled = False

    def _set_help_section(self, index: int) -> None:
        self._help_index = index % len(HELP_SECTIONS)
        section = HELP_SECTIONS[self._help_index]
        for i, tab in enumerate(self.help_tabs):
            active = i == self._help_index
            tab.color = color.rgba32(30, 90, 200, 255) if active else color.rgba32(24, 40, 80, 255)
        self.help_heading.text = section.title
        self.help_body.text = wrap(section.body, self.BODY_WRAP)
        for button in self.help_piece_buttons:
            button.enabled = section.key == 'pieces'

    def _step_help(self, step: int) -> None:
        self._set_help_section(self._help_index + step)

    def _toggle_help(self) -> None:
        self.lesson_panel.enabled = False
        self.help_panel.enabled = not self.help_panel.enabled

    # ------------------------------------------------------- piece lessons

    def _build_lesson(self) -> None:
        w, h = self.HELP_W, self.HELP_H
        self.lesson_panel = self._panel(Vec2(0, 0), (w, h), alpha=252, modal=True)
        panel = self.lesson_panel
        self._lesson_type = PieceType.KING
        self._lesson_white = True
        self._lesson_tab = 0
        left_x = -w / 2 + 0.04
        self.lesson_frame = Entity(
            parent=panel,
            model='quad',
            color=color.rgba32(10, 20, 44, 255),
            scale=(0.272, 0.352),
            position=(-0.49, 0.17, 0.005),
        )
        self.lesson_preview = Entity(
            parent=panel, model='quad', scale=(0.26, 0.34), position=(-0.49, 0.17)
        )
        self.lesson_facts = Text(
            parent=panel,
            text='',
            origin=(-0.5, 0.5),
            position=(left_x, -0.045),
            scale=0.75,
            color=TEXT_MAIN,
        )
        self.lesson_title = Text(
            parent=panel,
            text='',
            origin=(-0.5, 0.5),
            position=(-0.3, h / 2 - 0.035),
            scale=1.8,
            color=TEXT_MAIN,
        )
        self.lesson_role = Text(
            parent=panel,
            text='',
            origin=(-0.5, 0.5),
            position=(-0.3, h / 2 - 0.1),
            scale=0.9,
            color=color.rgb32(120, 200, 255),
        )
        self.lesson_tabs: list[Button] = []
        for i, name in enumerate(('How it moves', 'Special rules', 'Tips')):
            self.lesson_tabs.append(
                self._nav_button(
                    panel,
                    name,
                    (-0.17 + i * 0.27, 0.23),
                    (0.26, 0.05),
                    partial(self._set_lesson_tab, i),
                )
            )
        self.lesson_body = Text(
            parent=panel,
            text='',
            origin=(-0.5, 0.5),
            position=(-0.3, 0.17),
            scale=1.0,
            color=TEXT_MAIN,
        )
        self._nav_button(
            panel, 'Prev piece', (-0.49, -0.2), (0.26, 0.045), partial(self._step_lesson, -1)
        )
        self._nav_button(
            panel, 'Next piece >', (-0.49, -0.255), (0.26, 0.045), partial(self._step_lesson, 1)
        )
        self._nav_button(
            panel, 'All help', (-0.1, -h / 2 + 0.045), (0.22, 0.05), self._lesson_to_help
        )
        self._nav_button(panel, 'Close', (0.2, -h / 2 + 0.045), (0.22, 0.05), self._toggle_lesson)
        self.lesson_panel.enabled = False

    def _open_lesson(self, piece_type: PieceType, white: bool = True) -> None:
        self.help_panel.enabled = False
        self.settings_panel.enabled = False
        self._lesson_type = piece_type
        self._lesson_white = white
        self._lesson_tab = 0
        self._refresh_lesson()
        self.lesson_panel.enabled = True

    def _refresh_lesson(self) -> None:
        lesson = PIECE_GUIDE[self._lesson_type]
        side = 'white' if self._lesson_white else 'black'
        self.lesson_preview.texture = _asset('previews', f'{self._lesson_type.value}_{side}.png')
        self.lesson_title.text = lesson.name
        self.lesson_role.text = lesson.role
        facts = [f'Boards: {lesson.reach}']
        if lesson.like:
            facts.append(f'Like: {lesson.like}')
        self.lesson_facts.text = '\n'.join(facts)
        sections = lesson_sections(lesson)
        for i, tab in enumerate(self.lesson_tabs):
            active = i == self._lesson_tab
            tab.color = color.rgba32(30, 90, 200, 255) if active else color.rgba32(24, 40, 80, 255)
        self.lesson_body.text = wrap(sections[self._lesson_tab][1], self.BODY_WRAP - 10)

    def _set_lesson_tab(self, index: int) -> None:
        self._lesson_tab = index
        self._refresh_lesson()

    def _step_lesson(self, step: int) -> None:
        index = PIECE_ORDER.index(self._lesson_type)
        self._lesson_type = PIECE_ORDER[(index + step) % len(PIECE_ORDER)]
        self._lesson_tab = 0
        self._refresh_lesson()

    def _toggle_lesson(self) -> None:
        self.lesson_panel.enabled = not self.lesson_panel.enabled

    def _lesson_to_help(self) -> None:
        self.lesson_panel.enabled = False
        self._set_help_section(
            HELP_SECTIONS.index(next(s for s in HELP_SECTIONS if s.key == 'pieces'))
        )
        self.help_panel.enabled = True

    def _on_card_more(self) -> None:
        piece = self.selected or self.inspected
        if piece is None:
            self._set_help_section(0)
            self.help_panel.enabled = True
        else:
            self._open_lesson(piece.type, piece.color is Color.WHITE)

    def _modal_open(self) -> bool:
        return self.help_panel.enabled or self.settings_panel.enabled or self.lesson_panel.enabled

    # ------------------------------------------------------------ interaction

    def input(self, key: str) -> None:
        if key == 'left mouse down':
            self._handle_click(mouse.hovered_entity)
        elif key == 'right mouse down':
            # Right-click still means "move through"; a drag orbits instead,
            # so the click is decided on release.
            self._rmb_down = Vec2(mouse.position[0], mouse.position[1])
            self._rmb_dragging = False
        elif key == 'right mouse up':
            if self._rmb_down is not None and not self._rmb_dragging:
                self._handle_click(mouse.hovered_entity, through=True)
            self._rmb_down = None
            self._rmb_dragging = False
        elif key == 'middle mouse down':
            self._mmb_last = Vec2(mouse.position[0], mouse.position[1])
        elif key == 'middle mouse up':
            self._mmb_last = None
        elif key in ('scroll up', 'scroll down'):
            if not self._modal_open():
                factor = 0.9 if key == 'scroll up' else 1 / 0.9
                self.cam_dist = min(MAX_DIST, max(MIN_DIST, self.cam_dist * factor))
                self._apply_camera()
        elif key in ('r', 'home'):
            self._reset_view()
        elif key == 'h':
            self._toggle_help()
        elif key == 'escape':
            if self.lesson_panel.enabled:
                self._toggle_lesson()
            elif self.settings_panel.enabled:
                self._toggle_settings()
            elif self.help_panel.enabled:
                self._toggle_help()
            else:
                application.quit()

    def _ui_point(self, world: Vec3) -> Vec2 | None:
        """Project a world point to camera.ui coordinates (None if behind the camera)."""
        if not hasattr(self, '_projector'):
            self._projector = Entity(parent=self.boards, enabled=True)
        self._projector.position = world
        return self._projector.screen_position

    def _target_under_cursor(self) -> tuple | None:
        """The legal destination whose marker footprint is under the cursor.

        Markers are drawn see-through, so a target hidden behind a piece is still
        visible and must still be clickable; this picks by screen footprint
        instead of by 3D collider.  The nearest-to-cursor footprint wins."""
        if self.selected is None:
            return None
        cursor = mouse.position
        best, best_d = None, 1e9
        for target in self.selected_moves:
            centre = self._world(target)
            quad = [
                self._ui_point(centre + Vec3(dx * 0.46, 0.02, dz * 0.46))
                for dx, dz in ((-1, -1), (1, -1), (1, 1), (-1, 1))
            ]
            if any(q is None for q in quad):
                continue
            inside = True
            sign = 0
            for i in range(4):
                a, b = quad[i], quad[(i + 1) % 4]
                cross = (b.x - a.x) * (cursor.y - a.y) - (b.y - a.y) * (cursor.x - a.x)
                if cross != 0:
                    if sign == 0:
                        sign = 1 if cross > 0 else -1
                    elif (cross > 0) != (sign > 0):
                        inside = False
                        break
            if inside:
                mid = self._ui_point(centre)
                d = (mid - cursor).length() if mid is not None else 0
                if d < best_d:
                    best, best_d = target, d
        return best

    def _own_pieces_under_cursor(self) -> list[Piece]:
        """Your pieces whose colliders lie along the mouse ray, nearest first."""
        seen: set[int] = set()
        found: list[Piece] = []
        for hit in mouse.collisions:
            entity = hit.entity
            piece = getattr(entity, 'piece', None)
            if piece is None and getattr(entity, 'square', None) is not None:
                piece = self.game.grid.get(entity.square)
            if piece is None or id(piece) in seen:
                continue
            seen.add(id(piece))
            if piece.color is self.game.to_move:
                found.append(piece)
        return found

    def _select_with_cycling(self, piece: Piece) -> None:
        """Select ``piece``; clicking the same spot again steps to the next of your
        pieces behind it along the line of sight, so occluded pieces stay reachable."""
        stack = self._own_pieces_under_cursor()
        spot = Vec2(mouse.position[0], mouse.position[1])
        info = None
        if len(stack) > 1 and stack[0] is piece:
            again = (
                self._cycle_spot is not None
                and (spot - self._cycle_spot).length() < 0.012
                and self.selected in stack
            )
            if again:
                piece = stack[(stack.index(self.selected) + 1) % len(stack)]
            self._cycle_spot = spot
            info = (stack.index(piece) + 1, len(stack))
        else:
            self._cycle_spot = None
        self._select(piece)
        self._cycle_info = info
        self._update_piece_card()

    def _handle_click(self, hovered, through: bool = False) -> None:
        if self.pending_promotion is not None or self._modal_open():
            return  # promotion picker, help, lessons and settings are modal
        if hovered is None:
            self._clear_selection()
            return
        # Destination markers are see-through, so a legal target remains clickable
        # even when a piece stands in front of it.  A click lands on the marker
        # unless it hits one of your own other pieces (that re-selects, as usual);
        # right-click always goes through.
        target = self._target_under_cursor() if not isinstance(hovered, Button) else None
        if target is not None:
            front = getattr(hovered, 'piece', None)
            if front is None and getattr(hovered, 'square', None) is not None:
                front = self.game.grid.get(hovered.square)
            own_front = (
                front is not None
                and front.color is self.game.to_move
                and front is not self.selected
            )
            if through or not own_front:
                self._try_move(target)
                return
        piece = getattr(hovered, 'piece', None)
        square = getattr(hovered, 'square', None)
        if piece is None and square is not None:
            # A square (3D or minimap cell) that holds a piece acts as that piece.
            piece = self.game.grid.get(square)
        if piece is not None:
            if piece.color is self.game.to_move:
                self._select_with_cycling(piece)
            elif self.selected is not None:
                self._try_move(piece.pos)
            else:
                self._inspect(piece)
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
            if target[0] != piece.pos[0] and self.settings['guides']:
                # A translucent vertical guide beam links a cross-board
                # destination to the selected piece's level.
                beam_color = marker_color if marker_color is not CAPTURE_MARKER else LEVEL_MARKER
                column = _glow(
                    Entity(
                        parent=self.boards,
                        model='cube',
                        color=color.rgba32(
                            int(beam_color[0] * 255),
                            int(beam_color[1] * 255),
                            int(beam_color[2] * 255),
                            150,
                        ),
                        texture=_asset('glow_square.png'),
                        scale=(0.26, abs(target[0] - piece.pos[0]) * LEVEL_GAP, 0.26),
                        position=(
                            marker.position.x,
                            (target[0] + piece.pos[0]) * LEVEL_GAP / 2,
                            marker.position.z,
                        ),
                    ),
                    order=25,
                )
                self.guide_columns.append(column)
        self._update_piece_card()
        self._update_minimaps()

    def _inspect(self, piece: Piece) -> None:
        """Look at a piece that cannot move now (the opponent's): the card shows
        what it is and a blue marker flags it, but no moves are offered."""
        self._clear_selection()
        self.inspected = piece
        self._cycle_info = None
        self.select_marker.position = self._world(piece.pos) + Vec3(0, 0.02, 0)
        self.select_marker.enabled = True
        self._update_piece_card()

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
        if self.selected is not None:
            entity = self.piece_entities.get(id(self.selected))
            if entity is not None:
                entity.y = self._piece_world(self.selected.pos).y
        self.selected = None
        self.inspected = None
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
        self._clear_selection()
        for piece, entity in self._piece_entity_pairs():
            target = self._piece_world(piece.pos)
            was_enabled = entity.enabled
            entity.enabled = not piece.captured
            entity.scale = PIECE_SCALE
            if (
                self.settings['animations']
                and was_enabled
                and entity.enabled
                and (entity.position - target).length() > 0.01
            ):
                entity.animate_position(target, duration=0.32, curve=curve.in_out_cubic)
            else:
                entity.position = target
            if entity.mesh_type is not piece.type:  # promotion changed the piece
                for child in list(entity.children):
                    destroy(child)
                build_piece_mesh(entity, piece.type, piece.color)
                self._decorate_piece(entity)
                self._add_pick_colliders(entity)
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
        over = self.game.state is not GameState.PLAYING
        check = not over and self.game.in_check
        self.status_text.color = (
            color.rgb32(255, 120, 110)
            if check
            else color.rgb32(244, 216, 162)
            if over
            else TEXT_MAIN
        )
        self.turn_dot.enabled = not over
        white_turn = self.game.to_move is Color.WHITE
        self.turn_dot.color = color.rgb32(244, 236, 214) if white_turn else color.rgb32(60, 76, 110)

    def _piece_entity_pairs(self):
        for piece in self.game.pieces:
            entity = self.piece_entities.get(id(piece))
            if entity is not None:
                yield piece, entity

    def _update_piece_card(self) -> None:
        piece = self.selected or self.inspected
        if piece is None:
            self.card_title.text = 'Click a piece'
            self.card_title.color = TEXT_MAIN
            self.card_side.text = 'to see what it does'
            self.card_hint.text = ''
            self.card_preview.enabled = False
            self.card_preview_frame.enabled = False
            self.card_role.text = '\n'.join(
                (
                    'New to 3Dc? Click any piece',
                    'to see how it moves, then a',
                    'glowing square to play.',
                )
            )
            for line in self.card_moves:
                line.text = ''
            self.card_reach.text = ''
            self.card_more.text = 'Open help guide'
            self.card_more.text_entity.color = TEXT_MAIN
            return
        white = piece.color is Color.WHITE
        side = 'white' if white else 'black'
        lesson = PIECE_GUIDE[piece.type]
        self.card_title.text = PIECE_NAMES[piece.type]
        self.card_title.color = color.rgb32(244, 216, 162) if white else color.rgb32(120, 135, 160)
        owner = 'White' if white else 'Black'
        self.card_side.text = f'{owner} piece' + (
            ' (not your turn)' if piece is self.inspected else ''
        )
        if self._cycle_info is not None:
            index, total = self._cycle_info
            self.card_hint.text = f'Click again: next piece behind ({index}/{total})'
        else:
            self.card_hint.text = ''
        self.card_preview.texture = _asset('previews', f'{piece.type.value}_{side}.png')
        self.card_preview.enabled = True
        self.card_preview_frame.enabled = True
        self.card_role.text = wrap((lesson.role,), 34)
        for i, line in enumerate(self.card_moves):
            line.text = lesson.glance[i] if i < len(lesson.glance) else ''
        self.card_reach.text = f'Boards: {lesson.reach}'
        self.card_more.text = f'Learn more: {lesson.name}'
        self.card_more.text_entity.color = TEXT_MAIN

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
                target = self.selected_moves.get((level, rank, file))
                if self.selected is not None and target is not None:
                    tint = self._marker_color(self.selected, (level, rank, file))
                    base = color.rgb(
                        base[0] * 0.35 + tint[0] * 0.65,
                        base[1] * 0.35 + tint[1] * 0.65,
                        base[2] * 0.35 + tint[2] * 0.65,
                    )
                cell.color = base
                piece = self.game.grid.get((level, rank, file))
                dot = dots[(rank, file)]
                dot.enabled = piece is not None
                if piece is not None:
                    side = 'white' if piece.color is Color.WHITE else 'black'
                    dot.texture = _asset('previews', f'{piece.type.value}_{side}.png')
                    dot.color = color.white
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
        self._relayout()
        self._drive_camera()
        if self.selected is not None:
            entity = self.piece_entities.get(id(self.selected))
            if entity is not None:
                base = self._piece_world(self.selected.pos).y
                entity.y = base + 0.07 + 0.05 * sin(self._pulse * 0.8)
        # Breathe the movement highlights so they read as guiding glows.
        self._pulse += time.dt * 3.0
        pulse = 0.94 + 0.06 * sin(self._pulse) if self.settings['glow'] else 1.0
        self.select_marker.scale = (1.04 * pulse, 1, 1.04 * pulse)
        self.select_core.scale = (1.7 * pulse, 1, 1.7 * pulse)
        alpha_pulse = 0.9 + 0.1 * sin(self._pulse) if self.settings['glow'] else 1.0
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

    def _reset_view(self, apply: bool = True) -> None:
        self.cam_yaw = CAM_YAW
        self.cam_pitch = CAM_PITCH
        self.cam_dist = CAM_DIST
        self.cam_target = Vec3(CAM_CENTER)
        if apply:
            self._apply_camera()

    def _drive_camera(self) -> None:
        """Right-drag orbits, middle-drag pans (called every frame)."""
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
                right = Vec3(-cos(yaw), 0, sin(yaw))  # screen-right on the ground
                fwd = Vec3(-sin(yaw), 0, -cos(yaw))  # screen-up on the ground
                scale = self.cam_dist * 0.4
                self.cam_target = self.cam_target - right * d.x * scale - fwd * d.y * scale
                lim = 6.0 + 0.14 * self.cam_dist  # tighter when zoomed in
                self.cam_target.x = min(
                    CAM_CENTER.x + lim, max(CAM_CENTER.x - lim, self.cam_target.x)
                )
                self.cam_target.z = min(
                    CAM_CENTER.z + lim, max(CAM_CENTER.z - lim, self.cam_target.z)
                )
                self._apply_camera()

    def _apply_camera(self) -> None:
        """Place the camera from the orbit state (reset: the reference view)."""
        # Keep the whole three-board stack in view at any window shape: the
        # lens is at least HORIZONTAL_FOV wide and at least VERTICAL_FOV tall.
        aspect = window.aspect_ratio
        t_h = tan(radians(HORIZONTAL_FOV) / 2)
        t_v = tan(radians(VERTICAL_FOV) / 2)
        camera.fov = degrees(2 * atan(max(t_h, t_v * aspect)))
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
        camera.position = self.cam_target + offset
        camera.rotation = (0, 0, 0)  # look_at inherits the previous roll otherwise
        camera.look_at(self.cam_target)
        set_camera_position(camera.position)

    # ------------------------------------------------------------------ misc

    def _probe(self) -> None:
        """CHESS3D_PROBE='l,r,f;l,r,f': print window-pixel positions of squares
        (piece-chest height for pieces) so external drivers can click them."""
        ox, oy = window.position if hasattr(window, 'position') else (0, 0)
        for spec in os.environ['CHESS3D_PROBE'].split(';'):
            pos = tuple(int(v) for v in spec.split(','))
            lift = 0.9 if pos in self.game.grid else 0.05
            ui = self._ui_point(self._world(pos) + Vec3(0, lift, 0))
            px = (ui.x / window.aspect_ratio + 0.5) * window.size[0]
            py = (0.5 - ui.y) * window.size[1]
            print(f'PROBE {spec} {px:.0f} {py:.0f}', flush=True)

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
