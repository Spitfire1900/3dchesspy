"""Custom GLSL shaders for the Promenade / Deep Space 9 look.

Ursina's stock ``lit_with_shadows_shader`` keeps a ``sampler2DShadow`` inside
a uniform struct, which some GL drivers (notably Mesa's software rasteriser)
refuse to compile.  These shaders carry their own light rig as constants, so
they work everywhere, need no shadow map and look identical on every driver:

* ``studio_shader``  - hemispheric burgundy ambient, warm lantern-amber key
  light, a faint Celestial-Temple blue-white fill, a Blinn-Phong highlight, a
  fake environment reflection (amber ceiling lanterns, terracotta floor
  bounce, a wormhole-blue strip) and a warm brass rim light.  Gloss /
  reflectivity / ``metal`` (tints highlights and reflections with the albedo,
  for brass) are per-entity shader inputs.
* ``glass_shader``   - translucent tinted panel whose opacity rises towards
  grazing angles (fresnel).
* ``glow_shader``    - unlit, additively blended, for inlay lines and halos.
"""

from __future__ import annotations

from ursina.shader import Shader
from ursina.vec2 import Vec2
from ursina.vec3 import Vec3

# Light rig, in world space (unit vectors pointing TOWARDS the light).
KEY_DIR = (-0.55, 0.78, -0.30)  # warm lantern light
FILL_DIR = (0.80, 0.35, -0.45)  # faint wormhole-blue spill

_VERTEX = """
#version 140
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelMatrix;
uniform vec2 texture_scale;
uniform vec2 texture_offset;

in vec4 p3d_Vertex;
in vec3 p3d_Normal;
in vec2 p3d_MultiTexCoord0;
in vec4 p3d_Color;

out vec2 uvs;
out vec3 world_normal;
out vec3 world_pos;
out vec4 vertex_color;

void main() {
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
    uvs = p3d_MultiTexCoord0 * texture_scale + texture_offset;
    vec3 wn = mat3(p3d_ModelMatrix) * p3d_Normal;
    world_normal = dot(wn, wn) > 1e-8 ? normalize(wn).xzy : vec3(0.0);  // Panda Z-up -> Y-up
    world_pos = (p3d_ModelMatrix * p3d_Vertex).xyz;
    world_pos = world_pos.xzy;
    vertex_color = p3d_Color;
}
"""

studio_shader = Shader(
    name='studio_shader',
    language=Shader.GLSL,
    vertex=_VERTEX,
    fragment="""
#version 140
uniform sampler2D p3d_Texture0;
uniform vec4 p3d_ColorScale;
uniform vec3 camera_pos;   // Ursina (Y-up) world space, set via set_camera_position()
uniform float gloss;        // Blinn-Phong exponent
uniform float spec_amount;  // strength of the sun highlight
uniform float reflectivity; // strength of the fake environment reflection
uniform float rim_amount;   // cool rim light strength
uniform float emission;     // self-illumination (0..1)
uniform float metal;        // 0 = dielectric, 1 = brass-like tinted highlights
uniform float exposure;     // brightness multiplier
uniform vec3 key_dir;
uniform vec3 fill_dir;

in vec2 uvs;
in vec3 world_normal;
in vec3 world_pos;
in vec4 vertex_color;
out vec4 fragColor;

vec3 environment(vec3 d) {
    // Promenade dome: burgundy haze, amber lantern pools overhead, a warm
    // terracotta floor bounce and one cold wormhole-blue strip.
    float up = clamp(d.y * 0.5 + 0.5, 0.0, 1.0);
    vec3 horizon = vec3(0.30, 0.13, 0.13);
    vec3 zenith = vec3(0.46, 0.27, 0.26);
    vec3 ground = vec3(0.16, 0.07, 0.05);
    vec3 env = mix(ground, horizon, smoothstep(0.0, 0.5, up));
    env = mix(env, zenith, smoothstep(0.5, 1.0, up));
    float box = pow(max(dot(d, normalize(vec3(-0.5, 0.8, -0.3))), 0.0), 18.0);
    float strip = pow(max(dot(d, normalize(vec3(0.7, 0.45, -0.5))), 0.0), 40.0);
    return env + box * vec3(1.3, 0.95, 0.55) + strip * vec3(0.45, 0.65, 1.1);
}

void main() {
    vec4 albedo4 = texture(p3d_Texture0, uvs) * p3d_ColorScale;
    vec3 albedo = albedo4.rgb;
    vec3 n = world_normal;
    if (dot(n, n) < 0.25) {   // primitives without normals: flat-shade from derivatives
        n = normalize(cross(dFdx(world_pos), dFdy(world_pos)));  // winding: flip below if needed
    }
    n = normalize(n);
    vec3 v = normalize(camera_pos - world_pos);
    vec3 k = normalize(key_dir);
    vec3 f = normalize(fill_dir);

    float ndl = max(dot(n, k), 0.0);
    float wrap = clamp(dot(n, k) * 0.5 + 0.5, 0.0, 1.0);   // soft terminator
    float ndf = max(dot(n, f), 0.0);

    vec3 hemi = mix(vec3(0.27, 0.15, 0.13), vec3(0.52, 0.38, 0.36), n.y * 0.5 + 0.5);
    vec3 light = hemi
        + vec3(1.0, 0.84, 0.60) * (ndl * 0.62 + wrap * wrap * 0.14)
        + vec3(0.55, 0.68, 1.0) * ndf * 0.20;
    vec3 col = albedo * light;

    // Sun highlight.
    vec3 h = normalize(k + v);
    float spec = pow(max(dot(n, h), 0.0), gloss) * spec_amount * step(0.0, dot(n, k));
    col += mix(vec3(1.0, 0.90, 0.72), albedo * 1.8, metal) * spec;

    // Fresnel-weighted reflection of the studio dome.
    float fres = pow(1.0 - clamp(dot(n, v), 0.0, 1.0), 3.0);
    vec3 refl = environment(reflect(-v, n));
    col += refl * mix(vec3(1.0), albedo * 1.6, metal)
        * clamp(reflectivity * (0.25 + 0.75 * fres), 0.0, 1.0) * 0.6;

    // Warm brass rim light keeps dark pieces alive against burgundy squares.
    col += vec3(1.0, 0.68, 0.32) * fres * rim_amount * 0.65;

    col = mix(col * exposure, albedo, emission);
    fragColor = vec4(col, albedo4.a);
}
""",
    default_input={
        'texture_scale': Vec2(1, 1),
        'texture_offset': Vec2(0, 0),
        'gloss': 60.0,
        'spec_amount': 0.5,
        'reflectivity': 0.25,
        'rim_amount': 0.45,
        'emission': 0.0,
        'metal': 0.0,
        'exposure': 1.0,
        'key_dir': Vec3(*KEY_DIR),
        'fill_dir': Vec3(*FILL_DIR),
    },
)

glass_shader = Shader(
    name='glass_shader',
    language=Shader.GLSL,
    vertex=_VERTEX,
    fragment="""
#version 140
uniform sampler2D p3d_Texture0;
uniform vec4 p3d_ColorScale;
uniform vec3 camera_pos;   // Ursina (Y-up) world space, set via set_camera_position()
uniform vec3 edge_color;
uniform float edge_power;

in vec2 uvs;
in vec3 world_normal;
in vec3 world_pos;
in vec4 vertex_color;
out vec4 fragColor;

void main() {
    vec3 n = normalize(world_normal);
    vec3 v = normalize(camera_pos - world_pos);
    float fres = pow(1.0 - abs(dot(n, v)), edge_power);
    // Vertical faces catch a soft sheen; the top face stays quiet because the
    // marble squares sit directly on it.
    float lit_side = smoothstep(-0.6, 0.9, n.x * -0.4 + n.z * -0.3 + 0.2);
    float sheen = (1.0 - abs(n.y)) * (0.35 + 0.65 * lit_side);
    vec4 base = p3d_ColorScale;
    vec3 col = base.rgb * (0.55 + 0.45 * sheen) + edge_color * fres * 0.9;
    float a = clamp(base.a + fres * 0.45 + sheen * 0.06, 0.0, 0.85);
    fragColor = vec4(col, a);
}
""",
    default_input={
        'texture_scale': Vec2(1, 1),
        'texture_offset': Vec2(0, 0),
        'edge_color': Vec3(1.0, 0.78, 0.4),
        'edge_power': 2.2,
    },
)

glow_shader = Shader(
    name='glow_shader',
    language=Shader.GLSL,
    vertex="""
#version 140
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform vec2 texture_scale;
uniform vec2 texture_offset;
in vec4 p3d_Vertex;
in vec2 p3d_MultiTexCoord0;
in vec4 p3d_Color;
out vec2 uvs;
out vec4 vertex_color;
void main() {
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
    uvs = p3d_MultiTexCoord0 * texture_scale + texture_offset;
    vertex_color = p3d_Color;
}
""",
    fragment="""
#version 140
uniform sampler2D p3d_Texture0;
uniform vec4 p3d_ColorScale;
in vec2 uvs;
in vec4 vertex_color;
out vec4 fragColor;
void main() {
    vec4 c = texture(p3d_Texture0, uvs) * p3d_ColorScale;
    fragColor = vec4(c.rgb * c.a, c.a);   // premultiplied: pairs with additive blend
}
""",
    default_input={'texture_scale': Vec2(1, 1), 'texture_offset': Vec2(0, 0)},
)


def set_camera_position(position) -> None:
    """Tell the shaders where the camera is (Ursina world space).

    Stored as a scene-wide shader input so every lit entity sees it; the camera
    is fixed, so this is set once after it is placed.
    """
    from ursina import application

    application.base.render.set_shader_input('camera_pos', Vec3(*position))
