"""Entry point: ``poetry run python -m chess3d`` or the ``3dchesspy`` script.

``--mode standard`` (or ``CHESS3D_MODE=standard``) starts straight into Standard Chess.
"""

import os
import sys

from chess3d.app import Chess3D


def _selected_mode(argv: list[str]) -> str:
    for i, arg in enumerate(argv):
        if arg == '--mode' and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith('--mode='):
            return arg.split('=', 1)[1]
    return os.environ.get('CHESS3D_MODE', '')


def main() -> None:
    # Ursina discovers per-frame callbacks on the __main__ module, so hand
    # our bound update()/input() over before the engine starts.
    host = sys.modules['__main__']
    if _selected_mode(sys.argv[1:]).lower() == 'standard':
        from chess3d.modes.standard import launch_standard

        launch_standard(host_module=host).run()
        return
    game = Chess3D(host)
    game.run()


if __name__ == '__main__':
    main()
