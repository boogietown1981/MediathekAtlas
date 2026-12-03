/* 0.6.7 Kinderecke: fertig geladene Videos der YouTube-Abos (youtube_abos.kids), neue zuerst und mit
   „NEU“ markiert. Ein Tipp startet das Video im Vollbild; am Ende kommt nach 6 Sekunden das nächste
   Video desselben Kanals. Bilder liegen auf dem Server, die Seite braucht also kein Internet.
   Der Abspielstand geht wie im großen Player an /api/watch-progress (Schlüssel job:<id>).
   0.6.46: dazu Kinderfilme und Kinderserien aus dem Katalog (kids_catalog.py, nur Kategorie „Kinder“,
   nur ohne Kopierschutz im eigenen Player). Serien öffnen ihre Folgen in der Kinderecke; abgespielt
   wird über /api/kids-play, das nur Einträge dieser Liste annimmt.
   0.6.93: Gruppen (Märchen, Zeichentrick, Tiere & Natur, Wissen, Abenteuer, Lustiges, Noch mehr) als Reihen
   und als Bild-Chips oben.
   0.6.91: Pfeilknöpfe zum Blättern der Reihen, „Alle …“-Kachel am Ende gekürzter Reihen. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const token = document.querySelector('meta[name=atlas-token]').content;
  const make = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const COLORS = ['#ff5d8f', '#ff9a3f', '#ffd23f', '#45d483', '#3fc4ff', '#6c5ce7', '#c56cf0', '#20bf6b', '#fd7272', '#4b7bec'];
  const state = {channels: [], videos: [], movies: [], series: [], groups: [], liveEnabled: false, live: null, filter: 'all', show: null, episodes: [], current: null, list: [],
    nextTimer: 0, lastSent: 0, offset: 0, hls: null, profiles: [], profile: null};
  // 0.6.170: Kinderprofile (kids_profiles.py) – dieses Gerät merkt sich, wer zuletzt geschaut hat
  const PROFILE_KEY = 'atlas-kids-profile';
  const storedProfile = () => { try { return localStorage.getItem(PROFILE_KEY) || ''; } catch (e) { return ''; } };
  const storeProfile = id => { try { if (id) localStorage.setItem(PROFILE_KEY, String(id)); else localStorage.removeItem(PROFILE_KEY); } catch (e) { /* privat */ } };
  const withProfile = path => { const id = state.profile || storedProfile(); return id ? path + (path.includes('?') ? '&' : '?') + 'profile=' + encodeURIComponent(id) : path; };

  async function api(path, data) {
    const r = await fetch('/api/' + path, data === undefined ? {headers: {'X-Atlas-Token': token}} :
      {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Atlas-Token': token}, body: JSON.stringify(data)});
    const d = await r.json().catch(() => ({}));
    if (r.status === 401 && d.login) { location.reload(); throw Error('Anmeldung abgelaufen'); }
    if (!r.ok) throw Error(d.error || 'Anfrage fehlgeschlagen');
    return d;
  }
  const image = (kind, id) => '/api/kids-image?' + new URLSearchParams({[kind]: id, token});
  const hash = text => { let h = 0; for (const ch of String(text)) h = (h * 31 + ch.charCodeAt(0)) | 0; return Math.abs(h); };
  const color = id => COLORS[(Number.isFinite(Number(id)) ? Math.abs(Number(id)) : hash(id)) % COLORS.length];
  const clock = s => { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, '0');
    return h ? h + ':' + String(m).padStart(2, '0') + ':' + x : m + ':' + x; };
  const channelOf = v => state.channels.find(c => c.id === v.abo) || {};
  // Ein Abo-Video wird zu einem abspielbaren Eintrag wie Filme und Folgen (ref, key, Bild).
  // 0.6.149 (Björn: Kanal oben angetippt → keine Videos): Abo-Kennungen sind Zahlen; der Filter state.filter wird als Text
  // verglichen (startsWith 'g:' warf bei einer Zahl einen Fehler, die Ansicht blieb leer). Kennungen immer als Text.
  const fromAbo = v => Object.assign(v, {abo: String(v.abo), type: 'abo', ref: {job: v.job}, key: 'job:' + v.job, picture: v.poster ? image('job', v.job) : '', group: String(v.abo)});
  // 0.6.93: die Gruppe des Servers (Märchen …) heißt hier theme; group bleibt die Abspielreihe (nextOf)
  const fromCatalog = (t, type) => Object.assign(t, {type, picture: t.poster || (t.lokal_picture ? image('lokal', t.lokal_picture) : ''), theme: t.group || 'mehr', group: type});   // 0.6.185: Cover-Datei lokaler Titel

  // ------------------------------------------------------------ Auswahl oben
  function chip(id, name, opts) {
    const b = make('button', 'kids-chip'); b.type = 'button';
    b.setAttribute('aria-pressed', String(state.filter === id && !state.show));
    const face = make('span', 'kids-chip-face'); face.style.setProperty('--chip', opts.color);
    if (opts.avatar) { const img = make('img'); img.alt = ''; img.loading = 'lazy'; img.src = opts.avatar; img.onerror = () => { img.remove(); face.textContent = opts.letter; }; face.append(img); }
    else face.textContent = opts.letter;
    if (opts.badge) face.append(make('span', 'kids-dot', String(opts.badge)));
    b.append(face, make('span', 'kids-chip-name', name));
    b.onclick = () => { state.filter = id; state.back = null; state.show = null; render(); window.scrollTo({top: 0, behavior: 'smooth'}); };
    return b;
  }
  let chipsWrapped = false;
  function renderChannels() {
    const host = $('kids-channels');
    if (!chipsWrapped) { chipsWrapped = true; const parent = host.parentNode, after = host.nextSibling; parent.insertBefore(scroller(host, 'kids-chips-scroller'), after); }
    host.replaceChildren();
    if (!state.videos.length && !state.movies.length && !state.series.length) return;
    const fresh = state.videos.filter(v => v.new).length;
    host.append(chip('all', 'Alle', {color: '#6c5ce7', letter: '★'}));
    if (fresh) host.append(chip('new', 'Neu', {color: '#ffd23f', letter: '✨', badge: fresh}));
    if (state.movies.length) host.append(chip('movies', 'Filme', {color: '#ff9a3f', letter: '🎬'}));
    if (state.series.length) host.append(chip('series', 'Serien', {color: '#3fc4ff', letter: '📺'}));
    // 0.6.93: Gruppen mit Bild-Symbol (Märchen, Zeichentrick, Tiere …), auch für Kinder, die noch nicht lesen
    for (const g of state.groups) host.append(chip('g:' + g.id, g.name, {color: color(g.id), letter: g.icon}));
    // 0.6.99: Kinder- und Familiensender live (nur wenn die Eltern es eingeschaltet haben)
    if (state.liveEnabled) host.append(chip('live', 'Fernsehen', {color: '#20bf6b', letter: '📡'}));
    for (const c of state.channels.filter(c => c.videos))
      host.append(chip(c.id, c.name, {color: color(c.id), letter: (c.name || '?').trim().charAt(0).toUpperCase(), avatar: c.avatar ? image('abo', c.id) : '', badge: c.new}));
    if (host.kidsUpdate) requestAnimationFrame(host.kidsUpdate);
  }

  // ------------------------------------------------------------ Kacheln
  function thumb(v, tall) {
    const t = make('span', 'kids-thumb');
    if (v.picture) { const img = make('img'); img.alt = ''; img.loading = 'lazy'; img.referrerPolicy = 'no-referrer'; img.src = v.picture;
      img.onerror = () => { img.remove(); t.classList.add('no-picture'); };
      // 0.6.95: Hochformat-Bilder (Shorts, Handy-Clips) ganz zeigen statt die Mitte herauszuschneiden
      img.onload = () => { if (!tall && img.naturalHeight > img.naturalWidth) {
        t.classList.add('is-portrait');
        // 0.6.173: Hochformat in einer Querkachel (Weiterschauen, Shorts) vor einer unscharfen Kopie statt auf Schwarz
        t.style.setProperty('--backdrop', 'url("' + String(img.currentSrc || img.src).replace(/["\\]/g, encodeURIComponent) + '")');
      } }; t.append(img); }
    else t.classList.add('no-picture');
    if (tall && !v.picture) t.append(make('span', 'kids-letter', (v.title || '?').trim().charAt(0).toUpperCase()));
    return t;
  }
  function tile(v, list, wide) {
    // 0.6.173 (Björn 29.11.2026, Bild „Weiterschauen“: Quer- und Hochformat gemischt, verschieden hoch, viel Leerfläche):
    // wide = alle Kacheln der Reihe im Querformat, Filmplakate passen sich ein
    const tall = !wide && (v.type === 'movie' || v.type === 'series');
    const b = make('button', 'kids-tile' + (tall ? ' is-poster' : '') + (v.done ? ' is-done' : '')); b.type = 'button';
    b.style.setProperty('--chip', color(v.type === 'abo' ? v.abo : v.id || v.title));
    const where = v.type === 'abo' ? channelOf(v).name || '' : v.type === 'series' ? 'Serie' : v.type === 'movie' ? 'Film' : '';
    b.setAttribute('aria-label', (v.new ? 'Neu: ' : '') + v.title + (where ? ', ' + where : '') + (v.local && v.type !== 'abo' ? ', geladen' : ''));
    if (v.local && v.type !== 'abo') b.classList.add('is-local');
    b.dataset.kind = v.type;
    const th = thumb(v, tall);
    th.append(make('span', 'kids-play', v.type === 'series' ? '☰' : '▶'));
    if (v.type === 'live') th.append(make('span', 'kids-new kids-live', 'LIVE'));
    if (v.new) th.append(make('span', 'kids-new', 'NEU'));
    else if (v.done) th.append(make('span', 'kids-seen', '✓'));
    if (v.local && v.type !== 'abo') {   // 0.6.148: geladen – spielt auch ohne Internet
      const tag = make('span', 'kids-local', '⬇ Geladen');
      tag.title = v.type === 'series' ? 'Folgen geladen – spielen auch ohne Internet' : 'Geladen – spielt auch ohne Internet';
      th.append(tag);
    }
    if (v.duration && v.type !== 'series') th.append(make('span', 'kids-time', clock(v.duration)));
    if (v.progress > 0) { const p = make('span', 'kids-progress'); const f = make('span'); f.style.width = Math.round(v.progress * 100) + '%'; p.append(f); th.append(p); }
    let label = v.title;
    if (v.type === 'episode' && v.episode != null) label = (v.season != null ? 'Staffel ' + v.season + ' · ' : '') + 'Folge ' + v.episode + ': ' + v.title;
    b.append(th, make('span', 'kids-title', label));
    b.onclick = () => (v.type === 'series' ? openSeries(v) : play(v, list));
    return b;
  }
  // 0.6.91 (Björn, 22.11.2026: „kann nicht weiter nach rechts scrollen“): Reihen lassen sich mit großen
  // Pfeilknöpfen blättern (Maus ohne Seitwärtsrad, Tastatur); am Ende einer gekürzten Reihe führt eine
  // „Alle …“-Kachel zur ganzen Liste.
  function scroller(box, cls) {
    const wrap = make('div', 'kids-scroller' + (cls ? ' ' + cls : ''));
    const arrow = (dir, label) => {
      const b = make('button', 'kids-arrow kids-arrow-' + (dir < 0 ? 'prev' : 'next'), dir < 0 ? '‹' : '›');
      b.type = 'button'; b.setAttribute('aria-label', label); b.tabIndex = -1;
      b.onclick = () => box.scrollBy({left: dir * Math.max(200, box.clientWidth * 0.85), behavior: 'smooth'});
      return b;
    };
    const prev = arrow(-1, 'Zurück blättern'), next = arrow(1, 'Weiter blättern');
    const update = () => {
      const max = box.scrollWidth - box.clientWidth;
      prev.hidden = box.scrollLeft <= 4; next.hidden = box.scrollLeft >= max - 4;
    };
    box.addEventListener('scroll', update, {passive: true});
    if (window.ResizeObserver) new ResizeObserver(update).observe(box); else window.addEventListener('resize', update);
    requestAnimationFrame(update); box.kidsUpdate = update;
    wrap.append(prev, box, next); return wrap;
  }
  // 0.6.267 (Björn 1.12.: Kinderecke ohne Querscrollen): Reihen der Übersicht sind ein Raster mit höchstens zwei Zeilen;
  // „Alle anzeigen“ in der Überschrift öffnet die ganze Liste (gefilterte Ansicht bzw. hier aufgeklappt). Keine Pfeile,
  // kein seitliches Wischen mehr. Die Zeilenzahl folgt der Fensterbreite (ResizeObserver).
  const PREVIEW_LINES = 2;
  function clamp(box, button, total) {
    const update = () => {
      if (box.classList.contains('is-open')) { for (const t of box.children) t.hidden = false; button.hidden = !button.dataset.filter; return; }
      const cols = Math.max(1, getComputedStyle(box).gridTemplateColumns.split(' ').filter(Boolean).length);
      const show = cols * PREVIEW_LINES;
      [...box.children].forEach((t, i) => { t.hidden = i >= show; });
      button.hidden = total <= show;
    };
    if (window.ResizeObserver) new ResizeObserver(update).observe(box); else window.addEventListener('resize', update);
    requestAnimationFrame(update); box.kidsUpdate = update; update();
  }
  function row(title, note, list, grid, all, more, wide) {
    const sec = make('section', 'kids-row'); const h = make('h2', '', title);
    if (note) h.append(make('small', '', note));
    const box = make('div', grid ? 'kids-grid' : 'kids-grid kids-preview');
    if (!wide && list.some(v => v.type === 'movie' || v.type === 'series')) box.classList.add('is-posters');
    if (grid) { for (const v of list) box.append(tile(v, all || list, wide)); sec.append(h, box); return sec; }
    const full = all || list;
    for (const v of (more ? list : full)) box.append(tile(v, full, wide));
    const total = more ? more.n : full.length;
    const btn = make('button', 'kids-round kids-all', 'Alle anzeigen (' + total + ')'); btn.type = 'button';
    if (more) btn.dataset.filter = more.filter;
    btn.setAttribute('aria-label', 'Alle ' + total + ' ' + ((more && more.name) || 'Titel') + ' anzeigen');
    btn.onclick = () => {
      if (more) { state.back = state.filter; state.filter = more.filter; state.show = null; render(); window.scrollTo({top: 0, behavior: 'smooth'}); return; }
      box.classList.add('is-open'); box.kidsUpdate(); btn.hidden = true;
    };
    const head = make('div', 'kids-row-head'); head.append(h, btn);
    sec.append(head, box); clamp(box, btn, total); return sec;
  }
  // 0.6.195 (Björn 30.11.: „bei 100 Titeln je Kategorie nur noch am Scrollen“): 20 statt 40 Kacheln je Reihe, der Rest
  // über die Kachel „Alle …“ am Reihenende als Raster zum Herunterscrollen (mit „← Zurück“)
  const STRIP = 20;         // Kacheln je Reihe in „Alle“; der Rest über „Alle …“ bzw. die Auswahl oben
  const count = (n, one, many) => n + ' ' + (n === 1 ? one : many);
  // 0.6.93: Filme und Serien in wenigen Gruppen statt einer langen Reihe (kids_catalog.GROUPS). Ohne Gruppen
  // (ältere Server) bleibt es bei einer Reihe „Filme“ bzw. „Serien“.
  // 0.6.148 (Björn: „geladene Filme und Serien bevorzugen“): Titel mit lokaler Kopie stehen in jeder Reihe vorn
  const byTitle = list => list.sort((a, b) => (!a.local - !b.local) || String(a.title).localeCompare(String(b.title), 'de', {sensitivity: 'base'}));
  const inGroup = (list, id) => list.filter(v => (v.theme || 'mehr') === id);
  function grouped(main, list, what) {
    const cut = (n, filter) => (n > STRIP ? {n, filter, name: 'Titel'} : null);
    const groups = state.groups.length ? state.groups : [{id: 'mehr', name: what || 'Filme und Serien', icon: ''}];
    for (const g of groups) {
      const own = state.groups.length ? inGroup(list, g.id) : list;
      if (!own.length) continue;
      const title = (g.icon ? g.icon + ' ' : '') + g.name + (what && state.groups.length ? ' · ' + what : '');
      main.append(row(title, count(own.length, 'Titel', 'Titel'), own.slice(0, STRIP), false, own,
        state.groups.length ? cut(own.length, 'g:' + g.id) : cut(own.length, what === 'Serien' ? 'series' : 'movies')));
    }
  }
  // 0.6.99: Live-Sender für Kinder (/api/kids-live); kein Weiterschauen, kein „nächstes Video“
  async function loadLive() {
    try { const d = await api('kids-live'); state.live = (d.stations || []).map(t => Object.assign(t, {type: 'live', picture: t.poster || '', key: '', group: 'live', theme: 'live'})); }
    catch (e) { state.live = []; }
    if (state.filter === 'live' && $('kids-stage').hidden) render();
  }
  function renderLive(main) {
    if (state.live === null) { main.append(make('p', 'kids-empty', 'Sender werden geladen …')); loadLive(); return; }
    if (!state.live.length) { main.append(make('p', 'kids-empty', 'Gerade gibt es keine Kindersender.')); return; }
    main.append(row('📡 Fernsehen', count(state.live.length, 'Sender', 'Sender'), state.live, true));
  }
  function render() {
    renderChannels();
    const main = $('kids-main'); main.replaceChildren();
    if (state.show) { renderSeries(main); return; }
    if (state.pending && state.filter !== 'live') main.append(make('p', 'kids-loading', 'Filme und Serien werden noch zusammengestellt …'));
    if (!state.videos.length && !state.movies.length && !state.series.length) {
      if (state.pending) return;
      const p = make('div', 'kids-empty'); p.append(make('span', 'big', '📺'), document.createTextNode('Hier ist noch nichts zum Anschauen.'));
      p.append(make('small', '', 'Für Eltern: In MediathekAtlas unter Plattformen → YouTube → „Kanal-Abos“ einen Kanal abonnieren. Fertig geladene Videos erscheinen dann hier, auch ohne Internet. Kinderfilme und Kinderserien aus dem Katalog erscheinen, sobald sie nach dem Abgleich eindeutig als „Kinder“ eingeordnet sind.'));
      main.append(p); return;
    }
    if (state.back !== undefined && state.back !== null && state.filter !== state.back && state.filter !== 'all') {
      const head = make('div', 'kids-series-head');
      const back = make('button', 'kids-round kids-back', '← Zurück'); back.type = 'button';
      back.onclick = () => { state.filter = state.back; state.back = null; render(); window.scrollTo({top: 0, behavior: 'smooth'}); };
      head.append(back); main.append(head);
    }
    if (state.filter === 'new') { main.append(row('Neu für dich', '', state.videos.filter(v => v.new), true)); return; }
    if (state.filter === 'live') { renderLive(main); return; }
    if (state.filter === 'movies') { grouped(main, state.movies, 'Filme'); return; }
    if (state.filter === 'series') { grouped(main, state.series, 'Serien'); return; }
    if (String(state.filter).startsWith('g:')) {
      const g = state.groups.find(x => 'g:' + x.id === state.filter) || {name: '', icon: ''};
      const list = inGroup(byTitle([...state.movies, ...state.series]), g.id);
      main.append(row(g.icon + ' ' + g.name, count(list.length, 'Titel', 'Titel'), list, true)); return;
    }
    if (state.filter !== 'all') {
      const c = state.channels.find(x => x.id === state.filter);
      main.append(row(c ? c.name : 'Kanal', '', state.videos.filter(v => v.abo === state.filter), true)); return;
    }
    const fresh = state.videos.filter(v => v.new);
    if (fresh.length) main.append(row('Neu für dich', count(fresh.length, 'Video', 'Videos'), fresh.slice(0, STRIP), false, fresh,
      fresh.length > STRIP ? {n: fresh.length, filter: 'new', name: 'Videos'} : null));
    const started = [...state.videos, ...state.movies].filter(v => v.progress > 0);
    if (started.length) main.append(row('Weiterschauen', '', started.slice(0, 20), false, null, null, true));
    const cut = (n, filter, name) => (n > STRIP ? {n, filter, name} : null);
    // 0.6.149 (Björn: neue Kanäle „nur oben, nicht in der Gesamtansicht“): die Kanalreihen standen hinter allen Film- und
    // Seriengruppen (mehrere Hundert Titel) – jetzt direkt nach „Neu“/„Weiterschauen“, vor den Gruppen
    for (const c of state.channels) {
      const own = state.videos.filter(v => v.abo === c.id);
      if (own.length) main.append(row(c.name, own.length + ' Videos', own.slice(0, STRIP), false, own, cut(own.length, c.id, 'Videos')));
    }
    grouped(main, byTitle([...state.movies, ...state.series]), '');
  }

  // ------------------------------------------------------------ Serie: Folgen in der Kinderecke
  async function openSeries(s) {
    state.show = s; state.episodes = []; render();
    window.scrollTo({top: 0, behavior: 'smooth'});
    try {
      const d = await api(withProfile('kids-episodes?' + new URLSearchParams({source: s.source, series: (s.series || {}).show || (s.series || {}).id || ''})));
      if (state.show !== s) return;
      state.episodes = (d.episodes || []).map(e => fromCatalog(e, 'episode'));
      s.loaded = true;
    } catch (e) { if (state.show === s) { s.failed = e.message || 'Folgen lassen sich gerade nicht laden.'; } }
    if (state.show === s && $('kids-stage').hidden) render();
  }
  function renderSeries(main) {
    const s = state.show;
    const head = make('div', 'kids-series-head');
    const back = make('button', 'kids-round kids-back', '← Zurück'); back.type = 'button';
    back.onclick = () => { state.show = null; render(); };
    head.append(back, make('h2', '', s.title));
    main.append(head);
    if (s.failed && !state.episodes.length) { main.append(make('p', 'kids-empty', s.failed)); s.failed = ''; return; }
    if (!s.loaded) { main.append(make('p', 'kids-empty', 'Folgen werden geladen …')); return; }
    if (!state.episodes.length) { main.append(make('p', 'kids-empty', 'Gerade gibt es keine Folgen zum Anschauen.')); return; }
    main.append(row('Folgen', count(state.episodes.length, 'Folge', 'Folgen'), state.episodes, true));
  }

  async function load() {
    try {
      const d = await api(withProfile('kids'));
      state.profiles = Array.isArray(d.profiles) ? d.profiles : [];
      state.profile = d.profile ? String(d.profile) : null;
      if (state.profile !== (storedProfile() || null)) storeProfile(state.profile);
      showProfile();
      if (d.choose) { chooseProfile(); return; }
      state.channels = (d.channels || []).map(c => Object.assign(c, {id: String(c.id)})); state.videos = (d.videos || []).map(fromAbo);
      state.liveEnabled = !!d.live_enabled;
      const cat = d.catalog || {};
      state.movies = (cat.movies || []).map(t => fromCatalog(t, 'movie'));
      state.series = (cat.series || []).map(t => fromCatalog(t, 'series'));
      state.groups = Array.isArray(cat.groups) ? cat.groups : [];
      state.pending = !!cat.pending;     // 0.6.103: unvollständige Liste nach dem Start sichtbar als „wird geladen“
      if (cat.pending) setTimeout(load, 8000);   // der Katalog wird nach dem Start noch zusammengestellt
      else if (cat.renewing) setTimeout(load, 3000);   // 0.6.188: neue Liste nach Freigabe/Sperre wird im Hintergrund gebaut
    }
    catch (e) { if (!state.videos.length && !state.movies.length) { $('kids-main').replaceChildren(make('p', 'kids-empty', 'Gerade nicht erreichbar. Gleich nochmal versuchen.')); } return; }
    if (!$('kids-stage').hidden) return;      // nicht während des Abspielens umbauen
    // 0.6.103 (Björn: „kann nicht weiter nach rechts scrollen“): das Neuladen alle 60 s baute alles neu, gescrollte
    // Reihen sprangen an den Anfang. Unveränderte Daten bauen nichts um; sonst bleiben Scrollstellen erhalten.
    const sig = JSON.stringify([state.channels, state.videos, state.movies, state.series, state.groups, state.pending, state.liveEnabled]);
    if (sig === state.sig && $('kids-main').childElementCount && !window.__kidsForce) return;
    window.__kidsForce = false;
    state.sig = sig;
    const keep = keepScroll();
    if (state.show && !state.series.some(s => s.id === state.show.id)) state.show = null;
    if (state.filter === 'live' && !state.liveEnabled) state.filter = 'all';
    if (!['all', 'new', 'movies', 'series', 'live'].includes(state.filter) && !state.channels.some(c => c.id === state.filter)
        && !state.groups.some(g => 'g:' + g.id === state.filter)) state.filter = 'all';
    render();
    keep();
  }
  function keepScroll() {
    const rows = new Map();
    for (const strip of document.querySelectorAll('#kids-main .kids-strip')) {
      const h = strip.closest('.kids-row')?.querySelector('h2');
      if (h && strip.scrollLeft) rows.set(h.textContent, strip.scrollLeft);
    }
    const chips = document.querySelector('.kids-chips-scroller .kids-strip, .kids-chips-scroller > div');
    const chipLeft = chips ? chips.scrollLeft : 0, y = window.scrollY;
    return () => {
      for (const strip of document.querySelectorAll('#kids-main .kids-strip')) {
        const h = strip.closest('.kids-row')?.querySelector('h2');
        if (h && rows.has(h.textContent)) strip.scrollLeft = rows.get(h.textContent);
      }
      const c = document.querySelector('.kids-chips-scroller .kids-strip, .kids-chips-scroller > div');
      if (c && chipLeft) c.scrollLeft = chipLeft;
      if (y) window.scrollTo(0, y);
    };
  }

  // ------------------------------------------------------------ Abspielen im Vollbild
  const stage = $('kids-stage'), video = $('kids-video');
  function say(text) { const m = $('kids-stage-msg'); m.hidden = !text; m.textContent = text || ''; }
  function fullscreen() {
    const fs = stage.requestFullscreen || stage.webkitRequestFullscreen;
    if (fs) { try { const p = fs.call(stage); if (p && p.catch) p.catch(() => {}); return; } catch (e) { /* weiter unten */ } }
    if (video.webkitEnterFullscreen) { try { video.webkitEnterFullscreen(); } catch (e) { /* iPhone: erst nach dem Start */ } }
  }
  const position = () => state.offset + (video.currentTime || 0);
  function report(done) {
    const v = state.current; if (!v || !v.key) return;
    const total = v.duration || (Number.isFinite(video.duration) ? video.duration : 0);
    if (!total) return;
    state.lastSent = Date.now();
    const pos = position();
    api('watch-progress', {key: v.key, pos, duration: total, done: !!done, kids_profile: state.profile || undefined,
      info: {title: v.title, source: v.type === 'abo' ? 'download' : v.source, kind: v.type === 'episode' ? 'episode' : 'movie', ref: v.ref}}).then(r => {
      if (r && r.stored) { v.new = false; v.done = !!r.done; v.progress = r.done ? 0 : pos / total; v.pos = r.done ? 0 : pos; }
    }).catch(() => {});
  }
  function stopHls() { if (state.hls) { try { state.hls.destroy(); } catch (e) { /* egal */ } state.hls = null; } }
  function loadHls() {
    if (window.Hls) return Promise.resolve(window.Hls);
    return new Promise(resolve => { const s = document.createElement('script'); s.src = '/hls.min.js'; s.onload = () => resolve(window.Hls || null); s.onerror = () => resolve(null); document.head.append(s); });
  }
  async function play(v, list) {
    clearNext(); stopHls();
    state.current = v; state.list = list || state.list || []; state.offset = 0;
    stage.hidden = false; say('Wird geladen …'); fullscreen();
    document.body.style.overflow = 'hidden';
    const resume = v.pos > 20 && !v.done ? v.pos : 0;
    try {
      const info = await api('kids-play?' + new URLSearchParams(v.ref));
      if (state.current !== v) return;
      if (!v.duration && info.duration) v.duration = Math.round(info.duration);
      const remux = t => { state.offset = t; video.src = info.remux + '&' + new URLSearchParams({t: String(Math.floor(t)), session: Math.random().toString(36).slice(2), token}); };
      const seekTo = t => { if (t) video.addEventListener('loadedmetadata', () => { try { video.currentTime = t; } catch (e) { /* egal */ } }, {once: true}); };
      if (info.mode === 'direct') {
        // eigene Adressen brauchen den Seitenschlüssel, Dateien des Senders nicht
        video.src = info.src.startsWith('/') ? info.src + '&token=' + encodeURIComponent(token) : info.src; seekTo(resume);
      } else if (info.hls && info.url) {
        const H = await loadHls();
        if (state.current !== v) return;
        if (H && H.isSupported()) {
          const hls = new H({startPosition: resume || -1}); state.hls = hls;
          hls.on(H.Events.ERROR, (e, d) => { if (state.hls === hls && d && d.fatal) { stopHls(); if (info.ffmpeg) { remux(position()); video.play().catch(() => {}); } else say('Dieses Video lässt sich gerade nicht abspielen.'); } });
          hls.loadSource(info.url); hls.attachMedia(video);
        } else if (video.canPlayType('application/vnd.apple.mpegurl')) { video.src = info.url; seekTo(resume); }
        else if (info.ffmpeg) remux(resume);
        else throw Error('Dieses Video lässt sich hier nicht abspielen.');
      } else if (info.remux) remux(resume);
      else throw Error('Dieses Video lässt sich gerade nicht abspielen.');
      await video.play().catch(() => say('Zum Starten auf ▶ tippen'));
    } catch (e) { say(e.message || 'Video lässt sich gerade nicht abspielen'); }
  }
  function close() {
    if (state.current && video.currentTime > 0) report(video.ended);
    clearNext(); stopHls(); video.pause(); video.removeAttribute('src'); video.load();
    stage.hidden = true; state.current = null; state.offset = 0; document.body.style.overflow = '';
    const exit = document.exitFullscreen || document.webkitExitFullscreen;
    if ((document.fullscreenElement || document.webkitFullscreenElement) && exit) { try { const p = exit.call(document); if (p && p.catch) p.catch(() => {}); } catch (e) { /* egal */ } }
    render(); load();
  }
  function nextOf(v) {
    if (v.type === 'movie' || v.type === 'live') return null;        // nach einem Film geht es zurück zur Übersicht
    const list = (state.list || []).filter(x => x.type === v.type && x.group === v.group);
    const i = list.findIndex(x => x === v || (x.key && x.key === v.key));
    if (v.type === 'episode') return list[i + 1] || null;
    // erst ungesehene desselben Kanals, sonst das nächste in der Liste
    return list.slice(i + 1).find(x => !x.done) || list.slice(0, i).find(x => !x.done && x.new) || list[i + 1] || null;
  }
  function clearNext() { clearTimeout(state.nextTimer); $('kids-next').hidden = true; $('kids-next-fill').classList.remove('run'); }
  // 0.6.147 (Björn 26.11.2026: „wie bei YouTube … unten neue Videos aus dem verfügbaren Katalog, die dazu passen“):
  // Vorschläge nur aus dem, was die Kinderecke ohnehin zeigt (Abo-Videos, freigegebene Filme und Serien; der Server
  // prüft jede Wiedergabe erneut). Feste Regeln, keine KI: gleicher Kanal bzw. gleiche Reihe, gleiches Thema,
  // gemeinsame Wörter im Titel; Ungesehenes und Neues zuerst; Gesehenes nur, wenn sonst nichts passt.
  const STOP = new Set(['der', 'die', 'das', 'und', 'mit', 'für', 'von', 'den', 'dem', 'des', 'ein', 'eine', 'einer', 'im', 'in', 'am',
    'an', 'auf', 'zu', 'zum', 'zur', 'ist', 'wie', 'was', 'wer', 'the', 'and', 'of', 'to', 'my', 'a', 'folge', 'staffel', 'teil', 'video',
    'neu', 'kinder', 'kids', 'br', 'kika', 'ard', 'zdf', 'wdr', 'ndr', 'swr', 'shorts']);
  const words = text => new Set(String(text || '').toLowerCase().normalize('NFC').split(/[^0-9a-zäöüß]+/)
    .filter(w => w.length >= 4 && !STOP.has(w)));
  const plain = t => String(t || '').toLowerCase().normalize('NFC').replace(/[^0-9a-zäöüß]+/g, ' ').trim();
  // gleiche Reihe: gleicher Titel oder einer ist der Anfang des anderen („Löwenzahn“ / „Löwenzahn mit Peter Lustig“)
  const sameShow = (a, b) => { a = plain(a); b = plain(b); return !!a && !!b && (a === b || a.startsWith(b + ' ') || b.startsWith(a + ' ')); };
  function suggest(v, skip, n) {
    // eine Folge zählt mit ihrer Serie (Titel, Thema); die Serie selbst wird nicht vorgeschlagen
    const show = v.type === 'episode' ? state.show : null;
    const theme = show ? show.theme : v.theme;
    const own = words(v.title + ' ' + (v.type === 'abo' ? channelOf(v).name || '' : '') + ' ' + (show ? show.title : ''));
    const pool = [...state.videos, ...state.movies, ...state.series];
    const scored = [];
    for (const x of pool) {
      // 0.6.152 (Mac-Prüfung 0.6.147: „Löwenzahn mit Peter Lustig“ als erste Kachel nach einer Löwenzahn-Folge): die eigene
      // Serie auch dann auslassen, wenn die Liste inzwischen neu geladen wurde (anderes Objekt, gleiche Kennung/gleicher Titel)
      if (show && x.type === 'series' && ((x.id && x.id === show.id) || sameShow(x.title, show.title))) continue;
      if (x === v || x === show || (x.key && x.key === v.key) || (x.id && x.id === v.id && x.type === v.type) || x === skip) continue;
      let score = 0;
      if (v.type === 'abo' && x.type === 'abo' && x.abo === v.abo) score += 3;
      if (v.type !== 'abo' && x.type !== 'abo' && x.theme && x.theme === theme && x.theme !== 'mehr') score += 2;
      let shared = 0;
      for (const w of words(x.title + ' ' + (x.type === 'abo' ? channelOf(x).name || '' : ''))) if (own.has(w)) shared++;
      score += Math.min(3, shared) * 1.5;
      // schwacher Rückfall, damit nach jedem Video etwas kommt: dieselbe Art (Abo-Video bzw. Film/Serie)
      if (!score) { if ((x.type === 'abo') !== (v.type === 'abo')) continue; score = .25; }
      if (x.done) score -= 2; else { score += 1; if (x.new) score += .5; if (x.progress > 0) score += .5; }
      if (x.local && x.type !== 'abo') score += 1;     // 0.6.148: Geladenes bevorzugen (spielt ohne Netz)
      if (x.type === v.type) score += .5;
      scored.push([score, hash(String(v.key || v.id || v.title) + '|' + String(x.key || x.id || x.title)) % 1000, x]);
    }
    scored.sort((a, b) => b[0] - a[0] || a[1] - b[1]);
    return scored.slice(0, n || 8).map(e => e[2]);
  }
  window.__kidsSuggest = (title, n) => { const v = [...state.videos, ...state.movies, ...state.series].find(x => x.title === title);
    return v ? suggest(v, null, n).map(x => x.title) : null; };   // Klicktest
  const listOf = x => x.type === 'abo' ? state.videos.filter(y => y.abo === x.abo) : x.type === 'movie' ? state.movies : state.series;
  function showSuggestions(v, skip) {
    const list = suggest(v, skip, 8), host = $('kids-suggest-list');
    host.replaceChildren(...list.map(x => {
      const b = tile(x, listOf(x));
      b.onclick = () => {
        if (x.type === 'series') { close(); openSeries(x); }
        else play(x, listOf(x));
      };
      return b;
    }));
    $('kids-suggest').hidden = !list.length;
    $('kids-next').classList.toggle('has-suggest', list.length > 0);
    host.scrollLeft = 0;
    return list.length;
  }
  function offerNext() {
    const v = state.current, n = v && nextOf(v);
    const many = v ? showSuggestions(v, n) : 0;
    if (!n && !many) { setTimeout(close, 1500); return; }
    for (const id of ['kids-next-head', 'kids-next-play', 'kids-next-bar']) $(id).hidden = !n;
    $('kids-next').hidden = false;
    if (!n) {   // nach einem Film: nur die Vorschläge, ohne Countdown; nach einer Minute ohne Wahl zurück
      $('kids-suggest').onpointerdown = $('kids-suggest').onfocusin = $('kids-suggest').onpointerover = $('kids-suggest').onpointermove = null;
      $('kids-suggest-list').onscroll = null;
      $('kids-next-stop').focus();
      state.nextTimer = setTimeout(close, 60000);
      return;
    }
    $('kids-next-title').textContent = n.title;
    const img = $('kids-next-img'); if (n.picture) img.src = n.picture; else img.removeAttribute('src');
    const fill = $('kids-next-fill'); fill.classList.remove('run'); void fill.offsetWidth; fill.classList.add('run');
    $('kids-next-play').onclick = () => play(n, state.list);
    $('kids-next-play').focus();
    state.nextTimer = setTimeout(() => play(n, state.list), 6000);
    // wer in den Vorschlägen blättert oder darauf zeigt, möchte selbst wählen: Countdown anhalten
    const hold = () => { clearTimeout(state.nextTimer); fill.classList.remove('run'); };
    $('kids-suggest').onpointerdown = hold; $('kids-suggest').onfocusin = hold; $('kids-suggest-list').onscroll = hold;
    // 0.6.152 (Mac-Prüfung 0.6.147: Darüberfahren hielt nicht an): Maus über den Vorschlägen hält an – auch wenn sie
    // schon dort stand, als der Endbildschirm erschien (dann kommt kein pointerover, aber die erste Bewegung)
    const hover = e => { if (e.pointerType === 'mouse') hold(); };
    $('kids-suggest').onpointerover = hover; $('kids-suggest').onpointermove = hover;
  }
  video.addEventListener('playing', () => say(''));
  video.addEventListener('waiting', () => say('Lädt …'));
  video.addEventListener('timeupdate', () => { if (Date.now() - state.lastSent > 10000 && position() > 20) report(false); });
  video.addEventListener('pause', () => { if (!video.ended && position() > 20) report(false); });
  video.addEventListener('ended', () => { report(true); offerNext(); });
  video.addEventListener('error', () => { if (video.getAttribute('src') && !state.hls) say('Dieses Video lässt sich nicht abspielen.'); });
  $('kids-close').onclick = close;
  $('kids-next-stop').onclick = close;
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !stage.hidden) close(); });
  // Verlässt das Gerät den Vollbildmodus (Wischgeste, Esc), bleibt das Video im Fenster; „✕“ schließt.
  let idle = 0;
  const wake = () => { stage.classList.remove('idle'); clearTimeout(idle); idle = setTimeout(() => { if (!video.paused) stage.classList.add('idle'); }, 3000); };
  ['mousemove', 'touchstart', 'click'].forEach(ev => stage.addEventListener(ev, wake, {passive: true}));
  video.addEventListener('play', wake);

  // ------------------------------------------------------------ 0.6.170: Wer schaut? (Kinderprofile)
  function showProfile() {
    const chip = $('kids-profile'); if (!chip) return;
    const p = state.profiles.find(x => String(x.id) === state.profile);
    chip.hidden = !p || state.profiles.length < 2;
    if (p) { chip.textContent = p.name; chip.style.background = p.color; }
  }
  function chooseProfile() {
    const box = $('kids-who'), list = $('kids-who-list'); if (!box) return;
    list.replaceChildren();
    for (const p of state.profiles) {
      const b = make('button', 'kids-who-card'); b.type = 'button'; b.style.background = p.color;
      b.append(make('span', 'kids-who-letter', (p.name || '?').slice(0, 1).toLocaleUpperCase('de')), make('strong', '', p.name));
      b.onclick = () => {
        storeProfile(p.id); state.profile = String(p.id); box.hidden = true; state.sig = ''; window.__kidsForce = true; load();
        // 0.6.172 (Mac-Prüfung 0.6.170, Hinweis a): offene Folgenliste mit dem Stand des neuen Kindes neu laden
        if (state.show) { const s = state.show; s.loaded = false; s.failed = ''; openSeries(s); }
      };
      list.append(b);
    }
    box.hidden = false;
    const first = list.querySelector('button'); if (first) first.focus();
  }
  if ($('kids-profile')) $('kids-profile').onclick = () => chooseProfile();

  // ------------------------------------------------------------ Elternbereich: 2 Sekunden halten
  // 0.6.171: mit PIN sperrt die Kinderecke diesen Browser (kids_lock.py); „Eltern“ fragt dann die PIN ab
  const lockState = {pin: false};
  async function lockBrowser() {
    try { const d = await api('kids-lock'); lockState.pin = !!d.pin; if (d.pin && !d.locked) await api('kids-lock', {action: 'lock'}); }
    catch (e) { /* ohne Server bleibt es beim alten Stand */ }
  }
  lockBrowser();
  function askPin() {
    const box = $('kids-pin'), dots = $('kids-pin-dots'), msg = $('kids-pin-msg'); let pin = '';
    const show = () => { dots.textContent = '●'.repeat(pin.length) + '○'.repeat(Math.max(0, 4 - pin.length)); };
    const pad = $('kids-pin-pad'); pad.replaceChildren(); msg.textContent = ''; show();
    const send = async () => {
      if (pin.length < 4) { msg.textContent = 'Mindestens 4 Ziffern'; return; }
      try { await api('kids-lock', {action: 'unlock', pin}); location.href = '/'; }
      catch (e) { msg.textContent = e.message; pin = ''; show(); }
    };
    for (const k of ['1', '2', '3', '4', '5', '6', '7', '8', '9', '⌫', '0', 'OK']) {
      const b = make('button', 'kids-pin-key' + (k === 'OK' ? ' ok' : ''), k); b.type = 'button';
      b.onclick = () => { if (k === '⌫') pin = pin.slice(0, -1); else if (k === 'OK') return send(); else if (pin.length < 6) pin += k; show(); };
      pad.append(b);
    }
    $('kids-pin-close').onclick = () => { box.hidden = true; };
    box.hidden = false;
  }
  const leave = async () => {
    try { const d = await api('kids-lock'); lockState.pin = !!d.pin; if (d.locked) return askPin(); } catch (e) { /* weiter wie bisher */ }
    location.href = '/';
  };
  const parents = $('kids-parents'); let hold = 0;
  const start = e => { e.preventDefault(); parents.classList.add('holding'); hold = setTimeout(leave, 2000); };
  const stop = () => { parents.classList.remove('holding'); clearTimeout(hold); };
  parents.addEventListener('pointerdown', start); ['pointerup', 'pointerleave', 'pointercancel'].forEach(ev => parents.addEventListener(ev, stop));
  parents.addEventListener('click', e => e.preventDefault());
  parents.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { if (!hold || !parents.classList.contains('holding')) start(e); } });
  parents.addEventListener('keyup', stop);

  load();
  setInterval(load, 60000);
  window.__kidsReload = load;   // Klicktest: Aktualisierung auslösen
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
