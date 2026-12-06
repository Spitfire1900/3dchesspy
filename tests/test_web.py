"""The browser build's Python half (everything except the actual JS glue)."""

import json
import sys
from pathlib import Path

import pytest

SHIM = Path(__file__).resolve().parents[1] / 'web' / 'py_shim'


@pytest.fixture()
def shim(monkeypatch):
    """Swap in the headless ``ursina`` stand-in the browser build ships."""
    for name in [m for m in sys.modules if m == 'ursina' or m.startswith('ursina.')]:
        monkeypatch.delitem(sys.modules, name)
    for name in ('chess3d.pieces3d', 'chess3d.shaders'):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.syspath_prepend(str(SHIM))
    yield
    for name in ('chess3d.pieces3d', 'chess3d.shaders'):
        sys.modules.pop(name, None)


def test_static_data_is_json_and_complete() -> None:
    from chess3d.web import WebApp

    app = WebApp()
    config = json.loads(app.scene_config())
    assert len(config['squares']) == 192
    assert len(config['boards']) == 3
    assert config['squares'][0]['texture'].endswith('.png')
    guide = json.loads(app.guide_data())
    assert len(guide['pieces']) == 11 and guide['help']
    snap = json.loads(app.snapshot())
    assert len(snap['pieces']) == 96 and snap['status'] == 'White to move'


def test_click_roundtrip_through_json() -> None:
    from chess3d.web import WebApp

    app = WebApp()
    pawn = next(p for p in json.loads(app.snapshot())['pieces'] if p['pos'] == [1, 1, 4])
    snap = json.loads(app.click(json.dumps({'piece_id': pawn['id']})))
    assert snap['selected'] == pawn['id'] and snap['targets']
    snap = json.loads(app.click(json.dumps({'square': [1, 3, 4], 'target': [1, 3, 4]})))
    assert snap['status'] == 'Black to move'


def test_shaders_are_the_desktop_glsl(shim) -> None:
    from chess3d.web import WebApp

    shaders = json.loads(WebApp().shader_sources())
    assert 'vec3 environment' in shaders['studio']['fragment']
    assert shaders['studio']['inputs']['key_dir'] == [-0.55, 0.78, -0.30]


def test_every_piece_model_bakes_to_triangles(shim) -> None:
    from chess3d.engine import Color, PieceType
    from chess3d.web import WebApp

    for piece_type in PieceType:
        for color in Color:
            groups = WebApp._build_mesh(piece_type.value, color.value)
            assert groups
            for g in groups:
                nverts = len(g['positions']) // 12
                assert nverts and len(g['normals']) == len(g['positions'])
                assert len(g['indices']) % 12 == 0  # whole triangles of uint32
                assert g['mat'] in {'body', 'metal', 'glow'}


def test_shim_rotation_matches_ursina_convention(shim) -> None:
    from ursina import Entity, Mesh, flatten

    # rotation_y 90: +z -> +x; rotation_x 90: +z -> -y, +y -> +z; rotation_z 90: +x -> -y
    cases = [((0, 90, 0), (0, 0, 1), (1, 0, 0)), ((90, 0, 0), (0, 0, 1), (0, -1, 0)),
             ((90, 0, 0), (0, 1, 0), (0, 0, 1)), ((0, 0, 90), (1, 0, 0), (0, -1, 0))]  # fmt: skip
    for rotation, vec, expected in cases:
        ent = Entity(
            model=Mesh(vertices=[vec], triangles=[0, 0, 0], normals=[vec]), rotation=rotation
        )
        pos = next(iter(flatten(ent)))[1][0]
        assert pos == pytest.approx(expected, abs=1e-6)


def test_cpu_request_roundtrip_through_json() -> None:
    from chess3d.web import WebApp, cpu_search

    app = WebApp()
    assert app.cpu_request() == 'null'
    app.cycle_cpu_level()
    app.cycle_cpu_side()  # Both: the computer opens
    request = json.loads(app.cpu_request())
    assert request['level'] == '1'
    import pickle

    choice = cpu_search(pickle.dumps(app.controller.cpu_position), request['level'])
    snap = json.loads(app.cpu_finish(request['job'], choice))
    assert snap['to_move'] == 'black' or snap['cpu']['busy']
    assert json.loads(app.tutorial('start'))['tutorial']['title'] == 'The pawn'
