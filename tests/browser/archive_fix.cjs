/* Bestandsaufnahme Archive Media L1/L2: „Zuordnung korrigieren“ an einem Archive.org-Upload – Vorschau ohne Speichern,
   Übernehmen, Zurücknehmen; ein Trailer steht als „Nicht als Film/Serie eingeordnet“ da.
   Aufruf: node tests/browser/archive_fix.cjs */
'use strict';
const { spawn, execFileSync } = require('child_process');
const fs = require('fs');
const net = require('net');
const os = require('os');
const path = require('path');
const { chromium } = require('playwright');

const ROOT = path.resolve(__dirname, '..', '..');
const PY = process.env.PYTHON || 'python3';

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
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-iafix-'));
  const data = path.join(home, 'data');
  const problems = [];
  let server, browser;
  try {
    fs.mkdirSync(data, { recursive: true });
    execFileSync(PY, ['-c', [
      'import sys,sqlite3,pathlib;sys.path.insert(0,".");import portal_sources',
      'c=sqlite3.connect(str(pathlib.Path(sys.argv[1])/"catalog.db"));c.row_factory=sqlite3.Row;portal_sources.initialize(c)',
      'rows=[portal_sources.entry("internet_archive",i,t,"https://archive.org/details/"+i) for i,t in (("notld","Night of the Living Dead (1968)"),("notld2","NOTLD 1968 full"),("surr","The Surrogate (1984) Trailer"))]',
      'portal_sources.save(c,rows);c.commit();c.close()'].join('\n'), data], { cwd: ROOT, env: { ...process.env, MEDIATHEKATLAS_HOME: data } });
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: data, MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    await page.goto(url);
    await page.click('button.nav[data-view="portals"]');
    await page.click('.platform-tab[data-platform="archive"]');
    await page.selectOption('#portal-language', 'all').catch(() => {});
    await page.click('#portal-filter-run');
    const card = title => page.locator('#portal-items .atlas-uc-card, #portal-items article').filter({ hasText: title }).first();
    await card('NOTLD 1968 full').waitFor({ timeout: 20000 });
    const trailer = await card('The Surrogate').locator('summary').innerText();
    if (!/Nicht als Film\/Serie eingeordnet/.test(trailer)) problems.push('Trailer nicht eingeordnet: ' + trailer);

    const box = card('NOTLD 1968 full').locator('details.archive-fix');
    await box.locator('summary').click();
    const form = box.locator('form.archive-fix-form');
    await form.waitFor({ timeout: 10000 });
    await form.locator('input[type="text"]').fill('Night of the Living Dead');
    await form.locator('input[type="number"]').first().fill('1968');
    const save = box.getByRole('button', { name: 'Zuordnung übernehmen' });
    if (!(await save.isDisabled())) problems.push('Übernehmen ohne Vorschau möglich');
    await box.getByRole('button', { name: 'Vorschau' }).click();
    await box.locator('.archive-fix-preview p').waitFor({ timeout: 10000 });
    const preview = await box.locator('.archive-fix-preview').innerText();
    if (!/Wird Teil des Werks „Night of the Living Dead“ \(1968\) mit 1 Upload/.test(preview)) problems.push('Vorschau: ' + preview);
    await save.click();
    await box.getByRole('button', { name: /zurücknehmen/ }).waitFor({ timeout: 10000 })
      .catch(() => problems.push('Nach dem Übernehmen kein „zurücknehmen“'));
    const text = await box.innerText();
    if (!/von Hand zugeordnet: Night of the Living Dead \(1968\)/.test(text)) problems.push('Zustand nach Übernehmen: ' + text);
    await box.getByRole('button', { name: /zurücknehmen/ }).click();
    await page.waitForFunction(() => !/von Hand zugeordnet/.test(document.querySelector('#portal-items').innerText), null, { timeout: 10000 })
      .catch(() => problems.push('Zurücknehmen wirkt nicht'));
    // L4: Spurprüfung im Hintergrund – Standard aus, Einschalten mit Budget, Stand sichtbar
    await page.waitForFunction(() => /Ausgeschaltet · heute 0 von 512 MB/.test(document.getElementById('archive-probe-auto-status').textContent), null, { timeout: 10000 })
      .catch(async () => problems.push('Spurprüfung-Stand: ' + await page.$eval('#archive-probe-auto-status', n => n.textContent)));
    if (await page.isChecked('#archive-probe-auto-enabled')) problems.push('Spurprüfung ist ohne Zutun an');
    await page.check('#archive-probe-auto-enabled');
    await page.fill('#archive-probe-auto-mb', '256');
    await page.click('#archive-probe-auto button[type="submit"]');
    await page.waitForFunction(() => /Eingeschaltet · heute 0 von 256 MB/.test(document.getElementById('archive-probe-auto-status').textContent), null, { timeout: 10000 })
      .catch(async () => problems.push('Nach dem Speichern: ' + await page.$eval('#archive-probe-auto-status', n => n.textContent)));
    // L3: Anime-Themensuche braucht keinen Eintrag
    await page.selectOption('#archive-scope-kind', 'anime');
    if (!(await page.isDisabled('#archive-scope-value'))) problems.push('Anime-Suche verlangt einen Eintrag');
    await page.click('#archive-scope-add button[type="submit"]');
    await page.waitForFunction(() => /Anime-Themensuche · discovery/.test(document.getElementById('archive-scope-results').textContent), null, { timeout: 10000 })
      .catch(() => problems.push('Anime-Themensuche nicht angelegt'));
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) await new Promise(r => { server.on('exit', r); server.kill(); setTimeout(r, 5000); });
    fs.rmSync(home, { recursive: true, force: true, maxRetries: 5 });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Zuordnung korrigieren, Trailer eingeordnet, Spurprüfung-Schalter, Anime-Themensuche');
})();
