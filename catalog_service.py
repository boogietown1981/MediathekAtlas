"""Interruptible catalogue refresh and rate-limited metadata queue."""
import hashlib,json,random,re,time,threading,secrets,sqlite3
from collections import deque
from pathlib import Path
import core,catalog,filmlist,diagnostics,metadata,broadcaster,meshjournal,meshpeer,task_control,archive_receipts,version

def retry_delay(attempts,result):
    """Back off stable non-matches; retry genuine network failures sooner."""
    if result['warnings']:return min(6*3600,900*2**min(max(attempts-1,0),4))
    # Only a paused provider (OMDb quota) is missing: back off per work instead of re-querying every
    # unresolved work hourly, which used up the quota again right after each pause ended.
    if result.get('deferred_providers'):return min(86400,3600*2**min(max(attempts-1,0),5))
    # A stable not-found verdict does not need daily full-provider queries.
    # Rechecks remain possible (new evidence/API updates) and manual priority bypasses the delay.
    return min(30*86400,3*86400*2**min(max(attempts-1,0),4))

def sender_wait(result):
    """Seconds until the broadcaster allowance renews when only broadcasters (ARD/ZDF Mediathek) are missing
    from ``result`` because their hourly allowance or pause holds them back; None otherwise (0.6.89)."""
    deferred=result.get('deferred_providers') or []
    if not deferred or result.get('warnings') or any(p not in broadcaster.PROVIDERS for p in deferred):return None
    until=max(broadcaster.automated_retry_at(p) for p in deferred)
    return max(0.0,until-time.time()) if until else None

def identified_delay(recognized,source,rand=None):
    """Next full provider check of a work that is identified but not yet matched.

    Diagnosis 0.6.8 (16.11.2026): 3,326 editions of "Schleswig-Holstein Magazin", 1,000 of "NDR Info"
    and 774 of "Nordtour" were identified via IMDb Offline/TMDB and therefore re-queried every day
    (82 % of all recognition checks). Only broadcaster results had the 30-day rule. The series
    identity of an edition of a Sendereihe (topic = recognised series title) does not change from
    day to day; the episode itself is the episode queue's job. A random spread of up to 7 days keeps
    thousands of editions from falling due on the same day again.
    """
    rand=__import__('random').random if rand is None else rand
    topic=(source or {}).get('topic') or ''
    sendereihe=(recognized.get('kind')=='series' and bool(metadata.norm(topic)) and
                metadata.norm(topic)==metadata.norm(recognized.get('title') or ''))
    if recognized.get('provider') in broadcaster.PROVIDERS or sendereihe:
        return 30*86400+int(rand()*7*86400)
    return 86400

METADATA_PAUSE=.1
MAX_RECOGNITION_WORKERS=8
MAX_EPISODE_WORKERS=4

def _transient(exc):
    """0.6.304 (BEFUND-06303 H2): einzelner Netzfehler (Verbindung geschlossen, Zeitüberschreitung, HTTP 5xx) – kein Kontingent-
    oder Schlüsselproblem; die Sendung wird wiederholt bzw. übersprungen, der Lauf endet nicht."""
    import http.client
    import urllib.error
    if isinstance(exc,urllib.error.HTTPError):return 500<=exc.code<=504
    if isinstance(exc,(TimeoutError,ConnectionError,http.client.HTTPException,urllib.error.URLError)):return True
    return bool(re.search(r'\bHTTP 50[0234]\b|timed out|Zeitüberschreitung|Verbindung (?:geschlossen|getrennt|zurückgesetzt)|'
                          r'closed connection|Connection reset|Remote end closed',str(exc),re.I))

def _not_found(exc):
    """0.6.294: Anbieter meldet „nicht gefunden“ (HTTP 404) – betrifft nur diese Kennung, keine Störung des Dienstes."""
    import urllib.error
    if isinstance(exc,urllib.error.HTTPError):return exc.code==404
    if getattr(exc,'status',None)==404:return True
    return bool(re.search(r'\bHTTP 404\b',str(exc)))

def sqlite_busy(exc):
    return isinstance(exc,sqlite3.OperationalError) and any(
        x in str(exc).lower() for x in ('database is locked','database table is locked','database is busy','database snapshot is busy'))

LEASE_BUSY=('busy',None)   # 0.6.114: lease_work found work but could not claim it (busy database/races)
REFILE_RETRY=120   # 0.6.114: seconds until an undecided B2 refiling (sendung_refile_v06113) is tried again

# 0.6.181: Aufrufe nach jedem fertigen Filmlisten-Import (der Server zählt dann die Senderstatistik neu)
AFTER_IMPORT=[]
AFTER_GENRES=[]   # 0.6.261: z. B. Genre-Zählung des Werkkatalogs sofort neu (Björn 1.12.: „Unbekannt“ blieb 10 min alt)

def requeue_active(c,ids):
    """0.6.348 (BEFUND-06347 H2): einmalige Neu-Suchen reihen nur Werke mit aktivem Angebot ein. Die Identitätssuche holt
    Werke ohne aktives Angebot nie ab – sie blieben sonst dauerhaft „pending“ und fielen aus „prüfen/später“ heraus
    (120 Werke am Mac). Returns die eingereihten Kennungen."""
    ids=catalog.with_active_offer(c,ids)
    c.executemany("UPDATE works SET state='pending',attempts=0,next_try=? WHERE id=?",[(i-1e6,w) for i,w in enumerate(ids)])
    return ids

class _Skip(Exception):
    """Durchlauf auslassen (kein Fehler)."""



# 0.6.388 (Verbund Stufe 2): Modulfunktionen, weil Tests Service-Methoden auch mit einfachen Objekten als self aufrufen
def mesh_leads(svc):
    """Darf ``svc`` die Tagesläufe mit Netzquellen fahren? Ohne Verbund immer, sonst nur das Leitgerät (oder ohne Leitgerät)."""
    journal=getattr(svc,'mesh',None)
    if journal is None:return True
    leader=getattr(svc,'mesh_leader',None)
    return leader is None or leader==journal.node

def mesh_budget_used(svc,kind,today):
    """Heute von anderen Systemen verbrauchtes Tagesbudget ``kind`` ('fs'/'db'); 0 ohne Verbund."""
    if getattr(svc,'mesh',None) is None:return 0
    return int((getattr(svc,'mesh_budget_others',{}) or {}).get(kind,{}).get(today,0))

GENRE_WATCH_SQL="""SELECT id FROM works w WHERE w.state IN ('identified','matched','manual')
    AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)"""
def mesh_genre_watch(svc):
    """Werke ohne Genre vor einem Nachtrag über Netzquellen (None ohne Verbund)."""
    if getattr(svc,'mesh',None) is None:return None
    try:
        with svc.db() as c:return {r[0] for r in c.execute(GENRE_WATCH_SQL)}
    except sqlite3.Error as e:
        diagnostics.error('mesh_genre_watch_failed',e);return None

def mesh_genre_publish(svc,before):
    """Genre-Funde des Leitgeräts für die Werke aus ``before`` als genre.result in den Verbund. Returns Anzahl Werke."""
    with svc.mesh_lock:journal=svc.mesh
    if journal is None or not before:return 0
    items=[];ids=sorted(before)
    try:
        with svc.db() as c:
            for start in range(0,len(ids),500):
                part=ids[start:start+500]
                genres={}
                for wid,g in c.execute('SELECT work_id,genre FROM work_genres WHERE work_id IN (%s) ORDER BY work_id,genre'%','.join('?'*len(part)),part):
                    genres.setdefault(wid,[]).append(str(g)[:40])
                if not genres:continue
                for wid,src in c.execute("SELECT id,json_extract(meta,'$.genre_source') FROM works WHERE id IN (%s) AND json_valid(meta)"%','.join('?'*len(genres)),list(genres)):
                    items.append({'work':wid,'genres':genres[wid][:12],**({'source':str(src)[:40]} if src else {})})
    except sqlite3.Error as e:
        diagnostics.error('mesh_genre_publish_failed',e);return 0
    sent=0
    for start in range(0,len(items),meshjournal.GENRE_ITEMS):
        chunk=items[start:start+meshjournal.GENRE_ITEMS]
        try:journal.append(meshjournal.GENRE,{'items':chunk,'rules':metadata.RULES_REV});sent+=len(chunk)
        except (OSError,ValueError) as e:
            diagnostics.error('mesh_publish_failed',e);break
    if sent:diagnostics.event('mesh_genres_published',works=sent)
    return sent


def mesh_origin_separate(c,wid,dest):
    """0.6.392 (BEFUND-06391 B1): Ursprungs-Kennung wid eines Werks dest, die dieses System selbst als eigenes Werk führt (z. B.
    nach dem Trennlauf). Ein Ergebnis wid→dest legte auf anderen Systemen beide Werke zusammen – es wird nicht geteilt."""
    if not wid or not dest or wid==dest:return False
    if c.execute('SELECT 1 FROM works WHERE id=?',(wid,)).fetchone():return True
    # ins Ziel eines anderen Werks gewandert (work_aliases), dest hat nur einen abgetrennten Teil seiner Angebote
    alias=c.execute('SELECT new_id FROM work_aliases WHERE old_id=?',(wid,)).fetchone()
    return bool(alias and alias[0]!=dest and c.execute('SELECT 1 FROM works WHERE id=?',(alias[0],)).fetchone())

def mesh_publish_confirmed(svc,c,confirmed):
    """0.6.388: vom Leitgerät bestätigte Folgen (fernsehserien.de, Folgenliste) wie Folgen der Folgensuche in den Verbund."""
    if getattr(svc,'mesh',None) is None or not confirmed:return 0
    n=0
    for wid,dest in confirmed:
        row=c.execute('SELECT state,meta FROM works WHERE id=?',(dest,)).fetchone()
        if not row or row['state']!='matched':continue
        meta=json.loads(row['meta'] or '{}')
        # 0.6.389 (BEFUND-06388 B1): nur das bestätigte Werk selbst, nicht seine früheren Ursprungs-Werke – sonst legte ein anderes
        # System Werke zusammen, die hier getrennt stehen (Fassungen mit gleichem Folgentitel), und die Rücknahme trennte sie nicht
        if svc.mesh_publish(c,'match.result',wid,dest,'matched',dict(meta),[]):n+=1
    return n

def mesh_genre_store(svc,c,event):
    """genre.result eines anderen Systems: Genres nur für Werke ohne jedes Genre (nichts Lokales, auch nichts aus Sender/Rubrik
    Abgeleitetes wird überschrieben), nur gleicher oder neuerer Regel-Stand. Markiert mit genre_via='verbund' (Rücknahme:
    catalog.mesh_genres_undo). Returns Anzahl übernommener Werke."""
    d=event['data']
    if meshjournal.rules_number(d.get('rules'))<meshjournal.rules_number(metadata.RULES_REV):
        svc.mesh_saved['older_rules']=svc.mesh_saved.get('older_rules',0)+1;return 0
    n=0
    for item in d['items']:
        wid=item['work']
        row=c.execute('SELECT id,meta FROM works WHERE id=?',(wid,)).fetchone()
        if not row:
            alias=c.execute('SELECT new_id FROM work_aliases WHERE old_id=?',(wid,)).fetchone()
            row=c.execute('SELECT id,meta FROM works WHERE id=?',(alias[0],)).fetchone() if alias else None
        if not row or c.execute('SELECT 1 FROM work_genres WHERE work_id=? LIMIT 1',(row[0],)).fetchone():continue
        genres=catalog.normalized_genres(item['genres'])
        if not genres:continue
        for g in genres:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(row[0],g))
        c.execute("UPDATE works SET meta=json_set(meta,'$.genres',json(?),'$.genre_source',?,'$.genre_via','verbund') WHERE id=? AND json_valid(meta)",
                  (json.dumps(genres),str(item.get('source') or 'Verbund'),row[0]))
        n+=1
    if n:
        svc.mesh_saved['genres']=svc.mesh_saved.get('genres',0)+n
        svc.mesh_genres_changed=True
    return n



# 0.6.391 (Verbund Stufe 3): Hauptstand – das Leitgerät schreibt wöchentlich den Endstand je Werk, neue oder lange stille
# Systeme spielen ihn über dieselben Wege wie Ereignisse ein (mesh_apply, mesh_genre_store) und lesen danach ab seinen Cursorn.
SNAPSHOT_EVERY=7*86400
SNAPSHOT_BEHIND=10          # Segmente Rückstand eines Knotens, ab dem der Hauptstand statt der Ereignisse eingespielt wird
SNAPSHOT_GENRE_SOURCES=None
def _snapshot_genre_sources():
    import fernsehserien,genre_sources
    return (catalog.TMDB_GENRE_SOURCE,genre_sources.WIKIDATA_SOURCE,genre_sources.ARD_SOURCE,fernsehserien.SOURCE)

def _snapshot_keeps(c,event):
    """Eintrag nur, wenn das Leitgerät das Ergebnis selbst noch so am Werk trägt (nichts Zurückgenommenes) und die Kennung hier
    nicht als fremd gilt."""
    d=event.get('data') or {}
    if event.get('type')==meshjournal.EPISODE:return True
    if mesh_origin_separate(c,d.get('work'),d.get('dest')):return False
    row=next((r for r in (c.execute('SELECT id,state,kind,meta FROM works WHERE id=?',(i,)).fetchone() for i in (d.get('dest'),d.get('work')) if i) if r),None)
    if row is None:return False
    try:m=json.loads(row['meta'] or '{}')
    except ValueError:return False
    theirs=d.get('meta') or {}
    if d.get('outcome')=='review':return row['state'] in ('review','retry','pending')
    if d.get('outcome')=='manual':
        if row['state']!='manual':return False
    elif row['state'] not in ('matched','identified'):return False
    keys=('provider','reference_id','kind')+(('season','episode') if meshjournal.episode_meta(theirs) else ())
    if any(str(m.get(k) or '')!=str(theirs.get(k) or '') for k in keys):return False
    return d.get('outcome')=='manual' or not catalog.work_foreign_identity(c,row['id'],dict(theirs,kind=theirs.get('kind') or row['kind']))

def mesh_snapshot_rows(svc,now):
    """Zeilen des Hauptstands (Generator; eigene kurze Lesetransaktionen, damit die Erkennung weiterläuft)."""
    after='';kept=0;skipped=0
    while True:
        with svc.db() as c:
            batch=c.execute('SELECT work_id,payload FROM mesh_results WHERE work_id>? ORDER BY work_id LIMIT 2000',(after,)).fetchall()
            out=[]
            for wid,payload in batch:
                try:event=json.loads(payload)
                except ValueError:continue
                if _snapshot_keeps(c,event):out.append(event);kept+=1
                else:skipped+=1
        if not batch:break
        after=batch[-1][0]
        yield from out
    with svc.db() as c:
        node=svc.mesh.node
        for wid,until,archive,sender,origin in c.execute('SELECT work_id,until,archive,sender,node FROM mesh_episodes WHERE until>?',(now,)):
            yield {'v':1,'id':'%s:hs'%origin,'node':origin,'seq':0,'hlc':0,'type':meshjournal.EPISODE,
                   'data':{'works':[wid],'dest':wid,'outcome':'unresolved','until':int(until),'archive':int(archive or 0),'sender':bool(sender)}}
        # 0.6.393: fertige Downloads (download.done) – sonst lüde ein neues Gerät Titel erneut, die ein anderes schon geholt hat;
        # Vormerkungen (claim/release) laufen nach 2 h ab und gehören nicht hinein
        for key,origin,hlc,path,size,works in c.execute("SELECT key,node,hlc,path,size,works FROM mesh_downloads WHERE state='done'"):
            try:works=[w for w in json.loads(works or '[]') if isinstance(w,str)][:8]
            except ValueError:works=[]
            event={'v':1,'id':'%s:hs'%origin,'node':origin,'seq':0,'hlc':int(hlc or 0),'type':'download.done',
                   'data':{'key':key,'works':works,'path':path,'size':int(size or 0)}}
            if meshjournal.valid_event(event,origin):yield event
        items=[]
        for wid,src in c.execute("SELECT id,json_extract(meta,'$.genre_source') FROM works WHERE json_valid(meta) AND json_extract(meta,'$.genre_source') IN (%s)"%','.join('?'*len(_snapshot_genre_sources())),_snapshot_genre_sources()):
            genres=[g for (g,) in c.execute('SELECT genre FROM work_genres WHERE work_id=? ORDER BY genre',(wid,))][:12]
            if genres:items.append({'work':wid,'genres':[str(g)[:40] for g in genres],'source':str(src)[:40]})
            if len(items)>=meshjournal.GENRE_ITEMS:
                yield {'v':1,'id':node+':hs','node':node,'seq':0,'hlc':0,'type':meshjournal.GENRE,'data':{'items':items,'rules':metadata.RULES_REV}};items=[]
        if items:yield {'v':1,'id':node+':hs','node':node,'seq':0,'hlc':0,'type':meshjournal.GENRE,'data':{'items':items,'rules':metadata.RULES_REV}}
    svc.mesh_snapshot_stats={'kept':kept,'skipped':skipped}

def mesh_snapshot_write(svc,now=None):
    """Hauptstand schreiben (nur Leitgerät, höchstens wöchentlich – das prüft der Aufrufer). Returns (Pfad, Einträge, Bytes)."""
    with svc.mesh_lock:journal=svc.mesh
    if journal is None:return None
    now=time.time() if now is None else now
    started=time.monotonic()
    journal.flush(force=True)
    with svc.db() as c:cursors=dict(catalog.get_state(c,'mesh_cursors',{}) or {})
    published=journal._published()
    if published:
        last=published[-1]
        try:lines=len(meshjournal.segment_lines(meshjournal.segment_path(journal.dir,last)))
        except (OSError,ValueError,EOFError):lines=0
        cursors[journal.node]=[last,lines]
    head={'cursors':cursors,'rules':metadata.RULES_REV,'version':version.VERSION}
    tmp=Path(svc.root)/'verbund-staging';tmp.mkdir(exist_ok=True)
    path,count,size=meshjournal.write_snapshot(journal.root,journal.node,head,mesh_snapshot_rows(svc,now),
                                               journal.secret if journal.encrypt else None,now,tmp)
    with svc.db() as c:catalog.set_state(c,'mesh_snapshot_written',{'at':now,'name':path.name,'entries':count,'bytes':size})
    diagnostics.event('mesh_snapshot_written',entries=count,bytes=size,seconds=round(time.monotonic()-started,1),
                      **(getattr(svc,'mesh_snapshot_stats',None) or {}))
    return path,count,size

def mesh_segment_count(journal):
    """Veröffentlichte Segmente aller Knoten im Verbundordner (0 ohne Ordner)."""
    root=getattr(journal,'root',None)
    if not root:return 0
    try:return sum(1 for d in (Path(root)/'nodes').iterdir() if d.is_dir() for f in d.iterdir() if meshjournal._SEGMENT.match(f.name))
    except OSError:return 0

def _behind(head,cursors,own,root=None):
    for nid,cur in (head.get('cursors') or {}).items():
        if nid==own or not isinstance(cur,list) or not cur:continue
        mine=(cursors.get(nid) or [0,0])[0]
        try:
            if int(cur[0])-int(mine)>=SNAPSHOT_BEHIND:return True
            # 0.6.393: die nächsten Segmente dieses Knotens sind schon aufgeräumt – nur der Hauptstand hilft weiter (sonst
            # hinge das Lesen an der Lücke, GAP_WAIT)
            if root is not None and int(cur[0])>int(mine) and meshjournal._NODE.match(str(nid)):
                first=meshjournal.own_segments(Path(root)/'nodes'/nid)
                if first and first[0][0]>max(int(mine),1):return True
        except (TypeError,ValueError):continue
    return False

def mesh_snapshot_load(svc,journal,seconds=None):
    """Hauptstand einspielen, wenn dieses System weit zurück ist. Returns True, solange eingespielt wird (die Ereignisse werden
    dann in dieser Runde nicht gelesen), sonst False. Arbeitet in Runden mit Zeitbudget; die eigene Erkennung läuft weiter."""
    state=getattr(svc,'mesh_snapshot',None)
    budget=svc.MESH_IMPORT_SECONDS if seconds is None else seconds
    if state is None:
        root=getattr(journal,'root',None)
        found=meshjournal.snapshots(root) if root is not None else []
        if not found:return False
        with svc.db() as c:
            cursors=catalog.get_state(c,'mesh_cursors',{}) or {}
            seen=set(catalog.get_state(c,'mesh_snapshot_seen',[]) or [])
        before=set(seen)
        for at,nid,path in found:
            if nid==journal.node or path.name in seen:continue
            locked=svc.__dict__.setdefault('mesh_snapshot_locked',{})
            if time.time()-locked.get(path.name,-1e9)<3600:continue
            try:head,rows=meshjournal.read_snapshot(path)
            except meshjournal.Locked:
                # Schlüssel fehlt: vorigen versuchen, diesen in einer Stunde erneut
                locked[path.name]=time.time();svc.mesh_snapshot_status={'locked':path.name};continue
            except (OSError,ValueError,EOFError) as e:
                diagnostics.error('mesh_snapshot_unreadable',e);seen.add(path.name);continue
            if not _behind(head,cursors,journal.node,root):
                seen.add(path.name);break   # der neueste lesbare reicht nicht weiter als die Ereignisse
            state=svc.mesh_snapshot={'name':path.name,'head':head,'rows':rows,'applied':0,'read':0,'started':time.time()}
            diagnostics.event('mesh_snapshot_loading',name=path.name[:8])
            break
        if seen!=before:   # 0.6.42: eine Runde ohne Neues schreibt nichts
            with svc.db() as c:catalog.set_state(c,'mesh_snapshot_seen',sorted(seen)[-20:])
        if state is None:return False
    started=time.monotonic();done=False
    while not svc.stop.is_set() and time.monotonic()-started<budget:
        chunk=[]
        for raw in state['rows']:
            chunk.append(raw)
            if len(chunk)>=svc.MESH_IMPORT_BATCH:break
        if not chunk:done=True;break
        with svc.db() as c:
            for raw in chunk:
                state['read']+=1
                try:event=json.loads(raw)
                except ValueError:continue
                if not meshjournal.valid_event(event,event.get('node') if isinstance(event,dict) else None):continue
                if event['type']==meshjournal.GENRE:ok=mesh_genre_store(svc,c,event)>0
                else:ok=svc.mesh_apply(c,event)
                if ok:state['applied']+=1
    svc.mesh_snapshot_status={'loading':state['name'],'read':state['read'],'applied':state['applied']}
    if not done:return True
    with svc.db() as c:
        cursors=dict(catalog.get_state(c,'mesh_cursors',{}) or {})
        for nid,cur in (state['head'].get('cursors') or {}).items():
            if nid==journal.node or not meshjournal._NODE.match(str(nid)) or not isinstance(cur,list) or len(cur)<2:continue
            if list(cursors.get(nid) or [0,0])[:2]<[int(cur[0]),int(cur[1])]:cursors[nid]=[int(cur[0]),int(cur[1])]
        catalog.set_state(c,'mesh_cursors',cursors)
        seen=set(catalog.get_state(c,'mesh_snapshot_seen',[]) or []);seen.add(state['name'])
        catalog.set_state(c,'mesh_snapshot_seen',sorted(seen)[-20:])
        catalog.set_state(c,'mesh_snapshot_loaded',{'name':state['name'],'read':state['read'],'applied':state['applied'],'at':time.time()})
    diagnostics.event('mesh_snapshot_loaded',read=state['read'],applied=state['applied'],seconds=round(time.time()-state['started'],1))
    svc.mesh_snapshot=None;svc.mesh_snapshot_status={'loaded':state['name'],'applied':state['applied']}
    if getattr(svc,'mesh_genres_changed',False):
        svc.mesh_genres_changed=False
        catalog.invalidate_listings();catalog.drop_genre_listings();catalog.kids_signal_invalidate()
    return False


class Service:
    # 0.6.274 (Mac-Befund 0.6.273 W1: nach Neustart sofort wieder zwei 429 binnen 8 s): die Wikidata-Pause (Retry-After,
    # mind. 1 h, höchstens 1 Tag) liegt in catalog_state und übersteht einen Neustart; Knopf und Hintergrundlauf lesen dieselbe
    WIKIDATA_PAUSE_KEY='wikidata_pause_until'
    @property
    def wikidata_pause_until(self):
        until=self.__dict__.get('_wikidata_pause')
        if until is None:
            try:
                with self.db() as c:until=float(catalog.get_state(c,self.WIKIDATA_PAUSE_KEY,0) or 0)
            except Exception:until=0.0
            until=min(until,time.time()+86400)          # verstellte Uhr: nie länger als einen Tag
            self.__dict__['_wikidata_pause']=until
        return until
    @wikidata_pause_until.setter
    def wikidata_pause_until(self,until):
        until=float(until or 0);self.__dict__['_wikidata_pause']=until
        try:
            with self.db() as c:catalog.set_state(c,self.WIKIDATA_PAUSE_KEY,until)
        except Exception as e:diagnostics.error('wikidata_pause_save_failed',e)
    def __init__(self,db,settings,stop,root):self.db=db;self.settings=settings;self.stop=stop;self.root=root;self.wake=threading.Event();self.restart=threading.Event();self.current={};self.last_log=0;self.metadata_status={};self.reclassification={};self.turn=0;self.checked=0;self.artwork_checked=0;self.metadata_wake=threading.Event();self.format_wake=threading.Event();self.mesh=None;self.mesh_filter=None;self.mesh_episode_filter=None;self.mesh_saved={'results':0,'episodes':0,'episodes_skipped':0};self.mesh_waiting={};self.mesh_usage={};self.mesh_status={'enabled':False};self.mesh_follow=False;self.mesh_leader=None;self.mesh_budget_others={};self.mesh_lock=threading.RLock();self.mesh_names={};self.mesh_running=threading.Lock();self.mesh_peers={};self.mesh_backlog={};self.mesh_pending=False;self.mesh_backfill_at=0.0;self.mesh_rate=0.0;self.mesh_mark=(time.monotonic(),0);self.mesh_beat=0;self.mesh_imported=0;self.mesh_invalid=0;self.first_pass_checks=0;self.repeat_checks=0;self.template_hits=0;self.news_shortcuts=0;self.recent_first=deque();self.started_at=time.monotonic();self.worker_lock=threading.RLock();self.active_checks=0;self.active_work={};self.provider_slots=threading.BoundedSemaphore(2);self.quality_counts={'matched':0,'identified':0,'review':0,'retry':0};self.sqlite_busy_count=0;self.subscription_wake=threading.Event();self.lease_gc_at=0;self.episode_checked=0;self.episode_matched=0;self.episode_unresolved=0;self.episode_suspected=0;self.episode_extras=0;self.episode_retried=0;self.episode_resets=0;self.episode_active=0;self.episode_last_count=(0,0,0);self.episode_sender_imported=0;self.episode_sender_items=0;self.episode_sender_matched=0;self.episode_sender_deferred=0;self.episode_sender_budget=0;self.episode_series_deferred=0;self.episode_editions=0;self.episode_segments=0;self.episode_samples=0;self.sqlite_busy_by_label={};self.episode_show_skipped=0
    HEAL_WAIT=600.0
    def start(self):
        # 0.6.86 (Diagnose Air 22.11.2026): the episode search started 21 s before the Planet Schule healing and still
        # checked 10 works as „Planet Schule“ afterwards. Recognition and episode workers wait for the quick once-heals
        # (refile_loop.early_heals), at most HEAL_WAIT seconds. Outside start() (tests, tools) the gate stays open.
        self.heals_done=threading.Event();self.heals_started=time.monotonic()
        self.first_format_pass=threading.Event()   # 0.6.124: set after the first Jahrgänge/Schreibweisen pass
        for fn in (self.sync_loop,self.refile_loop,self.reclassify_loop,self.video_audit_loop,self.artwork_loop,self.mesh_loop,self.movie_dedup_loop,self.film_hint_loop,self.subscription_loop):
            threading.Thread(target=self.supervise,args=(fn,),daemon=True,name=fn.__name__).start()
        # Eight long-lived workers are cheap while idle; actual concurrency is configurable.
        # Provider concurrency remains limited independently to two.
        for index in range(MAX_RECOGNITION_WORKERS):
            fn=lambda index=index:self.metadata_loop(index)
            threading.Thread(target=self.supervise,args=(fn,),daemon=True,name='recognition_worker_%d'%(index+1)).start()
        for index in range(MAX_EPISODE_WORKERS):
            fn=lambda index=index:self.episode_loop(index)
            threading.Thread(target=self.supervise,args=(fn,),daemon=True,name='episode_worker_%d'%(index+1)).start()
    def startup_settled(self,timeout=900.0,stop=None):
        """0.6.124 (Diagnose Air 0.6.120, N-H: Kinderecke vorab nach 8,7 s gebaut, von Jahrgängen/Schreibweisen 30 s
        später verworfen, erster Aufruf 19,4 s): waits until the once-heals and the first format pass are done
        (at most timeout seconds in all). True if settled, False on timeout or stop."""
        deadline=time.monotonic()+timeout;stop=stop or self.stop
        for name in ('heals_done','first_format_pass'):
            while True:   # start() creates the gates after the index build
                gate=getattr(self,name,None)
                if gate is not None and gate.is_set():break
                if stop.is_set() or time.monotonic()>deadline:return False
                if gate is None:stop.wait(1)
                else:gate.wait(1)
        return True
    def wait_for_heals(self):
        """0.6.86: True while a worker must still wait for the once-heals (checked every 2 s)."""
        gate=getattr(self,'heals_done',None)
        if gate is None or gate.is_set():return False
        if time.monotonic()-getattr(self,'heals_started',0)>self.HEAL_WAIT:
            gate.set();diagnostics.event('catalog_heals_wait_timeout',level='WARNING',seconds=int(self.HEAL_WAIT))
            return False
        self.stop.wait(2);return True
    def reset_generic_identities(self):
        """0.6.86, once: subject templates („Sport“, „Masterclass“) are forgotten; works that took such an identity
        from their topic are recognised again from the sender data. Matches, user decisions and confirmed episodes stay."""
        with self.db() as c:
            # 0.6.118: again for subject words under any topic („Schwimmen“ on Fußball offers, Mac-Prüfung 0.6.117),
            # never for IMDb/TVDB series; the 0.6.117 Wikidata pass is undone (Tell-Star, Formel 1, Sonntagsmärchen).
            if catalog.get_state(c,'generic_templates_v06118',False):return
            dropped=catalog.drop_portal_templates(c)
            earlier=catalog.get_state(c,'generic_templates_v06117',None)
        undo_shows=dict((earlier or {}).get('shows') or {}) if isinstance(earlier,dict) else {}
        undone=self.undo_generic_reset(undo_shows) if undo_shows else 0
        if undone is None:return
        after='';done=0;shows={}
        passes=[catalog.generic_identity_works]
        while not self.stop.is_set() and passes:
            try:
                with self.db() as c:
                    rows,after=passes[0](c,after)
                    for row in rows:
                        # 0.6.92 (Mac-Prüfung 0.6.87: 2 „Doku“ works without active offer kept the identity)
                        payload=row['payload'] or (c.execute('SELECT payload FROM offers WHERE work_id=? ORDER BY rank DESC LIMIT 1',(row['id'],)).fetchone() or [None])[0]
                        if not payload:continue
                        if catalog.reset_identity(c,row,json.loads(payload),'Thema ist keine Serie (%s); neu erkennen (0.6.87)'%row['title']):
                            done+=1;shows[row['title']]=shows.get(row['title'],0)+1
                if after is None:passes.pop(0);after=''
                if self.stop.wait(.05):return
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(2):return
        if self.stop.is_set():return
        if done or dropped or undone:
            diagnostics.event('catalog_generic_templates_reset',templates_dropped=dropped,works=done,shows=shows,undone_v06117=undone);catalog.invalidate_listings()
        with self.db() as c:
            state={'templates_dropped':dropped,'works':done,'shows':shows,'undone_v06117':undone,'at':time.time()}
            catalog.set_state(c,'generic_templates_v0692',state);catalog.set_state(c,'generic_templates_v06118',state)
            if earlier is None:catalog.set_state(c,'generic_templates_v06117',state)
    def undo_generic_reset(self,shows):
        """0.6.118, once (inside reset_generic_identities): works the 0.6.117 pass reset under a real programme's name are
        recognised again. Only test copies ever ran 0.6.117. Returns the count, None when stopped."""
        after=0;done=0
        while not self.stop.is_set():
            try:
                with self.db() as c:
                    rows,last=catalog.undo_generic_reset_works(c,shows,after)
                    for row in rows:
                        source=catalog.best_source(c,row['id'])
                        if source and catalog.requeue_from_source(c,row,source,'Erneut erkennen: Rücknahme 0.6.117 (%s)'%(json.loads(row['meta'] or '{}').get('reason') or '')[23:-24]):
                            done+=1
                if last is None:return done
                after=last
                if self.stop.wait(.05):return None
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(2):return None
        return None
    def reseed_non_films(self):
        """0.6.123, once (before the workers): catalog.reseed_non_films – „10 vor 10 vom …“ is no film.
        0.6.125 (Mac-Prüfung 0.6.123: 489 echte Filme umgestuft): where the 0.6.123 pass ran, its films come back first
        (catalog.restore_reseeded_films); the corrected pass runs once under film_seed_v06125."""
        with self.db() as c:
            # 0.6.128 (Diagnose Pro 0.6.127: „Kurzer Prozess“ mit kurzem Ausschnitt aussortiert): once more with the
            # longest offer; where an earlier pass ran (0.6.123 or 0.6.125), its films come back first.
            # 0.6.132: once more – episodes „(n/m)“ with m ≥ 3 the 0.6.128 restore made films again go back to unknown
            if catalog.get_state(c,'film_seed_v06132',False):return None
            # 0.6.132 (Diagnose Air 0.6.131: „Frieden, Folge 3/6“, „Mordshunger (1/4)“ bei jeder Version zurück und wieder
            # umgestuft, Heilungen 137 s): the restore runs only once – not again where 0.6.128 or later already did it.
            old_ran=bool((catalog.get_state(c,'film_seed_v06123',False) or catalog.get_state(c,'film_seed_v06125',False))
                         and not catalog.get_state(c,'film_seed_v06128',False))
        if old_ran:
            restored=self.batched(catalog.restore_reseeded_films,'film_seed_restore')
            if restored is None:return None
            if restored[0]:diagnostics.event('catalog_films_restored',works=restored[0],samples=restored[1]);catalog.invalidate_listings()
        done=self.batched(catalog.reseed_non_films,'film_seed')
        if done is None:return None
        if done[0]:diagnostics.event('catalog_non_films_reseeded',works=done[0],samples=done[1]);catalog.invalidate_listings()
        state={'works':done[0],'restored':restored[0] if old_ran else 0,'at':time.time()}
        with self.db() as c:catalog.set_state(c,'film_seed_v06125',state);catalog.set_state(c,'film_seed_v06128',state);catalog.set_state(c,'film_seed_v06132',state)
        return done[0]
    def reseed_numbered_episodes(self):
        """0.6.213, once: „NN. Titel“ unter einer Sendung (catalog.NUMBERED_EPISODE, Björn 1.12.: „22. Rikkis Geheimnis“) –
        offene Film-Werke, die film_shaped jetzt ablehnt, bekommen ihren Sender-Seed neu (wie 0.6.123/0.6.132)."""
        with self.db() as c:
            if catalog.get_state(c,'film_seed_v06213',False):return None
        done=self.batched(catalog.reseed_non_films,'film_seed_v06213')
        if done is None:return None
        if done[0]:diagnostics.event('catalog_non_films_reseeded',works=done[0],samples=done[1],rule='numbered_episode_v06213');catalog.invalidate_listings()
        with self.db() as c:catalog.set_state(c,'film_seed_v06213',{'works':done[0],'at':time.time()})
        return done[0]
    def reseed_pipe_episodes(self):
        """0.6.235 (BEFUND-06234: der einmalige Neu-Seed 0.6.234 über reseed_non_films nahm echte Reihenfilme und Altfälle mit):
        nur offene Film-Werke „Folgentitel | Reihe“ unter einer belegten Serie (catalog.reseed_pipe_episodes, pipe_series), bei
        jedem Start – neue Angebote kommen mit Filmwort wieder als Film an."""
        cache={}
        done=self.batched(lambda c,after:catalog.reseed_pipe_episodes(c,after,cache=cache),'pipe_episode_v06235')
        if done is None:return None
        if done[0]:diagnostics.event('catalog_pipe_episodes_reseeded',works=done[0],samples=done[1]);catalog.invalidate_listings()
        return done[0]
    def file_multipart_parts(self):
        """0.6.236: „1. …“ – „n. …“ unter einer Filmrubrik als Teile eines Mehrteilers (catalog.multipart_film_parts), bei jedem Start."""
        try:
            with self.db() as c:
                parts=catalog.multipart_film_parts(c)
                done=catalog.file_multipart_parts(c,parts) if parts else 0
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('multipart_v06236');return None
        if done:
            diagnostics.event('catalog_multipart_filed',works=done,names=sorted({p[1] for p in parts})[:20]);catalog.invalidate_listings()
        return done
    def reseed_clip_films(self):
        """0.6.218, once: kurze Ausschnitte, die als Film-Werk erkannt waren (catalog.reseed_clip_films)."""
        with self.db() as c:
            if catalog.get_state(c,'clip_films_v06218',False):return None
        done=self.batched(catalog.reseed_clip_films,'clip_films_v06218')
        if done is None:return None
        if done[0]:diagnostics.event('catalog_clip_films_reseeded',works=done[0],samples=done[1]);catalog.invalidate_listings()
        with self.db() as c:catalog.set_state(c,'clip_films_v06218',{'works':done[0],'at':time.time()})
        return done[0]
    def reseed_short_name_series(self):
        """0.6.246, einmal nach dem IMDb-Archiv: Kurzname + falsche Laufzeit (catalog.reseed_short_name_series)."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return None
        # 0.6.248 (BEFUND-06247: lief aus early_heals und film_heals gleichzeitig, 9 + 5): nur ein Lauf zur Zeit; der zweite
        # Aufruf sieht danach den Merker. Neuer Merker, weil die Vorlage die 8 DW-Werke in 0.6.247 zurückgeholt hat.
        lock=self.__dict__.setdefault('_short_name_lock',threading.Lock())
        if not lock.acquire(blocking=False):return None
        try:
            with self.db() as c:
                if catalog.get_state(c,'short_name_v06248',False):return None
            done=self.batched(catalog.reseed_short_name_series,'short_name_v06248')
            if done is None:return None
            if done[0]:diagnostics.event('catalog_short_name_reseeded',works=done[0],samples=done[1]);catalog.invalidate_listings()
            with self.db() as c:catalog.set_state(c,'short_name_v06248',{'works':done[0],'at':time.time()})
            return done[0]
        finally:lock.release()
    def batched(self,fn,label):
        """Runs fn(c,after) -> (n, samples, last id) in short transactions until done; (total, samples) or None on stop."""
        after='';total=0;samples=[]
        while not self.stop.is_set():
            try:
                with self.db() as c:n,s,after=fn(c,after)
                total+=n;samples+=s[:20-len(samples)]
                if after is None:return total,samples
                if self.stop.wait(.05):return None
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.busy(label)
                if self.stop.wait(2):return None
        return None
    def drop_foreign_suggestions(self):
        """0.6.352, einmal (Merker foreign_suggestions_v06352): gespeicherte Vorschläge mit einer als fremd bekannten Kennung
        aus den offenen Werken nehmen (catalog.drop_foreign_suggestions). Kennungen und Zuordnungen bleiben unberührt."""
        try:
            with self.db() as c:
                if catalog.get_state(c,'foreign_suggestions_v06352',False):return 0
                n,removed=catalog.drop_foreign_suggestions(c)
                catalog.set_state(c,'foreign_suggestions_v06352',{'works':n,'suggestions':removed,'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('foreign_suggestions');return 0
        if n:diagnostics.event('catalog_foreign_suggestions_dropped',works=n,suggestions=removed)
        return n
    def heal_stranded_pending(self):
        """0.6.348, einmal (Merker stranded_pending_v06348): Werke, die eine Neu-Suche vor 0.6.348 ohne aktives Angebot
        eingereiht hat, kommen zurück nach „prüfen“ (mit Vorschlägen) bzw. „später erneut“. Kennung, Titel, Art bleiben."""
        try:
            with self.db() as c:
                if catalog.get_state(c,'stranded_pending_v06348',False):return 0
                n=catalog.heal_stranded_pending(c)
                catalog.set_state(c,'stranded_pending_v06348',{'works':n,'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('stranded_pending');return 0
        if n:diagnostics.event('catalog_stranded_pending_healed',works=n)
        return n
    def requeue_query_noise(self):
        """0.6.175, once: films/unknown works with a language version, a cut 3sat genre, „| Märchen“ or «…» in the title
        are searched again with the cleaned search title (Mac-Abfrage 29.11.2026, metadata.query_noise_v06175)."""
        try:
            with self.db() as c:
                # 0.6.347 (Air-Diagnose 0.6.337, E2): hier stand „return 0“ – auf jedem Gerät, das den Lauf von 0.6.175 schon
                # hinter sich hatte (alle Bestandsgeräte), lief die ganze Kette danach nie: v06322, Doppeltitel v06323,
                # doppelte Anbieter v06326, v06330, Sendereihe v06331/v06332. Nur frische Datenbanken kamen durch.
                if catalog.get_state(c,'query_noise_v06175',False):return self.requeue_query_noise_v06322()
                ids=catalog.query_noise_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'query_noise_v06175',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('query_noise');return 0
        if ids:diagnostics.event('catalog_query_noise_requeued',works=len(ids))
        return len(ids)+self.requeue_query_noise_v06322()
    def requeue_query_noise_v06322(self):
        """0.6.322, einmal: offene Filme („prüfen“/„später erneut“), deren Suchtitel sich mit 0.6.321/0.6.322 ändert (Jahr hinter
        Sprachvermerk, Fassungsvermerk, „nach dem Roman“, Gattung als Beschreibung, Rubrik vor Doppelpunkt), werden einmal neu
        gesucht. Es wird nichts zugeordnet – die Suche entscheidet nach den üblichen Regeln."""
        try:
            with self.db() as c:
                if catalog.get_state(c,'query_noise_v06322',False):return self.requeue_double_titles()
                ids=catalog.query_noise_works(c,metadata.query_noise_v06322)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'query_noise_v06322',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('query_noise');return 0
        if ids:diagnostics.event('catalog_query_noise_requeued',works=len(ids),rules='v06322')
        return len(ids)+self.requeue_double_titles()
    def requeue_double_titles(self):
        """0.6.323, einmal: offene Filme „A – B“ einmal neu suchen (metadata.film_double_title_candidates: beide Teile derselbe
        Film). Nur Suche; ohne IMDb-Archiv wartet der Lauf (sonst wäre er wirkungslos verbraucht)."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',None):return self.requeue_duplicate_provider()
        try:
            with self.db() as c:
                if catalog.get_state(c,'query_noise_v06323',False):return self.requeue_duplicate_provider()
                ids=catalog.query_noise_works(c,metadata.double_title_shape)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'query_noise_v06323',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('query_noise');return 0
        if ids:diagnostics.event('catalog_query_noise_requeued',works=len(ids),rules='v06323')
        return len(ids)+self.requeue_duplicate_provider()
    def requeue_duplicate_provider(self):
        """0.6.326, einmal: offene Werke, bei denen ein Anbieter die Sendung doppelt führt und ein anderer eindeutig (alle mit
        bestätigter Folge), einmal neu suchen – matching.duplicate_provider_choice entscheidet dann. Nur Suche."""
        try:
            with self.db() as c:
                if catalog.get_state(c,'duplicate_provider_v06326',False):return self.requeue_query_noise_v06330()
                ids=catalog.duplicate_provider_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'duplicate_provider_v06326',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('query_noise');return 0
        if ids:diagnostics.event('catalog_duplicate_provider_requeued',works=len(ids))
        return len(ids)+self.requeue_query_noise_v06330()
    def requeue_query_noise_v06330(self):
        """0.6.330, einmal: offene Filme, deren Suchtitel sich mit 0.6.330 ändert (Gattung + Land + Jahr, „Dokumentarfilm von A, B“,
        „(S2016/E04)“, „Zweiteiliger Thriller“, „Director's Cut“), einmal neu
        suchen. Es wird nichts zugeordnet – die Suche entscheidet nach den üblichen Regeln."""
        try:
            with self.db() as c:
                if catalog.get_state(c,'query_noise_v06330',False):return self.requeue_sender_reihe_films()
                ids=catalog.query_noise_works(c,metadata.query_noise_v06330)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'query_noise_v06330',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('query_noise');return 0
        if ids:diagnostics.event('catalog_query_noise_requeued',works=len(ids),rules='v06330')
        return len(ids)+self.requeue_sender_reihe_films()
    def requeue_sender_reihe_films(self):
        """0.6.331, einmal: offene Filme, deren einziger Einwand gegen die Sendereihe des Senders die Medienart war
        (catalog.sender_reihe_film_works), einmal neu suchen. Es wird nichts zugeordnet – die Suche entscheidet."""
        try:
            with self.db() as c:
                # 0.6.332 (BEFUND-06331 H1): die Regel lässt eine weitere Sendung zu (matching.SENDER_REIHE_OWN_SHOWS) –
                # ein Gerät, das den Lauf von 0.6.331 schon hinter sich hat, sucht deren Werke einmal nach.
                marker='sender_reihe_v06331' if not catalog.get_state(c,'sender_reihe_v06331',False) else 'sender_reihe_v06332'
                if catalog.get_state(c,marker,False):return 0
                ids=catalog.sender_reihe_film_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,marker,{'requeued':len(ids),'at':time.time()})
                if marker=='sender_reihe_v06331':catalog.set_state(c,'sender_reihe_v06332',{'requeued':0,'at':time.time(),'with':'v06331'})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('query_noise');return 0
        if ids:diagnostics.event('catalog_sender_reihe_requeued',works=len(ids))
        return len(ids)
    def requeue_reihen(self):
        """0.6.177, once with the IMDb archive ready: films „Folge – Reihe“ in prüfen/erneut are searched again, now
        also as an episode of the Reihe (catalog.reihe_episode)."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'reihe_episode_v06177',False):return 0
                ids=catalog.reihe_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'reihe_episode_v06177',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('reihe_episode');return 0
        if ids:diagnostics.event('catalog_reihe_requeued',works=len(ids))
        return len(ids)
    def requeue_runtime(self):
        """0.6.181, once with the IMDb archive ready: films „(k/n)“ and 3sat-style „- Spielfilm, Land Jahr“ in
        prüfen/erneut are searched again with catalog.runtime_explained (Mehrteiler-Teil, TV-Fassung)."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'runtime_explained_v06181',False):return 0
                ids=catalog.runtime_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'runtime_explained_v06181',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('runtime_explained');return 0
        if ids:diagnostics.event('catalog_runtime_requeued',works=len(ids))
        return len(ids)
    def requeue_runtime_doc(self):
        """0.6.333, einmal mit bereitem IMDb-Archiv: offene Filme mit einzigem Einwand Laufzeit neu suchen
        (catalog.runtime_doc_works; gekürzte Dokumentarfilme). Nur Neu-Suche, die Regel entscheidet."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                # 0.6.335: die Regel gilt jetzt auch für „unbekannte“ Werke und Langfassungen – ein zweiter Lauf (beide
                # Arten); ein Gerät ohne den ersten Lauf erledigt beides in einem.
                if catalog.get_state(c,'runtime_doc_v06335',False):return 0
                ids=catalog.runtime_doc_works(c,('movie','unknown'))
                ids=requeue_active(c,ids)
                for marker in ('runtime_doc_v06333','runtime_doc_v06335'):
                    if not catalog.get_state(c,marker,False):catalog.set_state(c,marker,{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('runtime_doc');return 0
        if ids:diagnostics.event('catalog_runtime_doc_requeued',works=len(ids))
        return len(ids)
    def requeue_director(self):
        """0.6.340, einmal mit bereitem IMDb-Archiv: offene Werke, deren Angebot die Regie nennt, neu suchen
        (catalog.director_works). Nur Neu-Suche."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'director_v06340',False):return 0
                ids=catalog.director_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'director_v06340',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('director');return 0
        if ids:diagnostics.event('catalog_director_requeued',works=len(ids))
        return len(ids)
    def requeue_short_film(self):
        """0.6.344, einmal: offene Kurzfilme, deren gespeicherter Vorschlag das Folgejahr trägt (catalog.short_film_works),
        neu suchen. Nur Neu-Suche."""
        try:
            with self.db() as c:
                if catalog.get_state(c,'short_film_v06344',False):return 0
                ids=catalog.short_film_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'short_film_v06344',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('short_film');return 0
        if ids:diagnostics.event('catalog_short_film_requeued',works=len(ids))
        return len(ids)
    def requeue_spelling(self):
        """0.6.353, einmal: offene Film-/unbekannte Werke, deren gespeicherter Vorschlag nur anders geschrieben ist
        (catalog.spelling_works), neu suchen. Nur Neu-Suche."""
        try:
            with self.db() as c:
                if catalog.get_state(c,'spelling_v06353',False):return 0
                ids=catalog.spelling_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'spelling_v06353',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('spelling');return 0
        if ids:diagnostics.event('catalog_spelling_requeued',works=len(ids))
        return len(ids)
    def requeue_query_noise_v06375(self):
        """0.6.375, einmal: offene Film-/unbekannte Werke, deren Suchtitel sich mit 0.6.375 ändert (Sprachkürzel „(swe)“,
        „- Romanze, Land Jahr“, „Kurzfilm, Land Jahr“, „- Film von …“, Teilzähler „1/4“), neu suchen. Nur Neu-Suche."""
        try:
            with self.db() as c:
                if catalog.get_state(c,'query_noise_v06375',False):return 0
                ids=catalog.query_noise_works(c,metadata.query_noise_v06375)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'query_noise_v06375',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('query_noise');return 0
        if ids:diagnostics.event('catalog_query_noise_requeued',works=len(ids),rules='v06375')
        return len(ids)
    def requeue_reihe_sendung(self):
        """0.6.377, einmal mit bereitem IMDb-Archiv: offene Filme unter einer Sendung, die etwas anders heißt als die Reihe der
        Filmdatenbank (catalog.reihe_sendung_works: „Tatort Schimanski“, „Komödienstadel“), neu suchen. Nur Neu-Suche."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'reihe_sendung_v06377',False):return 0
                ids=catalog.reihe_sendung_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'reihe_sendung_v06377',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('reihe_sendung');return 0
        if ids:diagnostics.event('catalog_reihe_sendung_requeued',works=len(ids))
        return len(ids)
    def requeue_year_film(self):
        """0.6.378, einmal mit bereitem IMDb-Archiv: offene Filme mit Jahr des Senders und ohne IMDb-Film als Vorschlag
        (catalog.year_film_works: „Zero“, „Black Box“, „Sieben Tage ohne – Die Dienstagsfrauen“) neu suchen. Nur Neu-Suche."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'year_film_v06378',False):return 0
                ids=catalog.year_film_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'year_film_v06378',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('year_film');return 0
        if ids:diagnostics.event('catalog_year_film_requeued',works=len(ids))
        return len(ids)
    def requeue_contradicted_rivals(self):
        """0.6.358, einmal: Werke, die ein widerlegter gespeicherter Rivale festhielt (catalog.contradicted_rival_works),
        neu suchen. Nur Neu-Suche."""
        try:
            with self.db() as c:
                if catalog.get_state(c,'rivals_v06358',False):return 0
                ids=catalog.contradicted_rival_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'rivals_v06358',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('rivals');return 0
        if ids:diagnostics.event('catalog_contradicted_rivals_requeued',works=len(ids))
        return len(ids)
    def requeue_reihe_title(self):
        """0.6.354, einmal mit bereitem IMDb-Archiv: offene Filme „Folge – Reihe“ neu suchen (catalog.reihe_title_works).
        0.6.355: neuer Merker – auch Titel ohne Reihennamen (Sendung als Reihe) und „· NEU ·“ mitten im Titel.
        Nur Neu-Suche."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'reihe_title_v06371',False):return 0
                ids=catalog.reihe_title_works(c)
                ids=requeue_active(c,ids)
                series=catalog.with_active_offer(c,catalog.reihe_title_works(c,series=True))
                catalog.set_state(c,'reihe_title_v06371',{'requeued':len(ids),'series':len(series),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('reihe_title');return 0
        if ids:diagnostics.event('catalog_reihe_title_requeued',works=len(ids))
        proven=Service.prove_reihe_series(self,series) if series else 0   # Tests rufen mit SimpleNamespace als self
        if series:diagnostics.event('catalog_reihe_series_proven',works=len(series),proven=proven)
        return len(ids)
    def prove_reihe_series(self,ids):
        """0.6.371 (BEFUND-06370): offene Serienwerke werden für den Reihen-Beleg NICHT neu gesucht – eine Neu-Suche ohne Netz
        fand die IMDb-Serie des Themas und machte sie zur Vorlage. Hier zählt nur der strenge Beleg aus dem Angebotstitel
        (catalog.reihe_episode); ohne Beleg bleibt das Werk Byte für Byte, wie es ist. Returns Anzahl belegter Werke."""
        proven=0
        for wid in ids:
            if self.stop.is_set():break
            try:
                with self.db() as c:
                    row=c.execute("SELECT * FROM works WHERE id=? AND kind='series' AND state IN ('review','retry')",(wid,)).fetchone()
                    if not row:continue
                    source=catalog.best_source(c,wid)
                    if not source:continue
                    m=json.loads(row['meta'] or '{}')
                    hit=catalog.reihe_episode(m,source,strict=True)
                    if hit and not hit[1].get('reihe_part_numbered') and catalog.reihe_part_twins(c,wid,source.get('title')):hit=None   # 0.6.379: mehrere Teile, ein Folgetitel
                    if not hit:continue
                    recognized=chosen=hit[1]
                    joined=catalog.prefer_database_series(c,recognized,source,verified_ok=True)
                    verified=self.join_episode(source,joined) if joined else None
                    if joined and verified:recognized=chosen=dict(verified,reihe_solo=True)
                    self.store_outcome(c,row,{'source':source},m,recognized,chosen,{'candidates':[],'warnings':[]},'review')
                    proven+=1
                    diagnostics.event('catalog_reihe_episode',title=str(source.get('title') or '')[:90],series=recognized.get('title'),
                                      season=recognized.get('season'),episode=recognized.get('episode'),reference_id=recognized.get('reference_id'),
                                      verified=True,series_kind=True)
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
            except Exception as e:
                diagnostics.error('reihe_series_failed',e,work_id=wid)
        return proven
    def requeue_director_part(self):
        """0.6.344, einmal mit bereitem IMDb-Archiv: offene Filme „Titel - Untertitel …“ mit Regieangabe des Senders neu
        suchen (catalog.director_part_works). Nur Neu-Suche."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'director_part_v06344',False):return 0
                ids=catalog.director_part_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'director_part_v06344',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('director_part');return 0
        if ids:diagnostics.event('catalog_director_part_requeued',works=len(ids))
        return len(ids)
    def requeue_exact_now(self):
        """0.6.346, einmal mit bereitem IMDb-Archiv: offene Filme ohne IMDb-Vorschlag, deren heutiger Suchtitel im Archiv
        einen Film findet (catalog.exact_now_works). Nur Neu-Suche."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'exact_now_v06346',False):return 0
                ids=catalog.exact_now_works(c,imdb_archive.ACTIVE)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'exact_now_v06346',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('exact_now');return 0
        if ids:diagnostics.event('catalog_exact_now_requeued',works=len(ids))
        return len(ids)
    def requeue_runtime_short(self):
        """0.6.183, once with the IMDb archive ready: films with the short part form „Titel (1)“ in prüfen/erneut are
        searched again (catalog.runtime_explained derives the number of parts from the IMDb running time)."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'runtime_short_v06183',False):return 0
                ids=catalog.runtime_short_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'runtime_short_v06183',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('runtime_short');return 0
        if ids:diagnostics.event('catalog_runtime_short_requeued',works=len(ids))
        return len(ids)
    def requeue_reihen_v06184(self):
        """0.6.184, once with the IMDb archive ready: open films in the new Reihe spellings or with „(k/n)“ are searched
        again (catalog.reihe_pairs, catalog.miniseries_part)."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'reihen_v06184',False):return 0
                ids=catalog.reihe_v06184_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'reihen_v06184',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('reihen_v06184');return 0
        if ids:diagnostics.event('catalog_reihen_v06184_requeued',works=len(ids))
        return len(ids)
    def requeue_reihen_v06198(self):
        """0.6.198, once with the IMDb archive ready: open films with a Reihe pair searched again (catalog.reihe_v06198_works)."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'reihen_v06198',False):return 0
                ids=catalog.reihe_v06198_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'reihen_v06198',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('reihen_v06198');return 0
        if ids:diagnostics.event('catalog_reihen_v06198_requeued',works=len(ids))
        return len(ids)
    def requeue_placeholder_v06202(self):
        """0.6.202, once with the IMDb archive ready: works confirmed only through an „Episode #s.e“ placeholder of a long ended
        IMDb series are searched again (catalog.placeholder_v06202_works; Backstage)."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'placeholder_v06203',False):return 0
                ids=catalog.placeholder_v06202_works(c)
                # 0.6.203 (BEFUND-06202 Weg 0.6.183 → 0.6.202: mit der alten IMDb-Kennung neu gesucht, kam die Platzhalterfolge über
                # die Folgenliste zurück): die Werke beginnen von den Senderdaten, die Vorlage der Platzhalter-Reihe geht
                ids=catalog.reseed_placeholder_works(c,ids)
                catalog.set_state(c,'placeholder_v06203',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('placeholder_v06203');return 0
        if ids:diagnostics.event('catalog_placeholder_v06202_requeued',works=len(ids))
        return len(ids)
    def requeue_miniseries_v06190(self):
        """0.6.190 (Diagnose Air 0.6.189, E1), once with the IMDb archive ready: films the miniseries rule matched under the
        English IMDb title and without runtime/age check are searched again (catalog.miniseries_part)."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'miniseries_v06190',False):return 0
                ids=catalog.miniseries_v06190_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'miniseries_v06190',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('miniseries_v06190');return 0
        if ids:diagnostics.event('catalog_miniseries_v06190_requeued',works=len(ids))
        return len(ids)
    def heal_topic_majority(self):
        """0.6.198, once with the IMDb archive ready: unverified series works of a weaker identity join the leading identity
        of their Sendung (same topic and name; catalog.topic_majority_moves) – written directly, in small batches."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        with self.db() as c:
            if catalog.get_state(c,'topic_majority_v06198',False):return 0
        return self._topic_majority_pass('v06198')
    def _release_foreign(self,moves,label):
        """0.6.223: schreibt catalog.release_foreign_identity in Stücken; None bei Abbruch. 0.6.224 (BEFUND-06223 L1): Namen als
        Liste [Sendung, Kennung, Werke] – Schlüssel mit „TMDB“/„TVDB“ schwärzt die Diagnose."""
        freed=0
        for start in range(0,len(moves),300):
            with self.db() as c:freed+=catalog.release_foreign_identity(c,moves[start:start+300])
            if self.stop.is_set():return None
        if freed:
            counts={}
            for _,fmt,_,ident in moves:counts[(fmt,ident)]=counts.get((fmt,ident),0)+1
            diagnostics.event('catalog_foreign_identity_released',works=freed,run=label,
                              names=[[f,i,n] for (f,i),n in sorted(counts.items(),key=lambda x:-x[1])[:30]])
            catalog.invalidate_listings()
        return freed
    def _topic_majority_pass(self,label):
        self._topic_pass_complete=False
        # 0.6.243 (Laufzeit je Schritt, Koordinator 1.12.: Kachel-Lauf 46–50 s, die Regeln nur ~16 s): Dauer jedes Abschnitts
        phase={};mark=[time.monotonic()]
        def lap(name):
            now=time.monotonic();phase[name]=round(phase.get(name,0)+now-mark[0],1);mark[0]=now
        try:
            with self.db() as c:
                moves=catalog.topic_majority_moves(c)
            lap('majority_read')
            done=0
            for start in range(0,len(moves),300):
                with self.db() as c:done+=catalog.apply_topic_majority(c,moves[start:start+300])
                if self.stop.is_set():return done
            lap('majority_write')
            # 0.6.223 (BEFUND-06222 R1/R2/Helix): fremde Kennungen lösen – familienfremde Werke unter einer Datenbank-Kennung und
            # Gäste mit lange beendeter IMDb-Reihe werden Beitrag ihrer gleichnamigen Sendung
            with self.db() as c:foreign=catalog.foreign_identity_moves(c)
            if self._release_foreign(foreign,label) is None:return done
            lap('foreign')
            # 0.6.216 (Brokenwood): verwaiste Gäste zuerst zurück zu ihrer Kennung; die Läufe unten setzen sie neu zu
            # 0.6.232 (BEFUND-06231 Z1): zuerst direkt zu den umgezogenen Gastgebern (gleicher Titel, gleiches Thema, eine Kachel)
            with self.db() as c:
                rehomed,orphans=catalog.rehome_orphans(c,catalog.orphan_guests(c))
                released=catalog.release_guests(c,orphans)
            if rehomed:diagnostics.event('catalog_orphan_guests_rehomed',works=rehomed,run=label)
            if released:diagnostics.event('catalog_orphan_guests_released',works=released,run=label)
            lap('orphans')
            # 0.6.202: danach bestätigte Folgen weichender Kennungen in die Kachel der führenden (Kennung bleibt)
            with self.db() as c:tiles=catalog.topic_tile_moves(c)
            lap('topic_tiles_read')
            tiled=0
            for start in range(0,len(tiles),300):
                with self.db() as c:tiled+=catalog.apply_topic_tiles(c,tiles[start:start+300])
                if self.stop.is_set():return done
            lap('topic_tiles_write')
            # 0.6.204 (BEFUND-06203, Brokenwood): danach eine Kachel je Datenbank-Serienkennung
            with self.db() as c:same=catalog.identity_tile_moves(c)
            for start in range(0,len(same),300):
                with self.db() as c:tiled+=catalog.apply_topic_tiles(c,same[start:start+300])
                if self.stop.is_set():return done
            # 0.6.208 edition, 0.6.222 tiny, 0.6.226 ended/wikidata, 0.6.228 generic: Kachel-Regeln auf Sendungsebene.
            # 0.6.228 (BEFUND-06227: jede Regel las den Bestand einzeln, 7–11 s je Regel): eine gemeinsame Lesung der Serienkacheln,
            # neu gelesen nur, nachdem eine Regel etwas umgehängt hat; Dauer je Regel im Ereignis catalog_tile_rules_seconds
            lap('identity')
            more=[];fresh=None;seconds={}
            for rule in (catalog.edition_tile_moves,catalog.small_db_tile_moves,catalog.ended_db_tile_moves,
                         catalog.wikidata_tile_moves,catalog.generic_topic_tile_moves,catalog.sender_db_tile_moves,
                         catalog.db_pair_tile_moves,catalog.tiny_beside_tile_moves):
                started=time.monotonic()
                with self.db() as c:
                    if fresh is None:fresh=catalog._series_tiles(c)
                    found=rule(c,fresh)
                    # 0.6.233 (BEFUND-06232 L1): wenige Züge in die gemeinsame Lesung eintragen statt alles neu zu lesen; bei sehr
                    # vielen (erster Lauf nach einem Update) ist die neue Lesung schneller
                    if len(found)>catalog.PATCH_TILES_MAX:fresh=None
                    elif found:catalog.patch_tiles(c,fresh,found)
                for start in range(0,len(found),300):
                    with self.db() as c:tiled+=catalog.apply_topic_tiles(c,found[start:start+300])
                    if self.stop.is_set():return done
                more+=found
                seconds[rule.__name__.replace('_tile_moves','')]=round(time.monotonic()-started,1)
            diagnostics.event('catalog_tile_rules_seconds',run=label,seconds=seconds,moves=len(more))
            lap('rules')
            tiles=tiles+same+more
            # 0.6.224 (BEFUND-06223 H1): Gäste mit lange beendeter IMDb-Reihe erst NACH den Kachel-Läufen, die sie zu Gästen machen
            with self.db() as c:stale=catalog.stale_guest_identity_moves(c)
            if self._release_foreign(stale,label) is None:return done
            lap('stale')
            diagnostics.event('catalog_tile_pass_seconds',run=label,seconds=phase,total=round(sum(phase.values()),1),
                              majority=len(moves),foreign=len(foreign),tiles=len(tiles),same=len(same),rules=len(more))
            if tiled:
                tnames={}
                with self.db() as c:
                    for (t,) in c.execute('SELECT title FROM works WHERE id IN (%s)'%','.join('?'*min(len(tiles),500)),[w for w,_ in tiles[:500]]):
                        tnames[t]=tnames.get(t,0)+1
                diagnostics.event('catalog_topic_tiles_joined',works=tiled,run=label,names=dict(sorted(tnames.items(),key=lambda x:-x[1])[:30]))
                catalog.invalidate_listings()
            names={}
            for _,m,_ in moves:names[m.get('title')]=names.get(m.get('title'),0)+1
            if label=='v06198':
                with self.db() as c:catalog.set_state(c,'topic_majority_v06198',{'moved':done,'planned':len(moves),'at':time.time()})
            self._topic_pass_complete=True
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('topic_majority_'+label);return 0
        if done:
            diagnostics.event('catalog_topic_majority_joined',works=done,run=label,names=dict(sorted(names.items(),key=lambda x:-x[1])[:30]))
            catalog.invalidate_listings()
        return done
    def requeue_sender_majority(self):
        """0.6.197, once with the IMDb archive ready: series works under an IMDb series without episodes next to the sender
        series of the same name and topic (Henke’s Corner) – searched again (catalog.prefer_sender_series)."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'sender_majority_v06197',False):return 0
                ids=catalog.sender_majority_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'sender_majority_v06197',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('sender_majority_v06197');return 0
        if ids:diagnostics.event('catalog_sender_majority_requeued',works=len(ids))
        return len(ids)
    def requeue_multipart_unknown(self):
        """0.6.193/0.6.194, once with the IMDb archive ready: open works of unknown kind with a part number (k/n) – searched again
        (0.6.194: now as miniseries part, catalog.unknown_multipart; the 0.6.193 run had no rule for them)."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        try:
            with self.db() as c:
                if catalog.get_state(c,'multipart_unknown_v06194',False):return 0
                ids=catalog.multipart_unknown_v06193_works(c)
                ids=requeue_active(c,ids)
                catalog.set_state(c,'multipart_unknown_v06194',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('multipart_unknown_v06194');return 0
        if ids:diagnostics.event('catalog_multipart_unknown_requeued',works=len(ids))
        return len(ids)
    def requeue_sender_series(self):
        """0.6.183, once: series works under a sender-only identity next to a database series of the same name and topic
        (Usedom-Krimi „Engelmacher (3)“) are searched again and join it (catalog.prefer_database_series)."""
        try:
            with self.db() as c:
                # 0.6.190/0.6.192: noch einmal (die Vorlage ging in 0.6.183 an prefer_database_series vorbei), nur ungeprüfte
                if catalog.get_state(c,'sender_series_v06192',False):return 0
                ids=catalog.sender_series_works(c)
                c.executemany("UPDATE works SET state='pending',attempts=0,next_try=0 WHERE id=?",[(w,) for w in ids])
                catalog.set_state(c,'sender_series_v06192',{'requeued':len(ids),'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('sender_series');return 0
        if ids:diagnostics.event('catalog_sender_series_requeued',works=len(ids))
        return len(ids)
    def early_heals(self):
        """0.6.86: once-heals that change series identities, before any worker claims a work."""
        try:
            self.heal_stranded_pending();self.drop_foreign_suggestions();self.requeue_query_noise();self.requeue_reihen();self.requeue_runtime();self.requeue_runtime_short();self.requeue_runtime_doc();self.requeue_director();self.requeue_short_film();self.requeue_director_part();self.requeue_exact_now();self.requeue_spelling();self.requeue_reihe_title();self.requeue_contradicted_rivals();self.requeue_query_noise_v06375();self.requeue_reihe_sendung();self.requeue_year_film();self.requeue_reihen_v06184();self.requeue_miniseries_v06190();self.requeue_multipart_unknown();self.requeue_sender_majority();self.requeue_placeholder_v06202();self.heal_topic_majority();self.requeue_reihen_v06198();self.requeue_sender_series();self.reseed_non_films();self.reseed_numbered_episodes();self.reseed_pipe_episodes();self.file_multipart_parts();self.reseed_clip_films();self.reseed_short_name_series();self.reseed_portal();self.undo_clip_sendung();self.reset_generic_identities();self.heal_sendung_suggestions();self.heal_series_names();self.reopen_full_programmes()
        finally:
            gate=getattr(self,'heals_done',None)
            if gate is not None and not gate.is_set():
                gate.set();diagnostics.event('catalog_heals_ready',seconds=round(time.monotonic()-getattr(self,'heals_started',time.monotonic()),1))
    def reopen_full_programmes(self):
        """0.6.116, once (before the workers): catalog.reopen_full_programmes – whole programmes out of „Extra zu …“/clip."""
        for attempt in range(30):
            try:
                with self.db() as c:
                    # 0.6.117: once more for „Trailer Park“ (55 min) and similar long titles beginning with „Trailer“
                    if catalog.get_state(c,'full_programmes_v06117',False):return None
                    n,samples=catalog.reopen_full_programmes(c)
                    spelled=catalog.restore_sendung_spelling(c)
                    catalog.set_state(c,'full_programmes_v06116',{'reopened':n,'at':time.time()})
                    catalog.set_state(c,'full_programmes_v06117',{'reopened':n,'spelling':spelled,'at':time.time()})
                break
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(2):return None
        else:return None
        diagnostics.event('catalog_full_programmes_reopened',works=n,samples=samples,sendung_spelling=dict(list(spelled.items())[:20]))
        if n or spelled:catalog.invalidate_listings()
        return n
    def heal_series_names(self):
        """Once each (before the workers): kids spin-offs under the main Reihe (0.6.106), broadcaster spelling of series
        names (0.6.109; the 0.6.106 spelling rule never ran on a released version and is replaced)."""
        spelled=moved=restored=0;names={};spin={};pairs=[];back=[]
        for attempt in range(30):
            try:
                with self.db() as c:
                    if not catalog.get_state(c,'series_spelling_v06109',False):
                        restored,back=catalog.restore_unstyled_series_titles(c)
                        spelled,names,pairs=catalog.heal_series_spelling(c)
                        catalog.set_state(c,'series_spelling_v06109',{'spelled':spelled,'pairs':pairs,'restored':restored,'restored_pairs':back,'at':time.time()})
                    if not catalog.get_state(c,'series_names_v06106',False):
                        moved,spin=catalog.heal_kids_spinoffs(c)
                        catalog.set_state(c,'series_names_v06106',{'moved':moved,'at':time.time()})
                break
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(2):return
        else:return
        if restored:
            diagnostics.event('catalog_series_titles_restored',works=restored,names=len(back),pairs=[list(p[1:]) for p in back[:30]])
        if spelled or moved or restored:
            diagnostics.event('catalog_series_names_healed',spelled=spelled,moved=moved,names_changed=len(pairs),
                              names=dict(sorted(names.items(),key=lambda x:-x[1])[:20]),spin_offs=dict(list(spin.items())[:30]))
            catalog.invalidate_listings();catalog.kids_signal_invalidate()
    def heal_sendung_suggestions(self):
        """0.6.97, once (before the workers): undo 0.6.88 filings the Mac check found wrong (catalog.heal_sendung_suggestions)."""
        with self.db() as c:
            if catalog.get_state(c,'sendung_suggestion_fix_v0697',False):return
        after='';done=0;shows={}
        while not self.stop.is_set():
            try:
                with self.db() as c:n,s,after=catalog.heal_sendung_suggestions(c,after)
                done+=n
                for k,v in s.items():shows[k]=shows.get(k,0)+v
                if after is None:break
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(2):return
        if self.stop.is_set():return
        if done:diagnostics.event('catalog_sendung_suggestions_undone',works=done,shows=dict(sorted(shows.items(),key=lambda x:-x[1])[:20]));catalog.invalidate_listings()
        with self.db() as c:catalog.set_state(c,'sendung_suggestion_fix_v0697',{'works':done,'shows':shows,'at':time.time()})
    def film_heals(self):
        """0.6.97/0.6.108, once: films with 3sat's title suffix are searched again, films „prüfen“ whose suggestions the
        year rule accepts are matched, clips the year rule took for films (0.6.97) are undone.

        0.6.108 (Mac-Prüfung 0.6.97 B3/B4: 730 films requeued, none recognised): 0.6.97 only moved next_try, but the
        worker never picks state 'review'. Now they become first passes (pending, attempts 0) with the oldest
        next_try, so each film turn of the worker takes them before the ~5,000 other new works."""
        self.requeue_reihen()   # 0.6.177: wartet hier auf das IMDb-Archiv wie die Filmregeln
        self.heal_stranded_pending();self.drop_foreign_suggestions();self.requeue_runtime();self.requeue_runtime_short();self.requeue_runtime_doc();self.requeue_director();self.requeue_short_film();self.requeue_director_part();self.requeue_exact_now();self.requeue_spelling();self.requeue_reihe_title();self.requeue_contradicted_rivals();self.requeue_query_noise_v06375();self.requeue_reihe_sendung();self.requeue_year_film();self.requeue_reihen_v06184();self.requeue_miniseries_v06190();self.requeue_multipart_unknown();self.requeue_sender_majority();self.requeue_placeholder_v06202();self.heal_topic_majority();self.requeue_reihen_v06198();self.reseed_short_name_series()  # 0.6.181, 0.6.183, 0.6.184, 0.6.190, 0.6.193, 0.6.246
        with self.db() as c:
            # Diagnose Air 23.11.2026: once more with the title year in matching (catalog.match_meta)
            # 0.6.124 (Diagnose Air 0.6.120): once more with title parts (metadata.film_part_candidates) and the new
            # cache key – the 0.6.119/0.6.120 pass got the old search results from the 24-h cache.
            # 0.6.128: once more with sequel spellings (Der Pate II) and the year+runtime tie-break (Terrified)
            # 0.6.132: once more with the possessive-free title part and the part similarity (Wallander, Air 0.6.131)
            # 0.6.135: once more – film series index (Wallander 01) and two years apart with exact title (More than Honey)
            if catalog.get_state(c,'film_rules_v06138',False):return
            ids=[];undone=[]
            if catalog.get_state(c,'film_rules_v06135',False):
                # 0.6.136: copies that ran 0.6.135 – the two-year matches the narrowed rule rejects go back, once
                if not catalog.get_state(c,'year_two_v06136',False):
                    back=catalog.undo_year_two(c)
                    catalog.set_state(c,'year_two_v06136',{'works':len(back),'at':time.time()})
                    if back:diagnostics.event('catalog_year_two_undone',works=len(back),titles=[t for _,t in back[:20]])
                # 0.6.138 (Mac-Prüfung 0.6.136, More than Honey): only the stored suggestions once more, now with the
                # IMDb runtime – no new search. Needs the archive; until it is ready the format pass asks again.
                import imdb_archive
                if not getattr(imdb_archive.ACTIVE,'updated',0):return
            else:
                ids=catalog.film_suffix_works(c)
                ids=requeue_active(c,ids)
                undone=catalog.undo_short_year_close(c)
        after='';matched=0
        while not self.stop.is_set():
            try:
                with self.db() as c:n,after=catalog.rematch_movie_suggestions(c,after)
                matched+=n
                if after is None:break
                if self.stop.wait(.05):return
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(2):return
        if self.stop.is_set():return
        diagnostics.event('catalog_film_rules_applied',suffix_requeued=len(ids),year_matched=matched,
                          clips_undone=len(undone),clips=[t for _,t in undone[:20]],version='0.6.138')
        if matched or undone:catalog.invalidate_listings()
        state={'suffix_requeued':len(ids),'year_matched':matched,'clips_undone':len(undone),'at':time.time()}
        with self.db() as c:
            catalog.set_state(c,'film_rules_v0697',state);catalog.set_state(c,'film_rules_v06108',state)
            catalog.set_state(c,'film_rules_suffix_year',state);catalog.set_state(c,'film_rules_parts_v06124',state);catalog.set_state(c,'film_rules_v06128',state);catalog.set_state(c,'film_rules_v06132',state);catalog.set_state(c,'film_rules_v06135',state);catalog.set_state(c,'year_two_v06136',state);catalog.set_state(c,'film_rules_v06138',state)
    def supervise(self,fn):
        while not self.stop.is_set():
            try:
                fn()
                return
            except Exception as e:diagnostics.error('background_worker_failed',e,worker=fn.__name__)
            if self.stop.wait(5):return
    def merge_movie_twins(self,reason):
        """0.6.213: doppelte Film-Werke (catalog.merge_movie_twins) – nach dem Start und nach jedem Import."""
        started=time.monotonic()
        try:
            with self.db() as c:n,samples=catalog.merge_movie_twins(c)
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('movie_twins');return None
        diagnostics.event('movie_twins_merged',merged=n,samples=samples,reason=reason,seconds=round(time.monotonic()-started,2))
        return n
    def movie_dedup_loop(self):
        """Reconcile historical confirmed movie duplicates in small persisted batches."""
        if self.stop.wait(20):return     # nach den Start-Heilungen, nicht gleichzeitig mit ihnen
        self.merge_movie_twins('start')
        scanned=0;merged=0
        while not self.stop.is_set():
            with self.db() as c:
                n,changed=catalog.deduplicate_movie_batch(c,limit=120)
            scanned+=n;merged+=changed
            if changed:diagnostics.event('movie_duplicates_merged',merged=changed,session_merged=merged,scanned=scanned)
            if n==0:
                diagnostics.event('movie_dedup_complete',scanned=scanned,merged=merged)
                return
            if self.stop.wait(.35):return

    def film_hint_loop(self):
        """Classify existing unknown works in small resumable batches without API requests."""
        processed=0
        while not self.stop.is_set():
            with self.db() as c:n=catalog.backfill_film_hints(c,limit=400)
            processed+=n
            if not n:
                diagnostics.event('film_hint_backfill_complete',scanned=processed)
                return
            if self.stop.wait(.04):return
    def status(self,**state):
        changed=state.get('phase')!=self.current.get('phase')
        self.current={**state,'updated_at':time.time()}
        if changed or time.monotonic()-self.last_log>15:
            diagnostics.event('catalog_progress',**self.current);self.last_log=time.monotonic()
        # 0.6.118 (Sprungtest 0.6.85→0.6.117: feed_download_failed „database is locked“): the progress record is only a
        # display; a busy database skips it instead of aborting the download.
        try:
            with self.db() as c:catalog.set_state(c,'sync',self.current)
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('sync_status')
    def busy(self,label):
        self.sqlite_busy_count+=1;self.sqlite_busy_by_label[label]=self.sqlite_busy_by_label.get(label,0)+1
    def write_retry(self,label,fn,tries=20,wait=3):
        """0.6.118: one write transaction ``fn(c)``, retried while the database is busy (start heals, large imports)."""
        for attempt in range(tries):
            try:
                with self.db() as c:return fn(c)
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e) or attempt==tries-1:raise
                self.busy(label)
                if self.stop.wait(wait):raise InterruptedError('Beendet')
    def import_snapshot(self,path,started,cancelled):
        """Stream a full official snapshot, but only reprocess changed/new rows."""
        import_started=time.monotonic()
        count=0;batch=[];changes={'added':0,'changed':0,'unchanged':0,'reactivated':0}
        self.write_retry('sync_begin',catalog.begin_snapshot)
        def ingest(batch):
            # a rolled-back batch must not count twice
            before=dict(changes)
            def run(c):
                changes.clear();changes.update(before)
                catalog.ingest_incremental(c,batch,started,changes)
            self.write_retry('sync_ingest',run)
        for row in filmlist.read_rows(path):
            batch.append(row)
            if len(batch)>=500:
                if cancelled():raise InterruptedError('Import pausiert')
                ingest(batch)
                count+=len(batch);batch=[]
                self.status(phase='importing',processed=count)
        if cancelled():raise InterruptedError('Import pausiert')
        ingest(batch);count+=len(batch)
        if count<1:raise ValueError('Leere Filmliste; bisherige Verfügbarkeit bleibt erhalten')
        def finish(c):
            done=catalog.finish_snapshot(c,started,dict(changes))
            catalog.set_state(c,'last_complete',time.time())
            return done
        changes=self.write_retry('sync_finish',finish)
        self.merge_movie_twins('import')
        catalog.invalidate_listings()
        self.format_wake.set();self.subscription_wake.set()
        diagnostics.event('catalog_snapshot_diff',**changes,processed=count,import_seconds=round(time.monotonic()-import_started,2))
        for hook in list(AFTER_IMPORT):   # 0.6.181: z. B. Senderstatistik neu zählen (Diagnose Pro 29.11. mittags, S1)
            try:hook()
            except Exception as e:diagnostics.error('catalog_after_import_failed',e)
        self.status(phase='complete',processed=count,changes=changes);return count
    FEED_NET_BACKOFF=(600,1800,3600)
    def feed_retry_delay(self,error):
        """0.6.143 (M1-Air-Diagnose 26.11.2026: ohne Netz alle ~5–10 min ein neuer Zyklus mit 3 Versuchen): bei
        Netzfehlern wachsende Wartezeit 10 → 30 → 60 min (ein Klick auf „Jetzt starten“ geht immer sofort), sonst 5 min."""
        if not filmlist.network_error(error):
            self.feed_net_failures=0;return 300
        self.feed_net_failures=getattr(self,'feed_net_failures',0)+1
        return self.FEED_NET_BACKOFF[min(self.feed_net_failures,len(self.FEED_NET_BACKOFF))-1]
    def sync_loop(self):
        retry_after=0
        while not self.stop.wait(2):
            config=self.settings();requested=self.wake.is_set()
            # 0.5.55: paused under Verwaltung → Aufgaben. An explicit start ("Jetzt starten") lifts the pause.
            if task_control.paused('filmlist'):
                task_control.note('filmlist','Pausiert');continue
            if not config.get('auto_catalog',True) and not requested:continue
            # 0.6.118 (Sprungtest 0.6.85→0.6.117: 4× „database is locked“ right after the start heals): the import
            # waits for the once-heals like the workers do.
            if self.wait_for_heals():continue
            try:
                with self.db() as c:
                    last=catalog.get_state(c,'last_complete',0)
                    try:has_subscriptions=bool(c.execute('SELECT 1 FROM subscriptions WHERE enabled=1 LIMIT 1').fetchone())
                    except sqlite3.OperationalError as e:
                        if sqlite_busy(e):raise
                        has_subscriptions=False
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.busy('sync_state');continue
            # Active subscriptions need fresh offers; hourly-ish feed import is
            # still bounded, cancellable and uses the incremental diff.
            interval=2*3600 if has_subscriptions else 12*3600
            if not requested and (time.time()-last<interval or time.time()<retry_after):continue
            self.wake.clear();self.restart.clear();started=time.time()
            def cancelled():return self.stop.is_set() or self.restart.is_set() or task_control.paused('filmlist') or (not requested and not self.settings().get('auto_catalog',True))
            try:
                path=filmlist.download(self.root,self.status,cancelled);self.feed_net_failures=0
                self.import_snapshot(path,started,cancelled)
            except InterruptedError:self.status(phase='paused')
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                # still busy after a minute of retries: try again soon, not after 5 min, and say so as a warning
                self.busy('sync');diagnostics.event('catalog_sync_busy',level='WARNING',error=core.safe_error(e))
                self.status(phase='waiting',error='Datenbank belegt, neuer Versuch in 1 min');retry_after=time.time()+60
            except Exception as e:
                delay=self.feed_retry_delay(e)
                diagnostics.error('catalog_sync_failed',e,retry_seconds=delay)
                self.status(phase='error',error=core.safe_error(e),retry_at=time.time()+delay);retry_after=time.time()+delay
    FILM_REVIEW_LOG=300
    def log_film_review(self,meta,source,judged,candidates):
        """0.6.132 (Diagnose Air 0.6.131: „More than Honey“, Wallander „prüfen“ mit Kandidat, Grund nicht im Export): for
        3sat-style film titles the candidates and why each one was not taken (at most FILM_REVIEW_LOG per run)."""
        if getattr(self,'film_review_logged',0)>=self.FILM_REVIEW_LOG:return
        if not metadata.film_suffix_year(meta.get('title')) and not metadata.film_suffix_year((source or {}).get('title')):return
        import matching
        self.film_review_logged=getattr(self,'film_review_logged',0)+1
        diagnostics.event('film_review_candidates',title=str(meta.get('title') or '')[:120],year=judged.get('year'),
            duration=(source or {}).get('duration'),candidates=[{'provider':c.get('provider'),'title':str(c.get('title') or '')[:80],
            'kind':c.get('kind'),'year':c.get('year'),'similarity':round(float(c.get('similarity') or 0),3),
            'runtime_agrees':bool(c.get('runtime_agrees')),'runtime_mismatch':bool(c.get('runtime_mismatch')),
            'title_part':c.get('title_part'),'issues':matching.issues(judged,c)[:4],'verified':matching.verified(judged,c)}
            for c in candidates[:5]])
    def metadata_state(self,**state):
        self.metadata_status={**state,'checked_session':self.checked,'updated_at':time.time()}
        # 0.6.44: the live status stays complete for the UI; the protocol keeps waiting/error states, results
        # other than "identified"/"matched"/"review" and samples of those (was: two events per work; 4,600 "review"
        # results for titles like "Sport-Clip" in 40 minutes).
        phase=state.get('phase');outcome=state.get('outcome')
        if phase=='checking':return
        if phase=='result' and outcome in ('identified','matched','auto_matched') and self.checked%100:return
        if phase=='result' and outcome=='review' and self.checked%10:return
        diagnostics.event('metadata_status',**self.metadata_status)
    def subscription_loop(self):
        """Create queued download jobs from user-approved subscriptions."""
        import subscriptions
        while not self.stop.is_set():
            if not task_control.wait_if_paused('subscriptions',self.stop):return
            busy=False
            try:
                with self.db() as c:
                    c.execute('BEGIN IMMEDIATE')
                    result=subscriptions.run_due(c,self.settings()['download_dir'])
                for row in result:
                    if row['queued']:
                        diagnostics.event('subscription_jobs_queued',id=row['id'],
                                          queued=row['queued'],title=row['title'])
            except Exception as e:
                # 0.6.56: right after the start the index build holds the database; the next try is 60 s later.
                busy=sqlite_busy(e)
                if busy:self.sqlite_busy_count+=1;diagnostics.event('subscription_scheduler_busy')
                else:diagnostics.error('subscription_scheduler_failed',e)
            # 0.6.94: angefangene Serien (zu Ende gesehene Folge) automatisch offline nachladen;
            # ist die Datenbank gerade gesperrt (Indexaufbau nach dem Start), erst im nächsten Durchlauf.
            try:
                if busy:raise _Skip()
                import series_autoload
                with self.db() as c:result=series_autoload.run(self.root,c,self.settings())
                if result.get('started') or result.get('queued'):
                    diagnostics.event('series_autoload_run',started=result.get('started',0),queued=result.get('queued',0))
            except _Skip:pass
            except Exception as e:
                if sqlite_busy(e):self.sqlite_busy_count+=1;diagnostics.event('series_autoload_busy')
                else:diagnostics.error('series_autoload_failed',e)
            self.subscription_wake.wait(60);self.subscription_wake.clear()

    def lease_work(self,queue='identity'):
        """Claim atomically, but never hold a writer lock during catalogue selection.

        Read the candidate before BEGIN IMMEDIATE; verify it is still eligible
        when the short write lock is held. Under eight workers a lost race just
        picks a different candidate. Busy databases yield instead of killing a
        worker or permanently losing its progress.
        """
        for attempt in range(12):
            now=time.time()
            try:
                with self.db() as c:
                    row=self.pick_episode(c) if queue=='episode' else self.pick(c)
                    if row is None:return None
                    c.execute('BEGIN IMMEDIATE')
                    active=c.execute('SELECT state,next_try FROM works WHERE id=?',(row['id'],)).fetchone()
                    episode=c.execute('SELECT next_try FROM episode_queue WHERE work_id=?',(row['id'],)).fetchone()
                    leased=c.execute('SELECT expires FROM metadata_leases WHERE work_id=?',(row['id'],)).fetchone()
                    if (not active or active['state']!=row['state'] or active['state'] in ('manual','matched','format')
                            or (episode is None if queue=='episode' else episode is not None)
                            or (episode['next_try']>now if queue=='episode' and episode else active['next_try']>now)
                            or leased and leased['expires']>now):
                        continue
                    if now>=self.lease_gc_at:
                        c.execute('DELETE FROM metadata_leases WHERE expires<=?',(now,))
                        self.lease_gc_at=now+60
                    owner=secrets.token_hex(12)
                    added=c.execute("""INSERT INTO metadata_leases(work_id,owner,expires)
                        VALUES(?,?,?) ON CONFLICT(work_id) DO UPDATE SET
                          owner=excluded.owner,expires=excluded.expires
                        WHERE metadata_leases.expires<=?""",
                        (row['id'],owner,now+1800,now)).rowcount
                    if added:return (row['id'],owner)
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(min(.75,.04*(attempt+1))):return None
        # 0.6.114 (Mac-Prüfung 0.6.113 E5: „waiting“ with 49 selectable works): work exists, but every claim lost
        # a race or met a busy database – that is no idle queue.
        return LEASE_BUSY

    # 0.6.63 (Code-Review Schritt 1, Befunde A1/A2/B1): one write unit for the episode path.
    def write(self,fn,label='write',attempts=4):
        """Run ``fn`` (one unit of work with its own ``with self.db()`` blocks) and return its result.

        "database is locked" rolls the unit back; it is repeated with a short, growing pause (0.1, 0.2, 0.3 s)
        and counted once per lock in ``sqlite_busy_count``/``sqlite_busy_by_label``. Session counters and
        protocol events registered with ``after_commit`` run only once the unit has finished, so a rolled-back
        attempt leaves no trace (diagnosis 20.11.2026: 164,984 "Beiträge" counted for a few hundred real ones).
        Show locks taken with ``show_lock`` are released when the unit ends.
        """
        local=self._write_local()
        if local.effects is not None:return fn()          # nested: the outer unit decides
        try:
            for attempt in range(attempts):
                local.effects=[];local.locks=[]
                try:result=fn()
                except sqlite3.OperationalError as exc:
                    if not sqlite_busy(exc) or attempt==attempts-1:raise
                    with self.worker_lock:
                        self.sqlite_busy_count+=1
                        self.sqlite_busy_by_label[label]=self.sqlite_busy_by_label.get(label,0)+1
                    self.release_show_locks()
                    if self.stop.wait(.1*(attempt+1)):raise
                    continue
                effects=local.effects
                local.effects=None
                self.release_show_locks()
                for effect in effects:effect()
                return result
        finally:
            local.effects=None
            self.release_show_locks()

    def _write_local(self):
        local=self.__dict__.get('_write_state')
        if local is None:
            with self.worker_lock:
                local=self.__dict__.setdefault('_write_state',threading.local())
        if not hasattr(local,'effects'):local.effects=None;local.locks=[]
        return local

    def after_commit(self,effect):
        """Run ``effect`` after the current write unit succeeded (at once outside a unit)."""
        local=self._write_local()
        if local.effects is None:effect()
        else:local.effects.append(effect)

    def show_lock(self,show_key):
        """Non-blocking lock of one Sendung for this write unit (A2). False: another worker files it now."""
        local=self._write_local()
        if local.effects is None:return True               # outside a write unit nothing would release it
        with self.worker_lock:
            locks=self.__dict__.setdefault('_show_locks',{})
            lock=locks.setdefault(show_key,threading.Lock())
        if not lock.acquire(blocking=False):
            with self.worker_lock:self.episode_show_skipped=getattr(self,'episode_show_skipped',0)+1
            return False
        local.locks.append((show_key,lock))
        return True

    def release_show_locks(self):
        local=self._write_local()
        held,local.locks=local.locks,[]
        for show_key,lock in held:
            try:lock.release()
            except RuntimeError:pass
            with self.worker_lock:
                locks=self.__dict__.get('_show_locks',{})
                if locks.get(show_key) is lock and not lock.locked():locks.pop(show_key,None)

    def metadata_once(self,queue='identity'):
        if not self.settings().get('auto_metadata',True):return False
        claim=self.lease_work('episode') if queue=='episode' else self.lease_work()
        if claim is LEASE_BUSY:
            self.lease_busy_count=getattr(self,'lease_busy_count',0)+1
            return False
        if claim is None:
            with self.worker_lock:active=max(0,self.active_checks-self.episode_active)
            if queue=='identity' and not active and self.metadata_status.get('phase')!='waiting':
                self.metadata_state(phase='waiting')
                self.report_idle()
            return False
        wid,owner=claim
        thread=threading.current_thread().name
        with self.worker_lock:
            self.active_checks+=1;self.active_work[thread]=wid
            if queue=='episode':self.episode_active+=1
        try:
            return self.write(lambda:self._episode_once_claimed(wid),'episode') if queue=='episode' else self._metadata_once_claimed(wid)
        finally:
            try:
                for attempt in range(4):
                    try:
                        with self.db() as c:
                            c.execute('DELETE FROM metadata_leases WHERE work_id=? AND owner=?',(wid,owner))
                        break
                    except sqlite3.OperationalError as e:
                        if not sqlite_busy(e):raise
                        self.sqlite_busy_count+=1
                        if self.stop.wait(.1*(attempt+1)):break
            finally:
                with self.worker_lock:
                    self.active_checks=max(0,self.active_checks-1);self.active_work.pop(thread,None)
                    if queue=='episode':self.episode_active=max(0,self.episode_active-1)

    def pick_episode(self,c):
        """Select only recognised series awaiting a separate episode match."""
        now=time.time()
        parts=self.mesh_episode_filter
        scope=(' AND substr(w.id,1,2) IN (%s)'%','.join('?'*len(parts))) if parts else ''
        params=tuple('%02x'%p for p in sorted(parts)) if parts else ()
        # CROSS JOIN fixes the loop order: walk the queue by its due index and
        # stop after the first rows. SQLite otherwise scanned all identified
        # works and sorted them (about a second per claim at 200,000 entries).
        query='''SELECT w.* FROM episode_queue q CROSS JOIN works w ON w.id=q.work_id
             WHERE w.kind='series' AND w.state='identified' AND q.next_try<=?
             AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)
             AND NOT EXISTS(SELECT 1 FROM metadata_leases l WHERE l.work_id=w.id AND l.expires>?)'''
        # Drive the priority lookup from the (small) priority table.
        row=c.execute('''SELECT w.* FROM metadata_priority p
             CROSS JOIN episode_queue q ON q.work_id=p.work_id CROSS JOIN works w ON w.id=q.work_id
             WHERE w.kind='series' AND w.state='identified' AND q.next_try<=?
             AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)
             AND NOT EXISTS(SELECT 1 FROM metadata_leases l WHERE l.work_id=w.id AND l.expires>?)'''
             +scope+''' ORDER BY q.next_try ASC LIMIT 1''',(now,now)+params).fetchone()
        if row:return row
        if getattr(self,'mesh_follow',False):return None   # 0.6.388: „übernimmt nur“
        rows=c.execute(query+scope+" ORDER BY q.next_try ASC LIMIT 48",
                       (now,now)+params).fetchall() if parts is None or parts else []
        if not rows and parts is not None:
            # Own share done: help with the others' from the far end of the queue (as pick()).
            rows=c.execute(query+" ORDER BY q.next_try DESC LIMIT 8",(now,now)).fetchall()
        if not rows:return None
        # 0.6.58: while the hourly sender allowance is used up, a sender page is no evidence that can be used
        # now; such works no longer jump the queue only to end "ohne Treffer" for a week (Diagnose 20.11.
        # nachts: 5,737 of 6,225 checks ran into the spent allowance).
        import broadcaster
        spent={}
        def sender_spent(provider):
            if provider not in spent:spent[provider]=broadcaster.automated_retry_at(provider)>now
            return spent[provider]
        direct=self.settings().get('sender_direct_lookup',False)
        def evidence(row):
            try:m=json.loads(row['meta'] or '{}')
            except (TypeError,ValueError):return 0
            season,episode=m.get('season'),m.get('episode')
            if isinstance(season,int) and not isinstance(season,bool) and season>=0 and isinstance(episode,int) and not isinstance(episode,bool) and episode>0:
                return 3
            if m.get('sender_page_id') or m.get('sender_evidence'):
                if direct and m.get('sender_provider') and sender_spent(m['sender_provider']):return 0
                return 2
            if isinstance(episode,int) and not isinstance(episode,bool) and episode>0:
                return 2
            if m.get('episode_title') and m['episode_title']!=m.get('title'):
                return 1
            return 0
        return max(rows,key=evidence)  # stable FIFO for equal evidence

    def report_idle(self,every=1800):
        """0.6.113: when recognition runs out of work, say why the open works wait (catalog.queue_blockers); at most
        every 30 minutes. A 'selectable' count above 0 here would be a selection fault."""
        now=time.time()
        if now-getattr(self,'idle_reported_at',0)<every:return None
        self.idle_reported_at=now
        try:
            with self.db() as c:
                # 0.6.114: counts and the selection from one read snapshot; a work picked now means no idle queue
                c.execute('BEGIN')
                blockers=catalog.queue_blockers(c,now)
                picked=self.pick(c,now)
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.sqlite_busy_count+=1;return None
        if picked is not None:
            self.idle_reported_at=0;return None
        selectable=sum(v.get('selectable',0) for v in blockers.values())
        diagnostics.event('recognition_idle',level='WARNING' if selectable else 'INFO',selectable=selectable,blockers=blockers,
                          lease_busy=getattr(self,'lease_busy_count',0))
        self.topic_majority_idle(now)
        return blockers
    TOPIC_MAJORITY_IDLE_SECONDS=6*3600
    def topic_majority_idle(self,now=None):
        """0.6.200 (Mac-Prüfung 0.6.198/0.6.199: Forum am Freitag, Berlin und wir! weiter doppelt – die Einmal-Läufe davor hatten
        deren Werke auf „pending“ gesetzt, der einmalige Lauf sah sie nicht): bei Leerlauf der Erkennung die Regel „eine Sendung –
        eine Kennung“ erneut, höchstens alle 6 Stunden (gleiche Regel, idempotent)."""
        import imdb_archive
        if not getattr(imdb_archive.ACTIVE,'updated',0):return 0
        now=time.time() if now is None else now
        self.sibling_tiles(now)
        try:
            with self.db() as c:
                # 0.6.203 (BEFUND-06202 Weg 0.6.201 → 0.6.202: die Kachel-Regel kam erst beim nächsten 6-h-Lauf): der erste Leerlauf
                # nach dem Update läuft sofort, einmal
                first=not catalog.get_state(c,'topic_tiles_'+version.VERSION,False)
                if not first and now-float(catalog.get_state(c,'topic_majority_idle_at',0) or 0)<self.TOPIC_MAJORITY_IDLE_SECONDS:return 0
                catalog.set_state(c,'topic_majority_idle_at',now)
                # 0.6.207 (BEFUND-06206: Lauf 3,5–6 min, alle 6 h): Wiederholung nur bei geänderten Eingaben (Serienwerke, IMDb-Archiv)
                sig=[getattr(imdb_archive.ACTIVE,'updated',0)]+catalog.tile_inputs_signature(c)
                if not first and catalog.get_state(c,'topic_majority_idle_sig',None)==sig:
                    diagnostics.event('catalog_topic_majority_unchanged',run='idle');return 0
                if first:catalog.set_state(c,'topic_tiles_'+version.VERSION,{'at':now})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            return 0
        done=self._topic_majority_pass('idle')
        if not getattr(self,'_topic_pass_complete',False):return done   # abgebrochen/belegt: nächstes Mal voll
        try:
            with self.db() as c:catalog.set_state(c,'topic_majority_idle_sig',[getattr(imdb_archive.ACTIVE,'updated',0)]+catalog.tile_inputs_signature(c))
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
        return done
    SIBLING_TILES_SECONDS=20*60
    def sibling_tiles(self,now=None):
        """0.6.221: neue Werke einer schon zusammengeführten Reihe folgen ihren Geschwistern (catalog.sibling_tile_moves), bei
        Leerlauf höchstens alle 20 min – nicht erst beim nächsten 6-h-Kachel-Lauf."""
        now=time.time() if now is None else now
        if now-getattr(self,'_sibling_at',0)<self.SIBLING_TILES_SECONDS:return 0
        self._sibling_at=now
        try:
            # 0.6.222 (BEFUND-06221: 2,4–3,1 s je Lauf): nur bei geänderten Eingaben – neue Werke (höchste rowid), Zahl erkannter/
            # bestätigter Serienwerke (Index work_queue) oder ein Kachel-Lauf dazwischen; das Lesen hält keine Schreibsperre
            with self.db() as c:
                sig=[c.execute('SELECT MAX(rowid) FROM works').fetchone()[0],
                     *[c.execute("SELECT COUNT(*) FROM works WHERE kind='series' AND state=?",(st,)).fetchone()[0] for st in ('matched','identified','manual')],
                     catalog.get_state(c,'topic_majority_idle_at',0)]
            if sig==getattr(self,'_sibling_sig',None):return 0
            with self.db() as c:moves=catalog.sibling_tile_moves(c)
            self._sibling_sig=sig
            if not moves:return 0
            with self.db() as c:
                done=catalog.apply_topic_tiles(c,moves)
                names={}
                if done:
                    for (t,) in c.execute('SELECT title FROM works WHERE id IN (%s)'%','.join('?'*min(len(moves),300)),[w for w,_ in moves[:300]]):
                        names[t]=names.get(t,0)+1
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            return 0
        if done:
            diagnostics.event('catalog_sibling_tiles_joined',works=done,names=dict(sorted(names.items(),key=lambda x:-x[1])[:20]))
            catalog.invalidate_listings()
        return done
    def pick(self,c,now=None):
        """User priority, bounded show completion, new work, then due retries.

        The selector never resets cooldowns just to finish a show. In movie-first
        mode, film first passes always win over automatic series focus.
        """
        now=time.time() if now is None else now
        # 0.6.29: CROSS JOIN drives the lookup from the small priority table; SQLite otherwise walked
        # all due works (≈220,000 queued series) through work_retry.
        row=c.execute("""SELECT w.* FROM metadata_priority p CROSS JOIN works w ON w.id=p.work_id
            WHERE w.state NOT IN ('manual','matched','format') AND w.next_try<=?
              AND NOT EXISTS(SELECT 1 FROM episode_queue q WHERE q.work_id=w.id)
              AND NOT EXISTS(SELECT 1 FROM metadata_leases l WHERE l.work_id=w.id AND l.expires>?)
            ORDER BY p.requested LIMIT 1""",(now,now)).fetchone()
        if row:return row
        config=self.settings()
        mode=config.get('scan_priority','balanced')
        if mode not in ('balanced','movies_first','series_first'):mode='balanced'
        kinds={'movies_first':['movie','series','unknown'],
               'series_first':['series','movie','unknown']}.get(mode,['movie','series','unknown'])
        if mode=='balanced':
            start=self.turn%3;kinds=kinds[start:]+kinds[:start]
        self.turn+=1
        parts=self.mesh_filter
        # 0.6.388: „übernimmt nur“ – keine eigene Suche neben Prüfaufträgen, solange ein rechnendes Gerät lebt
        if getattr(self,'mesh_follow',False):return None
        scopes=[('',(),'ASC')] if parts is None else (
            ([(' AND substr(w.id,1,2) IN (%s)'%','.join('?'*len(parts)),
               tuple('%02x'%p for p in sorted(parts)),'ASC')] if parts else [])
            +[('',(),'DESC')])
        def choose(fresh,kind):
            for where,params,direction in scopes:
                states=('pending','retry','identified') if fresh else ('retry','pending','identified')
                for state in states:
                    predicate=' AND w.attempts=0' if fresh else ' AND w.attempts>0'
                    # 0.6.29: identified works go through the partial index work_identity_recheck,
                    # which leaves out the ~220,000 queued series. Before, every selection read all
                    # of them row by row; on a USB drive one pick took minutes ("Hauptworker 0 / 4").
                    if state=='identified':
                        # 0.6.35: the index is built in the background after start; until it exists,
                        # skip the re-checks instead of reading all queued series (or failing on INDEXED BY).
                        if not catalog.index_ready(c):continue
                        head="""SELECT w.* FROM works w INDEXED BY work_identity_recheck WHERE w.kind=? AND """+catalog.IDENTITY_RECHECK+"""
                        AND w.next_try<=?"""
                        args=(kind,now)
                    else:
                        head="""SELECT w.* FROM works w WHERE w.kind=? AND w.state=?
                        AND w.next_try<=?"""
                        args=(kind,state,now)
                    row=c.execute(head+"""
                        AND NOT EXISTS(SELECT 1 FROM episode_queue q WHERE q.work_id=w.id)"""+predicate+where+"""
                        AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)
                        AND NOT EXISTS(SELECT 1 FROM metadata_leases l WHERE l.work_id=w.id AND l.expires>?)
                        ORDER BY w.next_try """+direction+""" LIMIT 1""",args+params+(now,)).fetchone()
                    if row:return row
            return None
        def focused():
            if not config.get('complete_series',True):return None
            for where,params,_ in scopes:
                # 0.6.31: CROSS JOIN keeps the small focus table outside (SQLite 3.45 walked all due works).
                row=c.execute("""SELECT w.* FROM series_focus f CROSS JOIN works w ON w.show_key=f.show_key
                    WHERE f.until>? AND f.remaining>0 AND w.kind='series'
                      AND w.state IN ('pending','retry','identified') AND w.next_try<=?
                      AND NOT EXISTS(SELECT 1 FROM episode_queue q WHERE q.work_id=w.id)
                      AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)
                      AND NOT EXISTS(SELECT 1 FROM metadata_leases l WHERE l.work_id=w.id AND l.expires>?)
                    """+where+""" ORDER BY f.updated DESC,w.attempts ASC,w.next_try ASC LIMIT 1""",
                    (now,now,now)+params).fetchone()
                if row:return row
            return None
        if mode=='movies_first':
            row=choose(True,'movie')
            if row:return row
            # Unknown works with *explicit* film rubrics/production cues go before
            # generic series. A hint changes scheduling only, never metadata.
            for where,params,_ in scopes:
                row=c.execute("""SELECT w.* FROM film_hints h CROSS JOIN works w ON w.id=h.work_id
                    WHERE h.score>=2 AND w.kind='unknown' AND w.attempts=0
                      AND w.state IN ('pending','retry','identified') AND w.next_try<=?
                      AND NOT EXISTS(SELECT 1 FROM episode_queue q WHERE q.work_id=w.id)
                      AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)
                      AND NOT EXISTS(SELECT 1 FROM metadata_leases l WHERE l.work_id=w.id AND l.expires>?)
                    """+where+""" ORDER BY h.score DESC,w.next_try ASC LIMIT 1""",
                    (now,now)+params).fetchone()
                if row:return row
        elif mode=='series_first':
            row=focused()
            if row:return row
            row=choose(True,'series')
            if row:return row
        else:
            row=focused()
            if row:return row
        for kind in kinds:
            row=choose(True,kind)
            if row:return row
        if mode=='movies_first':
            row=focused()
            if row:return row
        for kind in kinds:
            row=choose(False,kind)
            if row:return row
        return None
    def scan_rate(self):
        now=time.monotonic()
        while self.recent_first and now-self.recent_first[0]>600:self.recent_first.popleft()
        duration=min(600,now-self.started_at)
        # At least one minute of measurements for a useful ETA.
        if duration<60 or len(self.recent_first)<20:return 0.0
        return len(self.recent_first)*60/max(60,duration)
    def record_check(self,was_first,from_template=False,outcome=None):
        with self.worker_lock:
            self.checked+=1
            if was_first:
                self.first_pass_checks+=1;self.recent_first.append(time.monotonic())
            else:self.repeat_checks+=1
            if from_template:self.template_hits+=1
            if outcome in self.quality_counts:self.quality_counts[outcome]+=1
    QUIET_WINDOW=6*3600
    def quiet_event(self,name,key,**fields):
        """0.6.280 (Air-Langzeitdiagnose 0.6.278, P1: catalog_topic_majority_kept 7.733 gleiche Zeilen in 4,8 Tagen – DAS! Rote
        Sofa, Terra X, Rockpalast): dasselbe Ereignis zum selben Schlüssel höchstens alle QUIET_WINDOW Sekunden, mit der Zahl
        der dazwischen unterdrückten Wiederholungen (repeats)."""
        seen=self.__dict__.setdefault('_quiet_seen',{})
        now=time.monotonic();k=(name,)+tuple(str(x) for x in key)
        last,repeats=seen.get(k,(None,0))
        if last is not None and now-last<self.QUIET_WINDOW:
            seen[k]=(last,repeats+1);return False
        if len(seen)>5000:seen.clear()
        seen[k]=(now,0)
        diagnostics.event(name,**fields,**({'repeats':repeats} if repeats else {}))
        return True

    EPISODE_OVERVIEW_DUE_MAX=20

    def _count_episode_queue(self):
        try:
            with self.db() as c:
                total_ep=c.execute('SELECT COUNT(*) FROM episode_queue').fetchone()[0]
                # 0.6.65: "bereit" counts only what the episode workers can take: a work without an active
                # offer is never selected (Mac-Gegenprüfung 0.6.58: 5,748 "bereit", none of them taken).
                due_ep=c.execute('''SELECT COUNT(*) FROM episode_queue q WHERE q.next_try<=?
                    AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=q.work_id AND o.active=1)''',(time.time(),)).fetchone()[0]
                # 0.6.88: why nothing is due (outcome of the resting entries, next due time, last archive recheck)
                # 0.6.285 (Air-Diagnose 7.12. abends, N2b: die Archiv-Nachprüfung macht laufend einzelne Einträge fällig, „fällig“ stand
                # dauernd auf 1 und die Ruhegründe fehlten in der Diagnose): Übersicht auch bei wenigen fälligen Einträgen
                overview=catalog.episode_queue_overview(c) if total_ep and due_ep<=self.EPISODE_OVERVIEW_DUE_MAX else {'waiting':{},'next_due':None}
                overview['archive_recheck']=catalog.get_state(c,'episode_archive_recheck',None)
                overview['fs_trial']=catalog.fs_episode_trial(c)
                overview['db_episodes']=catalog.db_episode_overview(c)
                self.episode_queue_info=overview
            self.episode_last_count=(time.monotonic(),total_ep,due_ep)
        except sqlite3.OperationalError as e:
            self.episode_last_count=(time.monotonic(),)+tuple(self.episode_last_count[1:])
            if sqlite_busy(e):self.sqlite_busy_count+=1
        except Exception:
            self.episode_last_count=(time.monotonic(),)+tuple(self.episode_last_count[1:])
        finally:self.episode_count_busy=False

    def scan_progress(self):
        with self.worker_lock:
            rate=self.scan_rate()
            active=max(0,self.active_checks-self.episode_active);running=dict(self.active_work)
            counts=dict(self.quality_counts)
            first=self.first_pass_checks;repeat=self.repeat_checks;template=self.template_hits
        total=sum(counts.values());elapsed=max(1,time.monotonic()-self.started_at)
        now=time.monotonic()
        if self.db is not None and now-self.episode_last_count[0]>=30 and not getattr(self,'episode_count_busy',False):
            # 0.6.25 (Björn, 19.11.2026: /api/state „catalog“ 2–20 s, im Umzug bis 532 s): die Zählung der
            # Folgen-Warteschlange läuft im Hintergrund; die Anzeige nimmt den letzten Stand.
            self.episode_count_busy=True
            counter=threading.Thread(target=self._count_episode_queue,daemon=True,name='episode_queue_count')
            counter.start();counter.join(1.0)
        _,ep_total,ep_due=self.episode_last_count
        import imdb_archive
        archive=imdb_archive.ACTIVE
        info=getattr(self,'episode_queue_info',None) or {}
        return {'episode_queue_total':ep_total,'episode_queue_due':ep_due,
                'episode_queue_waiting':info.get('waiting') or {},'episode_queue_next_due':info.get('next_due'),
                'episode_archive_recheck':info.get('archive_recheck'),
                'fs_episode_trial':info.get('fs_trial'),
                'db_episode_stats':{k:v for k,v in (info.get('db_episodes') or {}).items() if k in ('since','shows','checked','confirmed','by_provider','undone','works_now','identity_suspects')} or None,
                # 0.6.65: without the IMDb offline archive every episode claim can only be postponed (1 h)
                'episode_imdb_ready':bool(archive and getattr(archive,'updated',None)),
                'episode_workers_active':self.episode_active,
                'episode_workers_configured':max(1,min(MAX_EPISODE_WORKERS,int(self.settings().get('episode_workers',2)))),
                'episode_checked_session':self.episode_checked,
                'episode_matched_session':self.episode_matched,
                'episode_unresolved_session':self.episode_unresolved,
                'episode_suspected_session':self.episode_suspected,
                'episode_extras_session':self.episode_extras,
                'episode_retried_session':self.episode_retried,
                'episode_reset_session':self.episode_resets,
                'episode_sender_imported_session':self.episode_sender_imported,
                'episode_sender_items_session':self.episode_sender_items,
                'episode_sender_matched_session':self.episode_sender_matched,
                'episode_sender_deferred_session':self.episode_sender_deferred,
                'episode_sender_budget_session':self.episode_sender_budget,
                'episode_editions_session':self.episode_editions,
                'episode_segments_session':self.episode_segments,
                'episode_series_deferred_session':self.episode_series_deferred,
                'first_pass_session':first,'repeat_session':repeat,
                'series_template_session':template,
                'news_format_shortcuts_session':self.news_shortcuts,
                'first_pass_per_minute':round(rate,2),
                'quality_session':counts,
                'match_rate_session':round(100*counts['matched']/total,1) if total else 0.0,
                'identified_rate_session':round(100*(counts['matched']+counts['identified'])/total,1) if total else 0.0,
                'matched_per_hour_session':round(counts['matched']*3600/elapsed,1),
                'sqlite_busy_retries_session':self.sqlite_busy_count,
                # 0.6.67: where the locks happened, and how often a show was left to the worker filing it
                'sqlite_busy_by_label':dict(self.sqlite_busy_by_label),
                'episode_show_skipped_session':self.episode_show_skipped,
                'recognition_workers_active':active,
                'recognition_workers_configured':max(1,min(MAX_RECOGNITION_WORKERS,int(self.settings().get('metadata_workers',2)))),
                'recognition_worker_ids':running}
    def store_outcome(self,c,row,entry,m,recognized,chosen,result,outcome):
        """Persist one recognition result; shared by local checks and mesh results."""
        wid=row['id'];dest=wid
        if recognized:
            # A successful fallback is valuable even if an optional provider
            # is temporarily unavailable. Keep the missing providers as a
            # resumable per-work marker, not as a failed recognition.
            recognized.pop('deferred_providers',None)
            if result.get('deferred_providers'):
                recognized['deferred_providers']=list(dict.fromkeys(result['deferred_providers']))
            outcome='matched' if chosen else 'identified'
            recognized.update(state='auto_matched' if chosen else 'work_identified',reason='Werk und Episode abgeglichen' if chosen else 'Werk erkannt; Dateizuordnung noch zu prüfen')
            dest=catalog.save_metadata(c,wid,recognized,outcome) or wid
            if outcome=='matched' and recognized['kind']=='series':
                # 0.6.298: save_metadata hat die Zusammenführung mit dem Werk einer anderen Folge abgelehnt – das Ergebnis ist dann
                # „erkannt“, auch für Verbund und Statistik
                kept=c.execute('SELECT state,meta FROM works WHERE id=?',(dest,)).fetchone()
                if kept and kept['state']=='identified':
                    outcome='identified';recognized.clear();recognized.update(json.loads(kept['meta']))
            # 0.6.370 (BEFUND-06369: „Abenteuer Alpen“ ging auf 248 Werke von SRF „DOK“ über, „Watzmann ermittelt“ auf „Krimi
            # und Thriller“): ein Serienwerk, das nur über den Reihen-Beleg seines Angebotstitels erkannt ist, steht für
            # sich – keine Vorlage fürs Thema, keine Übernahme auf die Kachel oder gleichnamige Werke
            solo=bool(recognized.get('reihe_solo')) and m.get('kind')=='series'
            if recognized['kind']=='series' and not recognized.get('video_role_needs_review') and not solo:
                if (metadata.norm(entry['source'].get('topic'))==metadata.norm(recognized['title'])
                        and catalog.template_topic(entry['source'].get('topic')) and not catalog.portal_identity(recognized)):
                    c.execute('INSERT OR REPLACE INTO series_templates VALUES(?,?,?,?)',(catalog.key(entry['source']['topic']),recognized['provider'],recognized['reference_id'],json.dumps(recognized)))
                # 0.6.216 (Brokenwood): festgehalten wird nur in einer Kachel, die noch einen Gastgeber hat – sonst ist die Kachel
                # verwaist (Gastgeber umbenannt) und der Gast folgt seiner eigenen Kennung
                if (row['show_key'] and catalog.tile_guest(row['show_key'],catalog.row_meta(row),recognized)
                        and c.execute(catalog.GUEST_HOSTED,(row['show_key'],dest)).fetchone()):
                    # 0.6.202: Gast-Folge bleibt in der Kachel der führenden Kennung und schiebt ihre Kennung nicht auf die Gastgeber
                    c.execute("UPDATE works SET show_key=?,meta=json_set(meta,'$.tile_guest',1) WHERE id=? AND kind='series' AND json_valid(meta)",(row['show_key'],dest))
                elif row['show_key']:catalog.propagate_series(c,row['show_key'],recognized)
                elif metadata.norm(entry['source'].get('topic'))==metadata.norm(recognized['title']) and not catalog.portal_identity(recognized):
                    peers=c.execute("SELECT *,"+catalog.WORK_CHANNEL_SQL+" AS lead_channel FROM works WHERE topic=? AND kind='unknown' AND state NOT IN ('manual','matched')",(entry['source']['topic'],)).fetchall()
                    home=catalog.channel_families(entry['source'].get('channel'))
                    for peer in peers:
                        # 0.6.223 (R1/R2): gleichnamige Sendung einer anderen Senderfamilie bekommt die Kennung nicht
                        if home and catalog.family_foreign(peer['lead_channel'],home):continue
                        own=json.loads(peer['meta']);own.update(kind='series',episode_title=own['title'])
                        for key in ('title','year','provider','reference_id','poster','genres','genre_source','reference_runtime_seconds'):own[key]=recognized.get(key)
                        catalog.save_metadata(c,peer['id'],own,'identified')
            # Boost siblings only once their work identities have been propagated.
            if (recognized['kind']=='series' and not recognized.get('video_role_needs_review') and not solo
                and self.settings().get('complete_series',True) and
                recognized.get('reference_id') and
                metadata.norm(entry['source'].get('topic'))==metadata.norm(recognized['title'])):
                show=catalog.showkey(recognized)
                if catalog.focus_series(c,show):
                    diagnostics.event('series_completion_queued',show_key=show,limit=24)
            # Programme data of a Sendereihe rarely changes; daily rechecks of every episode would only load the Mediathek.
            if outcome=='identified':
                delay=(retry_delay(row['attempts']+1,result) if result.get('deferred_providers')
                       else identified_delay(recognized,entry['source']))
                c.execute('UPDATE works SET next_try=? WHERE id=?',(time.time()+delay,dest))
        else:
            # 0.6.345: Vorschläge eines Anbieters, der diesmal nicht geantwortet hat, gehen nicht verloren
            # 0.6.352 (PROBE-06352 H1): eine als fremd bekannte Kennung ist für diesen Sender auch kein Vorschlag – sonst steht
            # sie in „Prüfen“ ganz oben und ein Klick bringt den zurückgenommenen Fehler zurück (411 Werke am Mac)
            m['suggestions']=catalog.without_foreign(list(result['candidates'])+catalog.kept_suggestions(m,result),entry['source'].get('channel'),entry['source'].get('title'));m['metadata_warnings']=result['warnings']
            if result.get('deferred_providers'):
                m['deferred_providers']=list(dict.fromkeys(result['deferred_providers']))
            else:
                m.pop('deferred_providers',None)
            # Keep recognized show metadata if only its episode remains unresolved.
            if row['state']=='identified':outcome='identified'
            delay=retry_delay(row['attempts']+1,result)
            wait=sender_wait(result)
            if wait is not None and not result['candidates']:
                # 0.6.89: only the broadcaster is missing and its hourly allowance is spent; every film database
                # answered without a hit. Wait for the allowance instead of asking again within the hour, and so
                # do the Reihe's siblings that are waiting for the same broadcaster (Diagnose Pro 22.11.2026:
                # „Frage trifft Antwort“ 35×, „Spickzettel“ 23× in 70 min, 283 of 286 retries „ARD Mediathek paused“).
                delay=max(delay,wait+random.random()*1800)
                topic=entry['source'].get('topic') if entry else ''
                if topic:
                    parked=catalog.defer_sender_siblings(c,topic,wid,result['deferred_providers'],time.time()+wait)
                    if parked:self.after_commit(lambda:self.count_sender_parked(parked))
            c.execute('UPDATE works SET meta=?,state=?,next_try=? WHERE id=?',(json.dumps(m),outcome,time.time()+delay,wid))
        return outcome,dest
    def record_episode_result(self,outcome,imported=False,sender_verified=False,
                              sender_item=False,sender_deferred=False,
                              sender_status='not_checked',sender_budget=False):
        """Count each committed episode claim exactly once, including early exits.

        A short excerpt is *processed*, but neither matched nor unresolved.
        Persisted work metadata remains the source of truth across restarts;
        these counters explicitly describe only this app session.
        """
        with self.worker_lock:
            # A postponed claim (sender budget, missing archive) decides nothing;
            # counting it as a check made "4 of 25,700" look like 25,700 failures.
            if outcome!='retry':self.episode_checked+=1
            if outcome=='matched':self.episode_matched+=1
            elif outcome in ('unresolved','sendung_only','episodes_mismatch','holder_conflict'):self.episode_unresolved+=1
            elif outcome=='suspected':self.episode_suspected+=1
            elif outcome=='extra':self.episode_extras+=1
            elif outcome=='retry':self.episode_retried+=1
            elif outcome=='reset':self.episode_resets+=1
            elif outcome=='edition':self.episode_editions+=1
            elif outcome=='segment':self.episode_segments+=1
            if imported:
                self.episode_sender_imported+=1
                if sender_verified:self.episode_sender_matched+=1
                if sender_item:self.episode_sender_items+=1
                if sender_deferred:self.episode_sender_deferred+=1
                if sender_budget:self.episode_sender_budget+=1
            n=self.episode_checked
            matched=self.episode_matched
            unresolved=self.episode_unresolved
            suspect=self.episode_suspected
            extras=self.episode_extras
            items=self.episode_sender_items
            sender_matches=self.episode_sender_matched
            retried=self.episode_retried
            series_deferred=self.episode_series_deferred
            editions=self.episode_editions;segments=self.episode_segments
        # Individual short-video discoveries already have their own diagnostic
        # events; keep progress reports bounded so they don't evict errors.
        if outcome!='retry' and (outcome=='matched' or n==1 or n%100==0):
            diagnostics.event('episode_worker_progress',outcome=outcome,
                              checks=n,matched=matched,unresolved=unresolved,
                              suspected=suspect,extras=extras,retried=retried,
                              series_deferred=series_deferred,
                              editions=editions,segments=segments,
                              sender_items=items,sender_matched=sender_matches,
                              sender_status=sender_status)

    def defer_series_without_episodes(self,c,show_key,m,selected_id,config,archive_updated=0):
        """Postpone all queued editions of a series that IMDb lists without episodes.

        Diagnosis 0.6.18: 218,000 queued works, mostly editions of magazines and
        news programmes ("Schleswig-Holstein Magazin", "NDR Info", "Nano") whose
        series IMDb knows, but without single episodes. Each edition was checked
        on its own, so real series episodes waited weeks behind them. Siblings
        share title, year and identity, therefore the same IMDb answer. Offers
        with an ARD/ZDF page stay due when the sender lookup is enabled, because
        the broadcaster can still name their episode. User priorities stay due.
        0.6.88: siblings that rest after a check against an older IMDb archive (``archive_updated``) take
        this answer too, so that the recheck after an archive update asks once per series.
        """
        if not show_key or not m.get('provider') or not m.get('reference_id'):return 0
        now=time.time()
        sender=''
        if config.get('sender_direct_lookup',False):
            sender="""AND NOT EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1 AND (
                  json_extract(o.payload,'$.url_website') LIKE 'https://www.ardmediathek.de/%'
                  OR json_extract(o.payload,'$.url_website') LIKE 'https://ardmediathek.de/%'
                  OR json_extract(o.payload,'$.url_website') LIKE 'https://www.zdf.de/%'
                  OR json_extract(o.payload,'$.url_website') LIKE 'https://zdf.de/%'))"""
        # One statement; the spread over a week keeps them from falling due together.
        deferred=c.execute("""UPDATE episode_queue SET last_outcome='no_imdb_episodes',updated=?,
                next_try=?+abs(random())%(7*86400)
            WHERE (next_try<=? OR (updated>0 AND updated<?)) AND work_id IN (SELECT w.id FROM works w WHERE w.show_key=? AND w.id!=?
              AND w.state='identified'
              AND json_extract(w.meta,'$.provider')=?
              AND CAST(json_extract(w.meta,'$.reference_id') AS TEXT)=?
              AND NOT EXISTS(SELECT 1 FROM metadata_priority p WHERE p.work_id=w.id) """+sender+""")""",
            (now,now+30*86400,now,archive_updated,show_key,selected_id,m['provider'],str(m['reference_id']))).rowcount
        if deferred>0:
            def counted():
                with self.worker_lock:self.episode_series_deferred+=deferred
                diagnostics.event('episode_series_without_imdb_episodes',title=m.get('title',''),
                                  provider=m.get('provider'),deferred=deferred)
            self.after_commit(counted)
        return max(0,deferred)

    def classify_sibling_editions(self,c,show_key,m,selected_id,allow_editions,limit=500,clip_sendung=False):
        """File queued editions/contributions of the same Sendung in one pass (0.6.41).

        Siblings share title, provider and reference, therefore the same IMDb answer. Each sibling's
        own offer title still decides (catalog.recurring_edition); numbered episodes, user priorities and
        dated editions of a series whose IMDb entry lists episodes stay in the queue.
        """
        if not show_key or not m.get('provider') or not m.get('reference_id'):return 0
        # 0.6.63: one worker per Sendung; the other one leaves the siblings for its next turn (A2).
        if not self.show_lock(show_key):return 0
        rows=c.execute("""SELECT w.* FROM works w WHERE w.show_key=? AND w.id!=? AND w.state='identified'
              AND json_extract(w.meta,'$.provider')=?
              AND CAST(json_extract(w.meta,'$.reference_id') AS TEXT)=?
              AND EXISTS(SELECT 1 FROM episode_queue q WHERE q.work_id=w.id)
              AND NOT EXISTS(SELECT 1 FROM metadata_priority p WHERE p.work_id=w.id)
              AND NOT EXISTS(SELECT 1 FROM metadata_leases l WHERE l.work_id=w.id AND l.expires>?)
            LIMIT ?""",(show_key,selected_id,m['provider'],str(m['reference_id']),time.time(),limit)).fetchall()
        counts={'edition':0,'segment':0};later=[]
        dated=self.dated_clip_limit(m,c,show_key)
        # 0.6.83: clip_sendung – the Sendung was just recognised as one of short clips (see catalog.clip_sendung_show)
        sendung=clip_sendung or bool(dated) or catalog.sendung_with_editions(c,show_key)
        clip=dated or 600
        for sibling in rows:
            best=c.execute('SELECT payload FROM offers WHERE work_id=? AND active=1 ORDER BY rank DESC LIMIT 1',(sibling['id'],)).fetchone()
            if not best:continue
            try:meta=json.loads(sibling['meta'] or '{}');source=json.loads(best[0])
            except (TypeError,ValueError):continue
            role=catalog.recurring_edition(meta,source,sendung,clip)
            if role=='edition' and not allow_editions:continue
            if clip_sendung and role=='segment' and not catalog.clip_sendung_offer(meta,source):continue
            rule='clip_sendung_v0683' if clip_sendung and role=='segment' else catalog.dated_rule(role,source,dated)
            if role and catalog.mark_recurring_edition(c,sibling,meta,source,role,rule):counts[role]+=1
            elif not role and not sendung:later.append((sibling,meta,source))
        # Editions filed just now show that this series is a Sendung; its short clips are contributions.
        if later and catalog.sendung_with_editions(c,show_key):
            for sibling,meta,source in later:
                if catalog.recurring_edition(meta,source,True)=='segment' and catalog.mark_recurring_edition(c,sibling,meta,source,'segment'):
                    counts['segment']+=1
        if counts['edition'] or counts['segment']:
            # 0.6.63 (A1): counted and logged only once the transaction is stored.
            def counted():
                with self.worker_lock:
                    self.episode_editions+=counts['edition'];self.episode_segments+=counts['segment']
                diagnostics.event('episode_series_editions_classified',title=m.get('title',''),
                                  provider=m.get('provider'),editions=counts['edition'],segments=counts['segment'])
            self.after_commit(counted)
        return counts['edition']+counts['segment']

    def dated_clip_limit(self,m,c=None,show_key=None):
        """0.6.75/0.6.76: contribution bound in seconds for a Sendung IMDb lists only as dated editions, else None.

        Mac-Abfrage Runde 3 (21.11.2026): Kaffee oder Tee? and Landesschau Baden-Württemberg are listed in IMDb as
        "Episode dated …" without season or number; the Mediathek offers are 8–17-minute contributions. Half the
        length of a whole edition, at most 20 minutes. The edition length is IMDb's series runtime or, without one,
        the median of the Sendung's regular editions in the catalogue (edition_length) if that is at least 30 minutes. 0.6.76 (Mac-Prüfung
        0.6.75): Gesichter & Geschichten has no IMDb runtime and only ~19-minute whole editions named after their
        lead story; the 20-minute fallback of 0.6.75 filed 727 of them as contributions. Without a known edition
        length the bound stays None (10 minutes as before). The series identity is kept, no episode is claimed."""
        import imdb_archive
        archive=imdb_archive.ACTIVE;ref=str(m.get('reference_id') or '')
        if m.get('provider')!='IMDb Offline' or not ref.startswith('tt') or not (archive and archive.updated):return None
        try:dated,runtime=archive.dated_format(ref)
        except Exception:return None
        if not dated:return None
        length=runtime or (self.edition_length(c,show_key) if c is not None and show_key else None)
        if not length or length<1800:return None
        return int(min(1200,length/2))
    def edition_length(self,c,show_key):
        """Median length in seconds of the Sendung's regular editions (works filed as 'edition': dated or named
        like the Sendung), at least 3 of them; cached for an hour per show.

        0.6.77 (Mac-Prüfung 0.6.76): the longest offer of Gesichter & Geschichten is a special broadcast („Krönung
        von König Charles III.“ 19.873 s, 38 specials ≥ 30 min), not an edition; with it the ~19-minute editions
        named after their lead story became contributions. Specials are never filed as editions."""
        cache=self.__dict__.setdefault('_edition_length',{})
        hit=cache.get(show_key)
        if hit and time.monotonic()-hit[0]<3600:return hit[1]
        rows=c.execute("""SELECT CAST(json_extract(o.payload,'$.duration') AS INTEGER) d FROM works w
            JOIN offers o ON o.work_id=w.id AND o.active=1
            WHERE w.show_key=? AND w.state='format' AND json_extract(w.meta,'$.format_grouping')='edition' LIMIT 64""",
            (show_key,)).fetchall()
        values=sorted(r[0] for r in rows if r[0] and r[0]>0)
        value=values[len(values)//2] if len(values)>=3 else None
        if len(cache)>=2048:cache.clear()
        cache[show_key]=(time.monotonic(),value)
        return value
    def same_date_editions(self,c,show_key,selected_id,source):
        """True if another active offer of the same Sendung names the same broadcast date."""
        import imdb_archive
        date=imdb_archive.title_date(source.get('title'))
        if not date or not show_key:return False
        return bool(c.execute("""SELECT 1 FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1
            WHERE w.show_key=? AND w.id!=? AND instr(json_extract(o.payload,'$.title'),?)>0 LIMIT 1""",
            (show_key,selected_id,date[0])).fetchone())

    def sample_unresolved(self,m,source,evidence):
        """Bounded examples of episode checks without result, so the next diagnosis can count causes."""
        with self.worker_lock:
            self.episode_samples+=1;n=self.episode_samples
        if n>40 and n%250:return
        evidence=evidence or {}
        if not evidence.get('series'):cause='imdb_series_not_found'
        elif not evidence.get('series_with_episodes'):cause='imdb_series_without_episodes'
        elif evidence.get('ambiguous'):cause='ambiguous'
        else:cause='no_episode_match'
        numbered=isinstance(m.get('episode'),int) and not isinstance(m.get('episode'),bool)
        diagnostics.event('episode_unresolved_sample',cause=cause,series=m.get('title',''),
                          title=source.get('title',''),topic=source.get('topic',''),
                          duration=source.get('duration'),provider=m.get('provider'),
                          imdb_known=bool(m.get('imdb_id')),numbered=numbered,sample=n)

    def _episode_once_claimed(self,selected_id):
        """Resolve a known show's episode from imported sender evidence first.

        Automatic original-page requests require explicit permission. A sender
        page confirms a distinct video even when there is no season/episode
        number; it must NOT be counted as a complete episode match.
        """
        # Finish the SQLite transaction before recording a session counter.
        # Early exits are real completed queue claims, not invisible work.
        preflight=None;edition_role=None
        with self.db() as c:
            row=c.execute('SELECT * FROM works WHERE id=?',(selected_id,)).fetchone()
            task=c.execute('SELECT * FROM episode_queue WHERE work_id=?',(selected_id,)).fetchone()
            if not row or not task or row['state']!='identified':return False
            m=json.loads(row['meta']);original=row['meta'];entry=catalog.item(c,row)
            refiled=catalog.refile_reset_edition(c,row,m)
            if refiled:
                # 0.6.58: filed before, set back by the series propagation bug of 0.6.41–0.6.55
                preflight=refiled
            elif entry:
                import video_causality
                if catalog.mark_explicit_extra(c,row,entry['source']):
                    title=entry['source'].get('title','')
                    self.after_commit(lambda:diagnostics.event('video_extra_classified',work_id=selected_id,
                                                               title=title,reason='explicit_title'))
                    preflight='extra'
                elif (edition_role:=catalog.recurring_edition(m,entry['source'],
                        bool(dated:=self.dated_clip_limit(m,c,row['show_key'])) or catalog.sendung_with_editions(c,row['show_key']),
                        dated or 600))=='segment':
                    # 0.6.41: a short contribution of a news/magazine Sendung is no episode; file it with
                    # its Sendung instead of the "unsicher" review list.
                    if catalog.mark_recurring_edition(c,row,m,entry['source'],'segment',catalog.dated_rule('segment',entry['source'],dated)):
                        self.classify_sibling_editions(c,row['show_key'],m,selected_id,allow_editions=False)
                        preflight='segment'
                    else:return True
                else:
                    runtime_meta=dict(m)
                    if not runtime_meta.get('reference_runtime_seconds'):
                        typical=video_causality.sample_series_runtime(c,row['show_key'],selected_id)
                        if typical:
                            runtime_meta['reference_runtime_seconds']=typical
                            runtime_meta['reference_runtime_source']='Serien-Katalogmedian (mind. 5 Vergleichsangebote)'
                    causality=video_causality.evaluate(entry['source'],runtime_meta)
                    if (causality and causality.get('video_role')=='short_excerpt_suspected'
                            and not runtime_meta.get('episode_runtime_seconds') and not catalog.has_episode(m)
                            and video_causality.clip_show(c,row['show_key'],causality.get('expected_runtime_seconds'),selected_id)):
                        # 0.6.77: a Sendung of short clips (BR Retro): the series runtime is no yardstick.
                        if not catalog.mark_recurring_edition(c,row,m,entry['source'],'segment','clip_show_v0677'):return True
                        preflight='segment'
                    elif causality and edition_role=='edition' and causality.get('video_role')=='short_excerpt_suspected':
                        # A short clip titled with a broadcast date is a piece of that edition, not a
                        # questionable episode: no IMDb episode can be confirmed for it either.
                        if not catalog.mark_recurring_edition(c,row,m,entry['source'],'edition'):return True
                        preflight='edition'
                    elif causality:
                        m.update(causality,video_role_needs_review=True,episode_verified=False,
                                 reason='Serienidentität bekannt, Videolaufzeit passt nicht zur ganzen Folge')
                        c.execute('UPDATE works SET meta=?,updated=? WHERE id=?',
                                  (json.dumps(m),time.time(),selected_id))
                        fields=dict(work_id=selected_id,series=m.get('title',''),title=entry['source'].get('title',''),
                                    actual=causality.get('source_duration_seconds'),
                                    expected=causality.get('expected_runtime_seconds'),
                                    source=causality.get('expected_runtime_source'),role=causality['video_role'])
                        self.after_commit(lambda:diagnostics.event('episode_runtime_suspect',**fields))
                        preflight='suspected'
            if preflight is None and (not m.get('provider') or not m.get('reference_id')):
                c.execute("UPDATE works SET state='pending',next_try=0 WHERE id=?",(selected_id,))
                preflight='reset'
            if preflight is None and not c.execute('SELECT 1 FROM metadata_priority WHERE work_id=?',(selected_id,)).fetchone():
                import imdb_archive
                archive=imdb_archive.ACTIVE
                if archive and archive.updated and self.mesh_episode_skip(c,row,archive.updated,self.settings().get('sender_direct_lookup',False)):
                    preflight='remote'
            if preflight is None:
                c.execute('DELETE FROM metadata_priority WHERE work_id=?',(selected_id,))

        if preflight is not None:
            self.record_episode_result(preflight,sender_status='offline_preflight')
            return True

        source=entry['source'] if entry else {}
        imported=broadcaster.imported_episode_evidence(source,m) if entry else None
        sender_candidate=None
        sender_verified=None
        sender_error=False
        sender_deferred=False
        sender_budget=False
        sender_status='no_sender_link' if not imported else 'imported'
        suspicion=None
        config=self.settings()
        # 0.6.41: a dated edition has no episode number on the sender page either. Asking for it used the
        # hourly sender allowance (120) and postponed the same editions again and again (43,648 of 47,529
        # sender claims in the diagnosis of 19.11.2026 ended "sender_deferred").
        if imported and broadcaster.reference(source) and config.get('sender_direct_lookup',False) and edition_role!='edition':
            try:
                info=broadcaster.lookup_limited(source)
                if info:
                    candidate=broadcaster.candidate(source,m,info)
                    import matching,video_causality
                    if candidate:
                        video_causality.annotate(source,candidate)
                        if candidate.get('video_role_needs_review'):suspicion=candidate
                    if candidate and not matching.issues(m,candidate):
                        sender_candidate=candidate
                        sender_status='sender_item' if candidate.get('sender_item_verified') else 'sender_series'
                        if candidate.get('sender_item_verified') and candidate.get('episode_verified'):
                            sender_verified=catalog.auto_choice(m,[candidate])
                    else:sender_status='sender_conflict'
                else:sender_status='sender_not_found'
            except broadcaster.BudgetExhausted:
                # 0.6.44: the hourly allowance is spent, the sender is fine. The IMDb archive decides now;
                # an unconfirmed work comes back in a week, when the allowance may reach it.
                sender_budget=True
                sender_status='sender_budget'
            except broadcaster.Unavailable:
                sender_deferred=True
                sender_status='sender_deferred'
            except Exception as exc:
                diagnostics.error('episode_sender_lookup_failed',exc,work_id=selected_id)
                sender_error=True
                sender_status='sender_error'

        import imdb_archive
        archive=imdb_archive.ACTIVE
        imdb_verified=None;imdb_error=False
        imdb_without_episodes=False;evidence=None
        if not sender_verified and entry and archive and archive.updated:
            try:
                evidence=archive.episode_evidence(source,m)
                candidates=evidence['candidates']
                import video_causality
                for candidate in candidates:
                    video_causality.annotate(source,candidate)
                    if candidate.get('video_role_needs_review'):suspicion=candidate
                if not suspicion:imdb_verified=catalog.auto_choice(m,candidates)
                # IMDb lists no episode at all for this series (typical for
                # magazines and news editions): no sibling can be found there
                # before the next archive update.
                imdb_without_episodes=not evidence['series_with_episodes']
            except Exception as exc:
                diagnostics.error('episode_local_lookup_failed',exc,work_id=selected_id)
                imdb_error=True
        verified=None if suspicion else (sender_verified or imdb_verified)
        with self.db() as c:
            current=c.execute('SELECT meta,state FROM works WHERE id=?',(selected_id,)).fetchone()
            if not current or current['state']!='identified' or current['meta']!=original:return True
            if verified and verified.get('episode_match')=='date' and self.same_date_editions(c,row['show_key'],selected_id,source):
                # Two editions on the same day (e.g. 18:00 and 19:30) cannot both be IMDb's single
                # "Episode dated …"; neither is matched automatically.
                verified=None
            if verified and verified.get('episode_verified'):
                verified.update(state='auto_matched',
                    reason='Originalsender: Folge eindeutig bestätigt' if sender_verified
                           else 'IMDb-Episode zur erkannten Serie eindeutig bestätigt')
                dest=catalog.save_metadata(c,selected_id,verified,'matched') or selected_id
                outcome='matched'
                still=c.execute('SELECT state FROM works WHERE id=?',(selected_id,)).fetchone()
                if dest==selected_id and still and still['state']=='identified':
                    # 0.6.314 (Kurzdiagnose M4 0.6.313: 9.709× catalog_episode_merge_blocked für 4 Folgen in 6 min): save_metadata
                    # hat die Zusammenführung gesperrt (episode_holder_conflict, 0.6.298) – das Werk bleibt 'identified' und
                    # damit in der Folgen-Warteschlange. Ohne neuen Termin war es sofort wieder fällig (Endlosschleife seit
                    # 0.6.298, sichtbar erst mit den getrennten Werken aus 0.6.306). Jetzt ruht es wie „Folgen passen nicht“.
                    outcome='holder_conflict'
                    c.execute("""UPDATE episode_queue SET attempts=attempts+1,
                        last_outcome=?,next_try=?,updated=? WHERE work_id=?""",
                        (outcome,time.time()+catalog.EPISODE_HOLDER_REST,time.time(),selected_id))
                else:
                    # 0.6.56: the other systems of the Verbund take over the confirmed episode.
                    providers=[m['provider']] if m.get('provider') in ('TMDB','TVDB','OMDb') else []
                    for wid in sorted({selected_id,*catalog.origin_ids(c,dest)}):
                        if wid!=selected_id and mesh_origin_separate(c,wid,dest):continue
                        self.mesh_publish(c,'match.result',wid,dest,'matched',dict(verified),providers)
            else:
                enriched=dict(m)
                if suspicion:
                    for key in ('video_role','video_role_reason','video_role_evidence',
                                'source_duration_seconds','source_runtime_source',
                                'expected_runtime_seconds','expected_runtime_source'):
                        if suspicion.get(key) is not None:enriched[key]=suspicion[key]
                    enriched['video_role_needs_review']=True
                    enriched['episode_verified']=False
                    enriched['reason']='Serie erkannt, diese Videodatei ist möglicherweise nur ein Kurzformat'
                    fields=dict(work_id=selected_id,actual=enriched.get('source_duration_seconds'),
                                expected=enriched.get('expected_runtime_seconds'),role=enriched.get('video_role'))
                    self.after_commit(lambda:diagnostics.event('episode_runtime_suspect',**fields))
                if imported:
                    # Offer identity is NOT a verified episode number.
                    for field in ('sender_provider','sender_page_id','sender_evidence','sender_episode_title'):
                        if imported.get(field):enriched[field]=imported[field]
                if sender_candidate and sender_candidate.get('sender_item_verified'):
                    enriched.update(sender_item_verified=True,sender_evidence='original_sender_page')
                    for field in ('broadcast','series_description'):
                        if sender_candidate.get(field):enriched[field]=sender_candidate[field]
                    if not enriched.get('description') and sender_candidate.get('description'):
                        enriched['description']=sender_candidate['description']
                    sender_status='sender_item'
                if enriched!=m:
                    c.execute('UPDATE works SET meta=?,updated=? WHERE id=?',
                              (json.dumps(enriched),time.time(),selected_id))
                if suspicion:
                    outcome='suspected'
                    delay=0
                elif (edition_role=='edition' and archive and archive.updated and not imdb_error
                      and catalog.mark_recurring_edition(c,row,enriched,source,'edition')):
                    outcome='edition'
                    delay=0
                elif (imdb_without_episodes and not imdb_error and not sender_candidate and not sender_error
                      and entry and catalog.clip_sendung_offer(enriched,source)
                      and catalog.clip_sendung_show(c,row['show_key'],selected_id)
                      and catalog.mark_recurring_edition(c,row,enriched,source,'segment','clip_sendung_v0683')):
                    # 0.6.83: a short clip of a Sendung that publishes almost only clips and has no IMDb episode list
                    # (Hallo Niedersachsen) is a contribution, not an episode „ohne Treffer“.
                    outcome='segment'
                    delay=0
                elif (imdb_without_episodes and not imdb_error and not sender_candidate and entry
                      and m.get('sendung_suggestion_v0688')
                      and catalog.refile_sendung_suggestions(c,row['show_key'],m.get('provider'),m.get('reference_id'))):
                    # 0.6.92: filed by 0.6.88 as Folge of a suggested Sendung that IMDb lists without episodes
                    # (Sportpanorama, Euromaxx …): the whole Sendung becomes contributions instead of „ungeklärt“.
                    outcome='sendung'
                    delay=0
                    # 0.6.108 (Mac-Prüfung 0.6.97 B2 nicht messbar): every such refiling is visible in the protocol
                    refiled=dict(show=m.get('title',''),provider=m.get('provider'),reference=m.get('reference_id'))
                    self.after_commit(lambda:diagnostics.event('episode_sendung_without_episodes',**refiled))
                elif sender_deferred or sender_error or imdb_error or not (archive and archive.updated):
                    outcome='retry'
                    delay=3600
                    if sender_deferred and imported:
                        delay=max(delay,broadcaster.automated_retry_at(imported['sender_provider'])-time.time())
                    if not (archive and archive.updated):
                        # 0.6.65: name the reason in the diagnosis (Mac-Gegenprüfung 0.6.58: 3,124 silent postponements)
                        self.after_waiting_archive=getattr(self,'after_waiting_archive',0)
                        if time.time()-self.after_waiting_archive>3600:
                            self.after_waiting_archive=time.time()
                            state='missing' if not archive else 'not_ready'
                            self.after_commit(lambda:diagnostics.event('episode_waiting_for_imdb_archive',level='WARNING',archive=state))
                    delay=max(60,min(6*3600,delay))
                else:
                    outcome='unresolved'
                    delay=7*86400 if sender_budget else 30*86400
                    # 0.6.279: nach 3 Versuchen ruhen statt kreisen („Sendung erkannt, keine DB-Folge“ / „Folgen passen nicht“)
                    rest=None if sender_budget else catalog.episode_rest(c,selected_id,row['show_key'],enriched,imdb_without_episodes)
                    if rest:outcome,delay=rest
                c.execute("""UPDATE episode_queue SET attempts=attempts+1,
                    last_outcome=?,next_try=?,updated=? WHERE work_id=?""",
                    (outcome,time.time()+delay,time.time(),selected_id))
                if outcome=='edition':
                    # Siblings share series and IMDb answer: without IMDb episodes no edition can match.
                    self.classify_sibling_editions(c,row['show_key'],m,selected_id,allow_editions=imdb_without_episodes)
                elif outcome=='segment':
                    self.classify_sibling_editions(c,row['show_key'],m,selected_id,allow_editions=False,clip_sendung=True)
                if outcome in ('unresolved',*catalog.EPISODE_REST_OUTCOMES):
                    self.after_commit(lambda:self.sample_unresolved(m,source,evidence))
                    self.mesh_episode_publish(c,selected_id,time.time()+delay,archive.updated,config.get('sender_direct_lookup',False))
                if outcome in ('unresolved',*catalog.EPISODE_REST_OUTCOMES) and imdb_without_episodes:
                    # 0.6.113: siblings 0.6.88 filed as Folge of this suggested Sendung become its contributions, even when
                    # the work searched here does not carry the marker (before, they were parked for 30 days with the rest).
                    siblings=catalog.refile_sendung_suggestions(c,row['show_key'],m.get('provider'),m.get('reference_id')) if not imdb_error and not sender_candidate else 0
                    if siblings:
                        refiled=dict(show=m.get('title',''),provider=m.get('provider'),reference=m.get('reference_id'),works=siblings,via='sibling')
                        self.after_commit(lambda:diagnostics.event('episode_sendung_without_episodes',**refiled))
                    # counted as episode_series_deferred ("Ohne IMDb-Folgenliste verschoben") after the commit
                    self.defer_series_without_episodes(c,row['show_key'],m,selected_id,config,archive.updated)
                if evidence and evidence.get('series_with_episodes') and not imdb_error:
                    # 0.6.88: IMDb lists episodes for this series now; siblings resting without an episode list come back.
                    released=catalog.release_no_episode_siblings(c,row['show_key'],m.get('provider'),m.get('reference_id'))
                    if released:self.after_commit(lambda:diagnostics.event('episode_siblings_released',title=m.get('title',''),works=released))
        self.record_episode_result(outcome,imported=bool(imported),
                                   sender_verified=bool(sender_verified),
                                   sender_item=bool(sender_candidate and sender_candidate.get('sender_item_verified')),
                                   sender_deferred=sender_deferred,
                                   sender_status=sender_status,sender_budget=sender_budget)
        return True

    def _metadata_once_claimed(self,selected_id):
        config=self.settings()
        if not config.get('auto_metadata',True):return False
        with self.db() as c:
            row=c.execute('SELECT * FROM works WHERE id=?',(selected_id,)).fetchone()
            if not row or row['state'] in ('manual','matched','format'):return False
            wid=row['id'];original=row['meta'];m=json.loads(original);entry=catalog.item(c,row)
            catalog.focus_take(c,row['show_key'])
            # A result from another instance arrived before this work was imported here.
            if self.mesh_adopt_stored(c,row):return True
            # Explicit user priority is stronger than automatic broadcaster
            # categorization, even when this is a known daily news programme.
            priority=c.execute('SELECT 1 FROM metadata_priority WHERE work_id=?',(wid,)).fetchone()
            if entry and not priority and catalog.mark_explicit_extra(c,row,entry['source']):
                diagnostics.event('video_extra_classified',work_id=wid,title=entry['source'].get('title',''),
                                  reason='explicit_title')
                self.metadata_state(phase='result',title=entry['source'].get('title',''),
                                    outcome='format',from_cache=True,seconds=0)
                return True
            if entry and not priority and catalog.mark_news_format(c,row,entry['source']):
                self.news_shortcuts+=1
                if self.news_shortcuts==1 or self.news_shortcuts%250==0:
                    diagnostics.event('news_format_shortcut',total=self.news_shortcuts,
                                      title=m.get('title',''),providers_skipped=True)
                # This is NOT a provider check; never inflate real recognition
                # throughput or the first-pass ETA with format classifications.
                if self.news_shortcuts==1 or self.news_shortcuts%50==0:
                    self.metadata_state(phase='result',title=entry['source'].get('topic') or m['title'],
                                        outcome='format',from_cache=True,
                                        providers=[],provider_checks=[],seconds=0)
                return True
            # A uniquely identified series is already stored locally. Reuse its
            # identity for the next unnumbered episode, and ask IMDb Offline only
            # for explicit episode evidence. Manually prioritized works still
            # run the normal full provider chain.
            numbered=isinstance(m.get('season'),int) and isinstance(m.get('episode'),int)
            if entry and not priority and not numbered and row['state'] in ('pending','retry','review','identified'):
                known=catalog.series_template_candidate(c,row,entry['source'])
                if known and catalog.foreign_identity(known,entry['source'].get('channel'),entry['source'].get('title')):known=None   # 0.6.338
                # 0.6.190 (Probe 06188 C: 271 Werke „deep und deutlich“ … blieben bei der Sender-Kennung): auch die
                # Serienvorlage tritt der Datenbank-Reihe gleichen Namens und Themas bei (wie prefer_database_series unten)
                joined=catalog.prefer_database_series(c,known,entry['source']) if known else None
                if joined:known=joined
                if known:
                    import imdb_archive
                    verified=None
                    if imdb_archive.ACTIVE and imdb_archive.ACTIVE.updated:
                        try:
                            # Same rule as the episode queue: the learned series
                            # identity stays, IMDb only adds the episode.
                            import video_causality
                            local=imdb_archive.ACTIVE.episode_evidence(entry['source'],known)['candidates']
                            for candidate in local:video_causality.annotate(entry['source'],candidate)
                            verified=catalog.auto_choice(known,local)
                        except Exception as e:diagnostics.error('series_template_imdb_failed',e,work_id=wid)
                    if verified:
                        verified.update(state='auto_matched',reason='Serienvorlage und IMDb-Episode eindeutig bestätigt')
                        dest=catalog.save_metadata(c,wid,verified,'matched')
                        outcome='matched'
                        still=c.execute('SELECT state FROM works WHERE id=?',(wid,)).fetchone()
                        if (dest or wid)==wid and still and still['state']=='identified':
                            dest=wid;outcome='identified'      # 0.6.314: Zusammenführung gesperrt – ruht wie ein erkanntes Werk
                    elif row['state']=='identified' and m.get('provider')==known.get('provider') and m.get('reference_id')==known.get('reference_id'):
                        dest=wid;outcome='identified'
                    else:
                        dest=catalog.save_metadata(c,wid,known,'identified') or wid
                        outcome='identified'
                    if outcome=='identified':
                        c.execute('UPDATE works SET next_try=? WHERE id=?',(time.time()+30*86400,dest))
                    c.execute('UPDATE works SET attempts=MAX(attempts,1) WHERE id=?',(dest,))
                    self.record_check(row['attempts']==0,from_template=True,outcome=outcome)
                    self.metadata_state(phase='result',title=known['title'],outcome=outcome,
                                        provider_checks=[],from_cache=True,series_template=True,
                                        candidates=1 if verified else 0,warnings=[],seconds=0)
                    return True
            c.execute('UPDATE works SET next_try=?,attempts=attempts+1 WHERE id=?',(time.time()+3600,wid));c.execute('DELETE FROM metadata_priority WHERE work_id=?',(wid,))
        if not entry:return False
        providers=[p for p,k in [('TMDB','tmdb'),('TVDB','tvdb'),('OMDb','omdb')] if config.get(k) and (k!='omdb' or not metadata.omdb_status(config[k])['paused'])] or ['Wikidata (ohne API-Schlüssel)']
        self.metadata_state(phase='checking',title=m['title'],work_id=wid,providers=providers)
        started=time.monotonic()
        try:
            ck=catalog.digest(json.dumps(['v0531',metadata.SEARCH_REV,metadata.query_title(m['title']),config.get('imdb_generation'),m['title'],m['kind'],m.get('year'),m.get('season'),m.get('episode'),m.get('episode_title'),entry['source'].get('title'),entry['source'].get('topic'),entry['source'].get('duration'),config.get('tmdb'),config.get('omdb'),config.get('tvdb'),config.get('tvdb_pin')],sort_keys=True))
            with self.db() as c:cached=c.execute('SELECT payload FROM metadata_cache WHERE id=? AND checked>?',(ck,time.time()-86400)).fetchone()
            if cached and not priority:result=json.loads(cached[0])
            else:
                # Shared provider concurrency cap avoids overwhelming sender APIs.
                with self.provider_slots:
                    result=core.candidates(entry['source'],m,{**config,'_force_provider_refresh':bool(priority)})
                if not result['warnings'] and not result.get('deferred_providers'):self.cache_result(ck,result)
            # 0.6.84: a portal („Planet Schule“ at TVDB/ARD) is never the automatic identity of a programme; it stays a suggestion.
            usable=[x for x in result['candidates'] if not catalog.portal_identity(x,entry['source'].get('topic'))]
            # 0.6.338 (Björn 9.12.): als fremd bekannte Kennungen (nano → Telenovela „Nano“) sind für diesen Sender kein Kandidat
            usable=[x for x in usable if not catalog.foreign_identity(x,entry['source'].get('channel'),entry['source'].get('title'))]
            judged=catalog.match_meta(m,entry['source'])
            usable=catalog.runtime_explained(judged,entry['source'],usable)   # 0.6.181: Mehrteiler-Teil, TV-Fassung
            usable=catalog.director_explained(judged,entry['source'],usable)   # 0.6.341: Regie stimmt, Jahr des Senders weicht ab
            usable=catalog.spelling_explained(judged,entry['source'],usable)   # 0.6.353: derselbe Film, nur anders geschrieben
            usable=catalog.film_named_series(judged,entry['source'],usable)   # 0.6.341: „Film von …“ ist keine gleichnamige Serie
            usable=catalog.short_film_year(judged,entry['source'],usable)   # 0.6.344: Kurzfilm, Datenbank nennt das Folgejahr
            usable=catalog.series_guards(judged,entry['source'],usable)   # 0.6.346: Sendeplatz, kurze Serie gegen langes Video
            usable=catalog.sendung_film(judged,entry['source'],usable)   # 0.6.361: Beitrag einer Sendung ist kein gleichnamiger Film
            usable=catalog.counted_parts_film(judged,entry['source'],usable)   # 0.6.380: „(3/10)“ ist eine Folge, kein Film
            chosen=catalog.auto_choice(judged,usable);recognized=chosen or catalog.work_choice(judged,usable)
            # 0.6.336 (BEFUND-06335 H1): eine unvollständige Suche entscheidet nicht gegen gespeicherte Vorschläge eines
            # Anbieters, der diesmal nicht geantwortet hat – das Werk bleibt offen, die Vorschläge bleiben stehen
            rivals=catalog.unanswered_rivals(m,recognized,result)
            if rivals:
                self.quiet_event('catalog_unanswered_rivals',(wid,),title=str(m.get('title') or '')[:90],chosen=recognized.get('reference_id'),
                                 rivals=[str(r.get('provider'))+':'+str(r.get('reference_id')) for r in rivals][:5])
                chosen=recognized=None
                result=dict(result,candidates=list(result['candidates'])+rivals)
            if not chosen and m.get('kind')=='unknown' and catalog.unknown_multipart(m,entry['source']):
                # 0.6.194 (Mac-Prüfung 0.6.193: „Das weiße Haus am Rhein (2/2)“, „Die Dasslers (2/2)“ – Art unbekannt, nie
                # als Mehrteiler gesucht): ein Spielfilm-langes Werk mit Teilnummer (k/n) wird als Mehrteiler-Teil geprüft
                hit=catalog.miniseries_part(dict(m,kind='movie'),entry['source'])
                if hit:
                    judged,chosen=hit;recognized=chosen
                    diagnostics.event('catalog_reihe_episode',title=str(m.get('title') or '')[:90],series=recognized.get('title'),
                                      season=recognized.get('season'),episode=recognized.get('episode'),reference_id=recognized.get('reference_id'),
                                      verified=True,unknown_kind=True)
            if (not chosen and m.get('kind')=='unknown') or (not recognized and m.get('kind')=='series'):
                # 0.6.365 (BEFUND-06364): „Reihe - Folge“ bei Art unbekannt – nur der strenge Beleg aus dem IMDb-Archiv
                # 0.6.369 (PROBE-06369): ebenso für ein Serienwerk, das sonst ohne jede Zuordnung bliebe
                hit=catalog.reihe_episode(m,entry['source'],strict=True)
                if hit and not hit[1].get('reihe_part_numbered'):   # 0.6.380: Folgetitel + Teilnummer belegt den Teil selbst
                    with self.db() as c:
                        if catalog.reihe_part_twins(c,wid,entry['source'].get('title')):hit=None   # 0.6.379: mehrere Teile, ein Folgetitel
                if hit:
                    judged,chosen=hit;recognized=chosen
                    diagnostics.event('catalog_reihe_episode',title=str(m.get('title') or '')[:90],series=recognized.get('title'),
                                      season=recognized.get('season'),episode=recognized.get('episode'),reference_id=recognized.get('reference_id'),
                                      verified=True,unknown_kind=True)
            if not chosen and m.get('kind')=='movie':
                hit=catalog.reihe_episode(m,entry['source'])   # 0.6.177/0.6.184
                if not hit or hit[1].get('reihe_unverified'):
                    # 0.6.191 (Mac-Prüfung 0.6.190: „Das Sacher – In bester Gesellschaft (1/2)“ nahm die Reihe „In bester
                    # Gesellschaft“ statt der Miniserie): ein bestätigter Mehrteiler geht der bloßen Reihe vor
                    hit=catalog.miniseries_part(m,entry['source']) or hit
                if hit:
                    judged,chosen=hit;recognized=chosen
                    if chosen.get('reihe_unverified'):chosen=None   # 0.6.190: Reihe sicher, Folge ungeprüft → „erkannt“
                    diagnostics.event('catalog_reihe_episode',title=str(m.get('title') or '')[:90],series=recognized.get('title'),
                                      season=recognized.get('season'),episode=recognized.get('episode'),reference_id=recognized.get('reference_id'),
                                      verified=bool(chosen))
            outcome='retry' if result['warnings'] or result.get('deferred_providers') else 'review'
            if not chosen and usable:self.log_film_review(m,entry['source'],judged,usable)
            for write_attempt in range(4):
                try:
                    with self.db() as c:
                        now=c.execute('SELECT meta,state FROM works WHERE id=?',(wid,)).fetchone()
                        if not now or now['meta']!=original or now['state']=='manual':return True
                        joined=catalog.prefer_database_series(c,recognized,entry['source'],verified_ok=True)   # 0.6.183: keine zweite Reihe
                        # 0.6.191 (Mac-Prüfung 0.6.190: Serien matched 33.892 → 33.818 nach dem Beitritt): die Folge wird
                        # in der Datenbank-Reihe gleich nachgeprüft (wie im Vorlagenweg), statt nur „erkannt“ zu bleiben
                        verified=self.join_episode(entry['source'],joined) if joined else None
                        # 0.6.192 (Mac-Prüfung 0.6.191: matched 33.895 → 33.831): eine vom Sender bestätigte Folge tritt nur bei,
                        # wenn IMDb sie in der Reihe bestätigt – sonst bleibt sie unter der Senderkennung erkannt (matched)
                        if joined and recognized.get('episode_verified') and not verified:joined=None
                        solo=bool(recognized and recognized.get('reihe_solo'))
                        if joined:
                            recognized,chosen=joined,None
                            if verified:recognized=chosen=verified
                            diagnostics.event('catalog_sender_series_joined',title=str(joined.get('title') or '')[:90],
                                              reference_id=joined.get('reference_id'))
                        elif not chosen:
                            # 0.6.197 (Mac-Probe Henke’s Corner: 159 Werke unter der funk-Kennung, 3 unter IMDb tt31307530 ohne
                            # IMDb-Folgen): eine ungeprüfte IMDb-Reihe ohne Folgen tritt der Senderreihe gleichen Namens und Themas bei
                            kept=catalog.prefer_sender_series(c,recognized,entry['source'])
                            if kept:
                                recognized=kept
                                diagnostics.event('catalog_sender_series_kept',title=str(kept.get('title') or '')[:90],
                                                  reference_id=kept.get('reference_id'))
                            else:
                                # 0.6.198 (Probe 06198: NDR Info, Forum am Freitag, Berlin und wir!): eine Sendung – eine Kennung
                                led=catalog.prefer_topic_majority(c,recognized,entry['source'])
                                if led:
                                    recognized=led
                                    self.quiet_event('catalog_topic_majority_kept',(led.get('title'),led.get('reference_id')),
                                                     title=str(led.get('title') or '')[:90],reference_id=led.get('reference_id'))
                        if solo and recognized:recognized['reihe_solo']=True   # 0.6.370: auch nach dem Beitritt zur Datenbank-Reihe
                        outcome,dest=self.store_outcome(c,row,entry,m,recognized,chosen,result,outcome)
                        # Only final provider results may be shared; transient errors stay local.
                        if outcome!='retry' and (recognized or not (result['warnings'] or result.get('deferred_providers'))):self.mesh_publish(c,'match.result',wid,dest,outcome,recognized or m,providers)
                    break
                except sqlite3.OperationalError as e:
                    if not sqlite_busy(e) or write_attempt==3:raise
                    self.sqlite_busy_count+=1
                    if self.stop.wait(.15*(write_attempt+1)):raise InterruptedError('Erkennung beendet') from None
            self.record_check(row['attempts']==0,outcome=outcome);self.metadata_state(phase='result',title=recognized['title'] if recognized else m['title'],outcome=outcome,provider_checks=result.get('provider_checks',[]),from_cache=bool(cached),candidates=len(result['candidates']),warnings=result['warnings'],seconds=round(time.monotonic()-started,2),providers=providers)
        except Exception as e:
            diagnostics.error('metadata_failed',e,work_id=wid)
            # A local SQLite lock must not defer an otherwise valid work for an hour.
            delay=30 if sqlite_busy(e) else 3600
            try:
                with self.db() as c:
                    c.execute("UPDATE works SET state='retry',next_try=? WHERE id=?",(time.time()+delay,wid))
                    catalog.set_state(c,'metadata_error',core.safe_error(e))
            except sqlite3.OperationalError as db_error:
                if not sqlite_busy(db_error):raise
                self.sqlite_busy_count+=1
            self.metadata_state(phase='error',title=m['title'],error=core.safe_error(e),providers=providers)
        return True
    def join_episode(self,source,joined):
        """0.6.191: verified IMDb episode of a work that joined a database series (prefer_database_series), else None."""
        import imdb_archive
        if joined.get('provider')!='IMDb Offline' or not (imdb_archive.ACTIVE and imdb_archive.ACTIVE.updated):return None
        try:
            import video_causality
            local=imdb_archive.ACTIVE.episode_evidence(source,joined)['candidates']
            for candidate in local:video_causality.annotate(source,candidate)
            return catalog.auto_choice(joined,local)
        except Exception as e:
            diagnostics.error('join_episode_failed',e);return None
    def cache_result(self,ck,result):
        """0.6.61: the provider cache is only a shortcut. When the database stays locked beyond the busy
        timeout (backup, index build, Verbund import), the fetched result is still stored for the work instead
        of being thrown away with a „metadata_failed“ and fetched again 30 s later (Mac check 20.11.2026)."""
        try:
            with self.db() as c:c.execute('INSERT OR REPLACE INTO metadata_cache VALUES(?,?,?)',(ck,json.dumps(result),time.time()))
            return True
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.sqlite_busy_count+=1;diagnostics.event('metadata_cache_skipped',reason='busy')
            return False
    def video_audit_loop(self):
        # Reads only local catalogue rows, in short persisted transactions.
        import video_backfill
        with self.db() as c:video_backfill.initialize(c)
        while not self.stop.is_set():
            try:
                with self.db() as c:n=video_backfill.audit_batch(c,limit=120)
            except sqlite3.OperationalError as exc:
                if not sqlite_busy(exc):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(.7):return
                continue
            if n==0:
                diagnostics.event('video_audit_complete')
                return
            if self.stop.wait(.12):return

    def reclassify_loop(self):
        processed=0
        while not self.stop.is_set():
            with self.db() as c:n=catalog.reclassify_batch(c)
            if not n:break
            processed+=n;self.reclassification={'phase':'running','processed':processed}
            if processed%10000==0:diagnostics.event('catalog_reclassification',processed=processed)
            if self.stop.wait(.05):return
        self.reclassification={'phase':'complete','processed':processed}
        diagnostics.event('catalog_reclassification_complete',processed=processed)
        self.format_loop()
    def format_loop(self):
        # Contributions of news and magazine formats go under their format instead of into the provider queue.
        assigned=0
        while not self.stop.is_set():
            try:
                with self.db() as c:n,a=catalog.assign_formats(c)
            except sqlite3.OperationalError as e:
                # 0.6.114 (Mac-Prüfung 0.6.113: 4× background_worker_failed „database is locked“ beim Start): a busy
                # database postpones the batch instead of restarting the whole reclassification worker.
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(2):return
                continue
            assigned+=a
            if n:
                if self.stop.wait(.05):return
                continue
            if assigned:diagnostics.event('catalog_formats_assigned',assigned=assigned);assigned=0
            self.merge_year_editions()
            self.unify_show_spelling()
            self.backfill_genres()
            self.ard_kids_hourly()
            self.fernsehserien_hourly()
            self.fs_episodes_hourly()
            self.db_episodes_hourly()
            self.sender_count_hourly()
            self.arte_siblings_hourly()
            self.mark_series_films()
            try:self.film_heals()   # 0.6.138: returns at once after its Merker; waits there for the IMDb archive
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
            self.file_film_trailers()
            gate=getattr(self,'first_format_pass',None)
            if gate is not None:gate.set()
            waiting=self.refile_suggested_sendungen()=='waiting'
            self.unknown_sweep()
            # 0.6.114: an undecided B2 refiling is tried again after 2 minutes, not after an hour
            self.format_wake.wait(REFILE_RETRY if waiting else 3600);self.format_wake.clear()
    def merge_year_editions(self):
        """0.6.117, every format pass: Jahrgänge „<Reihe> <Jahr>“ of a Sendung become one Reihe (catalog.merge_year_editions)."""
        try:
            with self.db() as c:moved,merged=catalog.merge_year_editions(c)
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.sqlite_busy_count+=1;return 0
        if moved:
            diagnostics.event('catalog_year_editions_merged',works=moved,shows=dict(list(merged.items())[:30]))
            catalog.invalidate_listings();catalog.kids_signal_invalidate()
        return moved
    SPELLING_EVERY=6*3600
    def unify_show_spelling(self,force=False):
        """0.6.118, at start and then every 6 h in the format pass: one spelling per Reihe (catalog.unify_show_spelling)."""
        if not force and time.monotonic()-getattr(self,'spelling_at',-1e9)<self.SPELLING_EVERY:return None
        self.spelling_at=time.monotonic()
        try:
            with self.db() as c:changed=catalog.unify_show_spelling(c)
            # 0.6.127: „#BR24 Zeitreise“/„#BR24Zeitreise“ – Reihen, die sich nur in Leerzeichen unterscheiden
            with self.db() as c:spaced=catalog.merge_spacing_variants(c)
            with self.db() as c:spaced.update(catalog.respace_show_titles(c))   # 0.6.128
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.sqlite_busy_count+=1;self.spelling_at=time.monotonic()-self.SPELLING_EVERY+300;return None
        if spaced:
            diagnostics.event('catalog_spacing_variants_merged',titles=len(spaced),samples=dict(list(spaced.items())[:30]))
            catalog.invalidate_listings();catalog.kids_signal_invalidate()
        if changed:
            diagnostics.event('catalog_show_spelling_unified',titles=len(changed),samples=dict(list(changed.items())[:30]))
            catalog.invalidate_listings();catalog.kids_signal_invalidate()
        return changed
    def file_film_trailers(self):
        """0.6.130, every format pass: 3sat film titles with only a trailer (catalog.file_film_trailers)."""
        try:
            with self.db() as c:filed,reopened,samples=catalog.file_film_trailers(c)
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('film_trailers');return None
        if filed or reopened:
            diagnostics.event('catalog_film_trailers_filed',filed=filed,reopened=reopened,samples=samples)
            catalog.invalidate_listings()
        return filed,reopened
    GENRES_EVERY=6*3600
    def backfill_genres(self,force=False):
        """0.6.127, at start and then every 6 h in the format pass: genres for works without any (catalog.backfill_genres)."""
        if not force and time.monotonic()-getattr(self,'genres_at',-1e9)<self.GENRES_EVERY:return None
        self.genres_at=time.monotonic()
        import imdb_archive
        archive=imdb_archive.ACTIVE
        lookup=archive.genres if archive is not None and getattr(archive,'updated',None) and hasattr(archive,'genres') else None
        # 0.6.261 (Björn 1.12.: „warum hat sich … nichts geändert“): Stand des Nachtrags für die Oberfläche
        self.genre_status={**getattr(self,'genre_status',{}),'running':True,'started':time.time()}
        try:
            if self.heal_derived_genres() is None:return None
            if self.undo_genre_backfill() is None:return None
            with self.db() as c:healed=catalog.heal_header_canon(c)
            if healed:diagnostics.event('catalog_header_genres_healed',works=healed)
            cache={};stats={};started=time.monotonic()
            done=self.batched(lambda c,after:catalog.backfill_genres(c,lookup,after,cache=cache,stats=stats),'genre_backfill')
            seconds=round(time.monotonic()-started,1)
            # 0.6.273: Filmwerk „Reihe – Folgentitel“ neben der erkannten Folge (Billy Kuckuck) übernimmt deren Genre
            twins=0
            try:
                with self.db() as c:pairs,twins,tw_samples=catalog.film_episode_genres(c)
                if pairs:diagnostics.event('catalog_film_episode_twins',pairs=pairs,works=twins,samples=tw_samples)
            except Exception as e:diagnostics.error('film_episode_twins_failed',e)
            # 0.6.388: Netzquellen (TMDB, Wikidata, ARD) im Verbund nur auf dem Leitgerät; deren Funde gehen als genre.result an alle
            leads=mesh_leads(self);watch=mesh_genre_watch(self) if leads else None
            tmdb=self.backfill_tmdb_genres() if leads else 0
            try:twins+=self.backfill_sender_series(archive) or 0
            except Exception as e:diagnostics.error('sender_series_genres_failed',e)
            # 0.6.318: erkannter Film einer Filmreihe ohne Genre – nach TMDB, damit eine eigene Angabe vorgeht
            try:
                with self.db() as c:reihe,reihe_samples=catalog.film_series_genres(c)
                if reihe:diagnostics.event('catalog_film_series_genres',works=reihe,samples=reihe_samples);twins+=reihe
            except Exception as e:diagnostics.error('film_series_genres_failed',e)
            # 0.6.262 (Björn 1.12.: Wikipedia/Wikidata und ARD-Sendungsseite als Rückfall): offene Quellen, gedrosselt
            wiki=ard=0
            if leads:
                try:wiki=self.backfill_wikidata_genres()
                except Exception as e:diagnostics.error('wikidata_genres_failed',e)
                try:ard=self.backfill_ard_kids();self.ard_kids_at=time.monotonic()
                except Exception as e:diagnostics.error('ard_kids_failed',e)
            if watch is not None:mesh_genre_publish(self,watch)
            if done and done[0]:
                diagnostics.event('catalog_genres_backfilled',works=done[0],samples=done[1][:10],rules=stats,seconds=seconds)
            if (done and done[0]) or tmdb or wiki or ard or twins:
                catalog.invalidate_listings();catalog.drop_genre_listings();catalog.kids_signal_invalidate()
                for hook in list(AFTER_GENRES):
                    try:hook()
                    except Exception as e:diagnostics.error('after_genres_hook_failed',e)
            if done is not None:
                self.genre_status.update(at=time.time(),works=done[0],tmdb=tmdb or 0,wikidata=wiki or 0,ard=ard or 0,seconds=seconds,
                                         next=time.time()+self.GENRES_EVERY)
            return done
        finally:
            self.genre_status['running']=False
    SENDER_SERIES_RULES='6320'
    def recheck_sender_series(self,archive):
        """0.6.320, einmal (Mac-Befund zu 0.6.318/0.6.319: „Verschollen“, „Das Phantom“, „ANGST“, „Hookline“ bekamen das Genre
        einer gleichnamigen fremden Reihe): jede aus sender_series_ref gefüllte Reihe mit der heutigen, engeren Regel neu
        prüfen; bestätigt sie die Nummer nicht mehr, wird nur dieses nachgetragene Genre wieder genommen."""
        import metadata
        with self.db() as c:
            if catalog.get_state(c,catalog.SENDER_SERIES_RECHECK,False):return 0
            filled=catalog.sender_series_filled(c)
        drops=[]
        for show,_,m,row,ref in filled:
            if self.stop.is_set():return 0
            probe={k:v for k,v in m.items() if k not in ('genres','genre_source','sender_series_ref')}
            try:pick=metadata.sender_series_identity(row,probe,archive)
            except Exception:continue                       # im Zweifel bleibt der Stand
            if not pick or str(pick.get('reference_id') or '')!=ref:drops.append((show,ref))
        with self.db() as c:
            n,samples=catalog.sender_series_retract(c,drops)
            catalog.set_state(c,catalog.SENDER_SERIES_RECHECK,{'checked':len(filled),'retracted':len(drops),'works':n,'at':time.time()})
        diagnostics.event('catalog_sender_series_recheck',checked=len(filled),retracted=len(drops),works=n,samples=samples)
        if n:catalog.invalidate_listings();catalog.drop_genre_listings()
        return n
    def backfill_sender_series(self,archive=None,work_shows=None):
        """0.6.318: Genre der eindeutigen IMDb-Reihe für Reihen, deren Folgen über die ARD-/ZDF-Seite zugeordnet sind
        (catalog.sender_series_candidates, metadata.sender_series_identity). Nur lokales Archiv, kein Netz."""
        import imdb_archive,metadata
        archive=archive or imdb_archive.ACTIVE
        stamp=str(getattr(archive,'updated','') or '') if archive is not None else ''
        if not stamp:return 0
        stamp+='|'+self.SENDER_SERIES_RULES        # 0.6.320: nach einer Regeländerung fragt derselbe Archivstand noch einmal
        if work_shows is not None and not work_shows:return 0
        if work_shows is None:
            try:self.recheck_sender_series(archive)
            except Exception as e:diagnostics.error('sender_series_recheck_failed',e)
        with self.db() as c:todo=catalog.sender_series_candidates(c,stamp,shows=work_shows)
        if not todo:return 0
        answers={};started=time.monotonic()
        for show,_,m,row in todo:
            if self.stop.is_set():break
            try:answers[show]=metadata.sender_series_identity(row,m,archive)
            except Exception:answers[show]=None
        with self.db() as c:n,samples=catalog.apply_sender_series(c,answers,stamp)
        diagnostics.event('catalog_sender_series_genres',works=n,asked=len(answers),found=sum(1 for v in answers.values() if v),
                          samples=samples,seconds=round(time.monotonic()-started,1))
        return n
    # 0.6.260 (BEFUND-06259: 143 offene Kennungen hätten ~4 Läufe à 6 h gebraucht): 200 je Lauf, 0,3 s Abstand (~1 min)
    TMDB_GENRE_BATCH=200
    def backfill_tmdb_genres(self,fetch=None,pause=0.3):
        """0.6.258: Genres für Werke mit TMDB-Kennung ohne Genre bei TMDB nachfragen (mit Björns TMDB-Zugang, höchstens
        TMDB_GENRE_BATCH Kennungen je Lauf, jede höchstens alle 30 Tage). Keine Datenbankverbindung während der Abrufe."""
        key=str((self.settings() or {}).get('tmdb') or '')
        if not key:return 0
        with self.db() as c:todo=catalog.tmdb_genre_candidates(c,self.TMDB_GENRE_BATCH)
        if not todo:return 0
        import core
        fetch=fetch or core.tmdb
        answers={};started=time.monotonic()
        for _,_,path in todo:
            if self.stop.is_set():break
            try:data=fetch(path,key)
            except Exception:answers[path]=None;continue
            answers[path]=[str(g.get('name') or '') for g in (data or {}).get('genres') or [] if isinstance(g,dict)]
            if pause and self.stop.wait(pause):break
        with self.db() as c:n,samples=catalog.apply_tmdb_genres(c,answers)
        if answers:diagnostics.event('catalog_genres_tmdb',works=n,asked=len(answers),samples=samples[:10],seconds=round(time.monotonic()-started,1))
        return n
    # 0.6.262: Wikidata über Kennung – je Lauf höchstens 600 Kennungen in Stapeln zu 120, 2 s Abstand; Netzfehler → Pause
    WIKIDATA_GENRE_LIMIT=600
    def backfill_wikidata_genres(self,fetch=None,pause=2.0,work_ids=None):
        """Genre/Regie/Drehbuch/Reihe/Wikipedia-Link aus Wikidata für Werke ohne Genre mit TMDB-/IMDb-/Wikidata-Kennung
        (genre_sources). Keine Datenbankverbindung während der Abrufe; ein Stapel, der scheitert, wird nicht gemerkt."""
        import genre_sources
        # 0.6.272 (Koordinator 2.12.): die Pause nach 429/Fehler gilt auch für den Knopf – kein Abruf, solange Wikidata drosselt
        if time.time()<getattr(self,'wikidata_pause_until',0):return 0
        with self.db() as c:todo=genre_sources.candidates(c,self.WIKIDATA_GENRE_LIMIT,work_ids=work_ids)
        if not todo:return 0
        fetch=fetch or (lambda prop,ids:genre_sources.fetch(prop,ids,version.VERSION))
        groups={}
        for (prop,ref),kind in todo.items():groups.setdefault(prop,[]).append(ref)
        asked={};answers={};failed=0;started=time.monotonic()
        for prop,refs in groups.items():
            for i in range(0,len(refs),genre_sources.BATCH):
                if self.stop.is_set():break
                if time.time()<self.wikidata_pause_until:failed+=1;break   # anderer Lauf bekam inzwischen 429
                chunk=refs[i:i+genre_sources.BATCH]
                try:found=genre_sources.parse(fetch(prop,chunk))
                except Exception as e:
                    # 0.6.272: Retry-After des Dienstes achten (Sekunden), mindestens eine Stunde
                    after=str(getattr(getattr(e,'headers',None),'get',lambda *_:'')('Retry-After','') or '').strip()
                    failed+=1;self.wikidata_pause_until=time.time()+max(3600,min(int(after),86400) if after.isdigit() else 0)
                    diagnostics.event('wikidata_genres_unavailable','WARNING',reason=str(e)[:160]);break
                answers.update(found)
                for ref in chunk:asked[(prop,ref)]=todo[(prop,ref)]
                if pause and self.stop.wait(pause):break
            if failed:break
        if not asked:return 0
        with self.db() as c:n,touched,samples=genre_sources.apply(c,asked,answers)
        diagnostics.event('catalog_genres_wikidata',works=n,touched=touched,asked=len(asked),objects=len(answers),
                          samples=samples[:10],seconds=round(time.monotonic()-started,1))
        return n
    # 0.6.262: ARD-Kinderkennzeichen – je Lauf höchstens 60 Seiten im Stundenlimit von broadcaster (Zweck „genres“)
    ARD_KIDS_LIMIT=60
    # 0.6.265 (Björn 1.12. 22:44: fernsehserien.de freigegeben, rein privat): Reihen-Genre und Folgenliste, stündlich höchstens
    # FS_SHOWS Reihen (je 1–3 Seiten, 3 s Abstand, Stundenlimit im Modul), abschaltbar (Einstellung „fernsehserien“)
    FS_EVERY=3600;FS_SHOWS=50
    def fernsehserien_hourly(self,force=False):
        if not force and not mesh_leads(self):return None   # 0.6.388: im Verbund nur das Leitgerät
        if not force and time.monotonic()-getattr(self,'fs_at',-1e9)<self.FS_EVERY:return None
        self.fs_at=time.monotonic()
        if (self.settings() or {}).get('fernsehserien',True) is False:return None
        watch=mesh_genre_watch(self)
        try:n=self.backfill_fernsehserien()
        except Exception as e:
            diagnostics.error('fernsehserien_failed',e);return None
        if watch is not None and n:mesh_genre_publish(self,watch)
        if n:
            catalog.invalidate_listings();catalog.drop_genre_listings();catalog.kids_signal_invalidate()
            for hook in list(AFTER_GENRES):
                try:hook()
                except Exception as e:diagnostics.error('after_genres_hook_failed',e)
        return n
    def backfill_fernsehserien(self,opener=None,limit=None,shows=None):
        """Reihen mit Folgen ohne Genre: Seite auf fernsehserien.de (Zwischenspeicher), Abgleich über Name, Sender und Jahre;
        angenommen → Genre für alle genrelosen Folgen, Folgen mit eindeutig gleichem Titel bekommen die Folgenangabe.
        Keine Datenbankverbindung während der Abrufe. Returns Zahl der Werke mit neuem Genre."""
        import fernsehserien as fs
        with self.db() as c:todo=catalog.fs_candidates(c,limit or self.FS_SHOWS,fs.FOUND_DAYS,fs.MISSING_DAYS,shows=shows)
        if not todo:return 0
        results=[];outcomes={};started=time.monotonic();paused=''
        for cand in todo:
            if self.stop.is_set():break
            try:
                path,info=fs.series_page(self.root,cand['title'],opener,self.stop)
                ok,why=fs.judge(info,cand['title'],cand['channels'],cand['years'])
                episodes=fs.guide(self.root,path,opener,self.stop) if ok and info.get('guide') else []
            except fs.Paused as e:
                paused=str(e);break
            outcome='ok' if ok else ('keine Seite' if not info else 'prüfen')
            outcomes[outcome]=outcomes.get(outcome,0)+1
            results.append((cand,path,info if ok else None,why,episodes))
        self.fs_last_paused=paused;self.fs_last_outcomes=outcomes
        if not results:
            if paused:diagnostics.event('fernsehserien_paused','WARNING',reason=paused[:120])
            return 0
        with self.db() as c:n,matched,samples=catalog.fs_apply(c,results,fs.SOURCE)
        # 0.6.295 (Air-Diagnose 8.12. D1): Summe der Runde als eigenes Feld, nicht am ersten Beispiel
        replaced=samples[0].pop('ersetzt_gesamt',0) if samples else 0
        diagnostics.event('catalog_genres_fernsehserien',works=n,episodes=matched,shows=len(results),outcomes=outcomes,replaced=replaced,
                          paused=paused[:120],samples=samples[:15],seconds=round(time.monotonic()-started,1))
        return n
    # 0.6.279 (Koordinator 2.12., Probe fs_folgen): Folgen echter Serien, deren Datenbank-Folgentitel nicht passen, über den
    # Episodenführer von fernsehserien.de bestätigen (Titel + Erstausstrahlung ±1 Tag, eindeutig). Erst nach Björns Ja:
    # Einstellung „fs_episodes“ (Standard aus) und „fernsehserien“ an; höchstens catalog.FS_EPISODE_SHOWS_PER_DAY Sendungen je Tag.
    def fs_episodes_hourly(self,force=False,opener=None,archive=None):
        if not force and not mesh_leads(self):return None   # 0.6.388: im Verbund nur das Leitgerät
        if not force and time.monotonic()-getattr(self,'fs_ep_at',-1e9)<self.FS_EVERY:return None
        self.fs_ep_at=time.monotonic()
        config=self.settings() or {}
        # 0.6.281 (Björn 7.12. „ja ich stimme zu“): Testlauf an, solange „fs_episodes“ nicht ausdrücklich aus ist
        if config.get('fs_episodes',True) is False or config.get('fernsehserien',True) is False:return None
        try:return self.backfill_fs_episodes(opener=opener,archive=archive)
        except Exception as e:
            diagnostics.error('fs_episodes_failed',e);return None

    # 0.6.282: Folgenlisten von TVDB/TMDB über die Kennung für ruhende Folgen (catalog.db_episode_*). Einstellung „db_episodes“
    # (Standard an), nur mit hinterlegtem Schlüssel und automatischem Abgleich; höchstens DB_SHOWS Sendungen je Stunde.
    DB_SHOWS=12
    DB_TRIES=2;DB_RETRY_WAIT=5;DB_NET_FAILS=3   # 0.6.304: Netzfehler – Sendung einmal wiederholen, nach 3 Sendungen in Folge Lauf beenden
    def db_episodes_hourly(self,force=False,fetch=None,find=None,archive=None,now=None):
        if not force and not mesh_leads(self):return None   # 0.6.388: im Verbund nur das Leitgerät
        if not force and time.monotonic()-getattr(self,'db_ep_at',-1e9)<self.FS_EVERY:return None
        self.db_ep_at=time.monotonic()
        config=self.settings() or {}
        if config.get('db_episodes',True) is False or config.get('auto_metadata',True) is False:return None
        providers={p for p,k in (('TVDB','tvdb'),('TMDB','tmdb'),('IMDb Offline','tmdb')) if config.get(k)}
        if not providers:return None
        try:return self.backfill_db_episodes(config,providers,fetch,find,archive,now)
        except Exception as e:
            diagnostics.error('db_episodes_failed',e);return None

    def backfill_db_episodes(self,config,providers,fetch=None,find=None,archive=None,now=None):
        import imdb_archive
        now=time.time() if now is None else now
        today=time.strftime('%Y-%m-%d',time.localtime(now))
        fetch=fetch or (lambda provider,ref:metadata.series_episode_list(provider,ref,config))
        find=find or (lambda imdb:metadata.tmdb_tv_for_imdb(imdb,config))
        with self.db() as c:
            used=(catalog.get_state(c,'db_episode_day',{}) or {}).get(today,0)
            left=catalog.DB_EPISODE_SHOWS_PER_DAY-int(used)-mesh_budget_used(self,'db',today)   # 0.6.388: Budget gilt für den Verbund
            todo=catalog.db_episode_candidates(c,min(left,self.DB_SHOWS),providers,now) if left>0 else []
        if not todo:return None
        archive=archive if archive is not None else imdb_archive.ACTIVE
        out={'shows':0,'confirmed':0,'checked':0};stopped='';started=time.monotonic();failed_in_row=0
        for cand in todo:
            if self.stop.is_set():break
            provider=cand['provider']
            for attempt in range(self.DB_TRIES):
                try:
                    list_ref=''
                    if provider=='IMDb Offline':
                        list_ref=find(cand['ref'])
                        episodes,complete=fetch('TMDB',list_ref) if list_ref else ([],False)
                    else:
                        list_ref=cand['ref'];episodes,complete=fetch(provider,list_ref)
                    error=None;break
                except Exception as e:
                    error=e
                    # 0.6.304 (BEFUND-06303 H2): einzelner Netzfehler – dieselbe Sendung nach kurzer Pause noch einmal
                    if not _transient(e) or attempt+1>=self.DB_TRIES or self.stop.wait(self.DB_RETRY_WAIT):break
            if error is not None:
                e=error
                # 0.6.294 (BEFUND-06293 H2): „nicht gefunden“ (HTTP 404) betrifft nur diese Kennung – als „keine Folgenliste“
                # vermerken und weitermachen; sonst hielt jeder Tageslauf an derselben Sendung an
                if _not_found(e):
                    list_ref,episodes,complete=(list_ref if provider!='IMDb Offline' else ''),[],False
                elif _transient(e) and failed_in_row+1<self.DB_NET_FAILS:
                    # 0.6.304: Netzfehler auch nach Wiederholung – Sendung bleibt ungeprüft (nächster Lauf), der Lauf geht weiter
                    failed_in_row+=1;out['network_skipped']=out.get('network_skipped',0)+1;continue
                else:
                    # Anbieter gestört, Netz mehrfach hintereinander weg oder Kontingent erschöpft: Sendung bleibt ungeprüft, der Lauf endet
                    stopped=core.safe_error(e)[:120];break
            failed_in_row=0
            with self.db() as c:
                confirmed=[]
                counts=catalog.db_episode_apply(c,cand,episodes,complete,list_ref,now,archive,confirmed)
                mesh_publish_confirmed(self,c,confirmed)
                day=catalog.get_state(c,'db_episode_day',{}) or {}
                catalog.set_state(c,'db_episode_day',{today:int(day.get(today,0))+1})
            out['shows']+=1
            for k,v in counts.items():out[k]=out.get(k,0)+v
        diagnostics.event('db_episodes',shows=out['shows'],confirmed=out['confirmed'],checked=out['checked'],stopped=stopped,
                          reasons={k:v for k,v in out.items() if k not in ('shows','confirmed','checked')},
                          seconds=round(time.monotonic()-started,1))
        if out['confirmed']:self.episode_last_count=(0,)+tuple(self.episode_last_count[1:])
        if stopped:out['stopped']=stopped
        return out

    def sender_count_hourly(self,force=False):
        """0.6.325: Folgen mit Staffel-/Folgenangabe des Senders unter ihrer Sendung ablegen (catalog.sender_count_plan) – nur
        mit eingeschalteter Einstellung sender_count (Standard aus, bis Björn entschieden hat)."""
        if not force and time.monotonic()-getattr(self,'sender_count_at',-1e9)<self.FS_EVERY:return None
        self.sender_count_at=time.monotonic()
        if (self.settings() or {}).get('sender_count',False) is not True:return None
        try:
            with self.db() as c:
                plan=catalog.sender_count_plan(c)
                n=catalog.sender_count_apply(c,plan) if plan['works'] else 0
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('sender_count');return None
        except Exception as e:
            diagnostics.error('sender_count_failed',e);return None
        if n:
            diagnostics.event('catalog_sender_count_filed',works=n,shows=len(plan['shows']),skipped=plan['skipped'])
            catalog.invalidate_listings()
        return n
    def arte_siblings_hourly(self,force=False):
        """0.6.350: offene ARTE-Sprachfassungen übernehmen die Kennung der erkannten Fassung mit gleicher Programmnummer
        (catalog.arte_sibling_plan). Stündlich, weil die Fassungen zu verschiedenen Zeiten erkannt werden."""
        if not force and time.monotonic()-getattr(self,'arte_siblings_at',-1e9)<self.FS_EVERY:return None
        self.arte_siblings_at=time.monotonic()
        try:
            with self.db() as c:n=catalog.adopt_arte_siblings(c,diagnostics.event)
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.busy('arte_siblings');return None
        except Exception as e:
            diagnostics.error('arte_siblings_failed',e);return None
        if n:catalog.invalidate_listings()
        return n
    def sender_count_preview(self):
        with self.db() as c:
            plan=catalog.sender_count_plan(c);over=catalog.sender_count_overview(c)
        return {'works':plan['works'],'shows':len(plan['shows']),'skipped':plan['skipped'],'filed_now':over.get('works_now',0),
                'examples':[{'title':s['title'],'works':len(s['works'])} for s in plan['shows'][:12]]}
    def foreign_identities_overview(self):
        with self.db() as c:return catalog.foreign_identities_overview(c)
    def foreign_identities_undo(self,part='series'):
        """0.6.338: Rücknahme der einmaligen Berichtigung fremder Kennungen und des Genres „Musical“. 0.6.348 (BEFUND-06347
        H3): getrennt – ``part`` 'series' (Serien und Genre) oder 'films' (die drei Filme von 0.6.347)."""
        # 0.6.368: 'round' = die sechs Kennungen vom 10.12., 'brackets' = die ergänzten Schlussklammern der Folgetitel
        part=part if part in ('films','round','round2','round3','brackets','merged','round4','pairs') else 'series'   # 0.6.372: 'round2' = „Starting Point“ über TMDB
        with self.db() as c:
            # 0.6.381: 'merged' = die acht gelösten Film-Einträge
            n=(catalog.undo_episode_brackets(c,diagnostics.event) if part=='brackets' else catalog.undo_merged_films(c,diagnostics.event) if part=='merged'
               else catalog.undo_film_pairs(c,diagnostics.event) if part=='pairs'   # 0.6.383
               else catalog.undo_foreign_identities(c,diagnostics.event,part=part))
        if n:
            import kids_catalog,unified_index
            catalog.invalidate_listings(drop=True);catalog.drop_genre_listings();unified_index.invalidate();kids_catalog.invalidate()
        return n
    def sender_count_undo(self):
        with self.db() as c:n=catalog.sender_count_undo(c)
        diagnostics.event('catalog_sender_count_undone',works=n)
        if n:catalog.invalidate_listings()
        return n
    def db_episodes_undo(self):
        """0.6.283: über TVDB/TMDB-Folgenlisten bestätigte Folgen zurücknehmen (Einstellung schaltet der Aufrufer aus)."""
        with self.db() as c:n=catalog.db_episode_undo(c)
        diagnostics.event('db_episodes_undone',works=n)
        # 0.6.286 (BEFUND-06284): Zählung sofort neu, sonst zeigt der Status bis zur nächsten Auffrischung den alten Stand
        self.episode_last_count=(0,)+tuple(self.episode_last_count[1:])
        if self.db is not None:self._count_episode_queue()
        return n

    def fs_episodes_undo(self):
        """0.6.281: Testlauf zurücknehmen (Einstellung schaltet der Aufrufer aus). Returns Anzahl zurückgenommener Folgen."""
        with self.db() as c:n=catalog.fs_episode_undo(c)
        diagnostics.event('fs_episodes_undone',works=n)
        # 0.6.286 (BEFUND-06284): Zählung sofort neu, sonst zeigt der Status bis zur nächsten Auffrischung den alten Stand
        self.episode_last_count=(0,)+tuple(self.episode_last_count[1:])
        if self.db is not None:self._count_episode_queue()
        return n

    def backfill_fs_episodes(self,opener=None,archive=None,now=None):
        """Returns {'shows','confirmed',…} oder None (Tagesgrenze erreicht/nichts zu tun). Keine Datenbankverbindung während der Abrufe."""
        import fernsehserien as fs
        import imdb_archive
        now=time.time() if now is None else now
        today=time.strftime('%Y-%m-%d',time.localtime(now))
        with self.db() as c:
            used=(catalog.get_state(c,'fs_episode_day',{}) or {}).get(today,0)
            left=catalog.FS_EPISODE_SHOWS_PER_DAY-int(used)-mesh_budget_used(self,'fs',today)   # 0.6.388: Budget gilt für den Verbund
            todo=catalog.fs_episode_candidates(c,min(left,self.FS_SHOWS),fs.FOUND_DAYS,fs.MISSING_DAYS,now) if left>0 else []
        if not todo:return None
        archive=archive if archive is not None else imdb_archive.ACTIVE
        out={'shows':0,'confirmed':0,'checked':0};paused='';started=time.monotonic()
        for cand in todo:
            if self.stop.is_set():break
            try:
                path,info=fs.series_page(self.root,cand['title'],opener,self.stop)
                ok,why=fs.judge(info,cand['title'],cand['channels'],cand['years'],need_genre=False)
                episodes=fs.guide(self.root,path,opener,self.stop) if ok and info.get('guide') else []
            except fs.Paused as e:
                paused=str(e);break
            with self.db() as c:
                confirmed=[]
                counts=catalog.fs_episode_apply(c,cand,path,episodes,why if not ok else ('' if episodes else 'kein Episodenführer'),now,archive,confirmed)
                mesh_publish_confirmed(self,c,confirmed)
                day=catalog.get_state(c,'fs_episode_day',{}) or {}
                catalog.set_state(c,'fs_episode_day',{today:int(day.get(today,0))+1})
                # Sendungen ohne verwertbaren Episodenführer zählen mit Grund (Messung des Testlaufs)
                # 0.6.282 (BEFUND-06281 H4): nur die Art des Grundes, ohne den Sendungsnamen dahinter („anderer Name: …“)
                missing={} if episodes else {('Sendung: '+(re.split(r'[:(]|\d',str(why),maxsplit=1)[0].strip() if not ok else 'kein Episodenführer'))[:60]:1}
                catalog.fs_episode_trial_add(c,dict(counts,shows=1,**missing),now)
            out['shows']+=1
            for k,v in counts.items():out[k]=out.get(k,0)+v
        if paused:out['paused']=paused[:120]   # 0.6.303 (BEFUND-06302 H2): Grund der Pause (HTTP 429/403, Netz, Stundenlimit) sichtbar
        diagnostics.event('fs_episodes',shows=out['shows'],confirmed=out['confirmed'],checked=out['checked'],paused=paused[:120],
                          reasons={k:v for k,v in out.items() if k not in ('shows','confirmed','checked','paused')},
                          seconds=round(time.monotonic()-started,1))
        return out

    # 0.6.271 (Björn 2.12. 00:02: „Billy Kuckuck – Aber bitte mit Sahne ist immer noch bei den Filmen ohne Genre … warum“):
    # gezielter Nachtrag für genau ein Werk, eine Reihe oder einen Titel – sofort, ohne Warteschlange und ohne „schon
    # versucht“-Frist; gleiche Annahmeregeln wie die Läufe (IMDb-Archiv, Wikidata über Kennung, fernsehserien.de exakt)
    GENRE_NOW_WORKS=400
    def genre_now(self,work_ids=None,shows=None,query='',wikidata_fetch=None,fs_opener=None):
        """Returns {works, before, imdb, wikidata, fernsehserien, still_without, outcome, text}."""
        lock=self.__dict__.setdefault('genre_now_lock',threading.Lock())
        if not lock.acquire(blocking=False):return {'error':'Ein Nachschlagen läuft schon – bitte kurz warten.'}
        try:return self._genre_now(work_ids,shows,query,wikidata_fetch,fs_opener)
        finally:lock.release()
    def _genre_now(self,work_ids,shows,query,wikidata_fetch,fs_opener):
        ids=[str(x)[:64] for x in (work_ids or []) if str(x or '').strip()][:50]
        shows=[str(x)[:200] for x in (shows or []) if str(x or '').strip()][:10]
        query=' '.join(str(query or '').split())[:120]
        if not ids and not shows and len(query)<3:return {'error':'Bitte ein Werk, eine Reihe oder mindestens 3 Zeichen Titel angeben.'}
        missing="""AND w.state!='manual' AND w.kind IN ('movie','series') AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)"""
        with self.db() as c:
            found={}
            if ids:
                for wid,show in c.execute('SELECT w.id,w.show_key FROM works w WHERE w.id IN (%s) %s'%(','.join('?'*len(ids)),missing),ids):found[wid]=show
            if shows:
                for wid,show in c.execute("SELECT w.id,w.show_key FROM works w WHERE w.show_key IN (%s) %s LIMIT ?"%(','.join('?'*len(shows)),missing),
                                          (*shows,self.GENRE_NOW_WORKS)):found[wid]=show
            if query:
                like='%'+query.lower().replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
                for wid,show in c.execute("""SELECT w.id,w.show_key FROM works w WHERE (lower(w.title) LIKE ? ESCAPE '\\'
                        OR lower(COALESCE(w.topic,'')) LIKE ? ESCAPE '\\' OR COALESCE(w.show_key,'') LIKE ? ESCAPE '\\') %s LIMIT ?"""%missing,
                        (like,like,like,self.GENRE_NOW_WORKS)):found[wid]=show
            # die ganze Reihe mitnehmen, zu der ein gewähltes Werk gehört (Björns Regel: Reihen-Genre gilt für alle Folgen)
            keys=sorted({k for k in found.values() if k})[:10]
            if keys:
                for wid,show in c.execute("SELECT w.id,w.show_key FROM works w WHERE w.kind='series' AND w.show_key IN (%s) %s LIMIT ?"%(','.join('?'*len(keys)),missing),
                                          (*keys,self.GENRE_NOW_WORKS)):found[wid]=show
        targets=sorted(found)[:self.GENRE_NOW_WORKS]
        out={'works':len(targets),'before':len(targets),'imdb':0,'episode':0,'wikidata':0,'fernsehserien':0,'still_without':len(targets)}
        if not targets:
            out.update(outcome='none',text='Kein Werk ohne Genre gefunden – vielleicht hat es schon eins (Seite neu öffnen).')
            return out
        started=time.monotonic();errors=[]
        import imdb_archive
        archive=imdb_archive.ACTIVE
        lookup=archive.genres if archive is not None and getattr(archive,'updated',None) and hasattr(archive,'genres') else None
        try:
            with self.db() as c:out['imdb']=catalog.backfill_genres(c,lookup,'',limit=len(targets),work_ids=targets)[0]
        except Exception as e:errors.append('IMDb');diagnostics.error('genre_now_imdb_failed',e)
        try:
            with self.db() as c:out['episode']=catalog.film_episode_genres(c,targets)[1]
        except Exception as e:errors.append('Folge');diagnostics.error('genre_now_episode_failed',e)
        try:out['imdb']+=self.backfill_sender_series(archive,work_shows={k for k in found.values() if k}) or 0
        except Exception as e:errors.append('IMDb');diagnostics.error('genre_now_sender_series_failed',e)
        try:
            with self.db() as c:out['episode']+=catalog.film_series_genres(c,targets)[0]
        except Exception as e:errors.append('Filmreihe');diagnostics.error('genre_now_film_series_failed',e)
        def still():
            with self.db() as c:
                return [r[0] for r in c.execute('SELECT w.id FROM works w WHERE w.id IN (%s) %s'%(','.join('?'*len(targets)),missing),targets)]
        rest=still()
        if rest:
            paused_before=getattr(self,'wikidata_pause_until',0)
            if time.time()<paused_before:
                errors.append('Wikidata')                                   # drosselt noch: kein Abruf, wird nachgeholt
            else:
                try:out['wikidata']=self.backfill_wikidata_genres(fetch=wikidata_fetch,pause=0,work_ids=rest) or 0
                except Exception as e:errors.append('Wikidata');diagnostics.error('genre_now_wikidata_failed',e)
                if getattr(self,'wikidata_pause_until',0)!=paused_before:errors.append('Wikidata')   # Abruf scheiterte (z. B. 429)
            rest=still()
        rest_shows=[]
        if rest:
            with self.db() as c:
                rest_shows=sorted({r[0] for r in c.execute("SELECT DISTINCT w.show_key FROM works w WHERE w.kind='series' AND COALESCE(w.show_key,'')!='' AND w.id IN (%s)"%','.join('?'*len(rest)),rest)})[:3]   # je Reihe bis 3 Seiten à 3 s: unter dem 60-s-Zeitlimit der Oberfläche
        if rest_shows and (self.settings() or {}).get('fernsehserien',True) is not False:
            self.fs_last_paused='';self.fs_last_outcomes={}
            try:out['fernsehserien']=self.backfill_fernsehserien(opener=fs_opener,limit=len(rest_shows),shows=rest_shows) or 0
            except Exception as e:errors.append('fernsehserien.de');diagnostics.error('genre_now_fernsehserien_failed',e)
            if self.fs_last_paused:errors.append('fernsehserien.de')
            out['fernsehserien_pages']=dict(self.fs_last_outcomes or {})   # ok / keine Seite / prüfen (Name, Sender oder Jahre passen nicht)
            rest=still()
        out['still_without']=len(rest)
        gained=len(targets)-len(rest)
        if gained:
            catalog.invalidate_listings();catalog.drop_genre_listings();catalog.kids_signal_invalidate()
            for hook in list(AFTER_GENRES):
                try:hook()
                except Exception as e:diagnostics.error('after_genres_hook_failed',e)
        errors=sorted(set(errors))
        if rest and errors:
            # nicht erreichbare Quelle: die Reihe kommt in der Warteschlange nach vorn und wird nach der Pause nachgeholt
            try:
                with self.db() as c:
                    for key in (rest_shows or [None]):catalog.genre_interest_add(c,key or '',None if key else rest[0])
            except Exception as e:diagnostics.error('genre_now_interest_failed',e)
        if gained and not rest:out.update(outcome='all',text='Genre gefunden für %d %s.'%(gained,'Werk' if gained==1 else 'Werke'))
        elif gained:out.update(outcome='some',text='Genre gefunden für %d von %d Werken; %d bleiben ohne Genre.'%(gained,len(targets),len(rest)))
        pages=out.get('fernsehserien_pages') or {}
        extra=' fernsehserien.de: Seite gefunden, aber Name/Sender/Jahre passen nicht eindeutig – bleibt offen statt falsch.' if pages.get('prüfen') else ''
        if gained:pass
        elif errors:
            until=getattr(self,'wikidata_pause_until',0) if 'Wikidata' in errors else 0
            when=' (ab %s Uhr)'%time.strftime('%H:%M',time.localtime(until)) if until>time.time() else ''
            # 0.6.273 (Mac-Befund 0.6.272): auch in der Pause den Grund der anderen Quelle nennen
            out.update(outcome='error',text='Nicht vollständig geprüft – %s gerade nicht erreichbar%s. Wird automatisch nachgeholt; die Reihe steht in der Warteschlange vorn.%s'%(', '.join(errors),when,extra))
        else:
            fs_on=(self.settings() or {}).get('fernsehserien',True) is not False
            if rest_shows and not fs_on:extra+=' fernsehserien.de ist in den Einstellungen ausgeschaltet.'
            out.update(outcome='nothing',text='Keine Quelle nennt ein Genre (IMDb-Archiv, Wikidata%s).%s'%(', fernsehserien.de' if rest_shows and fs_on else '',extra))
        out['unreachable']=errors
        diagnostics.event('genre_now',works=len(targets),gained=gained,imdb=out['imdb'],wikidata=out['wikidata'],
                          fernsehserien=out['fernsehserien'],unreachable=errors,seconds=round(time.monotonic()-started,1))
        return out
    # 0.6.264 (BEFUND-06263 K1: 1.250 Reihen/Filme, im Stundenlimit je Lauf ~40–60 Seiten – alle 6 h hätte über eine Woche
    # gedauert): zwischen den Genre-Nachträgen stündlich ein Durchgang
    ARD_KIDS_EVERY=3600
    def ard_kids_hourly(self):
        if not mesh_leads(self):return None   # 0.6.388: im Verbund nur das Leitgerät
        if time.monotonic()-getattr(self,'ard_kids_at',-1e9)<self.ARD_KIDS_EVERY:return None
        self.ard_kids_at=time.monotonic()
        watch=mesh_genre_watch(self)
        try:n=self.backfill_ard_kids()
        except Exception as e:
            diagnostics.error('ard_kids_failed',e);return None
        if watch is not None and n:mesh_genre_publish(self,watch)
        if n:
            catalog.invalidate_listings();catalog.drop_genre_listings();catalog.kids_signal_invalidate()
            for hook in list(AFTER_GENRES):
                try:hook()
                except Exception as e:diagnostics.error('after_genres_hook_failed',e)
        return n
    def backfill_ard_kids(self,lookup=None):
        import genre_sources
        with self.db() as c:todo=genre_sources.ard_candidates(c,self.ARD_KIDS_LIMIT)
        if not todo:return 0
        lookup=lookup or (lambda row:broadcaster.lookup_limited(row,purpose='genres'))
        answers={};started=time.monotonic()
        for key,kind,show,wid,row in todo:
            if self.stop.is_set():break
            try:info=lookup(row)
            except broadcaster.Unavailable:break        # Stundenlimit oder Pause: im nächsten Lauf weiter
            except Exception:continue
            answers[key]=(kind,show,wid,(info or {}).get('audience') if info else None)
        if not answers:return 0
        with self.db() as c:n,samples=genre_sources.ard_apply(c,answers)
        diagnostics.event('catalog_genres_ard_kids',works=n,asked=len(answers),samples=samples[:10],
                          seconds=round(time.monotonic()-started,1))
        return n
    SERIES_FILMS_EVERY=6*3600
    def mark_series_films(self,force=False):
        """0.6.137, at start and then every 6 h in the format pass: Reihenfilme also under Filme (catalog.mark_series_films)."""
        if not force and time.monotonic()-getattr(self,'series_films_at',-1e9)<self.SERIES_FILMS_EVERY:return None
        self.series_films_at=time.monotonic()
        cache={}
        done=self.batched(lambda c,after:catalog.mark_series_films(c,after,cache=cache),'series_films')
        if done and done[0]:
            diagnostics.event('catalog_series_films_marked',works=done[0],samples=done[1][:15])
            catalog.invalidate_listings()
            try:
                import unified_index;unified_index.invalidate(soft=True)   # 0.6.144: alte Liste sofort, Erneuerung im Hintergrund
            except Exception:pass
        return done
    def heal_derived_genres(self):
        """0.6.135, once (Merker derived_genres_v06135): catalog.heal_derived_genres in short batches; afterwards the
        series genres taken from the Reihe are judged again (undo_genre_backfill with its own Merker)."""
        with self.db() as c:
            # 0.6.183: once more with the wider regional news names (Hallo Niedersachsen, Hamburg Journal …)
            # 0.6.184: and with the known science/technology magazines (SRF „Einstein“, DW „Shift“)
            if catalog.get_state(c,'derived_genres_v06184',False):return 0
        done=self.batched(catalog.heal_derived_genres,'derived_genres')
        if done is None:return None
        news=self.batched(catalog.news_backfill_heal,'news_backfill')   # 0.6.183: „Kultur“ aus der Reihe → Nachrichten
        if news is None:return None
        magazines=self.batched(catalog.magazine_backfill_heal,'magazine_backfill')   # 0.6.184 (G2)
        if magazines is None:return None
        if magazines[0]:
            diagnostics.event('catalog_magazine_backfill_healed',works=magazines[0],samples=magazines[1][:15])
            news=(news[0]+magazines[0],news[1])
        if done[0]:
            diagnostics.event('catalog_derived_genres_healed',works=done[0],samples=done[1][:15])
        if news[0]:
            diagnostics.event('catalog_news_backfill_healed',works=news[0],samples=news[1][:15])
        if done[0] or news[0]:
            catalog.invalidate_listings();catalog.kids_signal_invalidate()
        with self.db() as c:
            state={'works':done[0],'news':news[0],'at':time.time()}
            for key in ('derived_genres_v06135','derived_genres_v06136','derived_genres_v06138','derived_genres_v06183','derived_genres_v06184'):
                catalog.set_state(c,key,state)
        return done[0]+news[0]
    def undo_genre_backfill(self):
        """0.6.132, once (Merker genre_backfill_v06132): series genres taken from the Reihe up to 0.6.131 are removed in
        short batches and judged again by the stricter catalog.backfill_genres. Returns the count or None if postponed.
        0.6.135: once more (Merker genre_backfill_v06135) after heal_derived_genres – the siblings' own genres changed."""
        total=0
        while not self.stop.is_set():
            try:
                with self.db() as c:
                    # 0.6.138: once more after the news-name heal (DER TAG in Berlin & Brandenburg)
                    if catalog.get_state(c,'genre_backfill_v06138',False):return total
                    n=catalog.undo_series_genre_backfill(c)
                    if not n:
                        state={'removed':total,'at':time.time()}
                        catalog.set_state(c,'genre_backfill_v06132',state);catalog.set_state(c,'genre_backfill_v06135',state);catalog.set_state(c,'genre_backfill_v06138',state)
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.busy('genre_backfill_undo')
                if self.stop.wait(2):return None
                continue
            total+=n
            if not n:
                if total:diagnostics.event('catalog_genre_backfill_undone',works=total)
                return total
            if self.stop.wait(.05):return None
        return None
    def refile_suggested_sendungen(self):
        """0.6.113, once when the IMDb archive is ready (catalog.refile_suggested_sendungen): Folgen that 0.6.88 filed
        under a suggested Sendung without IMDb episodes become its contributions now instead of after 30 days.
        0.6.114 (Mac-Prüfung 0.6.113 E3: ended silently, next try an hour later): returns 'waiting' when undecided
        (archive not ready, busy database) and says why in catalog_sendung_refile_waiting (at most hourly)."""
        reason=None
        try:
            with self.db() as c:
                if catalog.get_state(c,'sendung_refile_v06113',False):return None
                refiled,shows,kept,cursor=catalog.refile_suggested_sendungen(c)
                if cursor is False:
                    import imdb_archive
                    archive=imdb_archive.ACTIVE
                    reason='archive_missing' if not archive else ('archive_not_ready' if not getattr(archive,'updated',0) else 'lookup_failed')
                else:
                    catalog.set_state(c,'sendung_refile_v06113',{'refiled':refiled,'shows':len(shows),'kept':kept,'at':time.time()})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.sqlite_busy_count+=1;reason='database_busy'
        if reason:
            if time.time()-getattr(self,'refile_waiting_reported',0)>3600:
                self.refile_waiting_reported=time.time()
                diagnostics.event('catalog_sendung_refile_waiting',level='WARNING',reason=reason,retry_seconds=REFILE_RETRY)
            return 'waiting'
        diagnostics.event('catalog_sendung_suggestions_refiled',works=refiled,shows=len(shows),kept_with_episodes=kept,
                          samples=dict(sorted(shows.items(),key=lambda x:-x[1])[:20]))
        if refiled:catalog.invalidate_listings()
        return refiled
    def unknown_sweep(self,force=False,batch=200):
        """0.6.43: give checked works of unknown kind their kind (Sendung, Einzelsendung, Film), in the background.

        At most every UNKNOWN_SWEEP_INTERVAL; one read pass for the topic counts, then short write batches
        so that recognition and the web server keep their turn (USB drives, diagnosis 20.11.2026)."""
        with self.db() as c:
            last=catalog.get_state(c,'unknown_sweep',{}) or {}
            # 0.6.49: new rules (UNKNOWN_RULES_REV) are applied right after the update, not 6 h later.
            current=int(last.get('rev') or 1)>=catalog.UNKNOWN_RULES_REV
            if not force and current and time.time()-float(last.get('finished') or 0)<catalog.UNKNOWN_SWEEP_INTERVAL:return None
        started=time.monotonic()
        with self.db() as c:
            reopened=catalog.unknown_rubric_fix(c)
            restored=catalog.unknown_recheck_set_aside(c)
            ids,singles=catalog.unknown_candidates(c)
        summary={'candidates':len(ids),'singles_rechecked':len(singles),'rev':catalog.UNKNOWN_RULES_REV}
        if reopened:summary['rubric_reopened']=reopened
        if restored:
            summary['set_aside_restored']=restored
            with self.db() as c:fix=catalog.get_state(c,'unknown_set_aside_fix_v0649b',{}) or {}
            summary['set_aside_kept']=fix.get('kept',0);summary['set_aside_kept_samples']=fix.get('kept_samples',[])
        changed=0
        if ids or singles:
            with self.db() as c:
                topics={r[0] for r in c.execute('SELECT DISTINCT topic FROM works WHERE kind=? AND state IN (?,?,?) AND attempts>0',
                                                ('unknown','pending','retry','review'))}
                topics|={r[0] for r in c.execute("SELECT DISTINCT topic FROM works WHERE kind='other' AND state='format' AND json_extract(meta,'$.format_grouping')='single'")}
                counts=catalog.topic_counts(c,topics)
            for group,is_single in ((ids,False),(singles,True)):
                for i in range(0,len(group),batch):
                    try:
                        with self.db() as c:changed+=catalog.classify_unknown(c,group[i:i+batch],counts,summary,singles=is_single)
                    except sqlite3.OperationalError as e:
                        if not sqlite_busy(e):raise
                        self.sqlite_busy_count+=1
                    if self.stop.wait(.05):return changed
        catalog.finish_summary(summary)
        summary.update(changed=changed,seconds=round(time.monotonic()-started,1),finished=time.time(),
                       total_changed=int(last.get('total_changed') or 0)+changed)
        with self.db() as c:
            summary['unknown_by_state']=catalog.unknown_overview(c)
            # 0.6.175: „noch offen“ nur mit aktivem Angebot; abgelaufene getrennt (Diagnose V5)
            remaining=catalog.unknown_active(summary['unknown_by_state'])
            summary['unknown_left']=remaining
            summary['unknown_expired']=sum(summary['unknown_by_state'].values())-remaining
            catalog.set_state(c,'unknown_sweep',summary)
        if changed or reopened or restored:catalog.invalidate_listings()
        diagnostics.event('unknown_classified',changed=changed,candidates=len(ids),unknown_left=remaining,
                          classified=summary.get('classified',{}),remaining=summary.get('remaining',{}),
                          set_aside=summary.get('set_aside',{}),rubric_reopened=reopened,set_aside_restored=restored,
                          set_aside_kept=summary.get('set_aside_kept',0),namesake=summary.get('namesake',0),wikidata_old_set_aside=summary.get('wikidata_old_set_aside',0),set_aside_kept_samples=summary.get('set_aside_kept_samples',[]),
                          blocking_samples=summary.get('blocking_samples',[]),
                          remaining_channels=summary.get('remaining_channels',{}),
                          remaining_topics=summary.get('remaining_topics',[])[:20],
                          unknown_by_state=summary['unknown_by_state'],
                          channels=summary.get('channels',{}),samples=summary.get('samples',{}),seconds=summary['seconds'])
        return changed
    def metadata_loop(self,index=0):
        while not self.stop.is_set():
            requested=max(1,min(MAX_RECOGNITION_WORKERS,int(self.settings().get('metadata_workers',2))))
            if index>=requested or not self.settings().get('auto_metadata',True) or task_control.paused('recognition'):
                self.stop.wait(2);continue
            if self.wait_for_heals():continue
            try:busy=self.metadata_once()
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                busy=False  # Recheck promptly; do not restart or lose the worker.
            # Preserve the existing wake/idle contract for UI priorities and
            # immediate interruption, also with more than one worker.
            self.metadata_wake.wait(METADATA_PAUSE if busy else 2)
            self.metadata_wake.clear()

    def refile_loop(self):
        """0.6.65: file again, once, the editions/contributions that 0.6.41–0.6.55 set back to 'identified'.

        Independent of the episode queue's selection, which takes only works with an active offer. Short
        write batches after the web server is up; a busy database only postpones the next batch."""
        self.early_heals()
        try:self.film_heals()
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.sqlite_busy_count+=1
        with self.db() as c:
            if catalog.get_state(c,'refile_reset_v0673',False):
                self.once_v0678()
                return self.requeue_covered_series()
        total={'edition':0,'segment':0}
        while not self.stop.is_set():
            try:
                with self.db() as c:ids=catalog.reset_editions(c)
                if not ids:break
                for start in range(0,len(ids),200):
                    with self.db() as c:done=catalog.refile_reset_editions(c,ids[start:start+200])
                    for k in total:total[k]+=done[k]
                    if self.stop.wait(.05):return
                if not sum(total.values()):break      # nothing could be filed: never loop on the same rows
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(2):return
        with self.worker_lock:
            self.episode_editions+=total['edition'];self.episode_segments+=total['segment']
        if sum(total.values()):diagnostics.event('episode_reset_editions_refiled',**total)
        due=self.requeue_new_editions()
        if due is None:return                              # stopped: run again next start
        with self.db() as c:catalog.set_state(c,'refile_reset_v0673',True)
        self.once_v0678()
        self.requeue_covered_series()

    def once_v0678(self):
        self.refile_clip_shows();self.reseed_portal();self.heal_dated_segments()
        self.undo_clip_sendung();self.requeue_parked()

    def undo_clip_sendung(self):
        """0.6.85, once: clip_sendung_v0683 filings of Kurzserien/Kinderprogrammen are series works again."""
        with self.db() as c:
            if catalog.get_state(c,'clip_sendung_undo_v0685',False):return
        after='';done=0;seen=set();shows={}
        while not self.stop.is_set():
            try:
                with self.db() as c:keys,after=catalog.clip_sendung_filed(c,after)
                for show in keys:
                    if show in seen:continue
                    seen.add(show)
                    with self.db() as c:
                        n=catalog.undo_clip_sendung(c,show)
                        if n:
                            done+=n;title=c.execute('SELECT title FROM works WHERE show_key=? LIMIT 1',(show,)).fetchone()
                            shows[title[0] if title else show]=n
                if after is None:break
                if self.stop.wait(.05):return
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(2):return
        if self.stop.is_set():return
        if done:diagnostics.event('episode_clip_sendung_undone',works=done,shows=dict(sorted(shows.items(),key=lambda x:-x[1])[:20]));catalog.invalidate_listings()
        with self.db() as c:catalog.set_state(c,'clip_sendung_undo_v0685',{'works':done,'shows':shows,'at':time.time()})

    def count_sender_parked(self,n):
        with self.worker_lock:self.sender_parked=getattr(self,'sender_parked',0)+n
        if self.sender_parked==n or self.sender_parked%500<n:diagnostics.event('metadata_sender_siblings_parked',works=n,total=self.sender_parked)

    def requeue_after_archive(self,force=False):
        """0.6.88: after a new IMDb archive, episode searches checked against the older one are due again
        (catalog.archive_recheck_ids, spread over catalog.ARCHIVE_RECHECK_SPREAD). Asked every 10 min."""
        if not force and time.monotonic()-getattr(self,'_archive_recheck_try',-1e9)<600:return None
        self._archive_recheck_try=time.monotonic()
        import imdb_archive
        archive=imdb_archive.ACTIVE;updated=float(getattr(archive,'updated',0) or 0) if archive else 0
        if not updated:return None
        try:
            with self.db() as c:
                done=catalog.get_state(c,'episode_archive_recheck',{}) or {}
                if float(done.get('archive') or 0)>=updated:return 0
                ids=catalog.archive_recheck_ids(c,updated)
            now=time.time();spread=catalog.ARCHIVE_RECHECK_SPREAD;n=len(ids)
            for start in range(0,n,2000):
                if self.stop.is_set():return None
                batch=[(now+i*spread/max(1,n),w) for i,w in enumerate(ids[start:start+2000],start)]
                with self.db() as c:c.executemany('UPDATE episode_queue SET next_try=MIN(next_try,?) WHERE work_id=?',batch)
                if self.stop.wait(.05):return None
            with self.db() as c:
                catalog.set_state(c,'episode_archive_recheck',{'archive':updated,'works':n,'at':now,'until':now+spread if n else now})
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.sqlite_busy_count+=1;return None
        diagnostics.event('episode_archive_recheck',works=n,archive=int(updated),spread_hours=round(catalog.ARCHIVE_RECHECK_SPREAD/3600))
        return n

    def requeue_parked(self):
        """0.6.83, once: parked „ohne Treffer“ entries that today's rules file as edition/contribution are due again
        (catalog.parked_refilable). The episode queue decides with the full rules, IMDb check included."""
        with self.db() as c:
            if catalog.get_state(c,'parked_requeue_v0683',False):return
        after='';due=0
        while not self.stop.is_set():
            try:
                with self.db() as c:ids,after=catalog.parked_refilable(c,after=after)
                if ids:
                    now=time.time()
                    with self.db() as c:
                        # spread over an hour so the queue keeps room for new works
                        c.executemany('UPDATE episode_queue SET next_try=? WHERE work_id=?',[(now+(i%3600),w) for i,w in enumerate(ids,due)])
                    due+=len(ids)
                if after is None:break
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
            if self.stop.wait(.05):return
        if self.stop.is_set():return
        if due:diagnostics.event('episode_parked_requeued',works=due)
        with self.db() as c:catalog.set_state(c,'parked_requeue_v0683',{'works':due,'at':time.time()})

    def heal_when_ready(self):
        """0.6.78: retry heal_dated_segments from the episode loop once the IMDb archive is open (every 10 min)."""
        if getattr(self,'_healed_v0678',False) or time.monotonic()-getattr(self,'_heal_try',-1e9)<600:return
        self._heal_try=time.monotonic()
        import imdb_archive
        archive=imdb_archive.ACTIVE
        if not (archive and archive.updated):return
        try:
            with self.db() as c:
                if catalog.get_state(c,'dated_segments_v0678',False):self._healed_v0678=True;return
            self.heal_dated_segments()
        except sqlite3.OperationalError as e:
            if not sqlite_busy(e):raise
            self.sqlite_busy_count+=1
    def heal_dated_segments(self):
        lock=self.__dict__.setdefault('_heal_lock',threading.Lock())
        if not lock.acquire(blocking=False):return            # refile_loop and episode loop: one at a time
        try:self._heal_dated_segments()
        finally:lock.release()
    def _heal_dated_segments(self):
        """0.6.78, once (needs the archive): contributions filed by the longer bound of 0.6.75/0.6.76 are checked
        against the current bound (edition length = IMDb runtime or median of filed editions, see dated_clip_limit).

        Mac-Prüfung 0.6.77: Björn's catalogue already ran 0.6.76; its 727 whole editions of „Gesichter &
        Geschichten“ stayed contributions because 0.6.77 only changed the rule for new filings. Still covered →
        relabelled 'imdb_dated_v0677'; otherwise the filing is taken back and the episode queue checks the work again."""
        import imdb_archive
        with self.db() as c:
            if catalog.get_state(c,'dated_segments_v0678',False):return
        archive=imdb_archive.ACTIVE
        # without the archive every bound is unknown: the episode loop calls again (heal_when_ready)
        if not (archive and archive.updated):return
        after='';kept=undone=0;shows={};dated={}
        while not self.stop.is_set():
            try:
                with self.db() as c:
                    rows=catalog.dated_segments(c,after)
                    if not rows:break
                    after=rows[-1]['id']
                    for row in rows:
                        if not row['payload']:continue
                        try:m=json.loads(row['meta'] or '{}');source=json.loads(row['payload'])
                        except (TypeError,ValueError):continue
                        try:duration=int(source.get('duration') or 0)
                        except (TypeError,ValueError):duration=0
                        if duration<600:continue                 # ordinary bound, not the longer one
                        ref=str(m.get('reference_id') or '')
                        if m.get('format_rule') not in catalog.DATED_SEGMENT_RULES:
                            # unlabelled (0.6.75): only offers of a Sendung IMDb lists as dated editions
                            if ref not in dated:
                                try:dated[ref]=bool(archive.dated_format(ref)[0])
                                except Exception:dated[ref]=None
                            if not dated[ref]:continue
                        limit=self.dated_clip_limit(m,c,row['show_key'])
                        title=m.get('title') or ''
                        if limit and duration<limit:
                            if catalog.relabel_segment(c,row,'imdb_dated_v0677'):kept+=1
                        elif catalog.undo_segment(c,row,'Beitrags-Einordnung zurückgenommen (0.6.78): ganze Ausgabe der Sendung „%s“; Folge wird neu gesucht.'%title):
                            undone+=1;shows[title]=shows.get(title,0)+1
                if self.stop.wait(.05):return
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(2):return
        if self.stop.is_set():return
        if undone:catalog.invalidate_listings()
        top=sorted(shows.items(),key=lambda x:-x[1])[:20]
        diagnostics.event('episode_dated_segments_healed',undone=undone,kept=kept,shows=dict(top))
        with self.db() as c:catalog.set_state(c,'dated_segments_v0678',{'undone':undone,'kept':kept,'shows':dict(top),'at':time.time()})

    def reseed_portal(self):
        """0.6.78, once: Planet Schule works are recognised again with the series from their title."""
        with self.db() as c:
            if catalog.get_state(c,'portal_reseed_v0692',False):return
            # 0.6.84: the portal template re-identified the works of 0.6.82 within seconds; forget it first.
            dropped=catalog.drop_portal_templates(c)
        after='';done=0
        while not self.stop.is_set():
            try:
                with self.db() as c:n,after=catalog.portal_reseed(c,after=after)
                done+=n
                if after is None:break
                if self.stop.wait(.05):return
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(2):return
        if self.stop.is_set():return
        if done:
            diagnostics.event('catalog_portal_reseeded',works=done,templates_dropped=dropped);catalog.invalidate_listings()
        with self.db() as c:catalog.set_state(c,'portal_reseed_v0692',{'works':done,'templates_dropped':dropped,'at':time.time()})

    def refile_clip_shows(self):
        """0.6.77, once: works flagged "vielleicht nur Kurzformat" against a series runtime whose Sendung publishes
        almost only short clips are filed as contributions (BR Retro, Wir in Bayern: 1.438 on the M3)."""
        import video_causality
        with self.db() as c:
            if catalog.get_state(c,'clip_shows_v0677',False):return
        after='';done=0;verdict={}
        while not self.stop.is_set():
            try:
                with self.db() as c:
                    rows=c.execute("""SELECT * FROM works WHERE id>? AND state='identified' AND kind='series'
                        AND json_extract(meta,'$.video_role')='short_excerpt_suspected'
                        AND COALESCE(json_extract(meta,'$.video_role_needs_review'),0)!=0 ORDER BY id LIMIT 200""",(after,)).fetchall()
                    if not rows:break
                    after=rows[-1]['id']
                    for row in rows:
                        try:m=json.loads(row['meta'] or '{}')
                        except (TypeError,ValueError):continue
                        if 'Episodenlaufzeit' in str(m.get('expected_runtime_source') or ''):continue
                        if catalog.has_episode(m):continue          # 0.6.79: a numbered/confirmed episode stays one
                        key=(row['show_key'],m.get('expected_runtime_seconds'))
                        if key not in verdict:verdict[key]=video_causality.clip_show(c,row['show_key'],m.get('expected_runtime_seconds'))
                        if not verdict[key]:continue
                        best=c.execute('SELECT payload FROM offers WHERE work_id=? AND active=1 ORDER BY rank DESC LIMIT 1',(row['id'],)).fetchone()
                        if not best:continue
                        clean={k:v for k,v in m.items() if not k.startswith('video_role') and k not in ('source_duration_seconds','source_runtime_source','expected_runtime_seconds','expected_runtime_source','runtime_mismatch')}
                        if catalog.mark_recurring_edition(c,row,clean,json.loads(best[0]),'segment','clip_show_v0677'):done+=1
                if self.stop.wait(.05):return
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
                if self.stop.wait(2):return
        if self.stop.is_set():return
        with self.worker_lock:self.episode_segments+=done
        if done:diagnostics.event('episode_clip_shows_refiled',works=done)
        with self.db() as c:catalog.set_state(c,'clip_shows_v0677',True)

    def requeue_covered_series(self):
        """0.6.75, once: waiting entries of IMDb series the new rules cover are due again (needs the archive)."""
        import imdb_archive
        archive=imdb_archive.ACTIVE
        with self.db() as c:
            if catalog.get_state(c,'refile_reset_v0676',False):return
        if not (archive and archive.updated):return        # no archive yet: run again next start
        refs=self.covered_series(archive)
        if self.stop.is_set():return
        due=self.requeue_new_editions(refs) if refs else 0
        if due is None:return
        with self.db() as c:catalog.set_state(c,'refile_reset_v0676',True)

    def note_archive_wait(self):
        """0.6.68: name a missing IMDb archive in the diagnosis also when no claim runs (once per hour)."""
        import imdb_archive
        archive=imdb_archive.ACTIVE
        if archive and getattr(archive,'updated',None):return
        if time.time()-getattr(self,'after_waiting_archive',0)<=3600:return
        _,total,_=self.episode_last_count
        if not total:
            try:
                with self.db() as c:total=c.execute('SELECT 1 FROM episode_queue LIMIT 1').fetchone()
            except sqlite3.OperationalError:return
        if not total:return
        self.after_waiting_archive=time.time()
        diagnostics.event('episode_waiting_for_imdb_archive',level='WARNING',archive='missing' if not archive else 'not_ready')

    def covered_series(self,archive):
        """0.6.75: IMDb series of waiting entries that the new rules cover (dated Sendung, running numbers)."""
        try:
            with self.db() as c:refs=catalog.unresolved_imdb_series(c)
        except sqlite3.OperationalError:return set()
        covered=set()
        for ref in refs:
            if self.stop.is_set():break
            try:
                if archive.dated_format(ref)[0] or archive.running_numbered_series(ref):covered.add(ref)
            except Exception:continue
        return covered
    def requeue_new_editions(self,refs=()):
        """0.6.68: make works due that the new edition rules now file (see catalog.editions_waiting)."""
        after='';due=0
        while not self.stop.is_set():
            try:
                with self.db() as c:ids,after=catalog.editions_waiting(c,limit=2000,after=after,refs=refs)
                if ids:
                    with self.db() as c:
                        c.executemany('UPDATE episode_queue SET next_try=0 WHERE work_id=?',[(i,) for i in ids])
                    due+=len(ids)
                if after is None:break
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                self.sqlite_busy_count+=1
            if self.stop.wait(.05):return None
        if self.stop.is_set():return None
        if due:diagnostics.event('episode_new_edition_rules_requeued',works=due)
        return due

    def episode_loop(self,index=0):
        while not self.stop.is_set():
            requested=max(1,min(MAX_EPISODE_WORKERS,int(self.settings().get('episode_workers',2))))
            if index>=requested or not self.settings().get('auto_metadata',True) or task_control.paused('episodes'):
                self.stop.wait(2);continue
            if self.wait_for_heals():continue
            if index==0:self.note_archive_wait();self.heal_when_ready();self.requeue_after_archive()
            try:busy=self.metadata_once('episode')
            except sqlite3.OperationalError as exc:
                if not sqlite_busy(exc):raise
                self.sqlite_busy_count+=1;busy=False
            self.metadata_wake.wait(METADATA_PAUSE if busy else 2)
            self.metadata_wake.clear()

    def artwork_loop(self):
        import artwork
        while not self.stop.is_set():
            if not task_control.wait_if_paused('artwork',self.stop):return
            try:
                artwork.run_once(self)
                if artwork.sender_pictures_due():
                    artwork.sender_pictures(self)   # 0.6.215: Filme ohne Bild (ARD/ZDF)
                    artwork.tile_pictures(self)     # 0.6.397: Serienkacheln ganz ohne Bild (ARD/ZDF)
            except sqlite3.OperationalError as e:
                if not sqlite_busy(e):raise
                # Only the short artwork claim is postponed; keep this worker alive.
                self.sqlite_busy_count+=1
            self.stop.wait(3)

    # Mesh: share recognition results between instances through a synced folder (meshjournal).
    def mesh_loop(self):
        while not self.stop.is_set():
            self.mesh_tick()
            if self.stop.wait(2 if self.mesh_pending or (self.mesh_backlog.get('done') is False and not self.mesh_backlog.get('paused')) else 30):break
        with self.mesh_lock:
            if self.mesh:
                try:self.mesh.flush(force=True)
                except OSError:pass
    def mesh_off(self,**state):
        with self.mesh_lock:self.mesh=None;self.mesh_filter=None;self.mesh_episode_filter=None;self.mesh_follow=False;self.mesh_leader=None;self.mesh_budget_others={};self.mesh_status={'enabled':False,**state}
    def mesh_leads(self):return mesh_leads(self)
    def mesh_snapshot_due(self,journal):
        """0.6.391: das Leitgerät schreibt höchstens wöchentlich einen Hauptstand, im Hintergrund (eigener Faden)."""
        if not mesh_leads(self) or getattr(self,'mesh_snapshot',None) is not None or self.mesh_backlog.get('done') is False:return False
        running=self.__dict__.setdefault('mesh_snapshot_running',threading.Lock())
        if running.locked():return False
        with self.db() as c:
            last=catalog.get_state(c,'mesh_snapshot_written',None) or {}
            # 0.6.392 (BEFUND-06391 B2): die Woche zählt ab dem neuesten Hauptstand im Ordner, gleich von wem
            newest=meshjournal.snapshots(journal.root) if getattr(journal,'root',None) else []
            if newest:last={'at':max(float(last.get('at') or 0),float(newest[0][0]))}
            if not c.execute('SELECT 1 FROM mesh_results LIMIT 1').fetchone():return False
        if time.time()-float(last.get('at') or 0)<SNAPSHOT_EVERY:return False
        if mesh_segment_count(journal)<SNAPSHOT_BEHIND:return False   # kleiner Verbund: Ereignisse sind schneller als ein Hauptstand
        def run():
            with running:
                try:mesh_snapshot_write(self)
                except Exception as e:diagnostics.error('mesh_snapshot_failed',e)
        threading.Thread(target=run,daemon=True,name='mesh_snapshot').start()
        return True
    MESH_BUDGETS=(('fs','fs_episode_day'),('db','db_episode_day'))
    def mesh_read_cursors(self):
        """0.6.393: bis zu welchem Segment dieses System die anderen gelesen hat ({Knoten: Segment}) – für node.json; die anderen
        löschen eigene Segmente erst, wenn alle sie gelesen haben."""
        try:
            with self.db() as c:cursors=catalog.get_state(c,'mesh_cursors',{}) or {}
            return {n:int(v[0]) for n,v in cursors.items() if meshjournal._NODE.match(str(n)) and isinstance(v,list) and v}
        except (sqlite3.Error,TypeError,ValueError,AttributeError):return {}
    def mesh_snapshot_head(self,path):
        """Kopf eines Hauptstands (zwischengespeichert je Dateiname) oder None, wenn er mit dem aktuellen Schlüssel nicht lesbar ist."""
        cache=self.__dict__.setdefault('mesh_snapshot_heads',{})
        if path.name not in cache:
            try:cache[path.name]=meshjournal.read_snapshot(path)[0]
            except (meshjournal.Locked,OSError,ValueError,EOFError):return None   # nicht merken: ein Schlüssel kann nachkommen
        return cache[path.name]
    def mesh_prune_view(self):
        status=dict(getattr(self,'mesh_prune_status',None) or {})
        reason=str(status.get('blocked') or '')
        if ':' in reason:
            kind,nid=reason.split(':',1);status['blocked']=kind;status['device']=self.mesh_names.get(nid,nid[:8])
        return status
    MESH_PRUNE_EVERY=86400
    def mesh_prune_due(self,journal,now=None):
        """0.6.393 (Björn 11.12.2026 „Ja, nach 30 Tagen aufräumen“): höchstens täglich eigene Segmente und alte eigene Hauptstände
        löschen, die ein mindestens 30 Tage alter Hauptstand abdeckt und alle aktiven Geräte gelesen haben. Schalter mesh_prune.
        Returns den Status ({'blocked': …} oder {'files', 'bytes', …})."""
        now=time.time() if now is None else now
        root=getattr(journal,'root',None)
        if root is None:return {}
        if self.settings().get('mesh_prune',True) is False:status={'blocked':'off'}
        elif self.mesh_peers:status={'blocked':'direct'}   # Direktverbindungen übertragen keinen Hauptstand
        elif now-getattr(self,'mesh_prune_at',0)<self.MESH_PRUNE_EVERY:return getattr(self,'mesh_prune_status',{})
        else:
            self.mesh_prune_at=now
            plan=meshjournal.prune_plan(root,journal.node,journal.nodes(),self.mesh_snapshot_head,now)
            if not plan['segments'] and not plan['snapshots']:status={'blocked':plan['blocked'] or 'nothing'}
            else:
                diagnostics.event('mesh_prune',segments=len(plan['segments']),snapshots=len(plan['snapshots']),bytes=plan['bytes'])
                files,size,error=meshjournal.prune(plan)
                status={'files':files,'bytes':size,'at':now}
                if error is not None:
                    status['error']=str(error)[:200];diagnostics.error('mesh_prune_failed',error,files=files)
                if plan['segments']:
                    # Belege für Archive.org-Kopien stehen nicht im Hauptstand: einmal neu ansagen, damit neue Geräte sie kennen
                    try:archive_receipts.republish(self.root)
                    except OSError as e:diagnostics.error('mesh_receipts_republish_failed',e)
                with self.db() as c:catalog.set_state(c,'mesh_pruned',status)
        if 'files' not in status:
            with self.db() as c:last=catalog.get_state(c,'mesh_pruned',None)
            if last:status['last']=last
        self.mesh_prune_status=status
        return status
    def mesh_budget_own(self):
        """Heute verbrauchte Tagesbudgets dieses Systems ({'fs': {Datum: n}, 'db': …}) für node.json."""
        try:
            with self.db() as c:return {k:{d:int(n) for d,n in (catalog.get_state(c,key,{}) or {}).items()} for k,key in self.MESH_BUDGETS}
        except (sqlite3.Error,TypeError,ValueError,AttributeError):return {}
    def mesh_salt(self,c=None):
        if getattr(self,'_mesh_salt',None):return self._mesh_salt
        def run(c):
            salt=catalog.get_state(c,'mesh_host_salt')
            if not salt:salt=secrets.token_hex(8);catalog.set_state(c,'mesh_host_salt',salt)
            return salt
        if c is not None:self._mesh_salt=run(c)
        else:
            with self.db() as c:self._mesh_salt=run(c)
        return self._mesh_salt
    def mesh_display_name(self,config):
        return str(config.get('mesh_name') or '').strip()[:80] or meshjournal.default_name(self.mesh_salt())
    def mesh_node(self,root):
        """This system's node ID; a new one when the data folder was copied from another computer (0.6.56)."""
        with self.db() as c:
            host=meshjournal.host_id(self.mesh_salt(c))
            node=catalog.get_state(c,'mesh_node_id');known=catalog.get_state(c,'mesh_node_host')
            renew=bool(node and known and known!=host)
            if node and not known:
                # Upgrade from ≤ 0.6.50: a fresh heartbeat of another computer under the same ID means a copy.
                try:info=json.loads((Path(root)/'nodes'/node/'node.json').read_text(encoding='utf-8'))
                except (OSError,ValueError):info={}
                other=isinstance(info,dict) and info.get('host') and info.get('host')!=host
                if other and abs(time.time()-float(info.get('time') or 0))<meshjournal.STALE:renew=True
            if renew:diagnostics.event('mesh_node_renewed',reason='copied_data_folder',old=node[:8])
            if not node or renew:node=meshjournal.new_node_id();catalog.set_state(c,'mesh_node_id',node)
            if known!=host:catalog.set_state(c,'mesh_node_host',host)
        return node
    def mesh_tick(self,now=None):
        if not self.mesh_running.acquire(blocking=False):return
        try:self.mesh_round(now)
        finally:self.mesh_running.release()
    def mesh_round(self,now):
        config=self.settings();folder=str(config.get('mesh_dir') or '').strip()
        # Direct connection without a synced folder: the journal lives in the app's data folder.
        direct=not folder and (meshpeer.valid_key(config.get('mesh_key')) or bool(meshpeer.peer_list(config)))
        if direct:folder=str(Path(self.root)/'verbund')
        if not folder:return self.mesh_off()
        try:
            with self.mesh_lock:
                if self.mesh is None or self.mesh_status.get('folder')!=folder:
                    if direct:Path(folder).mkdir(mode=0o700,exist_ok=True)
                    root=meshjournal.check_folder(folder,create=direct)
                    node=self.mesh_node(root)
                    # 0.6.56: open segments stay in the data folder until they are complete (cloud folders).
                    staging=None if direct else Path(self.root)/'verbund-staging'/hashlib.sha256(str(root).encode()).hexdigest()[:12]
                    self.mesh=meshjournal.Journal(root,node,self.mesh_display_name(config),staging=staging);self.mesh_beat=0
                    diagnostics.event('mesh_opened',node=node)
                journal=self.mesh;journal.name=self.mesh_display_name(config)
            elapsed=time.monotonic()-self.mesh_mark[0]
            if elapsed>=60:
                rate=(self.checked-self.mesh_mark[1])*60/elapsed;self.mesh_rate=rate if not self.mesh_rate else self.mesh_rate*.7+rate*.3;self.mesh_mark=(time.monotonic(),self.checked)
            # 0.6.388 (Verbund Stufe 2): Rolle „übernimmt nur“ – rechnet nicht mit, solange ein rechnendes Gerät lebt (24 h)
            role='follow' if config.get('mesh_role')=='follow' else 'compute'
            recognizing=bool(config.get('auto_metadata',True)) and not getattr(self,'mesh_follow',False)
            providers=[p for p,k in [('TMDB','tmdb'),('TVDB','tvdb'),('OMDb','omdb')] if config.get(k)]
            # 0.6.385: Verbund-Schlüssel (Einstellung mesh_secret); ein geänderter Schlüssel meldet sich sofort mit neuem Lebenszeichen
            secret=meshjournal.parse_secret(config.get('mesh_secret'));fp=meshjournal.fingerprint(secret) if secret else ''
            meshjournal.set_secrets([secret,meshjournal.parse_secret(config.get('mesh_secret_previous'))])
            if journal.secret!=secret:journal.secret=secret;self.mesh_beat=0
            def beat(recognizing):
                journal.heartbeat({'version':core.UA.rsplit('/',1)[-1],'recognizing':recognizing,'rate':round(self.mesh_rate,2),'providers':providers,'host':meshjournal.host_id(self.mesh_salt()),'shares':list(self.MESH_SHARES)+(['enc:'+fp] if fp else []),
                                   'role':role,'rules':metadata.RULES_REV,'budget':self.mesh_budget_own(),'read':self.mesh_read_cursors()});self.mesh_beat=time.time()
            if time.time()-self.mesh_beat>=meshjournal.HEARTBEAT:beat(recognizing)
            # 0.6.56: compressed segments only when every other system in the folder reads them; decided before
            # anything of this round is written (also the backlog of earlier results).
            known=journal.nodes()
            try:dirs={d.name for d in (journal.root/'nodes').iterdir() if meshjournal._NODE.match(d.name)}
            except OSError:dirs=set()
            journal.compress=all('gzip' in (known.get(n,{}).get('shares') or []) for n in dirs-{journal.node} if not meshjournal.quiet(known.get(n),now))
            # 0.6.385: verschlüsselt wird erst, wenn jedes System im Ordner denselben Schlüssel meldet – sonst könnte es nicht
            # mehr lesen; wer fehlt, steht im Status (encryption.missing)
            # 0.6.386 (BEFUND-06385 H1): Knoten, die sich seit 30 Tagen nicht gemeldet haben, zählen nicht mit (Status „quiet“);
            # meldet sich so ein Gerät wieder ohne Schlüssel, steht es unter „missing“ und es wird wieder unverschlüsselt geschrieben
            enc_quiet=[n for n in sorted(dirs-{journal.node}) if meshjournal.quiet(known.get(n),now)]
            enc_missing=[n for n in sorted(dirs-{journal.node}) if n not in enc_quiet and 'enc:'+fp not in (known.get(n,{}).get('shares') or [])] if fp else []
            journal.encrypt=bool(fp) and journal.compress and not enc_missing
            if time.monotonic()-self.mesh_usage.get('at',-1e9)>=self.MESH_USAGE_SECONDS or self.mesh_usage.get('segment')!=journal.segment:
                self.mesh_usage={**journal.usage(),'at':time.monotonic(),'segment':journal.segment}
            # Results from before joining the Verbund are shared once, in batches.
            # 0.6.56: the backlog fills segments instead of publishing one small file per round (Mac check 3:
            # ~500 files of 40 KB per device); size or age (SEGMENT_AGE) publishes, the end of the backlog too.
            before=self.mesh_backlog.get('done');self.mesh_backfill(journal)
            journal.flush(force=bool(self.mesh_backlog.get('done') and not before))
            self.mesh_receipts(journal,folder)
            self.mesh_peer_sync(config,journal)
            nodes=journal.nodes();members=journal.members(nodes,now)
            # 0.6.388: Rolle und Leitgerät; „übernimmt nur“ rechnet selbst, wenn seit 24 h kein rechnendes Gerät lebt
            current_time=time.time() if now is None else now
            others=[n for n,i in nodes.items() if n!=journal.node and meshjournal.computing(i) and meshjournal.fresh(i,current_time)]
            follow=role=='follow' and bool(others)
            changed=follow!=getattr(self,'mesh_follow',False)
            self.mesh_follow=follow
            if changed:
                # gleich melden, damit die anderen Systeme die Bereiche sofort neu verteilen
                diagnostics.event('mesh_role',follow=follow,role=role);beat(bool(config.get('auto_metadata',True)) and not follow)
            mine=dict(nodes.get(journal.node) or {},recognizing=bool(config.get('auto_metadata',True)) and not follow,role=role,
                      rules=metadata.RULES_REV,providers=providers,time=current_time)
            self.mesh_leader=meshjournal.leader({**nodes,journal.node:mine},current_time)
            self.mesh_budget_others=meshjournal.budget_others(nodes,journal.node,current_time)
            if follow:members.pop(journal.node,None)
            elif recognizing or (role=='follow' and config.get('auto_metadata',True)):members.setdefault(journal.node,self.mesh_rate)
            parts=journal.assignment(members)
            # 0.6.56: episodes are split only with systems that share their episode results; a node of an
            # older version keeps its partitions for works, but its episodes are still searched here.
            episode_parts=journal.assignment({n:r for n,r in members.items() if n==journal.node or 'episodes' in (nodes.get(n,{}).get('shares') or [])})
            self.mesh_names={n:str(i.get('name') or n[:8])[:80] for n,i in nodes.items()}
            self.mesh_import(journal)
            self.mesh_snapshot_due(journal)
            self.mesh_prune_due(journal)
            self.mesh_check_local()
            with self.db() as c:conflicts=c.execute('SELECT COUNT(*) FROM mesh_conflicts').fetchone()[0]
            with self.mesh_lock:
                self.mesh_filter=None if len(parts)==meshjournal.PARTS else parts
                self.mesh_episode_filter=None if len(episode_parts)==meshjournal.PARTS else episode_parts
                current=time.time() if now is None else now
                self.mesh_status={'enabled':True,'folder':folder,'node':journal.node,'name':journal.name,'partitions':len(parts),'media_shared':bool(meshjournal.sync_root(config.get('download_dir') or '')),'imported':self.mesh_imported,'invalid':self.mesh_invalid,'direct':direct,'peers':list(self.mesh_peers.values()),'backlog':self.mesh_backlog,'importing':self.mesh_pending,'episode_partitions':len(episode_parts),'saved':dict(self.mesh_saved),'conflicts':conflicts,'waiting':[self.mesh_names.get(n,n[:8]) for n in sorted(journal.waiting)],'staged':journal.staging is not None,'compressed':journal.compress,
                    'role':role,'follow':self.mesh_follow,'hauptstand':dict(getattr(self,'mesh_snapshot_status',None) or {}),'prune':self.mesh_prune_view(),'leader':self.mesh_names.get(self.mesh_leader,(self.mesh_leader or '')[:8]) if self.mesh_leader else '','leading':self.mesh_leads(),
                    'encryption':{'key':bool(fp),'on':journal.encrypt,'fingerprint':fp,'missing':[self.mesh_names.get(n,n[:8]) for n in enc_missing],'quiet':[self.mesh_names.get(n,n[:8]) for n in enc_quiet],'locked':[self.mesh_names.get(n,n[:8]) for n in sorted(journal.locked)]},'usage':{k:v for k,v in self.mesh_usage.items() if k in ('own','total','files')},
                    'nodes':[{'node':n,'name':str(i.get('name') or n[:8])[:80],'self':n==journal.node,'active':n in members,'recognizing':i.get('recognizing') is True,'rate':i.get('rate'),'version':str(i.get('version',''))[:20],'age':max(0,int(current-float(i.get('time') or 0))),'episodes':n==journal.node or 'episodes' in (i.get('shares') or [])} for n,i in sorted(nodes.items())]}
        except (meshjournal.MeshError,OSError) as e:
            # Standalone fallback: a missing mount never blocks local recognition.
            if self.mesh_status.get('error')!=core.safe_error(e):diagnostics.error('mesh_unavailable',e)
            self.mesh_off(folder=folder,error=core.safe_error(e))
    def mesh_peer_sync(self,config,journal):
        # Every configured connection is mirrored in turn; several connections (also both
        # directions or a full mesh) are fine because files are only copied when missing.
        previous=self.mesh_peers;current={}
        for peer in meshpeer.peer_list(config):
            url=peer['url'];old=previous.get(url,{})
            try:
                result=meshpeer.Peer(url,peer['key']).sync(journal.root,journal.node)
                if old.get('error'):diagnostics.event('mesh_peer_connected',seconds=result['seconds'])
                current[url]={'url':url,**result}
            except (meshpeer.PeerError,OSError) as e:
                if old.get('error')!=core.safe_error(e):diagnostics.error('mesh_peer_failed',e)
                current[url]={'url':url,'error':core.safe_error(e),'last':old.get('time') or old.get('last'),'peer':old.get('peer','')}
            if self.stop.is_set():break
        self.mesh_peers=current
    MESH_IMPORT_BATCH=250;MESH_IMPORT_SECONDS=20;MESH_BACKFILL_PAUSE=20
    MESH_SHARES=('episodes','gzip')   # 0.6.56: announced in node.json; older nodes announce nothing
    MESH_BACKFILL_MB=300   # 0.6.56: earlier results are shared only while this system's journal stays below (setting mesh_journal_mb)
    MESH_USAGE_SECONDS=60
    def mesh_import(self,journal):
        # Small transactions and a time budget per round: a large backlog from another system
        # (e.g. tens of thousands of earlier results) must not starve the web UI, the
        # heartbeat or the direct connection on a weak NAS. The rest follows next round.
        # 0.6.391: weit zurück (neues Gerät, lange still) → erst den Hauptstand einspielen
        if mesh_snapshot_load(self,journal):self.mesh_pending=True;return
        with self.db() as c:cursors=catalog.get_state(c,'mesh_cursors',{})
        started=time.monotonic();self.mesh_pending=False
        while not self.stop.is_set():
            before=json.dumps(cursors,sort_keys=True)
            events,cursors,invalid=journal.read(cursors,limit=self.MESH_IMPORT_BATCH)
            # 0.6.42: nothing new from other nodes → no write transaction (Björn 20.11.: the
            # Verbund round wrote its cursor every 30 s and failed with „database is locked“).
            if not events and json.dumps(cursors,sort_keys=True)==before:
                self.mesh_invalid+=invalid;break
            with self.db() as c:
                for event in events:
                    if self.mesh_apply(c,event):self.mesh_imported+=1
                catalog.set_state(c,'mesh_cursors',cursors)
            self.mesh_invalid+=invalid
            if len(events)<self.MESH_IMPORT_BATCH:break
            if time.monotonic()-started>=self.MESH_IMPORT_SECONDS:self.mesh_pending=True;break
        if getattr(self,'mesh_genres_changed',False):
            # 0.6.388: getrennt von catalog_genres_backfilled gemeldet, damit lokaler Nachtrag und Übernahme unterscheidbar bleiben
            self.mesh_genres_changed=False
            diagnostics.event('mesh_genres_adopted',works_total=self.mesh_saved.get('genres',0))
            catalog.invalidate_listings();catalog.drop_genre_listings();catalog.kids_signal_invalidate()
            for hook in list(AFTER_GENRES):
                try:hook()
                except Exception as e:diagnostics.error('after_genres_hook_failed',e)
    def mesh_better(self,c,wid,key):
        old=c.execute('SELECT rank,providers,hlc,node FROM mesh_results WHERE work_id=?',(wid,)).fetchone()
        return old is None or key>meshjournal.stored_order(tuple(old)),old is not None
    def mesh_apply(self,c,event):
        if event['type'] in meshjournal.DOWNLOAD_TYPES:return self.mesh_download_apply(c,event)
        # 0.5.95: signed proof of an Archive.org copy on another system; kept in its own database, checked there.
        if event['type']==meshjournal.RECEIPT:return archive_receipts.accept(self.root,event['node'],event['data'])
        if event['type']==meshjournal.EPISODE:return self.mesh_episode_store(c,event)
        if event['type']==meshjournal.GENRE:return mesh_genre_store(self,c,event)>0
        d=event['data'];rank=meshjournal.RANK[d['outcome']]
        key=meshjournal.order(rank,d.get('providers'),event['hlc'],event['node'],d.get('rules'))
        better,known=self.mesh_better(c,d['work'],key)
        if not better:
            # 0.6.56: a differing manual assignment is shown even when the own one sorts first.
            if d['outcome']=='manual':
                row=next((r for r in (c.execute('SELECT * FROM works WHERE id=?',(i,)).fetchone() for i in (d['work'],d.get('dest')) if i) if r),None)
                if row and row['state']=='manual':self.mesh_conflict(c,row,event)
            return False
        old=c.execute('SELECT payload FROM mesh_results WHERE work_id=?',(d['work'],)).fetchone()
        c.execute('INSERT OR REPLACE INTO mesh_results VALUES(?,?,?,?,?,?)',(d['work'],*key,json.dumps(event)))
        # The work may already be merged here under its own canonical ID (earlier result for the same origin).
        ids=[d['work'],d.get('dest'),json.loads(old[0])['data'].get('dest') if old else None]
        row=next((r for r in (c.execute('SELECT * FROM works WHERE id=?',(i,)).fetchone() for i in ids if i) if r),None)
        return self.mesh_adopt(c,row,event,known) if row else True
    def mesh_adopt(self,c,row,event,known):
        d=event['data'];rank=meshjournal.RANK[d['outcome']];local=meshjournal.RANK.get(row['state'],0)
        if row['state']=='manual':
            # 0.6.56: a manual assignment made on this system is never replaced from another system, not
            # even by a manual one there. A different manual choice is kept as a visible conflict instead.
            if d['outcome']=='manual':self.mesh_conflict(c,row,event)
            return False
        # 0.6.385 (Björn 11.12.2026, Variante A): ein automatisches Ergebnis eines älteren Regel-Stands (ältere App-Version,
        # Ereignisse vor 0.6.385 ohne Angabe) wird gemerkt, aber nicht übernommen – dieses System sucht dann selbst nach seinen
        # neueren Regeln. Sonst überstimmte ein nicht aktualisiertes Gerät Neu-Suchen und Berichtigungen.
        if d['outcome']!='manual' and meshjournal.event_rules(event)<meshjournal.rules_number(metadata.RULES_REV):
            self.mesh_saved['older_rules']=self.mesh_saved.get('older_rules',0)+1;return False
        # Unknown provenance of an equal local result (from before the mesh): keep it.
        if rank<local or (rank==local and not known):return False
        meta=meshjournal.clean_meta(d['meta'])
        if meta is None:return False
        if d['outcome']!='manual' and catalog.work_foreign_identity(c,row['id'],{**meta,'kind':meta.get('kind') or row['kind']}):
            # 0.6.385: eine hier als fremd bekannte (zurückgenommene) Kennung kommt auch über den Verbund nicht zurück. Ohne
            # diese Prüfung meldete die Übernahme Erfolg, save_metadata verwarf sie, und das Werk wurde nie selbst gesucht.
            self.mesh_saved['foreign_blocked']=self.mesh_saved.get('foreign_blocked',0)+1;return False
        if d['outcome']!='review':meta=self.mesh_merge(row,meta)
        if d['outcome']=='review':
            # A weaker instance's "nothing found" must not stop a better equipped one.
            config=self.settings();mine={p for p,k in [('TMDB','tmdb'),('TVDB','tvdb'),('OMDb','omdb')] if config.get(k)}
            if not mine<=set(d.get('providers') or []):return False
        if d['outcome']=='manual':
            catalog.save_metadata(c,row['id'],{**meta,'state':'user_confirmed'})
        else:
            entry=catalog.item(c,row)
            if not entry:return False
            suggestions=meta.get('suggestions') if isinstance(meta.get('suggestions'),list) else []
            recognized=meta if d['outcome'] in ('matched','identified') else None
            if (d['outcome']=='matched' and row['state']=='identified' and row['kind']=='series' and meshjournal.episode_meta(meta)
                    and meta.get('episode_match') in catalog._mesh_episode_sources()):
                # 0.6.388: Folge des Leitgeräts (fernsehserien.de, TVDB/TMDB-Folgenliste) – Schutzprüfungen wie lokal, Vorher-Stand
                # für die Rücknahme; abgelehnt sucht dieses System selbst weiter
                import imdb_archive
                ok,why=catalog.mesh_episode_adopt(c,row,meta,imdb_archive.ACTIVE)
                if not ok:
                    self.mesh_saved['episodes_refused']=self.mesh_saved.get('episodes_refused',0)+1;return False
                self.mesh_saved['episodes']+=1
                c.execute('DELETE FROM metadata_priority WHERE work_id=?',(row['id'],))
                return True
            if d['outcome']=='matched' and row['state']=='identified' and row['kind']=='series' and meshjournal.episode_meta(meta):
                # 0.6.56: an episode confirmed on another system (IMDb archive / sender page); the series
                # itself is known here already, so nothing else is recalculated or propagated.
                catalog.save_metadata(c,row['id'],{**meta,'state':'auto_matched'},'matched')
                self.mesh_saved['episodes']+=1
                c.execute('DELETE FROM metadata_priority WHERE work_id=?',(row['id'],))
                return True
            self.store_outcome(c,row,entry,json.loads(row['meta']),recognized,d['outcome']=='matched',{'candidates':suggestions[:10],'warnings':[]},'review')
        self.mesh_saved['results']+=1
        c.execute('DELETE FROM metadata_priority WHERE work_id=?',(row['id'],))
        return True
    def mesh_merge(self,row,meta):
        """0.6.56: the journal carries only the decision; this system's own offer data (description, episode
        title, broadcast details) stays, identity fields come from the other system."""
        try:local=json.loads(row['meta'] or '{}')
        except (TypeError,ValueError):local={}
        keep={k:v for k,v in local.items() if k not in meshjournal.SHARE_FIELDS and k not in ('suggestions','metadata_warnings','reason')}
        if any(local.get(k)!=meta.get(k) for k in ('provider','reference_id','kind')):
            # Another work: display data recognised for the old identity does not belong to it.
            for k in ('poster','fanart','show_description','show_credits','rating','votes','ratings','networks','studios','discovery_enriched','artwork_provider'):keep.pop(k,None)
        return {**keep,**meta}
    CONFLICT_FIELDS=('kind','title','year','provider','reference_id','season','episode')
    def mesh_conflict(self,c,row,event):
        """Remember a differing manual assignment of another system next to the local one."""
        mine=json.loads(row['meta'] or '{}');theirs=event['data']['meta']
        if all(mine.get(k)==theirs.get(k) for k in self.CONFLICT_FIELDS):
            c.execute('DELETE FROM mesh_conflicts WHERE work_id=?',(row['id'],));return False
        old=c.execute('SELECT payload FROM mesh_conflicts WHERE work_id=?',(row['id'],)).fetchone()
        if old and json.loads(old[0]).get('hlc',0)>=event['hlc']:return False
        name=self.mesh_names.get(event['node'],event['node'][:8])
        c.execute('INSERT OR REPLACE INTO mesh_conflicts VALUES(?,?,?,?,?)',(row['id'],event['node'],name,json.dumps(event),time.time()))
        diagnostics.event('mesh_manual_conflict',work_id=row['id'],node=event['node'][:8])
        return True
    def mesh_conflicts(self,limit=100):
        with self.db() as c:
            out=[]
            for r in c.execute('SELECT * FROM mesh_conflicts ORDER BY seen DESC LIMIT ?',(limit,)).fetchall():
                work=c.execute('SELECT meta,state FROM works WHERE id=?',(r['work_id'],)).fetchone()
                if not work or work['state']!='manual':
                    c.execute('DELETE FROM mesh_conflicts WHERE work_id=?',(r['work_id'],));continue
                mine=json.loads(work['meta'] or '{}');theirs=json.loads(r['payload'])['data']['meta']
                pick=lambda m:{k:m.get(k) for k in self.CONFLICT_FIELDS}
                out.append({'work':r['work_id'],'system':r['name'],'seen':int(r['seen']),'mine':pick(mine),'theirs':pick(theirs)})
            return out
    def mesh_resolve(self,work,action):
        """'keep': local assignment stays; 'adopt': the other system's manual assignment becomes this one's."""
        with self.db() as c:
            r=c.execute('SELECT * FROM mesh_conflicts WHERE work_id=?',(work,)).fetchone()
            if not r:raise ValueError('Abweichung nicht mehr vorhanden')
            c.execute('DELETE FROM mesh_conflicts WHERE work_id=?',(work,))
            if action=='keep':
                diagnostics.event('mesh_conflict_kept',work_id=work);return work
            if action!='adopt':raise ValueError('Unbekannte Aktion')
            meta=meshjournal.clean_meta(json.loads(r['payload'])['data']['meta'])
            if meta is None:raise ValueError('Zuordnung des anderen Systems ist ungültig')
            dest=catalog.save_metadata(c,work,{**meta,'state':'user_confirmed'}) or work
            diagnostics.event('mesh_conflict_adopted',work_id=work)
            return dest
    def mesh_episode_store(self,c,event):
        d=event['data'];stored=False
        for wid in {*d['works'],*([d['dest']] if d.get('dest') else [])}:
            old=c.execute('SELECT until FROM mesh_episodes WHERE work_id=?',(wid,)).fetchone()
            if old and old[0]>=d['until']:continue
            c.execute('INSERT OR REPLACE INTO mesh_episodes VALUES(?,?,?,?,?)',(wid,d['until'],d['archive'],1 if d.get('sender') else 0,event['node']))
            stored=True
        return stored
    def mesh_episode_skip(self,c,row,archive_updated,sender_lookup):
        """Postpone an episode search another system has just done with the same or newer IMDb archive."""
        if self.mesh is None:return False
        ids=[row['id'],*catalog.origin_ids(c,row['id'])];now=time.time()
        found=c.execute('SELECT MAX(until) FROM mesh_episodes WHERE work_id IN (%s) AND until>? AND archive>=? AND node!=? AND sender>=?'%','.join('?'*len(ids)),
                        (*ids,now,int(archive_updated or 0),self.mesh.node,1 if sender_lookup else 0)).fetchone()[0]
        if not found:return False
        c.execute("UPDATE episode_queue SET next_try=?,last_outcome='unresolved_remote',updated=? WHERE work_id=?",(found,now,row['id']))
        self.mesh_saved['episodes_skipped']+=1
        return True
    def mesh_episode_publish(self,c,wid,until,archive_updated,sender_lookup):
        with self.mesh_lock:journal=self.mesh
        if journal is None:return None
        data={'works':sorted({wid,*catalog.origin_ids(c,wid)})[:8],'dest':wid,'outcome':'unresolved','until':int(until),'archive':int(archive_updated or 0),'sender':bool(sender_lookup)}
        try:return journal.append(meshjournal.EPISODE,data)
        except (OSError,ValueError) as e:
            diagnostics.error('mesh_publish_failed',e,work_id=wid);return None
    def mesh_adopt_stored(self,c,row):
        if self.mesh is None:return False
        stored=c.execute('SELECT payload,node FROM mesh_results WHERE work_id=?',(row['id'],)).fetchone()
        if not stored or stored['node']==self.mesh.node:return False
        return self.mesh_adopt(c,row,json.loads(stored['payload']),True)
    def mesh_backfill(self,journal,limit=500):
        state='mesh_backfill_'+journal.node;published=0
        # Pace with the other side: nothing new while the connection fails, at most one batch per 20 s.
        if (self.mesh_peers and all(p.get('error') for p in self.mesh_peers.values())) or time.monotonic()-self.mesh_backfill_at<self.MESH_BACKFILL_PAUSE:return 0
        self.mesh_backfill_at=time.monotonic()
        # Size cap per system (its own share of the folder). Named 'cap': the first build (0.6.56, never issued) reused 'limit'
        # (rows per batch) for the bytes, so the whole backlog went out in one round, before compression was on.
        try:cap=max(10,int(self.settings().get('mesh_journal_mb') or self.MESH_BACKFILL_MB))*1024*1024
        except (TypeError,ValueError):cap=self.MESH_BACKFILL_MB*1024*1024
        if self.mesh_usage.get('own',0)>=cap:
            # Earlier results wait, new results are still shared (they are few and small).
            if not self.mesh_backlog.get('paused'):diagnostics.event('mesh_backfill_paused',bytes=self.mesh_usage.get('own'),limit=cap)
            self.mesh_backlog={**self.mesh_backlog,'done':self.mesh_backlog.get('done',False),'paused':'size','limit_mb':cap//(1024*1024)};return 0
        with self.db() as c:
            cursor=catalog.get_state(c,state,0)
            if cursor=='complete':
                self.mesh_backlog={'done':True,'shared':self.mesh_backlog.get('shared',0)};return 0
            rows=c.execute("SELECT rowid AS rid,* FROM works WHERE rowid>? AND state IN ('manual','matched','identified') ORDER BY rowid LIMIT ?",(cursor,limit)).fetchall()
            for row in rows:
                cursor=row['rid'];meta=json.loads(row['meta'] or '{}')
                origin=c.execute('SELECT node FROM mesh_results WHERE work_id=?',(row['id'],)).fetchone()
                if origin and origin[0]!=journal.node:continue   # came from another system, it shares it itself
                providers=[meta['provider']] if meta.get('provider') in ('TMDB','TVDB','OMDb') else []
                kind='match.manual' if row['state']=='manual' else 'match.result'
                for wid in catalog.origin_ids(c,row['id']):
                    if mesh_origin_separate(c,wid,row['id']):continue
                    if self.mesh_publish(c,kind,wid,row['id'],row['state'],meta,providers):published+=1
            catalog.set_state(c,state,cursor if rows else 'complete')
            if rows:
                left=c.execute("SELECT COUNT(*) FROM works WHERE rowid>? AND state IN ('manual','matched','identified')",(cursor,)).fetchone()[0]
                self.mesh_backlog={'done':False,'shared':self.mesh_backlog.get('shared',0)+published,'left':left}
            else:self.mesh_backlog={'done':True,'shared':self.mesh_backlog.get('shared',0)}
        if published:diagnostics.event('mesh_backfill',published=published)
        return published
    def mesh_receipts(self,journal=None,folder=None):
        """Announce this system's Archive.org receipts (archive_receipts) the Verbund has not seen yet."""
        if journal is None:
            with self.mesh_lock:journal=self.mesh
            if journal is None:return 0
        if folder is not None:
            # Another Verbund folder has not seen any of them: announce all once more.
            with self.db() as c:
                if catalog.get_state(c,'mesh_receipt_folder')!=folder:
                    archive_receipts.republish(self.root);catalog.set_state(c,'mesh_receipt_folder',folder)
        items=archive_receipts.unpublished(self.root);sent=[]
        for data in items:
            try:journal.append(meshjournal.RECEIPT,data);sent.append(data)
            except (OSError,ValueError) as e:
                diagnostics.error('mesh_receipt_failed',e);break
        if sent:
            try:journal.flush(force=True)
            except OSError:pass
            archive_receipts.mark_published(self.root,sent);diagnostics.event('mesh_receipts_published',count=len(sent))
        return len(sent)
    def mesh_publish(self,c,kind,wid,dest,outcome,meta,providers):
        with self.mesh_lock:journal=self.mesh
        if journal is None:return None
        meta=meshjournal.share_meta(meta,outcome)
        data={'work':wid,'dest':dest,'outcome':outcome,'meta':meta,'providers':[p for p in providers if p in ('TMDB','TVDB','OMDb')],'rules':metadata.RULES_REV}
        try:
            try:event=journal.append(kind,data)
            except ValueError:
                meta.pop('suggestions',None);event=journal.append(kind,data)
        except (OSError,ValueError) as e:
            diagnostics.error('mesh_publish_failed',e,work_id=wid);return None
        key=meshjournal.order(meshjournal.RANK[outcome],data['providers'],event['hlc'],journal.node,data['rules'])
        if self.mesh_better(c,wid,key)[0]:c.execute('INSERT OR REPLACE INTO mesh_results VALUES(?,?,?,?,?,?)',(wid,*key,json.dumps(event)))
        return event
    def mesh_manual(self,c,wid,dest,meta):
        return self.mesh_publish(c,'match.manual',wid,dest,'manual',meta,[])

    # Downloads: one instance loads a title, MeshSync distributes the file, the others only record it.
    def mesh_download_key(self,job):
        works={catalog.download_identity(job['metadata'])}
        found=None
        with self.db() as c:
            found=c.execute('SELECT work_id FROM offers WHERE id=?',(job.get('source',{}).get('_id'),)).fetchone()
        if found:works.add(found[0])
        return catalog.download_identity(job['metadata']),sorted(works)
    def mesh_download_block(self,c,meta,work_id=None):
        """Message if another instance is loading or has shared this title, else None."""
        with self.mesh_lock:journal=self.mesh
        if journal is None:return None
        r=catalog.mesh_download_row(c,meta,work_id)
        if not r or r['node']==journal.node:return None
        if r['state']=='claim' and r['until']>time.time():return 'Wird bereits auf „%s“ geladen.'%r['name']
        if r['state']=='done' and r['path']:
            return 'Bereits auf „%s“ geladen'%r['name']+(' und hier vorhanden.' if r['local'] else '; MeshSync überträgt die Datei.')
        return None
    def mesh_download_elsewhere(self,c,meta,work_id=None):
        """0.6.394 (Björn 11.12.2026 „Abo überspringen, Hinweis zeigen“): Name des Geräts, das diesen Titel fertig geladen hat,
        ohne dass die Datei über einen geteilten Ordner hierher kommt (download.done ohne Pfad), sonst None. Hart gesperrt wird
        nicht: nur automatische Abo-Downloads lassen den Titel aus."""
        with self.mesh_lock:journal=self.mesh
        if journal is None:return None
        r=catalog.mesh_download_row(c,meta,work_id)
        if not r or r['node']==journal.node or r['state']!='done' or r['path']:return None
        return r['name'] or r['node'][:8]
    def mesh_abo_skip(self,c,job,work_id=None):
        """Mediathek-Abo-Auftrag (nicht von Hand wiederholt), dessen Titel ein anderes Gerät fertig hat: Auftrag auf 'remote' mit
        Hinweis setzen. Returns True, wenn übersprungen. YouTube-Abos laden bewusst je Gerät (Portal-Aufträge, local_only:
        offline unterwegs, z. B. Air im Auto; BEFUND-06394 H1)."""
        if job.get('force_now') or not job.get('subscription_id'):return False
        elsewhere=self.mesh_download_elsewhere(c,job['metadata'],work_id)
        if not elsewhere:return False
        job.update(state='remote',note='Auf „%s“ schon geladen – das Abo lädt den Titel hier nicht. „Erneut“ lädt ihn trotzdem.'%elsewhere,
                   mesh_skipped=elsewhere)
        c.execute('UPDATE jobs SET payload=?,state=? WHERE id=?',(json.dumps(job),'remote',job['id']))
        diagnostics.event('mesh_abo_skipped',job_id=job['id'],origin=job.get('origin') or 'mediathek')
        return True
    def mesh_download_publish(self,kind,job,**extra):
        with self.mesh_lock:journal=self.mesh
        if journal is None:return None
        key,works=self.mesh_download_key(job)
        data={'key':key,'works':works,'title':str(job['metadata'].get('episode_title') or job['metadata'].get('title') or '')[:300],**extra}
        try:event=journal.append(kind,data)
        except (OSError,ValueError) as e:
            diagnostics.error('mesh_publish_failed',e,download=key);return None
        with self.db() as c:self.mesh_download_store(c,event,journal.name,local=extra.get('local'))
        if kind!='download.claim':
            try:journal.flush(force=True)  # finished or released downloads matter to the others right away
            except OSError:pass
        return event
    def mesh_claim(self,job):
        return self.mesh_download_publish('download.claim',job,until=int(time.time())+meshjournal.CLAIM_SECONDS)
    def mesh_release(self,job):
        return self.mesh_download_publish('download.release',job)
    def mesh_done(self,job):
        with self.mesh_lock:journal=self.mesh
        if journal is None:return None
        path=Path(job.get('path') or job.get('target') or '')
        root=meshjournal.sync_root(path.parent) if path.is_file() else None
        rel=None
        if root:
            try:rel=meshjournal.safe_relative(path.resolve().relative_to(root).as_posix())
            except ValueError:rel=None
        digest=hashlib.sha256()
        with path.open('rb') as f:
            for chunk in iter(lambda:f.read(1024*1024),b''):digest.update(chunk)
        return self.mesh_download_publish('download.done',job,path=rel,size=path.stat().st_size,sha256=digest.hexdigest(),local=str(path))
    def mesh_download_store(self,c,event,name,local=None):
        d=event['data'];kind=event['type'].split('.',1)[1]
        old=c.execute('SELECT * FROM mesh_downloads WHERE key=?',(d['key'],)).fetchone()
        if old:
            # A finished download stays authoritative; only a newer completion replaces it.
            if old['state']=='done' and kind!='done':return False
            if kind=='release' and old['node']!=event['node']:return False
            if old['hlc']>=event['hlc'] and not (kind=='done' and old['state']!='done'):return False
        c.execute('INSERT OR REPLACE INTO mesh_downloads VALUES(?,?,?,?,?,?,?,?,?,?)',(d['key'],event['node'],name,kind,d.get('until',0),d.get('path'),d.get('size'),event['hlc'],local,json.dumps(d.get('works',[]))))
        for work in d.get('works',[]):c.execute('INSERT OR REPLACE INTO mesh_download_works VALUES(?,?)',(work,d['key']))
        if kind=='done':
            for identity in {d['key'],*d.get('works',[])}:
                c.execute('INSERT OR IGNORE INTO downloaded_items VALUES(?,?,?)',(identity,local or '',time.time()))
        return True
    def mesh_download_apply(self,c,event):
        name=self.mesh_names.get(event['node'],event['node'][:8])
        if not self.mesh_download_store(c,event,name):return False
        if event['type']=='download.done':self.mesh_check_local(event['data']['key'],c)
        return True
    def mesh_check_local(self,key=None,c=None):
        """Mark shared downloads as present once MeshSync has delivered the complete file here."""
        root=meshjournal.sync_root(self.settings().get('download_dir') or '')
        if root is None:return 0
        def run(c):
            found=0
            rows=c.execute("SELECT * FROM mesh_downloads WHERE state='done' AND path IS NOT NULL AND local IS NULL"+(' AND key=?' if key else ' LIMIT 200'),(key,) if key else ()).fetchall()
            for r in rows:
                target=root/r['path']
                try:ok=target.is_file() and not target.is_symlink() and target.stat().st_size==r['size']
                except OSError:ok=False
                if not ok:continue
                c.execute('UPDATE mesh_downloads SET local=? WHERE key=?',(str(target),r['key']))
                for identity in {r['key'],*json.loads(r['works'] or '[]')}:
                    c.execute('INSERT OR REPLACE INTO downloaded_items VALUES(?,?,?)',(identity,str(target),time.time()))
                found+=1
            return found
        if c is not None:return run(c)
        with self.db() as c:return run(c)
