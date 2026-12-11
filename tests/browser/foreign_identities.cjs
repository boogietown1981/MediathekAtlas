/* 0.6.338 (Björn 9.12.2026): Ergebnis und Rücknahme der einmaligen Berichtigung fremder Kennungen über den echten
   HTTP-Weg und in den Einstellungen. Aufruf: node tests/browser/foreign_identities.cjs */
'use strict';
const { spawn, spawnSync } = require('child_process');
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

const SEED = `
import sqlite3, sys
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[1] + '/tests')
import catalog, test_v06338, test_v06347
c = sqlite3.connect(sys.argv[2]); c.row_factory = sqlite3.Row
catalog.initialize(c); test_v06338.fill(c); test_v06347.fill(c)
for k in catalog.LEGACY_SENTINELS: catalog.set_state(c, k, True)
print(catalog.retract_foreign_identities(c))
catalog.retract_foreign_films(c)
# 0.6.368: die sechs weiteren Kennungen und eine ergänzte Schlussklammer
import test_v06368
test_v06368.fill(c); test_v06368.episode(c, 1, 'Der Bungalow (6/30', 'Der Bungalow (6/30)')
catalog.retract_foreign_round(c); catalog.heal_episode_brackets(c)
# 0.6.372: „Starting Point“ (KiKA) über TMDB 58266
import test_v06372
test_v06372.fill(c); catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND2)
# 0.6.376: REV, Starting Point, Découverte über die weiteren Kennungen
import test_v06376
test_v06376.fill(c); catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND3)
# 0.6.381: drei zusammengelegte Film-Einträge gelöst
import test_v06381
test_v06381.fill(c); catalog.dissolve_merged_films(c)
# 0.6.383: Runde 4 (ARTE) und zwei zusammengelegte Film-Paare
import test_v06383
test_v06383.fill(c); catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4)
test_v06383.fill_pairs(c); catalog.merge_film_pairs(c)
c.commit(); c.close()
`;
const READ = `
import json, sqlite3, sys
c = sqlite3.connect(sys.argv[1])
print(json.dumps(sorted([json.loads(m).get('reference_id') or '-', s] for m, s in c.execute("SELECT meta,state FROM works"))))
`;

(async () => {
  const problems = [];
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-foreign-'));
  const data = path.join(home, 'data');
  const db = path.join(data, 'catalog.db');
  let server, browser;
  try {
    fs.mkdirSync(data, { recursive: true });
    const r = spawnSync(PY, ['-B', '-c', SEED, ROOT, db], { encoding: 'utf8' });
    if (r.status !== 0 || !/\(4, 2\)/.test(r.stdout)) throw new Error('Katalog nicht angelegt: ' + r.stdout + r.stderr);
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: data, MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    page.on('pageerror', e => problems.push('Seitenfehler: ' + e.message));
    page.on('dialog', d => d.accept());
    await page.goto(url);
    await page.waitForFunction(() => typeof window.api === 'function', null, { timeout: 20000 });
    const over = await page.evaluate(async () => await window.api('foreign-identities'));
    if (!(over.done && over.retracted === 4 && over.musical === 2 && over.restorable === 6 && over.films_restorable === 3)) problems.push('Übersicht falsch: ' + JSON.stringify(over));
    await page.waitForFunction(() => /Zurückgenommen: 4 Werke, auf „Musik“ berichtigt: 2, fremde Film-Kennungen zurückgenommen: 3\. Noch zurücksetzbar: 6 Sendungen\/Folgen und 3 Filme\./.test(document.getElementById('foreign-identities-status').textContent), null, { timeout: 20000 })
      .catch(async () => problems.push('Status in den Einstellungen fehlt: ' + await page.evaluate(() => document.getElementById('foreign-identities-status').textContent)));
    // 0.6.368: eigene Zeile und eigene Rücknahmen für die sechs weiteren Kennungen und die Schlussklammern
    if (!(over.round && over.round.retracted === 7 && over.round.restorable === 7 && over.brackets && over.brackets.healed === 1 && over.brackets.restorable === 1)) problems.push('Übersicht 0.6.368 falsch: ' + JSON.stringify(over));
    await page.waitForFunction(() => /Zurückgenommen: 7 Werke, noch zurücksetzbar: 7\. Klammern ergänzt: 1\./.test(document.getElementById('foreign-round-status').textContent), null, { timeout: 20000 })
      .catch(async () => problems.push('Status 0.6.368 fehlt: ' + await page.evaluate(() => document.getElementById('foreign-round-status').textContent)));
    // 0.6.372: „Starting Point“ über TMDB – eigene Schaltfläche, berührt die anderen Läufe nicht
    await page.waitForFunction(() => /„Starting Point“ \(KiKA\): 2 Werke zurückgenommen, noch zurücksetzbar: 2\./.test(document.getElementById('foreign-round-status').textContent), null, { timeout: 20000 })
      .catch(async () => problems.push('Status 0.6.372 fehlt: ' + await page.evaluate(() => document.getElementById('foreign-round-status').textContent)));
    await page.evaluate(() => document.getElementById('foreign-round2-undo').click());
    await page.waitForFunction(() => /Berichtigung von „Starting Point“ zurückgenommen: 2 Werke/.test(document.getElementById('foreign-round-status').textContent), null, { timeout: 20000 })
      .catch(async () => problems.push('Rücknahme Starting Point meldet nichts: ' + await page.evaluate(() => document.getElementById('foreign-round-status').textContent)));
    const r2 = await page.evaluate(async () => await window.api('foreign-identities'));
    if (!(r2.round2.undone === 2 && r2.round2.restorable === 0 && r2.round.restorable === 7 && r2.brackets.restorable === 1 && r2.restorable === 6)) problems.push('Rücknahme 0.6.372 hat andere Läufe berührt: ' + JSON.stringify(r2));
    // 0.6.381: gelöste Film-Einträge – eigene Schaltfläche, berührt die anderen Läufe nicht
    if (!(r2.merged && r2.merged.dissolved === 3 && r2.merged.offers === 7 && r2.merged.restorable === 3)) problems.push('Übersicht 0.6.381 falsch: ' + JSON.stringify(r2.merged));
    if (!/Zusammengelegte Film-Einträge: 3 gelöst \(7 Angebote neu eingelesen\), noch zurücksetzbar: 3\./.test(await page.evaluate(() => { foreignIdentitiesStatus(); return new Promise(r => setTimeout(() => r(document.getElementById('foreign-round-status').textContent), 1500)); }))) problems.push('Status 0.6.381 fehlt: ' + await page.evaluate(() => document.getElementById('foreign-round-status').textContent));
    await page.evaluate(() => document.getElementById('merged-films-undo').click());
    await page.waitForFunction(() => /Lösen der Film-Einträge zurückgenommen: 3 Einträge/.test(document.getElementById('foreign-round-status').textContent), null, { timeout: 20000 })
      .catch(async () => problems.push('Rücknahme der Film-Einträge meldet nichts: ' + await page.evaluate(() => document.getElementById('foreign-round-status').textContent)));
    const mf = await page.evaluate(async () => await window.api('foreign-identities'));
    if (!(mf.merged.undone === 3 && mf.merged.restorable === 0 && mf.round3.restorable === 4 && mf.round.restorable === 7 && mf.restorable === 6)) problems.push('Rücknahme 0.6.381 hat andere Läufe berührt: ' + JSON.stringify(mf));
    // 0.6.383: Runde 4 (ARTE) und Film-Paare – je eigene Schaltfläche
    if (!(mf.round4 && mf.round4.retracted === 6 && mf.round4.restorable === 6 && mf.pairs && mf.pairs.merged === 2 && mf.pairs.restorable === 2)) problems.push('Übersicht 0.6.383 falsch: ' + JSON.stringify([mf.round4, mf.pairs]));
    await page.evaluate(() => document.getElementById('foreign-round4-undo').click());
    await page.waitForFunction(() => /Berichtigung der ARTE-Beiträge zurückgenommen: 6 Werke/.test(document.getElementById('foreign-round-status').textContent), null, { timeout: 20000 })
      .catch(async () => problems.push('Rücknahme Runde 4 meldet nichts: ' + await page.evaluate(() => document.getElementById('foreign-round-status').textContent)));
    await page.evaluate(() => document.getElementById('film-pairs-undo').click());
    await page.waitForFunction(() => /Zusammenlegen der Film-Paare zurückgenommen: 2 Paare/.test(document.getElementById('foreign-round-status').textContent), null, { timeout: 20000 })
      .catch(async () => problems.push('Rücknahme der Film-Paare meldet nichts: ' + await page.evaluate(() => document.getElementById('foreign-round-status').textContent)));
    const r4 = await page.evaluate(async () => await window.api('foreign-identities'));
    if (!(r4.round4.undone === 6 && r4.round4.restorable === 0 && r4.pairs.undone === 2 && r4.pairs.restorable === 0 && r4.round3.restorable === 4 && r4.round.restorable === 7 && r4.restorable === 6)) problems.push('Rücknahme 0.6.383 hat andere Läufe berührt: ' + JSON.stringify(r4));
    // 0.6.376: Runde 3 – eigene Schaltfläche
    const r3a = await page.evaluate(async () => await window.api('foreign-identities'));
    if (!(r3a.round3 && r3a.round3.retracted === 4 && r3a.round3.restorable === 4)) problems.push('Übersicht 0.6.376 falsch: ' + JSON.stringify(r3a.round3));
    await page.evaluate(() => document.getElementById('foreign-round3-undo').click());
    await page.waitForFunction(() => /Berichtigung von REV, Starting Point und Découverte zurückgenommen: 4 Werke/.test(document.getElementById('foreign-round-status').textContent), null, { timeout: 20000 })
      .catch(async () => problems.push('Rücknahme Runde 3 meldet nichts: ' + await page.evaluate(() => document.getElementById('foreign-round-status').textContent)));
    const r3 = await page.evaluate(async () => await window.api('foreign-identities'));
    if (!(r3.round3.undone === 4 && r3.round3.restorable === 0 && r3.round.restorable === 7 && r3.brackets.restorable === 1 && r3.restorable === 6)) problems.push('Rücknahme 0.6.376 hat andere Läufe berührt: ' + JSON.stringify(r3));
    await page.evaluate(() => document.getElementById('episode-brackets-undo').click());
    await page.waitForFunction(() => /Schlussklammern zurückgenommen: 1 Folgetitel/.test(document.getElementById('foreign-round-status').textContent), null, { timeout: 20000 })
      .catch(async () => problems.push('Klammer-Rücknahme meldet nichts: ' + await page.evaluate(() => document.getElementById('foreign-round-status').textContent)));
    await page.evaluate(() => document.getElementById('foreign-round-undo').click());
    await page.waitForFunction(() => /Berichtigung der sechs Sendungen zurückgenommen: 7 Werke/.test(document.getElementById('foreign-round-status').textContent), null, { timeout: 20000 })
      .catch(async () => problems.push('Rücknahme der sechs meldet nichts: ' + await page.evaluate(() => document.getElementById('foreign-round-status').textContent)));
    const round = await page.evaluate(async () => await window.api('foreign-identities'));
    if (!(round.round.undone === 7 && round.round.restorable === 0 && round.brackets.undone === 1 && round.restorable === 6 && round.films_restorable === 3)) problems.push('Rücknahme 0.6.368 hat andere Läufe berührt: ' + JSON.stringify(round));
    // 0.6.348 (BEFUND-06347 H3): erst nur die Filme zurücknehmen – die Serien-Berichtigung bleibt bestehen
    await page.evaluate(() => document.getElementById('foreign-films-undo').click());
    await page.waitForFunction(() => /Film-Berichtigung zurückgenommen: 3 Werke/.test(document.getElementById('foreign-identities-status').textContent), null, { timeout: 20000 })
      .catch(async () => problems.push('Film-Rücknahme meldet nichts: ' + await page.evaluate(() => document.getElementById('foreign-identities-status').textContent)));
    const mid = await page.evaluate(async () => await window.api('foreign-identities'));
    if (!(mid.restorable === 6 && mid.films_restorable === 0 && mid.films_undone === 3 && mid.undone === undefined)) problems.push('Film-Rücknahme hat die Serien berührt: ' + JSON.stringify(mid));
    await page.evaluate(() => document.getElementById('foreign-identities-undo').click());
    await page.waitForFunction(() => /^Berichtigung zurückgenommen: 6 Werke/.test(document.getElementById('foreign-identities-status').textContent), null, { timeout: 20000 })
      .catch(async () => problems.push('Rücknahme meldet nichts: ' + await page.evaluate(() => document.getElementById('foreign-identities-status').textContent)));
    if (!await page.evaluate(() => document.getElementById('foreign-identities-undo').disabled)) problems.push('Knopf bleibt nach der Rücknahme aktiv');
    const after = await page.evaluate(async () => await window.api('foreign-identities'));
    if (!(after.undone === 6 && after.restorable === 0)) problems.push('Übersicht nach Rücknahme falsch: ' + JSON.stringify(after));
    const rows = JSON.parse(spawnSync(PY, ['-B', '-c', READ, db], { encoding: 'utf8' }).stdout);
    const nano = rows.filter(x => x[0] === '205001').length;
    if (nano !== 3) problems.push('Nach der Rücknahme tragen nicht wieder 3 Werke die alte Kennung: ' + JSON.stringify(rows));
    if (rows.some(x => x[1] === 'pending')) problems.push('Nach der Rücknahme ist noch ein Werk offen: ' + JSON.stringify(rows));
  } catch (e) {
    problems.push(String(e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
  if (problems.length) { console.error('FEHLER\n' + problems.join('\n')); process.exit(1); }
  console.log('OK Berichtigte Kennungen: Übersicht, Status in den Einstellungen, Rücknahme stellt den Stand davor her');
})();
