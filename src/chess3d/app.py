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
import threading
from functools import partial
from math import atan, cos, degrees, hypot, radians, sin, tan
from pathlib import Path
from time import monotonic

from panda3d.core import ColorBlendAttrib
from PIL import Image
from ursina import (
    BoxCollider,
    Button,
    Entity,
    Text,
    Texture,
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

from chess3d import atmosphere, display, draws, home_padd, meshes, render
from chess3d.ai import LEVELS as CPU_LEVELS
from chess3d.ai import Level
from chess3d.ai import choose_move as cpu_choose_move
from chess3d.ai import snapshot as cpu_snapshot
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
    glow_shader,
    set_camera_position,
    studio_shader,
)
from chess3d.sound import AMBIENCE_VOLUMES, VOLUMES, Ambience, SoundBank
from chess3d.tutorial import FINISHED as TUTORIAL_FINISHED
from chess3d.tutorial import LESSONS as TUTORIAL_LESSONS

# --------------------------------------------------------------- fixed camera
# The reference look: a symmetric corner view through a moderate lens, so
# the three boards keep near-identical perspective.  The camera never moves.
CPU_MIN_DELAY = 0.5  # seconds before the computer plays its move
# The orbit pivot sits on the stack's centre line (x = 0, mid-stack z), so the
# column stays put as the view orbits or zooms; _apply_camera then slides the
# camera sideways to centre the boards' outline on screen.
CAM_CENTER = Vec3(0.0, 3.228, 7.32)
CAM_YAW = 220.5
CAM_PITCH = 24.0
CAM_DIST = 57.17
MIN_DIST = 30.0
MAX_DIST = 85.0
PITCH_MIN = 15.0
PITCH_MAX = 70.0
HORIZONTAL_FOV = 29.6  # minimum horizontal extent
VERTICAL_FOV = 23.0  # minimum vertical extent (stack of 3 boards + margin)

WIDE_BODIES = {PieceType.KNIGHT, PieceType.CANNON, PieceType.GALLEY}
PIECE_SCALE = 1.2  # pieces are drawn bold: nearly a full square wide
SLAB = 8.4  # stone slab edge length (squares span 8)
SQUARE_BEVEL = 0.035  # chamfer on each square: a fine seam between the stones
RAIL_RADIUS = 0.13  # brass rod round each slab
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
BOARD_DZ = 7.32  # each level steps straight back; the camera yaw makes it cascade on screen
BOARD_NAMES = ('Z - Bottom Board', 'Y - Middle Board', 'X - Top Board')

# ------------------------------------------------------------ scene palette
# Promenade / Deep Space 9: burgundy + aubergine, terracotta, brushed brass,
# lantern amber, and one cold Celestial-Temple blue-white accent.
FRAME_RGB = (
    (214, 52, 66),  # Z board: Bajoran crimson inlay
    (44, 190, 176),  # Y board: Quark's-bar teal inlay
    (246, 184, 62),  # X board: latinum gold inlay
)
FRAME_EDGE_RGB = (
    (255, 140, 140),
    (140, 245, 228),
    (255, 226, 140),
)
BRASS_RGB = (196, 146, 66)
BRASS_LIGHT_RGB = (240, 200, 118)
BRASS_DARK_RGB = (96, 60, 28)
CHECK_SQUARE = color.rgb32(210, 50, 40)
SELECT_HALO = color.rgba32(120, 190, 255, 160)  # wormhole blue-white
SELECT_CORE = color.rgba32(225, 240, 255, 220)
MOVE_MARKER = color.rgba32(70, 235, 140, 215)
LEVEL_MARKER = color.rgba32(255, 200, 60, 225)
CAPTURE_MARKER = color.rgba32(255, 70, 60, 235)

BRASS_TEXT = color.rgb32(232, 186, 98)
TEXT_MAIN = color.rgb32(246, 228, 190)
TEXT_DIM = color.rgb32(182, 148, 116)
LABEL_TEXT = color.rgb32(210, 176, 130)
ACCENT_TEXT = (
    color.rgb32(255, 150, 150),
    color.rgb32(120, 235, 216),
    color.rgb32(255, 210, 110),
)
PANEL_EDGE = color.rgba32(*BRASS_RGB, 230)
BUTTON_FILL = color.rgba32(86, 28, 48, 255)
BUTTON_ON = color.rgba32(176, 122, 40, 255)
BUTTON_OFF = color.rgba32(66, 46, 56, 255)
MINI_LIGHT = color.rgb32(214, 184, 140)
MINI_DARK = color.rgb32(122, 50, 66)
MINI_GRID_TOP = 0.08  # minimap grid top edge, relative to its panel centre
FONT_PATH = 'assets/fonts/Yrsa-SemiBold.ttf'  # bundled warm serif (SIL OFL)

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
    render.no_shadow(entity)
    return entity


def _soft(entity: Entity, order: int = 10) -> Entity:
    """Alpha-blended decal (soft shadows): drawn after opaque, never writes depth."""
    entity.set_depth_write(False)
    entity.set_bin('fixed', order)
    render.no_shadow(entity)
    return entity


# Shader inputs per surface; every lit scene part picks one of these.
MATERIALS = {
    'square_light': dict(gloss=70.0, spec_amount=0.55, reflectivity=0.30, rim_amount=0.0,
                         exposure=0.92, bump=0.006),
    'square_dark': dict(gloss=110.0, spec_amount=0.75, reflectivity=0.45, rim_amount=0.0,
                        exposure=0.95, bump=0.006),
    'slab': dict(gloss=30.0, spec_amount=0.30, reflectivity=0.18, rim_amount=0.25,
                 exposure=1.25, bump=0.010),
    'brass': dict(gloss=120.0, spec_amount=1.0, reflectivity=0.75, rim_amount=0.30, metal=1.0,
                  hammer=0.06),
    'floor': dict(gloss=60.0, spec_amount=0.45, reflectivity=0.40, rim_amount=0.0,
                  exposure=0.72, bump=0.03, deck=1.0),
    'body_white': dict(gloss=55.0, spec_amount=0.45, reflectivity=0.30, rim_amount=0.25,
                       exposure=1.08, sss=0.55, veining=0.35),
    'body_black': dict(gloss=220.0, spec_amount=1.1, reflectivity=0.55, rim_amount=0.35,
                       exposure=1.25, sss=0.10, veining=0.22),
    'metal': dict(gloss=140.0, spec_amount=1.1, reflectivity=0.8, rim_amount=0.30, metal=1.0,
                  hammer=0.12),
    'glow': dict(gloss=200.0, spec_amount=0.8, reflectivity=0.3, rim_amount=0.2,
                 emission=0.8, exposure=1.1),
}  # fmt: skip


def set_material(entity, name: str):
    """Light ``entity`` with the studio shader using the ``name`` preset."""
    if entity.shader is not studio_shader:
        entity.shader = studio_shader
    for key, value in MATERIALS[name].items():
        entity.set_shader_input(key, value)
    return entity


def build_deck(position, scale=60) -> Entity:
    """Burgundy deck with brass inlay rings, far below the boards: it takes
    the boards' shadows but casts none."""
    deck = Entity(model='plane', texture=_asset('floor.png'), scale=(scale, 1, scale),
                  position=position)  # fmt: skip
    set_material(deck, 'floor')
    deck.set_shader_input('deck_size', float(scale))
    render.no_shadow(deck)
    return deck


def build_sky() -> Entity:
    sky = Sky(texture=_asset('sky_gradient.png'))
    render.no_shadow(sky)
    return sky


def apply_piece_material(root: Entity, white: bool) -> None:
    """Bajoran-temple look: carved alabaster (white) or indigo obsidian (black) stone,
    hammered-metal trim and emissive Orb glow, chosen per part by its ``mat`` tag."""
    for child in root.children:
        if getattr(child, 'is_pick', False):
            continue
        if child.texture is None:  # lathe meshes: an unbound sampler reads black
            child.texture = _white_texture()
        mat = getattr(child, 'mat', 'body')
        if mat == 'body':
            mat = 'body_white' if white else 'body_black'
        set_material(child, mat)


_TEX_CACHE: dict = {}
PPU = 1600  # panel texture pixels per UI unit


def _panel_texture(
    w: float, h: float, border_rgb, alpha: int, glow: int = 70
) -> tuple[Texture, float]:
    """Hammered-brass frame round an aubergine panel, with chamfered Bajoran
    corners, rivets and a thin inlay line in ``border_rgb``; returns
    (texture, margin in UI units)."""
    key = ('panel', round(w, 4), round(h, 4), tuple(border_rgb), alpha, glow)
    if key in _TEX_CACHE:
        return _TEX_CACHE[key]
    import random

    from PIL import ImageChops, ImageDraw, ImageFilter

    m = 24
    pw, ph = int(w * PPU), int(h * PPU)
    size = (pw + 2 * m, ph + 2 * m)
    ch = max(10, int(min(pw, ph) * 0.14))  # corner chamfer

    def octagon(inset: int) -> list[tuple[int, int]]:
        x0, y0, x1, y1 = m + inset, m + inset, m + pw - inset, m + ph - inset
        c = max(2, ch - inset)
        return [
            (x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c),
            (x1 - c, y1), (x0 + c, y1), (x0, y1 - c), (x0, y0 + c),
        ]  # fmt: skip

    img = Image.new('RGBA', size, (0, 0, 0, 0))
    halo = Image.new('RGBA', size, (0, 0, 0, 0))  # warm pooled light round the frame
    ImageDraw.Draw(halo).polygon(octagon(0), outline=(255, 160, 60, glow * 2), width=8)
    img = Image.alpha_composite(img, halo.filter(ImageFilter.GaussianBlur(8)))

    fill = Image.new('RGBA', size, (0, 0, 0, 0))
    grad = Image.new('RGBA', (1, ph))
    for y in range(ph):
        t = y / max(1, ph - 1)
        grad.putpixel(
            (0, y),
            (int(52 - 18 * t), int(20 - 8 * t), int(40 - 12 * t), int(alpha * (1 - 0.12 * t))),
        )
    fill.paste(grad.resize((pw, ph)), (m, m))
    mask = Image.new('L', size, 0)
    ImageDraw.Draw(mask).polygon(octagon(0), fill=255)
    img = Image.alpha_composite(img, Image.composite(fill, Image.new('RGBA', size), mask))

    # Brass band, with hammered speckle noise confined to the band.
    band = Image.new('RGBA', size, (0, 0, 0, 0))
    db = ImageDraw.Draw(band)
    db.polygon(octagon(0), outline=(*BRASS_DARK_RGB, 255), width=8)
    db.polygon(octagon(1), outline=(*BRASS_RGB, 255), width=5)
    db.polygon(octagon(2), outline=(*BRASS_LIGHT_RGB, 255), width=1)
    noise = Image.effect_noise(size, 38).convert('RGB')
    shade = ImageChops.add(
        ImageChops.multiply(band.convert('RGB'), Image.new('RGB', size, (210, 210, 210))),
        noise.point(lambda v: max(0, v - 128) // 2),
    )
    band = Image.merge('RGBA', (*shade.split(), band.getchannel('A')))
    img = Image.alpha_composite(img, band)

    inner = ImageDraw.Draw(img)
    inner.polygon(octagon(11), outline=(*border_rgb, 235), width=2)  # glowing inlay line
    inner.polygon(octagon(15), outline=(*BRASS_DARK_RGB, 150), width=1)
    rng = random.Random(int(w * 997 + h * 463))
    for _ in range(max(40, pw * ph // 2500)):  # faint stone grain on the fill
        gx, gy = rng.randint(m + 20, m + pw - 20), rng.randint(m + 20, m + ph - 20)
        inner.point((gx, gy), fill=(255, 200, 150, 14))
    x0, y0, x1, y1 = m + ch // 2 - 1, m + ch // 2 - 1, m + pw - ch // 2, m + ph - ch // 2
    for rx, ry in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):  # corner rivets
        inner.ellipse((rx - 4, ry - 4, rx + 4, ry + 4), fill=(*BRASS_LIGHT_RGB, 255))
        inner.ellipse((rx - 2, ry - 3, rx + 1, ry), fill=(255, 240, 200, 255))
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
    white = (240, 208, 140, 255)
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
            outline=(210, 150, 70, 255),
            width=w,
        )
        d.arc((c - 11 * ss, c - 19 * ss, c + 11 * ss, c + 3 * ss), 180, 90, fill=white, width=w)
        d.line((c, c + 3 * ss, c, c + 8 * ss), fill=white, width=w)
        d.ellipse((c - 3 * ss, c + 14 * ss, c + 4 * ss, c + 21 * ss), fill=white)
    elif name == 'lesson':  # a play triangle in a ring: start a guided lesson
        d.ellipse(
            (c - 27 * ss, c - 27 * ss, c + 27 * ss, c + 27 * ss),
            outline=(210, 150, 70, 255),
            width=w,
        )
        d.polygon(
            [(c - 8 * ss, c - 14 * ss), (c - 8 * ss, c + 14 * ss), (c + 15 * ss, c)], fill=white
        )
    elif name == 'home':  # a house: back to the home screen
        d.polygon(
            [
                (c, c - 25 * ss),
                (c + 26 * ss, c - 2 * ss),
                (c + 17 * ss, c - 2 * ss),
                (c + 17 * ss, c + 22 * ss),
                (c - 17 * ss, c + 22 * ss),
                (c - 17 * ss, c - 2 * ss),
                (c - 26 * ss, c - 2 * ss),
            ],
            outline=white,
            width=w,
        )
        d.rectangle((c - 6 * ss, c + 6 * ss, c + 6 * ss, c + 22 * ss), fill=white)
    elif name == 'cpu':  # a chip: body, core and pins on every side
        d.rectangle((c - 17 * ss, c - 17 * ss, c + 17 * ss, c + 17 * ss), outline=white, width=w)
        d.rectangle((c - 7 * ss, c - 7 * ss, c + 7 * ss, c + 7 * ss), fill=white)
        for k in (-9, 0, 9):
            d.line((c + k * ss, c - 27 * ss, c + k * ss, c - 17 * ss), fill=white, width=4 * ss)
            d.line((c + k * ss, c + 17 * ss, c + k * ss, c + 27 * ss), fill=white, width=4 * ss)
            d.line((c - 27 * ss, c + k * ss, c - 17 * ss, c + k * ss), fill=white, width=4 * ss)
            d.line((c + 17 * ss, c + k * ss, c + 27 * ss, c + k * ss), fill=white, width=4 * ss)
    elif name == 'side':  # a disc, half light and half dark: which colour the CPU plays
        box = (c - 25 * ss, c - 25 * ss, c + 25 * ss, c + 25 * ss)
        d.ellipse(box, outline=white, width=w)
        d.pieslice(box, 90, 270, fill=white)
    elif name == 'draw':  # an equals sign in a ring: honours even
        d.ellipse(
            (c - 27 * ss, c - 27 * ss, c + 27 * ss, c + 27 * ss),
            outline=(210, 150, 70, 255),
            width=w,
        )
        for y in (-7, 7):
            d.line((c - 13 * ss, c + y * ss, c + 13 * ss, c + y * ss), fill=white, width=w)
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


TUTORIAL_WRAP = 33  # characters per line in the coach panel

# Player settings, shared by the home screen and every mode: each front-end has its own
# panel, sound bank and playlist, all brought up to these by _apply_settings().
SETTINGS = {
    'sound': True,
    'music': True,
    'animations': True,
    'guides': True,
    'glow': True,
    'effects': True,  # shadows, ambient occlusion, bloom, light shafts, dust
    'fps': False,  # Ursina's frame-rate counter in the top-right corner
    'volume': 0.75,
    'music_volume': 0.3,
}


class Chess3D:
    """The game: three stacked boards, click-to-move, one fixed camera."""

    BEAMS = True  # vertical light beams to cross-board moves (needs 3Dc's level spacing)
    # Draw offers (class defaults, so every front-end starts with none).
    _draw_notice = ''  # shown after the side to move in the status line
    _draw_queued = False  # offered while the computer was thinking
    _draw_declined_ply: int | None = None  # when the computer's offer was last declined
    _draw_from_cpu = False  # who made the offer now on screen
    # Per-mode knobs: chess3d.modes.standard subclasses this and overrides them.
    TITLE = 'PROMENADE // DEEP SPACE 9  THREE-DIMENSIONAL CHESS'
    TITLE_TEXT = 'PROMENADE  //  DEEP SPACE 9  \u00b7  THREE-DIMENSIONAL CHESS'
    HELP_TITLE = '3Dc Chess - Help'
    CARD_INTRO = (
        'New to 3Dc? Click any piece',
        'to see how it moves, then a',
        'glowing square to play.',
    )
    LEVELS = (0, 1, 2)  # board levels that exist
    FRAME_COLOR = None  # index into FRAME_RGB for every board (None: one colour per level)
    FLOOR_POS = (0.0, FLOOR_Y, BOARD_DZ)  # centre of the deck's brass rings: mid board stack
    PROMOTION_CHOICES = PROMOTABLE
    HELP_SECTIONS = HELP_SECTIONS
    PIECE_GUIDE = PIECE_GUIDE
    TUTORIAL_LESSONS = TUTORIAL_LESSONS
    TUTORIAL_FINISHED = TUTORIAL_FINISHED
    PIECE_ORDER = PIECE_ORDER
    CAM_CENTER, CAM_YAW, CAM_PITCH, CAM_DIST = CAM_CENTER, CAM_YAW, CAM_PITCH, CAM_DIST
    MIN_DIST, MAX_DIST = MIN_DIST, MAX_DIST
    HORIZONTAL_FOV, VERTICAL_FOV = HORIZONTAL_FOV, VERTICAL_FOV
    LEGEND_ENTRIES = (
        (SELECT_HALO, 'Selected piece'),
        (MOVE_MARKER, 'Valid move'),
        (LEVEL_MARKER, 'Other board'),
        (CAPTURE_MARKER, 'Capture'),
        (CHECK_SQUARE, 'King in check'),
    )
    SETTINGS_ROWS = (
        ('sound', 'Sound effects'),
        ('volume', 'Volume'),
        ('music', 'Ambient music'),
        ('music_volume', 'Ambient volume'),
        ('animations', 'Animate moves'),
        ('guides', 'Cross-board light beams'),
        ('glow', 'Pulsing highlights'),
        ('effects', 'Lighting effects'),
        ('fps', 'Frame rate counter'),
        ('display', 'Display'),
    )

    def _new_game(self):
        return Game()

    def _is_light_square(self, pos: tuple[int, int, int]) -> bool:
        return (pos[1] + pos[2]) % 2 == 0

    def __init__(self, host_module, app=None) -> None:
        # Ursina calls __main__.update()/__main__.input() every frame/event;
        # expose our bound methods there before the engine starts.
        host_module.update = self.update
        host_module.input = self.input

        self.app = app or display.open_window(self.TITLE)
        window.color = color.rgb32(24, 10, 22)
        # Textures resolve under application.asset_folder; point it at the
        # project root (or the PyInstaller bundle) instead of src/chess3d.
        application.asset_folder = Path(
            getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[2])
        )
        Text.default_font = FONT_PATH

        self.game = self._new_game()
        self.selected: Piece | None = None
        self.inspected: Piece | None = None  # enemy piece being looked at (no moves)
        self.selected_moves: dict[tuple, Move] = {}
        self.pending_promotion: Move | None = None
        self.cpu_level: Level | None = None  # None = computer off (two humans)
        self.cpu_sides: tuple[Color, ...] = (Color.BLACK,)  # colours the computer plays
        self.tutorial: int | None = None  # lesson index while the tutorial runs
        self._tut_wait = False  # lesson solved; waiting for the player to press Next
        self._cpu_job = 0  # bumped to discard a search that is no longer wanted
        self._cpu_result: list = []  # [(job, choice)] filled by the worker thread
        self._cpu_busy = False
        self._cpu_started = 0.0
        self.piece_entities: dict[int, Entity] = {}
        self._pulse = 0.0
        self._cycle_spot: Vec2 | None = None
        self._cycle_info: tuple[int, int] | None = None

        self._reset_view(apply=False)
        self._rmb_down: Vec2 | None = None
        self._rmb_dragging = False
        self._mmb_last: Vec2 | None = None

        self.sound = SoundBank()
        self.ambience = Ambience()
        self._build_scene()
        self._build_ui()
        self._rebuild_piece_entities()
        self._apply_camera()
        self._sync()  # fill the status line and piece card, however we were launched
        render.skip_static_updates()
        self.ambience.start()

        if os.environ.get('CHESS3D_PROBE'):  # dev aid: print window pixels of squares
            invoke(self._probe, delay=2.0)

        smoke = os.environ.get('CHESS3D_SMOKE')
        if smoke:
            invoke(self._smoke_shutdown, delay=max(0.5, float(smoke)))

    # ------------------------------------------------------------------ scene

    def _world(self, pos: tuple[int, int, int]) -> Vec3:
        """Board coordinates (level, rank, file) to world position.

        The boards form one straight column: each level is raised and stepped
        back along the ranks by the same amount.  Seen from the yawed
        reference camera, the column cascades diagonally across the screen.
        """
        level, rank, file = pos
        return Vec3(
            file - 3.5,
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
        build_sky()
        build_deck(self.FLOOR_POS)

        # The Celestial Temple: a cold blue-white glow hanging far behind the boards.
        for scale, rgba in (
            (46, (90, 120, 230, 120)),
            (22, (170, 205, 255, 170)),
            (8, (240, 248, 255, 200)),
        ):
            temple = _glow(
                Entity(
                    model='quad',
                    texture=_asset('glow.png'),
                    color=color.rgba32(*rgba),
                    scale=scale,
                    position=(12.0, 7.0, 34.0),
                    billboard=True,
                ),
                order=1,
            )
        render.set_light_source(temple)  # god rays stream from the Temple

        # Everything board-related hangs under one root.
        self.boards = Entity(name='boards')

        self.squares: dict[tuple, Entity] = {}
        for level in self.LEVELS:
            self._build_board_frame(level)
            for rank in range(8):
                for file in range(8):
                    pos = (level, rank, file)
                    name = 'light' if self._is_light_square(pos) else 'dark'
                    variant = (level * 7 + rank * 13 + file * 5) % 4
                    square = Entity(
                        parent=self.boards,
                        model=meshes.bevel_box((1, 0.2, 1), SQUARE_BEVEL),
                        color=color.white,
                        collider='box',
                        position=self._square_world(pos),
                        texture=_asset('squares', f'{name}_{variant}.png'),
                    )
                    set_material(square, f'square_{name}')
                    render.no_shadow(square)  # flat tiles on the slab: it casts for them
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
        render.fit_shadows(self.boards, self.FLOOR_POS[1])
        if render.shadows() is not None:  # full graphics: motes in the lantern light
            atmosphere.dust_around(self.boards)

    def _brass(self, **kwargs) -> Entity:
        """A hammered-brass part (rails, finials) lit by the studio shader."""
        part = Entity(parent=self.boards, color=color.rgb32(*BRASS_RGB), **kwargs)
        part.texture = _white_texture()
        return set_material(part, 'brass')

    def _build_board_frame(self, level: int) -> None:
        """Carved stone slab with a brass rail, a glowing inlay line in the board
        colour, finials and the light pool on the deck."""
        base_y = level * LEVEL_GAP
        cx, cz = 0.0, level * BOARD_DZ
        ci = level if self.FRAME_COLOR is None else self.FRAME_COLOR
        rgb, edge_rgb = FRAME_RGB[ci], FRAME_EDGE_RGB[ci]
        half = SLAB / 2

        slab = Entity(
            parent=self.boards,
            model=meshes.bevel_box((SLAB, 0.8, SLAB), 0.08),
            color=color.white,
            texture=_asset('slab_stone.png'),
            position=(cx, base_y - 0.6, cz),
        )
        slab.texture_scale = (2, 1)
        set_material(slab, 'slab')

        # Pool of warm board-coloured light on the deck, directly beneath the board.
        _glow(
            Entity(
                parent=self.boards,
                model='plane',
                texture=_asset('glow.png'),
                color=color.rgba32(*rgb, 90),
                scale=(15, 1, 15),
                position=(cx, self.FLOOR_POS[1] + 0.02, cz),
            ),
            order=2,
            depth_test=True,
        )

        for sx in (-1, 1):
            for horizontal in (True, False):
                # Brass rail on the slab edge, with an inlay line just inside it.
                lay_scale = (SLAB - 0.34, 0.03, 0.07) if horizontal else (0.07, 0.03, SLAB - 0.34)
                off = sx * (half + 0.02)
                lay_off = sx * (half - 0.26)
                rail_pos = (
                    Vec3(cx, base_y - 0.1, cz + off)
                    if horizontal
                    else Vec3(cx + off, base_y - 0.1, cz)
                )
                lay_pos = (
                    Vec3(cx, base_y - 0.015, cz + lay_off)
                    if horizontal
                    else Vec3(cx + lay_off, base_y - 0.015, cz)
                )
                self._brass(
                    model=meshes.rod(SLAB + 0.1, RAIL_RADIUS),
                    rotation=(0, 0, 90) if horizontal else (90, 0, 0),
                    position=rail_pos,
                )
                inlay = Entity(
                    parent=self.boards,
                    model='cube',
                    color=color.rgba32(*edge_rgb, 255),
                    scale=lay_scale,
                    position=lay_pos,
                    shader=unlit_shader,
                )
                inlay.set_depth_write(True)
                render.no_shadow(inlay)
                # Additive bloom sleeve around the inlay line.
                _glow(
                    Entity(
                        parent=self.boards,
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
        for sx in (-1, 1):  # turned brass finials at the four corners
            for sz in (-1, 1):
                self._brass(
                    model=meshes.finial(0.40),
                    position=(cx + sx * (half + 0.02), base_y - 0.02, cz + sz * (half + 0.02)),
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
        # The key light's shadow map does the cast shadow; this soft round
        # decal is only the contact darkening where the base meets the board.
        shadow = Entity(
            parent=root,
            model='plane',
            texture=_asset('shadow_soft.png'),
            color=color.rgba32(0, 0, 8, 105),
            shader=unlit_shader,
        )
        shadow.is_shadow = True
        shadow.scale = 0.92
        shadow.world_position = root.world_position + Vec3(0, 0.012 - 0.025, 0)
        _soft(shadow, order=10)

    def _rebuild_piece_entities(self) -> None:
        for entity in self.piece_entities.values():
            home_padd.destroy_tree(entity)  # destroy() alone would leak the parts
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
                color=color.rgba32(20, 6, 16, 225),
                scale=(4, 4),
                z=0.5,
                collider='box',
            )
        rgb = border if border is not None else BRASS_LIGHT_RGB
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
        Text(  # one engraved line of chrome, top centre; no subtitle
            parent=camera.ui,
            text=self.TITLE_TEXT,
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
        self.turn_dot = Entity(  # side-to-move chip beside the status line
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
        for index, piece_type in enumerate(self.PROMOTION_CHOICES):
            button = Button(
                parent=self.promo_panel,
                text=piece_type.value.capitalize(),
                scale=(0.21, 0.07),
                position=(-0.36 + (index % 4) * 0.24, 0.0 - (index // 4) * 0.09),
                color=BUTTON_FILL,
            )
            button.text_entity.color = TEXT_MAIN
            button.on_click = partial(self._choose_promotion, piece_type)
        self.promo_panel.enabled = False
        self._build_draw_prompt()

        self._build_tutorial()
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
        self._fit_bars()
        self._apply_camera()

    def _glyph(self, parent, x, y, size=0.012, rgb=BRASS_RGB) -> None:
        """Bajoran-style diamond-and-dot glyph used in dividers."""
        diamond = Entity(
            parent=parent,
            model='quad',
            color=color.rgb32(*rgb),
            scale=(size, size),
            position=(x, y, -0.01),
            rotation_z=45,
        )
        diamond.z = -0.01
        Entity(
            parent=parent,
            model='circle',
            color=color.rgb32(*BRASS_DARK_RGB),
            scale=size * 0.38,
            position=(x, y, -0.012),
        )

    def _glyph_rule(self, parent, x, y, width) -> None:
        """Horizontal brass rule with a glyph in the middle."""
        for sx in (-1, 1):
            Entity(
                parent=parent,
                model='quad',
                color=color.rgba32(*BRASS_RGB, 200),
                scale=(width / 2 - 0.016, 0.0028),
                position=(x + sx * (width / 4 + 0.008), y),
            )
        self._glyph(parent, x, y, 0.014)

    def _build_logo(self, left: Vec2) -> None:
        """Tiny three-level cascade mark: brass-edged stone tiles."""
        logo = Entity(parent=camera.ui, position=Vec2(left.x + 0.035, 0.437))
        cell = 0.014
        for i, level in enumerate((0, 1, 2)):  # cascade up and to the right
            bx, by = i * 0.028, i * 0.024
            for rank in range(2):
                for file in range(2):
                    Entity(
                        parent=logo,
                        model='quad',
                        color=MINI_DARK if (rank + file) % 2 else MINI_LIGHT,
                        scale=(cell, cell),
                        position=(bx + file * cell, by - rank * cell),
                    )
            Entity(  # accent underline in the level's inlay colour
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
        panel_w, panel_h = 0.29, 0.20
        cell = 0.020
        for level in (2, 1, 0):  # X top, then Y, then Z
            y_center = 0.25 - (2 - level) * 0.25
            x_center = window.top_left.x + 0.03 + panel_w / 2
            panel = self._panel(
                Vec2(x_center, y_center),
                (panel_w, panel_h),
                border=color.rgb32(*FRAME_EDGE_RGB[level]),
            )
            Text(  # the board's letter, engraved in its inlay colour: the only label
                parent=panel,
                text=('Z', 'Y', 'X')[level],
                origin=(0, 0),
                position=(-0.115, 0),
                scale=2.2,
                color=ACCENT_TEXT[level],
            )
            cells, dots = {}, {}
            grid_top = MINI_GRID_TOP
            for rank in range(8):
                for file in range(8):
                    gx = -0.08 + file * cell + cell / 2
                    gy = grid_top - (7 - rank) * cell - cell / 2
                    base = MINI_DARK if (rank + file) % 2 else MINI_LIGHT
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
            selection = Entity(parent=panel, enabled=False, position=(0, 0, -0.005))
            Entity(  # translucent fill keeps the piece dot readable
                parent=selection,
                model='quad',
                color=color.rgba32(120, 190, 255, 110),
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
                    color=color.rgb32(170, 215, 255),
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
        card = self.card_panel = self._panel(Vec2(x_center, 0.23), (0.30, 0.48))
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
            color=color.rgba32(26, 10, 24, 255),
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
            color=color.rgb32(214, 170, 100),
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
            color=color.rgba32(176, 122, 40, 255),
            highlight_color=color.rgba32(204, 150, 60, 255),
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
            color=color.rgb32(214, 170, 100),
        )

    def _build_legend(self, right: Vec2) -> None:
        x_center = right.x - 0.03 - 0.15
        legend = self._panel(Vec2(x_center, -0.135), (0.30, 0.24))
        for i, (swatch, label) in enumerate(self.LEGEND_ENTRIES):
            y = (len(self.LEGEND_ENTRIES) - 1) * 0.02 - i * 0.04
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
                origin=(-0.5, 0),
                scale=0.8,
                position=(-0.10, y),
                color=TEXT_MAIN,
            )

    def _bar_button(self, parent, label, icon, x, width, on_click) -> Button:
        button = Button(
            parent=parent,
            text='',
            color=color.rgba32(0, 0, 0, 0),
            highlight_color=color.rgba32(255, 170, 60, 60),
            pressed_color=color.rgba32(255, 170, 60, 110),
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
        button.label = Text(
            parent=parent,
            text=label,
            origin=(-0.5, 0),
            position=(x - width / 2 + 0.062, 0, -0.01),
            scale=1.05,
            color=TEXT_MAIN,
        )
        silent = on_click in (
            self._on_undo,
            self._on_new_game,
            self._cycle_cpu_level,
            self._cycle_cpu_side,
        )
        button.on_click = on_click if silent else partial(self._clicked, on_click)
        return button

    def _clicked(self, handler) -> None:
        self.sound.play('ui_click')
        handler()

    def _bottom_bar(self, corner: Vec2, width: float) -> Entity:
        """A button bar hugging the bottom ``corner`` of the screen."""
        side = 1 if corner.x > 0 else -1
        bar = self._panel(Vec2(corner.x - side * (0.03 + width / 2), -0.449), (width, 0.056))
        self._bars = [*getattr(self, '_bars', ()), (bar, width, side)]
        return bar

    def _fit_bars(self) -> None:
        """Shrink the bottom bars when they would not fit side by side."""
        total = sum(width for _, width, _ in self._bars)
        k = min(1.0, (window.aspect_ratio - 0.08) / total)
        for bar, width, side in self._bars:
            ref = self._ui_ref_right if side > 0 else self._ui_ref_left
            bar.scale = k
            bar.x = ref - side * (0.03 + width * k / 2)

    def _build_bottom_bars(self, left: Vec2, right: Vec2) -> None:
        def divider(parent, x):
            for sy in (-1, 1):
                Entity(
                    parent=parent,
                    model='quad',
                    color=PANEL_EDGE,
                    scale=(0.002, 0.011),
                    position=(x, sy * 0.0115),
                )
            self._glyph(parent, x, 0, 0.011)

        left_bar = self._bottom_bar(left, 1.09)
        self._bar_button(left_bar, 'New Game', 'refresh', -0.45, 0.19, self._on_new_game)
        divider(left_bar, -0.355)
        self._bar_button(left_bar, 'Undo', 'undo', -0.285, 0.14, self._on_undo)
        divider(left_bar, -0.215)
        self._bar_button(left_bar, 'Offer Draw', 'draw', -0.12, 0.19, self._on_offer_draw)
        divider(left_bar, -0.025)
        self.cpu_level_button = self._bar_button(
            left_bar, 'CPU Off', 'cpu', 0.07, 0.19, self._cycle_cpu_level
        )
        divider(left_bar, 0.165)
        self.cpu_side_button = self._bar_button(
            left_bar, 'As Black', 'side', 0.26, 0.19, self._cycle_cpu_side
        )
        divider(left_bar, 0.355)
        self._bar_button(left_bar, 'Settings', 'gear', 0.45, 0.19, self._toggle_settings)

        self._build_right_bar(right, divider)

    def _build_right_bar(self, right: Vec2, divider) -> None:
        right_bar = self._bottom_bar(right, 0.66)
        self._bar_button(right_bar, 'Tutorial', 'lesson', -0.245, 0.19, self._tut_start)
        divider(right_bar, -0.145)
        self._bar_button(right_bar, 'Help', 'help', -0.07, 0.15, self._toggle_help)
        divider(right_bar, 0.005)
        self._bar_button(right_bar, 'Menu', 'home', 0.08, 0.14, self._leave)
        divider(right_bar, 0.16)
        self._bar_button(right_bar, 'Quit', 'quit', 0.245, 0.14, application.quit)

    def _build_settings(self) -> None:
        self.settings = SETTINGS
        panel_h = 0.12 + 0.06 * len(self.SETTINGS_ROWS)
        self.settings_panel = self._panel(Vec2(0, 0.02), (0.56, panel_h), alpha=244)
        self.settings_panel.z = -5  # above the HUD, and the home screen's click shade
        self.settings_buttons = {}
        for i, (key, label) in enumerate(self.SETTINGS_ROWS):
            y = panel_h / 2 - 0.06 - i * 0.06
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
                scale=(0.16 if key == 'display' else 0.12, 0.045),  # sized for "Fullscreen"
                position=(0.17, y),
                color=BUTTON_ON,
            )
            if key == 'volume':
                button.on_click = self._cycle_volume
            elif key == 'music_volume':
                button.on_click = self._cycle_ambience_volume
            elif key == 'display':  # state lives in chess3d.display, not self.settings
                button.on_click = self._toggle_display
            else:
                button.on_click = partial(self._toggle_setting, key)
            self.settings_buttons[key] = button
        self._sync_display_button()
        close = Button(
            parent=self.settings_panel,
            text='Close',
            color=BUTTON_FILL,
            scale=(0.2, 0.045),
            position=(0, -panel_h / 2 + 0.045),
        )
        close.text_entity.color = TEXT_MAIN
        close.on_click = self._toggle_settings
        self.settings_panel.enabled = False
        self._apply_settings()

    def _apply_settings(self) -> None:
        """Bring this front-end's audio and Settings buttons up to the shared settings."""
        settings = self.settings
        self.sound.enabled = settings['sound']
        self.sound.volume = settings['volume']
        self.ambience.set_volume(settings['music_volume'])
        if self.ambience.enabled != settings['music']:
            self.ambience.set_enabled(settings['music'])
        render.set_effects(settings['effects'])
        counter = getattr(window, 'fps_counter', None)  # absent without a window
        if counter is not None:
            counter.enabled = settings['fps']
        for key, button in self.settings_buttons.items():
            if key in ('volume', 'music_volume'):
                button.text = f'{round(settings[key] * 100)}%'
            elif key in settings:
                button.text = 'On' if settings[key] else 'Off'
                button.color = BUTTON_ON if settings[key] else BUTTON_OFF

    def _toggle_settings(self) -> None:
        self.settings_panel.enabled = not self.settings_panel.enabled
        self._sync_display_button()
        if self.settings_panel.enabled:
            self._apply_settings()  # another mode may have changed them

    def _toggle_display(self) -> None:
        display.toggle()
        self._sync_display_button()
        self.sound.play('ui_click')

    def _sync_display_button(self) -> None:
        """The choice is shared: another mode's panel or F11 may have changed it."""
        button = self.settings_buttons['display']
        label = 'Fullscreen' if display.is_fullscreen() else 'Windowed'
        if button.text != label:  # assigning rebuilds the text, so only on a change
            button.text = label

    # ------------------------------------------------------------ computer

    SIDE_CHOICES = (
        ('White', (Color.WHITE,)),
        ('Black', (Color.BLACK,)),
        ('Both', (Color.WHITE, Color.BLACK)),
    )

    def _cycle_cpu_level(self) -> None:
        """Off -> level 1 .. 8 -> Off."""
        options = (None, *CPU_LEVELS)
        self.cpu_level = options[(options.index(self.cpu_level) + 1) % len(options)]
        self._cpu_changed()

    def _cycle_cpu_side(self) -> None:
        sides = [value for _, value in self.SIDE_CHOICES]
        self.cpu_sides = sides[(sides.index(self.cpu_sides) + 1) % len(sides)]
        self._cpu_changed()

    def _cpu_changed(self) -> None:
        name = next(n for n, value in self.SIDE_CHOICES if value == self.cpu_sides)
        level = f'CPU Lv {self.cpu_level.name}' if self.cpu_level else 'CPU Off'
        self.cpu_level_button.label.text = level
        self.cpu_side_button.label.text = f'As {name}'
        self.sound.play('ui_click')
        self._reset_offers()
        self._cpu_cancel()
        self._cpu_maybe_move()

    # ------------------------------------------------------------ tutorial

    def _build_tutorial(self) -> None:
        """Coach panel; takes the piece card's place while the tutorial runs, so
        it never covers the boards."""
        w, h = 0.30, 0.48
        panel = self._panel(Vec2(window.top_right.x - 0.03 - w / 2, 0.23), (w, h), alpha=238)
        self.tut_panel = panel
        left_x = -0.135

        def text(y, scale, tint):
            return Text(
                parent=panel,
                text='',
                origin=(-0.5, 0.5),
                position=(left_x, y),
                scale=scale,
                color=tint,
            )

        self.tut_title = text(0.215, 1.1, BRASS_TEXT)
        self.tut_progress = text(0.182, 0.7, TEXT_DIM)
        self.tut_body = text(0.145, 0.68, TEXT_MAIN)
        self.tut_feedback = text(-0.06, 0.68, TEXT_MAIN)

        def button(label, y, handler):
            b = Button(
                parent=panel,
                text=label,
                scale=(0.26, 0.04),
                position=(0, y),
                color=BUTTON_FILL,
            )
            b.text_entity.color = TEXT_MAIN
            b.on_click = partial(self._clicked, handler)
            return b

        self.tut_skip_btn = button('Skip lesson', -0.158, self._tut_next)
        self.tut_next_btn = button('Next', -0.158, self._tut_next)
        self.tut_exit_btn = button('Exit tutorial', -0.208, self._tut_exit)
        self.tut_next_btn.color = BUTTON_ON
        panel.enabled = False

    def _tut_start(self) -> None:
        self._reset_offers()
        self._cpu_cancel()
        if self.pending_promotion is not None:
            self.promo_panel.enabled = False
            self.pending_promotion = None
        for panel in (self.help_panel, self.settings_panel, self.lesson_panel):
            panel.enabled = False
        self.card_panel.enabled = False
        self.tut_panel.enabled = True
        self._tut_load(0)

    def _tut_load(self, index: int) -> None:
        self.tutorial = index
        self._tut_wait = False
        self.TUTORIAL_LESSONS[index].setup(self.game)
        self._rebuild_piece_entities()
        self._sync()
        lesson = self.TUTORIAL_LESSONS[index]
        self.tut_title.text = lesson.title
        self.tut_progress.text = f'Lesson {index + 1} of {len(self.TUTORIAL_LESSONS)}'
        about, _, goal = ' '.join(lesson.text).partition('Goal: ')
        self.tut_body.text = wrap((about.strip(), f'Goal: {goal}'), TUTORIAL_WRAP)
        self.tut_feedback.text = ''
        self.tut_feedback.color = TEXT_MAIN
        self.tut_next_btn.enabled = False
        self.tut_skip_btn.enabled = True
        self.tut_skip_btn.text = 'Skip lesson'

    def _tut_next(self) -> None:
        if self.tutorial is None:
            return
        if self.tutorial + 1 < len(self.TUTORIAL_LESSONS):
            self._tut_load(self.tutorial + 1)
        else:
            self._tut_exit()

    def _tut_close(self) -> None:
        """Drop out of the tutorial, if it is running, leaving the board as is."""
        if self.tutorial is not None:
            self.tutorial = None
            self._tut_wait = False
            self.tut_panel.enabled = False
            self.card_panel.enabled = True

    def _tut_exit(self) -> None:
        self._on_new_game()

    def _tut_after_move(self, move: Move) -> None:
        """Judge a move made during the tutorial (called after it was applied)."""
        lesson = self.TUTORIAL_LESSONS[self.tutorial]
        if lesson.goal(self.game, move):
            self._tut_wait = True
            last = self.tutorial + 1 >= len(self.TUTORIAL_LESSONS)
            self.tut_feedback.text = wrap((lesson.done,), TUTORIAL_WRAP)
            self.tut_feedback.color = color.rgb32(150, 235, 160)
            self.tut_skip_btn.enabled = False
            self.tut_next_btn.text = 'Finish' if last else 'Next'
            self.tut_next_btn.enabled = True
            if last:
                self.tut_body.text = wrap(self.TUTORIAL_FINISHED, TUTORIAL_WRAP)
                self.tut_title.text = 'Tutorial complete'
            return
        self.game.undo_move()  # wrong answer: put it back and let them retry
        self.tut_feedback.text = wrap((lesson.retry,), TUTORIAL_WRAP)
        self.tut_feedback.color = color.rgb32(255, 200, 120)
        self._sync()

    # ------------------------------------------------------------ draw offers

    def _build_draw_prompt(self) -> None:
        self.draw_panel = self._panel(Vec2(0, 0), (0.66, 0.22), alpha=244)
        self.draw_text = Text(
            parent=self.draw_panel,
            text='',
            origin=(0, 0),
            position=(0, 0.045),
            scale=1.1,
            color=TEXT_MAIN,
        )
        for label, x, handler in (
            ('Accept', -0.13, self._agree_draw),
            ('Decline', 0.13, self._decline_draw),
        ):
            button = Button(
                parent=self.draw_panel,
                text=label,
                scale=(0.2, 0.055),
                position=(x, -0.045),
                color=BUTTON_FILL,
            )
            button.text_entity.color = TEXT_MAIN
            button.on_click = handler
        self.draw_panel.enabled = False

    def _computer_plays(self, side: Color) -> bool:
        return bool(self.cpu_level) and self.tutorial is None and side in self.cpu_sides

    def _on_offer_draw(self) -> None:
        """A person offers a draw: the computer answers, or the other player is asked."""
        game = self.game
        if (
            game.state is not GameState.PLAYING
            or self.tutorial is not None
            or self.pending_promotion is not None
            or self._modal_open()
        ):
            return
        computer = [side for side in (Color.WHITE, Color.BLACK) if self._computer_plays(side)]
        if len(computer) == 2:
            return  # nobody here to make the offer
        self._clear_selection()
        if not computer:
            offerer, other = game.to_move.value.title(), game.to_move.other.value.title()
            self._ask_draw(f'{offerer} offers a draw.\n{other}, do you accept?', from_cpu=False)
        elif self._cpu_busy:  # answered once its move is on the board
            self._draw_queued = True
            self._note_draw('draw offered')
        else:
            self._answer_draw(computer[0])

    def _ask_draw(self, question: str, from_cpu: bool) -> None:
        self._draw_from_cpu = from_cpu
        self.draw_text.text = question
        self.draw_panel.enabled = True

    def _answer_draw(self, side: Color) -> None:
        if draws.accepts(self.game, side):
            self._agree_draw()
        else:
            self._note_draw('draw declined')
            self.sound.play('invalid')

    def _note_draw(self, notice: str) -> None:
        self._draw_notice = notice
        self.status_text.text = self._status_string()

    def _agree_draw(self) -> None:
        self._cpu_cancel()
        self._reset_offers()
        draws.agree(self.game)
        self._sync()
        self.sound.play('draw')

    def _decline_draw(self) -> None:
        self.draw_panel.enabled = False
        self.sound.play('ui_click')
        if self._draw_from_cpu:
            self._draw_declined_ply = len(self.game.history)
        else:
            self._note_draw('draw declined')

    def _reset_offers(self) -> None:
        self.draw_panel.enabled = False
        self._draw_notice = ''
        self._draw_queued = False
        self._draw_declined_ply = None

    def _after_turn(self) -> None:
        """After a move: settle or make a draw offer, then let the computer reply."""
        game = self.game
        mover = game.to_move.other
        if game.state is GameState.PLAYING and self._computer_plays(mover):
            if self._draw_queued:
                self._draw_queued = False
                self._answer_draw(mover)
            elif draws.may_offer(len(game.history), self._draw_declined_ply) and (
                draws.dead_position(game)
            ):
                if self._computer_plays(game.to_move):  # two computers: simply agree
                    self._agree_draw()
                else:
                    self._ask_draw('The computer offers a draw.', from_cpu=True)
        self._cpu_maybe_move()

    # ------------------------------------------------------------ computer

    def _cpu_cancel(self) -> None:
        self._cpu_job += 1
        self._cpu_busy = False
        self._cpu_result.clear()

    def _cpu_maybe_move(self) -> None:
        """Start a background search when it is the computer's turn."""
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

    def _cpu_poll(self) -> None:
        # Hold each reply for a beat so computer-vs-computer games are watchable.
        if not self._cpu_result or monotonic() - self._cpu_started < CPU_MIN_DELAY:
            return
        job, choice = self._cpu_result.pop(0)
        if job != self._cpu_job:
            return
        self._cpu_busy = False
        if choice is None:
            self._sync()
            return
        frm, to, promo = choice
        piece = self.game.grid.get(frm)
        move = self.game.find_move(piece, to) if piece is not None else None
        if move is not None:
            self._play_move(move, promotion=promo)

    def _cycle_volume(self) -> None:
        i = min(range(len(VOLUMES)), key=lambda k: abs(VOLUMES[k] - self.sound.volume))
        self.settings['volume'] = VOLUMES[(i + 1) % len(VOLUMES)]
        self._apply_settings()
        self.sound.play('ui_click')

    def _cycle_ambience_volume(self) -> None:
        vols = AMBIENCE_VOLUMES
        i = min(range(len(vols)), key=lambda k: abs(vols[k] - self.ambience.volume))
        self.settings['music_volume'] = vols[(i + 1) % len(vols)]
        self._apply_settings()
        self.sound.play('ui_click')

    def _toggle_setting(self, key: str) -> None:
        self.settings[key] = not self.settings[key]
        self._apply_settings()
        self.sound.play('ui_click')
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
            highlight_color=color.rgba32(204, 150, 60, 255),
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
            text=self.HELP_TITLE,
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
        for i, section in enumerate(self.HELP_SECTIONS):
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
        for i, piece_type in enumerate(self.PIECE_ORDER):
            button = self._nav_button(
                panel,
                self.PIECE_GUIDE[piece_type].name,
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
        self._help_index = index % len(self.HELP_SECTIONS)
        section = self.HELP_SECTIONS[self._help_index]
        for i, tab in enumerate(self.help_tabs):
            active = i == self._help_index
            tab.color = color.rgba32(176, 122, 40, 255) if active else color.rgba32(66, 30, 46, 255)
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
            color=color.rgba32(26, 10, 24, 255),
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
            color=color.rgb32(214, 170, 100),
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
        lesson = self.PIECE_GUIDE[self._lesson_type]
        side = 'white' if self._lesson_white else 'black'
        self.lesson_preview.texture = _asset('previews', f'{self._lesson_type.value}_{side}.png')
        self.lesson_title.text = lesson.name
        self.lesson_role.text = lesson.role
        facts = [f'Boards: {lesson.reach}'] if lesson.reach else []
        if lesson.like:
            facts.append(f'Like: {lesson.like}')
        self.lesson_facts.text = '\n'.join(facts)
        sections = lesson_sections(lesson)
        for i, tab in enumerate(self.lesson_tabs):
            active = i == self._lesson_tab
            tab.color = color.rgba32(176, 122, 40, 255) if active else color.rgba32(66, 30, 46, 255)
        self.lesson_body.text = wrap(sections[self._lesson_tab][1], self.BODY_WRAP - 10)

    def _set_lesson_tab(self, index: int) -> None:
        self._lesson_tab = index
        self._refresh_lesson()

    def _step_lesson(self, step: int) -> None:
        order = self.PIECE_ORDER
        index = order.index(self._lesson_type)
        self._lesson_type = order[(index + step) % len(order)]
        self._lesson_tab = 0
        self._refresh_lesson()

    def _toggle_lesson(self) -> None:
        self.lesson_panel.enabled = not self.lesson_panel.enabled

    def _lesson_to_help(self) -> None:
        self.lesson_panel.enabled = False
        self._set_help_section(
            self.HELP_SECTIONS.index(next(s for s in self.HELP_SECTIONS if s.key == 'pieces'))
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
        panels = (self.help_panel, self.settings_panel, self.lesson_panel, self.draw_panel)
        return any(panel.enabled for panel in panels)

    def _close_modal(self) -> bool:
        """Close the topmost overlay, if one is open (a draw offer counts as declined)."""
        if self.lesson_panel.enabled:
            self._toggle_lesson()
        elif self.settings_panel.enabled:
            self._toggle_settings()
        elif self.help_panel.enabled:
            self._toggle_help()
        elif self.draw_panel.enabled:
            self._decline_draw()
        else:
            return False
        return True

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
                self.cam_dist = min(self.MAX_DIST, max(self.MIN_DIST, self.cam_dist * factor))
                self._apply_camera()
        elif key in ('r', 'home'):
            self._reset_view()
        elif key == 'h':
            self._toggle_help()
        elif key == 'escape':
            if self._close_modal():
                return
            if self.tutorial is not None:
                self._tut_exit()
            else:
                self._leave()

    def _leave(self) -> None:
        """Esc on the bare board: back to the home screen (modes override this)."""
        home_padd.back_to_home(self)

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
        return self._footprint_under_cursor(
            {target: self._world(target) for target in self.selected_moves}, 0.46
        )

    def _footprint_under_cursor(self, centres: dict, half: float):
        """The key whose flat square (``half`` wide each way) is under the cursor."""
        cursor = mouse.position
        best, best_d = None, 1e9
        for target, centre in centres.items():
            quad = [
                self._ui_point(centre + Vec3(dx * half, 0.02, dz * half))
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
        if (
            self.pending_promotion is not None
            or self._modal_open()
            or self._cpu_busy
            or self._tut_wait
        ):
            return  # promotion picker, help, lessons and settings are modal
        if hovered is None:
            if self.selected is not None:
                self.sound.play('deselect')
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
        self.sound.play('select')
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
            if self.BEAMS and target[0] != piece.pos[0] and self.settings['guides']:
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
            self.sound.play('invalid')
            return
        if move.kind is MoveKind.PROMOTION:
            self.pending_promotion = move
            self.promo_panel.enabled = True
            self.sound.play('ui_click')
            return
        self._play_move(move)

    def _choose_promotion(self, piece_type: PieceType) -> None:
        if self.pending_promotion is None:
            return
        move = self.pending_promotion
        self.pending_promotion = None
        self.promo_panel.enabled = False
        self._play_move(move, promotion=piece_type)

    def _play_move(self, move: Move, promotion: PieceType | None = None) -> None:
        capture = self.game.grid.get(move.to) is not None or move.captured_at is not None
        cross = move.to[0] != move.frm[0]
        self.game.apply_move(move, promotion=promotion)
        self._draw_notice = ''
        self._sync()
        state = self.game.state
        if state is GameState.DRAW:
            event = 'draw'
        elif state is not GameState.PLAYING:
            event = 'win'
        elif self.game.in_check:
            event = 'check'
        elif move.kind is MoveKind.PROMOTION:
            event = 'promote'
        elif move.kind is MoveKind.CASTLE:
            event = 'castle'
        elif capture:
            event = 'capture'
        else:
            event = 'move_cross' if cross else 'move'
        self.sound.play(event)
        if self.tutorial is not None:
            self._tut_after_move(move)
            return
        self._after_turn()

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
        if self.pending_promotion is not None or self._cpu_busy or self.tutorial is not None:
            return
        # Against the computer, undo takes back the reply and your own move.
        steps = (
            2
            if self.cpu_level
            and len(self.cpu_sides) == 1
            and self.game.to_move not in self.cpu_sides
            else 1
        )
        self._reset_offers()
        undone = False
        for _ in range(steps):
            if self.game.history and self.game.undo_move():
                undone = True
        if undone:
            self._clear_selection()
            self._sync()
            self.sound.play('undo')
            self._cpu_maybe_move()

    def _on_new_game(self) -> None:
        self._tut_close()
        if self.pending_promotion is not None:
            self.promo_panel.enabled = False
            self.pending_promotion = None
        self._reset_offers()
        self._cpu_cancel()
        self.game.reset()
        self._rebuild_piece_entities()
        self._sync()
        self.sound.play('new_game')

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
            self.card_side.text = ''
            self.card_hint.text = ''
            self.card_preview.enabled = False
            self.card_preview_frame.enabled = False
            self.card_role.text = '\n'.join(self.CARD_INTRO)
            for line in self.card_moves:
                line.text = ''
            self.card_reach.text = ''
            self.card_more.text = 'Open help guide'
            self.card_more.text_entity.color = TEXT_MAIN
            return
        white = piece.color is Color.WHITE
        side = 'white' if white else 'black'
        lesson = self.PIECE_GUIDE[piece.type]
        self.card_title.text = PIECE_NAMES[piece.type]
        self.card_title.color = color.rgb32(244, 216, 162) if white else color.rgb32(176, 132, 168)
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
        self.card_reach.text = f'Boards: {lesson.reach}' if lesson.reach else ''
        self.card_more.text = f'Learn more: {lesson.name}'
        self.card_more.text_entity.color = TEXT_MAIN

    def _update_minimaps(self) -> None:
        for level in self.LEVELS:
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
                base = MINI_DARK if (rank + file) % 2 else MINI_LIGHT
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
                gy = MINI_GRID_TOP - (7 - self.selected.pos[1]) * 0.02 - 0.02 / 2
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
        if self.tutorial is not None:
            return f'Tutorial {self.tutorial + 1}/{len(self.TUTORIAL_LESSONS)}'
        notice = f' - {self._draw_notice}' if self._draw_notice else ''
        if self._cpu_busy:
            return f'{side} (computer) is thinking...{notice}'
        if game.in_check:
            return f'{side} to move - CHECK!{notice}'
        return f'{side} to move{notice}'

    # ----------------------------------------------------------------- update

    def update(self) -> None:
        self._relayout()
        if self.settings_panel.enabled:
            self._sync_display_button()
        self._cpu_poll()
        self.ambience.update(time.dt)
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
        self.cam_yaw = self.CAM_YAW
        self.cam_pitch = self.CAM_PITCH
        self.cam_dist = self.CAM_DIST
        self.cam_target = Vec3(self.CAM_CENTER)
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
                centre = self.CAM_CENTER
                self.cam_target.x = min(centre.x + lim, max(centre.x - lim, self.cam_target.x))
                self.cam_target.z = min(centre.z + lim, max(centre.z - lim, self.cam_target.z))
                self._apply_camera()

    def _apply_camera(self) -> None:
        """Place the camera from the orbit state (reset: the reference view)."""
        # Keep the whole three-board stack in view at any window shape: the
        # lens is at least HORIZONTAL_FOV wide and at least VERTICAL_FOV tall.
        aspect = window.aspect_ratio
        t_h = tan(radians(self.HORIZONTAL_FOV) / 2)
        t_v = tan(radians(self.VERTICAL_FOV) / 2)
        camera.fov = degrees(2 * atan(max(t_h, t_v * aspect)))
        yaw = radians(self.cam_yaw)
        pitch = radians(self.cam_pitch)
        back = Vec3(sin(yaw) * cos(pitch), sin(pitch), cos(yaw) * cos(pitch))
        right = Vec3(-cos(yaw), 0, sin(yaw))  # the camera's screen-right (no roll)
        # Perspective makes the stack's outline lopsided (nearer boards look
        # bigger), so slide sideways until it sits centred left-to-right.  The
        # slide is worked out from the un-panned pivot, so a middle-drag pan
        # still moves the view.
        shift = self._centring_shift(self.CAM_CENTER + back * self.cam_dist, back, right)
        camera.position = self.cam_target + back * self.cam_dist + right * shift
        # Aim straight at the target with no roll (look_at leaves the horizon
        # tilted by several degrees); this matches the browser build's view.
        camera.rotation = (self.cam_pitch, self.cam_yaw - 180.0, 0)
        set_camera_position(camera.position)

    def _frame_points(self) -> list[Vec3]:
        """Corners of the board slabs: the outline the camera keeps centred."""
        half = SLAB / 2
        return [
            Vec3(sx * half, level * LEVEL_GAP + dy, level * BOARD_DZ + sz * half)
            for level in self.LEVELS
            for sx in (-1, 1)
            for sz in (-1, 1)
            for dy in (-0.2, -1.0)  # slab top and bottom
        ]

    def _centring_shift(self, eye: Vec3, back: Vec3, right: Vec3) -> float:
        """How far to slide the camera (at ``eye``, looking along ``-back``) to
        its right so the boards' outline is centred horizontally on screen."""
        points = self._frame_points()
        shift = 0.0
        for _ in range(4):  # each pass cuts the error about five-fold
            slopes = []
            for point in points:
                v = point - eye - right * shift
                depth = -v.dot(back)
                if depth > 0.1:
                    slopes.append(v.dot(right) / depth)
            if not slopes:
                break
            shift += (min(slopes) + max(slopes)) / 2 * self.cam_dist
        return shift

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
        if os.environ.get('CHESS3D_SMOKE'):
            mover = max(self.game.pieces, key=lambda p: len(self.game.legal_moves(p)))
            self._select(mover)
        self.app.run()
