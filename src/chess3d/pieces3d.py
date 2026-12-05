"""Smooth lathe-profile meshes for each 3Dc piece type.

Every piece is built from high-resolution lathes (radius/height profiles
revolved around the Y axis) plus a few primitives for the details, so the
silhouettes read as turned, glossy Staunton-style pieces rather than
stacked boxes:

* Y board: king, queen, bishop, knight, rook, pawn (ordinary chess set).
* X/Z boards: prince, princess, abbey, cannon, galley (plus pawns).

Profiles are lists of ``(radius, height)`` pairs from the board up;
duplicating a point creates a sharp crease, everything else shades smooth.
"""

from __future__ import annotations

import math

from ursina import Entity, Mesh, Vec3, color

from chess3d.engine import Color, PieceType

WHITE_BODY = color.rgb32(246, 226, 178)  # pale bone-gold ivory
WHITE_DARK = color.rgb32(206, 166, 98)  # brass-gold trim
BLACK_BODY = color.rgb32(44, 24, 40)  # aubergine-black lacquer, kept readable
BLACK_DARK = color.rgb32(22, 10, 22)

SEGMENTS = 32


def _profile_normals(profile):
    """Outward (radial, vertical) normal per profile point.

    Each point averages the normals of its adjacent profile segments; the
    zero-length segment between duplicated points contributes nothing, so
    duplicates mark hard edges.
    """
    segs = []
    for i in range(len(profile) - 1):
        (r0, y0), (r1, y1) = profile[i], profile[i + 1]
        dr, dy = r1 - r0, y1 - y0
        length = math.hypot(dy, dr)
        segs.append((dy / length, -dr / length) if length > 1e-9 else None)

    result = []
    for i in range(len(profile)):
        candidates = [
            s for s in (segs[i - 1] if i else None, segs[i] if i < len(segs) else None) if s
        ]
        if not candidates:
            result.append((0.0, 1.0))
            continue
        nr = sum(s[0] for s in candidates) / len(candidates)
        ny = sum(s[1] for s in candidates) / len(candidates)
        length = math.hypot(nr, ny) or 1.0
        result.append((nr / length, ny / length))
    return result


def _make_mesh(verts, tris, normals) -> Mesh:
    """Build a Mesh from outward-facing geometry.  Ursina mirrors Y/Z into
    Panda's Z-up space, which flips handedness, so winding is reversed here."""
    flipped = []
    for i in range(0, len(tris), 3):
        a, b, c = tris[i : i + 3]
        flipped += [a, c, b]
    return Mesh(vertices=verts, triangles=flipped, normals=normals, mode='triangle')


def _lathe(parent, profile, col, segments=SEGMENTS):
    """Revolve ``profile`` into a smooth mesh child of ``parent``."""
    verts: list[Vec3] = []
    rings: list[list[int]] = []
    for r, y in profile:
        if r < 1e-6:
            rings.append([len(verts)])
            verts.append(Vec3(0.0, y, 0.0))
            continue
        ring = []
        for j in range(segments):
            angle = 2.0 * math.pi * j / segments
            ring.append(len(verts))
            verts.append(Vec3(r * math.sin(angle), y, r * math.cos(angle)))
        rings.append(ring)

    point_normals = _profile_normals(profile)
    normals: list[Vec3] = []
    for i, ring in enumerate(rings):
        nr, ny = point_normals[i]
        if len(ring) == 1:
            normals.append(Vec3(0.0, -ny, 0.0))
            continue
        for j in range(segments):
            angle = 2.0 * math.pi * j / segments
            normals.append(Vec3(-nr * math.sin(angle), -ny, -nr * math.cos(angle)))

    tris: list[int] = []
    for i in range(len(rings) - 1):
        lo, hi = rings[i], rings[i + 1]
        if len(lo) == 1:
            for j in range(len(hi)):
                tris += (lo[0], hi[j], hi[(j + 1) % len(hi)])
        elif len(hi) == 1:
            for j in range(len(lo)):
                tris += (lo[j], hi[0], lo[(j + 1) % len(lo)])
        else:
            for j in range(len(lo)):
                n = (j + 1) % len(lo)
                tris += (lo[j], lo[n], hi[n])
                tris += (lo[j], hi[n], hi[j])

    mesh = _make_mesh(verts, tris, normals)
    return Entity(parent=parent, model=mesh, color=col)


def _lathe_mesh(profile, segments=SEGMENTS) -> Mesh:
    holder = Entity()
    entity = _lathe(holder, profile, color.white, segments)
    mesh = entity.model
    from ursina import destroy

    destroy(holder)
    return mesh


def _box_mesh() -> Mesh:
    """Unit box with flat per-face normals (ursina's named 'cube' has none)."""
    faces = (
        ((0, 0, 1), ((-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1))),
        ((0, 0, -1), ((1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1))),
        ((1, 0, 0), ((1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1))),
        ((-1, 0, 0), ((-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1))),
        ((0, 1, 0), ((-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1))),
        ((0, -1, 0), ((-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1))),
    )
    verts, norms, tris = [], [], []
    for normal, corners in faces:
        base = len(verts)
        for cx, cy, cz in corners:
            verts.append(Vec3(cx * 0.5, cy * 0.5, cz * 0.5))
            norms.append(Vec3(*normal))
        # Winding matches the lathe meshes: viewed from outside it runs clockwise.
        tris += [base, base + 2, base + 1, base, base + 3, base + 2]
    return _make_mesh(verts, tris, norms)


def _sphere_profile(steps=14):
    return [
        (0.5 * math.sin(math.pi * i / steps), -0.5 * math.cos(math.pi * i / steps))
        for i in range(steps + 1)
    ]


def _loft(parent, sections, col, segments=SEGMENTS):
    """Loft elliptical cross-sections ``(y, centre_z, half_x, half_z)`` bottom
    to top into one smooth mesh (used for the knight's head and neck)."""
    rings, verts = [], []
    for y, cz, hx, hz in sections:
        if hx < 1e-5 or hz < 1e-5:
            rings.append([len(verts)])
            verts.append(Vec3(0.0, y, cz))
            continue
        ring = []
        for j in range(segments):
            t = 2.0 * math.pi * j / segments
            ring.append(len(verts))
            verts.append(Vec3(hx * math.sin(t), y, cz + hz * math.cos(t)))
        rings.append(ring)

    normals = [Vec3(0, 0, 0) for _ in verts]
    tris: list[int] = []

    def add(a, b, c):
        tris.extend((a, b, c))
        face = (verts[b] - verts[a]).cross(verts[c] - verts[a])
        for i in (a, b, c):
            normals[i] += face

    for i in range(len(rings) - 1):
        lo, hi = rings[i], rings[i + 1]
        if len(lo) == 1 and len(hi) == 1:
            continue
        if len(lo) == 1:
            for j in range(len(hi)):
                add(lo[0], hi[j], hi[(j + 1) % len(hi)])
        elif len(hi) == 1:
            for j in range(len(lo)):
                add(lo[j], hi[0], lo[(j + 1) % len(lo)])
        else:
            for j in range(len(lo)):
                n = (j + 1) % len(lo)
                add(lo[j], lo[n], hi[n])
                add(lo[j], hi[n], hi[j])
    centre_x, centre_z = 0.0, sum(sec[1] for sec in sections) / len(sections)
    outward = sum(
        n.x * (v.x - centre_x) + n.z * (v.z - centre_z) for n, v in zip(normals, verts, strict=True)
    )
    sign = 1.0 if outward < 0 else -1.0  # Ursina's lit side is opposite the winding normal
    normals = [(n.normalized() * sign) if n.length() > 1e-9 else Vec3(0, 1, 0) for n in normals]
    mesh = _make_mesh(verts, tris, normals)
    return Entity(parent=parent, model=mesh, color=col)


def _base(radius):
    """Standard wide piece base with a rounded edge, ending at height .13."""
    return [
        (0.0, 0.0),
        (radius, 0.0),
        (radius, 0.07),
        (radius * 0.74, 0.10),
        (radius * 0.45, 0.13),
    ]


def _cone(parent, diameter, base_y, height, col):
    """Smooth cone standing on ``base_y``."""
    return _lathe(parent, [(0.0, base_y), (diameter / 2, base_y), (0.0, base_y + height)], col, 28)


def _cube(parent, size, x, y, z, col, rotation=(0, 0, 0)):
    return Entity(
        parent=parent,
        model=_box_mesh(),
        color=col,
        position=(x, y, z),
        scale=size,
        rotation=rotation,
    )


def _sphere(parent, diameter, x, y, z, col, squash=(1, 1, 1)):
    return Entity(
        parent=parent,
        model=_lathe_mesh(_sphere_profile(), 20),
        color=col,
        position=(x, y, z),
        scale=(diameter * squash[0], diameter * squash[1], diameter * squash[2]),
    )


def _cylinder(parent, radius, length, x, y, z, col, rotation=(0, 0, 0), flare=1.0):
    """Capped cylinder centred on (x, y, z) along its local Y axis."""
    r, h = radius, length / 2
    profile = [(0, -h), (r, -h), (r, -h), (r * flare, h), (r * flare, h), (0, h)]
    ent = _lathe(parent, profile, col, 28)
    ent.position = (x, y, z)
    ent.rotation = rotation
    return ent


# Knight silhouette: (forward z, height y), facing +z, listed from the back of
# the neck up over the ears, down the face and nose, then chin, throat, chest.
_HORSE = [
    (-0.20, 0.30),
    (-0.27, 0.52),
    (-0.28, 0.78),
    (-0.22, 1.02),
    (-0.12, 1.21),
    (-0.02, 1.31),
    (0.07, 1.30),
    (0.16, 1.19),
    (0.27, 1.01),
    (0.38, 0.86),
    (0.47, 0.77),
    (0.51, 0.69),
    (0.48, 0.61),
    (0.37, 0.57),
    (0.26, 0.58),
    (0.17, 0.52),
    (0.17, 0.42),
    (0.21, 0.30),
]
# (height, half-width of the head/neck at that height)
_HORSE_WIDTH = [
    (0.30, 0.14),
    (0.55, 0.135),
    (0.72, 0.112),
    (0.90, 0.092),
    (1.10, 0.085),
    (1.25, 0.06),
    (1.31, 0.02),
]


def _chaikin(points, rounds=3):
    pts = list(points)
    for _ in range(rounds):
        out = []
        for i, a in enumerate(pts):
            b = pts[(i + 1) % len(pts)]
            out.append((0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]))
            out.append((0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1]))
        pts = out
    return pts


def _horse_sections():
    poly = _chaikin(_HORSE)
    lo = min(y for _, y in poly)
    hi = max(y for _, y in poly)
    sections = []
    steps = 34
    for k in range(steps + 1):
        # denser rings near the top where the profile curves quickly
        t = k / steps
        y = lo + (hi - lo) * (t * 0.9 + 0.1 * t * t) if k < steps else hi - 0.002
        xs = []
        for i, (z0, y0) in enumerate(poly):
            z1, y1 = poly[(i + 1) % len(poly)]
            if (y0 - y) * (y1 - y) <= 0 and y0 != y1:
                xs.append(z0 + (z1 - z0) * (y - y0) / (y1 - y0))
        if len(xs) < 2:
            continue
        front, back = max(xs), min(xs)
        half_len = (front - back) / 2
        width = _interp(_HORSE_WIDTH, y)
        sections.append((y, (front + back) / 2, min(width, half_len * 1.15 + 0.02), half_len))
    y, cz, _, _ = sections[-1]
    sections[-1] = (y, cz, 0.012, 0.012)
    return sections


def _hull_sections():
    """Boat hull along y: (length coord, vertical offset, half-beam, half-depth).
    The ends sweep upward so keel and gunwale curve like a galley's."""
    out = []
    n = 14
    for k in range(n + 1):
        t = k / n * 2 - 1  # -1 stern .. +1 bow
        fullness = max(0.0, 1 - abs(t) ** 2.6) ** 0.55
        half_beam = 0.25 * fullness + 0.012
        half_depth = 0.15 * (0.55 + 0.45 * fullness)
        rise = 0.16 * abs(t) ** 2.2 * (1.2 if t > 0 else 0.7)
        out.append((t * 0.46, rise, half_beam, half_depth))
    return out


def _interp(table, v):
    if v <= table[0][0]:
        return table[0][1]
    for (a, wa), (b, wb) in zip(table, table[1:], strict=False):
        if v <= b:
            return wa + (wb - wa) * (v - a) / (b - a)
    return table[-1][1]


def build_piece_mesh(root: Entity, piece_type: PieceType, col: Color) -> None:
    """Attach the lathe and primitive parts for ``piece_type`` to ``root``."""
    body = WHITE_BODY if col is Color.WHITE else BLACK_BODY
    dark = WHITE_DARK if col is Color.WHITE else BLACK_DARK

    if piece_type is PieceType.PAWN:
        _lathe(
            root,
            _base(0.34)
            + [
                (0.14, 0.24),
                (0.125, 0.46),
                (0.16, 0.52),
                (0.16, 0.55),
                (0.115, 0.58),
                (0.185, 0.66),
                (0.195, 0.75),
                (0.135, 0.85),
                (0.055, 0.925),
                (0.0, 0.945),
            ],
            body,
        )

    elif piece_type is PieceType.ROOK:
        _lathe(
            root,
            _base(0.36)
            + [
                (0.24, 0.18),
                (0.21, 0.80),
                (0.24, 0.88),
                (0.30, 0.97),
                (0.30, 1.12),
                (0.30, 1.12),
                (0.185, 1.12),
                (0.185, 1.05),
                (0.0, 1.05),
            ],
            body,
        )
        for sx, sz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            _cube(root, (0.15, 0.15, 0.15), sx * 0.24, 1.19, sz * 0.24, body)

    elif piece_type is PieceType.KNIGHT:
        _lathe(root, _base(0.36) + [(0.24, 0.18), (0.20, 0.28), (0.23, 0.33), (0.0, 0.33)], body)
        sections = _horse_sections()
        head = _loft(root, sections, body)
        head.name = 'knight_head'
        # Mane: a dark ridge following the back of the neck.
        mane = [
            (y, cz - hz + 0.015 - 0.03 * (1 - k), 0.04 * k, 0.085 * k)
            for y, cz, _hx, hz in sections
            if 0.50 <= y <= 1.22
            for k in (min(1.0, (1.22 - y) / 0.10, (y - 0.50) / 0.10),)
        ]
        _loft(root, mane, dark, 14)
        for sx in (-1, 1):
            _sphere(root, 0.07, sx * 0.083, 1.03, 0.13, dark)  # eyes
            _sphere(root, 0.03, sx * 0.04, 0.74, 0.485, dark, squash=(1, 1.5, 0.7))  # nostrils
            ear = _cone(root, 0.075, 0.0, 0.2, body)
            ear.position = (sx * 0.05, 1.20, -0.05)
            ear.rotation = (-16, 0, sx * -8)

    elif piece_type is PieceType.BISHOP:
        _lathe(
            root,
            _base(0.34)
            + [
                (0.14, 0.26),
                (0.15, 0.70),
                (0.165, 0.97),
                (0.195, 1.04),
                (0.195, 1.07),
                (0.125, 1.11),
                (0.18, 1.18),
                (0.195, 1.33),
                (0.15, 1.46),
                (0.065, 1.54),
                (0.0, 1.56),
            ],
            body,
        )
        _sphere(root, 0.13, 0, 1.64, 0, dark)

    elif piece_type is PieceType.QUEEN:
        _lathe(
            root,
            _base(0.38)
            + [
                (0.17, 0.28),
                (0.14, 0.90),
                (0.13, 1.28),
                (0.185, 1.35),
                (0.185, 1.39),
                (0.13, 1.43),
                (0.19, 1.56),
                (0.25, 1.72),
                (0.25, 1.85),
                (0.25, 1.85),
                (0.155, 1.85),
                (0.155, 1.76),
                (0.0, 1.76),
            ],
            body,
        )
        for i in range(6):  # coronet points around the cup rim
            angle = math.pi / 3 * i
            _sphere(root, 0.075, math.sin(angle) * 0.225, 1.87, math.cos(angle) * 0.225, dark)
        _sphere(root, 0.19, 0, 1.96, 0, dark)

    elif piece_type is PieceType.KING:
        _lathe(
            root,
            _base(0.38)
            + [
                (0.175, 0.32),
                (0.145, 1.05),
                (0.14, 1.48),
                (0.205, 1.56),
                (0.205, 1.61),
                (0.145, 1.66),
                (0.19, 1.82),
                (0.25, 1.98),
                (0.25, 2.12),
                (0.25, 2.12),
                (0.16, 2.12),
                (0.16, 2.03),
                (0.0, 2.03),
            ],
            body,
        )
        _cube(root, (0.055, 0.24, 0.055), 0, 2.20, 0, body)  # cross
        _cube(root, (0.16, 0.055, 0.055), 0, 2.24, 0, body)

    elif piece_type is PieceType.PRINCE:
        _lathe(
            root,
            _base(0.36)
            + [
                (0.155, 0.31),
                (0.135, 0.98),
                (0.13, 1.28),
                (0.19, 1.35),
                (0.19, 1.40),
                (0.135, 1.44),
                (0.17, 1.55),
                (0.22, 1.66),
                (0.22, 1.72),
                (0.22, 1.72),
                (0.145, 1.72),
                (0.145, 1.65),
                (0.0, 1.65),
            ],
            body,
        )
        _sphere(root, 0.19, 0, 1.79, 0, dark)

    elif piece_type is PieceType.PRINCESS:
        _lathe(
            root,
            _base(0.34)
            + [
                (0.15, 0.27),
                (0.13, 0.88),
                (0.125, 1.14),
                (0.175, 1.20),
                (0.175, 1.24),
                (0.125, 1.28),
                (0.18, 1.40),
                (0.235, 1.55),
                (0.235, 1.67),
                (0.235, 1.67),
                (0.145, 1.67),
                (0.145, 1.59),
                (0.0, 1.59),
            ],
            body,
        )
        for i in range(5):
            angle = 2 * math.pi / 5 * i
            _sphere(root, 0.068, math.sin(angle) * 0.205, 1.69, math.cos(angle) * 0.205, dark)
        _sphere(root, 0.17, 0, 1.77, 0, dark)

    elif piece_type is PieceType.ABBEY:
        _lathe(
            root,
            _base(0.34)
            + [
                (0.14, 0.28),
                (0.155, 0.80),
                (0.17, 1.02),
                (0.20, 1.09),
                (0.20, 1.12),
                (0.13, 1.16),
            ],
            body,
        )
        _cone(root, 0.42, 1.16, 0.38, body)  # mitre
        _cube(root, (0.05, 0.18, 0.05), 0, 1.64, 0, dark)  # cross
        _cube(root, (0.13, 0.05, 0.05), 0, 1.68, 0, dark)

    elif piece_type is PieceType.CANNON:
        _lathe(root, _base(0.36) + [(0.25, 0.18), (0.27, 0.27), (0.0, 0.27)], body)
        _cube(root, (0.34, 0.15, 0.50), 0, 0.345, 0.0, body)  # carriage
        _cube(root, (0.34, 0.07, 0.16), 0, 0.42, -0.24, body, rotation=(-18, 0, 0))  # trail
        barrel = _lathe(
            root,
            [
                (0.0, -0.16),
                (0.10, -0.12),
                (0.125, 0.02),
                (0.105, 0.30),
                (0.105, 0.50),
                (0.135, 0.52),
                (0.135, 0.58),
                (0.115, 0.60),
                (0.115, 0.60),
                (0.0, 0.60),
            ],
            dark,
        )
        barrel.position = (0, 0.50, -0.14)
        barrel.rotation = (62, 0, 0)  # muzzle up and forward
        for sx in (-1, 1):  # spoked wheels
            rim = _cylinder(root, 0.2, 0.06, sx * 0.21, 0.27, 0.02, dark, rotation=(0, 0, 90))
            rim.name = 'wheel'
            _cylinder(root, 0.05, 0.10, sx * 0.21, 0.27, 0.02, body, rotation=(0, 0, 90))
            for ang in (0, 60, 120):
                _cube(root, (0.05, 0.37, 0.035), sx * 0.21, 0.27, 0.02, body, rotation=(ang, 0, 0))

    elif piece_type is PieceType.GALLEY:
        _lathe(root, _base(0.36) + [(0.25, 0.18), (0.26, 0.24), (0.0, 0.24)], body)
        hull = _loft(root, _hull_sections(), body)
        hull.rotation = (90, 0, 0)  # loft runs along y; lay it along z
        hull.position = (0, 0.42, 0)
        _cube(root, (0.30, 0.03, 0.62), 0, 0.50, 0.0, dark)  # deck
        prow = _cone(root, 0.15, 0.0, 0.34, body)  # beak / ram
        prow.position = (0, 0.33, 0.34)
        prow.rotation = (82, 0, 0)
        _sphere(root, 0.11, 0, 0.50, -0.36, dark)  # stern lantern
        _cylinder(root, 0.028, 0.80, 0, 0.88, 0.02, body)  # mast
        sail = _cube(root, (0.03, 0.46, 0.36), 0, 0.93, 0.02, dark)  # sail
        sail.rotation = (0, 0, 0)
        _cube(root, (0.30, 0.03, 0.03), 0, 1.16, 0.02, body)  # yard
        _sphere(root, 0.07, 0, 1.30, 0.02, dark)  # masthead

    else:  # pragma: no cover - engine guarantees one of the eleven types
        raise ValueError(f'no mesh recipe for {piece_type!r}')
