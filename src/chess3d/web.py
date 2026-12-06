"""Browser entry point: the Python half of the WebAssembly (Pyodide) build.

The page (``web/``) loads Pyodide, imports this module and drives it through
the small, plain-data API of :class:`WebApp`.  Everything that is *game* is
the same Python the desktop app uses -- the rules engine, the interaction
:class:`~chess3d.controller.Controller`, the lesson text, the piece
models (``pieces3d``), the lighting GLSL (``shaders``), the sound-event logic
(``sound.SoundBank`` / ``sound.Ambience``) and the layout numbers
(``layout``).  JavaScript only renders (Three.js), picks, and draws the HUD.

Importable under plain CPython too (``js`` is only needed by the audio
glue), which is how the tests exercise it.
"""

from __future__ import annotations

import json
import pickle
from array import array

from chess3d import layout
from chess3d.ai import LEVELS, choose_move
from chess3d.controller import Controller
from chess3d.engine import Color, PieceType
from chess3d.guide import HELP_SECTIONS, PIECE_GUIDE, PIECE_ORDER, lesson_sections
from chess3d.sound import AMBIENCE_PACKS, AMBIENCE_VOLUMES, EVENTS, VOLUMES, Ambience, SoundBank


def cpu_search(state: bytes, level_name: str) -> str:
    """One computer move: ``state`` is a pickled history-free ``Game`` (what the
    controller hands out), the result JSON ``[from, to, promotion]`` or ``null``.
    Runs on the main thread or in ``web/src/cpu-worker.js``'s own interpreter."""
    if hasattr(state, 'to_py'):  # a JS Uint8Array from the page
        state = state.to_py()
    level = next(lv for lv in LEVELS if lv.name == level_name)
    choice = choose_move(pickle.loads(state), level)
    if choice is None:
        return 'null'
    frm, to, promo = choice
    return json.dumps([list(frm), list(to), promo.value if promo is not None else None])


class JsClip:
    """Adapts a JS audio handle (``web/src/audio.js``) to the clip interface
    that ``SoundBank`` and ``Ambience`` expect from an Ursina ``Audio``."""

    def __init__(self, handle) -> None:
        self._h = handle

    @property
    def length(self) -> float:
        return float(self._h.length)

    @property
    def volume(self) -> float:
        return float(self._h.volume)

    @volume.setter
    def volume(self, value: float) -> None:
        self._h.volume = value

    def play(self, start: float = 0) -> None:
        self._h.play(start)

    def pause(self) -> None:
        self._h.pause()

    def resume(self) -> None:
        self._h.resume()

    def stop(self) -> None:
        self._h.stop()


class WebSoundBank(SoundBank):
    """``SoundBank`` whose clips are HTML audio elements instead of Ursina's."""

    def __init__(self, audio) -> None:
        super().__init__()
        self._audio = audio

    def _clip(self, event: str):
        if event not in self._clips:
            handle = self._audio.sfx(event)
            self._clips[event] = JsClip(handle) if handle is not None else None
        return self._clips[event]


def _web_ambience(audio) -> Ambience:
    def loader(pack: str):
        handle = audio.ambience(pack)
        return JsClip(handle) if handle is not None else None

    return Ambience(loader=loader)


class WebApp:
    """What the page talks to.  Every method returns JSON text or bytes."""

    def __init__(self, audio=None) -> None:
        self.audio = audio
        self.sound = WebSoundBank(audio) if audio is not None else None
        self.ambience = _web_ambience(audio) if audio is not None else None
        self.controller = Controller(self.sound)
        self.settings = {
            'sound': True,
            'music': True,
            'animations': True,
            'guides': True,
            'glow': True,
        }
        self._mesh_cache: dict[tuple[str, str], list[dict]] = {}

    # ----------------------------------------------------------- static data
    def scene_config(self) -> str:
        """Layout, palette, camera numbers and per-square textures."""
        squares = []
        for level in range(3):
            for rank in range(8):
                for file in range(8):
                    kind, variant = layout.square_variant((level, rank, file))
                    squares.append(
                        {
                            'pos': [level, rank, file],
                            'world': layout.world((level, rank, file)),
                            'texture': f'{kind}_{variant}.png',
                            'dark': kind == 'dark',
                        }
                    )
        return json.dumps(
            {
                'squares': squares,
                'boards': [
                    {
                        'centre': layout.board_centre(level),
                        'rgb': layout.FRAME_RGB[level],
                        'edge_rgb': layout.FRAME_EDGE_RGB[level],
                        'name': layout.BOARD_NAMES[level],
                    }
                    for level in range(3)
                ],
                'materials': {
                    'brass': layout.BRASS_MATERIAL,
                    'slab': layout.SLAB_MATERIAL,
                    'square_light': layout.square_material(False),
                    'square_dark': layout.square_material(True),
                    'piece': {
                        mat: {
                            'white': layout.piece_material(mat, True),
                            'black': layout.piece_material(mat, False),
                        }
                        for mat in ('body', 'metal', 'glow')
                    },
                },
                'level_gap': layout.LEVEL_GAP,
                'slab': layout.SLAB,
                'floor_y': layout.FLOOR_Y,
                'piece_scale': layout.PIECE_SCALE,
                'piece_height': {t.value: h for t, h in layout.PIECE_HEIGHT.items()},
                'wide_bodies': [t.value for t in layout.WIDE_BODIES],
                'shadow_dir': layout.SHADOW_DIR,
                'key_dir': layout.KEY_DIR,
                'fill_dir': layout.FILL_DIR,
                'brass': {
                    'base': layout.BRASS_RGB,
                    'light': layout.BRASS_LIGHT_RGB,
                    'dark': layout.BRASS_DARK_RGB,
                },
                'markers': {k: list(v) for k, v in layout.MARKER_RGBA.items()},
                'select_halo': layout.SELECT_HALO_RGBA,
                'select_core': layout.SELECT_CORE_RGBA,
                'check_square': layout.CHECK_SQUARE_RGB,
                'mini': {'light': layout.MINI_LIGHT_RGB, 'dark': layout.MINI_DARK_RGB},
                'camera': {
                    'center': layout.CAM_CENTER,
                    'yaw': layout.CAM_YAW,
                    'pitch': layout.CAM_PITCH,
                    'dist': layout.CAM_DIST,
                    'min_dist': layout.MIN_DIST,
                    'max_dist': layout.MAX_DIST,
                    'pitch_min': layout.PITCH_MIN,
                    'pitch_max': layout.PITCH_MAX,
                },
                'sound_events': list(EVENTS),
                'ambience_packs': list(AMBIENCE_PACKS),
                'volumes': list(VOLUMES),
                'ambience_volumes': list(AMBIENCE_VOLUMES),
            }
        )

    def shader_sources(self) -> str:
        """The desktop app's own lighting/glow GLSL, for the WebGL materials."""
        from chess3d import shaders

        def spec(shader):
            return {
                'fragment': shader.fragment,
                'inputs': {
                    k: (list(v) if isinstance(v, tuple) else v)
                    for k, v in shader.default_input.items()
                },
            }

        return json.dumps(
            {'studio': spec(shaders.studio_shader), 'glow': spec(shaders.glow_shader)}
        )

    def guide_data(self) -> str:
        pieces = []
        for piece_type in PIECE_ORDER:
            lesson = PIECE_GUIDE[piece_type]
            pieces.append(
                {
                    'type': piece_type.value,
                    'name': lesson.name,
                    'role': lesson.role,
                    'reach': lesson.reach,
                    'like': lesson.like,
                    'sections': [
                        {'title': title, 'body': list(body)}
                        for title, body in lesson_sections(lesson)
                    ],
                }
            )
        return json.dumps(
            {
                'help': [
                    {'key': s.key, 'title': s.title, 'body': list(s.body)} for s in HELP_SECTIONS
                ],
                'pieces': pieces,
                'piece_names': {t.value: n for t, n in layout.PIECE_NAMES.items()},
            }
        )

    # ------------------------------------------------------------ piece meshes
    def piece_mesh(self, type_name: str, color_name: str):
        """The piece model from ``pieces3d`` as per-material triangle groups.

        Returns ``[{mat, rgb, positions, normals, indices}, ...]`` where the
        buffers are little-endian float32 / uint32 bytes (Ursina coordinates).
        """
        from pyodide.ffi import to_js

        key = (type_name, color_name)
        if key not in self._mesh_cache:
            self._mesh_cache[key] = self._build_mesh(type_name, color_name)
        return to_js(self._mesh_cache[key], dict_converter=_object_from_entries())

    @staticmethod
    def _build_mesh(type_name: str, color_name: str) -> list[dict]:
        from ursina import Entity, flatten

        from chess3d.pieces3d import build_piece_mesh

        piece_type, color = PieceType(type_name), Color(color_name)
        root = Entity()
        root.scale = layout.PIECE_SCALE
        root.rotation_y = layout.PROFILE_YAW.get(piece_type, 0.0) + (
            0 if color is Color.WHITE else 180
        )
        build_piece_mesh(root, piece_type, color)
        groups: dict[tuple, dict] = {}
        for entity, positions, normals, tris in flatten(root):
            key = (getattr(entity, 'mat', 'body'), tuple(entity.color))
            g = groups.setdefault(key, {'p': array('f'), 'n': array('f'), 'i': array('I'), 'v': 0})
            for p in positions:
                g['p'].extend(p)
            for n in normals:
                g['n'].extend(n)
            g['i'].extend(g['v'] + t for t in tris)
            g['v'] += len(positions)
        return [
            {
                'mat': mat,
                'rgb': [round(c * 255) for c in col[:3]],
                'positions': g['p'].tobytes(),
                'normals': g['n'].tobytes(),
                'indices': g['i'].tobytes(),
            }
            for (mat, col), g in groups.items()
        ]

    # ------------------------------------------------------------ interaction
    def snapshot(self) -> str:
        return json.dumps(self.controller.snapshot())

    def click(self, payload: str) -> str:
        args = json.loads(payload)
        for key in ('square', 'target'):
            if args.get(key) is not None:
                args[key] = tuple(args[key])
        self.controller.click(**args)
        return self.snapshot()

    def choose_promotion(self, type_name: str) -> str:
        self.controller.choose_promotion(PieceType(type_name))
        return self.snapshot()

    def undo(self) -> str:
        self.controller.undo()
        return self.snapshot()

    def new_game(self) -> str:
        self.controller.new_game()
        return self.snapshot()

    # ------------------------------------------------------ computer, tutorial
    def cpu_request(self) -> str:
        """The search the controller is waiting for: ``{"job", "level"}`` or ``null``."""
        ctl = self.controller
        if not ctl.cpu_busy or ctl.cpu_position is None or ctl.cpu_level is None:
            return 'null'
        return json.dumps({'job': ctl.cpu_job, 'level': ctl.cpu_level.name})

    def cpu_state(self) -> bytes:
        from pyodide.ffi import to_js

        return to_js(pickle.dumps(self.controller.cpu_position))

    def cpu_search_here(self) -> str:
        """Fallback when no worker is available: search on the main thread."""
        ctl = self.controller
        return cpu_search(pickle.dumps(ctl.cpu_position), ctl.cpu_level.name)

    def cpu_finish(self, job: int, choice: str) -> str:
        data = json.loads(choice)
        parsed = None
        if data is not None:
            frm, to, promo = data
            parsed = (tuple(frm), tuple(to), PieceType(promo) if promo else None)
        self.controller.cpu_finish(job, parsed)
        return self.snapshot()

    def cycle_cpu_level(self) -> str:
        self.controller.cycle_cpu_level()
        return self.snapshot()

    def cycle_cpu_side(self) -> str:
        self.controller.cycle_cpu_side()
        return self.snapshot()

    def tutorial(self, action: str) -> str:
        getattr(self.controller, f'tut_{action}')()
        return self.snapshot()

    def play_sound(self, event: str) -> None:
        if self.sound is not None:
            self.sound.play(event)

    # --------------------------------------------------------------- settings
    def toggle_setting(self, key: str) -> bool:
        self.settings[key] = not self.settings[key]
        if key == 'sound' and self.sound:
            self.sound.enabled = self.settings[key]
        if key == 'music' and self.ambience:
            self.ambience.set_enabled(self.settings[key])
        self.play_sound('ui_click')
        return self.settings[key]

    def cycle_volume(self) -> float:
        assert self.sound is not None
        i = min(range(len(VOLUMES)), key=lambda k: abs(VOLUMES[k] - self.sound.volume))
        self.sound.volume = VOLUMES[(i + 1) % len(VOLUMES)]
        self.play_sound('ui_click')
        return self.sound.volume

    def cycle_ambience_volume(self) -> float:
        assert self.ambience is not None
        vols = AMBIENCE_VOLUMES
        i = min(range(len(vols)), key=lambda k: abs(vols[k] - self.ambience.volume))
        self.ambience.set_volume(vols[(i + 1) % len(vols)])
        self.play_sound('ui_click')
        return self.ambience.volume

    def settings_state(self) -> str:
        return json.dumps(
            {
                **self.settings,
                'volume': self.sound.volume if self.sound else 0.75,
                'music_volume': self.ambience.volume if self.ambience else 0.3,
            }
        )

    def start_ambience(self) -> None:
        if self.ambience:
            self.ambience.start()

    def tick(self, dt: float) -> None:
        """Advance the ambient playlist (a few times a second is plenty)."""
        if self.ambience:
            self.ambience.update(dt)

    # ---------------------------------------------------------------- camera
    def camera(self, yaw: float, pitch: float, dist: float, target, aspect: float) -> str:
        position, fov = layout.camera_pose(yaw, pitch, dist, tuple(target), aspect)
        return json.dumps({'position': position, 'hfov': fov})

    def pan(self, target, yaw: float, dist: float, dx: float, dy: float) -> str:
        return json.dumps(layout.pan_target(tuple(target), yaw, dist, dx, dy))


def _object_from_entries():
    import js

    return js.Object.fromEntries
