// Boot sequence and glue: Pyodide (the game's Python) <-> Three.js <-> DOM.
import { Stage } from './scene.js';
import { Hud } from './hud.js';
import { AudioHub } from './audio.js';
import { Cpu } from './cpu.js';

// The self-contained artifact build sets window.PYODIDE_URL to its own copy.
const PYODIDE = window.PYODIDE_URL ?? 'https://cdn.jsdelivr.net/pyodide/v0.27.7/full/';
const assetUrl = (path) => `assets/${path}`;
const $ = (id) => document.getElementById(id);
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

function progress(message, pct) {
  $('splash-msg').textContent = message;
  if (pct != null) $('splash-bar').value = pct;
}

async function boot() {
  progress('Loading game data…', 2);
  const [manifest, bundle] = await Promise.all([
    fetch('assets-manifest.json').then((r) => r.json()),
    // Hosts that cannot serve .zip files get the same sources as one JSON object.
    window.PY_BUNDLE_URL
      ? fetch(window.PY_BUNDLE_URL).then((r) => r.json())
      : fetch('py/chess3d.zip').then((r) => r.arrayBuffer()),
  ]);

  progress('Starting Python (WebAssembly)…', 8);
  const { loadPyodide } = await import(`${PYODIDE}pyodide.mjs`);
  const pyodide = await loadPyodide({
    indexURL: PYODIDE,
    ...(window.PYODIDE_STDLIB_URL && { stdLibURL: window.PYODIDE_STDLIB_URL }),
  });
  if (bundle instanceof ArrayBuffer) {
    pyodide.unpackArchive(bundle, 'zip', { extractDir: '/py' });
  } else {
    for (const [path, source] of Object.entries(bundle)) {
      const full = `/py/${path}`;
      pyodide.FS.mkdirTree(full.slice(0, full.lastIndexOf('/')));
      pyodide.FS.writeFile(full, source);
    }
  }
  pyodide.runPython("import sys; sys.path.insert(0, '/py')");

  progress('Loading the rules engine…', 30);
  const cpu = new Cpu(bundle);
  const audio = new AudioHub(assetUrl, manifest);
  const web = pyodide.pyimport('chess3d.web');
  const app = web.WebApp(audio);
  const cfg = JSON.parse(app.scene_config());
  const shaders = JSON.parse(app.shader_sources());
  const guide = JSON.parse(app.guide_data());
  let snap = JSON.parse(app.snapshot());

  const stage = new Stage($('view'), cfg, shaders, assetUrl);
  stage.build();

  // Piece models are built by pieces3d.py (in Python) and baked to triangles.
  const types = guide.pieces.map((p) => p.type);
  let done = 0;
  for (const type of types) {
    for (const color of ['white', 'black']) {
      stage.setPieceMesh(type, color, app.piece_mesh(type, color));
      progress(`Carving the pieces… (${type})`, 35 + (60 * ++done) / (types.length * 2));
      await tick();
    }
  }

  // ----------------------------------------------------------- camera state
  const camCfg = cfg.camera;
  const cam = { yaw: camCfg.yaw, pitch: camCfg.pitch, dist: camCfg.dist, target: [...camCfg.center] };
  const applyCamera = () => {
    const pose = JSON.parse(app.camera(cam.yaw, cam.pitch, cam.dist, cam.target, stage.camera.aspect));
    stage.setCamera(pose, cam.target);
  };
  const resetView = () => {
    Object.assign(cam, { yaw: camCfg.yaw, pitch: camCfg.pitch, dist: camCfg.dist, target: [...camCfg.center] });
    applyCamera();
  };
  const resize = () => {
    stage.resize(window.innerWidth, window.innerHeight);
    applyCamera();
  };
  window.addEventListener('resize', resize);

  // ------------------------------------------------------------------- HUD
  const apply = (next, opts) => {
    snap = next;
    stage.sync(snap, opts);
    hud.render(snap);
    cpu.consider(app, snap, (result) => apply(result));
  };
  const settings = JSON.parse(app.settings_state());
  stage.guides = settings.guides;
  const hud = new Hud(cfg, guide, assetUrl, {
    promotables: snap.promotables,
    onClick: () => app.play_sound('ui_click'),
    onNew: () => apply(JSON.parse(app.new_game()), { animate: false }),
    onUndo: () => apply(JSON.parse(app.undo()), { animate: false }),
    onCpuLevel: () => apply(JSON.parse(app.cycle_cpu_level()), { animate: false }),
    onCpuSide: () => apply(JSON.parse(app.cycle_cpu_side()), { animate: false }),
    onTutorial: (action) => apply(JSON.parse(app.tutorial(action)), { animate: false }),
    onPromote: (type) => apply(JSON.parse(app.choose_promotion(type))),
    onSquare: (pos) => !hud.modalOpen() && apply(JSON.parse(app.click(JSON.stringify({ square: pos })))),
    onSetting: (key) => {
      if (key === 'volume') return app.cycle_volume();
      if (key === 'music_volume') return app.cycle_ambience_volume();
      const value = app.toggle_setting(key);
      if (key === 'animations') stage.animations = value;
      if (key === 'glow') stage.glowPulse = value;
      if (key === 'guides') { stage.guides = value; stage.applyHighlights(snap); }
      return value;
    },
  });
  hud.buildSettings(settings);
  stage.animations = settings.animations;

  // ----------------------------------------------------------- pointer input
  const view = $('view');
  view.addEventListener('contextmenu', (e) => e.preventDefault());
  let lastSpot = null; // for "click again to step to the next piece behind"
  let rmb = null;
  let mmb = null;
  let touch = null;
  const H = () => window.innerHeight;
  const DRAG = () => 0.012 * H();

  const click = (e, through) => {
    if (hud.modalOpen()) return;
    const hit = stage.pick(e.clientX, e.clientY);
    const sameSpot = !!lastSpot && Math.hypot(e.clientX - lastSpot[0], e.clientY - lastSpot[1]) < DRAG();
    const args = {
      ...(hit.front ?? {}),
      target: hit.target,
      stack: hit.stack,
      same_spot: sameSpot,
      through,
    };
    apply(JSON.parse(app.click(JSON.stringify(args))));
    lastSpot = snap.card.hint ? [e.clientX, e.clientY] : null;
  };

  const orbit = (dxPx, dyPx) => {
    cam.yaw += (dxPx / H()) * 220;
    cam.pitch = Math.min(camCfg.pitch_max, Math.max(camCfg.pitch_min, cam.pitch + (dyPx / H()) * 170));
    applyCamera();
  };

  view.addEventListener('pointerdown', (e) => {
    view.focus?.();
    if (e.pointerType === 'mouse') {
      if (e.button === 0) click(e, false);
      else if (e.button === 2) rmb = { x: e.clientX, y: e.clientY, dragging: false };
      else if (e.button === 1) { mmb = { x: e.clientX, y: e.clientY }; e.preventDefault(); }
    } else {
      view.setPointerCapture(e.pointerId);
      touch = { x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY, dragging: false };
    }
  });
  view.addEventListener('pointermove', (e) => {
    if (rmb) {
      if (!rmb.dragging && Math.hypot(e.clientX - rmb.x, e.clientY - rmb.y) > DRAG()) {
        rmb.dragging = true;
        rmb.x = e.clientX; rmb.y = e.clientY;
      } else if (rmb.dragging) {
        orbit(e.clientX - rmb.x, e.clientY - rmb.y);
        rmb.x = e.clientX; rmb.y = e.clientY;
      }
    }
    if (mmb) {
      cam.target = JSON.parse(app.pan(cam.target, cam.yaw, cam.dist, (e.clientX - mmb.x) / H(), -(e.clientY - mmb.y) / H()));
      mmb.x = e.clientX; mmb.y = e.clientY;
      applyCamera();
    }
    if (touch) {
      if (!touch.dragging && Math.hypot(e.clientX - touch.sx, e.clientY - touch.sy) > 10) touch.dragging = true;
      if (touch.dragging) {
        orbit(e.clientX - touch.x, e.clientY - touch.y);
        touch.x = e.clientX; touch.y = e.clientY;
      }
    }
  });
  const release = (e) => {
    if (e.pointerType === 'mouse') {
      if (e.button === 2 && rmb) {
        if (!rmb.dragging) click(e, true); // right-click means "move through"
        rmb = null;
      }
      if (e.button === 1) mmb = null;
    } else if (touch) {
      if (!touch.dragging && e.type === 'pointerup') click(e, false);
      touch = null;
    }
  };
  view.addEventListener('pointerup', release);
  view.addEventListener('pointercancel', release);
  view.addEventListener('wheel', (e) => {
    if (hud.modalOpen()) return;
    e.preventDefault();
    const factor = e.deltaY < 0 ? 0.9 : 1 / 0.9;
    cam.dist = Math.min(camCfg.max_dist, Math.max(camCfg.min_dist, cam.dist * factor));
    applyCamera();
  }, { passive: false });

  window.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'r' || e.key === 'R' || e.key === 'Home') resetView();
    else if (e.key === 'h' || e.key === 'H') hud.toggleHelp();
    else if (e.key === 'Escape') hud.escape();
  });

  // ------------------------------------------------------------- run
  resize();
  apply(snap, { animate: false });
  progress('Ready.', 100);

  let last = performance.now();
  const loop = (now) => {
    stage.frame(Math.min(0.1, (now - last) / 1000));
    last = now;
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);

  let lastTick = performance.now();
  setInterval(() => {
    const now = performance.now();
    app.tick((now - lastTick) / 1000);
    lastTick = now;
  }, 100);

  window.chess3d = { app, stage, hud, cam, apply, applyCamera, get snap() { return snap; } };

  // Browsers only allow audio after a gesture: the splash button is that gesture.
  $('splash-bar').hidden = true;
  const go = $('splash-go');
  go.hidden = false;
  go.focus();
  go.onclick = () => {
    $('splash').classList.add('done');
    $('hud').hidden = false;
    app.play_sound('new_game');
    app.start_ambience();
  };
}

boot().catch((err) => {
  console.error(err);
  const box = $('splash-err');
  box.hidden = false;
  box.textContent = `Could not start: ${err?.message ?? err}`;
  $('splash-bar').hidden = true;
});
