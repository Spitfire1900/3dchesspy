// Runs the computer's search in a worker (its own Pyodide, the same chess3d.ai)
// and hands the answer back to the Python controller after a short beat, like
// the desktop game's CPU_MIN_DELAY.  Without Worker support (or if the worker
// fails to start) the search runs on the page's thread instead.
const MIN_DELAY = 500; // ms before the computer plays its move

export class Cpu {
  constructor(bundle) {
    this.bundle = bundle;
    this.worker = null;
    this.ready = null;
    this.handled = new Set(); // jobs already dispatched
    this.pending = new Map(); // job -> resolve
  }

  spawn() {
    if (this.ready) return this.ready;
    this.ready = new Promise((resolve) => {
      try {
        const worker = new Worker(new URL('./cpu-worker.js', import.meta.url), { type: 'module' });
        worker.onmessage = ({ data }) => {
          if (data.type === 'ready') { this.worker = worker; resolve(true); return; }
          const done = this.pending.get(data.job);
          this.pending.delete(data.job);
          if (data.type === 'result') done?.(data.choice);
          else { console.warn('cpu worker:', data.message); done?.(null); }
        };
        worker.onerror = (e) => { console.warn('cpu worker failed, using the page thread', e.message); resolve(false); };
        worker.postMessage({
          type: 'init',
          pyodideUrl: window.PYODIDE_URL ?? 'https://cdn.jsdelivr.net/pyodide/v0.27.7/full/',
          stdlibUrl: window.PYODIDE_STDLIB_URL,
          bundle: this.bundle,
        });
        setTimeout(() => resolve(false), 30000);
      } catch (err) {
        console.warn('no worker, using the page thread', err);
        resolve(false);
      }
    });
    return this.ready;
  }

  /** Called with every snapshot: starts a search when the controller asks for one. */
  consider(app, snap, onMove) {
    const job = snap.cpu.job;
    if (!snap.cpu.busy || this.handled.has(job)) return;
    this.handled.add(job);
    const request = JSON.parse(app.cpu_request());
    if (!request) return;
    const started = performance.now();
    const state = app.cpu_state();
    this.search(app, request, state).then(async (choice) => {
      const wait = MIN_DELAY - (performance.now() - started);
      if (wait > 0) await new Promise((r) => setTimeout(r, wait));
      onMove(JSON.parse(app.cpu_finish(request.job, choice ?? 'null')));
    });
  }

  async search(app, request, state) {
    if (await this.spawn()) {
      return new Promise((resolve) => {
        this.pending.set(request.job, resolve);
        this.worker.postMessage({ type: 'search', job: request.job, level: request.level, state });
      });
    }
    await new Promise((r) => setTimeout(r, 30)); // let "thinking..." paint first
    return app.cpu_search_here();
  }
}
