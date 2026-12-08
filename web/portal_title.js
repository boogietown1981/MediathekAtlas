/* One title page for Netzkino, Pluto TV and JustWatch TV (0.5.42).
   Björn (12.11.2026): details must look the same on every platform, in the catalogue and in the
   platform tabs, without losing what only one provider publishes. The page uses the Mediathek title
   page (titleview.js: hero with poster, facts, ★ rating, actions, overview, info, cast) and adds the
   same sections for every portal: episodes (series), offline copies (30 days), the IMDb/TVDB/TMDB/
   OMDb/Wikidata check and "Angaben von <Anbieter>". Data: /api/portal-title (portal_title.py). */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const make = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
  const SOURCES = {
    // 0.6.151: lokales Filmarchiv – liegt schon als Datei vor, daher keine Offline-Aufträge und kein Anbieter-Link
    lokal: {play: () => window.playLokal, jobs: () => '', add: '', action: '', enrich: 'lokal-enrich'},
    netzkino: {play: () => window.playNetzkino, jobs: id => 'netzkino-downloads?id=' + encodeURIComponent(id), add: 'netzkino-download-add',
      action: 'netzkino-download-action', enrich: 'netzkino-enrich', external: 'Bei Netzkino öffnen'},
    pluto: {play: () => window.playPluto, jobs: id => 'pluto-downloads?id=' + encodeURIComponent(id), add: 'pluto-download-add',
      action: 'offline-download-action', enrich: 'pluto-enrich'},
    justwatch: {play: () => window.playJustWatch, jobs: id => 'justwatch-downloads?id=' + encodeURIComponent(id), add: 'justwatch-download-add',
      action: 'offline-download-action', enrich: 'justwatch-enrich', external: 'Bei JustWatch ansehen'},
    rakuten: {play: () => window.playRakuten, jobs: id => 'rakuten-downloads?id=' + encodeURIComponent(id), add: 'rakuten-download-add',
      action: 'offline-download-action', enrich: 'rakuten-enrich', external: 'Bei Rakuten TV ansehen'},
    joyn: {play: () => null, jobs: id => 'joyn-downloads?id=' + encodeURIComponent(id), add: '',
      action: 'offline-download-action', enrich: 'joyn-enrich', external: 'Bei Joyn ansehen'},
    plex: {play: () => window.playPlex, jobs: id => 'plex-downloads?id=' + encodeURIComponent(id), add: 'plex-download-add',
      action: 'offline-download-action', enrich: 'plex-enrich', external: 'Bei Plex ansehen'},
    servustv: {play: () => window.playServusTV, jobs: id => 'servustv-downloads?id=' + encodeURIComponent(id), add: 'servustv-download-add',
      action: 'offline-download-action', enrich: 'servustv-enrich', external: 'Bei ServusTV ansehen'},
    redbulltv: {play: () => window.playRedBullTV, jobs: id => 'redbulltv-downloads?id=' + encodeURIComponent(id), add: 'redbulltv-download-add',
      action: 'offline-download-action', enrich: 'redbulltv-enrich', external: 'Bei Red Bull TV ansehen'},
    dmax: {play: () => window.playDmax, jobs: id => 'dmax-downloads?id=' + encodeURIComponent(id), add: '',
      action: 'offline-download-action', enrich: 'dmax-enrich', external: 'Beim Sender ansehen'},
    filmfriend: {play: () => null, jobs: id => 'filmfriend-downloads?id=' + encodeURIComponent(id), add: '',
      action: 'offline-download-action', enrich: 'filmfriend-enrich', external: 'Bei filmfriend ansehen'},
    dailyme: {play: () => null, jobs: id => 'dailyme-downloads?id=' + encodeURIComponent(id), add: '',
      action: 'offline-download-action', enrich: 'dailyme-enrich', external: 'Bei dailyme ansehen'},
    rtlplus: {play: () => null, jobs: id => 'rtlplus-downloads?id=' + encodeURIComponent(id), add: '',
      action: 'offline-download-action', enrich: 'rtlplus-enrich', external: 'Bei RTL+ ansehen'},
    toggo: {play: () => window.playToggo, jobs: id => 'toggo-downloads?id=' + encodeURIComponent(id), add: '',
      action: 'offline-download-action', enrich: 'toggo-enrich', external: 'Bei TOGGO ansehen'},
    crunchyroll: {play: () => null, jobs: id => 'crunchyroll-downloads?id=' + encodeURIComponent(id), add: '',
      action: 'offline-download-action', enrich: 'crunchyroll-enrich', external: 'Bei Crunchyroll ansehen'},
    youtube: {play: () => window.playYouTube, jobs: id => 'youtube-downloads?id=' + encodeURIComponent(id), add: 'youtube-download-add',
      action: 'offline-download-action', enrich: 'youtube-enrich', external: 'Bei YouTube ansehen'}
  };
  const ACTIVE = ['queued', 'downloading', 'tagging'];
  const LABELS = {queued: 'Vorgemerkt', downloading: 'Lädt', tagging: 'MKV wird erstellt', done: 'Offline verfügbar', error: 'Fehler',
    cancelled: 'Abgebrochen', interrupted: 'Unterbrochen', expired: 'Abgelaufen und entfernt', removed: 'Gelöscht'};
  const REF = {unchecked: 'Noch nicht abgeglichen; der Abgleich läuft automatisch im Hintergrund.',
    candidate: 'Eindeutige Referenz gefunden', review: 'Widersprüchliche Referenzen · keine automatische Zuordnung',
    no_match: 'Keine ausreichend eindeutige Referenz gefunden', partial: 'Einige Anbieter waren nicht erreichbar; wird später erneut geprüft'};
  const day = ts => new Date(ts * 1000).toLocaleDateString('de-DE', {day: '2-digit', month: '2-digit', year: 'numeric'});
  const mib = n => (Number(n || 0) / 1048576).toLocaleString('de-DE', {maximumFractionDigits: 1}) + ' MiB';
  const mins = s => s ? Math.round(s / 60) + ' Min.' : '';
  const https = v => typeof v === 'string' && /^https:\/\/[a-z0-9.-]+\//i.test(v) && !/[\s<>'"]/.test(v);
  // 0.5.91: direkter Player-Link + Autostart-Kennung für Anbieter mit Kopierschutz (web/direct_start.js)
  const direct = (source, url) => window.AtlasDirect ? window.AtlasDirect.href(source, url) : url;
  // Portal artwork comes from the provider's own image hosts (validated https, no referrer).
  // 0.6.185: Cover-Datei eines lokalen Titels (eigener Server, Seiten-Token wie /api/kids-image)
  const localArt = url => typeof url === 'string' && /^\/api\/kids-image\?lokal=[fse][0-9a-f]{20}$/.test(url) ?
    url + '&token=' + encodeURIComponent(document.querySelector('meta[name=atlas-token]')?.content || (typeof token === 'string' ? token : '')) : '';
  const image = (url, alt) => {
    if (/^\/api\/kids-image\?lokal=[fse][0-9a-f]{20}&token=/.test(url || '')) url = String(url);
    else if (!https(url)) return null;
    const img = make('img'); img.src = (window.atlasArtUrl||(u=>u))(url); img.alt = alt || ''; img.loading = 'lazy'; img.decoding = 'async';
    img.referrerPolicy = 'no-referrer'; img.onerror = () => img.remove(); return img;
  };
  const epCode = (s, e) => Number.isInteger(s) && Number.isInteger(e) ? 'S' + String(s).padStart(2, '0') + 'E' + String(e).padStart(2, '0') :
    Number.isInteger(e) ? 'Folge ' + e : '';
  let seq = 0, timer = 0;

  function button(text, cls, onclick) { const b = make('button', text, cls); b.type = 'button'; b.onclick = onclick; return b; }
  function link(text, url) {
    const a = make('a', text, 'button');
    if (https(url)) { a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; } else a.setAttribute('aria-disabled', 'true');
    return a;
  }
  function section(title, cls) { const s = make('section', undefined, 'tv-section portal-title-section' + (cls ? ' ' + cls : '')); s.append(make('h2', title)); return s; }
  function play(m, label) {
    const fn = SOURCES[m.source].play();
    // 0.6.45: null = this provider has no player in MediathekAtlas (DRM), not a missing player
    if (fn === null) { window.notice?.(window.atlasProviderOnly?.(m.provider, m.web_url) || 'Nur beim Anbieter abspielbar.'); return; }
    if (typeof fn !== 'function') { window.notice?.(window.atlasPlayerMissing?.('portal_title:' + m.source) || 'Der Player ist nicht geladen; Seite neu laden.', 'error'); return; }
    fn(m.id, label || m.title);
  }

  function ratingChip(r) {
    if (!r || typeof r.value !== 'number') return null;
    // 0.6.259: IMDb/TMDB mit eigenem Symbol (web/rating_icons.js)
    const b = window.AtlasRatingIcons?.badge({source: r.source, value: r.value.toLocaleString('de-DE', {maximumFractionDigits: 1}),
      score: Math.round(r.value * 10), votes: r.votes || 0});
    if (b) { b.classList.add('tv-rating'); return b; }
    const s = make('span', '★ ' + r.value.toLocaleString('de-DE', {maximumFractionDigits: 1}) + (r.source ? ' ' + r.source : ''), 'tv-rating');
    if (r.votes) s.title = Number(r.votes).toLocaleString('de-DE') + ' Stimmen';
    return s;
  }

  // 0.6.250 (Björn 1.12.2026: „Sammlungen von Filmen … wo es sinnvoll Sammlungen gibt“): alle Teile der Filmreihe in
  // Reihenfolge – im Archiv vorhandene öffnen, fehlende im Katalog suchen (Teile laut TMDB-Sammlung bzw. NFO <set>)
  async function collectionSection(m, host, token) {
    const sec = section('Filmreihe: ' + m.collection.name, 'portal-title-collection');
    const row = make('div', undefined, 'tv-collection'); sec.append(make('p', 'Teile werden geladen …', 'muted'), row);
    const expert = host.querySelector('.portal-title-expert'); if (expert) expert.before(sec); else host.append(sec);
    let d;
    try { d = await window.api('film-collection?' + new URLSearchParams({name: m.collection.name, tmdb: m.collection.tmdb_id || ''})); }
    catch (e) { sec.querySelector('p').textContent = 'Filmreihe nicht ladbar: ' + e.message; return; }
    if (token !== seq || !sec.isConnected) return;
    const parts = d.parts || [], have = parts.filter(p => p.local_id).length;
    sec.querySelector('h2').textContent = 'Filmreihe: ' + (d.name || m.collection.name);
    sec.querySelector('p').textContent = parts.length + (parts.length === 1 ? ' Film' : ' Filme') + ' · ' + have + ' im Archiv' +
      (d.source === 'TMDB' ? ' · Teile laut TMDB' : ' · Teile laut NFO') + (d.note ? ' · ' + d.note : '');
    for (const p of parts) {
      const card = make('div', undefined, 'tv-collection-part' + (p.local_id ? '' : ' missing') + (p.local_id === m.id ? ' current' : ''));
      const art = make('div', undefined, 'tv-collection-art'), src = p.local_poster ? localArt(p.local_poster) : p.poster;
      if (src) { const img = make('img'); img.src = (window.atlasArtUrl || (u => u))(src); img.alt = ''; img.loading = 'lazy'; img.referrerPolicy = 'no-referrer'; art.append(img); }
      else art.append(make('span', p.title));
      card.append(art, make('strong', p.title), make('span', (p.year || '') + (p.local_id ? (p.playable ? ' · im Archiv' : ' · Freigabe nicht erreichbar') : ' · fehlt'), 'muted'));
      if (p.local_id && p.local_id !== m.id) { card.tabIndex = 0; card.setAttribute('role', 'button'); card.title = p.title + ' öffnen'; card.onclick = () => open('lokal', p.local_id); card.onkeydown = e => { if (e.key === 'Enter') card.click(); }; }
      else if (!p.local_id) card.append(button('Im Katalog suchen', '', () => { closeTitleView(); window.AtlasUnifiedCatalog?.search?.(p.title); }));
      row.append(card);
    }
  }

  // 0.5.70: the versions that can be saved, one click each (resolution levels of the provider).
  function versionSection(m, host) {
    const node = window.AtlasOffline?.versions(m.source, m.id, m.title); if (!node) return;
    const sec = section('Fassungen zum Herunterladen'); sec.classList.add('portal-title-versions'); sec.append(node); host.append(sec);
  }
  // 0.6.182 (Björn 29.11.2026): derselbe Film in mehreren Dateien – eine Kachel, hier die Fassung wählen (beste zuerst)
  function lokalVersions(m, label, host) {
    // 0.6.301 (BEFUND-06300): eine geteilte Fassung zählt mit allen ihren Dateien
    const files = m.versions.reduce((n, v) => n + Math.max(1, (v.parts || []).length), 0);
    const sec = section('Fassungen · ' + m.versions.length + ' · ' + files + ' Dateien', 'portal-title-lokal-versions'), list = make('div', undefined, 'portal-title-jobs');
    for (const v of m.versions) {
      const row = make('div', undefined, 'portal-title-job lokal-version' + (v.id === m.id ? ' current' : ''));
      const text = make('span', v.label + (v.duration ? ' · ' + mins(v.duration) : '')); text.title = v.file || '';
      if (v.file) text.append(make('small', v.file, 'muted lokal-file'));     // 0.6.212: Dateiname je Fassung
      if (v.runtime_off) text.append(make('small', v.runtime_off === 'nfo' ? '⚠ Laufzeit weicht deutlich ab – andere Fassung oder falsche NFO-Kennung' : '⚠ Laufzeit weicht deutlich ab, möglicherweise andere Schnittfassung', 'lokal-runtime-hint'));
      // 0.6.300: geteilte Fassung (CD1+CD2) – spielt ihre Teile nacheinander
      const split = (v.parts || []).length > 1;
      const b = button(v.id === m.id ? '▶ Abspielen' : split ? '▶ Diese Fassung (Teil 1 von ' + v.parts.length + ')' : '▶ Diese Fassung', v.id === m.id ? 'primary' : '',
        () => split && typeof window.playLokalParts === 'function' ? window.playLokalParts(v.parts, 0, label || m.title) : play({...m, id: v.id}, label));
      b.disabled = !v.playable; if (!v.playable) b.title = 'Freigabe gerade nicht erreichbar';
      row.append(text, b); list.append(row);
    }
    // 0.6.274 (Mac-Befund 0.6.273, 101 Dalmatiner 79 min): nur Hinweis – Kachel, Kennung und NFO bleiben unverändert
    if (m.runtime_hint) sec.append(make('p', '⚠ ' + m.runtime_hint, 'lokal-runtime-hint'));
    sec.append(list); host.append(sec);
  }
  // 0.6.261 (Björn 1.12.2026: „Four Seasons“ = Blu-ray in vier Teilen): Teile eines Titels in Reihenfolge, je mit Abspielen
  function lokalParts(m, label, host) {
    const total = m.parts.reduce((s, p) => s + (p.duration || 0), 0);
    const sec = section('Teile · ' + m.parts.length + (total ? ' · zusammen ' + mins(total) : ''), 'portal-title-lokal-parts'), list = make('div', undefined, 'portal-title-jobs');
    m.parts.forEach((p, i) => {
      const own = p.id === m.id || (p.versions || []).some(v => v.id === m.id);
      const row = make('div', undefined, 'portal-title-job lokal-part' + (own ? ' current' : ''));
      const text = make('span', 'Teil ' + p.number + (p.name ? ' · ' + p.name : '') + (p.duration ? ' · ' + mins(p.duration) : '')); text.title = p.file || '';
      if (p.file) text.append(make('small', p.file + ((p.versions || []).length > 1 ? ' · ' + p.versions.length + ' Fassungen' : ''), 'muted lokal-file'));
      const b = button('▶ Ab Teil ' + p.number, i === 0 ? 'primary' : '', () => playParts(m, label, i));
      b.disabled = !p.playable; if (!p.playable) b.title = 'Freigabe gerade nicht erreichbar';
      row.append(text, b); list.append(row);
    });
    sec.append(list); host.append(sec);
  }
  function playParts(m, label, start) {
    if (typeof window.playLokalParts !== 'function') return play({...m, id: m.parts[start].id}, label);
    window.playLokalParts(m.parts, start, label || m.title);
  }
  async function offlineSection(m, host) {
    const src = SOURCES[m.source], sec = section('Offline ansehen · ' + m.offline.days + ' Tage');
    // 0.6.54: ServusTV and Red Bull TV offer no downloads themselves; the copy is a private one.
    const own = m.source === 'servustv' || m.source === 'redbulltv';
    const note = make('p', (own ? m.provider + ' bietet selbst keine Downloads an. Private Kopie für ' + m.offline.days +
      ' Tage, nie länger als der Titel beim Sender verfügbar ist. Gespeichert wird wie bei Mediathek-Videos (gleicher Ordner, gleiche Benennung, MKV mit NFO); danach wird die Datei automatisch entfernt.' :
      m.provider + ' erlaubt ' + m.offline.days + ' Tage Offline-Nutzung. Gespeichert wird wie bei Mediathek-Videos ' +
      '(gleicher Ordner, gleiche Benennung, MKV mit NFO); die Datei enthält die Werbung des Anbieters und wird danach automatisch entfernt.'), 'muted');
    const list = make('div', undefined, 'portal-title-jobs');
    // 0.5.60: one offline button only (in the header); this section appears once a copy exists.
    window.AtlasOffline?.onChange(m.source, () => sec.isConnected ? (paint(), true) : false);
    sec.hidden = true;
    sec.append(note, list); host.append(sec);
    async function paint() {
      let data; try { data = await window.api(src.jobs(m.id)); } catch (e) { list.textContent = 'Downloadstatus nicht verfügbar: ' + e.message; return; }
      const jobs = (data.items || []).filter(j => !['expired', 'removed'].includes(j.state));
      list.replaceChildren(); sec.hidden = !jobs.length;
      for (const j of jobs) {
        const row = make('div', undefined, 'nk-offline-job nk-offline-' + j.state);
        row.append(make('strong', (LABELS[j.state] || j.state) + ' · ' + (j.target_name || j.title || '')));
        if (j.state === 'queued' && j.not_before) row.append(make('small', 'Startet um ' + new Date(j.not_before * 1000).toLocaleTimeString('de-DE', {hour: '2-digit', minute: '2-digit'}) + ' Uhr (Jugendschutz-Zeitfenster von JustWatch)', 'muted'));
        if (j.state === 'downloading') row.append(make('small', mib(j.received) + (j.total ? ' / ca. ' + mib(j.total) : '')));
        if (j.state === 'done' && j.offline_until) row.append(make('small', 'Offline nutzbar bis ' + day(j.offline_until) + ' · noch ' + j.days_left + (j.days_left === 1 ? ' Tag' : ' Tage'), j.days_left <= 3 ? 'nk-warning' : 'muted'));
        if (j.error) row.append(make('small', 'Fehler: ' + j.error, 'nk-warning'));
        const act = (label, action) => button(label, '', async ev => {
          ev.target.disabled = true;
          try { action === 'retry' ? await window.api('retry', {id: j.id}) : await window.api(src.action, {id: j.id, action}); await paint(); window.AtlasOffline?.refresh(m.source); }
          catch (e) { note.textContent = e.message; ev.target.disabled = false; }
        });
        if (ACTIVE.includes(j.state)) row.append(act('Abbrechen', 'cancel'));
        if (['error', 'cancelled', 'interrupted'].includes(j.state)) row.append(act('Erneut versuchen', 'retry'));
        if (j.state === 'done') row.append(act('Jetzt löschen', 'delete'));
        list.append(row);
      }
    }
    await paint();
  }

  // 0.5.60 (Björn, 12.11.2026, title page of "#Roxy"): candidate lines with tt numbers, "IMDb Offline",
  // "Erscheinungsjahr widersprüchlich" and the provider's access hints do not belong on a film page.
  // Both blocks stay available in one closed area "Technische Angaben" at the end of the page.
  const refName = p => p === 'IMDb Offline' ? 'IMDb' : (p || '');
  const flat = v => (Array.isArray(v) ? v.map(x => x?.name || x) : [v]).map(x => String(x).trim().toLowerCase()).sort().join('|');
  function shownInHead(m, key, v) {
    if (key === 'rating') return typeof m.rating?.value === 'number' && Math.abs(Number(v) - m.rating.value) < 0.15;
    if (key === 'genres') return true;          // Kategorien stehen oben (aus denselben Genres)
    const head = {directors: m.directors, writers: m.writers, country: m.country}[key];
    return head != null && head !== '' && flat(head) === flat(v);
  }
  function referenceSection(m, host) {
    const sec = section('Abgleich mit IMDb, TVDB, TMDB, OMDb und Wikidata');
    const body = make('div');
    const paint = report => {
      body.replaceChildren(make('p', REF[report.status] || 'Wird geprüft'));
      const meta = report.metadata || {}, src = report.field_sources || {}, dl = make('dl', undefined, 'tv-info');
      for (const [key, label] of [['genres', 'Genres'], ['rating', 'Bewertung'], ['directors', 'Regie'], ['writers', 'Drehbuch'], ['country', 'Land']]) {
        const v = meta[key]; if (v == null || v === '' || (Array.isArray(v) && !v.length) || !src[key] || src[key] === m.provider) continue;
        if (shownInHead(m, key, v)) continue;     // 0.6.212: was oben steht, nicht ein zweites Mal
        dl.append(make('dt', label + ' · ' + refName(src[key])), make('dd', key === 'rating' ? v + ' / 10' : Array.isArray(v) ? v.map(x => x.name || x).join(', ') : String(v)));
      }
      if (dl.childElementCount) body.append(dl);
      for (const r of (report.references || []).slice(0, 6))
        body.append(make('small', [refName(r.provider), r.title, r.year, r.reference_id, r.eligible ? 'ausgewählt' : (r.issues || []).join(' / ')].filter(Boolean).join(' · '), 'nk-ref-candidate'));
      if (report.warnings?.length) body.append(make('p', report.warnings.join(' · '), 'nk-ref-warning'));
    };
    paint(m.reference || {});
    const check = button('↻ Erneut abgleichen', '', async () => {
      check.disabled = true; body.replaceChildren(make('p', 'Referenzen werden geprüft …'));
      try { paint(await window.api(SOURCES[m.source].enrich, {id: m.id, force: true})); }
      catch (e) { body.replaceChildren(make('p', 'Abgleich nicht möglich: ' + e.message)); }
      finally { check.disabled = false; }
    });
    sec.append(body, check); host.append(sec);
  }

  function providerSection(m, host) {
    const sec = section('Angaben von ' + m.provider, 'portal-title-provider');
    const dl = make('dl', undefined, 'tv-info');
    // 0.6.212: Datei und Freigabe stehen beim lokalen Archiv schon oben
    const dup = m.source === 'lokal' ? ['Datei', 'Altersfreigabe laut', 'Cover'] : [];
    for (const [k, v] of m.provider_facts || []) if (v && !dup.includes(k)) dl.append(make('dt', k), make('dd', v));
    if (m.source === 'lokal' && m.file?.path) dl.append(make('dt', 'Pfad'), make('dd', m.file.path));
    if (dl.childElementCount) sec.append(dl);
    for (const n of m.notes || []) if (!(m.source === 'lokal' && n === m.file?.problem)) sec.append(make('p', n, 'muted'));
    if (m.source === 'netzkino' && m.kind !== 'series' && window.AtlasNetzkinoDetail?.open) {
      // Netzkino extras (yt-dlp cross-check, separately licensed file) stay in the expert view.
      sec.append(button('Netzkino-Expertenansicht (yt-dlp-Prüfung, separat lizenzierte Datei)', '', () => window.AtlasNetzkinoDetail.open(m.id)));
    }
    host.append(sec);
  }

  // 0.5.45: episodes come with the series model (portal_title.py) and are shown like the Mediathek
  // series page: season tabs ("Alle · n", "Staffel N · n"), one row per episode with play, offline
  // and details, the same for Netzkino, Pluto TV and JustWatch TV (Björn, 12.11.2026).
  function episodesSection(m, host) {
    const src = SOURCES[m.source], episodes = m.episodes || [];
    const sec = section('Staffeln & Folgen · ' + episodes.length, 'portal-title-episodes');
    const tabs = make('div', undefined, 'tv-tabs'), list = make('div', undefined, 'tv-episodes'), head = make('div', undefined, 'tv-sectionhead');
    tabs.setAttribute('role', 'tablist'); head.append(sec.querySelector('h2'), tabs, window.episodeViewSwitch(list)); sec.append(head, list); host.append(sec);
    if (!episodes.length) { list.append(make('p', 'Keine Folgen im Katalog.', 'empty')); return; }
    const seasons = [...new Set(episodes.map(e => e.season))].sort((a, b) => (a ?? 1e9) - (b ?? 1e9));
    let current = 'all';
    const tab = (key, text, count) => {
      const t = button(text + ' · ' + count, 'tv-tab' + (key === current ? ' active' : ''), () => { current = key; paintTabs(); paintRows(); });
      t.setAttribute('role', 'tab'); t.setAttribute('aria-selected', String(key === current)); return t;
    };
    function paintTabs() {
      tabs.replaceChildren();
      if (seasons.length < 2) return;
      tabs.append(tab('all', 'Alle', episodes.length));
      for (const s of seasons) tabs.append(tab(s, s == null ? 'Ohne Staffel' : 'Staffel ' + s, episodes.filter(e => e.season === s).length));
    }
    // 0.6.59: tiles with the play button on the picture: offline copy (local) → built-in player → provider.
    const tiles = [];
    const routeOf = e => {
      const job = window.AtlasOffline?.job(m.source, e.id), fn = src.play();
      if (job?.state === 'done' && typeof window.playJob === 'function') return {route: 'local', job};
      if (e.playable && fn !== null) return {route: 'player'};
      const url = https(e.web_url) ? e.web_url : https(m.web_url) ? m.web_url : '';
      return url ? {route: 'provider', url: direct(m.source, url)} : {route: ''};
    };
    const playOf = (e, label, r) => r.route === 'local' ? {label, onPlay: () => window.playJob(r.job)} :
      r.route === 'player' ? {label, onPlay: () => play({...m, id: e.id}, label)} :
      r.route === 'provider' ? {label, href: r.url, provider: m.provider} : null;
    function paintRoutes() { for (const t of tiles) { if (!t.node.isConnected) continue; const r = routeOf(t.e); window.tileRoute?.(t.node.querySelector('.tv-thumb'), r.route, playOf(t.e, t.label, r)); } }
    window.AtlasOffline?.onChange(m.source, () => list.isConnected ? (paintRoutes(), true) : false);
    function paintRows() {
      list.replaceChildren(); tiles.length = 0;
      for (const e of episodes) {
        if (current !== 'all' && e.season !== current) continue;
        const code = epCode(e.season, e.episode), label = m.title + ' · ' + (code ? code + ' · ' : '') + (e.title || '');
        const acts = make('div', undefined, 'tv-epactions');
        // TOGGO: keep the way to toggo.de beside the player button.
        if (e.playable && m.source === 'toggo' && https(e.web_url)) acts.append(link(src.external, direct(m.source, e.web_url)));
        else if (https(e.web_url || m.web_url)) acts.append(link(src.external || 'Beim Anbieter ansehen', direct(m.source, e.web_url || m.web_url)));
        const off = e.offline && window.AtlasOffline?.control(m.source, e.id, m.title + (code ? ' · ' + code : ''), {night: !!e.night});
        if (off) acts.append(off);
        else if (e.protected) { const lock = window.AtlasOffline?.protectedNote(); if (lock) acts.append(lock); }
        acts.append(button('Details', '', () => open(m.source, e.id)));
        const r = routeOf(e), meta = [mins(e.duration), e.year, e.badge, e.file_name].filter(Boolean).join(' · ');
        const node = window.episodeTile({image: image(e.poster || m.poster, ''), code: code || 'Folge', title: (Number.isInteger(e.episode) ? e.episode + '. ' : '') + (e.title || m.title),
          meta, desc: e.summary || '', actions: acts, route: r.route, play: playOf(e, label, r), watch: window.watchState?.(m.source + ':' + e.id, e.duration)});
        node.dataset.episode = e.id; tiles.push({node, e, label}); list.append(node);
      }
    }
    paintTabs(); paintRows();
  }

  function warnChip(text) { const s = make('span', text, 'tv-warn'); s.title = text; return s; }
  // 0.6.212 (Björn 1.12.2026): Ton- und Untertitelspuren der Datei (ffprobe) statt „Tonspuren unbekannt“
  function mediaRows(media) {
    if (!media) return null;
    const rows = [], track = (t, audio) => [t.label, t.codec + (audio && t.channels ? ' ' + t.channels : ''), t.title && !t.label.toLowerCase().includes(t.title.toLowerCase()) ? t.title : '',
      t.default ? 'Standard' : '', t.forced ? 'erzwungen' : '', t.hearing_impaired ? 'für Hörgeschädigte' : '', t.visual_impaired ? 'Audiodeskription' : '', t.commentary ? 'Kommentar' : ''].filter(Boolean).join(' · ');
    const v = media.video;
    if (v) rows.push(['Bild', [v.width ? v.width + '×' + v.height : '', v.codec, v.hdr ? 'HDR' : '', v.fps ? String(v.fps).replace('.', ',') + ' fps' : ''].filter(Boolean).join(' · ')]);
    rows.push(['Tonspuren', (media.audio || []).map(t => track(t, true)).join('; ') || 'keine']);
    rows.push(['Untertitel', (media.subtitles || []).map(t => track(t, false)).join('; ') || 'keine in der Datei']);
    // 0.6.248: Datei nicht lesbar, Angaben aus der vorhandenen NFO
    return media.source === 'nfo' ? rows.map(([k, v]) => [k + ' (laut NFO)', v]) : rows;
  }
  async function loadMedia(m, host, token) {
    const dl = host.querySelector('.tv-info'); if (!dl) return;
    const slot = [...dl.querySelectorAll('dt')].find(dt => dt.textContent === 'Tonspuren');
    let rows;
    try { rows = mediaRows(await window.api('lokal-media?' + new URLSearchParams({id: m.id}))); }
    catch (e) { rows = [['Tonspuren', 'nicht lesbar: ' + e.message]]; }
    if (token !== seq || !dl.isConnected || !rows) return;
    const nodes = rows.flatMap(([k, v]) => [make('dt', k), make('dd', v)]);
    if (slot) { const dd = slot.nextElementSibling; slot.replaceWith(...nodes); dd?.remove(); } else dl.append(...nodes);
  }
  // 0.6.212 (Björn 1.12.2026: „die falschen NFO korrigieren und in Zukunft … erkennen und korrigieren“): schreibt die NFO der Datei
  // aus dem Abgleich – nur auf diesen Klick, die alte NFO bleibt als Sicherung daneben
  function nfoButton(m) {
    const fix = !!m.nfo_note, b = button(fix ? '✎ NFO berichtigen' : '✎ NFO anlegen', '', async () => {
      const ok = m.reference?.status === 'candidate';
      if (!ok) { window.notice?.('Erst „Erneut abgleichen“ (Technische Angaben): ohne eindeutige Zuordnung lässt sich keine NFO schreiben.', 'error'); return; }
      const sel = (m.reference.references || []).find(r => r.eligible) || {};
      if (!confirm((fix ? 'NFO-Datei berichtigen?' : 'NFO-Datei anlegen?') + '\n\nDatei: ' + (m.file?.name || '') + '\nNeue Angaben: ' + [sel.title, sel.year, sel.reference_id].filter(Boolean).join(' · ') +
        (fix ? '\n\nDie bisherige NFO bleibt als Sicherung (….nfo.bak-Datum) im selben Ordner.' : ''))) return;
      b.disabled = true;
      try { const r = await window.api('lokal-nfo', {id: m.id}); window.notice?.('NFO geschrieben: ' + r.nfo + (r.backup ? ' · Sicherung: ' + r.backup : '')); open('lokal', m.id); }
      catch (e) { window.notice?.('NFO nicht geschrieben: ' + e.message, 'error'); b.disabled = false; }
    });
    b.title = fix ? 'Die NFO-Datei beschreibt einen anderen Film. Schreibt eine neue NFO mit den Angaben aus dem Abgleich (Kodi/Jellyfin-Format).' :
      'Legt eine NFO-Datei mit den Kennungen aus dem Abgleich an (Kodi/Jellyfin-Format), damit der Film später sofort zugeordnet ist.';
    b.title += ' Bild, Tonspuren und Untertitel (Sprache, Codec, Kanäle) kommen mit in die NFO.';
    return b;
  }

  async function open(source, id) {
    if (!SOURCES[source] || !id || typeof hero !== 'function') return false;
    const token = ++seq; clearTimeout(timer);
    showTitleView(); pushTitle();
    const host = $('title-view'); host.dataset.portal = source + ':' + id;
    host.replaceChildren(make('p', 'Titel wird geladen …', 'muted tv-loading'));
    let m;
    try { m = await window.api('portal-title?' + new URLSearchParams({source, id})); }
    catch (e) {
      if (token !== seq) return true;
      host.replaceChildren(make('p', 'Details nicht verfügbar: ' + e.message, 'empty'), button('← Zurück', '', () => closeTitleView()));
      return true;
    }
    if (token !== seq) return true;
    const src = SOURCES[source], label = m.kind === 'episode' && m.series ? m.series.title + ' · ' + (epCode(m.season, m.episode) ? epCode(m.season, m.episode) + ' · ' : '') + m.title : m.title;
    const actions = [];
    if (m.kind === 'series') actions.push(button('Folgen anzeigen', 'primary', () => host.querySelector('.portal-title-episodes')?.scrollIntoView({behavior: 'smooth'})));
    else if (m.playable) actions.push(button(m.kind === 'channel' ? '▶ Live ansehen' : (m.parts || []).length > 1 ? '▶ Abspielen (Teil 1 von ' + m.parts.length + ')' : '▶ Abspielen',
      'primary play-button', () => ((m.parts || []).length > 1 ? playParts(m, label, 0) : play(m, label))));
    if (m.offline?.allowed) {
      const save = window.AtlasOffline?.control(m.source, m.id, m.title, {night: !!m.offline.night});
      if (save) actions.push(save);
    }
    if (https(m.web_url) && (!m.playable || source === 'netzkino' || source === 'justwatch' || source === 'rakuten' || source === 'youtube' || source === 'joyn' || source === 'toggo' || source === 'crunchyroll' || source === 'plex' || source === 'servustv' || source === 'redbulltv' || source === 'dmax' || source === 'filmfriend' || source === 'dailyme' || source === 'rtlplus')) actions.push(link(src.external || 'Beim Anbieter ansehen', direct(source, m.web_url)));
    if (m.series?.id) actions.push(button('Zur Serie', '', () => open(source, m.series.id)));
    if (source === 'lokal' && m.kind === 'movie' && (m.nfo_note || !m.nfo)) actions.push(nfoButton(m));
    const lokal = source === 'lokal', problem = lokal && m.file && m.file.problem;
    const scores = (m.ratings || []).length && window.atlasScoreChips ? window.atlasScoreChips(m.ratings) : [ratingChip(m.rating)];
    const facts = [m.year ? String(m.year) : '', mins(m.duration), m.age_rating, ...scores, (m.categories || []).slice(0, 3).join(' · '),
      // 0.6.212 (Björn 1.12.2026): eine lokale Datei ist nie „nur beim Anbieter“ – der Grund steht da (Freigabe nicht eingehängt …)
      problem ? warnChip('⚠ ' + problem) : lokal && m.nfo_note ? warnChip('⚠ NFO passt nicht zur Datei') : lokal ? '' :
      !m.playable && m.kind !== 'series' ? (m.offline?.night ? 'Tagsüber nur beim Anbieter · nachts speicherbar' : m.protected ? '🔒 Kopiergeschützt · nur im JustWatch-Player' : m.source === 'toggo' ? '🔒 Kopiergeschützt · nur bei TOGGO' : m.source === 'crunchyroll' ? '🔒 Kopiergeschützt · nur bei Crunchyroll (Abo)' : m.source === 'rtlplus' ? '🔒 Kopiergeschützt · nur bei RTL+' : 'Nur beim Anbieter abspielbar') : ''];
    // 0.6.5: audio/subtitle languages with their evidence (languages.py); "Sprache" was the original language only
    const langRows = window.AtlasLanguages ? window.AtlasLanguages.rows(m.languages) : [];
    if (window.AtlasLanguages?.chip(m.languages)) facts.push(window.AtlasLanguages.chip(m.languages));
    // 0.6.212 (Björn 1.12.2026: „redundante Daten … fasse dies alles in den Kopfdaten zusammen“): jede Angabe nur einmal –
    // Genres stehen in der Zeile darüber (hier nur, wenn es mehr als drei sind), Freigabe ebenso, der Anbieter steht über dem Titel
    const cats = m.categories || [];
    const fileRows = lokal && m.file ? [['Datei', m.file.name], ['Ort', m.file.folder + (m.file.relative ? '/' + m.file.relative : '')],
      ['Format', m.file.label]] : [];
    const media = lokal ? mediaRows(m.media) : null;
    const info = [...(cats.length > 3 ? [['Kategorien', cats.join(', ')]] : []), ['Regie', (m.directors || []).join(', ')], ['Drehbuch', (m.writers || []).join(', ')],
      ['Land', m.country], ...(m.extra_facts || []), ...fileRows, ...(lokal ? media || [['Tonspuren', 'werden gelesen …']] : langRows),
      ...(langRows.some(r => r[0] === 'Originalsprache') || !m.language ? [] : [['Originalsprache', m.language]]),
      ['NFO', lokal ? (m.nfo_note || (m.nfo ? '' : 'keine NFO-Datei')) : ''], ['Cover', m.cover_note],
      ...(lokal ? [] : (m.age_rating && !facts.includes(m.age_rating) ? [['Altersfreigabe', m.age_rating]] : []))];
    if (lokal && (m.parts || []).length > 1) info.push(['Teile', m.parts.length + ' Dateien – siehe unten']);
    else if (lokal && (m.versions || []).length > 1) info.push(['Dateien', m.versions.reduce((n, v) => n + Math.max(1, (v.parts || []).length), 0) + ' Dateien in ' + m.versions.length + ' Fassungen – siehe unten']);
    const roles = m.cast_roles || {};
    const startable = m.kind !== 'series' && m.kind !== 'channel' && m.playable && SOURCES[source].play() !== null;
    host.replaceChildren(...hero({meta: {title: label, poster: m.poster || localArt(m.local_poster), fanart: m.fanart}, type: m.kind_label + ' · ' + m.provider, facts,
      overview: m.description, overviewHint: 'Keine Inhaltsangabe veröffentlicht.', actions, info,
      onPoster: startable ? () => ((m.parts || []).length > 1 ? playParts(m, label, 0) : play(m, label)) : null, posterTitle: 'Abspielen',
      cast: (m.cast || []).map(name => ({name, role: roles[name] || ''})), crew: m.directors || [], image,
      castRef: m.cast_ref && m.kind !== 'channel' ? {...m.cast_ref, kind: m.kind === 'episode' ? 'series' : m.kind, title: m.kind === 'episode' && m.series ? m.series.title : m.title, year: m.year} : null}));
    if (lokal) host.querySelector('.tv-info')?.classList.add('tv-filefacts');
    if (m.imdb_id && m.kind !== 'channel') window.atlasLoadRatings?.(host, m.imdb_id, () => token === seq);
    if (m.collection?.name && m.kind === 'movie') collectionSection(m, host, token);
    if (lokal && m.kind !== 'series' && !m.media && m.file?.reachable) loadMedia(m, host, token);
    if (m.kind === 'series') episodesSection(m, host);
    if (m.source === 'lokal' && (m.parts || []).length > 1) lokalParts(m, label, host);
    if (m.source === 'lokal' && (m.versions || []).length > 1) lokalVersions(m, label, host);
    // 0.6.279 (Air-Diagnose LD2): eine Datei, deren Laufzeit nicht zum Film der Kennung passt – nur Hinweis
    else if (m.source === 'lokal' && m.runtime_hint && !(m.parts || []).length) { const sec = section('Hinweis'); sec.append(make('p', '⚠ ' + m.runtime_hint, 'lokal-runtime-hint')); host.append(sec); }
    if (m.offline?.allowed && m.kind !== 'series' && !m.offline.night) versionSection(m, host);
    if (m.offline?.allowed) offlineSection(m, host).catch(() => {});
    const expert = make('details', undefined, 'tv-section portal-title-expert');
    expert.append(make('summary', 'Technische Angaben · Abgleich und Anbieterdaten'));
    if (m.kind !== 'channel' && !(m.source === 'netzkino' && m.kind === 'series')) referenceSection(m, expert);
    providerSection(m, expert);
    host.append(expert);
    return true;
  }
  window.AtlasPortalTitle = {open};
})();
