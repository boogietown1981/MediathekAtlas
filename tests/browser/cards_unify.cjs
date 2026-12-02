/* 0.6.275: Karten vereinheitlichen (Code-Review 0.6.252 U1) – Merkliste/Weiterschauen, YouTube-Abos (Abo-Regal),
   Internet Archive (Uploads) und Werkkatalog (Werke bei Archive.org) mit nachgebildeten Antworten. Macht Bildschirmfotos
   (Vorher/Nachher für Björn) und prüft ohne Ordnerangabe nur: keine Seitenfehler, jede Ansicht zeigt ihre Einträge.
   Aufruf: node tests/browser/cards_unify.cjs [Ordner für Bildschirmfotos] [Präfix] */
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
const PREFIX = process.argv[3] || '';
function freePort() { return new Promise(r => { const s = net.createServer(); s.listen(0, () => { const p = s.address().port; s.close(() => r(p)); }); }); }
async function waitFor(url, seconds) {
  for (let i = 0; i < seconds * 4; i++) { try { const r = await fetch(url); if (r.ok) return; } catch (e) { /* startet */ } await new Promise(r => setTimeout(r, 250)); }
  throw new Error('Server startet nicht');
}
// Plakate als kleine SVG-Flächen (kein Netz)
const svg = (c, t) => 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="450"><rect width="300" height="450" fill="' + c + '"/><text x="150" y="235" font-size="34" text-anchor="middle" fill="#fff" font-family="sans-serif">' + t + '</text></svg>');
const NOW = Math.floor(Date.now() / 1000);
const WATCH = {
  continue: [
    {key: 'lokal:f1', source: 'lokal', kind: 'movie', title: 'Die Reise ins Ungewisse', year: 2019, poster: '', pos: 2400, duration: 6100, ref: {lokal: 'f1'}},
    {key: 'pluto:p2', source: 'pluto', kind: 'movie', title: 'Ein Sommer am Meer', year: 2011, poster: '', pos: 900, duration: 5400, ref: {pluto: 'p2'}},
    {key: 'mediatheken:w3', source: 'mediatheken', kind: 'episode', title: 'Bretonisches Gold', year: 2015, poster: '', pos: 3000, duration: 5300, ref: {}},
    ...[4, 5, 6, 7, 8, 9, 10, 11, 12].map(n => ({key: 'pluto:x' + n, source: 'pluto', kind: 'movie', title: 'Weiterer Film ' + n, year: 2000 + n, poster: '', pos: 60 * n, duration: 5400, ref: {pluto: 'x' + n}}))],
  marked: [
    {key: 'netzkino:n1', source: 'netzkino', kind: 'movie', title: 'Nachts im Museum der Träume', year: 2008, poster: ''},
    {key: 'mediatheken:w9', source: 'mediatheken', kind: 'series', title: 'Der Usedom-Krimi', year: 2014, poster: ''},
    {key: 'youtube:y1', source: 'youtube', kind: 'movie', title: 'Dokumentation: Die Alpen im Winter', year: 2022, poster: ''}],
  progress: {}, marks: {}};
const ABO = {
  pause: {},
  channels: [
    {id: 'a1', name: 'Wissen kompakt', profile: 'erwachsene', videos: 3, new: 1, queued: 2, checked: NOW - 3600, next_check: NOW + 7200, enabled: true, url: 'https://www.youtube.com/@x'},
    {id: 'a2', name: 'Kinderlieder zum Mitsingen', profile: 'kinder', kids: true, videos: 2, checked: NOW - 600, enabled: true}],
  videos: [
    {abo: 'a1', job: 11, title: 'Warum der Himmel blau ist – einfach erklärt', published: '2026-11-28', duration: 742, new: true},
    {abo: 'a1', job: 12, title: 'Wie funktioniert ein Kühlschrank?', published: '2026-11-20', duration: 615, progress: 0.4},
    {abo: 'a1', job: 13, title: 'Die Geschichte der Eisenbahn in 10 Minuten', published: '2026-11-11', duration: 603, done: true},
    {abo: 'a2', job: 21, title: 'Alle meine Entchen', published: '2026-11-30', duration: 132},
    {abo: 'a2', job: 22, title: 'Hänschen klein', published: '2026-11-29', duration: 118}]};
const ARCHIVE_ITEMS = {total: 3, items: [
  {source: 'internet_archive', id: 'nosferatu1922', title: 'Nosferatu – Eine Symphonie des Grauens', year: 1922, page_url: 'https://archive.org/details/nosferatu1922',
   description: 'Stummfilm von F. W. Murnau. Der Immobilienmakler Hutter reist nach Transsilvanien zum Grafen Orlok …', license_url: 'https://creativecommons.org/publicdomain/mark/1.0/',
   work: {id: 'w1', group: 'g1', title: 'Nosferatu', year: 1922, kind: 'movie', status: 'matched', reference: {provider: 'IMDb Offline', id: 'tt0013442'}, rating: 7.8, poster: svg('#264653', 'Nosferatu'), uploads: 4}},
  {source: 'internet_archive', id: 'metropolis', title: 'Metropolis (1927)', year: 1927, page_url: 'https://archive.org/details/metropolis',
   description: 'Science-Fiction-Stummfilm von Fritz Lang.', rights: 'Gemeinfrei in Deutschland seit 2047? – Angabe des Uploaders', local_work_id: 'x1'},
  {source: 'netzkino', id: 'nk1', title: 'Der Fall Collini', year: 2019, page_url: 'https://www.netzkino.de/filme/x', description: 'Drama nach Ferdinand von Schirach.'}]};
const ARCHIVE_WORKS = {total: 2, auto: true, summary: {uploads: 7, works: 2, recognised: 2, checked: 2},
  items: [
    {id: 'w1', group: 'g1', title: 'Nosferatu', year: 1922, kind: 'movie', status: 'matched', reference: {provider: 'IMDb Offline', id: 'tt0013442'}, rating: 7.8, poster: svg('#264653', 'Nosferatu'), uploads: 4, titles: ['Nosferatu', 'Nosferatu – Eine Symphonie des Grauens']},
    {id: 'w2', group: 'g2', title: 'Die Abenteuer des Prinzen Achmed', year: 1926, kind: 'movie', status: 'unchecked', uploads: 3}]};

(async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-karten-u-'));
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
    const page = await browser.newPage({ viewport: { width: 1400, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1 });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    const json = body => ({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
    const poster = (o, i) => ({...o, poster: o.poster || svg(['#355c7d', '#6c5b7b', '#c06c84', '#2a9d8f', '#e76f51', '#264653'][i % 6], (o.title || '').slice(0, 10))});
    await page.route(/\/api\/watch(\?|$)/, r => r.fulfill(json({...WATCH, continue: WATCH.continue.map(poster), marked: WATCH.marked.map(poster)})));
    await page.route(/\/api\/youtube-abo-videos/, r => r.fulfill(json(ABO)));
    await page.route(/\/api\/kids-image\?job=/, r => r.fulfill({ status: 404, body: '' }));
    await page.route(/\/api\/archive-works/, r => r.fulfill(json(ARCHIVE_WORKS)));
    await page.route(/\/api\/portal-items/, r => r.fulfill(json(ARCHIVE_ITEMS)));
    await page.goto(url);
    await page.waitForFunction(() => !!window.AtlasCards && !!window.AtlasWatch, null, { timeout: 20000 });
    const shot = async (name, selector) => {
      if (!SHOTS) return;
      fs.mkdirSync(SHOTS, { recursive: true });
      await page.locator(selector).first().screenshot({ path: path.join(SHOTS, PREFIX + name + '.png') });
    };
    // 1. Weiterschauen + Merkliste (Dashboard oben)
    await page.evaluate(() => window.atlasShowView('discover'));
    await page.waitForSelector('#atlas-watch:not([hidden])', { timeout: 15000 });
    await page.evaluate(() => { for (const d of document.querySelectorAll('#atlas-watch details')) d.open = true; });
    await page.waitForTimeout(400);
    const watchCount = await page.locator('#atlas-watch article, #atlas-watch .atlas-uc-card').count();
    if (watchCount < 6) problems.push('Merkliste/Weiterschauen: ' + watchCount + ' statt mindestens 6 Karten');
    // K1 (Mac-Befund 0.6.275): eine volle Rasterzeile je Kartengröße, „kompakt“ zeigt mehr
    const rowFill = () => page.evaluate(() => { const row = document.querySelector('#atlas-watch-continue .atlas-watch-row');
      return {shown: row.children.length, tracks: getComputedStyle(row).gridTemplateColumns.split(' ').length}; });
    if (await page.locator('#atlas-watch .atlas-uc-shell').count()) {
      const normal = await rowFill();
      if (normal.shown !== Math.min(12, normal.tracks)) problems.push('Weiterschauen: ' + normal.shown + ' Karten bei ' + normal.tracks + ' Spalten');
      await page.evaluate(() => { document.body.dataset.cardSize = 'compact'; });
      await page.waitForTimeout(600);
      const compact = await rowFill();
      if (!(compact.shown > normal.shown && compact.shown === Math.min(12, compact.tracks))) problems.push('kompakt: ' + JSON.stringify({normal, compact}));
      // 0.6.277 (BEFUND-06276): Statuszeile „… von … gesehen“ in kompakt nicht abgeschnitten
      const cut = await page.evaluate(() => [...document.querySelectorAll('#atlas-watch .atlas-uc-state')].filter(e => e.offsetWidth && e.scrollWidth > e.clientWidth + 1).length);
      if (cut) problems.push('kompakt: ' + cut + ' Statuszeilen abgeschnitten');
      await page.evaluate(() => { document.body.dataset.cardSize = 'normal'; });
      await page.waitForTimeout(600);
      // K2: leere Bildfläche im hellen Design hell
      await page.evaluate(() => { document.documentElement.dataset.theme = 'light'; });
      await page.waitForTimeout(300);
      const bg = await page.evaluate(() => getComputedStyle(document.querySelector('#atlas-watch .atlas-uc-art-empty')).backgroundColor);
      const lum = (bg.match(/\d+/g) || [0, 0, 0]).slice(0, 3).reduce((a, b) => a + Number(b), 0) / 3;
      if (lum < 180) problems.push('helles Design: leere Bildfläche ' + bg);
      await page.evaluate(() => { delete document.documentElement.dataset.theme; });
      const artText = await page.locator('#atlas-watch .atlas-uc-empty-art').first().textContent();
      if (artText !== 'Kein Cover') problems.push('Weiterschauen ohne Bild zeigt „' + artText + '“');
    }
    await shot('1-merkliste-weiterschauen', '#atlas-watch');
    // 2. YouTube → Abos
    await page.evaluate(() => window.AtlasUnifiedCatalog.activate('youtube'));
    await page.waitForTimeout(300);
    await page.locator('[data-cross-kind="abos"]').click();
    await page.waitForSelector('#atlas-abo-shelf:not([hidden]) .abs-channel', { timeout: 15000 });
    await page.waitForTimeout(400);
    const aboCount = await page.locator('#atlas-abo-shelf .abs-tile, #atlas-abo-shelf .atlas-uc-card').count();
    if (aboCount !== 5) problems.push('Abo-Regal: ' + aboCount + ' statt 5 Videos');
    await shot('2-youtube-abos', '#atlas-abo-shelf');
    const aboArt = await page.locator('#atlas-abo-shelf .atlas-uc-empty-art').allTextContents();
    if (aboArt.length && aboArt.some(t => t !== 'Kein Vorschaubild')) problems.push('Abos ohne Bild: Titel doppelt (K3)');
    // 3. Internet Archive – einzelne Uploads
    await page.evaluate(() => window.atlasShowView('portals'));
    await page.locator('.platform-tab[data-platform="archive"]').click();
    await page.waitForFunction(() => document.querySelectorAll('#portal-items article').length > 0, null, { timeout: 15000 })
      .catch(async e => { throw new Error(e.message + ' · Status: ' + await page.locator('#portal-status').textContent() + ' · ' + await page.locator('#portal-items').innerHTML()); });
    await page.waitForTimeout(400);
    const upCount = await page.locator('#portal-items article').count();
    if (upCount !== 3) problems.push('Internet Archive: ' + upCount + ' statt 3 Einträge');
    await shot('3-internet-archive-uploads', '.portal-browser');
    // Karte Variante A: gleiche Höhe in einer Zeile, „Entfernen“ der Merkliste ruft watch-mark, Prüfen öffnet die Karte über die Zeile
    const shells = await page.locator('#portal-items .atlas-uc-shell').count();
    if (shells) {
      const rights = await page.locator('#portal-items .atlas-uc-shell').first().locator('.portal-rights').textContent();
      if (!/Lizenzangabe des Uploaders, nicht geprüft/.test(rights || '')) problems.push('K4: Lizenzvorbehalt nicht sichtbar');
      const arts = await page.locator('#portal-items .atlas-uc-empty-art').allTextContents();
      if (arts.some(t => t !== 'Kein Cover')) problems.push('K6: ' + arts.join(', '));
      const sr = await page.locator('#portal-items a.atlas-uc-ico .atlas-uc-sr').count();
      if (!sr) problems.push('K5: ↗ ohne Text für Bildschirmleser');
    }
    if (shells && shells !== 3) problems.push('Internet Archive: ' + shells + ' von 3 Karten Variante A');
    if (shells) {
      await page.route(/\/api\/portal-archive-detail/, r => r.fulfill(json({detail: {files: [], title: 'Nosferatu'}, probes: {}})));
      await page.locator('#portal-items .atlas-uc-shell').first().locator('.atlas-uc-main').click();
      await page.waitForFunction(() => document.querySelector('#portal-items .atlas-uc-shell')?.classList.contains('atlas-uc-expanded'), null, { timeout: 10000 })
        .catch(() => problems.push('Fassungen prüfen: Karte nicht über die ganze Zeile geöffnet'));
      await page.waitForTimeout(300);
      const label = await page.locator('#portal-items .atlas-uc-shell').first().locator('.atlas-uc-main').textContent();
      if (label !== 'Details erneut öffnen') problems.push('Fassungen prüfen: Knopf zeigt „' + label + '“');
    }
    // 4. Werke (Archive.org)
    await page.selectOption('#portal-view', 'works');
    await page.evaluate(() => document.getElementById('portal-view').dispatchEvent(new Event('change')));
    await page.waitForFunction(() => /Werke/.test(document.getElementById('portal-total')?.textContent || ''), null, { timeout: 15000 });
    await page.waitForTimeout(400);
    const workCount = await page.locator('#portal-items article').count();
    if (await page.locator('#portal-items .atlas-uc-shell .atlas-uc-state').count()) problems.push('K7: Werke mit doppelter Zustandsplakette');
    if (workCount !== 2) problems.push('Werke: ' + workCount + ' statt 2 Einträge');
    await shot('4-werkkatalog-archive', '.portal-browser');
  } catch (e) {
    problems.push('Abbruch: ' + (e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
  }
  if (problems.length) { console.error(problems.join('\n')); process.exit(1); }
  console.log('Karten (Merkliste, Abos, Internet Archive, Werke): ohne Befund' + (SHOTS ? ' · Bilder in ' + SHOTS : ''));
})();
