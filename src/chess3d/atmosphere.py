"""Atmosphere: dust motes drifting through the lantern light.

One static mesh of camera-facing quads; the vertex shader drifts, sways and
twinkles every mote from the frame time, so the effect costs no Python per
frame.  Additively blended, never writes depth, casts no shadow.
"""

from __future__ import annotations

import random

from panda3d.core import (
    ColorBlendAttrib,
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    NodePath,
    OmniBoundingVolume,
)
from panda3d.core import Shader as PandaShader
from ursina import Entity

from chess3d import render

_VERTEX = """
#version 140
uniform mat4 p3d_ModelViewMatrix;
uniform mat4 p3d_ProjectionMatrix;
uniform float osg_FrameTime;
uniform vec3 extent;
in vec4 p3d_Vertex;      // mote home position
in vec4 p3d_Color;       // r, g, b: random seeds; a: size
in vec2 p3d_MultiTexCoord0;  // quad corner, -1..1
out vec2 corner;
out float twinkle;
void main() {
    vec3 seed = p3d_Color.rgb;
    float t = osg_FrameTime;
    vec3 p = p3d_Vertex.xyz;
    // Slow rising drift (wrapped inside the volume) plus a lazy sway.
    p.y = mod(p.y - extent.y * 0.5 + t * (0.05 + 0.08 * seed.x), extent.y) - extent.y * 0.5;
    p.x += sin(t * (0.21 + 0.2 * seed.y) + seed.z * 40.0) * 0.45;
    p.z += cos(t * (0.17 + 0.2 * seed.z) + seed.x * 40.0) * 0.45;
    vec4 view = p3d_ModelViewMatrix * vec4(p, 1.0);
    float size = p3d_Color.a * 0.07;
    view.xy += p3d_MultiTexCoord0 * size;
    gl_Position = p3d_ProjectionMatrix * view;
    corner = p3d_MultiTexCoord0;
    float edge = 1.0 - smoothstep(0.35, 0.5, abs(p.y / extent.y));  // fade at the wrap
    twinkle = (0.55 + 0.45 * sin(t * (1.3 + 2.0 * seed.y) + seed.x * 60.0)) * edge;
}
"""

_FRAGMENT = """
#version 140
uniform vec4 mote_color;
in vec2 corner;
in float twinkle;
out vec4 o;
void main() {
    float r = dot(corner, corner);
    float a = exp(-r * 4.0) * twinkle;
    o = vec4(mote_color.rgb * a * mote_color.a, 0.0);
}
"""

_SHADER = PandaShader.make(PandaShader.SL_GLSL, vertex=_VERTEX, fragment=_FRAGMENT)


def dust(center, extent, count=420, seed=7, tint=(1.0, 0.72, 0.42, 0.9), parent=None) -> Entity:
    """A drifting cloud of ``count`` motes filling ``extent`` (x, y, z) round ``center``
    (in ``parent``'s space: parent it to a mode's boards so it hides and dies with them)."""
    rng = random.Random(seed)
    vdata = GeomVertexData('dust', GeomVertexFormat.get_v3c4t2(), Geom.UH_static)
    vdata.set_num_rows(count * 4)
    vw = GeomVertexWriter(vdata, 'vertex')
    cw = GeomVertexWriter(vdata, 'color')
    tw = GeomVertexWriter(vdata, 'texcoord')
    tris = GeomTriangles(Geom.UH_static)
    ex, ey, ez = extent
    for i in range(count):
        pos = (rng.uniform(-ex, ex) / 2, rng.uniform(-ey, ey) / 2, rng.uniform(-ez, ez) / 2)
        seeds = (rng.random(), rng.random(), rng.random(), rng.uniform(0.35, 1.0) ** 2)
        for cx, cy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            vw.add_data3(*pos)
            cw.add_data4(*seeds)
            tw.add_data2(cx, cy)
        base = i * 4
        tris.add_vertices(base, base + 1, base + 2)
        tris.add_vertices(base, base + 2, base + 3)
    geom = Geom(vdata)
    geom.add_primitive(tris)
    node = GeomNode('dust')
    node.add_geom(geom)
    model = NodePath(node)

    cloud = Entity(model=model, position=center)
    if parent is not None:
        cloud.parent = parent
    cloud.set_shader(_SHADER, 10)
    cloud.set_shader_input('extent', tuple(float(v) for v in extent))
    cloud.set_shader_input('mote_color', tint)
    blend = ColorBlendAttrib.make(
        ColorBlendAttrib.M_add, ColorBlendAttrib.O_one, ColorBlendAttrib.O_one
    )
    cloud.set_attrib(blend)
    cloud.set_two_sided(True)
    cloud.set_depth_write(False)
    cloud.set_bin('fixed', 40)
    model.node().set_final(True)
    model.node().set_bounds(OmniBoundingVolume())  # the shader moves motes past any bounds
    render.no_shadow(cloud)
    cloud.ignore = True
    cloud.enabled = render.effects_enabled()
    _clouds.append(cloud)
    return cloud


_clouds: list = []


def set_visible(value: bool) -> None:
    """Show or hide every live dust cloud (the Lighting effects setting)."""
    _clouds[:] = [cloud for cloud in _clouds if cloud]
    for cloud in _clouds:
        cloud.enabled = value


def dust_around(node, margin=(3.0, 2.5, 3.0), density: float = 0.28) -> Entity | None:
    """A dust cloud filling ``node``'s bounds (an Entity, e.g. the boards) plus a margin."""
    bounds = node.get_tight_bounds(node)
    if not bounds:
        return None
    lo, hi = bounds
    extent = tuple(hi[i] - lo[i] + 2 * margin[i] for i in range(3))
    centre = tuple((hi[i] + lo[i]) / 2 for i in range(3))
    count = int(min(900, max(150, extent[0] * extent[1] * extent[2] * density / 10)))
    return dust(centre, extent, count, parent=node)
