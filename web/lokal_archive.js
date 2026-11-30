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
function render(d){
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
 const list=$('lokal-archive-folders');list.replaceChildren();
 for(const f of (d.folders||[]).filter(f=>current.includes(f.folder))){
  const li=el('li',undefined,'lokal-folder'+(f.reachable?'':' lokal-folder-offline'));
  li.append(el('strong',f.folder));
  const rm=el('button','Entfernen','lokal-folder-remove');rm.type='button';rm.title='Ordner nicht mehr einlesen (Dateien bleiben unberührt)';
  rm.onclick=()=>{if(!confirm('„'+f.folder+'“ nicht mehr einlesen? Seine Titel verschwinden aus dem Katalog, die Dateien bleiben unberührt.'))return;
   busy(rm,()=>save(current.filter(x=>x!==f.folder),'Ordner entfernt.'));};
  li.append(el('span',' · '+(f.pending?(f.waiting||d.running?'wartet – wird direkt danach eingelesen':'noch nicht eingelesen – startet gleich'):f.reachable?[num(f.files)+' Videos',f.new?num(f.new)+' neu':'',f.changed?num(f.changed)+' geändert':'',
   f.gone?num(f.gone)+' entfernt':'',f.small?num(f.small)+' kleine Videos unter 20 MB übergangen (Vorschauen/Beispiele)':'',f.incomplete?'nicht fertig (Zeitbudget), wird fortgesetzt':''].filter(Boolean).join(' · '):
   'nicht erreichbar – Titel bleiben erhalten und sind als offline markiert'),'muted'));
  li.append(rm);list.append(li);}
 clearTimeout(timer);if(d.running&&visible())timer=setTimeout(load,3000);}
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
window.AtlasLokal={reload:load};
})();
