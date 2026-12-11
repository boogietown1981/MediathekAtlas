import subprocess,sys,tempfile,types
import json, os, secrets, signal, socketserver, sqlite3, threading, time, webbrowser, urllib.parse, hashlib, re
from pathlib import Path
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
import download_retry,metadata,provider_stats,imdb_archive,artwork,negative_cache,http_timing,portal_title,job_queue,netcheck,task_control,ui_prefs,unified_index,portal_snapshot,download_quality,categories
import core, downloads, runtime_tools, catalog, catalog_service, diagnostics, series_download, access, meshjournal, meshpeer, streaming, local_library, subscriptions, netzkino, video_backfill, portal_sources, portal_control, portal_metadata_policy, netzkino_details, yt_dlp_probe, netzkino_enrichment, netzkino_downloads, ytdl_bridge, pluto, pluto_downloads, pluto_enrichment, justwatch, justwatch_downloads, justwatch_enrichment, rakuten, rakuten_downloads, rakuten_enrichment, youtube, youtube_downloads, youtube_enrichment, live_tv, db_backup, archive_downloads, joyn, joyn_enrichment, toggo, toggo_enrichment,crunchyroll,crunchyroll_enrichment,samsung_tvplus, plex, plex_downloads, plex_enrichment, servustv, servustv_enrichment, servustv_downloads, redbulltv, redbulltv_enrichment, redbulltv_downloads, dmax, dmax_enrichment, filmfriend, filmfriend_enrichment, dailyme, dailyme_enrichment, sender_live, rtlplus, rtlplus_enrichment, youtube_abos, youtube_discover, epg
import kids_lock,fs_browse,netshares,series_autoload,local_titles,lokal,lokal_purge,lokal_enrichment,api_keys,page_scripts,watch_state,kids_catalog,kids_rules,storage_policy,archive_recognition,archive_probe_queue,platform_registry,archive_selection,archive_uploaders,archive_transfer,archive_extras,encoder,archive_receipts,light_theme,system_monitor,planner,routing,languages,watch_home,tracks
from version import VERSION
from contextlib import contextmanager
import storage_locations
# 0.6.20: HOME = Startordner (Programmkopie, Startprotokoll, Instanzsperre, storage.json); ROOT = Datenordner
# (System und Datenbank), standardmäßig derselbe Ordner, nach einem Umzug z. B. ein externes Laufwerk.
HOME=storage_locations.default_home()
HOME.mkdir(parents=True,exist_ok=True);os.chmod(HOME,0o700)
# NAS packages listen on the LAN with a fixed port; that always requires a login.
LISTEN=os.environ.get('MEDIATHEKATLAS_LISTEN','127.0.0.1')
PORT=int(os.environ.get('MEDIATHEKATLAS_PORT','0') or 0)
# 0.6.20: Neustart nach einem Umzug nimmt denselben Port, damit die offene Seite sich neu verbinden kann.
RESTART_PORT=int(os.environ.pop('MEDIATHEKATLAS_RESTART_PORT','0') or 0)
if not PORT and RESTART_PORT:PORT=RESTART_PORT
RESTART=threading.Event()
LOST_EXIT=[0]
NETWORK=LISTEN not in ('127.0.0.1','localhost','::1') or os.environ.get('MEDIATHEKATLAS_LOGIN')=='1'
MANAGED=os.environ.get('MEDIATHEKATLAS_MANAGED','')
def _default_download_dir():
    # 0.5.80: Windows and Linux name the video folder "Videos"; an existing ~/Movies keeps its role.
    home=Path.home()
    if __import__('sys').platform!='darwin' and not (home/'Movies').is_dir():return str(home/'Videos'/'MediathekAtlas')
    return str(home/'Movies'/'MediathekAtlas')
DEFAULT_DOWNLOAD_DIR=os.environ.get('MEDIATHEKATLAS_DOWNLOAD_DIR') or _default_download_dir()
SESSION_COOKIE='mediathekatlas_session'
INSTANCE=None
if __name__=='__main__':
    from instance import Instance
    INSTANCE=Instance(HOME)
    # 0.6.46: gesunde Instanz im Browser öffnen; eine startende/endende abwarten; eine hängende beenden und übernehmen.
    import instance as _instance
    _claimed=_instance.claim(INSTANCE,opener=None if '--no-browser' in sys.argv else webbrowser.open,managed=bool(MANAGED),
                             log=lambda text:print(text,flush=True))
    if _claimed!='acquired':raise SystemExit(0 if _claimed=='reused' else 1)
    INSTANCE.mark('starting',VERSION)
try:
    # 0.6.20: schließt einen vorbereiteten Umzug ab und wartet bis zu 30 s auf ein externes Laufwerk.
    ROOT=storage_locations.data_root(HOME,wait=30 if __name__=='__main__' else 0)
except storage_locations.Unavailable as e:
    print(str(e),file=sys.stderr,flush=True)
    if __name__=='__main__':raise SystemExit(storage_locations.UNAVAILABLE_EXIT)
    raise
ROOT.mkdir(parents=True,exist_ok=True)
try:os.chmod(ROOT,0o700)
except OSError:pass   # z. B. exFAT/SMB ohne Unix-Rechte
os.environ['MEDIATHEKATLAS_DATA_DIR']=str(ROOT)
diagnostics.setup(ROOT,HOME)
try:diagnostics.register_private(*lokal.excludes(ROOT))   # 0.6.260: ausgeschlossene Ordner nie im Export
except Exception:pass
metadata.configure_provider_state(ROOT/'provider-pauses.json')
negative_cache.configure(ROOT/'provider-negative.sqlite')
diagnostics.event('application_start',version=VERSION,network=NETWORK,managed=MANAGED or None)
ACCESS=access.Access(ROOT,[DEFAULT_DOWNLOAD_DIR]) if NETWORK else None
TOKEN=secrets.token_urlsafe(32);STOP=threading.Event();PLANNER=[None]   # 0.6.0: the running planner (planner.py)
def token_ok(value):
    """Seitenschlüssel zeitkonstant vergleichen (Code-Review 0.6.252 S3)."""
    return isinstance(value,str) and secrets.compare_digest(value,TOKEN)
ROUTES=routing.Table()   # 0.6.1: every address with a fixed path (see the route table below Handler)
diagnostics.register_secrets(TOKEN)

def job_ids(q):
    """?id=<one> or ?ids=<a>,<b>,… (0.5.45 series pages, at most 1000 ids)."""
    ids=[x for x in ','.join(q.get('ids',[])).split(',') if x][:1000]
    return ids or q.get('id',[''])[0] or None


@contextmanager
def db(timeout=30):
    c=sqlite3.connect(ROOT/'catalog.db',timeout=timeout);c.row_factory=sqlite3.Row
    # 0.6.42: WAL + NORMAL syncs only at checkpoints instead of on every small commit. On an
    # external USB disk (Björn: /Volumes/Docking-2) FULL made each commit wait for the disk and
    # other writers ran into „database is locked“. WAL+NORMAL cannot corrupt the database; after a
    # power cut at most the last commits are missing and are redone by the workers.
    c.execute('PRAGMA synchronous=NORMAL')
    try:
        with c:yield c
    finally:c.close()
# 0.6.35: Startschritte mit Dauer ins Startprotokoll (Björn: 0.6.34 hing vor dem Webserver, ohne Hinweis).
_BOOT=time.monotonic()
def _boot(step):
    # stderr: stdout's first line is the URL that launchers and NAS scripts read.
    if __name__=='__main__':print(f'Start: {step} ({time.monotonic()-_BOOT:.1f} s)',file=sys.stderr,flush=True)
_boot('Datenbank öffnen: '+str(ROOT/'catalog.db'))
with db() as c:
    c.execute('PRAGMA journal_mode=WAL')
    c.executescript('CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY,payload TEXT);CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,payload TEXT,state TEXT);CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY,payload TEXT);CREATE TABLE IF NOT EXISTS metadata_cache(id TEXT PRIMARY KEY,payload TEXT,checked REAL);')
    # 0.6.35: Indizes mit vollem Tabellendurchlauf entstehen erst nach dem Start im Hintergrund.
    catalog.initialize(c,defer_heavy=__name__=='__main__')
    catalog.note_app_version(c,VERSION,diagnostics.event)   # 0.6.328: Hinweis für Datenbanken vor der Grenzversion
    _boot('Katalogschema geprüft')
    subscriptions.initialize(c)
    series_autoload.initialize(c)
    portal_sources.initialize(c)
    portal_control.initialize(c)
    archive_probe_queue.initialize(c)   # L4: Spurprüfung im Hintergrund (Standard aus)
    kids_rules.ensure(c);kids_rules.apply_limit(c)   # 0.6.99: Altersgrenze und Eltern-Freigaben der Kinderecke
    if not catalog.get_state(c,'legacy_imported',False):
        catalog.ingest(c,[json.loads(r[0]) for r in c.execute('SELECT payload FROM records').fetchall()])
        catalog.set_state(c,'legacy_imported',True)
    for completed in c.execute("SELECT payload FROM jobs WHERE state='done'").fetchall():
        done_job=json.loads(completed[0])
        # Time-limited Netzkino copies never mark Mediathek works as downloaded.
        if not netzkino_downloads.is_portal(done_job):catalog.mark_downloaded(c,done_job)
    catalog.recover_download_queue(c)
_boot('Datenbank bereit')

# 0.6.42: Einstellungen werden von allen Hintergrundschleifen und jeder Statusabfrage gelesen
# (Björn 20.11.: Teil „settings“ von /api/state 2–12 s, je Aufruf eine neue Verbindung zur Datenbank
# auf USB). Der gespeicherte Text bleibt kurz im Speicher; jede Änderung über store_settings
# verwirft ihn sofort. Jeder Aufruf bekommt ein eigenes, frisch dekodiertes dict.
_SETTINGS_CACHE={'payload':None,'at':0.0,'gen':0};_SETTINGS_LOCK=threading.Lock();SETTINGS_TTL=15.0
def invalidate_settings():
    with _SETTINGS_LOCK:_SETTINGS_CACHE['payload']=None;_SETTINGS_CACHE['at']=0.0;_SETTINGS_CACHE['gen']+=1
def store_settings(c,s):
    payload=json.dumps(s)
    c.execute('INSERT OR REPLACE INTO settings VALUES(1,?)',(payload,))
    # 0.6.53 (ported into 0.6.54): write-through instead of only discarding. store_settings runs inside the caller's
    # transaction; a reader between this call and the commit read the old row from the database and
    # kept it for 15 s (CI: a removed Verbund connection was still listed). The generation counter
    # stops a reader that started before the change from caching the old value afterwards.
    with _SETTINGS_LOCK:_SETTINGS_CACHE.update(payload=payload,at=time.monotonic(),gen=_SETTINGS_CACHE['gen']+1)
def _settings_payload():
    with _SETTINGS_LOCK:
        if _SETTINGS_CACHE['payload'] is not None and time.monotonic()-_SETTINGS_CACHE['at']<SETTINGS_TTL:return _SETTINGS_CACHE['payload']
        gen=_SETTINGS_CACHE['gen']
    with db() as c:r=c.execute('SELECT payload FROM settings WHERE id=1').fetchone()
    payload=r[0] if r else '{}'
    with _SETTINGS_LOCK:
        if _SETTINGS_CACHE['gen']!=gen:return _SETTINGS_CACHE['payload'] or payload
        _SETTINGS_CACHE['payload']=payload;_SETTINGS_CACHE['at']=time.monotonic()
    return payload
def settings():
    stored=json.loads(_settings_payload())
    diagnostics.register_secrets(stored.get('tmdb'),stored.get('omdb'),stored.get('youtube'),stored.get('tvdb'),stored.get('tvdb_pin'),stored.get('fanart'),stored.get('fanart_personal'),stored.get('mesh_key'),stored.get('mesh_secret'),stored.get('mesh_secret_previous'),*[p['key'] for p in meshpeer.peer_list(stored)])
    return {'download_dir':DEFAULT_DOWNLOAD_DIR,'cache_dir':'','tmdb':'','omdb':'','youtube':'','tvdb':'','tvdb_pin':'','fanart':'','fanart_personal':'','auto_catalog':True,'auto_metadata':True,'scan_priority':'balanced','complete_series':True,'metadata_workers':2,'episode_workers':2,'sender_direct_lookup':True,'live_subtitles':False,'fernsehserien':True,'fs_episodes':True,'db_episodes':True,'sender_count':False,'library_dirs':[],**stored,'imdb_generation':IMDB.updated if 'IMDB' in globals() else 0}

# 0.5.53: the YouTube catalogue reads the API key from the settings on each run (never cached on disk elsewhere).
youtube.configure(lambda:settings().get('youtube',''))
# 0.6.7: YouTube-Abos lesen Schlüssel und Downloadordner ebenso bei jeder Prüfung; Aufträge gehen in catalog.db.
youtube_abos.configure(db=db,settings=settings)

def series_autoload_summary():
    with db() as c:return series_autoload.summary(ROOT,c,settings())

def record(i):
    with db() as c:
        found=catalog.source(c,i)
        if found:return found
        r=c.execute('SELECT payload FROM records WHERE id=?',(i,)).fetchone()
    if not r:raise ValueError('Eintrag nicht gefunden; Suche wiederholen')
    return json.loads(r[0])

def put_job(j):
    if j['state']=='done':netzkino_downloads.stamp(j)
    # 0.6.117 (Mac-Prüfung 0.6.116: 2× background_worker_failed „database is locked“ im Download-Worker während der
    # Start-Heilungen): a busy database delays the write instead of ending the download. A progress update is
    # dropped after the first busy wait (the next one follows within seconds); a final state is written in any case.
    progress=j.get('state')=='downloading'
    for attempt in range(1 if progress else 10):
        try:
            with db() as c:
                c.execute('INSERT OR REPLACE INTO jobs VALUES(?,?,?)',(j['id'],json.dumps(j),j['state']))
                if j['state']=='queued':job_queue.supersede(c,j)
                if j['state']=='done' and not netzkino_downloads.is_portal(j):catalog.mark_downloaded(c,j)
            break
        except sqlite3.OperationalError as e:
            if not catalog_service.sqlite_busy(e):raise
            SERVICE.sqlite_busy_count+=1
            if progress:return
            if attempt==9:raise
            STOP.wait(2)
    # 0.6.148: geladene Titel stehen in Katalog und Kinderecke vorn – nach einem fertigen Download neu ordnen
    if j['state']=='done':
        try:local_titles.invalidate();unified_index.invalidate(soft=True)   # weich: bisherige Liste antwortet weiter; Kinderecke folgt nach TTL
        except Exception:pass
    # 0.5.61: subtitle files listed in the Archive.org manifest go next to the finished video.
    if j['state']=='done' and j.get('origin')==archive_downloads.ORIGIN and j.get('sidecars') and not j.get('sidecars_fetched'):
        def subtitles(job=dict(j)):
            try:
                names=archive_downloads.fetch_sidecars(job)
                if names:diagnostics.event('archive_sidecars_saved',count=len(names))
            except Exception as e:diagnostics.error('archive_sidecars_failed',e)
        threading.Thread(target=subtitles,daemon=True,name='archive_sidecars').start()

def film_platforms(offline):
    # Film platforms with own catalogues (dashboard cards): catalogue, IMDb/TVDB check, offline copies.
    nk=netzkino.state(ROOT);pl=pluto.state(ROOT);jw=justwatch.state(ROOT);rk=rakuten.state(ROOT);yt=youtube.state(ROOT);jy=joyn.state(ROOT);tg=toggo.state(ROOT);cr=crunchyroll.state(ROOT);px=plex.state(ROOT);sv=servustv.state(ROOT);rb=redbulltv.state(ROOT);rp=rtlplus.state(ROOT);dx=dmax.state(ROOT);ff=filmfriend.state(ROOT);dm=dailyme.state(ROOT)
    return [
        {'source':'netzkino','name':'Netzkino','titles':nk.get('catalog_count',0),'last_success':nk.get('last_success',0),
         'last_result':nk.get('last_result'),'running':nk.get('running'),'reference':netzkino_enrichment.metrics(ROOT),
         'offline':offline['netzkino'],'offline_days':netzkino_downloads.OFFLINE_DAYS},
        {'source':'pluto','name':'Pluto TV','titles':(pl.get('movies',0) or 0)+(pl.get('series',0) or 0),
         'channels':pl.get('channels',0),'last_success':pl.get('last_success',0),'last_result':pl.get('last_result'),
         'running':pl.get('running'),'reference':pluto_enrichment.metrics(ROOT),
         'offline':offline['pluto'],'offline_days':pluto_downloads.OFFLINE_DAYS},
        {'source':'justwatch','name':'JustWatch TV','titles':(jw.get('movies',0) or 0)+(jw.get('series',0) or 0),
         'playable':jw.get('playable',0),'last_success':jw.get('last_success',0),'last_result':jw.get('last_result'),
         'running':jw.get('running'),'reference':justwatch_enrichment.metrics(ROOT),
         'offline':offline['justwatch'],'offline_days':justwatch_downloads.OFFLINE_DAYS},
        {'source':'rakuten','name':'Rakuten TV','titles':(rk.get('movies',0) or 0)+(rk.get('series',0) or 0),
         'channels':rk.get('channels',0),'protected':rk.get('protected',0),'last_success':rk.get('last_success',0),'last_result':rk.get('last_result'),
         'running':rk.get('running'),'reference':rakuten_enrichment.metrics(ROOT),
         'offline':offline['rakuten'],'offline_days':rakuten_downloads.OFFLINE_DAYS},
        {'source':'joyn','name':'Joyn','titles':(jy.get('movies',0) or 0)+(jy.get('series',0) or 0),
         'channels':jy.get('channels',0),'plus':jy.get('plus',0),'protected':jy.get('protected',0),'last_success':jy.get('last_success',0),
         'last_result':jy.get('last_result'),'running':jy.get('running'),'reference':joyn_enrichment.metrics(ROOT),
         'offline':offline.get('joyn',{}),'offline_days':0},
        {'source':'toggo','name':'TOGGO','titles':(tg.get('movies',0) or 0)+(tg.get('series',0) or 0),'plus':tg.get('plus',0),
         'protected':tg.get('protected',0),'protection':tg.get('protection'),'last_success':tg.get('last_success',0),
         'last_result':tg.get('last_result'),'running':tg.get('running'),'reference':toggo_enrichment.metrics(ROOT),
         'offline':offline.get('toggo',{}),'offline_days':0,'offline_note':'TOGGO-Titel werden nicht offline gespeichert'},
        {'source':'crunchyroll','name':'Crunchyroll','titles':(cr.get('movies',0) or 0)+(cr.get('series',0) or 0),'plus':cr.get('plus',0),
         'protected':cr.get('protected',0),'protection':'drm','last_success':cr.get('last_success',0),
         'last_result':cr.get('last_result'),'running':cr.get('running'),'progress':cr.get('progress',''),'reference':crunchyroll_enrichment.metrics(ROOT),
         'offline':offline.get('crunchyroll',{}),'offline_days':0,'offline_note':'Crunchyroll-Titel werden nicht offline gespeichert (Kopierschutz, nur mit Abo)'},
        {'source':'plex','name':'Plex','titles':(px.get('movies',0) or 0)+(px.get('series',0) or 0),'channels':px.get('channels',0),
         'protected':px.get('protected',0),'last_success':px.get('last_success',0),'last_result':px.get('last_result'),
         'running':px.get('running'),'reference':plex_enrichment.metrics(ROOT),
         'offline':offline.get('plex',{}),'offline_days':plex_downloads.OFFLINE_DAYS},
        {'source':'servustv','name':'ServusTV','titles':(sv.get('movies',0) or 0)+(sv.get('series',0) or 0),'channels':sv.get('channels',0),
         'last_success':sv.get('last_success',0),'last_result':sv.get('last_result'),
         'running':sv.get('running'),'reference':servustv_enrichment.metrics(ROOT),
         'offline':offline.get('servustv',{}),'offline_days':servustv_downloads.OFFLINE_DAYS},
        {'source':'redbulltv','name':'Red Bull TV','titles':(rb.get('movies',0) or 0)+(rb.get('series',0) or 0),'channels':rb.get('channels',0),
         'last_success':rb.get('last_success',0),'last_result':rb.get('last_result'),
         'running':rb.get('running'),'reference':redbulltv_enrichment.metrics(ROOT),
         'offline':offline.get('redbulltv',{}),'offline_days':redbulltv_downloads.OFFLINE_DAYS},
        {'source':'dmax','name':'DMAX & TLC','titles':dx.get('series',0) or 0,'protected':dx.get('protected',0),
         'last_success':dx.get('last_success',0),'last_result':dx.get('last_result'),
         'running':dx.get('running'),'reference':dmax_enrichment.metrics(ROOT),
         'offline':offline.get('dmax',{}),'offline_days':0,'offline_note':'DMAX und TLC erlauben Downloads nur in den eigenen Apps'},
        {'source':'filmfriend','name':'filmfriend','titles':ff.get('movies',0) or 0,'protected':ff.get('movies',0) or 0,
         'last_success':ff.get('last_success',0),'last_result':ff.get('last_result'),
         'running':ff.get('running'),'reference':filmfriend_enrichment.metrics(ROOT),
         'offline':offline.get('filmfriend',{}),'offline_days':0,'offline_note':'filmfriend läuft nur nach Anmeldung mit Bibliotheksausweis'},
        {'source':'dailyme','name':'dailyme TV','titles':(dm.get('movies',0) or 0)+(dm.get('series',0) or 0),'protected':(dm.get('movies',0) or 0)+(dm.get('series',0) or 0),
         'last_success':dm.get('last_success',0),'last_result':dm.get('last_result'),
         'running':dm.get('running'),'reference':dailyme_enrichment.metrics(ROOT),
         'offline':offline.get('dailyme',{}),'offline_days':0,'offline_note':'Offline nur in der dailyme-App; Wiedergabe nur bei dailyme.de'},
        {'source':'rtlplus','name':'RTL+','titles':(rp.get('movies',0) or 0)+(rp.get('series',0) or 0),
         'protected':(rp.get('movies',0) or 0)+(rp.get('series',0) or 0),'protection':'drm','last_success':rp.get('last_success',0),
         'last_result':rp.get('last_result'),'running':rp.get('running'),'reference':rtlplus_enrichment.metrics(ROOT),
         'offline':offline.get('rtlplus',{}),'offline_days':0,'offline_note':'RTL+-Titel werden nicht offline gespeichert (Kopierschutz)'},
        {'source':'youtube','name':'YouTube','titles':(yt.get('movies',0) or 0)+(yt.get('series',0) or 0),
         'playable':yt.get('playable',0),'sources':yt.get('sources',0),'last_success':yt.get('last_success',0),
         'last_result':yt.get('last_result'),'running':yt.get('running'),'reference':youtube_enrichment.metrics(ROOT),
         'offline':offline['youtube'],'offline_days':youtube_downloads.OFFLINE_DAYS,
         'offline_note':yt.get('offline_note',''),'key_set':yt.get('key_set'),
         'music':yt.get('music',0),'tracks':yt.get('tracks',0),'progress':yt.get('progress','')},
        lokal_platform()]

def lokal_platform():
    """0.6.193 (Björn 30.11.: „sehe ich sie im Dashboard nicht“, L3): Lokale Medien in der Übersicht wie eine Plattform –
    Bestand, Werkzuordnung, Einlesen (läuft/zuletzt/nächstes, Fortschritt)."""
    st=lokal.state(ROOT);pr=st.get('progress') or {}
    progress=''
    if st.get('running') and pr:
        progress='Ordner %s von %s'%(pr.get('folder_no',0),pr.get('folders',0))+(' · %s von %s Dateien'%(pr.get('done',0),pr.get('files',0)) if pr.get('files') else '')
        if st.get('queued'):progress+=' · danach noch einmal'
    waiting=sum(1 for f in st.get('folders') or [] if f.get('pending'))
    return {'source':'lokal','name':'Lokale Medien','titles':int(st.get('movies') or 0)+int(st.get('series') or 0),
            'movies':st.get('movies',0),'series':st.get('series',0),'episodes':st.get('episodes',0),'with_nfo':st.get('with_nfo',0),
            'local_offline':st.get('offline',0),'folders':len(st.get('dirs') or []),'folders_waiting':waiting,
            'last_success':st.get('last_attempt') or 0,'next_attempt':st.get('next_attempt') or 0,
            'last_result':{'ok':'complete','partial':'partial','error':'failed'}.get(st.get('last_result'),''),
            'last_error':st.get('last_error') or '','running':bool(st.get('running')),'progress':progress,
            'reference':lokal_enrichment.metrics(ROOT),'offline':{},'offline_days':0,
            'offline_note':'Eigene Dateien – immer offline verfügbar, solange der Ordner erreichbar ist'}

# 0.5.55: Verwaltung → Aufgaben. One list of all background tasks with what they are doing.
_PORTAL_MODULES=platform_registry.MODULES
_TASKS_CACHE=(float('-inf'),{})
def _portal_titles(key,state):
    if key=='netzkino':return int(state.get('catalog_count') or 0)
    return int(state.get('movies') or 0)+int(state.get('series') or 0)
def task_details():
    """Slow-ish numbers (one SQLite read per platform), cached for a few seconds."""
    global _TASKS_CACHE
    if time.monotonic()-_TASKS_CACHE[0]<4:return _TASKS_CACHE[1]
    out={}
    for key,(module,enrichment) in _PORTAL_MODULES.items():
        try:
            st=module.state(ROOT);titles=_portal_titles(key,st)
            out['catalog:'+key]={'running':bool(st.get('running')),'auto':bool(st.get('auto')),'titles':titles,
                'last_success':st.get('last_success') or 0,'next_attempt':st.get('next_attempt') or 0,
                'last_result':st.get('last_result') or '','last_error':st.get('last_error') or ''}
            ref=enrichment.metrics(ROOT) or {};checked=int(ref.get('checked') or 0)
            # 0.6.27: Zeitpunkt der neuesten und der ältesten Prüfung („von wann ist der Stand?“)
            out['enrich:'+key]={'checked':min(checked,titles) if titles else checked,'total':titles,
                'last_checked':ref.get('last_checked') or 0,'oldest_checked':ref.get('oldest_checked') or 0}
        except Exception as e:
            out['catalog:'+key]={'error':core.safe_error(e)}
    try:
        st=samsung_tvplus.state(ROOT)
        out['catalog:samsung']={'running':st['running'],'auto':st['auto'],'titles':st['channels'],'last_success':st['last_success'],
            'next_attempt':st['next_attempt'],'last_result':st['last_result'],'last_error':st['last_error']}
    except Exception as e:out['catalog:samsung']={'error':core.safe_error(e)}
    try:   # 0.6.182: Lokale Medien als Aufgabe (Einlesen mit Rhythmus, Werkzuordnung)
        st=lokal.state(ROOT);titles=int(st.get('movies') or 0)+int(st.get('series') or 0)
        out['catalog:lokal']={'running':bool(st.get('running')),'auto':bool(st.get('auto')),'titles':titles,
            'last_success':st.get('last_attempt') or 0,'next_attempt':st.get('next_attempt') or 0,'last_attempt':st.get('last_attempt') or 0,   # 0.6.183: Stand = letzter Lauf (auch mit nicht erreichbarem Ordner)
            'last_result':st.get('last_result') or '','last_error':st.get('last_error') or '','folders':len(st.get('dirs') or []),
            'rhythm':st.get('rhythm'),'rhythms':st.get('rhythms') or []}
        ref=lokal_enrichment.metrics(ROOT) or {};checked=int(ref.get('checked') or 0)
        out['enrich:lokal']={'checked':min(checked,titles) if titles else checked,'total':titles,
            'last_checked':ref.get('last_checked') or 0,'oldest_checked':ref.get('oldest_checked') or 0}
    except Exception as e:out['catalog:lokal']={'error':core.safe_error(e)}
    try:
        aw=archive_recognition.summary(ROOT);out['enrich:archive']={'checked':min(aw['checked'],aw['works']),'total':aw['works']}
    except Exception as e:out['enrich:archive']={'error':core.safe_error(e)}
    try:
        with db() as c:
            out['downloads']=job_queue.summary(c)
            out['filmlist']={'last_complete':catalog.get_state(c,'last_complete',0)}
    except Exception as e:out['downloads']={'error':core.safe_error(e)}
    _TASKS_CACHE=(time.monotonic(),out)
    return out
def tasks_overview():
    details=task_details();s=settings();current=SERVICE.current or {};rows=[]
    recognition=SERVICE.metadata_status or {}
    for row in task_control.overview():
        key=row['id'];d=dict(details.get(key) or {})
        if key=='filmlist':
            d.update(phase=current.get('phase') or 'waiting',auto=bool(s.get('auto_catalog',True)),
                     running=current.get('phase') in ('downloading','importing','reading','comparing'))
        elif key=='recognition':
            d.update(auto=bool(s.get('auto_metadata',True)),workers=int(s.get('metadata_workers',2) or 0),
                     last_title=recognition.get('title') or '',checked_session=recognition.get('checked_session') or 0)
        elif key=='episodes':
            d.update(auto=bool(s.get('auto_metadata',True)),workers=int(s.get('episode_workers',2) or 0))
        elif key=='imdb':
            st=IMDB.status();d.update(phase=st.get('phase') or '',updated=st.get('updated') or 0,next_update=st.get('next_update') or 0,
                                      running=st.get('phase') in ('downloading','importing','indexing'))
        elif key.startswith('enrich:'):
            d['auto']=bool(s.get('auto_metadata',True))
        row['detail']=d;rows.append(row)
    return {'tasks':rows,'priorities':[{'key':k,'label':task_control.PRIORITY_LABEL[k]} for k in task_control.PRIORITIES],
            'background':not os.environ.get('MEDIATHEKATLAS_DISABLE_BACKGROUND')}
def task_action(task,action,value=None):
    global _TASKS_CACHE
    if action in ('pause_all','resume_all'):
        task_control.pause_all(action=='pause_all',str(value or '')[:40])
    elif action=='pause':task_control.set_paused(task,True)
    elif action=='resume':task_control.set_paused(task,False)
    elif action=='priority':task_control.set_priority(task,str(value or ''))
    elif action=='rhythm':
        if 'rhythm' not in (task_control.TASKS.get(task) or {}).get('can',()):raise ValueError('Für diese Aufgabe gibt es keinen Rhythmus')
        lokal.set_rhythm(ROOT,value)
    elif action=='start':
        spec=task_control.TASKS.get(task)
        if not spec or 'start' not in spec['can']:raise ValueError('Diese Aufgabe lässt sich nicht von Hand starten')
        task_control.set_paused(task,False)   # an explicit start lifts the pause
        if task=='filmlist':SERVICE.restart.set();SERVICE.wake.set()
        elif task=='imdb':IMDB.request()
        # 0.6.69: the backup loop picks up the request (before: KeyError 'portal', the task has no portal).
        elif task=='backup':
            # 0.6.72: a second click while a snapshot is written is no second full copy (Mac check: two backups 5 s apart).
            if db_backup.status().get('phase')=='running':
                task_control.note('backup','Sicherung läuft bereits');diagnostics.event('db_backup_busy',requested=True)
            else:task_control.request('backup')
        elif spec.get('portal')=='samsung':samsung_tvplus.start_sync(ROOT)
        elif spec.get('portal')=='lokal':
            if not lokal.dirs(ROOT):task_control.note('catalog:lokal','Noch kein Archivordner eingetragen (Plattformen → „Lokale Medien“)')
            elif not lokal.start_sync(ROOT):task_control.note('catalog:lokal','Einlesen läuft – wird danach noch einmal gestartet')
        else:_PORTAL_MODULES[spec['portal']][0].start_sync(ROOT)
    else:raise ValueError('Unbekannte Aktion')
    if action in ('resume','resume_all','start'):
        for wake in ('metadata_wake','subscription_wake'):
            event=getattr(SERVICE,wake,None)
            if event is not None:event.set()
    _TASKS_CACHE=(float('-inf'),{})
    diagnostics.event('task_control',task=task if task in task_control.TASKS else '',action=action,value=str(value or '')[:20])
    return tasks_overview()
def live_tv_summary():
    try:
        with db() as c:return live_tv.summary(c,ROOT)
    except Exception as e:return {'error':core.safe_error(e)}

def netzkino_download_summary():
    with db() as c:return {**netzkino_downloads.summary(c),'pluto':netzkino_downloads.summary(c,'pluto'),'justwatch':netzkino_downloads.summary(c,'justwatch'),'rakuten':netzkino_downloads.summary(c,'rakuten'),'plex':netzkino_downloads.summary(c,'plex'),'servustv':netzkino_downloads.summary(c,'servustv'),'redbulltv':netzkino_downloads.summary(c,'redbulltv'),'youtube':netzkino_downloads.summary(c,'youtube')}

def jobs():
    with db() as c:rows=c.execute('SELECT payload,state FROM jobs ORDER BY rowid DESC LIMIT 100').fetchall()
    result=[]
    for payload,state in rows:
        item={**json.loads(payload),'state':state}
        if state=='done':
            item['file_state']=local_library.file_state(item.get('path') or item.get('target'))
        result.append(item)
    return result

STORAGE_WARNED=[0.0]
def worker():
    while not STOP.wait(.5):
        # 0.5.55: Verwaltung → Aufgaben can hold the queue; a running download is finished first.
        if task_control.paused('downloads'):continue
        if storage_locations.downloads_held():continue   # 0.6.20: Umzug von Downloads/Zwischenspeicher läuft
        # 0.6.117 (Mac-Prüfung 0.6.116: 2× background_worker_failed „database is locked“ während der Start-Heilungen):
        # a busy database postpones the claim instead of restarting the worker.
        try:
            with db() as c:
                j=job_queue.next_job(c)   # skips jobs reserved for later (not_before)
                if not j:continue
                # 0.6.20: Ziel auf einem abgezogenen Laufwerk: warten statt einen leeren Ordner neu anzulegen.
                missing=storage_locations.root_problem(j.get('root'),settings())
                if missing:
                    if time.time()-STORAGE_WARNED[0]>3600:
                        STORAGE_WARNED[0]=time.time();diagnostics.event('download_target_unavailable',root=j.get('root'))
                    continue
                if j.get('night'):
                    # Night-only JustWatch title started outside 0-6 h (retry, Mac asleep at night): wait for the next window.
                    later=justwatch.night_start()
                    if later>time.time() and not justwatch_downloads.released(j):   # 0.5.76: released already (22/23 h) -> start now
                        j['not_before']=later;c.execute('UPDATE jobs SET payload=? WHERE id=?',(json.dumps(j),j['id']));continue
                # Netzkino/Pluto offline copies are per device (time-limited licence): no Verbund claim/sharing.
                local_only=netzkino_downloads.is_portal(j)
                o=None if local_only else c.execute('SELECT work_id FROM offers WHERE id=?',(j.get('source',{}).get('_id'),)).fetchone()
                blocked=None if local_only else SERVICE.mesh_download_block(c,j['metadata'],o and o[0])
                if blocked:
                    # Queued before the other instance's claim arrived (e.g. series packages).
                    j.update(state='remote',note=blocked);c.execute('UPDATE jobs SET payload=?,state=? WHERE id=?',(json.dumps(j),'remote',j['id']));continue
                # 0.6.394 (Björn 11.12.2026): Abo-Downloads (Mediathek-Abo, YouTube-Abo) lassen Titel aus, die ein anderes Gerät
                # schon fertig hat; von Hand („Erneut“, force_now) lädt dieses Gerät ihn trotzdem
                if not local_only and SERVICE.mesh_abo_skip(c,j,o and o[0]):continue
                # 0.6.13: while the provider pauses us (YouTube bot check), its jobs wait instead of extending the block.
                # 0.6.14: subscription videos start at most N per hour, evenly spaced (single clicks are not paced).
                forced=bool(j.get('force_now'))
                if download_retry.hold(j) or youtube_abos.pace(ROOT,j,force=forced,c=c):
                    c.execute('UPDATE jobs SET payload=? WHERE id=?',(json.dumps(j),j['id']));continue
                c.execute("UPDATE jobs SET state='downloading',payload=? WHERE id=?",(json.dumps(j),j['id']))
        except sqlite3.OperationalError as e:
            if not catalog_service.sqlite_busy(e):raise
            SERVICE.sqlite_busy_count+=1;continue
        def cancelled():
            with db() as c:x=c.execute('SELECT state FROM jobs WHERE id=?',(j['id'],)).fetchone()
            return not x or x[0]=='cancelled'
        claimed=[0.0]
        def update(state,received=0,total=0,**kw):
            if cancelled():return
            j.update(state=state,received=received,total=total,**kw);put_job(j)
            if not local_only and state!='done' and time.time()-claimed[0]>meshjournal.CLAIM_RENEW:
                claimed[0]=time.time();SERVICE.mesh_claim(j)
        try:
            if not local_only:claimed[0]=time.time();SERVICE.mesh_claim(j)
            if not all(j['metadata'].get(k) for k in ('poster','fanart')):
                pictures,errors=artwork.lookup(j['metadata'],settings())
                for field in ('poster','fanart','artwork_provider'):
                    if pictures.get(field) and not j['metadata'].get(field):j['metadata'][field]=pictures[field]
                if errors:diagnostics.event('download_artwork_warning',errors=errors)
            began=time.monotonic()
            if not cancelled():downloads.run(j['source'],j['metadata'],j['root'],j['quality'],update,cancelled)
            if j.get('state')=='done':
                # 0.6.190 (Diagnose Air 0.6.189, D1): erfolgreiche Downloads im Protokoll (Wirkung der yt-dlp-Erneuerung belegbar)
                diagnostics.event('download_done',job_id=j['id'],origin=j.get('origin') or '',source=download_retry.source_of(j),
                                  abo=bool((j.get('source') or {}).get('_abo') or j.get('abo')),retries=int(j.get('retries') or 0),
                                  seconds=round(time.monotonic()-began,1),size_mb=round(int(j.get('total') or j.get('received') or 0)/1048576,1))
        except Exception as e:
            diagnostics.error('download_failed',e,job_id=j['id'])
            if not cancelled():
                # 0.6.13: temporary failures (bot check, network, stalled download) are retried later with growing gaps.
                if download_retry.reschedule(j,e):
                    diagnostics.event('download_retry_planned',job_id=j['id'],retries=j['retries'],not_before=int(j['not_before']),source=download_retry.source_of(j))
                else:j.update(state='error',error=j.get('error') or core.safe_error(e))
                put_job(j)
            # 0.6.160: yt-dlp was renewed after a challenge failure: given-up "not available" jobs get another try
            fresh=youtube_downloads.take_refreshed() if j.get('origin')=='youtube' else ''
            if fresh:
                try:
                    with db() as c:moved=youtube_abos.requeue_not_available(c,tool=fresh)
                    if moved:diagnostics.event('youtube_jobs_requeued',count=moved,ytdlp=fresh)
                except Exception as e2:diagnostics.error('youtube_requeue_failed',e2)
        if j.get('state')=='done' and j.get('origin')==archive_downloads.ORIGIN:
            # 0.5.95: signed receipt with checksum for the Verbund; runs beside the queue, a large file takes a while to read.
            threading.Thread(target=archive_receipt,args=(dict(j),),daemon=True,name='archive_receipt').start()
        if j.get('state')=='done' and not local_only:
            try:SERVICE.mesh_done(j)
            except OSError as e:diagnostics.error('mesh_done_failed',e,job_id=j['id'])
        elif claimed[0]:SERVICE.mesh_release(j)

SERVICE=catalog_service.Service(db,settings,STOP,ROOT)
def encoder_tools():return {'ffmpeg':runtime_tools.resolve('ffmpeg'),'ffprobe':runtime_tools.resolve('ffprobe')}
RECEIPT_TASK={'running':False,'label':'','done':0,'total':0,'result':None}
RECEIPT_LOCK=threading.Lock()
def archive_receipt(job,converted=False):
    """0.5.95: measure a finished Archive.org download, sign its receipt and announce it to the Verbund."""
    try:
        data=archive_receipts.issue(ROOT,job,converted=converted,cancelled=STOP.is_set);SERVICE.mesh_receipts()
        diagnostics.event('archive_receipt_issued',source_check=data['source_check'] or 'none',converted=data['converted'],size_mb=round(data['stored_size']/1048576))
        return True
    except Exception as e:
        diagnostics.error('archive_receipt_failed',e);return False
def receipt_task(label,total,work):
    """One reading job at a time (creating missing receipts, re-checking a file): large files take minutes on a NAS."""
    with RECEIPT_LOCK:
        if RECEIPT_TASK['running']:raise ValueError('Es läuft bereits eine Prüfung. Bitte warten, bis sie fertig ist.')
        RECEIPT_TASK.update(running=True,label=label,done=0,total=total,result=None)
    def run():
        try:RECEIPT_TASK['result']=work(lambda:RECEIPT_TASK.__setitem__('done',RECEIPT_TASK['done']+1))
        except Exception as e:
            diagnostics.error('archive_receipt_task_failed',e);RECEIPT_TASK['result']={'state':'error','message':core.safe_error(e)}
        finally:RECEIPT_TASK['running']=False
    threading.Thread(target=run,daemon=True,name='archive_receipt_task').start()
def receipts_overview():
    with db() as c:pending=len(archive_receipts.missing(c,ROOT))
    return {**archive_receipts.overview(ROOT,SERVICE.mesh_names,pending,SERVICE.mesh_status.get('enabled') is True),'task':dict(RECEIPT_TASK)}
def encoder_replaced(job_id,old,new):
    """0.5.94: after a checked conversion replaced the original, the download points to the new file."""
    with db() as c:
        row=c.execute('SELECT payload FROM jobs WHERE id=?',(str(job_id),)).fetchone()
        if row:
            job=json.loads(row[0])
            for key in ('path','target'):
                if job.get(key)==old:job[key]=new
            job['encoded']={'at':time.time(),'from':Path(old).name}
            c.execute('UPDATE jobs SET payload=? WHERE id=?',(json.dumps(job,ensure_ascii=False),str(job_id)))
            # 0.5.95: the receipt described the original; the converted file gets a new one, marked as converted.
            if job.get('origin')==archive_downloads.ORIGIN:threading.Thread(target=archive_receipt,args=(dict(job),True),daemon=True,name='archive_receipt').start()
    local_library.invalidate(old,new);catalog.invalidate_listings(drop=True);unified_index.invalidate()
ENCODER=encoder.Worker(ROOT,encoder_tools,encoder_replaced,diagnostics.event,diagnostics.error)
catalog.LISTING_DB=db
STARTED_MONO=time.monotonic()   # 0.6.81: uptime in slow-page events
languages.DEFAULT_ROOT=ROOT   # 0.6.5: catalog.item() reads observed stream languages
catalog.load_listings(ROOT/'listing-cache.json')   # 0.5.57: grouped lists of the last run, shown at once after a start
def _unified_built(key,index,seconds):
    # Only slow builds are worth a line; the per-source seconds show which source held it up.
    if seconds>=1.0 or index.get('errors'):
        diagnostics.event('unified_index_built',kind=key[1],search=bool(key[2]),seconds=round(seconds,2),sources=index.get('seconds'),
                          counts=index.get('counts'),pending=index.get('pending'),errors=index.get('errors'))
unified_index.ON_BUILD=_unified_built
portal_snapshot.configure(ROOT/'snapshots')
def _snapshot_stamp(status):
    # Changes when a catalogue run starts or ends; then the stored view is built anew.
    # 0.5.107: "Meine Abos" changes what RTL+ lists and how Crunchyroll labels it.
    prefs=ui_prefs.load(ROOT)
    # 0.6.112 (Mac-Prüfung 0.6.109: Grenze 6 → 12 ließ Netzkino bei 270): die gespeicherte Ansicht trägt die Kategorie
    # „Kinder“ zur Altersgrenze ihres Baus; eine andere Grenze baut sie neu
    return '|'.join(str(status.get(k) or '') for k in ('last_success','last_loaded','last_attempt','running'))+'|abo:%d%d'%(bool(prefs.get('abo_rtlplus')),bool(prefs.get('abo_crunchyroll')))+'|kids:%d'%categories.KIDS_MAX_AGE
def platform_context():
    """What platform_registry needs from the running server (read at call time, tests swap ROOT)."""
    return types.SimpleNamespace(root=ROOT,db=db,settings=settings,slots=SERVICE.provider_slots,portal_page=portal_page,job_ids=job_ids)
def portal_page(source,module,q):
    """One catalogue page of a platform from its stored view (0.5.60, portal_snapshot)."""
    view=q.get('view',['movies'])[0][:20];args=dict(query=q.get('q',[''])[0],genre=q.get('genre',[''])[0][:80],
        sort=q.get('sort',['title'])[0],collection=q.get('collection',[''])[0][:20])
    status=portal_snapshot.status(source,lambda:module.state(ROOT))
    if view not in ('movies','series'):   # live channels and anything else: read directly
        data=module.listing(ROOT,view=view,offset=q.get('offset',['0'])[0],limit=q.get('limit',['60'])[0],**args)
    else:
        data=portal_snapshot.page(source,view,lambda:module.listing(ROOT,view=view,offset=0,limit='all',**args),
            stamp=_snapshot_stamp(status),offset=q.get('offset',['0'])[0],limit=q.get('limit',['60'])[0],**args)
    data['status']=status
    return data
class _SnapshotSource:
    """The merged dashboard index reads the platforms through their stored views as well."""
    def __init__(self,source,module):self.source=source;self.module=module
    def _stamp(self):
        try:return _snapshot_stamp(portal_snapshot.status(self.source,lambda:self.module.state(ROOT)))
        except Exception:return ''
    def listing(self,root,view='movies',query='',offset=0,limit='all',genre='',sort='title',collection=''):
        return portal_snapshot.page(self.source,view,lambda:self.module.listing(ROOT,view=view,query=query,offset=0,limit='all',genre=genre,sort=sort,collection=collection),
            stamp=self._stamp(),query=query,genre=genre,sort=sort,collection=collection,offset=0,limit='all')
    def grouped_catalog(self,root,view='movies',series_key='',query='',origin='all',offset=0,limit='all',genre='',sort='title',collection=''):
        return portal_snapshot.page(self.source,view,lambda:self.module.grouped_catalog(ROOT,view=view,series_key='',query=query,origin='all',offset=0,limit='all',genre=genre,sort=sort,collection=collection),
            stamp=self._stamp(),query=query,genre=genre,sort=sort,collection=collection,offset=0,limit='all')
_CLIENT_ERRORS=[0]
_PLAYBACK_STATS=[0]
task_control.configure(ROOT/'task-control.json')
def imdb_updated():
    with db() as c:
        c.execute("UPDATE works SET next_try=0,state=CASE WHEN state='review' THEN 'retry' ELSE state END WHERE state IN ('pending','retry','identified','review')")
        c.execute('DELETE FROM metadata_cache')
    SERVICE.metadata_wake.set()
# 0.6.30: eigener Speicherort für das IMDb-Archiv (storage.json imdb_dir); fehlt das Laufwerk, läuft die App ohne IMDb-Abgleich.
_IMDB_DIR,_IMDB_OK=storage_locations.imdb_location(HOME,ROOT,wait=10 if __name__=='__main__' else 0)
IMDB=imdb_archive.Archive(ROOT,STOP,imdb_updated,folder=_IMDB_DIR,available=_IMDB_OK)
IMDB.locate=lambda:storage_locations.imdb_location(HOME,ROOT)
imdb_archive.ACTIVE=IMDB
_UNIFIED_SOURCES={k:_SnapshotSource(k,m[0]) for k,m in _PORTAL_MODULES.items()}
_UNIFIED_SOURCES['lokal']=lokal   # 0.6.151: lokale Filmarchive (eigene Abfrage, schnell; der Index speichert zwischen)
_STATUS_CACHE=(0,{})
_TREE_CACHE=(float('-inf'),[],[])
_TREE_TTL=60
_TREE_LOCK=threading.Lock()
_TREE_BUSY=False
_TREE_ERROR=''
def catalog_tree():
    global _TREE_BUSY
    with _TREE_LOCK:
        if not _TREE_BUSY and time.monotonic()-_TREE_CACHE[0]>_TREE_TTL:
            _TREE_BUSY=True
            threading.Thread(target=refresh_tree,daemon=True,name='catalog_categories').start()
        # 0.5.83: 'categories' = fixed German categories for the shared catalogue; 'tree' = raw genres
        # for Verwaltung → Werkkatalog (classic tree in the fold-out area).
        return {'tree':_TREE_CACHE[1],'categories':_TREE_CACHE[2],'loading':_TREE_BUSY,'error':_TREE_ERROR,
                'genre_backfill':dict(getattr(globals().get('SERVICE'),'genre_status',None) or {}),
                **categories.describe()}
def refresh_tree():
    global _TREE_CACHE,_TREE_BUSY,_TREE_ERROR,_TREE_TTL
    started=time.monotonic()
    try:
        with db() as c:rows=catalog.tree(c);fixed=catalog.category_tree(c)
        seconds=time.monotonic()-started
        # The UI polls every 30 s; a 4 s aggregation every minute kept a core busy. Slow catalogues refresh
        # less often, user edits still invalidate the cache immediately.
        with _TREE_LOCK:_TREE_CACHE=(time.monotonic(),rows,fixed);_TREE_ERROR='';_TREE_TTL=max(60,min(900,seconds*60))
        diagnostics.event('catalog_tree_complete',seconds=round(seconds,2),categories=len(rows),next_seconds=round(_TREE_TTL))
    except Exception as e:
        diagnostics.error('catalog_tree_failed',e)
        with _TREE_LOCK:_TREE_ERROR=core.safe_error(e);_TREE_CACHE=(time.monotonic(),_TREE_CACHE[1],_TREE_CACHE[2])
    finally:
        with _TREE_LOCK:_TREE_BUSY=False
_RECOGNITION={'at':float('-inf'),'rows':[],'busy':False,'error':'','computed':0.0,'restored':False,'quota':{}}
def _unknown_summary():
    """0.6.49: why works still have no kind, per channel and Sendung (from the last background sweep)."""
    try:
        with db() as c:s=catalog.get_state(c,'unknown_sweep',{}) or {}
    except Exception:return {}
    keys=('finished','changed','candidates','classified','remaining','remaining_channels','remaining_topics',
          'set_aside','unknown_by_state','unknown_left','unknown_expired','rubric_reopened','set_aside_restored','set_aside_kept','total_changed')
    return {k:s[k] for k in keys if k in s}
def recognition():
    # Grouping 700k works by channel takes seconds; compute in the background and reuse for 10 minutes.
    # 0.6.49: the last result is kept in the catalogue, so a diagnosis taken while it is being renewed still
    # shows the rates per channel (diagnosis 20.11.2026: table empty, "loading").
    if not _RECOGNITION['restored']:
        _RECOGNITION['restored']=True
        try:
            with db() as c:last=catalog.get_state(c,'recognition_last',{}) or {}
            if last.get('rows') and not _RECOGNITION['rows']:
                _RECOGNITION.update(rows=last['rows'],computed=float(last.get('at') or 0),quota=last.get('quota') or {})
        except Exception as e:diagnostics.error('catalog_recognition_restore_failed',e)
    with _TREE_LOCK:
        if not _RECOGNITION['busy'] and time.monotonic()-_RECOGNITION['at']>600:
            _RECOGNITION['busy']=True;threading.Thread(target=refresh_recognition,daemon=True,name='catalog_recognition').start()
        return {'channels':_RECOGNITION['rows'],'kinds':catalog.recognition_totals(_RECOGNITION['rows']),'loading':_RECOGNITION['busy'],
                'error':_RECOGNITION['error'],'computed_at':_RECOGNITION['computed'] or None,'unknown':_unknown_summary(),
                'quota':_RECOGNITION['quota']}
def recount_recognition():
    """0.6.181 (Diagnose Pro 29.11.2026 mittags, S1: Senderzahlen nach dem Import 2,7 h alt): nach einem Filmlisten-Import
    die Senderstatistik im Hintergrund neu zählen, nicht erst beim nächsten Aufruf der Ansicht oder des Exports."""
    with _TREE_LOCK:
        if _RECOGNITION['busy']:return False
        _RECOGNITION['busy']=True
    threading.Thread(target=refresh_recognition,daemon=True,name='catalog_recognition').start()
    return True
catalog_service.AFTER_IMPORT.append(lambda:recount_recognition())
def _tree_stale():
    global _TREE_CACHE
    with _TREE_LOCK:_TREE_CACHE=(float('-inf'),_TREE_CACHE[1],_TREE_CACHE[2])
catalog_service.AFTER_GENRES.append(_tree_stale)   # 0.6.261: neue Genres sofort im Werkkatalog zählen
def refresh_recognition():
    try:
        with db() as c:rows=catalog.recognition(c)
        # 0.6.318: Erkennungsquote nur für zuordenbare Titel (Mediathek aus dem Katalog, lokal aus dem Abgleich); ein Fehler
        # hier kostet die Senderstatistik nicht
        quota=dict(_RECOGNITION['quota'] or {})
        try:
            with db() as c:quota['catalog']=catalog.assignable_quota(c)
        except Exception as e:diagnostics.error('catalog_quota_failed',e)
        try:quota['lokal']=lokal_enrichment.quota(ROOT)
        except Exception as e:diagnostics.error('lokal_quota_failed',e)
        now=time.time()
        with _TREE_LOCK:_RECOGNITION.update(at=time.monotonic(),rows=rows,error='',computed=now,quota=quota)
        try:
            with db() as c:catalog.set_state(c,'recognition_last',{'at':now,'rows':rows,'quota':quota})
        except Exception as e:diagnostics.error('catalog_recognition_store_failed',e)
    except Exception as e:
        diagnostics.error('catalog_recognition_failed',e)
        with _TREE_LOCK:_RECOGNITION.update(at=time.monotonic(),error=core.safe_error(e))
    finally:
        with _TREE_LOCK:_RECOGNITION['busy']=False
_STATUS_BUSY=False
def refresh_catalog_status():
    global _STATUS_CACHE,_STATUS_BUSY
    try:
        with db() as c:_STATUS_CACHE=(time.monotonic(),catalog.stats(c))
    except Exception as e:diagnostics.error('catalog_status_failed',e)
    finally:_STATUS_BUSY=False
def recognition_for_export(wait=20.0):
    """0.6.9: the diagnosis of 16.11.2026 had an empty table "Erkennung je Sender" (still loading,
    because nobody had opened it). The export waits a little for the background count."""
    result=recognition();deadline=time.monotonic()+wait
    # 0.6.145 (Pro-Diagnose 26.11.2026: Stand 37 h alt, loading): also wait while only an old count from an earlier
    # run is there (restored at start, nobody opened the view since); the export says how old the count is.
    def stale(r):return not r.get('channels') or time.time()-float(r.get('computed_at') or 0)>RECOGNITION_STALE
    while result.get('loading') and stale(result) and time.monotonic()<deadline:
        time.sleep(.25);result=recognition()
    computed=float(result.get('computed_at') or 0)
    return {**result,'age_hours':round((time.time()-computed)/3600,1) if computed else None}
RECOGNITION_STALE=6*3600
# 0.6.152 (Mac-Prüfung 0.6.147, Air mit Stand > 6 h: erster Export 20,7 s OHNE Senderstatistik): die Übersicht wartete
# bis 30 s auf die frische Zählung, der Export gibt jedem Teil aber nur 20 s – dann fehlte die ganze Übersicht. Jetzt
# höchstens 15 s warten, danach die alte Zählung mit age_hours/loading ausgeben (frisch beim nächsten Export).
EXPORT_RECOGNITION_WAIT=15.0
# 0.6.153 (Mac-Prüfung 0.6.150 nicht bestanden: Praxis mit Meerblick doppelt, 35 Tatort/Polizeiruf-Filme einzeln, Fortsetzungen
# und Fassungen als „Mehrteiler“): Filmreihen-/Mehrteiler-Kacheln ab Werk aus, bis die Korrektur geprüft ist. Mit ?reihen=1
# weiter abrufbar (Prüfung); lokale Archive (0.6.151) und Korrekturen (0.6.152) hängen nicht daran.
# 0.6.154: Korrektur (unified_index.collapse_reihen) – wieder an; mit ?reihen=0 bzw. hier False jederzeit abschaltbar.
UNIFIED_REIHEN=True
def catalog_status():
    global _STATUS_CACHE,_STATUS_BUSY
    snapshot=_STATUS_CACHE
    if not snapshot[1]:
        with db() as c:snapshot=(time.monotonic(),catalog.stats(c))
        _STATUS_CACHE=snapshot
    elif time.monotonic()-snapshot[0]>10 and not _STATUS_BUSY:
        # 0.6.9 (diagnosis 16.11.2026: /api/state took 5–16 s 38 times in one hour): a stale snapshot is
        # answered at once and refreshed in the background, like the genre tree and the recognition table.
        _STATUS_BUSY=True
        threading.Thread(target=refresh_catalog_status,daemon=True,name='catalog_status').start()
    # A concurrent metadata save can invalidate the shared cache at any point.
    # Return our complete local snapshot, never the newly emptied shared cache.
    scan=SERVICE.scan_progress() if hasattr(SERVICE,'scan_progress') else {}
    left=snapshot[1].get('first_pass_remaining',0)
    rpm=scan.get('first_pass_per_minute',0)
    return {**snapshot[1],**scan,'first_pass_eta_hours':round(left/rpm/60,1) if rpm>0 else None,
            'sync':SERVICE.current or snapshot[1].get('sync',{})}
def quota_summary():
    """0.6.318: Erkennungsquote in Kurzform für Status und Dashboard (aus der letzten Hintergrund-Zählung; leer davor)."""
    q=_RECOGNITION['quota'] or {};out={}
    t=(q.get('catalog') or {}).get('total') or {}
    if t.get('assignable'):out['catalog']={'assignable':t['assignable']-t.get('single',0),'recognised':t.get('full',0),'partial':t.get('partial',0),'single':t.get('single',0)}
    lk=q.get('lokal') or {}
    a=sum((lk.get(k) or {}).get('assignable',0) for k in ('movie','series'));r=sum((lk.get(k) or {}).get('recognised',0) for k in ('movie','series'))
    if a:out['lokal']={'assignable':a,'recognised':r}
    return out

def downloads_range(header,size):
    """Single byte range from a Range header: None for the whole file, 'invalid' when unsatisfiable."""
    if not header:return None
    unit,_,spec=header.partition('=')
    if unit.strip().lower()!='bytes' or ',' in spec or '-' not in spec:return None
    first,_,last=spec.strip().partition('-')
    try:
        if not first:
            n=int(last)
            if n<=0:return 'invalid'
            return (max(0,size-n),size-1)
        start=int(first);end=int(last) if last else size-1
    except ValueError:return None
    if start>=size or end<start:return 'invalid'
    return (start,min(end,size-1))

def _play_quality(q):
    """Quality wish of the player from the query: 'auto', 'max' or a picture height."""
    wish=str((q.get('q') or q.get('quality') or ['auto'])[0] or 'auto').strip().lower()
    return wish if wish in ('auto','max') or (wish.isdigit() and len(wish)<=4) else 'auto'
def _unlink(path):
    if path:
        try:Path(path).unlink()
        except OSError:pass

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def send(self,data,status=200,ctype='application/json',cookies=()):
        body=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','DENY');self.send_header('Referrer-Policy','no-referrer')
        for header in cookies:self.send_header('Set-Cookie',header)
        self.end_headers();self.wfile.write(body)
    def send_asset(self,data,ctype,store=False):
        """0.6.266 (Code-Review L1): Seite und Dateien gzip-komprimiert; Dateien mit ETag (304 ohne Inhalt), die Seite selbst
        bleibt no-store (sie trägt das Sitzungszeichen)."""
        raw=data if isinstance(data,bytes) else data.encode('utf-8')
        body,tag,coding=page_scripts.packed(raw,ctype,self.headers.get('Accept-Encoding'))
        if not store and tag in [t.strip() for t in str(self.headers.get('If-None-Match') or '').split(',')]:
            self.send_response(304);self.send_header('ETag',tag);self.send_header('Cache-Control','no-cache');self.send_header('Content-Length','0');self.end_headers();return
        self.send_response(200);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(body)))
        if coding:self.send_header('Content-Encoding',coding)
        self.send_header('Vary','Accept-Encoding')
        if store:self.send_header('Cache-Control','no-store')
        else:self.send_header('Cache-Control','no-cache');self.send_header('ETag',tag)
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','DENY');self.send_header('Referrer-Policy','no-referrer')
        self.end_headers();self.wfile.write(body)
    def send_web(self,name,ctype):return self.send_asset((Path(__file__).parent/'web'/name).read_bytes(),ctype)
    # Desktop mode trusts only its loopback Host (DNS-rebinding guard). Network mode
    # accepts any NAS name or address but requires a session cookie instead.
    def valid_host(self):return NETWORK or self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
    def session(self):return access.cookie_token(self.headers.get('Cookie'),SESSION_COOKIE)
    def authorized(self):return not NETWORK or ACCESS.valid(self.session())
    def kids_lock_token(self):return access.cookie_token(self.headers.get('Cookie'),kids_lock.COOKIE)
    def kids_locked(self):
        token=self.kids_lock_token()
        if not token:return False
        try:
            with db() as c:return kids_lock.locked(c,token)
        except Exception:return False
    def session_cookie(self,token,seconds=access.SESSION_SECONDS):
        return f'{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={seconds}'
    def timed(self,method,run):
        # 0.5.41: running and slow requests become visible in the diagnostics export.
        key=http_timing.start(method,self.path)
        try:return run()
        finally:http_timing.finish(key,log=lambda path,seconds,m:diagnostics.event('http_slow_request',endpoint=path,seconds=seconds,method=m))
    def do_GET(self):return self.timed('GET',self.get_guarded)
    def do_POST(self):return self.timed('POST',self.post)
    def get_guarded(self):
        try:self.get()
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as e:
            diagnostics.error('http_get_failed',e,endpoint=urllib.parse.urlsplit(self.path).path)
            try:self.send({'error':core.safe_error(e)},500)
            except (BrokenPipeError,ConnectionResetError):pass
    def get(self):
        if not self.valid_host():return self.send({'error':'Ungültiger Host'},403)
        path=urllib.parse.urlsplit(self.path).path
        # 0.6.1: routes with a fixed address live in the route table below (routing.py); stage 'open'
        handler=ROUTES.find('GET',path,'open')
        if handler:return handler(self,path)
        if path.startswith('/api/peer/'):return self.peer_get(path)
        if path=='/api/v1' or path.startswith('/api/v1/'):return self.v1('GET',path)   # 0.6.2: device key instead of login and page token
        if not self.authorized():
            if path=='/':return self.send((Path(__file__).parent/'web'/'login.html').read_text().replace('__VERSION__',VERSION).encode(),ctype='text/html; charset=utf-8')
            return self.send({'error':'Anmeldung erforderlich','login':True},401)
        # 0.6.171: ein durch die Kinderecke gesperrter Browser (kids_lock.py) darf nur noch in die Kinderecke
        if self.kids_locked() and not kids_lock.allowed('GET',path):
            if not path.startswith('/api/'):
                self.send_response(302);self.send_header('Location','/kinder');self.send_header('Content-Length','0');self.send_header('Cache-Control','no-store');self.end_headers();return
            return self.send({'error':'Die Kinderecke ist gesperrt – bitte über „Eltern“ mit der PIN entsperren','kids_locked':True},423)
        # 0.6.1: routes with a fixed address live in the route table below (routing.py); stage 'signed'
        handler=ROUTES.find('GET',path,'signed')
        if handler:return handler(self,path)
        if path in SCRIPTS:return self.send_web(path[1:],'text/javascript')
        # 0.5.73: second address for the page's own scripts; app.js reloads a script here when its first request failed
        if path.startswith('/code/'):
            # '~' + the name backwards: an address without the file's name, for filters that block by name
            name=path[7:][::-1] if path[6:7]=='~' else path[6:]
            if '/'+name+'.js' in SCRIPTS:return self.send_web(name+'.js','text/javascript')
        if not token_ok(self.headers.get('X-Atlas-Token')):return self.send({'error':'Sitzung abgelaufen'},403)
        # 0.6.1: routes with a fixed address live in the route table below (routing.py); stage 'api'
        handler=ROUTES.find('GET',path,'api')
        if handler:return handler(self,path)
        if path.startswith('/api/'):
            # 0.5.84: catalogue page, details and offline list of every film platform (platform_registry).
            hit=platform_registry.handle_get(platform_context(),path,urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
            if hit is not None:return self.send(*hit)
        self.send({'error':'Nicht gefunden'},404)
    # Finished downloads are served over HTTP so a browser on another device can fetch them;
    # on a NAS the local "open" action cannot reach the viewer's computer. Links carry the page
    # token in the query because a plain <a download> cannot send headers.
    def download_file(self,q,checked=False):
        if not checked and not secrets.compare_digest(q.get('token',[''])[0],TOKEN):return self.send({'error':'Sitzung abgelaufen'},403)
        with db() as c:row=c.execute("SELECT payload FROM jobs WHERE id=? AND state='done'",(q.get('id',[''])[0],)).fetchone()
        if not row:return self.send({'error':'Nur abgeschlossene Downloads können geladen werden'},404)
        job=json.loads(row[0]);target=Path(job.get('path') or job['target']).resolve()
        if not target.is_file():return self.send({'error':'Datei wurde verschoben oder ist nicht verfügbar'},404)
        inline=q.get('inline',['0'])[0]=='1'
        # 30-day Netzkino copies: playback yes, copying to other devices no (expiry could not follow).
        if not inline and netzkino_downloads.is_offline(job):return self.send({'error':'Netzkino- und Pluto-Offlinekopien können nur in MediathekAtlas abgespielt werden'},403)
        self.send_file(target,inline)
    def send_file(self,target,inline):
        size=target.stat().st_size;start,end=0,size-1;status=200
        span=downloads_range(self.headers.get('Range'),size)
        if span=='invalid':
            self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.send_header('Content-Length','0');self.end_headers();return
        if span:start,end=span;status=206
        ctype={'.mkv':'video/x-matroska','.mp4':'video/mp4','.m4v':'video/mp4','.webm':'video/webm','.mp3':'audio/mpeg','.m4a':'audio/mp4'}.get(target.suffix.lower(),'application/octet-stream')
        ascii_name=''.join(ch if 32<=ord(ch)<127 and ch not in '"\\' else '_' for ch in target.name)
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(end-start+1));self.send_header('Accept-Ranges','bytes')
        if status==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.send_header('Content-Disposition',f'{"inline" if inline else "attachment"}; filename="{ascii_name}"; filename*=UTF-8\'\'{urllib.parse.quote(target.name)}')
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.end_headers()
        if self.command=='HEAD':return
        with target.open('rb') as f:
            f.seek(start);left=end-start+1
            while left>0:
                chunk=f.read(min(1048576,left))
                if not chunk:break
                self.wfile.write(chunk);left-=len(chunk)
    # Playback for the in-app player. Like download-file, the page token travels in the query
    # because a <video> element cannot send headers. Sources come from the database only.
    def stream(self,q,checked=False):
        if not checked and not secrets.compare_digest(q.get('token',[''])[0],TOKEN):return self.send({'error':'Sitzung abgelaufen'},403)
        try:
            with db() as c:source=streaming.resolve(c,offer=q.get('offer',[''])[0],job=q.get('job',[''])[0],
                                                  netzkino=q.get('netzkino',[''])[0],pluto=q.get('pluto',[''])[0],
                                                  justwatch=q.get('justwatch',[''])[0],rakuten=q.get('rakuten',[''])[0],joyn=q.get('joyn',[''])[0],toggo=q.get('toggo',[''])[0],crunchyroll=q.get('crunchyroll',[''])[0],samsung=q.get('samsung',[''])[0],plex=q.get('plex',[''])[0],servustv=q.get('servustv',[''])[0],rtlplus=q.get('rtlplus',[''])[0],redbulltv=q.get('redbulltv',[''])[0],dmax=q.get('dmax',[''])[0],filmfriend=q.get('filmfriend',[''])[0],dailyme=q.get('dailyme',[''])[0],lokal=q.get('lokal',[''])[0],sender=q.get('sender',[''])[0],root=ROOT,quality=_play_quality(q),
                                                  youtube=q.get('youtube',[''])[0])
        except ValueError as e:return self.send({'error':str(e)},404)
        if q.get('raw',['0'])[0]=='1':
            if source['kind']!='file':return self.send({'error':'Nur lokale Dateien können direkt geladen werden'},400)
            return self.send_file(Path(source['path']).resolve(),True)
        if self.command=='HEAD':return self.send(b'',ctype='video/mp4')
        # 0.6.153 (Mac-Prüfung 0.6.151, MKV springt zurück): Chromium fragt den umgewandelten Strom einer lokalen
        # Datei manchmal zusätzlich ab einer Byte-Stelle an („bytes=1015808-“), während die erste Anfrage noch läuft.
        # Bisher ersetzte das den laufenden Strom derselben Sitzung und lieferte wieder ab Byte 0 – die Wiedergabe
        # brach ab („data source error“) oder sprang. Die Umwandlung einer Datei ist bytegleich wiederholbar
        # (-c copy, gleiche Befehlszeile): ein eigener Hilfsstrom überspringt die ersten Bytes und antwortet mit 206;
        # der Hauptstrom bleibt unberührt.
        skip=0
        if source.get('kind')=='file':
            m=re.fullmatch(r'bytes=(\d+)-',(self.headers.get('Range') or '').strip())
            if m:skip=int(m.group(1))
        try:start=max(0.0,float(q.get('t',['0'])[0] or 0))
        except ValueError:start=0.0
        # 0.5.63: ffmpeg gets one quality level instead of the whole master playlist (starts sooner,
        # loads what the connection carries). Without a list (no levels, provider not reachable) as before.
        began=time.monotonic();playlist,level=streaming.prepare(source,_play_quality(q),ROOT/'runtime'/'streams')
        if source.get('kind')=='url' and source.get('hls'):
            # 0.6.5: the master playlist is in the cache now; keep the tracks it names (languages.py)
            try:languages.observe_hls(ROOT,{k:q.get(k,[''])[0] for k in languages.REF_SOURCE},source['url'])
            except Exception:pass
        try:
            # 0.6.6: audio track chosen in the player ('a<n>', see tracks.py)
            track=None
            if q.get('audio',[''])[0]:
                try:track=tracks.audio_index(source,q.get('audio',[''])[0])
                except Exception:track=None
            proc=streaming.start(streaming.command(source,start,streaming.audio_copy(source),playlist=playlist,audio_track=track),q.get('session',[''])[0][:64],cleanup=playlist,helper=bool(skip))
        except RuntimeError as e:
            _unlink(playlist);return self.send({'error':str(e)},429)
        except (ValueError,OSError) as e:
            _unlink(playlist);return self.send({'error':core.safe_error(e)},503)
        sent=0;first_after=None
        try:
            first=proc.stdout.read1(65536) if hasattr(proc.stdout,'read1') else proc.stdout.read(65536)
            left=skip
            while first and left>=len(first):
                left-=len(first);first=proc.stdout.read1(1048576) if hasattr(proc.stdout,'read1') else proc.stdout.read(1048576)
            if first and left:first=first[left:]
            if not first and skip:
                code,err=streaming.finish(proc)
                if code==0:   # hinter dem Ende der Umwandlung
                    self.send_response(416);self.send_header('Content-Range','bytes */*');self.send_header('Content-Length','0');self.end_headers();return
                diagnostics.event('playback_range_failed',level='WARNING',origin=source['kind'],code=code,skip=skip,detail=err)
                return self.send({'error':'Teilanfrage abgebrochen'},502)
            if not first:
                code,err=streaming.finish(proc)
                diagnostics.event('playback_failed',level='ERROR',origin=source['kind'],code=code,detail=err)
                return self.send({'error':'Wiedergabe konnte nicht gestartet werden. Details im Live-Protokoll.'},502)
            first_after=round(time.monotonic()-began,2)
            self.send_response(206 if skip else 200);self.send_header('Content-Type','video/mp4');self.send_header('Cache-Control','no-store')
            if skip:self.send_header('Content-Range','bytes %d-%d/*'%(skip,skip+STREAM_RANGE_SPAN-1))
            self.send_header('X-Content-Type-Options','nosniff');self.send_header('Connection','close');self.end_headers()
            chunk=first
            while chunk:
                self.wfile.write(chunk);sent+=len(chunk)
                chunk=proc.stdout.read1(65536) if hasattr(proc.stdout,'read1') else proc.stdout.read(65536)
        except (BrokenPipeError,ConnectionResetError):pass
        finally:
            if proc.poll() is None:streaming.finish(proc)
            else:
                code,err=streaming.finish(proc)
                if code:diagnostics.event('playback_interrupted',level='WARNING',origin=source['kind'],code=code,sent=sent,detail=err)
            if first_after is not None:
                seconds=round(time.monotonic()-began,1)
                # one line per stream for the diagnosis: how long until the first data, how much, at which level
                diagnostics.event('playback_stream',origin=source['kind'],provider=source.get('provider','mediathek'),live=bool(source.get('live')),
                                  start_at=round(start,1),first_data_seconds=first_after,seconds=seconds,megabytes=round(sent/1048576,1),
                                  kbit=round(sent*8/1000/seconds) if seconds>=1 else 0,quality_level=(level or {}).get('label',''),levels=(level or {}).get('levels',0))
    def do_HEAD(self):
        path=urllib.parse.urlsplit(self.path).path
        if path!='/api/download-file' or not self.valid_host() or not self.authorized():return self.send({'error':'Nicht gefunden'},404)
        try:self.download_file(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
        except (BrokenPipeError,ConnectionResetError):pass
    # Direct Verbund connection (meshpeer): another instance mirrors the journal files.
    # Authenticated by the shared Verbund key instead of a browser session.
    def peer_journal(self):
        key=settings().get('mesh_key')
        if not meshpeer.valid_key(key) or not secrets.compare_digest(self.headers.get(meshpeer.KEY_HEADER,''),key):
            self.send({'error':'Verbund-Schlüssel ungültig'},403);return None
        journal=SERVICE.mesh
        if journal is None:
            reason=SERVICE.mesh_status.get('error')
            self.send({'error':'Verbund auf der Gegenstelle nicht aktiv: '+reason+' (dort unter Verbund den Verbundordner leeren oder korrigieren)' if reason else 'Verbund auf der Gegenstelle startet gerade, bitte kurz warten'},503);return None
        return journal
    def peer_get(self,path):
        journal=self.peer_journal()
        if journal is None:return
        if path=='/api/peer/index':
            return self.send({'format':meshjournal.FORMAT,'node':journal.node,'name':journal.name,'version':VERSION,'files':meshpeer.index(journal.root)})
        if path=='/api/peer/file':
            rel=meshpeer.safe_path(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('path',[''])[0])
            target=Path(journal.root)/rel if rel else None
            if not target or not target.is_file():return self.send({'error':'Nicht gefunden'},404)
            return self.send(target.read_bytes(),ctype='application/octet-stream')
        self.send({'error':'Nicht gefunden'},404)
    def do_PUT(self):
        try:
            path=urllib.parse.urlsplit(self.path).path
            if path!='/api/peer/file' or not self.valid_host():return self.send({'error':'Nicht gefunden'},404)
            journal=self.peer_journal()
            if journal is None:return
            q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query);length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=meshpeer.MAX_FILE:return self.send({'error':'Ungültige Größe'},413)
            data=self.rfile.read(length)
            try:mtime=int(q.get('mtime',['0'])[0]) or None
            except ValueError:mtime=None
            stored=meshpeer.store(journal.root,journal.node,q.get('path',[''])[0],data,mtime)
            return self.send({'ok':True,'stored':bool(stored)})
        except meshpeer.PeerError as e:return self.send({'error':str(e)},400)
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as e:
            diagnostics.error('peer_put_failed',e)
            try:self.send({'error':core.safe_error(e)},500)
            except (BrokenPipeError,ConnectionResetError):pass
    def archive_list_import(self):
        """0.5.92: a list file of another installation (ZIP body, not JSON). Adds unknown uploads only."""
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=archive_transfer.MAX_UPLOAD:raise ValueError('Die Liste ist leer oder zu groß')
            with tempfile.TemporaryDirectory(prefix='atlas-list-') as folder:
                target=Path(folder)/'liste.zip';left=length
                with target.open('wb') as out:
                    while left>0:
                        part=self.rfile.read(min(1048576,left))
                        if not part:raise ValueError('Die Übertragung der Liste wurde unterbrochen')
                        out.write(part);left-=len(part)
                with db() as c:result=archive_transfer.load(c,target)
            diagnostics.event('archive_list_imported',items=result['items'],added=result['added'])
            return self.send(result)
        except ValueError as e:return self.send({'error':str(e)},400)
        except Exception as e:
            diagnostics.error('archive_list_import_failed',e)
            return self.send({'error':core.safe_error(e)},500)
    def post(self):
        global _TREE_CACHE,_STATUS_CACHE
        if not self.valid_host():return self.send({'error':'Ungültige Sitzung'},403)
        if NETWORK and self.path=='/api/login':return self.login()
        if self.path.startswith('/api/v1/'):return self.v1('POST',urllib.parse.urlsplit(self.path).path)   # 0.6.2
        if not self.authorized():return self.send({'error':'Anmeldung erforderlich','login':True},401)
        if not token_ok(self.headers.get('X-Atlas-Token')):return self.send({'error':'Ungültige Sitzung'},403)
        if self.kids_locked() and not kids_lock.allowed('POST',urllib.parse.urlsplit(self.path).path):   # 0.6.171
            return self.send({'error':'Die Kinderecke ist gesperrt – bitte über „Eltern“ mit der PIN entsperren','kids_locked':True},423)
        if self.path=='/api/archive-list-import':return self.archive_list_import()
        try:
            length=int(self.headers.get('Content-Length','0'))
            # Netzkino recordings arrive in parts of a few MB (answer texts only, no headers).
            if not 0<length<=(8*1024*1024 if self.path=='/api/netzkino-recording' else 100000):raise ValueError('Ungültige Anfragegröße')
            d=json.loads(self.rfile.read(length));path=self.path
            for source in platform_registry.KEYS:
                # 0.5.60: a change of the user is visible at once; otherwise the stored view answers.
                if path.startswith('/api/'+source+'-'):portal_snapshot.invalidate(source);break
            if path in ('/api/save-metadata','/api/review','/api/search'):
                # 0.5.55: manual changes must show at once; grouped pages are otherwise served from memory.
                catalog.invalidate_listings(drop=True);unified_index.invalidate()
            if NETWORK and path=='/api/logout':
                ACCESS.logout(self.session());return self.send({'ok':True},cookies=[self.session_cookie('',0)])
            if NETWORK and path=='/api/password':
                token=ACCESS.change_password(str(d.get('current','')),str(d.get('new','')))
                diagnostics.event('access_password_changed')
                return self.send({'ok':True},cookies=[self.session_cookie(token)])
            # 0.5.84: catalogue run, daily switch, reference check and offline download of every film platform.
            hit=platform_registry.handle_post(platform_context(),path,d)
            if hit is not None:return self.send(hit)
            # 0.6.1: routes with a fixed address live in the route table below (routing.py); stage 'api'
            handler=ROUTES.find('POST',path,'api')
            if handler:return handler(self,path,d)
            self.send({'error':'Nicht gefunden'},404)
        except Exception as e:
            diagnostics.error('http_post_failed',e,endpoint=urllib.parse.urlsplit(self.path).path)
            self.send({'error':core.safe_error(e)},400)

    # 0.6.2: API v1 for clients outside the page (api_keys.py). Allowed: a device key in
    # ``Authorization: Bearer …``, the signed-in page with its token, or (only for the addresses a
    # video player calls itself) a ticket from /api/v1/play. A device key opens nothing but /api/v1.
    def v1_allowed(self,media=False):
        if media and api_keys.ticket_valid(TOKEN,urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('ticket',[''])[0]):return True
        if self.authorized() and token_ok(self.headers.get('X-Atlas-Token')):return True
        head=self.headers.get('Authorization') or '';client=self.client_address[0]
        if not head.startswith('Bearer '):return False
        if ACCESS and ACCESS.blocked(client):return False     # same limit as wrong passwords
        if api_keys.verify(ROOT,head[7:].strip()):return True
        if ACCESS:ACCESS._failed(client)
        diagnostics.event('api_key_rejected',level='WARNING')
        return False
    def v1(self,method,path):
        if not self.v1_allowed(media=method=='GET' and path in V1_MEDIA):
            return self.send({'error':'Geräteschlüssel fehlt oder ist ungültig','api':'v1'},401)
        handler=ROUTES.find(method,path,'v1')
        if not handler:return self.send({'error':'Nicht gefunden','api':'v1'},404)
        if method=='GET':return handler(self,path)
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=100000:raise ValueError('Ungültige Anfragegröße')
            d=json.loads(self.rfile.read(length))
            if not isinstance(d,dict):raise ValueError('Ungültige Anfrage')
            return handler(self,path,d)
        except Exception as e:
            diagnostics.error('http_post_failed',e,endpoint=path)
            self.send({'error':core.safe_error(e)},400)

    def login(self):
        client=self.client_address[0]
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=10000:raise ValueError('Ungültige Anfragegröße')
            d=json.loads(self.rfile.read(length))
            token=ACCESS.login(client,str(d.get('password','')),str(d.get('setup_code','')),str(d.get('new_password','')))
        except PermissionError as e:
            diagnostics.event('access_login_blocked');return self.send({'error':str(e)},429)
        except (ValueError,TypeError,AttributeError) as e:
            diagnostics.event('access_login_failed');return self.send({'error':str(e) if isinstance(e,ValueError) else 'Ungültige Anfrage'},403)
        diagnostics.event('access_login');return self.send({'ok':True},cookies=[self.session_cookie(token)])

# ----------------------------------------------------------------------------------------------------
# 0.6.1: route table. Every address with a fixed path is one function, registered with its method and
# stage ('open' = before the login, 'signed' = after the login without the page token in a header,
# 'api' = with the page token). Handler.get/post look the path up at the place where the chain of
# `if path==...` used to stand for that stage; prefixes, the platform registry and requests that
# need the raw body stay in Handler. GET handlers take (self,path), POST handlers (self,path,d).
# ----------------------------------------------------------------------------------------------------

# ---- 0.6.2: API v1 – stable addresses for clients outside the page (docs/API_V1.md, api_keys.py).
# Each address answers with the same model as the page's own address named in its description;
# the first line of the docstring is the summary shown by GET /api/v1.
V1_MEDIA=('/api/v1/stream','/api/v1/file')

@ROUTES.get('/api/v1',stage='v1')
def get_v1(self,path):
    """Beschreibung der Schnittstelle: Version des Servers und alle Adressen von API v1."""
    endpoints=[]
    for method,address,stage,name in ROUTES.listing():
        if stage!='v1':continue
        doc=[line.strip() for line in (globals()[name].__doc__ or '').strip().splitlines()]
        endpoints.append({'method':method,'path':address,'summary':doc[0] if doc else '','parameters':' '.join(doc[1:]).strip()})
    return self.send({'api':'v1','name':'MediathekAtlas','version':VERSION,'network':NETWORK,
                      'auth':'Authorization: Bearer <Geräteschlüssel>; für /api/v1/stream und /api/v1/file genügt ?ticket=<ticket aus /api/v1/play>',
                      'endpoints':endpoints})

@ROUTES.get('/api/v1/catalog',stage='v1')
def get_v1_catalog(self,path):
    """Katalog aller Quellen, zusammengeführt und sortiert (wie Start → Alle).
    Parameter: kind (movies|series), q, genre, sort (title|…), collection, offset."""
    return get_unified(self,path)

@ROUTES.get('/api/v1/title',stage='v1')
def get_v1_title(self,path):
    """Titelseite eines Films oder einer Serie einer Plattform (Beschreibung, Besetzung, Folgen, Fassungen).
    Parameter: source (z. B. netzkino, pluto, joyn), id."""
    return get_portal_title(self,path)

@ROUTES.get('/api/v1/show',stage='v1')
def get_v1_show(self,path):
    """Serie aus den Mediatheken (ARD, ZDF, …) mit Staffeln und Folgen.
    Parameter: show (Name der Serie), archive (1 = auch archivierte Folgen)."""
    return get_show(self,path)

@ROUTES.get('/api/v1/live',stage='v1')
def get_v1_live(self,path):
    """Live-Sender aller Quellen, nach Sender zusammengeführt.
    Parameter: q, provider, group."""
    return get_live_tv(self,path)

@ROUTES.get('/api/v1/play',stage='v1')
def get_v1_play(self,path):
    """Wiedergabe-Auskunft zu einem Eintrag: Art (direkt, HLS, eingebettet, nur Link), Adresse, Qualitätsstufen, Ticket.
    Parameter: genau eine Kennung (offer, job, netzkino, pluto, justwatch, rakuten, joyn, toggo, crunchyroll, samsung, plex,
    servustv, redbulltv, dmax, filmfriend, dailyme, sender, rtlplus, youtube), dazu quality (auto|max|Höhe). Adressen, die mit /api/v1/stream beginnen, brauchen
    zusätzlich &ticket=<ticket>."""
    return get_play(self,path,v1=True)

@ROUTES.get('/api/v1/stream',stage='v1')
def get_v1_stream(self,path):
    """Videodaten zu einer Kennung aus /api/v1/play (MP4, bei raw=1 die lokale Datei mit Bereichsanfragen).
    Parameter: wie /api/v1/play, dazu t (Startsekunde), session, quality, raw, ticket."""
    return self.stream(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query),checked=True)

@ROUTES.get('/api/v1/file',stage='v1')
def get_v1_file(self,path):
    """Fertigen Download als Datei laden oder abspielen (30-Tage-Offlinekopien nur mit inline=1).
    Parameter: id (Kennung des Downloads), inline (1 = abspielen statt speichern), ticket."""
    return self.download_file(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query),checked=True)

@ROUTES.get('/api/v1/downloads',stage='v1')
def get_v1_downloads(self,path):
    """Fertige Downloads auf diesem System: Titel, Quelle, Größe, Merkstatus; abspielen über /api/v1/play?job=<id>."""
    with db() as c:data=storage_policy.overview(c,ROOT,settings()['download_dir'],watch_state.states(ROOT))
    keep=('id','title','year','kind','origin','source','file','size_bytes','stored_at','last_watched','watched_done','favorite','pinned','watch_key','offline_until')
    # no folders of the server and no cleanup settings for a device
    return self.send({'items':[dict({k:row.get(k) for k in keep},play='/api/v1/play?job='+urllib.parse.quote(str(row['id']))) for row in data['items']],
                      'files':data['files'],'shown':data['shown'],'used_bytes':data['used_bytes']})

@ROUTES.get('/api/v1/watch',stage='v1')
def get_v1_watch(self,path):
    """Merkliste, Weiterschauen und Abspielpositionen."""
    return get_watch(self,path)

@ROUTES.post('/api/v1/watch-progress',stage='v1')
def post_v1_watch_progress(self,path,d):
    """Abspielposition melden.
    Eingabe: key, pos (Sekunden), duration, done (true = zu Ende gesehen), info (Titel, Bild, Kennung für die Liste)."""
    return post_watch_progress(self,path,d)

@ROUTES.post('/api/v1/watch-mark',stage='v1')
def post_v1_watch_mark(self,path,d):
    """Titel merken oder anheften.
    Eingabe: key, favorite (true|false), pinned (true|false), info."""
    return post_watch_mark(self,path,d)

@ROUTES.post('/api/v1/watch-forget',stage='v1')
def post_v1_watch_forget(self,path,d):
    """Eintrag aus Weiterschauen entfernen.
    Eingabe: key."""
    return post_watch_forget(self,path,d)

# 0.6.2: device keys are managed from the page only (stage 'api'); a device key cannot create keys.
@ROUTES.get('/api/api-keys')
def get_api_keys(self,path):
    return self.send({'items':api_keys.listing(ROOT),'network':NETWORK,'limit':api_keys.MAX_KEYS})

@ROUTES.post('/api/api-key-create')
def post_api_key_create(self,path,d):
    item=api_keys.create(ROOT,d.get('name'))
    diagnostics.event('api_key_created',key_id=item['id'])
    return self.send({'created':item,'items':api_keys.listing(ROOT)})

@ROUTES.post('/api/api-key-revoke')
def post_api_key_revoke(self,path,d):
    if not api_keys.revoke(ROOT,str(d.get('id') or '')):raise ValueError('Diesen Geräteschlüssel gibt es nicht mehr')
    diagnostics.event('api_key_revoked',key_id=str(d.get('id'))[:12])
    return self.send({'items':api_keys.listing(ROOT)})

@ROUTES.get('/icon.svg',stage='open')
def get_icon_svg(self,path):
    return self.send_asset((Path(__file__).parent/'assets'/'icon.svg').read_bytes(),'image/svg+xml')

@ROUTES.get('/theme-light.css',stage='open')
def get_theme_light_css(self,path):
    # 0.5.99: the light design, computed from style.css (light_theme.py); applies only with data-theme="light"
    return self.send_asset(light_theme.sheet(Path(__file__).parent/'web'/'style.css'),'text/css')

@ROUTES.get('/style.css','/login.js',stage='open')
def get_style_css(self,path):
    return self.send_web(path[1:],'text/javascript' if path.endswith('js') else 'text/css')

@ROUTES.get('/api/login-state',stage='open')
def get_login_state(self,path):
    if not NETWORK:return self.send({'required':False})
    return self.send({'required':True,'configured':ACCESS.configured(),'setup_files':ACCESS.ensure_setup_code() if not ACCESS.configured() else []})

@ROUTES.get('/',stage='signed')
def get_index(self,path):
    # 0.6.266: einmal je Dateistand zusammengesetzt, gzip; no-store wegen des Sitzungszeichens
    body=page_scripts.page(Path(__file__).parent/'web'/'index.html',Path(__file__).parent/'web',SCRIPTS).replace('__TOKEN__',TOKEN).replace('__VERSION__',VERSION)
    return self.send_asset(body,'text/html; charset=utf-8',store=True)

# 0.5.68: hls.js (Apache-2.0, web/hls.LICENSE.txt) plays HLS in the browser the way the providers' own sites do
@ROUTES.get('/hls.min.js',stage='signed')
def get_hls_min_js(self,path):
    return self.send_web('hls.min.js','text/javascript')

@ROUTES.get('/titleview.js',stage='signed')
def get_titleview_js(self,path):
    return self.send_web('titleview.js','text/javascript')

@ROUTES.get('/api/download-file',stage='signed')
def get_download_file(self,path):
    return self.download_file(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))

@ROUTES.get('/api/stream',stage='signed')
def get_stream(self,path):
    return self.stream(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))

@ROUTES.get('/api/video-audit')
def get_video_audit(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    with db() as c:
        video_backfill.initialize(c)
        return self.send(video_backfill.status(c,q.get('offset',['0'])[0]))

# 0.5.91: optionale Chrome-Erweiterung für den Videostart bei Anbietern mit Kopierschutz
@ROUTES.get('/api/browser-extension')
def get_browser_extension(self,path):
    return self.send(__import__('browser_extension').package(VERSION),ctype='application/zip')

# 0.6.38: Einrichtungsassistent der Chrome-Erweiterung (entpackter Ordner statt ZIP, Erkennung, Update).
@ROUTES.get('/api/browser-extension/status')
def get_browser_extension_status(self,path):
    return self.send(__import__('browser_extension').status(VERSION,HOME,NETWORK))

@ROUTES.post('/api/browser-extension/reveal')
def post_browser_extension_reveal(self,path,d):
    if NETWORK:raise ValueError('Die App läuft auf einem anderen Gerät. Bitte die Erweiterung als ZIP herunterladen.')
    import browser_extension
    info=browser_extension.provide(VERSION,HOME)
    info['shown']=bool(d.get('show',True)) and browser_extension.reveal(info['path'])
    return self.send(info)

@ROUTES.get('/api/live-tv')
def get_live_tv(self,path):
    # 0.5.50: live channels of all sources, merged by station (web/live_tv.js).
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    began=time.monotonic()
    with db() as c:data=live_tv.overview(c,ROOT,query=q.get('q',[''])[0][:100],
                                         provider=q.get('provider',[''])[0][:20],group=q.get('group',[''])[0][:120])
    try:data['pluto']=pluto.state(ROOT)
    except Exception:data['pluto']={}   # 0.5.67: a busy Pluto database must not hold back the stations
    try:data['epg']=epg.state(ROOT)   # Programmführer: status line and load button in the tab
    except Exception:data['epg']={}
    try:data['samsung']=samsung_tvplus.state(ROOT)   # 0.5.97: hint and load button in the tab
    except Exception:data['samsung']={}
    # 0.5.63 (Björn, 12.11.2026: the Live-TV tab showed no stations with 0.5.61 although the
    # platforms still played them): an empty or slow answer leaves a line in the diagnosis.
    took=round(time.monotonic()-began,2)
    # 0.5.80 (Björn's diagnosis 0.5.72: dozens of "total 0, filtered" warnings): the live strip of a
    # platform asks for its own provider, and a provider without channels (Joyn before its first
    # complete catalogue run) correctly answers 0. Only a real problem is reported now.
    if live_tv.overview_problem(data,took,query=q.get('q',[''])[0],provider=q.get('provider',[''])[0],group=q.get('group',[''])[0]):
        diagnostics.event('live_tv_overview',level='WARNING',total=data['total'],seconds=took,filtered=bool(q.get('q',[''])[0] or q.get('provider',[''])[0] or q.get('group',[''])[0]),
                          provider=q.get('provider',[''])[0][:20],group_set=bool(q.get('group',[''])[0]),query_set=bool(q.get('q',[''])[0]),
                          providers={p['key']:p['channels'] for p in data['providers']},errors={p['key']:p['error'] for p in data['providers'] if p['error']})
    return self.send(data)

@ROUTES.get('/api/samsung')
def get_samsung(self,path):
    return self.send(samsung_tvplus.state(ROOT))   # 0.5.97: live channels only

@ROUTES.get('/api/netzkino-details')
def get_netzkino_details(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    return self.send(netzkino_details.get(ROOT,q.get('id',[''])[0]))

@ROUTES.get('/api/youtube')
def get_youtube(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    try:
        if q.get('view',[''])[0]=='episodes':data=youtube.episodes(ROOT,q.get('series',[''])[0])
        elif q.get('view',[''])[0]=='tracks':data=youtube.tracks(ROOT,q.get('album',[''])[0])   # 0.5.71 music playlist
        elif q.get('doubtful',['0'])[0]=='1':
            # YouTube thread: uploads sorted out as advertising can be shown on request (read directly).
            data=youtube.listing(ROOT,view=q.get('view',['movies'])[0],query=q.get('q',[''])[0],
                                  offset=q.get('offset',['0'])[0],limit=q.get('limit',['60'])[0],
                                  genre=q.get('genre',[''])[0][:80],sort=q.get('sort',['title'])[0],
                                  collection=q.get('collection',[''])[0][:20],show_doubtful=True)
        else:return self.send(portal_page('youtube',youtube,q))
    except ValueError as e:return self.send({'error':str(e)},404)
    data['status']=portal_snapshot.status('youtube',lambda:youtube.state(ROOT))
    return self.send(data)

def _safe(fn):
    try:return fn()
    except Exception as e:return {'error':core.safe_error(e)}

# 0.6.7: YouTube-Kanal-Abos (youtube_abos.py) und die Kinderansicht /kinder (web/kids.*)
@ROUTES.get('/api/youtube-abos')
def get_youtube_abos(self,path):
    with db() as c:return self.send(youtube_abos.overview(ROOT,c))

@ROUTES.post('/api/youtube-abos')
def post_youtube_abos(self,path,d):
    action=str(d.get('action','update'))[:10]
    if action=='add':youtube_abos.add(ROOT,d)
    elif action=='pace':youtube_abos.set_per_hour(ROOT,d.get('per_hour'))   # 0.6.14: Abo-Videos pro Stunde
    elif action=='reserve':youtube_abos.set_reserve(ROOT,d.get('reserve_gb'))   # 0.6.45: freier Speicher, den Abos lassen
    elif action=='total':youtube_abos.set_total(ROOT,d.get('total_gb'))   # 0.6.79: Gesamtbudget aller Abos
    elif action=='archive':youtube_abos.set_archive(ROOT,d.get('archive'))   # 0.6.89: gesehene Videos ins Archiv
    else:youtube_abos.change(ROOT,d.get('id'),d)
    diagnostics.event('youtube_abos_changed',action=action)
    # A new abo or "Jetzt prüfen" is read right away (a running check takes it on its next round).
    started=action in ('add','check','update') and youtube_abos.start_sync(ROOT)
    with db() as c:return self.send({**youtube_abos.overview(ROOT,c),'started':bool(started)})

# 0.6.90: Kanal-Vorschläge aus dem eigenen Sehverhalten, prüfen und freigeben (web/youtube_discover.js)
@ROUTES.get('/api/youtube-discover')
def get_youtube_discover(self,path):
    return self.send(youtube_discover.overview(ROOT))

@ROUTES.post('/api/youtube-discover')
def post_youtube_discover(self,path,d):
    action=str(d.get('action',''))[:10];ref=str(d.get('ref',''))[:60]
    if action=='search':return self.send({**youtube_discover.overview(ROOT),'started':youtube_discover.start(ROOT,force=True,probe=d.get('probe') is True)})
    if action=='preview':return self.send(youtube_discover.preview(ROOT,ref,refresh=d.get('refresh') is True))
    result=youtube_discover.decide(ROOT,ref,action)
    if result.get('abo'):youtube_abos.start_sync(ROOT)          # neues Abo gleich prüfen
    return self.send({**youtube_discover.overview(ROOT),**result})

@ROUTES.get('/kinder',stage='signed')
def get_kinder(self,path):
    page=page_scripts.inline_scripts((Path(__file__).parent/'web'/'kids.html').read_text(encoding='utf-8'),Path(__file__).parent/'web',('/kids.js',))
    return self.send_asset(page.replace('__TOKEN__',TOKEN).replace('__VERSION__',VERSION),'text/html; charset=utf-8',store=True)

@ROUTES.get('/kids.css',stage='signed')
def get_kids_css(self,path):
    return self.send_web('kids.css','text/css')

@ROUTES.get('/kids.js',stage='signed')
def get_kids_js(self,path):
    return self.send_web('kids.js','text/javascript')

def _kids_profile(self):
    """0.6.170: gewähltes Kinderprofil aus ?profile= (bei genau einem Profil dieses); (Profil, alle Profile)."""
    import kids_profiles
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    with db() as c:
        found=kids_profiles.profiles(c)
        chosen=kids_profiles.get(c,q.get('profile',[''])[0][:12]) if q.get('profile') else None
    if chosen is None and len(found)==1:chosen=found[0]
    return chosen,found

@ROUTES.get('/api/kids')
def get_kids(self,path):
    import watch_state,kids_profiles
    parts={};started=time.monotonic()
    profile,found=_kids_profile(self)
    marks=_timed(parts,'watch',lambda:kids_profiles.marks(watch_state.overview(ROOT).get('progress',{}),profile))
    def abos():
        with db() as c:return kids_profiles.visible(youtube_abos.kids(ROOT,c,watch=marks),profile)
    data=_timed(parts,'abos',abos)
    # 0.6.170: Kinderprofile – ab zwei Profilen fragt die Kinderecke ohne Wahl, wer schaut
    data['profiles']=[{'id':p['id'],'name':p['name'],'color':p['color']} for p in found]
    data['profile']=profile['id'] if profile else None
    data['choose']=profile is None and len(found)>=2
    try:
        with db() as c:data['live_enabled']=kids_rules.live_enabled(c)   # 0.6.99
    except Exception:data['live_enabled']=False
    # 0.6.46: Kinderfilme und -serien aus dem Katalog (nur Kategorie „Kinder“, kids_catalog.py)
    try:data['catalog']=kids_catalog.with_progress(_timed(parts,'shelf',_kids_shelf),marks)
    except Exception as e:data['catalog']={'movies':[],'series':[],'error':core.safe_error(e)}
    total=time.monotonic()-started
    if total>=2:diagnostics.event('kids_slow_parts',seconds=round(total,2),parts=parts)   # 0.6.81
    return self.send(data)

def _kids_shelf():
    return kids_catalog.shelf(ROOT,db,modules=_UNIFIED_SOURCES,merge=ui_prefs.load(ROOT)['merge_duplicates'])

# 0.6.99: Elternbereich der Kinderecke – Altersgrenze, Freigaben, „Wartet auf Freigabe“ (kids_rules.py)
# 0.6.171: PIN für den Elternbereich (kids_lock.py). Die PIN steht nie in Antworten, Ereignissen oder Protokollen.
@ROUTES.get('/api/kids-lock')
def get_kids_lock(self,path):
    token=self.kids_lock_token()
    with db() as c:return self.send({'pin':kids_lock.pin_set(c),'locked':kids_lock.locked(c,token),'wait':kids_lock.wait_seconds(token or '')})

@ROUTES.post('/api/kids-lock')
def post_kids_lock(self,path,d):
    token=self.kids_lock_token()
    with db() as c:
        if d.get('action')=='lock':
            if kids_lock.locked(c,token):return self.send({'locked':True})
            new=kids_lock.lock(c)
            if not new:return self.send({'locked':False,'pin':False})
            diagnostics.event('kids_locked')
            return self.send({'locked':True},cookies=[kids_lock.cookie(new)])
        if d.get('action')=='unlock':
            try:kids_lock.unlock(c,token,d.get('pin'))
            except ValueError as e:
                diagnostics.event('kids_unlock_failed',failures=kids_lock.failures(token or ''),wait=kids_lock.wait_seconds(token or ''))
                return self.send({'error':str(e),'wait':kids_lock.wait_seconds(token or '')},403)
            diagnostics.event('kids_unlocked')
            return self.send({'locked':False},cookies=[kids_lock.cookie('',0)])
    return self.send({'error':'Unbekannte Aktion'},400)

@ROUTES.post('/api/kids-pin')
def post_kids_pin(self,path,d):
    # Nur aus einem nicht gesperrten Browser (Sperre oben in post), im Netzwerkmodus nur angemeldet
    try:
        with db() as c:
            if d.get('action')=='clear':kids_lock.clear_pin(c);action='cleared'
            else:kids_lock.set_pin(c,d.get('pin'));action='set'
            on=kids_lock.pin_set(c)
    except ValueError as e:return self.send({'error':str(e)},400)
    diagnostics.event('kids_pin_changed',action=action)
    return self.send({'pin':on})

# 0.6.170: Kinderprofile (kids_profiles.py) – Elternbereich legt an, benennt, wählt Kanäle je Kind
@ROUTES.get('/api/kids-profiles')
def get_kids_profiles(self,path):
    import kids_profiles
    with db() as c:
        found=kids_profiles.profiles(c)
        abos=[{'id':ch['id'],'name':ch['name']} for ch in youtube_abos.kids(ROOT,c,watch={}).get('channels',[])]
    return self.send({'profiles':found,'abos':abos,'max':kids_profiles.MAX_PROFILES,'colors':list(kids_profiles.COLORS)})

@ROUTES.post('/api/kids-profiles')
def post_kids_profiles(self,path,d):
    import kids_profiles
    try:
        with db() as c:
            if d.get('action')=='delete':result=kids_profiles.delete(c,d.get('id'));action='delete'
            else:result=kids_profiles.save(c,d);action='save'
            found=kids_profiles.profiles(c)
    except ValueError as e:return self.send({'error':str(e)},400)
    forgotten=0
    if action=='delete' and kids_profiles.prefix(result):
        # 0.6.172: Stände des entfernten Kindes mitlöschen (Profil 1 = bisheriger Stand bleibt)
        forgotten=watch_state.forget_prefix(ROOT,kids_profiles.prefix(result))
    diagnostics.event('kids_profiles_changed',action=action,profiles=len(found),hidden=len(result.get('hidden') or []),forgotten=forgotten)
    return self.send({'profile':result,'profiles':found})

@ROUTES.get('/api/kids-rules')
def get_kids_rules(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    with db() as c:
        out={'summary':kids_rules.summary(c),'choices':kids_rules.choices(c)}
        if q.get('waiting',['0'])[0]=='1':
            out['waiting']=kids_rules.waiting(c)
            # 0.6.182: lokale Familien-/Animationstitel ohne Kategorie „Kinder“ einzeln freigeben (vorsichtige Variante)
            try:out['waiting']+=kids_catalog.local_waiting(ROOT,c,_UNIFIED_SOURCES)
            except Exception as e:diagnostics.error('kids_local_waiting_failed',e)
    return self.send(out)

@ROUTES.post('/api/kids-rules')
def post_kids_rules(self,path,d):
    # 0.6.189 (Mac-Prüfung 0.6.188: max_age/live → 400 UnboundLocalError 'kind', Kinderliste nicht neu): für alle Zweige gesetzt
    kind=value=title=before=''
    raised=False
    try:
        with db() as c:
            if 'live' in d:result={'live':kids_rules.set_live(c,d.get('live') is True)}
            elif 'max_age' in d:
                old_age=kids_rules.max_age(c)
                result={'max_age':kids_rules.set_max_age(c,d.get('max_age'))}
                raised=result['max_age']>old_age
            else:
                kind,value,title=str(d.get('kind') or ''),str(d.get('id') or ''),str(d.get('title') or '')
                try:before=(c.execute('SELECT choice FROM kids_choices WHERE key=?',(kids_rules._key(kind,value),)).fetchone() or [''])[0]
                except Exception:before=''
                twins=kids_catalog.apply_to_twins(c,ROOT,kind,value,d.get('choice'),title) if d.get('choice') in ('allow','block','',None,'none') else 0   # 0.6.164: gleichnamige Teile mit
                result=kids_rules.choose(c,kind,value,d.get('choice'),title)
                if twins:result['twins']=twins
    except ValueError as e:return self.send({'error':str(e)},400)
    # 0.6.181: Freigabe bzw. zurückgenommene Sperre fügt nur Titel hinzu – bis zur neuen Liste bleibt die bisherige stehen
    widen=('max_age' not in result and 'live' not in result and (result.get('choice')=='allow' or (not result.get('choice') and before=='block')))
    # 0.6.183 (Mac-Prüfung 0.6.181, c): eine Sperre (oder zurückgenommene Freigabe) nimmt nur diesen Titel heraus – bis zur
    # neuen Liste gilt die bisherige ohne ihn (vorher ~20 s Zwischenstand „14 Serien“)
    narrow=([{'kind':kind,'id':value}] if 'max_age' not in result and 'live' not in result and (result.get('choice')=='block' or
            (not result.get('choice') and before=='allow')) else None)
    # 0.6.184 (Mac-Prüfung 0.6.183, a): Zurücknehmen einer Sperre bringt die eben herausgenommene Kachel sofort zurück
    restore=[{'kind':kind,'id':value}] if widen and not result.get('choice') and before=='block' else None
    # 0.6.188: eine lokale Kachel (tile:lokal:…) ändert weder Katalog noch gemeinsamen Index – nur die Kinderliste
    lokal_tile=kind=='tile' and value.startswith('lokal:') and 'max_age' not in result and 'live' not in result
    if not lokal_tile:catalog.invalidate_listings(drop=True);unified_index.invalidate()
    # 0.6.190 (Mac-Prüfung 0.6.189: erster Abruf nach der Altersgrenze wartete 4,8 s): eine höhere Grenze fügt nur Titel hinzu –
    # die bisherige Liste antwortet sofort, die neue kommt aus dem Hintergrund; eine niedrigere wartet bewusst (nichts Älteres zeigen)
    if raised:widen=True
    kids_catalog.invalidate(widen=widen,narrow=narrow,restore=restore,reason='alter' if 'max_age' in result else '')
    if lokal_tile and result.get('choice')=='allow':kids_catalog.add_local(ROOT,db,_UNIFIED_SOURCES,value[6:])
    if raised:kids_catalog.add_local(ROOT,db,_UNIFIED_SOURCES)   # 0.6.191: lokale Titel bis zur neuen Grenze sofort
    if result.get('choice')=='block':kids_catalog._EPISODES_SEEN.clear()   # 0.6.113: Folgen einer gesperrten Reihe nicht mehr abspielbar
    diagnostics.event('kids_rules_changed',**({k:result[k] for k in ('max_age','live') if k in result} or {'choice':result.get('choice') or 'zurück','restored':bool(result.get('restored')),'twins':result.get('twins') or 0}))   # 0.6.165
    return self.send(result)

# 0.6.99: Kinder- und Familiensender (live_tv.kids_stations), nur wenn die Eltern es eingeschaltet haben
@ROUTES.get('/api/kids-live')
def get_kids_live(self,path):
    with db() as c:
        if not kids_rules.live_enabled(c):return self.send({'enabled':False,'stations':[]})
        return self.send({'enabled':True,'stations':kids_catalog.live(c,ROOT)})

# 0.6.174 (Björn 29.11.2026): Ordner/Dateien per Auswahlfenster statt getipptem Pfad (fs_browse.py, web/folder_picker.js)
@ROUTES.get('/api/fs-roots')
def get_fs_roots(self,path):
    return self.send({'roots':fs_browse.roots(),'native':fs_browse.native_available(NETWORK),'sep':os.sep})

@ROUTES.get('/api/fs-list')
def get_fs_list(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    try:return self.send(fs_browse.listing(q.get('path',[''])[0],q.get('mode',['dir'])[0],
                                           [e for e in q.get('ext',[''])[0].split(',') if e]))
    except ValueError as e:return self.send({'error':str(e)},400)

@ROUTES.post('/api/fs-native')
def post_fs_native(self,path,d):
    if not fs_browse.native_available(NETWORK):return self.send({'error':'Der Finder-Dialog geht nur auf dem Mac, auf dem MediathekAtlas läuft'},400)
    # 0.6.187: Dialog im Hintergrund, die Seite fragt mit GET /api/fs-native?id=… nach (keine wartende Anfrage)
    done=lambda r:diagnostics.event('fs_native_choose',chosen=bool(r.get('path')),timeout=bool(r.get('timeout')),failed=bool(r.get('error')))
    return self.send(fs_browse.native_start('file' if d.get('mode')=='file' else 'dir',str(d.get('start') or ''),str(d.get('prompt') or '')[:120],on_done=done))

@ROUTES.get('/api/fs-native')
def get_fs_native(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    try:job=int(q.get('id',['0'])[0])
    except ValueError:job=0
    result=fs_browse.native_result(job)
    if result.get('error'):return self.send({'error':result['error']},400)
    return self.send(result)

# 0.6.151 (Björn 26.11.2026): lokale Filmarchive auf Ordnern/Freigaben – Ordner, Stand, Einlesen (lokal.py)
@ROUTES.get('/api/lokal')
def get_lokal(self,path):
    return self.send(lokal.state(ROOT))

# 0.6.194 (Mac-Prüfung 0.6.193: im Dashboard nur die Zählzeile „Lokales Archiv: 9“): Karte „Lokale Medien“ im Katalog
@ROUTES.get('/api/lokal-platform')
def get_lokal_platform(self,path):
    return self.send(lokal_platform())

@ROUTES.post('/api/lokal-dirs')
def post_lokal_dirs(self,path,d):
    # 0.6.153: Eingabefehler (relativer Pfad, Laufwerkswurzel) als Antwort, nicht als ERROR im Protokoll
    # 0.6.256: optional die ausgeschlossenen Unterordner; Ausgetragenes verschwindet auch aus Verlauf, Kinderecke, Personen
    try:folders,_,removed=lokal.apply_folders(ROOT,d.get('dirs') or '',d.get('excludes') if 'excludes' in d else None)
    except ValueError as e:return self.send({'error':str(e)},400)
    diagnostics.register_private(*lokal.excludes(ROOT))
    purged=lokal_purge.purge(ROOT,removed,db) if removed else {}
    local_titles.invalidate();unified_index.invalidate(soft=True)
    started=lokal.start_sync(ROOT) if folders else False
    diagnostics.event('lokal_dirs_saved',folders=len(folders),started=started)
    return self.send({**lokal.state(ROOT),'started':started,'removed':len(removed),'purged':purged})

# 0.6.214 (Björn 1.12.2026, Entscheidung Schlüsselbund): Netzfreigaben durchsuchen und einbinden (netshares.py, macOS)
@ROUTES.get('/api/netshares')
def get_netshares(self,path):
    return self.send(netshares.state(ROOT))

@ROUTES.post('/api/netshares-discover')
def post_netshares_discover(self,path,d):
    servers=netshares.discover()
    diagnostics.event('netshare_discover',servers=len(servers))
    return self.send({'servers':servers})

@ROUTES.post('/api/netshares-list')
def post_netshares_list(self,path,d):
    guest=d.get('guest') is True
    try:
        # 0.6.240: NFS-Exporte (ohne Anmeldung)
        if d.get('protocol')=='nfs':return self.send({'host':netshares.clean_host(d.get('host')),'shares':netshares.exports(d.get('host')),'protocol':'nfs'})
        netshares.trace_reset()
        # 0.6.248 (Björn 1.12. 19:36): ein gescheitertes Speichern im Schlüsselbund verhindert das Auflisten nie – ein schon
        # gespeicherter Eintrag reicht dem Server; der Hinweis kommt nur, wenn die Anmeldung danach scheitert
        keychain_note=''
        if not guest and d.get('password'):
            try:netshares.save_login(d.get('host'),d.get('user'),str(d.get('password')))
            except netshares.ShareError as e:keychain_note=str(e)
        try:found=netshares.shares(d.get('host'),'' if guest else d.get('user'),guest)
        except netshares.ShareError as e:
            if keychain_note and 'Anmeldung' in str(e):raise netshares.ShareError(str(e)+' – '+keychain_note) from None
            raise
    except ValueError as e:
        # 0.6.246 (Diagnose Pro 1.12.: Abbruch nach 6 s ohne jede Spur im Protokoll): Grund und Schritte festhalten
        diagnostics.event('netshare_list_failed',reason=str(e)[:200],guest=guest,with_password=bool(d.get('password')),
                          host=str(d.get('host') or '')[:80],system=netshares._os(),steps=netshares.trace())
        return self.send({'error':str(e)},400)
    diagnostics.event('netshare_listed',shares=len(found),guest=guest,system=netshares._os(),steps=netshares.trace(),keychain_failed=bool(keychain_note))
    return self.send({'host':netshares.clean_host(d.get('host')),'shares':found,**({'keychain_note':keychain_note} if keychain_note else {})})

@ROUTES.post('/api/netshares-mount')
def post_netshares_mount(self,path,d):
    guest=d.get('guest') is True
    try:
        netshares.trace_reset()
        entry=netshares.mount(ROOT,d.get('host'),d.get('share'),'' if guest else d.get('user'),guest,protocol='nfs' if d.get('protocol')=='nfs' else 'smb')
        current=lokal.dirs(ROOT)
        # 0.6.253 (Björn 1.12. 20:20: „kann man noch einen Ordner noch tiefer reingehen“): add=false bindet nur ein; den
        # Unterordner wählt danach das Auswahlfenster innerhalb der Freigabe und trägt ihn als Archivordner ein
        if d.get('add') is not False:
            lokal.set_dirs(ROOT,current+([entry['mountpoint']] if entry['mountpoint'] not in current else []))
    except ValueError as e:
        diagnostics.event('netshare_mount_failed',reason=str(e)[:200],guest=guest,protocol=d.get('protocol') or 'smb',
                          host=str(d.get('host') or '')[:80],system=netshares._os(),steps=netshares.trace())
        return self.send({'error':str(e)},400)
    local_titles.invalidate();unified_index.invalidate(soft=True)
    started=lokal.start_sync(ROOT) if d.get('add') is not False else False
    return self.send({**lokal.state(ROOT),'netshares':netshares.state(ROOT),'mounted':entry['mountpoint'],'started':started})

@ROUTES.post('/api/netshares-remove')
def post_netshares_remove(self,path,d):
    try:point=netshares.remove(ROOT,str(d.get('id') or ''))
    except ValueError as e:return self.send({'error':str(e)},400)
    # 0.6.253: auch Unterordner der Freigabe austragen (sonst blieben sie als „nicht erreichbar“ stehen)
    removed=lokal.apply_folders(ROOT,[x for x in lokal.dirs(ROOT) if not netshares.inside(x,point)])[2]
    if removed:lokal_purge.purge(ROOT,removed,db)
    local_titles.invalidate();unified_index.invalidate(soft=True)
    return self.send({**lokal.state(ROOT),'netshares':netshares.state(ROOT)})

@ROUTES.post('/api/lokal-scan')
def post_lokal_scan(self,path,d):
    netshares.resume()   # 0.6.299: von Hand – Anmelde-Pause der Netzfreigaben aufheben (0.6.300: auch ohne Archivordner)
    if not lokal.dirs(ROOT):return self.send({'error':'Noch kein Archivordner eingetragen'},400)
    return self.send({**lokal.state(ROOT),'started':lokal.start_sync(ROOT)})

@ROUTES.post('/api/lokal-enrich')
def post_lokal_enrich(self,path,d):
    # 0.6.260: ein Klick auf „Erneut abgleichen“ ist Björns Freigabe für die Onlinesuche dieses Titels
    item=str(d.get('id',''))
    try:lokal_enrichment.allow(ROOT,[item])
    except Exception:pass
    with SERVICE.provider_slots:result=lokal_enrichment.enrich(ROOT,item,settings(),force=d.get('force') is True,user=True)
    diagnostics.event('lokal_reference_check',status=result['status'],candidates=len(result.get('references',[])))
    unified_index.invalidate(soft=True)
    return self.send(result)

# 0.6.260 (Björn 1.12.2026 22:18): nicht eindeutige lokale Dateien (z. B. Privatvideos) werden nicht von selbst online gesucht,
# sondern stehen unter „Nicht zugeordnet“; „Online suchen“ je Datei oder Ordner gibt sie für die Warteschlange frei
@ROUTES.get('/api/lokal-unassigned')
def get_lokal_unassigned(self,path):
    items=lokal_enrichment.unassigned(ROOT)
    return self.send({'total':len(items),'items':items[:500]})

@ROUTES.post('/api/lokal-online')
def post_lokal_online(self,path,d):
    ids=[str(x) for x in (d.get('ids') or []) if lokal.VALID_ID.fullmatch(str(x))][:2000]
    folder=str(d.get('folder') or '')
    if folder:ids+=[r['id'] for r in lokal_enrichment.unassigned(ROOT,folder)]
    if not ids:return self.send({'error':'Keine Datei gewählt'},400)
    allowed=lokal_enrichment.allow(ROOT,ids)
    lokal_enrichment.requeue(ROOT,allowed)
    diagnostics.event('lokal_online_allowed',items=len(allowed),folder=bool(folder))
    unified_index.invalidate(soft=True)
    return self.send({'allowed':len(allowed)})

# 0.6.316 (Björn 8.12.2026 20:12/20:13: bei erkannten eingebundenen Filmen Name, Struktur und NFO prüfen und anpassen – „nach
# Vorschau und Klick“): GET rechnet nur die Vorschau, POST führt allein die angekreuzten Kennungen aus (der Server rechnet sie
# selbst neu, Pfade kommen nie aus dem Browser), lokal-tidy-undo nimmt die letzte Anpassung zurück. Protokoll ohne Dateinamen.
TIDY_SHOWN=300
@ROUTES.get('/api/lokal-tidy')
def get_lokal_tidy(self,path):
    import lokal_tidy
    plan=lokal_tidy.plan(ROOT)
    diagnostics.event('lokal_tidy_preview',checked=plan['checked'],proposals=len(plan['items']),ok=plan['ok'],skipped=sum(plan['skipped'].values()))
    return self.send({'items':[lokal_tidy.public(p) for p in plan['items'][:TIDY_SHOWN]],'total':len(plan['items']),'skipped':plan['skipped'],
                      'ok':plan['ok'],'cosmetic':plan['cosmetic'],'checked':plan['checked'],'last':lokal_tidy.last(ROOT),'running':lokal.state(ROOT).get('running',False)})

@ROUTES.post('/api/lokal-tidy')
def post_lokal_tidy(self,path,d):
    import lokal_tidy
    try:result=lokal_tidy.apply(ROOT,d.get('ids') if isinstance(d.get('ids'),list) else [],catalog_db=db)
    except ValueError as e:return self.send({'error':str(e)},400)
    diagnostics.event('lokal_tidy_applied',done=result['done'],renamed=result['renamed'],folders=result['folders'],nfo=result['nfo'],
                      failed=len(result['failed']),skipped=result['skipped'])
    unified_index.invalidate(soft=True)
    return self.send({**result,'failed':[{'title':f.get('title',''),'reason':f['reason']} for f in result['failed']],'last':lokal_tidy.last(ROOT)})

@ROUTES.post('/api/lokal-tidy-undo')
def post_lokal_tidy_undo(self,path,d):
    import lokal_tidy
    try:result=lokal_tidy.undo(ROOT,catalog_db=db)
    except ValueError as e:return self.send({'error':str(e)},400)
    diagnostics.event('lokal_tidy_undone',undone=result['undone'],failed=len(result['failed']))
    unified_index.invalidate(soft=True)
    return self.send({'undone':result['undone'],'failed':[{'reason':f['reason']} for f in result['failed']],'last':lokal_tidy.last(ROOT)})

# 0.6.271 (Björn 2.12.2026 00:02, Billy Kuckuck ohne Genre): „Genre jetzt nachschlagen“ auf der Titelseite (Werk oder ganze
# Reihe) und in den Einstellungen (Titel); Titelseiten ohne Genre merken die Reihe für die Warteschlange vor
@ROUTES.post('/api/genre-now')
def post_genre_now(self,path,d):
    wid=d.get('work_id');show=str(d.get('show') or '')[:200];query=str(d.get('query') or '')[:120]
    ids=[str(wid)[:64]] if isinstance(wid,(str,int)) and str(wid).strip() else []
    result=SERVICE.genre_now(work_ids=ids,shows=[show] if show else [],query=query)
    return self.send(result,(409 if 'läuft schon' in result['error'] else 400) if result.get('error') else 200)

# 0.6.281 (Björn 7.12.): Testlauf der Folgenbestätigung über fernsehserien.de beenden und alle so bestätigten Folgen zurücknehmen
@ROUTES.post('/api/fs-episodes-undo')
def post_fs_episodes_undo(self,path,d):
    s=settings();s['fs_episodes']=False
    _save_settings(s)
    n=SERVICE.fs_episodes_undo()
    return self.send({'undone':n,'text':'Testlauf beendet: %d über fernsehserien.de bestätigte Folgen zurückgenommen.'%n})

# 0.6.283 (BEFUND-06282): Folgenbestätigung über TVDB/TMDB-Folgenlisten ausschalten und alle so bestätigten Folgen zurücknehmen
@ROUTES.get('/api/sender-count')
def get_sender_count(self,path):
    return self.send(SERVICE.sender_count_preview())

# 0.6.338 (Björn 9.12.): Ergebnis und Rücknahme der einmaligen Berichtigung fremder Kennungen (catalog.retract_foreign_identities)
@ROUTES.get('/api/foreign-identities')
def get_foreign_identities(self,path):
    return self.send(SERVICE.foreign_identities_overview())

@ROUTES.post('/api/foreign-identities-undo')
def post_foreign_identities_undo(self,path,d):
    # 0.6.348 (BEFUND-06347 H3): Serien/Genre (0.6.338) und Filme (0.6.347) getrennt – ohne Angabe nur der Serien-Lauf
    # 0.6.368: 'round' = die sechs Kennungen vom 10.12.2026, 'brackets' = die ergänzten Schlussklammern der Folgetitel
    part=(d or {}).get('part')
    part=part if part in ('films','round','round2','round3','brackets','merged','round4','pairs') else 'series'   # 0.6.372: 'round2' = „Starting Point“ (KiKA) über TMDB
    n=SERVICE.foreign_identities_undo(part)
    texts={'films':'Film-Berichtigung zurückgenommen: %s Werke tragen wieder die Kennung von vorher.',
           'round':'Berichtigung der sechs Sendungen zurückgenommen: %s Werke tragen wieder die Kennung von vorher.',
           'round2':'Berichtigung von „Starting Point“ zurückgenommen: %s Werke tragen wieder die Kennung von vorher.',
           'round3':'Berichtigung von REV, Starting Point und Découverte zurückgenommen: %s Werke tragen wieder die Kennung von vorher.',
           'round4':'Berichtigung der ARTE-Beiträge zurückgenommen: %s Werke tragen wieder die Kennung von vorher.',
           'pairs':'Zusammenlegen der Film-Paare zurückgenommen: %s Paare stehen wieder als je zwei Einträge da.',
           'merged':'Lösen der Film-Einträge zurückgenommen: %s Einträge stehen wieder wie vorher.',
           'brackets':'Schlussklammern zurückgenommen: %s Folgetitel stehen wieder wie vorher.',
           'series':'Berichtigung zurückgenommen: %s Werke tragen wieder Kennung und Genre von vorher.'}
    return self.send({'undone':n,'part':part,'text':texts[part]%format(n,',d').replace(',','.')})

@ROUTES.post('/api/sender-count-undo')
def post_sender_count_undo(self,path,d):
    s=settings();s['sender_count']=False
    _save_settings(s)
    n=SERVICE.sender_count_undo()
    return self.send({'undone':n,'text':'Senderzählung ausgeschaltet: %d so abgelegte Folgen stehen wieder in „Prüfen“.'%n})

@ROUTES.post('/api/db-episodes-undo')
def post_db_episodes_undo(self,path,d):
    s=settings();s['db_episodes']=False
    _save_settings(s)
    n=SERVICE.db_episodes_undo()
    return self.send({'undone':n,'text':'Nachprüfung über TVDB/TMDB ausgeschaltet: %d so bestätigte Folgen zurückgenommen.'%n})

@ROUTES.post('/api/genre-interest')
def post_genre_interest(self,path,d):
    wid=d.get('work_id');show=str(d.get('show') or '')[:200]
    with db() as c:n=catalog.genre_interest_add(c,show,str(wid)[:64] if isinstance(wid,(str,int)) and str(wid).strip() else None)
    return self.send({'marked':n})

# 0.6.250 (Björn 1.12.2026: „Bewertungen von Rotten Tomatoes etc.“): Rotten Tomatoes/Metacritic aus Wikidata (CC0), zwischengespeichert
@ROUTES.get('/api/title-ratings')
def get_title_ratings(self,path):
    import ratings
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query);ref=q.get('imdb',[''])[0]
    with db() as c:found=ratings.wikidata(c,ref,version=VERSION)
    return self.send({'imdb':ref,'ratings':found})

# 0.6.250 (Björn 1.12.2026: „Sammlungen von Filmen … wo es sinnvoll Sammlungen gibt“): Teile einer Filmreihe
@ROUTES.get('/api/film-collection')
def get_film_collection(self,path):
    import film_collections
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query);name=q.get('name',[''])[0][:200]
    if not name.strip():return self.send({'error':'Filmreihe fehlt'},400)
    result=film_collections.collection(ROOT,name,q.get('tmdb',[''])[0][:12],str(settings().get('tmdb') or ''))
    return self.send(result)

# 0.6.212 (Björn 1.12.2026): Ton- und Untertitelspuren einer lokalen Datei (ffprobe, zwischengespeichert)
@ROUTES.get('/api/lokal-media')
def get_lokal_media(self,path):
    import lokal_details
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query);item=q.get('id',[''])[0]
    try:result=lokal_details.media(ROOT,item)
    except ValueError as e:return self.send({'error':str(e)},404)
    if not result.get('cached'):diagnostics.event('lokal_media_probed',audio=len(result.get('audio') or []),subtitles=len(result.get('subtitles') or []))
    return self.send({**result,'rows':lokal_details.rows(result)})

# 0.6.212 (Björn 1.12.2026: „die falschen NFO korrigieren … eine Möglichkeit, diese zu erkennen und zu korrigieren“): nur auf Klick
@ROUTES.post('/api/lokal-nfo')
def post_lokal_nfo(self,path,d):
    import lokal_details
    item=str(d.get('id',''))
    # 0.6.215 (BEFUND-06211-06213: „keine eindeutige Zuordnung“ stand als ERROR http_post_failed im Protokoll): eine erwartete
    # Ablehnung ist eine Antwort an die Oberfläche, kein Fehler
    try:result=lokal_details.write_nfo(ROOT,item)
    except ValueError as e:
        diagnostics.event('lokal_nfo_refused',reason=str(e)[:120])
        return self.send({'error':str(e)},400)
    try:
        with SERVICE.provider_slots:lokal_enrichment.enrich(ROOT,item,settings(),force=True,user=True)
    except Exception:pass
    unified_index.invalidate(soft=True)
    return self.send(result)

@ROUTES.get('/api/kids-episodes')
def get_kids_episodes(self,path):
    import watch_state
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    try:
        import kids_profiles
        profile,_=_kids_profile(self)
        marks=kids_profiles.marks(watch_state.overview(ROOT).get('progress',{}),profile)
        with db() as c:return self.send(kids_catalog.episodes(ROOT,c,_kids_shelf(),q.get('source',[''])[0][:20],q.get('series',[''])[0][:200],marks))
    except ValueError as e:return self.send({'error':str(e)},404)

@ROUTES.get('/api/kids-play')
def get_kids_play(self,path):
    # 0.6.46: the kids view plays only what its own list offers (films, checked episodes, abo videos).
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    ref={k:v[0] for k,v in q.items() if k in kids_catalog.REF_KEYS and v and v[0]}
    if 'job' in ref and len(ref)==1:
        with db() as c:ok=any(v['job']==ref['job'] for v in youtube_abos.kids(ROOT,c)['videos'])
    else:
        shelf=_kids_shelf()
        with db() as c:ok=kids_catalog.allowed_ref(shelf,ref,c)   # 0.6.109: je Werk serverseitig geprüft
    if not ok:return self.send({'error':'Dieses Video gibt es in der Kinderecke nicht'},404)
    return get_play(self,path,kids_ref=ref)

# 0.6.27: abonnierte Videos im Dashboard, je Kanal (web/abo_shelf.js)
@ROUTES.get('/api/youtube-abo-videos')
def get_youtube_abo_videos(self,path):
    with db() as c:return self.send(youtube_abos.library(ROOT,c))

# 0.6.8: Ansehen-Modus für Erwachsene – dieselbe Seite wie „/“, ohne Verwaltung (web/watch_mode.js)
@ROUTES.get('/ansehen',stage='signed')
def get_ansehen(self,path):
    body=page_scripts.inline_scripts((Path(__file__).parent/'web'/'index.html').read_text(encoding='utf-8'),Path(__file__).parent/'web',SCRIPTS).replace('__TOKEN__',TOKEN).replace('__VERSION__',VERSION)
    body=body.replace('<html lang="de">','<html lang="de" data-mode="watch">',1).replace('<title>MediathekAtlas</title>','<title>Ansehen · MediathekAtlas</title>',1)
    return self.send(body.encode(),ctype='text/html; charset=utf-8')

@ROUTES.get('/api/watch-home')
def get_watch_home(self,path):
    with db() as c:return self.send(watch_home.home(ROOT,c))

@ROUTES.get('/api/kids-image',stage='signed')
def get_kids_image(self,path):
    # <img> elements carry the page token in the query (like /api/stream); pictures are stored locally,
    # so the kids view works without internet.
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    if not secrets.compare_digest(q.get('token',[''])[0],TOKEN):return self.send({'error':'Sitzung abgelaufen'},403)
    found=None
    if q.get('abo'):found=youtube_abos.avatar_file(ROOT,q['abo'][0])
    elif q.get('job'):
        with db() as c:r=c.execute("SELECT payload FROM jobs WHERE id=? AND state='done'",(q['job'][0][:40],)).fetchone()
        if r:
            job=json.loads(r[0])
            found=youtube_abos.poster_file(job)   # 0.6.8: Vorschaubild neben jeder fertigen Datei (auch Ansehen-Modus)
    elif q.get('lokal'):
        import lokal
        # 0.6.187 (Mac-Prüfung 0.6.186): gesperrte Kinderecke (Eltern-PIN) – nur Cover von Titeln, die sie gerade zeigt
        if self.kids_locked() and not kids_catalog.local_visible(ROOT,q['lokal'][0][:40]):return self.send({'error':'Kein Bild'},404)
        found=lokal.poster_file(ROOT,q['lokal'][0][:40])   # 0.6.185: Cover-Datei aus dem Archivordner (nur lesen)
    if not found:return self.send({'error':'Kein Bild'},404)
    data=found.read_bytes()
    if q.get('lokal') and not (data[:3]==b'\xff\xd8\xff' or data.startswith(b'\x89PNG') or data[8:12]==b'WEBP'):return self.send({'error':'Kein Bild'},404)
    ctype='image/png' if data.startswith(b'\x89PNG') else 'image/webp' if data[8:12]==b'WEBP' else 'image/jpeg'
    return self.send(data,ctype=ctype)

@ROUTES.get('/api/sender-image',stage='signed')
def get_sender_image(self,path):
    # 0.6.242: Senderbild (ARD/ZDF) vom eigenen Rechner (sender_images); fehlt es, einmal holen, sonst zur Senderadresse
    import sender_images
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    # <img> trägt den Seitenschlüssel in der Adresse (wie /api/kids-image, /api/cast-photo)
    if not secrets.compare_digest(q.get('token',[''])[0],TOKEN):return self.send({'error':'Sitzung abgelaufen'},403)
    url=q.get('u',[''])[0]
    if not sender_images.allowed(url):return self.send({'error':'Kein Bild'},404)
    hit=sender_images.cached(ROOT,url) or sender_images.fetch(ROOT,url)
    if not hit:
        self.send_response(302);self.send_header('Location',url);self.send_header('Content-Length','0');self.send_header('Cache-Control','no-store');self.end_headers();return
    data,ctype=hit
    self.send_response(200);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(data)))
    self.send_header('Cache-Control','private, max-age=604800');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer')
    self.end_headers();self.wfile.write(data)

@ROUTES.get('/api/youtube-sources')
def get_youtube_sources(self,path):
    return self.send({'sources':youtube.sources(ROOT),'status':youtube.state(ROOT),'offline':youtube_downloads.status(ROOT)})

@ROUTES.get('/api/portal-title')
def get_portal_title(self,path):
    # 0.5.42: one title page model for Netzkino, Pluto TV and JustWatch TV.
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    try:return self.send(portal_title.model(ROOT,q.get('source',[''])[0],q.get('id',[''])[0]))
    except ValueError as e:return self.send({'error':str(e)},404)

@ROUTES.get('/api/netzkino-downloads')
def get_netzkino_downloads(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    with db() as c:result=netzkino_downloads.listing(c,item_id=job_ids(q))
    result['ytdl']=ytdl_bridge.status()
    return self.send(result)

@ROUTES.get('/api/netzkino-reference-report')
def get_netzkino_reference_report(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    return self.send(netzkino_enrichment.cached(ROOT,q.get('id',[''])[0]))

@ROUTES.get('/api/netzkino-grouped')
def get_netzkino_grouped(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    view=q.get('view',['movies'])[0];series_key=q.get('series_key',[''])[0];origin=q.get('origin',['all'])[0]
    args=dict(query=q.get('q',[''])[0],genre=q.get('genre',[''])[0],sort=q.get('sort',['updated'])[0],collection=q.get('collection',[''])[0][:20])
    if series_key or origin!='all' or view not in ('movies','series'):
        data=netzkino.grouped_catalog(ROOT,view=view,series_key=series_key,origin=origin,
            offset=q.get('offset',['0'])[0],limit=q.get('limit',['80'])[0],**args)
        data['status']=portal_snapshot.status('netzkino',lambda:netzkino.state(ROOT))
        return self.send(data)
    # 0.5.60: films and series come from the stored view (portal_snapshot).
    status=portal_snapshot.status('netzkino',lambda:netzkino.state(ROOT))
    try:limit=max(1,min(100,int(q.get('limit',['80'])[0])))
    except ValueError:limit=80
    data=portal_snapshot.page('netzkino',view,lambda:netzkino.grouped_catalog(ROOT,view=view,series_key='',origin='all',offset=0,limit='all',**args),
        stamp=_snapshot_stamp(status),offset=q.get('offset',['0'])[0],limit=limit,**args)
    data['limit']=limit
    data['status']=status
    return self.send(data)

@ROUTES.get('/api/netzkino')
def get_netzkino(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    return self.send({'items':netzkino.list_links(ROOT,q.get('q',[''])[0],q.get('origin',['all'])[0],80,q.get('offset',['0'])[0]),'status':netzkino.state(ROOT),'total':netzkino.count_links(ROOT,q.get('q',[''])[0],q.get('origin',['all'])[0])})

@ROUTES.get('/api/download-options')
def get_download_options(self,path):
    # 0.5.63: quality levels of one offer for the dialogue before an offline copy
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query);source=q.get('source',[''])[0][:20];item=q.get('id',[''])[0][:80]
    module={'pluto':pluto,'justwatch':justwatch,'rakuten':rakuten,'servustv':servustv,'redbulltv':redbulltv}.get(source)
    return self.send({**download_quality.options(source,(lambda:module.play_source(ROOT,item)) if module else None),'heights':list(download_quality.HEIGHTS)})

@ROUTES.get('/api/play')
def get_play(self,path,v1=False,kids_ref=None):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query);ref={k:q.get(k,[''])[0] for k in ('offer','job','netzkino','pluto','justwatch','rakuten','joyn','toggo','crunchyroll','samsung','plex','servustv','rtlplus','redbulltv','dmax','filmfriend','dailyme','sender','lokal')}
    direct_youtube=q.get('direct',[''])[0]=='1'
    yt_id=q.get('youtube',[''])[0]
    if yt_id:
        # 0.5.53: a finished offline copy plays locally; otherwise the official embedded player.
        with db() as c:done=[j for j in netzkino_downloads.listing(c,item_id=yt_id,origin='youtube')['items'] if j['state']=='done']
        if done:ref['job']=done[0]['id']
        elif direct_youtube:ref['youtube']=yt_id   # 0.5.78: own player, stream resolved by yt-dlp (opt-in switch)
        else:
            try:info=youtube.play_info(ROOT,yt_id,preview=q.get('preview',[''])[0]=='1')   # 0.6.90: Vorschau eines Vorschlags
            except ValueError as e:return self.send({'error':str(e)},404)
            diagnostics.event('playback_start',mode='embed',origin='online',hls=False,provider='youtube')
            return self.send(info)
    # 0.5.63: the player's wish for the picture size ('auto', 'max' or a height such as '480')
    quality=_play_quality(q)
    try:
        with db() as c:source=streaming.resolve(c,root=ROOT,quality=quality,**ref)
        info=streaming.plan(source,levels=q.get('levels',[''])[0]!='0')
    except ValueError as e:
        if kids_ref:   # 0.6.135: Kopierschutz/nicht verfügbar → Kachel 7 Tage aus der Kinderecke
            try:
                with db() as c:kids_catalog.note_unplayable(c,kids_ref,e)
            except Exception:pass
        return self.send({'error':str(e)},404)
    if q.get('probe',[''])[0]=='1':return self.send({'levels':info.get('levels') or []})  # 0.5.72: levels only, for the ffmpeg fallback
    base=('/api/v1/stream?' if v1 else '/api/stream?')+urllib.parse.urlencode({k:v for k,v in ref.items() if v})
    if info['origin']=='local':info['src']=base+('&raw=1' if info['mode']=='direct' else '')
    else:info['src']=info.pop('url') if info['mode']=='direct' else base
    info['remux']=base;info['ffmpeg']=bool(downloads.tool('ffmpeg'))
    info['wish']=quality
    if v1:info['ticket']=api_keys.ticket(TOKEN)   # 0.6.2: append '&ticket=…' to addresses below /api/v1/stream
    diagnostics.event('playback_start',mode=info['mode'],origin=info['origin'],hls=info.get('hls',False),provider=info.get('provider','mediathek'),
                      live=bool(info.get('live')),wish=quality,levels=[l['id'] for l in info.get('levels') or []])
    return self.send(info)

@ROUTES.get('/api/logs')
def get_logs(self,path):
    return self.send({'text':diagnostics.tail(),'sync':SERVICE.current})

def _bounded_parts(parts,budget=20.0):
    # 0.6.25 (Björn, 19.11.2026: „Protokoll herunterladen“ endete nach 60 s, /api/diagnostics 84 s): jeder Teil
    # läuft parallel mit gemeinsamer Frist; was bei ausgelastetem Laufwerk nicht fertig wird, steht als Zeitüberschreitung drin.
    results={}
    def run(key,fn):
        started=time.monotonic()
        try:value=fn()
        except Exception as e:value={'error':core.safe_error(e)}
        results[key]=(value,round(time.monotonic()-started,2))
    threads=[threading.Thread(target=run,args=(k,fn),daemon=True,name='diagnose_'+k) for k,fn in parts.items()]
    for t in threads:t.start()
    deadline=time.monotonic()+budget
    for t in threads:t.join(max(0.0,deadline-time.monotonic()))
    done=dict(results);out={};slow={}
    for key in parts:
        if key in done:
            out[key]=done[key][0]
            if done[key][1]>=2:slow[key]=done[key][1]
        else:out[key]={'timeout':True,'seconds':budget};slow[key]='>'+str(budget)
    out['export_slow_parts']=slow
    return out

@ROUTES.get('/api/diagnostics')
def get_diagnostics(self,path):
    # Catalogue counts and the cached recognition per channel make the export evaluable on its own.
    def overview_parts():
        return {'catalog':{k:v for k,v in catalog_status().items() if k!='sync'},'recognition':recognition_for_export(EXPORT_RECOGNITION_WAIT),'runtime':runtime_tools.cached_report()}
    parts={'overview':overview_parts,'storage':_storage_for_export,'imdb':IMDB.status,'provider_statistics':provider_stats.snapshot,
           'providers':lambda:[name for name,k in [('TMDB','tmdb'),('TVDB','tvdb'),('OMDb','omdb')] if settings().get(k)] or ['Wikidata'],
           'netzkino_downloads':netzkino_download_summary,'ytdl_nightly':ytdl_bridge.status,'pluto':lambda:pluto.state(ROOT),'justwatch':lambda:justwatch.state(ROOT),
           'rakuten':lambda:rakuten.state(ROOT),'joyn':lambda:joyn.state(ROOT),'toggo':lambda:toggo.state(ROOT),'crunchyroll':lambda:crunchyroll.state(ROOT),
           'samsung':lambda:samsung_tvplus.summary(ROOT),'plex':lambda:plex.state(ROOT),'servustv':lambda:servustv.state(ROOT),'redbulltv':lambda:redbulltv.state(ROOT),'dmax':lambda:dmax.state(ROOT),'filmfriend':lambda:filmfriend.state(ROOT),'dailyme':lambda:dailyme.state(ROOT),'sender_live':lambda:sender_live.summary(ROOT),'rtlplus':lambda:rtlplus.state(ROOT),
           'youtube':lambda:{**youtube.state(ROOT),'offline_switch':youtube_downloads.status(ROOT)},'youtube_abos':lambda:youtube_abos.summary(ROOT),'youtube_discover':lambda:youtube_discover.summary(ROOT),
           'live_tv':live_tv_summary,'epg':lambda:epg.summary(ROOT),'watch':lambda:watch_state.summary(ROOT),'series_autoload':series_autoload_summary,'archive_works':lambda:archive_recognition.summary(ROOT),
           'network':lambda:{'trust_store':netcheck.ensure_trust_store(),'hosts':netcheck.probe()},'reference_share':lambda:__import__('reference_share').stats(ROOT),'cast_photos':lambda:__import__('cast_photos').store_stats(ROOT),
           'lokal':lambda:lokal_enrichment.diagnosis(ROOT)}   # 0.6.193 (L4)
    found=_bounded_parts(parts)
    overview=found.pop('overview')
    if not isinstance(overview,dict) or 'catalog' not in overview:overview={'catalog_error':overview}
    return self.send(diagnostics.export({**overview,**found,'sync':SERVICE.current,'metadata':SERVICE.metadata_status,'mesh':SERVICE.mesh_status,
        'threads':[t.name for t in threading.enumerate()],'http':http_timing.snapshot()}),ctype='application/zip')

@ROUTES.get('/api/tools')
def get_tools(self,path):
    return self.send(runtime_tools.refreshed_report())

@ROUTES.get('/api/provider-stats')
def get_provider_stats(self,path):
    return self.send(provider_stats.snapshot())

@ROUTES.get('/api/subscriptions')
def get_subscriptions(self,path):
    with db() as c:return self.send({'items':subscriptions.get_all(c),'device_time':time.time()})

@ROUTES.get('/api/review')
def get_review(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    with db() as c:return self.send(catalog.review_listing(c,query=q.get('query',[''])[0],state=q.get('state',['open'])[0],offset=q.get('offset',[0])[0]))

@ROUTES.get('/api/backups')
def get_backups(self,path):
    return self.send(db_backup.listing(ROOT))

# 0.6.20: Speicherorte (Downloads, Zwischenspeicher, System und Datenbank) mit sicherem Umzug.
def _storage_for_export():
    try:
        o=STORAGE.overview();return {'locations':o['locations'],'move':o['move'],'pending':o['pending'],'last':o['last'],'previous':o['previous']}
    except Exception as e:return {'error':core.safe_error(e)}
SETTINGS_QUICK_TIMEOUT=5
_SETTINGS_DEFERRED=[];_SETTINGS_DEFERRED_LOCK=threading.Lock();_SETTINGS_LATEST=[None]
def _pin_latest_settings():
    # the newest deferred settings stay readable until written (time.monotonic()-inf is always below SETTINGS_TTL)
    if _SETTINGS_LATEST[0] is not None:
        with _SETTINGS_LOCK:_SETTINGS_CACHE.update(payload=_SETTINGS_LATEST[0],at=float('inf'),gen=_SETTINGS_CACHE['gen']+1)
def write_waiting(fn,payload=None):
    """0.6.123/0.6.125 (Mac-Prüfungen 0.6.120 und 0.6.123: POST /api/series-autoload settings → „database is locked“,
    einmal 134 s Antwortzeit, während die Start-Heilungen schreiben): a user's settings write tries the database for
    at most SETTINGS_QUICK_TIMEOUT seconds. If it is busy, the change is kept in memory (settings() returns it at
    once) and written by a background thread as soon as the database is free; the request answers right away.
    The function runs in its own transaction. Returns True if written now, False if deferred."""
    with _SETTINGS_DEFERRED_LOCK:queued=bool(_SETTINGS_DEFERRED)
    if not queued:   # an earlier deferred write must never land after this newer one
        try:
            with db(timeout=SETTINGS_QUICK_TIMEOUT) as c:fn(c)
            return True
        except sqlite3.OperationalError as e:
            if not catalog_service.sqlite_busy(e):raise
        SERVICE.sqlite_busy_count+=1
    with _SETTINGS_DEFERRED_LOCK:
        _SETTINGS_DEFERRED.append(fn);start=len(_SETTINGS_DEFERRED)==1
        if payload is not None:_SETTINGS_LATEST[0]=payload
        _pin_latest_settings()
    diagnostics.event('settings_write_deferred',waiting=len(_SETTINGS_DEFERRED))
    if start:threading.Thread(target=_write_deferred_settings,daemon=True,name='settings_deferred').start()
    return False
def _write_deferred_settings():
    tries=0
    while True:
        with _SETTINGS_DEFERRED_LOCK:pending=list(_SETTINGS_DEFERRED)
        if not pending:return
        tries+=1
        try:
            with db() as c:
                for fn in pending:fn(c)
        except sqlite3.OperationalError as e:
            if not catalog_service.sqlite_busy(e):
                diagnostics.error('settings_write_failed',e)
                with _SETTINGS_DEFERRED_LOCK:
                    del _SETTINGS_DEFERRED[:len(pending)]
                    if not _SETTINGS_DEFERRED:_SETTINGS_LATEST[0]=None
                invalidate_settings();continue
            if STOP.wait(2):return
            continue
        with _SETTINGS_DEFERRED_LOCK:
            del _SETTINGS_DEFERRED[:len(pending)]
            if _SETTINGS_DEFERRED:_pin_latest_settings()   # store_settings above showed an older one meanwhile
            else:
                if _SETTINGS_LATEST[0] is not None:
                    with _SETTINGS_LOCK:_SETTINGS_CACHE.update(payload=_SETTINGS_LATEST[0],at=time.monotonic(),gen=_SETTINGS_CACHE['gen']+1)
                _SETTINGS_LATEST[0]=None
        diagnostics.event('settings_write_done',writes=len(pending),tries=tries)
def _save_settings(s):
    write_waiting(lambda c:store_settings(c,s),json.dumps(s))
STORAGE=storage_locations.Context(HOME,ROOT,settings,_save_settings,db,diagnostics.event,diagnostics.error,imdb=IMDB)

@ROUTES.get('/api/storage-locations')
def get_storage_locations(self,path):
    return self.send({**STORAGE.overview(),'managed':bool(MANAGED),'network':NETWORK})

@ROUTES.post('/api/storage-locations')
def post_storage_locations(self,path,d):
    action=str(d.get('action') or '');kind=str(d.get('kind') or '')
    if action in ('inspect','start','cleanup','dismiss') and kind not in storage_locations.KINDS:raise ValueError('Unbekannter Speicherort')
    mode=str(d.get('mode') or 'copy')
    if mode not in ('copy','switch','adopt'):raise ValueError('Unbekannte Umzugsart')
    if action=='inspect':
        plan=STORAGE.plan(kind,d.get('target'),mode);return self.send(plan['check'])
    if action=='start':
        diagnostics.event('storage_move_started',kind=kind,mode=mode)
        return self.send(storage_locations.MOVER.start(STORAGE,kind,d.get('target'),mode))
    if action=='cancel':return self.send(storage_locations.MOVER.stop())
    if action=='cleanup':return self.send(STORAGE.cleanup(kind,d.get('confirm')))
    if action=='dismiss':return self.send(STORAGE.dismiss(kind))
    if action=='discard':return self.send(STORAGE.cancel_pending())
    if action=='revert':return self.send(STORAGE.revert())
    if action=='restart':
        if os.name!='posix':raise ValueError('Bitte MediathekAtlas beenden und neu starten; der Umzug wird beim Start abgeschlossen.')
        if storage_locations.MOVER.running():raise ValueError('Bitte warten, bis der Umzug fertig ist.')
        diagnostics.event('storage_restart_requested')
        self.send({'ok':True,'restarting':True});RESTART.set();STOP.set()
        threading.Thread(target=self.server.shutdown,daemon=True).start()
        return
    raise ValueError('Unbekannte Aktion')

@ROUTES.get('/api/archive-list-export')
def get_archive_list_export(self,path):
    # 0.5.92 (ArchiveMedia catalog_transfer): the known uploads as one file for another installation.
    with db() as c:body,facts=archive_transfer.export_bytes(c)
    diagnostics.event('archive_list_exported',items=facts['items'],files=facts['files'])
    return self.send(body,ctype='application/zip')

@ROUTES.get('/api/archive-uploaders')
def get_archive_uploaders(self,path):
    with db() as c:return self.send(archive_uploaders.listing(c))

@ROUTES.get('/api/archive-downloads')
def get_archive_downloads(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    with db() as c:return self.send(archive_downloads.listing(c,item_id=q.get('id',[None])[0]))

@ROUTES.get('/api/portal-policy')
def get_portal_policy(self,path):
    return self.send({'sources':{k:portal_metadata_policy.source_policy(k)
                  for k in portal_metadata_policy.PROVENANCE},
                  'filename':portal_metadata_policy.filename_rules(),
                  'reference_order':portal_metadata_policy.PRIORITY})

@ROUTES.get('/api/watch')
def get_watch(self,path):
    # 0.5.81: Merkliste, Weiterschauen and playback positions, kept on the server (watch_state).
    view=watch_state.overview(ROOT)
    # 0.6.202: Fassungen eines lokalen Films sind ein Eintrag unter Weiterschauen (zuletzt gesehene führt)
    if any(str(e.get('key','')).startswith('lokal:') for e in view.get('continue') or []) or any(str(k).startswith('lokal:') for k in view.get('progress') or {}):
        view=watch_state.collapse_versions(view,lokal.version_groups(ROOT))
    return self.send(view)

@ROUTES.get('/api/archive-receipts')
def get_archive_receipts(self,path):
    return self.send(receipts_overview())

@ROUTES.get('/api/system-monitor')
def get_system_monitor(self,path):
    # 0.5.99: one reading of the machine on request (system_monitor); nothing runs while nobody looks.
    with db() as c:states=dict(c.execute("SELECT state,COUNT(*) FROM jobs WHERE state IN ('queued','downloading','tagging') GROUP BY state").fetchall())
    mesh=SERVICE.mesh_status
    return self.send(system_monitor.snapshot(ROOT,settings().get('download_dir'),cache_dir=settings().get('cache_dir'),activity={
        'downloads_running':states.get('downloading',0)+states.get('tagging',0),'downloads_waiting':states.get('queued',0),
        'encoder_active':encoder.listing(ROOT)['active'],'receipt_task':RECEIPT_TASK['running'],
        'verbund':mesh.get('enabled') is True,'verbund_systems':len(mesh.get('nodes') or []),'background':not os.environ.get('MEDIATHEKATLAS_DISABLE_BACKGROUND'),
        # 0.6.0: planner profile (Normal / Schwache Hardware) and running catalogue runs
        'planner':PLANNER[0].status() if PLANNER[0] else dict(planner.profile(settings()),catalog_running=[])}))

@ROUTES.get('/api/encoder')
def get_encoder(self,path):
    return self.send(encoder.listing(ROOT,encoder_tools()))

@ROUTES.get('/api/storage')
def get_storage(self,path):
    # 0.5.81: used space of the downloads with a cleanup suggestion (storage_policy); nothing is deleted here.
    with db() as c:return self.send(storage_policy.overview(c,ROOT,settings()['download_dir'],watch_state.states(ROOT)))

@ROUTES.get('/api/tasks')
def get_tasks(self,path):
    return self.send(tasks_overview())

@ROUTES.get('/api/unified')
def get_unified(self,path):
    # 0.5.55: dashboard "Alle" – one merged, globally sorted index of all sources.
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    return self.send(unified_index.page(ROOT,db,kind=q.get('kind',['movies'])[0],query=q.get('q',[''])[0],
        genre=q.get('genre',[''])[0],sort=q.get('sort',['title'])[0],collection=q.get('collection',[''])[0],
        offset=q.get('offset',['0'])[0],merge_duplicates=ui_prefs.load(ROOT)['merge_duplicates'],modules=_UNIFIED_SOURCES,
        language=q.get('lang',[''])[0],only=q.get('only',[''])[0],reihen=q.get('reihen',['1' if UNIFIED_REIHEN else '0'])[0]=='1'))   # 0.6.150: Filmreihen zusammengefasst

@ROUTES.get('/api/display')
def get_display(self,path):
    return self.send({'display':ui_prefs.load(ROOT),**ui_prefs.describe()})

@ROUTES.get('/api/film-platforms')
def get_film_platforms(self,path):
    # Light endpoint for the catalogue header (per-source overview), no portal_sources scan.
    with db() as c:offline={name:netzkino_downloads.summary(c,name) for name in platform_registry.KEYS}
    return self.send({'film_platforms':film_platforms(offline)})

@ROUTES.get('/api/portals')
def get_portals(self,path):
    with db() as c:
        result=portal_sources.state(c)
        result['platform_control']=portal_control.source_status(c)
        result['archive_scopes']=portal_control.list_scopes(c)
        offline={name:netzkino_downloads.summary(c,name) for name in platform_registry.KEYS}
    result['film_platforms']=film_platforms(offline)
    return self.send(result)

@ROUTES.get('/api/portal-items')
def get_portal_items(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    work=q.get('work',[''])[0]
    with db() as c:
        # 0.5.82: works on top of the Archive.org uploads (archive_recognition); ``work`` lists the uploads of one work.
        try:archive_recognition.sync(ROOT,c)
        except Exception as e:diagnostics.error('archive_work_sync_failed',e)
        result=portal_sources.listing(c,source=q.get('source',[''])[0],
                    query=q.get('query',[''])[0],
                    offset=q.get('offset',['0'])[0],
                    locale=q.get('locale',['all'])[0],
                    ids=archive_recognition.members_of(ROOT,work) if work else None)
    try:archive_recognition.annotate(ROOT,result['items'])
    except Exception as e:diagnostics.error('archive_work_annotate_failed',e)
    return self.send(result)

@ROUTES.get('/api/archive-works')
def get_archive_works(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    with db() as c:archive_recognition.sync(ROOT,c)
    result=archive_recognition.overview(ROOT,query=q.get('query',[''])[0],offset=q.get('offset',['0'])[0])
    result['summary']=archive_recognition.summary(ROOT);result['auto']=bool(settings().get('auto_metadata',True))
    return self.send(result)

@ROUTES.get('/api/portal-archive-detail')
def get_portal_archive_detail(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    with db() as c:
        item_id=q.get('id',[''])[0]
        result=portal_sources.archive_saved_detail(c,item_id)
    return self.send(result)

@ROUTES.get('/api/catalog')
def get_catalog(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    started=time.monotonic();before=dict(catalog.listing_cache_stats())
    with db() as c:result=catalog.listing(c,query=q.get('query',[''])[0],kind=q.get('kind',[''])[0],genre=q.get('genre',[''])[0],show=q.get('show',[''])[0],offset=q.get('offset',[0])[0],archive=q.get('archive',['0'])[0]=='1',state=q.get('state',[''])[0],sort=q.get('sort',['title'])[0],downloaded=q.get('downloaded',['hide'])[0],collection=q.get('collection',[''])[0])
    seconds=time.monotonic()-started
    if seconds>=2:
        # 0.6.81: a slow page names its filter (no search text) and whether the grouped list had to be built
        after=catalog.listing_cache_stats()
        diagnostics.event('catalog_slow_parts',seconds=round(seconds,2),kind=q.get('kind',[''])[0][:12],
                          downloaded=q.get('downloaded',['hide'])[0][:6],state=q.get('state',[''])[0][:12],
                          genre=bool(q.get('genre',[''])[0]),search=bool(q.get('query',[''])[0]),show=bool(q.get('show',[''])[0]),
                          built=after.get('builds',0)-before.get('builds',0),build_seconds=after.get('last_seconds'),
                          uptime_seconds=round(time.monotonic()-STARTED_MONO))
    return self.send(result)

@ROUTES.get('/api/catalog-tree')
def get_catalog_tree(self,path):
    return self.send(catalog_tree())

@ROUTES.get('/api/recognition')
def get_recognition(self,path):
    return self.send(recognition())

@ROUTES.get('/api/show')
def get_show(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    try:
        with db() as c:return self.send(catalog.show_detail(c,q.get('show',[''])[0][:200],archive=q.get('archive',['0'])[0]=='1'))
    except ValueError as e:return self.send({'error':str(e)},404)

@ROUTES.get('/api/alternatives')
def get_alternatives(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    with db() as c:return self.send({'items':catalog.alternatives(c,q.get('work_id',[''])[0])})

@ROUTES.get('/api/availability')
def get_availability(self,path):
    import broadcaster
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    oid=q.get('id',[''])[0][:128]
    if not oid:return self.send({'error':'Angebot fehlt'},400)
    with db() as c:
        raw=c.execute('SELECT payload FROM offers WHERE id=?',(oid,)).fetchone()
        cached=c.execute('SELECT available_until,source,checked FROM offer_availability WHERE offer_id=?',(oid,)).fetchone()
    if not raw:return self.send({'error':'Angebot nicht gefunden'},404)
    row=json.loads(raw[0]);now=time.time()
    if row.get('available_until'):
        return self.send({'available_until':row['available_until'],'source':row.get('availability_source','Filmliste'),'known':True,'checked_at':now})
    if cached and now-cached[2]<(86400 if cached[0] else 21600):
        return self.send({'available_until':cached[0] or None,'source':cached[1] or None,'known':bool(cached[0]),'checked_at':cached[2]})
    info=None;error=''
    try:
        info=broadcaster.lookup(row)
    except Exception as e:
        error=core.safe_error(e)
    until=info.get('available_until') if info else None
    # Failed requests are not negative evidence and must not overwrite a known expiry.
    if not error:
        with db() as c:c.execute('INSERT OR REPLACE INTO offer_availability VALUES(?,?,?,?)',(oid,until or None,(info or {}).get('provider',''),now))
    diagnostics.event('offer_availability_checked',provider=(info or {}).get('provider',''),known=bool(until),error=bool(error))
    return self.send({'available_until':until or (cached[0] if cached else None),'source':(info or {}).get('provider') or (cached[1] if cached else None),
                      'known':bool(until or cached and cached[0]),'checked_at':now,'error':error or None})

def _timed(parts,name,fn):
    started=time.monotonic()
    try:return fn()
    finally:parts[name]=round(time.monotonic()-started,2)

@ROUTES.get('/api/state')
def get_state(self,path):
    # 0.6.9: the slow parts are timed; a slow answer names its slowest parts in the diagnosis.
    parts={};started=time.monotonic()
    s=_timed(parts,'settings',settings)
    imdb=_timed(parts,'imdb',IMDB.status);job_list=_timed(parts,'jobs',jobs)
    tools=_timed(parts,'tools',runtime_tools.cached_report)
    catalog_part={**_timed(parts,'catalog',catalog_status),'quota':quota_summary()}     # 0.6.318: Kurzform der Erkennungsquote
    pauses=_timed(parts,'provider_pauses',lambda:{'omdb':metadata.omdb_status(s.get('omdb','')),
            'tmdb':metadata.network_provider_status('TMDB'),
            'wikidata':metadata.network_provider_status('Wikidata')})
    total=time.monotonic()-started
    if total>=2:
        diagnostics.event('state_slow_parts',seconds=round(total,2),
                          parts=dict(sorted(parts.items(),key=lambda kv:-kv[1])[:4]))
    return self.send({'maintenance':dict(catalog.MAINTENANCE),'artwork_checked':SERVICE.artwork_checked,'imdb':imdb,'jobs':job_list,'settings':{'download_dir':s['download_dir'],'cache_dir':s.get('cache_dir',''),'storage_problems':storage_locations.problems(s),'tmdb_set':bool(s.get('tmdb')),'omdb_set':bool(s.get('omdb')),'tvdb_set':bool(s.get('tvdb')),'tvdb_pin_set':bool(s.get('tvdb_pin')),'fanart_set':bool(s.get('fanart') or s.get('fanart_personal')),'youtube_set':bool(s.get('youtube')),'auto_catalog':s['auto_catalog'],'auto_metadata':s['auto_metadata'],'scan_priority':s.get('scan_priority','balanced'),'complete_series':s.get('complete_series',True),'metadata_workers':s.get('metadata_workers',2),'episode_workers':s.get('episode_workers',2),'sender_direct_lookup':s.get('sender_direct_lookup',True),'live_subtitles':s.get('live_subtitles',False),'fernsehserien':s.get('fernsehserien',True),'fs_episodes':s.get('fs_episodes',True),'db_episodes':s.get('db_episodes',True),'sender_count':s.get('sender_count',False) is True,'library_dirs':s.get('library_dirs',[]),'mesh_dir':s.get('mesh_dir',''),'mesh_name':s.get('mesh_name',''),'mesh_peers':[p['url'] for p in meshpeer.peer_list(s)],'mesh_shared':NETWORK and meshpeer.valid_key(s.get('mesh_key'))},'tools':{'ffmpeg':bool(tools['ffmpeg'].get('ok')),'ffprobe':bool(tools['ffprobe'].get('ok'))},'runtime':tools,'catalog':catalog_part,'metadata':SERVICE.metadata_status,'provider_pauses':pauses,'reclassification':SERVICE.reclassification,'server':dict({'network':NETWORK,'managed':MANAGED,'version':VERSION},**({'legacy_hint':catalog.LEGACY_HINT['text']} if catalog.LEGACY_HINT['text'] else {})),'mesh':SERVICE.mesh_status})

# 0.5.97: Samsung TV Plus has live channels only (no catalogue page, see samsung_tvplus.py)
# Programmführer (epg.py): programme of the public broadcasters for the Live-TV tab and as recognition evidence
@ROUTES.get('/api/epg')
def get_epg(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    station=q.get('station',[''])[0][:60]
    if not station:return self.send(epg.state(ROOT))
    try:return self.send({'station':station,'broadcasts':epg.schedule(ROOT,station,q.get('day',[''])[0][:10] or None)})
    except ValueError as e:return self.send({'error':str(e)},400)

@ROUTES.post('/api/epg-sync')
def post_epg_sync(self,path,d):
    return self.send({'started':epg.start_sync(ROOT),'status':epg.state(ROOT)})

@ROUTES.post('/api/epg-auto')
def post_epg_auto(self,path,d):
    return self.send({'status':epg.set_auto(ROOT,d.get('enabled'))})

@ROUTES.post('/api/samsung-sync')
def post_samsung_sync(self,path,d):
    return self.send({'started':samsung_tvplus.start_sync(ROOT),'status':samsung_tvplus.state(ROOT)})

@ROUTES.post('/api/samsung-auto')
def post_samsung_auto(self,path,d):
    return self.send({'status':samsung_tvplus.set_auto(ROOT,d.get('enabled'))})

@ROUTES.post('/api/samsung-region')
def post_samsung_region(self,path,d):
    # 0.6.64: a new region loads its channel list right away (samsung_tvplus.change_region).
    status,started=samsung_tvplus.change_region(ROOT,d.get('region'))
    return self.send({'status':status,'started':started})

@ROUTES.post('/api/youtube-sources')
def post_youtube_sources(self,path,d):
    action=str(d.get('action',''))
    if action=='add':result=youtube.add_source(ROOT,d.get('url',''),str(d.get('kind','movies')),str(d.get('label',''))[:120],d.get('min_minutes'))
    else:result=youtube.update_source(ROOT,d.get('id'),action)
    diagnostics.event('youtube_sources_changed',action=action[:10],count=len(result))
    # 0.5.74 (Björn: added a playlist and nothing appeared): a new or re-enabled source is read
    # right away when a key is set; a run already going picks it up next time.
    started=action in ('add','enable') and bool(str(settings().get('youtube','')).strip()) and youtube.start_sync(ROOT,queue=True)
    return self.send({'sources':result,'status':youtube.state(ROOT),'started':bool(started)})

@ROUTES.post('/api/youtube-key')
def post_youtube_key(self,path,d):
    s=settings();key=str(d.get('key','')).strip()
    if d.get('clear') is True:s['youtube']=''
    elif key:
        if not __import__('re').fullmatch(r'[A-Za-z0-9_\-]{20,80}',key):raise ValueError('Das sieht nicht wie ein Google-API-Schlüssel aus')
        s['youtube']=key
    _save_settings(s)
    started=bool(s.get('youtube')) and youtube.start_sync(ROOT)
    return self.send({'status':youtube.state(ROOT),'started':started})

@ROUTES.post('/api/youtube-offline')
def post_youtube_offline(self,path,d):
    return self.send(youtube_downloads.set_enabled(ROOT,d.get('enabled'),d.get('confirmed') is True))

@ROUTES.post('/api/youtube-ytdlp-install')
def post_youtube_ytdlp_install(self,path,d):
    try:st=youtube_downloads.install_tool(ROOT)
    except (OSError,ValueError) as e:return self.send({'error':'yt-dlp konnte nicht eingerichtet werden: '+core.safe_error(e)},502)
    try:
        if youtube_downloads.js_args(ROOT):
            with db() as c:st['requeued']=youtube_abos.requeue_not_available(c)
            if st['requeued']:diagnostics.event('youtube_jobs_requeued',count=st['requeued'],js_runtime=True)
    except Exception as e:diagnostics.error('youtube_requeue_failed',e)
    return self.send(st)

@ROUTES.post('/api/youtube-access-check')
def post_youtube_access_check(self,path,d):
    # 0.6.161: "YouTube-Zugang prüfen" – one video simulated (nothing downloaded); yt-dlp renewed if its
    # challenge solver is too old; on success the given-up/waiting "not available" jobs get another try.
    video=str(d.get('video') or '').strip()
    with db() as c:
        if not video:video=youtube_abos.not_available_video(c)
        if not video:return self.send({'error':'Kein gescheitertes YouTube-Video vorhanden; bitte eine Video-ID oder Videoadresse angeben'},400)
    try:r=youtube_downloads.check_access(ROOT,video)
    except ValueError as e:return self.send({'error':str(e)},400)
    except OSError as e:return self.send({'error':'Prüfung nicht möglich: '+core.safe_error(e)},502)
    r['requeued']=0
    if r['ok']:
        try:
            with db() as c:r['requeued']=youtube_abos.requeue_not_available(c,tool=r['tool_version'])
            if r['requeued']:diagnostics.event('youtube_jobs_requeued',count=r['requeued'],ytdlp=r['tool_version'],check=True)
        except Exception as e:diagnostics.error('youtube_requeue_failed',e)
    youtube_downloads.take_refreshed()
    r['offline']=youtube_downloads.status(ROOT)
    return self.send(r)

@ROUTES.post('/api/youtube-download-add')
def post_youtube_download_add(self,path,d):
    if d.get('album') or isinstance(d.get('ids'),list):
        # 0.5.71: a whole music playlist ('album') or a selection of its videos ('ids') in one click.
        album=str(d.get('album') or '')
        ids=[str(x) for x in d.get('ids')][:youtube.MAX_BATCH] if isinstance(d.get('ids'),list) else None
        if album:ids=youtube.album_track_ids(ROOT,album,ids)
        elif any(not youtube.VALID_ID.fullmatch(i) or not i.startswith('t.') for i in ids):raise ValueError('Ungültige Auswahl')
        if not ids:raise ValueError('Keine speicherbaren Videos ausgewählt')
        with db() as c:
            result=youtube_downloads.enqueue_many(c,ROOT,settings()['download_dir'],ids)
            for job_id in result['jobs']:download_quality.set_job(c,{'id':job_id,'created':True},d.get('quality'))
        diagnostics.event('youtube_download_batch',created=result['created'],existing=result['existing'],failed=result['failed'])
        return self.send(result)
    item_id=str(d.get('id',''))
    try:
        if not item_id.startswith('t.'):   # music videos have no film references
            with SERVICE.provider_slots:youtube_enrichment.enrich(ROOT,item_id,settings())
    except Exception as e:diagnostics.error('youtube_download_enrich_failed',e)
    with db() as c:result=youtube_downloads.enqueue(c,ROOT,settings()['download_dir'],item_id);download_quality.set_job(c,result,d.get('quality'))
    diagnostics.event('youtube_download_enqueued',created=result['created'])
    return self.send(result)

@ROUTES.post('/api/netzkino-recording')
def post_netzkino_recording(self,path,d):
    return self.send(netzkino.import_recording(ROOT,d.get('entries')))

@ROUTES.post('/api/netzkino-add')
def post_netzkino_add(self,path,d):
    return self.send({'item':netzkino.add(ROOT,d.get('title'),d.get('url'))})

@ROUTES.post('/api/netzkino-remove')
def post_netzkino_remove(self,path,d):
    return self.send({'removed':netzkino.remove(ROOT,d.get('id'))})

@ROUTES.post('/api/netzkino-sync')
def post_netzkino_sync(self,path,d):
    return self.send({'started':netzkino.start_sync(ROOT)})

@ROUTES.post('/api/netzkino-auto')
def post_netzkino_auto(self,path,d):
    return self.send({'status':netzkino.set_auto(ROOT,d.get('enabled'))})

@ROUTES.post('/api/shutdown')
def post_shutdown(self,path,d):
    if MANAGED:raise ValueError('Der Dienst wird vom NAS verwaltet. Bitte im Paket-Zentrum bzw. App Center stoppen.')
    self.send({'ok':True});_stopping();STOP.set()
    threading.Thread(target=self.server.shutdown,daemon=True).start()
    return

_STOPPING=[False]
def _stopping(seconds=None):
    # 0.6.46: ab hier endet der Prozess sicher (instance.exit_guard), auch wenn ein Thread oder eine Verbindung hängt.
    if _STOPPING[0] or INSTANCE is None:return
    _STOPPING[0]=True
    import instance as _instance
    INSTANCE.mark('stopping')
    _instance.exit_guard(lambda:LOST_EXIT[0] or 0,seconds or _instance.EXIT_GUARD,dump=str(HOME/'shutdown-hang.log'))

@ROUTES.get('/api/instance',stage='open')
def get_instance(self,path):
    # 0.6.46: Lebenszeichen für einen zweiten Start (instance.claim); ohne Datenbank, ohne Anmeldung, keine Daten.
    return self.send({'app':'MediathekAtlas','state':'stopping' if STOP.is_set() else 'running'})

@ROUTES.post('/api/test-tvdb')
def post_test_tvdb(self,path,d):
    import tvdb
    return self.send(tvdb.test_access(settings().get('tvdb',''),settings().get('tvdb_pin','')))

@ROUTES.post('/api/backup-create')
def post_backup_create(self,path,d):
    return self.send(db_backup.start(ROOT,diagnostics.event,diagnostics.error))

@ROUTES.post('/api/backup-delete')
def post_backup_delete(self,path,d):
    return self.send(db_backup.delete(ROOT,d.get('backups'),d.get('confirm')))

@ROUTES.post('/api/test-omdb')
def post_test_omdb(self,path,d):
    return self.send(metadata.test_omdb(settings().get('omdb','')))

@ROUTES.post('/api/portal-controls')
def post_portal_controls(self,path,d):
    source=d.get('source')
    if source is not None:source=str(source)
    with db() as c:
        portal_control.set_controls(c,source=source,
            enabled=d.get('enabled'),
            workers=d.get('workers'),
            locale=d.get('locale'),
            max_active=d.get('max_active'))
        result=portal_control.source_status(c)
    diagnostics.event('portal_controls_updated',source=source,
                      enabled=d.get('enabled'),workers=d.get('workers'))
    return self.send(result)

@ROUTES.post('/api/portal-scope-add')
def post_portal_scope_add(self,path,d):
    with db() as c:
        scope_id=portal_control.add_scope(c,d.get('kind'),d.get('value'),
                     priority=d.get('priority'),page_budget=d.get('page_budget',8))
    return self.send({'id':scope_id,'ok':True})

@ROUTES.post('/api/portal-scope-control')
def post_portal_scope_control(self,path,d):
    with db() as c:
        portal_control.control_scope(c,d.get('id'),d.get('action'),
                                     priority=d.get('priority'))
    return self.send({'ok':True})

@ROUTES.post('/api/portal-search')
def post_portal_search(self,path,d):
    if d.get('source')!='internet_archive':
        raise ValueError('Nur Internet Archive bietet hier eine dokumentierte Such-API')
    rows=portal_sources.search_archive(d.get('query',''))
    with db() as c:
        saved=portal_sources.save(c,rows,query=d.get('query',''))
    diagnostics.event('portal_metadata_import',source='internet_archive',items=len(saved),
                      mode='user_activated')
    return self.send({'added_or_updated':len(saved),
                      'access':'official_site_only','download_enabled':False})

@ROUTES.post('/api/portal-archive-inspect')
def post_portal_archive_inspect(self,path,d):
    item_id=str(d.get('id') or '')
    with db() as c:
        row=c.execute('SELECT source,external_id FROM portal_items WHERE id=?',
                      (item_id,)).fetchone()
    if not row or row['source']!='internet_archive':
        raise ValueError('Gespeicherter Internet-Archive-Eintrag fehlt')
    detail=portal_sources.fetch_archive_detail(row['external_id'])
    with db() as c:portal_sources.save_archive_detail(c,item_id,detail)
    diagnostics.event('portal_archive_manifest_inspected',files=detail['files_in_manifest'],
                      variants=detail['variants_displayed'],
                      complete=detail['inventory_complete'])
    return self.send({'detail':detail,'ok':True})

@ROUTES.post('/api/archive-bluray-playlist','/api/archive-external-id')
def post_archive_bluray_playlist(self,path,d):
    # 0.5.92 (ArchiveMedia bluray_playlist, catalog_enrichment): one small look-up on request, stored with the manifest.
    item_id=str(d.get('id') or '')
    with db() as c:saved=portal_sources.archive_saved_detail(c,item_id)
    detail=saved.get('detail')
    if not detail:raise ValueError('Bitte erst den Archiv-Dateibestand prüfen')
    if path=='/api/archive-bluray-playlist':
        result=archive_extras.read_playlist(detail,str(d.get('filename') or ''))
        result['main']=archive_extras.main_playlist(detail)
    else:
        result=archive_extras.lookup(detail,str(d.get('provider') or ''))
        detail.setdefault('external_lookups',{})[str(d.get('provider'))]=result
    with db() as c:portal_sources.save_archive_detail(c,item_id,detail)
    return self.send(result)

@ROUTES.post('/api/archive-selection')
def post_archive_selection(self,path,d):
    # 0.5.88 (ArchiveMedia selection_matrix): which file of every episode fits the wishes; nothing is fetched or queued.
    with db() as c:saved=portal_sources.archive_saved_detail(c,str(d.get('id') or ''))
    if not saved.get('detail'):raise ValueError('Bitte erst den Archiv-Dateibestand prüfen')
    return self.send(archive_selection.matrix(saved['detail'],saved.get('probes'),d.get('criteria')))

@ROUTES.post('/api/archive-selection-download')
def post_archive_selection_download(self,path,d):
    with db() as c:result=archive_selection.enqueue(c,settings()['download_dir'],str(d.get('id') or ''),d.get('criteria'),d.get('picks'))
    diagnostics.event('archive_selection_queued',created=result['created'],existing=result['existing'],failed=len(result['failed']))
    return self.send(result)

@ROUTES.post('/api/archive-uploaders-follow')
def post_archive_uploaders_follow(self,path,d):
    with db() as c:result=archive_uploaders.follow(ROOT,c)
    diagnostics.event('archive_uploaders_noted',new=result['new'],works=result['works'])
    return self.send(result)

@ROUTES.post('/api/archive-download')
def post_archive_download(self,path,d):
    with db() as c:
        if not c.execute("SELECT 1 FROM portal_items WHERE id=? AND source='internet_archive'",(str(d.get('id') or ''),)).fetchone():
            raise ValueError('Archive.org-Eintrag nicht gefunden')
        result=archive_downloads.enqueue(c,settings()['download_dir'],d['id'],d.get('filename'),d.get('metadata'))
    diagnostics.event('archive_download_queued',created=result.get('created'))
    return self.send(result)

@ROUTES.post('/api/portal-archive-probe')
def post_portal_archive_probe(self,path,d):
    if d.get('acknowledged') is not True:
        raise ValueError('Nur nach bestätigter Berechtigung zur technischen Teilprüfung')
    item_id=str(d.get('id') or '')
    filename=str(d.get('filename') or '')
    # Save the result only after a bounded, user-initiated probe.
    # This route does not enqueue downloads or enumerate an archive.
    with db() as c:
        report=portal_sources.probe_archive_variant(
            c,item_id,filename,acknowledged=True)
    diagnostics.event('portal_video_technical_probe',
                      state=report['state'],
                      bytes=report['bytes_sampled'],
                      audio_tracks=sum(t['type']=='audio' for t in report['tracks']),
                      subtitle_tracks=sum(t['type']=='subtitle' for t in report['tracks']))
    return self.send({'probe':report})

@ROUTES.post('/api/netzkino-download-add')
def post_netzkino_download_add(self,path,d):
    # One queue for everything: same worker, folders and names as Mediathek videos.
    item_id=str(d.get('id',''));root=settings()['download_dir']
    if not d.get('file_url'):
        # Classification and metadata like an ARD/ZDF download: IMDb/TVDB/TMDB check first
        # (cached when fresh), outside any database connection. Failures never block.
        try:
            with SERVICE.provider_slots:netzkino_enrichment.enrich(ROOT,item_id,settings())
        except Exception as e:diagnostics.error('netzkino_download_enrich_failed',e)
    with db() as c:
        if d.get('file_url'):
            result=netzkino_downloads.enqueue_file(c,ROOT,root,item_id,d.get('file_url',''),
                d.get('rights_basis',''),d.get('rights_note',''),confirmed=d.get('confirmed') is True)
        else:result=netzkino_downloads.enqueue(c,ROOT,root,item_id);download_quality.set_job(c,result,d.get('quality'))
    diagnostics.event('netzkino_download_enqueued',created=result['created'],licensed_file=bool(d.get('file_url')))
    return self.send(result)

@ROUTES.get('/api/archive-probe-auto')
def get_archive_probe_auto(self,path):
    # L4 (Bestandsaufnahme Archive Media): Spurprüfung im Hintergrund – Stand und Tagesbudget
    with db() as c:return self.send(archive_probe_queue.status(c))

@ROUTES.post('/api/archive-probe-auto')
def post_archive_probe_auto(self,path,d):
    # Einschalten ist die Bestätigung, die „Spuren prüfen“ sonst je Datei verlangt (nur Teilabruf, kein Download)
    enabled=d.get('enabled')
    if enabled is not None and not isinstance(enabled,bool):raise ValueError('enabled muss wahr oder falsch sein')
    with db() as c:state=archive_probe_queue.configure(c,enabled=enabled,daily_mb=d.get('daily_mb'))
    diagnostics.event('archive_probe_auto',enabled=state['enabled'],daily_mb=state['daily_mb'])
    return self.send(state)

@ROUTES.get('/api/archive-assign')
def get_archive_assign(self,path):
    # L1/L2 (Bestandsaufnahme Archive Media): was die App aus einem Upload gemacht hat und was von Hand gilt
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    with db() as c:
        archive_recognition.sync(ROOT,c)
        return self.send(archive_recognition.assignment(ROOT,c,q.get('id',[''])[0]))

@ROUTES.post('/api/archive-assign')
def post_archive_assign(self,path,d):
    # L1: ohne apply nur Vorschau (welchem Werk der Upload zugeordnet würde), mit apply=true speichern; nur auf Klick
    apply=d.get('apply') is True
    with db() as c:result=archive_recognition.assign(ROOT,c,d.get('id'),d,apply=apply)
    if apply:diagnostics.event('archive_assign_manual',kind=result['entry']['kind'],joins_existing=result['target']['exists'])
    return self.send(result)

@ROUTES.post('/api/archive-assign-undo')
def post_archive_assign_undo(self,path,d):
    with db() as c:result=archive_recognition.undo(ROOT,c,d.get('id'))
    diagnostics.event('archive_assign_undone',removed=result['removed'])
    return self.send(result)

@ROUTES.post('/api/archive-category')
def post_archive_category(self,path,d):
    # L2: Einordnung (Film/Serie, Trailer/Clip, Podcast, religiöses Format) von Hand oder zurück zur Automatik
    category=str(d.get('category',''))
    with db() as c:result=archive_recognition.set_category(ROOT,c,d.get('id'),category)
    diagnostics.event('archive_category_manual',category=category)
    return self.send(result)

@ROUTES.post('/api/archive-work-check')
def post_archive_work_check(self,path,d):
    with SERVICE.provider_slots:
        result=archive_recognition.enrich(ROOT,str(d.get('id','')),settings(),force=d.get('force') is True)
    diagnostics.event('archive_reference_check',status=result['status'],candidates=len(result.get('references',[])))
    return self.send({'status':result['status'],'ok':True})

@ROUTES.post('/api/netzkino-download-action','/api/offline-download-action')
def post_netzkino_download_action(self,path,d):
    action=d.get('action','');job_id=str(d.get('id',''))
    with db() as c:
        row=c.execute('SELECT payload FROM jobs WHERE id=?',(job_id,)).fetchone()
        if not row or not netzkino_downloads.is_portal(json.loads(row[0])):raise ValueError('Offline-Download nicht gefunden')
        if action=='cancel':
            c.execute("UPDATE jobs SET state='cancelled' WHERE id=? AND state IN ('queued','downloading','tagging')",(job_id,));result={'ok':True,'state':'cancelled'}
        elif action=='delete':result=netzkino_downloads.delete_now(c,job_id)
        else:raise ValueError('Für diesen Auftrag unzulässige Aktion')
    diagnostics.event('netzkino_download_control',action=action)
    return self.send(result)

@ROUTES.post('/api/netzkino-enrich')
def post_netzkino_enrich(self,path,d):
    item_id=str(d.get('id',''))
    with SERVICE.provider_slots:
        result=netzkino_enrichment.enrich(ROOT,item_id,settings(),
                                            force=d.get('force') is True)
    diagnostics.event('netzkino_reference_check',status=result['status'],
        candidates=len(result.get('references',[])),
        checked_providers=len(result.get('provider_checks',[])))
    return self.send(result)

@ROUTES.post('/api/netzkino-metadata-probe')
def post_netzkino_metadata_probe(self,path,d):
    item_id=str(d.get('id',''))
    editorial=netzkino_details.get(ROOT,item_id)
    result=yt_dlp_probe.probe(editorial['page_url'],editorial['details'])
    diagnostics.event('netzkino_metadata_validation',status=result['status'],
                      conflicts=len(result.get('warnings',[])))
    return self.send(result)

@ROUTES.post('/api/portal-netzkino-add')
def post_portal_netzkino_add(self,path,d):
    item=portal_sources.manual_netzkino(d.get('title',''),
              d.get('url',''),d.get('year'))
    with db() as c:portal_sources.save(c,[item])
    diagnostics.event('portal_manual_link_added',source='netzkino')
    return self.send({'item':item,'ok':True})

@ROUTES.post('/api/search')
def post_search(self,path,d):
    global _TREE_CACHE
    found=core.search(d.get('query',''),d.get('channel',''),d.get('offset',0))
    with db() as c:catalog.ingest(c,found['results'])
    with _TREE_LOCK:_TREE_CACHE=(float("-inf"),_TREE_CACHE[1],_TREE_CACHE[2])
    return self.send({'imported':len(found['results'])})

@ROUTES.post('/api/sync')
def post_sync(self,path,d):
    SERVICE.restart.set();SERVICE.wake.set();diagnostics.event('sync_requested');return self.send({'ok':True})

@ROUTES.post('/api/library-locate','/api/library-relink')
def post_library_locate(self,path,d):
    job_id=str(d.get('id') or '')[:128]
    if not job_id:raise ValueError('Download-ID fehlt')
    approved=local_library.roots(settings())
    if path.endswith('library-locate'):
        with db() as c:job,_=local_library.missing_job(c,job_id)
        found=local_library.candidates(job,approved)
        diagnostics.event('library_relink_search',matches=len(found['matches']),scanned=found['scanned'],incomplete=found['incomplete'])
        if len(found['matches'])==1 and job.get('size_bytes'):
            with db() as c:result=local_library.relink(c,job_id,found['matches'][0],approved)
            diagnostics.event('library_relinked',job_id=job_id,automatic=True)
            return self.send({**result,'found':1,'automatic':True})
        return self.send({**found,'ok':False,'requires_selection':True})
    with db() as c:result=local_library.relink(c,job_id,d.get('path') or '',approved)
    diagnostics.event('library_relinked',job_id=job_id,automatic=False)
    return self.send(result)

# 0.6.37: fehlende Dateien an den bekannten Speicherorten suchen bzw. Einträge entfernen (web/app.js „Datei fehlt“)
def _storage_history():
    """Every folder MediathekAtlas has used for downloads: current ones, the default, and both ends of earlier moves."""
    s=settings();cfg=storage_locations.read_pointer(HOME);out=[]
    for value in [s.get('download_dir'),s.get('cache_dir'),DEFAULT_DOWNLOAD_DIR]+list(s.get('library_dirs') or []):
        if value:out.append(str(value))
    for kind,entry in (cfg.get('previous') or {}).items():
        if kind in ('downloads','cache') and isinstance(entry,dict):
            out+= [str(entry.get(k)) for k in ('source','target') if entry.get(k)]
    last=cfg.get('last') or {}
    if last.get('kind') in ('downloads','cache'):
        out+= [str(last.get(k)) for k in ('source','target') if last.get(k)]
    return list(dict.fromkeys(out))
def _repair_roots():
    approved=local_library.roots(settings());seen={str(p) for p in approved}
    for value in _storage_history():
        try:p=Path(value).expanduser().resolve()
        except (OSError,RuntimeError,ValueError):continue
        if p.is_dir() and p!=Path(p.anchor) and str(p) not in seen:approved.append(p);seen.add(str(p))
    return approved

@ROUTES.post('/api/library-repair')
def post_library_repair(self,path,d):
    roots=_repair_roots()
    with db() as c:result=local_library.repair_missing(c,roots,old_roots=_storage_history())
    diagnostics.event('library_repair',checked=result['checked'],relinked=result['relinked'],missing=result['missing'],
                      ambiguous=result['ambiguous'],incomplete=result['incomplete'],roots=len(roots))
    result['roots']=[str(p) for p in roots]
    return self.send(result)

@ROUTES.post('/api/library-remove-missing')
def post_library_remove_missing(self,path,d):
    ids=[str(x)[:128] for x in (d.get('ids') or [])][:5000] if d.get('ids') else None
    if d.get('id'):ids=[str(d['id'])[:128]]
    with db() as c:removed=local_library.remove_missing(c,ids)
    diagnostics.event('library_remove_missing',removed=removed,all=ids is None)
    return self.send({'ok':True,'removed':removed})

@ROUTES.post('/api/subscription-add')
def post_subscription_add(self,path,d):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        sub_id=subscriptions.add(c,d)
    SERVICE.subscription_wake.set()
    diagnostics.event('subscription_created',id=sub_id,kind=d.get('kind'),
                      mode=d.get('mode','availability'))
    return self.send({'ok':True,'id':sub_id})

@ROUTES.post('/api/subscription-action')
def post_subscription_action(self,path,d):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        subscriptions.change(c,str(d.get('id') or ''),str(d.get('action') or ''))
    SERVICE.subscription_wake.set()
    diagnostics.event('subscription_modified',action=d.get('action'))
    return self.send({'ok':True})

@ROUTES.post('/api/subscription-check')
def post_subscription_check(self,path,d):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        results=subscriptions.run_due(c,settings()['download_dir'],
                                      force_id=str(d.get('id') or '') or None)
    diagnostics.event('subscription_checked',subscriptions=len(results),
                      queued=sum(x['queued'] for x in results))
    return self.send({'ok':True,'items':results})

@ROUTES.get('/api/series-autoload')
def get_series_autoload(self,path):
    """0.6.94: angefangene Serien, die automatisch offline geladen werden, mit Schalter und Grenzen."""
    with db() as c:return self.send(series_autoload.status(ROOT,c,settings()))

@ROUTES.post('/api/series-autoload')
def post_series_autoload(self,path,d):
    action=str(d.get('action') or '')
    if action=='settings':
        s=json.loads(_settings_payload())
        series_autoload.clean_settings(d,s)
        _save_settings(s)
        diagnostics.event('series_autoload_settings',**series_autoload.config(s))
        SERVICE.subscription_wake.set()
    else:
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            result=series_autoload.change(c,str(d.get('show') or ''),action)
        diagnostics.event('series_autoload_changed',action=action,cancelled=result['cancelled'])
        if action=='resume':SERVICE.subscription_wake.set()
    with db() as c:return self.send(series_autoload.status(ROOT,c,settings()))

@ROUTES.post('/api/metadata-priority')
def post_metadata_priority(self,path,d):
    ids=d.get('ids',[])
    if not isinstance(ids,list) or len(ids)>1000:raise ValueError('Ungültige Auswahl')
    with db() as c:count=catalog.prioritize(c,ids,d.get('show',''))
    SERVICE.metadata_wake.set();return self.send({'queued':count,'enabled':settings()['auto_metadata']})

@ROUTES.post('/api/series-plan','/api/series-download')
def post_series_plan(self,path,d):
    root=settings()['download_dir']
    with db() as c:
        if path.endswith('series-download'):
            if d.get('confirmed') is not True:raise ValueError('Serienvorschau zuerst bestätigen')
            c.execute('BEGIN IMMEDIATE')
            result=series_download.enqueue(c,d.get('show',''),root,d.get('fingerprint',''),d.get('ids'))
            diagnostics.event('series_download_queued',**result)
        else:
            result=series_download.plan(c,d.get('show',''),root)
            result['eligible']=[{'id':x['id'],'title':x['metadata'].get('episode_title') or x['metadata']['title'],'season':x['metadata']['season'],'episode':x['metadata']['episode'],'target':x['target']} for x in result['eligible']]
    return self.send(result)

@ROUTES.post('/api/save-metadata')
def post_save_metadata(self,path,d):
    global _STATUS_CACHE,_TREE_CACHE
    m=core.validate_meta(d['metadata'],require_episode=False);m['state']='user_confirmed'
    with db() as c:
        o=c.execute('SELECT work_id FROM offers WHERE id=?',(d['id'],)).fetchone()
        if not o:raise ValueError('Katalogeintrag nicht gefunden')
        SERVICE.mesh_manual(c,o[0],catalog.save_metadata(c,o[0],m) or o[0],m)
    _TREE_CACHE=(float("-inf"),[],[]);_STATUS_CACHE=(float("-inf"),_STATUS_CACHE[1])  # 0.6.25: alten Stand zeigen, im Hintergrund neu zählen
    return self.send({'ok':True})

@ROUTES.post('/api/candidates')
def post_candidates(self,path,d):
    config=settings()
    cachekey=hashlib.sha256(json.dumps(['v045',config.get('imdb_generation'),d['id'],d['metadata'],config.get('tmdb'),config.get('omdb'),config.get('tvdb'),config.get('tvdb_pin')],sort_keys=True).encode()).hexdigest()
    # A user-triggered search must bypass old provider results and negative caches.
    # The automatic worker still uses the separate 24h metadata cache.
    result=core.candidates(record(d['id']),d['metadata'],{**config,'_force_provider_refresh':True})
    if not result['warnings'] and not result.get('deferred_providers'):
        with db() as c:c.execute('INSERT OR REPLACE INTO metadata_cache VALUES(?,?,?)',(cachekey,json.dumps(result),time.time()))
    return self.send(result)

@ROUTES.post('/api/preview')
def post_preview(self,path,d):
    # 0.6.176 (Mac-Prüfung 0.6.175): die Vorschau beim Öffnen von „Prüfen & zuordnen“ (auto) meldet fehlende Angaben
    # (Serie ohne Staffel/Folge) als Hinweis statt als Fehler im Protokoll
    if d.get('auto') is True:
        try:return self.send({'path':str(core.target(settings()['download_dir'],d['metadata'],d['id']))})
        except ValueError as e:return self.send({'path':'','hint':core.safe_error(e)})
    return self.send({'path':str(core.target(settings()['download_dir'],d['metadata'],d['id']))})

def settings_defaults_v06314():
    """0.6.314 (Björn 8.12. „zu den Senderdaten, ja bitte“): „Direkte ARD-/ZDF-Sendermetadaten“ ist jetzt Standard. Das
    Einstellungsformular speicherte den Haken bisher bei jedem Speichern mit (meist aus), deshalb wird er einmal je
    Installation eingeschaltet; danach gilt wieder, was der Nutzer wählt."""
    with db() as c:
        r=c.execute('SELECT payload FROM settings WHERE id=1').fetchone()
        stored=json.loads(r[0]) if r and r[0] else {}
        if stored.get('defaults_v06314'):return False
        before=stored.get('sender_direct_lookup')
        stored['sender_direct_lookup']=True;stored['defaults_v06314']=True
        store_settings(c,stored)
    return before is not True

@ROUTES.post('/api/settings')
def post_settings(self,path,d):
    s=settings();previous=dict(s)
    if d.get('download_dir'):
        p=Path(d['download_dir']).expanduser()
        if not p.is_absolute():raise ValueError('Bitte absoluten Zielpfad angeben')
        s['download_dir']=str(p)
    for k in ('tmdb','omdb','tvdb','tvdb_pin','youtube','fanart','fanart_personal'):
        if k in d and str(d[k] or '').strip():s[k]=str(d[k]).strip()
        if d.get('clear_'+k):s[k]=''
    for k in ('auto_catalog','auto_metadata','complete_series','sender_direct_lookup','live_subtitles','fernsehserien','fs_episodes','db_episodes','sender_count'):
        if k in d:s[k]=bool(d[k])
    if 'background_profile' in d:
        # 0.6.0: planner profile (Verwaltung → System); auto = by cores and memory
        if d['background_profile'] not in planner.CHOICES:raise ValueError('Unbekanntes Profil')
        s['background_profile']=d['background_profile']
    if 'metadata_workers' in d:
        try:n=int(d['metadata_workers'])
        except (ValueError,TypeError):raise ValueError('Ungültige Workerzahl') from None
        if n not in (1,2,4,8):raise ValueError('Erlaubt sind 1, 2, 4 oder 8 Worker')
        s['metadata_workers']=n
    if 'episode_workers' in d:
        try:n=int(d['episode_workers'])
        except (ValueError,TypeError):raise ValueError('Ungültige Episoden-Workerzahl') from None
        if n not in (1,2,4):raise ValueError('Erlaubt sind 1, 2 oder 4 Episoden-Worker')
        s['episode_workers']=n
    if 'library_dirs' in d:
        paths=d['library_dirs']
        if isinstance(paths,str):paths=paths.splitlines()
        if not isinstance(paths,list) or len(paths)>8:raise ValueError('Maximal acht zusätzliche Bibliotheksordner')
        cleaned=[]
        for value in paths:
            p=Path(str(value).strip()).expanduser()
            if not str(value).strip():continue
            if not p.is_absolute() or p.resolve()==Path(p.anchor):
                raise ValueError('Bibliotheksordner müssen absolute Unterordner sein')
            cleaned.append(str(p))
        s['library_dirs']=cleaned
    if 'scan_priority' in d:
        if d['scan_priority'] not in ('balanced','movies_first','series_first'):
            raise ValueError('Unbekannte Scan-Priorität')
        s['scan_priority']=d['scan_priority']
    if 'mesh_dir' in d:
        folder=str(d['mesh_dir'] or '').strip()
        # Validates mount and marker; only an explicit request prepares a non-MeshSync folder.
        if folder:folder=str(meshjournal.check_folder(folder,create=d.get('mesh_init') is True))
        s['mesh_dir']=folder
    if 'mesh_name' in d:s['mesh_name']=str(d['mesh_name'] or '').strip()[:80]
    def write(c):
        store_settings(c,s)
        if any(s.get(k)!=previous.get(k) for k in ('tmdb','omdb','tvdb','tvdb_pin')):
            c.execute("UPDATE works SET state=CASE WHEN state='identified' THEN state ELSE 'pending' END,next_try=0 WHERE state IN ('review','retry','identified')")
    write_waiting(write,json.dumps(s))
    if any(s.get(k)!=previous.get(k) for k in ('mesh_dir','mesh_name','auto_metadata')):threading.Thread(target=SERVICE.mesh_tick,daemon=True,name='mesh_apply').start()
    return self.send({'ok':True})

@ROUTES.get('/api/mesh-setup')
def get_mesh_setup(self,path):
    s=settings()
    return self.send({'folders':meshjournal.cloud_folders(),'mesh_dir':s.get('mesh_dir',''),'name':SERVICE.mesh_display_name(s),'conflicts':SERVICE.mesh_conflicts(),'role':'follow' if s.get('mesh_role')=='follow' else 'compute','prune':s.get('mesh_prune',True) is not False})

@ROUTES.post('/api/mesh-secret')
def post_mesh_secret(self,path,d):
    """0.6.385 (Björn 11.12.2026): Verbund-Schlüssel für verschlüsselte Ereignisdateien. Auf einem Gerät erzeugen, auf den
    anderen den angezeigten Code einfügen. Der Schlüssel verlässt das Gerät nur über diese Anzeige, nie über den Verbundordner."""
    s=settings();action=d.get('action');old=meshjournal.parse_secret(s.get('mesh_secret'))
    if action=='create':
        if old and d.get('confirmed') is not True:
            raise ValueError('Neuen Schlüssel bestätigen: Alle anderen Geräte brauchen danach den neuen Code, bis dahin wird nicht verschlüsselt.')
        key=meshjournal.new_secret()
    elif action=='set':
        key=meshjournal.parse_secret(d.get('code'))
        if not key:raise ValueError('Bitte den vollständigen Verbund-Schlüssel einfügen (beginnt mit MAV1-, 64 Zeichen).')
    elif action=='show':
        if not old:raise ValueError('Auf diesem Gerät ist noch kein Verbund-Schlüssel eingetragen.')
        return self.send({'ok':True,'code':meshjournal.show_secret(old),'fingerprint':meshjournal.fingerprint(old)})
    elif action=='remove':
        if d.get('confirmed') is not True:raise ValueError('Entfernen bestätigen: Danach schreibt kein Gerät des Verbunds mehr verschlüsselt.')
        key=None
    else:raise ValueError('Unbekannte Aktion')
    if old and old!=key:s['mesh_secret_previous']=old.hex()   # schon verschlüsselte Dateien bleiben lesbar
    if key:s['mesh_secret']=key.hex()
    else:s.pop('mesh_secret',None)
    _save_settings(s)
    diagnostics.register_secrets(s.get('mesh_secret'),s.get('mesh_secret_previous'))
    diagnostics.event('mesh_secret_changed',action=action)
    threading.Thread(target=SERVICE.mesh_tick,daemon=True,name='mesh_apply').start()
    out={'ok':True,'fingerprint':meshjournal.fingerprint(key) if key else ''}
    if action=='create':out['code']=meshjournal.show_secret(key)
    return self.send(out)

@ROUTES.post('/api/mesh-genres-undo')
def post_mesh_genres_undo(self,path,d):
    """0.6.388: vom Verbund übernommene Genres zurücknehmen (Werke danach wieder ohne Genre, eigener Nachtrag beurteilt neu)."""
    if d.get('confirmed') is not True:raise ValueError('Rücknahme bestätigen')
    with db() as c:n=catalog.mesh_genres_undo(c)
    catalog.invalidate_listings();catalog.drop_genre_listings();catalog.kids_signal_invalidate()
    diagnostics.event('mesh_genres_undone',works=n)
    return self.send({'ok':True,'works':n})

@ROUTES.post('/api/mesh-conflict')
def post_mesh_conflict(self,path,d):
    dest=SERVICE.mesh_resolve(str(d.get('work') or ''),d.get('action'))
    if d.get('action')=='adopt':
        with db() as c:
            row=c.execute('SELECT meta FROM works WHERE id=?',(dest,)).fetchone()
            if row:SERVICE.mesh_manual(c,dest,dest,json.loads(row['meta']))
    return self.send({'ok':True})

@ROUTES.post('/api/mesh-direct')
def post_mesh_direct(self,path,d):
    s=settings();action=d.get('action')
    if action=='share':
        if not NETWORK:raise ValueError('Die Mac-/Desktop-App ist nur auf diesem Rechner erreichbar und kann nicht freigegeben werden. Bitte auf dem NAS „Dieses System freigeben“ wählen und den Code hier einfügen.')
        if not meshpeer.valid_key(s.get('mesh_key')):s['mesh_key']=meshpeer.new_key()
    elif action=='rotate':
        if not NETWORK:
            raise ValueError('Ein neuer Verbund-Schlüssel kann nur auf einem erreichbaren NAS-Dienst erzeugt werden.')
        if d.get('confirmed') is not True:
            raise ValueError('Schlüsselwechsel bestätigen: Alle bisher verbundenen Clients benötigen danach den neuen Verbindungscode.')
        # Rotation changes inbound access only; outbound peer codes
        # and the existing journal/counters must remain untouched.
        s['mesh_key']=meshpeer.new_key()
        diagnostics.event('mesh_key_rotated',outgoing_peers=len(meshpeer.peer_list(s)))
    elif action=='connect':
        url,key=meshpeer.parse_code(d.get('code'))
        if not key:raise ValueError('Bitte den vollständigen Verbindungscode der Gegenstelle einfügen (Adresse#Schlüssel)')
        if key==s.get('mesh_key'):raise ValueError('Das ist der Verbindungscode dieses Systems selbst. Bitte den Code eines anderen Systems einfügen.')
        info=meshpeer.Peer(url,key).hello()
        if SERVICE.mesh is not None and info.get('node')==SERVICE.mesh.node:raise ValueError('Das ist der Verbindungscode dieses Systems selbst. Bitte den Code eines anderen Systems einfügen.')
        peers=[p for p in meshpeer.peer_list(s) if p['url']!=url]+[{'url':url,'key':key}]
        s['mesh_peers']=peers;s.pop('mesh_peer',None)
    elif action=='remove':
        url=str(d.get('url') or '').rstrip('/')
        s['mesh_peers']=[p for p in meshpeer.peer_list(s) if p['url']!=url];s.pop('mesh_peer',None)
    elif action=='unshare':s['mesh_peers']=meshpeer.peer_list(s);s.pop('mesh_peer',None);s.pop('mesh_key',None)
    elif action=='off':s.pop('mesh_peer',None);s.pop('mesh_key',None);s.pop('mesh_peers',None)
    elif action=='cloud':
        # 0.6.56: one click per computer – the same subfolder of the same cloud folder on every device.
        choice=next((f for f in meshjournal.cloud_folders() if f['path']==d.get('path')),None)
        if not choice:raise ValueError('Dieser Cloud-Ordner wurde auf diesem Rechner nicht gefunden.')
        try:Path(choice['path']).mkdir(exist_ok=True)
        except PermissionError:raise ValueError('Kein Zugriff auf '+choice['label']+'. Am Mac unter Systemeinstellungen → Datenschutz & Sicherheit → Dateien und Ordner MediathekAtlas den Zugriff erlauben und erneut versuchen.')
        s['mesh_dir']=str(meshjournal.check_folder(choice['path'],create=True))
        name=str(d.get('name') or '').strip()[:80]
        if name:s['mesh_name']=name
    elif action=='folder-off':s['mesh_dir']=''
    elif action=='role':
        # 0.6.388 (Verbund Stufe 2): „rechnet mit“ oder „übernimmt nur“ (z. B. Air M1 unterwegs)
        if d.get('role') not in ('compute','follow'):raise ValueError('Unbekannte Rolle')
        s['mesh_role']=d['role']
    elif action=='prune':
        # 0.6.393 (Björn 11.12.2026): alte, vom Hauptstand abgedeckte eigene Verbund-Dateien nach 30 Tagen löschen (Standard an)
        s['mesh_prune']=bool(d.get('on'))
    else:raise ValueError('Unbekannte Aktion')
    _save_settings(s)
    diagnostics.register_secrets(s.get('mesh_key'),*[p['key'] for p in meshpeer.peer_list(s)])
    threading.Thread(target=SERVICE.mesh_tick,daemon=True,name='mesh_apply').start()
    out={'ok':True,'key':s.get('mesh_key',''),'tailscale':meshpeer.tailscale_address(),'network':NETWORK,'port':self.server.server_port}
    if action=='connect':out['peer']=str(info.get('name') or '')[:80]
    return self.send(out)

@ROUTES.post('/api/download')
def post_download(self,path,d):
    if d.get('confirmed') is not True:raise ValueError('Metadaten zuerst prüfen und bestätigen')
    m=core.validate_meta(d['metadata']);m['state']='user_confirmed';m['confirmed_at']=time.time()
    row=record(d['id'])
    choices=catalog.links(row)
    if d.get('quality','best')=='best' and choices:row['_download_url']=choices[0]['url']
    with db() as c:
        # Another instance of the Verbund loads or already shared this title: no second download.
        o=c.execute('SELECT work_id FROM offers WHERE id=?',(d['id'],)).fetchone()
        blocked=SERVICE.mesh_download_block(c,m,o and o[0])
        if blocked:raise ValueError(blocked)
        if o:SERVICE.mesh_manual(c,o[0],catalog.save_metadata(c,o[0],m) or o[0],m)
    dest=str(core.target(settings()['download_dir'],m,d['id']))
    with db() as c:duplicate=c.execute("SELECT 1 FROM jobs WHERE state IN ('queued','downloading','tagging','done') AND json_extract(payload,'$.target')=? LIMIT 1",(dest,)).fetchone()
    if duplicate:raise ValueError('Dieses Ziel ist bereits in der Warteschlange oder fertig')
    j={'id':secrets.token_hex(8),'source':row,'metadata':m,'root':settings()['download_dir'],'quality':d.get('quality','best'),'target':dest,'state':'queued','received':0,'total':0}
    if o:j['work_id']=o[0]   # 0.6.220: Werk festhalten – Angebots-IDs verschwinden mit der Filmliste (BEFUND-06219)
    put_job(j);return self.send({'ok':True})

@ROUTES.post('/api/imdb-update')
def post_imdb_update(self,path,d):
    return self.send({'queued':IMDB.request()})

@ROUTES.post('/api/cast-photos')
def post_cast_photos(self,path,d):
    # 0.5.80: photos for the cast row of a title page (TMDB only, see cast_photos.py).
    import cast_photos
    people=d.get('people',[]);context=d.get('context',{})
    if not isinstance(people,list) or not isinstance(context,dict):raise ValueError('Ungültige Besetzung')
    return self.send(cast_photos.lookup(ROOT,settings().get('tmdb',''),people[:cast_photos.MAX_PEOPLE],context,more=bool(d.get('more'))))   # 0.6.57: more = further people of the title

@ROUTES.get('/api/cast-photo',stage='signed')
def get_cast_photo(self,path):
    # 0.6.55: cast photos come from the local store (people-photos/, size budget), downloaded from TMDB once.
    # <img> elements carry the page token in the query like /api/kids-image.
    import cast_photos
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    if not secrets.compare_digest(q.get('token',[''])[0],TOKEN):return self.send({'error':'Sitzung abgelaufen'},403)
    found=cast_photos.photo(ROOT,q.get('p',[''])[0])
    if not found:return self.send({'error':'Kein Foto'},404)
    return self.send(found[0],ctype=found[1])

@ROUTES.get('/api/person')
def get_person(self,path):
    # 0.6.219 (Björn 1.12.: Personenseite nach Vorbild Infuse/Jellyfin): Lebensdaten/Titel aus dem IMDb-Archiv und dem
    # eigenen Personenindex, Biografie/Foto von TMDB. Identität nur über die IMDb-Kennung (people.py).
    import people
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    return self.send(people.person(ROOT,db,q.get('nm',[''])[0].strip(),' '.join(q.get('name',[''])[0].split())[:120],settings().get('tmdb',''),
                                    tconst=q.get('tt',[''])[0].strip()))

def download_nfo_roots(s=None):
    # 0.6.220 (BEFUND-06219 D1): geschrieben wird nur im aktuellen Download- und Zwischenspeicher-Ordner, nie in Archiven
    s=s or settings()
    # 0.6.221 (BEFUND-06220 D5): auch die Archivordner von „Lokale Medien“ (lokal.dirs) sind tabu
    try:local_dirs=lokal.dirs(ROOT)
    except Exception:local_dirs=[]
    return [x for x in (s.get('download_dir',''),s.get('cache_dir') or '') if x],[x for x in list(s.get('library_dirs') or [])+local_dirs if x]

@ROUTES.post('/api/download-nfo')
def post_download_nfo(self,path,d):
    # 0.6.219: „NFO prüfen“ in der Downloadliste; apply=false zeigt nur, was geschähe
    import download_nfo
    s=settings()
    allowed,excluded=download_nfo_roots(s)
    with db() as c:result=download_nfo.check(c,allowed,exclude=excluded,apply=d.get('apply') is True)
    # 0.6.220 (BEFUND-06219 D2): nur echtes Schreiben protokollieren, die Vorschau nicht
    if result['applied'] and (result['created'] or result['updated']):diagnostics.event('download_nfo_checked',**{k:v for k,v in result.items() if k not in ('samples','at')},manual=True)
    return self.send(result)

@ROUTES.get('/api/work-item')
def get_work_item(self,path):
    # 0.6.219: ein Katalogfilm als Kachel-Eintrag (Personenseite öffnet daraus die Filmseite)
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    with db() as c:
        entry=catalog.item(c,c.execute('SELECT * FROM works WHERE id=?',(q.get('id',[''])[0],)).fetchone())
    if not entry:return self.send({'error':'Titel nicht mehr im Katalog'},404)
    return self.send({'item':entry})

@ROUTES.post('/api/artwork-priority')
def post_artwork_priority(self,path,d):
    ids=d.get('ids',[])
    if not isinstance(ids,list) or any(not isinstance(i,str) for i in ids):raise ValueError('Ungültige Auswahl')
    with db() as c:
        for wid in ids[:48]:c.execute('INSERT OR IGNORE INTO artwork_checks SELECT id,? FROM works WHERE id=?',(-time.time(),wid))
    return self.send({'ok':True})

@ROUTES.post('/api/open-download')
def post_open_download(self,path,d):
    if NETWORK:raise ValueError('Die Datei liegt auf dem NAS. Bitte über File Station bzw. die Netzwerkfreigabe öffnen.')
    with db() as c:row=c.execute("SELECT payload FROM jobs WHERE id=? AND state='done'",(d['id'],)).fetchone()
    if not row:raise ValueError('Nur abgeschlossene Downloads können geöffnet werden')
    job=json.loads(row[0]);target=Path(job.get('path') or job['target']).resolve()
    if not target.is_file():raise ValueError('Datei wurde verschoben oder ist nicht verfügbar')
    if sys.platform=='darwin':subprocess.Popen(['/usr/bin/open',str(target)])
    elif os.name=='nt':os.startfile(str(target))
    else:subprocess.Popen(['xdg-open',str(target)])
    return self.send({'ok':True})

@ROUTES.post('/api/cancel')
def post_cancel(self,path,d):
    with db() as c:c.execute("UPDATE jobs SET state='cancelled' WHERE id=? AND state IN ('queued','downloading','tagging')",(d['id'],))
    return self.send({'ok':True})

@ROUTES.post('/api/task-action')
def post_task_action(self,path,d):
    return self.send(task_action(str(d.get('task',''))[:40],str(d.get('action',''))[:20],d.get('value')))

# 0.6.5: the player reports the audio and subtitle tracks hls.js found in the provider's playlist.
@ROUTES.post('/api/language-observe')
def post_languages_observe(self,path,d):
    ref={k:str(d.get(k) or '')[:languages.MAX_ID] for k in languages.REF_SOURCE}
    key=languages.ref_key(ref)
    if not key:return self.send({'ok':False})
    found=languages.tracks_from_player(d.get('audio') if isinstance(d.get('audio'),list) else [],d.get('subtitles') if isinstance(d.get('subtitles'),list) else [])
    return self.send({'ok':languages.remember(ROOT,key[0],key[1],found,'stream') if found else False,'found':found})

# 0.6.6: audio tracks and subtitles the player can offer for a source played through ffmpeg or as a file
def _track_source(q):
    ref={k:q.get(k,[''])[0] for k in ('offer','job','netzkino','pluto','justwatch','rakuten','joyn','toggo','crunchyroll','samsung','plex','servustv','rtlplus','redbulltv','dmax','filmfriend','dailyme','sender','lokal')}
    if q.get('direct',[''])[0]=='1':ref['youtube']=q.get('youtube',[''])[0]   # own player only; the embedded player has its own subtitles
    with db() as c:return ref,streaming.resolve(c,root=ROOT,quality=_play_quality(q),**ref)

@ROUTES.get('/api/play-tracks')
def get_play_tracks(self,path):
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    try:ref,source=_track_source(q)
    except ValueError as e:return self.send({'error':str(e)},404)
    found=tracks.list_tracks(source)
    try:
        key=languages.ref_key(ref)
        seen=tracks.observed(source)
        if key and seen:languages.remember(ROOT,key[0],key[1],seen,'stream')
    except Exception:pass
    diagnostics.event('player_tracks',provider=source.get('provider','mediathek'),origin='local' if source.get('kind')=='file' else 'online',
                      audio=len(found['audio']),subtitles=len(found['subtitles']))
    return self.send(found)

@ROUTES.get('/api/subtitle')
def get_subtitle(self,path):
    # Loaded by web/player.js (fetch with the page token) and shown as cues of a text track.
    q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
    try:
        _,source=_track_source(q)
        offset=max(0.0,min(float(q.get('t',['0'])[0] or 0),86400.0))
        text=tracks.subtitle_vtt(source,q.get('track',[''])[0],offset)
    except ValueError as e:return self.send({'error':str(e)},404)
    except Exception as e:return self.send({'error':core.safe_error(e)},502)
    return self.send(text.encode('utf-8'),ctype='text/vtt; charset=utf-8')

@ROUTES.get('/api/language-filters')
def get_languages_filters(self,path):
    return self.send({'filters':[{'value':v,'label':l} for v,l in languages.FILTERS],'counts':languages.counts(ROOT)})

@ROUTES.post('/api/playback-stats')
def post_playback_stats(self,path,d):
    # 0.5.63: what the player saw (waiting pauses, chosen level) for the diagnosis; numbers only.
    def num(key,top):
        try:return max(0,min(round(float(d.get(key) or 0),1),top))
        except (TypeError,ValueError):return 0
    if _PLAYBACK_STATS[0]<200:
        _PLAYBACK_STATS[0]+=1
        diagnostics.event('playback_stats',mode=str(d.get('mode',''))[:10],provider=str(d.get('provider',''))[:20],live=bool(d.get('live')),
                          wish=str(d.get('wish',''))[:6],quality_level=str(d.get('level',''))[:6],native=bool(d.get('native')),fallback=str(d.get('fallback',''))[:60],switches=int(num('switches',9999)),
                          watched_seconds=num('watched',86400),first_picture_seconds=num('first',600),stalls=int(num('stalls',9999)),
                          stall_seconds=num('stall_seconds',86400),reduced=int(num('reduced',20)),
                          frames=int(num('frames',10**7)),dropped_frames=int(num('dropped',10**7)),gates=int(num('gates',9999)),agent=str(self.headers.get('User-Agent',''))[:160])
    return self.send({'ok':True})

@ROUTES.post('/api/client-error')
def post_client_error(self,path,d):
    # 0.5.57: script errors of the web interface reach the diagnosis (at most 40 per run).
    if _CLIENT_ERRORS[0]<40:
        _CLIENT_ERRORS[0]+=1
        diagnostics.event('client_error',message=str(d.get('message',''))[:300],source=str(d.get('source',''))[:120],
                          line=str(d.get('line',''))[:12],view=str(d.get('view',''))[:30],agent=str(self.headers.get('User-Agent',''))[:160])
    return self.send({'ok':True})

@ROUTES.post('/api/display')
def post_display(self,path,d):
    value=ui_prefs.save(ROOT,d.get('display'));unified_index.invalidate();diagnostics.event('display_settings_changed')
    return self.send({'display':value})

@ROUTES.post('/api/job-control')
def post_job_control(self,path,d):
    with db() as c:job=job_queue.control(c,str(d.get('id',''))[:128],str(d.get('action',''))[:20])
    diagnostics.event('download_queue_control',action=str(d.get('action',''))[:20])
    return self.send({'ok':True,'priority':job.get('priority',0),'hold':bool(job.get('hold'))})

@ROUTES.post('/api/retry')
def post_retry(self,path,d):
    # 0.5.43: same job again (one card), earlier failed twins disappear.
    # 0.6.317: von Hand wiederholt (im Protokoll von den automatischen Wegen unterscheidbar); Mediathek-Aufträge bekommen
    # dabei die heutigen Dateiadressen des Angebots. 0.6.319: beides in einer Transaktion, ehrlicher Hinweis bei gleicher Adresse
    with db() as c:job,fresh,hint=job_queue.retry_fresh(c,str(d.get('id','')),lambda offer_id:catalog.source(c,offer_id),catalog.links)
    diagnostics.event('download_retry_manual',job_id=job['id'],origin=job.get('origin') or '',fresh_address=fresh,same_address_refused=bool(hint))
    return self.send({'ok':True,'fresh_address':fresh,'hint':hint})

@ROUTES.post('/api/watch-progress')
def post_watch_progress(self,path,d):
    key=d.get('key')
    if d.get('kids_profile') not in (None,''):
        # 0.6.170: Kinderecke mit Profil – eigener Stand je Kind (kids_profiles.key)
        import kids_profiles
        with db() as c:profile=kids_profiles.get(c,d.get('kids_profile'))
        if profile is None:return self.send({'error':'Unbekanntes Kinderprofil'},400)
        key=kids_profiles.key(profile,key)
    result=watch_state.progress(ROOT,key,d.get('pos'),d.get('duration'),d.get('done') is True,d.get('info'))
    # 0.6.94: zu Ende gesehen → angefangene Serie gleich prüfen (series_autoload, sonst spätestens nach einer Minute)
    if result.get('done'):SERVICE.subscription_wake.set()
    return self.send(result)

@ROUTES.post('/api/watch-mark')
def post_watch_mark(self,path,d):
    result=watch_state.mark(ROOT,d.get('key'),d.get('favorite') if isinstance(d.get('favorite'),bool) else None,
                            d.get('pinned') if isinstance(d.get('pinned'),bool) else None,d.get('info'))
    diagnostics.event('watch_mark',favorite=result['favorite'],pinned=result['pinned'])
    return self.send(result)

@ROUTES.post('/api/watch-forget')
def post_watch_forget(self,path,d):
    key=d.get('key');result=watch_state.forget(ROOT,key)
    # 0.6.202: ein lokaler Film mit mehreren Fassungen ist ein Eintrag – „Entfernen“ nimmt alle Fassungen aus Weiterschauen
    if isinstance(key,str) and key.startswith('lokal:'):
        groups=lokal.version_groups(ROOT);tile=groups.get(key[6:],key[6:])
        for fid in [f for f,t in groups.items() if t==tile]+[tile]:
            if 'lokal:'+fid!=key:watch_state.forget(ROOT,'lokal:'+fid)
    return self.send(result)

@ROUTES.post('/api/storage-settings')
def post_storage_settings(self,path,d):
    values=storage_policy.save(ROOT,d)
    diagnostics.event('storage_settings',budget_gb=values['budget_gb'],protect_days=values['protect_days'])
    with db() as c:return self.send(storage_policy.overview(c,ROOT,settings()['download_dir'],watch_state.states(ROOT)))

@ROUTES.post('/api/archive-receipts-create')
def post_archive_receipts_create(self,path,d):
    # 0.5.95: receipts for Archive.org downloads from before this version (stored file only; the loaded bytes are gone).
    with db() as c:jobs_missing=archive_receipts.missing(c,ROOT)
    if not jobs_missing:raise ValueError('Alle Archive.org-Downloads haben bereits einen Nachweis')
    def create(step):
        made=0
        for job in jobs_missing:
            if STOP.is_set():break
            made+=1 if archive_receipt(job) else 0;step()
        return {'state':'ok','message':'%d von %d Nachweisen erstellt.'%(made,len(jobs_missing))}
    receipt_task('Nachweise erstellen',len(jobs_missing),create)
    return self.send(receipts_overview())

@ROUTES.post('/api/archive-receipt-check')
def post_archive_receipt_check(self,path,d):
    identifier,name=str(d.get('identifier') or ''),str(d.get('file') or '')
    def check(step):
        result=archive_receipts.recheck(ROOT,identifier,name,cancelled=STOP.is_set)
        if result['state']=='missing':SERVICE.mesh_receipts()
        diagnostics.event('archive_receipt_checked',state=result['state']);step()
        return result
    receipt_task('Datei erneut prüfen',1,check)
    return self.send(receipts_overview())

@ROUTES.post('/api/archive-receipt-fetch')
def post_archive_receipt_fetch(self,path,d):
    # 0.5.95: load the file another system vouches for from Archive.org here as well (a second copy). Only known receipts.
    identifier,name=str(d.get('identifier') or ''),str(d.get('file') or '')
    proof=archive_receipts.remote(ROOT,identifier,name)
    if not proof:raise ValueError('Für diese Datei liegt kein gültiger Nachweis eines anderen Systems vor')
    row=portal_sources.entry('internet_archive',identifier,proof['title'] or identifier,'https://archive.org/details/'+urllib.parse.quote(identifier,safe=''),evidence='verbund_receipt')
    with db() as c:
        c.execute('INSERT OR IGNORE INTO portal_items(id,source,external_id,title,title_key,year,page_url,metadata,discovered,updated) VALUES (?,?,?,?,?,?,?,?,?,?)',
                  (row['id'],row['source'],row['external_id'],row['title'],portal_sources.title_key(row['title']),None,row['page_url'],json.dumps(row,ensure_ascii=False),time.time(),time.time()))
        saved=portal_sources.archive_saved_detail(c,row['id']).get('detail')
    if not saved or not any(v.get('filename')==name for v in saved.get('video_variants') or []):
        try:detail=portal_sources.fetch_archive_detail(identifier)
        except OSError as e:raise ValueError('Archive.org ist gerade nicht erreichbar; der Dateibestand des Uploads konnte nicht gelesen werden ('+core.safe_error(e)+'). Bitte später erneut versuchen.') from None
        with db() as c:portal_sources.save_archive_detail(c,row['id'],detail)
    with db() as c:result=archive_downloads.enqueue(c,settings()['download_dir'],row['id'],name)
    diagnostics.event('archive_receipt_fetch_queued',created=result.get('created'))
    return self.send({**result,'receipts':receipts_overview()})

@ROUTES.post('/api/encoder-add')
def post_encoder_add(self,path,d):
    # 0.5.94: convert one finished download to a smaller picture (encoder.py). Replacing the original needs the confirmation.
    replace=d.get('replace') is True
    if replace and d.get('confirm') is not True:raise ValueError('Original ersetzen nur nach Bestätigung')
    with db() as c:row=c.execute("SELECT payload FROM jobs WHERE id=? AND state='done'",(str(d.get('id','')),)).fetchone()
    if not row:raise ValueError('Nur fertige Downloads können umgewandelt werden')
    result=encoder.add(ROOT,json.loads(row[0]),str(d.get('profile','')),encoder_tools(),speed=str(d.get('speed') or 'fast'),replace=replace)
    diagnostics.event('encoder_queued',profile=str(d.get('profile','')),replace=replace,source_height=result['source_height'])
    return self.send({**result,'encoder':encoder.listing(ROOT,encoder_tools())})

@ROUTES.post('/api/encoder-cancel')
def post_encoder_cancel(self,path,d):
    encoder.cancel(ROOT,d.get('id'));return self.send(encoder.listing(ROOT,encoder_tools()))

@ROUTES.post('/api/encoder-clear')
def post_encoder_clear(self,path,d):
    encoder.clear(ROOT);return self.send(encoder.listing(ROOT,encoder_tools()))

@ROUTES.post('/api/storage-delete')
def post_storage_delete(self,path,d):
    # One file per request, only after the user's confirmation in the page; pinned titles are refused.
    if d.get('confirm') is not True:raise ValueError('Löschen nur nach Bestätigung')
    with db() as c:
        gone=c.execute("SELECT payload FROM jobs WHERE id=? AND state='done'",(str(d.get('id','')),)).fetchone()
        result=storage_policy.delete(c,str(d.get('id','')),watch_state.states(ROOT),netzkino_downloads.remove_files)
    # 0.5.95: this system no longer vouches for the deleted file; the Verbund learns it at once.
    if gone and archive_receipts.withdraw_job(ROOT,json.loads(gone[0])):SERVICE.mesh_receipts()
    catalog.invalidate_listings(drop=True);unified_index.invalidate()
    diagnostics.event('storage_delete',freed_mb=round(result['freed_bytes']/1048576),files=result['removed_files'])
    with db() as c:return self.send({**result,'storage':storage_policy.overview(c,ROOT,settings()['download_dir'],watch_state.states(ROOT))})

@ROUTES.post('/api/job-remove')
def post_job_remove(self,path,d):
    with db() as c:job_queue.remove(c,str(d.get('id','')))
    return self.send({'ok':True})

# 0.5.73: the page's own scripts, also reachable as /code/<name> (see web/app.js)
STREAM_RANGE_SPAN=1<<40   # Länge des umgewandelten Stroms ist vorab unbekannt (206 nach einer Byte-Anfrage, s. stream)
SCRIPTS=('/app.js','/direct_start.js','/player.js','/pluto.js','/portal_categories.js','/portal_panel.js','/admin.js','/display.js','/justwatch.js','/rakuten.js','/joyn.js','/toggo.js','/plex.js','/servustv.js','/redbulltv.js','/dmax.js','/filmfriend.js','/dailyme.js','/rtlplus.js','/youtube.js','/youtube_abos.js','/youtube_discover.js','/kids_parents.js','/abo_shelf.js','/netzkino.js','/video_audit.js','/netzkino_detail.js','/netzkino_downloads.js','/unified_catalog.js','/portal_title.js','/offline_button.js','/live_tv.js','/backups.js','/series_autoload.js','/lokal_archive.js','/rating_icons.js','/titleview.js','/watchlist.js','/storage.js','/storage_locations.js','/folder_picker.js','/system.js','/crunchyroll.js','/watch_mode.js')

class Server(ThreadingHTTPServer):
    # 0.5.73: the page opens some twenty connections at once (one per script, HTTP/1.0). With the default
    # backlog of 5 the system refuses the surplus while the server is busy, and single scripts such as
    # player.js never arrive (Björn, 12.11.2026: "Skript nicht ladbar (player.js)").
    request_queue_size=128
    daemon_threads=True
    def server_bind(self):
        # HTTPServer resolves socket.getfqdn() here; reverse DNS can stall startup for ~30 s on macOS.
        socketserver.TCPServer.server_bind(self)
        self.server_name,self.server_port=self.server_address[:2]

if __name__=='__main__':
    try:server=Server((LISTEN,PORT),Handler)
    except OSError:
        if not RESTART_PORT:raise
        # Port nach dem Neustart belegt: freien Port nehmen und die Seite neu öffnen.
        RESTART_PORT=0;server=Server((LISTEN,0),Handler)
        sys.argv=[a for a in sys.argv if a!='--no-browser']
    try:
        trust=netcheck.ensure_trust_store()
        if trust.get('source')!='system':diagnostics.event('tls_trust_store_fallback',source=trust.get('source'),ca_certs=trust.get('ca_certs'))
    except Exception as e:diagnostics.error('tls_trust_store_check_failed',e)
    threading.Thread(target=SERVICE.supervise,args=(worker,),daemon=True,name='download_worker').start()
    try:
        if settings_defaults_v06314():diagnostics.event('settings_default_changed',key='sender_direct_lookup',value=True,version='0.6.314')
    except Exception as e:diagnostics.error('settings_defaults_v06314_failed',e)
    try:
        with db() as c:removed=job_queue.dedupe(c)
        if removed:diagnostics.event('download_queue_deduplicated',count=removed)
    except Exception as e:diagnostics.error('download_queue_dedupe_failed',e)
    try:
        # 0.6.13: YouTube jobs stopped by the bot check (before automatic retries existed) or by a restart start again later.
        # 0.6.36: with a JavaScript runtime for yt-dlp, "This video is not available" (kids' videos) is retried once.
        js_ready=bool(youtube_downloads.enabled(ROOT) and youtube_downloads.js_args(ROOT))
        with db() as c:moved=youtube_abos.requeue_on_start(c,js_ready=js_ready)
        if moved:diagnostics.event('youtube_jobs_requeued',count=moved,js_runtime=js_ready)
    except Exception as e:diagnostics.error('youtube_requeue_failed',e)
    try:
        with db() as c:moved=netzkino_downloads.migrate_legacy(ROOT,c,settings()['download_dir'])
        if moved:diagnostics.event('netzkino_licensed_jobs_migrated',count=moved)
    except Exception as e:diagnostics.error('netzkino_legacy_migration_failed',e)
    # 30-day offline period: expired Netzkino copies are removed hourly (all platforms).
    threading.Thread(target=netzkino_downloads.loop,args=(db,STOP),daemon=True,name='netzkino_offline_expiry').start()
    if not os.environ.get('MEDIATHEKATLAS_DISABLE_BACKGROUND'):
        # Reference check and daily catalogue run of every film platform (0.5.84: platform_registry).
        # 0.6.0: one planner (planner.py) instead of two threads per platform; Samsung TV Plus and
        # the Archive.org recognition join it (formerly samsung_tvplus.loop, archive_recognition.loop).
        PLANNER[0]=platform_registry.start_background(platform_context(),STOP,
            extra_catalog=[planner.CatalogJob('samsung',samsung_tvplus),planner.CatalogJob('youtube_abos',youtube_abos),planner.CatalogJob('epg',epg),planner.CatalogJob('lokal',lokal)],
            extra_enrichment=[planner.EnrichJob('archive',archive_recognition.background_pending(db),archive_recognition.enrich),
                              planner.EnrichJob('lokal',lokal_enrichment.pending,lokal_enrichment.enrich,gap=2.0),   # 0.6.151
                              planner.EnrichJob('archive_probe',*archive_probe_queue.background(db,archive_recognition.sorted_out_ids),gap=10.0)])   # L4
    if not os.environ.get('MEDIATHEKATLAS_DISABLE_BACKGROUND'):
        portal_control.Scheduler(db,STOP).start()
        # 0.6.35: Die Erkennung (viele Schreibzugriffe) startet erst, wenn der einmalige Index steht.
        def start_service():
            catalog.build_deferred_indexes(db,diagnostics.event,diagnostics.error)
            if not STOP.is_set():SERVICE.start()
        threading.Thread(target=start_service,daemon=True,name='catalog_index_build').start()
        def prewarm_listing():
            # 0.5.55: the first dashboard page must not wait for the grouping of the whole catalogue.
            # 0.6.81 (Nachtdiagnose 21.11.2026: /api/catalog 20,9 s kurz nach dem Start): auch die Startansicht der
            # Werkliste (Serien, „Noch nicht geladen“) und danach die Kinderecke werden vorab gebaut.
            for kind,downloaded in (('movie','all'),('series','all'),('series','hide'),('movie','hide')):
                if STOP.is_set():return
                try:
                    started=time.monotonic()
                    with db() as c:catalog.listing(c,kind=kind,downloaded=downloaded)
                    diagnostics.event('catalog_listing_prewarmed',kind=kind,downloaded=downloaded,seconds=round(time.monotonic()-started,2))
                except Exception as e:diagnostics.error('catalog_listing_prewarm_failed',e)
            # 0.6.124 (Diagnose Air 0.6.120, N-H): the Kinderecke after the start heals and the first Jahrgänge/
            # Schreibweisen pass, which would discard an earlier build (first call 19,4 s).
            settled=SERVICE.startup_settled(stop=STOP)
            if STOP.is_set():return
            try:
                started=time.monotonic();_kids_shelf()
                diagnostics.event('kids_shelf_prewarmed',seconds=round(time.monotonic()-started,2),after_heals=settled)
            except Exception as e:diagnostics.error('kids_shelf_prewarm_failed',e)
            # 0.6.146: Bilder für Kinderecke-Reihen ohne Bild von der ARD-/ZDF-Mediathek, danach stündlich
            while not STOP.is_set():
                try:kids_catalog.fetch_missing_pictures(ROOT,db)
                except Exception as e:diagnostics.error('kids_pictures_failed',e)
                # 0.6.152: Sender pausiert/Stundenlimit erreicht → nach 10 min erneut statt erst nach einer Stunde
                if STOP.wait(600 if kids_catalog.LAST_FETCH.get('stopped') else 3600):return
        threading.Thread(target=prewarm_listing,daemon=True,name='catalog_listing_prewarm').start()
        # 0.6.215 (BEFUND-06214 A3): eigene Netzfreigaben gleich beim Start und danach alle 10 min wieder verbinden (Ruhezustand,
        # Netzwechsel) – nicht erst vor dem nächsten Einlesen (bis zu 6 h offline)
        def netshares_keepalive():
            if STOP.wait(5):return
            while True:
                try:
                    if netshares.load(ROOT):netshares.ensure(ROOT)
                except Exception as e:diagnostics.error('netshare_keepalive_failed',e)
                if STOP.wait(netshares.KEEPALIVE_SECONDS):return
        threading.Thread(target=netshares_keepalive,daemon=True,name='netshares_keepalive').start()
        # 0.6.268: geteilte Anbieterantworten vor 0.6.268 (mit Laufzeitbewertung des ersten Angebots) einmal zählen und entfernen
        def reference_share_heal():
            if STOP.wait(20):return
            marker=ROOT/'reference_share_v2.done'
            if marker.exists():return
            try:
                import reference_share
                counts=reference_share.audit(ROOT,drop=True)
                diagnostics.event('reference_share_healed',**counts)
                marker.write_text(json.dumps(counts),encoding='utf-8')
            except Exception as e:diagnostics.error('reference_share_heal_failed',e)
        threading.Thread(target=reference_share_heal,daemon=True,name='reference_share_heal').start()
        # 0.6.99: Altersfreigaben (FSK) erkannter Werke aus Wikidata für die Kinderecke
        # 0.6.184: auch die IMDb-Nummern lokaler Filme/Serien (Björn: „Die Unglaublichen … keine FSK“)
        def lokal_ages(ages):
            # 0.6.188 (Mac-Prüfung 0.6.187: Abruf wartete 32 s nach der Wikidata-Runde): kein invalidate – der Stempel der
            # Kinderecke sieht neu aufgenommene lokale Titel und übernimmt sie gebündelt
            return lokal_enrichment.store_wiki_ages(ROOT,ages)
        kids_rules.EXTRA_SOURCES[:]=[(lambda all_refs=False:lokal_enrichment.wiki_refs(ROOT,all_refs=all_refs),lokal_ages)]
        threading.Thread(target=kids_rules.loop,args=(db,STOP,VERSION,diagnostics.event,diagnostics.error),
                         kwargs={'ready':lambda:getattr(SERVICE,'heals_done',None) is None or SERVICE.heals_done.is_set()},daemon=True,name='kids_ages').start()
        threading.Thread(target=IMDB.loop,daemon=True,name='imdb_archive').start()
        # 0.6.219: Personenindex (Mitwirkende der Katalogtitel) für die Personenseite, inkrementell im Hintergrund
        import people
        threading.Thread(target=people.index_loop,args=(ROOT,db,STOP),daemon=True,name='people_index').start()
        # 0.6.249 (Björn 1.12. 19:37): Ton-/Untertitelspuren des lokalen Archivs lesen, fehlende Spurangaben in vorhandene NFO
        import lokal_tracks
        threading.Thread(target=lokal_tracks.loop,args=(ROOT,STOP,diagnostics.event,diagnostics.error),
                         kwargs={'ready':lambda:getattr(SERVICE,'heals_done',None) is None or SERVICE.heals_done.is_set()},daemon=True,name='lokal_tracks').start()
        # 0.6.219: NFO fertiger Film-Downloads anlegen bzw. um die heutige Erkennung ergänzen (download_nfo.py), täglich
        import download_nfo
        threading.Thread(target=download_nfo.loop,args=(db,STOP,download_nfo_roots,diagnostics.event,diagnostics.error),
                         kwargs={'ready':lambda:getattr(SERVICE,'heals_done',None) is None or SERVICE.heals_done.is_set()},daemon=True,name='download_nfo').start()
        # Weekly verified catalog.db snapshot, 4 automatic ones kept (0.5.56).
        threading.Thread(target=db_backup.loop,args=(ROOT,STOP,diagnostics.event,diagnostics.error),daemon=True,name='db_backup').start()
        threading.Thread(target=ENCODER.loop,args=(STOP,),daemon=True,name='encoder').start()
    def storage_lost(text):
        # 0.6.25: Datenordner im Betrieb verschwunden (Björn, 19.11.2026) → sauber anhalten, Startskript zeigt Hinweis.
        print(text,flush=True);LOST_EXIT[0]=storage_locations.UNAVAILABLE_EXIT;_stopping();STOP.set()
        threading.Thread(target=server.shutdown,daemon=True).start()
    threading.Thread(target=storage_locations.watch_root,args=(HOME,ROOT,STOP,storage_lost),daemon=True,name='storage_watch').start()
    if os.environ.get('MEDIATHEKATLAS_DISABLE_BACKGROUND'):
        # Ohne Hintergrunddienste (Klicktests) den Index trotzdem nach dem Start anlegen.
        threading.Thread(target=catalog.build_deferred_indexes,args=(db,diagnostics.event,diagnostics.error),daemon=True,name='catalog_index_build').start()
    _boot('Webserver bereit')
    if not NETWORK:
        def provide_extension():
            # 0.6.38: entpackte Chrome-Erweiterung mit der aktuellen Version bereitlegen; eine geladene Erweiterung
            # lädt sich danach auf der MediathekAtlas-Seite selbst neu (Update ohne Handarbeit).
            try:
                info=__import__('browser_extension').provide(VERSION,HOME)
                if info['changed']:diagnostics.event('browser_extension_provided',version=info['version'],changed=len(info['changed']))
            except Exception as e:diagnostics.error('browser_extension_provide_failed',e)
        threading.Thread(target=provide_extension,daemon=True,name='browser_extension_provide').start()
    url=f'http://127.0.0.1:{server.server_port}';print(url,flush=True)
    if NETWORK:
        print(f'Netzwerkmodus: {LISTEN}:{server.server_port}, Anmeldung erforderlich',flush=True)
        if not ACCESS.configured():print('Einrichtungscode liegt in: '+', '.join(ACCESS.ensure_setup_code()),flush=True)
    INSTANCE.publish(url,VERSION)
    if '--no-browser' not in __import__('sys').argv:webbrowser.open(url)
    def terminate(*_):raise KeyboardInterrupt
    # NAS service scripts stop with SIGTERM; close the server and lock cleanly.
    signal.signal(signal.SIGTERM,terminate)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        _stopping(60 if RESTART.is_set() else None)
        STOP.set();server.server_close()
        if not RESTART.is_set():
            # 0.6.46: laufende Wiedergabe-Umwandlungen beenden, Sperre freigeben, dann endgültig hinaus. Die
            # Aufräumrunde des Interpreters kann an Hintergrund-Threads hängen bleiben; dann blieb die Sperre
            # belegt und der nächste Start meldete „läuft bereits“.
            try:
                for proc in list(streaming._RUNNING.values()):
                    if proc.poll() is None:proc.kill()
            except Exception:pass
            _failed=sys.exc_info()[0] not in (None,KeyboardInterrupt,SystemExit)
            if _failed:__import__('traceback').print_exc()
            print('MediathekAtlas beendet.',flush=True)
            INSTANCE.close()
            __import__('instance').leave(LOST_EXIT[0] or (1 if _failed else 0))
        INSTANCE.close()
        if RESTART.is_set():
            # 0.6.20: Neustart im selben Prozess (gleiche PID für NAS-Dienstskripte); schließt einen System-Umzug ab.
            os.environ['MEDIATHEKATLAS_RESTART_PORT']=str(server.server_port)
            print('Neustart für den Speicherort-Umzug …',flush=True)
            argv=[a for a in sys.argv if a!='--no-browser']
            os.execv(sys.executable,[sys.executable]+argv+['--no-browser'])
    if LOST_EXIT[0]:raise SystemExit(LOST_EXIT[0])
