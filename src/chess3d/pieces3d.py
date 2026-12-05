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

from ursina import Cone, Cylinder, Entity, Mesh, Vec3, color

from chess3d.engine import Color, PieceType

WHITE_BODY = color.rgb32(244, 216, 162)  # warm golden ivory
WHITE_DARK = color.rgb32(196, 158, 106)
BLACK_BODY = color.rgb32(60, 68, 80)  # glossy ebony, kept readable
BLACK_DARK = color.rgb32(30, 34, 42)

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
            normals.append(Vec3(0.0, ny, 0.0))
            continue
        for j in range(segments):
            angle = 2.0 * math.pi * j / segments
            normals.append(Vec3(nr * math.sin(angle), ny, nr * math.cos(angle)))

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

    mesh = Mesh(vertices=verts, triangles=tris, normals=normals, mode='triangle')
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
    return Entity(
        parent=parent,
        model=Cone(resolution=24, radius=diameter / 2, height=height, add_bottom=True),
        color=col,
        position=(0, base_y + height / 2, 0),
    )


def _cube(parent, size, x, y, z, col, rotation=(0, 0, 0)):
    return Entity(
        parent=parent, model='cube', color=col, position=(x, y, z), scale=size, rotation=rotation
    )


def _sphere(parent, diameter, x, y, z, col):
    return Entity(parent=parent, model='sphere', color=col, position=(x, y, z), scale=diameter)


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
        _lathe(root, _base(0.36) + [(0.20, 0.18), (0.22, 0.33), (0.19, 0.37)], body)
        Entity(  # neck, leaning forward
            parent=root,
            model=Cylinder(resolution=24, radius=0.14, height=0.50),
            color=body,
            position=(0, 0.54, 0.05),
            rotation=(-28, 0, 0),
        )
        _cube(root, (0.18, 0.22, 0.34), 0, 0.92, 0.15, body, rotation=(-10, 0, 0))  # head
        _cube(root, (0.12, 0.12, 0.18), 0, 0.85, 0.34, body, rotation=(-10, 0, 0))  # muzzle
        for sx in (-1, 1):
            Entity(  # ears
                parent=root,
                model=Cone(resolution=16, radius=0.045, height=0.13),
                color=body,
                position=(sx * 0.065, 1.10, 0.02),
                rotation=(-12, 0, 0),
            )
        _cube(root, (0.06, 0.34, 0.18), 0, 0.86, -0.07, dark, rotation=(-18, 0, 0))  # mane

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
        _lathe(root, _base(0.34) + [(0.24, 0.18), (0.25, 0.29), (0.0, 0.29)], body)
        _cube(root, (0.30, 0.17, 0.45), 0, 0.36, 0.03, body)  # carriage
        Entity(  # barrel, muzzle up and forward
            parent=root,
            model=Cylinder(resolution=24, radius=0.09, height=0.54),
            color=dark,
            position=(0, 0.42, 0.09),
            rotation=(50, 0, 0),
        )
        Entity(  # muzzle ring
            parent=root,
            model=Cylinder(resolution=24, radius=0.115, height=0.07),
            color=dark,
            position=(0, 0.61, 0.31),
            rotation=(50, 0, 0),
        )
        for sx in (-1, 1):  # wheels
            Entity(
                parent=root,
                model=Cylinder(resolution=24, radius=0.14, height=0.055, direction=(1, 0, 0)),
                color=dark,
                position=(sx * 0.20, 0.14, 0.06),
            )

    elif piece_type is PieceType.GALLEY:
        _lathe(root, _base(0.34) + [(0.225, 0.18), (0.235, 0.25), (0.0, 0.25)], body)
        _cube(root, (0.42, 0.16, 0.66), 0, 0.32, 0.02, body)  # hull
        _cube(root, (0.34, 0.045, 0.54), 0, 0.41, 0.02, dark)  # deck ridge
        Entity(  # bow prow
            parent=root,
            model=Cone(resolution=16, radius=0.11, height=0.24),
            color=body,
            position=(0, 0.35, 0.46),
            rotation=(90, 0, 0),
        )
        Entity(  # mast
            parent=root,
            model=Cylinder(resolution=20, radius=0.05, height=0.68),
            color=body,
            position=(0, 0.72, 0.0),
        )
        _cube(root, (0.055, 0.48, 0.40), 0, 0.72, 0.0, dark)  # sail

    else:  # pragma: no cover - engine guarantees one of the eleven types
        raise ValueError(f'no mesh recipe for {piece_type!r}')
