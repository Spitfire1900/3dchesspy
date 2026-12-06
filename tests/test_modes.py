from chess3d import modes


def test_registry_ids_and_lookup():
    assert modes.MODE_IDS == ('3dc', 'standard', 'startrek')
    assert modes.get('standard').title == 'Standard Chess'
    assert modes.get('nope') is None


def test_requested_mode_from_env():
    assert modes.requested_mode({'CHESS3D_MODE': ' Standard '}) == 'standard'
    assert modes.requested_mode({'CHESS3D_MODE': 'bogus'}) is None
    assert modes.requested_mode({}) is None


def test_availability_tolerates_missing_and_stub_modules():
    stub = modes.get('standard').availability()
    assert stub in (modes.SOON, modes.READY)
    ghost = modes.Mode('x', 'X', '', 'chess3d.modes.nope', 'go', (0, 0, 0))
    assert ghost.availability() == modes.MISSING
    assert ghost.load() is None
