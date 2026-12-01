/* 0.6.261 (Björn 1.12.2026 22:33: „The Four Seasons“ 4× ist ein Blu-ray-Rip in vier Teilen): eine Kachel mit „◫ 4 Teile“,
   Titelseite mit Abschnitt „Teile · 4“ in Reihenfolge (Frühling … Winter), Cover/Abspielen beginnt mit Teil 1, „Nächster Teil“
   im Player und am Ende geht es mit Teil 2 weiter. Aufruf: node tests/browser/lokal_parts.cjs [Ordner für Bildschirmfotos] */
'use strict';
const { spawn, execFileSync } = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const net = require('net');
const os = require('os');
const path = require('path');
const { chromium } = require('playwright');

const ROOT = path.resolve(__dirname, '..', '..');
const PY = process.env.PYTHON || 'python3';
const SHOTS = process.argv[2] || '';
const BIG = 21 * 1000 * 1000;
const id = file => 'f' + crypto.createHash('sha1').update(file, 'utf8').digest('hex').slice(0, 20);
function freePort() { return new Promise(r => { const s = net.createServer(); s.listen(0, () => { const p = s.address().port; s.close(() => r(p)); }); }); }
async function waitFor(url, seconds) {
  for (let i = 0; i < seconds * 4; i++) { try { const r = await fetch(url); if (r.ok) return; } catch (e) { /* startet */ } await new Promise(r => setTimeout(r, 250)); }
  throw new Error('Server startet nicht');
}
const NFO = '<movie><title>The Four Seasons</title><year>2002</year><uniqueid type="imdb">tt4009722</uniqueid><genre>Dokumentation</genre></movie>';

(async () => {
  try { execFileSync('ffmpeg', ['-version'], { stdio: 'ignore' }); } catch (e) { console.log('übersprungen: ffmpeg fehlt'); return; }
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-lokal-p-'));
  const share = path.join(home, 'Dokus'), folder = path.join(share, 'The Four Seasons (2002)');
  const problems = [];
  let server, browser;
  try {
    fs.mkdirSync(folder, { recursive: true });
    const names = ['Wondrous Winter.mp4', 'Splendid Spring.mp4', 'Golden Autumn.mp4', 'Sultry Summer.mp4'];
    for (const n of names) {
      const f = path.join(folder, n);
      execFileSync('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=320x240:rate=25:duration=2', '-f', 'lavfi', '-i', 'sine=duration=2',
        '-c:v', 'mpeg4', '-c:a', 'aac', '-movflags', '+faststart', f]);
      fs.truncateSync(f, BIG);
      fs.writeFileSync(f.replace(/\.mp4$/, '.nfo'), NFO);
    }
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: path.join(home, 'data'), MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1400, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1 });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    page.on('dialog', d => d.dismiss());
    await page.goto(url);
    await page.waitForFunction(() => typeof window.atlasShowView === 'function' && typeof window.api === 'function', null, { timeout: 20000 });
    await page.evaluate(dir => window.api('lokal-dirs', { dirs: dir }), share);
    await page.waitForFunction(async () => { const p = await window.api('lokal-platform'); return p.movies === 4 && !p.running; },
      null, { timeout: 30000, polling: 500 }).catch(() => problems.push('Einlesen nicht fertig'));
    // 1. eine Kachel mit vier Teilen
    const tiles = await page.evaluate(async () => (await window.api('unified?' + new URLSearchParams({ kind: 'movies', only: 'lokal' }))).items);
    if (tiles.length !== 1) problems.push('Kacheln: ' + tiles.length);
    const find = o => { if (!o || typeof o !== 'object') return null; if (Array.isArray(o.parts)) return o.parts;
      for (const v of Object.values(o)) { const f = find(v); if (f) return f; } return null; };
    const parts = find(tiles[0]) || [];
    if (parts.map(p => p.name).join('|') !== 'Splendid Spring|Sultry Summer|Golden Autumn|Wondrous Winter') problems.push('Teile: ' + JSON.stringify(parts.map(p => p.name)));
    // 2. Titelseite eines mittleren Teils
    await page.evaluate(i => window.AtlasPortalTitle.open('lokal', i), id(path.join(folder, 'Golden Autumn.mp4')));
    await page.waitForSelector('#title-view .portal-title-lokal-parts', { timeout: 15000 }).catch(() => problems.push('Abschnitt „Teile“ fehlt'));
    const view = await page.evaluate(() => {
      const sec = document.querySelector('#title-view .portal-title-lokal-parts');
      const info = {}; for (const dt of document.querySelectorAll('#title-view .tv-hero .tv-info dt')) info[dt.textContent] = dt.nextElementSibling.textContent;
      return { head: sec?.querySelector('h2')?.textContent || '', rows: [...(sec?.querySelectorAll('.lokal-part') || [])].map(r => ({ text: r.querySelector('span')?.textContent || '', current: r.classList.contains('current') })),
               info, buttons: [...document.querySelectorAll('#title-view .tv-actions button')].map(b => b.textContent) };
    });
    if (!/^Teile · 4/.test(view.head)) problems.push('Überschrift: ' + view.head);
    if (!/^Teil 1 · Splendid Spring/.test(view.rows[0]?.text || '') || !/^Teil 4 · Wondrous Winter/.test(view.rows[3]?.text || '')) problems.push('Reihenfolge: ' + JSON.stringify(view.rows));
    if (!view.rows[2]?.current) problems.push('geöffneter Teil nicht markiert: ' + JSON.stringify(view.rows));
    if (!/4 Dateien/.test(view.info.Teile || '')) problems.push('Kopfdaten „Teile“: ' + JSON.stringify(view.info));
    if (!view.buttons.some(b => /Teil 1 von 4/.test(b))) problems.push('Abspielknopf: ' + JSON.stringify(view.buttons));
    if (SHOTS) await page.locator('#title-view .portal-title-lokal-parts').screenshot({ path: path.join(SHOTS, 'teile-titelseite.png') });
    // 3. Abspielen beginnt mit Teil 1, „Nächster Teil“, am Ende Teil 2
    await page.click('#title-view .tv-poster');
    await page.waitForFunction(() => /Splendid Spring/.test(document.getElementById('player-title')?.textContent || ''), null, { timeout: 15000 })
      .catch(async () => problems.push('Cover startet nicht Teil 1: ' + await page.evaluate(() => document.getElementById('player-title')?.textContent)));
    const next = await page.evaluate(() => { const b = document.getElementById('player-next'); return b && !b.hidden ? b.textContent : ''; });
    if (!/Nächster Teil ▸ Teil 2 · Sultry Summer/.test(next)) problems.push('Knopf „Nächster Teil“: ' + next);
    await page.evaluate(() => document.querySelector('video').dispatchEvent(new Event('ended')));
    await page.waitForFunction(() => /Sultry Summer/.test(document.getElementById('player-title')?.textContent || ''), null, { timeout: 15000 })
      .catch(async () => problems.push('Am Ende nicht Teil 2: ' + await page.evaluate(() => document.getElementById('player-title')?.textContent)));
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Teile eines Titels: eine Kachel, Teile 1–4 in Reihenfolge, Abspielen ab Teil 1, „Nächster Teil“, weiter mit Teil 2');
})();
