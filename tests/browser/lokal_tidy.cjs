/* 0.6.316 (Björn 8.12.2026: Name, Struktur und NFO erkannter Filme „nach Vorschau und Klick“): die Vorschau unter
   Plattformen → Lokale Medien ändert nichts, nichts ist vorangekreuzt; Anpassen benennt Datei, Begleitdatei und Filmordner um
   und legt die NFO an; die Rücknahme stellt alles wieder her. Aufruf: node tests/browser/lokal_tidy.cjs */
'use strict';
const { spawn, spawnSync } = require('child_process');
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



const INJECT = `
import json, sys, time
sys.path.insert(0, sys.argv[1])
import lokal, lokal_enrichment, portal_enrichment as engine
root, path = sys.argv[2], sys.argv[3]
item = lokal._hash('f', path)
db = engine._conn(lokal_enrichment.SPEC, root)
row = dict(db.execute('SELECT * FROM lokal_items WHERE id=?', (item,)).fetchone())
rep = {'status': 'candidate', 'from_reference': True, 'references': [{'provider': 'IMDb Offline', 'reference_id': 'tt0113277',
       'title': 'Heat', 'year': 1995, 'eligible': True}], 'metadata': {'title': 'Heat', 'year': 1995, 'description': 'Text'}}
with db:
    db.execute('INSERT OR REPLACE INTO lokal_reference_checks(item_id,checked,identity,payload) VALUES(?,?,?,?)',
               (item, time.time(), engine._key(engine.identity(row)), json.dumps(rep)))
db.close()
`;
const tree = dir => { const out = []; (function walk(d, rel) { for (const n of fs.readdirSync(d).sort()) { const f = path.join(d, n);
  if (fs.statSync(f).isDirectory()) walk(f, rel + n + '/'); else out.push(rel + n); } })(dir, ''); return out; };

(async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-lokal-t-'));
  const share = path.join(home, 'Freigabe');
  const data = path.join(home, 'data');
  const problems = [];
  let server, browser;
  try {
    const film = path.join(share, 'heat.1995.bdrip', 'heat.1995.bdrip.mkv');
    video(film); fs.writeFileSync(film.replace(/\.mkv$/, '.de.srt'), '1\n');
    video(path.join(share, 'sonstiges 2001.mkv'));                       // ohne Kennung: kein Vorschlag
    const before = tree(share);
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: data, MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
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
    const r = spawnSync(PY, ['-c', INJECT, ROOT, data, film], { encoding: 'utf8' });
    if (r.status !== 0) throw new Error('Abgleich nicht hinterlegt: ' + r.stderr);
    await page.evaluate(() => { window.atlasShowView('portals'); document.querySelector('.platform-tab[data-platform="lokal"]').click(); });
    await page.waitForSelector('#lokal-tidy summary', { timeout: 20000 });
    if (JSON.stringify(tree(share)) !== JSON.stringify(before)) problems.push('Dateien vor dem Klick verändert');
    await page.click('#lokal-tidy summary');
    await page.waitForSelector('#lokal-tidy-apply', { timeout: 20000 });
    const first = await page.evaluate(() => ({ rows: document.querySelectorAll('.lokal-tidy-list li').length,
      checked: document.querySelectorAll('.lokal-tidy-list input:checked').length, disabled: document.getElementById('lokal-tidy-apply').disabled,
      text: document.querySelector('.lokal-tidy-list li').textContent, status: document.getElementById('lokal-tidy-status').textContent,
      undo: !!document.getElementById('lokal-tidy-undo') }));
    if (first.rows !== 1 || first.checked !== 0 || !first.disabled || first.undo) problems.push('Vorschau: ' + JSON.stringify(first));
    for (const needle of ['Heat (1995)', 'heat.1995.bdrip.mkv', '→ Heat (1995).mkv', '1 Begleitdatei', 'Ordner: heat.1995.bdrip', 'NFO: wird angelegt'])
      if (!first.text.includes(needle)) problems.push('Vorschau ohne „' + needle + '“: ' + first.text);
    if (!/2 Filme geprüft: 1 Vorschlag/.test(first.status)) problems.push('Statuszeile: ' + first.status);
    if (JSON.stringify(tree(share)) !== JSON.stringify(before)) problems.push('Vorschau hat Dateien verändert');
    await page.screenshot({ path: process.env.TIDY_SHOT || path.join(home, 'tidy.png'), fullPage: false });
    await page.click('.lokal-tidy-list input[type=checkbox]');
    await page.waitForFunction(() => !document.getElementById('lokal-tidy-apply').disabled && /\(1\)/.test(document.getElementById('lokal-tidy-apply').textContent));
    await page.click('#lokal-tidy-apply');
    await page.waitForSelector('#lokal-tidy-undo', { timeout: 20000 });
    const after = tree(share);
    const want = ['Heat (1995)/Heat (1995).de.srt', 'Heat (1995)/Heat (1995).mkv', 'Heat (1995)/Heat (1995).nfo', 'sonstiges 2001.mkv'];
    if (JSON.stringify(after) !== JSON.stringify(want)) problems.push('Nach dem Anpassen: ' + JSON.stringify(after));
    else if (!/tt0113277/.test(fs.readFileSync(path.join(share, want[2]), 'utf8'))) problems.push('NFO ohne Kennung');
    const rest = await page.evaluate(() => document.querySelectorAll('.lokal-tidy-list li').length);
    if (rest !== 0) problems.push('Nach dem Anpassen noch ' + rest + ' Vorschläge');
    await page.click('#lokal-tidy-undo');
    await page.waitForSelector('#lokal-tidy-apply', { timeout: 20000 });
    if (JSON.stringify(tree(share)) !== JSON.stringify(before)) problems.push('Nach der Rücknahme: ' + JSON.stringify(tree(share)));
    if (await page.$('#lokal-tidy-undo')) problems.push('Rücknahme-Knopf nach der Rücknahme noch da');
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Namen/Ordner/NFO: Vorschau ändert nichts, nichts vorangekreuzt, Anpassen nach Klick, Rücknahme stellt alles wieder her');
})();
