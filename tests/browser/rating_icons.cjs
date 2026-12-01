/* 0.6.259 (Björn 1.12.2026: „für die Rotten Tomatoes und Metacritic Wertungen Bilder anstatt nur die Namen“):
   Titelseite eines Films mit IMDb-Wertung, OMDb-Wertungen und nachgeladenen Wikidata-Wertungen (Antwort von
   /api/title-ratings im Browser nachgebildet). Prüft: jede Quelle hat ein eigenes Symbol (SVG bzw. Metacritic-Kästchen),
   Rotten Tomatoes ≥ 60 % Tomate, darunter Klecks, Metacritic-Farbe nach Wert, Name der Quelle als Tooltip und
   Screenreader-Text, keine doppelte Quelle, keine Seitenfehler.
   Aufruf: node tests/browser/rating_icons.cjs [Ordner für Bildschirmfotos] */
'use strict';
const { spawn } = require('child_process');
const fs = require('fs');
const net = require('net');
const os = require('os');
const path = require('path');
const { chromium } = require('playwright');

const ROOT = path.resolve(__dirname, '..', '..');
const PY = process.env.PYTHON || 'python3';
const SHOTS = process.argv[2] || '';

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
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-ratings-'));
  let server, browser;
  const problems = [];
  try {
    fs.mkdirSync(path.join(home, 'data')); fs.mkdirSync(path.join(home, 'downloads'));
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: path.join(home, 'data'), MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: SHOTS ? 2 : 1 });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    await page.route(/\/api\/title-ratings/, route => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ratings: [
      { source: 'IMDb', short: 'IMDb', value: '8,4', score: 84, votes: 120000, origin: 'Abgleich' },
      { source: 'Rotten Tomatoes', short: 'RT', value: '94 %', score: 94, origin: 'Wikidata' },
      { source: 'RT Publikum', short: 'RT Publikum', value: '45 %', score: 45, origin: 'Wikidata' },
      { source: 'Metacritic', short: 'Metacritic', value: '52', score: 52, origin: 'Wikidata' }] }) }));
    await page.goto(url);
    await page.waitForFunction(() => typeof openMovie === 'function' && !!window.AtlasRatingIcons, null, { timeout: 20000 });
    await page.evaluate(() => openMovie({ id: 'o1', work_id: 'w1', state: 'matched', offer_count: 1,
      source: { channel: 'ARTE', duration: 6000, description: 'Testfilm' },
      metadata: { kind: 'movie', title: 'Testfilm mit Wertungen', year: 2020, rating: 8.4, votes: 120000, provider: 'IMDb Offline',
        reference_id: 'tt0111161', imdb_id: 'tt0111161',
        ratings: [{ Source: 'x' }, { source: 'Rotten Tomatoes', value: '38%' }, { source: 'Metacritic', value: '74/100' }] } }));
    await page.waitForFunction(() => document.querySelectorAll('#title-view .tv-facts .rating-badge').length >= 4, null, { timeout: 10000 })
      .catch(() => problems.push('Wertungen ohne Symbol'));
    await page.waitForTimeout(500);
    const got = await page.$$eval('#title-view .tv-facts .rating-badge', ns => ns.map(n => ({
      source: n.dataset.ratingSource, label: n.getAttribute('aria-label'), title: n.title, role: n.getAttribute('role'),
      svg: !!n.querySelector('svg.rating-icon'), shape: n.querySelector('svg') ? n.querySelector('svg').innerHTML : '',
      box: n.querySelector('.rating-meta-box') ? { text: n.querySelector('.rating-meta-box').textContent, bg: getComputedStyle(n.querySelector('.rating-meta-box')).backgroundColor } : null,
      text: n.textContent })));
    const by = {};
    for (const g of got) { if (by[g.source]) problems.push('Quelle doppelt: ' + g.source); by[g.source] = g; }
    for (const s of ['IMDb', 'Rotten Tomatoes', 'Metacritic', 'RT Publikum']) if (!by[s]) problems.push('fehlt: ' + s + ' in ' + JSON.stringify(got));
    for (const g of got) {
      if (g.role !== 'img' || !g.label || !g.label.startsWith(g.source === 'RT Publikum' ? 'Rotten Tomatoes Publikum' : g.source)) problems.push('Screenreader-Text: ' + JSON.stringify(g));
      if (!g.title.includes(g.source === 'RT Publikum' ? 'Publikum' : g.source)) problems.push('Tooltip ohne Quelle: ' + JSON.stringify(g));
      if (g.source !== 'Metacritic' && !g.svg) problems.push('kein Symbol: ' + g.source);
    }
    // eigene Werte des Werks (OMDb) gehen vor: RT 38 % = Klecks (faul), Metacritic 74 = grün
    if (by['Rotten Tomatoes']) {
      if (!/38 %/.test(by['Rotten Tomatoes'].text) || !/faul/.test(by['Rotten Tomatoes'].label) || /circle cx="12" cy="14"/.test(by['Rotten Tomatoes'].shape))
        problems.push('RT 38 % sollte Klecks sein: ' + JSON.stringify(by['Rotten Tomatoes']));
    }
    if (by.Metacritic && (!by.Metacritic.box || by.Metacritic.box.text !== '74' || by.Metacritic.box.bg !== 'rgb(102, 204, 51)'))
      problems.push('Metacritic 74 grün: ' + JSON.stringify(by.Metacritic));
    if (by['RT Publikum'] && !/negativ/.test(by['RT Publikum'].label)) problems.push('Publikum 45 % negativ: ' + JSON.stringify(by['RT Publikum']));
    if (by.IMDb && (!/8,4/.test(by.IMDb.text) || !/IMDb/.test(by.IMDb.shape))) problems.push('IMDb: ' + JSON.stringify(by.IMDb));
    // Symbole für frisch/gelb/rot direkt
    const variants = await page.evaluate(() => {
      const b = r => window.AtlasRatingIcons.badge(r);
      const bg = n => { document.body.append(n); const c = getComputedStyle(n.querySelector('.rating-meta-box')).backgroundColor; n.remove(); return c; };
      return { fresh: b({ source: 'Rotten Tomatoes', value: '60 %' }).querySelector('svg').innerHTML.includes('cx="12" cy="14"'),
        yellow: bg(b({ source: 'Metacritic', value: '60' })), red: bg(b({ source: 'Metacritic', value: '39' })),
        tmdb: !!b({ source: 'TMDB', value: '7,1' }).querySelector('svg'), none: b({ source: 'Trakt', value: '7' }) === null,
        omdb: b({ source: 'Internet Movie Database', value: '7.8/10' }).getAttribute('aria-label') };
    });
    if (!variants.fresh) problems.push('RT 60 % sollte Tomate sein');
    if (variants.yellow !== 'rgb(255, 204, 51)') problems.push('Metacritic 60 gelb: ' + variants.yellow);
    if (variants.red !== 'rgb(255, 59, 59)') problems.push('Metacritic 39 rot: ' + variants.red);
    if (!variants.tmdb || !variants.none) problems.push('TMDB-Symbol/Trakt ohne Symbol: ' + JSON.stringify(variants));
    if (variants.omdb !== 'IMDb: 7,8') problems.push('OMDb-IMDb: ' + variants.omdb);
    if (SHOTS) await page.locator('#title-view .tv-facts').first().screenshot({ path: path.join(SHOTS, 'wertungen.png') });
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Wertungen: Symbol je Quelle, Farben nach Wert, Tooltip und Screenreader-Text');
})();
