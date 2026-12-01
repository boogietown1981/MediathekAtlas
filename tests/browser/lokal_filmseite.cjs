/* 0.6.212 (Björn 1.12.2026, Filmseite „Avengers: Age of Ultron“ aus dem Lokalen Archiv): Angaben nur einmal, Dateiname/Ort/Format
   in den Kopfdaten, Tonspuren und Untertitel per ffprobe, Klick aufs Cover spielt ab, Besetzung aus der NFO sofort sichtbar,
   NFO eines anderen Films erkannt (eigene Kachel mit dem Namen der Datei, „NFO prüfen“, Knopf „NFO berichtigen“).
   Aufruf: node tests/browser/lokal_filmseite.cjs (braucht ffmpeg) */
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
const BIG = 21 * 1000 * 1000;
const id = file => 'f' + crypto.createHash('sha1').update(file, 'utf8').digest('hex').slice(0, 20);
function freePort() { return new Promise(r => { const s = net.createServer(); s.listen(0, () => { const p = s.address().port; s.close(() => r(p)); }); }); }
async function waitFor(url, seconds) {
  for (let i = 0; i < seconds * 4; i++) { try { const r = await fetch(url); if (r.ok) return; } catch (e) { /* startet */ } await new Promise(r => setTimeout(r, 250)); }
  throw new Error('Server startet nicht');
}
const ULTRON = '<movie><title>Avengers: Age of Ultron</title><year>2015</year><uniqueid type="imdb">tt2395427</uniqueid><genre>Action</genre>' +
  '<director>Joss Whedon</director><credits>Joss Whedon</credits><actor><name>Robert Downey Jr.</name><role>Tony Stark</role></actor>' +
  '<actor><name>Chris Evans</name><role>Steve Rogers</role></actor><mpaa>FSK 12</mpaa></movie>';

(async () => {
  try { execFileSync('ffmpeg', ['-version'], { stdio: 'ignore' }); } catch (e) { console.log('übersprungen: ffmpeg fehlt'); return; }
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-lokal-f-'));
  const share = path.join(home, 'Movie');
  const problems = [];
  let server, browser;
  try {
    fs.mkdirSync(share, { recursive: true });
    const good = path.join(share, 'Avengers  Age of Ultron - (2015) - 1080p - H264 E-AC-3.mkv'), wrong = path.join(share, "Marvel's The Avengers (2012).mkv");
    for (const f of [good, wrong]) {
      execFileSync('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=320x240:rate=25:duration=1', '-f', 'lavfi', '-i', 'sine=duration=1',
        '-f', 'lavfi', '-i', 'sine=duration=1:frequency=600', '-map', '0', '-map', '1', '-map', '2', '-c:v', 'mpeg4', '-c:a', 'aac',
        '-metadata:s:a:0', 'language=ger', '-metadata:s:a:1', 'language=eng', f]);
      fs.truncateSync(f, BIG);
      fs.writeFileSync(f.replace(/\.mkv$/, '.nfo'), ULTRON);
    }
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: path.join(home, 'data'), MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    page.on('dialog', d => d.dismiss());
    await page.goto(url);
    await page.waitForFunction(() => typeof window.atlasShowView === 'function' && typeof window.api === 'function', null, { timeout: 20000 });
    await page.evaluate(dir => window.api('lokal-dirs', { dirs: dir }), share);
    await page.waitForFunction(async () => (await window.api('lokal-platform')).movies === 2 && !(await window.api('lokal-platform')).running,
      null, { timeout: 30000, polling: 500 }).catch(() => problems.push('Einlesen nicht fertig'));
    // 1. Zwei Kacheln mit eigenen Namen (die falsche NFO wird nicht übernommen)
    const titles = await page.evaluate(async () => (await window.api('unified?' + new URLSearchParams({ kind: 'movies', only: 'lokal' }))).items.map(i => i.title).sort());
    if (JSON.stringify(titles) !== JSON.stringify(['Avengers: Age of Ultron', "Marvel's The Avengers"])) problems.push('Kacheln: ' + JSON.stringify(titles));
    const nfoList = await page.evaluate(async () => (await window.api('unified?' + new URLSearchParams({ kind: 'movies', only: 'lokal', collection: 'nfo' }))).items.map(i => i.title));
    if (JSON.stringify(nfoList) !== JSON.stringify(["Marvel's The Avengers"])) problems.push('„NFO prüfen“: ' + JSON.stringify(nfoList));
    // 2. Filmseite der richtigen Datei
    await page.evaluate(i => window.AtlasPortalTitle.open('lokal', i), id(good));
    await page.waitForSelector('#title-view .tv-herotext h1', { timeout: 15000 });
    await page.waitForFunction(() => /Deutsch · AAC/.test(document.querySelector('#title-view .tv-info')?.textContent || ''), null, { timeout: 30000 })
      .catch(() => problems.push('Tonspuren nicht gelesen: ' + 'siehe Info'));
    const head = await page.evaluate(() => {
      const info = {}; const dts = [...document.querySelectorAll('#title-view .tv-hero .tv-info dt')];
      for (const dt of dts) info[dt.textContent] = dt.nextElementSibling.textContent;
      return { info, keys: dts.map(d => d.textContent), facts: document.querySelector('#title-view .tv-facts').textContent,
               people: [...document.querySelectorAll('#title-view .tv-person')].map(p => p.textContent), more: document.querySelector('#title-view .tv-cast-more')?.textContent || '',
               poster: !!document.querySelector('#title-view .tv-poster.playable .tv-posterplay') };
    });
    if (head.info.Datei !== path.basename(good)) problems.push('Dateiname fehlt: ' + JSON.stringify(head.info));
    if (head.info.Ort !== share) problems.push('Ort: ' + head.info.Ort);
    if (!/Englisch · AAC/.test(head.info.Tonspuren || '')) problems.push('Tonspuren: ' + head.info.Tonspuren);
    if (!/320×240/.test(head.info.Bild || '')) problems.push('Bild: ' + head.info.Bild);
    for (const dup of ['Anbieter', 'Altersfreigabe', 'Kategorien', 'Sprachangaben']) if (head.keys.includes(dup)) problems.push('doppelt in den Kopfdaten: ' + dup);
    if (/Nur beim Anbieter/.test(head.facts)) problems.push('„Nur beim Anbieter abspielbar“ bei lokaler Datei');
    if (!head.people.some(p => /Robert Downey Jr\.Tony Stark/.test(p))) problems.push('Besetzung aus der NFO fehlt: ' + JSON.stringify(head.people));
    if (!head.poster) problems.push('Cover ohne Abspielknopf');
    // Klick aufs Cover startet den Player
    await page.click('#title-view .tv-poster');
    await page.waitForFunction(() => document.querySelector('video')?.src || document.querySelector('#player-dialog[open], dialog[open] video'), null, { timeout: 15000 })
      .catch(() => problems.push('Klick aufs Cover startet keinen Player'));
    await page.keyboard.press('Escape');
    // 3. Filmseite der Datei mit falscher NFO: Hinweis und Knopf „NFO berichtigen“
    await page.evaluate(i => window.AtlasPortalTitle.open('lokal', i), id(wrong));
    await page.waitForFunction(() => /Marvel's The Avengers/.test(document.querySelector('#title-view h1')?.textContent || ''), null, { timeout: 15000 })
      .catch(() => problems.push('Falsche-NFO-Seite zeigt nicht den Dateinamen-Titel'));
    const wrongPage = await page.evaluate(() => ({ facts: document.querySelector('#title-view .tv-facts')?.textContent || '',
      buttons: [...document.querySelectorAll('#title-view .tv-actions button')].map(b => b.textContent),
      nfo: [...document.querySelectorAll('#title-view .tv-hero .tv-info dt')].find(d => d.textContent === 'NFO')?.nextElementSibling.textContent || '' }));
    if (!/NFO passt nicht/.test(wrongPage.facts)) problems.push('Kein Hinweis auf falsche NFO: ' + wrongPage.facts);
    if (!/Age of Ultron \(2015\)/.test(wrongPage.nfo)) problems.push('NFO-Zeile: ' + wrongPage.nfo);
    if (!wrongPage.buttons.some(b => /NFO berichtigen/.test(b))) problems.push('Knopf „NFO berichtigen“ fehlt: ' + JSON.stringify(wrongPage.buttons));
    // 4. Routen über HTTP: Fehler ergeben eine Meldung, keine 500
    const status = await page.evaluate(async () => {
      const t = document.querySelector('meta[name=atlas-token]')?.content || (typeof token === 'string' ? token : '');
      const a = await fetch('/api/lokal-media?id=fkaputt', { headers: { 'X-Atlas-Token': t } }).then(r => r.status);
      let b; try { await window.api('lokal-nfo', { id: 'f' + '0'.repeat(20) }); b = 'ok'; } catch (e) { b = e.message; }
      return { a, b };
    });
    if (status.a >= 500) problems.push('/api/lokal-media ungültig: ' + status.a);
    if (!/nicht im lokalen Archiv/.test(status.b)) problems.push('/api/lokal-nfo unbekannt: ' + status.b);
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Filmseite lokal: Kopfdaten ohne Doppel, Datei/Ort/Format/Spuren oben, Cover spielt, Besetzung aus NFO, falsche NFO erkannt');
})();
