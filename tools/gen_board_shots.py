"""Full-board screenshots of the opening position (dev aid, no selection highlight).

    xvfb-run -a -s "-screen 0 1600x1000x24" poetry run python tools/gen_board_shots.py [prefix]

Writes ``docs/<prefix>.png`` (reference view, all three boards) and
``docs/<prefix>_close.png`` (zoomed in on the Y board) at 1600x1000.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from panda3d.core import Filename  # noqa: E402
from ursina import Vec3, application, invoke, window  # noqa: E402

from chess3d.app import Chess3D  # noqa: E402


def main() -> None:
    prefix = sys.argv[1] if len(sys.argv) > 1 else 'board'
    import __main__

    os.environ['CHESS3D_WINDOWED'] = '1'  # the shots need a window of a fixed size
    game = Chess3D(__main__)
    window.size = (1600, 1000)
    game._sync()

    def shot(name: str) -> None:
        application.base.win.saveScreenshot(Filename(str(ROOT / 'docs' / f'{name}.png')))

    def close_up() -> None:
        target = game._world((1, 3, 4))
        game.cam_target = Vec3(target.x, target.y + 0.6, target.z)
        game.cam_dist = 30.0
        game.cam_yaw = 205.0
        game.cam_pitch = 28.0
        game._apply_camera()

    invoke(lambda: shot(prefix), delay=2.0)
    invoke(close_up, delay=2.6)
    invoke(lambda: shot(f'{prefix}_close'), delay=3.6)
    invoke(application.quit, delay=4.2)
    game.app.run()


if __name__ == '__main__':
    main()
