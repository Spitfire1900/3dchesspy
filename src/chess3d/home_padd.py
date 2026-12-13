"""Home screen, direction C: a brass-framed 'Replimat menu' padd.

Left column: the mode list (from :mod:`chess3d.modes`) plus Tutorial / Help /
Settings / Quit as padd rows.  Right: a live render-to-texture preview of the
selected mode (slowly turning boards), with title, tagline and spec lines.

Hook: ``home_padd.start(app)`` once at the end of ``Chess3D.__init__``.  While
the home screen is up the 3Dc scene and HUD are stashed; ``app.input`` /
``app.update`` are bypassed (the ambience keeps playing).
"""

from __future__ import annotations

import functools
import os
import sys
from math import atan, cos, degrees, radians, sin, tan
from time import monotonic

from panda3d.core import FrameBufferProperties, NodePath
from PIL import Image, ImageDraw
from ursina import (
    Button,
    Entity,
    Text,
    Texture,
    Vec3,
    application,
    camera,
    color,
    destroy,
    scene,
    time,
    window,
)
from ursina.shaders.unlit_shader import unlit_shader

from chess3d import meshes
from chess3d import modes as registry
from chess3d.engine import Color, Game, PieceType
from chess3d.startrek.engine import ATTACK_BOARDS, MAIN_BOARDS, TriDGame

MIN_ASPECT = 1.5  # layout is designed for 3:2 and wider
PV_W, PV_H = 1024, 512  # preview buffer; shown at a 2:1 viewport
ROW_PITCH, ROW_H = 0.11, 0.098
SYS_PITCH, SYS_H = 0.066, 0.058
SYSTEM_ROWS = (
    ('tutorial', 'Tutorial', 'lesson'),
    ('help', 'Help', 'help'),
    ('settings', 'Settings', 'gear'),
    ('quit', 'Quit', 'quit'),
)


def destroy_tree(entity: Entity) -> None:
    """Destroy an entity and all descendants (ursina's destroy() leaves children listed)."""
    for child in list(entity.children):
        destroy_tree(child)
    destroy(entity)


def _asset(*parts: str) -> str:
    return 'assets/' + '/'.join(parts)


# ---------------------------------------------------------------- textures
@functools.cache
def _glyph_texture(kind: str, rgb) -> Texture:
    """Tiny procedural mode glyphs: cascade of boards / one board / delta."""
    n, ss = 64, 4
    img = Image.new('RGBA', (n * ss, n * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = (*rgb, 255)
    w = 5 * ss
    if kind == '3dc':
        for i in range(3):
            x, y = (8 + i * 12) * ss, (40 - i * 12) * ss
            box = (x, y, x + 28 * ss, y + 14 * ss)
            d.polygon([(box[0] + 6 * ss, box[1]), (box[2], box[1]), (box[2] - 6 * ss, box[3]),
                       (box[0], box[3])], outline=c, width=w)  # fmt: skip
    elif kind == 'standard':
        s = 10 * ss
        for r in range(4):
            for f in range(4):
                if (r + f) % 2 == 0:
                    d.rectangle((12 * ss + f * s, 12 * ss + r * s, 12 * ss + (f + 1) * s - 1,
                                 12 * ss + (r + 1) * s - 1), fill=c)  # fmt: skip
        d.rectangle((12 * ss, 12 * ss, 52 * ss, 52 * ss), outline=c, width=3 * ss)
    else:  # delta (a starfleet-ish arrowhead)
        d.polygon([(32 * ss, 6 * ss), (56 * ss, 56 * ss), (32 * ss, 44 * ss), (8 * ss, 56 * ss)],
                  outline=c, width=w)  # fmt: skip
    return Texture(img.resize((n, n), Image.LANCZOS))


@functools.cache
def _backdrop_texture() -> Texture:
    """Aubergine-to-burgundy gradient with faint deck-plating lines."""
    w, h = 320, 200
    img = Image.new('RGB', (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            t = y / h
            u = abs(x / w - 0.5) * 2
            vig = 1 - 0.45 * u * u
            px[x, y] = (int((40 - 18 * t) * vig + 8), int((14 - 6 * t) * vig + 4),
                        int((34 - 12 * t) * vig + 8))  # fmt: skip
    d = ImageDraw.Draw(img, 'RGBA')
    for x in range(0, w, 20):
        d.line((x, 0, x, h), fill=(255, 190, 110, 9))
    for y in range(0, h, 20):
        d.line((0, y, w, y), fill=(255, 190, 110, 9))
    return Texture(img.resize((w * 3, h * 3), Image.BILINEAR))


@functools.cache
def _board_texture(cells: int) -> Texture:
    """cells x cells checker built from the game's own square textures."""
    from pathlib import Path

    root = Path(application.asset_folder) / 'assets' / 'squares'
    light = Image.open(root / 'light_0.png').convert('RGB').resize((64, 64))
    dark = Image.open(root / 'dark_0.png').convert('RGB').resize((64, 64))
    img = Image.new('RGB', (cells * 64, cells * 64))
    for r in range(cells):
        for f in range(cells):
            img.paste(light if (r + f) % 2 == 0 else dark, (f * 64, r * 64))
    return Texture(img)


# ---------------------------------------------------------- preview scenes
class Preview:
    """Offscreen camera + scene graph rendered into a texture for a UI quad."""

    def __init__(self, app) -> None:
        self.app = app
        base = application.base
        self.np = NodePath('padd_preview')  # NOT under render: invisible to the main view
        fbp = FrameBufferProperties()
        fbp.set_rgba_bits(8, 8, 8, 8)
        fbp.set_depth_bits(24)
        fbp.set_multisamples(4)  # resolved into the texture each frame
        self.buf = base.win.make_texture_buffer('padd_pv', PV_W, PV_H, fbp=fbp)
        if self.buf is None:  # driver without multisampled buffers
            self.buf = base.win.make_texture_buffer('padd_pv', PV_W, PV_H)
        self.buf.set_sort(-20)
        self.buf.set_clear_color((0.07, 0.02, 0.07, 1))
        self.buf.set_clear_color_active(True)
        self.texture = self.buf.get_texture()
        self.cam_pivot = Entity()
        self.cam_pivot.reparent_to(self.np)
        self.cam_node = base.make_camera(self.buf, scene=self.np, lens=None)
        self.cam_node.reparent_to(self.cam_pivot)
        lens = self.cam_node.node().get_lens()
        lens.set_aspect_ratio(PV_W / PV_H)
        lens.set_near_far(1.0, 400.0)
        from chess3d.app import _asset as game_asset
        from chess3d.app import _glow

        for scale, rgba in ((190, (90, 120, 230, 70)), (80, (170, 205, 255, 80)),
                            (28, (240, 248, 255, 130))):  # fmt: skip
            g = _glow(Entity(parent=self.cam_pivot, model='quad', texture=game_asset('glow.png'),
                             color=color.rgba32(*rgba), scale=scale, position=(34, 20, 160)),
                      order=1)  # fmt: skip
            g.set_depth_test(False)
        from chess3d import render
        from chess3d.shaders import ensure_scene_inputs

        ensure_scene_inputs(self.np)
        self.np.set_shader_input('haze', (0.075, 0.026, 0.030, 0.006))
        self.np.set_shader_input('haze_start', 60.0)
        self.shadows = None
        if render.shadows() is not None:  # same quality level as the game itself
            try:
                self.shadows = render.ShadowRig(self.np, size=2048, name='padd')
            except Exception as exc:  # noqa: BLE001 - the preview works unshadowed
                print('preview shadows disabled:', exc, file=sys.stderr)
        self.stages: dict[str, Entity] = {}
        self.current: str | None = None
        self.spin = 0.0
        self.rig = {
            '3dc': dict(yaw=220.5, pitch=24.0, dist=50.0, fov=23, lift=2.6, sway=14.0),
            'standard': dict(yaw=205.0, pitch=34.0, dist=21.0, fov=24, lift=0.2, sway=24.0),
            'startrek': dict(yaw=215.0, pitch=26.0, dist=36.0, fov=27, lift=1.0, sway=22.0),
        }

    # -- building blocks (kept tiny; the look matches the game's board frame)
    def _brass(self, parent, **kw):
        from chess3d.app import BRASS_RGB, _white_texture, set_material

        e = Entity(parent=parent, color=color.rgb32(*BRASS_RGB), texture=_white_texture(), **kw)
        return set_material(e, 'brass')

    def _board(self, parent, cells, center, rgb, edge_rgb, dark=False, thick=0.8):
        """Stone slab, checker top, brass rails and a glowing inlay line."""
        from chess3d.app import _asset as game_asset
        from chess3d.app import _glow, set_material

        cx, cy, cz = center
        slab_edge = cells + 0.4
        slab = Entity(parent=parent, model=meshes.bevel_box((slab_edge, thick, slab_edge), 0.07 if thick > 0.4 else 0.04),
                      texture=game_asset('slab_stone.png'), position=(cx, cy - 0.2 - thick / 2, cz))  # fmt: skip
        slab.texture_scale = (2, 1)
        set_material(slab, 'slab')
        top = Entity(parent=parent, model='plane', texture=_board_texture(cells),
                     scale=(cells, 1, cells), position=(cx, cy + 0.0, cz))  # fmt: skip
        set_material(top, 'square_light')
        half = slab_edge / 2
        for sgn in (-1, 1):
            for horiz in (True, False):
                ls = (cells - 0.1, 0.03, 0.07) if horiz else (0.07, 0.03, cells - 0.1)
                off, lo = sgn * (half + 0.02), sgn * (half - 0.26)
                rp = (cx, cy - 0.1, cz + off) if horiz else (cx + off, cy - 0.1, cz)
                lp = (cx, cy - 0.015, cz + lo) if horiz else (cx + lo, cy - 0.015, cz)
                self._brass(parent, model=meshes.rod(slab_edge + 0.1, 0.13),
                            rotation=(0, 0, 90) if horiz else (90, 0, 0), position=rp)  # fmt: skip
                Entity(parent=parent, model='cube', color=color.rgba32(*edge_rgb, 255),
                       scale=ls, position=lp, shader=unlit_shader)  # fmt: skip
                _glow(Entity(parent=parent, model='cube', color=color.rgba32(*rgb, 120),
                             scale=(ls[0] + (0 if horiz else 0.34), 0.3, ls[2] + (0.34 if horiz else 0)),
                             position=lp, texture=game_asset('glow_square.png')), order=3)  # fmt: skip
        for sx in (-1, 1):
            for sz in (-1, 1):
                self._brass(parent, model=meshes.finial(0.40),
                            position=(cx + sx * (half + 0.02), cy - 0.02, cz + sz * (half + 0.02)))  # fmt: skip

    def _piece(self, parent, ptype, col, x, y, z, scale=1.2):
        from chess3d.app import _asset as game_asset
        from chess3d.app import _soft, apply_piece_material
        from chess3d.pieces3d import build_piece_mesh

        yaw = {PieceType.KNIGHT: -45.0, PieceType.CANNON: -45.0}.get(ptype, 0.0)
        root = Entity(parent=parent, position=(x, y + 0.025, z), scale=scale,
                      rotation_y=yaw + (0 if col is Color.WHITE else 180))  # fmt: skip
        build_piece_mesh(root, ptype, col)
        apply_piece_material(root, col is Color.WHITE)
        sh = Entity(parent=parent, model='plane', texture=game_asset('shadow_soft.png'),
                    color=color.rgba32(0, 0, 8, 105), shader=unlit_shader,
                    position=(x, y + 0.012, z), scale=0.92 * scale / 1.2)  # fmt: skip
        _soft(sh, order=10)

    def _backdrop(self, parent, floor_rgb, extent=26):
        """Celestial-Temple glow far behind, and a coloured light pool on the deck."""
        from chess3d.app import _asset as game_asset
        from chess3d.app import _glow

        _glow(Entity(parent=parent, model='plane', texture=game_asset('glow.png'),
                     color=color.rgba32(*floor_rgb, 100), scale=(extent, 1, extent),
                     position=(0, -2.25, 0)), order=2)  # fmt: skip

    # -- the three mode scenes
    def _build(self, mode_id: str) -> Entity:
        from chess3d.app import (
            BOARD_DZ,
            FRAME_EDGE_RGB,
            FRAME_RGB,
            LEVEL_GAP,  # fmt: skip
        )

        stage = Entity(parent=self.stage_root)
        if mode_id == '3dc':
            piv = Vec3(0, 2.89, BOARD_DZ + 0.84)  # the preview orbits this point
            g = Game()
            for lv in range(3):
                cx, cy, cz = -piv.x, lv * LEVEL_GAP - piv.y, lv * BOARD_DZ - piv.z
                self._board(stage, 8, (cx, cy, cz), FRAME_RGB[lv], FRAME_EDGE_RGB[lv])
            for p in g.pieces:
                lv, r, f = p.pos
                self._piece(stage, p.type, p.color, f - 3.5 - piv.x,
                            lv * LEVEL_GAP - piv.y, r - 3.5 + lv * BOARD_DZ - piv.z)  # fmt: skip
            self._backdrop(stage, (246, 170, 80), 34)
        elif mode_id == 'standard':
            g = Game()
            self._board(stage, 8, (0, 0, 0), FRAME_RGB[1], FRAME_EDGE_RGB[1])
            for p in g.pieces:
                lv, r, f = p.pos
                if lv == 1:
                    self._piece(stage, p.type, p.color, f - 3.5, 0, r - 3.5)
            self._backdrop(stage, (44, 190, 176), 20)
        else:  # startrek: the opening position, three 4x4 tiers and four 2x2 attack boards
            gap = 2.5
            g = TriDGame()

            def at(rank, file, layer):
                return file - 2.5, layer * gap, rank - 4.5

            for name in (*MAIN_BOARDS, *ATTACK_BOARDS):
                size = 4 if name in MAIN_BOARDS else 2
                layer, rank, file = g.board_base(name)
                frame = (FRAME_RGB[2 - layer // 2], FRAME_EDGE_RGB[2 - layer // 2])
                if name not in MAIN_BOARDS:
                    frame = ((214, 52, 66), (255, 140, 140))
                center = at(rank + size / 2 - 0.5, file + size / 2 - 0.5, layer)
                self._board(stage, size, center, *frame, thick=0.8 if size == 4 else 0.25)
            for p in g.pieces:
                layer, rank, file = p.pos
                self._piece(stage, p.type, p.color, *at(rank, file, layer))
            self._backdrop(stage, (214, 52, 66), 30)
            stage.y = -6.0  # centre the 0-12.5 high stack on the camera target
        return stage

    def show(self, mode_id: str) -> None:
        if not hasattr(self, 'stage_root'):
            self.stage_root = Entity()
            self.stage_root.reparent_to(self.np)
        if mode_id not in self.stages:
            try:
                self.stages[mode_id] = self._build(mode_id)
            except Exception as exc:  # noqa: BLE001 - a broken preview must not kill the menu
                print('preview build failed:', mode_id, exc, file=sys.stderr)
                self.stages[mode_id] = Entity(parent=self.stage_root)
        for key, stage in self.stages.items():
            stage.enabled = key == mode_id
        if self.shadows is not None:
            self.shadows.fit(self.stages[mode_id], floor_y=None)
        self.current = mode_id
        self.spin = 0.0
        self.update(0.0)  # camera_pos must exist before the first render

    def update(self, dt: float) -> None:
        if self.current is None:
            return
        rig = self.rig.get(self.current, self.rig['standard'])
        self.spin += dt
        yaw = rig['yaw'] + rig['sway'] * sin(self.spin * 0.35) + self.spin * 3.0
        pitch = radians(rig['pitch'])
        yawr = radians(yaw)
        stage = self.stages[self.current]
        stage.rotation_y = 0
        lens = self.cam_node.node().get_lens()
        lens.set_fov(degrees(2 * atan(tan(radians(rig['fov']) / 2) * PV_W / PV_H)))
        off = Vec3(sin(yawr) * cos(pitch), sin(pitch), cos(yawr) * cos(pitch)) * rig['dist']
        self.cam_pivot.position = off + Vec3(0, rig['lift'], 0)
        self.cam_pivot.rotation = (rig['pitch'], yaw - 180.0, 0)
        self.np.set_shader_input('camera_pos', Vec3(*self.cam_pivot.world_position))

    def destroy(self) -> None:
        try:
            application.base.graphics_engine.remove_window(self.buf)
        except Exception:  # noqa: BLE001
            pass
        if self.shadows is not None:
            self.shadows.destroy()
            self.shadows = None
        # the preview's Entities live under a private NodePath: free them explicitly
        for stage in self.stages.values():
            destroy_tree(stage)
        self.stages.clear()
        if hasattr(self, 'stage_root'):
            destroy_tree(self.stage_root)
        destroy_tree(self.cam_pivot)
        # anything still hanging under the private NodePath (pieces reparented below)
        for e in list(scene.entities):
            if not e.is_empty() and self.np.is_ancestor_of(e):
                destroy(e)
        self.np.remove_node()


# ------------------------------------------------------------------- screen
class HomeScreen:
    def __init__(self, app) -> None:
        self.app = app
        self.active = False
        self.selected = 0
        self.items: list[tuple[str, str]] = [('mode', m.id) for m in registry.MODES] + [
            ('sys', key) for key, _, _ in SYSTEM_ROWS
        ]
        self.root: Entity | None = None
        self.preview: Preview | None = None
        self._stashed: list[Entity] = []
        self._teardown = None
        self.hosted = False  # a mode other than 3Dc owns the window
        self.tut_choice = 0  # which game's tutorial the Tutorial row starts
        self._aspect = 0.0
        self._flash_until = 0.0

    # ----------------------------------------------------- game stash/restore
    def _suspend_game(self) -> None:
        if self._stashed:
            return
        skip = {camera, camera.ui, self.root}
        for e in list(scene.entities):
            if e in skip or not e.enabled:
                continue
            if e.parent in (scene, camera.ui):
                self._stashed.append(e)
        kept = []
        for e in self._stashed:
            if e.is_empty() or e.is_singleton():
                continue
            e.enabled = False
            kept.append(e)
        self._stashed = kept

    def resume_game(self) -> None:
        """Leave the home screen and show the 3Dc scene again."""
        self._close_ui()
        for e in self._stashed:
            e.enabled = True
        self._stashed = []
        self.active = False
        self.app._apply_camera()
        self.app._relayout()
        self.app._update_minimaps()  # their piece dots start hidden until first refreshed

    # ------------------------------------------------------------ show / hide
    def show(self) -> None:
        if self._teardown:
            try:
                self._teardown()
            except Exception as exc:  # noqa: BLE001
                print('mode teardown failed:', exc, file=sys.stderr)
            self._teardown = None
        self.app._apply_settings()  # the mode being left may have changed them
        if self.hosted:
            self.hosted = False
            self.app.ambience.start()
        if self.active:
            self._close_ui()
        self.active = True
        app = self.app
        for panel in (app.help_panel, app.settings_panel, app.lesson_panel, app.draw_panel):
            panel.enabled = False  # else the stash would bring it back over the next game
        self._suspend_game()
        self._build_ui()
        self._select(self.selected, quiet=True)

    def _close_ui(self) -> None:
        if self.root is not None:
            destroy_tree(self.root)
            self.root = None
        if self.preview is not None:
            self.preview.destroy()
            self.preview = None

    # -------------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        from chess3d.app import (
            BRASS_LIGHT_RGB,
            BRASS_RGB,
            BUTTON_ON,
            LABEL_TEXT,
            TEXT_DIM,
            TEXT_MAIN,  # fmt: skip
            _icon_texture,
        )

        app = self.app
        real = self._aspect = window.aspect_ratio
        a = max(real, MIN_ASPECT)  # narrower windows shrink the whole layout (letterboxed)
        W = a / 2
        self.root = root = Entity(parent=camera.ui)
        self.backdrop = Entity(parent=root, model='quad', texture=_backdrop_texture(), z=2,
                               scale=(real + 0.1, 1.05))  # fmt: skip
        self.stage_ui = stage_ui = Entity(parent=root, scale=real / a if real < a else 1.0)
        root = stage_ui
        # Dims the menu and swallows its clicks while Help or Settings is open over it.
        self.shade = Entity(parent=self.root, model='quad', color=color.rgba32(20, 6, 16, 225),
                            scale=(4, 4), z=-4, collider='box', enabled=False)  # fmt: skip

        # Header
        hx = -W + 0.05
        Text(parent=root, text='3Dc', origin=(-0.5, 0), position=(hx + 0.0, 0.438, -0.01),
             scale=3.4, color=color.rgb32(*BRASS_LIGHT_RGB))  # fmt: skip
        Text(parent=root, text='PROMENADE  //  DEEP SPACE 9  //  THREE-DIMENSIONAL CHESS',
             origin=(-0.5, 0), position=(hx + 0.2, 0.432, -0.01), scale=0.95, color=LABEL_TEXT)  # fmt: skip
        Text(parent=root, text='SELECT A PROGRAM', origin=(-0.5, 0),
             position=(hx + 0.2, 0.402, -0.01), scale=0.7, color=TEXT_DIM)  # fmt: skip
        Entity(parent=root, model='quad', color=color.rgba32(*BRASS_RGB, 210),
               scale=(a - 0.1, 0.003), position=(0, 0.375, -0.01))  # fmt: skip
        app._glyph(root, W - 0.06, 0.43, 0.02)

        # Left padd: mode rows + system rows
        lw, lh = 0.44, 0.78
        lx, ly = -W + 0.05 + lw / 2, -0.045
        lp = app._panel((lx, ly), (lw, lh))
        lp.parent = root
        lp.position = (lx, ly, 0)
        top = lh / 2
        Text(parent=lp, text='PROGRAMS', origin=(-0.5, 0), position=(-lw / 2 + 0.06, top - 0.028, -0.01),
             scale=0.75, color=TEXT_DIM)  # fmt: skip
        self.rows: list[dict] = []
        y = top - 0.095
        for i, m in enumerate(registry.MODES):
            self.rows.append(
                self._row(lp, i, y, lw, ROW_H, m.title, m.tagline, m.accent, m.id, True)
            )
            y -= ROW_PITCH
        y -= 0.012
        Entity(parent=lp, model='quad', color=color.rgba32(*BRASS_RGB, 180),
               scale=(lw - 0.06, 0.002), position=(0, y + ROW_PITCH / 2 - 0.005, -0.01))  # fmt: skip
        Text(parent=lp, text='SYSTEM', origin=(-0.5, 0), position=(-lw / 2 + 0.03, y + 0.012, -0.01),
             scale=0.75, color=TEXT_DIM)  # fmt: skip
        y -= 0.05
        for j, (_key, label, icon) in enumerate(SYSTEM_ROWS):
            idx = len(registry.MODES) + j
            self.rows.append(
                self._row(lp, idx, y, lw, SYS_H, label, '', (196, 146, 66), icon, False)
            )
            y -= SYS_PITCH

        # Right: preview frame + info card
        rx0 = lx + lw / 2 + 0.04
        rx1 = W - 0.05
        rw = rx1 - rx0
        rcx = (rx0 + rx1) / 2
        vh = min(0.46, (rw - 0.1) / 2)
        vw = vh * 2
        pf = app._panel((rcx, 0.355 - (vh + 0.075) / 2), (rw, vh + 0.075), alpha=235)
        pf.parent = root
        pf.position = (rcx, 0.355 - (vh + 0.075) / 2, 0)
        self.preview = Preview(app)
        shot = Entity(parent=pf, model='quad', scale=(vw, vh), z=-0.005)
        shot.set_texture(self.preview.texture, 1)
        self.shot = shot
        Text(parent=pf, text='LIVE PREVIEW', origin=(-0.5, 0), position=(-vw / 2 + 0.015, vh / 2 - 0.02, -0.02),
             scale=0.75, color=color.rgba32(246, 214, 150, 230))  # fmt: skip
        self.pv_name = Text(parent=pf, text='', origin=(0.5, 0),
                            position=(vw / 2 - 0.015, vh / 2 - 0.02, -0.02), scale=0.75,
                            color=color.rgba32(246, 214, 150, 230))  # fmt: skip

        ytop = 0.355 - (vh + 0.075) - 0.03
        ih = ytop + 0.44
        ip = app._panel((rcx, ytop - ih / 2), (rw, ih))
        ip.parent = root
        ip.position = (rcx, ytop - ih / 2, 0)
        self.ip, self.iw, self.ih = ip, rw, ih
        left = -rw / 2 + 0.035
        self.i_title = Text(parent=ip, text='', origin=(-0.5, 0), position=(left, ih / 2 - 0.055, -0.01),
                            scale=2.5, color=TEXT_MAIN)  # fmt: skip
        self.i_tag = Text(parent=ip, text='', origin=(-0.5, 0), position=(left, ih / 2 - 0.105, -0.01),
                          scale=1.05, color=TEXT_DIM)  # fmt: skip
        self.i_status = Text(parent=ip, text='', origin=(-0.5, 0), position=(left, -ih / 2 + 0.085, -0.01),
                             scale=0.8, color=LABEL_TEXT)  # fmt: skip
        self.launch_btn = Button(parent=ip, text='', color=BUTTON_ON, highlight_color=color.rgba32(214, 150, 50, 255),
                                 pressed_color=color.rgba32(240, 176, 70, 255), scale=(0.27, 0.05),
                                 position=(left + 0.135, -ih / 2 + 0.045, -0.02))  # fmt: skip
        self.launch_btn.on_click = self.activate
        # The Tutorial row swaps the launch button for one button per game.
        self.tut_buttons: list[tuple[Button, Text]] = []
        for k, m in enumerate(registry.MODES):
            pos = (left + 0.1 + k * 0.215, -ih / 2 + 0.045)
            b = Button(parent=ip, text='', color=BUTTON_ON, highlight_color=color.rgba32(214, 150, 50, 255),
                       pressed_color=color.rgba32(240, 176, 70, 255), scale=(0.2, 0.05),
                       position=(*pos, -0.02))  # fmt: skip
            b.on_click = lambda i=k: self._start_tutorial(i)
            b.on_mouse_enter = lambda i=k: self._pick_tutorial(i)
            label = Text(parent=ip, text=m.title if len(m.title) <= 14 else 'Star Trek 3D',
                         origin=(0, 0), position=(*pos, -0.03), scale=0.95)  # fmt: skip
            self.tut_buttons.append((b, label))
        self.launch_lbl = Text(parent=ip, text='LAUNCH   [ENTER]', origin=(0, 0),
                               position=(left + 0.135, -ih / 2 + 0.045, -0.03), scale=1.1,
                               color=color.rgb32(36, 10, 22))  # fmt: skip
        self.spec_texts: list[tuple[Text, Text]] = []
        sx = rw / 2 - 0.40  # spec column hugs the right edge, clear of the title
        for k in range(4):
            sy = ih / 2 - 0.05 - k * 0.043
            lab = Text(parent=ip, text='', origin=(-0.5, 0), position=(sx, sy, -0.01), scale=0.8,
                       color=TEXT_DIM)  # fmt: skip
            val = Text(parent=ip, text='', origin=(-0.5, 0), position=(sx + 0.17, sy, -0.01), scale=1.1,
                       color=TEXT_MAIN)  # fmt: skip
            self.spec_texts.append((lab, val))
        self.spec_rule = Entity(parent=ip, model='quad', color=color.rgba32(*BRASS_RGB, 150),
                                scale=(0.002, ih - 0.1), position=(sx - 0.03, 0, -0.01))  # fmt: skip

        self.hint = Text(parent=root,
                         text='UP / DOWN  select      LEFT / RIGHT  choose tutorial      ENTER  launch      1-3  jump      ESC  quit',
                         origin=(0, 0), position=(0, -0.474, -0.01), scale=0.8, color=TEXT_DIM)  # fmt: skip
        self.flash = Text(parent=root, text='', origin=(0.5, 0), position=(W - 0.05, -0.474, -0.01),
                          scale=0.9, color=color.rgb32(255, 150, 120))  # fmt: skip
        self._icon_texture = _icon_texture

    def _row(self, parent, idx, y, width, height, title, tagline, accent, glyph, is_mode):
        from chess3d.app import TEXT_DIM, TEXT_MAIN

        x0 = -width / 2 + 0.03
        w = width - 0.06
        fill = Entity(parent=parent, model='quad', color=color.rgba32(0, 0, 0, 0), scale=(w, height),
                      position=(0, y, -0.004))  # fmt: skip
        bar = Entity(parent=parent, model='quad', color=color.rgba32(*accent, 255),
                     scale=(0.012, height), position=(x0 + 0.006, y, -0.008))  # fmt: skip
        if is_mode:
            tex = _glyph_texture(glyph, accent)
            gs = 0.05
        else:
            tex = self._icon_for(glyph)
            gs = 0.036
        icon = Entity(parent=parent, model='quad', texture=tex, scale=(gs, gs),
                      position=(x0 + 0.05, y, -0.01))  # fmt: skip
        ttl = Text(parent=parent, text=title, origin=(-0.5, 0),
                   position=(x0 + 0.095, y + (0.018 if tagline else 0), -0.01),
                   scale=1.3 if is_mode else 1.2, color=TEXT_MAIN)  # fmt: skip
        tag = Text(parent=parent, text=tagline, origin=(-0.5, 0), position=(x0 + 0.095, y - 0.02, -0.01),
                   scale=0.62, color=TEXT_DIM)  # fmt: skip
        num = Text(parent=parent, text=f'{idx + 1:02d}' if is_mode else '', origin=(0.5, 0),
                   position=(x0 + w - 0.012, y + height / 2 - 0.016, -0.01), scale=0.62, color=TEXT_DIM)  # fmt: skip
        btn = Button(parent=parent, text='', color=color.rgba32(0, 0, 0, 0),
                     highlight_color=color.rgba32(0, 0, 0, 0), pressed_color=color.rgba32(255, 170, 60, 40),
                     scale=(w, height), position=(0, y, -0.02))  # fmt: skip
        btn.on_mouse_enter = lambda i=idx: self._select(i)
        btn.on_click = lambda i=idx: (self._select(i, quiet=True), self.activate())
        return dict(
            fill=fill, bar=bar, icon=icon, title=ttl, tag=tag, num=num, btn=btn, accent=accent
        )

    def _icon_for(self, name):
        from chess3d.app import _icon_texture

        return _icon_texture(name)

    # -------------------------------------------------------------- selection
    def _select(self, index: int, quiet: bool = False) -> None:
        from chess3d.app import TEXT_DIM, TEXT_MAIN

        if self.root is None:
            return
        n = len(self.items)
        index %= n
        if index != self.selected and not quiet:
            self.app.sound.play('ui_click', gain=0.4)  # hovering is frequent: keep it soft
        self.selected = index
        tutorial_row = self.items[index] == ('sys', 'tutorial')
        self.launch_btn.enabled = self.launch_lbl.enabled = not tutorial_row
        for b, label in self.tut_buttons:
            b.enabled = label.enabled = tutorial_row
        dark = color.rgb32(40, 12, 24)
        for i, r in enumerate(self.rows):
            on = i == index
            r['fill'].color = color.rgba32(206, 148, 58, 240) if on else color.rgba32(0, 0, 0, 0)
            r['title'].color = dark if on else TEXT_MAIN
            r['tag'].color = color.rgb32(92, 44, 40) if on else TEXT_DIM
            r['num'].color = color.rgb32(92, 44, 40) if on else TEXT_DIM
            r['bar'].color = color.rgba32(*r['accent'], 255 if on else 140)
        kind, key = self.items[index]
        mode = registry.get(key) if kind == 'mode' else None
        if mode is not None:
            state = mode.availability()
            self.i_title.text = mode.title
            self.i_title.scale = 2.5 if len(mode.title) <= 14 else 2.1
            self.i_tag.text = mode.tagline
            for (lab, val), (name, value) in zip(self.spec_texts, mode.specs, strict=False):
                lab.text, val.text = name, value
            self.i_status.text = {
                registry.READY: 'STATUS:  READY',
                registry.SOON: 'STATUS:  COMING SOON',
                registry.MISSING: 'STATUS:  COMING SOON (MODULE NOT INSTALLED)',
            }[state]
            self.launch_lbl.text = (
                'LAUNCH   [ENTER]' if state == registry.READY else 'PREVIEW   [ENTER]'
            )
            self.pv_name.text = mode.title.upper()
            self.spec_rule.enabled = True
            self.preview.show(mode.id)
        else:
            info = {
                'tutorial': ('Tutorial', 'Short hands-on lessons. Choose a game.', None),
                'help': ('Help', 'The manual: pieces, boards, camera and tips.', '3dc'),
                'settings': ('Settings', 'Music, sound, glow and volume.', '3dc'),
                'quit': ('Quit', 'Leave the station.', None),
            }[key]
            self.i_title.text, self.i_tag.text = info[0], info[1]
            self.i_title.scale = 2.5
            for lab, val in self.spec_texts:
                lab.text = val.text = ''
            self.i_status.text = ''
            self.spec_rule.enabled = False
            self.launch_lbl.text = 'QUIT   [ENTER]' if key == 'quit' else 'OPEN   [ENTER]'
            if tutorial_row:
                self._pick_tutorial(self.tut_choice)
            elif info[2]:
                self.pv_name.text = '3DC'
                self.preview.show(info[2])
            else:
                self.pv_name.text = ''

    def _pick_tutorial(self, choice: int) -> None:
        """Highlight which game's tutorial ENTER will start, and preview it."""
        self.tut_choice = choice % len(registry.MODES)
        for k, (b, label) in enumerate(self.tut_buttons):
            on = k == self.tut_choice
            b.color = color.rgba32(206, 148, 58, 255) if on else color.rgba32(90, 40, 52, 255)
            label.color = color.rgb32(36, 10, 22) if on else color.rgb32(238, 222, 196)
        mode = registry.MODES[self.tut_choice]
        self.pv_name.text = mode.title.upper()
        self.preview.show(mode.id)

    def _start_tutorial(self, choice: int) -> None:
        self.tut_choice = choice
        self.launch(registry.MODES[choice].id, tutorial=True)

    def _say(self, text: str) -> None:
        self.flash.text = text
        self._flash_until = monotonic() + 2.5

    # ----------------------------------------------------------------- launch
    def activate(self) -> None:
        kind, key = self.items[self.selected]
        if key == 'tutorial':
            self._start_tutorial(self.tut_choice)
        elif kind == 'sys':
            self._system(key)
        else:
            self.launch(key)

    def launch(self, mode_id: str, tutorial: bool = False) -> None:
        mode = registry.get(mode_id)
        fn = mode.load() if mode else None
        if fn is None:
            self.app.sound.play('invalid')
            self._say('Coming soon: that program is not installed yet.')
            return
        self.app.sound.play('ui_click')
        self._close_ui()
        self.active = False
        self._suspend_game()
        if mode_id != '3dc':  # a hosted mode brings its own scene, input and music
            self.hosted = True
            self.app.ambience.stop()
        result = fn(self.app, tutorial=tutorial)
        self._teardown = result if callable(result) else None

    def _system(self, key: str) -> None:
        app = self.app
        if key == 'quit':
            application.quit()
            return
        # Opens over the home screen: no mode starts and the menu stays in charge of input.
        app.sound.play('ui_click')
        {'help': app._toggle_help, 'settings': app._toggle_settings}[key]()
        self.shade.enabled = True

    # ------------------------------------------------------ per-frame / input
    def input(self, key: str) -> None:
        if self.root is None:
            return
        if self.app._modal_open():  # Help / Settings is up: the menu underneath is inert
            if key == 'escape' or (key == 'h' and self.app.help_panel.enabled):
                self.app._close_modal()
                self.shade.enabled = self.app._modal_open()
            return
        if key in ('down arrow', 'tab', 's'):
            self._select(self.selected + 1)
        elif key in ('up arrow', 'shift tab', 'w'):
            self._select(self.selected - 1)
        elif key in ('left arrow', 'right arrow', 'a', 'd'):
            if self.items[self.selected][1] == 'tutorial':
                self._pick_tutorial(self.tut_choice + (1 if key in ('right arrow', 'd') else -1))
        elif key in ('enter', 'return', 'space'):
            self.activate()
        elif key == 'escape':
            application.quit()
        elif key in ('1', '2', '3') and int(key) <= len(registry.MODES):
            self._select(int(key) - 1)
            self.activate()

    def update(self) -> None:
        self.app.ambience.update(time.dt)
        if self.root is None:
            return
        if abs(window.aspect_ratio - self._aspect) > 1e-3:  # window reshaped: rebuild
            keep = self.selected
            self._close_ui()
            self._build_ui()
            self._select(keep, quiet=True)
        self.shade.enabled = self.app._modal_open()  # their Close buttons bypass input()
        if self.app.settings_panel.enabled:
            self.app._sync_display_button()  # F11 works here too
        if self.preview is not None:
            self.preview.update(time.dt)
        if self.flash.text and monotonic() > self._flash_until:
            self.flash.text = ''


def back_to_home(app) -> None:
    app.home.show()


def start(app) -> None:
    """Single startup hook: honour --mode / CHESS3D_MODE, else show the home screen."""
    home = app.home = HomeScreen(app)
    host = sys.modules['__main__']
    game_input, game_update = host.input, host.update

    def route(home_fn, game_fn):
        def handler(*args):
            if home.active:
                return home_fn(*args)
            if not home.hosted:  # the stashed 3Dc game must not see a hosted mode's input
                return game_fn(*args)

        return handler

    host.input = route(home.input, game_input)
    host.update = route(home.update, game_update)
    forced = registry.requested_mode()
    if forced is None:
        home.selected = 0
        want = os.environ.get('CHESS3D_HOME_SELECT')
        if want in registry.MODE_IDS:
            home.selected = registry.MODE_IDS.index(want)
        home.show()
    else:
        home.launch(forced)
