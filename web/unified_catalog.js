/* 0.5.31.8: one catalogue presentation, isolated sources and rights. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, value, cls) => {
    const n=document.createElement(tag);
    if (value !== undefined) n.textContent=String(value);
    if (cls) n.className=cls;
    return n;
  };
  const VALID_SOURCES = ['all','mediatheken','lokal','netzkino','pluto','justwatch','rakuten','youtube','joyn','toggo','crunchyroll','plex','servustv','redbulltv','dmax','filmfriend','dailyme','rtlplus'];
  const PORTALS = {lokal:'Lokales Archiv',pluto:'Pluto TV',justwatch:'JustWatch TV',rakuten:'Rakuten TV',youtube:'YouTube',joyn:'Joyn',toggo:'TOGGO',crunchyroll:'Crunchyroll',plex:'Plex',servustv:'ServusTV',redbulltv:'Red Bull TV',dmax:'DMAX & TLC',filmfriend:'filmfriend',dailyme:'dailyme TV',rtlplus:'RTL+'};
  // Player and official-page label per portal (0.5.51: one table instead of per-source branches).
  const PLAY = {pluto:()=>window.playPluto,justwatch:()=>window.playJustWatch,rakuten:()=>window.playRakuten,youtube:()=>window.playYouTube,joyn:()=>null,toggo:()=>window.playToggo,crunchyroll:()=>null,plex:()=>window.playPlex,lokal:()=>window.playLokal,servustv:()=>window.playServusTV,redbulltv:()=>window.playRedBullTV,dmax:()=>window.playDmax,filmfriend:()=>null,dailyme:()=>null,rtlplus:()=>null};
  const EXTERNAL = {pluto:'Bei Pluto TV ansehen',justwatch:'Bei JustWatch ansehen',rakuten:'Bei Rakuten TV ansehen',youtube:'Bei YouTube ansehen',joyn:'Bei Joyn ansehen',toggo:'Bei TOGGO ansehen',crunchyroll:'Bei Crunchyroll ansehen',plex:'Bei Plex ansehen',servustv:'Bei ServusTV ansehen',redbulltv:'Bei Red Bull TV ansehen',dmax:'Beim Sender ansehen',filmfriend:'Bei filmfriend ansehen',dailyme:'Bei dailyme ansehen',rtlplus:'Bei RTL+ ansehen'};
  const TYPES = ['movies','series'];
  let source='all',kind='movies',genre='',sort='title',search='',offset=0,sequence=0,lang='';
  let seriesKey='',seriesTitle='';
  let medGenres=[],medTree=[],collection='';
  // Fixed list of categories.py (the server sends it with the category tree; this is the fallback).
  let CATEGORY_NAMES=['Action','Abenteuer','Animation','Biografie','Drama','Erotik','Fantasy','Historie','Horror',
    'Kinder','Familie','Komödie','Krieg','Krimi','Musical','Mystery','Romantik','Science-Fiction','Thriller','Western',
    'Dokumentation','Natur & Tiere','Wissen & Technik','Politik & Gesellschaft','Nachrichten & Magazine','Kultur','Musik',
    'Sport','Reise','Ratgeber & Lifestyle','Talk','Show & Unterhaltung','Reality-TV'];
  const SPECIAL=['Unklassifiziert','Sonstige','Unbekannt'];
  const catOrder=name=>{const i=CATEGORY_NAMES.indexOf(name);return i>=0?i:SPECIAL.includes(name)?1000+SPECIAL.indexOf(name):500;};
  let pendingTries=0;
  const heading=() => ({all:'Alle Plattformen',mediatheken:'ARD, ZDF & Co.',netzkino:'Netzkino',...PORTALS}[source]);
  const hrefOkay=value=>typeof value==='string' && /^https:\/\/[a-z0-9.-]+\//i.test(value) && !/[\s<>'"]/.test(value);
  // 0.6.185: Cover-Datei eines lokalen Titels aus dem Archivordner (eigener Server, Seiten-Token wie /api/kids-image)
  const localArt=value=>typeof value==='string' && /^\/api\/kids-image\?lokal=[fse][0-9a-f]{20}$/.test(value)?value+'&token='+encodeURIComponent(castToken()):'';
  function arrangeAdvanced() {
    const discover=$('discover');
    const switcher=discover?.querySelector('.atlas-source-switch');
    const body=$('atlas-source-content');
    if (!discover || !switcher || !body || $('atlas-catalog-advanced')) return;
    // 0.5.55 (Björn, 12.11.2026): the dashboard shows films and series only. The work catalogue
    // with genre tree moves to Verwaltung → Werkkatalog (0.6.37: Plattformen → ARD, ZDF & Co.), the scan and recognition boards to
    // Verwaltung → Status & Abgleich. Live nodes are moved, so IDs and handlers stay intact.
    const legacyHost=$('legacy-body'),boards=$('status-boards');
    const workerOverview=dashboard=>{
      const workers=$('metadata-workers-status');
      const statusBottom=dashboard.querySelector('.atlas-status-bottom');
      if(workers && statusBottom && !dashboard.querySelector('.atlas-worker-overview')){
        const overview=el('section',undefined,'atlas-worker-overview');
        overview.append(el('h3','Verarbeitung & Warteschlangen'));
        overview.append(workers);
        statusBottom.insertAdjacentElement('afterend',overview);
        const title=dashboard.querySelector('#metadata-status')?.closest('.atlas-status-panel')?.querySelector('h3');
        if(title)title.textContent='Letzte Erkennung';
      }
    };
    // 0.5.57: both blocks stand in Verwaltung in the HTML itself. On a slow start the page showed
    // them in the dashboard until this script had run (Björn, 12.11.2026).
    if (boards?.querySelector('#atlas-main-dashboard')) {
      const marker=el('div');marker.id='atlas-catalog-advanced';marker.hidden=true;discover.append(marker);
      workerOverview($('atlas-main-dashboard'));
      return;
    }
    if (legacyHost && boards) {
      const marker=el('div');marker.id='atlas-catalog-advanced';marker.hidden=true;discover.append(marker);
      const historic=discover.querySelector('.background-status');
      for (const child of [...discover.children]) {
        if (child!==switcher && child!==body && child!==marker && child!==historic) legacyHost.append(child);
      }
      if (!historic) { console.warn('MediathekAtlas: Scan- und Erkennungsübersicht fehlt'); return; }
      const dashboard=el('section',undefined,'background-status atlas-main-dashboard');
      dashboard.id='atlas-main-dashboard';
      dashboard.setAttribute('aria-label','Mediatheken-Scanner und Metadatenabgleich');
      dashboard.append(el('h2','ARD, ZDF & Co. · Scan & Erkennung','atlas-dashboard-heading'));
      historic.querySelector('summary')?.remove();
      while(historic.firstChild) dashboard.append(historic.firstChild);
      historic.remove();
      boards.append(dashboard);
      workerOverview(dashboard);
      return;
    }
    const advanced=el('details',undefined,'atlas-catalog-advanced');
    advanced.id='atlas-catalog-advanced';
    const summary=el('summary','Klassische Katalogansicht (Genre-Baum, Zuordnung, Großes Kino), Scanner und Diagnose');
    advanced.append(summary);
    // Move existing nodes, never clone/remove listeners or rewrite historic functions.
    for (const child of [...discover.children]) {
      if (child!==switcher && child!==body) advanced.append(child);
    }
    discover.append(advanced);
    // Restore the actual historic mediatheken status board *above* the shared
    // catalogue. Move live nodes with IDs; do not clone elements or handlers.
    const historic=advanced.querySelector('.background-status');
    // A missing status board must not break the whole catalogue (0.5.31.11 threw here).
    if (!historic) { console.warn('MediathekAtlas: Scan- und Erkennungsübersicht fehlt'); return; }
    const dashboard=el('section',undefined,'background-status atlas-main-dashboard');
    dashboard.id='atlas-main-dashboard';
    dashboard.setAttribute('aria-label','Mediatheken-Scanner und Metadatenabgleich');
    dashboard.append(el('h2','ARD, ZDF & Co. · Scan & Erkennung','atlas-dashboard-heading'));
    const oldSummary=historic.querySelector('summary');
    if(oldSummary) oldSummary.remove();
    while(historic.firstChild) dashboard.append(historic.firstChild);
    historic.remove();
    discover.insertBefore(dashboard,body);
    // Keep the existing last-recognition and provider panels side by side,
    // but place worker/queue statistics in their own full-width responsive row.
    const workers=$('metadata-workers-status');
    const statusBottom=dashboard.querySelector('.atlas-status-bottom');
    if(workers && statusBottom){
      const overview=el('section',undefined,'atlas-worker-overview');
      overview.append(el('h3','Verarbeitung & Warteschlangen'));
      overview.append(workers);
      statusBottom.insertAdjacentElement('afterend',overview);
      const recognition=dashboard.querySelector('#metadata-status')?.closest('.atlas-status-panel');
      const title=recognition?.querySelector('h3');
      if(title)title.textContent='Letzte Erkennung';
    }
  }
  // Per-source overview in the catalogue header (0.5.41): Mediatheken keep the ARD/ZDF scan and
  // recognition board; Netzkino, Pluto TV and JustWatch TV get their own catalogue, scan and
  // work-assignment progress; "Gesamt" shows the ARD/ZDF board plus all portal catalogues.
  let portalTimer=0,portalSeq=0;
  const SYNC={netzkino:'netzkino-sync',pluto:'pluto-sync',justwatch:'justwatch-sync',rakuten:'rakuten-sync',youtube:'youtube-sync',joyn:'joyn-sync',toggo:'toggo-sync',crunchyroll:'crunchyroll-sync',plex:'plex-sync',servustv:'servustv-sync',redbulltv:'redbulltv-sync',dmax:'dmax-sync',filmfriend:'filmfriend-sync',dailyme:'dailyme-sync',rtlplus:'rtlplus-sync',lokal:'lokal-scan'};
  const num=n=>Number(n||0).toLocaleString('de-DE');
  const when=t=>t?new Date(t*1000).toLocaleString('de-DE',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'}):'noch nie';
  function portalBoard() {
    let board=$('atlas-portal-dashboard');
    if (!board) {
      board=el('section',undefined,'background-status atlas-portal-dashboard');
      board.id='atlas-portal-dashboard';board.setAttribute('aria-label','Katalog-Übersicht je Plattform');board.hidden=true;
      const body=$('atlas-source-content'),boards=$('status-boards');
      if (boards) boards.append(board);
      else if (typeof body?.parentElement?.insertBefore==='function') body.parentElement.insertBefore(board,body);
    }
    return board;
  }
  // 0.6.27 (Björn, 19.11.2026): „die Darstellung in der Verwaltung soll überall gleich aussehen und
  // möglichst auf einen Block sichtbar sein“. Every platform now has the same figures in the same
  // order (portalFacts); what only some platforms have (live channels, copy protection, …) goes into
  // one line "Besonderheiten". Several platforms: one table (portalTable), one platform: one card.
  function portalPhase(p) {
    return p.running?(p.source==='lokal'?'Einlesen läuft':'Abruf läuft'):p.last_result==='complete'?'Aktuell':p.last_result==='partial'?'Teilweise geladen':
      p.last_result==='interrupted'?(p.titles?'Abruf unterbrochen · gespeicherter Bestand':'Abruf unterbrochen'):
      p.last_result==='failed'?(p.titles?'Abruf fehlgeschlagen · gespeicherter Bestand':'Abruf fehlgeschlagen'):
      p.titles?'Gespeicherter Bestand':'Noch nicht geladen';
  }
  function phaseTone(p) {return p.running?'running':['failed','interrupted'].includes(p.last_result)?'error':p.last_result==='partial'||!p.last_success?'warn':'ok';}
  function portalFacts(p) {
    const ref=p.reference||{},by=ref.by_status||{},titles=Number(p.titles||0);
    // 0.6.28 (PR #75): the check counts the titles it actually works on (RTL+: also the subscription titles).
    const pool=ref.listed!==undefined&&ref.listed!==null?Number(ref.listed||0):titles,checked=Math.min(Number(ref.checked||0),pool||Number(ref.checked||0));
    const share=pool?Math.min(100,Math.round(checked*100/pool)):0,off=p.offline||{};
    const extras=[];
    // 0.6.193: Lokale Medien – Filme/Serien/Folgen, NFO, Ordner, die noch warten
    if (p.source==='lokal') {
      extras.push(num(p.movies)+' Filme · '+num(p.series)+' Serien mit '+num(p.episodes)+' Folgen');
      if (p.with_nfo) extras.push(num(p.with_nfo)+' mit NFO-Datei');
      extras.push(num(p.folders)+' Ordner'+(p.folders_waiting?' ('+num(p.folders_waiting)+' warten auf Einlesen)':''));
      if (p.local_offline) extras.push(num(p.local_offline)+' gerade nicht erreichbar');
      if (p.last_error) extras.push('Hinweis: '+p.last_error);
      if (!p.running && p.next_attempt) extras.push('nächstes Einlesen '+when(p.next_attempt));
    }
    if (p.channels) extras.push(num(p.channels)+' Live-Sender');
    if (p.playable!==undefined) extras.push(num(p.playable)+' im Player abspielbar');
    if (p.sources!==undefined) extras.push(num(p.sources)+' Kanäle/Playlists');
    if (p.music) extras.push(num(p.music)+' Musik-Playlists & -Videos ('+num(p.tracks||0)+' Musikvideos)');
    if (p.protected) extras.push(num(p.protected)+' kopiergeschützt');
    if (by.partial) extras.push(num(by.partial)+' Anbieter nicht erreichbar');
    if (p.key_set===false) extras.push('API-Schlüssel fehlt');
    let offline,offlineHint='';
    if (p.offline_note) {offline='aus';offlineHint=p.source==='youtube'?'Im YouTube-Bereich auf eigene Verantwortung einschaltbar (YouTube-Nutzungsbedingungen)':p.offline_note;}
    else if (p.protected && p.protected>=p.titles) {offline='nicht möglich';offlineHint='Der Anbieter liefert nur mit Kopierschutz';}
    else {const busy=(off.queued||0)+(off.downloading||0)+(off.tagging||0);offline=num(off.done)+(busy?' · '+num(busy)+' in Arbeit':'')+(off.error?' · '+num(off.error)+' Fehler':'');offlineHint='Offline-Kopien ('+p.offline_days+' Tage): verfügbar · in Arbeit · Fehler';}
    return {titles,pool,checked,share,by,extras,offline,offlineHint,open:Math.max(0,pool-checked),
      stand:when(p.last_success),lastCheck:ref.last_checked?when(ref.last_checked):'',oldest:ref.oldest_checked?when(ref.oldest_checked):''};
  }
  function progressBar(share) {
    const bar=el('div',undefined,'atlas-portal-progress');const fill=el('span');fill.style.width=share+'%';bar.append(fill);
    bar.setAttribute('role','progressbar');bar.setAttribute('aria-valuenow',String(share));bar.setAttribute('aria-valuemin','0');bar.setAttribute('aria-valuemax','100');
    return bar;
  }
  function portalButtons(p, inTab, small) {
    const lokal=p.source==='lokal';
    const load=el('button',p.running?(small?'…':lokal?'Wird eingelesen …':'Katalog wird geladen …'):(small?'↻':lokal?'↻ Jetzt einlesen':'↻ Katalog jetzt laden'));load.type='button';load.disabled=!!p.running;
    load.title=lokal?'Archivordner jetzt einlesen':'Katalog von '+p.name+' jetzt neu laden';
    load.onclick=async()=>{load.disabled=true;try{await window.api(SYNC[p.source],{});}catch(e){load.textContent=e.message;}setTimeout(inTab?()=>mountTabBoard(p.source):lokal&&!small?()=>refreshLokalCard().catch(()=>{}):refreshPortalBoard,1500);};
    const open=el('button',inTab?'Im Dashboard anzeigen':small?'Öffnen':lokal?'Ordner verwalten':'Plattform öffnen');open.type='button';
    open.onclick=inTab?()=>{document.querySelector('[data-view="discover"]')?.click();document.querySelector('[data-catalog-source="'+p.source+'"]')?.click();}:
      ()=>{document.querySelector('[data-view="portals"]')?.click();document.querySelector('.platform-tab[data-platform="'+p.source+'"]')?.click();};
    return [load,open];
  }
  function checkLine(f) {
    return 'Werkzuordnung (IMDb/TVDB/TMDB): '+num(f.checked)+' von '+num(f.pool)+' geprüft · '+f.share+' %'+(f.pool>f.titles?' (inkl. '+num(f.pool-f.titles)+' Titel nur mit Abo)':'')+
      (f.lastCheck?' · zuletzt geprüft '+f.lastCheck:'')+(f.oldest&&f.oldest!==f.lastCheck?' · ältester Stand '+f.oldest:'');
  }
  function portalCard(p, inTab) {
    const f=portalFacts(p),card=el('article',undefined,'atlas-portal-card');
    const head=el('div',undefined,'atlas-portal-head');
    head.append(el('h3',p.name),el('span',portalPhase(p),'atlas-portal-phase is-'+phaseTone(p)),el('small','Stand '+f.stand,'muted'));
    card.append(head);
    const tiles=el('div',undefined,'atlas-status-grid atlas-portal-tiles');
    const tile=(label,value,hint)=>{const t=el('div',undefined,'atlas-portal-tile');t.append(el('strong',value),el('small',label));if(hint)t.title=hint;tiles.append(t);};
    tile('Filme & Serien im Katalog',num(f.titles));
    tile('eindeutig zugeordnet',num(f.by.candidate),'Eindeutige IMDb-/TVDB-/TMDB-Referenz');
    tile('zu prüfen',num(f.by.review),'Widersprüchliche Referenzen, keine automatische Zuordnung');
    tile('ohne Treffer',num(f.by.no_match));
    tile('noch offen',num(f.open),'Wird im Hintergrund abgeglichen (ein Titel alle 6 s)');
    tile('offline',f.offline,f.offlineHint);
    card.append(tiles);
    card.append(el('small','Besonderheiten: '+(f.extras.join(' · ')||'keine'),'muted atlas-portal-extras'));
    if (p.running && p.progress) card.append(el('small','Abruf läuft: '+p.progress,'muted atlas-portal-running'));
    card.append(el('small',checkLine(f)),progressBar(f.share));
    const actions=el('div',undefined,'atlas-portal-actions');actions.append(...portalButtons(p,inTab,false));card.append(actions);
    return card;
  }
  function portalTable(list) {
    const wrap=el('div',undefined,'atlas-portal-tablewrap'),table=el('table',undefined,'atlas-portal-table');
    const cols=[['Plattform'],['Status'],['Stand','','Stand des Katalogs (letzter erfolgreicher Abruf)'],['Titel','num'],['zugeordnet','num','Eindeutige IMDb-/TVDB-/TMDB-Referenz'],['zu prüfen','num','Widersprüchliche Referenzen, keine automatische Zuordnung'],['ohne Treffer','num'],['offen','num','Wird im Hintergrund abgeglichen'],['Werkzuordnung'],['Offline'],['Besonderheiten'],['']];
    const hr=el('tr');for(const [label,cls,hint] of cols){const th=el('th',label,cls);if(hint)th.title=hint;hr.append(th);}
    const thead=el('thead');thead.append(hr);const body=el('tbody');
    for (const p of list) {
      const f=portalFacts(p),tr=el('tr');
      const td=(value,cls,hint)=>{const c=el('td',value,cls);if(hint)c.title=hint;tr.append(c);return c;};
      td(p.name,'atlas-portal-name');
      const st=td('');st.append(el('span',portalPhase(p),'atlas-portal-phase is-'+phaseTone(p)));
      if (p.running && p.progress) st.append(el('small',p.progress,'muted'));
      td(f.stand);
      td(num(f.titles),'num');td(num(f.by.candidate),'num');td(num(f.by.review),'num');td(num(f.by.no_match),'num');td(num(f.open),'num');
      const work=td('','atlas-portal-work',checkLine(f));work.append(progressBar(f.share),el('small',f.share+' %'+(f.lastCheck?' · zuletzt '+f.lastCheck:''),'muted'));
      td(f.offline,undefined,f.offlineHint);
      td('','muted').append(el('div',f.extras.join(' · ')||'–','atlas-portal-extras-cell'));
      const act=td('','atlas-portal-rowactions');act.append(...portalButtons(p,false,true));
      body.append(tr);
    }
    table.append(thead,body);wrap.append(table);
    return wrap;
  }
  // 0.5.49 (Björn, 12.11.2026): the platform tabs show the same overview as the catalogue (stock,
  // recognised, to check, open, offline copies), so both views read alike and the stored stock is
  // visible there too. One card implementation for both places.
  const tabTimers={};
  async function mountTabBoard(src) {
    clearTimeout(tabTimers[src]);
    const anchor=$(src==='netzkino'?'netzkino-sync-summary':src+'-summary')?.parentElement;
    if (!anchor?.parentElement) return;
    let host=$('atlas-tab-board-'+src);
    if (!host) {host=el('section',undefined,'background-status atlas-portal-dashboard atlas-tab-board');host.id='atlas-tab-board-'+src;anchor.parentElement.insertBefore(host,anchor);}
    let data;
    try {data=await window.api('film-platforms');}catch(e){if(!host.childElementCount)host.replaceChildren(el('p','Übersicht nicht verfügbar: '+e.message,'muted'));return;}
    const p=(data.film_platforms||[]).find(x=>x.source===src);
    if (!p) return;
    const grid=el('div',undefined,'atlas-portal-grid');grid.append(portalCard(p,true));
    host.replaceChildren(el('h2',p.name+' · Bestand & Werkzuordnung','atlas-dashboard-heading'),grid);
    const visible=!$('portals')?.hidden&&$('portals')?.dataset.platform===src;
    if (visible) tabTimers[src]=setTimeout(()=>mountTabBoard(src),p.running?4000:15000);
  }
  window.AtlasPlatformBoard={mount:mountTabBoard};
  // 0.6.194 (Björn 30.11.: „sehe ich sie im Dashboard nicht“; Mac-Prüfung 0.6.193: nur die Zählzeile): eigene Karte
  // „Lokale Medien“ über dem Katalog bei Quelle „Alle“ und „Lokales Archiv“ – Bestand, Zuordnung, Einlesen mit Fortschritt,
  // „Jetzt einlesen“. Die Plattform-Übersicht der anderen Kataloge bleibt unter Verwaltung → Status & Abgleich.
  let lokalTimer=0,lokalSeq=0;
  async function refreshLokalCard() {
    clearTimeout(lokalTimer);
    const content=$('atlas-source-content');
    if (!content?.parentElement) return;
    let host=$('atlas-lokal-dashboard');
    const show=(source==='all'||source==='lokal')&&!$('discover')?.hidden;
    if (!show) {if(host)host.hidden=true;return;}
    const seq=++lokalSeq;let p;
    try {p=await window.api('lokal-platform');}catch(e){return;}
    if (seq!==lokalSeq) return;
    if (!p||(!p.folders&&source!=='lokal')) {if(host)host.hidden=true;return;}   // ohne Archivordner nur unter „Lokales Archiv“
    if (!host) {host=el('section',undefined,'background-status atlas-portal-dashboard atlas-lokal-dashboard');host.id='atlas-lokal-dashboard';
      host.setAttribute('aria-label','Lokale Medien: Bestand und Einlesen');content.parentElement.insertBefore(host,content);}
    const grid=el('div',undefined,'atlas-portal-grid');grid.append(portalCard(p,false));
    host.replaceChildren(el('h2','Lokale Medien · Bestand, Zuordnung & Einlesen','atlas-dashboard-heading'),grid);
    host.hidden=false;
    lokalTimer=setTimeout(()=>refreshLokalCard().catch(()=>{}),p.running?3000:15000);
  }
  window.AtlasLokalCard={refresh:refreshLokalCard};
  // Returning to the catalogue restarts the overview polling (it pauses while the view is hidden).
  document.querySelector('[data-view="discover"]')?.addEventListener?.('click', () => setTimeout(() => {refreshPortalBoard().catch(() => {});refreshLokalCard().catch(() => {});}, 0));
  document.addEventListener?.('atlas-view', event => { if (event.detail?.view==='status') refreshPortalBoard().catch(() => {}); });
  async function refreshPortalBoard() {
    clearTimeout(portalTimer);
    const board=portalBoard(),main=$('atlas-main-dashboard');
    const inStatus=!!$('status-boards');
    if (main) main.hidden=inStatus?false:!(source==='mediatheken'||source==='all');
    if (!board) return;
    // 0.5.55: the boards live under Verwaltung → Status & Abgleich and show every platform there;
    // they are only fetched while that view is open.
    // 0.6.27: „YouTube-Abos“ zeigt nur die Abo-Videos je Kanal (web/abo_shelf.js), keine Katalogkarten.
    // 0.6.193 (Björn 30.11.): auch bei Quelle „Lokales Archiv“ die Übersicht (Bestand, Zuordnung, Einlesen)
    if (inStatus ? $('status')?.hidden : (source==='mediatheken' || $('discover')?.hidden)) {if(!inStatus)board.hidden=true;return;}
    const seq=++portalSeq;let data;
    try {data=await window.api('film-platforms');}catch(e){if(seq===portalSeq){board.hidden=false;board.replaceChildren(el('p','Katalog-Übersicht nicht verfügbar: '+e.message,'muted'));}return;}
    if (seq!==portalSeq||(!inStatus&&source==='mediatheken')) return;
    const list=(data.film_platforms||[]).filter(p=>inStatus||source==='all'||p.source===source);
    board.replaceChildren(el('h2',inStatus||source==='all'?'Weitere Kataloge · Bestand & Werkzuordnung':(list[0]?.name||'Katalog')+' · Bestand & Werkzuordnung','atlas-dashboard-heading'));
    if (list.length>1) board.append(portalTable(list));
    else {const grid=el('div',undefined,'atlas-portal-grid');for(const p of list)grid.append(portalCard(p));board.append(grid);}
    board.hidden=false;
    portalTimer=setTimeout(refreshPortalBoard,list.some(p=>p.running)?4000:15000);
  }
  function updateControls() {
    for (const b of document.querySelectorAll('[data-catalog-source]')) {
      const active=b.dataset.catalogSource===source;
      b.classList.toggle('primary',active);b.setAttribute('aria-pressed',String(active));
    }
    for (const b of document.querySelectorAll('[data-cross-kind]')) {
      const active=b.dataset.crossKind===kind;
      b.classList.toggle('primary',active);b.setAttribute('aria-pressed',String(active));
      if (b.dataset.crossKind==='abos') b.hidden=source!=='youtube';   // 0.6.37: Abos nur unter YouTube
    }
    $('atlas-source-content').classList?.toggle('is-abos',kind==='abos');
    $('atlas-cross-title').textContent=kind==='abos'?'YouTube · Abos':kind==='music'?'YouTube · Musikvideos':seriesKey?seriesTitle:heading()+' · '+(kind==='movies'?'Filme':'Serien');
    $('atlas-cross-back-series').hidden=!seriesKey;
    $('atlas-cross-open-portal').hidden=source==='all'||source==='lokal';
    // 0.6.199 (Björn 30.11.): „Mehrere Dateien“ nur unter „Lokales Archiv“
    const multi=document.querySelector('#atlas-cross-collection option[value="mehrfach"]');
    if (multi) multi.hidden=source!=='lokal';
    // 0.6.212 (Björn 1.12.): „NFO prüfen“ – NFO eines anderen Films oder keine NFO, nur unter „Lokales Archiv“
    const nfo=document.querySelector('#atlas-cross-collection option[value="nfo"]');
    if (nfo) nfo.hidden=source!=='lokal';
  }
  function activate(name) {
    if (!VALID_SOURCES.includes(name)) return;
    source=name;seriesKey='';seriesTitle='';offset=0;sequence++;
    if ((collection==='mehrfach'||collection==='nfo')&&name!=='lokal') {collection='';if($('atlas-cross-collection'))$('atlas-cross-collection').value='';}
    $('discover').dataset.source=name;
    if (kind==='abos'&&name!=='youtube') kind='movies';
    $('atlas-source-content').hidden=false;
    updateControls();
    refresh();
    // The overview must never block the catalogue itself.
    refreshPortalBoard().catch(e=>console.warn('MediathekAtlas: Katalog-Übersicht',e));
    refreshLokalCard().catch(e=>console.warn('MediathekAtlas: Lokale Medien',e));
  }
  function labelSource(item) {return item.source==='netzkino'?'Netzkino':PORTALS[item.source]||'ARD, ZDF & Co.';}
  function medRow(item) {
    const m=item.metadata||{},r=item.source||{};
    return {source:'mediatheken',id:item.work_id||'',raw:item,kind:m.kind||'',
      title:m.title||r.title||'Ohne Titel',year:m.year||null,
      poster:m.poster||'',description:m.description||m.show_description||r.description||'',
      genres:Array.isArray(item.categories)?item.categories.filter(c=>!SPECIAL.includes(c)):m.genres||[],duration:m.source_duration_seconds||r.duration||null,
      score:medScore(m),pick:['matched','manual','identified'].includes(item.state),
      state:item.state,series_parent:!!item.series_parent,reihe:!!item.reihe,film_count:item.film_count||0,
      episode_count:item.episodes||0,available:!!item.available,
      lang:item.lang||item.languages?.short||'',langText:item.lang_text||item.languages?.text||''};
  }
  // Mediathek rating in the same shape as the portal score (portal_reference.rating).
  function medScore(m) {
    const value=Number(m.rating);
    // 0.6.212 (Björn 1.12.: „★ 0,0 TMDB“): 0 heißt bei TMDB „keine Stimmen“, keine Bewertung
    if (m.rating==null || !Number.isFinite(value) || value<=0 || value>10) return null;
    const src=m.rating_source||(['OMDb','IMDb Offline'].includes(m.provider)?'IMDb':m.provider||'');
    return {value:Math.round(value*10)/10,source:src==='IMDb Offline'||src==='OMDb'?'IMDb':src,votes:m.votes||null};
  }
  // Same rule as the Mediathek catalogue ("Entdecken"): ≥ 7.5 with 10,000 IMDb or 1,000 TMDB votes.
  function pickLabel(item) {
    const s=item.score;if (!s || item.pick===false) return '';
    const need={IMDb:10000,TMDB:1000}[s.source];
    if (!need || !(s.value>=7.5 && s.value<=10) || !(Number(s.votes)>=need)) return '';
    return item.kind==='movie'?'Großes Kino':item.kind==='series'?'Serienfavorit':'';
  }
  function nkRow(item) {
    return {source:'netzkino',id:item.id||'',raw:item,kind:item.media_type||'movie',
      title:item.title||'Ohne Titel',year:item.year||null,poster:item.poster||'',
      description:item.summary||'',genres:(item.categories||[]).filter(c=>!SPECIAL.includes(c)),
      score:item.score||null,duration:item.duration||null,
      episode_count:item.episode_count||0,access_hint:item.access_hint||'',
      season:item.season,episode:item.episode,series_key:item.series_key,
      lang:typeof item.lang==='string'?item.lang:'',langText:typeof item.lang_text==='string'?item.lang_text:''};
  }
  // Pluto TV and JustWatch TV deliver the same row shape (shared portal panel).
  function plRow(item,src='pluto') {
    return {source:src,night:!!item.night,offline:src==='youtube'?!!item.offline:undefined,playable:item.playable!==0&&item.playable!==false,web_url:item.web_url||'',id:item.id||'',raw:item,kind:item.kind==='series'?'series':item.kind==='episode'?'episode':'movie',
      title:item.title||'Ohne Titel',year:item.year||null,poster:item.poster||'',description:item.summary||'',
      genres:(item.categories||[]).filter(c=>!SPECIAL.includes(c)),score:item.score||null,duration:item.duration||null,
      season:item.season,episode:item.episode,badge:typeof item.badge==='string'?item.badge:'',fsk:Number.isInteger(item.fsk)?item.fsk:null,
      lang:typeof item.lang==='string'?item.lang:'',langText:typeof item.lang_text==='string'?item.lang_text:''};
  }
  function genreList(value) {
    if (Array.isArray(value)) return value.filter(v=>typeof v==='string');
    if (typeof value==='string') {
      try { const parsed=JSON.parse(value); if(Array.isArray(parsed))return genreList(parsed); }
      catch(_){}
      return value.split(/[,;·|]/).map(v=>v.trim()).filter(Boolean);
    }
    return [];
  }
  // 0.5.55: one tile for every source. The buttons of one offer come from actionNodes(), so a
  // title that several providers offer gets the same buttons per provider inside one tile.
  function canOffline(item) {
    const night=item.source==='justwatch'&&!item.playable&&!!item.night;
    return item.kind!=='series' && item.source!=='lokal' && !!(item.source==='netzkino'?/^[a-f0-9]{32}$/.test(item.id||''):PORTALS[item.source]&&(item.source==='youtube'?item.offline:(item.playable||night)));
  }
  function actionNodes(item, withDetails=true, siblings=null, save=true) {
    const nodes=[];
    if (withDetails) {
      const details=el('button',item.kind==='series'?'Folgen & Details':'Details','atlas-uc-details');
      details.type='button';
      details.onclick=()=>openItem(item);
      nodes.push(details);
    }
    if (item.source==='mediatheken' && !item.series_parent && typeof playMedia==='function' && typeof playable==='function' && playable(item.raw)) {
      const watch=el('button','▶ Ansehen','atlas-uc-play');watch.type='button';
      watch.onclick=()=>playMedia(item.raw);
      nodes.push(watch);
    }
    if (item.source==='netzkino' && item.kind!=='series') {
      const watch=el('button','▶ Ansehen','atlas-uc-play');watch.type='button';
      watch.onclick=async()=>{
        watch.disabled=true;
        try {if(!window.AtlasNetzkinoDetail)throw new Error(window.atlasPlayerMissing?.('unified_catalog')||'Die Netzkino-Wiedergabe ist nicht geladen; Seite neu laden.');await window.AtlasNetzkinoDetail.play(item.id,item.title);}
        catch(e){if($('atlas-cross-status'))$('atlas-cross-status').textContent='Integrierte Wiedergabe: '+e.message;}
        finally{watch.disabled=false;}
      };
      nodes.push(watch);
    }
    if (PORTALS[item.source] && item.kind!=='series' && item.playable) {
      const watch=el('button','▶ Ansehen','atlas-uc-play');watch.type='button';
      // 0.6.45: null = only the provider's own player (Joyn, RTL+, Crunchyroll), not a missing player
      // 0.6.261: Teile eines lokalen Titels nacheinander abspielen
      const lparts=item.source==='lokal'?(item.raw?.parts||item.parts||[]):[];
      watch.onclick=()=>{const fn=PLAY[item.source]?.();if(lparts.length>1&&typeof window.playLokalParts==='function')window.playLokalParts(lparts,0,item.title);else if(typeof fn==='function')fn(item.id,item.title);else if(fn===null)window.notice?.(window.atlasProviderOnly?.(PORTALS[item.source],item.web_url)||'Nur beim Anbieter abspielbar.');else window.notice?.(window.atlasPlayerMissing?.('unified:'+item.source)||'Der Player ist nicht geladen; Seite neu laden.','error');};
      nodes.push(watch);
    }
    if (PORTALS[item.source] && item.kind!=='series' && !item.playable && hrefOkay(item.web_url)) {
      // 0.5.70: the same button shape as "Ansehen" on every tile
      const link=el('a','↗ '+(EXTERNAL[item.source]||'Beim Anbieter ansehen'),'button atlas-uc-external');link.href=window.AtlasDirect?window.AtlasDirect.href(item.source,item.web_url):item.web_url;link.target='_blank';link.rel='noopener noreferrer';
      nodes.push(link);
    }
    // 0.5.47: 30 days offline directly in the tile, the same control for every film platform.
    // 0.5.48: JustWatch titles released only at night (youth protection) can be reserved.
    // 0.5.52: only with a real time window; other titles without a stream are copy protected.
    const night=item.source==='justwatch'&&!item.playable&&!!item.night;
    // 0.5.70 (Björn, 12.11.2026): a download button wherever a download is possible, otherwise nothing
    // (the copy-protection note stays on the title page).
    if (save && item.source==='mediatheken' && !item.series_parent && item.raw && typeof edit==='function') {
      const files=(item.raw.links||[]).some(l=>l.supported&&/^https?:\/\//i.test(l.url));
      if (item.raw.downloaded) { const done=el('button','✓ Heruntergeladen','atlas-uc-download atlas-offline-done');done.type='button';done.disabled=true;nodes.push(done); }
      else if (files) { const load=el('button','⬇ Herunterladen','atlas-uc-download');load.type='button';load.title='Fassung wählen, Angaben prüfen und herunterladen';load.onclick=()=>edit(item.raw);nodes.push(load); }
    }
    if (save && canOffline(item)) {
      // 0.5.63: the other providers of the same title can be chosen in the dialogue before the download
      const alternatives=(siblings||[]).filter(o=>o!==item&&canOffline(o)).map(o=>({source:o.source,id:o.id}));
      const off=window.AtlasOffline?.control(item.source,item.id,item.title,{night,alternatives});
      if (off) nodes.push(off);
    }
    return nodes;
  }
  // 0.6.178 (Björn 29.11.2026: „variante a“, entwuerfe/katalogkarten/UMSETZUNG-VARIANTE-A.md): feste Zeilen, jede Karte
  // gleich hoch – Bild, Anbieterzeile (+N), Titel (2 Zeilen), Fakten (1), Kennzeichen (1), Beschreibung (3), EINE
  // Zustandszeile (einzige Stelle für den Ladezustand), Knopfzeile: Hauptknopf + Speichern · Merken · Details.
  function saveState(main,offers,item,parts) {
    // fester Zustand ohne Download-Auftrag (ARD/ZDF dauerhaft, lokal, nur Link, Kopierschutz, Serie)
    const series=main.kind==='series'||main.series_parent||!!parts;
    if (series) {
      const films=!!(parts||main.reihe);
      return item.local?{text:films?'✓ Filme teils geladen':'✓ Folgen teils geladen',tone:'ok',title:'Mindestens ein Teil liegt als lokale Kopie vor'}:
        {text:films?'☰ Filme einzeln speicherbar':'☰ Folgen einzeln speicherbar',tone:'',title:'Gespeichert wird je '+(films?'Film':'Folge')+' auf der Titelseite'};
    }
    if (item.local||offers.some(o=>o.source==='lokal')){
      // 0.6.182: derselbe Film in mehreren Dateien – eine Kachel, Fassungen auf der Titelseite
      const n=(offers.find(o=>o.source==='lokal')?.raw?.versions||[]).length,np=(offers.find(o=>o.source==='lokal')?.raw?.parts||[]).length;
      if (np>1) return {text:'✓ Geladen · dauerhaft · '+np+' Teile',tone:'ok',title:'Lokale Kopie in '+np+' Teilen – spielt auch ohne Internet, Teil für Teil nacheinander'};
      return {text:'✓ Geladen · dauerhaft'+(n>1?' · '+n+' Fassungen':''),tone:'ok',title:'Lokale Kopie vorhanden – spielt auch ohne Internet'+(n>1?'. Fassung auf der Titelseite wählen.':'')};
    }
    const med=offers.find(o=>o.source==='mediatheken'&&o.raw);
    if (med?.raw?.downloaded)return {text:'✓ Geladen · dauerhaft',tone:'ok',title:'Heruntergeladen (ARD, ZDF & Co.) – bleibt dauerhaft'};
    if (med&&typeof edit==='function'&&(med.raw.links||[]).some(l=>l.supported&&/^https?:\/\//i.test(l.url)))
      return {text:'☁ Speicherbar · dauerhaft',tone:'',title:'ARD, ZDF & Co.: Fassung wählen, Angaben prüfen und dauerhaft herunterladen',icon:'⬇',onclick:()=>edit(med.raw),label:'Herunterladen (Fassung wählen)'};
    if (offers.some(o=>o.source==='justwatch'&&!o.playable&&!o.night))return {text:'🔒 Kopiergeschützt · nur online',tone:'',title:'Kopiergeschützt (DRM): nur im JustWatch-Player, keine Offline-Kopie möglich.'};
    if (offers.some(o=>PORTALS[o.source]&&(PLAY[o.source]?.()===null||!o.playable)))return {text:'↗ Nur beim Anbieter abspielbar',tone:'',title:'Dieser Anbieter erlaubt keine Kopie; abspielbar in seinem eigenen Player'};
    return {text:'▶ Nur online abspielbar',tone:'',title:'Für diesen Titel ist keine Offline-Kopie möglich'};
  }
  function saveSlot(main,offers,item,parts) {
    // Zustandszeile + Speicherfeld: fester Zustand (saveState) oder Download-Aufträge (AtlasOffline.card)
    const fixed=saveState(main,offers,item,parts);
    const series=main.kind==='series'||main.series_parent||!!parts;
    const loadable=series||fixed.tone==='ok'?[]:offers.filter(o=>canOffline(o)&&window.AtlasOffline?.supports?.(o.source)).map(o=>({source:o.source,id:o.id,night:o.source==='justwatch'&&!o.playable&&!!o.night}));
    const slot=window.AtlasOffline?.card?window.AtlasOffline.card(loadable,main.title,fixed.onclick||!loadable.length?fixed:null):null;
    const status=slot?.status||el('div',fixed.text,'atlas-uc-state atlas-offline'+(fixed.tone?' atlas-uc-state-'+fixed.tone:''));
    const field=slot?.field||(()=>{const b=el('button',fixed.icon||'⬇','atlas-uc-ico atlas-uc-save atlas-uc-save-off');b.type='button';b.disabled=!fixed.onclick;if(fixed.onclick)b.onclick=ev=>{ev.stopPropagation();fixed.onclick();};return b;})();
    if (!slot) status.title=fixed.title||fixed.text;
    return {status,field};
  }
  function mainButton(main,offers,parts,open) {
    if (parts) {const b=el('button',parts.reihe?'☰ Alle Filme':'☰ Alle Teile','atlas-uc-main');b.type='button';b.onclick=open;return b;}
    if (main.kind==='series'||main.series_parent) {const b=el('button','☰ Folgen','atlas-uc-main');b.type='button';b.onclick=open;return b;}
    for (const o of offers) {
      if (PORTALS[o.source]&&PLAY[o.source]?.()===null&&hrefOkay(o.web_url)) continue;   // nur im Player des Anbieters
      const nodes=actionNodes(o,false,offers,false);
      const hit=nodes.find(n=>n.classList.contains('atlas-uc-play'))||null;
      if (hit) {hit.classList.add('atlas-uc-main');if(o!==main)hit.title='Bei '+labelSource(o)+' ansehen';return hit;}
    }
    for (const o of offers) {
      const link=actionNodes({...o,playable:PLAY[o.source]?.()===null?false:o.playable},false,offers,false).find(n=>n.classList.contains('atlas-uc-external'));
      if (link) {link.classList.add('atlas-uc-main');link.textContent='↗ '+({justwatch:'JustWatch',rakuten:'Rakuten',dmax:'DMAX',dailyme:'dailyme'}[o.source]||labelSource(o));link.title=EXTERNAL[o.source]||'Beim Anbieter ansehen';return link;}
    }
    const b=el('button','Details','atlas-uc-main');b.type='button';b.onclick=open;return b;
  }
  function providerRow(offers) {
    const row=el('div',undefined,'atlas-uc-source');
    row.append(el('span',labelSource(offers[0]),'atlas-uc-src-name'));
    if (offers.length<2) return row;
    const plus=el('button','+'+(offers.length-1),'atlas-uc-plus');plus.type='button';
    plus.title='Auch bei '+offers.slice(1).map(labelSource).join(', ');plus.setAttribute('aria-expanded','false');
    const pop=el('div',undefined,'atlas-uc-pop');pop.hidden=true;pop.setAttribute('role','dialog');pop.setAttribute('aria-label','Weitere Anbieter');
    for (const other of offers.slice(1)) {
      const line=el('div',undefined,'atlas-uc-alt');
      const name=el('button',labelSource(other),'atlas-uc-alt-name');name.type='button';name.title='Titelseite bei '+labelSource(other)+' öffnen';
      name.onclick=ev=>{ev.stopPropagation();openItem(other);};
      // je Anbieter: Name, eigener Zustand, Hauptknopf und Speicherfeld (wie die Karte, nur für dieses Angebot)
      const {status,field}=saveSlot(other,[other],{local:false},null);
      const alt=el('div',undefined,'atlas-uc-actions atlas-uc-actions-a atlas-uc-alt-actions');
      const icons=el('div',undefined,'atlas-uc-icons');icons.append(field);
      alt.append(mainButton(other,[other],null,()=>openItem(other)),icons);
      line.append(name,status,alt);pop.append(line);
    }
    const close=ev=>{if(ev&&pop.contains(ev.target))return;pop.hidden=true;plus.setAttribute('aria-expanded','false');document.removeEventListener('click',close,true);};
    plus.onclick=ev=>{ev.stopPropagation();const show=pop.hidden;pop.hidden=!show;plus.setAttribute('aria-expanded',String(show));
      if(show)setTimeout(()=>document.addEventListener('click',close,true));else document.removeEventListener('click',close,true);};
    pop.addEventListener('keydown',ev=>{if(ev.key==='Escape'){close();plus.focus();}});
    row.append(plus,pop);
    return row;
  }
  function makeCard(item) {
    // item.offers: the same title at several providers (dashboard "Alle"), best offer first.
    const offers=item.offers&&item.offers.length?item.offers:[item];
    const main=offers[0];
    const pickFrom=(field,test)=>(offers.find(o=>test(o[field]))||{})[field];
    const poster=(offers.find(o=>o.source!=='youtube'&&hrefOkay(o.poster))||offers.find(o=>hrefOkay(o.poster))||{}).poster||
      localArt((offers.find(o=>o.source==='lokal'&&localArt(o.raw?.local_poster))||{raw:{}}).raw.local_poster);
    const card=el('article',undefined,'atlas-uc-card atlas-uc-card-a'+(offers.length>1?' atlas-uc-multi':''));
    const art=el('div',undefined,'atlas-uc-poster');
    if (hrefOkay(poster)||/^\/api\/kids-image\?lokal=/.test(poster||'')) {
      const img=el('img');img.src=(window.atlasArtUrl||(u=>u))(poster);img.loading='lazy';img.alt='';img.referrerPolicy='no-referrer';
      art.append(img);
    } else {art.classList.add('atlas-uc-art-empty');art.append(el('span','Kein Cover','atlas-uc-empty-art'));}   // 0.6.276 K2: hell im hellen Design
    // 0.6.150: Mehrteiler öffnet seine Teile (Suche nach dem Grundtitel), Filmreihe ihre Filme (wie eine Serie)
    const parts=item.mehrteiler&&item.mehrteiler.query?item.mehrteiler:null;
    // 0.6.154: auch die Filmreihe öffnet die Suche nach ihrem Namen (alle Filme einzeln, neueste zuerst, mit allen Anbietern)
    const open=parts?()=>showParts(parts.query,parts.reihe?'year':'title'):()=>openItem(main);
    art.classList.add('clickable');art.onclick=open;
    // 0.6.149 (Björn: Fortschritt wie bei YouTube): Balken bzw. „✓ Gesehen“ aus den Abspielständen (web/watchlist.js)
    if (main.kind!=='series'&&!main.series_parent) {
      const W=window.AtlasWatch;
      const seen=W?.progressOf?offers.find(o=>{const k=W.keyOf(o);return k&&W.progressOf(k);}):null;
      const node=W?.progressNode?.(seen||main);if(node)art.append(node);
    }
    // 0.6.199 (Björn 30.11.: „Filme mit mehr als einer Datei kennzeichnen“): Abzeichen am Cover, Fassungen im Tooltip
    const files=(offers.find(o=>o.source==='lokal')?.raw?.versions)||[];
    // 0.6.261: Teile eines Titels (Blu-ray in mehreren Dateien) – Abzeichen „◫ 4 Teile“
    const lparts=(offers.find(o=>o.source==='lokal')?.raw?.parts)||[];
    if (lparts.length>1) {
      const chip=el('span','◫ '+lparts.length+' Teile','atlas-uc-files atlas-uc-parts');
      chip.title=lparts.length+' Teile dieses Titels:\n'+lparts.map(p=>'• Teil '+p.number+(p.name?' · '+p.name:'')).join('\n')+'\nAbspielen beginnt mit Teil 1, danach geht es mit dem nächsten Teil weiter.';
      chip.setAttribute('aria-label',lparts.length+' Teile dieses Titels');
      art.append(chip);
    } else if (files.length>1) {
      // 0.6.274: eine Fassung mit deutlich anderer Laufzeit – vielleicht falsche NFO-Kennung (nur Hinweis, nichts geändert)
      const hint=(offers.find(o=>o.source==='lokal')?.raw?.runtime_hint)||'';
      // 0.6.301 (BEFUND-06300): eine geteilte Fassung (CD1+CD2) zählt mit allen Dateien
      const nfiles=files.reduce((n,v)=>n+Math.max(1,(v.parts||[]).length),0);
      const chip=el('span','⧉ '+nfiles+' Dateien'+(hint?' ⚠':''),'atlas-uc-files'+(hint?' atlas-uc-files-check':''));
      chip.title=nfiles+' Dateien dieses Films:\n'+files.map(v=>'• '+(v.label||v.file||'Datei')+((v.parts||[]).length>1?' ('+v.parts.length+' Dateien)':'')+(v.runtime_off?' ⚠':'')).join('\n')+(hint?'\n⚠ '+hint:'')+'\nFassung auf der Titelseite wählen.';
      chip.setAttribute('aria-label',nfiles+' Dateien dieses Films');
      art.append(chip);
    } else if (offers.find(o=>o.source==='lokal')?.raw?.runtime_hint) {
      // 0.6.280 (Mac-Befund 0.6.279 H1): auch eine einzelne Datei, deren Laufzeit nicht zur Kennung passt, zeigt ⚠ am Cover
      const hint=offers.find(o=>o.source==='lokal').raw.runtime_hint;
      const chip=el('span','⚠','atlas-uc-files atlas-uc-files-check');
      chip.title='⚠ '+hint;chip.setAttribute('aria-label','Hinweis: '+hint);
      art.append(chip);
    }
    const text=el('div',undefined,'atlas-uc-body');
    text.append(providerRow(offers));
    const title=el('h3',parts?parts.query:main.title);title.classList.add('clickable');title.onclick=open;title.title=title.textContent;
    text.append(title);
    const genres=genreList(pickFrom('genres',g=>genreList(g).length));
    // 0.6.156 (Mac-Prüfung 0.6.155: Tatort-Kachel zeigte 1970): eine Filmreihe zeigt das Jahr ihres neuesten Films
    const year=(parts?.reihe&&item.entryYear)||main.year||pickFrom('year',y=>!!y&&true);
    const facts=[parts&&!parts.reihe?'Mehrteiler':main.reihe||parts?.reihe?'Filmreihe':main.kind==='series'||main.series_parent?'Serie':main.kind==='episode'?'Episode':'Film',
      year,parts&&!parts.reihe?parts.parts+' Teile':main.reihe||parts?.reihe?(parts?.parts||main.film_count||main.episode_count)+' Filme':(main.kind==='series'||main.series_parent)&&main.episode_count?main.episode_count+' Folgen':null,
      main.kind==='episode'&&main.episode?'S'+(main.season??'?')+' E'+main.episode:null,
      ...genres.slice(0,2),offers.length===1?main.badge:null].filter(Boolean).join(' · ');
    const meta=el('small',facts,'atlas-uc-meta');meta.title=facts;text.append(meta);
    // Kennzeichen: Bewertung mit Quelle, Sprache (0.6.5), „Großes Kino“
    const badges=el('div',undefined,'atlas-uc-badges');
    const scored=offers.find(o=>o.score)||main;
    const stars=window.AtlasPortalCategories?.rating(scored.score);
    if (stars) {
      const src=scored.score?.source;
      if (src) {stars.textContent=stars.textContent.replace(new RegExp('\\s'+src.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'$'),'');stars.append(el('small',src,'atlas-uc-rating-src'));}
      badges.append(stars);
    }
    const langOffer=offers.find(o=>o.lang);
    if (langOffer) {const chip=el('span',langOffer.lang,'atlas-uc-lang');chip.title='Sprache: '+(langOffer.langText||langOffer.lang)+(offers.length>1?' ('+labelSource(langOffer)+')':'');badges.append(chip);}
    const pick=pickLabel(scored);
    if (pick) badges.append(el('span',pick,'pick-badge'));
    // 0.6.184: Altersfreigabe (lokale Medien: NFO, TMDB, Wikidata)
    const aged=offers.find(o=>Number.isInteger(o.fsk));
    if (aged) {const chip=el('span','FSK '+aged.fsk,'atlas-uc-fsk');chip.title='Altersfreigabe'+(aged.raw?.age_source?' laut '+aged.raw.age_source:'');badges.append(chip);}
    text.append(badges);
    const description=pickFrom('description',d=>!!d);
    const desc=el('p',description?description.slice(0,260):'','atlas-uc-desc');if(description)desc.title=description.slice(0,600);
    text.append(desc);
    // 0.6.148: geladene Titel stehen vorn; seit 0.6.178 zeigt das die Zustandszeile („✓ Geladen“)
    if (item.local) card.classList.add('atlas-uc-is-local');
    const {status,field}=saveSlot(main,offers,item,parts);
    text.append(status);
    const actions=el('div',undefined,'atlas-uc-actions atlas-uc-actions-a');
    actions.append(mainButton(main,offers,parts,open));
    const icons=el('div',undefined,'atlas-uc-icons');
    icons.append(field);
    // 0.5.81: Merkliste in every tile (web/watchlist.js); a series is marked as a whole.
    const mark=window.AtlasWatch?.button(main);if(mark){mark.classList.add('atlas-uc-ico');icons.append(mark);}
    const details=el('button',undefined,'atlas-uc-ico atlas-uc-details');details.type='button';
    details.append(el('span','ⓘ','atlas-uc-ico-sign'),el('span',main.kind==='series'||main.series_parent?'Folgen & Details':'Details','atlas-uc-sr'));
    details.title=parts?.reihe?'Alle Filme':main.kind==='series'||main.series_parent?'Folgen & Details':'Details';details.setAttribute('aria-label',details.title);
    // 0.6.156: die Reihe öffnet auch über den Knopf ihre Filme (Suche nach dem Reihennamen)
    details.onclick=parts?.reihe?open:()=>openItem(main);
    icons.append(details);
    actions.append(icons);
    text.append(actions);
    card.append(art,text);
    return card;
  }
  // 0.6.275 (Code-Review 0.6.252 U1: zwölf Kartenbauarten): dieselbe Karte Variante A für Ansichten ohne Katalogzeile –
  // Weiterschauen/Merkliste (watchlist.js), YouTube-Abos (abo_shelf.js), Internet Archive und Werke (app.js).
  // s: {poster, wide, empty, onOpen, corner:[Knoten], source, title, meta, badges:[Knoten], description, status:{text,tone,title,fill},
  //     extra:Knoten, main:{label,onClick,title,href}, icons:[Knoten], cls}
  function shellCard(s) {
    const card=el('article',undefined,'atlas-uc-card atlas-uc-card-a atlas-uc-shell'+(s.cls?' '+s.cls:''));
    const art=el('div',undefined,'atlas-uc-poster'+(s.wide?' atlas-uc-wide':''));
    const empty=()=>{art.classList.add('atlas-uc-art-empty');return el('span',s.empty||'Kein Cover','atlas-uc-empty-art');};
    const src=hrefOkay(s.poster)?(window.atlasArtUrl||(u=>u))(s.poster):/^\/api\/kids-image\?/.test(s.poster||'')?s.poster:'';
    if (src) {const img=el('img');img.src=src;img.loading='lazy';img.alt='';img.referrerPolicy='no-referrer';img.onerror=()=>img.replaceWith(empty());art.append(img);}
    else art.append(empty());
    if (s.onOpen) {art.classList.add('clickable');art.onclick=s.onOpen;}
    for (const n of s.corner||[]) if (n) art.append(n);
    const text=el('div',undefined,'atlas-uc-body');
    const row=el('div',undefined,'atlas-uc-source');row.append(el('span',s.source||'','atlas-uc-src-name'));text.append(row);
    const title=el('h3',s.title||'Ohne Titel');title.title=title.textContent;
    if (s.onOpen) {title.classList.add('clickable');title.onclick=s.onOpen;}
    text.append(title);
    const meta=el('small',s.meta||'','atlas-uc-meta');meta.title=s.meta||'';text.append(meta);
    if (s.badges&&s.badges.length) {const badges=el('div',undefined,'atlas-uc-badges');for(const n of s.badges)if(n)badges.append(n);text.append(badges);}
    if (s.description!==undefined) {const d=String(s.description||'');const p=el('p',d.slice(0,260),'atlas-uc-desc');if(d)p.title=d.slice(0,600);text.append(p);}
    if (s.status) {
      const st=el('div',s.status.text,'atlas-uc-state'+(s.status.tone?' atlas-uc-state-'+s.status.tone:''));st.title=s.status.title||s.status.text;
      if (s.status.fill!==undefined) st.style.setProperty('--fill',Math.max(0,Math.min(100,s.status.fill))+'%');
      text.append(st);
    }
    if (s.extra) text.append(s.extra);
    const actions=el('div',undefined,'atlas-uc-actions atlas-uc-actions-a');
    if (s.main) {
      let b;
      if (s.main.href) {b=el('a',s.main.label,'atlas-uc-main atlas-uc-external');b.href=s.main.href;b.target='_blank';b.rel='noopener noreferrer';}
      else {b=el('button',s.main.label,'atlas-uc-main'+(s.main.play?' atlas-uc-play':''));b.type='button';b.onclick=s.main.onClick;}
      if (s.main.title) b.title=s.main.title;
      actions.append(b);
    }
    if (s.icons&&s.icons.length) {const icons=el('div',undefined,'atlas-uc-icons');for(const n of s.icons)if(n){n.classList.add('atlas-uc-ico');icons.append(n);}actions.append(icons);}
    text.append(actions);
    card.append(art,text);
    return card;
  }
  // Symbolknopf der Karte (ⓘ, ✕, …) mit Text für Bildschirmleser
  function shellIcon(sign,label,onClick) {
    const b=el('button',undefined,'atlas-uc-ico');b.type='button';b.append(el('span',sign,'atlas-uc-ico-sign'),el('span',label,'atlas-uc-sr'));
    b.title=label;b.setAttribute('aria-label',label);b.onclick=ev=>{ev.stopPropagation();onClick(ev,b);};return b;
  }
  function showParts(query,order='title') {
    // 0.6.150: Teile eines Mehrteilers – die Suche zeigt jeden Teil einzeln, nach Titel (Teil 1, 2, …);
    // 0.6.154: Filmreihe nach Jahr (neueste zuerst)
    const box=$('atlas-cross-query');
    if (!box) return;
    box.value=query;search=query.slice(0,180);offset=0;sort=order;
    if ($('atlas-cross-sort')) $('atlas-cross-sort').value=order;
    refresh();
  }
  function openItem(item) {
    // 0.5.42: every film portal opens the same title page as the Mediathek works.
    if (PORTALS[item.source]) window.AtlasPortalTitle?.open(item.source,item.id);
    else if (item.source==='netzkino') {
      if (item.kind==='series' && window.AtlasPortalTitle && /^series-[a-f0-9]{24}$/.test(item.series_key||'')) window.AtlasPortalTitle.open('netzkino',item.series_key);
      else if (item.kind==='series') {
        // Fallback without the shared title page (older layout).
        if (!$('atlas-cross-items') && window.MediathekAtlasNetzkino?.openSeries) {
          window.MediathekAtlasNetzkino.openSeries(item.series_key);
        } else {seriesKey=item.series_key;seriesTitle=item.title;offset=0;refresh();}
      } else if (window.AtlasPortalTitle) window.AtlasPortalTitle.open('netzkino',item.id);
      else window.AtlasNetzkinoDetail?.open(item.id);
    } else if (item.series_parent && typeof openShow==='function') {
      openShow(item.raw.show_key);
    } else if (typeof openTitle==='function') openTitle(item.raw);
    else $('atlas-cross-status').textContent='Detailansicht momentan nicht verfügbar.';
  }
  function sortRows(rows) {
    rows.sort((a,b)=>sort==='year' ? ((Number(b.year)||0)-(Number(a.year)||0) || a.title.localeCompare(b.title,'de')):
      a.title.localeCompare(b.title,'de'));
  }
  // Genre bar with counts like the original "Filme, Serien & Genres" tree: Mediatheken from
  // the catalogue tree (per media kind), portals from their canonical categories.
  function paintCategories(counts) {
    const merged=new Map();
    for (const c of counts) {
      const name=String(c.genre||'').trim();if(!name) continue;
      merged.set(name,(merged.get(name)||0)+(Number(c.n)||0));
    }
    // 0.5.83: only the fixed German categories (categories.py); 'Unklassifiziert'/'Sonstige' last.
    const list=[...merged].map(([g,n])=>({genre:g,n})).filter(c=>c.genre!=='Unbekannt').sort((a,b)=>catOrder(a.genre)-catOrder(b.genre)||a.genre.localeCompare(b.genre,'de'));
    window.AtlasPortalCategories?.render($('atlas-cross-categories'),seriesKey?[]:list,genre,value=>{
      genre=value;offset=0;$('atlas-cross-genre').value=value;refresh();
    });
  }
  function paint(rows,notes,totals,facets,sorted) {
    const host=$('atlas-cross-items');host.replaceChildren();
    if (!sorted) sortRows(rows);
    const genreSelect=$('atlas-cross-genre'),previous=genreSelect.value;
    // 0.5.83: the genre selection offers the fixed category list instead of every provider label.
    const options=['',...CATEGORY_NAMES,...SPECIAL.filter(x=>x!=='Unbekannt')];
    genreSelect.replaceChildren();
    for (const name of options) {
      const option=el('option',name||'Alle Genres');option.value=name;genreSelect.append(option);
    }
    if (options.some(x=>x.toLowerCase()===genre.toLowerCase())) genreSelect.value=options.find(x=>x.toLowerCase()===genre.toLowerCase());
    else if (genre) {const option=el('option',genre);option.value=genre;genreSelect.append(option);genreSelect.value=genre;}
    else genreSelect.value=previous&&options.includes(previous)?previous:'';
    for (const item of rows)host.append(makeCard(item));
    if (!rows.length)host.append(el('p','Keine passenden Werke gefunden.','empty'));
    $('atlas-cross-status').textContent=notes.join(' · ');
    const total=totals.reduce((a,b)=>a+b,0);
    $('atlas-cross-page').textContent=(total?offset+1:0)+'–'+Math.min(offset+48,Math.max(...totals,0))+' von '+num(total);
    $('atlas-cross-prev').disabled=offset===0;
    $('atlas-cross-next').disabled=totals.every(t=>offset+48>=t);
    $('atlas-cross-items').setAttribute('aria-busy','false');
  }
  // 0.5.55: "Alle" reads one merged, globally sorted index from the server (unified_index.py):
  // one request instead of six, the same title of several providers in one tile, and paging over
  // the whole list instead of per source.
  const rowOf=(src,item)=>src==='mediatheken'?medRow(item):src==='netzkino'?nkRow(item):plRow(item,src);
  async function refreshAll(seq) {
    let data;
    try {
      data=await window.api('unified?'+new URLSearchParams({kind,q:search,genre,sort,collection,offset:String(offset),lang,only:source==='all'?'':source}));
    } catch(e) {
      if (seq!==sequence) return;
      $('atlas-cross-items').replaceChildren(el('p','Die Filme und Serien konnten nicht geladen werden: '+e.message,'empty'));
      $('atlas-cross-status').textContent='Neuer Versuch über „Suchen“ oder einen Wechsel der Quelle.';
      $('atlas-cross-items').setAttribute('aria-busy','false');
      return;
    }
    if (seq!==sequence) return;
    const rows=[];
    for (const entry of data.items||[]) {
      const offers=(entry.offers||[]).map(o=>rowOf(o.source,o.item));
      if (offers.length) rows.push({...offers[0],offers,local:!!entry.local,mehrteiler:entry.mehrteiler||null,entryYear:entry.year||null});
    }
    const names=data.names||{};
    const notes=Object.entries(data.counts||{}).filter(([,n])=>n).map(([src,n])=>(names[src]||src)+': '+num(n));
    for (const [src,msg] of Object.entries(data.errors||{})) notes.push((names[src]||src)+' nicht verfügbar: '+msg);
    if (data.merged) notes.push(num(data.merged)+' Titel bei mehreren Anbietern zusammengefasst');
    // 0.5.57: after a start the large catalogue of ARD, ZDF & Co. is grouped in the background.
    // The other platforms are shown at once and the view completes itself.
    const waiting=(data.pending||[]).map(src=>names[src]||src);
    if (waiting.length) {
      notes.push(waiting.join(', ')+' wird noch eingelesen und erscheint gleich von selbst');
      pendingTries+=1;
      if (pendingTries<=90) setTimeout(()=>{ if (seq===sequence && source==='all' && !seriesKey) refreshAll(seq); },pendingTries<5?1500:4000);
    } else pendingTries=0;
    const counts=[...(data.genre_counts||[]),...medTree.filter(r=>r.kind===(kind==='movies'?'movie':'series'))];
    const facets=[...medGenres,...(data.genre_counts||[]).map(g=>g.genre).filter(g=>g!=='Unbekannt')];
    paint(rows,notes,[data.total||0],facets,true);
    paintCategories(counts);
    const total=Number(data.total||0);
    $('atlas-cross-page').textContent=(total?offset+1:0)+'–'+Math.min(offset+48,total)+' von '+num(total);
  }
  /* 0.5.76 (Björn, 13.11.2026): music videos as third entry next to films and series. They come from
     YouTube only (playlists and single videos); a playlist opens in the YouTube area with "play all"
     and "save all / selection". No film references, no genres. */
  function musicCard(item) {
    const card=el('article',undefined,'atlas-uc-card atlas-uc-music');
    const art=el('div',undefined,'atlas-uc-poster clickable');
    if (hrefOkay(item.poster)) {const img=el('img');img.src=(window.atlasArtUrl||(u=>u))(item.poster);img.loading='lazy';img.alt='';img.referrerPolicy='no-referrer';art.append(img);}
    else art.append(el('span','Kein Cover','atlas-uc-empty-art'));
    const album=item.kind==='album';
    const open=()=>album?window.MediathekAtlasYouTube?.openAlbum?.(item):window.playYouTube?.(item.id,item.title);
    art.onclick=open;
    const text=el('div',undefined,'atlas-uc-body');
    text.append(el('small','YouTube · '+(album?'Musik-Playlist':'Musikvideo'),'atlas-uc-source'));
    const title=el('h3',item.title);title.classList.add('clickable');title.onclick=open;text.append(title);
    const mins=item.duration?Math.round(item.duration/60)+' min':'';
    text.append(el('small',[item.category,album?num(item.number||0)+' Videos':null,mins].filter(Boolean).join(' · '),'atlas-uc-facts'));
    const actions=el('div',undefined,'atlas-uc-actions');
    const main=el('button',album?'Playlist öffnen':'▶ Ansehen','atlas-uc-play');main.type='button';main.onclick=open;actions.append(main);
    if (!album && item.offline) {const off=window.AtlasOffline?.control('youtube',item.id,item.title);if(off)actions.append(off);}
    if (hrefOkay(item.web_url)) {const a=el('a','Bei YouTube ansehen','button');a.href=item.web_url;a.target='_blank';a.rel='noopener noreferrer';actions.append(a);}
    text.append(actions);card.append(art,text);
    return card;
  }
  async function refreshMusic(seq) {
    const host=$('atlas-cross-items');
    let data;
    try {data=await window.api('youtube?'+new URLSearchParams({view:'music',q:search,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48'}));}
    catch(e){if(seq!==sequence)return;host.replaceChildren(el('p','Musikvideos nicht verfügbar: '+e.message,'empty'));$('atlas-cross-status').textContent='';host.setAttribute('aria-busy','false');return;}
    if (seq!==sequence) return;
    host.replaceChildren();
    const items=data.items||[],total=Number(data.total||0),st=data.status||{};
    for (const item of items) host.append(musicCard(item));
    if (!items.length) host.append(el('p',search?'Keine passenden Musikvideos gefunden.':st.running?'Der YouTube-Abruf läuft – die Musikvideos erscheinen, sobald er fertig ist.':
      'Noch keine Musikvideos. Unter Plattformen → YouTube → „YouTube-Kanäle & API-Schlüssel“ eine Playlist oder ein Video mit der Art „Musikvideos“ eintragen.','empty'));
    $('atlas-cross-status').textContent='YouTube: '+num(total)+' Musik-Playlists und einzelne Videos'+(st.tracks?' · '+num(st.tracks)+' Musikvideos insgesamt':'')+(st.running&&st.progress?' · Abruf läuft: '+st.progress:'');
    $('atlas-cross-page').textContent=(total?offset+1:0)+'–'+Math.min(offset+48,total)+' von '+num(total);
    $('atlas-cross-prev').disabled=offset===0;$('atlas-cross-next').disabled=offset+48>=total;
    paintCategories([]);
    host.setAttribute('aria-busy','false');
  }
  // 0.6.37 (Björn, 19.11.2026): „ich meinte, dass es Abos unter dem Bereich YouTube gibt, wie Live-TV“.
  // YouTube → Abos zeigt die Abo-Videos je Kanal (web/abo_shelf.js) statt des Katalograsters.
  function announce() {
    if (typeof CustomEvent==='function') document.dispatchEvent?.(new CustomEvent('atlas-source',{detail:{source,kind}}));
  }
  async function refresh() {
    announce();
    if (kind==='abos') {sequence++;updateControls();$('atlas-cross-status').textContent='';$('atlas-cross-items').setAttribute('aria-busy','false');return;}
    const seq=++sequence;
    updateControls();
    $('atlas-cross-items').setAttribute('aria-busy','true');
    $('atlas-cross-status').textContent=kind==='music'?'Musikvideos werden geladen …':'Filme und Serien werden geladen …';
    if (kind==='music') return refreshMusic(seq);
    // 0.6.5: the language filter is evaluated on the server for every source (unified index)
    // 0.6.151: das lokale Archiv kommt nur über den gemeinsamen Index (only=lokal)
    if ((source==='all'||source==='lokal'||lang) && !seriesKey) return refreshAll(seq);
    const nkNeeded=(source==='all'||source==='netzkino');
    const medNeeded=(source==='all'||source==='mediatheken') && !seriesKey;
    const plNeeded=(source==='all'||source==='pluto') && !seriesKey;
    const jwNeeded=(source==='all'||source==='justwatch') && !seriesKey;
    const rkNeeded=(source==='all'||source==='rakuten') && !seriesKey;
    const ytNeeded=(source==='all'||source==='youtube') && !seriesKey;
    const jyNeeded=(source==='all'||source==='joyn') && !seriesKey;
    const tgNeeded=(source==='all'||source==='toggo') && !seriesKey;
    const crNeeded=(source==='all'||source==='crunchyroll') && !seriesKey;
    const pxNeeded=(source==='all'||source==='plex') && !seriesKey;
    const svNeeded=(source==='all'||source==='servustv') && !seriesKey;
    const rbNeeded=(source==='all'||source==='redbulltv') && !seriesKey;
    const rpNeeded=(source==='all'||source==='rtlplus') && !seriesKey;
    const dxNeeded=(source==='all'||source==='dmax') && !seriesKey && kind!=='movies';   // 0.6.48: programmes only
    const ffNeeded=(source==='all'||source==='filmfriend') && !seriesKey;   // 0.6.52
    const dmNeeded=(source==='all'||source==='dailyme') && !seriesKey;   // 0.6.62
    const nkView=seriesKey?'episodes':kind;
    const requests=[];
    if (medNeeded)requests.push({source:'mediatheken',req:window.api('catalog?'+new URLSearchParams({
      query:search,kind:kind==='movies'?'movie':'series',genre,sort,
      downloaded:'all',offset:String(offset),collection
    }))});
    if (nkNeeded)requests.push({source:'netzkino',req:window.api('netzkino-grouped?'+new URLSearchParams({
      view:nkView,series_key:seriesKey,q:search,genre,sort,offset:String(offset),limit:'48',collection:seriesKey?'':collection
    }))});
    if (plNeeded)requests.push({source:'pluto',req:window.api('pluto?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (jwNeeded)requests.push({source:'justwatch',req:window.api('justwatch?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (rkNeeded)requests.push({source:'rakuten',req:window.api('rakuten?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (ytNeeded)requests.push({source:'youtube',req:window.api('youtube?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (jyNeeded)requests.push({source:'joyn',req:window.api('joyn?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (tgNeeded)requests.push({source:'toggo',req:window.api('toggo?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (crNeeded)requests.push({source:'crunchyroll',req:window.api('crunchyroll?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (pxNeeded)requests.push({source:'plex',req:window.api('plex?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (svNeeded)requests.push({source:'servustv',req:window.api('servustv?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (rbNeeded)requests.push({source:'redbulltv',req:window.api('redbulltv?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (rpNeeded)requests.push({source:'rtlplus',req:window.api('rtlplus?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (dxNeeded)requests.push({source:'dmax',req:window.api('dmax?'+new URLSearchParams({
      view:'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (ffNeeded)requests.push({source:'filmfriend',req:window.api('filmfriend?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    if (dmNeeded)requests.push({source:'dailyme',req:window.api('dailyme?'+new URLSearchParams({
      view:kind==='movies'?'movies':'series',q:search,genre,sort:sort==='year'?'year':'title',offset:String(offset),limit:'48',collection
    }))});
    const responses=await Promise.allSettled(requests.map(x=>x.req));
    if (seq!==sequence) return;
    const rows=[],notes=[],totals=[],facets=[],counts=[];
    for(let i=0;i<requests.length;i++) {
      const request=requests[i],result=responses[i];
      if(result.status!=='fulfilled') {
        notes.push(({netzkino:'Netzkino',...PORTALS}[request.source]||'ARD, ZDF & Co.')+' nicht verfügbar: '+result.reason.message);
        continue;
      }
      const data=result.value;
      totals.push(data.total||0);
      if (request.source==='mediatheken') {
        rows.push(...(data.items||[]).map(medRow));
        // Existing Mediathek genre tree is reused, not rebuilt by the external source.
        facets.push(...medGenres);
        counts.push(...medTree.filter(r=>r.kind===(kind==='movies'?'movie':'series')));
        for (const item of data.items||[]) facets.push(...genreList(item.metadata?.genres));
        notes.push('ARD, ZDF & Co.: '+data.total+' Treffer');
      } else if (PORTALS[request.source]) {
        rows.push(...(data.items||[]).map(item=>plRow(item,request.source)));
        facets.push(...(data.genre_counts||[]).map(g=>g.genre).filter(g=>g!=='Unbekannt'));
        counts.push(...(data.genre_counts||[]));
        notes.push(PORTALS[request.source]+': '+data.total+' Treffer');
      } else {
        rows.push(...(data.items||[]).map(nkRow));
        facets.push(...(data.genres||[]).filter(g=>g!=='Unbekannt'));
        counts.push(...(data.genre_counts||[]));
        notes.push('Netzkino: '+data.total+' Treffer · Startseitenindex, kein vollständiger Gesamtkatalog'+(seriesKey?' · '+seriesTitle:''));
      }
    }
    if(seq===sequence){paint(rows,notes,totals,facets);paintCategories(counts);}
  }
  for (const b of document.querySelectorAll('[data-catalog-source]')) b.onclick=()=>activate(b.dataset.catalogSource);
  for (const b of document.querySelectorAll('[data-cross-kind]')) b.onclick=()=>{
    kind=b.dataset.crossKind;seriesKey='';seriesTitle='';offset=0;
    if (collection && (collection==='series')===(kind==='movies')) {collection='';$('atlas-cross-collection').value='';}
    refresh();
  };
  $('atlas-cross-search')?.addEventListener('submit',event=>{
    event.preventDefault();search=$('atlas-cross-query').value.trim().slice(0,180);offset=0;refresh();
  });
  $('atlas-cross-genre')?.addEventListener('change',event=>{genre=event.target.value;offset=0;refresh();});
  $('atlas-cross-collection')?.addEventListener('change',event=>{
    collection=event.target.value;
    // Großes Kino = films, Serienfavoriten = series (as in the Mediathek catalogue).
    if (collection) kind=collection==='series'?'series':'movies';   // 0.6.199: „Mehrere Dateien“ = Filme
    seriesKey='';seriesTitle='';offset=0;refresh();
  });
  $('atlas-cross-sort')?.addEventListener('change',event=>{sort=event.target.value;offset=0;refresh();});
  $('atlas-cross-lang')?.addEventListener('change',event=>{lang=event.target.value;offset=0;refresh();});
  $('atlas-cross-reset')?.addEventListener('click',()=>{
    search='';genre='';sort='title';offset=0;seriesKey='';seriesTitle='';collection='';lang='';
    if ($('atlas-cross-lang')) $('atlas-cross-lang').value='';
    if ($('atlas-cross-collection')) $('atlas-cross-collection').value='';
    $('atlas-cross-query').value='';$('atlas-cross-genre').value='';$('atlas-cross-sort').value='title';refresh();
  });
  $('atlas-cross-back-series')?.addEventListener('click',()=>{seriesKey='';seriesTitle='';offset=0;refresh();});
  $('atlas-cross-prev')?.addEventListener('click',()=>{offset=Math.max(0,offset-48);refresh();});
  $('atlas-cross-next')?.addEventListener('click',()=>{offset+=48;refresh();});
  $('atlas-cross-open-portal')?.addEventListener('click',()=>{
    document.querySelector('[data-view="portals"]')?.click();
    document.querySelector('.platform-tab[data-platform="'+(PORTALS[source]||source==='mediatheken'?source:'netzkino')+'"]')?.click();
  });
  arrangeAdvanced();
  // The category tree is computed in the background after start; ask again until it is there.
  function loadTree(attempt=0) {
    window.api('catalog-tree').then(data => {
      const before=medTree.length;
      // 0.5.83: fixed categories for the shared catalogue; the raw genre tree stays in Verwaltung.
      medTree=(data.categories||[]).filter(entry=>entry&&entry.genre);
      medGenres=medTree.map(entry=>entry.genre);
      if (Array.isArray(data.category_names)&&data.category_names.length) CATEGORY_NAMES=data.category_names;
      // 0.5.55: only repaint when the genre tree arrived; every retry used to reload the catalogue.
      if(medTree.length!==before&&(source==='all'||source==='mediatheken')) refresh();
      if((data.loading||!medTree.length) && attempt<20) setTimeout(()=>loadTree(attempt+1),3000);
    }).catch(()=>{if(attempt<20)setTimeout(()=>loadTree(attempt+1),5000);});
  }
  loadTree();
  // 0.6.250: Filmreihe → fehlenden Teil im Gesamtkatalog suchen
  window.AtlasUnifiedCatalog={activate,refresh,source:()=>source,kind:()=>kind,search:q=>{window.atlasShowView?.('discover');showParts(String(q||''),'title');$('atlas-cross-query')?.scrollIntoView({block:'center'});}};
  // Shared tile for the platform tabs (web/portal_panel.js, web/netzkino.js) and the preview.
  window.AtlasCards={card:makeCard,shell:shellCard,icon:shellIcon,portalRow:plRow,netzkinoRow:nkRow,mediathekRow:medRow,rowOf,open:openItem};   // 0.6.8: open/rowOf for web/watch_mode.js
  // Start view from Verwaltung → Darstellung (default: all platforms, films).
  const start=prefs=>{
    if (TYPES.includes(prefs?.start_kind)) kind=prefs.start_kind;
    if (prefs?.start_source==='abos') {kind='abos';activate('youtube');return;}   // 0.6.27-Einstellung: jetzt YouTube → Abos
    activate(VALID_SOURCES.includes(prefs?.start_source)?prefs.start_source:'all');
  };
  if (window.AtlasDisplay?.ready) {
    window.AtlasDisplay.ready.then(start,()=>start({}));
    window.AtlasDisplay.onChange((now,before)=>{ if ((now.merge_duplicates!==before.merge_duplicates && source==='all') || now.abo_rtlplus!==before.abo_rtlplus || now.abo_crunchyroll!==before.abo_crunchyroll) refresh(); });
  } else start({});
})();
