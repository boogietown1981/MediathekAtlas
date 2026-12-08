/* 0.6.318 (Björn 8.12.2026: Erkennungsquote für bekannte Dateien): Quote nur zuordenbarer Titel aus /api/recognition und in
   der Ansicht „Erkennung“. Aufruf: node tests/browser/quota.cjs */
'use strict';
const { spawn, spawnSync } = require('child_process');
const fs = require('fs');
const net = require('net');
const os = require('os');
const path = require('path');
const { chromium } = require('playwright');

const ROOT = path.resolve(__dirname, '..', '..');
const PY = process.env.PYTHON || 'python3';
const BIG = 21 * 1000 * 1000;

function video(file, size) { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, ''); fs.truncateSync(file, size || BIG); }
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



const INJECT = `
import json, sys, time
sys.path.insert(0, sys.argv[1])
import lokal, lokal_enrichment, portal_enrichment as engine
root, path = sys.argv[2], sys.argv[3]
item = lokal._hash('f', path)
db = engine._conn(lokal_enrichment.SPEC, root)
row = dict(db.execute('SELECT * FROM lokal_items WHERE id=?', (item,)).fetchone())
rep = {'status': 'candidate', 'from_reference': True, 'references': [{'provider': 'IMDb Offline', 'reference_id': 'tt0113277',
       'title': 'Heat', 'year': 1995, 'eligible': True}], 'metadata': {'title': 'Heat', 'year': 1995, 'description': 'Text'}}
with db:
    db.execute('INSERT OR REPLACE INTO lokal_reference_checks(item_id,checked,identity,payload) VALUES(?,?,?,?)',
               (item, time.time(), engine._key(engine.identity(row)), json.dumps(rep)))
db.close()
`;

(async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-quota-'));
  const share = path.join(home, 'Freigabe');
  const data = path.join(home, 'data');
  const problems = [];
  let server, browser;
  try {
    const film = path.join(share, 'Heat (1995).mkv');
    video(film); video(path.join(share, 'Offen (2001).mkv'));
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: data, MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    page.on('dialog', d => d.dismiss());
    await page.goto(url);
    await page.waitForFunction(() => typeof window.atlasShowView === 'function' && typeof window.api === 'function', null, { timeout: 20000 });
    await page.evaluate(dir => window.api('lokal-dirs', { dirs: dir }), share);
    await page.waitForFunction(async () => { const p = await window.api('lokal-platform'); return p.movies >= 2 && !p.running; },
      null, { timeout: 30000, polling: 500 }).catch(() => problems.push('Einlesen nicht fertig'));
    const r = spawnSync(PY, ['-c', INJECT, ROOT, data, film], { encoding: 'utf8' });
    if (r.status !== 0) throw new Error('Abgleich nicht hinterlegt: ' + r.stderr);
    // die Zählung läuft im Hintergrund; die Ansicht fragt nach, bis sie da ist
    await page.waitForFunction(async () => { const d = await window.api('recognition'); return !d.loading && d.quota && d.quota.lokal; },
      null, { timeout: 30000, polling: 1000 }).catch(() => problems.push('Quote nicht berechnet'));
    const api = await page.evaluate(async () => (await window.api('recognition')).quota);
    const m = api && api.lokal && api.lokal.movie;
    if (!m || m.assignable !== 2 || m.recognised !== 1) problems.push('Quote lokal: ' + JSON.stringify(api && api.lokal));
    if (!api || !api.catalog || !/zuordnen/.test(api.catalog.rules)) problems.push('Regeln Mediathek fehlen');
    await page.evaluate(() => window.atlasShowView('review'));
    await page.waitForFunction(() => { const b = document.getElementById('quota-box'); return b && !b.hidden && b.offsetParent !== null && /Lokale Filme/.test(b.textContent); },
      null, { timeout: 20000 }).catch(() => problems.push('Quote nicht in der Oberfläche'));
    const text = await page.evaluate(() => (document.getElementById('quota-box') || {}).textContent || '');
    for (const needle of ['Erkennungsquote – nur zuordenbare Titel', 'Lokale Filme', '50,0 %', 'Nach welchen Regeln zählt „zuordenbar“?'])
      if (!text.includes(needle)) problems.push('Oberfläche ohne „' + needle + '“');
    if (process.env.QUOTA_SHOT) { await page.locator('#quota-box').scrollIntoViewIfNeeded().catch(() => {}); await page.screenshot({ path: process.env.QUOTA_SHOT }); }
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Erkennungsquote: lokal 1 von 2 zuordenbaren Filmen erkannt, Regeln und Tabelle in der Oberfläche');
})();
