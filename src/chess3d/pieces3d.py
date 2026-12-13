"""Smooth lathe-profile meshes for each 3Dc piece type: the Bajoran Temple set.

Every piece is carved temple stone with hammered-metal trim: a stepped
ziggurat base, ridged bands, and the Bajoran motifs (earring hoops and
crescents, lanterns, prayer-bell forms, and the glowing Orb of the Prophets
as a finial).  Each part carries a ``mat`` tag ('body', 'metal' or 'glow')
that ``apply_piece_material`` turns into shader inputs.  Everything is built
from high-resolution lathes (radius/height profiles revolved around the Y
axis) plus a few primitives, so the silhouettes read as turned pieces:

* Y board: king, queen, bishop, knight, rook, pawn (ordinary chess set).
* X/Z boards: prince, princess, abbey, cannon, galley (plus pawns).

Profiles are lists of ``(radius, height)`` pairs from the board up;
duplicating a point creates a sharp crease, everything else shades smooth.

The parts are built once per (type, colour), then merged into one mesh per
material and colour (:func:`build_piece_mesh` attaches copies that share the
geometry), so a piece costs three or four draw calls instead of twenty.
"""

from __future__ import annotations

import functools
import math

from panda3d.core import NodePath
from ursina import Entity, Mesh, Vec3, color, destroy

from chess3d.engine import Color, PieceType

# White: pale carved alabaster, hammered-gold trim, pale-blue Orb glow.
# Black: deep indigo obsidian, turquoise-metal trim, amber Orb glow.
WHITE_BODY = color.rgb32(240, 234, 220)
WHITE_TRIM = color.rgb32(226, 160, 36)
WHITE_GLOW = color.rgb32(176, 222, 255)
WHITE_DARK = color.rgb32(120, 84, 56)  # carved recesses
BLACK_BODY = color.rgb32(50, 62, 148)
BLACK_TRIM = color.rgb32(40, 214, 196)
BLACK_GLOW = color.rgb32(255, 168, 48)
BLACK_DARK = color.rgb32(10, 12, 40)

# Material class per palette colour (see apply_piece_material in app.py).
MATERIAL_OF = {
    tuple(WHITE_BODY): 'body',
    tuple(WHITE_DARK): 'body',
    tuple(WHITE_TRIM): 'metal',
    tuple(WHITE_GLOW): 'glow',
    tuple(BLACK_BODY): 'body',
    tuple(BLACK_DARK): 'body',
    tuple(BLACK_TRIM): 'metal',
    tuple(BLACK_GLOW): 'glow',
}

SEGMENTS = 64


def _tag(entity, col):
    entity.mat = MATERIAL_OF.get(tuple(col), 'body')
    return entity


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


def _lathe(parent, profile, col, segments=SEGMENTS, arc=None):
    """Revolve ``profile`` into a smooth mesh child of ``parent``.

    ``arc=(a0, a1)`` (degrees) sweeps only part of the circle, leaving open ends.
    """
    a0, a1 = (0.0, 360.0) if arc is None else arc
    closed = arc is None
    count = segments if closed else segments + 1
    step = math.radians(a1 - a0) / segments
    verts: list[Vec3] = []
    rings: list[list[int]] = []
    for r, y in profile:
        if r < 1e-6:
            rings.append([len(verts)])
            verts.append(Vec3(0.0, y, 0.0))
            continue
        ring = []
        for j in range(count):
            angle = math.radians(a0) + step * j
            ring.append(len(verts))
            verts.append(Vec3(r * math.sin(angle), y, r * math.cos(angle)))
        rings.append(ring)

    point_normals = _profile_normals(profile)
    normals: list[Vec3] = []
    for i, ring in enumerate(rings):
        nr, ny = point_normals[i]
        if len(ring) == 1:
            normals.append(Vec3(0.0, ny, 0.0))
            continue
        for j in range(count):
            angle = math.radians(a0) + step * j
            normals.append(Vec3(nr * math.sin(angle), ny, nr * math.cos(angle)))

    tris: list[int] = []
    for i in range(len(rings) - 1):
        lo, hi = rings[i], rings[i + 1]
        span = len(lo) if closed or len(lo) == 1 else len(lo) - 1
        if len(lo) == 1:
            span = len(hi) if closed else len(hi) - 1
            for j in range(span):
                tris += (lo[0], hi[j], hi[(j + 1) % len(hi)])
        elif len(hi) == 1:
            for j in range(span):
                tris += (lo[j], hi[0], lo[(j + 1) % len(lo)])
        else:
            for j in range(span):
                n = (j + 1) % len(lo)
                tris += (lo[j], lo[n], hi[n])
                tris += (lo[j], hi[n], hi[j])

    mesh = _make_mesh(verts, tris, normals)
    return _tag(Entity(parent=parent, model=mesh, color=col), col)


def _lathe_mesh(profile, segments=SEGMENTS) -> Mesh:
    entity = _lathe(None, profile, color.white, segments)
    mesh = entity.model
    destroy(entity)
    return mesh


@functools.cache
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
        # Same winding as the lathe meshes once _make_mesh flips it.
        tris += [base, base + 1, base + 2, base, base + 2, base + 3]
    return _make_mesh(verts, tris, norms)


@functools.cache
def _sphere_mesh() -> Mesh:
    return _lathe_mesh(_sphere_profile(24), 48)


def _shared(mesh: Mesh) -> NodePath:
    """A copy of a cached mesh that shares its geometry: an Entity takes
    ownership of (reparents) the model it is given, so cached meshes are never
    handed out directly."""
    return mesh.copy_to(NodePath('part'))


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
    sign = -1.0 if outward < 0 else 1.0  # point every normal outwards
    normals = [(n.normalized() * sign) if n.length() > 1e-9 else Vec3(0, 1, 0) for n in normals]
    mesh = _make_mesh(verts, tris, normals)
    return _tag(Entity(parent=parent, model=mesh, color=col), col)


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
    return _tag(
        Entity(
            parent=parent,
            model=_shared(_box_mesh()),
            color=col,
            position=(x, y, z),
            scale=size,
            rotation=rotation,
        ),
        col,
    )


def _sphere(parent, diameter, x, y, z, col, squash=(1, 1, 1)):
    return _tag(
        Entity(
            parent=parent,
            model=_shared(_sphere_mesh()),
            color=col,
            position=(x, y, z),
            scale=(diameter * squash[0], diameter * squash[1], diameter * squash[2]),
        ),
        col,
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


def _zig(radius):
    """Stepped ziggurat plinth profile (three tiers), ending at height .20."""
    r = radius
    return [
        (0.0, 0.0),
        (r, 0.0),
        (r, 0.05),
        (r * 0.92, 0.05),
        (r * 0.92, 0.095),
        (r * 0.80, 0.095),
        (r * 0.80, 0.14),
        (r * 0.62, 0.14),
        (r * 0.62, 0.185),
        (r * 0.44, 0.185),
        (r * 0.44, 0.20),
    ]


def _plinth(root, radius, body, trim):
    """Ziggurat base plus a gold inlay ring on the lowest tier."""
    _band(root, 0.0, radius, 0.05, trim, grow=0.014)
    return _zig(radius)


def _band(root, y, r, h, col, grow=0.02, segments=SEGMENTS):
    """A raised carved/hammered ring of radius ``r`` (hidden inside the body)."""
    prof = [
        (r - 0.03, y),
        (r + grow, y + h * 0.15),
        (r + grow, y + h * 0.85),
        (r - 0.03, y + h),
    ]
    return _lathe(root, prof, col, segments)


def _hoop(root, big_r, tube, col, y, rotation=(90, 0, 0), arc=None, x=0.0, z=0.0, steps=10):
    """A torus: ``big_r`` ring radius, ``tube`` tube radius; ``arc`` in degrees
    about the swept axis keeps just part of the ring (a crescent).  By default
    it stands upright; rotation_x 90 sends the arc's centre to the bottom."""
    prof = [
        (big_r + tube * math.cos(2 * math.pi * k / steps), tube * math.sin(2 * math.pi * k / steps))
        for k in range(steps + 1)
    ]
    ent = _lathe(root, prof, col, 40 if arc is None else 28, arc)
    ent.position = (x, y, z)
    ent.rotation = rotation
    return ent


def _tip(root, x, y, z, length, thick, col, tilt=(0, 0, 0)):
    """A tapered spike standing on (x, y, z)."""
    cone = _cone(root, thick, 0.0, length, col)
    cone.position = (x, y, z)
    cone.rotation = tilt
    return cone


def build_piece_mesh(root: Entity, piece_type: PieceType, col: Color) -> None:
    """Attach ``piece_type``'s meshes to ``root``: one child per material and
    colour, each tagged with ``mat`` for ``apply_piece_material``."""
    for mat, tint, model in _merged_parts(piece_type, col):
        part = Entity(parent=root, model=model.copy_to(NodePath('piece-part')), color=tint)
        part.mat = mat
        part.ignore = True  # static geometry: skip it in ursina's per-frame update loop


@functools.cache
def _merged_parts(piece_type: PieceType, col: Color) -> tuple:
    """Build the parts once, then flatten them into one mesh per (material, colour)."""
    scratch = Entity()
    _build_parts(scratch, piece_type, col)
    groups: dict[tuple, NodePath] = {}
    for part in _descendants(scratch):
        if part.model is None:
            continue
        key = (getattr(part, 'mat', 'body'), tuple(part.color))
        group = groups.setdefault(key, NodePath('merged'))
        copy = part.model.copy_to(group)
        copy.set_transform(part.get_transform(scratch))
        copy.clear_color_scale()
    _destroy_tree(scratch)
    merged = []
    for (mat, tint), group in groups.items():
        group.flatten_strong()
        merged.append((mat, color.rgba(*tint), group))
    return tuple(merged)


def _descendants(entity):
    for child in entity.children:
        yield child
        yield from _descendants(child)


def _destroy_tree(entity) -> None:
    for child in list(entity.children):
        _destroy_tree(child)
    destroy(entity)


def _build_parts(root: Entity, piece_type: PieceType, col: Color) -> None:
    """Attach the lathe and primitive parts for ``piece_type`` to ``root``."""
    white = col is Color.WHITE
    body = WHITE_BODY if white else BLACK_BODY
    trim = WHITE_TRIM if white else BLACK_TRIM
    glow = WHITE_GLOW if white else BLACK_GLOW
    dark = WHITE_DARK if white else BLACK_DARK

    def base(radius):
        return _plinth(root, radius, body, trim)

    if piece_type is PieceType.PAWN:
        # A prayer bell on a short stem.
        _lathe(
            root,
            base(0.34)
            + [
                (0.12, 0.24),
                (0.10, 0.34),
                (0.10, 0.46),
                (0.15, 0.48),
                (0.15, 0.52),
                (0.10, 0.54),
                (0.22, 0.60),
                (0.22, 0.64),
                (0.20, 0.72),
                (0.15, 0.80),
                (0.09, 0.87),
                (0.04, 0.91),
                (0.0, 0.92),
            ],
            body,
        )
        _band(root, 0.595, 0.22, 0.05, trim)
        _band(root, 0.475, 0.15, 0.05, trim)
        _sphere(root, 0.075, 0, 0.935, 0, trim)  # clapper knob

    elif piece_type is PieceType.ROOK:
        # Stepped temple tower with slit windows and gold-capped merlons.
        _lathe(
            root,
            base(0.36)
            + [
                (0.25, 0.24),
                (0.25, 0.52),
                (0.21, 0.52),
                (0.21, 0.88),
                (0.27, 0.88),
                (0.27, 1.12),
                (0.27, 1.12),
                (0.18, 1.12),
                (0.18, 1.05),
                (0.0, 1.05),
            ],
            body,
        )
        _band(root, 0.50, 0.25, 0.06, trim)
        _band(root, 0.86, 0.27, 0.05, trim)
        for sx, sz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            _cube(root, (0.15, 0.15, 0.15), sx * 0.23, 1.19, sz * 0.23, body)
            _cube(root, (0.17, 0.04, 0.17), sx * 0.23, 1.28, sz * 0.23, trim)
        for ang in (0, 90, 180, 270):  # slit windows
            sx, sz = math.sin(math.radians(ang)), math.cos(math.radians(ang))
            _cube(root, (0.05, 0.20, 0.05), sx * 0.215, 0.70, sz * 0.215, dark)

    elif piece_type is PieceType.KNIGHT:
        _lathe(root, base(0.36) + [(0.24, 0.24), (0.21, 0.30), (0.23, 0.34), (0.0, 0.34)], body)
        sections = _horse_sections()
        head = _loft(root, sections, body)
        head.name = 'knight_head'
        # Mane: a gold ridge following the back of the neck.
        mane = [
            (y, cz - hz + 0.015 - 0.03 * (1 - k), 0.04 * k, 0.085 * k)
            for y, cz, _hx, hz in sections
            if 0.50 <= y <= 1.22
            for k in (min(1.0, (1.22 - y) / 0.10, (y - 0.50) / 0.10),)
        ]
        _loft(root, mane, trim, 14)
        _band(root, 0.30, 0.215, 0.05, trim)
        for sx in (-1, 1):
            _sphere(root, 0.07, sx * 0.083, 1.03, 0.13, glow)  # eyes
            _sphere(root, 0.03, sx * 0.04, 0.74, 0.485, dark, squash=(1, 1.5, 0.7))  # nostrils
            ear = _cone(root, 0.075, 0.0, 0.2, body)
            ear.position = (sx * 0.05, 1.20, -0.05)
            ear.rotation = (-16, 0, sx * -8)
            # The Bajoran earring: a small gold hoop through each ear.
            _hoop(
                root, 0.05, 0.014, trim, 1.10, rotation=(0, 0, 90), x=sx * 0.095, z=-0.045, steps=8
            )

    elif piece_type is PieceType.BISHOP:
        # A slender temple spire crowned with the Orb.
        _lathe(
            root,
            base(0.34)
            + [
                (0.13, 0.26),
                (0.13, 0.70),
                (0.19, 0.76),
                (0.19, 0.80),
                (0.12, 0.85),
                (0.20, 0.98),
                (0.20, 1.10),
                (0.16, 1.26),
                (0.105, 1.40),
                (0.05, 1.52),
                (0.0, 1.56),
            ],
            body,
        )
        _band(root, 0.74, 0.19, 0.06, trim)
        _band(root, 1.04, 0.20, 0.05, trim)
        _band(root, 1.24, 0.165, 0.035, trim)
        _band(root, 1.38, 0.115, 0.03, trim)
        for ang in (0, 120, 240):  # carved slits up the spire
            sx, sz = math.sin(math.radians(ang)), math.cos(math.radians(ang))
            _cube(root, (0.025, 0.30, 0.025), sx * 0.18, 1.12, sz * 0.18, dark, (0, ang, 0))
        _sphere(root, 0.11, 0, 1.62, 0, glow)

    elif piece_type is PieceType.QUEEN:
        # A crown of tall gold ear-cuff spikes round a floating Orb.
        _lathe(
            root,
            base(0.38)
            + [
                (0.17, 0.28),
                (0.14, 0.90),
                (0.13, 1.18),
                (0.19, 1.24),
                (0.19, 1.28),
                (0.13, 1.33),
                (0.17, 1.44),
                (0.23, 1.60),
                (0.25, 1.72),
                (0.25, 1.74),
                (0.16, 1.74),
                (0.16, 1.68),
                (0.0, 1.68),
            ],
            body,
        )
        _band(root, 1.22, 0.19, 0.06, trim)
        _band(root, 1.70, 0.25, 0.05, trim)
        for i in range(7):
            a = 2 * math.pi * i / 7
            sx, sz = math.sin(a), math.cos(a)
            _tip(root, sx * 0.20, 1.74, sz * 0.20, 0.30, 0.075, trim, (sz * 14, 0, -sx * 14))
        _sphere(root, 0.17, 0, 1.86, 0, glow)

    elif piece_type is PieceType.KING:
        # The tallest: an armillary of two crossed earring hoops round the Orb.
        _lathe(
            root,
            base(0.38)
            + [
                (0.175, 0.32),
                (0.145, 1.05),
                (0.14, 1.40),
                (0.205, 1.48),
                (0.205, 1.53),
                (0.145, 1.58),
                (0.19, 1.74),
                (0.25, 1.88),
                (0.25, 1.98),
                (0.25, 1.98),
                (0.16, 1.98),
                (0.16, 1.90),
                (0.0, 1.90),
            ],
            body,
        )
        _band(root, 1.46, 0.205, 0.06, trim)
        _band(root, 1.93, 0.25, 0.05, trim)
        for i in range(4):
            a = math.pi / 2 * i + math.pi / 4
            _sphere(root, 0.07, math.sin(a) * 0.22, 2.0, math.cos(a) * 0.22, trim)
        _hoop(root, 0.18, 0.024, trim, 2.14, rotation=(90, 0, 0))
        _hoop(root, 0.18, 0.024, trim, 2.14, rotation=(90, 90, 0))
        _sphere(root, 0.18, 0, 2.14, 0, glow)

    elif piece_type is PieceType.PRINCE:
        # A cup of two crossed crescents cradling the Orb.
        _lathe(
            root,
            base(0.36)
            + [
                (0.155, 0.31),
                (0.135, 0.98),
                (0.13, 1.22),
                (0.19, 1.28),
                (0.19, 1.32),
                (0.135, 1.37),
                (0.18, 1.48),
                (0.21, 1.58),
                (0.21, 1.62),
                (0.12, 1.62),
                (0.12, 1.56),
                (0.0, 1.56),
            ],
            body,
        )
        _band(root, 1.26, 0.19, 0.06, trim)
        _band(root, 1.58, 0.21, 0.05, trim)
        for yaw in (45, 135):
            _hoop(root, 0.19, 0.03, trim, 1.74, rotation=(90, yaw, 0), arc=(-115, 115))
        _sphere(root, 0.15, 0, 1.76, 0, glow)

    elif piece_type is PieceType.PRINCESS:
        # A lantern on a slender stem, hung with a small earring hoop.
        _lathe(
            root,
            base(0.34)
            + [
                (0.15, 0.27),
                (0.13, 0.88),
                (0.125, 1.10),
                (0.175, 1.16),
                (0.175, 1.20),
                (0.125, 1.24),
                (0.19, 1.28),
                (0.20, 1.31),
                (0.0, 1.31),
            ],
            body,
        )
        _band(root, 1.14, 0.175, 0.06, trim)
        _band(root, 0.80, 0.135, 0.04, trim)
        _sphere(root, 0.34, 0, 1.47, 0, glow, squash=(1, 1.15, 1))  # lantern glass
        for i in range(4):  # gold ribs
            a = math.pi / 2 * i + math.pi / 4
            _cube(root, (0.035, 0.34, 0.035), math.sin(a) * 0.16, 1.47, math.cos(a) * 0.16, trim)
        _lathe(root, [(0.0, 1.62), (0.23, 1.62), (0.20, 1.64), (0.0, 1.80)], trim, 32)  # canopy
        _hoop(root, 0.05, 0.013, trim, 1.84, rotation=(0, 0, 90), steps=8)
        _sphere(root, 0.07, 0, 1.80, 0, trim)

    elif piece_type is PieceType.ABBEY:
        # A stepped pagoda-stupa: widening eaves up a stem, ending in a spike.
        _lathe(
            root,
            base(0.34)
            + [
                (0.14, 0.26),
                (0.15, 0.60),
                (0.15, 0.66),
                (0.30, 0.68),
                (0.30, 0.71),
                (0.13, 0.84),
                (0.13, 0.90),
                (0.25, 0.92),
                (0.25, 0.95),
                (0.10, 1.04),
                (0.10, 1.10),
                (0.20, 1.12),
                (0.20, 1.15),
                (0.07, 1.25),
                (0.045, 1.35),
                (0.03, 1.62),
                (0.0, 1.70),
            ],
            body,
        )
        for y, r in ((0.665, 0.30), (0.915, 0.25), (1.115, 0.20)):
            _band(root, y, r, 0.04, trim, grow=0.012)
        for y in (1.42, 1.54):
            _band(root, y, 0.04, 0.04, trim, grow=0.015)
        _sphere(root, 0.09, 0, 1.71, 0, glow)

    elif piece_type is PieceType.CANNON:
        _lathe(root, base(0.36) + [(0.25, 0.24), (0.27, 0.30), (0.0, 0.30)], body)
        _cube(root, (0.34, 0.15, 0.50), 0, 0.375, 0.0, body)  # carriage
        _cube(root, (0.34, 0.07, 0.16), 0, 0.45, -0.24, body, rotation=(-18, 0, 0))  # trail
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
            trim,
        )
        barrel.position = (0, 0.53, -0.14)
        barrel.rotation = (62, 0, 0)  # muzzle up and forward
        for ly in (0.0, 0.14, 0.28):  # carved ridges
            ring = _band(barrel, ly, 0.11, 0.035, body, grow=0.012)
            ring.world_parent = root
        orb = _sphere(barrel, 0.13, 0, 0.66, 0, glow)  # the Orb in the muzzle
        orb.world_parent = root
        for sx in (-1, 1):  # spoked wheels
            rim = _cylinder(root, 0.2, 0.06, sx * 0.21, 0.30, 0.02, trim, rotation=(0, 0, 90))
            rim.name = 'wheel'
            _cylinder(root, 0.05, 0.10, sx * 0.21, 0.30, 0.02, body, rotation=(0, 0, 90))
            for ang in (0, 60, 120):
                _cube(root, (0.05, 0.37, 0.035), sx * 0.21, 0.30, 0.02, body, rotation=(ang, 0, 0))

    elif piece_type is PieceType.GALLEY:
        _lathe(root, base(0.36) + [(0.25, 0.24), (0.26, 0.28), (0.0, 0.28)], body)
        hull = _loft(root, _hull_sections(), body)
        hull.rotation = (90, 0, 0)  # loft runs along y; lay it along z
        hull.position = (0, 0.44, 0)
        _cube(root, (0.30, 0.03, 0.62), 0, 0.52, 0.0, trim)  # deck
        prow = _cone(root, 0.15, 0.0, 0.34, trim)  # beak / ram
        prow.position = (0, 0.35, 0.34)
        prow.rotation = (82, 0, 0)
        _sphere(root, 0.11, 0, 0.52, -0.36, glow)  # stern lantern
        _cylinder(root, 0.028, 0.80, 0, 0.90, 0.02, trim)  # mast
        _hoop(root, 0.20, 0.022, trim, 1.02, rotation=(0, 90, 0), arc=(-150, 150), z=0.02)
        sail = _cube(root, (0.03, 0.46, 0.36), 0, 0.95, 0.02, dark)  # carved sail panel
        sail.rotation = (0, 0, 0)
        _cube(root, (0.30, 0.03, 0.03), 0, 1.18, 0.02, trim)  # yard
        _sphere(root, 0.08, 0, 1.31, 0.02, glow)  # masthead Orb

    else:  # pragma: no cover - engine guarantees one of the eleven types
        raise ValueError(f'no mesh recipe for {piece_type!r}')
