"""Fullscreen / windowed choice: defaults, persistence and overrides (headless)."""

import pytest

from chess3d import display


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    monkeypatch.setattr(display, '_fullscreen', None)
    monkeypatch.delenv('CHESS3D_WINDOWED', raising=False)
    monkeypatch.delenv('CHESS3D_SMOKE', raising=False)


def restart(monkeypatch) -> bool:
    monkeypatch.setattr(display, '_fullscreen', None)
    return display.is_fullscreen()


def test_fullscreen_by_default_and_choice_survives_a_restart(monkeypatch):
    assert display.is_fullscreen()
    assert not display.config_path().exists()  # only an actual choice is written
    display.toggle()
    assert not restart(monkeypatch)
    display.toggle()
    assert restart(monkeypatch)


@pytest.mark.parametrize('text', ['not json', '[]', '{}', '{"fullscreen": "no"}'])
def test_bad_config_means_fullscreen(text):
    display.config_path().write_text(text)
    assert display.is_fullscreen()


def test_unwritable_config_is_ignored(monkeypatch, tmp_path):
    (tmp_path / 'file').write_text('')
    monkeypatch.setenv('CHESS3D_CONFIG_DIR', str(tmp_path / 'file'))
    display.toggle()
    assert not display.is_fullscreen()


@pytest.mark.parametrize(
    'env, expected',
    [
        ({'CHESS3D_WINDOWED': '1'}, False),
        ({'CHESS3D_SMOKE': '3'}, False),
        ({'CHESS3D_SMOKE': '3', 'CHESS3D_WINDOWED': '0'}, True),
    ],
)
def test_environment_overrides(monkeypatch, env, expected):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert display.is_fullscreen() is expected


def test_windowed_size():
    assert display.windowed_size(1920, 1080) == (1536, 864)
    assert display.windowed_size(1024, 768) == (960, 614)
    assert display.windowed_size(800, 600) == (800, 600)
