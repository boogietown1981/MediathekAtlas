/* 0.6.314 (Björn 8.12.: „bei den Live-Sendern ist standardmäßig der Untertitel an, der soll standardmäßig aus sein,
   bzw. könnte man das auch als Einstellung hinterlegen“).

   Ursache: Die Playlist der Sender markiert die deutsche Untertitelspur als DEFAULT/AUTOSELECT; hls.js wählt sie dann
   von selbst und blendet sie ein. Der Test startet MediathekAtlas (eigener Datenordner, ohne Hintergrunddienste),
   beantwortet /api/play mit einem Live-HLS-Stream, dessen Master-Playlist eine solche Untertitelspur trägt, und prüft:
   - Live, Einstellung aus (Standard): Untertitel-Auswahl sichtbar, steht auf „Aus“, keine Spur wird gezeigt,
   - Live, eigene Wahl im Player: die gewählte Spur wird gezeigt (die Sperre überstimmt den Nutzer nicht),
   - Live, Einstellung „Untertitel beim Start einschalten“ an: die Sender-Vorgabe gilt wieder,
   - Film/Folge (nicht live) ohne gemerkte Wahl: unverändert wie bisher (Sender-Vorgabe; nur gemeldet, nicht geändert).
   Videosegmente werden absichtlich nicht beantwortet, damit der Player nicht auf einen Ersatzweg ausweicht.
   Aufruf: node tests/browser/live_subtitles.cjs */
'use strict';
const { spawn } = require('child_process');
const fs = require('fs');
const net = require('net');
const os = require('os');
const path = require('path');
const { chromium } = require('playwright');

const ROOT = path.resolve(__dirname, '..', '..');
const PY = process.env.PYTHON || 'python3';
const MASTER = '#EXTM3U\n#EXT-X-VERSION:6\n' +
  '#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="subs",NAME="Deutsch",LANGUAGE="de",DEFAULT=YES,AUTOSELECT=YES,URI="subs.m3u8"\n' +
  '#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360,CODECS="avc1.4d401e,mp4a.40.2",SUBTITLES="subs"\nvideo.m3u8\n';
const media = (name, ext, live) => '#EXTM3U\n#EXT-X-VERSION:6\n#EXT-X-TARGETDURATION:6\n#EXT-X-MEDIA-SEQUENCE:1\n' +
  [1, 2, 3].map(i => '#EXTINF:6.0,\n' + name + i + ext + '\n').join('') + (live ? '' : '#EXT-X-ENDLIST\n');
const VTT = 'WEBVTT\nX-TIMESTAMP-MAP=MPEGTS:0,LOCAL:00:00:00.000\n\n00:00:00.000 --> 00:00:05.000\nHallo\n';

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

(async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ma-livesubs-'));
  const port = await freePort();
  let server, browser, exited;
  const problems = [];
  const expect = (what, ok, got) => { if (!ok) problems.push(what + ': ' + JSON.stringify(got)); };
  try {
    server = spawn(PY, ['server.py', '--no-browser'], { cwd: ROOT, stdio: 'ignore',
      env: { ...process.env, MEDIATHEKATLAS_HOME: path.join(home, 'data'), MEDIATHEKATLAS_DOWNLOAD_DIR: path.join(home, 'downloads'),
             MEDIATHEKATLAS_PORT: String(port), MEDIATHEKATLAS_DISABLE_BACKGROUND: '1' } });
    exited = new Promise(r => server.once('exit', r));
    const url = 'http://127.0.0.1:' + port + '/';
    await waitFor(url + 'api/instance', 60);
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1280, height: 860 } });
    page.on('pageerror', e => problems.push('Skriptfehler: ' + e.message));
    let live = true;
    await page.route('**/api/play?*', r => r.fulfill({ json: { hls: true, url: '/atlas-live/master.m3u8', live, title: 'Testsender', ffmpeg: false, provider: 'ard' } }));
    await page.route('**/atlas-live/master.m3u8', r => r.fulfill({ contentType: 'application/vnd.apple.mpegurl', body: MASTER }));
    await page.route('**/atlas-live/video.m3u8', r => r.fulfill({ contentType: 'application/vnd.apple.mpegurl', body: media('v', '.ts', live) }));
    await page.route('**/atlas-live/subs.m3u8', r => r.fulfill({ contentType: 'application/vnd.apple.mpegurl', body: media('s', '.vtt', live) }));
    await page.route('**/atlas-live/s*.vtt', r => r.fulfill({ contentType: 'text/vtt', body: VTT }));
    await page.route('**/atlas-live/v*.ts', () => { /* bleibt offen: kein Ersatzweg, kein Fehler */ });
    const state = () => page.evaluate(() => ({
      box: !document.getElementById('player-subs-box').hidden,
      value: document.getElementById('player-subs').value,
      options: [...document.getElementById('player-subs').options].map(o => o.textContent),
      showing: [...document.getElementById('player-video').textTracks].filter(t => t.mode === 'showing').map(t => t.label)
    }));
    const start = async () => {
      await page.evaluate(() => { localStorage.removeItem('atlas-play-subs'); window.playLive({ sender: 'test' }, 'Testsender'); });
      await page.waitForFunction(() => document.getElementById('player-subs').options.length > 1, null, { timeout: 15000 });
      await page.waitForTimeout(1500);
      return state();
    };
    const close = () => page.evaluate(() => { const d = document.querySelector('dialog[open]'); if (d) d.close(); });
    await page.goto(url);
    await page.waitForFunction(() => typeof latestSettings !== 'undefined' && 'live_subtitles' in latestSettings, null, { timeout: 20000 });
    expect('Einstellung live_subtitles Standard aus', await page.evaluate(() => latestSettings.live_subtitles === false && document.getElementById('live_subtitles').checked === false), null);
    expect('Direkte Sendermetadaten Standard an', await page.evaluate(() => latestSettings.sender_direct_lookup === true && document.getElementById('sender_direct_lookup').checked), null);

    let s = await start();
    expect('Live: Untertitel-Auswahl sichtbar', s.box && s.options.includes('Deutsch'), s);
    expect('Live: Untertitel beim Start aus', s.value === '' && !s.showing.length, s);
    await page.selectOption('#player-subs', 'h0');
    await page.waitForTimeout(1500);
    s = await state();
    expect('Live: eigene Wahl wird gezeigt', s.value === 'h0' && s.showing.includes('Deutsch'), s);
    await close();

    await page.evaluate(() => api('settings', { live_subtitles: true }));
    await page.reload();
    await page.waitForFunction(() => typeof latestSettings !== 'undefined' && latestSettings.live_subtitles === true, null, { timeout: 20000 });
    expect('Einstellung im Formular angehakt', await page.evaluate(() => document.getElementById('live_subtitles').checked), null);
    s = await start();
    expect('Live mit Einstellung an: Sender-Vorgabe gilt', s.value === 'h0' && s.showing.includes('Deutsch'), s);
    await close();

    await page.evaluate(() => api('settings', { live_subtitles: false }));
    await page.reload();
    await page.waitForFunction(() => typeof latestSettings !== 'undefined' && latestSettings.live_subtitles === false, null, { timeout: 20000 });
    live = false;
    s = await start();
    console.log('Hinweis (unverändert, nur gemeldet): Film/Folge ohne gemerkte Wahl →', s.value === 'h0' ? 'Sender-Vorgabe an' : 'aus', JSON.stringify(s));
    await close();
  } catch (e) {
    problems.push('Abbruch: ' + (e && e.stack || e));
  } finally {
    if (browser) await browser.close();
    if (server) { server.kill('SIGTERM'); await Promise.race([exited, new Promise(r => setTimeout(r, 5000))]); }
    fs.rmSync(home, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  }
  if (problems.length) { console.error('FEHLER live_subtitles:\n- ' + problems.join('\n- ')); process.exit(1); }
  console.log('OK live_subtitles: Live-TV startet ohne Untertitel, eigene Wahl und Einstellung wirken');
})();
