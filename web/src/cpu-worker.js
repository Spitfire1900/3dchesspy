// The computer opponent's search, off the UI thread.  This worker owns a second
// Pyodide running the same chess3d.ai the desktop game uses; the page sends it a
// pickled position and gets back the chosen move.
let search = null;

async function start({ pyodideUrl, stdlibUrl, bundle }) {
  const { loadPyodide } = await import(`${pyodideUrl}pyodide.mjs`);
  const pyodide = await loadPyodide({ indexURL: pyodideUrl, ...(stdlibUrl && { stdLibURL: stdlibUrl }) });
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
  search = pyodide.runPython('from chess3d.web import cpu_search; cpu_search');
}

self.onmessage = async ({ data }) => {
  try {
    if (data.type === 'init') {
      await start(data);
      self.postMessage({ type: 'ready' });
    } else if (data.type === 'search') {
      const choice = search(data.state, data.level);
      self.postMessage({ type: 'result', job: data.job, choice });
    }
  } catch (error) {
    self.postMessage({ type: 'error', job: data.job, message: String(error?.message ?? error) });
  }
};
