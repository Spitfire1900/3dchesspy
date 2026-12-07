from chess3d import modes


def test_requested_mode_from_env():
    assert modes.requested_mode({'CHESS3D_MODE': ' Standard '}) == 'standard'
    assert modes.requested_mode({'CHESS3D_MODE': 'bogus'}) is None
    assert modes.requested_mode({}) is None


def test_all_modes_are_launchable():
    assert [m.availability() for m in modes.MODES] == [modes.READY] * 3
    ghost = modes.Mode('x', 'X', '', 'chess3d.modes.nope', 'go', (0, 0, 0))
    assert ghost.availability() == modes.MISSING
    assert ghost.load() is None
