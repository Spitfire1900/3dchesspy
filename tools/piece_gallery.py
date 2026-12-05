"""Render every piece type in both colours on marble squares (dev aid).

xvfb-run -a -s "-screen 0 1536x700x24" poetry run python tools/piece_gallery.py out.png
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from ursina import Entity, Ursina, Vec3, application, camera, color, destroy, invoke, window  # noqa: E402

from chess3d import app as game  # noqa: E402
from chess3d.engine import Color, PieceType  # noqa: E402
from chess3d.pieces3d import build_piece_mesh  # noqa: E402
from chess3d.shaders import set_camera_position, studio_shader  # noqa: E402

TYPES = [
    PieceType.PAWN,
    PieceType.ROOK,
    PieceType.KNIGHT,
    PieceType.BISHOP,
    PieceType.QUEEN,
    PieceType.KING,
    PieceType.PRINCE,
    PieceType.PRINCESS,
    PieceType.ABBEY,
    PieceType.CANNON,
    PieceType.GALLEY,
]


def main() -> None:
    out = sys.argv[1] if len(sys.argv) > 1 else 'gallery.png'
    yaw = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
    only = sys.argv[3].split(',') if len(sys.argv) > 3 else None
    types = [t for t in TYPES if only is None or t.value in only]
    app = Ursina(title='gallery', borderless=False, development_mode=False)
    application.asset_folder = ROOT
    window.color = color.rgb32(16, 24, 40)
    spacing = 1.0 if only is None else 1.6
    for row, col in enumerate((Color.WHITE, Color.BLACK)):
        for i, t in enumerate(types):
            name = 'light' if (i + row) % 2 == 0 else 'dark'
            sq = Entity(
                model='cube',
                scale=(spacing, 0.2, 1),
                position=((i - (len(types) - 1) / 2) * spacing, -0.1, row * 1.6),
                texture=f'assets/squares/{name}_0.png',
                shader=studio_shader,
            )
            sq.set_shader_input('gloss', 140.0)
            sq.set_shader_input('reflectivity', 0.4)
            sq.set_shader_input('rim_amount', 0.0)
            root = Entity(
                position=((i - (len(types) - 1) / 2) * spacing, 0.025, row * 1.6),
                rotation_y=yaw
                + (0 if col is Color.WHITE else 180)
                + (-45.0 if t in (PieceType.KNIGHT, PieceType.CANNON) else 0),
            )
            root.piece = SimpleNamespace(color=col, type=t)
            build_piece_mesh(root, t, col)
            game.Chess3D._decorate_piece(None, root)
            if os.environ.get('NOSHADOW'):
                for ch in list(root.children):
                    if getattr(ch, 'is_shadow', False):
                        destroy(ch)
    camera.fov = 36 if only is None else 18
    camera.position = Vec3(0, 6.0, -14)
    camera.look_at(Vec3(0, 0.9, 0.9))
    set_camera_position(camera.position)

    def shoot() -> None:
        from panda3d.core import Filename

        application.base.win.saveScreenshot(Filename(out))
        application.quit()

    invoke(shoot, delay=1.5)
    app.run()


if __name__ == '__main__':
    main()
