/* 0.6.313 (Plan 1.12. „Live-TV ohne langes Scrollen“): je Gruppe höchstens zwei Zeilen, „Alle anzeigen (N)“ klappt auf; Suche,
   gewählte Gruppe und Favoriten zeigen alles. 581 Sender wie bei Björn (Plex 256, Samsung 150, Pluto 110 …), Liste gestellt.
   Aufruf: node tests/browser/live_tv_rows.cjs */
'use strict';
const { spawn } = require('child_process'); const fs=require('fs'),os=require('os'),path=require('path'),net=require('net');
const { chromium } = require('playwright');
const ROOT=path.resolve(__dirname,'..','..');
const freePort=()=>new Promise(r=>{const s=net.createServer();s.listen(0,()=>{const p=s.address().port;s.close(()=>r(p));});});
(async()=>{
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'lf-'));const port=await freePort();
  const srv=spawn('python3',['server.py','--no-browser'],{cwd:ROOT,stdio:'ignore',env:{...process.env,MEDIATHEKATLAS_HOME:path.join(home,'d'),MEDIATHEKATLAS_DOWNLOAD_DIR:path.join(home,'dl'),MEDIATHEKATLAS_PORT:String(port),MEDIATHEKATLAS_DISABLE_BACKGROUND:'1'}});
  const url='http://127.0.0.1:'+port+'/';
  for(let i=0;i<160;i++){try{if((await fetch(url)).ok)break;}catch(e){}await new Promise(r=>setTimeout(r,250));}
  const groups=['Öffentlich-rechtlich','Nachrichten','Filme','Serien','Krimi','Dokumentation','Kinder','Comedy','Sport','Musik','Reality','Natur','Reisen','Lifestyle','Gaming','Anime','Klassiker','Western','Science-Fiction','International'];
  const prov=[['sender','Sender',25],['plex','Plex',256],['samsung','Samsung TV Plus',150],['pluto','Pluto TV',110],['rakuten','Rakuten TV',40]];
  const stations=[];let n=0;
  for(const [k,name,c] of prov) for(let i=0;i<c;i++){n++;stations.push({key:k+i,name:name.split(' ')[0]+' Kanal '+i,group:k==='sender'?'Öffentlich-rechtlich':groups[1+(n%19)],summary:'Beschreibung des Senders mit etwas Text, damit die Kachel realistisch hoch ist.',sources:[{provider:k,provider_name:name,play:'x'}],programme:k==='sender'?{now:{start:Date.now()/1000-600,stop:Date.now()/1000+1200,title:'Sendung'},next:{start:Date.now()/1000+1200,title:'Danach'}}:null});}
  const b=await chromium.launch();const page=await b.newPage({viewport:{width:1440,height:900}});
  const problems=[];page.on('pageerror',e=>problems.push('Seitenfehler: '+e.message));
  await page.route(/^https?:\/\/(?!127\.0\.0\.1)/,r=>r.abort());
  await page.route('**/api/live-tv**',r=>{const q=new URL(r.request().url()).searchParams;const g=q.get('group')||'';const t=(q.get('q')||'').toLowerCase();
    const list=stations.filter(s=>(!g||s.group===g)&&(!t||s.name.toLowerCase().includes(t)));
    return r.fulfill({json:{stations:list,providers:prov.map(([k,name,c])=>({key:k,name,channels:c})),groups:groups.map(x=>({name:x,count:stations.filter(s=>s.group===x).length}))}});});
  try{
    await page.goto(url);await page.waitForFunction(()=>typeof window.atlasShowView==='function');
    await page.evaluate(()=>window.atlasShowView('livetv'));
    await page.waitForSelector('.livetv-station');await page.waitForTimeout(500);
    const visible=()=>page.evaluate(()=>[...document.querySelectorAll('.livetv-group')].map(g=>[g.querySelector('h3').textContent,[...g.querySelectorAll('.livetv-station')].filter(t=>t.offsetParent).length]));
    const cols=await page.evaluate(()=>getComputedStyle(document.querySelector('.livetv-grid')).gridTemplateColumns.split(' ').length);
    const v=await visible();
    if(v.some(([,n])=>n>cols*2))problems.push('mehr als zwei Zeilen: '+JSON.stringify(v.slice(0,3))+' Spalten '+cols);
    const height=await page.evaluate(()=>document.documentElement.scrollHeight);
    if(height>12000)problems.push('Seite noch '+height+' px hoch');
    const sport=page.locator('.livetv-group',{hasText:'Sport · 30'});
    await sport.locator('.livetv-all').click();
    if(await sport.locator('.livetv-station:visible').count()!==30)problems.push('„Alle anzeigen“ öffnet nicht alle: '+await sport.locator('.livetv-station:visible').count());
    if(await sport.locator('.livetv-all').isVisible())problems.push('Knopf bleibt nach dem Aufklappen');
    await page.locator('.livetv-station[data-key="plex1"] .livetv-fav').first().click();   // render() neu: Sport bleibt offen
    if(await page.locator('.livetv-group',{hasText:'Sport · 30'}).locator('.livetv-station:visible').count()!==30)problems.push('Sport nach Favorit wieder zugeklappt');
    if(!await page.locator('.livetv-group',{hasText:'★ Favoriten'}).count())problems.push('Favoriten fehlen');
    await page.fill('#livetv-filter','Kanal 1');
    await page.waitForFunction(()=>[...document.querySelectorAll('.livetv-station')].every(t=>/Kanal 1/.test(t.textContent)),null,{timeout:10000}).catch(()=>problems.push('Suche filtert nicht'));
    await page.waitForTimeout(400);
    const hidden=await page.evaluate(()=>[...document.querySelectorAll('.livetv-station')].filter(t=>!t.offsetParent).length);
    if(hidden)problems.push('Bei Suche '+hidden+' Sender verborgen');
    if(await page.locator('.livetv-all:visible').count())problems.push('„Alle anzeigen“ bei Suche');
    await page.fill('#livetv-filter','');await page.waitForTimeout(600);
    await page.locator('#livetv-groups button',{hasText:'Krimi'}).click();
    await page.waitForFunction(()=>document.querySelectorAll('.livetv-group').length<=2,null,{timeout:10000}).catch(()=>{});
    await page.waitForTimeout(400);
    const krimi=await page.evaluate(()=>[...document.querySelectorAll('.livetv-station')].filter(t=>t.offsetParent&&/Krimi/.test(t.textContent)).length);
    if(krimi!==29)problems.push('Gruppe Krimi gewählt, sichtbar '+krimi);
  }catch(e){problems.push(String(e&&e.stack||e));}
  await b.close();srv.kill();fs.rmSync(home,{recursive:true,force:true,maxRetries:5});
  if(problems.length){console.error('FEHLER\n'+problems.join('\n'));process.exit(1);}
  console.log('OK Live-TV: zwei Zeilen je Gruppe, Alle anzeigen, offen nach Favorit, Suche und Gruppe zeigen alles');
})();
