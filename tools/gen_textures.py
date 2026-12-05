"""Regenerate the Promenade / Deep Space 9 procedural textures (PIL) into assets/.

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
    # thin brass inlay line set into the stone, a carved groove either side
    inlay = Image.new('RGBA', size, (0, 0, 0, 0))
    di = ImageDraw.Draw(inlay)
    di.rectangle((13, 13, 242, 242), outline=(30, 14, 12, 120), width=4)
    di.rectangle((16, 16, 239, 239), outline=(205, 158, 78, 150), width=2)
    img = Image.alpha_composite(img, inlay.filter(ImageFilter.GaussianBlur(0.6)))
    out = img.convert('RGB')
    return out


# Light squares: sun-warmed Bajoran sandstone; dark squares: deep burgundy stone.
LIGHT_BASE = (214, 184, 140)
DARK_BASE = (98, 38, 54)
for i in range(4):
    make_square(LIGHT_BASE, 12, (160, 126, 90, 100), (240, 218, 176, 70), seed=100 + i).save(
        os.path.join(SQUARES, f'light_{i}.png')
    )
    make_square(DARK_BASE, 10, (52, 18, 30, 130), (148, 76, 82, 70), seed=200 + i).save(
        os.path.join(SQUARES, f'dark_{i}.png')
    )

# Carved aubergine stone for the board slabs.
slab = cloudy((256, 256), (62, 36, 52), 9, seed=31)
slab = grain(slab, 11, 31)
slab = Image.alpha_composite(
    slab.convert('RGBA'), veins((256, 256), (30, 14, 26, 110), (110, 70, 84, 60), 5, seed=31)
)
sd = ImageDraw.Draw(slab)
for y in (64, 192):  # shallow carved bands
    sd.line((0, y, 256, y), fill=(28, 12, 22, 150), width=3)
    sd.line((0, y + 3, 256, y + 3), fill=(130, 92, 90, 90), width=1)
slab.convert('RGB').save(os.path.join(ROOT, 'slab_stone.png'))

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


def lerp(a, b, t):
    return tuple(int(a[k] + (b[k] - a[k]) * t) for k in range(3))


def add_glow(base, box, rgba, blur):
    layer = Image.new('RGBA', base.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse(box, fill=rgba)
    return Image.alpha_composite(base, layer.filter(ImageFilter.GaussianBlur(blur)))


# ----------------------------------------------------------------------- sky
# Promenade night: aubergine dome, a burgundy/terracotta haze at the horizon,
# the Celestial Temple glowing blue-white behind the boards, and a ring of
# Bajoran arches with lantern light below it.
W, H = 2048, 1024
stops = [
    (0.00, (12, 6, 20)),
    (0.30, (30, 12, 32)),
    (0.55, (62, 22, 38)),
    (0.78, (110, 48, 44)),
    (1.00, (46, 20, 30)),
]
sky = Image.new('RGB', (1, H))
for y in range(H):
    t = y / (H - 1)
    for k in range(len(stops) - 1):
        t0, c0 = stops[k]
        t1, c1 = stops[k + 1]
        if t0 <= t <= t1:
            sky.putpixel((0, y), lerp(c0, c1, (t - t0) / (t1 - t0)))
            break
sky = sky.resize((W, H)).convert('RGBA')
cx0, cy0 = int(0.52 * W), int(0.52 * H)
sky = add_glow(sky, (cx0 - 560, cy0 - 380, cx0 + 560, cy0 + 380), (70, 90, 170, 120), 140)
sky = add_glow(sky, (cx0 - 300, cy0 - 210, cx0 + 300, cy0 + 210), (140, 180, 255, 150), 90)
sky = add_glow(sky, (cx0 - 90, cy0 - 70, cx0 + 90, cy0 + 70), (235, 245, 255, 235), 36)
rings = Image.new('RGBA', (W, H), (0, 0, 0, 0))
dr = ImageDraw.Draw(rings)
for k, rr in enumerate((150, 210, 275)):  # faint wormhole swirl bands
    dr.ellipse(
        (cx0 - rr, cy0 - int(rr * 0.7), cx0 + rr, cy0 + int(rr * 0.7)),
        outline=(190, 215, 255, 70 - k * 15),
        width=3,
    )
sky = Image.alpha_composite(sky, rings.filter(ImageFilter.GaussianBlur(3)))
# warm lantern haze
rng = random.Random(11)
for _ in range(14):
    lx, ly = rng.randint(0, W), rng.randint(int(0.58 * H), int(0.72 * H))
    sky = add_glow(sky, (lx - 90, ly - 40, lx + 90, ly + 40), (255, 150, 60, 70), 40)
# arch colonnade silhouettes + lanterns
base_y, top_y = int(0.80 * H), int(0.56 * H)
n, aw = 16, W / 16
alpha = Image.new('L', (W, H), 0)
da = ImageDraw.Draw(alpha)
da.rectangle((0, top_y - 26, W, base_y), fill=120)  # architrave + piers
for k in range(n):  # arched bays let the glow through
    x0, x1 = k * aw + 10, (k + 1) * aw - 10
    r = (x1 - x0) / 2
    da.rectangle((x0, top_y + 40, x1, base_y - 1), fill=70)
    da.pieslice((x0, top_y + 40 - r, x1, top_y + 40 + r), 180, 360, fill=70)
da.rectangle((0, base_y, W, H), fill=200)
col = Image.new('RGBA', (W, H), (20, 8, 18, 255))
col.putalpha(alpha)
sky = Image.alpha_composite(sky, col)
lan = Image.new('RGBA', (W, H), (0, 0, 0, 0))
dl = ImageDraw.Draw(lan)
for k in range(n):
    mid = int(k * aw + aw / 2)
    dl.line((mid, top_y - 26, mid, top_y + 8), fill=(60, 30, 20, 255), width=2)
    dl.ellipse((mid - 7, top_y + 8, mid + 7, top_y + 30), fill=(255, 190, 90, 255))
sky = Image.alpha_composite(sky, lan.filter(ImageFilter.GaussianBlur(1)))
glowl = Image.new('RGBA', (W, H), (0, 0, 0, 0))
dgl = ImageDraw.Draw(glowl)
for k in range(n):
    mid = int(k * aw + aw / 2)
    dgl.ellipse((mid - 30, top_y - 12, mid + 30, top_y + 50), fill=(255, 150, 50, 130))
sky = Image.alpha_composite(sky, glowl.filter(ImageFilter.GaussianBlur(18)))
sky.convert('RGB').save(os.path.join(ROOT, 'sky_gradient.png'))

# --------------------------------------------------------------------- floor
# Dark burgundy station deck: a faint brass-inlaid grid, warm pooled light and
# a radial alpha fade so the plane dissolves into the backdrop.
FW = 1024
floor = Image.new('RGB', (FW, FW), (28, 11, 22))
df = ImageDraw.Draw(floor)
step = FW // 16
for i in range(0, FW + 1, step):
    df.line([(i, 0), (i, FW)], fill=(48, 24, 28), width=2)
    df.line([(0, i), (FW, i)], fill=(48, 24, 28), width=2)
for r in (150, 330):  # concentric brass inlay rings
    df.ellipse((512 - r, 512 - r, 512 + r, 512 + r), outline=(150, 108, 52), width=2)
floor = floor.convert('RGBA')
glow = Image.new('RGBA', (FW, FW), (0, 0, 0, 0))
dg = ImageDraw.Draw(glow)
dg.ellipse((512 - 340, 512 - 210, 512 + 340, 512 + 210), fill=(170, 90, 44, 70))
dg.ellipse((512 - 280, 300 - 140, 512 + 280, 300 + 140), fill=(246, 184, 70, 55))
dg.ellipse((512 - 280, 720 - 140, 512 + 280, 720 + 140), fill=(200, 60, 64, 55))
glow = glow.filter(ImageFilter.GaussianBlur(70))
floor = Image.alpha_composite(floor, glow)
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
