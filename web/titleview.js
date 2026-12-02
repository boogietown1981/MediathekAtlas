// playMedia(item[,list]) comes from web/player.js; list = following episodes for "Nächste Folge".
// Title pages for series and films, laid out like a media server: backdrop, poster, overview,
// facts, cast, then seasons with episodes (series) or versions (films). Uses helpers of app.js.
'use strict';
let titleState=null,titleScroll=0,titleSequence=0;
const SEASON_ALL='all';
function canPlay(){return typeof playMedia==='function';}
function epCode(m){return Number.isInteger(m.season)&&Number.isInteger(m.episode)?'S'+String(m.season).padStart(2,'0')+'E'+String(m.episode).padStart(2,'0'):Number.isInteger(m.episode)?'Folge '+m.episode:'';}
function minutes(sec){return sec?Math.round(sec/60)+' Min.':'';}
function seasonLabel(s){return s===null||s===undefined?'Ohne Staffelangabe':s===0?'Specials':'Staffel '+s;}
// 0.5.60 (Björn, 12.11.2026): no verification wording on title pages. A recognised work only names
// where its data comes from ("IMDb", never the internal "IMDb Offline"); an open one says what is pending.
function providerLabel(p){return p==='IMDb Offline'?'IMDb':(p||'');}
function matchInfo(state,provider,ref){if(['matched','manual','identified'].includes(state))return ['Datenquelle',provider?providerLabel(provider)+(ref?' · '+ref:''):''];return ['Zuordnung',stateLabel(state).replace(/^[^A-Za-zÄÖÜ]+/,'')];}
function stateLabel(state){return ({identified:'◐ Werk erkannt · Folge offen',matched:'✓ Zugeordnet',manual:'✓ Manuell geprüft',review:'◌ Zuordnung prüfen',pending:'◌ Vorgemerkt',retry:'◌ Wird wiederholt',format:'◇ Sendungsbeitrag'})[state]||'◌ Offen';}
function playButton(item,label,primary,list){const b=el('button','▶ '+(label||'Abspielen'),(primary?'primary ':'')+'play-button');b.title='Im Browser abspielen';b.onclick=e=>{e.stopPropagation();list?playMedia(item,list):playMedia(item);};return b;}
function artImage(url,alt,cls){if(!safeArt(url))return null;const img=el('img',undefined,cls);img.src=(window.atlasArtUrl||(u=>u))(url);img.alt=alt||'';img.loading='lazy';img.decoding='async';img.onerror=()=>img.remove();return img;}

let titleReturn='discover';
// Title pages open from the catalogue or from a platform tab (0.5.42) and return there.
function showTitleView(){if($('title-view').hidden){titleReturn=(typeof window.atlasCurrentView==='function'&&window.atlasCurrentView())||($('portals')&&!$('portals').hidden?'portals':'discover');titleScroll=window.scrollY;}for(const v of ['watch','discover','portals','livetv','queue','review','status','admin','display','subscriptions','logs','settings'])if($(v))$(v).hidden=true;$('title-view').hidden=false;document.body.classList.add('title-open');window.scrollTo(0,0);}
function closeTitleView(fromHistory){if($('title-view').hidden)return;$('title-view').hidden=true;$('title-view').replaceChildren();titleState=null;document.body.classList.remove('title-open');($(titleReturn)||$('discover')).hidden=false;window.scrollTo(0,titleScroll);if(!fromHistory&&history.state&&history.state.atlasTitle)history.back();}
window.addEventListener('popstate',()=>{if(!$('title-view').hidden)closeTitleView(true);});
function pushTitle(){if(!(history.state&&history.state.atlasTitle))history.pushState({atlasTitle:1},'');}
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('title-view').hidden&&!document.querySelector('dialog[open]'))closeTitleView();});

// Entry point from catalogue cards: series (or one of its episodes) open the series page, everything else the film page.
function openTitle(item){if(item.series_parent||(item.metadata?.kind==='series'&&item.show_key))return openShow(item.show_key,item.series_parent?null:item.work_id);return openMovie(item);}

// image: optional loader for portal artwork (Netzkino/Pluto/JustWatch hosts, 0.5.42).
// 0.5.80 (Björn): cast photos from TMDB, loaded after the page is shown; initials stay where none is known.
// 0.6.55: Regie joins the row, photos come from the local store (/api/cast-photo, works offline after the
// first view, the browser never contacts TMDB), and the section says why faces are missing.
function castContext(m){return m?{kind:m.kind,title:m.title,year:m.year,provider:m.provider,reference_id:m.reference_id,imdb_id:m.imdb_id}:null;}
function castToken(){return typeof token==='string'?token:document.querySelector('meta[name=atlas-token]')?.content||'';}
function castPhotoUrl(file){return '/api/cast-photo?'+new URLSearchParams({p:file,token:castToken()});}
function castPeople(cast,crew){
 const out=[],seen=new Map(),fold=n=>String(n||'').toLocaleLowerCase('de').replace(/\s+/g,' ').trim();
 for(const name of (crew||[]).slice(0,4)){const n=typeof name==='string'?name:name?.name;if(!n||seen.has(fold(n)))continue;const p={name:n,role:'Regie',imdb_id:name?.imdb_id||'',crew:true};seen.set(fold(n),p);out.push(p);}
 for(const p of cast||[]){if(!p?.name)continue;const known=seen.get(fold(p.name));if(known){if(p.role&&known.crew)known.role='Regie · '+p.role;if(p.imdb_id&&!known.imdb_id)known.imdb_id=p.imdb_id;continue;}const q={name:p.name,role:p.role||'',imdb_id:p.imdb_id||''};seen.set(fold(p.name),q);out.push(q);}
 return out.slice(0,24);
}
function castNote(sec,text,settingsLink){sec.querySelector('.tv-cast-note')?.remove();const note=el('p',text,'muted tv-cast-note');if(settingsLink){const b=el('button','Einstellungen öffnen','tv-more');b.onclick=()=>{closeTitleView();document.querySelector('[data-view="settings"]')?.click();};note.append(' ',b);}sec.append(note);}
// 0.6.57: one card builder for the given people and for further people from TMDB ("Alle anzeigen", pages without own cast).
const CAST_VISIBLE=14;
// 0.6.251 (Björn 1.12.2026: „die Liste zum Scrollen ist nicht so schön … aufteilen zwischen Crew und Schauspielern“):
// Rollen deutsch, Crew (Regie, Drehbuch, Produktion …) und Besetzung getrennt, umbrechend statt waagerecht zu scrollen
const CREW_ROLES={'director':'Regie','co-director':'Co-Regie','producer':'Produktion','executive producer':'Ausführende Produktion','co-producer':'Co-Produktion',
 'associate producer':'Produktion','line producer':'Produktion','writer':'Drehbuch','screenplay':'Drehbuch','story':'Idee','novel':'Romanvorlage','characters':'Figuren',
 'original music composer':'Musik','composer':'Musik','music':'Musik','editor':'Schnitt','director of photography':'Kamera','cinematography':'Kamera',
 'casting':'Casting','production design':'Szenenbild','costume design':'Kostüm','creator':'Idee','regie':'Regie','drehbuch':'Drehbuch','produzent':'Produktion','produktion':'Produktion'};
function crewRole(role){const parts=String(role||'').split(/\s*[·,\/]\s*/).filter(Boolean);if(!parts.length)return '';
 const de=parts.map(x=>CREW_ROLES[x.trim().toLowerCase()]);return de.every(Boolean)?[...new Set(de)].join(' · '):'';}
function roleText(role){return String(role||'').replace(/\s*\(voice\)/gi,' (Stimme)').replace(/\s*\(uncredited\)/gi,' (ungenannt)').replace(/\s*\(archive footage\)/gi,' (Archivaufnahmen)');}
function isCrew(p){return p.crew===true||!!crewRole(p.role);}
function castCard(p){const c=el('div',undefined,'tv-person'),ini=(p.name||'?').split(/\s+/).map(x=>x[0]).slice(0,2).join('');c.dataset.name=p.name||'';c.dataset.initials=ini;
 if(isCrew(p)){c.dataset.crew='1';p={...p,role:roleText(crewRole(p.role)||p.role)};}else p={...p,role:roleText(p.role)};
 // 0.6.219: Klick öffnet die Personenseite (openPerson)
 if(/^nm\d+$/.test(p.imdb_id||''))c.dataset.nm=p.imdb_id;c.tabIndex=0;c.setAttribute('role','button');c.title=(p.name||'')+' – Personenseite öffnen';
 const img=p.file?el('img',undefined,'tv-avatar tv-photo'):null;
 if(img){img.alt=p.name;img.loading='lazy';img.decoding='async';img.src=castPhotoUrl(p.file);img.onerror=()=>img.replaceWith(el('span',ini,'tv-avatar'));}
 c.append(img||el('span',ini,'tv-avatar'),el('strong',p.name),p.role?el('small',p.role):'');return c;}
// 0.6.261 (Björn 1.12.: „Billy Kuckuck“ – Regie stand nur unter „Crew“, nicht in den Kopfdaten wie auf der lokalen Filmseite):
// fehlen die Zeilen Regie/Drehbuch, kommen sie aus den nachgeladenen Crew-Karten
function crewInfo(sec){const host=sec.closest('#title-view')||document,dl0=host.querySelector('.tv-hero .tv-info'),text=host.querySelector('.tv-herotext');if(!text)return;
 const have=new Set([...(dl0?.querySelectorAll('dt')||[])].map(d=>d.textContent));let dl=dl0;
 for(const role of ['Regie','Drehbuch']){if(have.has(role))continue;
  const names=[...sec.querySelectorAll('.tv-person[data-crew="1"]')].filter(c=>String(c.querySelector('small')?.textContent||'').split(' · ').includes(role)).map(c=>c.dataset.name).filter(Boolean);
  if(!names.length)continue;if(!dl){dl=el('dl',undefined,'tv-info');text.append(dl);}
  const dt=el('dt',role);dt.dataset.fromCrew='1';dl.append(dt,el('dd',[...new Set(names)].join(', ')));}}
function castHeading(sec){crewInfo(sec);const boxes=[...sec.querySelectorAll('.tv-person')],crew=boxes.filter(b=>b.dataset.crew==='1').length;sec.querySelector('h2').textContent=crew?(crew<boxes.length?'Besetzung & Crew':'Crew'):'Besetzung';
 for(const g of sec.querySelectorAll('.tv-cast-group'))g.hidden=!g.querySelector('.tv-person');
 // Untertitel nur, wenn beide Gruppen da sind
 const both=crew&&crew<boxes.length;for(const h of sec.querySelectorAll('.tv-cast-group h3'))h.hidden=!both;}
function castPlace(sec,card){const g=sec.querySelector('.tv-cast-group[data-group="'+(card.dataset.crew==='1'?'crew':'cast')+'"] .tv-cast');(g||sec.querySelector('.tv-cast')).append(card);}
function castGroups(sec,tt){const out={};for(const [key,label] of [['cast','Besetzung'],['crew','Crew']]){const g=el('div',undefined,'tv-cast-group');g.dataset.group=key;
 const row=el('div',undefined,'tv-cast');if(tt)row.dataset.tt=tt;g.append(el('h3',label),row);sec.append(g);out[key]=row;}return out;}
function castMore(sec,row,more){
 sec.querySelector('.tv-cast-more')?.remove();if(!more?.length)return;
 const add=list=>{for(const p of list){const c=castCard(p);if(p.crew)c.dataset.crew='1';castPlace(sec,c);}castHeading(sec);};
 // 0.6.212 (Björn 1.12.: Abschnitt „Regie“ mit einer Person und „Weitere 40 anzeigen“ darüber): sind nur Regie-Karten da,
 // erscheinen die ersten Schauspieler gleich; nur der Rest bleibt hinter dem Knopf
 const before=row.querySelectorAll('.tv-person').length,shown=row.querySelectorAll('.tv-person:not([data-crew="1"])').length;
 if(!shown){add(more.slice(0,CAST_VISIBLE));more=more.slice(CAST_VISIBLE);}
 if(!more.length)return;
 const b=el('button',(before?'Weitere ':'Alle ')+more.length+' anzeigen','tv-more tv-cast-more');b.title='Vollständige Besetzung laut TMDB';
 b.onclick=()=>{b.remove();add(more);};(sec.querySelector('.tv-cast-group[data-group="cast"]')||row).after(b);
}
async function castPhotos(row,cast,context){
 const sec=row.closest('.tv-section-cast');
 if(!context)return;
 if(!latestSettings?.tmdb_set){if(sec&&cast?.length)castNote(sec,'Fotos der Mitwirkenden erscheinen, sobald in den Einstellungen unter „Metadatenanbieter & Schlüssel“ ein TMDB-Zugang hinterlegt ist.',true);return;}
 const seq=titleSequence;let d;
 try{d=await api('cast-photos',{people:(cast||[]).slice(0,24).map(p=>({name:p.name,imdb_id:p.imdb_id||''})),context,more:true});}catch{if(sec&&row.isConnected&&cast?.length)castNote(sec,'Fotos sind gerade nicht abrufbar. Es werden die Namen angezeigt.');return;}
 if(seq!==titleSequence||!row.isConnected)return;
 for(const box of (sec||row).querySelectorAll('.tv-person')){const name=box.dataset.name,file=d.files?.[name],url=d.photos?.[name];
  const src=file?castPhotoUrl(file):(url&&safeArt(url)?url:'');
  if(src){const img=el('img',undefined,'tv-avatar tv-photo');img.alt=name;img.loading='lazy';img.decoding='async';img.src=src;img.onerror=()=>img.replaceWith(el('span',box.dataset.initials,'tv-avatar'));box.querySelector('.tv-avatar')?.replaceWith(img);}
  const role=d.roles?.[name];if(role&&!box.querySelector('small'))box.append(el('small',box.dataset.crew==='1'?(crewRole(role)||role):roleText(role)));}
 const any=()=>!!(sec||row).querySelector('.tv-person');
 if(sec){castMore(sec,row,d.more);crewInfo(sec);if(any())sec.hidden=false;}
 if(sec&&d.error&&!Object.keys(d.photos||{}).length&&any())castNote(sec,'TMDB ist gerade nicht erreichbar. Fotos folgen beim nächsten Öffnen.');
}
// 0.6.219 (Björn 1.12.2026: „mehr Infos zu Schauspielern/Regie nach Vorbild Infuse/Jellyfin“): Personenseite als
// Fenster über der Titelseite – Foto, Lebensdaten, Biografie (TMDB), Titel mit dieser Person hier im Katalog und im
// lokalen Archiv, „Bekannt für“. Personen ohne IMDb-Kennung werden nur innerhalb des geöffneten Titels zugeordnet.
function personTitleRef(ctx){if(!ctx)return '';for(const v of [ctx.imdb_id,ctx.reference_id])if(/^tt\d+$/.test(v||''))return v;return '';}
function personArt(url,alt){
 if(typeof url==='string'&&/^\/api\/kids-image\?lokal=[fse][0-9a-f]{20}$/.test(url)){const img=el('img');img.src=url+'&token='+encodeURIComponent(castToken());img.alt=alt||'';img.loading='lazy';img.decoding='async';img.onerror=()=>img.remove();return img;}
 return artImage(url,alt);}
function personDate(v){const m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(v||'');return m?new Date(+m[1],+m[2]-1,+m[3]).toLocaleDateString('de-DE',{day:'numeric',month:'long',year:'numeric'}):'';}
function personLife(d){
 const born=personDate(d.birthday)||(d.birth_year?String(d.birth_year):''),died=personDate(d.deathday)||(d.death_year?String(d.death_year):'');
 const out=[];if(born)out.push('* '+born+(d.place_of_birth?' in '+d.place_of_birth:''));if(died)out.push('† '+died);
 if(born&&!died&&/^\d{4}/.test(d.birthday||String(d.birth_year||''))){const y=parseInt(d.birthday||d.birth_year,10),age=new Date().getFullYear()-y;if(age>0&&age<120)out.push('etwa '+age+' Jahre');}
 return out.join(' · ');}
function personDialog(){let dlg=$('person-dialog');if(dlg)return dlg;dlg=document.createElement('dialog');dlg.id='person-dialog';dlg.className='person-dialog';dlg.addEventListener('click',e=>{if(e.target===dlg)dlg.close();});document.body.append(dlg);return dlg;}
async function openPersonTitle(t,dlg){
 dlg.close();
 if(t.source==='show')return openShow(t.id);
 if(t.source==='lokal')return window.AtlasPortalTitle?.open('lokal',t.id);
 try{const d=await api('work-item?'+new URLSearchParams({id:t.id}));openMovie(d.item);}catch(e){notice(e.message,'error');}
}
async function openPerson(name,nm,tt){
 const dlg=personDialog(),seq=(dlg._seq=(dlg._seq||0)+1);
 const head=el('div',undefined,'modalhead'),close=el('button','Schließen','tv-more');close.onclick=()=>dlg.close();head.append(el('p','Person','eyebrow'),close);
 dlg.replaceChildren(head,el('h2',name||'Person'),el('p','Wird geladen …','muted'));if(!dlg.open)dlg.showModal();
 let d;try{d=await api('person?'+new URLSearchParams({nm:nm||'',name:name||'',tt:tt||''}));}catch(e){if(seq===dlg._seq)dlg.replaceChildren(head,el('h2',name||'Person'),el('p','Angaben sind gerade nicht abrufbar: '+e.message,'muted'));return;}
 if(seq!==dlg._seq||!dlg.open)return;
 const top=el('div',undefined,'person-top'),ini=(d.name||name||'?').split(/\s+/).map(x=>x[0]).slice(0,2).join('');
 let photo=el('span',ini,'tv-avatar person-photo');
 if(d.photo_file){const img=el('img',undefined,'tv-avatar tv-photo person-photo');img.alt=d.name||name;img.src=castPhotoUrl(d.photo_file);img.onerror=()=>img.replaceWith(el('span',ini,'tv-avatar person-photo'));photo=img;}
 const text=el('div',undefined,'person-text');text.append(el('h2',d.name||name||'Person'));
 if(d.professions?.length)text.append(el('p',d.professions.join(' · '),'person-jobs'));
 const life=personLife(d);if(life)text.append(el('p',life,'muted'));
 if(d.biography){const bio=el('p',d.biography,'person-bio'+(d.biography.length>600?' clamped':''));text.append(bio);
  if(d.biography.length>600){const more=el('button','Mehr anzeigen','tv-more');more.onclick=()=>{const c=bio.classList.toggle('clamped');more.textContent=c?'Mehr anzeigen':'Weniger anzeigen';};text.append(more);}
  text.append(el('p','Biografie: TMDB'+(d.biography_language==='en'?' (auf Deutsch nicht vorhanden, englisch)':''),'muted person-source'));}
 else if(d.imdb_id&&!d.tmdb_configured)text.append(el('p','Biografie und Foto erscheinen, sobald in den Einstellungen ein TMDB-Zugang hinterlegt ist.','muted'));
 if(d.note)text.append(el('p',d.note,'muted'));
 if(d.imdb_id){const a=el('a','Bei IMDb ansehen','tv-more person-imdb');a.href='https://www.imdb.com/name/'+d.imdb_id+'/';a.target='_blank';a.rel='noopener noreferrer';text.append(a);}
 top.append(photo,text);
 const parts=[head,top];
 if(d.imdb_id){
  const sec=el('section',undefined,'person-section');sec.append(el('h3',d.titles?.length?'Hier verfügbar ('+d.titles.length+')':'Hier verfügbar'));
  if(d.titles?.length&&d.index?.pending)sec.append(el('p','Die Titelübersicht wird gerade aktualisiert – neue Titel erscheinen in einigen Minuten.','muted'));
  if(d.titles?.length){const grid=el('div',undefined,'person-titles');
   for(const t of d.titles){const b=el('button',undefined,'person-title');b.type='button';b.title=t.title+(t.year?' ('+t.year+')':'')+' öffnen';
    const art=el('div',undefined,'person-art'),img=personArt(t.poster,'');if(img)art.append(img);else art.append(el('span',t.kind==='series'?'SERIE':'FILM'));
    if(t.source==='lokal')art.append(el('em','Lokal','person-badge'));else if(t.kind==='series')art.append(el('em','Serie','person-badge'));
    b.append(art,el('strong',t.title||'Ohne Titel'),el('small',[t.year,(t.roles||[]).join(' · ')].filter(Boolean).join(' · ')));b.onclick=()=>openPersonTitle(t,dlg);grid.append(b);}
   sec.append(grid);}
  else sec.append(el('p',d.index?.running||d.index?.pending?'Die Titelübersicht wird nach dem Start im Hintergrund aufgebaut (etwa 3 Minuten). Bitte danach erneut öffnen.':d.index?.at?'Keine weiteren Titel mit dieser Person im Katalog oder im lokalen Archiv.':'Die Titelübersicht wird nach dem Start im Hintergrund aufgebaut (IMDb-Archiv nötig).','muted'));
  parts.push(sec);
  const known=(d.known_for||[]).filter(k=>k.title);
  if(known.length){const ks=el('section',undefined,'person-section');ks.append(el('h3','Bekannt für'));const row=el('div',undefined,'person-known');
   for(const k of known){const a=el('a',k.title+(k.year?' ('+k.year+')':''),'tv-chip'+(k.in_catalog?' person-here':''));a.href='https://www.imdb.com/title/'+k.imdb_id+'/';a.target='_blank';a.rel='noopener noreferrer';a.title=k.in_catalog?'Auch hier verfügbar (siehe oben) · bei IMDb ansehen':'Bei IMDb ansehen';row.append(a);}
   ks.append(row);parts.push(ks);}
 }
 dlg.replaceChildren(...parts);
}
document.addEventListener('click',e=>{const box=e.target.closest?.('.tv-cast .tv-person');if(!box||e.target.closest('button'))return;openPerson(box.dataset.name,box.dataset.nm||'',box.closest('.tv-cast')?.dataset.tt||'');});
document.addEventListener('keydown',e=>{if(e.key!=='Enter'&&e.key!==' ')return;const box=e.target.closest?.('.tv-cast .tv-person');if(!box||e.target!==box)return;e.preventDefault();box.click();});
function hero({meta,type,facts,overview,overviewHint,poster,actions,info,cast,crew,image,castRef,onPoster,posterTitle}){
 const art=image||artImage;
 const wrap=el('div',undefined,'tv-hero'),back=el('div',undefined,'tv-backdrop'),bg=art(meta.fanart||meta.poster,'');
 if(bg){if(!meta.fanart)back.classList.add('blurred');back.append(bg);}wrap.append(back);
 const top=el('div',undefined,'tv-topbar'),close=el('button',titleReturn==='portals'?'← Zurück zur Plattform':titleReturn==='discover'?'← Zurück zum Dashboard':'← Zurück','tv-back');close.onclick=()=>closeTitleView();top.append(close);wrap.append(top);
 const body=el('div',undefined,'tv-herobody'),cover=el('div',undefined,'tv-poster'),img=art(poster||meta.poster,'Poster: '+(meta.title||''));
 if(img)cover.append(img);else cover.append(el('span',/^Serie\b/.test(type)?'SERIE':/^Live/.test(type)?'LIVE':/^Folge/.test(type)?'FOLGE':'FILM'));
 // 0.6.212 (Björn 1.12.2026: „mit einem Klick … auf das Bild“ den Film starten): das Cover spielt ab wie „▶ Abspielen“
 if(typeof onPoster==='function'){cover.classList.add('playable');cover.style.position='relative';const b=el('button','▶','tv-tileplay route-local tv-posterplay');b.type='button';b.title=posterTitle||'Abspielen';b.setAttribute('aria-label',b.title+(meta.title?': '+meta.title:''));b.onclick=ev=>{ev.stopPropagation();onPoster();};cover.append(b);cover.title=b.title;cover.addEventListener('click',()=>onPoster());}
 const text=el('div',undefined,'tv-herotext');const h1=el('h1',undefined,'tv-title'),logo=meta.logo?artImage(meta.logo,meta.title||'Ohne Titel','tv-logo'):null;
 // Fanart.tv logo (0.5.56) replaces the plain title; the title stays as alt text and tooltip.
 if(logo){logo.onerror=()=>{logo.remove();h1.textContent=meta.title||'Ohne Titel';};logo.title=meta.title||'';h1.append(logo);}else h1.textContent=meta.title||'Ohne Titel';
 text.append(el('p',type,'eyebrow'),h1);
 const line=el('div',undefined,'tv-facts');for(const f of facts.filter(Boolean)){line.append(typeof f==='string'?el('span',f):f);}text.append(line);
 const buttons=el('div',undefined,'tv-actions');buttons.append(...actions.filter(Boolean));text.append(buttons);
 const plot=el('p',overview||overviewHint,'tv-overview'+(overview?'':' muted'));text.append(plot);
 if(overview&&overview.length>420){plot.classList.add('clamped');const more=el('button','Mehr anzeigen','tv-more');more.onclick=()=>{const open=plot.classList.toggle('clamped');more.textContent=open?'Mehr anzeigen':'Weniger anzeigen';};text.append(more);}
 const dl=el('dl',undefined,'tv-info');for(const [k,v] of info){if(!v)continue;const dd=el('dd');if(v instanceof Node)dd.append(v);else dd.textContent=v;dl.append(el('dt',k),dd);}if(dl.childElementCount)text.append(dl);
 body.append(cover,text);wrap.append(body);
 const out=[wrap];
 const people=castPeople(cast,crew),ctx=castRef===undefined?castContext(meta):castRef;
 // 0.6.57: a page without own cast (Plex, series without credits) gets a hidden section that TMDB may fill.
 if(people.length||(ctx&&latestSettings?.tmdb_set)){const sec=el('section',undefined,'tv-section tv-section-cast');sec.append(el('h2','Besetzung'));const tt=personTitleRef(ctx);const rows=castGroups(sec,tt);for(const p of people){const c=castCard(p);if(p.crew)c.dataset.crew='1';castPlace(sec,c);}castHeading(sec);sec.hidden=!people.length;out.push(sec);castPhotos(rows.cast,people,ctx);}
 return out;
}
// 0.6.259: Symbol + Wert (web/rating_icons.js, selbst gezeichnet); Quellen ohne Symbol wie bisher als ★/Kürzel
function iconBadge(r,extra){return window.AtlasRatingIcons?.badge(r,extra)||null;}
function ratingFact(m){const r=Number(m.rating);if(m.rating==null||m.rating===''||!Number.isFinite(r)||r<=0)return null;const value=r.toLocaleString('de-DE',{maximumFractionDigits:1});
 const b=iconBadge({source:ratingSource(m),value,score:Math.round(r*10),votes:m.votes!=null?Number(m.votes):0});if(b){b.classList.add('tv-rating');return b;}
 const s=el('span','★ '+value,'tv-rating');s.title=ratingSource(m)+(m.votes!=null?' · '+countLabel(Number(m.votes))+' Stimmen':'');return s;}
function extraRatings(m){return (m.ratings||[]).filter(r=>r.source&&r.value).map(r=>{const name=r.source.replace('Internet Movie Database','IMDb');const b=iconBadge({source:name,value:r.value},'via OMDb');if(b)return b;
 const s=el('span',name.replace('Rotten Tomatoes','RT')+' '+r.value,'tv-chip tv-score');s.dataset.ratingSource=name;s.title=name+' · via OMDb';return s;});}
// 0.6.250 (Björn 1.12.2026: „Bewertungen von Rotten Tomatoes etc.“, Vorbild Infuse): Bewertungen mehrerer Quellen als Kürzel
// mit Wert (keine fremden Logos; seit 0.6.259 eigene Symbole); Rotten Tomatoes/Metacritic lädt die Seite aus Wikidata nach (/api/title-ratings)
function scoreChips(list){return (list||[]).filter(r=>r&&r.source&&r.value).map(r=>{const main=r.source==='IMDb'||r.source==='TMDB';
 const b=iconBadge(r);if(b){if(main)b.classList.add('tv-rating');return b;}
 const s=el('span',(main?'★ ':'')+(main?r.value+' '+r.short:r.short+' '+r.value),main?'tv-rating':'tv-chip tv-score');s.dataset.ratingSource=r.source;
 s.title=r.source+(r.votes?' · '+Number(r.votes).toLocaleString('de-DE')+' Stimmen':'')+(r.origin?' · Quelle: '+r.origin:'');return s;});}
async function loadRatings(host,imdb,current){
 if(!/^tt\d{5,10}$/.test(imdb||''))return;let d;try{d=await api('title-ratings?'+new URLSearchParams({imdb}));}catch{return;}
 if(current&&!current())return;const line=host.querySelector('.tv-facts');if(!line)return;
 const have=new Set([...line.querySelectorAll('[data-rating-source]')].map(n=>n.dataset.ratingSource));
 for(const chip of scoreChips(d.ratings)){if(!have.has(chip.dataset.ratingSource))line.append(chip);}}
window.atlasScoreChips=scoreChips;window.atlasLoadRatings=loadRatings;
function creditInfo(credits){return [['Regie',(credits.directors||[]).join(', ')],['Drehbuch',(credits.writers||[]).join(', ')]];}
// 0.6.262 (Björn 1.12.: „Rückfall auf Wiki … gibt es direkt bei ARD“): Filmreihe, Zielgruppe des Senders und der deutsche
// Wikipedia-Artikel als Beleg (genre_sources.py); nur, was eine Quelle wirklich nennt
function sourceInfo(m){const rows=[['Filmreihe',m.film_series||''],['Zielgruppe',m.sender_audience||'']];
 // 0.6.265: Folgenangabe und Reihenseite von fernsehserien.de (Björn 1.12.: freigegeben, rein privat)
 const fe=m.fs_episode;if(fe&&fe.title)rows.push(['Folge laut fernsehserien.de',[fe.season!=null?'Staffel '+fe.season:'',fe.episode!=null?'Folge '+fe.episode:'',fe.title,fe.date].filter(Boolean).join(' · ')]);
 if(/^\/[a-z0-9-]+$/.test(m.fs_path||'')){const a=el('a','Reihe öffnen');a.href='https://www.fernsehserien.de'+m.fs_path;a.target='_blank';a.rel='noopener noreferrer';rows.push(['fernsehserien.de',a]);}
 if(/^https:\/\/de\.wikipedia\.org\//.test(m.wikipedia_de||'')){const a=el('a','Artikel öffnen');a.href=m.wikipedia_de;a.target='_blank';a.rel='noopener noreferrer';rows.push(['Wikipedia',a]);}
 if(['Wikidata (nachgetragen)','ARD (Kinderinhalt)','fernsehserien.de','IMDb Offline (Reihe)','Reihe (einhellig, nachgetragen)'].includes(m.genre_source))rows.push(['Genre-Quelle',m.genre_source.replace(' (nachgetragen)','')]);
 return rows;}

async function openShow(show,focusWork){
 if(!show)return;const seq=++titleSequence;showTitleView();pushTitle();const host=$('title-view');host.replaceChildren(el('p','Serie wird geladen …','muted tv-loading'));
 // Opening a series page never queues hundreds of automatic rechecks.
 let d;try{d=await api('show?'+new URLSearchParams({show,archive:filters.archive?'1':'0'}));}catch(e){if(seq===titleSequence){host.replaceChildren(el('p','Serie konnte nicht geladen werden: '+e.message,'empty'));const b=el('button','← Zurück zum Katalog');b.onclick=()=>closeTitleView();host.append(b);}return;}
 if(seq!==titleSequence)return;
 const s=d.show;if(noGenre(s)||d.episodes.some(e=>noGenre(e.metadata)))api('genre-interest',{show:s.show_key}).catch(()=>{});if((!s.show_description||!s.fanart)&&d.work_ids.length)api('artwork-priority',{ids:d.work_ids.slice(0,3)}).catch(()=>{});
 const focus=focusWork&&d.episodes.find(e=>e.work_id===focusWork);
 const seasons=s.seasons.map(x=>x.season);let current=focus?focus.metadata.season??null:seasons.find(x=>x!==0&&x!==null)??seasons[0];if(seasons.length>1&&d.episodes.length<=24&&!focus)current=SEASON_ALL;
 titleState={kind:'series',show,data:d,season:current,focus:focusWork};renderShow();
}
// 0.6.271 (Björn 2.12.: Billy Kuckuck ohne Genre): sofort nachschlagen statt tagelang auf die Warteschlange zu warten;
// Ergebnis ehrlich anzeigen („keine Quelle nennt ein Genre“), gleiche Annahmeregeln wie die automatischen Läufe
function noGenre(m){return !((m&&m.genres)||[]).length;}
function genreNowButton(target,after){const b=el('button','🔎 Genre jetzt nachschlagen','genre-now');
 b.title=target.show?'IMDb-Archiv, Wikidata und fernsehserien.de jetzt für alle Folgen dieser Reihe ohne Genre fragen':'IMDb-Archiv, Wikidata und fernsehserien.de jetzt für diesen Titel fragen';
 b.onclick=e=>busy(e.currentTarget,async()=>{const r=await api('genre-now',target);notice(r.text||'Fertig.',r.outcome==='error'?'error':'info');if((r.outcome==='all'||r.outcome==='some')&&after)after(r);});return b;}
function nextEpisode(eps){return eps.find(e=>e.available&&!e.downloaded)||eps.find(e=>e.available)||eps[0];}
function renderShow(){
 const {data:d}=titleState,s=d.show,host=$('title-view'),credits=s.show_credits||{};
 const eps=d.episodes,next=nextEpisode(eps),actions=[];
 if(next&&canPlay())actions.push(playButton(next,(epCode(next.metadata)?epCode(next.metadata)+' ':'')+'abspielen',true,eps.filter(e=>e.available)));
 const dl=el('button','↓ Folgen auswählen & herunterladen',canPlay()?'':'primary');dl.onclick=()=>openSeries(s.show_key);actions.push(dl);
 const sync=el('button','↻ Metadaten abgleichen');sync.title='Diese Serie bevorzugt mit TMDB, TVDB, IMDb und den Mediatheken abgleichen';sync.onclick=e=>busy(e.target,async()=>{await api('metadata-priority',{show:s.show_key});if(d.work_ids.length)await api('artwork-priority',{ids:d.work_ids.slice(0,3)});notice('Abgleich vorgemerkt. Die Seite zeigt neue Daten beim nächsten Öffnen.');});actions.push(sync);
 if(noGenre(s)||eps.some(e=>noGenre(e.metadata)))actions.push(genreNowButton({show:s.show_key},()=>openShow(s.show_key,titleState&&titleState.focus)));
 const years=s.year?String(s.year):'';const nSeasons=s.seasons.filter(x=>x.season!==null).length;
 const facts=[years,ratingFact(s),...extraRatings(s),nSeasons?nSeasons+(nSeasons===1?' Staffel':' Staffeln'):'',s.episode_count+(s.episode_count===1?' Folge':' Folgen')+' verfügbar',s.downloaded?s.downloaded+' heruntergeladen (Dateipfade ggf. prüfen)':'',(s.genres||[]).slice(0,3).join(' · '),AtlasLanguages.chip(s.languages)];
 const hint=s.state==='format'?'Sendung mit einzelnen Beiträgen. Sendungsbeiträge werden nicht mit Filmdatenbanken abgeglichen.':!latestSettings.tmdb_set&&!latestSettings.tvdb_set?'Noch keine Serienbeschreibung. Mit einem TMDB- oder TVDB-Zugang in den Einstellungen werden Beschreibung und Hintergrundbild ergänzt.':'Serienbeschreibung wird beim nächsten Abgleich ergänzt.';
 const info=[['Genres',(s.genres||[]).join(', ')],['Sender',s.channels.join(', ')],['Netzwerk',(s.networks||[]).join(', ')],['Studios',(s.studios||[]).join(', ')],...creditInfo(credits),...sourceInfo(s),...AtlasLanguages.rows(s.languages),matchInfo(s.state,s.provider,s.reference_id)];
 host.replaceChildren(...hero({meta:s,type:'Serie',facts,overview:s.show_description,overviewHint:hint,actions,info,cast:credits.cast,crew:credits.directors,castRef:{...castContext(s),kind:'series'}}));
 const sec=el('section',undefined,'tv-section');const head=el('div',undefined,'tv-sectionhead');head.append(el('h2','Staffeln & Folgen'));
 const tabs=el('div',undefined,'tv-tabs');tabs.setAttribute('role','tablist');
 const options=s.seasons.length>1?[{season:SEASON_ALL,episodes:eps.length},...s.seasons]:s.seasons;
 for(const x of options){const t=el('button',(x.season===SEASON_ALL?'Alle':seasonLabel(x.season))+' · '+x.episodes,'tv-tab'+(x.season===titleState.season?' active':''));t.setAttribute('role','tab');t.setAttribute('aria-selected',String(x.season===titleState.season));t.onclick=()=>{titleState.season=x.season;titleState.focus=null;renderShow();};tabs.append(t);}
 const list=el('div',undefined,'tv-episodes');head.append(tabs,episodeViewSwitch(list));sec.append(head);
 if(s.truncated)sec.append(el('p','Sehr viele Folgen: angezeigt werden die ersten 1.000.','muted'));
 let shown=0;
 for(const e of eps){const season=e.metadata.season??null;if(titleState.season!==SEASON_ALL&&season!==titleState.season)continue;list.append(episodeRow(e,s));shown++;}
 if(!shown)list.append(el('p','Keine Folgen in dieser Auswahl.','empty'));sec.append(list);host.append(sec);
 if(titleState.focus){const row=host.querySelector('[data-work="'+CSS.escape(titleState.focus)+'"]');if(row){row.classList.add('focused');row.scrollIntoView({block:'center'});}}
}
function episodeRow(e,s){
 const m=e.metadata,r=e.source,eps=titleState.data.episodes;
 const meta=[minutes(r.duration),r.channel,e.best?.quality?e.best.quality+(e.best.height_hint?' '+e.best.height_hint+'p':''):'',e.special||'',r.timestamp?new Date(r.timestamp*1000).toLocaleDateString('de-DE'):''].filter(Boolean).join(' · ');
 const status=el('p',meshDownloadLabel(e.mesh_download)+(e.downloaded&&!e.mesh_download?(e.file_state==='missing'?'⚠ Lokale Datei verschoben · ':'✓ Heruntergeladen · '):'')+stateLabel(e.state)+(e.available?'':' · nicht mehr gelistet'),'badge');
 const desc=m.description||r.description||'';
 const actions=el('div',undefined,'tv-epactions'),load=el('button',e.available?'↓ Prüfen & laden':'Metadaten ansehen');load.onclick=()=>edit(e);actions.append(load);
 if((e.offer_count||1)>1)actions.append(versionsDetails(e));
 const files=el('details',undefined,'file-details');files.append(el('summary','Dateien & Qualität'),sourceLinks(e.links));actions.append(files);
 const route=episodeRoute(e),label=(s.title||m.title||'')+(epCode(m)?' · '+epCode(m):'');
 const play=route==='provider'?{href:e.source.url_website,provider:r.channel||'dem Sender',label}:route?{label,onPlay:()=>playMedia(e,eps.filter(x=>['local','player'].includes(episodeRoute(x))))}:null;
 return episodeTile({image:artImage(m.still||s.fanart||m.poster||s.poster,''),code:epCode(m)||'Folge',title:(Number.isInteger(m.episode)?m.episode+'. ':'')+(m.episode_title||r.title),
  meta,status,desc:desc&&desc!==s.show_description?desc:'',actions,route,play,watch:watchState(e.work_id||e.id,r.duration),work:e.work_id});
}
// 0.6.59 (Björn, 20.11.2026): episodes as tiles side by side, with a play button right on the picture that takes
// the best way: a local file (download / offline copy) first, then the built-in player, otherwise the provider's
// page (direct link with the autostart mark of the Chrome extension, see direct_start.js). Catalogue series
// (titleview.js) and platform series (portal_title.js) share these helpers; "Liste" keeps the former rows.
const EP_ROUTES={local:{chip:'Lokal',icon:'▶',title:'Lokale Datei abspielen'},player:{chip:'Player',icon:'▶',title:'Im eingebauten Player abspielen'},provider:{chip:'Anbieter',icon:'↗',title:'Beim Anbieter abspielen (neuer Tab)'}};
function episodeRoute(e){
 const player=canPlay();
 if(player&&e.downloaded&&e.file_state!=='missing')return 'local';
 if(player&&e.available&&(typeof playable!=='function'||playable(e)))return 'player';
 if(/^https:\/\/[^\s<>'"]+$/i.test(e.source?.url_website||''))return 'provider';
 return '';
}
// Resume state of the player (player.js stores {pos} or {done} under atlas-play:<key>).
function watchState(key,duration){if(!key)return null;let v=null;try{v=JSON.parse(localStorage.getItem('atlas-play:'+key)||'null');}catch{}if(!v)return null;
 if(v.done)return {done:true};const d=Number(duration)||0;return v.pos>0&&d?{frac:Math.min(1,v.pos/d)}:null;}
function tilePlay(route,play){
 const r=EP_ROUTES[route];if(!r||!play)return null;
 const text=route==='provider'?'Bei '+(play.provider||'dem Anbieter')+' abspielen (neuer Tab)':r.title;
 let b;
 if(route==='provider'){b=el('a',r.icon,'tv-tileplay route-provider');b.href=play.href;b.target='_blank';b.rel='noopener noreferrer';}
 else{b=el('button',r.icon,'tv-tileplay route-'+route);b.type='button';b.onclick=ev=>{ev.stopPropagation();play.onPlay();};}
 b.title=text;b.setAttribute('aria-label',text+(play.label?': '+play.label:''));b.dataset.route=route;return b;
}
function tileRoute(thumb,route,play){
 thumb.querySelector('.tv-tileplay')?.remove();thumb.querySelector('.tv-route')?.remove();
 const b=tilePlay(route,play);thumb.classList.toggle('playable',!!b);if(!b)return;
 const chip=el('span',EP_ROUTES[route].chip,'tv-route route-'+route);chip.title=b.title;thumb.append(chip,b);
}
function episodeTile({image,code,title,meta,status,desc,actions,route,play,watch,work}){
 const row=el('article',undefined,'tv-episode');if(work)row.dataset.work=work;
 const thumb=el('div',undefined,'tv-thumb');if(image)thumb.append(image);thumb.append(el('span',code,'tv-code'));
 if(watch?.done){const seen=el('span','✓ Gesehen','tv-seen');thumb.append(seen);}
 else if(watch?.frac){const bar=el('span',undefined,'tv-progress'),fill=el('i');fill.style.width=Math.round(watch.frac*100)+'%';bar.append(fill);bar.title='Angesehen bis '+Math.round(watch.frac*100)+' %';thumb.append(bar);}
 tileRoute(thumb,route,play);
 // The whole picture plays (or opens the provider), like the button on it.
 thumb.addEventListener('click',ev=>{const b=thumb.querySelector('.tv-tileplay');if(b&&ev.target!==b)b.click();});
 row.append(thumb);
 const body=el('div',undefined,'tv-epbody');body.append(el('h3',title));if(meta)body.append(el('p',meta,'tv-epmeta'));if(status)body.append(status);
 if(desc)body.append(el('p',desc,'tv-epdesc'));if(actions)body.append(actions);row.append(body);return row;
}
// Tiles (default) or the former list, remembered on this device.
function episodeView(){try{return localStorage.getItem('atlas-episode-view')==='list'?'list':'grid';}catch{return 'grid';}}
function episodeViewSwitch(list){
 const box=el('div',undefined,'tv-viewswitch');box.setAttribute('role','group');box.setAttribute('aria-label','Darstellung der Folgen');
 const apply=v=>{list.classList.toggle('tv-grid',v==='grid');list.classList.toggle('tv-list',v==='list');for(const b of box.children)b.setAttribute('aria-pressed',String(b.dataset.view===v));};
 for(const [v,t,h] of [['grid','▦ Kacheln','Folgen als Kacheln nebeneinander'],['list','☰ Liste','Folgen untereinander mit Beschreibung']]){const b=el('button',t,'tv-tab');b.type='button';b.dataset.view=v;b.title=h;b.onclick=()=>{try{localStorage.setItem('atlas-episode-view',v);}catch{}apply(v);};box.append(b);}
 apply(episodeView());return box;
}
// Further versions (other channels, Audiodeskription, Gebärdensprache) load on demand.
function versionsDetails(item,onPick){
 const box=el('details',undefined,'alternatives tv-versions');box.append(el('summary','Weitere Fassungen ('+(item.offer_count||1)+')'));
 box.ontoggle=async()=>{if(!box.open||box.dataset.loaded||box.dataset.loading)return;box.dataset.loading='1';try{const d=await api('alternatives?work_id='+encodeURIComponent(item.work_id));for(const a of d.items){box.append(versionRow(a,onPick));}box.dataset.loaded='1';}catch(e){box.append(el('p',e.message,'muted'));}finally{delete box.dataset.loading;}};
 return box;
}
function versionLabel(a){const best=(a.links||[])[0];return [(a.source.channel||'Quelle'),a.special||'Regulär',best?best.quality+(best.height_hint?' '+best.height_hint+'p':''):'',a.available?'':'nicht mehr gelistet'].filter(Boolean).join(' · ');}
function versionRow(a,onPick){
 const box=el('div',undefined,'alternative tv-version');box.append(el('strong',versionLabel(a)+(a.same_media_count>1?' · '+a.same_media_count+' identische Katalogeinträge gebündelt':'')));
 if(a.source.duration)box.append(el('small',minutes(a.source.duration)));
 const actions=el('div',undefined,'tv-epactions');
 if(canPlay()&&a.available)actions.append(playButton(a,'Abspielen',false));
 const load=el('button','↓ Diese Fassung prüfen & laden');load.onclick=()=>edit(a);actions.append(load);
 if(onPick){const pick=el('button','Als Hauptfassung wählen');pick.onclick=()=>onPick(a);actions.append(pick);}else if(titleState?.kind==='movie'&&titleState.selected?.id===a.id){box.classList.add('selected');box.querySelector('strong').append(el('span',' · Gewählt','tv-selected'));}
 box.append(actions,sourceLinks(a.links));return box;
}

async function openMovie(item){
 const seq=++titleSequence;showTitleView();pushTitle();titleState={kind:'movie',item,selected:item,versions:null};renderMovie();
 if((item.offer_count||1)>1){try{const d=await api('alternatives?work_id='+encodeURIComponent(item.work_id));if(seq!==titleSequence||!titleState)return;titleState.versions=d.items;titleState.selected=d.items.find(a=>a.offer_ids?.includes(item.id))||d.items[0]||item;renderMovie();}catch(e){notice(e.message,'error');}}
 const m=item.metadata;if(noGenre(m)&&item.work_id)api('genre-interest',{work_id:item.work_id}).catch(()=>{});if(!m.fanart||!m.poster)api('artwork-priority',{ids:[item.work_id]}).catch(()=>{});
}
// 0.6.5: audio/subtitle languages of a title (languages.py: rows with the evidence of each statement)
window.AtlasLanguages={rows(model){return model&&Array.isArray(model.rows)?model.rows.filter(r=>Array.isArray(r)&&r.length===2):[['Tonspuren','unbekannt']];},
 chip(model){return model&&model.short?'🗣 '+model.short:'';}};
function renderMovie(){
 const {item,selected,versions}=titleState,m=item.metadata,r=selected.source||item.source,host=$('title-view');
 const actions=[];if(canPlay()&&selected.available!==false)actions.push(playButton({...item,...selected,metadata:m},'Abspielen',true));
 const load=el('button',selected.available===false?'Metadaten ansehen':'↓ Prüfen & herunterladen',canPlay()?'':'primary');load.onclick=()=>edit({...item,...selected,metadata:m});actions.push(load);
 if(noGenre(m)&&item.work_id)actions.push(genreNowButton({work_id:item.work_id},async()=>{const wid=item.work_id;try{const d=await api('work-item?'+new URLSearchParams({id:wid}));if(titleState&&titleState.kind==='movie'&&titleState.item.work_id===wid){titleState.item={...titleState.item,metadata:d.item.metadata};renderMovie();}}catch(e){notice('Genre nachgetragen – es erscheint beim nächsten Öffnen der Seite.');}}));
 if(versions&&versions.length>1){const label=el('label',undefined,'tv-select');label.append('Fassung ');const sel=el('select');sel.setAttribute('aria-label','Fassung wählen');versions.forEach((a,i)=>{const o=el('option',versionLabel(a));o.value=String(i);if(a.id===selected.id)o.selected=true;sel.append(o);});sel.onchange=()=>{titleState.selected=versions[Number(sel.value)];renderMovie();};label.append(sel);actions.push(label);}
 const facts=[m.year?String(m.year):'',minutes(r.duration),ratingFact(m),...extraRatings(m),(m.genres||[]).slice(0,3).join(' · '),item.downloaded?(item.file_state==='missing'?'⚠ Lokale Datei verschoben':'✓ Heruntergeladen'):'',pickLabel(m,item.state)?pickLabel(m,item.state):'',AtlasLanguages.chip(item.languages)];
 const hint=item.state==='format'?'Beitrag einer Sendung.':(r.description?'':'Noch keine Beschreibung vorhanden.');
 const info=[['Genres',(m.genres||[]).join(', ')],...creditInfo(m),...sourceInfo(m),['Studios',(m.studios||[]).join(', ')],['Sender',r.channel],['Fassung',(selected.special||'Regulär')+(selected.available===false?' · nicht mehr gelistet':'')],...AtlasLanguages.rows(item.languages),matchInfo(item.state,m.provider,m.reference_id)];
 host.replaceChildren(...hero({meta:m,type:'Film',facts,overview:m.description||r.description||'',overviewHint:hint,actions,info,cast:m.cast,crew:m.directors}));
 const ratingSeq=titleSequence;loadRatings(host,m.imdb_id||(/^tt\d+$/.test(m.reference_id||'')?m.reference_id:''),()=>ratingSeq===titleSequence);
 const sec=el('section',undefined,'tv-section tv-section-versions');sec.append(el('h2','Fassungen & Dateien'));
 if(selected.available!==false){const quick=downloadVersions({...item,...selected,metadata:m});if(quick)sec.append(quick);}
 if(versions){const list=el('div',undefined,'tv-versionlist');for(const a of versions)list.append(versionRow(a,a.id===selected.id?null:x=>{titleState.selected=x;renderMovie();window.scrollTo(0,0);}));sec.append(list);}
 else sec.append(sourceLinks(selected.links||item.links),el('p',(item.offer_count||1)>1?'Weitere Fassungen werden geladen …':'Nur eine Fassung im Katalog.','muted'));
 sec.append(el('p','Quelllinks öffnen die Originaldatei. Für saubere Dateinamen, NFO und eingebettete Metadaten den Download über die App starten.','muted'));
 host.append(sec);
}
