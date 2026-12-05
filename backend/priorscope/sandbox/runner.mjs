// Priorscope sandbox runner. Runs Python cells inside Pyodide (CPython compiled to WebAssembly).
//
// Usage: node --permission --allow-fs-read=<dirs> runner.mjs <runtimeDir> <specJson>
//
// Layers of defence (the OS-level network block applied by the Python wrapper is the one that
// is *verified*; the layers here reduce the surface but are not relied on for network isolation):
//   1. Node permission model: no filesystem writes, no child processes, no workers, no addons.
//   2. Loader hook refuses network-capable builtin modules (net, http, dns, ...).
//   3. fetch/WebSocket/XMLHttpRequest/EventSource are deleted after Pyodide starts.
//   4. Host data is copied into Pyodide's in-memory filesystem; code never sees host paths.
import { readFileSync, constants as fsConstants } from 'node:fs';
import * as nodeModule from 'node:module';
import { pathToFileURL } from 'node:url';
import path from 'node:path';

const [, , runtimeDir, specPath] = process.argv;
const spec = JSON.parse(readFileSync(specPath, 'utf8'));

if (spec.mode === 'probe') {
  // Used by the wrapper's self-test: report whether a TCP connection to the given port succeeds.
  const net = await import('node:net');
  await new Promise((resolve) => {
    const s = net.connect({ host: '127.0.0.1', port: spec.port, timeout: 1500 }, () => {
      process.stdout.write('PRIORSCOPE_PROBE connected\n'); s.destroy(); resolve();
    });
    s.on('error', () => { process.stdout.write('PRIORSCOPE_PROBE blocked\n'); resolve(); });
    s.on('timeout', () => { process.stdout.write('PRIORSCOPE_PROBE blocked\n'); s.destroy(); resolve(); });
  });
  process.exit(0);
}

const pyUrl = pathToFileURL(path.join(runtimeDir, 'node_modules', 'pyodide', 'pyodide.mjs')).href;
const { loadPyodide } = await import(pyUrl);

// Emscripten reads fs constants through process.binding('constants') during start-up, which the
// permission model denies. Answer that one request and refuse every other binding.
process.binding = (name) => {
  if (name === 'constants') return { fs: fsConstants };
  throw new Error('process.binding is disabled by the Priorscope sandbox: ' + name);
};

const stdout = [], stderr = [];
const py = await loadPyodide({
  indexURL: path.join(runtimeDir, 'node_modules', 'pyodide'),
  packageCacheDir: spec.packageDir || undefined,
  stdout: (s) => stdout.push(s),
  stderr: (s) => stderr.push(s),
  fullStdLib: false,
});

if (spec.packages && spec.packages.length) {
  // Load from the local package directory only; never from a CDN.
  await py.loadPackage(spec.packages, { checkIntegrity: false, messageCallback: () => {}, errorCallback: () => {} });
}

// --- layer 2: refuse network-capable builtins for every import made by user code.
// Installed after Pyodide and its packages have loaded so that startup is unaffected.
// registerHooks runs in-thread (module.register would need a worker, which we deny).
const BLOCKED = new Set(['net', 'http', 'https', 'http2', 'tls', 'dns', 'dgram', 'cluster',
  'child_process', 'worker_threads', 'inspector', 'repl']);
if (typeof nodeModule.registerHooks === 'function') {
  nodeModule.registerHooks({
    resolve(specifier, context, nextResolve) {
      const bare = String(specifier).replace(/^node:/, '').split('/')[0];
      if (BLOCKED.has(bare)) throw new Error('Blocked by Priorscope sandbox: ' + specifier);
      return nextResolve(specifier, context);
    },
  });
}

// --- layer 3
for (const k of ['fetch', 'WebSocket', 'XMLHttpRequest', 'EventSource', 'Request', 'Response', 'Headers']) {
  try { delete globalThis[k]; } catch { /* ignore */ }
}
try { delete process.binding; delete process._linkedBinding; } catch { /* ignore */ }

// --- layer 4: read-only data
py.FS.mkdirTree('/data');
for (const f of spec.dataFiles || []) {
  py.FS.writeFile('/data/' + f.name, readFileSync(f.path));
  py.FS.chmod('/data/' + f.name, 0o444);
}
py.FS.chmod('/data', 0o555);

py.runPython(`
import sys, io, ast, traceback, json
_ns = {"__name__": "__main__"}
def _run_cell(src):
    out = {"result": None, "error": None}
    try:
        tree = ast.parse(src)
        last = None
        if tree.body and isinstance(tree.body[-1], ast.Expr):
            last = ast.Expression(tree.body.pop().value)
        exec(compile(tree, "<cell>", "exec"), _ns)
        if last is not None:
            val = eval(compile(last, "<cell>", "eval"), _ns)
            if val is not None:
                out["result"] = repr(val)[:5000]
    except BaseException:
        out["error"] = traceback.format_exc()[-4000:]
    return json.dumps(out)
`);
const runCell = py.globals.get('_run_cell');

const results = [];
const t0 = Date.now();
for (const src of spec.cells) {
  stdout.length = 0; stderr.length = 0;
  const r = JSON.parse(runCell(src));
  results.push({ stdout: stdout.join('\n').slice(0, 20000), stderr: stderr.join('\n').slice(0, 5000), ...r });
  if (r.error) break; // later cells depend on earlier ones
}

// Matplotlib figures, if any were created, are returned as PNG data so they come from the real run.
let figures = [];
try {
  figures = JSON.parse(py.runPython(`
import json
figs = []
try:
    import sys
    if 'matplotlib.pyplot' in sys.modules:
        import matplotlib.pyplot as plt, base64, io
        for n in plt.get_fignums()[:6]:
            b = io.BytesIO(); plt.figure(n).savefig(b, format='png', dpi=80); figs.append(base64.b64encode(b.getvalue()).decode())
except Exception:
    pass
json.dumps(figs)
`));
} catch { /* no figures */ }

process.stdout.write('\nPRIORSCOPE_RESULT ' + JSON.stringify({ cells: results, figures, seconds: (Date.now() - t0) / 1000 }) + '\n');
