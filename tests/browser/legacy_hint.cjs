/* 0.6.329 (BEFUND-06328 H1): Hinweis für Datenbanken, denen abgebaute Einmal-Läufe fehlen, über den echten HTTP-Weg und
   in der Statuszeile der Erkennung. Aufruf: node tests/browser/legacy_hint.cjs */
'use strict';
const { spawn, spawnSync } = require('child_process');
const fs = require('fs');
const net = require('net');
const os = require('os');
const path = require('path');
const { chromium } = require('playwright');

const ROOT = path.resolve(__dirname, '..', '..');
const PY = process.env.PYTHON || 'python3';

function freePort() {
  return new Promise(resolve => { const s = net.createServer(); s.listen(0, () => { const p = s.address().port; s.close(() => resolve(p)); }); });
}
async function waitFor(url, seconds) {
  for (let i = 0; i < seconds * 4; i++) {
    try { const r = await fetch(url); if (r.ok) return; } catch (e) { /* startet noch */ }
    await new Promise(r => setTimeout(r, 250));
  }
  throw new Error('Server startet nicht');
}

const SEED = `
import sqlite3, sys
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[1] + '/tests')
import catalog, test_v06325
c = sqlite3.connect(sys.argv[2]); c.row_factory = sqlite3.Row
catalog.initialize(c); test_v06325.fill(c)
if sys.argv[3] == 'modern':
    for k in catalog.LEGACY_SENTINELS: catalog.set_state(c, k, True)
c.commit(); c.close()
`;

async function run(kind, problems) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-legacy-'));
  const data = path.join(home, 'data');
  let server, browser;
  try {
    fs.mkdirSync(data, { recursive: true });
    const r = spawnSync(PY, ['-B', '-c', SEED, ROOT, path.join(data, 'catalog.db'), kind], { encoding: 'utf8' });
    if (r.status !== 0) throw new Error('Katalog nicht angelegt: ' + r.stderr);
    const port = await freePort();
    // Downloadordner fehlt absichtlich nicht – der Hinweis muss unabhängig von anderen Meldungen in der Statuszeile stehen
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: data, MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    page.on('pageerror', e => problems.push(kind + ' Seitenfehler: ' + e.message));
    await page.goto(url);
    await page.waitForFunction(() => typeof window.api === 'function', null, { timeout: 20000 });
    const hint = await page.evaluate(async () => (await window.api('state')).server.legacy_hint);
    if (kind === 'legacy') {
      if (!/0\.6\.140/.test(hint || '')) problems.push('legacy: /api/state ohne Hinweis: ' + hint);
      await page.waitForFunction(() => { const n = document.querySelector('#metadata-status .atlas-legacy-hint'); return n && /Zwischenversion/.test(n.textContent); }, null, { timeout: 20000 })
        .catch(() => problems.push('legacy: Hinweis steht nicht in der Statuszeile'));
      await page.evaluate(() => { window.atlasStorageProblem = 'Speicherhinweis'; });      // BEFUND-06328 H1: darf nichts verdecken
      await page.waitForTimeout(6000);
      if (!await page.evaluate(() => !!document.querySelector('#metadata-status .atlas-legacy-hint'))) problems.push('legacy: Hinweis verschwindet neben dem Speicherhinweis');
    } else {
      if (hint !== undefined) problems.push('modern: /api/state nennt einen Hinweis: ' + hint);
      await page.waitForTimeout(3000);
      if (await page.evaluate(() => !!document.querySelector('.atlas-legacy-hint'))) problems.push('modern: Hinweis wird gezeigt');
    }
  } catch (e) {
    problems.push(kind + ': ' + String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
}

(async () => {
  const problems = [];
  await run('legacy', problems);
  await run('modern', problems);
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Hinweis alte Datenbank: steht dauerhaft in der Statuszeile, auch neben einem Speicherhinweis; neue Datenbank ohne Hinweis');
})();
