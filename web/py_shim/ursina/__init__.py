"""Headless stand-in for the parts of Ursina that ``chess3d.pieces3d`` and
``chess3d.shaders`` touch, used ONLY by the browser build (Pyodide has no
Panda3D, so the real engine cannot load there).

It is just enough scene graph to let the unmodified piece-modelling code run:
entities form a tree with position / rotation / scale, and :func:`flatten`
bakes that tree into world-space triangles for the WebGL renderer.  Rotation
follows Ursina's conventions (left-handed, Y up, applied Z then X then Y).
"""

from __future__ import annotations

import math

from ursina.vec3 import Vec3

__all__ = ['Entity', 'Mesh', 'Vec3', 'color', 'destroy', 'flatten']


class Color(tuple):
    """RGBA floats in 0..1 (hashable, like Ursina's colour tuples)."""

    def __new__(cls, r, g, b, a=1.0):
        return super().__new__(cls, (r, g, b, a))


class _ColorModule:
    white = Color(1.0, 1.0, 1.0, 1.0)

    @staticmethod
    def rgb32(r, g, b, a=255):
        return Color(r / 255, g / 255, b / 255, a / 255)

    @staticmethod
    def rgba32(r, g, b, a=255):
        return Color(r / 255, g / 255, b / 255, a / 255)

    @staticmethod
    def rgb(r, g, b, a=1.0):
        return Color(r, g, b, a)


color = _ColorModule()


class Mesh:
    def __init__(self, vertices=None, triangles=None, normals=None, mode='triangle', **_):
        self.vertices = list(vertices or [])
        self.triangles = list(triangles or [])
        self.normals = list(normals or [])


def _vec(value, default=0.0):
    if isinstance(value, (int, float)):
        return Vec3(value, value, value)
    if value is None:
        return Vec3(default, default, default)
    return Vec3(*value)


class Entity:
    def __init__(
        self,
        parent=None,
        model=None,
        color=None,
        position=(0, 0, 0),
        scale=1,
        rotation=(0, 0, 0),
        **extra,
    ):
        self.children: list[Entity] = []
        self.parent = None
        self.model = model
        self.color = color
        self.position = position
        self.scale = scale
        self.rotation = rotation
        for key, value in extra.items():
            setattr(self, key, value)
        self.parent = parent
        if parent is not None:
            parent.children.append(self)

    # Vector attributes accept a number or a tuple, like Ursina's.
    position = property(lambda s: s._position, lambda s, v: setattr(s, '_position', _vec(v)))
    scale = property(lambda s: s._scale, lambda s, v: setattr(s, '_scale', _vec(v, 1.0)))
    rotation = property(lambda s: s._rotation, lambda s, v: setattr(s, '_rotation', _vec(v)))

    # Ursina conveniences used by pieces3d.
    @property
    def rotation_y(self):
        return self.rotation[1]

    @rotation_y.setter
    def rotation_y(self, value):
        self.rotation = Vec3(self.rotation[0], value, self.rotation[2])

    @property
    def y(self):
        return self.position[1]

    @y.setter
    def y(self, value):
        self.position = Vec3(self.position[0], value, self.position[2])


def destroy(entity) -> None:
    if entity.parent is not None and entity in entity.parent.children:
        entity.parent.children.remove(entity)


# ----------------------------------------------------------------- baking
def _rotate(v, rot):
    """Ursina rotation (degrees, Z then X then Y) of vector ``v``."""
    x, y, z = v
    rx, ry, rz = (math.radians(a) for a in rot)
    c, s = math.cos(rz), math.sin(rz)
    x, y = x * c + y * s, -x * s + y * c
    c, s = math.cos(rx), math.sin(rx)
    y, z = y * c - z * s, y * s + z * c
    c, s = math.cos(ry), math.sin(ry)
    x, z = x * c + z * s, -x * s + z * c
    return (x, y, z)


def flatten(root: Entity):
    """Yield ``(entity, positions, normals, triangles)`` for every mesh in the
    tree under ``root``, with vertices and normals baked into ``root``'s space
    (``root``'s own transform is included)."""
    chain = []

    def walk(entity):
        chain.append(entity)
        if entity.model is not None:
            mesh = entity.model
            pos, nrm = [], []
            for i, v in enumerate(mesh.vertices):
                p = tuple(v)
                n = tuple(mesh.normals[i]) if i < len(mesh.normals) else (0.0, 1.0, 0.0)
                for ent in reversed(chain):  # innermost transform first
                    sx, sy, sz = ent.scale
                    p = (p[0] * sx, p[1] * sy, p[2] * sz)
                    p = _rotate(p, ent.rotation)
                    p = (p[0] + ent.position[0], p[1] + ent.position[1], p[2] + ent.position[2])
                    # normals: inverse-transpose of the scale, then rotation
                    n = (n[0] / (sx or 1), n[1] / (sy or 1), n[2] / (sz or 1))
                    n = _rotate(n, ent.rotation)
                length = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2) or 1.0
                pos.append(p)
                nrm.append((n[0] / length, n[1] / length, n[2] / length))
            yield entity, pos, nrm, list(mesh.triangles)
        for child in entity.children:
            yield from walk(child)
        chain.pop()

    yield from walk(root)
