"""Entry point: ``poetry run python -m chess3d`` or the ``3dchesspy`` script."""

import argparse
import os
import sys

from chess3d import home_padd
from chess3d.app import Chess3D
from chess3d.modes import MODE_IDS


def main() -> None:
    parser = argparse.ArgumentParser(prog='chess3d')
    parser.add_argument(
        '--mode',
        choices=MODE_IDS,
        help='skip the home screen and start this mode (or set CHESS3D_MODE)',
    )
    args, _ = parser.parse_known_args()
    if args.mode:
        os.environ['CHESS3D_MODE'] = args.mode
    # Ursina discovers per-frame callbacks on the __main__ module, so hand
    # our bound update()/input() over before the engine starts.
    host = sys.modules['__main__']
    game = Chess3D(host)
    home_padd.start(game)  # home screen, or straight into --mode / CHESS3D_MODE
    game.run()


if __name__ == '__main__':
    main()
