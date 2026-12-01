/* 0.6.178: Katalogkarten Variante A (Björn 29.11.2026: „variante a“, entwuerfe/katalogkarten/UMSETZUNG-VARIANTE-A.md).
   Startet MediathekAtlas ohne Hintergrunddienste, baut im Browser Karten für die 15 Fälle (Download-Aufträge über eine
   nachgebildete Antwort von /api/<quelle>-downloads) und prüft bei 235 px Kartenbreite (Raster-Minimum der App):
   jede Karte gleich hoch, genau eine Zustandszeile mit dem erwarteten Text und Ton, Speicherfeld-Zustand, Hauptknopf,
   keine Klappliste „Auch bei“, „+N“ öffnet die weiteren Anbieter, Hauptknopf und Titel nicht über den Rand.
   Aufruf: node tests/browser/catalog_cards.cjs [Ordner für Bildschirmfotos] */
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
function freePort() { return new Promise(r => { const s = net.createServer(); s.listen(0, () => { const p = s.address().port; s.close(() => r(p)); }); }); }
async function waitFor(url, seconds) {
  for (let i = 0; i < seconds * 4; i++) { try { const r = await fetch(url); if (r.ok) return; } catch (e) { /* startet */ } await new Promise(r => setTimeout(r, 250)); }
  throw new Error('Server startet nicht');
}

(async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-karten-'));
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
    const page = await browser.newPage({ viewport: { width: 1500, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1 });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    await page.goto(url);
    await page.waitForFunction(() => !!window.AtlasCards && !!window.AtlasOffline?.card, null, { timeout: 20000 });
    await page.evaluate(() => window.atlasShowView('discover'));
    await page.waitForSelector('#atlas-cross-items', { state: 'visible', timeout: 20000 });
    const result = await page.evaluate(async () => {
      const now = Date.now() / 1000, D = 86400;
      const JOBS = {pluto: {q1: {state: 'queued'}, d1: {state: 'downloading', received: 312 * 1048576, total: 890 * 1048576},
                            t1: {state: 'tagging'}, f1: {state: 'error', error: 'HTTP 403'}},
                    justwatch: {n1: {state: 'queued', not_before: now + 3600}},
                    rakuten: {o1: {state: 'done', offline_until: now + 28 * D, days_left: 28}, o2: {state: 'done', offline_until: now + 2 * D, days_left: 2}},
                    netzkino: {}};
      const real = window.api;
      window.api = async (u, body) => {
        const m = /^(\w+)-downloads\?ids=(.*)$/.exec(u);
        if (m && JOBS[m[1]] !== undefined) {
          const ids = decodeURIComponent(m[2]).split(','), items = [];
          ids.forEach((id, n) => { const j = JOBS[m[1]][id]; if (j) items.push({id: n + 1, [m[1] + '_id']: id, ...j}); });
          return {items, offline_days: 30, ffmpeg: m[1] !== 'netzkino'};
        }
        if (m) return {items: [], offline_days: 30};
        return real(u, body);
      };
      const C = window.AtlasCards;
      const desc = 'Eine längere Beschreibung des Titels, damit drei Zeilen gefüllt sind und die Ellipse am Ende greift, auch bei schmalen Karten.';
      const pl = (src, id, extra) => C.portalRow({id, title: extra?.title || 'Ein Film mit einem recht langen Titel, der umbricht', year: 2019, kind: 'movie', playable: 1,
        summary: desc, categories: ['Drama', 'Komödie'], score: {value: 7.8, source: 'IMDb', votes: 20000}, lang: 'UT DE · AD', ...extra}, src);
      const med = (id, extra) => C.mediathekRow({work_id: id, metadata: {title: 'Bretonisches Gold', kind: 'movie', year: 2015, genres: ['Krimi'], description: desc},
        source: {title: 'Bretonisches Gold – Kommissar Dupin', channel: 'Das Erste'}, available: true,
        links: [{url: 'https://media.example.org/a.mp4', supported: true, label: 'HD'}], ...extra});
      const cases = [
        ['ARD dauerhaft', {offers: [med('m1')]}, /^☁ Speicherbar · dauerhaft$/, '', true],
        ['ARD geladen', {offers: [med('m2', {downloaded: true})]}, /^✓ Geladen · dauerhaft$/, 'ok', false],
        ['Pluto 30 Tage', {offers: [pl('pluto', 'p0')]}, /^☁ Speicherbar · 30 Tage$/, '', true],
        ['Private Kopie', {offers: [pl('servustv', 's0')]}, /^☁ Private Kopie · 30 Tage$/, '', true],
        ['Warteschlange', {offers: [pl('pluto', 'q1')]}, /^⋯ In der Warteschlange$/, 'busy', true],
        ['Lädt', {offers: [pl('pluto', 'd1')]}, /^⬇ Lädt · 312 MiB \/ 890 MiB$/, 'busy', true],
        ['MKV', {offers: [pl('pluto', 't1')]}, /^⚙ MKV wird erstellt …$/, 'busy', true],
        ['Nacht', {offers: [pl('justwatch', 'n1', {playable: 0, night: true})]}, /^🌙 Vorgemerkt ab \d\d:\d\d Uhr$/, 'night', true],
        ['Offline 28', {offers: [pl('rakuten', 'o1')]}, /^✓ Offline bis \d\d\.\d\d\. · 28 Tage$/, 'ok', false],
        ['Läuft ab', {offers: [pl('rakuten', 'o2')]}, /^⏳ Offline noch 2 Tage · bis \d\d\.\d\d\.$/, 'soon', false],
        ['Fehler', {offers: [pl('pluto', 'f1')]}, /^⚠ Fehlgeschlagen: HTTP 403$/, 'warn', true],
        ['Nur Link', {offers: [pl('joyn', 'j1', {playable: 1, web_url: 'https://www.joyn.de/filme/x'})]}, /^↗ Nur beim Anbieter abspielbar$/, '', false],
        ['DRM', {offers: [pl('justwatch', 'jw', {playable: 0, web_url: 'https://www.justwatch.com/de/Film/x'})]}, /^🔒 Kopiergeschützt · nur online$/, '', false],
        ['ffmpeg fehlt', {offers: [C.netzkinoRow({id: 'c'.repeat(32), title: 'Netzkino-Film', media_type: 'movie', genres: 'Drama'})]}, /^⚠ ffmpeg fehlt/, 'warn', false],
        ['Serie', {offers: [pl('pluto', 'se', {kind: 'series', title: 'Eine Serie'})]}, /^☰ Folgen einzeln speicherbar$/, '', false],
        ['Mehrere', {offers: [pl('pluto', 'q1'), pl('rakuten', 'o1'), med('m3')]}, /^✓ Offline bis/, 'ok', false],
      ];
      const grid = document.getElementById('atlas-cross-items');
      grid.replaceChildren(); grid.style.width = '235px'; grid.style.gridTemplateColumns = '235px';
      const cards = cases.map(([name, item]) => { const c = C.card(item); c.dataset.case = name; grid.append(c); return c; });
      await new Promise(r => setTimeout(r, 1500));
      const out = [];
      for (let i = 0; i < cases.length; i++) {
        const [name, , re, tone, active] = cases[i], c = cards[i];
        const states = c.querySelectorAll(':scope > .atlas-uc-body > .atlas-uc-state'), st = states[0], field = c.querySelector(':scope > .atlas-uc-body > .atlas-uc-actions .atlas-uc-save');
        const main = c.querySelector(':scope > .atlas-uc-body > .atlas-uc-actions .atlas-uc-main'), h3 = c.querySelector('h3');
        out.push({name, height: Math.round(c.getBoundingClientRect().height), width: Math.round(c.getBoundingClientRect().width), states: states.length,
          text: st?.textContent || '', ok: re.test(st?.textContent || ''), tone: (st?.className.match(/atlas-uc-state-(\w+)/) || [, ''])[1], wantTone: tone,
          field: field ? !field.disabled : null, wantField: active, main: main?.textContent || '', mainCut: main ? main.scrollWidth > main.clientWidth + 1 : true,
          titleLines: h3 ? Math.round(h3.getBoundingClientRect().height / parseFloat(getComputedStyle(h3).lineHeight)) : 0,
          details: !!c.querySelector('details'), plus: c.querySelector('.atlas-uc-plus')?.textContent || '',
          icons: [...c.querySelectorAll(':scope > .atlas-uc-body > .atlas-uc-actions .atlas-uc-ico')].map(b => Math.round(b.getBoundingClientRect().width)),
          bodyOverflow: c.querySelector('.atlas-uc-body').scrollWidth > c.querySelector('.atlas-uc-body').clientWidth + 1});
      }
      const multi = cards[cards.length - 1], plus = multi.querySelector('.atlas-uc-plus'); plus.click();
      await new Promise(r => setTimeout(r, 100));
      const pop = multi.querySelector('.atlas-uc-pop');
      return {out, pop: {open: !pop.hidden, names: [...pop.querySelectorAll('.atlas-uc-alt-name')].map(b => b.textContent)}};
    });
    if (SHOTS) {
      await page.evaluate(() => { const g = document.getElementById('atlas-cross-items'); g.style.width = '1500px'; g.style.gridTemplateColumns = 'repeat(6,235px)'; window.scrollTo(0, 0); });
      await page.locator('#atlas-cross-items').screenshot({ path: path.join(SHOTS, 'katalogkarten-235px.png') });
    }
    const heights = new Set(result.out.map(r => r.height));
    if (heights.size !== 1) problems.push('Kartenhöhen ungleich: ' + result.out.map(r => r.name + ' ' + r.height).join(', '));
    for (const r of result.out) {
      if (r.width !== 235) problems.push(r.name + ': Breite ' + r.width);
      if (r.states !== 1) problems.push(r.name + ': ' + r.states + ' Zustandszeilen');
      if (!r.ok) problems.push(r.name + ': Zustand „' + r.text + '“');
      if (r.tone !== r.wantTone) problems.push(r.name + ': Ton ' + r.tone + ' statt ' + r.wantTone);
      if (r.field !== r.wantField) problems.push(r.name + ': Speicherfeld ' + (r.field ? 'aktiv' : 'aus'));
      if (r.mainCut) problems.push(r.name + ': Hauptknopf abgeschnitten „' + r.main + '“');
      if (r.titleLines > 2) problems.push(r.name + ': Titel ' + r.titleLines + ' Zeilen');
      if (r.details) problems.push(r.name + ': Klappliste vorhanden');
      if (r.icons.length !== 3 || r.icons.some(w => w !== 34)) problems.push(r.name + ': Icon-Felder ' + r.icons.join(','));
      if (r.bodyOverflow) problems.push(r.name + ': Inhalt breiter als die Karte');
    }
    const byName = Object.fromEntries(result.out.map(r => [r.name, r]));
    if (byName['Mehrere'].plus !== '+2') problems.push('„+N“: ' + byName['Mehrere'].plus);
    if (!result.pop.open || result.pop.names.join('|') !== 'Rakuten TV|ARD, ZDF & Co.') problems.push('Anbieter-Popover: ' + JSON.stringify(result.pop));
    if (!/Ansehen/.test(byName['Pluto 30 Tage'].main) || !/Folgen/.test(byName['Serie'].main) || !/↗/.test(byName['Nur Link'].main)) problems.push('Hauptknöpfe: ' + result.out.map(r => r.main).join(' | '));
    if (SHOTS) fs.writeFileSync(path.join(SHOTS, 'katalogkarten.json'), JSON.stringify(result, null, 1));
    // 0.6.180 (Mac-Prüfung 0.6.178: Seite 2.180 px bei 1.265 px Fenster wegen der Weiterschauen-Reihe)
    await page.setViewportSize({ width: 1265, height: 900 });
    const wide = await page.evaluate(() => {
      const discover = document.getElementById('atlas-watch')?.parentElement || document.querySelector('#discover, [data-view="discover"], main');
      const box = document.getElementById('atlas-watch') || document.createElement('section');
      box.id = 'atlas-watch'; box.hidden = false; box.innerHTML = '';
      const group = document.createElement('details'); group.className = 'atlas-watch-group'; group.open = true;
      group.innerHTML = '<summary><strong>Weiterschauen</strong></summary>';
      const row = document.createElement('div'); row.className = 'atlas-watch-row';
      for (let i = 0; i < 12; i++) { const t = document.createElement('article'); t.className = 'atlas-watch-tile'; t.innerHTML = '<div class="atlas-watch-art"></div><div class="atlas-watch-text"><strong>Titel ' + i + '</strong></div>'; row.append(t); }
      group.append(row); box.append(group);
      if (!box.isConnected) (document.getElementById('atlas-cross-items')?.closest('section') || discover || document.body).prepend(box);
      return { page: document.documentElement.scrollWidth, window: window.innerWidth, row: row.scrollWidth > row.clientWidth };
    });
    if (wide.page > wide.window + 1 || !wide.row) problems.push('Weiterschauen macht die Seite breiter: ' + JSON.stringify(wide));
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Katalogkarten Variante A: 16 Fälle bei 235 px, gleiche Höhe, eine Zustandszeile, Speicherfeld, +N');
})();
