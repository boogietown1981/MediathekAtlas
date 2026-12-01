/* 0.6.199 (Björn 30.11.: „Filme mit mehr als einer Datei kennzeichnen“): Kachel mit zwei Dateien zeigt „⧉ 2 Dateien“ am Cover
   (Tooltip mit den Fassungen); „Entdecken → Mehrere Dateien“ nur unter „Lokales Archiv“ und zeigt nur solche Kacheln.
   Aufruf: node tests/browser/lokal_versions.cjs */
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

(async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-lokal-v-'));
  const share = path.join(home, 'Freigabe');
  const problems = [];
  let server, browser;
  try {
    video(path.join(share, 'Filme', 'Lola.rennt.1998.720p.mp4'));
    video(path.join(share, 'Filme', 'Lola.rennt.1998.1080p.mkv'), BIG * 2);
    video(path.join(share, 'Filme', 'Das.Boot.1981.German.1080p.mkv'));
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: path.join(home, 'data'), MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    await page.goto(url);
    await page.waitForFunction(() => typeof window.atlasShowView === 'function' && typeof window.api === 'function', null, { timeout: 20000 });
    await page.evaluate(dir => window.api('lokal-dirs', { dirs: dir }), share);
    await page.waitForFunction(async () => (await window.api('lokal-platform')).movies === 3 && !(await window.api('lokal-platform')).running,
      null, { timeout: 30000, polling: 500 }).catch(() => problems.push('Einlesen nicht fertig'));
    await page.evaluate(() => window.atlasShowView('discover'));
    await page.click('[data-catalog-source="lokal"]');
    const chip = page.locator('#atlas-cross-items .atlas-uc-card', { hasText: 'Lola' }).locator('.atlas-uc-files');
    await chip.waitFor({ timeout: 20000 }).catch(() => problems.push('Kein Abzeichen „Dateien“ an der Lola-Kachel'));
    if (await chip.count()) {
      if (!/2 Dateien/.test(await chip.textContent())) problems.push('Abzeichen: ' + await chip.textContent());
      if (!/1080p/.test(await chip.getAttribute('title') || '')) problems.push('Tooltip ohne Fassungen: ' + await chip.getAttribute('title'));
    }
    if (await page.locator('#atlas-cross-items .atlas-uc-card', { hasText: 'Das Boot' }).locator('.atlas-uc-files').count())
      problems.push('Abzeichen an einer Kachel mit nur einer Datei');
    if (await page.$eval('#atlas-cross-collection option[value="mehrfach"]', o => o.hidden)) problems.push('„Mehrere Dateien“ unter Lokales Archiv verborgen');
    await page.selectOption('#atlas-cross-collection', 'mehrfach');
    await page.waitForFunction(() => {
      const t = [...document.querySelectorAll('#atlas-cross-items .atlas-uc-card')].map(n => n.textContent);
      return t.length === 1 && /Lola/.test(t[0]);
    }, null, { timeout: 20000 }).catch(async () => problems.push('Auswahl „Mehrere Dateien“: ' +
      (await page.$$eval('#atlas-cross-items .atlas-uc-card h3', n => n.map(x => x.textContent))).join(' | ')));
    // 0.6.202 (Mac-Prüfung 0.6.201): zwei gesehene Fassungen = ein Eintrag unter Weiterschauen, zuletzt gesehene führt
    const watch = await page.evaluate(async () => {
      const lola = (await window.api('unified?' + new URLSearchParams({ kind: 'movies', only: 'lokal' }))).items.find(i => /Lola/.test(i.title));
      const item = lola.offers[0].item, ids = item.versions.map(v => v.id), info = { title: 'Lola rennt', source: 'lokal', kind: 'movie' };
      const other = ids.find(id => id !== item.id);
      await window.api('watch-progress', { key: 'lokal:' + item.id, pos: 176, duration: 4800, info });
      await new Promise(r => setTimeout(r, 1100));
      await window.api('watch-progress', { key: 'lokal:' + other, pos: 70, duration: 4800, info });
      const w = await window.api('watch');
      return { entries: w.continue.filter(e => /Lola/.test(e.title)).map(e => e.key), other, tile: item.id,
               tilePos: (w.progress['lokal:' + item.id] || {}).pos };
    });
    if (watch.entries.length !== 1 || watch.entries[0] !== 'lokal:' + watch.other) problems.push('Weiterschauen: ' + JSON.stringify(watch));
    if (watch.tilePos !== 70) problems.push('Fortschritt der Kachel nicht von der zuletzt gesehenen Fassung: ' + JSON.stringify(watch));
    const left = await page.evaluate(async key => {
      await window.api('watch-forget', { key });
      return (await window.api('watch')).continue.filter(e => /Lola/.test(e.title)).length;
    }, 'lokal:' + watch.other);
    if (left) problems.push('„Entfernen“ lässt eine andere Fassung unter Weiterschauen stehen');
    await page.click('[data-catalog-source="all"]');
    if (!await page.$eval('#atlas-cross-collection option[value="mehrfach"]', o => o.hidden)) problems.push('„Mehrere Dateien“ unter „Alle“ sichtbar');
    if (await page.inputValue('#atlas-cross-collection') === 'mehrfach') problems.push('Auswahl „Mehrere Dateien“ bleibt bei „Alle“ stehen');
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK lokale Fassungen: Abzeichen „2 Dateien“ mit Tooltip, Auswahl „Mehrere Dateien“ nur unter Lokales Archiv, ein Eintrag unter Weiterschauen');
})();
