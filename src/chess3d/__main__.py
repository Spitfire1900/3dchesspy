"""Entry point: ``poetry run python -m chess3d`` or the ``3dchesspy`` script.

``--mode startrek`` (or ``CHESS3D_MODE=startrek``) starts straight into a mode;
without it the default 3Dc game starts.
"""

import os
import sys

MODES = ('3dc', 'startrek')


def _requested_mode(argv: list[str]) -> str:
    mode = os.environ.get('CHESS3D_MODE', '3dc')
    for i, arg in enumerate(argv):
        if arg == '--mode' and i + 1 < len(argv):
            mode = argv[i + 1]
        elif arg.startswith('--mode='):
            mode = arg.split('=', 1)[1]
    if mode not in MODES:
        raise SystemExit(f'unknown mode {mode!r}; choose from {", ".join(MODES)}')
    return mode


def main() -> None:
    if _requested_mode(sys.argv[1:]) == 'startrek':
        from chess3d.modes.startrek import launch_startrek

        launch_startrek().run()
        return
    from chess3d.app import Chess3D

    # Ursina discovers per-frame callbacks on the __main__ module, so hand
    # our bound update()/input() over before the engine starts.
    host = sys.modules['__main__']
    game = Chess3D(host)
    game.run()


if __name__ == '__main__':
    main()
