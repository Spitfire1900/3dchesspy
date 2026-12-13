"""Fullscreen / windowed state, shared by the home screen and every mode.

The game starts fullscreen.  The Settings panel (or F11) switches live, and the
choice is remembered in ``<user config dir>/3dchesspy/display.json``.

``CHESS3D_WINDOWED=1`` starts windowed (``0`` forces fullscreen) whatever was
saved; ``CHESS3D_SMOKE`` runs are windowed unless that says otherwise.
``CHESS3D_CONFIG_DIR`` moves the config file.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from direct.showbase.DirectObject import DirectObject
from panda3d.core import WindowProperties
from ursina import Ursina, application, camera, window

MIN_SIZE = (960, 600)  # smallest window we ask for: the HUD gets cramped below this

_fullscreen: bool | None = None  # None until first asked for
_keys = DirectObject()  # hears F11 even while a screen has the scene entities disabled


def config_path(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get('CHESS3D_CONFIG_DIR'):
        return Path(env['CHESS3D_CONFIG_DIR']) / 'display.json'
    if sys.platform == 'win32' and env.get('APPDATA'):
        root = Path(env['APPDATA'])
    elif sys.platform == 'darwin':
        root = Path.home() / 'Library' / 'Application Support'
    else:
        root = Path(env.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    return root / '3dchesspy' / 'display.json'


def _load() -> bool | None:
    try:
        value = json.loads(config_path().read_text(encoding='utf-8'))['fullscreen']
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        return None  # missing or unreadable: use the default
    return value if isinstance(value, bool) else None


def _save(value: bool) -> None:
    try:
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'fullscreen': value}) + '\n', encoding='utf-8')
    except (OSError, RuntimeError):
        pass  # the choice still holds for this run


def _initial() -> bool:
    forced = os.environ.get('CHESS3D_WINDOWED', '').strip().lower()
    if forced:
        return forced in ('0', 'false', 'no', 'off')
    if os.environ.get('CHESS3D_SMOKE'):
        return False
    return _load() is not False


def is_fullscreen() -> bool:
    global _fullscreen
    if _fullscreen is None:
        _fullscreen = _initial()
    return _fullscreen


def set_fullscreen(value: bool) -> None:
    """Switch the running window and remember the choice."""
    global _fullscreen
    _fullscreen = bool(value)
    _apply(_fullscreen)
    _save(_fullscreen)


def toggle() -> None:
    set_fullscreen(not is_fullscreen())


def windowed_size(screen_w: int, screen_h: int) -> tuple[int, int]:
    """80% of the screen, but not under the minimum (nor bigger than the screen)."""
    return tuple(
        min(max(round(side * 0.8), least), side)
        for side, least in zip((screen_w, screen_h), MIN_SIZE, strict=True)
    )


def _apply(fullscreen: bool) -> None:
    base = application.base
    if base is None or not hasattr(base.win, 'request_properties'):
        return  # no window, or an offscreen buffer
    # The whole desktop: asking for its current size never changes the video mode.
    desktop = (base.pipe.get_display_width(), base.pipe.get_display_height())
    props = WindowProperties()
    props.set_fullscreen(fullscreen)
    if fullscreen:
        if min(desktop) > 0:
            props.set_size(*desktop)
    else:
        monitor = window.main_monitor
        x, y, w, h = (
            (monitor.x, monitor.y, monitor.width, monitor.height) if monitor else (0, 0, *desktop)
        )
        size = windowed_size(w, h)
        props.set_size(*size)
        props.set_origin(x + (w - size[0]) // 2, y + (h - size[1]) // 2)
    base.win.request_properties(props)


def _aspect_changed() -> None:
    """Replaces Ursina's handler, which also rescales the x of every HUD entity:
    our screens lay themselves out again when the aspect ratio changes."""
    camera.set_shader_input('window_size', [int(v) for v in application.base.win.get_size()])
    camera.ui_lens.set_film_size(camera._ui_size * 0.5 * window.aspect_ratio, camera._ui_size * 0.5)


def open_window(title: str) -> Ursina:
    """Create the game window (every launch path comes through here)."""
    from chess3d import render

    render.configure()
    app = Ursina(
        title=title,
        borderless=False,
        fullscreen=False,  # switched below; Ursina's own is only a screen-sized window
        development_mode=False,
        vsync=True,
    )
    window.fps_counter.enabled = False  # hidden from the first frame; Settings turns it on
    try:
        app.accept('aspectRatioChanged', _aspect_changed)
        _keys.accept('buttonDown', lambda key: key == 'f11' and toggle())
        ursina_keys = window.input_entity.input  # its own F11 would toggle a second way
        window.input_entity.input = lambda key: None if key == 'f11' else ursina_keys(key)
        _apply(is_fullscreen())
    except Exception as exc:  # noqa: BLE001 - a window-system quirk must not stop the game
        print('display setup failed:', exc, file=sys.stderr)
    render.install(application.base)
    return app
