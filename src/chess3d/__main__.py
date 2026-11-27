"""Entry point: ``poetry run python -m chess3d`` or the ``3dchesspy`` script."""

import sys

from chess3d.app import Chess3D


def main() -> None:
    # Ursina discovers per-frame callbacks on the __main__ module, so hand
    # our bound update()/input() over before the engine starts.
    host = sys.modules['__main__']
    game = Chess3D(host)
    game.run()


if __name__ == '__main__':
    main()
