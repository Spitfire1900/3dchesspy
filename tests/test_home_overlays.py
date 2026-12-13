"""Home screen Help / Settings overlays and the settings shared by every mode (headless)."""

from types import SimpleNamespace

import pytest

from chess3d import app as base
from chess3d.home_padd import HomeScreen
from chess3d.sound import Ambience, SoundBank


def front_end() -> base.Chess3D:
    """A Chess3D with only what Help and Settings touch: no window needed."""
    chess = base.Chess3D.__new__(base.Chess3D)
    chess.settings = base.SETTINGS
    chess.sound = SoundBank()
    chess.sound.play = lambda *a, **k: None
    chess.ambience = Ambience(loader=lambda pack: None)
    chess.selected = None
    chess.settings_buttons = {k: SimpleNamespace(text='') for k, _ in base.Chess3D.SETTINGS_ROWS}
    for name in ('help_panel', 'settings_panel', 'lesson_panel', 'draw_panel'):
        setattr(chess, name, SimpleNamespace(enabled=False))
    return chess


@pytest.fixture(autouse=True)
def restore_settings():
    saved = dict(base.SETTINGS)
    yield
    base.SETTINGS.clear()
    base.SETTINGS.update(saved)


@pytest.mark.parametrize('row', ['help', 'settings'])
def test_system_row_opens_over_the_home_screen(row):
    chess = front_end()
    home = HomeScreen(chess)
    home.active, home.root, home.shade = True, object(), SimpleNamespace(enabled=False)
    started = []
    home.launch = home.resume_game = lambda *a, **k: started.append(a)
    home.selected = home.items.index(('sys', row))
    panel = getattr(chess, f'{row}_panel')

    home.input('enter')
    assert panel.enabled and home.shade.enabled
    for key in ('enter', 'space', '1', '2', '3', 'down arrow', 'left mouse down'):
        home.input(key)
    assert home.selected == home.items.index(('sys', row))

    home.input('escape')  # closes the overlay rather than quitting
    assert not panel.enabled and not home.shade.enabled
    assert home.active and not home.hosted and not started


def test_settings_carry_over_to_other_modes():
    first = front_end()
    for key in ('sound', 'music', 'glow'):
        first._toggle_setting(key)
    first._cycle_volume()
    first._cycle_ambience_volume()

    other = front_end()  # as a mode launched afterwards builds its own audio and panel
    other._apply_settings()
    assert not other.sound.enabled and not other.ambience.enabled
    assert not other.settings['glow']
    assert other.sound.volume == first.sound.volume != SoundBank().volume
    assert other.ambience.volume == first.ambience.volume != Ambience().volume
    assert other.settings_buttons['music'].text == 'Off'


def test_frame_rate_counter_is_off_by_default_and_follows_the_setting(monkeypatch):
    counter = SimpleNamespace(enabled=True)
    monkeypatch.setattr(base.window, 'fps_counter', counter, raising=False)
    assert ('fps', 'Frame rate counter') in base.Chess3D.SETTINGS_ROWS
    chess = front_end()
    chess._apply_settings()
    assert not counter.enabled and chess.settings_buttons['fps'].text == 'Off'
    chess._toggle_setting('fps')
    assert counter.enabled
    chess._toggle_setting('fps')
    assert not counter.enabled
