/* 0.6.46: Kinderecke mit Kinderfilmen und -serien aus dem Katalog (kids_catalog.py, web/kids.js) und
   Vollbild der Chrome-Erweiterung auf einer nachgestellten Anbieterseite (autostart.js).

   Legt einen Werkkatalog mit eindeutigen Kinderinhalten, einem Kinderkrimi und einer Serie mit einer
   Krimi-Folge an, startet MediathekAtlas ohne Hintergrunddienste und prüft in Chromium:
   - nur eindeutige Kinderinhalte erscheinen, Film und Folge spielen (Sender-Adresse wird durch ein
     kurzes Testvideo ersetzt), nach einer Folge wird die nächste angeboten,
   - /api/kids-play lehnt alles ab, was nicht in der Kinderecke steht,
   - autostart.js meldet „fullscreen“, lässt den Player das Fenster füllen, schaltet mit dem ersten
     echten Klick das Vollbild des Players ein und räumt mit Esc wieder auf (chrome.* nachgestellt).

   0.6.91: erkannter Märchenfilm/KiKA-Film erscheinen, Folgen ohne Abgleich, Reihe mit Pfeilen blättern,
   „Alle …“-Kachel und ganze Liste (264 Filme, früher nach 240 abgeschnitten).

   Aufruf: node tests/browser/kids_corner.cjs [Ordner für Bildschirmfotos] */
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

const SEED = `
import json, sqlite3, sys
sys.path.insert(0, '.')
import catalog
c = sqlite3.connect(sys.argv[1]); c.row_factory = sqlite3.Row
catalog.initialize(c)
def add(wid, title, genres, kind='movie', show=None, season=None, episode=None, state='matched', attempts=1, channel='Das Erste', topic=''):
    meta = {'title': title if kind == 'movie' else show, 'kind': kind, 'genres': genres, 'genre_source': 'TMDB'}  # 0.6.106: Referenz-Genres (aus Namen abgeleitetes „Kinder“ zählt nicht)
    if kind == 'series': meta.update(season=season, episode=episode, episode_title=title)
    c.execute('INSERT INTO works(id,title,kind,year,show_key,meta,state,attempts) VALUES(?,?,?,?,?,?,?,?)',
              (wid, meta['title'], kind, 2015, show or wid, json.dumps(meta), state, attempts))
    c.execute('INSERT INTO offers(id,work_id,payload,active) VALUES(?,?,?,1)',
              ('o-' + wid, wid, json.dumps({'title': title, 'channel': channel, 'topic': topic, 'duration': 3, 'url_video': 'https://media.example.org/%s.mp4' % wid})))
    for g in genres: c.execute('INSERT INTO work_genres VALUES(?,?)', (wid, g))
add('rabe', 'Der kleine Rabe Socke', ['Kinder'])
# 0.6.173: sehr langer Titel (Kürzung auf zwei Zeilen)
add('lang', 'Ein sehr langer Kinderfilmtitel mit vielen Wörtern, der auf keinen Fall in zwei Zeilen passt, weil er so lang ist', ['Kinder'])
add('trick', 'Trickfilm für alle', ['Familie', 'Animation'])
add('kidskrimi', 'Kinderkrimi', ['Kinder', 'Krimi'])
add('drama', 'Familiendrama', ['Familie', 'Drama'])
add('offen', 'Noch nicht abgeglichen', ['Kinder'], state='new', attempts=0)
add('m1', 'Die Maus im Zoo', ['Kinder'], 'series', 'Die Maus', 1, 1)
add('m2', 'Die Maus am Meer', ['Kinder'], 'series', 'Die Maus', 1, 2)
add('m3', 'Sonderfolge Krimi', ['Kinder', 'Krimi'], 'series', 'Die Maus', 1, 3)
add('t1', 'Tatort Folge', ['Krimi'], 'series', 'Tatort', 1, 1)
# 0.6.91: erkannter Märchenfilm (IMDb „Family, Fantasy“) aus „Sechs auf einen Streich“, KiKA-Film, Folge ohne Abgleich,
# viele Kinderfilme (Reihe muss sich blättern lassen, Liste nicht nach 240 abgeschnitten)
add('gaensemagd', 'Zz Die Gänsemagd', ['Familie', 'Fantasy'], topic='Sechs auf einen Streich')
add('kikafilm', 'Ein KiKA-Film', ['Abenteuer'], channel='KiKA')
# 0.6.148: Folgen als einzelne Filme mit vorangestellter Nummer → eine Serie, nach Nummer sortiert
for n, rest in ((10, 'auf heißer Spur'), (2, 'in Gefahr'), (1, 'reißen aus')): add('vv%d' % n, '%d. Die verwegenen Vier %s' % (n, rest), ['Kinder', 'Abenteuer'])
add('m4', 'Die Maus im Wald', [], 'series', 'Die Maus', 1, 4, state='pending', attempts=0)
# 0.6.98: eine Reihe muss selbst Kinderprogramm sein (mind. 80 % der eingeordneten Folgen); Nachrichtenreihe mit
# einzelnen „Kinder“-Werken bleibt draußen
add('m5', 'Die Maus im Schnee', ['Kinder'], 'series', 'Die Maus', 1, 5)
add('m6', 'Die Maus im Regen', ['Kinder'], 'series', 'Die Maus', 1, 6)
for i in range(12): add('pol%02d' % i, 'Politik heute %d' % i, ['Kinder'] if i < 2 else ['Talk'], 'series', 'Politik', 1, i + 1)
for i in range(260): add('kf%03d' % i, 'Kinderfilm %03d' % i, ['Kinder'])
# 0.6.148: geladener Film steht vorn und trägt das Zeichen „geladen“
# 0.6.152: „geladen“ nur mit vorhandener Datei (kf258: Eintrag ohne Datei zählt nicht)
import os
kf259 = os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), 'kf259.mkv'); open(kf259, 'wb').write(b'x')
c.execute("INSERT INTO downloaded_items VALUES('kf259',?,1)", (kf259,))
c.execute("INSERT INTO downloaded_items VALUES('kf258','/nicht/vorhanden/kf258.mkv',1)")
# 0.6.93: Gruppen – drei Märchen, drei Zeichentrickfilme (kleinere Gruppen gehen in „Noch mehr“)
add('schnee', 'Schneewittchen', ['Fantasy'], channel='ZDF', topic='Märchenperlen')
add('holle', 'Frau Holle', ['Familie', 'Fantasy'], topic='Sechs auf einen Streich')
add('trick2', 'Bunte Trickwelt', ['Kinder', 'Animation'])
add('trick3', 'Comic-Abenteuer', ['Kinder', 'Animation'])
# 0.6.99: nicht erkannter Film aus einer Kinderreihe wartet auf Freigabe; KiKA-Livestream für „Fernsehen“
add('wartet', 'Wartender Kinderfilm', [], topic='Kinderfilme', state='retry')
c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,state,attempts,topic) VALUES('kikalive','KiKA Livestream','other',NULL,'kikalive','{}','format',0,'Livestream')")
c.execute("INSERT INTO offers(id,work_id,payload,active) VALUES('o-kikalive','kikalive',?,1)", (json.dumps({'title': 'KiKA Livestream', 'channel': 'KiKA', 'topic': 'Livestream', 'duration': 0, 'url_video': 'https://media.example.org/kikalive.mp4'}),))
# 0.6.149: neu abonnierter Kanal mit einem fertig geladenen Video (Abo-Kennung ist eine Zahl)
import os, time
from pathlib import Path
c.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,payload TEXT,state TEXT)')
c.execute("INSERT INTO jobs VALUES('abojob1',?,'done')", (json.dumps({'id': 'abojob1', 'origin': 'youtube', 'state': 'done', 'path': '/nicht/vorhanden/abo.mkv', 'source': {'title': 'Testvideo Eins'}}),))
c.commit()
import youtube_abos
y = youtube_abos._connect(Path(os.path.dirname(sys.argv[1])))
with y:
    y.execute("INSERT INTO youtube_abos(ref,label,title,added,profile) VALUES('https://www.youtube.com/@testkanal','Testkanal','Testkanal',?,'kinder')", (time.time(),))
    y.execute("INSERT INTO youtube_abo_videos(abo_id,video,title,published,duration,state,job_id,found,done_at) VALUES(1,'vid1','Testvideo Eins','2026-11-26',3,'done','abojob1',?,?)", (time.time(), time.time()))
y.close()
`;

function freePort() {
  return new Promise((resolve, reject) => {
    const probe = net.createServer();
    probe.once('error', reject);
    probe.listen(0, '127.0.0.1', () => { const { port } = probe.address(); probe.close(() => resolve(port)); });
  });
}
async function waitFor(url, seconds) {
  for (let i = 0; i < seconds * 4; i++) {
    try { const r = await fetch(url); if (r.ok) return; } catch (e) { /* noch nicht da */ }
    await new Promise(r => setTimeout(r, 250));
  }
  throw new Error('MediathekAtlas ist nach ' + seconds + ' s nicht erreichbar');
}

// 0.6.99: „Fernsehen“ (Kindersender live) und Elternbereich (Wartet auf Freigabe → Freigeben)
async function liveAndParents(page, url, check, asked) {
  const titles = await page.locator('.kids-tile .kids-title').allTextContents();
  check('wartender, nicht erkannter Film fehlt zunächst', !titles.includes('Wartender Kinderfilm'));
  await page.locator('.kids-chip', { hasText: 'Fernsehen' }).click();
  await page.waitForSelector('.kids-tile[data-kind=live]', { timeout: 15000 }).catch(() => check('Kindersender erscheinen', false));
  const live = await page.locator('.kids-tile[data-kind=live] .kids-title').allTextContents();
  check('nur KiKA live: ' + live.join(' | '), live.length === 1 && live[0] === 'KiKA');
  await page.locator('.kids-tile[data-kind=live]').first().click();
  await page.waitForFunction(() => { const v = document.getElementById('kids-video'); return !document.getElementById('kids-stage').hidden && v.currentTime > 0.3; }, null, { timeout: 20000 })
    .catch(() => check('KiKA live spielt', false));
  check('Livestream von der Sender-Adresse', asked.some(u => u.endsWith('/kikalive.mp4')));
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, '0.6.99-kinderecke-live.png') });
  await page.locator('#kids-close').click();
  await page.waitForFunction(() => document.getElementById('kids-stage').hidden);
  // Elternbereich in der Verwaltung
  const admin = await page.context().browser().newPage({ viewport: { width: 1280, height: 900 } });
  await admin.goto(url);
  await admin.waitForFunction(() => typeof window.atlasShowView === 'function');
  await admin.evaluate(() => window.atlasShowView('settings'));
  await admin.locator('#kids-parents-panel > summary').click();
  await admin.waitForSelector('#kids-waiting .kids-parents-row', { timeout: 20000 }).catch(() => check('Wartet auf Freigabe gefüllt', false));
  check('Standardgrenze FSK 12', await admin.locator('#kids-max-age').inputValue() === '12');
  const row = admin.locator('#kids-waiting .kids-parents-row', { hasText: 'Wartender Kinderfilm' });
  check('Grund „Nicht erkannt“', (await row.textContent()).includes('Nicht erkannt'));
  if (SHOTS) await admin.screenshot({ path: path.join(SHOTS, '0.6.99-eltern.png'), fullPage: false });
  await row.locator('button', { hasText: 'Freigeben' }).click();
  await admin.waitForSelector('#kids-choices .kids-parents-row', { timeout: 10000 }).catch(() => check('Entscheidung erscheint', false));
  await admin.close();
  await page.reload();
  await page.waitForSelector('.kids-tile');
  // steht in „Noch mehr“ hinter den ersten 40 Kacheln → über „Alle …“ öffnen
  await page.locator('.kids-row', { has: page.locator('h2', { hasText: 'Noch mehr' }) }).first().locator('.kids-more').click();
  await page.waitForFunction(() => [...document.querySelectorAll('.kids-tile .kids-title')].some(t => t.textContent === 'Wartender Kinderfilm'), null, { timeout: 15000 })
    .catch(() => check('freigegebener Film erscheint in der Kinderecke', false));
}

async function kidsCorner(browser, url, clip, problems) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  page.on('pageerror', e => problems.push('Skriptfehler: ' + String(e)));
  const refused = [];
  page.on('response', r => { const u = new URL(r.url()); if (u.hostname === '127.0.0.1' && u.pathname.startsWith('/api/') && r.status() >= 400) refused.push(r.status() + ' ' + u.pathname); });
  const asked = [];
  await page.route('https://media.example.org/**', route => { asked.push(route.request().url()); route.fulfill({ status: 200, contentType: 'video/webm', body: clip }); });
  const check = (what, ok) => { if (!ok) problems.push('Erwartung nicht erfüllt: ' + what); };
  await page.goto(url + 'kinder');
  await page.waitForSelector('.kids-tile', { timeout: 30000 });
  await page.waitForFunction(() => document.querySelectorAll('.kids-tile[data-kind=movie]').length >= 2, null, { timeout: 30000 });
  const titles = await page.locator('.kids-tile .kids-title').allTextContents();
  check('Kinderfilme stehen in der Kinderecke: ' + titles.join(' | '), titles.includes('Der kleine Rabe Socke') && titles.includes('Ein KiKA-Film'));
  check('Serie steht in der Kinderecke', titles.includes('Die Maus'));
  check('Nachrichten-/Talkreihe nicht in der Kinderecke', !titles.includes('Politik'));
  for (const bad of ['Kinderkrimi', 'Familiendrama', 'Noch nicht abgeglichen', 'Tatort'])
    check('„' + bad + '“ bleibt draußen', !titles.includes(bad));
  const chips = await page.locator('.kids-chip-name').allTextContents();
  check('Auswahl Filme/Serien oben: ' + chips.join(','), chips.includes('Filme') && chips.includes('Serien'));
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, '0.6.46-kinderecke.png') });
  // 0.6.149 (Björn: neuer Kanal nur oben, Antippen zeigt keine Videos): Kanalreihe vor den Gruppen, Kanalfilter zeigt das Video
  const order = await page.locator('#kids-main .kids-row h2').allTextContents();
  const at = name => order.findIndex(t => t.includes(name));
  check('Kanalreihe vor den Film-/Seriengruppen: ' + order.join(' | '), at('Testkanal') >= 0 && at('Testkanal') < at('Märchen'));
  await page.locator('.kids-chip', { hasText: 'Testkanal' }).click();
  await page.waitForFunction(() => [...document.querySelectorAll('#kids-main .kids-title')].some(t => t.textContent === 'Testvideo Eins'), null, { timeout: 10000 })
    .catch(() => check('Kanalfilter zeigt das geladene Video', false));
  check('Kanalfilter nur mit Videos dieses Kanals', (await page.locator('#kids-main .kids-tile').count()) === 1);
  await page.locator('.kids-chip', { hasText: 'Alle' }).first().click();
  await page.waitForSelector('#kids-main .kids-strip');
  await scrolling(page, check);
  await liveAndParents(page, url, check, asked);

  // Film abspielen
  await page.locator('.kids-tile', { hasText: 'Der kleine Rabe Socke' }).first().click();
  await page.waitForFunction(() => { const v = document.getElementById('kids-video'); return !document.getElementById('kids-stage').hidden && v.currentTime > 0.3; }, null, { timeout: 20000 })
    .catch(() => problems.push('Film spielt nicht: ' + refused.join(',')));
  check('Film kommt von der Adresse des Senders', asked.some(u => u.endsWith('/rabe.mp4')));
  // 0.6.147: am Ende eines Films „Mehr davon“ statt sofort zurück, ohne Countdown
  await page.evaluate(() => { const v = document.getElementById('kids-video'); v.currentTime = Math.max(0, (v.duration || 1) - 0.2); });
  await page.waitForFunction(() => !document.getElementById('kids-next').hidden, null, { timeout: 20000 })
    .catch(() => problems.push('Nach dem Film erscheinen keine Vorschläge'));
  const after = await page.evaluate(() => ({ head: document.getElementById('kids-next-head').hidden, bar: document.getElementById('kids-next-bar').hidden,
    tips: [...document.querySelectorAll('#kids-suggest-list .kids-title')].map(t => t.textContent) }));
  check('nach dem Film: Vorschläge ohne Countdown: ' + after.tips.join(' | '), after.head && after.bar && after.tips.length > 0 && !after.tips.includes('Der kleine Rabe Socke'));
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, '0.6.147-kinderecke-vorschlaege.png') });
  await page.locator('#kids-next-stop').click();
  await page.waitForFunction(() => document.getElementById('kids-stage').hidden);

  // Schutz: nichts außerhalb der Liste, auch nicht mit gültiger Sitzung
  const codes = await page.evaluate(async () => {
    const token = document.querySelector('meta[name=atlas-token]').content, out = {};
    for (const [name, query] of [['krimi', 'offer=o-kidskrimi'], ['offen', 'offer=o-offen'], ['tatort', 'offer=o-t1'], ['leer', ''], ['folge3', 'offer=o-m3'], ['rabe', 'offer=o-rabe']])
      out[name] = (await fetch('/api/kids-play?' + query, { headers: { 'X-Atlas-Token': token } })).status;
    out.serie = (await fetch('/api/kids-episodes?source=mediatheken&series=Tatort', { headers: { 'X-Atlas-Token': token } })).status;
    return out;
  });
  check('kids-play lehnt Fremdes ab: ' + JSON.stringify(codes), codes.krimi === 404 && codes.offen === 404 && codes.tatort === 404 && codes.leer === 404 && codes.folge3 === 404 && codes.rabe === 200 && codes.serie === 404);

  // Serie: Folgen, Abspielen, nächste Folge
  await page.locator('.kids-chip', { hasText: 'Serien' }).click();
  await page.locator('.kids-tile[data-kind=series]', { hasText: 'Die Maus' }).click();
  await page.waitForSelector('.kids-tile[data-kind=episode]', { timeout: 20000 });
  const eps = await page.locator('.kids-tile[data-kind=episode] .kids-title').allTextContents();
  // 0.6.91: Folgen ohne eigenen Abgleich gehören dazu, nur die Krimi-Folge fällt heraus
  check('fünf Folgen, Krimi-Folge fehlt: ' + eps.join(' | '), eps.length === 5 && eps[0].includes('Die Maus im Zoo') && eps[1].includes('Die Maus am Meer') && eps[2].includes('Die Maus im Wald'));
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, '0.6.46-kinderecke-serie.png') });
  await page.locator('.kids-tile[data-kind=episode]').first().click();
  await page.waitForFunction(() => !document.getElementById('kids-next').hidden, null, { timeout: 30000 })
    .catch(() => problems.push('Nach der Folge wird keine nächste angeboten'));
  check('nächste Folge wird angeboten', (await page.locator('#kids-next-title').textContent()) === 'Die Maus am Meer');
  // 0.6.147: „Mehr davon“ zeigt nie die laufende Folge oder die nächste doppelt
  const more = await page.locator('#kids-suggest-list .kids-title').allTextContents();
  // 0.6.174 (Mac-Prüfung 0.6.173): „Mehr davon“ scrollt wie die Reihen (schmaler dunkler Balken, kein Zurückblättern)
  const sug = await page.evaluate(() => { const s = getComputedStyle(document.getElementById('kids-suggest-list'));
    return { snap: s.scrollSnapType, over: s.overscrollBehaviorX, color: s.scrollbarColor, width: s.scrollbarWidth }; });
  check('„Mehr davon“ mit Reihen-Balken: ' + JSON.stringify(sug), sug.over === 'contain' && sug.width === 'thin' && sug.color && sug.color !== 'auto' && (sug.snap === 'x' || sug.snap.includes('proximity')));
  check('Vorschläge ohne laufende/nächste Folge: ' + more.join(' | '), !more.some(t => t.includes('Die Maus im Zoo') || t.includes('Die Maus am Meer')));
  // 0.6.152 (Mac-Prüfung 0.6.147): die eigene Serie nie in „Mehr davon“; Maus über den Vorschlägen hält den Countdown an
  check('Vorschläge ohne die eigene Serie: ' + more.join(' | '), !more.some(t => t === 'Die Maus'));
  if (more.length) {
    await page.locator('#kids-suggest-list .kids-tile').first().hover();
    await page.mouse.move(5, 5).catch(() => {});
    await page.locator('#kids-suggest-list .kids-tile').first().hover();
    await page.waitForTimeout(7500);
    check('Darüberfahren hält den Countdown an', await page.evaluate(() => !document.getElementById('kids-next').hidden && !document.getElementById('kids-next-fill').classList.contains('run')));
  }
  await page.locator('#kids-next-stop').click();
  await page.locator('.kids-back').click();
  check('zurück zur Übersicht', await page.locator('.kids-tile[data-kind=series]').count() >= 1);
  // 0.6.148: „NN. Die verwegenen Vier …“ als eine Serie, Folgen nach Nummer, jede abspielbar
  check('keine Einzelkachel „1. Die verwegenen Vier …“', !(await page.locator('#kids-main .kids-tile .kids-title').allTextContents()).some(t => /^\d+\. Die verwegenen/.test(t)));
  await page.locator('#kids-main .kids-tile[data-kind=series]', { hasText: 'Die verwegenen Vier' }).click();
  await page.waitForFunction(() => document.querySelectorAll('.kids-tile[data-kind=episode]').length === 3, null, { timeout: 20000 })
    .catch(() => check('Serie „Die verwegenen Vier“ mit drei Folgen', false));
  const vv = await page.locator('.kids-tile[data-kind=episode] .kids-title').allTextContents();
  check('Folgen nach Nummer: ' + vv.join(' | '), vv.length === 3 && vv[0].startsWith('Folge 1:') && vv[1].startsWith('Folge 2:') && vv[2].startsWith('Folge 10:'));
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, '0.6.148-kinderecke-nummern-serie.png') });
  await page.locator('.kids-tile[data-kind=episode]').nth(1).click();
  await page.waitForFunction(() => { const v = document.getElementById('kids-video'); return !document.getElementById('kids-stage').hidden && v.currentTime > 0.3; }, null, { timeout: 20000 })
    .catch(() => problems.push('Folge 2 der Nummern-Serie spielt nicht: ' + refused.join(',')));
  check('Folge 2 kommt vom Angebot des Films', asked.some(u => u.endsWith('/vv2.mp4')));
  await page.locator('#kids-close').click();
  await page.waitForFunction(() => document.getElementById('kids-stage').hidden);
  await page.locator('.kids-back').click();
  const marks = await page.evaluate(async () => {
    const token = document.querySelector('meta[name=atlas-token]').content;
    return (await (await fetch('/api/kids', { headers: { 'X-Atlas-Token': token } })).json()).catalog;
  });
  check('Liste ohne Fehler', !marks.error);
  await visibleBlock(page, url, check);
  await page.close();
}

// 0.6.113: sichtbaren Titel in der Elternansicht sperren und zurücknehmen
async function visibleBlock(page, url, check) {
  const kidsTitles = () => page.evaluate(async () => {
    const token = document.querySelector('meta[name=atlas-token]').content;
    const cat = (await (await fetch('/api/kids', { headers: { 'X-Atlas-Token': token } })).json()).catalog;
    return [...cat.movies, ...cat.series].map(t => t.title);
  });
  const admin = await page.context().browser().newPage({ viewport: { width: 1280, height: 900 } });
  await admin.goto(url);
  await admin.waitForFunction(() => typeof window.atlasShowView === 'function');
  await admin.evaluate(() => window.atlasShowView('settings'));
  await admin.locator('#kids-parents-panel > summary').click();
  await admin.waitForFunction(() => /Titel in der Kinderecke/.test(document.getElementById('kids-visible').textContent), null, { timeout: 20000 })
    .catch(() => check('Sichtbare Titel werden gezählt', false));
  await admin.locator('#kids-visible-filter').fill('Frau Holle');
  const row = admin.locator('#kids-visible .kids-parents-row', { hasText: 'Frau Holle' });
  await row.waitFor({ timeout: 10000 }).catch(() => check('„Frau Holle“ in der Suche', false));
  if (SHOTS) await admin.screenshot({ path: path.join(SHOTS, '0.6.113-eltern-sperren.png'), fullPage: false });
  await row.locator('button', { hasText: 'Sperren' }).click();
  const choice = admin.locator('#kids-choices .kids-parents-row', { hasText: 'Frau Holle' });
  await choice.waitFor({ timeout: 10000 }).catch(() => check('Sperre erscheint unter „Deine Entscheidungen“', false));
  check('Sperre als „gesperrt“', (await choice.textContent()).includes('gesperrt'));
  check('gesperrter Titel fehlt in der Kinderecke', !(await kidsTitles()).includes('Frau Holle'));
  await choice.locator('button', { hasText: 'Zurücknehmen' }).click();
  await admin.waitForFunction(() => ![...document.querySelectorAll('#kids-choices .kids-parents-row')].some(r => r.textContent.includes('Frau Holle')), null, { timeout: 10000 })
    .catch(() => check('Zurücknehmen entfernt die Sperre', false));
  check('nach Zurücknehmen wieder da', (await kidsTitles()).includes('Frau Holle'));
  await admin.close();
}

// 0.6.91 (Björn: „kann nicht weiter nach rechts scrollen“): Pfeilknöpfe, „Alle …“-Kachel, ganze Liste
async function scrolling(page, check) {
  // 0.6.93: in „Alle“ stehen Filme und Serien in Gruppen; die große Gruppe „Noch mehr“ muss sich blättern lassen
  const rows = await page.locator('.kids-row h2').allTextContents();
  check('Gruppenreihen Märchen, Zeichentrick, Noch mehr: ' + rows.join(' | '), rows.some(r => r.startsWith('🏰 Märchen')) && rows.some(r => r.startsWith('🎨 Zeichentrick')) && rows.some(r => r.startsWith('⭐ Noch mehr')));
  const fairy = await page.locator('.kids-row', { has: page.locator('h2', { hasText: 'Märchen' }) }).locator('.kids-title').allTextContents();
  check('Märchen-Reihe: ' + fairy.join(' | '), fairy.length === 3 && fairy.includes('Frau Holle') && fairy.includes('Schneewittchen') && fairy.includes('Zz Die Gänsemagd'));
  // 0.6.147: Vorschläge nach dem Video – gleiches Thema zuerst, nie der Titel selbst
  const tips = await page.evaluate(() => window.__kidsSuggest('Frau Holle', 6));
  check('Vorschläge zu „Frau Holle“: ' + (tips || []).join(' | '), Array.isArray(tips) && tips.slice(0, 2).sort().join('|') === 'Schneewittchen|Zz Die Gänsemagd' && !tips.includes('Frau Holle'));
  const strip = page.locator('.kids-row', { has: page.locator('h2', { hasText: 'Noch mehr' }) }).first();
  const firstMore = await strip.locator('.kids-tile').first().evaluate(t => ({ title: t.querySelector('.kids-title').textContent, local: !!t.querySelector('.kids-local'), label: t.getAttribute('aria-label') }));
  check('geladener Film vorn und markiert: ' + JSON.stringify(firstMore), firstMore.title === 'Kinderfilm 259' && firstMore.local && firstMore.label.includes('geladen'));
  const local258 = await page.evaluate(async () => { const token = document.querySelector('meta[name=atlas-token]').content; const r = await (await fetch('/api/kids', { headers: { 'X-Atlas-Token': token } })).json(); return ((r.catalog || {}).movies || []).filter(t => /Kinderfilm 25[89]/.test(t.title)).map(t => t.title + ':' + !!t.local).sort().join(','); });
  check('Download-Eintrag ohne Datei gilt nicht als geladen: ' + local258, local258 === 'Kinderfilm 258:false,Kinderfilm 259:true');
  if (SHOTS) await strip.screenshot({ path: path.join(SHOTS, '0.6.148-kinderecke-geladen.png') });
  const box = strip.locator('.kids-strip');
  const before = await box.evaluate(b => ({ left: b.scrollLeft, wide: b.scrollWidth > b.clientWidth + 50 }));
  check('Filmreihe ist breiter als das Fenster', before.wide);
  check('Pfeil „zurück“ am Anfang verborgen', await strip.locator('.kids-arrow-prev').isHidden());
  await strip.locator('.kids-arrow-next').click();
  await page.waitForFunction(() => { const b = [...document.querySelectorAll('.kids-row')].find(r => r.querySelector('h2').textContent.includes('Noch mehr')).querySelector('.kids-strip'); return b.scrollLeft > 300; }, null, { timeout: 5000 })
    .catch(() => check('Pfeil „weiter“ blättert die Reihe', false));
  check('Pfeil „zurück“ erscheint nach dem Blättern', await strip.locator('.kids-arrow-prev').isVisible());
  // 0.6.103: die Aktualisierung (alle 60 s) setzt die gescrollte Reihe nicht an den Anfang zurück –
  // weder bei unveränderten Daten noch wenn neu aufgebaut werden muss
  const leftOf = () => page.evaluate(() => [...document.querySelectorAll('.kids-row')].find(r => r.querySelector('h2').textContent.includes('Noch mehr')).querySelector('.kids-strip').scrollLeft);
  await page.waitForTimeout(600);
  const scrolled = await leftOf();
  await page.evaluate(() => window.__kidsReload());
  await page.waitForTimeout(800);
  check('Aktualisierung ohne Änderung behält die Scrollstelle (' + scrolled + ')', Math.abs(await leftOf() - scrolled) < 5);
  await page.evaluate(async () => { window.__kidsForce = true; await window.__kidsReload(); });
  await page.waitForTimeout(800);
  check('Neuaufbau behält die Scrollstelle', Math.abs(await leftOf() - scrolled) < 5);
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, '0.6.91-kinderecke-blaettern.png') });
  // bis ans Ende: zuletzt kommt die „Alle …“-Kachel
  for (let i = 0; i < 30 && await strip.locator('.kids-arrow-next').isVisible(); i++) { if (!await strip.locator('.kids-arrow-next').click({ timeout: 3000 }).then(() => true, () => false)) break; await page.waitForTimeout(350); }
  const more = strip.locator('.kids-more');
  check('„Alle …“-Kachel am Ende sichtbar', await more.isVisible());
  const total = await page.evaluate(async () => { const token = document.querySelector('meta[name=atlas-token]').content;
    return (await (await fetch('/api/kids', { headers: { 'X-Atlas-Token': token } })).json()).catalog.movies.length; });
  check('Liste nicht nach 240 abgeschnitten: ' + total, total === 269);
  await more.click();
  await page.waitForFunction(() => document.querySelectorAll('.kids-grid .kids-tile').length >= 262, null, { timeout: 10000 })
    .catch(() => check('„Alle …“ zeigt die ganze Gruppe', false));
  const all = await page.locator('.kids-grid .kids-title').allTextContents();
  check('ganze Gruppe „Noch mehr“ mit KiKA-Film und Serie: ' + all.length, all.includes('Ein KiKA-Film') && all.includes('Die Maus') && !all.includes('Frau Holle'));
  // Gruppen-Chip oben (Bild-Symbol) zeigt nur die Gruppe; Filme-Chip zeigt Gruppenreihen
  await page.locator('.kids-chip', { hasText: 'Zeichentrick' }).click();
  const trick = await page.locator('.kids-grid .kids-title').allTextContents();
  check('Chip Zeichentrick: ' + trick.join(' | '), trick.length === 3 && trick.includes('Trickfilm für alle'));
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, '0.6.93-kinderecke-gruppe.png') });
  await page.locator('.kids-chip', { hasText: 'Filme' }).click();
  const filmRows = await page.locator('.kids-row h2').allTextContents();
  check('Filme in Gruppen: ' + filmRows.join(' | '), filmRows.some(r => r.includes('Märchen · Filme')) && !filmRows.some(r => r.includes('Serien')));
  // Kanal-/Auswahlleiste oben lässt sich ebenfalls ohne Seitwärtsrad bedienen (Pfeile vorhanden)
  check('Auswahlleiste hat Pfeilknöpfe', await page.locator('.kids-chips-scroller .kids-arrow-next').count() === 1);
  await page.locator('.kids-chip', { hasText: 'Alle' }).first().click();
  await page.waitForSelector('.kids-strip');
}

async function providerFullscreen(browser, clip, problems) {
  const check = (what, ok) => { if (!ok) problems.push('Erwartung nicht erfüllt: ' + what); };
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  page.on('pageerror', e => problems.push('Skriptfehler (Anbieterseite): ' + String(e)));
  const html = `<!doctype html><html><body style="margin:0"><header style="height:120px;background:#333;color:#fff">Anbieter</header>
    <main style="transform:translateZ(0);padding:40px"><div id="player-box" class="player" style="position:relative;width:640px;height:360px">
      <video id="v" src="/clip.webm" loop muted style="width:640px;height:360px"></video>
      <button class="vjs-big-play-button" aria-label="Play" style="position:absolute;left:280px;top:140px;width:80px;height:80px" onclick="document.getElementById('v').play()">▶</button>
    </div><p>Weitere Titel …</p></main></body></html>`;
  await page.route('https://www.toggo.de/**', route => route.request().url().endsWith('/clip.webm')
    ? route.fulfill({ status: 200, contentType: 'video/webm', body: clip }) : route.fulfill({ status: 200, contentType: 'text/html', body: html }));
  await page.addInitScript(() => {
    window.__sent = [];
    window.chrome = { storage: { sync: { get: (defaults, cb) => cb(defaults) } }, runtime: { sendMessage: (m, cb) => { window.__sent.push(m.type); if (cb) cb(); } } };
  });
  await page.addInitScript({ path: path.join(ROOT, 'web', 'browser-extension', 'chrome', 'autostart.js') });
  await page.goto('https://www.toggo.de/videos/test#mediathekatlas-autostart');
  await page.waitForFunction(() => window.__sent.includes('fullscreen'), null, { timeout: 30000 })
    .catch(() => problems.push('Erweiterung meldet kein Vollbild'));
  const box = await page.evaluate(() => { const r = document.getElementById('player-box').getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height, vw: innerWidth, vh: innerHeight, playing: !document.getElementById('v').paused }; });
  check('Video läuft', box.playing);
  check('Player füllt das Fenster: ' + JSON.stringify(box), box.x === 0 && box.y === 0 && box.w === box.vw && box.h === box.vh);
  check('ohne Eingabe noch kein Element-Vollbild (Chrome-Regel)', !(await page.evaluate(() => !!document.fullscreenElement)));
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, '0.6.46-anbieter-vollbild.png') });
  await page.mouse.click(640, 400);                    // erster echter Klick
  await page.waitForFunction(() => !!document.fullscreenElement, null, { timeout: 5000 })
    .catch(() => problems.push('Erster Klick schaltet das Vollbild des Players nicht ein'));
  check('Klick hält das Video nicht an', await page.evaluate(() => !document.getElementById('v').paused));
  await page.evaluate(() => document.exitFullscreen());
  await page.waitForFunction(() => !document.fullscreenElement);
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => window.__sent.includes('fullscreen-exit'), null, { timeout: 5000 })
    .catch(() => problems.push('Esc beendet das Vollbild nicht'));
  const after = await page.evaluate(() => { const r = document.getElementById('player-box').getBoundingClientRect(); return { w: r.width, h: r.height, classes: document.querySelectorAll('[class*=mediathekatlas-fill]').length }; });
  check('nach Esc wieder normale Größe: ' + JSON.stringify(after), after.w === 640 && after.h === 360 && after.classes === 0);
  await page.close();

  // Schalter aus: kein Vollbild
  const off = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  await off.route('https://www.toggo.de/**', route => route.request().url().endsWith('/clip.webm')
    ? route.fulfill({ status: 200, contentType: 'video/webm', body: clip }) : route.fulfill({ status: 200, contentType: 'text/html', body: html }));
  await off.addInitScript(() => {
    window.__sent = [];
    window.chrome = { storage: { sync: { get: (defaults, cb) => cb({ ...defaults, fullscreen: false }) } }, runtime: { sendMessage: m => window.__sent.push(m.type) } };
  });
  await off.addInitScript({ path: path.join(ROOT, 'web', 'browser-extension', 'chrome', 'autostart.js') });
  await off.goto('https://www.toggo.de/videos/test#mediathekatlas-autostart');
  await off.waitForFunction(() => !document.getElementById('v').paused && document.getElementById('v').currentTime > 0.5, null, { timeout: 30000 }).catch(() => problems.push('Video startet ohne Vollbild-Schalter nicht'));
  await off.waitForTimeout(1500);
  check('Schalter aus: kein Vollbild', await off.evaluate(() => !window.__sent.includes('fullscreen') && !document.querySelector('.mediathekatlas-fill')));
  await off.close();
}

// 0.6.170: Kinderprofile – zwei Profile, „Wer schaut?“, Kanal je Kind ausblenden, eigener Abspielstand
async function kidsProfiles(browser, url, problems) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  page.on('pageerror', e => problems.push('Skriptfehler (Profile): ' + String(e)));
  const check = (what, ok) => { if (!ok) problems.push('Erwartung nicht erfüllt (Profile): ' + what); };
  await page.goto(url + 'kinder');
  await page.waitForSelector('.kids-tile', { timeout: 30000 });
  const call = (p, data) => page.evaluate(async ([p, data]) => {
    const token = document.querySelector('meta[name=atlas-token]').content;
    const r = await fetch('/api/' + p, data ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Atlas-Token': token }, body: JSON.stringify(data) }
      : { headers: { 'X-Atlas-Token': token } });
    return { status: r.status, body: await r.json() };
  }, [p, data]);
  check('ohne Profil keine Auswahl', (await page.locator('#kids-who').isHidden()) && (await page.locator('#kids-profile').isHidden()));
  const mia = (await call('kids-profiles', { name: 'Mia' })).body.profile;
  const ben = (await call('kids-profiles', { name: 'Ben' })).body.profile;
  check('zwei Profile angelegt', mia && ben && mia.id === 1 && ben.id === 2);
  check('doppelter Name abgelehnt', (await call('kids-profiles', { name: 'mia' })).status === 400);
  const abos = (await call('kids-profiles')).body.abos || [];
  const channel = abos.find(a => a.name === 'Testkanal');
  check('Abo-Liste für die Eltern: ' + JSON.stringify(abos), !!channel);
  if (channel) await call('kids-profiles', { id: ben.id, hidden: [channel.id] });
  await page.evaluate(() => localStorage.removeItem('atlas-kids-profile'));
  await page.reload();
  await page.waitForSelector('#kids-who:not([hidden]) .kids-who-card', { timeout: 15000 }).catch(() => check('„Wer schaut?“ erscheint', false));
  const names = await page.locator('.kids-who-card strong').allTextContents();
  check('Auswahl zeigt beide Kinder: ' + names.join(','), names.join(',') === 'Mia,Ben');
  await page.locator('.kids-who-card', { hasText: 'Ben' }).click();
  await page.waitForFunction(() => document.getElementById('kids-who').hidden && document.querySelectorAll('.kids-tile').length > 0, null, { timeout: 15000 })
    .catch(() => check('nach der Wahl erscheint die Kinderecke', false));
  check('Namenschip zeigt Ben', (await page.locator('#kids-profile').textContent()) === 'Ben');
  const chips = await page.locator('.kids-chip-name').allTextContents();
  check('Ben sieht den ausgeblendeten Kanal nicht: ' + chips.join(','), !chips.includes('Testkanal'));
  // Abspielstand landet bei Ben (kp2:), Mia bleibt unberührt
  await page.evaluate(async () => {
    const token = document.querySelector('meta[name=atlas-token]').content;
    await fetch('/api/watch-progress', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Atlas-Token': token },
      body: JSON.stringify({ key: 'job:profiltest', pos: 120, duration: 600, kids_profile: '2', info: { title: 'Profiltest', source: 'download', kind: 'movie' } }) });
  });
  const state = (await call('watch')).body || {};
  const progress = state.progress || {};
  check('Stand unter kp2:job:profiltest: ' + Object.keys(progress).join(','), !!progress['kp2:job:profiltest'] && !progress['job:profiltest']);
  check('Ben-Stand nicht unter „Weiterschauen“ der Hauptansicht', !(state.continue || []).some(e => String(e.key || '').startsWith('kp')));
  check('unbekanntes Profil beim Speichern abgelehnt', (await page.evaluate(async () => {
    const token = document.querySelector('meta[name=atlas-token]').content;
    return (await fetch('/api/watch-progress', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Atlas-Token': token },
      body: JSON.stringify({ key: 'job:x', pos: 120, duration: 600, kids_profile: '99' }) })).status;
  })) === 400);
  await page.locator('#kids-profile').click();
  await page.locator('.kids-who-card', { hasText: 'Mia' }).click();
  await page.waitForFunction(() => document.getElementById('kids-profile').textContent === 'Mia', null, { timeout: 15000 }).catch(() => check('Wechsel zu Mia', false));
  const miaChips = await page.locator('.kids-chip-name').allTextContents();
  check('Mia sieht den Kanal: ' + miaChips.join(','), miaChips.includes('Testkanal'));
  for (const p of [mia, ben]) if (p) await call('kids-profiles', { action: 'delete', id: p.id });
  const after = ((await call('watch')).body || {}).progress || {};
  check('Stand des entfernten Profils gelöscht (0.6.172)', !after['kp2:job:profiltest']);
  await page.close();
}

// 0.6.171: PIN – Kinderecke sperrt den Browser, Hauptansicht leitet um, andere Aufrufe 423, Eltern-Knopf fragt PIN
async function kidsPin(browser, url, problems) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  page.on('pageerror', e => problems.push('Skriptfehler (PIN): ' + String(e)));
  const check = (what, ok) => { if (!ok) problems.push('Erwartung nicht erfüllt (PIN): ' + what); };
  const call = (p, data) => page.evaluate(async ([p, data]) => {
    const token = document.querySelector('meta[name=atlas-token]').content;
    const r = await fetch('/api/' + p, data ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Atlas-Token': token }, body: JSON.stringify(data) }
      : { headers: { 'X-Atlas-Token': token } });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  }, [p, data]);
  await page.goto(url + 'kinder');
  await page.waitForSelector('.kids-tile', { timeout: 30000 });
  check('zu kurze PIN abgelehnt', (await call('kids-pin', { pin: '12' })).status === 400);
  check('PIN gesetzt', (await call('kids-pin', { pin: '4711' })).body.pin === true);
  await page.reload();
  await page.waitForSelector('.kids-tile', { timeout: 30000 });
  await page.waitForFunction(async () => (await (await fetch('/api/kids-lock', { headers: { 'X-Atlas-Token': document.querySelector('meta[name=atlas-token]').content } })).json()).locked, null, { timeout: 10000 })
    .catch(() => check('Kinderecke sperrt den Browser', false));
  const cookies = await context.cookies();
  const c = cookies.find(x => x.name === 'atlas_kids_lock');
  check('Sperr-Cookie HttpOnly/Strict', c && c.httpOnly && c.sameSite === 'Strict');
  check('andere Aufrufe gesperrt (423)', (await call('watch')).status === 423 && (await call('kids-pin', { action: 'clear' })).status === 423);
  check('Kinderecke selbst geht weiter', (await call('kids')).status === 200);
  const main = await context.newPage();
  await main.goto(url);
  check('Hauptansicht leitet auf die Kinderecke um: ' + main.url(), main.url().endsWith('/kinder'));
  await main.close();
  const hold = async () => { const b = page.locator('#kids-parents'); const box = await b.boundingBox();
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2); await page.mouse.down(); await page.waitForTimeout(2300); await page.mouse.up(); };
  await hold();
  await page.waitForSelector('#kids-pin:not([hidden])', { timeout: 5000 }).catch(() => check('Eltern-Knopf fragt die PIN ab', false));
  for (const k of ['1', '2', '3', '4', 'OK']) await page.locator('.kids-pin-key', { hasText: new RegExp('^' + k + '$') }).click();
  await page.waitForFunction(() => document.getElementById('kids-pin-msg').textContent.includes('Falsche PIN'), null, { timeout: 5000 })
    .catch(() => check('falsche PIN wird gemeldet', false));
  for (const k of ['4', '7', '1', '1', 'OK']) await page.locator('.kids-pin-key', { hasText: new RegExp('^' + k + '$') }).click();
  await page.waitForURL(u => !String(u).endsWith('/kinder'), { timeout: 10000 }).catch(() => check('richtige PIN öffnet die Hauptansicht', false));
  await page.waitForSelector('meta[name=atlas-token]', { state: 'attached', timeout: 10000 });
  check('nach dem Entsperren frei', (await call('watch')).status === 200);
  check('PIN entfernt', (await call('kids-pin', { action: 'clear' })).body.pin === false);
  await context.close();
}

// 0.6.173 (Björn 29.11.2026): Titel sauber auf zwei Zeilen, Weiterschauen einheitlich im Querformat, Reihen-Scrollen
async function kidsLayout(browser, url, problems) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  page.on('pageerror', e => problems.push('Skriptfehler (Layout): ' + String(e)));
  const check = (what, ok) => { if (!ok) problems.push('Erwartung nicht erfüllt (Layout): ' + what); };
  await page.goto(url + 'kinder');
  await page.waitForSelector('.kids-tile', { timeout: 30000 });
  const keys = await page.evaluate(async () => {
    const token = document.querySelector('meta[name=atlas-token]').content;
    const d = await (await fetch('/api/kids', { headers: { 'X-Atlas-Token': token } })).json();
    const movie = (d.catalog.movies || []).find(m => m.title === 'Der kleine Rabe Socke');
    const post = body => fetch('/api/watch-progress', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Atlas-Token': token }, body: JSON.stringify(body) });
    if (movie) await post({ key: movie.key, pos: 120, duration: 600, info: { title: movie.title, source: movie.source, kind: 'movie', ref: movie.ref } });
    await post({ key: 'job:abojob1', pos: 120, duration: 600, info: { title: 'Testvideo Eins', source: 'download', kind: 'movie' } });
    return movie ? movie.key : '';
  });
  check('Film für Weiterschauen gefunden', !!keys);
  await page.reload();
  await page.waitForSelector('.kids-tile', { timeout: 30000 });
  const cont = await page.evaluate(() => {
    const sec = [...document.querySelectorAll('.kids-row')].find(r => (r.querySelector('h2') || {}).textContent === 'Weiterschauen');
    if (!sec) return null;
    const tiles = [...sec.querySelectorAll('.kids-tile')];
    return { n: tiles.length, posters: tiles.filter(t => t.classList.contains('is-poster')).length,
             heights: tiles.map(t => Math.round(t.getBoundingClientRect().height)), strip: sec.querySelector('.kids-strip').classList.contains('is-posters') };
  });
  check('Weiterschauen vorhanden: ' + JSON.stringify(cont), cont && cont.n >= 2);
  if (cont) {
    check('Weiterschauen ohne Hochformat-Kacheln', cont.posters === 0 && !cont.strip);
    check('Weiterschauen-Kacheln gleich hoch: ' + cont.heights.join(','), Math.max(...cont.heights) - Math.min(...cont.heights) <= 1);
  }
  const titles = await page.evaluate(() => [...document.querySelectorAll('#kids-main .kids-title')].map(t => {
    const cs = getComputedStyle(t), line = parseFloat(cs.lineHeight), r = t.getBoundingClientRect();
    return { text: t.textContent, h: r.height, max: 2 * line + parseFloat(cs.paddingTop) + 0.5, pb: parseFloat(cs.paddingBottom), clipped: t.scrollHeight > t.clientHeight + 1 };
  }));
  const bad = titles.filter(t => t.h > t.max || t.pb > 0);
  check('Titelfelder genau zwei Zeilen ohne Innenabstand unten: ' + bad.slice(0, 3).map(t => t.text + ' ' + t.h + '/' + t.max).join(' | '), titles.length > 0 && !bad.length);
  check('langer Titel wird gekürzt', titles.some(t => t.text.startsWith('Ein sehr langer') && t.clipped));
  const strip = await page.evaluate(() => { const s = getComputedStyle(document.querySelector('.kids-strip'));
    return { snap: s.scrollSnapType, over: s.overscrollBehaviorX, color: s.scrollbarColor }; });
  check('Reihen: Einrasten weich, kein Zurückblättern, dunkler Balken: ' + JSON.stringify(strip),
    (strip.snap === 'x' || strip.snap.includes('proximity')) && strip.over === 'contain' && strip.color && strip.color !== 'auto');
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, '0.6.173-kinderecke.png') });
  await page.close();
}

(async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'atlas-kids-'));
  fs.mkdirSync(path.join(home, 'data')); fs.mkdirSync(path.join(home, 'downloads'));
  const problems = [];
  let server = null, browser = null;
  try {
    const clipPath = path.join(home, 'clip.webm');
    execFileSync('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=10:duration=3', '-c:v', 'libvpx', '-b:v', '100k', clipPath]);
    const clip = fs.readFileSync(clipPath);
    execFileSync(PY, ['-c', SEED, path.join(home, 'data', 'catalog.db')], { cwd: ROOT });
    const port = await freePort();
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: path.join(home, 'data'), MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url, 40);
    browser = await chromium.launch({ args: ['--autoplay-policy=no-user-gesture-required'] });
    await kidsCorner(browser, url, clip, problems);
    await kidsLayout(browser, url, problems);
    await kidsProfiles(browser, url, problems);
    await kidsPin(browser, url, problems);
    await providerFullscreen(browser, clip, problems);
  } catch (e) {
    problems.push('Abbruch: ' + (e && e.stack || e));
  } finally {
    if (browser) await browser.close().catch(() => {});
    if (server) server.kill();
    try { fs.rmSync(home, { recursive: true, force: true }); } catch (e) { /* Testordner */ }
  }
  console.log(problems.length ? 'kids_corner: ' + problems.length + ' Problem(e)' : 'kids_corner ok');
  for (const p of problems) console.log('  - ' + p);
  process.exit(problems.length ? 1 : 0);
})();
