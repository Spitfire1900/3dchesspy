<img src="assets/icon.svg" width="64" height="64" alt="">

# 3dchesspy

A single-window remake of **3Dc** (the game shipped as the Debian/Ubuntu
`3dchess` package, upstream 0.8.1), built on the [Ursina](https://www.ursinaengine.org/)
3D engine.

The original Xaw program spreads the game across four separate windows (a muster
window plus one window per board). This remake keeps the exact same rules but
renders the three boards in a single 3D scene, with click-to-move interaction,
undo, and an in-window promotion picker.

The three boards are perfectly aligned in their board axes and staggered only
in depth by exactly one square: the rear edge of each lower board tucks
beneath the front edge of the board above it. The default camera looks in from a corner so the highest
board appears on the left and the lowest on the right, while every board and
piece remains visible at once.

Clicking a piece shows neon guiding highlights (they breathe gently):

* **cyan** — the selected piece's square,
* **green** — empty destination squares on the same board,
* **gold** — destinations on another board,
* **red halo** — capturable pieces.

## The rules (3Dc)

* Three 8x8 boards stacked vertically: **X** (top), **Y** (middle) and **Z**
  (bottom). Each player has **48 pieces**, 96 in total.
* The **Y board** holds a standard chess army. The **X and Z boards** hold the
  extra nobility: **Prince** (king-like), **Princess** (queen-like),
  **Abbey** (bishop), **Cannon** (knight) and **Galley** (rook), plus pawns.
* Movement, exactly as in `3dchess 0.8.1`:
  * **King** moves one step in any of the 26 directions; castles on its own
    board (king and rook unmoved, path clear, never out of / through / into
    check).
  * **Queen** slides along any of the 26 directions, taking equal steps in
    every axis it moves in (`Zd4-Xb2` is legal, `Zd4-Xe6` is not).
  * **Bishop** (Y board) slides on 2D and true 3D diagonals; it may change
    boards. **Rook** slides along files, ranks and levels, plus the vertical
    diagonals (`Ya1-Za2`), i.e. at 45 degrees to the bishop.
  * **Knight** is a 2D jumper that never changes board. **Cannon** jumps
    three along a file or rank plus two-and-one along the other horizontal
    axis and the boards, always changing board.
  * **Prince, Princess, Abbey, Galley** move like King, Queen, Bishop, Rook
    but are locked to their own board.
  * **Pawns** move as in chess, never change boards, may double-step from
    their start, capture diagonally, can take **en passant**, and promote on
    the far rank of their own board to any piece **except king and prince**.
* A **prince** is never in check and may be captured freely.
* **Winning:** checkmate the enemy king, **or capture both enemy princes**.
  Stalemate (no legal move, not in check) is a draw.

The rules engine is a direct port of the original C sources (`init.c`,
`piece.c`, `engine.c`) fetched via `apt-get source 3dchess` (0.8.1-24); the
Ubuntu packaging only patches build issues, not gameplay.

## Run it

```bash
poetry install
poetry run python -m chess3d      # or: poetry run 3dchesspy
```

Requirements: Python 3.12+ and a display (uses poetry-managed virtualenv).

### Standalone executable

Build a single self-contained binary (no Python install needed on the
target machine) with [PyInstaller](https://pyinstaller.org/):

```bash
poetry run pip install pyinstaller
poetry run pyinstaller --noconfirm 3dchesspy.spec
./dist/3dchesspy
```

The spec file bundles Ursina and all of Panda3D's runtime-loaded display
and audio plugin libraries. Smoke-test a build without playing it:

```bash
CHESS3D_SMOKE=4 CHESS3D_SMOKE_SHOT=/tmp/shot.png ./dist/3dchesspy
```


### Controls

| Action | Input |
| --- | --- |
| Select / move a piece | Left-click the piece, then a highlighted square |
| Orbit the camera | Drag empty space, right-drag anywhere, or the arrow keys |
| Zoom | Scroll wheel |
| Reset camera | **R** key or **Reset view** button || Undo last move / restart | Buttons (top right) |
| Quit | Esc |

Hot-seat two-player, like the original: White and Black share the window.

## Development

```bash
poetry run pytest          # rules engine tests
poetry run ruff format .   # formatting (single quotes)
poetry run ruff check .    # linting
```

Project layout:

* `src/chess3d/engine.py` — pure rules engine (no UI dependencies).
* `src/chess3d/pieces3d.py` — primitive-built 3D piece meshes.
* `src/chess3d/app.py` — the single-window Ursina front-end.

Created in [T3 Code](https://t3.codes).
