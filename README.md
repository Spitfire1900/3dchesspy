<img src="assets/icon.svg" width="64" height="64" alt="">

# 3dchesspy

A single-window remake of **3Dc** (the game shipped as the Debian/Ubuntu
`3dchess` package, upstream 0.8.1), built on the [Ursina](https://www.ursinaengine.org/)
3D engine.

The original Xaw program spreads the game across four separate windows (a muster
window plus one window per board). This remake keeps the exact same rules but
renders the three boards in a single cinematic 3D scene with click-to-move
interaction, undo, and an in-window promotion picker.

The camera starts on a fixed reference view: a diagonal corner view that cascades the three
glass boards from upper-left to lower-right, matching the reference mock-up.
Every board and every piece is visible at once. You can also orbit (right-drag),
zoom (scroll wheel) and pan (middle-drag); **R** returns to the reference view.

The look is **THE PROMENADE** (Deep Space 9, Bajoran/Ferengi): a lived-in, warm
scene of burgundy and aubergine, terracotta sandstone and dark-burgundy stone
squares, brushed-brass rails and finials, and a glowing inlay line per board
(gold X, teal Y, crimson Z), under lantern-amber light with a cold
Celestial-Temple glow hanging behind the boards.  The HUD is hammered-brass
frames with chamfered corners, glyph dividers and a bundled Yrsa serif
(`assets/fonts`, SIL OFL), kept deliberately label-light.  Regenerate assets
with `tools/gen_textures.py`, `gen_glow.py` and `gen_previews.py`.

![Promenade look](docs/preview_C.png)

### Graphics

Everything is lit by custom GLSL 3.30 shaders, with no extra dependencies:

* **Physically based materials** (`src/chess3d/shaders.py`): GGX specular with
  an analytic image-based environment (the lantern-lit vault, a horizon ring of
  lanterns and the Celestial Temple), translucent alabaster with subsurface wrap
  and veining, glossy obsidian, hammered brass with specular anti-aliasing,
  and a procedurally plated station deck with brass inlay rings.
* **Soft shadow maps** (`src/chess3d/render.py`): a 4096² depth map fitted
  tightly to the boards each scene, filtered with 16-tap rotated Poisson PCF.
* **Post-processing**: 4x MSAA HDR scene buffer, screen-space ambient occlusion
  with a bilateral blur, dual-filter bloom, god rays from the Celestial Temple,
  filmic highlight shoulder, colour grade, vignette and dither.
* **Atmosphere** (`src/chess3d/atmosphere.py`): drifting, twinkling dust motes
  rendered as one GPU-animated billboard batch.
* **Geometry**: 64-segment lathed pieces merged per material, bevelled board
  squares and plinths (`src/chess3d/meshes.py`), turned brass rails and finials,
  trilinear + 8x anisotropic texture filtering.

**Settings > Lighting effects** switches shadows, post-processing and dust off for
slower machines (also `CHESS3D_GRAPHICS=low` at start-up). If the GPU cannot make
the off-screen buffers the game falls back to plain forward lighting.
`CHESS3D_DEBUG_VIEW=normal|shadow|light|ao|bloom` shows a single lighting term.

Clicking a piece shows neon guiding highlights (they breathe gently):

* **blue** — the selected piece's square,
* **green** — empty destination squares on the same board,
* **gold** — destinations on another board,
* **red halo** — capturable pieces.

### Home screen and game modes

The game opens on a brass padd: pick a program on the left (**3Dc**, **Standard
Chess**, **Star Trek 3D Chess**, plus Tutorial, Help, Settings, Quit) and watch a
live 3D preview on the right. Up/Down or 1-3 select, Enter launches, and Esc inside
any mode returns to the home screen. `python -m chess3d --mode 3dc|standard|startrek`
(or `CHESS3D_MODE`) skips the menu. Modes are listed in `src/chess3d/modes/__init__.py`;
each exposes `launch_from_home(app)` which returns its teardown callable.

### Fullscreen and windowed mode

The game starts **fullscreen**. **Settings > Display** switches between fullscreen
and a window (80% of the screen, 960x600 or more where the screen allows) at once, on the home screen and
in every mode; **F11** does the same. The choice is remembered in
`3dchesspy/display.json` in your config directory (`~/.config` or
`$XDG_CONFIG_HOME` on Linux, `~/Library/Application Support` on macOS, `%APPDATA%`
on Windows). No other setting is saved between runs.

For scripts and testing, `CHESS3D_WINDOWED=1` starts windowed (`0` forces
fullscreen) whatever was saved, `CHESS3D_SMOKE` runs are windowed unless that says
otherwise, and `CHESS3D_CONFIG_DIR` moves the config file.

### Tutorial

Every mode has its own tutorial: press **Tutorial** in the bottom bar, or pick
the Tutorial row on the home screen and choose a game (Left / Right, Enter).
3Dc has seven lessons, Standard Chess nine (including castling, en passant,
promotion and checkmate) and Star Trek 3D Chess eight (including moving an
attack board). Each lesson sets up a tiny position, tells you the goal, and
takes back wrong moves so you can retry. Skip a lesson or leave at any time;
Esc or New Game exits. Lessons live in `tutorial.py` under `src/chess3d/`,
`standard/` and `startrek/`, and are tested for solvability in
`tests/test_tutorial.py`.

### New-player help

Nothing gets in the way of starting a game; the help is there when you want it.

* The **piece card** (right) describes whatever you click: a one-line role, how
  it moves at a glance and which boards it can reach. Clicking an enemy piece
  just inspects it. **Learn more** opens a full lesson with tabs for
  *How it moves*, *Special rules* and *Tips*, and Prev/Next piece browsing.
* **Help** (button or **H**) is a sectioned manual: Quick Start, The Goal, The
  Three Boards, Selecting & Moving, The Pieces (links to every lesson), Special
  Moves, Camera & Controls and Beginner Tips.
* All text lives in `src/chess3d/guide.py`, with tests that keep each piece's
  "which boards" claim consistent with the rules engine.


## Standard Chess mode

A second game mode plays ordinary chess on a single 8x8 board (32 pieces, full
FIDE rules: castling, en passant, promotion, check/checkmate/stalemate, and
draws by insufficient material, the fifty-move rule and threefold repetition).
It reuses the Promenade look, pieces, sounds, click-to-move highlights, undo,
promotion picker, orbit camera (R resets), the CPU opponent (levels 1-8, side
buttons in the bottom bar) and Help; the left panel lists the moves in algebraic
notation.

```
poetry run python -m chess3d --mode standard      # or: CHESS3D_MODE=standard
```

![Standard chess](docs/standard_chess.png)

* Rules engine: `src/chess3d/standard/engine.py` (no UI imports, perft-tested:
  start position depth 3 = 8,902, Kiwipete depth 3 = 97,862, plus three other
  standard perft positions). Help text: `src/chess3d/standard/guide.py`.
* Entry point for a home screen: `chess3d.modes.standard.launch_standard(app,
  host_module=None, on_exit=None)` returns a running mode; `mode.stop()` tears it
  down cleanly (see the contract at the top of `src/chess3d/modes/standard.py`).
* `StandardChess3D` subclasses the 3Dc `Chess3D` front-end and only overrides what
  differs; `Chess3D` exposes the per-mode knobs as class attributes.

## Draw offers

Every mode has **Offer Draw** in the bottom bar. With two players the other side is
asked to accept or decline; a person may offer as often as they like. The computer
(`src/chess3d/draws.py`, same judgement at every level) accepts when it is clearly
behind in material, or when the position is level and going nowhere. In that second
case it also offers a draw itself; if you decline, it waits five of its turns before
asking again. Two computers simply agree.

## Sound

Short sound effects come from `assets/sounds/bajoran/` (one WAV per event, see
`src/chess3d/sound.py`). Behind them an ambient playlist cycles through three
five-minute tracks in `assets/music/` (`quarks`, `shrine`, `nightcycle`): the
next track is picked at random each time, every track plays once before any
repeats, the same track never plays twice in a row, and each hand-over is a
12-second cross-fade. Settings > Frame rate counter shows the FPS readout in the
top-right corner (off by default). Settings has toggles and volumes for effects and ambient
music (both on by default). All audio is synthesised by `tools/gen_*`; set
`CHESS3D_AMBIENCE_PACK=<name>` to loop a single track.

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
* **House-rule draws** (the original has none): a position seen three times, or
  fifty moves by each side without a capture or pawn move.

The rules engine is a direct port of the original C sources (`init.c`,
`piece.c`, `engine.c`) fetched via `apt-get source 3dchess` (0.8.1-24); the
Ubuntu packaging only patches build issues, not gameplay.

## Star Trek Tri-Dimensional Chess (mode)

```bash
poetry run python -m chess3d --mode startrek     # or CHESS3D_MODE=startrek
```

The classic Franz Joseph *Star Fleet Technical Manual* board: three fixed 4x4 main
boards (W, N, B) plus four movable 2x2 attack boards (silver = White, violet = Black),
16 orthodox pieces a side, in the same Promenade look (each board has its own inlay tint),
with click-to-move, undo, the CPU opponent (levels 1-8, side buttons) and the orbit
camera (**R** resets). Rules engine: `src/chess3d/startrek/engine.py` (pure Python,
tested in `tests/test_startrek_engine.py`).

Rule set: Jens Meder's [Tournament Rules for Three-Dimensional
Chess](https://meder.spacechess.org/3dschach/chess3d.htm), a fan rule set (the show
never defined one). In short:

* Seen from above there are files z, a-e and ranks 0-9. W covers ranks 1-4, N 3-6 and
  B 5-8 on files a-d; attack boards hang from pins at their corners (QL1-QL6, KL1-KL6).
  King, queen and rooks start on the attack boards.
* Pieces move as on a flat board and choose the level to land on. A piece on any level
  blocks the line, and nothing moves straight up or down.
* Castling, pawn double step, en passant, and promotion on a far rank that depends on
  the file and on whether an attack board overhangs the corner.
* An attack board holding at most one piece moves to an adjacent free pin as a whole
  turn (click its diamond, then an outline). Only an empty board may move backward.
* Checkmate, stalemate, threefold repetition, the fifty-move rule and king against king.

The engine docstring records how the unclear points are read and which tournament
articles (clock, arbiter, resignation) are not implemented.

Entry point for the home screen: `chess3d.modes.startrek.launch_startrek(app=None,
on_exit=None)` returns a handle with `stop()` that tears the whole mode down (contract in
that module's docstring).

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
and audio plugin libraries, plus the game's own `assets/` textures (sky
gradient, marble squares, floor). Smoke-test a build without playing it:

```bash
CHESS3D_SMOKE=4 CHESS3D_SMOKE_SHOT=/tmp/shot.png ./dist/3dchesspy
```


### Controls

| Action | Input |
| --- | --- |
| Select / move a piece | Left-click the piece, then a highlighted square |
| Move *through* a piece in front of a target | **Right-click** the see-through marker |
| Pick a piece hidden behind another | **Click the same spot again** to cycle through the stacked pieces |
| Pick from a minimap | Click a cell in a board's minimap (selects / moves) |
| Orbit / zoom / pan the view | **Right-drag** / **scroll wheel** / **middle-drag**; **R** resets |
| Inspect any piece (incl. the opponent's) | Click it; **Learn more** on the card opens its lesson |
| Toggle help | **H** key or **Help** button (**Esc** closes) |
| Undo last move / restart | Bottom-bar buttons |
| Fullscreen / windowed | **F11**, or **Settings > Display** |
| Quit | **Esc** or the **Quit** button |

Hot-seat two-player, like the original: White and Black share the window.

**Computer opponent:** two buttons in the bottom bar, between Undo and
Settings. *CPU* cycles Off and Levels 1-8; *As* picks the side the computer
plays: White, Black or Both (watch it play itself). Levels 1-2 move randomly
(level 2 prefers captures), 3-4 look one move ahead, 5-6 two and 7-8 three,
with random mistakes that shrink as the level rises (searches are time-capped
per move). Search runs on a background thread. Against a single-side computer,
Undo takes back both your move and the reply.

## Development

```bash
poetry run pytest          # tests (headless)
poetry run ruff format .   # formatting (single quotes)
poetry run ruff check .    # linting
```

Project layout:

* `src/chess3d/engine.py` — pure rules engine (no UI dependencies).
* `src/chess3d/guide.py` — help sections and per-piece lessons (pure data).
* `src/chess3d/pieces3d.py` — lathe-profile piece meshes (turned Staunton
  style).
* `src/chess3d/startrek/` — Tri-D chess engine, CPU evaluation and help text;
  `src/chess3d/modes/startrek.py` — its 3D front-end and `launch_startrek`.
* `src/chess3d/app.py` — the single-window Ursina front-end (fixed camera,
  scene styling, HUD).
* `src/chess3d/shaders.py` — the PBR studio shader and its scene inputs;
  `src/chess3d/render.py` — MSAA/anisotropy setup, shadow maps and the
  post-processing chain; `src/chess3d/atmosphere.py` — dust motes;
  `src/chess3d/meshes.py` — bevelled boxes, rods and finials.
* `assets/` — generated textures: `sky_gradient.png`, `floor.png`,
  `squares/light_0-3.png` and `squares/dark_0-3.png` marble variants,
  `marker_ring.png`, and `previews/` (one card render per piece type and
  colour).
* `tools/gen_previews.py` — regenerates `assets/previews/` headlessly
  (`xvfb-run -a -s "-screen 0 1000x1300x24" poetry run python tools/gen_previews.py`),
  rendering each piece on black and white to matte a transparent cut-out.
* `tools/gen_glow.py` — glow / marker / soft-shadow sprites.
* `tools/piece_gallery.py` — dev aid: renders every piece for a quick look.
* `tools/gen_textures.py` — regenerates the sky, floor, marble squares,
  marker ring and contact-blob textures.

Created in [T3 Code](https://t3.codes).
