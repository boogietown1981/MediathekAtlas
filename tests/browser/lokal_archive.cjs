/* 0.6.151: Lokale Filmarchive (lokal.py, web/lokal_archive.js).
   Legt einen „Freigabe“-Ordner mit Filmen (einer mit NFO) und einer Serie an, startet MediathekAtlas ohne Hintergrunddienste
   und prüft in Chromium: Einstellungen → „Lokale Filmarchive“ Ordner eintragen, Speichern & einlesen, Stand; Katalog →
   Quelle „Lokales Archiv“ mit Kacheln „⬇ Geladen“, Titelseite, Abspielquelle; fremde Pfade werden abgelehnt.
   Aufruf: node tests/browser/lokal_archive.cjs [Ordner für Bildschirmfotos] */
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
const BIG = 21 * 1000 * 1000;   // über lokal.MIN_SIZE, als dünn belegte Datei
const NFO = '<movie><title>Das Boot</title><year>1981</year><plot>U-96 im Atlantik.</plot><genre>Drama</genre>' +
  '<uniqueid type="imdb">tt0082096</uniqueid></movie>';

function video(file) { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, ''); fs.truncateSync(file, BIG); }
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
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-lokal-'));
  const share = path.join(home, 'Freigabe');
  let server, browser;
  const problems = [];
  try {
    fs.mkdirSync(path.join(home, 'data')); fs.mkdirSync(path.join(home, 'downloads'));
    video(path.join(share, 'Filme', 'Das Boot (1981)', 'Das.Boot.1981.German.1080p.mkv'));
    fs.writeFileSync(path.join(share, 'Filme', 'Das Boot (1981)', 'Das.Boot.1981.German.1080p.nfo'), NFO);
    video(path.join(share, 'Filme', 'Lola.rennt.1998.720p.mp4'));
    video(path.join(share, 'Serien', 'Babylon Berlin', 'Staffel 1', 'Babylon.Berlin.S01E01.mkv'));
    video(path.join(share, 'Serien', 'Babylon Berlin', 'Staffel 1', 'Babylon.Berlin.S01E02.mkv'));
    // 0.6.153 (Mac-Prüfung 0.6.151): „sample.mkv“ im Filmordner ist kein zweiter Film
    video(path.join(share, 'Filme', 'Das Boot (1981)', 'sample.mkv'));
    // echte MKV (1 min) zum Spulen im umgewandelten Strom, wenn ffmpeg da ist
    let mkv = '';
    try {
      mkv = path.join(share, 'Filme', 'Nosferatu.1922.German.1080p.BluRay.x264-TEST.mkv');
      execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=25', '-f', 'lavfi', '-i', 'sine=frequency=440',
        '-t', '60', '-vf', 'noise=alls=40:allf=t', '-c:v', 'libx264', '-preset', 'ultrafast', '-b:v', '4000k', '-c:a', 'aac', '-shortest', mkv], { stdio: 'ignore' });
      if (fs.statSync(mkv).size < BIG) { fs.rmSync(mkv); mkv = ''; }
    } catch (e) { mkv = ''; }
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: path.join(home, 'data'), MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1 });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    await page.goto(url);
    await page.waitForFunction(() => typeof window.atlasShowView === 'function' && !!window.AtlasLokal, null, { timeout: 20000 });
    // 0.6.174: Einstellungen verweisen auf Plattformen → „Lokale Medien“
    await page.evaluate(() => window.atlasShowView('settings'));
    if (!await page.locator('#library_dirs ~ .picker-open').count()) problems.push('Bibliotheksordner ohne „Ordner auswählen …“');
    if (!await page.locator('#mesh_dir ~ .picker-open').count()) problems.push('Verbundordner ohne „Ordner auswählen …“');
    await page.locator('#storage-locations-panel > summary').click();
    await page.waitForFunction(() => document.querySelectorAll('#storage-locations-list .picker-open').length >= 3, null, { timeout: 10000 })
      .catch(() => problems.push('Speicherorte ohne „Ordner auswählen …“'));
    await page.locator('#lokal-archive-settings > summary').click();
    await page.click('#lokal-archive-goto');
    await page.waitForFunction(() => document.getElementById('portals').dataset.platform === 'lokal' &&
      document.getElementById('lokal').offsetParent !== null, null, { timeout: 10000 })
      .catch(() => problems.push('Verweis führt nicht zu Plattformen → Lokale Medien'));
    await page.waitForFunction(() => /Noch kein Archivordner/.test(document.getElementById('lokal-archive-status').textContent), null, { timeout: 10000 })
      .catch(() => problems.push('Startzustand ohne Ordner fehlt'));
    // Rückfall Tippen: relativer Pfad wird abgelehnt
    await page.locator('#lokal-archive-manual > summary').click();
    await page.fill('#lokal-archive-dirs', 'Filme');
    await page.click('#lokal-archive-save');
    await page.waitForFunction(() => /absolute Pfade/.test(document.body.innerText), null, { timeout: 10000 })
      .catch(() => problems.push('Kein Hinweis bei relativem Pfad'));
    await page.fill('#lokal-archive-dirs', '');
    await page.evaluate(() => { delete document.getElementById('lokal-archive-dirs').dataset.dirty; });
    // Auswahlfenster: zum Testordner, „Freigabe“ anklicken, wählen
    await page.click('#lokal-archive-pick');
    await page.waitForSelector('#folder-picker[open]', { timeout: 10000 });
    await page.waitForFunction(() => document.querySelectorAll('#picker-roots .picker-root').length > 0, null, { timeout: 10000 })
      .catch(() => problems.push('Auswahlfenster ohne Orte'));
    await page.locator('#folder-picker .picker-type > summary').click();
    // 0.6.175: „/“ wird abgelehnt, das Fenster bleibt dabei offen und zeigt die Meldung
    await page.fill('#picker-path', '/');
    await page.click('#picker-go');
    await page.waitForFunction(() => document.getElementById('picker-chosen').textContent === 'Ordner: /', null, { timeout: 10000 })
      .catch(async () => problems.push('„/“ nicht geöffnet: ' + await page.textContent('#picker-chosen')));
    await page.click('#picker-ok');
    await page.waitForFunction(() => /ganzes Laufwerk/.test(document.getElementById('picker-status').textContent), null, { timeout: 10000 })
      .catch(async () => problems.push('Meldung bei „/“ im Fenster: ' + await page.textContent('#picker-status')));
    if (!await page.locator('#folder-picker[open]').count()) problems.push('Auswahlfenster schließt bei „/“');
    await page.fill('#picker-path', home);
    await page.click('#picker-go');
    await page.waitForFunction(() => [...document.querySelectorAll('#picker-list .picker-dir')].map(b => b.textContent).join('|').includes('Freigabe'),
      null, { timeout: 10000 }).catch(async () => problems.push('Auswahlfenster zeigt den Testordner nicht: ' + await page.textContent('#picker-status')));
    const crumbs = await page.$$eval('#picker-crumbs .picker-crumb', n => n.map(b => b.textContent));
    if (crumbs[0] !== '/' || crumbs[crumbs.length - 1] !== path.basename(home)) problems.push('Pfadleiste: ' + crumbs.join(' › '));
    await page.locator('#picker-list .picker-dir', { hasText: 'Freigabe' }).click();
    await page.waitForFunction(dir => document.getElementById('picker-chosen').textContent === 'Ordner: ' + dir, share, { timeout: 10000 })
      .catch(async () => problems.push('Gewählter Ordner: ' + await page.textContent('#picker-chosen')));
    if (SHOTS) await page.locator('#folder-picker').screenshot({ path: path.join(SHOTS, 'ordner-auswahl.png') });
    await page.click('#picker-ok');
    await page.waitForFunction(() => !document.querySelector('#folder-picker[open]'), null, { timeout: 10000 })
      .catch(() => problems.push('Auswahlfenster bleibt nach „Diesen Ordner wählen“ offen'));
    await page.waitForFunction(() => /[23] Filme/.test(document.getElementById('lokal-archive-status').textContent), null, { timeout: 30000 })
      .catch(async () => problems.push('Stand nach dem Einlesen: ' + await page.textContent('#lokal-archive-status')));
    const status = await page.textContent('#lokal-archive-status');
    if (!/1 Serien mit 2 Folgen/.test(status) || !/1 mit NFO-Datei/.test(status)) problems.push('Stand: ' + status);
    const films = mkv ? 3 : 2;
    if (!new RegExp(films + ' Filme').test(status)) problems.push('sample.mkv als Film gezählt? ' + status);
    const folder = await page.textContent('#lokal-archive-folders');
    if (!folder.includes(share) || !/[45] Videos/.test(folder)) problems.push('Ordnerzeile: ' + folder);
    if (await page.inputValue('#lokal-archive-dirs') !== share) problems.push('Eingetragene Ordner: ' + await page.inputValue('#lokal-archive-dirs'));
    if (!await page.locator('#lokal-archive-folders .lokal-folder-remove').count()) problems.push('Ordnerzeile ohne „Entfernen“');
    // Dateimodus mit Endungsfilter (z. B. „Datei suchen …“ beim Neu-Verknüpfen)
    const picked = await page.evaluate(dir => {
      const done = window.AtlasFolderPicker.open({ mode: 'file', exts: ['nfo'], start: dir });
      return new Promise(resolve => {
        const tick = () => {
          const files = [...document.querySelectorAll('#picker-list .picker-file')];
          if (!files.length) return setTimeout(tick, 100);
          resolve({ files: files.map(b => b.textContent), dirs: document.querySelectorAll('#picker-list .picker-dir').length, done });
        };
        tick();
      }).then(async r => { document.querySelector('#picker-list .picker-file').click(); document.getElementById('picker-ok').click(); return { ...r, chosen: await done }; });
    }, path.join(share, 'Filme', 'Das Boot (1981)'));
    if (picked.files.length !== 1 || !/\.nfo$/.test(picked.files[0]) || !picked.chosen.endsWith('.nfo')) problems.push('Dateimodus: ' + JSON.stringify(picked));
    if (SHOTS) await page.locator('#lokal').screenshot({ path: path.join(SHOTS, 'lokale-medien.png') });
    // Katalog → Lokales Archiv
    await page.evaluate(() => window.atlasShowView('discover'));
    await page.locator('[data-catalog-source="lokal"]').click();
    await page.waitForFunction(() => [...document.querySelectorAll('#atlas-cross-items .atlas-uc-card')].some(n => /Das Boot/.test(n.textContent)),
      null, { timeout: 30000 }).catch(() => problems.push('Katalog: Das Boot fehlt'));
    const cards = await page.$$eval('#atlas-cross-items .atlas-uc-card', n => n.map(c => c.textContent));
    if (cards.length !== films) problems.push('Katalog-Kacheln: ' + cards.length);
    if (!cards.every(t => /Geladen/.test(t))) problems.push('Kacheln ohne „Geladen“: ' + cards.join(' | '));
    // 0.6.194: Karte „Lokale Medien“ im Dashboard mit Bestand und „Jetzt einlesen“
    await page.waitForFunction(() => { const h = document.getElementById('atlas-lokal-dashboard'); return h && !h.hidden && /Lokale Medien/.test(h.textContent) && /Jetzt einlesen|Wird eingelesen/.test(h.textContent); },
      null, { timeout: 15000 }).catch(() => problems.push('Dashboard: Karte „Lokale Medien“ fehlt'));
    if (SHOTS) await page.screenshot({ path: path.join(SHOTS, 'lokal-katalog.png') });
    // Titelseite
    await page.locator('#atlas-cross-items .atlas-uc-card', { hasText: 'Das Boot' }).first().locator('button', { hasText: 'Details' }).click();
    await page.waitForFunction(() => document.body.innerText.includes('U-96 im Atlantik'), null, { timeout: 15000 })
      .catch(() => problems.push('Titelseite ohne Beschreibung aus der NFO'));
    const text = await page.evaluate(() => document.body.innerText);
    if (!text.includes('Lokales Archiv')) problems.push('Titelseite nennt die Quelle nicht');
    if (SHOTS) await page.screenshot({ path: path.join(SHOTS, 'lokal-titel.png') });
    // Abspielquelle und Schutz
    const result = await page.evaluate(async () => {
      const list = await window.api('unified?' + new URLSearchParams({ kind: 'movies', only: 'lokal' }));
      const id = list.items.find(i => i.title === 'Das Boot').offers[0].item.id;
      const play = await window.api('play?lokal=' + id);
      let bad = '';
      try { await window.api('play?lokal=f' + '0'.repeat(20)); } catch (e) { bad = e.message; }
      return { origin: play.origin, src: play.src, bad };
    });
    if (result.origin !== 'local' || !/lokal=/.test(result.src)) problems.push('Abspielquelle: ' + JSON.stringify(result));
    if (!/nicht im lokalen Archiv/.test(result.bad)) problems.push('Unbekannter Titel nicht abgelehnt: ' + result.bad);
    // 0.6.153: MKV im umgewandelten Strom – Gesamtdauer stimmt, Spulen über die Leiste des Players
    if (!mkv) console.log('Hinweis: ohne ffmpeg – MKV-Spulen nicht geprüft');
    if (mkv) {
      const id = await page.evaluate(async () => (await window.api('unified?' + new URLSearchParams({ kind: 'movies', only: 'lokal' })))
        .items.find(i => i.title === 'Nosferatu').offers[0].item.id);
      await page.evaluate(id => window.playLokal(id, 'Nosferatu'), id);
      await page.waitForFunction(() => document.getElementById('player-video').currentTime > 0.5, null, { timeout: 30000 })
        .catch(() => problems.push('MKV startet nicht'));
      const max = await page.$eval('#player-seek', s => Number(s.max));
      if (Math.abs(max - 60) > 2) problems.push('MKV-Dauer im Player: ' + max);
      await page.$eval('#player-seek', s => { s.value = 30; s.dispatchEvent(new Event('input')); s.dispatchEvent(new Event('change')); });
      await page.waitForFunction(() => /^0:3\d/.test(document.getElementById('player-time').textContent), null, { timeout: 20000 })
        .catch(async () => problems.push('MKV spulen auf 0:30: ' + await page.textContent('#player-time')));
      await page.keyboard.press('Escape');
    }
    // Serie: Folgen
    await page.evaluate(() => window.atlasShowView('discover'));
    await page.locator('[data-cross-kind="series"]').click();
    await page.waitForFunction(() => [...document.querySelectorAll('#atlas-cross-items .atlas-uc-card')].some(n => /Babylon Berlin/.test(n.textContent)),
      null, { timeout: 30000 }).catch(() => problems.push('Serie fehlt im Katalog'));
    // 0.6.175 (Mac-Prüfung 0.6.174): nach „Entfernen“ verschwindet die Ordnerzeile sofort
    await page.evaluate(() => window.atlasShowView('portals'));
    await page.click('.platform-tab[data-platform="lokal"]');
    await page.waitForSelector('#lokal-archive-folders .lokal-folder-remove', { timeout: 10000 });
    page.once('dialog', d => d.accept());
    await page.click('#lokal-archive-folders .lokal-folder-remove');
    await page.waitForFunction(() => /Noch kein Archivordner/.test(document.getElementById('lokal-archive-status').textContent), null, { timeout: 10000 })
      .catch(async () => problems.push('Stand nach Entfernen: ' + await page.textContent('#lokal-archive-status')));
    if (await page.locator('#lokal-archive-folders li').count()) problems.push('Entfernter Ordner steht noch in der Liste: ' + await page.textContent('#lokal-archive-folders'));
    const tip = await page.getAttribute('[data-catalog-source="lokal"]', 'title');
    if (!/Plattformen → Lokale Medien/.test(tip)) problems.push('Quellen-Knopf verweist auf: ' + tip);
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK lokale Medien: Plattform-Reiter, Auswahlfenster (Ordner/Datei), Einlesen, Katalog, Titelseite, Abspielquelle');
})();
