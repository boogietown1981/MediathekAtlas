/* 0.5.81: Merkliste and "Weiterschauen" (from HomeTube: favourite, pinned, last watched).
   The server keeps them (watch_state.py), so every browser and device of this MediathekAtlas
   shows the same list. This file
   - adds the "Merken" switch to every film and series tile (window.AtlasWatch.button),
   - shows "Weiterschauen" and "Merkliste" above the dashboard catalogue,
   - hands the positions known to the server to the player (window.AtlasPlayerSync). */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, value, cls) => {
    const n = document.createElement(tag);
    if (value !== undefined) n.textContent = String(value);
    if (cls) n.className = cls;
    return n;
  };
  const KEY = /^[A-Za-z0-9_.:\-]{1,200}$/;
  const SOURCE_LABEL = {mediatheken: 'ARD, ZDF & Co.', lokal: 'Lokales Archiv', netzkino: 'Netzkino', pluto: 'Pluto TV', justwatch: 'JustWatch TV',
    rakuten: 'Rakuten TV', youtube: 'YouTube', joyn: 'Joyn', toggo: 'TOGGO', crunchyroll: 'Crunchyroll', plex: 'Plex', servustv: 'ServusTV', redbulltv: 'Red Bull TV', dmax: 'DMAX & TLC', filmfriend: 'filmfriend', dailyme: 'dailyme TV', rtlplus: 'RTL+', download: 'Download'};
  const KIND_LABEL = {movie: 'Film', series: 'Serie', episode: 'Folge', music: 'Musik'};
  let state = {continue: [], marked: [], progress: {}, marks: {}};
  const buttons = new Set();   // live "Merken" buttons, repainted when a mark changes
  let timer = 0;
  const fmt = s => {
    s = Math.max(0, Math.floor(s || 0));
    const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, '0');
    return h ? h + ':' + String(m).padStart(2, '0') + ':' + x : m + ':' + x;
  };
  const posterOkay = v => typeof v === 'string' && /^https:\/\/[a-z0-9.-]+\//i.test(v) && !/[\s<>'"]/.test(v);

  // The same key the player uses for its positions: '<plattform>:<id>', the work id for ARD, ZDF & Co.
  function keyOf(item) {
    if (!item || !item.id) return '';
    const key = item.source === 'mediatheken' ? String(item.id) : item.source + ':' + item.id;
    return KEY.test(key) ? key : '';
  }
  function infoOf(item) {
    const raw = item.raw || {};
    return {title: item.title || '', source: item.source || '',
      kind: item.series_parent || item.kind === 'series' ? 'series' : item.kind === 'episode' ? 'episode' : 'movie',
      year: Number(item.year) || null, poster: posterOkay(item.poster) ? item.poster : '',
      open: {id: String(item.id || ''), series_key: item.series_key || '', show_key: raw.show_key || '',
        work_id: raw.work_id || '', series_parent: !!item.series_parent}};
  }
  const marked = key => !!(state.marks[key] && state.marks[key].favorite);
  function paintButton(b) {
    const on = marked(b.dataset.watchKey);
    b.textContent = on ? '★ Gemerkt' : '☆ Merken';
    b.title = on ? 'Von der Merkliste nehmen' : 'Auf die Merkliste setzen';
    b.setAttribute('aria-pressed', String(on));
    b.classList.toggle('on', on);
  }
  function repaintButtons() {
    for (const b of [...buttons]) { if (!b.isConnected) buttons.delete(b); else paintButton(b); }
  }
  function button(item) {
    const key = keyOf(item);
    if (!key) return null;
    const b = el('button', '', 'atlas-watch-mark');
    b.type = 'button'; b.dataset.watchKey = key;
    paintButton(b);
    b.onclick = async event => {
      event.stopPropagation();
      b.disabled = true;
      try { await setMark(key, {favorite: !marked(key)}, infoOf(item)); }
      catch (e) { window.notice?.('Merkliste: ' + e.message, 'error'); }
      finally { b.disabled = false; }
    };
    buttons.add(b);
    return b;
  }
  async function setMark(key, change, info) {
    const result = await window.api('watch-mark', {key, ...change, info});
    state.marks[key] = {favorite: result.favorite, pinned: result.pinned};
    repaintButtons();
    await load();
    return result;
  }

  // Opens the title page of an entry of the Merkliste.
  async function openEntry(entry) {
    const o = entry.open || {}, id = o.id || entry.key.split(':').slice(1).join(':');
    if (entry.source && entry.source !== 'mediatheken' && entry.source !== 'download') {
      if (!window.AtlasPortalTitle) { window.notice?.('Die Titelseite ist nicht geladen; Seite neu laden.', 'error'); return; }
      window.AtlasPortalTitle.open(entry.source, entry.source === 'netzkino' && entry.kind === 'series' && o.series_key ? o.series_key : id);
      return;
    }
    if (o.series_parent && o.show_key && typeof openShow === 'function') { openShow(o.show_key); return; }
    // ARD, ZDF & Co.: the title page needs the catalogue entry; look it up by title and work id.
    try {
      const data = await window.api('catalog?' + new URLSearchParams({query: entry.title, downloaded: 'all', kind: entry.kind === 'movie' ? 'movie' : entry.kind === 'series' || entry.kind === 'episode' ? 'series' : ''}));
      const hit = (data.items || []).find(x => x.work_id === entry.key || x.work_id === o.work_id);
      if (hit && typeof openTitle === 'function') openTitle(hit);
      else window.notice?.('„' + entry.title + '“ steht derzeit nicht im Katalog der Mediatheken.');
    } catch (e) { window.notice?.('Titel konnte nicht geöffnet werden: ' + e.message, 'error'); }
  }
  function resume(entry) {
    if (typeof window.playRef !== 'function') { window.notice?.(window.atlasPlayerMissing?.('watchlist') || 'Der Player ist nicht geladen; Seite neu laden.', 'error'); return; }
    if (!entry.ref || !Object.keys(entry.ref).length) { openEntry(entry); return; }
    window.playRef(entry.ref, entry.title, entry.key);
  }

  function tile(entry, mode) {
    const card = el('article', undefined, 'atlas-watch-tile');
    const art = el('div', undefined, 'atlas-watch-art');
    if (posterOkay(entry.poster)) { const img = el('img'); img.src = (window.atlasArtUrl||(u=>u))(entry.poster); img.loading = 'lazy'; img.alt = ''; img.referrerPolicy = 'no-referrer'; art.append(img); }
    else art.append(el('span', (entry.title || '?').slice(0, 1).toUpperCase()));
    const text = el('div', undefined, 'atlas-watch-text');
    text.append(el('small', [SOURCE_LABEL[entry.source], KIND_LABEL[entry.kind], entry.year].filter(Boolean).join(' · ')));
    text.append(el('strong', entry.title));
    const actions = el('div', undefined, 'atlas-watch-actions');
    if (mode === 'continue') {
      const share = entry.duration ? Math.min(100, Math.round(entry.pos / entry.duration * 100)) : 0;
      const bar = el('div', undefined, 'atlas-watch-bar'); const fill = el('i'); fill.style.width = share + '%'; bar.append(fill);
      bar.setAttribute('role', 'progressbar'); bar.setAttribute('aria-valuemin', '0'); bar.setAttribute('aria-valuemax', '100'); bar.setAttribute('aria-valuenow', String(share));
      text.append(bar, el('span', fmt(entry.pos) + (entry.duration ? ' von ' + fmt(entry.duration) : '') + ' gesehen', 'muted'));
      const go = el('button', '▶ Fortsetzen', 'primary'); go.type = 'button'; go.onclick = () => resume(entry);
      const drop = el('button', 'Entfernen'); drop.type = 'button'; drop.title = 'Aus „Weiterschauen“ entfernen; der Titel selbst bleibt';
      drop.onclick = async () => {
        drop.disabled = true;
        try { await window.api('watch-forget', {key: entry.key}); try { localStorage.removeItem('atlas-play:' + entry.key); } catch {} await load(); }
        catch (e) { window.notice?.(e.message, 'error'); drop.disabled = false; }
      };
      actions.append(go, drop);
    } else {
      const open = el('button', 'Öffnen', 'primary'); open.type = 'button'; open.onclick = () => openEntry(entry);
      const drop = el('button', 'Entfernen'); drop.type = 'button'; drop.title = 'Von der Merkliste nehmen';
      drop.onclick = async () => {
        drop.disabled = true;
        try { await setMark(entry.key, {favorite: false}, null); }
        catch (e) { window.notice?.(e.message, 'error'); drop.disabled = false; }
      };
      actions.append(open, drop);
    }
    text.append(actions);
    card.append(art, text);
    return card;
  }

  // 0.6.275 (Code-Review 0.6.252 U1): dieselbe Karte wie im Katalog (AtlasCards.shell, Variante A); tile() bleibt Rückfall,
  // falls unified_catalog.js nicht geladen ist
  function forget(entry, mode, b) {
    b.disabled = true;
    const run = mode === 'continue'
      ? async () => { await window.api('watch-forget', {key: entry.key}); try { localStorage.removeItem('atlas-play:' + entry.key); } catch {} await load(); }
      : () => setMark(entry.key, {favorite: false}, null);
    Promise.resolve().then(run).catch(e => { window.notice?.(e.message, 'error'); b.disabled = false; });
  }
  function card(entry, mode) {
    const C = window.AtlasCards;
    if (!C?.shell) return tile(entry, mode);
    const cont = mode === 'continue';
    const share = cont && entry.duration ? Math.min(100, Math.round(entry.pos / entry.duration * 100)) : 0;
    let bar = null;
    if (cont) {
      bar = el('span', undefined, 'atlas-uc-bar'); const fill = el('i'); fill.style.width = share + '%'; bar.append(fill);
      bar.setAttribute('role', 'progressbar'); bar.setAttribute('aria-valuemin', '0'); bar.setAttribute('aria-valuemax', '100'); bar.setAttribute('aria-valuenow', String(share));
    }
    return C.shell({
      poster: posterOkay(entry.poster) ? entry.poster : '', onOpen: () => openEntry(entry), corner: [bar],
      source: SOURCE_LABEL[entry.source] || entry.source || '', title: entry.title,
      meta: [KIND_LABEL[entry.kind], entry.year].filter(Boolean).join(' · '),
      status: cont ? {text: '▶ ' + fmt(entry.pos) + (entry.duration ? ' von ' + fmt(entry.duration) : '') + ' gesehen', tone: 'busy', fill: share} : null,
      main: cont ? {label: '▶ Fortsetzen', play: true, onClick: () => resume(entry)} : {label: 'Öffnen', onClick: () => openEntry(entry)},
      icons: [cont ? C.icon('ⓘ', 'Details', () => openEntry(entry)) : null,
              C.icon('✕', cont ? 'Aus „Weiterschauen“ entfernen; der Titel selbst bleibt' : 'Von der Merkliste nehmen', (ev, b) => forget(entry, mode, b))]});
  }
  // Eine Zeile Karten, der Rest hinter „Alle n anzeigen“ (kein Querscrollen; Björn 1.12. zur Kinderecke)
  const expanded = {continue: false, marked: false};
  // 0.6.276 (Mac-Befund 0.6.275 K1: „kompakt“ blieb bei 4 Karten): Spalten so, wie das Raster sie für die gewählte
  // Kartengröße tatsächlich legt (grid-template-columns), Schätzung nur, solange die Gruppe zugeklappt ist
  function columns(row) {
    const tracks = row.isConnected && row.clientWidth ? getComputedStyle(row).gridTemplateColumns.split(' ').filter(Boolean).length : 0;
    if (tracks > 0 && row.classList.contains('atlas-uc-grid')) return tracks;
    const width = row.clientWidth || row.parentElement?.clientWidth || 0;
    const min = {compact: 191, large: 329}[document.body.dataset.cardSize] || 250;
    return width ? Math.max(1, Math.floor((width + 15) / min)) : 6;
  }
  function host() {
    let box = $('atlas-watch');
    if (box) return box;
    const discover = $('discover');
    if (!discover) return null;
    box = el('section'); box.id = 'atlas-watch'; box.hidden = true; box.setAttribute('aria-label', 'Weiterschauen und Merkliste');
    for (const [id, label] of [['continue', 'Weiterschauen'], ['marked', 'Merkliste']]) {
      const group = el('details', undefined, 'atlas-watch-group'); group.id = 'atlas-watch-' + id;
      let open = id === 'continue';
      try { const saved = localStorage.getItem('atlas-watch-open:' + id); if (saved !== null) open = saved === '1'; } catch {}
      group.open = open;
      group.addEventListener('toggle', () => { try { localStorage.setItem('atlas-watch-open:' + id, group.open ? '1' : '0'); } catch {} if (group.open) render(); });
      const summary = el('summary'); summary.append(el('strong', label), el('span', '', 'atlas-watch-count'));
      group.append(summary, el('div', undefined, 'atlas-watch-row'));
      box.append(group);
    }
    discover.prepend(box);
    return box;
  }
  function render() {
    const box = host();
    if (!box) return;
    let any = false;
    for (const id of ['continue', 'marked']) {
      const group = $('atlas-watch-' + id), rows = state[id] || [];
      group.hidden = !rows.length; any = any || rows.length > 0;
      group.querySelector('.atlas-watch-count').textContent = rows.length ? String(rows.length) : '';
      const row = group.querySelector('.atlas-watch-row'), shell = !!window.AtlasCards?.shell;
      row.classList.toggle('atlas-uc-grid', shell);
      const limit = shell && !expanded[id] ? columns(row) : rows.length;
      row.replaceChildren(...rows.slice(0, limit).map(r => card(r, id)));
      let more = group.querySelector('.atlas-uc-more-row');
      if (shell && rows.length > columns(row)) {
        if (!more) { more = el('div', undefined, 'atlas-uc-more-row'); group.append(more); }
        const b = el('button', expanded[id] ? 'Weniger anzeigen' : 'Alle ' + rows.length + ' anzeigen'); b.type = 'button';
        b.onclick = () => { expanded[id] = !expanded[id]; render(); };
        more.replaceChildren(b);
      } else if (more) more.remove();
    }
    box.hidden = !any;
  }
  async function load() {
    let data;
    try { data = await window.api('watch'); }
    catch (e) { console.warn('MediathekAtlas: Merkliste nicht geladen', e); return; }
    state = {continue: data.continue || [], marked: data.marked || [], progress: data.progress || {}, marks: data.marks || {}};
    try { window.AtlasPlayerSync?.(state.progress); } catch (e) { console.warn(e); }
    render(); repaintButtons(); repaintProgress();
  }
  let resized = 0;
  const again = () => { clearTimeout(resized); resized = setTimeout(() => { if ($('atlas-watch') && !$('atlas-watch').hidden) render(); }, 250); };
  window.addEventListener('resize', again);
  try { new MutationObserver(again).observe(document.body, {attributes: true, attributeFilter: ['data-card-size']}); } catch {}
  // The player reports every ten seconds; one reload shortly after the last report is enough.
  function changed() { clearTimeout(timer); timer = setTimeout(() => load(), 1500); }

  // 0.6.149 (Björn: Fortschritt bzw. „schon geschaut“ wie bei YouTube): Balken und „✓ Gesehen“ auf Katalogkarten.
  // Die Karte legt ein Element mit data-progress-key an; nach jedem Laden der Stände wird es gefüllt.
  function progressOf(key) {
    const p = (state.progress || {})[key];
    if (!p) return null;
    return {done: !!p.done, share: p.done ? 1 : (p.duration > 0 ? Math.min(1, (p.pos || 0) / p.duration) : 0), pos: p.pos || 0};
  }
  function paintProgress(node) {
    const p = progressOf(node.dataset.progressKey);
    node.replaceChildren();
    node.hidden = !p || (!p.done && p.share <= 0);
    if (node.hidden) return;
    node.classList.toggle('is-done', p.done);
    if (p.done) { node.append(el('span', '✓ Gesehen', 'atlas-seen')); return; }
    const bar = el('span', '', 'atlas-progress-bar'), fill = el('i');
    fill.style.width = Math.max(2, Math.round(p.share * 100)) + '%'; bar.append(fill);
    bar.title = 'Weiter bei ' + fmt(p.pos); node.append(bar);
  }
  const progressNodes = new Set();
  function progressNode(item) {
    const key = keyOf(item);
    if (!key) return null;
    const node = el('div', '', 'atlas-progress'); node.dataset.progressKey = key;
    progressNodes.add(node); paintProgress(node);
    return node;
  }
  function repaintProgress() {
    for (const n of [...progressNodes]) { if (!n.isConnected) progressNodes.delete(n); else paintProgress(n); }
  }
  window.AtlasWatch = {button, changed, reload: load, keyOf, progressNode, progressOf, marks: () => state.marks,
    setPinned: (key, pinned, info) => setMark(key, {pinned}, info)};
  document.addEventListener('atlas-view', e => { if (e.detail && e.detail.view === 'discover') load(); });
  load();
})();
