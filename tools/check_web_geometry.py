"""Dev check: the browser build's headless ``ursina`` stand-in must bake every
piece model to the same world-space vertices as the real engine.

    python tools/check_web_geometry.py      # needs ursina and a display

Runs the real Ursina and the stand-in in separate subprocesses, then compares
all 22 piece models vertex by vertex.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
YAW = 'PROFILE_YAW.get(pt, 0.0) + (0 if col is Color.WHITE else 180)'
HEAD = f"""
import json, sys
sys.path.insert(0, {str(ROOT / 'src')!r})
"""
BODY = f"""
from chess3d.engine import Color, PieceType
from chess3d.layout import PIECE_SCALE, PROFILE_YAW
from chess3d.pieces3d import build_piece_mesh
out = {{}}
for pt in PieceType:
    for col in Color:
        root = Entity(); root.scale = PIECE_SCALE; root.rotation_y = {YAW}
        build_piece_mesh(root, pt, col)
        out[f'{{pt.value}}_{{col.value}}'] = collect(root)
json.dump(out, open(sys.argv[1], 'w'))
"""
REAL = (
    HEAD
    + """
from ursina import Entity, Ursina, application
from panda3d.core import Point3
Ursina()
render = application.base.render

def collect(root):
    pts = []
    for ch in root.children:
        if ch.model is not None:
            for v in ch.model.vertices:
                p = render.getRelativePoint(ch, Point3(*v))
                pts.append([p[0], p[1], p[2]])
    return pts
"""
    + BODY
    + '\nimport os; sys.stdout.flush(); os._exit(0)\n'
)
SHIM = (
    HEAD
    + f"""
sys.path.insert(0, {str(ROOT / 'web' / 'py_shim')!r})
from ursina import Entity, flatten

def collect(root):
    return [list(p) for _, pos, _, _ in flatten(root) for p in pos]
"""
    + BODY
)


def run(code: str, out: Path) -> dict:
    subprocess.run([sys.executable, '-c', code, str(out)], check=True, cwd=ROOT)
    return json.loads(out.read_text())


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        real = run(REAL, Path(tmp) / 'real.json')
        shim = run(SHIM, Path(tmp) / 'shim.json')
    worst = 0.0
    for key, pts in real.items():
        assert len(pts) == len(shim[key]), f'{key}: vertex count differs'
        for p, q in zip(pts, shim[key], strict=True):
            worst = max(worst, *(abs(a - b) for a, b in zip(p, q, strict=True)))
    print(f'{len(real)} models, {sum(map(len, real.values()))} vertices, worst error {worst:.2e}')
    return 0 if worst < 1e-3 else 1


if __name__ == '__main__':
    sys.exit(main())
