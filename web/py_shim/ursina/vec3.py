"""Minimal Vec3 (the arithmetic ``pieces3d`` uses)."""

from __future__ import annotations

import math


class Vec3(tuple):
    def __new__(cls, x=0.0, y=0.0, z=0.0):
        return super().__new__(cls, (float(x), float(y), float(z)))

    x = property(lambda s: s[0])
    y = property(lambda s: s[1])
    z = property(lambda s: s[2])

    def __add__(self, o):
        return Vec3(self[0] + o[0], self[1] + o[1], self[2] + o[2])

    def __sub__(self, o):
        return Vec3(self[0] - o[0], self[1] - o[1], self[2] - o[2])

    def __mul__(self, k):
        if isinstance(k, (int, float)):
            return Vec3(self[0] * k, self[1] * k, self[2] * k)
        return Vec3(self[0] * k[0], self[1] * k[1], self[2] * k[2])

    __rmul__ = __mul__

    def __neg__(self):
        return Vec3(-self[0], -self[1], -self[2])

    def cross(self, o):
        return Vec3(
            self[1] * o[2] - self[2] * o[1],
            self[2] * o[0] - self[0] * o[2],
            self[0] * o[1] - self[1] * o[0],
        )

    def length(self):
        return math.sqrt(self[0] ** 2 + self[1] ** 2 + self[2] ** 2)

    def normalized(self):
        n = self.length()
        return Vec3(self[0] / n, self[1] / n, self[2] / n) if n else Vec3(0, 0, 0)
