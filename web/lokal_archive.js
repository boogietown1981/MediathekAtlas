// 0.6.151: Lokale Filmarchive auf Ordnern und Freigaben (lokal.py).
// Björn (26.11.2026): Filmarchive auf Shares einbinden; vorhandene NFO-Dateien gleich nutzen, sonst Dateinamen
// einlesen und über die Erkennung zuordnen. Plattformen → „Lokale Medien“ (bis 0.6.173 Einstellungen → „Lokale Filmarchive“): Ordner (einer je Zeile),
// Speichern & einlesen, Jetzt einlesen, Stand je Ordner. Die Titel erscheinen im Katalog unter „Lokales Archiv“.
// 0.6.174 (Björn 29.11.2026): dauerhaft unter Plattformen → „Lokale Medien“; Ordner per Auswahlfenster
// (web/folder_picker.js) hinzufügen und je Ordner entfernen, Tippen nur noch als Rückfall („Pfade von Hand bearbeiten“).
(function(){
const card=$('lokal-archive-panel');
if(!card)return;
let timer=0,current=[],currentEx=[];
const visible=()=>$('portals')?.dataset.platform==='lokal'&&!$('portals').hidden;
const num=n=>Number(n||0).toLocaleString('de-DE');
const when=ts=>ts?new Date(ts*1000).toLocaleString('de-DE',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}):'noch nie';
let last=null;
// 0.6.249: Fortschritt des Spurenlaufs (lokal_tracks.py): Dateien gelesen, NFO ergänzt, Fehler (0.6.279: ohne Dateinamen)
function tracksText(t){
 if(!t||!t.total)return '';
 const parts=['Ton- und Untertitelspuren: '+num(t.read)+' von '+num(t.total)+' Dateien gelesen'];
 if(t.nfo_added)parts.push(num(t.nfo_added)+' NFO ergänzt');
 if(t.nfo_skipped)parts.push(num(t.nfo_skipped)+' NFO nicht beschreibbar');
 if(t.errors)parts.push(num(t.errors)+' nicht lesbar');
 if(!t.running&&t.finished)parts.push('Stand '+when(t.finished));
 return (t.running?'⏳ ':'')+parts.join(' · ')+(t.last_error?' · Hinweis: '+t.last_error:'');}
function render(d){
 last=d;
 current=d.dirs||[];currentEx=d.excludes||[];
 const box=$('lokal-archive-dirs');
 if(box&&document.activeElement!==box&&!box.dataset.dirty)box.value=(d.dirs||[]).join('\n');
 const status=$('lokal-archive-status');
 const total=[d.movies?num(d.movies)+' Filme':'',d.series?num(d.series)+' Serien mit '+num(d.episodes)+' Folgen':'',
  d.with_nfo?num(d.with_nfo)+' mit NFO-Datei':'',d.offline?num(d.offline)+' gerade nicht erreichbar':''].filter(Boolean);
 const pr=d.progress||{};
 // 0.6.193 (L4): Fortschritt beim Einlesen; ein während des Laufs gespeicherter Ordner wartet sichtbar
 status.textContent=d.running?'Wird eingelesen …'+(pr.folders?' Ordner '+num(pr.folder_no)+' von '+num(pr.folders)+(pr.files?' · '+num(pr.done)+' von '+num(pr.files)+' Dateien':''):'')+(d.queued?' · danach noch einmal':''):!(d.dirs||[]).length?'Noch kein Archivordner eingetragen.':
  (total.length?total.join(' · '):'Noch keine Videodateien gefunden.')+' · zuletzt eingelesen '+when(d.last_attempt)+
  (d.rhythm_label?' · Rhythmus '+d.rhythm_label+(d.auto&&d.next_attempt?', nächstes Einlesen '+when(d.next_attempt):'')+' (Verwaltung → Aufgaben)':'')+
  (d.last_error?' · Hinweis: '+d.last_error:'');
 let tracks=$('lokal-archive-tracks');
 if(!tracks){tracks=el('p',undefined,'muted');tracks.id='lokal-archive-tracks';tracks.setAttribute('role','status');status.after(tracks);}
 tracks.textContent=tracksText(d.tracks);tracks.hidden=!tracks.textContent;
 tracks.title='Liest die Spuren jeder Datei einmal (ffprobe). Fehlen sie in einer vorhandenen NFO, werden sie dort ergänzt; die alte NFO bleibt als ….nfo.bak daneben. Ohne NFO wird nichts angelegt.';
 const list=$('lokal-archive-folders');list.replaceChildren();
 for(const f of (d.folders||[]).filter(f=>current.includes(f.folder))){
  const li=el('li',undefined,'lokal-folder'+(f.reachable?'':' lokal-folder-offline'));
  // 0.6.249: eine eingebundene Netzfreigabe steht als eine Zeile „Server / Freigabe“, der interne Einhängepfad nur als Hinweis
  // 0.6.253: ein Unterordner der Freigabe steht als „Server / Freigabe / Ordner“ und wird nur ausgetragen (Freigabe bleibt)
  const share=window.AtlasShares?.byMount?.(f.folder),whole=share&&share.mountpoint===f.folder;
  const name=el('strong',share?window.AtlasShares.label(share,f.folder):f.folder);if(share)name.title=f.folder;li.append(name);
  if(share)li.append(el('span',' · '+window.AtlasShares.status(share),'muted'));
  const rm=whole?window.AtlasShares.removeButton(share):el('button','Entfernen','lokal-folder-remove');
  if(!whole){rm.type='button';rm.title='Ordner nicht mehr einlesen (Dateien bleiben unberührt)';
   rm.onclick=()=>{if(!confirm('„'+f.folder+'“ nicht mehr einlesen? Seine Titel verschwinden aus dem Katalog, die Dateien bleiben unberührt.'))return;
    busy(rm,()=>save(current.filter(x=>x!==f.folder),'Ordner entfernt.'));};}
  li.append(el('span',' · '+(f.pending?(f.waiting||d.running?'wartet – wird direkt danach eingelesen':'noch nicht eingelesen – startet gleich'):f.reachable?[num(f.files)+' Videos',f.new?num(f.new)+' neu':'',f.changed?num(f.changed)+' geändert':'',
   f.gone?num(f.gone)+' entfernt':'',f.small?(f.small===1?'1 kleines Video':num(f.small)+' kleine Videos')+' unter 20 MB übergangen (Vorschauen/Beispiele)':'',f.incomplete?'nicht fertig (Zeitbudget), wird fortgesetzt':''].filter(Boolean).join(' · '):
   'nicht erreichbar – Titel bleiben erhalten und sind als offline markiert'),'muted'));
  if(share&&window.AtlasShares.foldersButton&&!list.querySelector('[data-share-pick="'+CSS.escape(share.id)+'"]')){
   const pick=window.AtlasShares.foldersButton(share);pick.dataset.sharePick=share.id;li.append(pick);}
  if(share)li.append(window.AtlasShares.moreButton(share));
  li.append(rm);list.append(li);}
 window.AtlasShares?.list?.();
 if(!d.running)unassigned();
 clearTimeout(timer);if((d.running||d.tracks?.running)&&visible())timer=setTimeout(load,d.running?3000:10000);}
async function load(){try{render(await api('lokal'));}catch(e){$('lokal-archive-status').textContent=e.message;}}
// 0.6.260 (Björn 1.12.2026 22:18): nicht eindeutige Dateien (z. B. Privatvideos ohne Jahr, Kameranamen) werden nicht von selbst
// online gesucht. Sie stehen hier je Ordner; „Online suchen“ gibt eine Datei oder einen ganzen Ordner für den Abgleich frei.
let unassignedSeq=0;
async function unassigned(){
 const seq=++unassignedSeq;let d;try{d=await api('lokal-unassigned');}catch{return;}
 if(seq!==unassignedSeq)return;
 let box=$('lokal-unassigned');
 if(!box){box=el('details','', 'lokal-unassigned');box.id='lokal-unassigned';$('lokal-archive-folders').after(box);}
 const open=box.open;box.replaceChildren();box.hidden=!d.total;if(!d.total)return;box.open=open;
 const sum=el('summary');sum.append(el('strong','Nicht zugeordnet'),el('span',' · '+num(d.total)+(d.total===1?' Datei':' Dateien'),'muted'));box.append(sum);
 box.append(el('p','Diese Dateien sind nicht eindeutig als Film oder Serie zu erkennen (z. B. ohne Jahr, Kamera- oder Datumsname, nicht im IMDb-Archiv). Sie werden deshalb nicht von selbst im Internet gesucht und bekommen keine NFO. „Online suchen“ gibt sie für den Abgleich frei.','muted'));
 // je Unterordner (z. B. „Privat“), beschriftet relativ zum Archivordner
 const groups=new Map();for(const it of d.items){const k=it.dir||it.folder;if(!groups.has(k))groups.set(k,[]);groups.get(k).push(it);}
 for(const [folder,items] of groups){
  const sec=el('div',undefined,'lokal-unassigned-folder');const head=el('div',undefined,'lokal-unassigned-head');
  const base=items[0].folder||'',share=window.AtlasShares?.byMount?.(base),rel=folder.startsWith(base)?folder.slice(base.length).replace(/^[\\/]+/,''):'';
  const label=(share?window.AtlasShares.label(share,base):base)+(rel?' / '+rel.replace(/[\\/]+/g,' / '):'');
  const name=el('strong',label);name.title=folder;head.append(name,el('span',' · '+num(items.length),'muted'));
  const all=el('button','Online suchen ('+num(items.length)+(items.length===1?' Datei':' Dateien')+')');all.type='button';all.title='Nur die hier gezeigten Dateien dieser Gruppe für den Abgleich freigeben – Unterordner haben eine eigene Gruppe';
  all.onclick=()=>busy(all,async()=>{const r=await api('lokal-online',{folder});notice(num(r.allowed)+' zum Abgleich freigegeben – sie werden jetzt nacheinander gesucht.');unassigned();});
  head.append(all);sec.append(head);
  const ul=el('ul',undefined,'lokal-unassigned-list');
  for(const it of items){const li=el('li');li.append(el('span',(it.file||it.title)+(it.kind==='series'?' (Serie)':'')),el('span',' · '+it.reason,'muted'));
   const b=el('button','Online suchen');b.type='button';b.dataset.lokalOnline=it.id;
   b.onclick=()=>busy(b,async()=>{await api('lokal-online',{ids:[it.id]});notice('„'+(it.title||it.file)+'“ wird online gesucht.');unassigned();});
   li.append(b);ul.append(li);}
  sec.append(ul);box.append(sec);}
 if(d.total>d.items.length)box.append(el('p','… und '+num(d.total-d.items.length)+' weitere','muted'));
}
// 0.6.316 (Björn 8.12.2026: bei erkannten Filmen Name, Ordner und NFO prüfen und anpassen – „nach Vorschau und Klick“): die
// Vorschau rechnet nur; angepasst wird allein, was hier angekreuzt und mit dem Knopf bestätigt ist. Rücknahme der letzten Anpassung.
(function(){
 const box=el('details',undefined,'lokal-unassigned lokal-tidy');box.id='lokal-tidy';
 const sum=el('summary');sum.append(el('strong','Namen, Ordner und NFO erkannter Filme prüfen'));box.append(sum);
 const body=el('div');box.append(body);$('lokal-archive-folders').after(box);
 const base=p=>String(p||'').split(/[\\/]/).filter(Boolean).pop()||'';
 function show(d){
  body.replaceChildren();
  body.append(el('p','Für Filme mit sicherer Kennung schlägt die App den Namen „Titel (Jahr)“ vor, für Filme im eigenen Unterordner auch den Ordnernamen, und legt eine fehlende NFO an oder berichtigt eine falsche (die alte bleibt als Sicherung daneben). Geändert wird nur, was Sie ankreuzen und bestätigen. Es wird nichts gelöscht oder verschoben.','muted'));
  const status=el('p');status.id='lokal-tidy-status';status.setAttribute('role','status');
  status.textContent=num(d.checked)+' Filme geprüft: '+num(d.total)+(d.total===1?' Vorschlag':' Vorschläge')+', '+num(d.ok)+' passen schon'+(d.cosmetic?' (davon '+num(d.cosmetic)+' nur in der Schreibweise anders, sie bleiben wie sie sind)':'')+'.';body.append(status);
  const reasons=Object.entries(d.skipped||{});
  if(reasons.length)body.append(el('p','Nicht angefasst: '+reasons.map(([k,v])=>num(v)+' × '+k).join(' · '),'muted'));
  if(d.items.length){
   const bar=el('div',undefined,'lokal-unassigned-head');
   const all=el('button','Alle auswählen');all.type='button';all.id='lokal-tidy-all';
   const go=el('button','Ausgewählte anpassen');go.type='button';go.id='lokal-tidy-apply';go.disabled=true;
   const ul=el('ul',undefined,'lokal-unassigned-list lokal-tidy-list');
   const boxes=()=>[...ul.querySelectorAll('input[type=checkbox]')];
   const count=()=>{const n=boxes().filter(b=>b.checked).length;go.disabled=!n;go.textContent=n?'Ausgewählte anpassen ('+num(n)+')':'Ausgewählte anpassen';all.textContent=n===boxes().length?'Keine auswählen':'Alle auswählen';};
   for(const it of d.items){
    const li=el('li');const lab=el('label',undefined,'lokal-tidy-item');const cb=document.createElement('input');cb.type='checkbox';cb.value=it.id;cb.onchange=count;
    const text=el('span',undefined,'lokal-tidy-text');
    text.append(el('strong',it.new_title+' ('+it.new_year+')'));
    if(it.other_title)text.append(el('span','Titel der Kennung: '+it.other_title+' – der gezeigte Titel bleibt','lokal-tidy-line muted'));
    if(it.new_file!==it.file){const l=el('span',undefined,'lokal-tidy-line');l.append(el('span','Datei: '+it.file,'muted'),el('span',' → '+it.new_file));if(it.sidecars)l.append(el('span',' (+ '+num(it.sidecars)+(it.sidecars===1?' Begleitdatei)':' Begleitdateien)'),'muted'));text.append(l);}
    if(it.new_dir){const l=el('span',undefined,'lokal-tidy-line');l.append(el('span','Ordner: '+base(it.dir),'muted'),el('span',' → '+base(it.new_dir)));text.append(l);}
    if(it.nfo)text.append(el('span',it.nfo==='anlegen'?'NFO: wird angelegt':'NFO: wird berichtigt, die alte bleibt als Sicherung','lokal-tidy-line'));
    text.title=it.dir;lab.append(cb,text);li.append(lab);ul.append(li);}
   all.onclick=()=>{const on=boxes().some(b=>!b.checked);boxes().forEach(b=>{b.checked=on;});count();};
   go.onclick=()=>busy(go,async()=>{const ids=boxes().filter(b=>b.checked).map(b=>b.value);const r=await api('lokal-tidy',{ids});
    notice(num(r.done)+(r.done===1?' Film angepasst':' Filme angepasst')+(r.failed.length?' · '+num(r.failed.length)+' mit Hinweis: '+r.failed[0].reason:'')+'. Rücknahme über „Letzte Anpassung zurücknehmen“.');
    await refresh();load();window.AtlasUnified?.refresh?.();});
   bar.append(all,go);body.append(bar,ul);
   if(d.total>d.items.length)body.append(el('p','Gezeigt sind die ersten '+num(d.items.length)+' von '+num(d.total)+' – nach dem Anpassen folgen die nächsten.','muted'));}
  if(d.last){const undo=el('button','Letzte Anpassung zurücknehmen ('+num(d.last.items)+(d.last.items===1?' Film, ':' Filme, ')+when(d.last.at)+')');undo.type='button';undo.id='lokal-tidy-undo';
   undo.onclick=()=>busy(undo,async()=>{const r=await api('lokal-tidy-undo',{});notice(num(r.undone)+(r.undone===1?' Film':' Filme')+' wieder wie vorher'+(r.failed.length?' · '+num(r.failed.length)+' mit Hinweis: '+r.failed[0].reason:'')+'.');await refresh();load();window.AtlasUnified?.refresh?.();});
   body.append(undo);}
  const again=el('button','Vorschau neu berechnen');again.type='button';again.id='lokal-tidy-refresh';again.onclick=()=>busy(again,refresh);body.append(again);}
 // große Archive auf Netzfreigaben: die Vorschau listet jeden Filmordner einmal – bis zu 4 min warten (BEFUND-06316: 130 s)
 const apiTidy=async()=>{const r=await request('lokal-tidy',undefined,240000);const d=await r.json();if(!r.ok)throw Error(d.error||'Anfrage fehlgeschlagen');return d;};
 async function refresh(){body.replaceChildren(el('p','Vorschau wird berechnet – bei großen Archiven auf Netzfreigaben kann das ein paar Minuten dauern …','muted'));try{show(await apiTidy());}catch(e){body.replaceChildren(el('p',e.message,'muted'));}}
 box.addEventListener('toggle',()=>{if(box.open)refresh();});
})();
$('lokal-archive-dirs')?.addEventListener('input',e=>{e.target.dataset.dirty='1';});
async function save(dirs,text,ex){
 const box=$('lokal-archive-dirs');const d=await api('lokal-dirs',{dirs:Array.isArray(dirs)?dirs.join('\n'):dirs,...(ex?{excludes:ex}:{})});if(box)delete box.dataset.dirty;render(d);
 notice(text||(d.dirs.length?'Archivordner gespeichert, Einlesen läuft im Hintergrund.':'Keine Archivordner mehr eingetragen.'));
 window.AtlasUnified?.refresh?.();}
$('lokal-archive-save')?.addEventListener('click',e=>busy(e.currentTarget,()=>save($('lokal-archive-dirs').value)));
$('lokal-archive-pick')?.addEventListener('click',()=>{
 // Speichern im Fenster: eine Ablehnung („ganzes Laufwerk“, schon eingetragen) bleibt dort sichtbar (0.6.175)
 window.AtlasFolderPicker.open({mode:'dir',title:'Ordner für „Lokale Medien“ auswählen',remember:'lokal',start:current[current.length-1]||'',
  accept:async chosen=>{if(current.includes(chosen))throw new Error('Dieser Ordner ist schon eingetragen.');
   await save([...current,chosen],'„'+chosen+'“ hinzugefügt, Einlesen läuft im Hintergrund.');}});});
$('lokal-archive-goto')?.addEventListener('click',()=>{window.atlasShowView?.('portals');document.querySelector('.platform-tab[data-platform="lokal"]')?.click();});
$('lokal-archive-scan')?.addEventListener('click',e=>busy(e.currentTarget,async()=>{render(await api('lokal-scan',{}));notice('Einlesen gestartet.');}));
window.AtlasLokal={reload:load,rerender:()=>last&&render(last),folders:()=>current,excludes:()=>currentEx,set:(dirs,text,ex)=>save(dirs,text,ex),
 add:folder=>{if(current.includes(folder))throw new Error('Dieser Ordner ist schon eingetragen.');return save([...current,folder],'„'+folder+'“ hinzugefügt, Einlesen läuft im Hintergrund.');}};
})();
// 0.6.214 (Björn 1.12.2026): Netzfreigaben direkt einbinden (netshares.py) – Server per Bonjour suchen oder Namen
// eintippen (Rückfall), anmelden (Passwort geht einmal an den Server und in den Schlüsselbund) oder als Gast, Freigabe
// wählen, einbinden. Die Freigabe wird als Archivordner eingetragen und vor jedem Einlesen wieder verbunden.
(function(){
const btn=$('lokal-archive-share'),list=$('lokal-netshares');
if(!btn)return;
let dialog=null,info={available:true,shares:[]};
// 0.6.246: Liste/Einbinden warten bis 4 min (macOS-Abfrage zum Schlüsselbund bis 3 min, danach smbutil/mount_smbfs)
const apiWait=async(path,data)=>{const r=await request(path,data,240000);const d=await r.json();if(!r.ok)throw Error(d.error||'Anfrage fehlgeschlagen');return d;};
// 0.6.253: Unterordner einer Freigabe (Björn 1.12. 20:20) – Ordner liegt im Einhängeordner der Freigabe
const inside=(folder,s)=>{const p=String(s.mountpoint||'').replace(/[\\/]+$/,'');return !!p&&(folder===p||folder.startsWith(p+'/')||folder.startsWith(p+'\\'));};
const rest=(folder,s)=>folder&&folder!==s.mountpoint?folder.slice(String(s.mountpoint).replace(/[\\/]+$/,'').length+1).replace(/\\/g,'/'):'';
const label=(s,folder)=>'🖧 '+s.host+(s.protocol==='nfs'?':'+s.share+' (NFS)':' / '+s.share)+(rest(folder,s)?' / '+rest(folder,s):'');
const shareStatus=s=>(s.mounted?'verbunden':s.hanging?'Verbindung hängt – Server antwortet nicht':'nicht verbunden – wird in wenigen Minuten erneut verbunden')+' · '+(s.protocol==='nfs'?'ohne Anmeldung':s.guest?'als Gast':'Benutzer '+(s.user||''));
function removeButton(s){
 const nfs=s.protocol==='nfs';
 const rm=el('button','Trennen','lokal-folder-remove');rm.type='button';rm.title='Freigabe trennen und nicht mehr einlesen (Dateien bleiben unberührt)';
 rm.onclick=()=>{if(!confirm('„'+s.host+(nfs?':':' / ')+s.share+'“ trennen und nicht mehr einlesen? Die Dateien auf dem Server bleiben unberührt.'))return;
  busy(rm,async()=>{const r=await api('netshares-remove',{id:s.id});renderShares(r.netshares);window.AtlasLokal?.reload?.();notice('Freigabe getrennt.');});};
 return rm;}
// 0.6.253 (Björn 1.12. 20:20: „beim erneuten Hinzufügen nicht alles nochmal von vorne“): „Weitere …“ öffnet den Dialog
// gleich mit diesem Server und der gespeicherten Anmeldung und zeigt seine Freigaben
function moreButton(s){
 const b=el('button','Weitere …','lokal-folder-more');b.type='button';
 b.title='Weitere Freigabe dieses Servers oder einen Unterordner einbinden – ohne neue Anmeldung';
 b.onclick=()=>openDialog(s);return b;}
// 0.6.256: „Ordner wählen …“ an einer Freigabe mit Unterordnern öffnet gleich den Ordnerbaum (mehrere ankreuzen)
function foldersButton(s){
 const b=el('button','Ordner wählen …','lokal-folder-pick');b.type='button';
 b.title='Mehrere Ordner dieser Freigabe ankreuzen oder austragen';
 b.disabled=!s.mounted;if(!s.mounted)b.title='Freigabe ist gerade nicht verbunden';
 b.onclick=()=>pickInside(s.mountpoint,s.share);return b;}
// 0.6.249: Freigaben, die als Archivordner eingetragen sind, stehen dort als eine Zeile (lokal-archive-folders); hier nur die übrigen
function listShares(){
 if(!list)return;list.replaceChildren();
 const folders=window.AtlasLokal?.folders?.()||[];
 for(const s of info.shares||[]){
  if(folders.includes(s.mountpoint))continue;
  const used=folders.filter(f=>inside(f,s)).length;
  const li=el('li',undefined,'lokal-folder'+(s.mounted?'':' lokal-folder-offline'));
  li.append(el('strong',label(s)),el('span',' · '+shareStatus(s)+(used?' · '+used+(used===1?' Unterordner':' Unterordner')+' eingetragen':' · kein Ordner daraus eingetragen'),'muted'),foldersButton(s),moreButton(s),removeButton(s));list.append(li);}}
window.AtlasShares={byMount:m=>(info.shares||[]).find(s=>inside(m,s)),label,status:shareStatus,removeButton,moreButton,foldersButton,list:listShares};
function renderShares(d){
 info=d||info;listShares();window.AtlasLokal?.rerender?.();}
async function load(){try{renderShares(await api('netshares'));}catch(e){/* ältere Server */}}
function build(){
 dialog=el('dialog',undefined,'picker netshare-dialog');dialog.id='netshare-dialog';dialog.setAttribute('aria-label','Netzfreigabe einbinden');
 dialog.innerHTML='<div class="modalhead"><h2>Netzfreigabe einbinden</h2><button type="button" data-close aria-label="Schließen">✕</button></div>'+
  '<div class="netshare-body"><p class="muted" id="ns-intro">Server im Netz suchen, anmelden, Freigabe wählen. MediathekAtlas verbindet sie als Netzlaufwerk (SMB) und hält sie verbunden.</p>'+
  '<div class="netshare-row" id="ns-known-row" hidden><span class="muted">Bekannte Server:</span><span id="ns-known" class="netshare-servers"></span></div>'+
  '<div class="netshare-row"><button type="button" id="ns-search">Server suchen</button><span id="ns-servers" class="netshare-servers"></span></div>'+
  '<label>Server<input id="ns-host" autocomplete="off" spellcheck="false" placeholder="z. B. nas.local oder 192.168.1.10"></label>'+
  '<div class="netshare-row" role="radiogroup" aria-label="Art der Freigabe"><label class="netshare-check" title="Windows-, Mac- und NAS-Freigaben (empfohlen)"><input type="radio" name="ns-proto" id="ns-smb" value="smb" checked> SMB</label>'+
  '<label class="netshare-check" id="ns-nfs-label" title="Unix-/NAS-Exporte ohne Anmeldung; der Server muss diesen Rechner zulassen"><input type="radio" name="ns-proto" id="ns-nfs" value="nfs"> NFS</label></div>'+
  '<label class="netshare-check" id="ns-guest-label"><input type="checkbox" id="ns-guest"> Als Gast (ohne Anmeldung)</label>'+
  '<label id="ns-export-label" hidden title="Ausnahme: nur nötig, wenn der Server seine Exporte nicht nennt – sonst bitte aus der Liste wählen">Nur falls „Exporte anzeigen“ nichts findet: Export-Pfad<input id="ns-export" autocomplete="off" spellcheck="false" placeholder="z. B. /volume1/Filme"></label>'+
  '<div id="ns-login"><label>Benutzer<input id="ns-user" autocomplete="username" spellcheck="false"></label>'+
  '<label>Passwort<input id="ns-pass" type="password" autocomplete="current-password"></label>'+
  '<p class="muted" id="ns-store"></p></div>'+
  '<div class="netshare-row"><button type="button" id="ns-list" class="primary">Freigaben anzeigen</button></div>'+
  '<div id="ns-shares" class="picker-list" role="listbox" aria-label="Freigaben"></div><p id="ns-status" class="muted" role="status"></p></div>'+
  '<div class="picker-foot"><button type="button" data-close>Abbrechen</button><button type="button" id="ns-sub" class="primary" disabled title="Freigabe verbinden (ohne etwas einzulesen) und die Ordner darin ankreuzen">Weiter: Ordner wählen …</button></div>';
 document.body.append(dialog);
 const q=id=>dialog.querySelector('#'+id),status=t=>{q('ns-status').textContent=t;};
 let chosen='';
 for(const b of dialog.querySelectorAll('[data-close]'))b.onclick=()=>dialog.close();
 const nfs=()=>q('ns-nfs').checked;
 const mode=()=>{status('');   // 0.6.243 (BEFUND-06241): keine alte Meldung der anderen Art stehen lassen
 q('ns-login').hidden=nfs()||q('ns-guest').checked;q('ns-guest-label').hidden=nfs();q('ns-export-label').hidden=true;q('ns-export').value='';
  q('ns-list').textContent=nfs()?'Exporte anzeigen':'Freigaben anzeigen';
  q('ns-intro').textContent=nfs()?'Server im Netz suchen, Export wählen. MediathekAtlas verbindet ihn als Netzlaufwerk (NFS, ohne Anmeldung – der Server muss diesen Rechner zulassen) und hält ihn verbunden.':'Server im Netz suchen, anmelden, Freigabe wählen. MediathekAtlas verbindet sie als Netzlaufwerk (SMB) und hält sie verbunden.';chosen='';q('ns-sub').disabled=!(nfs()&&q('ns-export').value.trim());q('ns-shares').replaceChildren();};
 q('ns-guest').onchange=mode;q('ns-smb').onchange=mode;q('ns-nfs').onchange=mode;
 q('ns-export').oninput=()=>{if(nfs()){chosen=q('ns-export').value.trim();for(const x of q('ns-shares').children)x.classList.remove('active');q('ns-sub').disabled=!chosen;}};
 q('ns-search').onclick=()=>busy(q('ns-search'),async()=>{
  status('Suche im Netz …');const r=await api('netshares-discover',{});const box=q('ns-servers');box.replaceChildren();
  for(const s of r.servers||[]){const b=el('button','🖧 '+s.name,'picker-root');b.type='button';b.title=s.host;b.onclick=()=>{q('ns-host').value=s.host;q('ns-user').focus();};box.append(b);}
  status((r.servers||[]).length?'Server anklicken oder Namen eintippen.':'Kein Server gefunden – Namen oder IP-Adresse eintippen.');});
 q('ns-list').onclick=()=>busy(q('ns-list'),async()=>{
  chosen='';q('ns-sub').disabled=true;const box=q('ns-shares');box.replaceChildren();
  const guest=q('ns-guest').checked;
  // 0.6.246: macOS kann beim Speichern im Schlüsselbund nachfragen – die App wartet darauf
  status(!nfs()&&!guest&&q('ns-pass').value&&info.system==='mac'?'Frage den Server … Fragt macOS nach dem Schlüsselbund, bitte mit dem Anmeldepasswort des Macs bestätigen.':'Frage den Server …');
  try{const r=nfs()?await api('netshares-list',{host:q('ns-host').value,protocol:'nfs'}):await apiWait('netshares-list',{host:q('ns-host').value,user:q('ns-user').value,password:guest?'':q('ns-pass').value,guest});
   q('ns-pass').value='';   // nur einmal senden, danach liegt es im Schlüsselbund bzw. in der Anmeldeinformationsverwaltung
   for(const name of r.shares||[]){
    const known=(info.shares||[]).find(s=>s.host.toLowerCase()===q('ns-host').value.trim().toLowerCase()&&s.share===name&&(s.protocol==='nfs')===nfs());
    const whole=known&&(window.AtlasLokal?.folders?.()||[]).includes(known.mountpoint);
    const b=el('button','📁 '+name+(known?(whole?' · ganz eingetragen':' · verbunden'):''),'picker-item picker-dir');b.type='button';b.setAttribute('role','option');
    b.onclick=()=>{chosen=name;for(const x of box.children)x.classList.toggle('active',x===b);q('ns-sub').disabled=false;
     status(whole?'„'+name+'“ ist ganz eingetragen – mit „Weiter“ einzelne Ordner wählen oder ausschließen.':'Freigabe: '+name+' – mit „Weiter“ die Ordner ankreuzen. Vorher wird nichts eingelesen.');};
    b.ondblclick=()=>q('ns-sub').click();box.append(b);}
   if(nfs())q('ns-export-label').hidden=!!(r.shares||[]).length;   // Eintippen nur als Rückfall (Björns Regel)
   status(((r.shares||[]).length?(nfs()?'Export anklicken, dann „Weiter“.':'Freigabe anklicken, dann „Weiter“.'):(nfs()?'Der Server nennt keine Exporte – nur dann den Pfad oben eintippen.':'Keine Freigaben sichtbar.'))
     +(r.keychain_note?' Hinweis: Das Passwort ließ sich nicht neu im Schlüsselbund speichern; der Server hat die gespeicherte Anmeldung angenommen.':''));}
  catch(e){status(e.message);}});
 const mountChosen=add=>{const guest=q('ns-guest').checked;
  return apiWait('netshares-mount',Object.assign(nfs()?{host:q('ns-host').value,share:chosen,protocol:'nfs'}:{host:q('ns-host').value,share:chosen,user:q('ns-user').value,guest},add?{}:{add:false}));};
 // 0.6.253: verbinden ohne einzutragen; 0.6.256: danach der Ordnerbaum (ganze Freigabe nur als oberstes Ankreuzfeld)
 q('ns-sub').onclick=()=>busy(q('ns-sub'),async()=>{
  if(!chosen)return;status('Wird verbunden …');
  let r;try{r=await mountChosen(false);}catch(e){status(e.message);return;}
  renderShares(r.netshares);const point=r.mounted,name=chosen;dialog.close();
  await pickInside(point,name);});
 dialog.q=q;}
// 0.6.256 (Björn 1.12. 21:01: „wie wähle ich bei einer Freigabe mehrere unterschiedliche Unterordner … aber nicht alle“):
// Ordnerbaum der Freigabe mit Ankreuzfeldern – mehrere Unterordner in einem Durchgang, eingetragene vorab angehakt,
// Abhaken trägt aus. Die Freigabe ist dabei schon verbunden (einmal eingehängt). Einzelwahl im Auswahlfenster bleibt als Rückfall.
const trim=f=>String(f||'').replace(/[\\/]+$/,'');
const under=(f,p)=>{f=trim(f);p=trim(p);return f!==p&&(f.startsWith(p+'/')||f.startsWith(p+'\\'));};
let tree=null,sel=new Set(),exc=new Set(),confirmStep=false;
// 0.6.256 (Björn 1.12. 21:03: „zu umständlich und fehleranfällig … private Videos in die Filme aufgenommen“):
// Haken = Ordner wird eingelesen; unter einem angehakten Ordner nimmt ein abgenommener Haken diesen Unterordner dauerhaft
// aus (er wird nie gelesen, der NFO-Lauf schreibt dort nichts). Die ganze Freigabe ist nur das oberste Ankreuzfeld.
// Nichts wird eingelesen, bevor die Zusammenfassung bestätigt ist.
function buildTree(){
 tree=el('dialog',undefined,'picker netshare-tree-dialog');tree.id='netshare-tree';tree.setAttribute('aria-label','Ordner der Freigabe auswählen');
 tree.innerHTML='<div class="modalhead"><h2 id="nt-title">Ordner auswählen</h2><button type="button" data-close aria-label="Schließen">✕</button></div>'+
  '<div class="netshare-body"><p class="muted">Haken setzen: dieser Ordner wird mit allen Ordnern darin eingelesen. ▸ klappt auf, um tiefer zu wählen. Unter einem gewählten Ordner nimmt ein entfernter Haken diesen Unterordner dauerhaft aus (z. B. private Videos). Dateien werden nie verändert oder gelöscht.</p>'+
  '<ul id="nt-list" class="picker-list ns-tree" role="tree"></ul><div id="nt-summary" class="ns-summary" hidden></div><p class="muted" id="nt-status" role="status"></p></div>'+
  '<div class="picker-foot"><button type="button" id="nt-single" title="Einen Ordner im normalen Auswahlfenster wählen">Einzeln im Auswahlfenster …</button><button type="button" data-close>Abbrechen</button><button type="button" id="nt-ok" class="primary">Weiter</button></div>';
 document.body.append(tree);
 tree.addEventListener('click',e=>{if(e.target.closest('[data-close]'))tree.close();});}
async function children(path){
 const d=await api('fs-list?mode=dir&path='+encodeURIComponent(path));return {dirs:d.dirs||[],truncated:!!d.truncated};}
const minimal=set=>[...set].filter(p=>![...set].some(o=>under(p,o)));
function chosenAncestor(path){return [...sel].find(p=>under(path,p));}
function treeState(){
 confirmStep=false;tree.querySelector('#nt-summary').hidden=true;tree.querySelector('#nt-ok').textContent='Weiter';
 for(const b of tree.querySelectorAll('#nt-list input[type=checkbox]')){
  const path=b.dataset.path,anc=chosenAncestor(path),li=b.closest('li');
  const excludedAbove=[...exc].some(e=>under(path,e));
  b.checked=sel.has(path)||(!!anc&&!exc.has(path)&&!excludedAbove);b.disabled=!!anc&&excludedAbove;
  li.classList.toggle('ns-covered',!!anc&&!sel.has(path)&&!exc.has(path));li.classList.toggle('ns-excluded',exc.has(path)||(!!anc&&excludedAbove));
  const note=li.querySelector(':scope>.ns-row .ns-note');
  note.textContent=exc.has(path)?' · ausgeschlossen':sel.has(path)?'':anc&&!excludedAbove?' · wird mit eingelesen':'';}
 const n=minimal(sel).length,x=[...exc].filter(e=>chosenAncestor(e)).length;
 tree.querySelector('#nt-status').textContent=(n?n+(n===1?' Ordner':' Ordner')+' gewählt':'Kein Ordner gewählt')+(x?', '+x+' ausgeschlossen':'');}
function toggle(path,on){
 if(chosenAncestor(path)){if(on)exc.delete(path);else exc.add(path);}
 else if(on){sel.add(path);for(const p of [...sel])if(under(p,path))sel.delete(p);exc.delete(path);}
 else{sel.delete(path);for(const e of [...exc])if(under(e,path)&&!chosenAncestor(e))exc.delete(e);}
 treeState();}
function node(dir,depth){
 const li=el('li',undefined,'ns-node');li.setAttribute('role','treeitem');
 const row=el('div',undefined,'ns-row');
 const open=el('button','▸','ns-open');open.type='button';open.title='Unterordner zeigen';open.setAttribute('aria-label','„'+dir.name+'“ aufklappen');
 if(dir.top)open.style.visibility='hidden';
 const cb=document.createElement('input');cb.type='checkbox';cb.dataset.path=dir.path;cb.id='nt-'+Math.random().toString(36).slice(2);
 const lab=el('label',(dir.top?'🖧 ':'📁 ')+dir.name);lab.htmlFor=cb.id;
 row.append(open,cb,lab,el('span','','muted ns-note'));li.append(row);
 let sub=null;
 const expand=async()=>{
  if(sub){sub.hidden=!sub.hidden;open.textContent=sub.hidden?'▸':'▾';return;}
  open.disabled=true;
  try{const r=await children(dir.path);sub=el('ul',undefined,'ns-sub');sub.setAttribute('role','group');
   if(!r.dirs.length)sub.append(el('li','keine Unterordner','muted ns-empty'));
   for(const d of r.dirs)sub.append(node(d,depth+1));
   if(r.truncated)sub.append(el('li','… weitere Ordner nicht angezeigt','muted ns-empty'));
   li.append(sub);open.textContent='▾';treeState();}
  catch(e){tree.querySelector('#nt-status').textContent=e.message;}
  finally{open.disabled=false;}};
 open.onclick=expand;cb.onchange=()=>toggle(dir.path,cb.checked);
 // gewählte oder ausgeschlossene Ordner tiefer im Baum: aufgeklappt zeigen
 if(!dir.top&&[...sel,...exc].some(f=>under(f,dir.path)))setTimeout(expand,0);
 return li;}
function summary(point,before,beforeEx){
 const name=f=>trim(f)===trim(point)?'ganze Freigabe':rest(f,{mountpoint:point})||f;
 const now=minimal(sel),nowEx=[...exc].filter(e=>chosenAncestor(e));
 const added=now.filter(f=>!before.some(b=>trim(b)===trim(f))),dropped=before.filter(b=>!now.some(f=>trim(f)===trim(b)));
 const exAdded=nowEx.filter(e=>!beforeEx.includes(e)),exDropped=beforeEx.filter(e=>!nowEx.includes(e));
 const box=tree.querySelector('#nt-summary');box.replaceChildren();
 const line=(head,list,cls)=>{if(!list.length)return;const p=el('p',undefined,cls);p.append(el('strong',head+' '),document.createTextNode(list.map(name).join(', ')));box.append(p);};
 line('Wird eingelesen:',added,'');line('Bleibt eingelesen:',now.filter(f=>!added.includes(f)),'muted');
 line('Ausgeschlossen (nie eingelesen, schon gelesene Titel daraus verschwinden aus der App):',exAdded,'ns-warn');line('Wieder eingelesen:',exDropped,'');
 line('Nicht mehr eingelesen – Titel verschwinden aus der App (Dateien bleiben):',dropped,'ns-warn');
 return {now,nowEx,changed:!!(added.length||dropped.length||exAdded.length||exDropped.length)};}
async function pickInside(point,name){
 const s=(info.shares||[]).find(x=>x.mountpoint===point);
 if(!tree)buildTree();
 tree.querySelector('#nt-title').textContent='Ordner in „'+(s?label(s).replace(/^🖧 /,''):name)+'“ auswählen';
 const list=tree.querySelector('#nt-list');list.replaceChildren(el('li','Ordner werden gelesen …','muted ns-empty'));
 const all=window.AtlasLokal?.folders?.()||[];
 const before=all.filter(f=>trim(f)===trim(point)||under(f,point));
 const beforeEx=(window.AtlasLokal?.excludes?.()||[]).filter(e=>under(e,point));
 sel=new Set(before);exc=new Set(beforeEx);
 tree.querySelector('#nt-single').onclick=()=>{tree.close();pickSingle(point,name,s);};
 tree.querySelector('#nt-ok').onclick=()=>{
  const sum=summary(point,before,beforeEx);
  if(!sum.changed){tree.close();return;}
  const outer=sum.now.map(f=>all.find(o=>!under(o,point)&&trim(o)!==trim(point)&&under(f,o))).find(Boolean);
  if(outer){tree.querySelector('#nt-status').textContent='„'+outer+'“ liest diese Ordner schon ein.';return;}
  if(!confirmStep){confirmStep=true;tree.querySelector('#nt-summary').hidden=false;tree.querySelector('#nt-ok').textContent='Bestätigen und einlesen';
   tree.querySelector('#nt-status').textContent='Bitte prüfen und bestätigen – vorher wird nichts eingelesen oder ausgetragen.';return;}
  return busy(tree.querySelector('#nt-ok'),async()=>{
  const keep=all.filter(f=>trim(f)!==trim(point)&&!under(f,point));
  const keepEx=(window.AtlasLokal?.excludes?.()||[]).filter(e=>!under(e,point));
  try{await window.AtlasLokal.set([...keep,...sum.now],sum.now.length?'Auswahl gespeichert – Einlesen läuft im Hintergrund.':'Ordner ausgetragen.',[...keepEx,...sum.nowEx]);
   tree.close();window.AtlasUnified?.refresh?.();}
  catch(e){tree.querySelector('#nt-status').textContent=e.message;}});};
 tree.showModal();
 try{const r=await children(point);list.replaceChildren();
  const top=node({name:'Ganze Freigabe „'+name+'“ (alle Ordner)',path:point,top:true},0);top.classList.add('ns-top');list.append(top);
  if(!r.dirs.length)list.append(el('li','In dieser Freigabe liegen keine Ordner.','muted ns-empty'));
  for(const d of r.dirs)list.append(node(d,0));
  if(r.truncated)list.append(el('li','… weitere Ordner nicht angezeigt','muted ns-empty'));
  treeState();}
 catch(e){list.replaceChildren();tree.querySelector('#nt-status').textContent=e.message;}}
function pickSingle(point,name,s){
 if(!window.AtlasFolderPicker){notice('Auswahlfenster nicht verfügbar.');return;}
 window.AtlasFolderPicker.open({mode:'dir',title:'Ordner in „'+name+'“ auswählen',start:point,
  accept:async folder=>{
   const p=String(point).replace(/[\\/]+$/,'');
   if(!(folder===p||folder.startsWith(p+'/')||folder.startsWith(p+'\\')))throw new Error('Bitte einen Ordner innerhalb der Freigabe „'+name+'“ wählen.');
   const folders=window.AtlasLokal?.folders?.()||[];
   const outer=folders.find(f=>f!==folder&&(folder.startsWith(f.replace(/[\\/]+$/,'')+'/')||folder.startsWith(f.replace(/[\\/]+$/,'')+'\\')));
   if(outer)throw new Error('Dieser Ordner wird schon über „'+(s?label(s,outer):outer)+'“ eingelesen.');
   await window.AtlasLokal.add(folder);window.AtlasUnified?.refresh?.();}});}
// 0.6.253: bekannte Server (schon eingebundene Freigaben) mit ihrer Anmeldung direkt anbieten
function knownServers(){
 const seen=new Map();
 for(const s of info.shares||[]){const k=[s.host.toLowerCase(),s.protocol==='nfs',s.guest,s.user||''].join('|');if(!seen.has(k))seen.set(k,s);}
 return [...seen.values()];}
function useServer(s,list){
 const q=dialog.q;
 if((s.protocol==='nfs')!==q('ns-nfs').checked){q(s.protocol==='nfs'?'ns-nfs':'ns-smb').checked=true;q('ns-smb').onchange();}
 q('ns-host').value=s.host;
 if(s.protocol!=='nfs'){q('ns-guest').checked=!!s.guest;q('ns-guest').onchange();q('ns-user').value=s.user||'';q('ns-pass').value='';}
 if(list)q('ns-list').click();}
async function openDialog(server){
 await load();
 if(info.available===false){notice(info.reason||'Auf diesem System noch nicht möglich.');return;}
 if(!dialog)build();dialog.q('ns-status').textContent='';dialog.q('ns-shares').replaceChildren();dialog.q('ns-sub').disabled=true;
 const known=knownServers(),box=dialog.q('ns-known');box.replaceChildren();dialog.q('ns-known-row').hidden=!known.length;
 for(const s of known){const b=el('button','🖧 '+s.host+(s.protocol==='nfs'?' (NFS)':s.guest?' (Gast)':' ('+(s.user||'')+')'),'picker-root');b.type='button';
  b.title='Freigaben dieses Servers mit der gespeicherten Anmeldung anzeigen';b.onclick=()=>useServer(s,true);box.append(b);}
 dialog.q('ns-nfs-label').hidden=info.nfs===false;dialog.q('ns-nfs-label').title=info.nfs===false?(info.nfs_reason||''):dialog.q('ns-nfs-label').title;
 if(info.nfs===false&&dialog.q('ns-nfs').checked){dialog.q('ns-smb').checked=true;dialog.q('ns-smb').onchange();}
 dialog.q('ns-store').textContent='Das Passwort wird '+(info.store||'im Schlüsselbund des Systems')+' gespeichert, nicht in MediathekAtlas. Bei einem bekannten Server bleibt es leer – die gespeicherte Anmeldung gilt.';
 dialog.showModal();
 if(server)useServer(server,true);}
btn.addEventListener('click',()=>openDialog());
const panel=$('lokal-archive-panel');
if(panel)new MutationObserver(()=>{if(!$('portals')?.hidden)load();}).observe($('portals')||panel,{attributes:true,attributeFilter:['hidden','data-platform']});
load();
})();
