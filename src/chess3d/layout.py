"""Scene layout, palette and camera maths shared by every front-end.

Pure Python with no engine imports, so the Ursina desktop app
(``chess3d.app``) and the browser build (``chess3d.web`` running under
Pyodide) place the boards, pieces and camera identically.  Coordinates are
Ursina's: Y up, left-handed.
"""

from __future__ import annotations

from math import atan, cos, degrees, hypot, radians, sin, tan

from chess3d.engine import Color, Game, GameState, Move, MoveKind, Piece, PieceType, Pos

# --------------------------------------------------------------------- camera
# The reference look: a symmetric corner view through a moderate lens, so the
# three boards keep near-identical perspective.
CAM_CENTER = (0.83, 2.89, 8.16)
CAM_YAW = 220.5
CAM_PITCH = 24.0
CAM_DIST = 57.5
MIN_DIST = 30.0
MAX_DIST = 85.0
PITCH_MIN = 15.0
PITCH_MAX = 70.0
HORIZONTAL_FOV = 29.6  # minimum horizontal extent
VERTICAL_FOV = 23.0  # minimum vertical extent (stack of 3 boards + margin)

# ---------------------------------------------------------------------- scene
WIDE_BODIES = {PieceType.KNIGHT, PieceType.CANNON, PieceType.GALLEY}
PIECE_SCALE = 1.2  # pieces are drawn bold: nearly a full square wide
SLAB = 8.4  # stone slab edge length (squares span 8)
FLOOR_Y = -2.3
LEVEL_GAP = 4.0  # vertical spacing between board planes
BOARD_DX = 0.68  # each level steps sideways...
BOARD_DZ = 7.32  # ...and back, so the cascade steps diagonally across the screen
BOARD_NAMES = ('Z - Bottom Board', 'Y - Middle Board', 'X - Top Board')

# Light rig, in world space (unit vectors pointing TOWARDS the light).
KEY_DIR = (-0.55, 0.78, -0.30)  # warm lantern light
FILL_DIR = (0.80, 0.35, -0.45)  # faint wormhole-blue spill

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

# Knights and cannons turn three-quarter to the camera so their profiles read
# clearly; everything else faces straight ahead (black pieces turn 180 more).
PROFILE_YAW = {PieceType.KNIGHT: -45.0, PieceType.CANNON: -45.0}

# -------------------------------------------------------------------- palette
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
CHECK_SQUARE_RGB = (210, 50, 40)
SELECT_HALO_RGBA = (120, 190, 255, 160)  # wormhole blue-white
SELECT_CORE_RGBA = (225, 240, 255, 220)
MOVE_MARKER_RGBA = (70, 235, 140, 215)
LEVEL_MARKER_RGBA = (255, 200, 60, 225)
CAPTURE_MARKER_RGBA = (255, 70, 60, 235)
MINI_LIGHT_RGB = (214, 184, 140)
MINI_DARK_RGB = (122, 50, 66)

MARKER_RGBA = {
    'move': MOVE_MARKER_RGBA,
    'level': LEVEL_MARKER_RGBA,
    'capture': CAPTURE_MARKER_RGBA,
}


# ------------------------------------------------------- studio_shader inputs
BRASS_MATERIAL = {
    'gloss': 70.0,
    'spec_amount': 0.9,
    'reflectivity': 0.55,
    'rim_amount': 0.35,
    'metal': 1.0,
}
SLAB_MATERIAL = {
    'gloss': 40.0,
    'spec_amount': 0.25,
    'reflectivity': 0.12,
    'rim_amount': 0.25,
    'exposure': 1.15,
}


def square_material(dark: bool) -> dict[str, float]:
    return {
        'gloss': 90.0,
        'spec_amount': 0.40,
        'reflectivity': 0.34 if dark else 0.16,
        'rim_amount': 0.0,
        'exposure': 1.30 if dark else 1.40,
    }


def piece_material(mat: str, white: bool) -> dict[str, float]:
    """Bajoran-temple look: carved alabaster (white) or indigo obsidian (black)
    stone ('body'), hammered-metal trim ('metal') and the emissive Orb ('glow')."""
    if mat == 'glow':
        return {
            'gloss': 120.0,
            'spec_amount': 0.8,
            'reflectivity': 0.2,
            'rim_amount': 0.2,
            'emission': 0.8,
            'exposure': 1.1,
        }
    if mat == 'metal':
        return {
            'gloss': 90.0,
            'spec_amount': 1.3,
            'reflectivity': 0.5,
            'rim_amount': 0.35,
            'metal': 1.0,
            'exposure': 1.0,
        }
    return {
        'gloss': 45.0 if white else 150.0,
        'spec_amount': 0.35 if white else 1.3,
        'reflectivity': 0.12 if white else 0.2,
        'rim_amount': 0.25 if white else 0.3,
        'exposure': 1.0 if white else 1.05,
    }


# ----------------------------------------------------------------- geometry
def world(pos: Pos) -> tuple[float, float, float]:
    """Board coordinates (level, rank, file) to the playing-plane position.

    The levels cascade diagonally: each board is shifted toward the far corner
    and raised, slightly overlapping the one below, like the reference layout.
    """
    level, rank, file = pos
    return (
        file - 3.5 + level * BOARD_DX,
        level * LEVEL_GAP,
        rank - 3.5 + level * BOARD_DZ,
    )


def board_centre(level: int) -> tuple[float, float, float]:
    """Centre of a board's slab on the playing plane."""
    return (level * BOARD_DX, level * LEVEL_GAP, level * BOARD_DZ)


def square_variant(pos: Pos) -> tuple[str, int]:
    """Which marble texture a square wears: ``('light'|'dark', 0..3)``."""
    level, rank, file = pos
    return (
        'light' if (rank + file) % 2 == 0 else 'dark',
        (level * 7 + rank * 13 + file * 5) % 4,
    )


def camera_pose(
    yaw: float, pitch: float, dist: float, target: tuple[float, float, float], aspect: float
) -> tuple[tuple[float, float, float], float]:
    """Orbit camera position and horizontal field of view (degrees).

    Keeps the whole three-board stack in view at any window shape: the lens is
    at least ``HORIZONTAL_FOV`` wide and at least ``VERTICAL_FOV`` tall.
    """
    t_h = tan(radians(HORIZONTAL_FOV) / 2)
    t_v = tan(radians(VERTICAL_FOV) / 2)
    fov_h = degrees(2 * atan(max(t_h, t_v * aspect)))
    ya, pa = radians(yaw), radians(pitch)
    position = (
        target[0] + sin(ya) * cos(pa) * dist,
        target[1] + sin(pa) * dist,
        target[2] + cos(ya) * cos(pa) * dist,
    )
    return position, fov_h


def pan_target(
    target: tuple[float, float, float], yaw: float, dist: float, dx: float, dy: float
) -> tuple[float, float, float]:
    """Middle-drag pan: slide the orbit target over the ground, clamped."""
    ya = radians(yaw)
    right = (-cos(ya), sin(ya))  # screen-right on the ground (x, z)
    fwd = (-sin(ya), -cos(ya))  # screen-up on the ground
    scale = dist * 0.4
    x = target[0] - right[0] * dx * scale - fwd[0] * dy * scale
    z = target[2] - right[1] * dx * scale - fwd[1] * dy * scale
    lim = 6.0 + 0.14 * dist  # tighter when zoomed in
    x = min(CAM_CENTER[0] + lim, max(CAM_CENTER[0] - lim, x))
    z = min(CAM_CENTER[2] + lim, max(CAM_CENTER[2] - lim, z))
    return (x, target[1], z)


# ------------------------------------------------------------ game -> text
def marker_kind(game: Game, piece: Piece, target: Pos) -> str:
    """Green ``move``: empty square on the same board; gold ``level``: level
    change; red ``capture``: an occupied square."""
    if target in game.grid:
        return 'capture'
    if target[0] != piece.pos[0]:
        return 'level'
    return 'move'


def status_string(game: Game) -> str:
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


def move_event(game: Game, move: Move, capture: bool, cross: bool) -> str:
    """Name of the sound event for a move that has just been applied to ``game``."""
    state = game.state
    if state is GameState.DRAW:
        return 'draw'
    if state is not GameState.PLAYING:
        return 'win'
    if game.in_check:
        return 'check'
    if move.kind is MoveKind.PROMOTION:
        return 'promote'
    if move.kind is MoveKind.CASTLE:
        return 'castle'
    if capture:
        return 'capture'
    return 'move_cross' if cross else 'move'
