/* 0.6.325 (Björns Nachtauftrag 8.12.2026): Senderzählung als Schalter – Standard aus, „Vorschau zeigen“ über den echten
   HTTP-Weg (GET /api/sender-count), Rücknahme-Knopf. Aufruf: node tests/browser/sender_count.cjs */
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
catalog.initialize(c); test_v06325.fill(c); c.commit(); c.close()
`;

(async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-sendercount-'));
  const data = path.join(home, 'data');
  const problems = [];
  let server, browser;
  try {
    fs.mkdirSync(data, { recursive: true });
    const r = spawnSync(PY, ['-B', '-c', SEED, ROOT, path.join(data, 'catalog.db')], { encoding: 'utf8' });
    if (r.status !== 0) throw new Error('Katalog nicht angelegt: ' + r.stderr);
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: data, MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    page.on('dialog', d => d.accept());
    await page.goto(url);
    await page.waitForFunction(() => typeof window.atlasShowView === 'function' && typeof window.api === 'function', null, { timeout: 20000 });
    const state = await page.evaluate(async () => (await window.api('state')).settings);
    if (state.sender_count !== false) problems.push('Schalter ist nicht aus: ' + state.sender_count);
    if (await page.evaluate(() => document.getElementById('sender_count').checked)) problems.push('Häkchen vorbelegt');
    const preview = await page.evaluate(async () => window.api('sender-count'));
    if (preview.works !== 11 || preview.shows !== 3 || preview.filed_now !== 0) problems.push('Vorschau: ' + JSON.stringify(preview));
    await page.evaluate(() => document.getElementById('sender-count-preview').click());
    await page.waitForFunction(() => /Vorschau: 11 Folgen in 3 Sendungen/.test(document.getElementById('sender-count-status').textContent), null, { timeout: 15000 })
      .catch(async () => problems.push('Vorschau-Text: ' + await page.evaluate(() => document.getElementById('sender-count-status').textContent)));
    const text = await page.evaluate(() => document.getElementById('sender-count-status').textContent);
    for (const needle of ['DOK - Auf und davon', 'Bleibt offen', 'Jahreszahl als Staffel', 'Sport-Rubrik'])
      if (!text.includes(needle)) problems.push('Vorschau ohne „' + needle + '“');
    // die Vorschau ändert nichts
    const again = await page.evaluate(async () => window.api('sender-count'));
    if (again.filed_now !== 0 || again.works !== 11) problems.push('Vorschau hat etwas verändert: ' + JSON.stringify(again));
    await page.evaluate(() => document.getElementById('sender-count-undo').click());
    await page.waitForFunction(() => /0 so abgelegte Folgen/.test(document.getElementById('sender-count-status').textContent), null, { timeout: 15000 })
      .catch(() => problems.push('Rücknahme meldet nichts'));
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Senderzählung: Schalter aus, Vorschau 11 Folgen in 3 Sendungen ohne Änderung, Rücknahme-Knopf');
})();
