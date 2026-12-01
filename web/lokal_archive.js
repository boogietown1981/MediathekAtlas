// 0.6.151: Lokale Filmarchive auf Ordnern und Freigaben (lokal.py).
// Björn (26.11.2026): Filmarchive auf Shares einbinden; vorhandene NFO-Dateien gleich nutzen, sonst Dateinamen
// einlesen und über die Erkennung zuordnen. Plattformen → „Lokale Medien“ (bis 0.6.173 Einstellungen → „Lokale Filmarchive“): Ordner (einer je Zeile),
// Speichern & einlesen, Jetzt einlesen, Stand je Ordner. Die Titel erscheinen im Katalog unter „Lokales Archiv“.
// 0.6.174 (Björn 29.11.2026): dauerhaft unter Plattformen → „Lokale Medien“; Ordner per Auswahlfenster
// (web/folder_picker.js) hinzufügen und je Ordner entfernen, Tippen nur noch als Rückfall („Pfade von Hand bearbeiten“).
(function(){
const card=$('lokal-archive-panel');
if(!card)return;
let timer=0,current=[];
const visible=()=>$('portals')?.dataset.platform==='lokal'&&!$('portals').hidden;
const num=n=>Number(n||0).toLocaleString('de-DE');
const when=ts=>ts?new Date(ts*1000).toLocaleString('de-DE',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}):'noch nie';
let last=null;
// 0.6.249: Fortschritt des Spurenlaufs (lokal_tracks.py): Dateien gelesen, NFO ergänzt, letzte Datei, Fehler
function tracksText(t){
 if(!t||!t.total)return '';
 const parts=['Ton- und Untertitelspuren: '+num(t.read)+' von '+num(t.total)+' Dateien gelesen'];
 if(t.nfo_added)parts.push(num(t.nfo_added)+' NFO ergänzt');
 if(t.nfo_skipped)parts.push(num(t.nfo_skipped)+' NFO nicht beschreibbar');
 if(t.errors)parts.push(num(t.errors)+' nicht lesbar');
 if(t.running&&t.last_file)parts.push('zuletzt: '+t.last_file);
 else if(!t.running&&t.finished)parts.push('Stand '+when(t.finished));
 return (t.running?'⏳ ':'')+parts.join(' · ')+(t.last_error?' · Hinweis: '+t.last_error:'');}
function render(d){
 last=d;
 current=d.dirs||[];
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
  if(share)li.append(window.AtlasShares.moreButton(share));
  li.append(rm);list.append(li);}
 window.AtlasShares?.list?.();
 clearTimeout(timer);if((d.running||d.tracks?.running)&&visible())timer=setTimeout(load,d.running?3000:10000);}
async function load(){try{render(await api('lokal'));}catch(e){$('lokal-archive-status').textContent=e.message;}}
$('lokal-archive-dirs')?.addEventListener('input',e=>{e.target.dataset.dirty='1';});
async function save(dirs,text){
 const box=$('lokal-archive-dirs');const d=await api('lokal-dirs',{dirs:Array.isArray(dirs)?dirs.join('\n'):dirs});if(box)delete box.dataset.dirty;render(d);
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
window.AtlasLokal={reload:load,rerender:()=>last&&render(last),folders:()=>current,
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
// 0.6.249: Freigaben, die als Archivordner eingetragen sind, stehen dort als eine Zeile (lokal-archive-folders); hier nur die übrigen
function listShares(){
 if(!list)return;list.replaceChildren();
 const folders=window.AtlasLokal?.folders?.()||[];
 for(const s of info.shares||[]){
  if(folders.includes(s.mountpoint))continue;
  const used=folders.filter(f=>inside(f,s)).length;
  const li=el('li',undefined,'lokal-folder'+(s.mounted?'':' lokal-folder-offline'));
  li.append(el('strong',label(s)),el('span',' · '+shareStatus(s)+(used?' · '+used+(used===1?' Unterordner':' Unterordner')+' eingetragen':' · kein Ordner daraus eingetragen'),'muted'),moreButton(s),removeButton(s));list.append(li);}}
window.AtlasShares={byMount:m=>(info.shares||[]).find(s=>inside(m,s)),label,status:shareStatus,removeButton,moreButton,list:listShares};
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
  '<div class="picker-foot"><button type="button" data-close>Abbrechen</button><button type="button" id="ns-sub" disabled title="Freigabe verbinden und darin einen Unterordner als Archivordner auswählen">Unterordner wählen …</button><button type="button" id="ns-mount" class="primary" disabled>Ganze Freigabe einbinden</button></div>';
 document.body.append(dialog);
 const q=id=>dialog.querySelector('#'+id),status=t=>{q('ns-status').textContent=t;};
 let chosen='';
 for(const b of dialog.querySelectorAll('[data-close]'))b.onclick=()=>dialog.close();
 const nfs=()=>q('ns-nfs').checked;
 const mode=()=>{status('');   // 0.6.243 (BEFUND-06241): keine alte Meldung der anderen Art stehen lassen
 q('ns-login').hidden=nfs()||q('ns-guest').checked;q('ns-guest-label').hidden=nfs();q('ns-export-label').hidden=true;q('ns-export').value='';
  q('ns-list').textContent=nfs()?'Exporte anzeigen':'Freigaben anzeigen';
  q('ns-intro').textContent=nfs()?'Server im Netz suchen, Export wählen. MediathekAtlas verbindet ihn als Netzlaufwerk (NFS, ohne Anmeldung – der Server muss diesen Rechner zulassen) und hält ihn verbunden.':'Server im Netz suchen, anmelden, Freigabe wählen. MediathekAtlas verbindet sie als Netzlaufwerk (SMB) und hält sie verbunden.';chosen='';q('ns-mount').disabled=q('ns-sub').disabled=!(nfs()&&q('ns-export').value.trim());q('ns-shares').replaceChildren();};
 q('ns-guest').onchange=mode;q('ns-smb').onchange=mode;q('ns-nfs').onchange=mode;
 q('ns-export').oninput=()=>{if(nfs()){chosen=q('ns-export').value.trim();for(const x of q('ns-shares').children)x.classList.remove('active');q('ns-mount').disabled=q('ns-sub').disabled=!chosen;}};
 q('ns-search').onclick=()=>busy(q('ns-search'),async()=>{
  status('Suche im Netz …');const r=await api('netshares-discover',{});const box=q('ns-servers');box.replaceChildren();
  for(const s of r.servers||[]){const b=el('button','🖧 '+s.name,'picker-root');b.type='button';b.title=s.host;b.onclick=()=>{q('ns-host').value=s.host;q('ns-user').focus();};box.append(b);}
  status((r.servers||[]).length?'Server anklicken oder Namen eintippen.':'Kein Server gefunden – Namen oder IP-Adresse eintippen.');});
 q('ns-list').onclick=()=>busy(q('ns-list'),async()=>{
  chosen='';q('ns-mount').disabled=q('ns-sub').disabled=true;const box=q('ns-shares');box.replaceChildren();
  const guest=q('ns-guest').checked;
  // 0.6.246: macOS kann beim Speichern im Schlüsselbund nachfragen – die App wartet darauf
  status(!nfs()&&!guest&&q('ns-pass').value&&info.system==='mac'?'Frage den Server … Fragt macOS nach dem Schlüsselbund, bitte mit dem Anmeldepasswort des Macs bestätigen.':'Frage den Server …');
  try{const r=nfs()?await api('netshares-list',{host:q('ns-host').value,protocol:'nfs'}):await apiWait('netshares-list',{host:q('ns-host').value,user:q('ns-user').value,password:guest?'':q('ns-pass').value,guest});
   q('ns-pass').value='';   // nur einmal senden, danach liegt es im Schlüsselbund bzw. in der Anmeldeinformationsverwaltung
   for(const name of r.shares||[]){
    const known=(info.shares||[]).find(s=>s.host.toLowerCase()===q('ns-host').value.trim().toLowerCase()&&s.share===name&&(s.protocol==='nfs')===nfs());
    const whole=known&&(window.AtlasLokal?.folders?.()||[]).includes(known.mountpoint);
    const b=el('button','📁 '+name+(known?(whole?' · ganz eingetragen':' · verbunden'):''),'picker-item picker-dir');b.type='button';b.setAttribute('role','option');
    b.onclick=()=>{chosen=name;for(const x of box.children)x.classList.toggle('active',x===b);q('ns-mount').disabled=!!whole;q('ns-sub').disabled=!!whole;
     status(whole?'„'+name+'“ ist schon ganz eingetragen – alle Ordner darin werden eingelesen.':'Freigabe: '+name+' – ganz einbinden oder einen Unterordner wählen.');};
    b.ondblclick=()=>q('ns-mount').click();box.append(b);}
   if(nfs())q('ns-export-label').hidden=!!(r.shares||[]).length;   // Eintippen nur als Rückfall (Björns Regel)
   status(((r.shares||[]).length?(nfs()?'Export anklicken, dann „Einbinden“.':'Freigabe anklicken, dann „Einbinden“.'):(nfs()?'Der Server nennt keine Exporte – nur dann den Pfad oben eintippen.':'Keine Freigaben sichtbar.'))
     +(r.keychain_note?' Hinweis: Das Passwort ließ sich nicht neu im Schlüsselbund speichern; der Server hat die gespeicherte Anmeldung angenommen.':''));}
  catch(e){status(e.message);}});
 const mountChosen=add=>{const guest=q('ns-guest').checked;
  return apiWait('netshares-mount',Object.assign(nfs()?{host:q('ns-host').value,share:chosen,protocol:'nfs'}:{host:q('ns-host').value,share:chosen,user:q('ns-user').value,guest},add?{}:{add:false}));};
 q('ns-mount').onclick=()=>busy(q('ns-mount'),async()=>{
  if(!chosen)return;status('Wird eingebunden …');
  try{const r=await mountChosen(true);
   renderShares(r.netshares);dialog.close();window.AtlasLokal?.reload?.();window.AtlasUnified?.refresh?.();
   notice('„'+chosen+'“ eingebunden, Einlesen läuft im Hintergrund.');}
  catch(e){status(e.message);}});
 // 0.6.253: verbinden ohne einzutragen, dann im Auswahlfenster in der Freigabe blättern und einen Unterordner wählen
 q('ns-sub').onclick=()=>busy(q('ns-sub'),async()=>{
  if(!chosen)return;status('Wird verbunden …');
  let r;try{r=await mountChosen(false);}catch(e){status(e.message);return;}
  renderShares(r.netshares);const point=r.mounted,name=chosen;dialog.close();
  await pickInside(point,name);});
 dialog.q=q;}
async function pickInside(point,name){
 const s=(info.shares||[]).find(x=>x.mountpoint===point);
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
 if(!dialog)build();dialog.q('ns-status').textContent='';dialog.q('ns-shares').replaceChildren();dialog.q('ns-mount').disabled=dialog.q('ns-sub').disabled=true;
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
