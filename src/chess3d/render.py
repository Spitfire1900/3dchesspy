"""Render pipeline: anti-aliasing, real-time soft shadows and HDR post-processing.

``configure()`` runs before the window opens (multisampling, mipmapped and
anisotropic textures); ``install()`` runs once after it, and builds:

* :class:`ShadowRig` - an orthographic depth camera along the key light that
  renders every shadow caster into a 4096x4096 depth map.  The studio shader
  samples it with hardware depth comparison and a rotated Poisson PCF kernel,
  so pieces cast soft shadows on their board, boards shadow the boards and
  deck below, and pieces shadow each other.  :func:`fit_shadows` aims the
  light at a mode's boards after they are built.
* :class:`PostFX` - the 3D scene renders into a 4x multisampled half-float
  buffer; a chain of passes adds screen-space ambient occlusion (from depth,
  bilaterally blurred), a dual-filter bloom (threshold, four downsamples, three
  upsamples) and a composite that applies a filmic highlight shoulder, a warm
  grade, a vignette and dithering.  The HUD draws on top, untouched.

``CHESS3D_GRAPHICS=low`` (or a driver that refuses the buffers) falls back to
the plain forward render with no shadows; the shaders stay valid either way.
"""

from __future__ import annotations

import os
import sys
from math import radians, tan

from direct.filter.FilterManager import FilterManager
from panda3d.core import (
    BitMask32,
    ColorWriteAttrib,
    CullFaceAttrib,
    FrameBufferProperties,
    GraphicsOutput,
    GraphicsPipe,
    LVecBase4f,
    NodePath,
    OrthographicLens,
    Point2,
    Point3,
    SamplerState,
    TransparencyAttrib,
    Vec3,
    WindowProperties,
    loadPrcFileData,
)
from panda3d.core import Camera as PandaCamera
from panda3d.core import Shader as PandaShader
from panda3d.core import Texture as PandaTexture

from chess3d.shaders import KEY_DIR, ensure_scene_inputs

SHADOW_MASK = BitMask32.bit(23)  # cameras with this bit render shadow casters
SHADOW_SIZE = 4096
SHADOW_SOFTNESS = 0.045  # penumbra radius in world units
MSAA = 4

_state: dict = {'shadows': None, 'post': None, 'configured': False, 'effects': True}


def graphics_level(env: dict | None = None) -> str:
    env = os.environ if env is None else env
    value = env.get('CHESS3D_GRAPHICS', '').strip().lower()
    return 'low' if value in ('low', 'off', '0', 'basic') else 'high'


def configure() -> None:
    """Window and texture quality settings; call before the window opens."""
    if _state['configured']:
        return
    _state['configured'] = True
    loadPrcFileData('', 'framebuffer-multisample 1')
    loadPrcFileData('', f'multisamples {MSAA}')
    loadPrcFileData('', 'texture-anisotropic-degree 8')
    from ursina import Entity, Texture
    from ursina.shaders.unlit_shader import unlit_shader

    Texture.default_filtering = 'mipmap'  # ursina's default is nearest-neighbour
    # Ursina's default fog shader re-sends the camera position to every entity
    # each frame from Python; nothing here uses fog.
    Entity.default_shader = unlit_shader


def skip_static_updates() -> None:
    """Let ursina's per-frame loop skip entities that have nothing to run.

    Ursina walks every entity each frame (checking its ancestors are enabled)
    just to look for ``update`` methods and shader inputs to refresh; the
    boards, pieces and HUD have hundreds that need neither.  ``ignore`` only
    skips that loop and key dispatch: mouse picking still sees them.
    """
    from ursina import scene

    for entity in scene.entities:
        if entity.ignore or not entity:
            continue
        if callable(getattr(entity, 'update', None)) or callable(getattr(entity, 'input', None)):
            continue
        if getattr(entity, 'scripts', None):
            continue
        shader = entity.shader
        if shader is not None and getattr(shader, 'continuous_input', None):
            continue
        entity.ignore = True


def no_shadow(node) -> None:
    """Keep ``node`` (and its children) out of the shadow map: glows, decals, sky."""
    node.hide(SHADOW_MASK)


# ---------------------------------------------------------------- shadows
_DEPTH_SHADER = PandaShader.make(
    PandaShader.SL_GLSL,
    vertex="""
#version 140
uniform mat4 p3d_ModelViewProjectionMatrix;
in vec4 p3d_Vertex;
void main() { gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex; }
""",
    fragment="""
#version 140
out vec4 o;
void main() { o = vec4(1.0); }
""",
)


class ShadowRig:
    """Key-light depth map for one scene root (``render`` or a preview graph)."""

    def __init__(self, root: NodePath, size: int = SHADOW_SIZE, name: str = 'key') -> None:
        from ursina import application

        base = application.base
        self.root = root
        self.size = size
        self.texel = 0.01
        self.tex = PandaTexture(f'{name}-shadow')
        self.tex.set_minfilter(SamplerState.FT_shadow)
        self.tex.set_magfilter(SamplerState.FT_shadow)
        self.tex.set_wrap_u(SamplerState.WM_border_color)
        self.tex.set_wrap_v(SamplerState.WM_border_color)
        self.tex.set_border_color(LVecBase4f(1, 1, 1, 1))

        fb = FrameBufferProperties()
        fb.set_rgb_color(False)
        fb.set_rgba_bits(0, 0, 0, 0)
        fb.set_depth_bits(24)
        self.buf = base.graphics_engine.make_output(
            base.pipe,
            f'{name}-shadow-buffer',
            -2000,  # before the scene buffer (FilterManager stages start at -1000)
            fb,
            WindowProperties.size(size, size),
            GraphicsPipe.BF_refuse_window,
            base.win.get_gsg(),
            base.win,
        )
        if self.buf is None:
            raise RuntimeError('shadow buffer refused by the driver')
        self.buf.add_render_texture(
            self.tex, GraphicsOutput.RTM_bind_or_copy, GraphicsOutput.RTP_depth
        )
        self.buf.set_clear_depth_active(True)
        self.buf.set_clear_depth(1.0)

        self.lens = OrthographicLens()
        cam = PandaCamera(f'{name}-shadow-cam', self.lens)
        cam.set_camera_mask(SHADOW_MASK)
        cam.set_scene(root)
        state = NodePath('shadow-state')
        state.set_shader(_DEPTH_SHADER, 1000)
        state.set_attrib(ColorWriteAttrib.make(ColorWriteAttrib.C_off), 1000)
        state.set_attrib(CullFaceAttrib.make(CullFaceAttrib.M_cull_none), 1000)
        state.set_attrib(TransparencyAttrib.make(TransparencyAttrib.M_none), 1000)
        state.set_depth_write(True, 1000)
        state.set_depth_test(True, 1000)
        cam.set_initial_state(state.get_state())
        self.cam_np = root.attach_new_node(cam)
        region = self.buf.make_display_region()
        region.set_camera(self.cam_np)

        ensure_scene_inputs(root)
        root.set_shader_input('shadow_map', self.tex)
        self.enabled = True

    def light_dir(self) -> Vec3:
        """Towards the key light (Ursina runs Panda Y-up, so world axes match)."""
        d = Vec3(*KEY_DIR)
        d.normalize()
        return d

    def fit(self, casters: NodePath, floor_y: float | None = None) -> None:
        """Aim the light so its map covers ``casters`` and the deck beneath them."""
        bounds = casters.get_tight_bounds(self.root)
        if not bounds:
            return
        lo, hi = bounds
        centre = (lo + hi) * 0.5
        d = self.light_dir()
        reach = (hi - lo).length() + 10.0
        self.cam_np.set_pos(self.root, centre + d * reach)
        self.cam_np.look_at(self.root, centre, Vec3(0, 1, 0) if abs(d.y) < 0.95 else Vec3(0, 0, 1))

        corners = [
            Point3(x, y, z) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)
        ]
        # Light space (y-up-left): x right, y up, z along the light's view.
        local = [self.cam_np.get_relative_point(self.root, p) for p in corners]
        depths = [p.z for p in local]
        if floor_y is not None and d.y > 0.05:
            for p in corners:  # the same corners slid down the light onto the deck
                t = (p.y - floor_y) / d.y
                depths.append(self.cam_np.get_relative_point(self.root, p - d * t).z)
        margin = 0.6
        min_x = min(p.x for p in local) - margin
        max_x = max(p.x for p in local) + margin
        min_y = min(p.y for p in local) - margin
        max_y = max(p.y for p in local) + margin
        width, height = max_x - min_x, max_y - min_y
        self.lens.set_film_size(width, height)
        self.lens.set_film_offset((max_x + min_x) / 2, (max_y + min_y) / 2)
        self.lens.set_near_far(min(depths) - 2.0, max(depths) + 2.0)
        self.texel = max(width, height) / self.size
        self._publish()

    def _publish(self) -> None:
        view = self.root.get_transform(self.cam_np).get_mat()  # root space -> light space
        vp = view * self.lens.get_projection_mat()
        self.root.set_shader_input('shadow_vp', vp)
        span = max(self.lens.get_film_size())
        blur = SHADOW_SOFTNESS / span if span else 0.0
        depth_range = self.lens.get_far() - self.lens.get_near()
        bias = (self.texel * 1.5) / depth_range if depth_range else 0.0
        self.root.set_shader_input(
            'shadow_params', (1.0 if self.enabled else 0.0, self.texel, blur, bias)
        )

    def set_enabled(self, value: bool) -> None:
        self.enabled = bool(value)
        self.buf.set_active(self.enabled)
        self._publish()

    def destroy(self) -> None:
        from ursina import application

        try:
            application.base.graphics_engine.remove_window(self.buf)
        except Exception:  # noqa: BLE001
            pass
        self.cam_np.remove_node()


# ------------------------------------------------------------ post-process
_QUAD_VERTEX = """
#version 140
uniform mat4 p3d_ModelViewProjectionMatrix;
in vec4 p3d_Vertex;
in vec2 p3d_MultiTexCoord0;
out vec2 uv;
void main() {
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
    uv = p3d_MultiTexCoord0;
}
"""

_PREFILTER = """
#version 140
uniform sampler2D src;
uniform vec4 bloom_params;   // x threshold, y knee, z clamp
in vec2 uv;
out vec4 o;
vec3 pick(vec2 p) {
    vec3 c = texture(src, p).rgb;
    float b = max(c.r, max(c.g, c.b));
    float soft = clamp(b - bloom_params.x + bloom_params.y, 0.0, 2.0 * bloom_params.y);
    soft = soft * soft / (4.0 * bloom_params.y + 1e-4);
    float w = max(soft, b - bloom_params.x) / max(b, 1e-4);
    return min(c * w, vec3(bloom_params.z));
}
void main() {
    vec2 t = 1.0 / vec2(textureSize(src, 0));
    vec3 c = pick(uv) * 4.0;
    c += pick(uv + vec2(-t.x, -t.y));
    c += pick(uv + vec2(t.x, -t.y));
    c += pick(uv + vec2(-t.x, t.y));
    c += pick(uv + vec2(t.x, t.y));
    o = vec4(c / 8.0, 1.0);
}
"""

_DOWNSAMPLE = """
#version 140
uniform sampler2D src;
in vec2 uv;
out vec4 o;
void main() {
    vec2 t = 1.0 / vec2(textureSize(src, 0));
    vec3 c = texture(src, uv).rgb * 4.0;
    c += texture(src, uv + vec2(-t.x, -t.y)).rgb;
    c += texture(src, uv + vec2(t.x, -t.y)).rgb;
    c += texture(src, uv + vec2(-t.x, t.y)).rgb;
    c += texture(src, uv + vec2(t.x, t.y)).rgb;
    o = vec4(c / 8.0, 1.0);
}
"""

_UPSAMPLE = """
#version 140
uniform sampler2D src;    // the smaller level, upsampled with a tent
uniform sampler2D base;   // this level's downsample, added back
in vec2 uv;
out vec4 o;
void main() {
    vec2 t = 1.0 / vec2(textureSize(src, 0));
    vec3 c = texture(src, uv + vec2(-t.x * 2.0, 0.0)).rgb;
    c += texture(src, uv + vec2(-t.x, t.y)).rgb * 2.0;
    c += texture(src, uv + vec2(0.0, t.y * 2.0)).rgb;
    c += texture(src, uv + vec2(t.x, t.y)).rgb * 2.0;
    c += texture(src, uv + vec2(t.x * 2.0, 0.0)).rgb;
    c += texture(src, uv + vec2(t.x, -t.y)).rgb * 2.0;
    c += texture(src, uv + vec2(0.0, -t.y * 2.0)).rgb;
    c += texture(src, uv + vec2(-t.x, -t.y)).rgb * 2.0;
    o = vec4(c / 12.0 + texture(base, uv).rgb, 1.0);
}
"""

_SSAO = """
#version 140
uniform sampler2D depth_tex;
uniform vec4 proj;      // x near, y far, z tan(half hfov), w tan(half vfov)
uniform vec4 ao_params; // x radius (world), y strength, z bias, w max distance
in vec2 uv;
out vec4 o;

float ign(vec2 p) {
    return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}

float linear_depth(float d) {
    return proj.x * proj.y / (proj.y - d * (proj.y - proj.x));
}
vec3 view_pos(vec2 p) {
    float z = linear_depth(texture(depth_tex, p).r);
    return vec3((p * 2.0 - 1.0) * proj.zw * z, -z);
}

void main() {
    float d = texture(depth_tex, uv).r;
    if (d >= 0.99999) { o = vec4(1.0); return; }
    vec3 p = view_pos(uv);
    if (-p.z > ao_params.w) { o = vec4(1.0); return; }
    vec2 t = 1.0 / vec2(textureSize(depth_tex, 0));
    vec3 px = view_pos(uv + vec2(t.x, 0.0));
    vec3 nx = view_pos(uv - vec2(t.x, 0.0));
    vec3 py = view_pos(uv + vec2(0.0, t.y));
    vec3 ny = view_pos(uv - vec2(0.0, t.y));
    vec3 dx = abs(px.z - p.z) < abs(p.z - nx.z) ? px - p : p - nx;
    vec3 dy = abs(py.z - p.z) < abs(p.z - ny.z) ? py - p : p - ny;
    vec3 n = normalize(cross(dx, dy));
    if (dot(n, p) > 0.0) n = -n;

    float ang = 6.2831853 * ign(gl_FragCoord.xy);
    vec3 rnd = vec3(cos(ang), sin(ang), 0.0);
    vec3 tang = normalize(rnd - n * dot(rnd, n));
    vec3 bit = cross(n, tang);
    mat3 tbn = mat3(tang, bit, n);

    float occ = 0.0;
    const int N = 14;
    for (int i = 0; i < N; i++) {
        float fi = float(i);
        float r = (fi + 0.5) / float(N);
        float a = fi * 2.39996323;  // golden angle spiral over the hemisphere
        float z = sqrt(1.0 - r);
        vec3 k = vec3(cos(a) * sqrt(r), sin(a) * sqrt(r), z);
        float scale = mix(0.15, 1.0, r * r);
        vec3 s = p + tbn * k * ao_params.x * scale;
        vec2 suv = (s.xy / -s.z) / proj.zw * 0.5 + 0.5;
        if (suv.x < 0.0 || suv.y < 0.0 || suv.x > 1.0 || suv.y > 1.0) continue;
        float sz = view_pos(suv).z;
        float range = smoothstep(0.0, 1.0, ao_params.x / max(abs(p.z - sz), 1e-4));
        occ += (sz >= s.z + ao_params.z ? 1.0 : 0.0) * range;
    }
    float ao = 1.0 - occ / float(N) * ao_params.y;
    o = vec4(clamp(ao, 0.0, 1.0), -p.z, 0.0, 1.0);
}
"""

_AO_BLUR = """
#version 140
uniform sampler2D src;   // r = ao, g = linear depth
uniform vec2 dir;
in vec2 uv;
out vec4 o;
void main() {
    vec2 t = dir / vec2(textureSize(src, 0));
    vec2 c = texture(src, uv).rg;
    float sum = c.r;
    float wsum = 1.0;
    for (int i = -4; i <= 4; i++) {
        if (i == 0) continue;
        vec2 s = texture(src, uv + t * float(i)).rg;
        float w = exp(-float(i * i) / 12.0) * exp(-abs(s.g - c.g) * 6.0 / max(c.g * 0.05, 0.02));
        sum += s.r * w;
        wsum += w;
    }
    o = vec4(sum / wsum, c.g, 0.0, 1.0);
}
"""

_RAYS = """
#version 140
uniform sampler2D scene_tex;
uniform sampler2D depth_tex;
uniform vec4 rays_params;  // xy light position (uv), z strength (0 = off), w decay
in vec2 uv;
out vec4 o;

float ign(vec2 p) {
    return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}

void main() {
    if (rays_params.z <= 0.0) { o = vec4(0.0); return; }
    // March towards the light; only open sky (nothing in front of the glow)
    // lets light through, so the boards cut dark shafts into the rays.
    const int N = 36;
    vec2 delta = (uv - rays_params.xy) * (0.9 / float(N));
    vec2 p = uv - delta * ign(gl_FragCoord.xy);
    float w = 1.0;
    vec3 acc = vec3(0.0);
    for (int i = 0; i < N; i++) {
        p -= delta;
        float sky = step(0.99999, texture(depth_tex, p).r);
        vec3 c = texture(scene_tex, p).rgb;
        float b = max(max(c.r, max(c.g, c.b)) - 0.3, 0.0);
        acc += c * b * sky * w;
        w *= rays_params.w;
    }
    o = vec4(acc * (rays_params.z / float(N)), 1.0);
}
"""

_COMPOSITE = """
#version 140
uniform sampler2D scene_tex;
uniform sampler2D bloom_tex;
uniform sampler2D ao_tex;
uniform sampler2D rays_tex;
uniform vec4 post_params;  // x bloom strength, y ao on/off, z vignette, w grain
uniform vec4 grade;        // rgb gain (warm), a saturation
uniform float fx;          // 0 turns AO, bloom and light shafts off
in vec2 uv;
out vec4 o;

float ign(vec2 p) {
    return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}

vec3 shoulder(vec3 c) {
    // Identity below the knee, then an exponential roll-off towards 1.0:
    // the HUD-matched mid tones stay put while hot highlights compress.
    const float k = 0.72;
    vec3 over = max(c - k, 0.0);
    return min(c, vec3(k)) + (1.0 - k) * (1.0 - exp(-over / (1.0 - k)));
}

void main() {
    vec3 c = texture(scene_tex, uv).rgb;
    if (fx > 0.5) {
        if (post_params.y > 0.5) {
            c *= texture(ao_tex, uv).r;
        }
        c += texture(bloom_tex, uv).rgb * post_params.x;
        c += texture(rays_tex, uv).rgb;
    }

    // Desaturate hot highlights towards white before the shoulder.
    float peak = max(c.r, max(c.g, c.b));
    c = mix(c, vec3(peak), smoothstep(1.0, 4.0, peak) * 0.6);
    vec3 hue = c / max(peak, 1e-4) * shoulder(vec3(peak)).r;
    c = mix(shoulder(c), hue, 0.5);

    float lum = dot(c, vec3(0.2126, 0.7152, 0.0722));
    c = mix(vec3(lum), c, grade.a) * grade.rgb;

    vec2 q = uv - 0.5;
    float vig = 1.0 - dot(q, q) * post_params.z;
    c *= clamp(vig, 0.0, 1.0);

    float n = ign(gl_FragCoord.xy);
    c += (n - 0.5) * post_params.w;
    o = vec4(c, 1.0);
    //POST_DEBUG
}
"""
if os.environ.get('CHESS3D_DEBUG_VIEW') == 'ao':
    _COMPOSITE = _COMPOSITE.replace('//POST_DEBUG', 'o = vec4(texture(ao_tex, uv).rrr, 1.0);')
elif os.environ.get('CHESS3D_DEBUG_VIEW') == 'bloom':
    _COMPOSITE = _COMPOSITE.replace('//POST_DEBUG', 'o = vec4(texture(bloom_tex, uv).rgb, 1.0);')


def _shader(fragment: str) -> PandaShader:
    return PandaShader.make(PandaShader.SL_GLSL, vertex=_QUAD_VERTEX, fragment=fragment)


class PostFX:
    """Offscreen HDR scene buffer plus the AO, bloom and composite passes."""

    def __init__(self, base) -> None:
        self.base = base
        self.manager = FilterManager(base.win, base.cam)
        self.scene_tex = PandaTexture('scene-color')
        self.depth_tex = PandaTexture('scene-depth')
        fb = FrameBufferProperties()
        fb.set_float_color(True)
        fb.set_rgba_bits(16, 16, 16, 16)
        fb.set_depth_bits(24)
        fb.set_multisamples(MSAA)
        self.final = self.manager.renderSceneInto(
            colortex=self.scene_tex, depthtex=self.depth_tex, fbprops=fb
        )
        if self.final is None:
            raise RuntimeError('post-processing buffer refused by the driver')
        for tex in (self.scene_tex, self.depth_tex):
            tex.set_wrap_u(SamplerState.WM_clamp)
            tex.set_wrap_v(SamplerState.WM_clamp)

        half = FrameBufferProperties()
        half.set_float_color(True)
        half.set_rgba_bits(16, 16, 16, 16)

        # Ambient occlusion at half resolution, blurred both ways.
        self.ao_raw = PandaTexture('ao-raw')
        self.ao_quad = self.manager.renderQuadInto(
            'ssao', div=2, colortex=self.ao_raw, fbprops=half
        )
        self.ao_quad.set_shader(_shader(_SSAO))
        self.ao_quad.set_shader_input('depth_tex', self.depth_tex)
        self.ao_quad.set_shader_input('ao_params', (0.55, 0.85, 0.02, 160.0))
        src = self.ao_raw
        for name, direction in (('ao-blur-x', (1.0, 0.0)), ('ao-blur-y', (0.0, 1.0))):
            tex = PandaTexture(name)
            quad = self.manager.renderQuadInto(name, div=2, colortex=tex, fbprops=half)
            quad.set_shader(_shader(_AO_BLUR))
            quad.set_shader_input('src', src)
            quad.set_shader_input('dir', direction)
            src = tex
        self.ao_tex = src

        # Dual-filter bloom: prefilter at 1/2, downsample to 1/16, upsample back.
        downs = []
        src = self.scene_tex
        for i, div in enumerate((2, 4, 8, 16, 32)):
            tex = PandaTexture(f'bloom-down-{div}')
            quad = self.manager.renderQuadInto(
                f'bloom-down-{div}', div=div, colortex=tex, fbprops=half
            )
            quad.set_shader(_shader(_PREFILTER if i == 0 else _DOWNSAMPLE))
            quad.set_shader_input('src', src)
            if i == 0:
                quad.set_shader_input('bloom_params', (0.95, 0.45, 12.0, 0.0))
            tex.set_wrap_u(SamplerState.WM_clamp)
            tex.set_wrap_v(SamplerState.WM_clamp)
            downs.append((div, tex))
            src = tex
        for div, base_tex in reversed(downs[:-1]):
            tex = PandaTexture(f'bloom-up-{div}')
            quad = self.manager.renderQuadInto(
                f'bloom-up-{div}', div=div, colortex=tex, fbprops=half
            )
            quad.set_shader(_shader(_UPSAMPLE))
            quad.set_shader_input('src', src)
            quad.set_shader_input('base', base_tex)
            tex.set_wrap_u(SamplerState.WM_clamp)
            tex.set_wrap_v(SamplerState.WM_clamp)
            src = tex
        self.bloom_tex = src

        # Light shafts from the Celestial Temple, at quarter resolution.
        self.rays_tex = PandaTexture('rays')
        self.rays_quad = self.manager.renderQuadInto(
            'rays', div=4, colortex=self.rays_tex, fbprops=half
        )
        self.rays_quad.set_shader(_shader(_RAYS))
        self.rays_quad.set_shader_input('scene_tex', self.scene_tex)
        self.rays_quad.set_shader_input('depth_tex', self.depth_tex)
        self.rays_quad.set_shader_input('rays_params', (0.5, 0.5, 0.0, 0.95))
        self.light_sources: list = []  # (entity, strength): the live one wins

        self.final.set_shader(_shader(_COMPOSITE))
        self.final.set_shader_input('rays_tex', self.rays_tex)
        self.final.set_shader_input('scene_tex', self.scene_tex)
        self.final.set_shader_input('bloom_tex', self.bloom_tex)
        self.final.set_shader_input('ao_tex', self.ao_tex)
        self.final.set_shader_input('post_params', (0.11, 1.0, 0.55, 1.6 / 255.0))
        self.final.set_shader_input('grade', (1.03, 1.0, 0.96, 1.06))
        self.final.set_shader_input('fx', 1.0)
        # Every pass after the scene itself: switched off with the effects.
        self.effect_buffers = list(self.manager.buffers[1:])
        self._proj = None
        self._track_lens(None)
        base.task_mgr.add(self._track_lens, 'postfx-lens', sort=49)

    def _track_lens(self, task):
        lens = self.base.camLens
        fov = lens.get_fov()
        proj = (
            lens.get_near(),
            lens.get_far(),
            tan(radians(fov[0]) / 2),
            tan(radians(fov[1]) / 2),
        )
        if proj != self._proj:
            self._proj = proj
            self.ao_quad.set_shader_input('proj', proj)
        self._aim_rays()
        return task.cont if task is not None else None

    def _aim_rays(self) -> None:
        params = (0.5, 0.5, 0.0, 0.95)
        self.light_sources = [(e, k) for e, k in self.light_sources if e]  # drop destroyed
        live = [
            (e, k) for e, k in self.light_sources if e.enabled and not e.has_disabled_ancestor()
        ]
        if live:
            entity, strength = live[-1]
            cam = self.base.cam
            local = cam.get_relative_point(self.base.render, entity.get_pos(self.base.render))
            screen = Point2()
            if self.base.camLens.project(local, screen) or local.z > 0:
                params = (screen.x * 0.5 + 0.5, screen.y * 0.5 + 0.5, strength, 0.965)
        self.rays_quad.set_shader_input('rays_params', params)


def install(base) -> None:
    """Build the shadow rig and the post-processing chain for the main window."""
    if _state['shadows'] is not None or _state['post'] is not None:
        return
    ensure_scene_inputs(base.render)
    base.render.set_shader_input('haze', (0.075, 0.026, 0.030, 0.012))
    base.render.set_shader_input('haze_start', 55.0)
    if graphics_level() == 'low':
        return
    if not base.win.get_gsg().get_supports_basic_shaders():
        return
    try:
        _state['shadows'] = ShadowRig(base.render)
    except Exception as exc:  # noqa: BLE001 - shadows are optional
        print('shadows disabled:', exc, file=sys.stderr)
    try:
        _state['post'] = PostFX(base)
    except Exception as exc:  # noqa: BLE001 - post-processing is optional
        print('post-processing disabled:', exc, file=sys.stderr)


def fit_shadows(casters, floor_y: float | None = None) -> None:
    """Point the key light's shadow map at ``casters`` (an Entity or NodePath)."""
    rig = _state['shadows']
    if rig is not None:
        rig.fit(casters, floor_y)


def effects_enabled() -> bool:
    return _state['effects']


def set_effects(value: bool) -> None:
    """Switch the costly effects (shadows, AO, bloom, light shafts, dust) on or off."""
    value = bool(value)
    if value == _state['effects']:
        return
    _state['effects'] = value
    rig, post = _state['shadows'], _state['post']
    if rig is not None:
        rig.set_enabled(value)
    if post is not None:
        for buf in post.effect_buffers:
            buf.set_active(value)
        post.final.set_shader_input('fx', 1.0 if value else 0.0)
    from chess3d import atmosphere

    atmosphere.set_visible(value)


def set_light_source(entity, strength: float = 0.55) -> None:
    """Stream god rays from ``entity`` (the Celestial Temple glow) while it is
    enabled; a scene that is stashed or destroyed simply stops them, and the
    most recently registered live source wins."""
    post = _state['post']
    if post is not None and entity is not None:
        post.light_sources.append((entity, strength))


def shadows() -> ShadowRig | None:
    return _state['shadows']
