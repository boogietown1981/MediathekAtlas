'use strict';
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const path=require('path');
class Element {
  constructor(tag='div'){this.tag=tag;this.children=[];this.dataset={};this.style={};this.className='';this.hidden=false;this.value='';this.textContent='';this.attributes={};this.handlers={};this.disabled=false;this.parentElement=null;this.classList={toggle:(name,on)=>{if(on)this.className+=' '+name;else this.className=this.className.replace(name,'');},add:name=>{this.className+=' '+name;},remove:name=>{this.className=this.className.replace(name,'');},contains:name=>this.className.split(' ').includes(name)};}
  append(...children){for(const child of children){this.children.push(child);child.parentElement=this;}}
  replaceChildren(...children){this.children=[];this.append(...children);}
  addEventListener(kind,handler){this.handlers[kind]=handler;}
  setAttribute(k,v){this.attributes[k]=v;}
  querySelector(sel){if(sel==='.atlas-source-switch')return this.children.find(x=>x.className==='atlas-source-switch')||null;return null;}
  click(){if(this.onclick)this.onclick(); if(this.handlers.click)this.handlers.click({});}
}
const elements={};const ids=['discover','atlas-source-content','atlas-cross-title','atlas-cross-back-series','atlas-cross-open-portal','atlas-cross-items','atlas-cross-status','atlas-cross-page','atlas-cross-prev','atlas-cross-next','atlas-cross-genre','atlas-cross-query','atlas-cross-search','atlas-cross-sort','atlas-cross-reset'];
for(const id of ids)elements[id]=new Element();
const switcher=new Element();switcher.className='atlas-source-switch';
const legacy=new Element();legacy.id='legacy-catalog';
elements.discover.append(switcher,elements['atlas-source-content'],legacy);
const sourceTabs=['all','mediatheken','netzkino'].map(value=>{const x=new Element('button');x.dataset.catalogSource=value;return x;});
const kindTabs=['movies','series'].map(value=>{const x=new Element('button');x.dataset.crossKind=value;return x;});
let requests=[];let details=[];
const fakeApi=async url=>{
 if(url==='film-platforms')return {film_platforms:[]};
 requests.push(url);
 if(url==='catalog-tree')return{tree:[{genre:'Drama'},{genre:'Action'}]};
 // 0.5.55: "Alle" reads one merged index; the same title of two providers is one entry.
 if(url.startsWith('unified?'))return {total:2,counts:{mediatheken:1,netzkino:1,pluto:1},errors:{},merged:1,genre_counts:[{genre:'Action',n:1}],names:{mediatheken:'ARD, ZDF & Co.',netzkino:'Netzkino',pluto:'Pluto TV'},items:[
   {title:'ARD Beitrag',year:2019,offers:[{source:'mediatheken',item:{work_id:'m1',metadata:{title:'ARD Beitrag',kind:'movie',year:2019,genres:['Drama']},source:{title:'ARD Beitrag'},available:true}}]},
   {title:'Netzkino Film',year:2018,offers:[{source:'netzkino',item:{id:'b'.repeat(32),title:'Netzkino Film',media_type:'movie',genres:'Action'}},{source:'pluto',item:{id:'p1p1p1p1',kind:'movie',title:'Netzkino Film',playable:1,categories:['Action']}}]}]};
 if(url.startsWith('catalog?'))return {total:1,items:[{work_id:'m1',metadata:{title:'ARD Beitrag',kind:'movie',year:2019,genres:['Drama']},source:{title:'ARD Beitrag'},available:true}]};
 if(url.startsWith('netzkino-grouped?')) {
  const q=new URLSearchParams(url.split('?')[1]);
  if(q.get('view')==='episodes')return {total:1,items:[{id:'a'.repeat(32),title:'Serie Staffel 1 - 1. Pilot',media_type:'episode',genres:'Drama',season:1,episode:1}],genres:['drama']};
  if(q.get('view')==='series')return {total:1,items:[{id:'series-test',series_key:'series-'+('a'.repeat(24)),title:'Eine Serie',media_type:'series',episode_count:1,genres:'Drama'}],genres:['drama']};
  return {total:1,items:[{id:'b'.repeat(32),title:'Netzkino Film',media_type:'movie',genres:'Action'}],genres:['action']};
 }
 throw new Error('Unexpected request: '+url);
};
const document={getElementById:id=>elements[id]||null,createElement:tag=>new Element(tag),querySelectorAll:selector=>selector==='[data-catalog-source]'?sourceTabs:selector==='[data-cross-kind]'?kindTabs:[],querySelector:()=>null};
// Long polling timers (portal overview) must not keep the test process alive.
const shortTimeout=(fn,ms)=>ms>1000?0:setTimeout(fn,ms);
const context={setTimeout:shortTimeout,clearTimeout:id=>id&&clearTimeout(id),document,window:{api:fakeApi,AtlasNetzkinoDetail:{open:id=>details.push(id)}},URLSearchParams,console};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../web/unified_catalog.js'),'utf8'),context);
const settle=()=>new Promise(resolve=>setTimeout(resolve,20));
(async()=>{
 await settle();
 assert.strictEqual(elements['atlas-catalog-advanced'],undefined); // stub does not register dynamic IDs
 assert.strictEqual(legacy.parentElement.tag,'details','legacy catalogue must survive as advanced controls');
 // 0.5.55: the dashboard starts with all platforms and films, from one merged request.
 assert.strictEqual(elements.discover.dataset.source,'all');
 assert.ok(requests.some(u=>u.startsWith('unified?')&&u.includes('kind=movies')),'dashboard must read the merged index');
 assert.ok(!requests.some(u=>u.startsWith('catalog?')||u.startsWith('netzkino-grouped?')),'"Alle" must not ask every source separately');
 const tiles=elements['atlas-cross-items'].children.filter(c=>c.tag==='article');
 assert.strictEqual(tiles.length,2);
 assert.strictEqual(tiles.filter(c=>c.className.includes('atlas-uc-multi')).length,1,'same title of two providers is one tile');
 const multi=tiles.find(c=>c.className.includes('atlas-uc-multi')).children[1];
 // 0.6.178 Variante A: Anbieterzeile = Hauptanbieter + „+N“ mit Liste der weiteren Anbieter
 const row=multi.children[0];
 assert.strictEqual(row.children[0].textContent,'Netzkino');
 assert.strictEqual(row.children[1].textContent,'+1');
 assert.ok(row.children[2].className.includes('atlas-uc-pop')&&row.children[2].hidden,'further providers wait in the popover');
 assert.ok(!multi.children.some(x=>x.tag==='details'),'no „Auch bei“ list any more');
 assert.strictEqual(multi.children.filter(x=>String(x.className).includes('atlas-uc-state')).length,1,'one status line');
 sourceTabs[1].click();await settle();
 assert.ok(requests.some(u=>u.startsWith('catalog?')),'single source ARD, ZDF & Co. keeps its own listing');
 assert.ok(elements['atlas-cross-items'].children.some(c=>c.tag==='article'));
 sourceTabs[2].click();kindTabs[1].click();await settle();
 const card=elements['atlas-cross-items'].children.find(c=>c.tag==='article');
 const text=card.children[1];const action=text.children.find(x=>String(x.className).startsWith('atlas-uc-actions')).children[0];action.click();await settle();
 assert.ok(requests.some(u=>u.includes('view=episodes')),'series should show episodes inline');
 assert.strictEqual(elements['atlas-cross-back-series'].hidden,false);
 assert.strictEqual(details.length,0);
 console.log('Unified UI 0.5.55: merged dashboard, source switch, legacy retention and inline series passed');
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
