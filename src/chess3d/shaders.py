"""Custom GLSL shaders for the Promenade / Deep Space 9 look.

* ``studio_shader``  - physically based lighting in linear space: a GGX
  (Cook-Torrance) highlight under a warm lantern-amber key light that casts
  real soft shadows (see :mod:`chess3d.render`), a cold Celestial-Temple fill,
  a burgundy hemisphere ambient, and an analytic Promenade environment for
  reflections (a ring of horizon lanterns, the amber canopy overhead and the
  blue-white wormhole glow), blurred by roughness.  Per-entity inputs keep
  their old meaning: ``gloss`` (Blinn-Phong style exponent, turned into GGX
  roughness), ``spec_amount``, ``reflectivity``, ``rim_amount``, ``emission``,
  ``metal`` and ``exposure``; new ones add surface detail: ``bump`` (relief
  taken from the texture's luminance), ``hammer`` (procedural hammered
  dimples for brass), ``sss`` (soft translucent wrap for alabaster) and
  ``veining`` (procedural marble veins for untextured stone).
  The output is gamma encoded but may exceed 1.0: the post-processing chain
  blooms and tone maps those highlights; without it they simply clip.
* ``glow_shader``    - unlit, additively blended, for inlay lines and halos.

Scene-wide inputs (``camera_pos``, the shadow map and its matrix, the haze)
live on the scene root: :func:`ensure_scene_inputs` installs neutral values so
the shaders also work in tools and offscreen previews that have no shadows.
Every sampler here is a plain top-level uniform (never inside a struct), so
the shaders compile on Mesa's software rasteriser too.
"""

from __future__ import annotations

import os

from panda3d.core import Mat4, SamplerState
from panda3d.core import Texture as PandaTexture
from ursina.shader import Shader
from ursina.vec2 import Vec2
from ursina.vec3 import Vec3

# Light rig, in world space (unit vectors pointing TOWARDS the light).
KEY_DIR = (-0.42, 0.74, 0.52)  # warm lantern light: high on the left, slightly behind the boards
FILL_DIR = (0.80, 0.35, -0.45)  # faint wormhole-blue spill
TEMPLE_DIR = (0.40, 0.12, 0.91)  # where the Celestial Temple glow hangs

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
out vec3 local_pos;
out vec4 vertex_color;

void main() {
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
    uvs = p3d_MultiTexCoord0 * texture_scale + texture_offset;
    // Ursina runs Panda in its y-up-left coordinate system: world space here
    // is already Ursina's (Y up), the same space as camera_pos.
    vec3 wn = mat3(p3d_ModelMatrix) * p3d_Normal;
    world_normal = dot(wn, wn) > 1e-8 ? normalize(wn) : vec3(0.0);
    vec4 wp = p3d_ModelMatrix * p3d_Vertex;
    world_pos = wp.xyz;
    // Offset from the part's own origin, in world units: procedural detail
    // sticks to a piece while it slides across the board.
    local_pos = wp.xyz - (p3d_ModelMatrix * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
    vertex_color = p3d_Color;
}
"""

_STUDIO_FRAGMENT = """
#version 140
uniform sampler2D p3d_Texture0;
uniform vec4 p3d_ColorScale;
uniform vec3 camera_pos;    // Ursina (Y-up) world space, see set_camera_position()
uniform float gloss;        // Blinn-Phong style exponent -> GGX roughness
uniform float spec_amount;  // strength of the direct highlights
uniform float reflectivity; // strength of the environment reflection
uniform float rim_amount;   // warm rim light strength
uniform float emission;     // self-illumination (0..1)
uniform float metal;        // 0 = dielectric, 1 = metal (tinted reflections, no diffuse)
uniform float exposure;     // brightness multiplier
uniform float bump;         // relief from texture luminance
uniform float hammer;       // hammered-metal dimples
uniform float sss;          // translucent wrap lighting
uniform float veining;      // procedural marble veins
uniform float deck;         // >0: procedural deck plating (seams, brass rings)
uniform float deck_size;    // world size of the deck's 0..1 texture space
uniform vec3 key_dir;
uniform vec3 fill_dir;
// scene-wide
uniform vec3 temple_dir;
uniform sampler2DShadow shadow_map;
uniform mat4 shadow_vp;      // world -> shadow clip space
uniform vec4 shadow_params;  // x on/off, y world units per texel, z blur radius (uv), w bias
uniform vec4 haze;           // rgb colour (linear), a density
uniform float haze_start;

in vec2 uvs;
in vec3 world_normal;
in vec3 world_pos;
in vec3 local_pos;
in vec4 vertex_color;
out vec4 fragColor;

const float PI = 3.14159265;
const vec3 KEY_COL = vec3(1.00, 0.76, 0.50) * 2.6;
const vec3 FILL_COL = vec3(0.42, 0.60, 1.00) * 0.30;
const vec3 RIM_COL = vec3(1.00, 0.58, 0.26);

const vec2 POISSON[16] = vec2[](
    vec2(-0.94201624, -0.39906216), vec2(0.94558609, -0.76890725),
    vec2(-0.09418410, -0.92938870), vec2(0.34495938, 0.29387760),
    vec2(-0.91588581, 0.45771432), vec2(-0.81544232, -0.87912464),
    vec2(-0.38277543, 0.27676845), vec2(0.97484398, 0.75648379),
    vec2(0.44323325, -0.97511554), vec2(0.53742981, -0.47373420),
    vec2(-0.26496911, -0.41893023), vec2(0.79197514, 0.19090188),
    vec2(-0.24188840, 0.99706507), vec2(-0.81409955, 0.91437590),
    vec2(0.19984126, 0.78641367), vec2(0.14383161, -0.14100790));

float ign(vec2 p) {  // interleaved gradient noise
    return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}

float hash3(vec3 p) {
    p = fract(p * 0.3183099 + vec3(0.71, 0.113, 0.419));
    p *= 17.0;
    return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
}

float vnoise(vec3 x) {
    vec3 i = floor(x);
    vec3 f = fract(x);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(mix(hash3(i), hash3(i + vec3(1, 0, 0)), f.x),
                   mix(hash3(i + vec3(0, 1, 0)), hash3(i + vec3(1, 1, 0)), f.x), f.y),
               mix(mix(hash3(i + vec3(0, 0, 1)), hash3(i + vec3(1, 0, 1)), f.x),
                   mix(hash3(i + vec3(0, 1, 1)), hash3(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}

float fbm(vec3 p) {
    float sum = 0.0;
    float amp = 0.5;
    for (int i = 0; i < 4; i++) {
        sum += amp * vnoise(p);
        p = p * 2.07 + vec3(1.7, 9.2, 3.1);
        amp *= 0.5;
    }
    return sum;
}

// The Promenade as seen in a reflection: burgundy haze, a ring of amber
// lanterns along the horizon, the lantern canopy overhead and the cold
// wormhole glow.  ``r`` is perceptual roughness: features widen and dim
// (roughly energy preserving) as it grows.
vec3 environment(vec3 d, float r) {
    float up = d.y;
    vec3 ground = vec3(0.040, 0.016, 0.012);
    vec3 horizon = vec3(0.150, 0.060, 0.052);
    vec3 zenith = vec3(0.420, 0.250, 0.160);   // the lantern-lit vault
    float w = 0.12 + r * 0.6;
    vec3 c = mix(ground, horizon, smoothstep(-w, 0.04, up));
    c = mix(c, zenith, smoothstep(0.10, 0.85, up));

    // Overhead lantern grid: soft pools of amber light across the vault.
    vec2 g = d.xz / max(up, 0.15) * 1.6;
    float pools = pow(0.5 + 0.5 * cos(g.x * 2.2) * cos(g.y * 2.2), mix(7.0, 1.0, r));
    c += vec3(1.5, 0.95, 0.45) * pools * smoothstep(0.25, 0.7, up) * mix(0.75, 0.25, r);

    float az = atan(d.x, d.z);
    // A ring of broad lanterns round the horizon (few and soft, so convex
    // gloss shows lit windows rather than hairline streaks).
    float band = exp(-pow((up - 0.10) / (0.06 + r * 0.30), 2.0));
    float lamps = mix(pow(0.5 + 0.5 * cos(az * 9.0), mix(10.0, 2.0, r)), 0.30, r * r);
    c += vec3(2.0, 1.0, 0.40) * band * lamps / (1.0 + r * 5.0);

    float k = max(dot(d, normalize(key_dir)), 0.0);
    float kexp = mix(60.0, 2.5, r);
    c += vec3(3.0, 2.0, 1.1) * pow(k, kexp) * (kexp + 2.0) / 62.0;

    float t = max(dot(d, normalize(temple_dir)), 0.0);
    float texp = mix(160.0, 3.0, r);
    c += vec3(1.2, 1.6, 3.0) * pow(t, texp) * (texp + 2.0) / 162.0 * 1.4;
    return c * 1.9;
}

// Karis' analytic fit of the split-sum environment BRDF.
vec3 env_brdf(vec3 f0, float rough, float nov) {
    const vec4 c0 = vec4(-1.0, -0.0275, -0.572, 0.022);
    const vec4 c1 = vec4(1.0, 0.0425, 1.04, -0.04);
    vec4 q = rough * c0 + c1;
    float a004 = min(q.x * q.x, exp2(-9.28 * nov)) * q.x + q.y;
    vec2 ab = vec2(-1.04, 1.04) * a004 + q.zw;
    return f0 * ab.x + ab.y;
}

vec3 ggx(vec3 n, vec3 v, vec3 l, float a, vec3 f0) {
    vec3 h = normalize(v + l);
    float noh = max(dot(n, h), 0.0);
    float nol = max(dot(n, l), 0.0);
    float nov = max(dot(n, v), 1e-4);
    float voh = max(dot(v, h), 0.0);
    float a2 = a * a;
    float dd = noh * noh * (a2 - 1.0) + 1.0;
    float D = a2 / (PI * dd * dd);
    float k = a * 0.5;
    float vis = 0.25 / ((nol * (1.0 - k) + k) * (nov * (1.0 - k) + k));
    vec3 F = f0 + (1.0 - f0) * pow(1.0 - voh, 5.0);
    return D * vis * F;
}

// Relief from a height value without tangents (Mikkelsen's surface gradient).
vec3 perturb(vec3 n, vec3 pos, float h, float amount) {
    vec3 dpdx = dFdx(pos);
    vec3 dpdy = dFdy(pos);
    float dhdx = dFdx(h);
    float dhdy = dFdy(h);
    vec3 r1 = cross(dpdy, n);
    vec3 r2 = cross(n, dpdx);
    float det = dot(dpdx, r1);
    vec3 grad = sign(det) * (dhdx * r1 + dhdy * r2);
    return normalize(abs(det) * n - amount * grad);
}

float shadow_factor(vec3 n, float ndl) {
    if (shadow_params.x < 0.5) {
        return 1.0;
    }
    float texel = shadow_params.y;
    vec3 p = world_pos + n * texel * (1.2 + 2.5 * (1.0 - clamp(ndl, 0.0, 1.0)));
    vec4 sc = shadow_vp * vec4(p, 1.0);
    vec3 s = sc.xyz / sc.w * 0.5 + 0.5;
    if (s.x <= 0.0 || s.y <= 0.0 || s.x >= 1.0 || s.y >= 1.0 || s.z >= 1.0) {
        return 1.0;
    }
    float ang = 6.2831853 * ign(gl_FragCoord.xy);
    float ca = cos(ang);
    float sa = sin(ang);
    mat2 rot = mat2(ca, sa, -sa, ca);
    float ref = s.z - shadow_params.w;
    float sum = 0.0;
    for (int i = 0; i < 16; i++) {
        sum += texture(shadow_map, vec3(s.xy + rot * POISSON[i] * shadow_params.z, ref));
    }
    return sum / 16.0;
}

void main() {
    vec4 tex = texture(p3d_Texture0, uvs);
    vec4 albedo4 = tex * p3d_ColorScale;
    vec3 base = albedo4.rgb;

    vec3 n = world_normal;
    if (dot(n, n) < 0.25) {   // primitives without normals: flat-shade from derivatives
        n = normalize(cross(dFdx(world_pos), dFdy(world_pos)));
    }
    n = normalize(n);
    vec3 v = normalize(camera_pos - world_pos);
    if (dot(n, v) < 0.0 && world_normal == vec3(0.0)) {
        n = -n;
    }
    vec3 geo_n = n;

    float alpha = clamp(sqrt(2.0 / (gloss + 2.0)), 0.035, 1.0);  // GGX alpha

    if (veining > 0.0) {
        vec3 q = local_pos * 3.2;
        float f = fbm(q + vec3(0.0, fbm(q * 0.7) * 2.5, 0.0));
        float vein = 1.0 - smoothstep(0.0, 0.07, abs(sin((q.y + f * 3.0) * 3.1)));
        float cloud = fbm(q * 2.3);
        base *= mix(1.0, 0.86 + 0.22 * cloud, veining);
        base = mix(base, base * vec3(0.72, 0.60, 0.50), vein * veining * 0.55);
        alpha = mix(alpha, alpha * 1.25, cloud * veining);
    }
    if (hammer > 0.0) {
        // Fade the dimples out once they shrink below a couple of pixels.
        const float freq = 16.0;
        float footprint = length(fwidth(local_pos)) * freq;
        float fade = 1.0 - smoothstep(0.25, 0.7, footprint);
        vec3 q = local_pos * freq;
        float e = 0.2;
        float h0 = vnoise(q);
        vec3 g = vec3(vnoise(q + vec3(e, 0.0, 0.0)) - h0,
                      vnoise(q + vec3(0.0, e, 0.0)) - h0,
                      vnoise(q + vec3(0.0, 0.0, e)) - h0) / e;
        g -= n * dot(g, n);
        n = normalize(n - g * hammer * fade);
        alpha *= mix(1.0, 0.8 + 0.45 * vnoise(q * 0.37 + 4.0), fade);
    }
    float metal_k = metal;
    float bump_k = bump;
    float height = dot(tex.rgb, vec3(0.30, 0.59, 0.11));
    if (deck > 0.5) {
        // Station deck plating: grooved seams between plates, a slight tone
        // per plate, and raised brass inlay rings that gleam like the rails.
        vec2 p = (uvs - 0.5) * deck_size;
        float px = max(length(fwidth(p)), 1e-4);
        vec2 cell = p / 3.75;
        vec2 ds = (0.5 - abs(fract(cell) - 0.5)) * 3.75;
        // Lines never get thinner than ~1.5 px; contrast fades instead (no crawl).
        float sw = max(0.025, px * 0.8);
        float seam = (1.0 - smoothstep(sw, sw + px * 1.5, min(ds.x, ds.y))) * (0.025 / sw);
        float plate = hash3(vec3(floor(cell), 7.0));
        float grain = fbm(vec3(p * vec2(9.0, 1.2), 0.0));
        base *= (0.90 + 0.18 * plate) * (0.93 + 0.14 * grain) * (1.0 - 0.55 * seam);
        float r = length(p);
        float ring = 0.0;
        for (int k = 0; k < 3; k++) {
            float radius = k == 0 ? 8.8 : (k == 1 ? 9.25 : 19.3);
            float hw = k == 1 ? 0.05 : (k == 0 ? 0.07 : 0.09);
            float w = max(hw, px * 0.8);
            ring = max(ring, (1.0 - smoothstep(w, w + px * 1.5, abs(r - radius))) * (hw / w));
        }
        base = mix(base, vec3(0.78, 0.56, 0.27), ring);
        metal_k = max(metal_k, ring);
        alpha = mix(alpha * (0.85 + 0.3 * grain), 0.16, ring);
        height = ring * 0.6 - seam * 0.8;
        bump_k *= 1.0 - smoothstep(0.015, 0.05, px);  // relief only where it resolves
    }
    if (bump_k > 0.0) {
        n = perturb(n, world_pos, height, bump_k);
    }
    // Specular anti-aliasing: widen the lobe where normals change fast.
    vec3 dndx = dFdx(n);
    vec3 dndy = dFdy(n);
    float variance = 0.5 * (dot(dndx, dndx) + dot(dndy, dndy));
    alpha = sqrt(clamp(alpha * alpha + min(variance * 0.25, 0.03), 0.0, 1.0));
    float perceptual = sqrt(alpha);

    vec3 alb = pow(base, vec3(2.2));
    vec3 f0 = mix(vec3(0.04), alb, metal_k);
    vec3 diff = alb * (1.0 - metal_k);
    float nov = max(dot(n, v), 1e-4);

    vec3 k = normalize(key_dir);
    vec3 f = normalize(fill_dir);
    float ndl_raw = dot(n, k);
    float ndl = max(ndl_raw, 0.0);
    float shadow = shadow_factor(geo_n, dot(geo_n, k));

    // Ambient: burgundy deck below, warm haze above.
    vec3 amb = mix(vec3(0.050, 0.020, 0.017), vec3(0.150, 0.092, 0.078), n.y * 0.5 + 0.5);
    vec3 col = diff * amb;

    // Key light, with a soft translucent wrap (alabaster lets light bleed
    // past the terminator, warmed as it travels through the stone).
    float wrapd = max((ndl_raw + sss) / (1.0 + sss), 0.0) / (1.0 + sss);
    vec3 scatter = vec3(1.0, 0.62, 0.42) * max(wrapd - ndl, 0.0);
    col += diff * (ndl * shadow + scatter * (0.35 + 0.65 * shadow)) * KEY_COL;
    col += diff * max(dot(n, f), 0.0) * FILL_COL;

    col += ggx(n, v, k, alpha, f0) * ndl * shadow * spec_amount * KEY_COL;
    col += ggx(n, v, f, alpha, f0) * max(dot(n, f), 0.0) * spec_amount * FILL_COL;

    vec3 r = reflect(-v, n);
    float horizon = clamp(1.0 + 1.3 * dot(r, geo_n), 0.0, 1.0);
    vec3 refl = environment(r, perceptual) * env_brdf(f0, perceptual, nov) * horizon * horizon;
    col += refl * reflectivity * 2.4 * (0.55 + 0.45 * shadow);

    // Warm rim from the lanterns behind, strongest on the side away from the key.
    float fres = pow(1.0 - nov, 4.0);
    float away = clamp(-ndl_raw * 0.5 + 0.5, 0.0, 1.0);
    col += RIM_COL * fres * rim_amount * 0.32 * (0.35 + 0.65 * away);

    col *= exposure;
    col = mix(col, alb * 2.8, emission);

    float dist = length(camera_pos - world_pos);
    float fog = (1.0 - exp(-max(dist - haze_start, 0.0) * haze.a)) * 0.85;
    col = mix(col, haze.rgb, fog);

    fragColor = vec4(pow(max(col, vec3(0.0)), vec3(1.0 / 2.2)), albedo4.a);
    //DEBUG_VIEW
}
"""

_DEBUG_VIEWS = {  # CHESS3D_DEBUG_VIEW=<name>: show one term of the lighting
    'normal': 'fragColor = vec4(n * 0.5 + 0.5, 1.0);',
    'shadow': 'fragColor = vec4(vec3(shadow), 1.0);',
    'light': 'fragColor = vec4(vec3(ndl), 1.0);',
}
_view = os.environ.get('CHESS3D_DEBUG_VIEW', '')
if _view in _DEBUG_VIEWS:
    _STUDIO_FRAGMENT = _STUDIO_FRAGMENT.replace('//DEBUG_VIEW', _DEBUG_VIEWS[_view])

studio_shader = Shader(
    name='studio_shader',
    language=Shader.GLSL,
    vertex=_VERTEX,
    fragment=_STUDIO_FRAGMENT,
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
        'bump': 0.0,
        'hammer': 0.0,
        'sss': 0.0,
        'veining': 0.0,
        'deck': 0.0,
        'deck_size': 60.0,
        'key_dir': Vec3(*KEY_DIR),
        'fill_dir': Vec3(*FILL_DIR),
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


_NO_SHADOW: PandaTexture | None = None


def _no_shadow_texture() -> PandaTexture:
    """1x1 depth texture at the far plane: every comparison passes (fully lit)."""
    global _NO_SHADOW
    if _NO_SHADOW is None:
        tex = PandaTexture('no-shadow')
        tex.setup_2d_texture(1, 1, PandaTexture.T_float, PandaTexture.F_depth_component32)
        tex.set_ram_image(b'\x00\x00\x80\x3f')  # 1.0f
        tex.set_minfilter(SamplerState.FT_shadow)
        tex.set_magfilter(SamplerState.FT_shadow)
        _NO_SHADOW = tex
    return _NO_SHADOW


SCENE_DEFAULTS = {
    'temple_dir': Vec3(*TEMPLE_DIR),
    'shadow_vp': Mat4.ident_mat(),
    'shadow_params': (0.0, 0.01, 0.0, 0.0),
    'haze': (0.10, 0.035, 0.040, 0.0),
    'haze_start': 40.0,
}


def ensure_scene_inputs(node) -> None:
    """Give ``node`` (a scene root) neutral values for every scene-wide input.

    Inputs already present are left alone, so a shadow rig installed earlier
    keeps its map.
    """
    if node.get_python_tag('studio_scene_inputs'):
        return
    node.set_python_tag('studio_scene_inputs', True)
    node.set_shader_input('shadow_map', _no_shadow_texture())
    for name, value in SCENE_DEFAULTS.items():
        node.set_shader_input(name, value)
    node.set_shader_input('camera_pos', Vec3(0, 0, 0))


def set_camera_position(position) -> None:
    """Tell the shaders where the camera is (Ursina world space).

    Stored as a scene-wide shader input so every lit entity sees it; the
    camera only moves on orbit/zoom, which calls this again.
    """
    from ursina import application

    render = application.base.render
    ensure_scene_inputs(render)
    render.set_shader_input('camera_pos', Vec3(*position))
