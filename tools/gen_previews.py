"""Render the HUD piece-card preview images into assets/previews/.

Run headless (from the project root):

    xvfb-run -a -s "-screen 0 512x512x24" poetry run python tools/gen_previews.py

Each of the 11 piece types is rendered once per colour on the card
background colour, framed, cropped and saved as
``assets/previews/<type>_<colour>.png`` (128x160).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from ursina import (  # noqa: E402
    AmbientLight,
    Entity,
    Ursina,
    Vec3,
    application,
    color,
    destroy,
    invoke,
    window,
)
from ursina.lights import DirectionalLight  # noqa: E402
from ursina.shaders.basic_lighting_shader import basic_lighting_shader  # noqa: E402

from chess3d.engine import Color, PieceType  # noqa: E402
from chess3d.pieces3d import build_piece_mesh  # noqa: E402

RAW = Path('/tmp/opencode/preview_raw')
RAW.mkdir(parents=True, exist_ok=True)

# Approximate piece heights, used to frame each preview.
HEIGHTS = {
    PieceType.PAWN: 0.95,
    PieceType.ROOK: 1.30,
    PieceType.KNIGHT: 1.15,
    PieceType.BISHOP: 1.70,
    PieceType.QUEEN: 2.05,
    PieceType.KING: 2.30,
    PieceType.PRINCE: 1.90,
    PieceType.PRINCESS: 1.85,
    PieceType.ABBEY: 1.75,
    PieceType.CANNON: 1.15,
    PieceType.GALLEY: 1.10,
}

JOBS = [(t, c) for t in HEIGHTS for c in (Color.WHITE, Color.BLACK)]

# Per-type camera distance multipliers, calibrated once by measuring each
# piece's height-fill in the rendered frame (target fill ~0.8).
DISTANCE_SCALE = {
    PieceType.PAWN: 0.68,
    PieceType.ROOK: 0.79,
    PieceType.KNIGHT: 0.74,
    PieceType.BISHOP: 0.82,
    PieceType.QUEEN: 0.84,
    PieceType.KING: 0.86,
    PieceType.PRINCE: 0.82,
    PieceType.PRINCESS: 0.83,
    PieceType.ABBEY: 0.81,
    PieceType.CANNON: 0.52,
    PieceType.GALLEY: 0.94,
}


def main() -> None:
    app = Ursina(
        title='preview gen',
        borderless=False,
        fullscreen=False,
        development_mode=False,
        vsync=True,
    )
    window.size = (384, 480)
    window.color = color.rgb32(8, 16, 34)

    sun = DirectionalLight(shadows=False)
    sun.position = Vec3(4, 8, -6)
    sun.look_at(Vec3(0, 1, 0))
    sun.color = color.rgb32(240, 230, 210)
    fill = DirectionalLight(shadows=False)
    fill.position = Vec3(-6, 3, -4)
    fill.look_at(Vec3(0, 1, 0))
    fill.color = color.rgb32(95, 130, 195)
    AmbientLight(color=color.rgb32(85, 95, 120))

    state = {'index': 0, 'piece': None}

    def setup_job() -> None:
        from ursina import camera

        index = state['index']
        if index >= len(JOBS):
            application.quit()
            return
        if state['piece'] is not None:
            destroy(state['piece'])
        piece_type, piece_color = JOBS[index]
        height = HEIGHTS[piece_type]
        # Cannon reads best from a wider angle so the barrel's silhouette
        # shows against the lit carriage.
        root = Entity(rotation_y=-60 if piece_type is PieceType.CANNON else -30)
        build_piece_mesh(root, piece_type, piece_color)
        for child in root.children:
            child.shader = basic_lighting_shader
        state['piece'] = root
        zoom = DISTANCE_SCALE[piece_type]
        camera.position = Vec3(1.3 * zoom, height * 0.65 * zoom, -1.5 * height * zoom)
        camera.look_at(Vec3(0, height * 0.48, 0))
        camera.fov = 40
        # Give the renderer a few frames before capturing this piece.
        invoke(shoot_job, delay=0.3)

    def shoot_job() -> None:
        from panda3d.core import Filename

        index = state['index']
        base = application.base
        if base is not None and base.win is not None:
            base.win.saveScreenshot(Filename(str(RAW / f'{index:02d}.png')))
        state['index'] = index + 1
        setup_job()

    invoke(setup_job, delay=0.3)
    app.run()


if __name__ == '__main__':
    main()
