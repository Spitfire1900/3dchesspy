"""Generate the soft glow sprites into assets/ (white, tinted in-game).

Run from the project root:  python tools/gen_glow.py  (needs numpy + pillow)
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1] / 'assets'


def radial(size: int, power: float) -> Image.Image:
    """White disc whose alpha falls off smoothly from the centre."""
    ys, xs = np.mgrid[0:size, 0:size].astype(np.float32)
    r = np.hypot(xs - (size - 1) / 2, ys - (size - 1) / 2) / (size / 2)
    a = np.clip(1.0 - r, 0.0, 1.0) ** power
    out = np.zeros((size, size, 4), np.uint8)
    out[..., :3] = 255
    out[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(out, 'RGBA')


def square_soft(size: int, power: float) -> Image.Image:
    """White rounded-square glow: bright core, soft edge (marker halos)."""
    ys, xs = np.mgrid[0:size, 0:size].astype(np.float32)
    d = np.maximum(np.abs(xs - (size - 1) / 2), np.abs(ys - (size - 1) / 2)) / (size / 2)
    a = np.clip(1.0 - d, 0.0, 1.0) ** power
    out = np.zeros((size, size, 4), np.uint8)
    out[..., :3] = 255
    out[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(out, 'RGBA')


def ring_glow(size: int) -> Image.Image:
    """Square marker: crisp bright border, glowing falloff outwards and a
    faint fill, so valid squares read like lit neon tiles."""
    ys, xs = np.mgrid[0:size, 0:size].astype(np.float32)
    d = np.maximum(np.abs(xs - (size - 1) / 2), np.abs(ys - (size - 1) / 2)) / (size / 2)
    border = np.exp(-(((d - 0.86) / 0.07) ** 2))
    bloom = np.exp(-(((d - 0.86) / 0.22) ** 2)) * 0.45
    fill = 0.30 + 0.25 * (1 - d)
    a = np.where(
        d < 0.93, np.maximum(fill, border + bloom), np.clip(bloom * (1 - (d - 0.93) * 12), 0, 1)
    )
    a = np.clip(a, 0, 1)
    out = np.zeros((size, size, 4), np.uint8)
    out[..., :3] = 255
    out[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(out, 'RGBA')


radial(256, 2.2).save(ROOT / 'glow.png')
square_soft(256, 1.6).save(ROOT / 'glow_square.png')
ring_glow(256).save(ROOT / 'marker_glow.png')
print('glow sprites written to', ROOT)

# Soft black shadow sprite (stretched along the light direction in-game).
_n = 256
_ys, _xs = np.mgrid[0:_n, 0:_n].astype(np.float32)
_r = np.hypot(_xs - (_n - 1) / 2, _ys - (_n - 1) / 2) / (_n / 2)
_a = np.clip(1 - _r, 0, 1) ** 1.2
_a = np.where(_a > 0, 0.5 - 0.5 * np.cos(np.pi * np.clip(_a * 1.15, 0, 1)), 0)
_out = np.zeros((_n, _n, 4), np.uint8)
_out[..., 3] = (_a * 235).astype(np.uint8)
Image.fromarray(_out, 'RGBA').save(ROOT / 'shadow_soft.png')
