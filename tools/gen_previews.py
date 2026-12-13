"""Render the HUD piece-card / minimap icons into assets/previews/.

Run headless (from the project root):

    xvfb-run -a -s "-screen 0 1000x1300x24" poetry run python tools/gen_previews.py

Each of the 11 piece types is rendered per colour with the in-game studio
shader, once on black and once on white; the two frames give an exact alpha
channel (difference matting), so the cards and minimaps get clean cut-outs.
Output: ``assets/previews/<type>_<colour>.png`` (192x240, RGBA) and large
``docs/pieces_A/<type>_<colour>.png`` (480x600).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from PIL import Image  # noqa: E402
from ursina import Entity, Ursina, Vec3, application, camera, color, destroy, invoke, window  # noqa: E402

from chess3d import render  # noqa: E402
from chess3d.app import PIECE_HEIGHT, apply_piece_material  # noqa: E402
from chess3d.engine import Color, PieceType  # noqa: E402
from chess3d.pieces3d import build_piece_mesh  # noqa: E402
from chess3d.shaders import set_camera_position  # noqa: E402

RAW = ROOT / 'build' / 'preview_raw'
OUT = ROOT / 'assets' / 'previews'
BIG = ROOT / 'docs' / 'pieces_A'  # large 480x600 cut-outs of the same renders
RAW.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)

JOBS = [(t, c) for t in PIECE_HEIGHT for c in (Color.WHITE, Color.BLACK)]
SIZE = (960, 1200)  # rendered at 2x, then downsampled
# Knight / cannon / galley read best side-on; the rest from a three-quarter view.
# The game's key light sits behind-left of this camera; light icons from the front.
ICON_KEY = Vec3(-0.35, 0.70, -0.62)
YAW = {PieceType.KNIGHT: -90, PieceType.CANNON: -75, PieceType.GALLEY: -60}


def matte(black: Path, white: Path, dest: Path) -> None:
    b = Image.open(black).convert('RGB')
    w = Image.open(white).convert('RGB')
    bp, wp = b.load(), w.load()
    out = Image.new('RGBA', b.size)
    op = out.load()
    for y in range(b.size[1]):
        for x in range(b.size[0]):
            r0, g0, b0 = bp[x, y]
            r1, g1, b1 = wp[x, y]
            alpha = 1.0 - ((r1 - r0) + (g1 - g0) + (b1 - b0)) / (3 * 255.0)
            alpha = max(0.0, min(1.0, alpha))
            if alpha < 0.01:
                op[x, y] = (0, 0, 0, 0)
            else:
                op[x, y] = (
                    min(255, int(r0 / alpha)),
                    min(255, int(g0 / alpha)),
                    min(255, int(b0 / alpha)),
                    int(alpha * 255),
                )
    box = out.getchannel('A').point(lambda a: 255 if a > 10 else 0).getbbox()
    out = out.crop(box)
    # Pad to a 4:5 card, centred on the horizontal middle, base-aligned.
    w_, h_ = out.size
    pad = int(max(w_ * 1.25, h_ * 0.8) * 0.06)
    card_w = max(w_, int(h_ * 0.8)) + 2 * pad
    card_h = int(card_w * 1.25)
    card = Image.new('RGBA', (card_w, card_h), (0, 0, 0, 0))
    card.paste(out, ((card_w - w_) // 2, card_h - h_ - pad), out)
    card.resize((192, 240), Image.LANCZOS).save(dest)
    BIG.mkdir(parents=True, exist_ok=True)
    card.resize((480, 600), Image.LANCZOS).save(BIG / dest.name)


def main() -> None:
    render.configure()  # MSAA + mipmaps, as in the game
    app = Ursina(title='preview gen', borderless=False, fullscreen=False, development_mode=False)
    application.asset_folder = ROOT
    window.size = SIZE
    state = {'index': 0, 'phase': 0, 'piece': None}

    def setup_job() -> None:
        index = state['index']
        if index >= len(JOBS):
            application.quit()
            return
        if state['piece'] is not None:
            destroy(state['piece'])
        piece_type, piece_color = JOBS[index]
        height = PIECE_HEIGHT[piece_type]
        root = Entity(
            rotation_y=YAW.get(piece_type, -30) + (0 if piece_color is Color.WHITE else 0)
        )
        build_piece_mesh(root, piece_type, piece_color)
        apply_piece_material(root, piece_color is Color.WHITE)
        for part in root.children:  # key light from front-left of this camera
            part.set_shader_input('key_dir', ICON_KEY)
            if piece_color is Color.WHITE:  # no tonemapping here: keep the stone off white
                exposure = float(part.get_shader_input('exposure'))
                part.set_shader_input('exposure', exposure * 0.8)
            if getattr(part, 'mat', '') == 'glow':  # no bloom either: keep the Orb's hue
                part.set_shader_input('emission', 0.35)
        state['piece'] = root
        camera.fov = 22
        dist = max(height, 1.3) * 3.6
        camera.position = Vec3(dist * 0.28, height * 0.62 + dist * 0.12, -dist)
        camera.look_at(Vec3(0, height * 0.48, 0))
        set_camera_position(camera.position)
        state['phase'] = 0
        shoot()

    def shoot() -> None:
        from panda3d.core import Filename

        index, phase = state['index'], state['phase']
        window.color = color.black if phase == 0 else color.white
        if phase == 2:
            state['index'] += 1
            piece_type, piece_color = JOBS[index]
            name = f'{piece_type.value}_{"white" if piece_color is Color.WHITE else "black"}'
            matte(RAW / f'{name}_b.png', RAW / f'{name}_w.png', OUT / f'{name}.png')
            setup_job()
            return
        piece_type, piece_color = JOBS[index]
        name = f'{piece_type.value}_{"white" if piece_color is Color.WHITE else "black"}'
        suffix = 'b' if phase == 0 else 'w'

        def grab() -> None:
            application.base.win.saveScreenshot(Filename(str(RAW / f'{name}_{suffix}.png')))
            state['phase'] += 1
            shoot()

        invoke(grab, delay=0.25)

    invoke(setup_job, delay=0.4)
    app.run()


if __name__ == '__main__':
    main()
