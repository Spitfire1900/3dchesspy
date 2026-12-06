"""Entry-point contract of the Standard Chess mode (no window needed)."""

import inspect

from chess3d.__main__ import _selected_mode


def test_launch_signature():
    from chess3d.modes.standard import StandardChess3D, launch_standard

    params = inspect.signature(launch_standard).parameters
    assert list(params) == ['app', 'host_module', 'on_exit']
    assert params['app'].default is None and params['on_exit'].default is None
    assert callable(StandardChess3D.stop)


def test_mode_selection(monkeypatch):
    monkeypatch.delenv('CHESS3D_MODE', raising=False)
    assert _selected_mode([]) == ''
    assert _selected_mode(['--mode', 'standard']) == 'standard'
    assert _selected_mode(['--mode=standard']) == 'standard'
    monkeypatch.setenv('CHESS3D_MODE', 'standard')
    assert _selected_mode([]) == 'standard'
    assert _selected_mode(['--mode', '3dc']) == '3dc'


def test_standard_guide_covers_every_piece():
    from chess3d.standard.engine import Game
    from chess3d.standard.guide import PIECE_GUIDE, PIECE_ORDER

    on_board = {piece.type for piece in Game().pieces}
    assert on_board == set(PIECE_GUIDE) == set(PIECE_ORDER)
