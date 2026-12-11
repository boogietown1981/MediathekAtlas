// 0.6.242: Senderbilder (ARD/ZDF) über den eigenen Zwischenspeicher (sender_images.py)
window.atlasArtUrl=url=>{try{const u=new URL(url);return u.protocol==='https:'&&['img.ardmediathek.de','api.ardmediathek.de','www.zdf.de','epg-image.zdf.de','www.zdfheute.de','il.srgssr.ch','api-tvthek.orf.at','api-cdn.arte.tv','www.3sat.de','www.kika.de'].includes(u.hostname)?'/api/sender-image?u='+encodeURIComponent(url)+'&token='+encodeURIComponent(document.querySelector('meta[name=atlas-token]')?.content||''):url;}catch{return url;}};
// 0.5.57: script errors are sent to the local diagnosis, so a view that stays empty can be explained.
(()=>{let sent=0;const report=(message,source,line)=>{if(sent>=5)return;sent+=1;try{fetch('/api/client-error',{method:'POST',headers:{'Content-Type':'application/json','X-Atlas-Token':document.querySelector('meta[name=atlas-token]')?.content||''},body:JSON.stringify({message:String(message||''),source:String(source||'').split('/').pop(),line:String(line||''),view:String(window.atlasCurrentView?.()||'')})}).catch(()=>{});}catch(e){}};
window.atlasReportError=m=>report(m,'','');
// 0.5.72: the first script error is kept, so a message such as "Der Player ist nicht geladen" can name its cause.
window.atlasScriptErrors=[];const keep=(m,f,l)=>{if(window.atlasScriptErrors.length<5)window.atlasScriptErrors.push(String(m||'')+(f?' ('+String(f).split('/').pop()+(l?':'+l:'')+')':''));};
// 0.5.73: a script of the page that did not arrive is fetched again (up to three times, with a pause) from its second
// address /code/<name>; only when that fails as well the cause is kept for the message.
const tries={},again=tag=>{let name;try{const u=new URL(tag.src,location.href);if(u.origin!==location.origin)return false;name=tag.dataset.name||(u.pathname.match(/^\/([a-z_.]+?)\.js$/)||[])[1];}catch(e){return false;}
 if(!name||name==='hls.min')return false;tries[name]=(tries[name]||0)+1;if(tries[name]>3)return false;
 setTimeout(()=>{const s=document.createElement('script');s.src='/code/'+(tries[name]>1?'~'+[...name].reverse().join(''):name)+'?r='+tries[name];s.dataset.name=name;s.async=false;s.onload=()=>report('Skript nachgeladen: '+name+'.js (Versuch '+tries[name]+')','','');document.head.appendChild(s);},300*tries[name]);return true;};
window.addEventListener('error',e=>{if(e.message)keep(e.message,e.filename,e.lineno);else if(e.target&&e.target.tagName==='SCRIPT'&&!again(e.target)){const src=e.target.src,i=window.atlasScriptErrors.length;keep('Skript nicht ladbar',(e.target.dataset.name?e.target.dataset.name+'.js':src),'');
 // why: the server's answer, or the browser's refusal (an extension or security program blocks the address)
 fetch(src,{cache:'no-store'}).then(r=>r.ok?'Server liefert die Datei, der Browser führt sie nicht aus':'Server antwortet mit HTTP '+r.status,x=>'Anfrage vom Browser abgelehnt: '+(x&&x.message||x)+' – blockiert eine Erweiterung oder ein Schutzprogramm die Adresse?').then(why=>{if(window.atlasScriptErrors[i])window.atlasScriptErrors[i]+=' – '+why;report('Skript nicht ladbar: '+(e.target.dataset.name||src.split('/').pop())+' – '+why,'','');});}},true);
// 0.6.45: the message itself goes to the diagnosis as well (once per page), with what the page knows at that moment:
// which player functions exist, whether player.js is part of the page, the first script errors and the browser.
// Until 0.6.44 only script errors were sent, so a report without one ("Player nicht geladen" in Chrome) left no trace.
let missingSent=0;const PLAYER_FNS=['playMedia','playRef','playLive','playPluto','playJustWatch','playRakuten','playToggo','playPlex','playServusTV','playRedBullTV','playDmax','playNetzkino','playYouTube','playJob'];
window.atlasPlayerMissing=(wanted)=>{if(missingSent<3){missingSent+=1;const absent=PLAYER_FNS.filter(n=>typeof window[n]!=='function');
 const inPage=!!document.querySelector('script[data-file="player.js"]'),dialog=!!document.getElementById('player-dialog')||!!document.getElementById('player-video');
 report('player_missing: wanted='+String(wanted||'?')+' absent='+(absent.join(',')||'none')+' inline='+inPage+' player_dom='+dialog+' ready='+document.readyState+
  ' errors='+(window.atlasScriptErrors.slice(0,3).join(' | ')||'none'),'player.js','');}
 return 'Der Player ist nicht geladen'+(window.atlasScriptErrors.length?' (Ursache: '+window.atlasScriptErrors[0]+')':'')+'. Bitte die Seite neu laden; bleibt es dabei, Diagnose senden.';};
// 0.6.45: Joyn, RTL+ and Crunchyroll have no player in MediathekAtlas (DRM): their titles open at the provider.
// Until 0.6.44 such a click ended in "Der Player ist nicht geladen", which pointed at a fault that did not exist.
window.atlasProviderOnly=(name,url)=>{const label=name||'dem Anbieter';if(url&&/^https:\/\//i.test(url)){window.open(url,'_blank','noopener,noreferrer');return 'Dieser Titel läuft nur im Player von '+label+' und wurde dort geöffnet.';}
 return 'Dieser Titel läuft nur im Player von '+label+' (kopiergeschützt), nicht in MediathekAtlas.';};
window.addEventListener('error',e=>report(e.message,e.filename,e.lineno));
window.addEventListener('unhandledrejection',e=>report('Promise: '+(e.reason?.message||e.reason),'',''));})();
let providerPauses={},lastArtwork=-1;const artworkRequested=new Set();
function visibleWarnings(warnings){return (warnings||[]).filter(w=>!(providerPauses.omdb?.paused&&/^OMDb(?::| HTTP)/i.test(w)));}
function countLabel(value){return typeof value==='number'&&Number.isFinite(value)?value.toLocaleString('de-DE'):'–';}
const $=id=>document.getElementById(id), token=document.querySelector('meta[name=atlas-token]').content;
let items=[],active=null,meta=null,offset=0,lastSearch=null;
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
// Confirmations disappear on their own; errors stay until closed or the cause is gone.
let noticeTimer=0,noticeSource='';
function notice(s,kind='info',source=''){clearTimeout(noticeTimer);const box=$('notice');box.replaceChildren();noticeSource=s?source:'';box.hidden=!s;if(!s)return;box.className=kind==='error'?'notice-error':'';box.append(el('span',s));const close=el('button','×','notice-close');close.type='button';close.title='Hinweis schließen';close.setAttribute('aria-label','Hinweis schließen');close.onclick=()=>notice('');box.append(close);if(kind!=='error')noticeTimer=setTimeout(()=>notice(''),7000);}
// 0.5.41: open requests are tracked so a waiting panel can say what the local service is still busy with.
const pendingRequests=new Map();let pendingSeq=0;
window.atlasPendingRequests=()=>[...pendingRequests.values()].map(r=>({path:r.path,seconds:Math.round((Date.now()-r.started)/1000)})).sort((a,b)=>b.seconds-a.seconds);
// Shows in `node` how long a panel has been waiting and which other requests are still open.
window.atlasWaiting=(node,label)=>{const started=Date.now();let stopped=false;const tick=()=>{if(stopped||!node)return;const secs=Math.round((Date.now()-started)/1000);if(secs>=4){const others=window.atlasPendingRequests().filter(r=>r.seconds>=4).slice(0,4).map(r=>r.path+' '+r.seconds+' s').join(', ');node.textContent=label+' … wartet seit '+secs+' s auf den lokalen Dienst'+(others?' · noch offen: '+others:'');node.dataset.phase='waiting';}};const id=setInterval(tick,1000);return ()=>{stopped=true;clearInterval(id);};};
async function request(path,data,wait=60000){const control=new AbortController(),timer=setTimeout(()=>control.abort(),wait),pid=++pendingSeq;pendingRequests.set(pid,{path:String(path).split('?')[0],started:Date.now()});try{return await fetch('/api/'+path,{method:data?'POST':'GET',headers:{'Content-Type':'application/json','X-Atlas-Token':token},body:data?JSON.stringify(data):undefined,signal:control.signal});}catch(e){throw Error(e.name==='AbortError'?'Der lokale Dienst antwortet seit '+Math.round(wait/1000)+' Sekunden nicht. Erneuter Versuch folgt.':'Verbindung zum lokalen Dienst unterbrochen. Falls sie nicht zurückkehrt: MediathekAtlas erneut öffnen.');}finally{clearTimeout(timer);pendingRequests.delete(pid);}}
let latestFsTrial=null,latestDbEpisodes=null;
async function api(path,data){const r=await request(path,data);const d=await r.json();if(r.status===401&&d.login){location.reload();throw Error('Anmeldung abgelaufen. Bitte erneut anmelden.');}if(!r.ok)throw Error(d.error||'Anfrage fehlgeschlagen');return d;}
async function busy(button,fn){const old=button.textContent;button.disabled=true;button.textContent='Bitte warten …';try{await fn();}catch(e){notice(e.message,'error');if($('editor').open)$('lookup-status').textContent=e.message;}finally{button.disabled=false;button.textContent=old;}}
// 0.5.55: Dashboard (films and series only), Plattformen, Live-TV, Downloads and one area
// "Verwaltung" whose tabs hold everything that manages the app (tasks, status, presentation,
// assignment, subscriptions, work catalogue, log, settings).
const ATLAS_VIEWS=['watch','discover','portals','livetv','queue','admin','status','display','storage','system','review','subscriptions','logs','settings'];
const ATLAS_ADMIN_VIEWS=['admin','status','display','storage','system','review','subscriptions','logs','settings'];
// 0.6.37 (Björn, 19.11.2026): Der Werkkatalog ARD, ZDF & Co. steht unter Plattformen wie die anderen Kataloge.
const legacyOpen=()=>atlasView==='portals'&&$('portals')?.dataset.platform==='mediatheken';
const ATLAS_HEADINGS={discover:['DASHBOARD','Filme und Serien aller Plattformen'],portals:['PLATTFORMEN','Kataloge der einzelnen Anbieter'],livetv:['LIVE-TV','Live-Sender aller Anbieter'],queue:['DOWNLOADS','Downloads und Offline-Kopien'],watch:['ANSEHEN','Was möchtest du sehen?']};
let atlasView='discover';
window.atlasCurrentView=()=>atlasView;
function showView(name){
 if(name==='legacy'){$('portals').dataset.platform='mediatheken';name='portals';}
 if(!ATLAS_VIEWS.includes(name))return;
 atlasView=name;const inAdmin=ATLAS_ADMIN_VIEWS.includes(name);
 for(const v of ATLAS_VIEWS)if($(v))$(v).hidden=v!==name;
 $('title-view').hidden=true;$('title-view').replaceChildren();document.body.classList.remove('title-open');
 document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.view===name||(inAdmin&&n.dataset.adminRoot==='1')));
 if($('admin-tabs')){$('admin-tabs').hidden=!inAdmin;document.querySelectorAll('.admin-tab').forEach(n=>{const on=n.dataset.view===name;n.classList.toggle('primary',on);n.setAttribute('aria-pressed',String(on));});}
 const head=inAdmin?['VERWALTUNG','Einstellungen, Darstellung und Aufgaben']:ATLAS_HEADINGS[name];
 if(head){if($('heading-eyebrow'))$('heading-eyebrow').textContent=head[0];$('heading').textContent=head[1];}
 if(name==='review'){loadReview();loadProviderStats();loadRecognition();}
 if(name==='subscriptions')loadSubscriptions();
 if(name==='livetv')window.AtlasLiveTV?.refresh();
 if(name==='watch')window.AtlasWatchMode?.show();
 if(name==='portals')portalView($('portals').dataset.platform||'overview');
 document.dispatchEvent(new CustomEvent('atlas-view',{detail:{view:name}}));
}
window.atlasShowView=showView;
for(const b of document.querySelectorAll('[data-view]'))b.onclick=()=>showView(b.dataset.view);
function openSubscriptionView(){
 const tab=document.querySelector('[data-view="subscriptions"]');
 if(tab)tab.click();
}
function updateSubscriptionSchedule(){
 const weekly=$('subscription-mode').value==='weekly';
 for(const el of document.querySelectorAll('.subscription-weekday,.subscription-hour'))el.hidden=!weekly;
}
$('subscription-mode').onchange=updateSubscriptionSchedule;
$('subscription-kind').onchange=()=>{
 $('subscription-show-key').value='';
 if($('subscription-kind').value!=='movie')$('subscription-year').value='';
 $('subscription-existing').checked=$('subscription-kind').value==='movie';
};
updateSubscriptionSchedule();
function subscriptionDate(ts){
 return ts?new Date(ts*1000).toLocaleString('de-DE'):'–';
}
async function loadSubscriptions(){
 if(appStopped||$('subscriptions').hidden)return;
 try{
   const response=await api('subscriptions'),host=$('subscription-list');
   host.replaceChildren();
   if(!response.items.length){host.append(el('p','Noch keine Abos. Titel oben eingeben und automatischen Download ausdrücklich bestätigen.','empty'));return;}
   for(const sub of response.items){
     const card=el('article',undefined,'atlas-subscription'),
           title=el('h3',sub.title+' · '+(sub.kind==='series'?'Serie':'Film')),
           status=el('p',sub.enabled?'● Aktiv':'○ Pausiert','atlas-subscription-state'),
           when=el('small',(sub.mode==='weekly'?'Wöchentliche Prüfung':'Bei Verfügbarkeit')+
             ' · nächster Check: '+subscriptionDate(sub.next_check)),
           details=el('small','Bereits automatisch eingereiht: '+countLabel(sub.queued_count||0)+
             (sub.last_check?' · zuletzt geprüft: '+subscriptionDate(sub.last_check):'')),
           actions=el('div',undefined,'atlas-subscription-buttons');
     for(const [label,action] of [[sub.enabled?'Pausieren':'Fortsetzen',sub.enabled?'pause':'resume'],['Löschen','delete']]){
       const button=el('button',label);
       button.onclick=e=>busy(e.target,async()=>{
         if(action==='delete'&&!confirm('Abo „'+sub.title+'“ entfernen? Bereits angelegte Downloadaufträge bleiben erhalten.'))return;
         await api('subscription-action',{id:sub.id,action});await loadSubscriptions();
       });
       actions.append(button);
     }
     if(sub.enabled){
       const run=el('button','Jetzt prüfen');run.onclick=e=>busy(e.target,async()=>{
         const r=await api('subscription-check',{id:sub.id});
         notice((r.items||[]).reduce((n,x)=>n+x.queued,0)+' geprüfte Direktdownloads neu eingereiht.');
         await loadSubscriptions();await refresh();
       });actions.prepend(run);
     }
     card.append(title,status,when,details);
     if(sub.last_error)card.append(el('small','Letzter Fehler: '+sub.last_error,'atlas-subscription-error'));
     card.append(actions);host.append(card);
   }
 }catch(e){notice('Abos konnten nicht geladen werden: '+e.message,'error');}
}
$('subscription-refresh').onclick=()=>loadSubscriptions();
$('subscription-form').onsubmit=e=>{
 e.preventDefault();
 busy(e.submitter,async()=>{
   await api('subscription-add',{
     title:$('subscription-title').value.trim(),kind:$('subscription-kind').value,
     year:$('subscription-year').value||null,
     show_key:$('subscription-show-key').value,mode:$('subscription-mode').value,
     weekday:Number($('subscription-weekday').value),hour:Number($('subscription-hour').value),
     include_existing:$('subscription-existing').checked,
     confirmed:$('subscription-consent').checked
   });
   $('subscription-consent').checked=false;
   $('subscription-show-key').value='';
   notice('Download-Abo angelegt. Nur bestätigte, verfügbare Direktdateien werden eingereiht.');
   await loadSubscriptions();
 });
};
setInterval(()=>{if(!$('subscriptions').hidden)loadSubscriptions();},30000);

let catalogRetry=0;let filters={kind:'series',genre:'',show:'',archive:false},catalogRevision='',catalogBusy=false,lastMetadataChecks=-1,catalogSequence=0,catalogKey='';
const kindLabels={movie:'Filme',series:'Serien',unknown:'Noch zuordnen',other:'Weitere Sendungen'};
// 0.6.43: Art einer nicht abgeglichenen Sendung (Ausgabe, Beitrag, Teil, Folge, Einzelsendung).
const formatGroupLabels={edition:'Ausgabe einer Sendung',segment:'Beitrag einer Sendung',part:'Teil einer Sendereihe',contribution:'Folge einer Sendung',news:'Nachrichtensendung',single:'Einzelsendung'};
function formatLabel(m){return formatGroupLabels[(m||{}).format_grouping]||'Beitrag einer Sendung';}
function selectFilter(change){$('collection-filter').value='';filters={kind:'',genre:'',show:'',archive:false,...change};offset=0;loadCatalog().catch(e=>notice(e.message,'error'));}
function availabilityLabel(source){
 const value=source?.available_until;
 if(!value)return 'Ablaufdatum nicht angegeben – bei der Senderseite prüfen';
 const dayOnly=/^\d{4}-\d{2}-\d{2}$/.test(value);
 const date=new Date(dayOnly?value+'T23:59:59':value);
 if(!Number.isFinite(date.getTime()))return 'Ablaufdatum nicht angegeben – bei der Senderseite prüfen';
 const label=date.toLocaleDateString('de-DE',dayOnly?{day:'2-digit',month:'2-digit',year:'numeric'}:{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'});
 const provenance=source.availability_source?' · '+source.availability_source:'';
 if(date.getTime()<Date.now())return 'Laut Quelle abgelaufen: '+label+provenance+' · Direktlink prüfen';
 return (date.getTime()-Date.now()<=3*86400000?'Bald nicht mehr verfügbar · bis ':'Verfügbar bis ')+label+provenance;
}
function linkQuality(link){return link.quality+' (Senderangabe)'+(link.height_hint?' · '+link.height_hint+'p laut Dateiname':' · Pixelauflösung nicht angegeben');}
// 0.5.70 (Björn, 12.11.2026): the versions of a broadcaster title as buttons - one click opens the
// download dialogue with this version chosen. Files only; streams cannot be saved by the app.
function downloadVersions(item){const box=el('div',undefined,'download-versions');const KEY={HD:'hd',Standard:'standard',Klein:'low'};
 const usable=(item.links||[]).filter(l=>l.supported&&/^https?:\/\//.test(l.url));
 usable.forEach((l,i)=>{const b=el('button','⬇ '+linkQuality(l));b.type='button';b.title='Diese Fassung prüfen und herunterladen';b.onclick=()=>edit(item,i===0?'best':KEY[l.quality]||'best');box.append(b);});
 return usable.length?box:null;}
function sourceLinks(links){const box=el('div',undefined,'source-links');box.append(el('strong','Verfügbare Dateien'));
 for(const link of links||[]){if(!/^https?:\/\//.test(link.url))continue;
 const row=el('div',undefined,'source-link'),a=el('a',linkQuality(link));a.href=link.url;a.target='_blank';a.rel='noopener noreferrer';a.title=link.url;
 row.append(a,el('small',link.supported?'Direktdatei · Quelllink öffnen':'HLS/DASH-Stream · App-Download noch nicht unterstützt'));box.append(row);}
 if(!(links||[]).length)box.append(el('small','Keine Dateilinks vorhanden.'));return box;}
function render(){const host=$('results');host.classList.toggle('episode-list',!!filters.show);host.replaceChildren();if(!items.length){host.append(el('div','Keine Treffer für diese Auswahl. Filter zurücksetzen oder eine andere Kategorie wählen. Der Import läuft im Hintergrund weiter.','empty'));return;}
for(const item of items){const r=item.source,m=item.metadata,card=el('article',undefined,'card'),art=el('div',undefined,'art');
if(safeArt(m.poster)){const img=el('img');img.src=window.atlasArtUrl(m.poster);img.loading='lazy';img.alt='Poster: '+m.title;img.onerror=()=>{img.remove();art.classList.remove('has-img');};art.append(img);art.classList.add('has-img');}
art.append(el('strong',m.video_role?'KURZFORMAT':m.kind==='series'?'SERIE':m.kind==='movie'?'FILM':'ZUORDNUNG OFFEN'),el('span',item.series_parent?item.episodes+' Folgen':Math.round(r.duration/60)+' Min.'));
const body=el('div',undefined,'cardbody'),displayTitle=m.title||r.title,heading=el('h3',displayTitle+(m.year&&m.kind==='movie'?' ('+m.year+')':''));heading.title=heading.textContent;
if(m.video_role){
  const note=el('div',m.video_role_needs_review?'⚠ Kein Nachweis einer vollständigen Episode':'◇ Trailer / Ausschnitt / Extra','atlas-video-role');
  note.title=m.video_role_reason||'Laufzeit oder Sendertitel sprechen für ein Kurzformat';
  if(m.source_duration_seconds&&m.expected_runtime_seconds){
    const actual=(m.source_duration_seconds/60).toLocaleString('de-DE',{maximumFractionDigits:1});
    const expected=(m.expected_runtime_seconds/60).toLocaleString('de-DE',{maximumFractionDigits:1});
    note.append(el('small',' · '+actual+' statt '+expected+' Min. · '+(m.expected_runtime_source||'Referenzquelle unbekannt')));
  }
  body.append(note);
}
if(m.kind==='series'&&m.networks?.length)body.append(el('small',m.networks.join(' · ')));const pick=pickLabel(m,item.state);if(pick){const badge=el('div',pick,'pick-badge');badge.title=pickReason(m);body.append(badge);}if(m.rating!=null&&Number.isFinite(Number(m.rating))&&Number(m.rating)>0)body.append(el('small','★ '+m.rating+' / 10 · '+ratingSource(m)));   // 0.6.314: „0/10“ = keine Stimmen, keine Wertung
body.append(el('span',(m.genres||[]).slice(0,2).join(' · ')||'Genre offen','eyebrow'),heading,el('p',((item.series_parent?m.show_description:'')||m.description||r.description||'').slice(0,110),'synopsis'));
if(m.kind==='series'&&!item.series_parent){const number=Number.isInteger(m.season)&&Number.isInteger(m.episode)?'S'+String(m.season).padStart(2,'0')+'E'+String(m.episode).padStart(2,'0')+' · ':'';body.append(el('p',number+(m.episode_title||r.title),'episode-heading'));}
body.append(el('p',meshDownloadLabel(item.mesh_download)+(item.downloaded&&!item.mesh_download?(item.file_state==='missing'?'⚠ Datei am bisherigen Pfad nicht gefunden · ':'✓ Heruntergeladen · '):'')+({identified:'◐ Werk erkannt · Datei noch prüfen',matched:'✓ Metadaten zugeordnet',manual:'✓ Manuell geprüft',review:'◌ Zuordnung prüfen',pending:'◌ Metadaten vorgemerkt',retry:'◌ Abgleich wird wiederholt',format:(m.video_role?'◇ Kurzformat · nicht als Episode erkannt':'◇ '+formatLabel(m)+' · nicht abgeglichen')}[item.state]||'◌ Metadaten prüfen')+(m.year?' · '+m.year:''),'badge'));
if(item.series_parent){const b=el('button','Serie öffnen · '+item.episodes+' Folgen');b.onclick=()=>openShow(item.show_key);const bulk=el('button','Serie gesammelt laden');bulk.onclick=()=>openSeries(item.show_key);body.append(b,bulk);}
else{const files=el('details',undefined,'file-details');files.append(el('summary','Dateien & Qualität'),sourceLinks(item.links));body.append(files);body.append(el('p',(item.available?'Bevorzugt: ':'Archiviert: ')+(item.special||'Reguläre Fassung')+' · '+r.channel+' · '+(item.best?.quality||'?')+' (Senderangabe)','qualityline'));if(r.available_until)body.append(el('p',availabilityLabel(r),'availability-line'));const b=el('button',item.available?'Beste Fassung prüfen & laden':'Metadaten ansehen');b.onclick=()=>edit(item);body.append(b);
const details=el('details',undefined,'alternatives');details.append(el('summary','Weitere Fassungen ('+item.offer_count+')'));details.ontoggle=async()=>{if(!details.open||details.dataset.loaded)return;try{const d=await api('alternatives?work_id='+encodeURIComponent(item.work_id));for(const a of d.items){const box=el('div',undefined,'alternative');box.append(el('strong',a.source.channel+' · '+(a.special||'Regulär')+(a.available?'':' · nicht mehr gelistet')+(a.same_media_count>1?' · '+a.same_media_count+' identische Einträge gebündelt':'')));if(a.source.available_until)box.append(el('small',availabilityLabel(a.source)));for(const l of a.links){const line=el('p',linkQuality(l)+' · '+(l.supported?'Direktdatei':'Stream, derzeit kein Download'));if(/^https?:\/\//.test(l.url)){const link=el('a','Quelllink');link.href=l.url;link.target='_blank';link.rel='noopener noreferrer';line.append(' · ',link);}box.append(line);}const choose=el('button','Diese Fassung prüfen');choose.onclick=()=>edit(a);box.append(choose);details.append(box);}details.dataset.loaded='1';}catch(e){notice(e.message,'error');}};body.append(details);}
if(playable(item)){const play=el('button',item.series_parent?'▶ Serie abspielen':'▶ Abspielen','play-button');play.title=item.downloaded&&item.file_state!=='missing'?'Lokale Datei abspielen':'Online-Stream des Senders abspielen';play.onclick=()=>playMedia(item,filters.show?items:null);body.append(play);}
const detail=el('button',item.series_parent?'Serienseite':'Details & Bilder','detail-link');detail.onclick=()=>openTitle(item);body.append(detail);art.classList.add('clickable');art.title='Titelseite öffnen';art.onclick=()=>openTitle(item);heading.classList.add('clickable');heading.onclick=()=>openTitle(item);card.append(art,body);host.append(card);}}
let catalogReloaded=0;
async function loadCatalog(){
 const snapshot={...filters},pageOffset=offset;
 const q=new URLSearchParams({query:$('query').value,kind:snapshot.kind,genre:snapshot.genre,show:snapshot.show,archive:snapshot.archive?'1':'0',state:$('state-filter').value,sort:$('sort-filter').value,collection:$('collection-filter').value,downloaded:$('download-filter').value,offset:pageOffset});
 const key=q.toString();if(catalogBusy&&catalogKey===key)return;
 catalogBusy=true;catalogKey=key;const sequence=++catalogSequence;
 $('results').setAttribute('aria-busy','true');$('results-title').textContent='Auswahl wird geladen …';
 try{const d=await api('catalog?'+key);if(sequence!==catalogSequence)return;
 items=d.items;render();const artIds=items.map(x=>x.work_id).filter(id=>id&&!artworkRequested.has(id));if(artIds.length){artIds.forEach(id=>artworkRequested.add(id));api('artwork-priority',{ids:artIds}).catch(()=>{});}$('results-title').textContent=(snapshot.show&&items.length?items[0].metadata.title+' · ':'')+d.total+' '+(snapshot.show?'Folgen':'Werke')+' · Seite '+(Math.floor(pageOffset/48)+1);
 $('browse-series').classList.toggle('primary',snapshot.kind==='series');$('browse-movies').classList.toggle('primary',snapshot.kind==='movie');$('series-actions').hidden=!snapshot.show;
 $('more').disabled=pageOffset+48>=d.total;$('back').disabled=pageOffset===0;
 $('filter-label').textContent=[snapshot.archive?'Auch nicht mehr gelistete Angebote':'Aktuell gelistet',kindLabels[snapshot.kind]||(q.get('state')?'Alle Medienarten':'Filme & Serien'),snapshot.genre,$('collection-filter').value?$('collection-filter').selectedOptions[0].textContent:'',$('state-filter').selectedOptions[0].textContent].filter(Boolean).join(' › ');
 if(noticeSource==='catalog')notice('');catalogRetry=0;
 }catch(e){if(sequence===catalogSequence){catalogRevision='';if(catalogRetry++<2){$('results-title').textContent='Auswahl wird erneut geladen …';setTimeout(()=>{catalogKey='';loadCatalog().catch(()=>{});},3000*catalogRetry);}else{$('results-title').textContent='Katalog konnte nicht geladen werden';notice('Katalog konnte nicht geladen werden: '+e.message,'error','catalog');}}}
 finally{if(sequence===catalogSequence){catalogBusy=false;$('results').setAttribute('aria-busy','false');}}
}
let treeBusy=false,treeRows=[],treeRetry=null,treeSignature='';
function renderTree(rows){const host=$('catalog-tree');const opened=new Set([...host.querySelectorAll('details[open]')].map(x=>x.dataset.kind));host.replaceChildren();const all=el('button','Alle Werke');all.onclick=resetFilters;host.append(all);for(const kind of ['movie','series','unknown','other']){const rows=treeRows.filter(r=>r.kind===kind),branch=el('details');branch.dataset.kind=kind;branch.open=opened.has(kind);branch.append(el('summary',kindLabels[kind]));const b=el('button','Alle '+kindLabels[kind]);b.onclick=()=>selectFilter({kind});branch.append(b);for(const r of rows){const b=el('button',r.genre+' · '+r.n);if(r.genre==='Ohne Genre (einzelne Folgen)')b.title='Reihen mit Genre, in denen einzelne Folgen noch keins haben – die Kachel ist eingeordnet';else if(r.genre==='Ohne Genre')b.title=kind==='series'?'Reihen, in denen keine Folge ein Genre hat: weder Sender noch Datenbanken (IMDb, TMDB, Wikidata) nennen eins – meist Sendungen und Magazine':'Titel ohne Genre: weder Sender noch Datenbanken (IMDb, TMDB, Wikidata) nennen eins – auch erkannte Titel';b.onclick=()=>selectFilter({kind,genre:r.genre});branch.append(b);}host.append(branch);}const archived=el('button','Archiv inkl. nicht mehr gelistet');archived.onclick=()=>selectFilter({archive:true});host.append(archived);}
async function loadTree(){if(appStopped||treeBusy)return;treeBusy=true;clearTimeout(treeRetry);try{
 const d=await api('catalog-tree');const signature=JSON.stringify(d.tree);
 if(signature!==treeSignature){treeRows=d.tree;renderTree(treeRows);treeSignature=signature;}
 // 0.6.261 (Björn 1.12.: „warum hat sich an den unbekannten … nichts geändert“): Stand des Genre-Nachtrags sichtbar
 const gb=d.genre_backfill||{},hm=t=>new Date(t*1000).toLocaleTimeString('de-DE',{hour:'2-digit',minute:'2-digit'});
 const gbText=gb.running?'Genre-Nachtrag läuft …':gb.at?'Genre-Nachtrag zuletzt '+hm(gb.at)+': '+Number(gb.works||0).toLocaleString('de-DE')+' Werke ergänzt'+((x=>x.length?' (+'+x.join(', +')+')':'')([gb.tmdb?gb.tmdb+' über TMDB':'',gb.wikidata?gb.wikidata+' über Wikidata':'',gb.ard?gb.ard+' als Kinderinhalt laut ARD':''].filter(Boolean)))+(gb.next?' · nächster gegen '+hm(gb.next):''):'';
 $('tree-status').textContent=[d.loading?'Genres werden im Hintergrund ermittelt …':d.error?'Genre-Abfrage fehlgeschlagen: '+d.error:'',gbText].filter(Boolean).join(' · ');
 if(gb.running&&!d.loading){clearTimeout(treeRetry);treeRetry=setTimeout(loadTree,15000);}
 if(d.loading)treeRetry=setTimeout(loadTree,2500);
 }catch(e){$('tree-status').textContent='Genres konnten nicht geladen werden: '+e.message;}finally{treeBusy=false;}}
function resetFilters(){$('query').value='';$('state-filter').value='';$('sort-filter').value='title';$('download-filter').value='hide';$('collection-filter').value='';selectFilter({});}
$('browse-series').onclick=()=>selectFilter({kind:'series'});$('browse-movies').onclick=()=>selectFilter({kind:'movie'});$('series-pick').onclick=()=>openSeries(filters.show);
$('reset-filters').onclick=resetFilters;
$('tree-retry').onclick=()=>loadTree();
$('search').onsubmit=e=>{e.preventDefault();offset=0;busy(e.submitter,loadCatalog);};
$('more').onclick=e=>{offset+=48;busy(e.target,loadCatalog);};$('back').onclick=e=>{offset=Math.max(0,offset-48);busy(e.target,loadCatalog);};
$('catalog').onclick=resetFilters;
$('remote-search').onclick=e=>busy(e.target,async()=>{const d=await api('search',{query:$('query').value});notice(d.imported+' Online-Angebote in den Katalog übernommen.');offset=0;await loadCatalog();await loadTree();});
$('sync-now').onclick=e=>busy(e.target,async()=>{await api('sync',{});notice('Aktualisierung angefordert. Fortschritt erscheint über dem Katalog.');});
const atlasStatusFields=[
 ['offers','Angebote','Aktive Senderangebote'],
 ['matched','Vollständig zugeordnet','Film oder Episode bestätigt'],
 ['identified','Werke erkannt','Folge ggf. noch offen'],
 ['pending','Vorgemerkt','Prüfung oder Wiederholung'],
 ['review','Zu prüfen','Weitere Belege erforderlich'],
 ['formats','Sendungsbeiträge','Kein Filmabgleich nötig'],
 ['first_pass_remaining','Erstprüfung offen','Noch nie geprüft'],
 ['first_pass_per_minute','Erstprüfungen / Min.','Tatsächlicher Nettofortschritt'],
 ['match_rate_session','Vollständige Trefferquote','Seit App-Start · ohne Sendungsformate'],
 ['matched_per_hour_session','Bestätigte Werke / Std.','Seit App-Start · hochgerechnet']
];
function catalogProgress(c){
 if(!c)return;
 const sync=c.sync||{},phase={waiting:'Wartet auf Import',downloading:'Filmliste wird geladen',importing:'Angebote werden einsortiert',complete:'Katalog aktuell',paused:'Import pausiert',error:'Import unterbrochen',retrying:'Download wird erneut versucht'}[sync.phase]||sync.phase||'Katalog aktuell';
 $('catalog-phase').textContent=phase;
 $('catalog-progress-text').textContent=(sync.phase==='downloading'?'Geladen: '+((sync.received||0)/1048576).toFixed(1)+' / '+((sync.total||0)/1048576).toFixed(1)+' MiB':sync.processed?'Letzter Import: '+countLabel(sync.processed)+' Einträge':'')+(sync.error?' · '+sync.error:'')+(sync.updated_at&&Date.now()/1000-sync.updated_at>50&&['downloading','importing'].includes(sync.phase)?' · Seit über 50 Sekunden kein Fortschritt':'');
 const board=$('catalog-status');
 if(!board.dataset.ready){
   for(const [key,label,description] of atlasStatusFields){
     const card=el('div',undefined,'atlas-metric'),cap=el('span',label,'atlas-metric-label'),value=el('strong','–','atlas-metric-value'),foot=el('small',description,'atlas-metric-foot');
     card.dataset.metric=key;value.dataset.value=key;foot.dataset.foot=key;card.append(cap,value,foot);board.append(card);
   }
   board.dataset.ready='1';
 }
 for(const [key] of atlasStatusFields){
   const value=board.querySelector('[data-value="'+key+'"]');
   if(value)value.textContent=key==='first_pass_per_minute'||key==='matched_per_hour_session'?(Number(c[key])>0?Number(c[key]).toLocaleString('de-DE',{maximumFractionDigits:1}):'–'):key==='match_rate_session'?Number(c[key]||0).toLocaleString('de-DE',{maximumFractionDigits:1})+' %':countLabel(c[key]||0);
 }
 const eta=board.querySelector('[data-foot="first_pass_remaining"]');
 if(eta){
   eta.textContent=c.first_pass_eta_hours!=null?'Ca. '+(c.first_pass_eta_hours<24?c.first_pass_eta_hours.toLocaleString('de-DE',{maximumFractionDigits:1})+' Std.':(c.first_pass_eta_hours/24).toLocaleString('de-DE',{maximumFractionDigits:1})+' Tage'):'Messung läuft';
   eta.title='Schätzung aus dem Netto-Durchsatz der Erstprüfungen. Neue oder intern umklassifizierte Werke können den Restbestand verändern.';
 }
 const importBox=$('catalog-import-summary'),diff=c.last_import_diff||{};
 if(Object.keys(diff).length){
   const values=[['Neu',diff.added,'added'],['Geändert',diff.changed,'changed'],['Wieder verfügbar',diff.reactivated,'reactivated'],['Entfallen',diff.removed,'removed'],['Unverändert',diff.unchanged,'unchanged']];
   if(!importBox.dataset.ready){importBox.append(el('span','Letzter Abgleich','atlas-import-caption'));for(const [label,,key] of values){const tag=el('span',undefined,'atlas-import-chip');tag.dataset.importKey=key;importBox.append(tag);}importBox.dataset.ready='1';}
   for(const [label,count,key] of values){const tag=importBox.querySelector('[data-import-key="'+key+'"]');if(tag)tag.textContent=label+' · '+countLabel(count||0);}
 }else importBox.replaceChildren();
 const rev=[c.offers,c.matched,c.identified,c.review,c.works,c.formats].join(':');
 // 0.5.55: the counters change every few seconds while recognition runs. Reloading the work catalogue on each
 // change kept one slow /api/catalog request running all the time (diagnosis 12.11.2026: 239 requests of 7-31 s).
 if(rev!==catalogRevision&&legacyOpen()&&Date.now()-catalogReloaded>60000&&!$('editor').open&&!document.querySelector('.alternatives[open]')){catalogRevision=rev;catalogReloaded=Date.now();loadCatalog().catch(()=>{});loadTree().catch(()=>{});}
 const workers=$('metadata-workers-status');
 if(workers){
   // Keep each status value in a separate adaptive chip.
   const chips=[
     ['identity','Hauptworker: '+countLabel(c.recognition_workers_active||0)+' / '+countLabel(c.recognition_workers_configured||2)+' aktiv'],
     ['episode','Episodenworker: '+countLabel(c.episode_workers_active||0)+' / '+countLabel(c.episode_workers_configured||2)+' aktiv'],
     ['queue','Episoden-Queue: '+countLabel(c.episode_queue_total||0)+' offen'],
     ['due','Davon bereit: '+countLabel(c.episode_queue_due||0)],
     ['identified','Werke erkannt: '+countLabel(c.quality_session?.identified||0)],
     // 0.6.318: Erkennungsquote nur für zuordenbare Titel (Regeln und Arbeitsliste unter Verwaltung → Erkennung)
     ...(c.quota&&(c.quota.lokal||c.quota.catalog)?[['quota','Erkennungsquote (zuordenbare Titel): '+[c.quota.lokal?'lokal '+quotaPct(c.quota.lokal.recognised,c.quota.lokal.assignable):'',c.quota.catalog?'Mediatheken '+quotaPct(c.quota.catalog.recognised,c.quota.catalog.assignable):''].filter(Boolean).join(' · ')]]:[]),
     ['confirmed','Vollständig: '+countLabel(c.quality_session?.matched||0)+' · Folgen: '+countLabel(c.episode_matched_session||0)],
     ['sender','Senderbelege: '+countLabel(c.episode_sender_imported_session||0)+' · Seiten bestätigt: '+countLabel(c.episode_sender_items_session||0)],
     ['sender-matches','Sender-Folgen bestätigt: '+countLabel(c.episode_sender_matched_session||0)],
     ['episode-checks','Episodenprüfungen: '+countLabel(c.episode_checked_session||0)+' · zurückgestellt: '+countLabel(c.episode_retried_session||0)],
     ['episode-series','Ohne IMDb-Folgenliste verschoben: '+countLabel(c.episode_series_deferred_session||0)],
     ['shorts','Kurzvideos vermutet: '+countLabel(c.episode_suspected_session||0)+' · Extras: '+countLabel(c.episode_extras_session||0)],
     // 0.6.41: editions and short contributions of news/magazine Sendungen have no episode of their own.
     ['editions','Sendungsausgaben: '+countLabel(c.episode_editions_session||0)+' · Beiträge: '+countLabel(c.episode_segments_session||0)]
   ];
   // 0.6.65: without the IMDb offline archive the episode search can only postpone (Mac-Gegenprüfung 0.6.58).
   // 0.6.88: a resting queue says why and until when (searches without a hit rest 30 days; a new IMDb archive brings them back)
   if((c.episode_queue_total||0)>0&&!(c.episode_queue_due||0)&&c.episode_queue_next_due)chips.push(['rest','Folgensuche ruht: alles geprüft, nächste Prüfung '+new Date(c.episode_queue_next_due*1000).toLocaleString('de-DE',{dateStyle:'short',timeStyle:'short'})+' oder nach dem nächsten IMDb-Update']);
   if(c.episode_imdb_ready===false&&(c.episode_queue_total||0)>0)chips.push(['imdb-wait','Folgensuche wartet auf das IMDb-Offline-Archiv – Prüfungen werden stündlich wiederholt']);
   // 0.6.281: Testlauf Folgenbestätigung über fernsehserien.de – Zugewinn sichtbar
   // 0.6.282 (BEFUND-06281 H2): „Folgen passen nicht vorher → jetzt“ stieg durch die normale Folgensuche – gezeigt wird nur, was der Testlauf selbst bewirkt
   {const t=c.fs_episode_trial,box=$('fs-trial-status');latestFsTrial=t||null;if(t){const text='Testlauf seit '+new Date(t.since*1000).toLocaleDateString('de-DE')+': '+countLabel(t.shows||0)+' Sendungen geprüft, '+countLabel(t.checked||0)+' Folgen verglichen, '+countLabel(t.confirmed||0)+' bestätigt (davon '+countLabel(t.repeat||0)+' Wiederholungen'+(t.preview?', '+countLabel(t.preview)+' Vorpremieren':'')+') · jetzt '+countLabel(t.works_now||0)+' Werke mit Folge von fernsehserien.de';chips.push(['fs-trial','fernsehserien.de-Folgen: '+countLabel(t.works_now||0)+' bestätigt']);if(box)box.textContent=text;}else if(box)box.textContent='Noch kein Lauf.';}
   {const t=c.db_episode_stats,box=$('db-episodes-status');latestDbEpisodes=t||null;if(t){chips.push(['db-episodes','TVDB/TMDB-Folgen nachgetragen: '+countLabel(t.confirmed||0)]);if(box)box.textContent='Seit '+new Date(t.since*1000).toLocaleDateString('de-DE')+': '+countLabel(t.shows||0)+' Sendungen, '+countLabel(t.checked||0)+' Folgen verglichen, '+countLabel(t.confirmed||0)+' bestätigt'+(t.works_now!=null?' · jetzt '+countLabel(t.works_now)+' Werke mit Folge aus TVDB/TMDB':'')+'.';}else if(box)box.textContent='Noch kein Lauf.';}
   if(c.sqlite_busy_retries_session){
     // 0.6.67: where the locks happened (episode search, recognition …)
     const places=Object.entries(c.sqlite_busy_by_label||{}).map(([k,v])=>({episode:'Episodensuche'}[k]||k)+' '+countLabel(v)).join(', ');
     chips.push(['retry','SQLite-Wiederholungen: '+countLabel(c.sqlite_busy_retries_session)+(places?' ('+places+')':'')]);
   }
   if(c.episode_show_skipped_session)chips.push(['show-skip','Sendung gerade bei anderem Worker: '+countLabel(c.episode_show_skipped_session)+'× später']);
   workers.replaceChildren();
   // The grouping is presentation only: keep every existing session counter.
   const groupSpec=[
     ['Worker & Scan', ['identity','episode']],
     ['Erkennungsqualität', ['identified','confirmed']],
     ['Episoden & Senderbelege', ['queue','due','imdb-wait','episode-checks','episode-series','editions','sender','sender-matches','shorts']],
     ['Fehler & Wiederholungen', ['retry','show-skip']]
   ];
   for(const [name,kinds] of groupSpec){
     const group=el('section',undefined,'atlas-worker-group');group.dataset.group=String(groupSpec.findIndex(g=>g[0]===name));
     group.append(el('h4',name));
     for(const [kind,label] of chips.filter(([id])=>kinds.includes(id))){
       const item=el('span',label,'atlas-worker-chip');
       item.dataset.kind=kind;
       group.append(item);
     }
     if(name==='Fehler & Wiederholungen' && !c.sqlite_busy_retries_session)
       group.append(el('span','Keine SQLite-Sperrkonflikte seit Start','atlas-worker-chip'));
     workers.append(group);
   }
   workers.append(el('span','Externe Anbieteranfragen bleiben auf zwei gleichzeitig begrenzt. Fällige Episoden sind keine bestätigten Folgen.','atlas-worker-hint'));
 }
}
const fields=['title','kind','year','season','episode','episode_title','description'];
function fill(){$('genres').value=(meta.genres||[]).join(', ');for(const f of fields)$(f).value=meta[f]??'';$('confirmed').checked=false;$('preview').textContent='Bitte Zielnamen prüfen.';}
function readMeta(){const out={...meta};for(const f of fields)out[f]=$(f).value;for(const f of ['year','season','episode'])out[f]=out[f]===''?null:Number(out[f]);out.genres=$('genres').value.split(',').map(x=>x.trim()).filter(Boolean);return out;}
function edit(item,quality){active=item;meta={...item.metadata};fill();if($('quality'))$('quality').value=['best','hd','standard','low'].includes(quality)?quality:'best';$('source').textContent=[item.source.channel,item.source.topic,item.source.title,item.source.description].filter(Boolean).join(' · ');
 const expire=$('availability-before-download');expire.textContent='Ablaufdatum wird, soweit verfügbar, beim Sender geprüft …';
 api('availability?id='+encodeURIComponent(item.id)).then(d=>{
   if(active!==item||!$('editor').open)return;
   item.source={...item.source,available_until:d.available_until,availability_source:d.source};
   expire.textContent=availabilityLabel(item.source)+(d.error?' · Abfrage derzeit nicht möglich':'');
 }).catch(()=>{if(active===item&&$('editor').open)expire.textContent='Ablaufdatum konnte nicht abgefragt werden – Senderseite prüfen';});$('candidates').replaceChildren();$('lookup-status').textContent=visibleWarnings(item.metadata.metadata_warnings).join(' ');showCandidates(item.metadata.suggestions||[]);$('editor').showModal();const editing=active,previewMeta=JSON.stringify(readMeta());api('preview',{id:item.id,metadata:meta,auto:true}).then(d=>{if(active===editing&&$('editor').open&&JSON.stringify(readMeta())===previewMeta)$('preview').textContent=d.path||('Dateiname folgt nach Prüfung'+(d.hint?': '+d.hint:'')+'.');}).catch(()=>{});}
$('close').onclick=()=>$('editor').close();
for(const f of fields)$(f).addEventListener('input',()=>{$('confirmed').checked=false;$('preview').textContent='Metadaten geändert – Zielnamen erneut prüfen.';if(['title','kind','year','season','episode'].includes(f)){meta.provider='manuell';meta.reference_id=null;meta.poster='';meta.fanart='';meta.artwork_provider='';for(const key of ['ratings','rating','rating_source','votes','networks','studios','imdb_id','discovery_enriched'])delete meta[key];}});
function showCandidates(rows){$('candidates').replaceChildren();for(const c of rows){const n=el('div',undefined,'candidate');n.append(el('strong',c.title+' '+(c.year?'('+c.year+')':'')),el('p',c.provider+' · '+(c.kind==='series'?'Serie':'Film')+' · '+c.reason),el('p',evidence(c)+(c.plausibility_issues?.length?' · Prüfung: '+c.plausibility_issues.join('; '):''),'muted'));const b=el('button','Angaben übernehmen');b.onclick=()=>{meta={...c};fill();};n.append(b);$('candidates').append(n);}}
$('lookup').onclick=e=>busy(e.target,async()=>{$('lookup-status').textContent='Anbieter werden abgefragt …';const d=await api('candidates',{id:active.id,metadata:readMeta()});$('lookup-status').textContent=d.candidates.length+' Kandidaten. '+visibleWarnings(d.warnings).join(' ');showCandidates(d.candidates);});
$('save-metadata').onclick=e=>busy(e.target,async()=>{await api('save-metadata',{id:active.id,metadata:readMeta()});$('lookup-status').textContent='Metadaten dauerhaft im Katalog gespeichert.';await loadCatalog();await loadTree();if(!$('review').hidden)await loadReview();});
$('preview-button').onclick=e=>busy(e.target,async()=>{$('preview').textContent=(await api('preview',{id:active.id,metadata:readMeta()})).path.replace(/\.mkv$/,' - <Auflösung> - <Codecs>.mkv')+' · Auflösung und Codecs werden nach dem Download gemessen und ergänzt; Cover als „-poster“, Hintergrund als „-backdrop“.';});
$('metadata').onsubmit=e=>{e.preventDefault();busy(e.submitter,async()=>{await api('download',{id:active.id,metadata:readMeta(),quality:$('quality').value,confirmed:$('confirmed').checked});$('editor').close();notice('Download hinzugefügt. Fortschritt unter Downloads.');await refresh();});};
// 0.6.271: Genre gezielt nachschlagen (Titel) – Ergebnis ehrlich, auch „keine Quelle nennt ein Genre“
if($('genre-now-run'))$('genre-now-run').onclick=e=>busy(e.currentTarget,async()=>{const q=$('genre-now-query').value.trim();if(q.length<3){$('genre-now-result').textContent='Bitte mindestens 3 Zeichen eingeben.';return;}$('genre-now-result').textContent='Wird nachgeschlagen …';const r=await api('genre-now',{query:q});$('genre-now-result').textContent=(r.works?r.works+(r.works===1?' Werk':' Werke')+' ohne Genre geprüft · ':'')+(r.text||'');});
if($('genre-now-query'))$('genre-now-query').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();$('genre-now-run').click();}};
// 0.6.282 (BEFUND-06281 H3): Rückfrage mit Zahl – ein erneutes Einschalten holt die Folgen erst nach 30/90 Tagen zurück
if($('fs-trial-undo'))$('fs-trial-undo').onclick=e=>{const n=latestFsTrial?.works_now||0;if(!confirm('Testlauf beenden und '+countLabel(n)+' über fernsehserien.de bestätigte Folgen zurücknehmen?\n\nEin erneutes Einschalten prüft dieselben Sendungen erst nach 30 bis 90 Tagen wieder.'))return;busy(e.currentTarget,async()=>{const r=await api('fs-episodes-undo',{});$('fs_episodes').checked=false;notice(r.text||'Testlauf beendet.');await refresh();});};
async function senderCountPreview(){const r=await api('sender-count');const skipped=Object.entries(r.skipped||{}).map(([k,v])=>countLabel(v)+' '+k).join('; ');$('sender-count-status').textContent='Vorschau: '+countLabel(r.works)+' Folgen in '+countLabel(r.shows)+' Sendungen würden abgelegt'+(r.examples&&r.examples.length?' (z. B. '+r.examples.slice(0,4).map(x=>x.title+' '+x.works).join(', ')+')':'')+'. Bereits so abgelegt: '+countLabel(r.filed_now)+'.'+(skipped?' Bleibt offen: '+skipped+'.':'');return r;}
if($('sender-count-preview'))$('sender-count-preview').onclick=e=>busy(e.currentTarget,senderCountPreview);
// 0.6.338 (Björn 9.12.): Ergebnis der einmaligen Berichtigung fremder Kennungen und ihre Rücknahme
async function foreignIdentitiesStatus(){const out=$('foreign-identities-status');if(!out)return;try{const r=await api('foreign-identities');const b=$('foreign-identities-undo'),f=$('foreign-films-undo');if(!r.done){out.textContent='Der Lauf steht noch aus (startet kurz nach dem Programmstart).';if(b)b.disabled=true;if(f)f.disabled=true;return r;}out.textContent='Zurückgenommen: '+countLabel(r.retracted||0)+' Werke, auf „Musik“ berichtigt: '+countLabel(r.musical||0)+(r.films_done?', fremde Film-Kennungen zurückgenommen: '+countLabel(r.films||0):'')+'.'+(r.undone!==undefined?' Berichtigung zurückgenommen ('+countLabel(r.undone)+' Werke).':' Noch zurücksetzbar: '+countLabel(r.restorable||0)+(r.films_restorable?' Sendungen/Folgen und '+countLabel(r.films_restorable)+' Filme':'')+'.')+(r.films_undone!==undefined?' Film-Berichtigung zurückgenommen ('+countLabel(r.films_undone)+').':'');if(b)b.disabled=!r.restorable;if(f)f.disabled=!r.films_restorable;foreignRoundStatus(r);return r;}catch(e){out.textContent='';}}
// 0.6.368 (Björn 10.12.2026): sechs weitere Kennungen und ergänzte Schlussklammern – eigene Zeile, eigene Rücknahmen.
function foreignRoundStatus(r){const out=$('foreign-round-status');if(!out)return;const a=r.round||{},k=r.brackets||{},x=$('foreign-round-undo'),y=$('episode-brackets-undo');out.textContent=(a.done?'Zurückgenommen: '+countLabel(a.retracted||0)+' Werke'+(a.undone!==undefined?' (Berichtigung zurückgenommen: '+countLabel(a.undone)+')':', noch zurücksetzbar: '+countLabel(a.restorable||0))+'.':'Der Lauf steht noch aus.')+(k.done?' Klammern ergänzt: '+countLabel(k.healed||0)+(k.undone!==undefined?' (zurückgenommen: '+countLabel(k.undone)+')':'')+'.':'');if(x)x.disabled=!a.restorable;if(y)y.disabled=!k.restorable;const s=r.round2||{},z=$('foreign-round2-undo');if(s.done)out.textContent+=' „Starting Point“ (KiKA): '+countLabel(s.retracted||0)+' Werke zurückgenommen'+(s.undone!==undefined?' (Berichtigung zurückgenommen: '+countLabel(s.undone)+')':', noch zurücksetzbar: '+countLabel(s.restorable||0))+'.';if(z)z.disabled=!s.restorable;const t=r.round3||{},w=$('foreign-round3-undo');if(t.done&&(t.retracted||t.undone!==undefined))out.textContent+=' REV, Starting Point, Découverte (weitere Kennung): '+countLabel(t.retracted||0)+' Werke zurückgenommen'+(t.undone!==undefined?' (Berichtigung zurückgenommen: '+countLabel(t.undone)+')':', noch zurücksetzbar: '+countLabel(t.restorable||0))+'.';if(w)w.disabled=!t.restorable;const g=r.merged||{},v=$('merged-films-undo');if(g.done&&(g.dissolved||g.undone!==undefined))out.textContent+=' Zusammengelegte Film-Einträge: '+countLabel(g.dissolved||0)+' gelöst ('+countLabel(g.offers||0)+' Angebote neu eingelesen)'+(g.undone!==undefined?' (zurückgenommen: '+countLabel(g.undone)+')':', noch zurücksetzbar: '+countLabel(g.restorable||0))+'.';if(v)v.disabled=!g.restorable;const q=r.round4||{},u=$('foreign-round4-undo');if(q.done&&(q.retracted||q.undone!==undefined))out.textContent+=' ARTE-Beiträge mit fremder Kennung: '+countLabel(q.retracted||0)+' Werke zurückgenommen'+(q.undone!==undefined?' (Berichtigung zurückgenommen: '+countLabel(q.undone)+')':', noch zurücksetzbar: '+countLabel(q.restorable||0))+'.';if(u)u.disabled=!q.restorable;const p=r.pairs||{},o=$('film-pairs-undo');if(p.done&&(p.merged||p.undone!==undefined))out.textContent+=' Doppelte Filme: '+countLabel(p.merged||0)+' Paare zusammengelegt'+(p.undone!==undefined?' (zurückgenommen: '+countLabel(p.undone)+')':', noch zurücksetzbar: '+countLabel(p.restorable||0))+'.';if(o)o.disabled=!p.restorable;}
// 0.6.348 (BEFUND-06347 H3): zwei Schaltflächen – die Rücknahme der drei Filme hob sonst auch die Serien-Berichtigung von 0.6.338 auf.
function foreignUndoButton(id,part,question){const el=$(id);if(!el)return;el.onclick=e=>{if(!confirm(question))return;const b=e.currentTarget;let ok=false;Promise.resolve(busy(b,async()=>{const r=await api('foreign-identities-undo',{part});$(part==='round'||part==='round2'||part==='round3'||part==='brackets'||part==='merged'||part==='round4'||part==='pairs'?'foreign-round-status':'foreign-identities-status').textContent=r.text;ok=true;})).finally(()=>{if(ok)b.disabled=true;});};}
foreignUndoButton('foreign-identities-undo','series','Berichtigung der Sendungen zurücknehmen? Die Werke bekommen die frühere Kennung und das frühere Genre zurück. Die drei Filme bleiben berichtigt.');foreignUndoButton('foreign-films-undo','films','Berichtigung der drei Filme zurücknehmen? Sie bekommen die frühere Kennung zurück. Die Sendungen bleiben berichtigt.');foreignUndoButton('foreign-round-undo','round','Berichtigung der sechs Sendungen zurücknehmen? Die Werke bekommen die frühere Kennung zurück.');foreignUndoButton('foreign-round2-undo','round2','Berichtigung von „Starting Point“ zurücknehmen? Die KiKA-Beiträge bekommen die frühere Kennung zurück.');foreignUndoButton('foreign-round3-undo','round3','Berichtigung von REV, Starting Point und Découverte zurücknehmen? Die Beiträge bekommen die frühere Kennung zurück.');foreignUndoButton('foreign-round4-undo','round4','Berichtigung der ARTE-Beiträge zurücknehmen? Die Beiträge bekommen die frühere Kennung zurück.');foreignUndoButton('film-pairs-undo','pairs','Zusammenlegen der fünf Film-Paare zurücknehmen? Die Filme stehen danach wieder als je zwei Einträge da.');foreignUndoButton('merged-films-undo','merged','Lösen der acht Film-Einträge zurücknehmen? Die Angebote ziehen wieder in den früheren Film-Eintrag, auch wenn sie inzwischen neu erkannt wurden.');foreignUndoButton('episode-brackets-undo','brackets','Ergänzte Klammern zurücknehmen? Die Folgetitel stehen danach wieder ohne schließende Klammer da.');if($('foreign-identities-status'))foreignIdentitiesStatus();
if($('sender-count-undo'))$('sender-count-undo').onclick=e=>{if(!confirm('Senderzählung ausschalten und die so abgelegten Folgen wieder in „Prüfen“ stellen?'))return;busy(e.currentTarget,async()=>{const r=await api('sender-count-undo',{});$('sender_count').checked=false;$('sender-count-status').textContent=r.text;});};
if($('db-episodes-undo'))$('db-episodes-undo').onclick=e=>{const n=latestDbEpisodes?.works_now??latestDbEpisodes?.confirmed??0;if(!confirm('Nachprüfung über TVDB/TMDB ausschalten und bisher '+countLabel(n)+' so bestätigte Folgen zurücknehmen?\n\nEin erneutes Einschalten prüft dieselben Sendungen erst nach 30 Tagen wieder.'))return;busy(e.currentTarget,async()=>{const r=await api('db-episodes-undo',{});$('db_episodes').checked=false;notice(r.text||'Ausgeschaltet.');await refresh();});};
$('config').onsubmit=e=>{e.preventDefault();busy(e.submitter,async()=>{await api('settings',{tmdb:$('tmdb').value,omdb:$('omdb').value,tvdb:$('tvdb').value,tvdb_pin:$('tvdb_pin').value,fanart:$('fanart').value,fanart_personal:$('fanart_personal').value,auto_catalog:$('auto_catalog').checked,auto_metadata:$('auto_metadata').checked,scan_priority:$('scan_priority').value,complete_series:$('complete_series').checked,metadata_workers:Number($('metadata_workers').value),episode_workers:Number($('episode_workers').value),sender_direct_lookup:$('sender_direct_lookup').checked,live_subtitles:$('live_subtitles').checked,fernsehserien:$('fernsehserien').checked,fs_episodes:$('fs_episodes').checked,db_episodes:$('db_episodes').checked,sender_count:$('sender_count')?$('sender_count').checked:undefined,library_dirs:$('library_dirs').value});$('tmdb').value=$('omdb').value=$('tvdb').value=$('tvdb_pin').value=$('fanart').value=$('fanart_personal').value='';notice('Einstellungen gespeichert.');await refresh();});};
$('clear-keys').onclick=e=>busy(e.target,async()=>{await api('settings',{clear_tmdb:true,clear_omdb:true,clear_tvdb:true,clear_tvdb_pin:true,clear_youtube:true,clear_fanart:true,clear_fanart_personal:true});await refresh();});
const labels={queued:'Wartet',downloading:'Wird heruntergeladen',tagging:'Spuren prüfen & Metadaten einbetten',done:'Fertig',error:'Fehler',cancelled:'Abgebrochen',interrupted:'Durch Neustart unterbrochen',remote:'Auf anderem System',expired:'Offline-Zeitraum abgelaufen · Datei entfernt',removed:'Offline-Kopie gelöscht'};
function renderRuntime(r){const host=$('runtime-details');host.replaceChildren();for(const k of ['python','ffmpeg','ffprobe']){const t=r[k],box=el('div',undefined,'runtime-item');box.append(el('strong',k+' · '+(t.ok?'Bereit':t.error)),el('p',t.path||'Kein verwendbarer Pfad'),el('small',t.version||''));if(t.failed_candidates?.length)box.append(el('p','Nicht startbar: '+t.failed_candidates.map(x=>x.path).join(', ')));host.append(box);}}
$('recheck-tools').onclick=e=>busy(e.target,async()=>renderRuntime(await api('tools')));
let refreshing=false,appStopped=false;
// 0.5.86: while a video plays in the player, the page behind it does not reload its state every 2.5 s
// (rebuilding lists and tables costs the browser and the local service time the video needs).
const playerOpen=()=>!!document.getElementById('player')?.open;
async function refresh(){if(refreshing||appStopped||playerOpen())return;refreshing=true;try{const d=await api('state');const finished=d.jobs.filter(j=>j.state==='done').map(j=>j.id).join(':');if(finished!==completedRevision){completedRevision=finished;catalogRevision='';}latestSettings=d.settings;{const sp=(d.settings.storage_problems||[]).map(x=>x.text).join(' ');if(sp&&sp!==window.atlasStorageProblem)notice(sp,'error');window.atlasStorageProblem=sp;}{const m=d.maintenance||{},text=m.phase==='running'||m.phase==='failed'?m.text||'':'',key=m.phase+':'+(m.started||'');if(text&&key!==window.atlasMaintenanceShown&&!window.atlasStorageProblem){window.atlasMaintenanceShown=key;notice(text,m.phase==='failed'?'error':'info','maintenance');}else if(!text&&noticeSource==='maintenance')notice('');}renderServer(d.server||{});{const lh=(d.server||{}).legacy_hint||'';if(lh&&!window.atlasLegacyShown&&!window.atlasStorageProblem){window.atlasLegacyShown=true;notice(lh,'error');}}if(lastArtwork!==(d.artwork_checked||0)){lastArtwork=d.artwork_checked||0;catalogRevision='';}renderImdb(d.imdb);providerPauses=d.provider_pauses||{};renderMetadata(d.metadata,d.settings,providerPauses);if((d.metadata?.checked_session||0)!==lastMetadataChecks){lastMetadataChecks=d.metadata?.checked_session||0;catalogRevision='';}if((d.server||{}).legacy_hint)$('metadata-status').append(el('small',d.server.legacy_hint,'atlas-current-warning atlas-legacy-hint'));if(d.maintenance?.phase==='running')$('metadata-status').append(el('small','Datenbank wird einmalig vorbereitet (seit '+Math.max(1,Math.round((Date.now()/1000-(d.maintenance.started||Date.now()/1000))/60))+' min) · Erkennung startet danach.','atlas-current-warning'));if(d.reclassification?.phase==='running')$('metadata-status').append(el('small','Neuklassifizierung läuft · '+countLabel(d.reclassification.processed)+' Werke verarbeitet. Die Restlaufzeit kann vorübergehend schwanken.','atlas-current-warning'));$('connection-status').hidden=true;catalogProgress(d.catalog);if(!$('config').contains(document.activeElement)){$('auto_catalog').checked=d.settings.auto_catalog;$('auto_metadata').checked=d.settings.auto_metadata;$('scan_priority').value=d.settings.scan_priority||'balanced';$('complete_series').checked=d.settings.complete_series!==false;$('metadata_workers').value=String(d.settings.metadata_workers||2);$('episode_workers').value=String(d.settings.episode_workers||2);$('sender_direct_lookup').checked=d.settings.sender_direct_lookup!==false;$('live_subtitles').checked=d.settings.live_subtitles===true;$('fernsehserien').checked=d.settings.fernsehserien!==false;$('fs_episodes').checked=d.settings.fs_episodes!==false;$('db_episodes').checked=d.settings.db_episodes!==false;if($('sender_count'))$('sender_count').checked=d.settings.sender_count===true;}renderRuntime(d.runtime);renderMesh(d.mesh,d.settings);$('tools').textContent=d.tools.ffmpeg&&d.tools.ffprobe?'● FFmpeg & ffprobe bereit':'○ Werkzeugprüfung: Einstellungen öffnen';$('jobcount').textContent=d.jobs.filter(j=>['queued','downloading','tagging'].includes(j.state)).length;if(document.activeElement!==$('download_dir'))$('download_dir').value=d.settings.download_dir;if(document.activeElement!==$('library_dirs'))$('library_dirs').value=(d.settings.library_dirs||[]).join('\n');$('key-state').textContent='TMDB: '+(d.settings.tmdb_set?'hinterlegt':'nicht eingerichtet')+' · OMDb: '+(d.settings.omdb_set?'hinterlegt':'nicht eingerichtet')+' · TVDB: '+(d.settings.tvdb_set?'hinterlegt':'nicht eingerichtet')+' · TVDB-PIN: '+(d.settings.tvdb_pin_set?'hinterlegt':'nicht hinterlegt')+' · Fanart.tv: '+(d.settings.fanart_set?'hinterlegt':'nicht eingerichtet')+' · YouTube: '+(d.settings.youtube_set?'hinterlegt':'nicht eingerichtet');if(document.activeElement?.closest('.job-file-missing'))return;renderQueue(d.jobs,d.server||{});}finally{refreshing=false;}}
function connectionError(e){$('connection-status').textContent=e.message+' Letzter Versuch: '+new Date().toLocaleTimeString('de-DE');$('connection-status').hidden=false;}
let logPaused=false,logBusy=false;
async function refreshLog(){if(appStopped||playerOpen()||logBusy||logPaused||$('logs').hidden)return;logBusy=true;try{const d=await api('logs');const box=$('live-log'),atEnd=box.scrollTop+box.clientHeight>=box.scrollHeight-40;box.textContent=d.text?d.text.split('\n').map(line=>{try{const r=JSON.parse(line),{time,level,event,traceback,...details}=r;return time+'  '+level+'  '+event+'\n'+JSON.stringify(details,null,2)+(traceback?'\n'+traceback:'');}catch{return line;}}).join('\n\n'):'Noch keine Ereignisse.';if(atEnd)box.scrollTop=box.scrollHeight;$('log-status').textContent='Aktualisiert: '+new Date().toLocaleTimeString('de-DE')+' · letzte 400 Zeilen · Zeitstempel im Log: UTC';}catch(e){$('log-status').textContent=e.message;}finally{logBusy=false;}}
$('pause-log').onclick=()=>{logPaused=!logPaused;$('pause-log').textContent=logPaused?'Live-Ansicht fortsetzen':'Ansicht pausieren';if(!logPaused)refreshLog();};
$('export-log').onclick=e=>busy(e.target,async()=>{const r=await request('diagnostics',undefined,180000);if(!r.ok)throw Error('Diagnoseexport fehlgeschlagen');const url=URL.createObjectURL(await r.blob()),a=el('a');a.href=url;a.download='MediathekAtlas_Diagnose_'+new Date().toISOString().replace(/[:.]/g,'-')+'.zip';a.click();setTimeout(()=>URL.revokeObjectURL(url),10000);});
renderTree([]);refresh().catch(connectionError);setInterval(()=>{refresh().catch(connectionError);refreshLog();},2500);

function renderMetadata(m={},settings={},pauses={}){
 const labels={checking:'Prüft gerade',result:'Letztes Ergebnis',waiting:'Wartet auf fällige Einträge',paused:'Pausiert',error:'Abgleichfehler'};
 const outcomes={matched:'Vollständig zugeordnet',identified:'Werk erkannt – Folge offen',review:'Zuordnung prüfen',retry:'Wiederholung vorgesehen'};
 const current=$('metadata-status');
 current.replaceChildren();
 const name=el('strong',(labels[m.phase]||'Sucht die nächste fällige Prüfung …')+(m.title?' · '+m.title:''),'atlas-current-title');
 name.title=name.textContent;
 const summary=el('small',(m.outcome?outcomes[m.outcome]+' · ':'')+countLabel(m.checked_session||0)+' Abgleiche seit Start');
 current.append(name,summary);
 const warnings=visibleWarnings(m.warnings);
 if(warnings.length||m.error)current.append(el('small',warnings.join(' ')+' '+(m.error||''),'atlas-current-warning'));
 const host=$('provider-status');host.replaceChildren();host.className='atlas-provider-grid';
 const providers=[
  ['TMDB',pauses.tmdb?.paused?'Netzwerkpause · '+Math.ceil(pauses.tmdb.remaining_seconds/60)+' Min.':settings.tmdb_set?'Eingerichtet':'Kein Schlüssel',!!settings.tmdb_set&&!pauses.tmdb?.paused],
  ['TVDB',settings.tvdb_set?'Eingerichtet':'Kein Schlüssel',!!settings.tvdb_set],
  ['OMDb',pauses.omdb?.paused?'Pausiert: '+({key:'Schlüssel abgelehnt',inactive:'Schlüssel nicht aktiviert',auth:'Zugang abgelehnt',limit:'Anfragelimit',network:'Netzwerk',response:'Ungültige Antwort'}[pauses.omdb.reason]||'Anbieterfehler')+' · '+Math.ceil(pauses.omdb.remaining_seconds/60)+' Min.':settings.omdb_set?'Eingerichtet':'Kein Schlüssel',!!settings.omdb_set&&!pauses.omdb?.paused],
  ['Wikidata',pauses.wikidata?.paused?'Netzwerkpause · '+Math.ceil(pauses.wikidata.remaining_seconds/60)+' Min.':'Kostenlose Rückfallquelle',!pauses.wikidata?.paused],
  ['IMDb',imdbReady?'Lokales Archiv bereit':'Archiv nicht bereit',imdbReady]
 ];
 for(const [label,status,good] of providers){
   const cell=el('span',undefined,'atlas-provider'+(good?' enabled':''));
   cell.append(el('strong',label),el('small',status));host.append(cell);
 }
 const checked=(m.provider_checks||[]).filter(x=>x.status!=='not_configured'&&x.status!=='paused').map(x=>x.provider+': '+(x.status==='error'?'Fehler':x.status==='negative_cache'?'Nichttreffer-Cache':x.count+' Treffer'));
 if(checked.length)host.append(el('small','Letzte Abfragen'+(m.from_cache?' · Cache':'')+': '+checked.join(' · '),'atlas-provider-last'));
 if(!settings.auto_metadata)host.append(el('small','Automatischer Abgleich ausgeschaltet','atlas-provider-last'));
}
$('collection-filter').onchange=()=>{filters.kind=$('collection-filter').value==='cinema'?'movie':$('collection-filter').value==='series'?'series':filters.kind;filters.show='';filters.genre='';offset=0;loadCatalog().catch(e=>notice(e.message,'error'));};
$('download-filter').onchange=$('state-filter').onchange=$('sort-filter').onchange=()=>{offset=0;loadCatalog().catch(e=>notice(e.message,'error'));};
$('priority-metadata').onclick=e=>busy(e.target,async()=>{const d=await api('metadata-priority',{ids:items.map(x=>x.work_id),show:filters.show});notice(d.queued+' Einträge priorisiert.'+(d.enabled?'':' Bitte automatischen Metadatenabgleich in Einstellungen einschalten.'));});
let seriesPlan=null,seriesShow='';
async function openSeries(show){try{seriesShow=show;seriesPlan=await api('series-plan',{show});$('series-confirmed').checked=false;$('series-summary').textContent=seriesPlan.eligible.length+' Folgen ladbar · '+seriesPlan.skipped.length+' ausgelassen';const host=$('series-plan');host.replaceChildren();for(const x of seriesPlan.eligible){const n=el('div',undefined,'batch-row'),check=el('input');check.type='checkbox';check.checked=true;check.value=x.id;check.setAttribute('aria-label','S'+x.season+'E'+x.episode+' auswählen');check.onchange=updateSeriesSelection;n.append(check);n.append(el('strong','S'+String(x.season).padStart(2,'0')+'E'+String(x.episode).padStart(2,'0')+' · '+x.title),el('p',x.target));if(x.source?.available_until)n.append(el('small',availabilityLabel(x.source)));host.append(n);}if(seriesPlan.skipped.length){const details=el('details');details.append(el('summary','Ausgelassene Folgen anzeigen'));for(const x of seriesPlan.skipped)details.append(el('p',x.title+' · '+x.reason));host.append(details);}$('series-all').checked=!!seriesPlan.eligible.length;updateSeriesSelection();$('series-dialog').showModal();}catch(e){notice(e.message,'error');}}
$('series-close').onclick=()=>$('series-dialog').close();
$('series-submit').onclick=e=>busy(e.target,async()=>{if(!$('series-confirmed').checked)throw Error('Bitte Folgen und Zielnamen zuerst prüfen und bestätigen.');const d=await api('series-download',{show:seriesShow,fingerprint:seriesPlan.fingerprint,ids:[...document.querySelectorAll('#series-plan input:checked')].map(x=>x.value),confirmed:true});$('series-dialog').close();notice(d.queued+' Folgen in die Downloadwarteschlange aufgenommen.');await refresh();});

setInterval(()=>{if(!appStopped&&legacyOpen())loadTree().catch(()=>{});},30000);

$('mesh-config').onsubmit=e=>{e.preventDefault();busy(e.submitter,async()=>{await api('settings',{mesh_dir:$('mesh_dir').value.trim(),mesh_name:$('mesh_name').value.trim(),mesh_init:$('mesh_init').checked});$('mesh_init').checked=false;notice($('mesh_dir').value.trim()?'Verbund gespeichert. Der Ordner wird geprüft.':'Verbund ausgeschaltet.');await refresh();});};
let meshServer={};
let meshShareKey='',meshServicePort=0,meshTailscale='';
function meshAddress(){
 const text=$('mesh-address').value.trim();
 let u;
 try{u=new URL(text);}catch{throw Error('Bitte eine gültige NAS-Dienstadresse angeben (z. B. http://192.168.1.10:8730).');}
 if(!['http:','https:'].includes(u.protocol)||!u.hostname||u.username||u.password||u.search||u.hash||u.pathname!=='/')
    throw Error('Nur eine HTTP(S)-Basisadresse ohne Pfad, Login-Daten oder Schlüssel eingeben.');
 return u.origin;
}
function updateMeshCode(){
 if(!meshShareKey)return;
 try{
   const address=meshAddress();
   $('mesh-code').value=address+'#'+meshShareKey;
   $('mesh-code-hint').textContent='Diesen vollständigen Code im anderen MediathekAtlas einfügen.'+
     (meshTailscale?' Tailscale-Alternative: http://'+meshTailscale+':'+meshServicePort+' (bei Bedarf oben eintragen).':'');
 }catch(e){$('mesh-code').value='';$('mesh-code-hint').textContent=e.message;}
}
function showMeshCode(d){
 meshShareKey=d.key||'';meshServicePort=d.port;meshTailscale=d.tailscale||'';
 // Never use location.origin: when opened through DSM/QTS (5001/8080)
 // that port is often NOT the MediathekAtlas HTTP endpoint.
 if(!$('mesh-address').value.trim()){
   const host=location.hostname.includes(':')?'['+location.hostname+']':location.hostname;
   $('mesh-address').value='http://'+host+':'+d.port;
 }
 $('mesh-code-box').hidden=false;updateMeshCode();
}
$('mesh-address').oninput=updateMeshCode;
$('mesh-share').onclick=e=>busy(e.target,async()=>{const d=await api('mesh-direct',{action:'share'});showMeshCode(d);await refresh();});
$('mesh-rotate').onclick=e=>busy(e.target,async()=>{
 if(!confirm('Wirklich einen neuen Verbundschlüssel erzeugen? Alle bisher verbundenen Mac-/NAS-Geräte müssen anschließend den neuen Verbindungscode erhalten. Die Verbunddaten bleiben erhalten.'))return;
 const d=await api('mesh-direct',{action:'rotate',confirmed:true});
 showMeshCode(d);notice('Neuer Verbundschlüssel erstellt. Bitte den neuen Code auf allen anderen Geräten erneut einfügen.');await refresh();
});
$('mesh-copy').onclick=async()=>{try{await navigator.clipboard.writeText($('mesh-code').value);notice('Verbindungscode kopiert.');}catch{$('mesh-code').select();notice('Bitte mit Cmd/Strg+C kopieren.');}};
$('mesh-connect').onclick=e=>busy(e.target,async()=>{const d=await api('mesh-direct',{action:'connect',code:$('mesh-peer-code').value.trim()});$('mesh-peer-code').value='';notice('Verbunden mit „'+(d.peer||'Gegenstelle')+'“. Der Abgleich läuft alle 30 Sekunden. Weitere Systeme lassen sich genauso hinzufügen.');await refresh();});
$('mesh-off').onclick=e=>busy(e.target,async()=>{await api('mesh-direct',{action:'unshare'});$('mesh-code-box').hidden=true;notice('Freigabe beendet. Andere Systeme können sich nicht mehr mit diesem System verbinden.');await refresh();});
function renderPeer(m={},settings={}){$('mesh-off').hidden=!settings.mesh_shared;$('mesh-rotate').hidden=!settings.mesh_shared||!meshServer.network;$('mesh-share').textContent=settings.mesh_shared?'Verbindungscode anzeigen':'Dieses System freigeben';const host=$('peer-status');host.replaceChildren();
const states={};for(const p of m.peers||[])states[p.url]=p;
if(settings.mesh_shared)host.append(el('p','● Freigegeben: Andere Systeme können sich mit dem Verbindungscode dieses Systems verbinden.'));
for(const url of settings.mesh_peers||[]){const p=states[url]||{};const row=el('div',undefined,'peer-row');const when=t=>new Date(t*1000).toLocaleTimeString('de-DE');
 row.append(el('span',p.error?'⚠ '+url+': '+p.error+(p.last?' · zuletzt erfolgreich '+when(p.last):''):p.time?'● Verbunden mit „'+p.peer+'“ ('+url+') · Version '+(p.peer_version||'?')+' · letzter Abgleich '+when(p.time)+' · '+p.received+' empfangen, '+p.sent+' gesendet':'◌ Verbindung zu '+url+' wird aufgebaut …'));
 const rm=el('button','Entfernen');rm.type='button';rm.onclick=()=>busy(rm,async()=>{await api('mesh-direct',{action:'remove',url});notice('Verbindung zu '+url+' entfernt.');await refresh();});row.append(rm);host.append(row);}}
function meshDownloadLabel(m){if(!m)return '';return ({loading:'↓ Wird auf „'+m.name+'“ geladen · ',local:'✓ Auf „'+m.name+'“ geladen, hier vorhanden · ',transfer:'✓ Auf „'+m.name+'“ geladen, MeshSync überträgt · ',remote:'✓ Auf „'+m.name+'“ vorhanden (Abos laden ihn hier nicht, von Hand möglich) · '})[m.state]||'';}
// 0.6.56: one-click Verbund over a cloud folder, savings and differing manual assignments.
// 0.6.385: Verbund-Schlüssel (Verschlüsselung der Ereignisdateien im Cloud-Ordner)
function showMeshSecret(code){$('mesh-secret-text').textContent=code||'';$('mesh-secret-box').hidden=!code;}
function renderMeshSecret(m={}){const e=m.encryption||{};const el2=$('mesh-secret-status');if(!el2)return;
 $('mesh-secret-show').hidden=!e.key;$('mesh-secret-remove').hidden=!e.key;$('mesh-secret-create').textContent=e.key?'Neuen Schlüssel erzeugen':'Schlüssel erzeugen';
 let t;if(!m.enabled)t=e.key?'Schlüssel eingetragen (Kennung '+e.fingerprint+'). Verbund ist aus.':'Kein Schlüssel eingetragen.';
 else if(!e.key)t='Nicht verschlüsselt: auf diesem Gerät ist kein Schlüssel eingetragen.';
 else if(e.on)t='Verschlüsselt (Kennung '+e.fingerprint+'). Alle Geräte im Verbund haben denselben Schlüssel.';
 else t='Noch nicht verschlüsselt (Kennung '+e.fingerprint+'): '+((e.missing||[]).length?'Schlüssel fehlt noch auf '+e.missing.map(n=>'„'+n+'“').join(', ')+'.':'wartet auf das nächste Lebenszeichen der anderen Geräte.');
 if((e.quiet||[]).length)t+=' Nicht berücksichtigt (seit über 30 Tagen still): '+e.quiet.map(n=>'„'+n+'“').join(', ')+'.';
 if((e.locked||[]).length)t+=' Nicht lesbar (anderer oder fehlender Schlüssel): '+e.locked.map(n=>'„'+n+'“').join(', ')+' – dort den Code dieses Geräts einfügen.';
 el2.textContent=t;}
$('mesh-secret-create').onclick=e=>busy(e.target,async()=>{const again=!$('mesh-secret-show').hidden;if(again&&!confirm('Neuen Verbund-Schlüssel erzeugen?\n\nAlle anderen Geräte brauchen danach den neuen Code. Bis dahin wird nicht verschlüsselt; schon verschlüsselte Dateien bleiben hier lesbar.'))return;const d=await api('mesh-secret',{action:'create',confirmed:again});showMeshSecret(d.code);notice('Verbund-Schlüssel erzeugt. Code kopieren und auf jedem anderen Gerät unter „Schlüssel eines anderen Geräts einfügen“ übernehmen.');await refresh();});
$('mesh-secret-show').onclick=e=>busy(e.target,async()=>{const d=await api('mesh-secret',{action:'show'});showMeshSecret(d.code);});
$('mesh-secret-copy').onclick=async()=>{try{await navigator.clipboard.writeText($('mesh-secret-text').textContent);notice('Schlüssel kopiert.');}catch(_){notice('Kopieren nicht möglich – bitte den Code markieren und kopieren.');}};
$('mesh-secret-set').onclick=e=>busy(e.target,async()=>{const d=await api('mesh-secret',{action:'set',code:$('mesh-secret-code').value.trim()});$('mesh-secret-code').value='';showMeshSecret('');notice('Verbund-Schlüssel übernommen (Kennung '+d.fingerprint+').');await refresh();});
$('mesh-secret-remove').onclick=e=>busy(e.target,async()=>{if(!confirm('Verbund-Schlüssel auf diesem Gerät entfernen?\n\nDanach schreibt kein Gerät des Verbunds mehr verschlüsselt.'))return;await api('mesh-secret',{action:'remove',confirmed:true});showMeshSecret('');notice('Verbund-Schlüssel entfernt.');await refresh();});
// 0.6.388: Rolle und Leitgerät
function renderMeshRole(m={}){const el2=$('mesh-role-status');if(!el2)return;
 if(!m.enabled){el2.textContent='Gilt, sobald der Verbund eingeschaltet ist.';return;}
 let t=m.role==='follow'?(m.follow?'Übernimmt nur: dieses Gerät sucht nichts selbst.':'Übernimmt nur – aber seit 24 Stunden lebt kein rechnendes Gerät, deshalb rechnet es vorerst selbst.'):'Rechnet mit.';
 t+=m.leading?' Dieses Gerät ist das Leitgerät für die Tagesläufe.':(m.leader?' Leitgerät für die Tagesläufe: „'+m.leader+'“.':'');
 const h=m.hauptstand||{};if(h.loading)t+=' Hauptstand wird eingespielt: '+countLabel(h.read||0)+' Einträge gelesen, '+countLabel(h.applied||0)+' übernommen.';else if(h.loaded)t+=' Hauptstand eingespielt ('+countLabel(h.applied||0)+' übernommen).';else if(h.locked)t+=' Hauptstand nicht lesbar: Verbund-Schlüssel fehlt.';
 el2.textContent=t;renderMeshPrune(m);}
function renderMeshPrune(m={}){const el=$('mesh-prune-status');if(!el)return;const p=m.prune||{};const mb=b=>Math.max(1,Math.round((b||0)/1048576))+' MB';
 const last=p.files?p:(p.last||null);let t=last&&last.files?'Zuletzt gelöscht: '+countLabel(last.files)+' Dateien, '+mb(last.bytes)+(last.at?' am '+new Date(last.at*1000).toLocaleDateString('de-DE'):'')+'.':'Noch nichts gelöscht.';
 if(last&&last.error)t+=' Abgebrochen: '+last.error;
 const why={off:'Ausgeschaltet.',direct:'Hält an: Direktverbindungen übertragen keinen Hauptstand.',no_snapshot:'Wartet: noch kein Hauptstand, der 30 Tage alt ist.',not_covered:'Wartet: ein Hauptstand deckt dieses Gerät noch nicht ab.',no_cursor:'Hält an: „'+(p.device||'?')+'“ meldet nicht, was es gelesen hat (ältere Version?).',unread:'Wartet, bis „'+(p.device||'?')+'“ die Dateien gelesen hat.',folder:'Verbundordner nicht lesbar.',nothing:'Nichts zu löschen.'}[p.blocked];
 if(why)t+=' '+why;el.textContent=t;}
$('mesh-prune').onchange=e=>busy(e.target,async()=>{await api('mesh-direct',{action:'prune',on:e.target.checked});notice(e.target.checked?'Alte Verbund-Dateien werden nach 30 Tagen gelöscht.':'Alte Verbund-Dateien bleiben erhalten.');await refresh();});
$('mesh-role').onchange=e=>busy(e.target,async()=>{await api('mesh-direct',{action:'role',role:e.target.value});notice(e.target.value==='follow'?'Dieses Gerät übernimmt jetzt nur noch.':'Dieses Gerät rechnet jetzt mit.');await refresh();});
$('mesh-genres-undo').onclick=e=>busy(e.target,async()=>{if(!confirm('Vom Verbund übernommene Genres zurücknehmen?\n\nDie betroffenen Werke sind danach wieder ohne Genre; der eigene Nachtrag beurteilt sie neu.'))return;const d=await api('mesh-genres-undo',{confirmed:true});notice(countLabel(d.works)+' Werke zurückgenommen.');await refresh();});
let meshSetupLoaded=0,meshLastConflicts=-1;
function meshFolderLabel(dir,folders){const f=(folders||[]).find(x=>x.path===dir);return f?f.label:'';}
async function loadMeshSetup(){meshSetupLoaded=Date.now();let d;try{d=await api('mesh-setup');}catch(e){$('mesh-quick-status').textContent=e.message;return;}
 if(document.activeElement!==$('mesh-quick-name'))$('mesh-quick-name').value=d.name||'';if(document.activeElement!==$('mesh-role'))$('mesh-role').value=d.role||'compute';if(document.activeElement!==$('mesh-prune'))$('mesh-prune').checked=d.prune!==false;const host=$('mesh-quick-buttons');host.replaceChildren();const active=meshFolderLabel(d.mesh_dir,d.folders);
 for(const f of d.folders||[]){const on=f.path===d.mesh_dir;const b=el('button',on?'✓ Verbunden über '+f.label:'Über '+f.label+' verbinden');b.type='button';b.className=on?'':'primary';b.disabled=on;b.title=f.path;
  b.onclick=()=>busy(b,async()=>{await api('mesh-direct',{action:'cloud',path:f.path,name:$('mesh-quick-name').value.trim()});notice('Verbund über '+f.label+' eingeschaltet. Jetzt auf den anderen Geräten ebenfalls „Über '+f.label+' verbinden“ wählen.');await loadMeshSetup();await refresh();});host.append(b);}
 if(active){const off=el('button','Verbund über '+active+' ausschalten');off.type='button';off.onclick=()=>busy(off,async()=>{if(!confirm('Verbund über '+active+' ausschalten?\n\nDieses System erkennt danach wieder alle Titel allein. Bereits übernommene Ergebnisse bleiben erhalten.'))return;await api('mesh-direct',{action:'folder-off'});notice('Verbund über '+active+' ausgeschaltet.');await loadMeshSetup();await refresh();});host.append(off);}
 $('mesh-quick-status').textContent=(d.folders||[]).length?(active?'Ordner: '+d.mesh_dir:'Gefunden: '+d.folders.map(f=>f.label).join(', ')+'. Es wird nur der Unterordner „MediathekAtlas-Verbund“ angelegt.'):'Auf diesem System wurde kein Cloud-Ordner (iCloud Drive, Dropbox, OneDrive, Google Drive, Synology Drive) gefunden. Auf einem NAS bitte MeshSync oder die Direktverbindung unten verwenden.';
 renderMeshConflicts(d.conflicts||[]);}
function renderMeshConflicts(list){const box=$('mesh-conflicts'),host=$('mesh-conflict-list');box.hidden=!list.length;host.replaceChildren();const show=m=>[m.title,m.year,m.kind==='series'&&m.season!=null?'S'+m.season+'E'+(m.episode??'?'):'',m.provider&&m.reference_id?m.provider+' '+m.reference_id:''].filter(Boolean).join(' · ');
 for(const c of list){const row=el('div',undefined,'peer-row');row.append(el('span','Hier: '+show(c.mine)+' — auf „'+c.system+'“: '+show(c.theirs)));
  for(const [label,action] of [['Eigene behalten','keep'],['Von „'+c.system+'“ übernehmen','adopt']]){const b=el('button',label);b.type='button';b.onclick=()=>busy(b,async()=>{await api('mesh-conflict',{work:c.work,action});notice(action==='keep'?'Eigene Zuordnung behalten.':'Zuordnung von „'+c.system+'“ übernommen.');await loadMeshSetup();});row.append(b);}
  host.append(row);}}
function meshSize(b){return b>=1048576?(b/1048576).toLocaleString('de-DE',{maximumFractionDigits:1})+' MB':Math.max(1,Math.round(b/1024))+' KB';}
function meshSavedLabel(s){if(!s)return '';const parts=[];if(s.results)parts.push(countLabel(s.results)+' Erkennungen');if(s.episodes)parts.push(countLabel(s.episodes)+' Episoden');if(s.episodes_skipped)parts.push(countLabel(s.episodes_skipped)+' Episodensuchen');if(s.genres)parts.push(countLabel(s.genres)+' Genres');return (parts.length?' · Seit dem Start von anderen Systemen übernommen statt selbst berechnet: '+parts.join(', '):'')+(s.older_rules?' · '+countLabel(s.older_rules)+' Ergebnisse älterer Versionen nicht übernommen (hier neu gesucht)':'');}
function renderMesh(m={},settings={}){renderPeer(m,settings);renderMeshSecret(m);renderMeshRole(m);
 const card=$('mesh-quick').closest('details');if(card&&!card.dataset.meshHooked){card.dataset.meshHooked='1';card.addEventListener('toggle',()=>{if(card.open)loadMeshSetup();});}
 if(card&&card.open&&(Date.now()-meshSetupLoaded>60000||(m.conflicts??0)!==meshLastConflicts))loadMeshSetup();meshLastConflicts=m.conflicts??0;
 $('mesh-summary').textContent=m.enabled?'Aktiv · '+(m.nodes||[]).length+' Systeme'+(m.conflicts?' · '+m.conflicts+(m.conflicts===1?' Abweichung':' Abweichungen'):''):'Aus · Erkennung zwischen Geräten teilen (iCloud, MeshSync, NAS)';if(!$('mesh-config').contains(document.activeElement)){$('mesh_dir').value=settings.mesh_dir||'';$('mesh_name').value=settings.mesh_name||'';}const host=$('mesh-nodes');host.replaceChildren();if(!m.enabled){$('mesh-status').textContent=m.error?'Verbund nicht verfügbar: '+m.error+' Dieses System erkennt bis dahin alle Titel allein.':(settings.mesh_dir||settings.mesh_shared||(settings.mesh_peers||[]).length?'Verbund wird eingerichtet …':'Verbund ist ausgeschaltet.');return;}$('mesh-status').textContent='Verbund aktiv · dieses System bearbeitet '+m.partitions+' von 256 Bereichen · '+countLabel(m.imported||0)+' Ergebnisse anderer Systeme übernommen'+(m.media_shared?' · Downloadordner liegt in einem MeshSync-Ordner und wird verteilt':' · Downloadordner liegt nicht in einem MeshSync-Ordner, Downloads bleiben auf diesem System')+(m.invalid?' · '+m.invalid+' ungültige Einträge übersprungen':'')+(m.importing?' · Übernahme läuft, weitere Ergebnisse folgen':'')+(m.backlog&&m.backlog.done===false?' · Bisherige Ergebnisse werden geteilt: '+countLabel(m.backlog.shared||0)+' übertragen, noch '+countLabel(m.backlog.left||0)+' Werke':'')+(m.backlog&&m.backlog.paused==='size'?' · Teilen bisheriger Ergebnisse angehalten: eigener Anteil am Verbundordner hat die Grenze von '+m.backlog.limit_mb+' MB erreicht (neue Ergebnisse werden weiter geteilt)':'')+(m.usage&&m.usage.files?' · Verbundordner '+meshSize(m.usage.total)+' in '+countLabel(m.usage.files)+' Dateien, davon dieses System '+meshSize(m.usage.own)+(m.compressed?' (komprimiert)':''):'')+meshSavedLabel(m.saved)+(m.waiting&&m.waiting.length?' · Warte auf noch nicht synchronisierte Dateien von: '+m.waiting.join(', '):'')+(m.conflicts?' · '+m.conflicts+(m.conflicts===1?' abweichende manuelle Zuordnung':' abweichende manuelle Zuordnungen')+' (siehe oben)':'');for(const n of m.nodes||[]){const age=n.age<120?'gerade eben':n.age<7200?'vor '+Math.round(n.age/60)+' Min.':'vor '+Math.round(n.age/3600)+' Std.';host.append(el('p',(n.self?'● ':n.active?'● ':'○ ')+n.name+(n.self?' (dieses System)':'')+' · '+(n.recognizing?(n.active?'erkennt mit':'nicht erreichbar, Bereiche verteilt'):'Erkennung ausgeschaltet')+(n.rate?' · '+n.rate+' Titel/Min.':'')+' · Version '+(n.version||'?')+(n.self||n.episodes?'':' · teilt noch keine Episoden (ältere Version)')+' · Lebenszeichen '+age,'muted'));}}
$('test-omdb').onclick=e=>busy(e.target,async()=>{$('omdb-test-result').textContent='OMDb wird direkt abgefragt …';try{const d=await api('test-omdb',{});$('omdb-test-result').textContent=d.message;}catch(error){$('omdb-test-result').textContent=error.message;}});

$('test-tvdb').onclick=e=>busy(e.target,async()=>{$('tvdb-test-result').textContent='TVDB wird direkt abgefragt …';try{const d=await api('test-tvdb',{});$('tvdb-test-result').textContent=d.message;}catch(error){$('tvdb-test-result').textContent=error.message;}});

// 0.6.46 (Björn: „aus Versehen beendet“): erst nachfragen; der Knopf sitzt in der Seitenleiste neben der Navigation.
$('quit-app').onclick=e=>{if(!confirm('MediathekAtlas wirklich beenden?\n\nLaufende Downloads und der Abgleich werden unterbrochen und beim nächsten Start fortgesetzt.'))return;busy(e.target,async()=>{await api('shutdown',{});appStopped=true;clearTimeout(treeRetry);notice('MediathekAtlas wurde beendet. Zum Weiterarbeiten die App einfach wieder starten; dieses Browserfenster kann geschlossen werden.');});};

let reviewRows=[],reviewOffset=0,reviewSequence=0,reviewSelection=new Set(),latestSettings={};
const reviewLabels={pending:'Vorgemerkt',retry:'Wiederholung',review:'Zu prüfen',identified:'Werk erkannt · Folge offen',matched:'Automatisch zugeordnet',manual:'Manuell bestätigt',format:'Beitrag einer Sendung · nicht abgeglichen'};
function selectionStatus(){$('review-selected').textContent=reviewSelection.size+' ausgewählt';$('review-priority').disabled=!reviewSelection.size;}
function readableMinutes(sec){const n=Number(sec);return Number.isFinite(n)&&n>0?(n/60).toLocaleString('de-DE',{maximumFractionDigits:1})+' Min.':null;}
function evidence(m){const values=[];if(m.provider)values.push('Quelle: '+m.provider);if(m.reference_id)values.push('ID: '+m.reference_id);if(Number.isFinite(m.similarity))values.push('Titelähnlichkeit: '+Math.round(m.similarity*100)+' % (keine Trefferwahrscheinlichkeit)');if(m.episode_verified)values.push('Episode abgeglichen');if(m.year_mismatch)values.push('Erscheinungsjahr widerspricht');if(m.runtime_mismatch)values.push('Laufzeit widerspricht');
if(m.video_role_needs_review||m.video_role){
  values.push('Videoformat: '+(m.video_role_needs_review?'Kurzvideo/Vollständigkeit unbestätigt':'Trailer/Ausschnitt/Extra'));
  if(m.source_duration_seconds)values.push('Angebot: '+readableMinutes(m.source_duration_seconds)+' ('+(m.source_runtime_source||'Sender-Katalogimport')+')');
  if(m.expected_runtime_seconds)values.push('Erwartet: '+readableMinutes(m.expected_runtime_seconds)+' ('+(m.expected_runtime_source||'Referenzquelle offen')+')');
  if(m.video_role_reason)values.push(m.video_role_reason);
}
if(m.reason)values.push(m.reason);return values.join(' · ')||'Noch keine externen Belege.';}
async function loadReview(){const sequence=++reviewSequence;try{const d=await api('review?'+new URLSearchParams({query:$('review-query').value,state:$('review-state').value,offset:reviewOffset}));if(sequence!==reviewSequence)return;reviewRows=d.items;reviewSelection.clear();$('review-all').checked=false;selectionStatus();$('review-count').textContent=d.total+' Einträge · Seite '+(Math.floor(reviewOffset/48)+1);$('review-prev').disabled=reviewOffset===0;$('review-next').disabled=reviewOffset+48>=d.total;const host=$('review-list');host.replaceChildren();if(!reviewRows.length)host.append(el('p','Keine Einträge für diese Auswahl.','empty'));
for(const item of reviewRows){const row=el('article',undefined,'review-row'),check=el('input');check.type='checkbox';check.setAttribute('aria-label','Auswählen: '+item.metadata.title);check.dataset.work=item.work_id;check.onchange=()=>{if(check.checked)reviewSelection.add(item.work_id);else reviewSelection.delete(item.work_id);selectionStatus();};const source=el('div'),target=el('div'),action=el('div');source.append(el('small','QUELLE'),el('h3',item.source.title),el('p',[item.source.topic,item.source.channel].filter(Boolean).join(' · ')));target.append(el('small','KATALOG'),el('h3',item.metadata.title),el('p',(kindLabels[item.metadata.kind]||'Noch unklar')+' · '+(item.metadata.year||'Jahr offen')+' · '+reviewLabels[item.state]),el('p',evidence(item.metadata),'muted'));if(item.metadata.kind==='series')target.append(el('p',item.metadata.episode_title||'Episode offen'));const suggestions=item.metadata.suggestions||[];if(suggestions.length)target.append(el('small',suggestions.length+' Vorschläge im Prüfdialog'));const button=el('button','Vergleichen & korrigieren');button.onclick=()=>edit(item);action.append(button);row.append(check,source,target,action);host.append(row);}}
catch(e){if(sequence===reviewSequence)$('review-count').textContent=e.message;}}
// 0.6.49: why works still have no kind (Film, Serie, Sendungsbeitrag) – per channel and Sendung, from the background sweep.
const unknownReasonLabels={suggestions:'Vorschlag könnte passen',suggestions_no_sendung:'Vorschlag, keine Sendung',suggestions_small_sendung:'Vorschlag, Sendung mit wenigen Werken',warnings:'Anbieterfehler, noch zu prüfen',deferred:'Anbieter pausiert',unchecked:'Noch nicht geprüft',requested:'Prüfung angefordert',series_rubric:'Serienrubrik ohne Seriennamen',no_offer:'Kein Angebot',state:'Bereits entschieden'};
function renderUnknownReasons(u){const box=$('unknown-reasons');if(!box)return;const per=u.remaining_channels||{},rows=Object.entries(per).map(([ch,r])=>[ch,Object.values(r).reduce((a,b)=>a+b,0),r]).sort((a,b)=>b[1]-a[1]);box.hidden=!rows.length&&!(u.remaining_topics||[]).length;if(box.hidden)return;
 const label=r=>unknownReasonLabels[r]||r;const host=$('unknown-reasons-channels');host.replaceChildren();
 for(const [ch,n,r] of rows.slice(0,30)){const tr=el('tr');tr.append(el('td',ch),el('td',countLabel(n)),el('td',Object.entries(r).sort((a,b)=>b[1]-a[1]).map(([k,v])=>label(k)+': '+countLabel(v)).join(' · ')));host.append(tr);}
 const topics=$('unknown-reasons-topics');topics.replaceChildren();for(const t of (u.remaining_topics||[]).slice(0,20)){const tr=el('tr');tr.append(el('td',t.topic||'–'),el('td',t.channel||'–'),el('td',countLabel(t.works)),el('td',label(t.reason)));topics.append(tr);}
 const parts=[];if(u.finished)parts.push('Letzte Einordnung '+new Date(u.finished*1000).toLocaleString('de-DE'));if(u.changed!=null)parts.push(countLabel(u.changed)+' Werke eingeordnet');const aside=u.set_aside||{};if(aside.suggestions)parts.push(countLabel(aside.suggestions)+' davon trotz unpassender Vorschläge');if(u.unknown_left!=null)parts.push(countLabel(u.unknown_left)+' noch offen');if(u.unknown_expired)parts.push(countLabel(u.unknown_expired)+' ohne aktives Angebot (abgelaufen, nicht mehr prüfbar)');
 $('unknown-reasons-status').textContent=parts.join(' · ')+'. „Auswahl erneut abgleichen“ hebt eine automatische Einordnung wieder auf.';}
const quotaPct=(n,of)=>of?(100*n/of).toLocaleString('de-DE',{minimumFractionDigits:1,maximumFractionDigits:1})+' %':'–';
// 0.6.318 (Björn 8.12.2026: „99,9 % Erkennungsrate für bekannte Dateien“): Erkennungsquote nur für zuordenbare Titel – lokal,
// Mediatheken gesamt und je Sender, mit offengelegten Regeln und der Arbeitsliste der häufigsten offenen Titel.
function renderQuota(q){
 let box=$('quota-box');
 if(!box){box=el('div',undefined,'atlas-quota');box.id='quota-box';const host=$('recognition-status').closest('details');if(host)host.before(box);else $('recognition-status').after(box);}
 const cat=q?.catalog,lk=q?.lokal;box.hidden=!cat&&!lk;if(box.hidden)return;
 const open=new Set([...box.querySelectorAll('details[open]')].map(d=>d.dataset.key));box.replaceChildren();
 box.append(el('h4','Erkennungsquote – nur zuordenbare Titel'));
 const table=(heads,rows)=>{const wrap=el('div',undefined,'table-scroll'),t=el('table'),hr=el('tr');for(const h of heads)hr.append(el('th',h));const th=el('thead');th.append(hr);const tb=el('tbody');for(const r of rows){const tr=el('tr',undefined,r.total?'total':'');for(const v of r.cells)tr.append(el('td',String(v)));tb.append(tr);}t.append(th,tb);wrap.append(t);return wrap;};
 const fold=(key,title,...nodes)=>{const d=el('details');d.dataset.key=key;d.open=open.has(key);d.append(el('summary',title),...nodes);return d;};
 const rows=[];
 if(lk)for(const [k,label] of [['movie','Lokale Filme'],['series','Lokale Serien'],['episode','Lokale Folgen (über ihre Serie)']]){const v=lk[k];if(v&&v.listed)rows.push({cells:[label,countLabel(v.assignable),countLabel(v.recognised),quotaPct(v.recognised,v.assignable),'–',countLabel(v.review),countLabel(v.open),countLabel(v.not_assignable)]});}
 if(cat){for(const [k,label] of [['movie','Mediatheken: Filme'],['series','Mediatheken: Serienfolgen']]){const v=cat.kinds[k];if(v&&v.assignable)rows.push({cells:[label,countLabel(v.assignable),countLabel(v.full),quotaPct(v.full,v.assignable-(v.single||0)),k==='series'?countLabel(v.partial):'–',countLabel(v.review),countLabel(v.open+(k==='movie'?v.partial:0)),k==='series'&&v.single?countLabel(v.single)+' Einzelbeiträge ohne Folgenliste':'–']});}
  rows.push({total:true,cells:['Mediatheken gesamt',countLabel(cat.total.assignable),countLabel(cat.total.full),quotaPct(cat.total.full,cat.total.assignable-(cat.total.single||0)),countLabel(cat.kinds.series.partial),countLabel(cat.total.review),countLabel(cat.total.open+cat.kinds.movie.partial),countLabel((cat.excluded.nonfiction||0)+(cat.excluded.series_without_genre||0))]});}
 box.append(table(['Bereich','Zuordenbar','Erkannt','Quote','Serie erkannt, Folge offen','Zu prüfen','Offen','Nicht gezählt'],rows));
 const rules=[];if(lk)rules.push(el('p','Lokal: '+lk.rules,'muted'));if(cat){rules.push(el('p','Mediatheken: '+cat.rules,'muted'));rules.push(el('p','Nicht gezählt bei den Mediatheken: '+countLabel(cat.excluded.nonfiction||0)+' Titel nur mit Sachgenre, '+countLabel(cat.excluded.series_without_genre||0)+' Serienfolgen ohne Genre.','muted'));}
 box.append(fold('rules','Nach welchen Regeln zählt „zuordenbar“?',...rules));
 if(cat&&cat.channels.length)box.append(fold('channels','Quote je Sender',table(['Sender','Zuordenbar','Erkannt','Quote','Filme','Serienfolgen','Serie erkannt, Folge offen','Einzelbeiträge ohne Folgenliste','Zu prüfen','Offen'],cat.channels.map(r=>({cells:[r.channel,countLabel(r.assignable),countLabel(r.full),quotaPct(r.full,r.assignable-(r.single||0)),quotaPct(r.movie.full,r.movie.assignable),quotaPct(r.series.full,r.series.assignable-(r.series.single||0)),countLabel(r.series.partial),countLabel(r.series.single||0),countLabel(r.review),countLabel(r.open+r.movie.partial)]})))));
 if(cat){const w=cat.worklist||{},parts=[];
  if((w.series_open||[]).length)parts.push(el('h5','Serien mit den meisten offenen Folgen (Serie noch nicht sicher erkannt)'),table(['Serie','Offene Folgen','davon zu prüfen'],w.series_open.map(r=>({cells:[r.title,countLabel(r.works),countLabel(r.review)]}))));
  if((w.episode_open||[]).length)parts.push(el('h5','Serie erkannt, Folge offen'),table(['Serie','Folgen ohne Staffel/Folge'],w.episode_open.map(r=>({cells:[r.title,countLabel(r.works)]}))));
  if((w.movies_open||[]).length)parts.push(el('h5','Offene Filme (zu prüfende zuerst)'),table(['Film','Jahr','Stand'],w.movies_open.map(r=>({cells:[r.title,r.year||'–',r.state==='review'?'zu prüfen':'offen']}))));
  if(parts.length)box.append(fold('worklist','Arbeitsliste: häufigste nicht zugeordnete, aber zuordenbare Titel',...parts));}
}
async function loadRecognition(){if(appStopped||$('review').hidden)return;try{const d=await api('recognition'),host=$('recognition-table'),total={channel:'Gesamt',works:0,matched:0,identified:0,format:0,review:0,open:0,clips:0,kinds:{}};host.replaceChildren();const pct=(n,of)=>of?(100*n/of).toLocaleString('de-DE',{maximumFractionDigits:1})+' %':'–';
 // 0.5.80: rate per media type (films, series) next to the channel's overall rate; clips/extras are only counted.
 const rate=k=>k?pct(k.matched+k.identified,k.works-k.format):'–';
 for(const r of d.channels){for(const k of ['works','matched','identified','format','review','open','clips'])total[k]+=r[k]||0;for(const [kind,v] of Object.entries(r.kinds||{})){const t=total.kinds[kind]||(total.kinds[kind]={works:0,matched:0,identified:0,format:0,review:0,open:0});for(const f in t)t[f]+=v[f]||0;}}
 for(const r of d.channels.length?[total,...d.channels]:[]){const tr=el('tr',undefined,r===total?'total':''),scan=r.works-r.format;for(const value of [r.channel,countLabel(r.works),countLabel(r.matched),countLabel(r.identified),countLabel(r.format),countLabel(r.review),countLabel(r.open),pct(r.matched+r.identified,scan),rate(r.kinds?.movie),rate(r.kinds?.series),countLabel(r===total?(total.kinds.unknown?.works||0):(r.kinds?.unknown?.works||0)),countLabel(r.clips||0)])tr.append(el('td',String(value)));host.append(tr);}
 const kinds=$('recognition-kinds');if(kinds){kinds.replaceChildren();for(const k of d.kinds||[]){const tr=el('tr');for(const value of [kindLabels[k.kind]||k.kind,countLabel(k.works),countLabel(k.matched),countLabel(k.identified),countLabel(k.format),countLabel(k.review),countLabel(k.open),k.kind==='other'?'– (wird nicht abgeglichen)':rate(k)])tr.append(el('td',String(value)));kinds.append(tr);}}
 renderUnknownReasons(d.unknown||{});renderQuota(d.quota||{});
 $('recognition-status').textContent=(d.computed_at&&d.loading?'Letzte Auswertung vom '+new Date(d.computed_at*1000).toLocaleString('de-DE')+'. ':'')+(d.error?'Auswertung fehlgeschlagen: '+d.error:d.loading?(d.channels.length?'Wird aktualisiert …':'Auswertung wird berechnet. Bei großen Katalogen dauert das einige Sekunden.'):'Stand der letzten Auswertung; aktualisiert höchstens alle 10 Minuten.');if(d.loading)setTimeout(loadRecognition,5000);}catch(e){notice(e.message,'error');}}
async function loadProviderStats(){if(appStopped||playerOpen()||$('review').hidden)return;try{const d=await api('provider-stats'),host=$('provider-table');host.replaceChildren();for(const r of d.rows){const tr=el('tr'),field=r.provider.toLowerCase(),sender=/Mediathek$/.test(r.provider),configured=r.provider==='IMDb Offline'?imdbReady:r.provider==='Wikidata'||sender||latestSettings[field+'_set'],paused=Boolean(providerPauses[field]?.paused);for(const value of [r.provider,paused?'Pause · '+Math.ceil(providerPauses[field].remaining_seconds/60)+' Min.':configured?(r.provider==='Wikidata'?'Rückfallquelle':sender?'Senderdaten · ohne Schlüssel':'Eingerichtet'):'Kein Zugang',r.checks,r.with_hits,r.candidates,r.errors,r.paused_skips,r.cached_skips||0,r.last_success?new Date(r.last_success*1000).toLocaleTimeString('de-DE'):'–'])tr.append(el('td',String(value)));host.append(tr);}}catch(e){notice(e.message,'error');}}
$('review-search').onsubmit=e=>{e.preventDefault();reviewOffset=0;loadReview();};$('review-state').onchange=()=>{reviewOffset=0;loadReview();};$('review-prev').onclick=()=>{reviewOffset=Math.max(0,reviewOffset-48);loadReview();};$('review-next').onclick=()=>{reviewOffset+=48;loadReview();};$('review-all').onchange=()=>{reviewSelection=new Set($('review-all').checked?reviewRows.map(x=>x.work_id):[]);for(const c of $('review-list').querySelectorAll('input[type=checkbox]'))c.checked=$('review-all').checked;selectionStatus();};$('review-priority').onclick=e=>busy(e.target,async()=>{const d=await api('metadata-priority',{ids:[...reviewSelection]});notice(d.queued+' Einträge für den Abgleich priorisiert.'+(d.enabled?'':' Automatischen Abgleich in Einstellungen einschalten.'));});
setInterval(loadProviderStats,5000);

function updateSeriesSelection(){const boxes=[...document.querySelectorAll('#series-plan input[type=checkbox]')],n=boxes.filter(x=>x.checked).length;$('series-submit').disabled=!n;$('series-submit').textContent=n+' Folgen herunterladen';$('series-all').checked=!!boxes.length&&n===boxes.length;$('series-all').indeterminate=n>0&&n<boxes.length;$('series-confirmed').checked=false;}
$('series-all').onchange=()=>{document.querySelectorAll('#series-plan input').forEach(x=>x.checked=$('series-all').checked);updateSeriesSelection();};

let imdbReady=false;
function imdbDate(seconds){return seconds&&Number.isFinite(Number(seconds))?new Date(Number(seconds)*1000).toLocaleString('de-DE'):'nicht gespeichert';}
function renderImdb(s={}){
 imdbReady=!!s.ready;
 const phases={waiting:'Erstimport steht an',downloading:'Datensatz wird geladen',
   importing:'SQLite-Import',indexing:'Suchindizes werden erstellt',retrying:'Wiederhole unterbrochenen Download',ready:'Archiv bereit',
   error:'Aktualisierung fehlgeschlagen',waiting_space:'Wartet auf Speicherplatz (kein Download, das bisherige Archiv bleibt nutzbar)'};
 const phase=phases[s.phase]||'Nicht gestartet',last=imdbDate(s.updated),next=imdbDate(s.next_update);
 const busy=['downloading','retrying','importing','indexing'].includes(s.phase);
 const size=s.archive_bytes>0?(s.archive_bytes/1073741824).toLocaleString('de-DE',{maximumFractionDigits:2})+' GiB':'–';
 const staged=Array.isArray(s.staged_downloads)?s.staged_downloads:[];
 const cachedBytes=staged.reduce((n,x)=>n+(x.downloaded_bytes||0)+(x.partial_bytes||0),0);
 const cachedCount=staged.filter(x=>x.downloaded_bytes>0).length;
 const cachedInfo=cachedBytes?' · Zwischendaten '+(cachedBytes/1048576).toLocaleString('de-DE',{maximumFractionDigits:1})+' MiB ('+cachedCount+'/7 Dateien vollständig)':'';
 const status=phase+(s.dataset?' · '+s.dataset:'')+
  (['downloading','retrying'].includes(s.phase)?' · '+((s.received||0)/1048576).toFixed(1)+' MiB'+(s.total?' / '+(s.total/1048576).toFixed(1)+' MiB':''):'')+
  (s.phase==='importing'?' · '+countLabel(s.rows||0)+' Zeilen':'')+
  (s.updated?' · Letzter erfolgreicher Archivaufbau: '+last:' · Noch kein fertiges Archiv')+
  (s.next_update?' · Nächster Versuch: '+next:'')+
  (s.error?' · '+s.error:'')+(s.space_short?' · Zu wenig Platz für das nächste Update ('+(s.free_bytes/1e9).toLocaleString('de-DE',{maximumFractionDigits:1})+' GB frei, nötig etwa '+(s.update_space_bytes/1e9).toLocaleString('de-DE',{maximumFractionDigits:0})+' GB)':'')+cachedInfo;
 $('imdb-status').textContent=status;
 $('imdb-update').disabled=busy;
 const quick=$('imdb-dashboard-summary');
 if(quick)quick.textContent=s.updated?'Stand: '+last+(s.phase==='error'?' · Update fehlgeschlagen':''):'Noch kein fertiges Archiv';
 const info=$('imdb-dashboard-info');
 if(info){
   const paragraphs=[
     'Status: '+phase,
     s.updated?'Zuletzt erfolgreich erstellt: '+last:'Noch kein erfolgreicher Import',
     s.next_update?'Nächste Prüfung: '+next:'',
     s.archive_bytes?'Archivdatei: '+size:'',
     // 0.6.79: das Update baut das neue Archiv neben dem alten auf
     s.space_short?'Zu wenig Platz für das nächste Update: '+(s.free_bytes/1e9).toLocaleString('de-DE',{maximumFractionDigits:1})+' GB frei, nötig etwa '+(s.update_space_bytes/1e9).toLocaleString('de-DE',{maximumFractionDigits:0})+' GB. Das bisherige Archiv bleibt nutzbar.':'',
     cachedInfo?'Gespeicherte Download-Zwischenstände: '+cachedInfo.replace(/^ · /,''):'',
     s.error?'Letzter Fehler: '+s.error:''
   ].filter(Boolean);
   info.replaceChildren(...paragraphs.map(line=>el('div',line,'atlas-imdb-info-line')));
 }
 const settings=$('imdb-settings-summary');
 if(settings)settings.textContent=(s.ready?'7 IMDb-Datenarten · zuletzt aufgebaut '+last+' · '+size:'Noch kein vollständiges IMDb-Archiv')+
    (s.next_update?' · nächster Versuch '+next:'')+
    (s.phase==='error'?' · letzter Aktualisierungsversuch fehlgeschlagen':'');
 const entries=Array.isArray(s.datasets)?s.datasets:[];
 const signature=JSON.stringify([entries,staged]);
 for(const id of ['imdb-dataset-grid','imdb-settings-datasets']){
   const host=$(id);
   if(!host||host.dataset.signature===signature)continue;
   host.dataset.signature=signature;
   host.replaceChildren();
   if(!entries.length){host.append(el('small','Datensatzliste wird geladen …'));continue;}
   for(const dataset of entries){
     const pending=staged.find(x=>x.key===dataset.key)||{},
           row=el('div',undefined,'atlas-imdb-dataset'),
           label=el('strong',dataset.label||dataset.key||'Datensatz'),
           file=el('small',dataset.file||dataset.key,'atlas-imdb-file'),
           number=dataset.available?(dataset.rows!=null?countLabel(dataset.rows)+' Einträge':'Im Archiv vorhanden · Umfang nicht protokolliert'):'Noch nicht importiert',
           updated=dataset.retrieved_at?'Datei übernommen: '+imdbDate(dataset.retrieved_at):'Einzelzeitpunkt nicht gespeichert',
           downloading=(pending.downloaded_bytes?'Datei gespeichert: '+(pending.downloaded_bytes/1048576).toLocaleString('de-DE',{maximumFractionDigits:1})+' MiB':'')+
             (pending.partial_bytes?' · Teil-Download: '+(pending.partial_bytes/1048576).toLocaleString('de-DE',{maximumFractionDigits:1})+' MiB':'');
     row.append(label,file,el('small',number,'atlas-imdb-count'),el('small',updated,'atlas-imdb-stamp'));
     if(downloading)row.append(el('small',downloading,'atlas-imdb-count'));
     host.append(row);
   }
 }
}
$('imdb-update').onclick=e=>busy(e.target,async()=>{const d=await api('imdb-update',{});notice(d.queued?'IMDb-Aktualisierung angefordert.':'IMDb-Aktualisierung läuft bereits.');await refresh();});

function safeArt(url){try{const u=new URL(url);return u.protocol==='https:'&&['assets.fanart.tv','image.tmdb.org','artworks.thetvdb.com','www.thetvdb.com','m.media-amazon.com','ia.media-imdb.com','api.ardmediathek.de','img.ardmediathek.de','www.zdf.de','epg-image.zdf.de','www.zdfheute.de','il.srgssr.ch','api-tvthek.orf.at','api-cdn.arte.tv','www.3sat.de','www.kika.de'].includes(u.hostname);}catch{return false;}}
let completedRevision='';
const openJobDetails=new Set();
function fileUrl(j,inline){return '/api/download-file?'+new URLSearchParams({id:j.id,token,inline:inline?'1':'0'});}
// Download cards follow the catalogue cards: cover on top, the essentials below, file details folded away.
// 0.6.37 (Björn, 19.11.2026): „die Darstellung unter Downloads ist wirklich nicht übersichtlich, das sollte eher mit
// Listen geregelt werden“. Jede Gruppe ist eine Tabelle, ein Auftrag eine Zeile; Pfad, Spuren und Quelle
// stehen in einer aufklappbaren Detailzeile.
function jobSize(j){const b=j.state==='done'?j.size_bytes:j.total;if(!b)return '';return b/1073741824>=1?(b/1073741824).toFixed(1)+' GB':Math.round(b/1048576)+' MB';}
function jobTitle(j){const m=j.metadata||{};return (m.title||j.source?.title||'Download')+(m.year&&m.kind==='movie'?' ('+m.year+')':'');}
function jobStatus(j,shared){
 const m=j.metadata||{},cell=el('td',undefined,'q-status'),missing=j.state==='done'&&j.file_state==='missing';
 const planned=j.state==='queued'&&j.not_before*1000>Date.now();
 const text=missing?'⚠ Datei fehlt':j.state==='done'?'✓ Fertig':j.state==='error'?'⚠ Fehler':planned?'◌ Geplant für '+queueTime(j.not_before)+' Uhr':j.hold?'◌ Zurückgestellt':'◌ '+(labels[j.state]||j.state);
 cell.append(el('span',text,'q-badge q-'+(missing?'missing':j.state)));
 if(j.state==='downloading'){const p=el('progress');p.max=j.total||1;if(j.total)p.value=j.received||0;cell.append(p,el('small',((j.received||0)/1048576).toFixed(1)+' MiB'+(j.total?' / '+(j.total/1048576).toFixed(1)+' MiB':'')+' · '+(Number(j.speed)>0?(j.speed/1048576).toFixed(1)+' MiB/s':j.note||'Geschwindigkeit wird ermittelt')+(Number.isFinite(j.eta)?' · ca. '+Math.ceil(j.eta/60)+' Min.':'')));}
 const note=j.error||(j.state!=='downloading'&&j.note!==shared?j.note:'')||'';
 if(note){const n=el('small',note,'q-note');n.title=note;cell.append(n);}
 if(j.state==='done'&&!missing&&j.offline_until){const left=Math.max(0,Math.ceil((j.offline_until*1000-Date.now())/86400000));cell.append(el('small','offline bis '+new Date(j.offline_until*1000).toLocaleDateString('de-DE')+' · noch '+left+(left===1?' Tag':' Tage'),left<=3?'atlas-current-warning':'muted'));}
 return cell;}
function jobButton(label,title,fn,cls){const b=el('button',label,cls||'');b.type='button';if(title)b.title=title;b.onclick=e=>{e.stopPropagation();busy(b,fn);};return b;}
function jobActions(j,server){
 const cell=el('td',undefined,'q-actions'),missing=j.state==='done'&&j.file_state==='missing',add=(...n)=>cell.append(...n);
 if(j.state==='done'&&!missing){
  const play=el('button','▶','play-button primary');play.type='button';play.title='Im Browser abspielen';play.onclick=()=>playJob(j);
  const save=el('a','⬇','button-link');save.href=fileUrl(j,false);save.setAttribute('download','');save.title='Herunterladen: Datei über den Browser auf dieses Gerät laden';if(j.license?.kind==='netzkino_offline')save.hidden=true;
  add(play,save);
  if(!server.network)add(jobButton('Öffnen','Filmdatei mit dem Standardprogramm dieses Rechners öffnen',async()=>{await api('open-download',{id:j.id});}));}
 if(missing){
  add(jobButton('Suchen','In Bibliothek suchen: an den bekannten Speicherorten nach dieser Datei suchen',async()=>{const r=await api('library-locate',{id:j.id});
   if(r.ok){notice('Datei gefunden und wieder verknüpft.');await refresh();return;}
   if(r.matches?.length){openJobDetails.add(j.id);notice(r.matches.length+' mögliche Dateien gefunden; in den Details den Pfad bestätigen.');missingGuess[j.id]=r.matches[0];await refresh();}
   else notice('Keine passende Datei gefunden.'+(r.incomplete?' Die Suche wurde zeitlich begrenzt.':''));}));
  add(jobButton('Entfernen','Eintrag aus der Liste entfernen. Es wird keine Datei gelöscht; der Titel gilt danach wieder als nicht heruntergeladen.',async()=>{await api('library-remove-missing',{id:j.id});await refresh();}));}
 const ctl=(label,act,title)=>add(jobButton(label,title,async()=>{await api('job-control',{id:j.id,action:act});await refresh();}));
 if(j.state==='queued'){
  if(j.hold)ctl('Freigeben','release','Auftrag wieder in die Warteschlange stellen');
  else{if(j.not_before&&j.not_before*1000>Date.now())ctl('Jetzt','now',j.night?'Jetzt versuchen: nicht auf das Zeitfenster warten; der Anbieter kann den Titel tagsüber ablehnen':'Jetzt versuchen: nicht auf die Pause warten; der Anbieter kann erneut ablehnen und die Pause verlängern');
   if((j.priority||0)<2)ctl('Vorziehen','first','Als Nächstes laden: vor allen anderen wartenden Aufträgen starten');
   if((j.priority||0)>0)ctl('Normal','normal','Normale Reihenfolge: Priorität zurücknehmen');
   ctl('Zurückstellen','hold','In der Liste behalten, aber vorerst nicht laden');}}
 if(['queued','downloading','tagging'].includes(j.state))add(jobButton('Abbrechen','',async()=>{await api('cancel',{id:j.id});await refresh();}));
 if(['error','cancelled','interrupted','remote'].includes(j.state)){
  add(jobButton('Erneut','Erneut versuchen',async()=>{const r=await api('retry',{id:j.id});if(r&&r.hint)notice(r.hint,'info');await refresh();}));
  add(jobButton('Entfernen','Aus Liste entfernen: Auftrag löschen; heruntergeladene Dateien gibt es für diesen Auftrag nicht',async()=>{await api('job-remove',{id:j.id});await refresh();}));}
 return cell;}
const missingGuess={};
function jobDetails(j,server){
 const m=j.metadata||{},tr=el('tr',undefined,'q-details'),td=el('td');td.colSpan=5;
 if(j.state==='done'&&j.measured){for(const track of j.measured)td.append(el('p',(track.type==='video'?'Video: '+(track.width||'?')+' × '+(track.height||'?'):track.type==='audio'?'Audio'+(track.channels?' · '+track.channels+' Kanäle':''):'Untertitel')+' · '+(track.codec||'unbekannter Codec')+(track.language?' · '+track.language:'')));}
 const where=el('p',j.path||j.target||'','job-path');td.append(where);
 if(server.network&&j.state==='done')td.append(el('small','Liegt auf dem NAS. Über „⬇“ im Browser laden oder per File Station bzw. Netzwerkfreigabe öffnen.'));
 const url=j.source?._download_url||j.source?.url_video_hd||j.source?.url_video;if(url&&/^https?:\/\//.test(url)){const a=el('a','Originalquelle öffnen');a.href=url;a.target='_blank';a.rel='noopener noreferrer';td.append(a);}
 if(j.state==='done'&&j.file_state==='missing'){
  const box=el('div',undefined,'job-file-missing');
  box.append(el('p','Datei am gespeicherten Pfad nicht gefunden. Gesucht wird automatisch am Download-Ordner, Zwischenspeicher, Bibliotheksordnern und früheren Speicherorten. Liegt sie woanders, hier den vollständigen Pfad eintragen:'));
  const input=el('input');input.type='text';input.placeholder='Neuer vollständiger Dateipfad';input.autocomplete='off';input.value=missingGuess[j.id]||'';input.setAttribute('aria-label','Neuer Dateipfad für '+(m.title||j.id));
  const bind=jobButton('Pfad verknüpfen','',async()=>{await api('library-relink',{id:j.id,path:input.value.trim()});notice('Neue Datei verknüpft. Metadaten und Downloadhistorie bleiben erhalten.');document.activeElement?.blur();await refresh();});
  const row=el('div',undefined,'job-file-actions');row.append(input,bind);box.append(row);td.append(box);
  // 0.6.174: Datei per Auswahlfenster suchen statt den Pfad einzutippen (web/folder_picker.js)
  window.AtlasFolderPicker?.attach(input,{mode:'file',title:'Verschobene Datei suchen',remember:'relink',exts:['mp4','m4v','mkv','mov','avi','ts','webm','mpg','mpeg','wmv','flv'],label:'Datei suchen …',start:String(j.path||j.target||'').replace(/[\\/][^\\/]*$/,''),onPick:()=>input.focus()});}
 tr.append(td);return tr;}
function jobRow(j,server,shared){
 const m=j.metadata||{},tr=el('tr',undefined,'q-row q-state-'+j.state+(j.state==='done'&&j.file_state==='missing'?' q-missing':''));tr.dataset.job=j.id;
 const thumb=el('td',undefined,'q-thumb');if(safeArt(m.poster)){const img=el('img');img.src=window.atlasArtUrl(m.poster);img.alt='';img.loading='lazy';img.onerror=()=>img.remove();thumb.append(img);}
 const title=el('td',undefined,'q-title'),open=openJobDetails.has(j.id),toggle=el('button',(open?'▾ ':'▸ ')+jobTitle(j),'q-toggle');toggle.type='button';toggle.title=jobTitle(j)+' · Details ein-/ausblenden';
 toggle.setAttribute('aria-expanded',String(open));toggle.onclick=()=>{open?openJobDetails.delete(j.id):openJobDetails.add(j.id);if(queueLast)renderQueue(...queueLast);};
 const episode=m.kind==='series'&&Number.isInteger(m.season)?'S'+String(m.season).padStart(2,'0')+'E'+String(m.episode).padStart(2,'0')+(m.episode_title?' · '+m.episode_title:''):'';
 title.append(toggle,el('small',[episode,(m.genres||[]).filter(g=>g!=='YouTube-Abo').slice(0,2).join(' · '),m.provider].filter(Boolean).join(' · '),'muted'));if(j.autoload_version)title.append(el('small',' · '+j.autoload_version,'muted q-version'));
 const size=el('td',jobSize(j),'q-size num');
 tr.append(thumb,title,jobStatus(j,shared),size,jobActions(j,server));
 return open?[tr,jobDetails(j,server)]:[tr];}
// 0.6.27 (Björn, 19.11.2026): „die Downloadwarteschlange ist undurchsichtig“. Gliederung nach Zustand
// (läuft, wartet, geplant, zurückgestellt, fehlgeschlagen, fertig), darin je Herkunft (YouTube-Abo je
// Kanal, Anbieter, Sender); kompakte Zeilen statt großer Kacheln, gemeinsamer Hinweis einer Gruppe
// nur einmal. Auf- und Zugeklappt bleibt gespeichert.
const QUEUE_GROUPS=[
 {key:'running',title:'Läuft gerade',open:true,test:j=>['downloading','tagging'].includes(j.state)},
 {key:'waiting',title:'Wartet',open:true,hint:'Startet der Reihe nach; „Als Nächstes laden“ zieht einen Auftrag vor.',test:j=>j.state==='queued'&&!j.hold&&!(j.not_before*1000>Date.now())},
 {key:'planned',title:'Geplant · nächster Versuch später',open:true,hint:'Wartet auf eine Pause des Anbieters, das Nachtfenster oder das Stundenlimit für Abo-Videos und startet dann von selbst.',test:j=>j.state==='queued'&&!j.hold&&j.not_before*1000>Date.now()},
 {key:'held',title:'Zurückgestellt',open:false,hint:'Bleibt in der Liste, startet erst nach „Freigeben“.',test:j=>j.state==='queued'&&!!j.hold},
 {key:'failed',title:'Fehlgeschlagen oder abgebrochen',open:true,test:j=>['error','cancelled','interrupted','remote'].includes(j.state)},
 {key:'missing',title:'Datei fehlt',open:true,hint:'Die Datei liegt nicht mehr am gespeicherten Pfad. MediathekAtlas sucht beim Öffnen dieser Ansicht automatisch am Download-Ordner, Zwischenspeicher, in den Bibliotheksordnern und an früheren Speicherorten und verknüpft eindeutige Funde neu. Was danach fehlt, lässt sich entfernen (es wird keine Datei gelöscht).',test:j=>j.state==='done'&&j.file_state==='missing'},
 {key:'done',title:'Fertig',open:false,test:j=>j.state==='done'},
 {key:'other',title:'Abgelaufen oder entfernt',open:false,test:()=>true}];
const ORIGINS={netzkino:'Netzkino',pluto:'Pluto TV',justwatch:'JustWatch TV',rakuten:'Rakuten TV',plex:'Plex',youtube:'YouTube',joyn:'Joyn',toggo:'TOGGO',crunchyroll:'Crunchyroll',servustv:'ServusTV',redbulltv:'Red Bull TV',dmax:'DMAX & TLC',filmfriend:'filmfriend',dailyme:'dailyme TV',sender:'Direkt vom Sender',rtlplus:'RTL+',archive:'Internet Archive',internet_archive:'Internet Archive'};
function jobOrigin(j){if(j.autoload_show)return j.autoload_kind==='movie'?'Gesehene Filme (zum Nochmal-Ansehen)':'Angefangene Serie · '+(j.autoload_title||j.metadata?.title||'Serie');if(j.youtube_abo)return 'YouTube-Abo · '+(j.source?.channel||'Kanal');if(ORIGINS[j.origin])return ORIGINS[j.origin];const ch=j.source?.channel;return ch?'Mediathek · '+ch:'Weitere Downloads';}
function queueOpen(key,fallback){try{const v=localStorage.getItem('atlas-queue-'+key);return v===null?fallback:v==='1';}catch(_){return fallback;}}
function queueTime(t){return new Date(t*1000).toLocaleString('de-DE',{weekday:'short',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});}
let repairStarted=false,repairInfo='',queueLast=null;
async function repairMissing(manual){
 repairInfo='Suche an den bekannten Speicherorten läuft …';
 const r=await api('library-repair',{});
 repairInfo='Zuletzt gesucht '+new Date().toLocaleTimeString('de-DE',{hour:'2-digit',minute:'2-digit'})+' Uhr in '+(r.roots||[]).length+' Ordnern: '+r.relinked+' wiedergefunden und neu verknüpft'+(r.missing?' · '+r.missing+' nicht gefunden':'')+(r.ambiguous?' · '+r.ambiguous+' mit mehreren möglichen Dateien (Details öffnen)':'')+(r.incomplete?' · Suche zeitlich begrenzt':'')+'.';
 if(manual||r.relinked)notice(r.relinked?(r.relinked===1?'1 fehlende Datei':r.relinked+' fehlende Dateien')+' wiedergefunden und neu verknüpft.':'Keine der fehlenden Dateien an den bekannten Speicherorten gefunden.');
 await refresh();}
function renderQueue(jobs,server){
 queueLast=[jobs,server];
 const host=$('jobs');host.className='job-queue';
 const scrollY=window.scrollY;
 host.replaceChildren();
 if(!jobs.length){host.append(el('div','Noch keine Downloads. Wähle einen Suchtreffer und prüfe seine Metadaten.','empty'));return;}
 const buckets=new Map(QUEUE_GROUPS.map(g=>[g.key,[]]));
 for(const j of jobs)buckets.get(QUEUE_GROUPS.find(g=>g.test(j)).key).push(j);
 const chips=el('div',undefined,'queue-summary');
 for(const g of QUEUE_GROUPS){const list=buckets.get(g.key);if(!list.length)continue;const c=el('button',g.title.split(' · ')[0]+' · '+list.length,'queue-chip queue-chip-'+g.key);c.type='button';c.onclick=()=>{const d=$('queue-group-'+g.key);if(d){d.open=true;d.scrollIntoView({behavior:'smooth',block:'start'});}};chips.append(c);}
 host.append(chips);
 for(const g of QUEUE_GROUPS){
  const list=buckets.get(g.key);if(!list.length)continue;
  const box=el('details',undefined,'queue-group queue-'+g.key);box.id='queue-group-'+g.key;box.open=queueOpen(g.key,g.open);
  box.ontoggle=()=>{try{localStorage.setItem('atlas-queue-'+g.key,box.open?'1':'0');}catch(_){}};
  const sum=el('summary');sum.append(el('strong',g.title),el('span',' · '+list.length+(list.length===1?' Auftrag':' Aufträge'),'muted'));
  if(g.key==='planned'){const next=Math.min(...list.map(j=>j.not_before||Infinity));if(Number.isFinite(next))sum.append(el('span',' · nächster ab '+queueTime(next),'muted'));}
  if(g.key==='failed'){const again=el('button','Alle erneut versuchen','queue-bulk');again.type='button';again.title='Jeden fehlgeschlagenen oder abgebrochenen Auftrag erneut in die Warteschlange stellen';
   again.onclick=e=>{e.preventDefault();busy(again,async()=>{for(const j of list)await api('retry',{id:j.id}).catch(()=>{});await refresh();});};sum.append(again);}
  if(g.key==='missing'){
   const again=el('button','Erneut suchen','queue-bulk');again.type='button';again.title='Download-Ordner, Zwischenspeicher, Bibliotheksordner und frühere Speicherorte nach den fehlenden Dateien durchsuchen';
   again.onclick=e=>{e.preventDefault();busy(again,()=>repairMissing(true));};
   const drop=el('button','Alle '+list.length+' entfernen','queue-bulk');drop.type='button';drop.title='Alle Einträge ohne Datei aus der Liste entfernen. Es wird keine Datei gelöscht.';
   drop.onclick=e=>{e.preventDefault();if(!drop.dataset.sure){drop.dataset.sure='1';drop.textContent='Wirklich '+list.length+' Einträge entfernen?';drop.classList.add('danger');setTimeout(()=>{if(drop.isConnected){delete drop.dataset.sure;drop.textContent='Alle '+list.length+' entfernen';drop.classList.remove('danger');}},6000);return;}
    busy(drop,async()=>{const r=await api('library-remove-missing',{ids:list.map(j=>j.id)});notice(r.removed+' Einträge ohne Datei entfernt. Es wurde keine Datei gelöscht.');await refresh();});};
   sum.append(again,drop);
   if(!repairStarted){repairStarted=true;setTimeout(()=>repairMissing(false).catch(()=>{}),0);}}
  box.append(sum);
  if(g.hint)box.append(el('p',g.hint,'muted queue-hint'));
  if(g.key==='missing'&&repairInfo)box.append(el('p',repairInfo,'muted queue-hint'));
  const origins=new Map();for(const j of list){const k=jobOrigin(j);if(!origins.has(k))origins.set(k,[]);origins.get(k).push(j);}
  const table=el('table',undefined,'queue-table'),head=el('thead'),hr=el('tr');
  for(const [label,cls] of [['',''],['Titel',''],['Zustand',''],['Größe','num'],['','']])hr.append(el('th',label,cls));
  head.append(hr);const body=el('tbody');
  for(const [origin,own] of origins){
   const notes=new Set(own.map(j=>j.note||''));const shared=g.key==='planned'&&own.length>1&&notes.size===1?[...notes][0]:'';
   if(origins.size>1||shared){const tr=el('tr',undefined,'q-origin'),td=el('td');td.colSpan=5;td.append(el('strong',origin),el('span',' · '+own.length,'muted'));
    if(shared)td.append(el('small',shared+'. Startet von selbst, wenn MediathekAtlas dann läuft.','queue-shared-note'));tr.append(td);body.append(tr);}
   for(const j of own)body.append(...jobRow(j,server,shared));
  }
  table.append(head,body);const wrap=el('div',undefined,'queue-tablewrap');wrap.append(table);box.append(wrap);
  host.append(box);
 }
 if(Math.abs(window.scrollY-scrollY)>2)window.scrollTo(0,scrollY);
}

function ratingSource(m){return m.rating_source||(['OMDb','IMDb Offline'].includes(m.provider)?'IMDb':m.provider||'Quelle unbekannt');}
function pickLabel(m,state){const source=ratingSource(m),threshold=source==='IMDb'?10000:source==='TMDB'?1000:Infinity;return ['matched','manual','identified'].includes(state)&&Number(m.rating)>=7.5&&Number(m.rating)<=10&&Number(m.votes)>=threshold?(m.kind==='movie'?'Großes Kino':m.kind==='series'?'Serienfavorit':''):'';}
function pickReason(m){return 'Automatische Auswahl: mindestens 7,5 / 10 bei IMDb (10.000 Stimmen) oder TMDB (1.000 Stimmen). Hier: '+m.rating+' / 10 · '+ratingSource(m)+' · '+countLabel(Number(m.votes))+' Stimmen. Kein Nachweis für Kino-Umsatz oder Exklusivrechte.';}
function renderServer(server){meshServer=server||{};$('mesh-share').hidden=!meshServer.network;$('mesh-share-hint').hidden=!!meshServer.network;$('access-panel').hidden=$('logout').hidden=!server.network;$('quit-app').hidden=!!server.managed;if(server.network){$('edition').textContent='v'+server.version+' · NAS-Dienst';$('location-pill').textContent='● Auf dem NAS · Anmeldung aktiv';}}
$('logout').onclick=e=>busy(e.target,async()=>{await api('logout',{});location.reload();});
$('access-panel').onsubmit=e=>{e.preventDefault();busy(e.submitter,async()=>{try{await api('password',{current:$('access-current').value,new:$('access-new').value});$('access-result').textContent='Passwort geändert.';$('access-current').value=$('access-new').value='';}catch(err){$('access-result').textContent=err.message;}});};

let portalOffset=0,portalBusy=false;
function portalPageUrl(item){
  try{
    const p=new URL(item.page_url);
    const host=p.hostname.toLowerCase();
    if(p.protocol!=='https:'||p.username||p.password||p.port)return '';
    if(item.source==='internet_archive'&&host==='archive.org')return p.href;
    if(item.source==='netzkino'&&(host==='netzkino.de'||host==='www.netzkino.de'))return p.href;
  }catch(_){}
  return '';
}
function portalLabel(source){return source==='internet_archive'?'Internet Archive':source==='netzkino'?'Netzkino':source;}
// 0.6.275 (Code-Review 0.6.252 U1): Internet Archive und Werke als Katalogkarte Variante A (AtlasCards.shell); alle Angaben
// (Erkennung, Lizenz, Rechte, Prüfung der Fassungen) stehen im Kartenkörper, die Detailprüfung öffnet die Karte über die ganze Zeile
function portalShellItem(item){
  const C=window.AtlasCards,work=item.work||null,target=portalPageUrl(item),archive=item.source==='internet_archive';
  const extra=el('div',undefined,'atlas-uc-extra');
  if(work)extra.append(portalWorkLine(work,!portalWork));
  if(item.local_work_id)extra.append(el('small','Möglicher Eintrag im Hauptkatalog (gleicher Titel und Jahr). Keine automatische Zusammenführung.','portal-match'));
  if(item.license_url)extra.append(el('small','Gemeldete Lizenz: '+item.license_url,'portal-licence'));
  if(item.rights)extra.append(el('small','Rechtehinweis: '+item.rights.slice(0,240),'portal-licence'));
  // 0.6.276 (Mac-Befund 0.6.275 K4): der Lizenzvorbehalt bleibt sichtbar, nicht nur als Tooltip
  extra.append(el('small',archive?'Lizenzangabe des Uploaders, nicht geprüft · Download über „Fassungen prüfen“':'Rechte und Verfügbarkeit nicht geprüft','portal-rights'));
  let card;
  const holder=el('div',undefined,'portal-archive-detail');
  const inspect=()=>busy(card.querySelector('.atlas-uc-main'),async()=>{
    const state=await api('portal-archive-detail?'+new URLSearchParams({id:item.id}));
    let detail=state.detail;
    if(!detail)detail=(await api('portal-archive-inspect',{id:item.id})).detail;
    card.classList.add('atlas-uc-expanded');
    showArchiveManifest(holder,detail,state.probes||{},item.id);
  }).then(()=>{if(card.classList.contains('atlas-uc-expanded'))card.querySelector('.atlas-uc-main').textContent='Details erneut öffnen';});   // busy() setzt den Text zurück
  if(archive)extra.append(holder,archiveFixBox(item));
  const kind=work?(work.kind==='series'?'Serie':'Film'):'';
  card=C.shell({poster:work?.poster||'',source:portalLabel(item.source),title:item.title,
    meta:[item.year,kind].filter(Boolean).join(' · '),
    badges:typeof work?.rating==='number'&&work.rating>0?[el('span','★ '+work.rating.toLocaleString('de-DE'),'atlas-uc-lang')]:[],
    description:item.description||'',
    status:archive?{text:'⬇ Nach Prüfung ladbar',title:'Download über „Fassungen, Folgen und Sprachen prüfen“ · Lizenzangabe des Uploaders, nicht geprüft'}
      :{text:'↗ Nur Originalseite · kein Download',title:'Nur Originalseite · Rechte und Verfügbarkeit nicht geprüft · kein Download'},
    extra,
    main:archive?{label:'Fassungen prüfen',title:'Fassungen, Folgen und Sprachen prüfen',onClick:inspect}:target?{label:'↗ Originalseite',href:target,title:'Originalseite beim Anbieter öffnen'}:null,
    icons:archive&&target?[(()=>{const a=el('a',undefined,'atlas-uc-ico');a.href=target;a.target='_blank';a.rel='noopener noreferrer';a.title='Originalseite beim Anbieter öffnen';a.setAttribute('aria-label',a.title);const sign=el('span','↗','atlas-uc-ico-sign');sign.setAttribute('aria-hidden','true');a.append(sign,el('span',a.title,'atlas-uc-sr'));return a;})()]:[]});
  return card;
}
// L1/L2 (Bestandsaufnahme Archive Media, aus ArchiveMedia assign_variant/video_triage.override): Zuordnung eines Uploads
// von Hand – erst Vorschau („wird Teil von …“), dann Klick; Einordnung Trailer/Clip/Podcast; alles zurücknehmbar
function archiveFixBox(item){
  const box=el('details',undefined,'archive-fix');
  box.append(el('summary',item.video_category?'Nicht als Film/Serie eingeordnet: '+item.video_category.label+' · ändern':'Zuordnung korrigieren'));
  box.ontoggle=async()=>{
    if(!box.open||box.dataset.loaded)return;box.dataset.loaded='1';
    const body=el('div',undefined,'archive-fix-body');box.append(body);
    const render=state=>{
      body.replaceChildren();
      const cat=state.category||{};
      body.append(el('small','Upload: „'+state.upload_title+'“'+(state.upload_year?' ('+state.upload_year+')':''),'muted'));
      if(cat.category&&cat.category!=='main')body.append(el('p',(cat.origin==='manual'?'Von Hand eingeordnet als ':'Automatisch eingeordnet als ')+cat.label+(cat.reason&&cat.origin!=='manual'?' ('+cat.reason+')':'')+' – wird nicht bei IMDb, TVDB oder TMDB nachgeschlagen.','portal-match'));
      else if(state.work)body.append(el('p','Derzeit '+(state.manual&&state.manual.title?'von Hand ':'')+'zugeordnet: '+state.work.title+(state.work.year?' ('+state.work.year+')':'')+' · '+(state.work.kind==='series'?'Serie':'Film')+(state.work.season!=null&&state.work.episode!=null?' · S'+state.work.season+'E'+state.work.episode:''),'muted'));
      // Einordnung
      const row=el('div',undefined,'archive-fix-row');
      const select=el('select');select.setAttribute('aria-label','Einordnung des Uploads');
      for(const [value,label] of [['auto','Automatisch ('+state.automatic.category_label+')'],['main','Film oder Serie'],['clip','Trailer, Clip oder Kurzvideo'],['podcast','Podcast oder Videocast'],['religious','Predigt, Gottesdienst oder Rezitation']]){const o=el('option',label);o.value=value;select.append(o);}
      select.value=state.manual&&state.manual.category?state.manual.category:'auto';
      const setCat=el('button','Einordnung übernehmen');setCat.type='button';
      setCat.onclick=()=>busy(setCat,async()=>{render(await api('archive-category',{id:item.id,category:select.value}));notice('Einordnung gespeichert.');});
      row.append(el('label','Einordnung '),select,setCat);body.append(row);
      // Werk von Hand
      const form=el('form',undefined,'archive-fix-form');
      const m=state.manual&&state.manual.title?state.manual:state.automatic;
      const kind=el('select');for(const [v,l] of [['movie','Film'],['series','Serie']]){const o=el('option',l);o.value=v;kind.append(o);}kind.value=m.kind==='series'?'series':'movie';
      const field=(label,value,type='text',attrs={})=>{const i=el('input');i.type=type;i.value=value==null?'':value;Object.assign(i,attrs);const l=el('label',label+' ');l.append(i);form.append(l);return i;};
      const kl=el('label','Art ');kl.append(kind);form.append(kl);
      const title=field('Titel',m.title,'text',{maxLength:160,required:true});
      const year=field('Jahr',m.year,'number',{min:1880,max:2100});
      const season=field('Staffel',m.season,'number',{min:0,max:99});
      const episode=field('Folge',m.episode,'number',{min:1,max:999});
      const seriesOnly=()=>{season.parentNode.hidden=episode.parentNode.hidden=kind.value!=='series';};kind.onchange=seriesOnly;seriesOnly();
      const preview=el('div',undefined,'archive-fix-preview');
      const payload=()=>({id:item.id,kind:kind.value,title:title.value.trim(),year:year.value,season:kind.value==='series'?season.value:'',episode:kind.value==='series'?episode.value:''});
      const check=el('button','Vorschau');check.type='button';
      const save=el('button','Zuordnung übernehmen','primary');save.type='button';save.disabled=true;
      for(const i of [kind,title,year,season,episode])i.addEventListener('input',()=>{save.disabled=true;preview.replaceChildren();});
      check.onclick=()=>busy(check,async()=>{
        const r=await api('archive-assign',payload());const t=r.target;
        preview.replaceChildren(el('p',t.exists?'Wird Teil des Werks „'+t.title+'“'+(t.year?' ('+t.year+')':'')+' mit '+t.uploads+(t.uploads===1?' Upload':' Uploads')+(t.reference?' · erkannt: '+t.reference.provider.replace(' Offline','')+' '+t.reference.id:' · noch nicht erkannt')+'.':'Wird ein neues Werk „'+t.title+'“'+(t.year?' ('+t.year+')':'')+'; es wird danach bei IMDb, TVDB und TMDB nachgeschlagen.'));
        save.disabled=false;});
      save.onclick=()=>busy(save,async()=>{await api('archive-assign',{...payload(),apply:true});notice('Zuordnung gespeichert. Sie gilt auch nach jedem neuen Abgleich.');render(await api('archive-assign?'+new URLSearchParams({id:item.id})));});
      const actions=el('div',undefined,'archive-fix-row');actions.append(check,save);
      if(state.manual){const undo=el('button','Von Hand gesetzte Angaben zurücknehmen');undo.type='button';undo.onclick=()=>busy(undo,async()=>{render(await api('archive-assign-undo',{id:item.id}));notice('Automatische Zuordnung gilt wieder.');});actions.append(undo);}
      form.onsubmit=e=>{e.preventDefault();check.click();};
      body.append(form,actions,preview);
    };
    try{render(await api('archive-assign?'+new URLSearchParams({id:item.id})));}catch(e){body.append(el('p',e.message,'portal-match'));}
  };
  return box;
}
function portalItemCard(item){
  if(window.AtlasCards?.shell)return portalShellItem(item);
  const card=el('article',undefined,'portal-result'),h=el('h4',item.title);
  card.append(h);
  const detail=el('p',(item.year?item.year+' · ':'')+portalLabel(item.source),'muted');
  card.append(detail);
  if(item.description)card.append(el('p',item.description.length>380?item.description.slice(0,380)+' …':item.description,'portal-description'));
  if(item.work)card.append(portalWorkLine(item.work,!portalWork));
  if(item.local_work_id){
    card.append(el('small','Möglicher Eintrag im Hauptkatalog (gleicher Titel und Jahr). Keine automatische Zusammenführung.','portal-match'));
  }
  if(item.license_url)card.append(el('p','Gemeldete Lizenz: '+item.license_url,'portal-licence'));
  if(item.rights)card.append(el('p','Rechtehinweis: '+item.rights.slice(0,240),'portal-licence'));
  card.append(el('small',item.source==='internet_archive'?'Download über „Fassungen, Folgen und Sprachen prüfen“ · Lizenzangabe des Uploaders, nicht geprüft':'Nur Originalseite · Rechte und Verfügbarkeit nicht geprüft · kein Download','portal-rights'));
  const target=portalPageUrl(item);
  if(target){
    const link=el('a','Originalseite beim Anbieter öffnen','portal-link');
    link.href=target;link.target='_blank';link.rel='noopener noreferrer';
    card.append(link);
  }
  if(item.source==='internet_archive'){
    const inspect=el('button','Fassungen, Folgen und Sprachen prüfen','portal-inspect');
    inspect.type='button';
    const holder=el('div',undefined,'portal-archive-detail');
    inspect.onclick=()=>busy(inspect,async()=>{
      let state=await api('portal-archive-detail?'+new URLSearchParams({id:item.id}));
      let detail=state.detail;
      if(!detail){
        const fetched=await api('portal-archive-inspect',{id:item.id});
        detail=fetched.detail;
      }
      showArchiveManifest(holder,detail,state.probes||{},item.id);
      inspect.textContent='Gespeicherte Detailansicht öffnen';
    });
    card.append(inspect,holder);
  }
  return card;
}
function archiveFormatLabel(role){
  return {content:'Ursprungsdatei',derivative:'Weitere Fassung / abgeleitet',
    technical:'Technische Datei',unknown:'Nicht sicher erkannt'}[role]||'Video';
}
function archiveLanguages(values){
  return Array.isArray(values)&&values.length?values.join(', ').toUpperCase():'Unbekannt';
}
function archiveProbeSummary(probe){
  const part=el('div',undefined,'portal-probe-summary');
  if(!probe){part.append(el('small','Spuren noch nicht technisch geprüft.','muted'));return part;}
  part.append(el('strong','Technische Teilprüfung · '+(probe.state||'unbekannt')));
  const lines=['Übertragene Daten: '+((probe.bytes_sampled||0)/1048576).toLocaleString('de-DE',{maximumFractionDigits:2})+' MiB',
    probe.method||'Unbekannte Prüfart',
    'Tonspuren (Containerangaben): '+archiveLanguages(probe.audio_languages_from_tracks),
    'Untertitelspuren (Containerangaben): '+archiveLanguages(probe.subtitle_languages_from_tracks)];
  for(const line of lines)part.append(el('small',line));
  for(const t of probe.tracks||[]){
    const summary=[t.type==='video'?'Video':t.type==='audio'?'Audio':'Untertitel',
      t.codec||'Codec unbekannt',t.language?.toUpperCase()||'Sprache unbekannt',
      t.evidence||'Teilprüfung'].join(' · ');
    part.append(el('small',summary));
  }
  part.append(el('small',probe.detail||probe.note||'Nur partielle Spurdaten.','portal-warning'));
  return part;
}
// 0.5.61: Archive.org-Downloads wie in ArchiveMedia (Björn, 12.11.2026) – dauerhaft, Lizenz nur angezeigt.
function archiveDownloadButton(itemId,v,manifest){
  const wrap=el('div',undefined,'portal-archive-download');
  const btn=el('button','⬇ Herunterladen','portal-download');btn.type='button';
  const state=el('small','', 'muted');
  btn.onclick=()=>busy(btn,async()=>{
    let meta=null;
    if(v.kind==='series'&&(v.season==null||v.episode==null)){
      const answer=prompt('Staffel und Folge dieser Datei sind unbekannt. Bitte als „Staffel/Folge“ angeben (z. B. 1/3). Leer lassen, um als Film zu laden.','');
      if(answer===null)return;
      const m=String(answer).trim().match(/^(\d{1,3})\s*[\/xXeE ]\s*(\d{1,4})$/);
      meta=m?{kind:'series',season:Number(m[1]),episode:Number(m[2])}:{kind:'movie',title:v.title||manifest.normalized_title||manifest.title};
    }
    const r=await api('archive-download',{id:itemId,filename:v.filename,metadata:meta});
    state.textContent=r.created===false?'Bereits in der Warteschlange oder geladen ('+r.state+').':'In die Download-Warteschlange gestellt.';
    notice(r.created===false?'Diese Datei ist bereits vorhanden oder vorgemerkt.':'Archive.org-Download vorgemerkt: '+(v.title||v.filename));
  });
  wrap.append(btn,state);
  return wrap;
}
// 0.5.88 (ArchiveMedia selection_matrix): one file per episode, chosen by wishes, loaded in one go.
const ARCHIVE_LANGUAGE_NAMES={de:'Deutsch',en:'Englisch',fr:'Französisch',es:'Spanisch',it:'Italienisch',ja:'Japanisch',ru:'Russisch',pl:'Polnisch',nl:'Niederländisch',pt:'Portugiesisch',tr:'Türkisch',sv:'Schwedisch'};
function archiveSizeLabel(bytes){
  if(!bytes)return 'Größe unbekannt';
  if(bytes<1048576)return Math.max(1,Math.round(bytes/1024)).toLocaleString('de-DE')+' KiB';
  return bytes>=1073741824?(bytes/1073741824).toLocaleString('de-DE',{maximumFractionDigits:1})+' GiB':(bytes/1048576).toLocaleString('de-DE',{maximumFractionDigits:0})+' MiB';
}
function archiveSelectionPanel(itemId,manifest){
  const variants=manifest.video_variants||[];
  const panel=document.createElement('details');panel.className='archive-selection';
  const series=variants.some(v=>v.kind==='series');
  panel.append(el('summary',series?'Staffeln und Folgen auswählen ('+variants.length+' Dateien)':'Mehrere Dateien auswählen ('+variants.length+')'));
  panel.append(el('p','Sag, was du möchtest. Je Folge wird die beste passende Datei genommen; du siehst vorher, welche das ist und warum andere nicht passen.','muted'));
  const form=el('div',undefined,'archive-selection-form');
  const field=(label,node,hint)=>{const wrap=el('label',undefined,'archive-selection-field');wrap.append(el('span',label),node);if(hint)wrap.title=hint;form.append(wrap);return node;};
  const select=(options)=>{const node=document.createElement('select');for(const [value,text] of options){const o=el('option',text);o.value=value;node.append(o);}return node;};
  const known=new Set(['de','en']);
  for(const v of variants)for(const code of [...(v.audio_hint_languages||[]),...(v.subtitle_hint_languages||[]),...(v.sidecar_subtitles||[]).map(x=>x.language)])if(code)known.add(String(code).toLowerCase());
  for(const code of manifest.upload_audio_hint_languages||[])known.add(String(code).toLowerCase());
  const languages=[['','egal'],...[...known].sort().map(code=>[code,ARCHIVE_LANGUAGE_NAMES[code]||code.toUpperCase()])];
  const audio=field('Tonsprache',select(languages));
  const subtitle=field('Untertitel',select(languages));
  const mode=field('Auflösung',select([['any','beste verfügbare'],['at_least','mindestens'],['exact','genau'],['at_most','höchstens']]));
  const height=field('Bildhöhe',select([['0','–'],['480','SD (480p)'],['720','HD (720p)'],['1080','Full HD (1080p)'],['1440','1440p'],['2160','4K (2160p)']]));
  const format=field('Dateiformat',select([['','egal'],['.mkv','MKV'],['.mp4','MP4'],['.avi','AVI'],['.webm','WebM'],['.m4v','M4V'],['.mov','MOV'],['.ts','TS'],['.mpg','MPG'],['.ogv','OGV']]));
  const season=field('Staffel',select([['','alle']]));
  season.parentNode.hidden=!series;
  const tick=(text,hint)=>{const wrap=el('label',undefined,'archive-selection-tick');const box=document.createElement('input');box.type='checkbox';wrap.append(box,document.createTextNode(' '+text));wrap.title=hint;form.append(wrap);return box;};
  const verified=tick('Sprache muss durch die Tonspur belegt sein','Ohne Haken genügt die Sprachangabe im Dateinamen. Mit Haken zählen nur Dateien, deren Spuren mit „Format und Tonspuren prüfen“ gelesen wurden.');
  const originals=tick('Nur Originaldateien','Lässt Fassungen weg, die Archive.org selbst umgerechnet hat.');
  mode.onchange=()=>{height.disabled=mode.value==='any';if(mode.value!=='any'&&height.value==='0')height.value='720';if(mode.value==='any')height.value='0';};
  mode.onchange();
  const wishes=()=>({audio:audio.value?[audio.value]:[],subtitle:subtitle.value?[subtitle.value]:[],resolution_mode:mode.value,height:Number(height.value),format:format.value,
    verified:verified.checked,originals:originals.checked,season:season.value===''?null:Number(season.value)});
  const show=el('button','Auswahl anzeigen','portal-verify');show.type='button';form.append(show);
  panel.append(form);
  const out=el('div',undefined,'archive-selection-result');panel.append(out);
  const render=result=>{
    out.replaceChildren();
    if(series&&season.options.length===1)for(const n of result.seasons||[]){const o=el('option','Staffel '+n);o.value=String(n);season.append(o);}
    const head=el('p',countLabel(result.matched)+' von '+countLabel(result.rows.length)+(series?' Folgen':' Filmen')+' mit passender Datei'+
      (result.unassigned_files?' · '+countLabel(result.unassigned_files)+' Dateien ohne erkennbare Folge (einzeln unten ladbar)':''),'portal-evidence');
    out.append(head);
    if(!result.complete)out.append(el('p','Der Dateibestand dieses Uploads ist nur teilweise bekannt; weitere Folgen können fehlen.','portal-warning'));
    const table=el('table',undefined,'archive-selection-table');
    const top=el('tr');for(const text of ['',series?'Folge':'Film','Datei','Qualität','Ton','Größe'])top.append(el('th',text));
    const all=document.createElement('input');all.type='checkbox';all.checked=true;all.title='Alle an- oder abwählen';top.firstChild.append(all);
    table.append(top);
    const boxes=[];
    for(const row of result.rows){
      const tr=el('tr');tr.className=row.filename?'':'archive-selection-missing';
      const pick=el('td');
      if(row.filename){const box=document.createElement('input');box.type='checkbox';box.checked=true;box.value=row.filename;box.dataset.bytes=row.size_bytes||0;boxes.push(box);pick.append(box);}
      tr.append(pick,el('td',series?'S'+String(row.season).padStart(2,'0')+'E'+String(row.episode).padStart(2,'0'):(row.title||'Film')));
      if(row.filename){
        tr.append(el('td',row.filename),el('td',[row.quality?row.quality+'p':'Auflösung unbekannt',(row.format||'').replace('.','').toUpperCase()].filter(Boolean).join(' · ')),
          el('td',row.audio.length?archiveLanguages(row.audio)+(row.audio_proven?' (Tonspur)':' (Dateiname)'):'unbekannt'),el('td',archiveSizeLabel(row.size_bytes)));
      }else{
        const why=el('td',Object.entries(row.reasons).map(([text,n])=>n+' × '+text).join(' · ')||'Keine Datei');why.colSpan=4;tr.append(why);
      }
      table.append(tr);
    }
    out.append(table);
    const load=el('button','','portal-download');load.type='button';
    const state=el('small','','muted');
    const count=()=>{const chosen=boxes.filter(b=>b.checked);const bytes=chosen.reduce((sum,b)=>sum+Number(b.dataset.bytes),0);
      load.textContent='⬇ '+chosen.length+(chosen.length===1?' Datei':' Dateien')+' herunterladen'+(bytes?' (etwa '+archiveSizeLabel(bytes)+')':'');load.disabled=!chosen.length;};
    all.onchange=()=>{for(const b of boxes)b.checked=all.checked;count();};
    for(const b of boxes)b.onchange=count;
    count();
    load.onclick=()=>busy(load,async()=>{
      const r=await api('archive-selection-download',{id:itemId,criteria:result.criteria,picks:boxes.filter(b=>b.checked).map(b=>b.value)});
      state.textContent=countLabel(r.created)+' vorgemerkt'+(r.existing?', '+countLabel(r.existing)+' waren schon vorhanden oder vorgemerkt':'')+(r.failed.length?', '+r.failed.length+' abgelehnt: '+r.failed[0].error:'')+'.';
      notice(r.created?countLabel(r.created)+' Archive.org-Downloads vorgemerkt.':'Nichts Neues vorgemerkt.',r.failed.length&&!r.created?'error':'info');
    }).then(count);
    out.append(load,state,el('p',result.note,'muted'));
  };
  const refresh=()=>busy(show,async()=>render(await api('archive-selection',{id:itemId,criteria:wishes()})));
  show.onclick=refresh;
  // The table needs room: while the panel is open the card takes the full row.
  panel.ontoggle=()=>{const card=panel.closest('.portal-result');if(card)card.style.gridColumn=panel.open?'1 / -1':'';};
  return panel;
}
// 0.5.92 (ArchiveMedia bluray_playlist, multi_catalog, catalog_enrichment): what the upload holds besides videos.
function archiveDurationLabel(seconds){
  const s=Math.round(seconds||0),h=Math.floor(s/3600),m=Math.floor(s%3600/60);
  return h?h+':'+String(m).padStart(2,'0')+' Std.':m+' Min.';
}
function archiveExtrasPanel(itemId,manifest){
  const wrap=el('div',undefined,'archive-extras');
  const bluray=manifest.bluray;
  if(bluray?.playlists?.length){
    const box=document.createElement('details');box.className='archive-selection';
    box.append(el('summary','Blu-ray-Abbild: '+countLabel(bluray.playlists.length)+' Playlists, '+countLabel(bluray.clips)+' Clips'));
    box.append(el('p','Die einzelnen Clips einer Blu-ray sind als technische Dateien ausgeblendet. Eine Playlist sagt, welche Clips in welcher Reihenfolge einen Titel ergeben. '+bluray.note,'muted'));
    const list=el('div',undefined,'archive-extras-list'),rows=new Map(),main=el('p','','portal-evidence');
    const show=(row,p)=>{
      row.info.textContent=countLabel(p.play_items)+(p.play_items===1?' Abschnitt':' Abschnitte')+' · '+archiveDurationLabel(p.duration_seconds)+' · '+
        (p.clips_present===p.distinct_clips?'alle '+countLabel(p.distinct_clips)+' Clips im Upload ('+archiveSizeLabel(p.bytes)+')':countLabel(p.distinct_clips-p.clips_present)+' von '+countLabel(p.distinct_clips)+' Clips fehlen im Upload');
      row.info.className=p.clips_present===p.distinct_clips?'muted':'portal-warning';
      row.clips.textContent=p.clips.map(c=>c.clip+'.m2ts ('+archiveDurationLabel(c.duration_seconds)+')').join(' → ')+(p.play_items>p.clips.length?' …':'');
    };
    const mark=name=>{main.textContent=name?'Längster vollständiger Titel bisher: Playlist '+name.split('/').pop()+'. Das ist meist der Hauptfilm, aber kein Beweis.':'';
      for(const [file,row] of rows)row.node.classList.toggle('archive-extras-main',file===name);};
    const read=async(p,row)=>{const r=await api('archive-bluray-playlist',{id:itemId,filename:p.filename});bluray.parsed[p.filename]=r;show(row,r);mark(r.main);};
    for(const p of bluray.playlists){
      const node=el('div',undefined,'archive-extras-row'),info=el('small','Noch nicht gelesen ('+countLabel(p.size_bytes)+' Bytes)','muted'),clips=el('small','','muted');
      const button=el('button','Playlist lesen','portal-verify');button.type='button';
      const row={node,info,clips,button};rows.set(p.filename,row);
      button.onclick=()=>busy(button,()=>read(p,row));
      node.append(el('strong',(p.folder?p.folder+' · ':'')+p.number+'.mpls'),info,clips,button);
      if(bluray.parsed?.[p.filename])show(row,bluray.parsed[p.filename]);
      list.append(node);
    }
    const all=el('button','Hauptfilm suchen (liest bis zu 12 Playlists)','portal-verify');all.type='button';
    all.onclick=()=>busy(all,async()=>{
      let done=0;
      for(const p of bluray.playlists){
        if(bluray.parsed?.[p.filename])continue;
        if(done>=12)break;
        try{await read(p,rows.get(p.filename));}catch(error){rows.get(p.filename).info.textContent=error.message;rows.get(p.filename).info.className='portal-warning';}
        done+=1;
      }
    });
    box.append(all,main,list);wrap.append(box);
    const parsed=Object.values(bluray.parsed||{}).filter(p=>p.distinct_clips&&p.clips_present===p.distinct_clips);
    if(parsed.length)mark(parsed.sort((a,b)=>b.duration_seconds-a.duration_seconds||(a.filename<b.filename?1:-1))[0].filename);
  }
  if(manifest.other_media?.length||manifest.external_ids?.length){
    const box=document.createElement('details');box.className='archive-selection';
    const total=(manifest.other_media||[]).reduce((n,g)=>n+g.files,0);
    box.append(el('summary','Weitere Inhalte dieses Uploads'+(total?': '+(manifest.other_media||[]).map(g=>g.label+' ('+countLabel(g.files)+')').join(', '):'')));
    box.append(el('p','MediathekAtlas verwaltet Filme und Serien. Was der Upload sonst enthält, ist hier aufgeführt; die Links öffnen die Datei bei Archive.org.','muted'));
    for(const group of manifest.other_media||[]){
      const node=el('div',undefined,'archive-extras-row');
      node.append(el('strong',group.label+' · '+group.subtype_label),el('small',countLabel(group.files)+(group.files===1?' Datei':' Dateien')+' · '+archiveSizeLabel(group.bytes)+' · Einordnung: '+group.reason,'muted'));
      const files=el('div',undefined,'archive-extras-files');
      for(const file of group.examples){const link=el('a',file.name+(file.size_bytes?' ('+archiveSizeLabel(file.size_bytes)+')':''),'portal-link');link.href=file.url;link.target='_blank';link.rel='noopener noreferrer';files.append(link);}
      if(group.files>group.examples.length)files.append(el('small','… und '+countLabel(group.files-group.examples.length)+' weitere','muted'));
      node.append(files);box.append(node);
    }
    for(const number of manifest.external_ids||[]){
      const node=el('div',undefined,'archive-extras-row'),out=el('small','','muted');
      const service=number.provider==='openlibrary'?'Open Library':'MusicBrainz';
      const describe=r=>{out.textContent=r.found?service+': „'+r.title+'“'+[r.published,r.pages?r.pages+' Seiten':'',(r.publishers||r.artists||[]).join(', '),r.country].filter(Boolean).map(x=>' · '+x).join(''):service+' kennt diese Kennung nicht.';};
      const button=el('button','Bei '+service+' nachschlagen','portal-verify');button.type='button';
      button.title='Fragt nur nach der Kennung, die der Uploader angegeben hat – nie nach dem Titel.';
      button.onclick=()=>busy(button,async()=>describe(await api('archive-external-id',{id:itemId,provider:number.provider})));
      node.append(el('strong',number.label),out,button);
      if(manifest.external_lookups?.[number.provider])describe(manifest.external_lookups[number.provider]);
      box.append(node);
    }
    wrap.append(box);
  }
  return wrap;
}
function showArchiveManifest(host,manifest,probes={},itemId=''){
  host.replaceChildren();
  if(!manifest||typeof manifest!=='object'){
    host.append(el('p','Keine Archivdetails verfügbar.','muted'));return;
  }
  const heading=el('div',undefined,'portal-manifest-heading');
  heading.append(el('strong','ArchiveMedia-Erkennung · '+(manifest.normalized_title||manifest.title||'')));
  heading.append(el('small','Identität: '+(manifest.identity_origin||'unbekannt')+
      ' · '+(manifest.identity_confidence||'unbestätigt')));
  host.append(heading);
  if(itemId){
    // 0.5.92: a stored manifest can be read again, so data added by newer versions (picture height, Blu-ray, other media) appears.
    const again=el('button','Dateibestand neu von Archive.org lesen','portal-verify');again.type='button';
    again.title='Liest die Dateiliste dieses Uploads erneut (eine Anfrage). Geprüfte Tonspuren bleiben erhalten.';
    again.onclick=()=>busy(again,async()=>{const fetched=await api('portal-archive-inspect',{id:itemId});showArchiveManifest(host,fetched.detail,probes,itemId);notice('Dateibestand neu gelesen.');});
    host.append(again);
  }
  // ArchiveMedia preserves distinct evidence for the title, work, actual
  // episode and video file. A metadata-only light scan never claims content
  // or spoken language has been verified.
  const assessment=manifest.work_assessment||{};
  const stages={unresolved:'Nicht unabhängig bestätigt',
    candidate:'Werkkandidat – prüfen',work_supported:'Werkreferenz vorhanden',
    content_supported:'Datei plausibel, Inhalt nicht bewiesen',
    conflicted:'Widersprüchliche Belege',manual:'Manuell prüfen'};
  host.append(el('p','Werk-/Dateibeleg: '+(stages[assessment.stage]||
      'Ungeprüft')+' · Video-Inhalt nicht bestätigt','portal-evidence'));
  for(const conflict of (assessment.conflicts||[]).slice(0,4))
    host.append(el('p','Konflikt: '+String(conflict),'portal-warning'));
  host.append(el('p','Archiv-Eintrag: '+countLabel(manifest.files_in_manifest)+
      ' Dateien · '+countLabel(manifest.video_files_found)+' Videodateien · '+
      countLabel(manifest.video_families_found||0)+' mögliche Videowerke/Fassungsgruppen.','muted'));
  host.append(el('p','Ausgeblendet: '+countLabel(manifest.hidden_short_clips||0)+
      ' kurze Videos, '+countLabel(manifest.hidden_technical_clips||0)+
      ' Trailer/technische Segmente, '+countLabel(manifest.non_video_files_ignored||0)+
      ' andere Dateitypen.','muted'));
  if(!manifest.inventory_complete||!manifest.display_complete)
    host.append(el('p','Nur eine begrenzte Auswahl relevanter Videodateien angezeigt; weitere Fassungen können vorhanden sein.','portal-warning'));
  if(manifest.content_format_hint==='series_or_mixed_upload')
    host.append(el('p','Mehrteiliger Upload mit Episodenkennungen – nicht als einzelner Film zusammenfassen.','portal-warning'));
  if(manifest.content_format_hint==='clip')
    host.append(el('p','ArchiveMedia erkennt Hinweise auf Trailer oder Clips, keine bestätigte Filmfassung.','portal-warning'));
  host.append(el('p','Sprache laut Archivbeschreibung: '+
    archiveLanguages(manifest.upload_language_codes)+
    ' · Sprachhinweise sind keine bestätigten Tonspuren.','muted'));
  if(manifest.upload_audio_hint_languages?.length)
    host.append(el('p','Audio-Hinweis aus Upload-Titel: '+
      archiveLanguages(manifest.upload_audio_hint_languages)+' (ungeprüft)','muted'));
  if(itemId&&(manifest.video_variants||[]).length>1)host.append(archiveSelectionPanel(itemId,manifest));
  if(itemId&&(manifest.bluray||manifest.other_media?.length||manifest.external_ids?.length))host.append(archiveExtrasPanel(itemId,manifest));
  const consent=el('label',undefined,'portal-consent');
  const checkbox=document.createElement('input');
  checkbox.type='checkbox';
  consent.append(checkbox,document.createTextNode(
    ' Ich bin berechtigt, für die technische Prüfung einen begrenzten Datenausschnitt von Archive.org abzurufen (max. 8 MiB je Video).'));
  host.append(consent);
  host.append(el('p','Ohne Berechtigung erfolgt kein Video-Datenabruf. Nur auf ausdrücklichen Klick – keine automatische Hintergrundprüfung.','muted'));
  const list=el('div',undefined,'portal-manifest-variants');
  for(const v of manifest.video_variants||[]){
    const box=el('div',undefined,'portal-manifest-variant');
    const name=v.title||v.filename;
    box.append(el('strong',name));
    const format=[v.kind==='series'&&v.episode!=null?
      'Folge '+(v.season!=null?'S'+v.season+' / ':'')+'E'+v.episode:null,
      v.kind==='series'&&v.episode==null?'Serienzugehörigkeit, Folge offen':null,
      archiveFormatLabel(v.file_role),v.format||null].filter(Boolean).join(' · ');
    box.append(el('small',format));
    box.append(el('small','Datei: '+v.filename));
    const infos=[];
    if(v.duration_seconds)infos.push('Laufzeit laut Archiv: '+(v.duration_seconds/60).toLocaleString('de-DE',{maximumFractionDigits:1})+' Min.');
    if(v.audio_hint_languages?.length)infos.push('Audio-Dateiname: '+archiveLanguages(v.audio_hint_languages));
    if(v.subtitle_hint_languages?.length)infos.push('Untertitel-Dateiname: '+archiveLanguages(v.subtitle_hint_languages));
    if(v.sidecar_subtitles?.length)infos.push('Untertiteldateien: '+v.sidecar_subtitles.length);
    if(v.size_bytes)infos.push('Größe: '+(v.size_bytes/1048576).toLocaleString('de-DE',{maximumFractionDigits:1})+' MiB');
    box.append(el('small',infos.length?infos.join(' · '):'Sprachen und Laufzeit nicht nachgewiesen'));
    if(v.identity_warning)box.append(el('small','Hinweis: '+v.identity_warning,'portal-warning'));
    const info=el('div',undefined,'portal-probe-info');
    info.append(archiveProbeSummary(probes[v.filename]));
    box.append(info);
    if(v.technical_probe_available){
      const btn=el('button','Format und Tonspuren prüfen (bis 8 MiB)','portal-verify');
      btn.type='button';
      btn.onclick=()=>{
        if(!checkbox.checked){notice('Zunächst die Berechtigung zum Teilabruf bestätigen.','error');return;}
        busy(btn,async()=>{
          const result=await api('portal-archive-probe',{
            id:itemId,filename:v.filename,acknowledged:true});
          info.replaceChildren(archiveProbeSummary(result.probe));
          notice('Technische Teilprüfung abgeschlossen: '+(result.probe.state||'unbekannt'));
        });
      };
      box.append(btn);
    }
    box.append(archiveDownloadButton(itemId,v,manifest));
    list.append(box);
  }
  if(!list.childElementCount)
    list.append(el('p','Keine relevanten, längeren Videodateien gefunden. Kleine Clips und andere Dateitypen bleiben ausgeblendet.','muted'));
  host.append(list);
  host.append(el('small','FFprobe/Containerindex bestätigen nur deklarierte Ton- und Untertitelspuren, nicht die tatsächlich gesprochene Sprache oder die Vollständigkeit des Films.','portal-rights'));
}

function portalView(name){
  $('portals').dataset.platform=name;
  for(const b of document.querySelectorAll('.platform-tab'))
    b.classList.toggle('active',b.dataset.platform===name);
  $('portal-source').value=name==='archive'?'internet_archive':name==='netzkino'?'netzkino':'';
  $('portal-language').value=name==='archive'?'de':'all';
  portalOffset=0;loadPortals();
  if(name==='mediatheken'){catalogKey='';loadCatalog().catch(()=>{});loadTree().catch(()=>{});}
  if(name==='netzkino')window.MediathekAtlasNetzkino?.refresh?.();
  if(name==='pluto')window.MediathekAtlasPluto?.refresh?.();
  if(name==='justwatch')window.MediathekAtlasJustWatch?.refresh?.();
  if(name==='rakuten')window.MediathekAtlasRakuten?.refresh?.();
  if(name==='youtube')window.MediathekAtlasYouTube?.refresh?.();
  if(name==='joyn')window.MediathekAtlasJoyn?.refresh?.();
  if(name==='toggo')window.MediathekAtlasToggo?.refresh?.();
  if(name==='crunchyroll')window.MediathekAtlasCrunchyroll?.refresh?.();
  if(name==='plex')window.MediathekAtlasPlex?.refresh?.();
  if(name==='servustv')window.MediathekAtlasServusTV?.refresh?.();
  if(name==='redbulltv')window.MediathekAtlasRedBullTV?.refresh?.();
  if(name==='dmax')window.MediathekAtlasDmax?.refresh?.();
  if(name==='filmfriend')window.MediathekAtlasFilmfriend?.refresh?.();
  if(name==='dailyme')window.MediathekAtlasDailyme?.refresh?.();
  if(name==='rtlplus')window.MediathekAtlasRtlPlus?.refresh?.();
  if(name==='lokal')window.AtlasLokal?.reload?.();
}
for(const b of document.querySelectorAll('.platform-tab'))
  b.onclick=()=>portalView(b.dataset.platform);
function portalScopeState(state){
  return ({queued:'wartet',running:'läuft',paused:'pausiert',complete:'fertig',retry:'neuer Versuch geplant',error:'angehalten nach Fehler',stalled:'angehalten, kein Fortschritt'})[state]||state;
}
function portalScopeTitle(kind){
  return ({item:'Einzelne Archive.org-URL',collection:'Sammlung',uploader:'Öffentlicher Uploader',anime:'Anime-Themensuche'})[kind]||kind;
}
function displayPortalControls(data){
  const control=data.platform_control||{max_active_platforms:3,active_platforms:0,platforms:[]};
  $('platform-max-active').value=String(control.max_active_platforms||3);
  const cards=$('platform-dashboard');cards.replaceChildren();
  const summary=el('article',undefined,'platform-stat');
  summary.append(el('strong','Aktive externe Scanner: '+(control.active_platforms||0)+' / maximal '+control.max_active_platforms));
  summary.append(el('small','Der deutsche Mediathek-Katalog ist unabhängig. Nur tatsächlich angeschlossene Plattformen zählen.'));
  cards.append(summary);
  // Netzkino/Pluto have their own cards below (catalogue, IMDb/TVDB check, offline copies).
  for(const p of (control.platforms||[]).filter(x=>!(data.film_platforms||[]).some(f=>f.source===x.source))){
    const card=el('article',undefined,'platform-stat');
    card.append(el('strong',p.name+' · '+(p.enabled?'Aktiv':p.can_scan?'Pausiert':'Manuell')));
    card.append(el('small',p.can_scan?'Konfigurierte Metadaten-Worker: '+p.workers:'Externer Portal-Scanner nicht verfügbar; Netzkino-GraphQL-Abgleich über den Netzkino-Reiter'));
    const queues=p.queues||{};
    card.append(el('small','Scanbereiche · wartend: '+(queues.queued||0)+
      ' · laufend: '+(queues.running||0)+' · abgeschlossen: '+(queues.complete||0)));
    cards.append(card);
  }
  for(const p of data.film_platforms||[]){
    const card=el('article',undefined,'platform-stat platform-stat-'+p.source);
    const phase=p.running?'Abgleich läuft':p.last_result==='complete'?'Aktuell':p.last_result==='partial'?'Teilweise':p.titles?'Gespeicherter Bestand':p.last_result==='failed'?'Fehlgeschlagen':'Noch nicht geladen';
    card.append(el('strong',p.name+' · '+phase));
    card.append(el('small',countLabel(p.titles||0)+' Filme & Serien'+(p.channels?' · '+p.channels+' Live-Sender':'')+(p.playable!==undefined?' · '+(p.playable||0)+' im Player abspielbar':'')+(p.last_success?' · Stand '+new Date(p.last_success*1000).toLocaleString('de-DE'):'')));
    const ref=p.reference||{},by=ref.by_status||{};
    card.append(el('small','IMDb/TVDB-Abgleich: '+(ref.checked||0)+' geprüft · '+(by.candidate||0)+' eindeutig · '+(by.review||0)+' zu prüfen'));
    const off=p.offline||{};
    card.append(el('small','Offline ('+p.offline_days+' Tage): '+(off.done||0)+' verfügbar · '+((off.queued||0)+(off.downloading||0)+(off.tagging||0))+' in Arbeit'+(off.error?' · '+off.error+' Fehler':'')));
    const open=el('button','Öffnen');open.type='button';open.onclick=()=>portalView(p.source);card.append(open);
    cards.append(card);
  }
  const archive=(control.platforms||[]).find(p=>p.source==='internet_archive');
  if(archive){
    $('archive-scanner-enabled').checked=archive.enabled;
    $('archive-scanner-workers').value=String(Math.min(2,archive.workers));
    $('archive-scanner-locale').value=archive.locale;
    archiveProbeAuto().catch(()=>{});
  }
  const host=$('archive-scope-results');host.replaceChildren();
  if(!data.archive_scopes?.length)host.append(el('p','Noch keine einzelnen URLs, Sammlungen oder Uploader für diesen begrenzten Scanner hinterlegt.','muted'));
  for(const scope of data.archive_scopes||[]){
    const card=el('article',undefined,'platform-scope-item');
    card.append(el('strong',portalScopeTitle(scope.kind)+' · '+scope.scope));
    if(scope.label&&scope.label!==scope.scope)card.append(el('small',scope.label+' · automatisch vorgemerkt, startet erst auf deinen Klick','muted'));
    // 0.5.92 (ArchiveMedia clean_scan/scan_recovery): plain state, coverage against Archive.org's own total, time windows.
    const stopped=['error','stalled'].includes(scope.state),facts=scope.coverage||{};
    card.append(el('small','Status: '+portalScopeState(scope.state)+' · Priorität '+scope.priority+
      ' · Seiten '+scope.pages_done+' · Gelesen '+countLabel(scope.imported)+
      (facts.provider_total!=null?' von '+countLabel(facts.provider_total)+' laut Archive.org':'')));
    card.append(el('small',(facts.windows?'Große Quelle, in Zeitfenstern gelesen: '+countLabel(facts.windows_done)+' von '+countLabel(facts.windows)+' fertig':'Nächste Seite '+scope.cursor)+
      ' · Budget '+scope.page_budget+' Seiten pro Start'));
    if(facts.coverage==='needs_review')card.append(el('small','Fertig, aber '+(facts.windows_failed?'ein Zeitfenster ließ sich nicht lesen'+(facts.gap?' und ':''):'')+
      (facts.gap?countLabel(facts.gap)+' Uploads weniger gelesen als Archive.org nennt':'')+'. „Neu durchsuchen“ liest die Quelle noch einmal; Gefundenes bleibt.','portal-warning'));
    if(facts.verified===false&&scope.state!=='complete')card.append(el('small','Dieser Scan wurde vor 0.5.92 begonnen und läuft in der alten Reihenfolge zu Ende. „Neu durchsuchen“ stellt auf die geprüfte Suche um.','muted'));
    if(scope.state==='stalled')card.append(el('small','Archive.org lieferte wiederholt nicht die angefragte Seite. Die Position ist gemerkt; „Start / Fortsetzen“ versucht es erneut.','portal-warning'));
    if(scope.last_error)card.append(el('small','Letzter Fehler: '+scope.last_error,'portal-warning'));
    const actions=el('div',undefined,'platform-scope-actions');
    const active=scope.enabled&&!stopped;
    const toggle=el('button',active?'Pausieren':'Start / Fortsetzen');
    toggle.type='button';
    toggle.onclick=()=>busy(toggle,async()=>{
      await api('portal-scope-control',{id:scope.id,action:active?'pause':'start'});
      await loadPortals();
    });
    actions.append(toggle);
    const promote=el('button','Priorität 0');
    promote.type='button';
    promote.onclick=()=>busy(promote,async()=>{
      await api('portal-scope-control',{id:scope.id,action:'priority',priority:0});
      await loadPortals();
    });
    actions.append(promote);
    if(scope.state!=='running'&&scope.kind!=='item'&&(scope.pages_done||stopped)){
      const again=el('button','Neu durchsuchen');again.type='button';
      again.title='Liest die Quelle von vorn. Bereits gefundene Uploads bleiben erhalten, die Zähler des alten Laufs werden aufbewahrt.';
      again.onclick=()=>busy(again,async()=>{
        await api('portal-scope-control',{id:scope.id,action:'rescan'});
        await loadPortals();notice('Quelle wird von vorn gelesen. Bereits Gefundenes bleibt erhalten.');
      });
      actions.append(again);
    }
    if(scope.state!=='running'){
      const remove=el('button','Entfernen');remove.type='button';
      remove.onclick=()=>busy(remove,async()=>{
        await api('portal-scope-control',{id:scope.id,action:'remove'});
        await loadPortals();
      });
      actions.append(remove);
    }
    card.append(actions);host.append(card);
  }
}
// 0.5.92 (ArchiveMedia catalog_transfer): hand the found uploads to another installation as one file.
$('archive-list-export').onclick=e=>busy(e.target,async()=>{
  const r=await request('archive-list-export');
  if(!r.ok)throw Error((await r.json().catch(()=>({}))).error||'Die Liste konnte nicht erstellt werden');
  const url=URL.createObjectURL(await r.blob()),a=el('a');a.href=url;a.download='MediathekAtlas_Archive-Liste_'+new Date().toISOString().slice(0,10)+'.zip';a.click();
  setTimeout(()=>URL.revokeObjectURL(url),10000);
  $('archive-list-status').textContent='Liste gespeichert. Auf der anderen Installation über „Liste einlesen“ übernehmen.';
});
$('archive-list-import').onclick=()=>$('archive-list-file').click();
$('archive-list-file').onchange=e=>{
  const file=e.target.files[0];e.target.value='';
  if(!file)return;
  busy($('archive-list-import'),async()=>{
    $('archive-list-status').textContent='„'+file.name+'“ wird geprüft und eingelesen …';
    const control=new AbortController(),timer=setTimeout(()=>control.abort(),600000);
    let r;
    try{r=await fetch('/api/archive-list-import',{method:'POST',headers:{'Content-Type':'application/zip','X-Atlas-Token':token},body:file,signal:control.signal});}
    catch(error){$('archive-list-status').textContent='';throw Error('Die Liste konnte nicht übertragen werden.');}
    finally{clearTimeout(timer);}
    const d=await r.json().catch(()=>({}));
    if(!r.ok){$('archive-list-status').textContent='';throw Error(d.error||'Die Liste wurde nicht angenommen');}
    $('archive-list-status').textContent=(d.added===1?'1 neuer Upload':countLabel(d.added)+' neue Uploads')+' übernommen, '+(d.known===1?'1 war':countLabel(d.known)+' waren')+' schon bekannt (Liste aus '+d.written_by+', '+countLabel(d.items)+' Uploads). '+d.note;
    notice(countLabel(d.added)+' Uploads aus der Liste übernommen.');
    await loadPortals();
  });
};
$('platform-global-controls').onsubmit=e=>{
  e.preventDefault();
  const button=$('platform-global-controls').querySelector('button');
  busy(button,async()=>{
    await api('portal-controls',{max_active:Number($('platform-max-active').value)});
    await loadPortals();notice('Globale Obergrenze gespeichert.');
  });
};
$('platform-archive-settings').onsubmit=e=>{
  e.preventDefault();
  const button=$('platform-archive-settings').querySelector('button');
  busy(button,async()=>{
    await api('portal-controls',{
      source:'internet_archive',enabled:$('archive-scanner-enabled').checked,
      workers:Number($('archive-scanner-workers').value),
      locale:$('archive-scanner-locale').value});
    await loadPortals();
    notice('Internet-Archive-Scansteuerung gespeichert.');
  });
};
// L4 (Bestandsaufnahme Archive Media): Spurprüfung im Hintergrund mit Tagesbudget, Standard aus
function archiveProbeAutoShow(st){
  $('archive-probe-auto-enabled').checked=!!st.enabled;$('archive-probe-auto-mb').value=String(st.daily_mb);
  $('archive-probe-auto-status').textContent=(st.enabled?'Eingeschaltet':'Ausgeschaltet')+' · heute '+String(st.used_mb).replace('.',',')+' von '+st.daily_mb+' MB'+
    (st.enabled&&!st.budget_left?' (Budget für heute verbraucht)':'')+' · '+countLabel(st.checked)+' geprüft'+(st.skipped?' · '+countLabel(st.skipped)+' ohne prüfbare Datei':'')+(st.failed?' · '+countLabel(st.failed)+' nicht erreichbar (neuer Versuch nach 7 Tagen)':'');
}
async function archiveProbeAuto(){archiveProbeAutoShow(await api('archive-probe-auto'));}
$('archive-probe-auto').onsubmit=e=>{
  e.preventDefault();
  busy($('archive-probe-auto').querySelector('button'),async()=>{
    archiveProbeAutoShow(await api('archive-probe-auto',{enabled:$('archive-probe-auto-enabled').checked,daily_mb:Number($('archive-probe-auto-mb').value)}));
    notice('Spurprüfung gespeichert.');
  });
};
$('archive-scope-kind').onchange=()=>{
  const kind=$('archive-scope-kind').value;
  $('archive-scope-value').placeholder=kind==='item'?'https://archive.org/details/...':
     kind==='collection'?'Collection-ID, z. B. anime':kind==='anime'?'feste Themensuche, kein Eintrag nötig':'@OeffentlicherName';
  // L3: die Anime-Themensuche ist eine feste Abfrage (aus Archive Media); die Sammlung „anime“ geht über Collection-ID
  $('archive-scope-value').required=kind!=='anime';$('archive-scope-value').disabled=kind==='anime';
  if(kind==='anime')$('archive-scope-value').value='';
  $('archive-scope-priority').value=kind==='item'?'0':kind==='uploader'?'10':kind==='anime'?'15':'20';
};
$('archive-scope-add').onsubmit=e=>{
  e.preventDefault();
  const button=$('archive-scope-add').querySelector('button');
  busy(button,async()=>{
    await api('portal-scope-add',{kind:$('archive-scope-kind').value,
      value:$('archive-scope-kind').value==='anime'?'discovery':$('archive-scope-value').value.trim(),
      priority:Number($('archive-scope-priority').value),
      page_budget:Number($('archive-scope-budget').value)});
    $('archive-scope-value').value='';
    await loadPortals();
    notice('Scanbereich gespeichert. Zum tatsächlichen Start Freigabe per Start-Schalter nötig.');
  });
};
/* 0.5.82: works on top of the Archive.org uploads (archive_recognition.py, from Archive Media). */
let portalWork=null;   // {id,title}: only the uploads of this work are listed
const PORTAL_REF_URL={'IMDb Offline':id=>/^tt\d+$/.test(id)?'https://www.imdb.com/title/'+id+'/':'',IMDb:id=>/^tt\d+$/.test(id)?'https://www.imdb.com/title/'+id+'/':'',
  TMDB:()=>'',TVDB:()=>'',OMDb:id=>/^tt\d+$/.test(id)?'https://www.imdb.com/title/'+id+'/':'',Wikidata:id=>/^Q\d+$/.test(id)?'https://www.wikidata.org/wiki/'+id:''};
function portalWorkStatus(work){
  if(work.reference)return 'Erkannt';
  if(work.anilist)return 'Anime erkannt (AniList)';
  return {unchecked:'Noch nicht geprüft',review:'Mehrere mögliche Treffer',no_match:'Kein Treffer in den Datenbanken',partial:'Datenbanken gerade nicht erreichbar'}[work.status]||'Nicht zugeordnet';
}
function portalWorkLine(work,withUploads){
  const box=el('div',undefined,'portal-work'+(work.reference||work.anilist?' known':''));
  const kind=work.kind==='series'?'Serie':'Film';
  const name=work.anilist&&!work.reference?(work.anilist.title||work.title):work.title;
  const head=el('strong',portalWorkStatus(work)+': '+name+(work.year?' ('+work.year+')':'')+' · '+kind);
  box.append(head);
  const facts=[];
  if(work.season||work.episode)facts.push((work.season?'Staffel '+work.season:'')+(work.season&&work.episode?', ':'')+(work.episode?'Folge '+work.episode:''));
  if(work.reference)facts.push(work.reference.provider.replace(' Offline','')+' '+work.reference.id);
  if(work.anilist)facts.push('AniList '+work.anilist.id+(work.anilist.episodes?' · '+work.anilist.episodes+' Folgen':''));
  if(typeof work.rating==='number'&&work.rating>0)facts.push('★ '+work.rating.toLocaleString('de-DE'));
  if(work.year_source==='reference'&&work.year_upload)facts.push('Jahr aus der Datenbank (Upload nennt '+work.year_upload+')');
  if(work.year_source==='reference'&&!work.year_upload)facts.push('Jahr aus der Datenbank');
  if(work.year_source==='anilist')facts.push('Jahr von AniList');
  if(!work.reference&&!work.anilist&&work.query_title)facts.push('Gesucht als „'+work.query_title+'“');
  if(facts.length)box.append(el('small',facts.join(' · ')));
  const row=el('div',undefined,'portal-work-actions');
  const url=work.reference?(PORTAL_REF_URL[work.reference.provider]||(()=>''))(work.reference.id):work.anilist?'https://anilist.co/anime/'+work.anilist.id:'';
  if(url){const a=el('a','Eintrag in der Datenbank','portal-link');a.href=url;a.target='_blank';a.rel='noopener noreferrer';row.append(a);}
  if(withUploads&&work.uploads>1){
    const all=el('button',work.uploads+' Uploads zu diesem Werk');all.type='button';
    all.onclick=()=>{portalWork={id:work.group,title:name};portalOffset=0;$('portal-view').value='uploads';$('portal-source').value='internet_archive';$('portal-language').value='all';$('portal-filter').value='';loadPortals();};
    row.append(all);
  }
  const again=el('button',work.status==='unchecked'?'Jetzt prüfen':'Neu prüfen');again.type='button';again.title='Fragt IMDb, TVDB und TMDB für dieses Werk jetzt ab';
  again.onclick=()=>busy(again,async()=>{await api('archive-work-check',{id:work.id,force:true});await loadPortals();});
  row.append(again);
  box.append(row);
  return box;
}
function portalWorkCard(work){
  const showUploads=()=>{portalWork={id:work.group,title:work.title};portalOffset=0;$('portal-view').value='uploads';$('portal-source').value='internet_archive';$('portal-language').value='all';$('portal-filter').value='';loadPortals();};
  if(window.AtlasCards?.shell){   // 0.6.275: Katalogkarte Variante A
    const extra=el('div',undefined,'atlas-uc-extra');
    if((work.titles||[]).length>1)extra.append(el('small','Schreibweisen: '+work.titles.join(' · '),'muted'));
    extra.append(portalWorkLine(work,false));
    return window.AtlasCards.shell({poster:work.poster||'',source:'Internet Archive · Werk',title:work.title,onOpen:showUploads,
      meta:[work.year,work.kind==='series'?'Serie':'Film',work.uploads+(work.uploads===1?' Upload':' Uploads')].filter(Boolean).join(' · '),
      badges:typeof work.rating==='number'&&work.rating>0?[el('span','★ '+work.rating.toLocaleString('de-DE'),'atlas-uc-lang')]:[],
      extra,   // 0.6.276 K7: Zustand steht in der Erkennungsbox, keine zweite Plakette
      main:{label:work.uploads===1?'Upload zeigen':'Alle '+work.uploads+' Uploads zeigen',onClick:showUploads}});
  }
  const card=el('article',undefined,'portal-result');
  card.append(el('h4',work.title+(work.year?' ('+work.year+')':'')));
  card.append(el('p',(work.kind==='series'?'Serie':'Film')+' · '+work.uploads+(work.uploads===1?' Upload':' Uploads')+' bei Archive.org','muted'));
  if((work.titles||[]).length>1)card.append(el('small','Schreibweisen: '+work.titles.join(' · '),'muted'));
  card.append(portalWorkLine(work,false));
  const open=el('button',work.uploads===1?'Upload zeigen':'Alle '+work.uploads+' Uploads zeigen','primary');open.type='button';
  open.onclick=showUploads;
  card.append(open);
  return card;
}
function portalWorkFilter(){
  const box=$('portal-work-filter');box.replaceChildren();box.hidden=!portalWork;
  if(!portalWork)return;
  box.append(el('span','Uploads zum Werk „'+portalWork.title+'“'));
  const all=el('button','Alle Uploads zeigen');all.type='button';all.onclick=()=>{portalWork=null;portalOffset=0;loadPortals();};
  box.append(all);
}
async function loadPortalWorks(){
  const [state,result]=await Promise.all([api('portals'),api('archive-works?'+new URLSearchParams({query:$('portal-filter').value.trim(),offset:portalOffset}))]);
  displayPortalControls(state);
  const sum=result.summary||{};
  $('portal-total').textContent='('+countLabel(result.total)+' Werke)';
  $('portal-status').textContent='Internet Archive · '+countLabel(sum.uploads)+' Uploads in '+countLabel(sum.works)+' Werken · '+countLabel(sum.recognised)+' erkannt'+
    (sum.year_repaired?' · '+countLabel(sum.year_repaired)+' mit berichtigtem Jahr':'')+(sum.works>sum.checked?' · '+countLabel(sum.works-sum.checked)+' noch zu prüfen'+(result.auto?' (läuft im Hintergrund)':' (automatischer Abgleich ist ausgeschaltet)'):'');
  const host=$('portal-items');host.replaceChildren();host.classList.toggle('atlas-uc-grid',!!window.AtlasCards?.shell);
  if(!result.items.length)host.append(el('p','Noch keine Werke. Oben nach Archivfilmen suchen; gespeicherte Uploads werden hier zu Werken zusammengefasst.','muted'));
  else for(const work of result.items)host.append(portalWorkCard(work));
  $('portal-prev').disabled=portalOffset<=0;
  $('portal-next').disabled=portalOffset+result.items.length>=result.total;
}
async function loadPortals(){
  if(appStopped||$('portals').hidden||portalBusy)return;
  portalBusy=true;
  try{
    const works=$('portal-view').value==='works';
    $('portal-source').disabled=works;$('portal-language').disabled=works;
    if(works)portalWork=null;
    portalWorkFilter();
    if(works){await loadPortalWorks();return;}
    const filters=new URLSearchParams({source:$('portal-source').value,
      query:$('portal-filter').value.trim(),offset:portalOffset,locale:$('portal-language').value});
    if(portalWork)filters.set('work',portalWork.id);
    const [state,result]=await Promise.all([api('portals'),api('portal-items?'+filters)]);
    displayPortalControls(state);
    $('portal-total').textContent='('+countLabel(result.total)+')';
    const parts=state.sources.map(s=>s.name+': '+countLabel(s.items));
    $('portal-status').textContent='Gespeicherte Angebote · '+parts.join(' · ');
    const host=$('portal-items');host.replaceChildren();host.classList.toggle('atlas-uc-grid',!!window.AtlasCards?.shell);
    if(!result.items.length){
      host.append(el('p','Noch keine gespeicherten Filmverweise. Oben nach Archivfilmen suchen oder einen Netzkino-Filmlink hinzufügen.','muted'));
    } else for(const item of result.items)host.append(portalItemCard(item));
    $('portal-prev').disabled=portalOffset<=0;
    $('portal-next').disabled=portalOffset+result.items.length>=result.total;
  }catch(e){$('portal-status').textContent=e.message;notice(e.message,'error');}
  finally{portalBusy=false;}
}
$('portal-archive-search').onsubmit=e=>{
  e.preventDefault();
  busy($('portal-archive-search').querySelector('button'),async()=>{
    const query=$('portal-archive-query').value.trim();
    const result=await api('portal-search',{source:'internet_archive',query});
    portalOffset=0;portalWork=null;$('portal-view').value='uploads';$('portal-source').value='internet_archive';$('portal-filter').value='';
    await loadPortals();
    notice(countLabel(result.added_or_updated)+' Archive-Metadatensätze übernommen. Rechte und Downloads bleiben ungeprüft.');
  });
};
$('portal-netzkino-add').onsubmit=e=>{
  e.preventDefault();
  busy($('portal-netzkino-add').querySelector('button'),async()=>{
    const result=await api('portal-netzkino-add',{
      title:$('portal-netzkino-title').value.trim(),
      url:$('portal-netzkino-url').value.trim(),
      year:$('portal-netzkino-year').value.trim()||null
    });
    portalOffset=0;$('portal-source').value='netzkino';$('portal-filter').value='';
    $('portal-netzkino-add').reset();
    await loadPortals();
    notice('Netzkino-Filmverweis gespeichert – keine automatische Medienübernahme.');
  });
};
$('portal-filter-run').onclick=()=>{portalOffset=0;loadPortals();};
$('portal-source').onchange=()=>{portalOffset=0;portalWork=null;loadPortals();};
$('portal-view').onchange=()=>{portalOffset=0;loadPortals();};
$('portal-language').onchange=()=>{portalOffset=0;loadPortals();};
$('portal-filter').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();portalOffset=0;loadPortals();}};
$('portal-prev').onclick=()=>{portalOffset=Math.max(0,portalOffset-40);loadPortals();};
$('portal-next').onclick=()=>{portalOffset+=40;loadPortals();};
// 0.6.216 (BEFUND-06215: Senderbilder von ARD/ZDF sind 16:9-Szenenbilder und wurden in Hochformat-Kacheln beschnitten):
// ein Querformat-Bild in einem Poster-Rahmen wird ganz gezeigt (contain auf dunklem Grund), statt mittig abgeschnitten.
(()=>{const FRAMES='.wm-poster .wm-art,.tv-poster,.atlas-uc-poster,.grid:not(.episode-list) .art,#detail-cover,.atlas-watch-art,.person-art';
window.atlasMarkLandscape=img=>{if(!img||img.tagName!=='IMG'||!img.naturalWidth||!img.closest(FRAMES))return false;
const wide=img.naturalWidth>=img.naturalHeight*1.2;img.classList.toggle('is-landscape',wide);return wide;};
document.addEventListener('load',e=>window.atlasMarkLandscape(e.target),true);})();

// 0.6.219 (Björn 1.12.2026: „NFO für heruntergeladene Filme anlegen“): erst zeigen, was geschähe, dann auf Klick schreiben.
(()=>{const b=$('download-nfo-check'),out=$('download-nfo-result');if(!b||!out)return;
 const text=r=>{const p=[];if(r.created)p.push(r.created+' anlegen');if(r.updated)p.push(r.updated+' um die Erkennung ergänzen');
  const rest=[];if(r.conflicts)rest.push(r.conflicts+' mit anderer Kennung als der Katalog (bleiben unverändert)');if(r.unreadable)rest.push(r.unreadable+' unlesbar');if(r.missing_files)rest.push(r.missing_files+' Dateien nicht gefunden');if(r.outside)rest.push(r.outside+' außerhalb des Download-Ordners (bleiben unverändert)');
  return r.checked+' Filme geprüft'+(p.length?': '+p.join(', '):', alles aktuell')+(rest.length?' · '+rest.join(' · '):'');};
 b.onclick=async()=>{b.disabled=true;out.textContent='Wird geprüft …';out.querySelector?.('button')?.remove();
  try{const r=await api('download-nfo',{apply:false});out.textContent=text(r);
   if(r.created||r.updated){const go=el('button','Jetzt schreiben','primary');go.type='button';go.style.marginLeft='10px';go.onclick=async()=>{go.disabled=true;try{const w=await api('download-nfo',{apply:true});out.textContent='Erledigt: '+(w.created||0)+' angelegt, '+(w.updated||0)+' ergänzt (alte NFO als .nfo.bak).';}catch(e){out.textContent='Fehler: '+e.message;}};out.append(go);}}
  catch(e){out.textContent='Prüfung nicht möglich: '+e.message;}finally{b.disabled=false;}};})();
