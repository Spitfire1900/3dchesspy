"""Regenerate the scene's procedural textures (PIL) into assets/.

Run from the project root:  poetry run python tools/gen_textures.py
"""

from __future__ import annotations

import math
import os
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = str(Path(__file__).resolve().parents[1] / 'assets')
SQUARES = os.path.join(ROOT, 'squares')
os.makedirs(SQUARES, exist_ok=True)


def cloudy(size, base, variation, blobs=10, seed=0):
    """Soft cloudy tonal variation from upscaled low-res noise."""
    rng = random.Random(seed)
    small = Image.new('RGB', (6, 6))
    px = small.load()
    for y in range(6):
        for x in range(6):
            f = rng.uniform(-variation, variation)
            px[x, y] = tuple(max(0, min(255, int(c + f))) for c in base)
    img = small.resize(size, Image.BICUBIC).filter(ImageFilter.GaussianBlur(10))
    # sharpen the clouds slightly so they read as stone, not fog
    return img


def grain(img, amount, seed=0):
    rng = random.Random(seed)
    size = img.size
    noise = Image.new('L', size)
    noise.putdata([128 + rng.randint(-amount, amount) for _ in range(size[0] * size[1])])
    noise = noise.filter(ImageFilter.GaussianBlur(0.6))
    return Image.blend(img, Image.merge('RGB', (noise, noise, noise)), 0.10)


def veins(size, dark, light, count, seed=0):
    """Wandering translucent marble veins."""
    rng = random.Random(seed)
    layer = Image.new('RGBA', size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for i in range(count):
        col = dark if i % 2 else light
        x, y = rng.randint(0, size[0]), rng.randint(0, size[1])
        pts = [(x, y)]
        angle = rng.uniform(0, 2 * math.pi)
        for _ in range(rng.randint(5, 10)):
            angle += rng.uniform(-0.8, 0.8)
            x += math.cos(angle) * rng.randint(18, 42)
            y += math.sin(angle) * rng.randint(18, 42)
            pts.append((x, y))
        d.line(pts, fill=col, width=rng.choice((1, 2, 2, 3)), joint='curve')
    return layer.filter(ImageFilter.GaussianBlur(1.2))


def make_square(base, variation, vein_dark, vein_light, seed):
    size = (256, 256)
    img = cloudy(size, base, variation, seed=seed)
    img = grain(img, 9, seed)
    v = veins(size, vein_dark, vein_light, rng_count, seed) if (rng_count := 4) else None
    img = Image.alpha_composite(img.convert('RGBA'), v)
    # gentle edge shading so tiles do not look perfectly flat
    mask = Image.new('L', size, 0)
    dm = ImageDraw.Draw(mask)
    dm.rectangle((0, 0, size[0] - 1, size[1] - 1), outline=40, width=6)
    mask = mask.filter(ImageFilter.GaussianBlur(4))
    dark = Image.new('RGBA', size, (0, 0, 0, 255))
    img = Image.composite(img, Image.alpha_composite(img, dark), mask.point(lambda p: 255 - p))
    out = img.convert('RGB')
    return out


# Light squares: warm ivory marble; dark squares: warm charcoal marble.
LIGHT_BASE = (180, 153, 116)
DARK_BASE = (52, 46, 41)
for i in range(4):
    make_square(LIGHT_BASE, 13, (138, 117, 88, 110), (222, 200, 165, 70), seed=100 + i).save(
        os.path.join(SQUARES, f'light_{i}.png')
    )
    make_square(DARK_BASE, 9, (38, 33, 29, 130), (86, 76, 68, 70), seed=200 + i).save(
        os.path.join(SQUARES, f'dark_{i}.png')
    )

# Marker ring: bright border with a translucent centre; tinted per marker.
m = Image.new('RGBA', (128, 128), (235, 235, 235, 130))
dm = ImageDraw.Draw(m)
dm.rectangle((0, 0, 127, 127), outline=(255, 255, 255, 255), width=18)
m.save(os.path.join(ROOT, 'marker_ring.png'))

# Soft contact-shadow blob under each piece.
blob = Image.new('RGBA', (128, 128), (0, 0, 0, 0))
db = ImageDraw.Draw(blob)
for r in range(64, 6, -2):
    a = int(65 * (1 - r / 64) ** 1.5)
    db.ellipse((64 - r, 64 - r, 64 + r, 64 + r), fill=(0, 0, 0, a))
blob = blob.filter(ImageFilter.GaussianBlur(6))
blob.save(os.path.join(ROOT, 'blob_shadow.png'))

# ----------------------------------------------------------------------- sky
W, H = 2048, 1024
sky = Image.new('RGB', (W, H))
px = sky.load()
stops = [
    (0.00, (14, 21, 36)),
    (0.30, (18, 29, 55)),
    (0.55, (22, 38, 73)),
    (0.78, (27, 43, 82)),
    (1.00, (24, 33, 58)),
]


def lerp(a, b, t):
    return tuple(int(a[k] + (b[k] - a[k]) * t) for k in range(3))


for y in range(H):
    t = y / (H - 1)
    for k in range(len(stops) - 1):
        t0, c0 = stops[k]
        t1, c1 = stops[k + 1]
        if t0 <= t <= t1:
            px[0, y] = lerp(c0, c1, (t - t0) / (t1 - t0))
            break
    row = px[0, y]
    for x in range(W):
        px[x, y] = row

# soft blue light pools around the upper-middle band, a stronger glow
# behind the centre (where the cascade sits) and faint vertical wisps
pools = Image.new('RGBA', (W, H), (0, 0, 0, 0))
dp = ImageDraw.Draw(pools)
rng = random.Random(7)
for _ in range(7):
    cx, cy = rng.randint(0, W), rng.randint(int(0.40 * H), int(0.62 * H))
    r = rng.randint(80, 200)
    dp.ellipse((cx - r, cy - r // 2, cx + r, cy + r // 2), fill=(52, 86, 148, 55))
dp.ellipse(
    (int(0.52 * W) - 400, int(0.55 * H) - 300, int(0.52 * W) + 400, int(0.55 * H) + 300),
    fill=(66, 108, 178, 145),
)
for cx in (0.30, 0.44, 0.58, 0.70):
    dp.ellipse(
        (int(cx * W) - 26, int(0.22 * H), int(cx * W) + 26, int(0.55 * H)), fill=(60, 95, 160, 48)
    )
pools = pools.filter(ImageFilter.GaussianBlur(80))
sky = Image.alpha_composite(sky.convert('RGBA'), pools).convert('RGB')
sky.save(os.path.join(ROOT, 'sky_gradient.png'))

# --------------------------------------------------------------------- floor
# Dark glossy floor: faint grid, strong blurred board-tinted pools, and a
# radial alpha fade so the plane dissolves into the sky at the horizon.
FW = 1024
floor = Image.new('RGB', (FW, FW), (23, 31, 52))
df = ImageDraw.Draw(floor)
step = FW // 16
for i in range(0, FW + 1, step):
    df.line([(i, 0), (i, FW)], fill=(26, 35, 59), width=2)
    df.line([(0, i), (FW, i)], fill=(26, 35, 59), width=2)
glow = Image.new('RGBA', (FW, FW), (0, 0, 0, 0))
dg = ImageDraw.Draw(glow)
dg.ellipse((512 - 340, 512 - 210, 512 + 340, 512 + 210), fill=(52, 84, 138, 140))
dg.ellipse((512 - 280, 300 - 140, 512 + 280, 300 + 140), fill=(64, 108, 52, 100))
dg.ellipse((512 - 280, 720 - 140, 512 + 280, 720 + 140), fill=(112, 94, 48, 100))
glow = glow.filter(ImageFilter.GaussianBlur(70))
floor = Image.alpha_composite(floor.convert('RGBA'), glow)
# radial fade: opaque core, transparent rim
mask = Image.new('L', (FW, FW), 0)
dm2 = ImageDraw.Draw(mask)
cx = cy = FW // 2
inner, outer = FW // 5, FW // 2
for r in range(outer, inner, -4):
    t = (outer - r) / (outer - inner)
    dm2.ellipse((cx - r, cy - r, cx + r, cy + r), fill=int(255 * min(1.0, t)))
mask = mask.filter(ImageFilter.GaussianBlur(30))
floor.putalpha(mask)
floor.save(os.path.join(ROOT, 'floor.png'))

print('textures written to', ROOT)
