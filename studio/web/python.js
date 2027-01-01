// Python in a web worker: loads Pyodide, NumPy, and the site's bundles of panel code.

const PYODIDE_URL = 'https://cdn.jsdelivr.net/pyodide/v0.25.1/full/';
const RGB_ROOT = '/home/pyodide/rgb';
importScripts(`${PYODIDE_URL}pyodide.js`);

async function loadPython(bundles, say) {
  say('Loading Python…');
  const python = await loadPyodide({indexURL: PYODIDE_URL});
  say('Loading NumPy…');
  await python.loadPackage(['numpy', 'pytz']);
  // The browser has no system time zone files; the clock layer reads pytz's copy.
  python.runPython('import os, pytz, zoneinfo; zoneinfo.reset_tzpath([os.path.join(os.path.dirname(pytz.__file__), "zoneinfo")])');
  say('Loading the panel code…');
  for (const [name, folder] of bundles) {
    const response = await fetch(name, {cache: 'no-cache'});
    if (!response.ok) throw new Error(`${name} is missing from this site.`);
    python.unpackArchive(new Uint8Array(await response.arrayBuffer()), 'zip', {extractDir: folder});
  }
  python.runPython(`import sys; sys.path.insert(0, "${RGB_ROOT}")`);
  return python;
}
