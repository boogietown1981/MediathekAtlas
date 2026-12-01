// 0.6.174: Auswahlfenster für Ordner und Dateien (Björn 29.11.2026: „nicht immer den macOS- oder Windows-Pfad eingeben,
// sondern ein Fenster, in dem ich ein Verzeichnis auswähle“ – für lokale Medien, Downloads, Daten, Verbund, Archive …).
// Die Ordner liegen auf dem Rechner bzw. NAS, auf dem MediathekAtlas läuft; der Server listet sie (fs_browse.py,
// /api/fs-roots, /api/fs-list). Auf dem Mac gibt es zusätzlich den echten Finder-Dialog (/api/fs-native).
// Tippen bleibt als Rückfall: Pfadzeile oben im Fenster und das ursprüngliche Feld.
//
//   AtlasFolderPicker.open({mode:'dir'|'file', start, title, exts:['nfo'], remember:'lokal'}) → Promise<Pfad|null>
//   AtlasFolderPicker.attach(feld, {…, multi:true})  – Knopf „Auswählen …“ neben ein Feld (Textfeld: Zeile anhängen)
//   Felder mit data-picker="dir|file" (und data-picker-multi) bekommen den Knopf beim Laden von selbst.
(function(){
let dialog=null,state=null,roots=null,native=false;
const store=k=>'atlas-picker-'+(k||'last');
function remembered(k){try{return localStorage.getItem(store(k))||'';}catch(e){return '';}}
function remember(k,p){try{localStorage.setItem(store(k),p);}catch(e){/* privater Modus */}}
function absolute(p){return /^(\/|[A-Za-z]:[\\/]|\\\\)/.test(String(p||'').trim());}
function crumbs(path,sep){
 const out=[];
 if(sep==='\\'||/^[A-Za-z]:\\/.test(path)){
  const parts=path.split('\\').filter(Boolean);let acc='';
  parts.forEach((p,i)=>{acc=i===0?p+'\\':acc.replace(/\\$/,'')+'\\'+p;out.push({name:i===0?p+'\\':p,path:acc});});
  return out;}
 out.push({name:'/',path:'/'});let acc='';
 for(const p of path.split('/').filter(Boolean)){acc+='/'+p;out.push({name:p,path:acc});}
 return out;}
function build(){
 dialog=el('dialog',undefined,'picker');dialog.id='folder-picker';dialog.setAttribute('aria-label','Ordner auswählen');
 dialog.innerHTML='<div class="modalhead"><h2 id="picker-title">Ordner auswählen</h2><button type="button" id="picker-close" aria-label="Schließen">✕</button></div>'+
  '<div class="picker-body"><nav id="picker-roots" class="picker-roots" aria-label="Orte"></nav><div class="picker-main">'+
  '<div class="picker-top"><button type="button" id="picker-up" title="Übergeordneter Ordner">↑</button><div id="picker-crumbs" class="picker-crumbs"></div></div>'+
  '<div id="picker-list" class="picker-list" role="listbox" aria-label="Inhalt"></div><p id="picker-status" class="muted" role="status"></p>'+
  '<details class="picker-type"><summary>Pfad eintippen</summary><div class="picker-typed"><input id="picker-path" autocomplete="off" spellcheck="false" placeholder="z. B. /Volumes/Filme"><button type="button" id="picker-go">Öffnen</button></div></details>'+
  '</div></div><div class="picker-foot"><span id="picker-chosen" class="picker-chosen"></span><button type="button" id="picker-native" hidden>Finder-Fenster …</button>'+
  '<button type="button" id="picker-cancel">Abbrechen</button><button type="button" id="picker-ok" class="primary">Diesen Ordner wählen</button></div>';
 document.body.append(dialog);
 const q=id=>dialog.querySelector('#'+id);
 q('picker-close').onclick=q('picker-cancel').onclick=()=>finish(null);
 dialog.addEventListener('cancel',e=>{e.preventDefault();finish(null);});
 q('picker-up').onclick=()=>{if(state.parent)go(state.parent);};
 q('picker-go').onclick=()=>{const p=q('picker-path').value.trim();if(p)go(p);};
 q('picker-path').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();q('picker-go').click();}};
 q('picker-ok').onclick=()=>{const p=state.opts.mode==='file'?state.file:state.path;if(p)choose(p);};
 q('picker-native').onclick=async()=>{
  const b=q('picker-native');b.disabled=true;q('picker-status').textContent='Finder-Fenster ist geöffnet – dort auswählen oder abbrechen …';
  // 0.6.187: der Dialog läuft im Hintergrund; die Seite fragt jede Sekunde kurz nach (keine Anfrage wartet 60 s)
  try{const s=state;let r=await api('fs-native',{mode:s.opts.mode,start:s.path||'',prompt:s.opts.title||''});
   const job=r.id;   // 0.6.188 (Mac-Prüfung 0.6.187: zweite Abfrage mit id=undefined → sofort „abgebrochen“)
   while(r.pending&&state===s){await new Promise(ok=>setTimeout(ok,1000));r=await api('fs-native?id='+encodeURIComponent(job));}
   if(state!==s)return;
   if(r.path){await choose(r.path);return;}
   q('picker-status').textContent=r.timeout?'Finder-Fenster nach 10 Minuten ohne Auswahl geschlossen.':'Im Finder abgebrochen.';}
  catch(e){q('picker-status').textContent=e.message;}finally{b.disabled=false;}};
 dialog.q=q;}
// 0.6.175 (Mac-Prüfung 0.6.174: „/“ gewählt → richtige Meldung, aber Fenster zu): opts.accept(value) prüft bzw.
// übernimmt die Wahl; scheitert es, bleibt das Fenster offen und zeigt die Meldung.
async function choose(value){
 if(!state||!value)return;const s=state,ok=dialog.q('picker-ok');
 if(s.opts.accept){
  ok.disabled=true;dialog.q('picker-status').textContent='Wird übernommen …';
  try{await s.opts.accept(value);}
  catch(e){if(state===s){dialog.q('picker-status').textContent=e.message||String(e);update();}return;}
 }
 if(state===s)finish(value);}
function finish(value){
 if(!state)return;const done=state.resolve,opts=state.opts;
 if(value&&opts.mode!=='file')remember(opts.remember,value);
 if(value&&opts.mode==='file')remember(opts.remember,value.replace(/[\\/][^\\/]*$/,''));
 state=null;if(dialog.open)dialog.close();done(value);}
function renderRoots(){
 const box=dialog.q('picker-roots');box.replaceChildren();
 for(const r of roots||[]){
  const b=el('button',(r.kind==='network'?'🖧 ':r.kind==='home'?'⌂ ':r.kind==='system'?'🖥 ':'💽 ')+r.name,'picker-root');b.type='button';b.title=r.path;
  if(state&&state.path&&(state.path===r.path))b.classList.add('active');
  b.onclick=()=>go(r.path);box.append(b);}}
function render(d){
 const q=dialog.q,file=state.opts.mode==='file';
 state.path=d.path;state.parent=d.parent;state.file='';
 q('picker-up').disabled=!d.parent;q('picker-path').value=d.path;
 const cr=q('picker-crumbs');cr.replaceChildren();
 for(const c of crumbs(d.path,d.sep)){const b=el('button',c.name,'picker-crumb');b.type='button';b.onclick=()=>go(c.path);cr.append(b);}
 const list=q('picker-list');list.replaceChildren();
 for(const f of d.dirs){
  const b=el('button','📁 '+f.name,'picker-item picker-dir');b.type='button';b.setAttribute('role','option');b.title=f.path;
  b.onclick=()=>go(f.path);list.append(b);}
 if(file)for(const f of d.files){
  const b=el('button','📄 '+f.name,'picker-item picker-file');b.type='button';b.setAttribute('role','option');b.title=f.path;
  b.onclick=()=>{state.file=f.path;for(const x of list.querySelectorAll('.picker-file'))x.classList.toggle('active',x===b);update();};
  b.ondblclick=()=>choose(f.path);list.append(b);}
 const empty=!d.dirs.length&&!(file&&d.files.length);
 q('picker-status').textContent=(empty?(file?'Keine passenden Dateien und keine Unterordner.':'Keine Unterordner.'):'')+
  (d.truncated?' Sehr großer oder langsamer Ordner – nicht alles gezeigt, bitte Pfad eintippen.':'')+
  (!file&&state.opts.writable&&!d.writable?' Hinweis: In diesen Ordner kann MediathekAtlas nicht schreiben.':'');
 renderRoots();update();}
function update(){
 const q=dialog.q,file=state.opts.mode==='file',value=file?state.file:state.path;
 q('picker-chosen').textContent=value?(file?'Datei: ':'Ordner: ')+value:(file?'Bitte eine Datei anklicken':'');
 q('picker-ok').disabled=!value;}
async function go(path){
 const q=dialog.q;q('picker-status').textContent='Wird geladen …';
 const ext=(state.opts.exts||[]).join(',');
 try{const d=await api('fs-list?mode='+(state.opts.mode==='file'?'file':'dir')+'&path='+encodeURIComponent(path)+(ext?'&ext='+encodeURIComponent(ext):''));if(state)render(d);}
 catch(e){if(!state)return;q('picker-status').textContent=e.message;if(!state.path){q('picker-list').replaceChildren();update();}}}
async function open(opts){
 opts={mode:'dir',...(opts||{})};
 if(!dialog)build();
 if(state)finish(null);
 return new Promise(async resolve=>{
  state={opts,resolve,path:'',parent:'',file:''};
  const q=dialog.q;
  q('picker-title').textContent=opts.title||(opts.mode==='file'?'Datei auswählen':'Ordner auswählen');
  q('picker-ok').textContent=opts.mode==='file'?'Diese Datei wählen':'Diesen Ordner wählen';
  q('picker-list').replaceChildren();q('picker-crumbs').replaceChildren();q('picker-status').textContent='Wird geladen …';update();
  if(!dialog.open)dialog.showModal();
  try{if(!roots){const r=await api('fs-roots');roots=r.roots;native=!!r.native;}}
  catch(e){q('picker-status').textContent=e.message;roots=roots||[];}
  if(!state||state.resolve!==resolve)return;
  q('picker-native').hidden=!native;renderRoots();
  const start=[opts.start,remembered(opts.remember),roots[0]?.path].find(p=>absolute(p));
  if(start){await go(start);
   // Startordner gibt es nicht (mehr): zum nächsten vorhandenen Elternordner bzw. ersten Ort
   if(state&&!state.path&&roots[0])await go(roots[0].path);}
  else q('picker-status').textContent='Bitte links einen Ort wählen oder den Pfad eintippen.';
 });}
function attach(field,opts){
 if(!field||field.dataset.pickerAttached)return null;
 opts={mode:field.dataset.picker==='file'?'file':'dir',multi:field.tagName==='TEXTAREA'||field.hasAttribute('data-picker-multi'),...(opts||{})};
 field.dataset.pickerAttached='1';
 const b=el('button',opts.label||(opts.mode==='file'?'Datei auswählen …':'Ordner auswählen …'),'picker-open');b.type='button';
 if(opts.mode!=='file')b.title='Ordner in einem Fenster aussuchen statt den Pfad einzutippen';
 b.onclick=async()=>{
  const lines=field.value.split('\n').map(s=>s.trim()).filter(Boolean);
  const chosen=await open({...opts,start:opts.start||(opts.multi?lines[lines.length-1]:field.value.trim())});
  if(!chosen)return;
  if(opts.multi){if(!lines.includes(chosen))lines.push(chosen);field.value=lines.join('\n');}
  else field.value=chosen;
  field.dispatchEvent(new Event('input',{bubbles:true}));field.dispatchEvent(new Event('change',{bubbles:true}));
  opts.onPick?.(chosen,field);};
 (opts.after||field).after(b);
 return b;}
function scan(root){for(const f of (root||document).querySelectorAll('[data-picker]'))attach(f);}
window.AtlasFolderPicker={open,attach,scan,crumbs,close:()=>finish(null)};
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>scan());else scan();
})();
