/* 0.6.312 (Koordinator nach BEFUND-06311: Anzeige des Zwillings-Hinweises im Browser belegen): zwei lokale Kacheln „2012“ –
   tmdb:124082 (158 min) und tt1190080 mit Fassungen 151,4/158 min. ⚠ am Cover nur der tmdb-Kachel, Kachel unter „NFO prüfen“,
   Hinweis auf der Titelseite. Aufruf: node tests/browser/lokal_twin.cjs */
'use strict';
const { spawn } = require('child_process');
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


const nfo = (id, seconds, year) => '<movie><title>2012</title><year>' + year + '</year>' + id +
  '<fileinfo><streamdetails><video><durationinseconds>' + seconds + '</durationinseconds></video></streamdetails></fileinfo></movie>';

(async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-lokal-z-'));
  const share = path.join(home, 'Freigabe');
  const problems = [];
  let server, browser;
  try {
    // Kachel A: falsche NFO-Kennung (tmdb), 158 min. Kachel B: tt1190080 mit zwei Fassungen 151,4 und 158 min (wie „2012“ am M4)
    // (Jahr der tmdb-NFO 2012 wie am M4 – eine NFO mit anderem Jahr als im Dateinamen würde gar nicht übernommen)
    const files = [['A', '2012.2012.mkv', '<uniqueid type="tmdb">124082</uniqueid>', 9480, BIG, 2012],
                   ['B', '2012 (2009) 720p.mkv', '<uniqueid type="imdb">tt1190080</uniqueid>', 9480, BIG, 2009],
                   ['B', '2012 (2009) 1080p.mkv', '<uniqueid type="imdb">tt1190080</uniqueid>', 9084, BIG * 2, 2009]];
    // Hauptfassung (1080p, größer) hat 151,4 min – wie am M4; 0.6.310 sah nur sie und gab keinen Hinweis
    for (const [dir, name, id, sec, size, year] of files) {
      const f = path.join(share, dir, name);
      video(f, size);
      fs.writeFileSync(f.replace(/\.mkv$/, '.nfo'), nfo(id, sec, year));
    }
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: path.join(home, 'data'), MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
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
    const api = await page.evaluate(async () => (await window.api('unified?' + new URLSearchParams({ kind: 'movies', only: 'lokal' }))).items
      .map(i => { const it = i.offers[0].item; return { key: it.imdb_id || ('tmdb:' + it.tmdb_id), hint: it.runtime_hint || '', versions: (it.versions || []).length }; }));
    const a = api.find(x => x.key === 'tmdb:124082'), b = api.find(x => x.key === 'tt1190080');
    if (api.length !== 2 || !a || !b) problems.push('Kacheln: ' + JSON.stringify(api));
    else {
      if (!/falscher NFO-Kennung/.test(a.hint) || !/158 min/.test(a.hint)) problems.push('Hinweis an der tmdb-Kachel fehlt: ' + JSON.stringify(a));
      if (b.hint) problems.push('Hinweis an der richtigen Kachel: ' + JSON.stringify(b));
      if (b.versions !== 2) problems.push('Fassungen der richtigen Kachel: ' + JSON.stringify(b));
    }
    await page.evaluate(() => window.atlasShowView('discover'));
    await page.click('[data-catalog-source="lokal"]');
    await page.waitForFunction(() => document.querySelectorAll('#atlas-cross-items .atlas-uc-card').length === 2, null, { timeout: 20000 })
      .catch(() => problems.push('Zwei Kacheln nicht sichtbar'));
    const marks = await page.$$eval('#atlas-cross-items .atlas-uc-card', cards => cards.map(c => {
      const chip = c.querySelector('.atlas-uc-files');
      return { text: chip ? chip.textContent : '', title: chip ? chip.title : '', check: !!c.querySelector('.atlas-uc-files-check') };
    }));
    const warned = marks.filter(m => m.check && /falscher NFO-Kennung/.test(m.title));
    if (warned.length !== 1) problems.push('⚠ am Cover: ' + JSON.stringify(marks));
    else if (/Dateien/.test(warned[0].text)) problems.push('⚠ an der Kachel mit zwei Fassungen statt an der tmdb-Kachel: ' + JSON.stringify(marks));
    await page.selectOption('#atlas-cross-collection', 'nfo');
    await page.waitForFunction(() => document.querySelectorAll('#atlas-cross-items .atlas-uc-card').length === 1, null, { timeout: 20000 })
      .catch(async () => problems.push('„NFO prüfen“: ' + await page.$$eval('#atlas-cross-items .atlas-uc-card', n => n.length) + ' Kacheln'));
    await page.locator('#atlas-cross-items .atlas-uc-card').first().click();
    await page.waitForFunction(() => /falscher NFO-Kennung/.test(document.querySelector('#title-view')?.textContent || ''), null, { timeout: 20000 })
      .catch(() => problems.push('Hinweis auf der Titelseite fehlt'));
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Zwillings-Hinweis: ⚠ an der tmdb-Kachel „2012“, nicht an der Kachel mit zwei Fassungen, unter „NFO prüfen“ und auf der Titelseite');
})();
