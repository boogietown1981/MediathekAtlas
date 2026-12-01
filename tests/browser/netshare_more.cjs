/* 0.6.253 – Björn 1.12.2026 20:20: „wenn eine Netzwerkfreigabe einmal erkannt ist …, sollte beim erneuten Hinzufügen nicht alles
   nochmal von vorne losgehen … auch kann man nicht noch einen Ordner tiefer reingehen“.
   Die Netzfreigabe-Endpunkte werden im Browser nachgebildet (kein echter Server); die Freigabe ist ein Testordner, Archivordner
   und Auswahlfenster laufen echt. Prüft: „Weitere …“ auf der Freigabezeile öffnet den Dialog mit Server und Benutzer und
   listet ohne Passwort; schon ganz eingetragene Freigabe ist gekennzeichnet; „Unterordner wählen …“ verbindet ohne Eintragen
   und öffnet das Auswahlfenster in der Freigabe; der Unterordner steht als „Server / Freigabe / Ordner“; bekannte Server.
   Aufruf: node tests/browser/netshare_more.cjs [Ordner für Bildschirmfotos] */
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
const BIG = 21 * 1000 * 1000;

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
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-netshare-'));
  const mounts = path.join(home, 'mounts');
  const serien = path.join(mounts, 'nas-Serien'), filme = path.join(mounts, 'nas-Filme');
  let server, browser;
  const problems = [], listed = [], mountedReq = [];
  try {
    fs.mkdirSync(path.join(home, 'data')); fs.mkdirSync(path.join(home, 'downloads'));
    video(path.join(serien, 'Babylon Berlin', 'Staffel 1', 'Babylon.Berlin.S01E01.mkv'));
    video(path.join(filme, 'Kinder', 'Ostwind (2013)', 'Ostwind (2013).mkv'));
    video(path.join(filme, 'Erwachsene', 'Das Boot (1981)', 'Das Boot (1981).mkv'));
    const shares = [{ id: 'nas.local/Serien', host: 'nas.local', share: 'Serien', user: 'bjoern', guest: false, mountpoint: serien, mounted: true, hanging: false }];
    const state = () => ({ available: true, reason: '', shares, store: 'im Schlüsselbund des Macs', nfs: true, system: 'mac' });
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: path.join(home, 'data'), MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1 });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    await page.route('**/api/netshares', r => r.fulfill({ json: state() }));
    await page.route('**/api/netshares-list', r => { listed.push(JSON.parse(r.request().postData() || '{}')); r.fulfill({ json: { shares: ['Serien', 'Filme', 'Musik'] } }); });
    await page.route('**/api/netshares-mount', async r => {
      const body = JSON.parse(r.request().postData() || '{}'); mountedReq.push(body);
      if (!shares.some(s => s.share === body.share)) shares.push({ id: 'nas.local/' + body.share, host: 'nas.local', share: body.share, user: body.user, guest: false, mountpoint: filme, mounted: true, hanging: false });
      const lokal = await (await fetch(url + 'api/lokal', { headers: { 'X-Atlas-Token': await page.evaluate(() => window.token || '') } })).json().catch(() => ({}));
      r.fulfill({ json: { ...lokal, netshares: state(), mounted: filme, started: false } });
    });
    await page.goto(url);
    await page.waitForFunction(() => typeof window.atlasShowView === 'function' && !!window.AtlasLokal && !!window.AtlasShares, null, { timeout: 20000 });
    await page.evaluate(() => window.atlasShowView('portals'));
    await page.click('.platform-tab[data-platform="lokal"]');
    // Ausgangslage wie bei Björn: die ganze Freigabe „Serien“ ist eingetragen
    await page.evaluate(dir => api('lokal-dirs', { dirs: dir }).then(() => window.AtlasLokal.reload()), serien);
    await page.waitForFunction(() => /nas\.local \/ Serien/.test(document.getElementById('lokal-archive-folders').textContent), null, { timeout: 10000 })
      .catch(async () => problems.push('Freigabezeile fehlt: ' + await page.textContent('#lokal-archive-folders')));
    const more = page.locator('#lokal-archive-folders .lokal-folder-more');
    if (!await more.count()) throw new Error('„Weitere …“ fehlt auf der Freigabezeile');
    await more.first().click();
    await page.waitForSelector('#netshare-dialog[open]', { timeout: 10000 });
    await page.waitForFunction(() => document.querySelectorAll('#ns-shares .picker-item').length === 3, null, { timeout: 10000 })
      .catch(async () => problems.push('Freigaben nicht gleich gelistet: ' + await page.textContent('#ns-status')));
    if (await page.inputValue('#ns-host') !== 'nas.local' || await page.inputValue('#ns-user') !== 'bjoern') problems.push('Server/Benutzer nicht übernommen');
    if (!listed.length || listed[0].password !== '' || listed[0].user !== 'bjoern') problems.push('Liste nicht mit gespeicherter Anmeldung: ' + JSON.stringify(listed));
    const items = await page.$$eval('#ns-shares .picker-item', n => n.map(b => b.textContent));
    if (!/Serien · ganz eingetragen/.test(items.join('|'))) problems.push('Eingetragene Freigabe nicht gekennzeichnet: ' + items.join('|'));
    await page.locator('#ns-shares .picker-item', { hasText: 'Serien' }).click();
    if (!await page.isDisabled('#ns-sub') || !await page.isDisabled('#ns-mount')) problems.push('Ganz eingetragene Freigabe lässt sich erneut einbinden');
    await page.locator('#ns-shares .picker-item', { hasText: 'Filme' }).click();
    if (await page.isDisabled('#ns-sub')) problems.push('„Unterordner wählen …“ bleibt gesperrt');
    if (SHOTS) await page.locator('#netshare-dialog').screenshot({ path: path.join(SHOTS, 'netzfreigabe-weitere.png') });
    await page.click('#ns-sub');
    await page.waitForSelector('#folder-picker[open]', { timeout: 10000 });
    if (!mountedReq.length || mountedReq[0].add !== false || mountedReq[0].share !== 'Filme') problems.push('Einbinden ohne Eintragen fehlt: ' + JSON.stringify(mountedReq));
    await page.waitForFunction(dir => document.getElementById('picker-chosen').textContent === 'Ordner: ' + dir, filme, { timeout: 10000 })
      .catch(async () => problems.push('Auswahlfenster nicht in der Freigabe: ' + await page.textContent('#picker-chosen')));
    await page.locator('#picker-list .picker-dir', { hasText: 'Kinder' }).click();
    await page.waitForFunction(dir => document.getElementById('picker-chosen').textContent === 'Ordner: ' + dir, path.join(filme, 'Kinder'), { timeout: 10000 })
      .catch(async () => problems.push('Unterordner nicht geöffnet: ' + await page.textContent('#picker-chosen')));
    if (SHOTS) await page.locator('#folder-picker').screenshot({ path: path.join(SHOTS, 'netzfreigabe-unterordner.png') });
    await page.click('#picker-ok');
    await page.waitForFunction(() => !document.querySelector('#folder-picker[open]'), null, { timeout: 10000 })
      .catch(async () => problems.push('Auswahlfenster bleibt offen: ' + await page.textContent('#picker-status')));
    const dirs = await page.evaluate(() => window.AtlasLokal.folders());
    if (JSON.stringify(dirs) !== JSON.stringify([serien, path.join(filme, 'Kinder')])) problems.push('Archivordner: ' + JSON.stringify(dirs));
    await page.waitForFunction(() => /nas\.local \/ Filme \/ Kinder/.test(document.getElementById('lokal-archive-folders').textContent), null, { timeout: 10000 })
      .catch(async () => problems.push('Unterordnerzeile: ' + await page.textContent('#lokal-archive-folders')));
    // bekannte Server im Dialog über „Netzfreigabe einbinden“
    await page.click('#lokal-archive-share');
    await page.waitForSelector('#netshare-dialog[open]', { timeout: 10000 });
    const known = await page.textContent('#ns-known');
    if (!/nas\.local \(bjoern\)/.test(known) || await page.locator('#ns-known .picker-root').count() !== 1) problems.push('Bekannte Server: ' + known);
    if (SHOTS) await page.locator('#netshare-dialog').screenshot({ path: path.join(SHOTS, 'netzfreigabe-bekannt.png') });
    await page.keyboard.press('Escape');
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Netzfreigabe: „Weitere …“ mit gespeicherter Anmeldung, Unterordner per Auswahlfenster, bekannte Server');
})();
