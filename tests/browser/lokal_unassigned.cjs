/* 0.6.260 (Björn 1.12.2026 22:18): nicht eindeutige lokale Dateien (Privatvideos) werden nicht von selbst online gesucht.
   Legt ein Archiv mit einem Film mit NFO-Kennung und zwei Privatvideos an, lässt den Abgleich ohne IMDb-Archiv laufen
   (die Regel braucht dafür kein Netz) und prüft in Chromium unter Plattformen → Lokale Medien: Gruppe „Nicht
   zugeordnet“ mit beiden Dateien und Grund, „Online suchen“ an einer Datei gibt sie frei (verschwindet aus der Liste),
   „Online suchen (N Dateien)“ den Rest der Gruppe; keine Seitenfehler.
   Aufruf: node tests/browser/lokal_unassigned.cjs [Ordner für Bildschirmfotos] */
'use strict';
const { spawn, execFileSync } = require('child_process');
const fs = require('fs');
const net = require('net');
const os = require('os');
const path = require('path');
const { chromium } = require('playwright');

const ROOT = path.resolve(__dirname, '..', '..');
const PY = process.env.PYTHON || 'python3';
const SHOTS = process.argv[2] || '';
const SEED = `
import sys
from pathlib import Path
from unittest import mock
sys.path.insert(0, '.')
import lokal, lokal_enrichment
root, share = sys.argv[1], Path(sys.argv[2])
for rel in ('Ostwind (2013)/Ostwind (2013).mkv', 'Privat/Urlaub Mallorca (2019).mp4', 'Privat/IMG_0042.mov'):
    f = share / rel; f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(b'video')
(share / 'Ostwind (2013)/Ostwind (2013).nfo').write_text('<movie><title>Ostwind</title><year>2013</year><uniqueid type="imdb">tt2481498</uniqueid></movie>')
with mock.patch.object(lokal, 'MIN_SIZE', 4):
    lokal.set_dirs(root, [str(share)]); lokal.scan(root)
db = lokal._connect(root)
ids = [r[0] for r in db.execute("SELECT id FROM lokal_items WHERE kind='movie' AND path LIKE '%Privat%'")]
db.close()
with mock.patch.object(lokal_enrichment, '_archive_hits', lambda *a: None):
    for i in ids:
        assert lokal_enrichment.enrich(root, i, {})['status'] == 'unassigned'
`;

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

(async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-unassigned-'));
  let server, browser;
  const problems = [];
  try {
    fs.mkdirSync(path.join(home, 'data')); fs.mkdirSync(path.join(home, 'downloads'));
    execFileSync(PY, ['-c', SEED, path.join(home, 'data'), path.join(home, 'Filme')], { cwd: ROOT });
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: path.join(home, 'data'), MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1 });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    const posted = [];
    page.on('request', r => { if (/\/api\/lokal-online/.test(r.url())) posted.push(r.postData() || ''); });
    await page.goto(url);
    await page.waitForFunction(() => typeof window.atlasShowView === 'function' && !!window.AtlasLokal, null, { timeout: 20000 });
    await page.evaluate(() => window.atlasShowView('settings'));
    await page.locator('#lokal-archive-settings > summary').click();
    await page.click('#lokal-archive-goto');
    await page.waitForFunction(() => { const b = document.getElementById('lokal-unassigned'); return b && !b.hidden; }, null, { timeout: 15000 })
      .catch(() => problems.push('keine Gruppe „Nicht zugeordnet“'));
    await page.locator('#lokal-unassigned > summary').click();
    const text = await page.locator('#lokal-unassigned').innerText();
    for (const want of ['Nicht zugeordnet', '2 Dateien', 'Urlaub Mallorca (2019).mp4', 'IMG_0042.mov', 'Kamera- oder Datumsname', 'Online suchen (2 Dateien)'])
      if (!text.includes(want)) problems.push('fehlt: ' + want + ' in ' + text.slice(0, 400));
    if (text.includes('Ostwind')) problems.push('Film mit NFO-Kennung steht unter „Nicht zugeordnet“');
    if (SHOTS) await page.locator('#lokal-unassigned').screenshot({ path: path.join(SHOTS, 'nicht-zugeordnet.png') });
    await page.locator('#lokal-unassigned li', { hasText: 'IMG_0042' }).locator('button').click();
    await page.waitForFunction(() => !/IMG_0042/.test(document.getElementById('lokal-unassigned').innerText), null, { timeout: 10000 })
      .catch(() => problems.push('Datei nach „Online suchen“ noch in der Liste'));
    await page.locator('#lokal-unassigned button', { hasText: 'Online suchen (1 Datei)' }).click();
    await page.waitForFunction(() => document.getElementById('lokal-unassigned').hidden, null, { timeout: 10000 })
      .catch(() => problems.push('Ordner-Klick leert die Liste nicht'));
    if (posted.length !== 2 || !/"ids"/.test(posted[0]) || !/"folder"/.test(posted[1])) problems.push('Anfragen: ' + JSON.stringify(posted));
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Nicht zugeordnet: Gruppe, Gründe, Online suchen je Datei und Ordner');
})();
