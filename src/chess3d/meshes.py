"""Board-furniture meshes: chamfered stone blocks, brass rods and finials.

Ursina's stock ``cube`` has knife-edge corners, so slabs and squares read as
flat cut-outs.  These meshes are built at their final size (so a bevel stays
the same width on a thin square and a thick slab) and cached; every caller
gets a copy that shares the geometry.
"""

from __future__ import annotations

import functools
import math

from panda3d.core import NodePath
from ursina import Mesh, Vec3

from chess3d.pieces3d import SEGMENTS, _make_mesh, _profile_normals


def _oriented(tri, verts, normal):
    """Order a triangle counter-clockwise around ``normal`` (the lathe convention)."""
    a, b, c = tri
    e1, e2 = verts[b] - verts[a], verts[c] - verts[a]
    return (a, b, c) if e1.cross(e2).dot(normal) >= 0 else (a, c, b)


@functools.cache
def _bevel_box(size: tuple, bevel: float) -> Mesh:
    hx, hy, hz = (s / 2 for s in size)
    b = min(bevel, hx * 0.45, hy * 0.45, hz * 0.45)
    half = (hx, hy, hz)
    verts: list[Vec3] = []
    norms: list[Vec3] = []
    uvs: list[tuple] = []
    tris: list[int] = []

    def axis_vec(axis, value):
        v = [0.0, 0.0, 0.0]
        v[axis] = value
        return v

    def quad(points, normal, uv):
        base = len(verts)
        for p, t in zip(points, uv, strict=True):
            verts.append(Vec3(*p))
            norms.append(normal)
            uvs.append(t)
        for tri in ((base, base + 1, base + 2), (base, base + 2, base + 3)):
            tris.extend(_oriented(tri, verts, normal))

    # Six inset faces, UV 0..1 across each (like ursina's cube).
    for axis in range(3):
        # Sides run u along the edge and v up the face; top/bottom: x -> u, z -> v.
        u_axis, v_axis = ((2, 1), (0, 2), (0, 1))[axis]
        for sign in (-1, 1):
            normal = Vec3(*axis_vec(axis, sign))
            corners, uv = [], []
            for du, dv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = [0.0, 0.0, 0.0]
                p[axis] = sign * half[axis]
                p[u_axis] = du * (half[u_axis] - b)
                p[v_axis] = dv * (half[v_axis] - b)
                corners.append(p)
                uv.append(((du + 1) / 2, (dv + 1) / 2))
            quad(corners, normal, uv)

    # Twelve chamfer strips along the edges.
    for a in range(3):
        for c in range(a + 1, 3):
            run = 3 - a - c
            for sa in (-1, 1):
                for sc in (-1, 1):
                    normal = Vec3(*axis_vec(a, sa)) + Vec3(*axis_vec(c, sc))
                    normal = normal.normalized()
                    pts = []
                    for t in (-1, 1):
                        for on_a in (True, False):
                            p = [0.0, 0.0, 0.0]
                            p[run] = t * (half[run] - b)
                            p[a] = sa * (half[a] if on_a else half[a] - b)
                            p[c] = sc * (half[c] - b if on_a else half[c])
                            pts.append(p)
                    quad([pts[0], pts[1], pts[3], pts[2]], normal, [(0, 0), (0, 1), (1, 1), (1, 0)])

    # Eight corner triangles.
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                s = (sx, sy, sz)
                normal = Vec3(sx, sy, sz).normalized()
                base = len(verts)
                for axis in range(3):
                    p = [s[k] * (half[k] - b) for k in range(3)]
                    p[axis] = s[axis] * half[axis]
                    verts.append(Vec3(*p))
                    norms.append(normal)
                    uvs.append((0.5, 0.5))
                tris.extend(_oriented((base, base + 1, base + 2), verts, normal))

    mesh = _make_mesh(verts, tris, norms)
    mesh.uvs = uvs
    mesh.generate()
    return mesh


def bevel_box(size, bevel: float) -> NodePath:
    """A chamfered box of ``size`` (x, y, z), centred on the origin."""
    return _bevel_box(tuple(float(s) for s in size), float(bevel)).copy_to(NodePath('bevel-box'))


def _lathe_geometry(profile, segments):
    verts, rings = [], []
    for r, y in profile:
        if r < 1e-6:
            rings.append([len(verts)])
            verts.append(Vec3(0.0, y, 0.0))
            continue
        ring = []
        for j in range(segments):
            a = 2 * math.pi * j / segments
            ring.append(len(verts))
            verts.append(Vec3(r * math.sin(a), y, r * math.cos(a)))
        rings.append(ring)
    pn = _profile_normals(profile)
    norms = []
    for i, ring in enumerate(rings):
        nr, ny = pn[i]
        if len(ring) == 1:
            norms.append(Vec3(0.0, ny, 0.0))
            continue
        for j in range(segments):
            a = 2 * math.pi * j / segments
            norms.append(Vec3(nr * math.sin(a), ny, nr * math.cos(a)))
    tris = []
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
    return _make_mesh(verts, tris, norms)


@functools.cache
def _rod(length: float, radius: float) -> Mesh:
    h, r = length / 2, radius
    profile = [(0.0, -h), (r * 0.55, -h), (r * 0.92, -h + r * 0.35), (r, -h + r * 0.8)]
    profile += [(r, h - r * 0.8), (r * 0.92, h - r * 0.35), (r * 0.55, h), (0.0, h)]
    return _lathe_geometry(profile, 40)


def rod(length: float, radius: float) -> NodePath:
    """A round brass rod along local Y with softly rounded ends."""
    return _rod(float(length), float(radius)).copy_to(NodePath('rod'))


@functools.cache
def _finial(scale: float) -> Mesh:
    s = scale
    profile = [
        (0.0, -0.55),
        (0.42, -0.55),
        (0.46, -0.47),
        (0.40, -0.40),
        (0.30, -0.36),
        (0.34, -0.28),
        (0.48, -0.12),
        (0.50, 0.02),
        (0.44, 0.16),
        (0.30, 0.26),
        (0.16, 0.32),
        (0.16, 0.38),
        (0.22, 0.42),
        (0.10, 0.52),
        (0.04, 0.66),
        (0.0, 0.72),
    ]
    return _lathe_geometry([(r * s, y * s) for r, y in profile], SEGMENTS)


def finial(scale: float) -> NodePath:
    """A turned brass corner knob (bulb, collar and point), about ``scale`` across."""
    return _finial(float(scale)).copy_to(NodePath('finial'))
