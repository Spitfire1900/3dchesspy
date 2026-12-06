"""Assemble the static browser build in ``web/dist/``.

    python tools/build_web.py            # build
    python tools/build_web.py --serve    # build, then serve on http://localhost:8000

The output is plain static files (host anywhere).  It contains the page
(``web/``), a zip of the *same* Python modules the desktop game uses plus a
tiny ``ursina`` stand-in (``web/py_shim``), and the bundled assets.  Pyodide
and Three.js are loaded from a CDN at run time (pinned versions in
``web/src/main.js`` and ``web/index.html``).
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'
DIST = WEB / 'dist'
PKG = ROOT / 'src' / 'chess3d'

# Modules of the desktop game that run unchanged under Pyodide.
SHARED_MODULES = (
    '__init__',
    'engine',
    'ai',
    'tutorial',
    'guide',
    'sound',
    'pieces3d',
    'shaders',
    'layout',
    'controller',
    'web',
)
IMAGES = (
    'floor.png',
    'glow.png',
    'glow_square.png',
    'marker_glow.png',
    'shadow_soft.png',
    'sky_gradient.png',
    'slab_stone.png',
    'icon.svg',
)
SOUND_PACK = 'bajoran'


def is_lfs_pointer(path: Path) -> bool:
    with path.open('rb') as f:
        return f.read(24).startswith(b'version https://git-lfs')


def build() -> Path:
    if DIST.exists():
        shutil.rmtree(DIST)
    (DIST / 'py').mkdir(parents=True)
    for name in ('index.html', 'style.css'):
        shutil.copy2(WEB / name, DIST / name)
    shutil.copytree(WEB / 'src', DIST / 'src')

    with zipfile.ZipFile(DIST / 'py' / 'chess3d.zip', 'w', zipfile.ZIP_DEFLATED) as z:
        for module in SHARED_MODULES:
            z.write(PKG / f'{module}.py', f'chess3d/{module}.py')
        for path in sorted((WEB / 'py_shim' / 'ursina').glob('*.py')):
            z.write(path, f'ursina/{path.name}')

    assets = ROOT / 'assets'
    out = DIST / 'assets'
    for name in IMAGES:
        out.joinpath(name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(assets / name, out / name)
    for sub in ('squares', 'previews', 'fonts'):
        shutil.copytree(assets / sub, out / sub, ignore=shutil.ignore_patterns('*.txt'))

    manifest = {'sounds': [], 'music': []}
    skipped = []
    for wav in sorted((assets / 'sounds' / SOUND_PACK).glob('*.wav')):
        if is_lfs_pointer(wav):
            skipped.append(wav)
            continue
        dest = out / 'sounds' / SOUND_PACK / wav.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(wav, dest)
        manifest['sounds'].append(f'{SOUND_PACK}/{wav.name}')
    for track in sorted((assets / 'music').glob('*/ambience.wav')):
        if is_lfs_pointer(track):
            skipped.append(track)
            continue
        dest = out / 'music' / track.parent.name / 'ambience.wav'
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(track, dest)
        manifest['music'].append(track.parent.name)
    (DIST / 'assets-manifest.json').write_text(json.dumps(manifest, indent=1))

    size = sum(f.stat().st_size for f in DIST.rglob('*') if f.is_file()) / 1e6
    print(f'built {DIST.relative_to(ROOT)} ({size:.1f} MB)')
    print(f'  sounds: {len(manifest["sounds"])}  music tracks: {manifest["music"]}')
    for path in skipped:
        print(f'  skipped Git-LFS pointer (run `git lfs pull`): {path.relative_to(ROOT)}')
    return DIST


ARTIFACT = WEB / 'dist-artifact'
VENDOR_ENV = (
    'CHESS3D_VENDOR_DIR'  # dir holding `npm pack` extracts of pyodide@0.27.7 and three@0.170.0
)


def build_artifact(vendor: Path) -> Path:
    """Self-contained variant for hosts that only allow same-origin files
    (e.g. a claude.ai Artifact): Pyodide and Three.js are vendored, the page is
    a bare HTML fragment with inlined CSS.  ``vendor`` holds the extracted npm
    packages ``pyodide@0.27.7`` and ``three@0.170.0`` (``*/package``)."""
    import re

    if ARTIFACT.exists():
        shutil.rmtree(ARTIFACT)
    shutil.copytree(DIST, ARTIFACT)
    pyo = next(vendor.glob('*pyodide*/package'))
    three = next(vendor.glob('*three*/package'))
    (ARTIFACT / 'pyodide').mkdir()
    for name in (
        'pyodide.mjs',
        'pyodide.asm.js',
        'pyodide.asm.wasm',
        'python_stdlib.zip',
        'pyodide-lock.json',
    ):
        shutil.copy2(pyo / name, ARTIFACT / 'pyodide' / name)
    # .zip files cannot be hosted there: ship the Python sources as JSON and the
    # stdlib archive under a served extension (Pyodide's stdLibURL points at it).
    (ARTIFACT / 'pyodide' / 'python_stdlib.zip').rename(ARTIFACT / 'pyodide' / 'stdlib.wasm')
    (ARTIFACT / 'py' / 'chess3d.zip').unlink()
    sources = {}
    for module in SHARED_MODULES:
        sources[f'chess3d/{module}.py'] = (PKG / f'{module}.py').read_text()
    for path in sorted((WEB / 'py_shim' / 'ursina').glob('*.py')):
        sources[f'ursina/{path.name}'] = path.read_text()
    (ARTIFACT / 'py' / 'bundle.json').write_text(json.dumps(sources))
    shutil.copy2(three / 'build' / 'three.module.min.js', ARTIFACT / 'three.module.js')
    scene = ARTIFACT / 'src' / 'scene.js'
    scene.write_text(scene.read_text().replace("from 'three'", "from '../three.module.js'"))

    html = (WEB / 'index.html').read_text()
    css = (WEB / 'style.css').read_text()
    title = re.search(r'<title>.*?</title>', html).group(0)
    body = re.search(r'<body>(.*)</body>', html, re.S).group(1)
    body = body.replace('<script type="module" src="src/main.js"></script>', '')
    style = f':root {{ color-scheme: dark; }}\nhtml, body {{ height: 100%; }}\n{css}'
    boot = (
        'window.PYODIDE_URL = new URL("pyodide/", document.baseURI).href;\n'
        'window.PYODIDE_STDLIB_URL = new URL("pyodide/stdlib.wasm", document.baseURI).href;\n'
        'window.PY_BUNDLE_URL = "py/bundle.json";'
    )
    fragment = (
        f'{title}\n<style>\n{style}</style>\n{body}\n<script>\n{boot}\n</script>\n'
        '<script type="module" src="src/main.js"></script>\n'
    )
    (ARTIFACT / 'artifact.html').write_text(fragment)
    for name in ('index.html', 'style.css'):
        (ARTIFACT / name).unlink()
    print(f'built {ARTIFACT.relative_to(ROOT)}')
    return ARTIFACT


def serve(port: int) -> None:
    class Handler(http.server.SimpleHTTPRequestHandler):
        extensions_map = {
            **http.server.SimpleHTTPRequestHandler.extensions_map,
            '.js': 'text/javascript',
            '.mjs': 'text/javascript',
            '.wasm': 'application/wasm',
        }

    handler = functools.partial(Handler, directory=str(DIST))
    with http.server.ThreadingHTTPServer(('127.0.0.1', port), handler) as httpd:
        print(f'serving http://localhost:{port}/  (Ctrl+C to stop)')
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--serve', action='store_true', help='serve the build afterwards')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument(
        '--artifact', metavar='VENDOR_DIR', type=Path, help='also build the self-contained variant'
    )
    args = parser.parse_args()
    build()
    if args.artifact:
        build_artifact(args.artifact)
    if args.serve:
        serve(args.port)
