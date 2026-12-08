/* 0.6.313 (BEFUND-06312 H1): die Netzkino-Seite nennt den Grund, warum die Sitemap nichts beiträgt.
   Aufruf: node tests/browser/netzkino_sitemap_note.cjs */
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
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-nk-'));
  const data = path.join(home, 'data');
  const problems = [];
  let server, browser;
  try {
    fs.mkdirSync(data, { recursive: true });
    // Stand nach einem Abgleich, wie ihn der Mac am 8.12. gemessen hat: Kategorien ja, Sitemap nur HTML/statische Seiten
    require('child_process').execFileSync(PY, ['-c', [
      'import sys;sys.path.insert(0,".");import netzkino',
      'db=netzkino._connect(sys.argv[1])',
      'netzkino._set(db,"sitemap_errors",\'["html_statt_sitemap","html_statt_sitemap","sitemap_ohne_filme"]\')',
      'netzkino._set(db,"categories_total",428);netzkino._set(db,"categories_checked",428);netzkino._set(db,"last_result","complete")',
      'db.commit();db.close()'].join('\n'), data], { cwd: ROOT, env: { ...process.env, MEDIATHEKATLAS_HOME: data } });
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
    await page.waitForFunction(() => window.MediathekAtlasNetzkino && typeof window.MediathekAtlasNetzkino.refresh === 'function', null, { timeout: 20000 });
    await page.evaluate(() => window.MediathekAtlasNetzkino.refresh());
    await page.waitForFunction(() => /Abdeckung unbekannt/.test(document.getElementById('netzkino-coverage').textContent), null, { timeout: 20000 })
      .catch(() => problems.push('Abdeckungszeile fehlt'));
    const text = await page.$eval('#netzkino-coverage', n => n.textContent);
    if (!/keine Sitemap mit Filmen/.test(text)) problems.push('Grund fehlt: ' + text);
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) await new Promise(r => { server.on('exit', r); server.kill(); setTimeout(r, 5000); });
    fs.rmSync(home, { recursive: true, force: true, maxRetries: 5 });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Netzkino-Seite nennt „keine Sitemap mit Filmen“');
})();
