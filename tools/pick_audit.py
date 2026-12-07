"""Audit click-ability: what share of each piece / square can a click reach?

    xvfb-run -a -s "-screen 0 1536x1024x24" poetry run python tools/pick_audit.py [file-letter]

Rays are cast from the fixed camera through sample points of every piece
(a vertical line through its body) and every square (a 7x7 grid on its top face)
against the real colliders, so occlusion by pieces in front is measured, not guessed.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from ursina import Vec3, application, camera, invoke, raycast  # noqa: E402

from chess3d.app import PIECE_HEIGHT, PIECE_SCALE, Chess3D  # noqa: E402

LEVELS = 'ZYX'


def first_hit(game, point):
    origin = camera.world_position
    delta = point - origin
    hit = raycast(
        origin, delta.normalized(), distance=delta.length() + 0.5, traverse_target=game.boards
    )
    return hit.entity if hit.hit else None


def audit(game, focus: str) -> None:
    for pos in ((2, 3, 2), (2, 3, 6), (0, 3, 2)):
        e = first_hit(game, game._world(pos))
        pp = getattr(e, 'piece', None)
        print(
            'DEBUG',
            pos,
            type(e).__name__,
            getattr(e, 'square', None),
            pp and (pp.type.value, pp.pos),
            e and e.world_position,
        )
    rows = []
    for piece in game.game.pieces:
        level, rank, file = piece.pos
        base = game._world(piece.pos)
        top = PIECE_HEIGHT[piece.type] * PIECE_SCALE * 0.95
        hits = 0
        n = 14
        for i in range(n):
            p = base + Vec3(0, 0.1 + top * i / (n - 1), 0)
            e = first_hit(game, p)
            if getattr(e, 'piece', None) is piece:
                hits += 1
        rows.append((level, rank, file, piece, hits / n))
    print('\nPIECES - share of body reachable by a click (1.00 = fully clear)')
    for level in (2, 1, 0):
        for rank in (0, 1, 6, 7):
            line = []
            for file in range(8):
                r = [x for x in rows if x[:3] == (level, rank, file)]
                line.append(f'{r[0][4]:.2f}' if r else ' -- ')
            print(
                f'  {LEVELS[level]} rank {rank + 1}: '
                + '  '.join(f'{"abcdefgh"[f]}={v}' for f, v in enumerate(line))
            )
    print('\nSQUARES - share of top face a click reaches (rest is blocked by a piece in front)')
    for level in (2, 1, 0):
        for rank in range(8):
            vals = []
            for file in range(8):
                base = game._world((level, rank, file))
                hits = 0
                for gx in range(7):
                    for gz in range(7):
                        p = base + Vec3((gx - 3) * 0.13, 0.0, (gz - 3) * 0.13)
                        e = first_hit(game, p)
                        if e is not None and getattr(e, 'square', None) == (level, rank, file):
                            hits += 1
                vals.append(hits / 49)
            print(f'  {LEVELS[level]} rank {rank + 1}: ' + ' '.join(f'{v:.2f}' for v in vals))
    h = 'abcdefgh'.index(focus)
    print(f'\nSUMMARY: {focus.upper()}-file vs board average')
    allp = [x[4] for x in rows]
    fp = [x[4] for x in rows if x[2] == h]
    print(
        f'  pieces: {focus}-file mean {sum(fp) / len(fp):.2f}  all {sum(allp) / len(allp):.2f}'
        f'  worst {min(fp):.2f}'
    )
    application.quit()


def main() -> None:
    focus = sys.argv[1] if len(sys.argv) > 1 else 'h'
    import __main__

    os.environ['CHESS3D_WINDOWED'] = '1'
    game = Chess3D(__main__)
    game._sync()
    invoke(lambda: audit(game, focus), delay=1.0)
    game.app.run()


if __name__ == '__main__':
    main()
