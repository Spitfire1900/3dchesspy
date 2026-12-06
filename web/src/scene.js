// Three.js renderer for the 3Dc scene.
//
// Everything *about* the scene (positions, palette, camera maths, light
// directions, per-material shader inputs, even the lighting GLSL itself) is
// computed by the Python modules and handed in as plain data; this file only
// turns that data into WebGL objects, animates them and does mouse picking.
//
// Coordinates: Python/Ursina is left-handed (+z forward).  Three.js is
// right-handed, so every position is mirrored with z -> -z (see `U`), which
// keeps the picture identical to the desktop app.
import * as THREE from 'three';

export const U = (x, y, z) => new THREE.Vector3(x, y, -z);
const rgb01 = (c) => c.map((v) => v / 255);

const STUDIO_VERT = `
in vec3 position; in vec3 normal; in vec2 uv;
uniform mat4 modelMatrix; uniform mat4 viewMatrix; uniform mat4 projectionMatrix;
uniform vec2 texture_scale; uniform vec2 texture_offset;
out vec2 uvs; out vec3 world_normal; out vec3 world_pos; out vec4 vertex_color;
void main() {
  vec4 wp = modelMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * viewMatrix * wp;
  uvs = uv * texture_scale + texture_offset;
  vec3 wn = mat3(modelMatrix) * normal;
  // back to Ursina's z-forward world, which is what the lighting GLSL assumes
  world_normal = dot(wn, wn) > 1e-8 ? normalize(vec3(wn.x, wn.y, -wn.z)) : vec3(0.0);
  world_pos = vec3(wp.x, wp.y, -wp.z);
  vertex_color = vec4(1.0);
}`;

const GLOW_VERT = `
in vec3 position; in vec2 uv;
uniform mat4 modelMatrix; uniform mat4 viewMatrix; uniform mat4 projectionMatrix;
uniform vec2 texture_scale; uniform vec2 texture_offset;
out vec2 uvs; out vec4 vertex_color;
void main() {
  gl_Position = projectionMatrix * viewMatrix * modelMatrix * vec4(position, 1.0);
  uvs = uv * texture_scale + texture_offset;
  vertex_color = vec4(1.0);
}`;

// Panda's GLSL 1.40 fragment shaders from shaders.py run unchanged on WebGL2
// once the version line is swapped for a precision header.
const adapt = (src) =>
  'precision highp float;\nprecision highp sampler2D;\n' + src.replace(/#version\s+\d+\s*\n/, '');

const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

export class Stage {
  constructor(canvas, cfg, shaders, assetUrl) {
    this.cfg = cfg;
    this.assetUrl = assetUrl;
    this.shaders = shaders;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    // The desktop shaders write display values directly; no colour-space conversion.
    this.renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
    this.renderer.setClearColor(new THREE.Color(24 / 255, 10 / 255, 22 / 255), 1);
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(30, 1, 0.5, 700);
    this.cameraPos = new THREE.Vector3(); // Ursina-space, for the shaders
    this.keyDir = new THREE.Vector3(...cfg.key_dir);
    this.fillDir = new THREE.Vector3(...cfg.fill_dir);
    this.loader = new THREE.TextureLoader();
    this.textures = new Map();
    this.root = new THREE.Group();
    this.scene.add(this.root);

    this.pieceMeshes = new Map(); // "type_color" -> [{geometry, mat, rgb}]
    this.pieces = new Map(); // id -> {group, pick[], type, color, from, to, t0, pos}
    this.squares = new Map(); // "l,r,f" -> mesh
    this.occupant = new Map(); // "l,r,f" -> piece id
    this.markers = [];
    this.beams = [];
    this.selectedId = null;
    this.animations = true;
    this.glowPulse = true;
    this.pulse = 0;
    this.picks = new THREE.Group(); // invisible colliders (layer 1 only)
    this.squarePicks = [];
    this.pickList = [];
    this.root.add(this.picks);
    this.raycaster = new THREE.Raycaster();
    this.raycaster.layers.set(1);
    this.glowBillboards = [];
    this.materialCache = new Map();
    this.snapshot = null;
  }

  // ----------------------------------------------------------- resources
  tex(name, { repeat = false } = {}) {
    const key = name + (repeat ? '#r' : '');
    if (!this.textures.has(key)) {
      const t = this.loader.load(this.assetUrl(name));
      t.colorSpace = THREE.NoColorSpace;
      t.anisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
      if (repeat) t.wrapS = t.wrapT = THREE.RepeatWrapping;
      this.textures.set(key, t);
    }
    return this.textures.get(key);
  }

  get white() {
    if (!this._white) {
      this._white = new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1);
      this._white.needsUpdate = true;
    }
    return this._white;
  }

  /** Material running the desktop app's `studio_shader` GLSL. */
  studio(texture, rgba, inputs = {}, textureScale = [1, 1]) {
    const defaults = this.shaders.studio.inputs;
    const uniforms = {
      p3d_Texture0: { value: texture },
      p3d_ColorScale: { value: new THREE.Vector4(...rgba) },
      camera_pos: { value: this.cameraPos },
      key_dir: { value: this.keyDir },
      fill_dir: { value: this.fillDir },
      texture_scale: { value: new THREE.Vector2(...textureScale) },
      texture_offset: { value: new THREE.Vector2(0, 0) },
    };
    for (const k of ['gloss', 'spec_amount', 'reflectivity', 'rim_amount', 'emission', 'metal', 'exposure']) {
      uniforms[k] = { value: inputs[k] ?? defaults[k] };
    }
    return new THREE.RawShaderMaterial({
      glslVersion: THREE.GLSL3,
      vertexShader: STUDIO_VERT,
      fragmentShader: adapt(this.shaders.studio.fragment),
      uniforms,
    });
  }

  /** Additive light sprite material (`glow_shader`): tint = rgba 0-255. */
  glow(texture, rgba, { order = 20, depthTest = true } = {}) {
    const m = new THREE.RawShaderMaterial({
      glslVersion: THREE.GLSL3,
      vertexShader: GLOW_VERT,
      fragmentShader: adapt(this.shaders.glow.fragment),
      uniforms: {
        p3d_Texture0: { value: texture },
        p3d_ColorScale: { value: new THREE.Vector4(...rgb01(rgba.slice(0, 3)), (rgba[3] ?? 255) / 255) },
        texture_scale: { value: new THREE.Vector2(1, 1) },
        texture_offset: { value: new THREE.Vector2(0, 0) },
      },
      transparent: true,
      depthWrite: false,
      depthTest,
      side: THREE.DoubleSide,
      blending: THREE.CustomBlending,
      blendEquation: THREE.AddEquation,
      blendSrc: THREE.OneFactor,
      blendDst: THREE.OneFactor,
    });
    m.userData.order = order;
    return m;
  }

  glowMesh(geometry, material, position, scale) {
    const mesh = new THREE.Mesh(geometry, material);
    mesh.renderOrder = material.userData.order;
    mesh.position.copy(position);
    if (scale) mesh.scale.copy(scale);
    return mesh;
  }

  // --------------------------------------------------------------- scene
  build() {
    const { cfg } = this;
    this.buildBackdrop();
    for (let level = 0; level < 3; level++) this.buildFrame(level);

    const squareGeo = new THREE.BoxGeometry(1, 0.2, 1);
    for (const sq of cfg.squares) {
      const mat = this.studio(
        this.tex(`squares/${sq.texture}`),
        [1, 1, 1, 1],
        cfg.materials[sq.dark ? 'square_dark' : 'square_light'],
      );
      const mesh = new THREE.Mesh(squareGeo, mat);
      const [x, y, z] = sq.world;
      mesh.position.copy(U(x, y - 0.1, z));
      this.root.add(mesh);
      const key = sq.pos.join(',');
      this.squares.set(key, mesh);
      // collider: same box, picked on layer 1
      const pick = new THREE.Mesh(squareGeo, new THREE.MeshBasicMaterial({ visible: false }));
      pick.position.copy(mesh.position);
      pick.layers.set(1);
      pick.userData.square = sq.pos;
      this.picks.add(pick);
      this.squarePicks.push(pick);
    }

    const plane = new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);
    this.planeGeo = plane;
    const markerTex = this.tex('marker_glow.png');
    for (let i = 0; i < 96; i++) {
      const m = this.glowMesh(plane, this.glow(markerTex, [70, 235, 140, 215], { order: 30, depthTest: false }), new THREE.Vector3());
      m.visible = false;
      this.root.add(m);
      this.markers.push(m);
    }
    const halo = cfg.select_halo;
    this.selectMarker = this.glowMesh(plane, this.glow(markerTex, halo, { order: 31, depthTest: false }), new THREE.Vector3());
    this.selectCore = this.glowMesh(plane, this.glow(this.tex('glow.png'), cfg.select_core, { order: 29 }), new THREE.Vector3());
    this.selectMarker.visible = this.selectCore.visible = false;
    this.root.add(this.selectMarker, this.selectCore);
    this.beamGeo = new THREE.BoxGeometry(1, 1, 1);
  }

  buildBackdrop() {
    const sky = new THREE.Mesh(
      new THREE.SphereGeometry(320, 48, 24),
      new THREE.MeshBasicMaterial({ map: this.tex('sky_gradient.png'), side: THREE.BackSide, depthWrite: false, fog: false }),
    );
    sky.renderOrder = -10;
    this.sky = sky;
    this.scene.add(sky);

    const floorTex = this.tex('floor.png', { repeat: true });
    const floor = new THREE.Mesh(
      new THREE.PlaneGeometry(60, 60).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ map: floorTex, transparent: true }),
    );
    floor.position.copy(U(0, this.cfg.floor_y, 7.0));
    this.root.add(floor);

    // The Celestial Temple: a cold blue-white glow hanging far behind the boards.
    const quad = new THREE.PlaneGeometry(1, 1);
    for (const [scale, rgba] of [
      [46, [90, 120, 230, 120]],
      [22, [170, 205, 255, 170]],
      [8, [240, 248, 255, 200]],
    ]) {
      const m = this.glowMesh(quad, this.glow(this.tex('glow.png'), rgba, { order: 1 }), U(12, 7, 34), new THREE.Vector3(scale, scale, 1));
      this.root.add(m);
      this.glowBillboards.push(m);
    }
  }

  brass(geometry, position) {
    const { brass } = this.cfg;
    const m = new THREE.Mesh(
      geometry,
      this.studio(this.white, [...rgb01(brass.base), 1], this.cfg.materials.brass),
    );
    m.position.copy(position);
    this.root.add(m);
    return m;
  }

  buildFrame(level) {
    const { cfg } = this;
    const board = cfg.boards[level];
    const [cx, baseY, cz] = board.centre;
    const slab = cfg.slab;
    const half = slab / 2;
    const box = (w, h, d) => new THREE.BoxGeometry(w, h, d);

    // Carved stone slab.
    const slabMesh = new THREE.Mesh(
      box(slab, 0.8, slab),
      this.studio(this.tex('slab_stone.png', { repeat: true }), [1, 1, 1, 1], cfg.materials.slab, [2, 1]),
    );
    slabMesh.position.copy(U(cx, baseY - 0.6, cz));
    this.root.add(slabMesh);

    // Pool of warm board-coloured light on the deck.
    this.root.add(
      this.glowMesh(this.planeGeoShared(), this.glow(this.tex('glow.png'), [...board.rgb, 90], { order: 2 }), U(cx, cfg.floor_y + 0.02, cz), new THREE.Vector3(15, 1, 15)),
    );

    for (const sx of [-1, 1]) {
      for (const horizontal of [true, false]) {
        const railScale = horizontal ? [slab + 0.1, 0.26, 0.26] : [0.26, 0.26, slab + 0.1];
        const layScale = horizontal ? [slab - 0.34, 0.03, 0.07] : [0.07, 0.03, slab - 0.34];
        const off = sx * (half + 0.02);
        const layOff = sx * (half - 0.26);
        const railPos = horizontal ? U(cx, baseY - 0.1, cz + off) : U(cx + off, baseY - 0.1, cz);
        const layPos = horizontal ? U(cx, baseY - 0.015, cz + layOff) : U(cx + layOff, baseY - 0.015, cz);
        this.brass(box(...railScale), railPos);
        const inlay = new THREE.Mesh(box(...layScale), new THREE.MeshBasicMaterial({ color: new THREE.Color(...rgb01(board.edge_rgb)) }));
        inlay.position.copy(layPos);
        this.root.add(inlay);
        // Additive bloom sleeve around the inlay line.
        const sleeve = this.glowMesh(
          box(layScale[0] + (horizontal ? 0 : 0.34), 0.3, layScale[2] + (horizontal ? 0.34 : 0)),
          this.glow(this.tex('glow_square.png'), [...board.rgb, 120], { order: 3 }),
          layPos,
        );
        this.root.add(sleeve);
      }
    }
    const sphere = new THREE.SphereGeometry(0.5, 32, 16).scale(0.34, 0.34, 0.34);
    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        this.brass(sphere, U(cx + sx * (half + 0.02), baseY - 0.02, cz + sz * (half + 0.02)));
      }
    }
    if (level) {
      const height = cfg.level_gap - 0.2;
      const pillarY = baseY - cfg.level_gap / 2 - 0.6;
      for (const sx of [-1, 1]) {
        const px = cx + sx * half;
        const pz = cz - half;
        this.brass(box(0.26, height, 0.26), U(px, pillarY, pz));
        const run = new THREE.Mesh(box(0.05, height, 0.05), new THREE.MeshBasicMaterial({ color: new THREE.Color(...rgb01(board.edge_rgb)) }));
        run.position.copy(U(px, pillarY, pz - 0.14));
        this.root.add(run);
      }
    }
  }

  planeGeoShared() {
    this._pg ??= new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);
    return this._pg;
  }

  // -------------------------------------------------------------- pieces
  /** Install the baked models the Python side produced for one (type, colour). */
  setPieceMesh(type, color, groups) {
    const parts = groups.map((g) => {
      const positions = new Float32Array(g.positions.buffer.slice(g.positions.byteOffset, g.positions.byteOffset + g.positions.byteLength));
      const normals = new Float32Array(g.normals.buffer.slice(g.normals.byteOffset, g.normals.byteOffset + g.normals.byteLength));
      const index = new Uint32Array(g.indices.buffer.slice(g.indices.byteOffset, g.indices.byteOffset + g.indices.byteLength));
      // Mirror into the three.js world (z -> -z).  The mirror turns pieces3d's
      // clockwise-from-outside triangles into three.js's counter-clockwise front
      // faces, so the winding is kept as is.  pieces3d stores its normals the way
      // Panda's shader path expects them (Panda flips them on its handedness
      // conversion), which in the shader's Ursina-space frame means negated.
      for (let i = 0; i < positions.length; i += 3) {
        positions[i + 2] = -positions[i + 2];
        normals[i] = -normals[i];
        normals[i + 1] = -normals[i + 1];
      }
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
      geometry.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
      geometry.setAttribute('uv', new THREE.BufferAttribute(new Float32Array((positions.length / 3) * 2), 2));
      geometry.setIndex(new THREE.BufferAttribute(index, 1));
      return { geometry, mat: g.mat, rgb: Array.from(g.rgb) };
    });
    this.pieceMeshes.set(`${type}_${color}`, parts);
  }

  pieceMaterial(mat, rgb, color) {
    const key = `${mat}|${rgb}|${color}`;
    if (!this.materialCache.has(key)) {
      this.materialCache.set(
        key,
        this.studio(this.white, [...rgb01(rgb), 1], this.cfg.materials.piece[mat][color]),
      );
    }
    return this.materialCache.get(key);
  }

  makePiece(info) {
    const { cfg } = this;
    const group = new THREE.Group();
    const parts = this.pieceMeshes.get(`${info.type}_${info.color}`) ?? [];
    for (const part of parts) {
      group.add(new THREE.Mesh(part.geometry, this.pieceMaterial(part.mat, part.rgb, info.color)));
    }
    // Soft contact shadow stretched away from the key light.
    const height = cfg.piece_height[info.type];
    const [dx, dz] = cfg.shadow_dir;
    const shadow = new THREE.Mesh(
      this.planeGeoShared(),
      new THREE.MeshBasicMaterial({
        map: this.tex('shadow_soft.png'),
        color: new THREE.Color(0, 0, 8 / 255),
        opacity: 130 / 255,
        transparent: true,
        depthWrite: false,
      }),
    );
    shadow.renderOrder = 10;
    const s = cfg.piece_scale;
    shadow.scale.set((0.78 + height * 0.1) * s, 1, (0.8 + height * 0.8) * s);
    shadow.rotation.y = Math.atan2(-dx, dz);
    const k = 0.12 + height * 0.3;
    shadow.position.set(dx * k, -0.013, -dz * k);
    group.add(shadow);

    // Tight click targets: a flat disc for the base plus a slim body box.
    const wide = cfg.wide_bodies.includes(info.type);
    const bodyW = (wide ? 0.66 : 0.44) * s;
    const pick = [];
    for (const [centre, size] of [
      [[0, 0.09, 0], [0.74, 0.18, 0.74]],
      [[0, 0.18 + (height - 0.18) / 2, 0], [bodyW / s, height - 0.18, bodyW / s]],
    ]) {
      const m = new THREE.Mesh(
        new THREE.BoxGeometry(size[0] * s, size[1] * s, size[2] * s),
        new THREE.MeshBasicMaterial({ visible: false }),
      );
      m.position.set(centre[0] * s, centre[1] * s, centre[2] * s);
      m.layers.set(1);
      m.userData.piece = info.id;
      group.add(m);
      pick.push(m);
    }
    this.root.add(group);
    return { group, pick, type: info.type, color: info.color, anim: null, pos: null, baseY: 0 };
  }

  pieceWorld(pos) {
    const [x, y, z] = this.cfg.squares[pos[0] * 64 + pos[1] * 8 + pos[2]].world;
    return U(x, y + 0.025, z);
  }

  // ------------------------------------------------------------- syncing
  setPickable(piece, on) {
    for (const m of piece.pick) { if (on) m.layers.set(1); else m.layers.disable(1); }
  }

  /** Mirror a Python snapshot into the scene. */
  sync(snap, { animate = true } = {}) {
    const first = !this.snapshot;
    this.snapshot = snap;
    this.occupant.clear();
    if (this.epoch !== snap.epoch) {
      // The whole set of pieces was replaced (new game, tutorial lesson).
      for (const [, piece] of this.pieces) this.root.remove(piece.group);
      this.pieces.clear();
      this.epoch = snap.epoch;
      animate = false;
    }
    const seen = new Set();
    for (const info of snap.pieces) {
      seen.add(info.id);
      let piece = this.pieces.get(info.id);
      if (piece && (piece.type !== info.type || piece.color !== info.color)) {
        this.root.remove(piece.group); // promotion changed the piece: rebuild it
        piece = null;
      }
      if (!piece) {
        piece = this.makePiece(info);
        this.pieces.set(info.id, piece);
        piece.group.position.copy(this.pieceWorld(info.pos));
        piece.pos = info.pos.join(',');
      }
      piece.group.visible = !info.captured;
      this.setPickable(piece, !info.captured);
      if (!info.captured) this.occupant.set(info.pos.join(','), info.id);
      const key = info.pos.join(',');
      if (key !== piece.pos) {
        const to = this.pieceWorld(info.pos);
        if (animate && this.animations && !first && !info.captured) {
          piece.anim = { from: piece.group.position.clone(), to, t0: performance.now(), dur: 320 };
        } else {
          piece.anim = null;
          piece.group.position.copy(to);
        }
        piece.pos = key;
      }
      piece.baseY = this.pieceWorld(info.pos).y;
    }
    for (const [id, piece] of this.pieces) {
      if (!seen.has(id)) { this.root.remove(piece.group); this.pieces.delete(id); }
    }
    this.pickList = [...this.squarePicks];
    for (const [, piece] of this.pieces) if (piece.group.visible) this.pickList.push(...piece.pick);
    this.selectedId = snap.selected;
    this.applyHighlights(snap);
  }

  applyHighlights(snap) {
    const { cfg } = this;
    for (const [key, mesh] of this.squares) {
      mesh.material.uniforms.p3d_ColorScale.value.set(1, 1, 1, 1);
    }
    if (snap.check_square) {
      this.squares.get(snap.check_square.join(','))?.material.uniforms.p3d_ColorScale.value.set(...rgb01(cfg.check_square), 1);
    }
    for (const m of this.markers) m.visible = false;
    for (const b of this.beams) this.root.remove(b);
    this.beams = [];
    this.selectMarker.visible = this.selectCore.visible = false;
    this.targets = [];
    if (snap.selected == null) return;
    const piece = snap.pieces[snap.selected];
    const [x, y, z] = this.cfg.squares[piece.pos[0] * 64 + piece.pos[1] * 8 + piece.pos[2]].world;
    this.selectMarker.position.copy(U(x, y + 0.02, z));
    this.selectMarker.visible = true;
    if (snap.inspecting) return;
    this.selectCore.position.copy(U(x, y + 0.03, z));
    this.selectCore.visible = true;
    snap.targets.slice(0, this.markers.length).forEach((t, i) => {
      const m = this.markers[i];
      const [tx, ty, tz] = cfg.squares[t.pos[0] * 64 + t.pos[1] * 8 + t.pos[2]].world;
      const rgba = cfg.markers[t.kind];
      m.position.copy(U(tx, ty + 0.02, tz));
      m.userData.base = rgba;
      m.material.uniforms.p3d_ColorScale.value.set(...rgb01(rgba.slice(0, 3)), rgba[3] / 255);
      const size = t.kind === 'capture' ? 1.3 : 0.98;
      m.scale.set(size, 1, size);
      m.visible = true;
      this.targets.push({ pos: t.pos, centre: [tx, ty, tz] });
      if (t.pos[0] !== piece.pos[0] && this.guides) {
        // Translucent vertical beam linking a cross-board destination to the piece's level.
        const beam = t.kind === 'capture' ? cfg.markers.level : rgba;
        const mesh = this.glowMesh(
          this.beamGeo,
          this.glow(this.tex('glow_square.png'), [...beam.slice(0, 3), 150], { order: 25 }),
          U(tx, ((t.pos[0] + piece.pos[0]) * cfg.level_gap) / 2, tz),
          new THREE.Vector3(0.26, Math.abs(t.pos[0] - piece.pos[0]) * cfg.level_gap, 0.26),
        );
        this.root.add(mesh);
        this.beams.push(mesh);
      }
    });
  }

  // -------------------------------------------------------------- picking
  ndc(clientX, clientY) {
    const r = this.renderer.domElement.getBoundingClientRect();
    return new THREE.Vector2(((clientX - r.left) / r.width) * 2 - 1, -((clientY - r.top) / r.height) * 2 + 1);
  }

  /** What is under the cursor: nearest thing, pieces along the ray, legal marker. */
  pick(clientX, clientY) {
    this.camera.updateMatrixWorld();
    this.raycaster.setFromCamera(this.ndc(clientX, clientY), this.camera);
    const hits = this.raycaster.intersectObjects(this.pickList, false);
    let front = null;
    const stack = [];
    for (const h of hits) {
      const { piece, square } = h.object.userData;
      let id = piece;
      if (id == null && square) id = this.occupant.get(square.join(','));
      if (!front) front = piece != null ? { piece_id: piece } : { square };
      if (id != null && !stack.includes(id)) stack.push(id);
    }
    return { front, stack, target: this.targetUnder(clientX, clientY) };
  }

  /** The legal destination whose marker footprint is under the cursor.  Markers
   *  are see-through, so a target behind a piece stays clickable: pick by
   *  screen footprint, nearest centre wins. */
  targetUnder(clientX, clientY) {
    const r = this.renderer.domElement.getBoundingClientRect();
    const toPx = (v) => {
      const p = v.clone().project(this.camera);
      return p.z > 1 ? null : [((p.x + 1) / 2) * r.width, ((1 - p.y) / 2) * r.height];
    };
    const cur = [clientX - r.left, clientY - r.top];
    let best = null;
    let bestD = 1e9;
    for (const t of this.targets ?? []) {
      const [cx, cy, cz] = t.centre;
      const quad = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([dx, dz]) => toPx(U(cx + dx * 0.46, cy + 0.02, cz + dz * 0.46)));
      if (quad.some((q) => q === null)) continue;
      let sign = 0;
      let inside = true;
      for (let i = 0; i < 4 && inside; i++) {
        const a = quad[i];
        const b = quad[(i + 1) % 4];
        const cross = (b[0] - a[0]) * (cur[1] - a[1]) - (b[1] - a[1]) * (cur[0] - a[0]);
        if (cross !== 0) {
          if (sign === 0) sign = cross > 0 ? 1 : -1;
          else if (cross > 0 !== sign > 0) inside = false;
        }
      }
      if (!inside) continue;
      const mid = toPx(U(cx, cy, cz));
      const d = mid ? Math.hypot(mid[0] - cur[0], mid[1] - cur[1]) : 0;
      if (d < bestD) { best = t.pos; bestD = d; }
    }
    return best;
  }

  // --------------------------------------------------------------- frame
  setCamera({ position, hfov }, target) {
    const aspect = this.camera.aspect;
    this.camera.fov = (2 * Math.atan(Math.tan((hfov * Math.PI) / 360) / aspect) * 180) / Math.PI;
    this.camera.updateProjectionMatrix();
    this.camera.position.copy(U(...position));
    this.camera.lookAt(U(...target));
    this.cameraPos.set(...position);
    this.sky.position.copy(this.camera.position);
    for (const g of this.glowBillboards) g.quaternion.copy(this.camera.quaternion);
  }

  resize(width, height) {
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
  }

  frame(dt) {
    const now = performance.now();
    this.pulse += dt * 3.0;
    for (const [id, piece] of this.pieces) {
      if (piece.anim) {
        const t = Math.min(1, (now - piece.anim.t0) / piece.anim.dur);
        piece.group.position.lerpVectors(piece.anim.from, piece.anim.to, ease(t));
        if (t >= 1) piece.anim = null;
      } else if (id === this.selectedId && !this.snapshot?.inspecting) {
        piece.group.position.y = piece.baseY + 0.07 + 0.05 * Math.sin(this.pulse * 0.8);
      } else if (piece.group.position.y !== piece.baseY && !piece.anim) {
        piece.group.position.y = piece.baseY;
      }
    }
    // Breathe the movement highlights so they read as guiding glows.
    const k = this.glowPulse ? 0.94 + 0.06 * Math.sin(this.pulse) : 1;
    const a = this.glowPulse ? 0.9 + 0.1 * Math.sin(this.pulse) : 1;
    this.selectMarker.scale.set(1.04 * k, 1, 1.04 * k);
    this.selectCore.scale.set(1.7 * k, 1, 1.7 * k);
    for (const m of this.markers) {
      if (!m.visible) continue;
      const base = m.userData.base;
      m.material.uniforms.p3d_ColorScale.value.w = (base[3] / 255) * a;
    }
    this.renderer.render(this.scene, this.camera);
  }
}
