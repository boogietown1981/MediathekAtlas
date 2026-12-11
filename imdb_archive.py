"""Personal IMDb dataset snapshot: bounded imports and atomic publication."""
import title_norm
import csv,gzip,json,os,re,shutil,sqlite3,threading,time,urllib.error
from pathlib import Path
import core,diagnostics
WEEK=7*86400
BASE='https://datasets.imdbws.com/'
HEADERS={
 'basics':['tconst','titleType','primaryTitle','originalTitle','isAdult','startYear','endYear','runtimeMinutes','genres'],
 'ratings':['tconst','averageRating','numVotes'],
 'episode':['tconst','parentTconst','seasonNumber','episodeNumber'],
 'akas':['titleId','ordering','title','region','language','types','attributes','isOriginalTitle'],
 'crew':['tconst','directors','writers'],
 'principals':['tconst','ordering','nconst','category','job','characters'],
 'people':['nconst','primaryName','birthYear','deathYear','primaryProfession','knownForTitles']}
FILES={k:('name.basics' if k=='people' else 'title.'+k)+'.tsv.gz' for k in HEADERS}
VERSION=2
DATASET_LABELS={
 'basics':'Titel, Laufzeit und Genres',
 'ratings':'Bewertungen und Stimmen',
 'episode':'Serienepisoden und Staffelnummern',
 'akas':'Internationale Alternativtitel',
 'crew':'Regie und Drehbuch',
 'principals':'Hauptbesetzung und Mitwirkende',
 'people':'Personennamen und Berufe'
}
DATASET_TABLES={
 'basics':'title_basics','ratings':'title_ratings','episode':'title_episode',
 'akas':'title_akas','crew':'title_crew','principals':'title_principals','people':'name_basics'
}
ACTIVE=None

def read_snapshot_details(c):
    """Persistent source manifest; old archives stay readable with unknown row counts."""
    names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    has_details=any(r[1]=='details' for r in c.execute("PRAGMA table_info(snapshot)"))
    saved={}
    if has_details:
        row=c.execute('SELECT details FROM snapshot LIMIT 1').fetchone()
        try:saved=json.loads(row[0]) if row and row[0] else {}
        except (ValueError,TypeError):saved={}
    datasets=saved.get('datasets') if isinstance(saved,dict) else None
    if not isinstance(datasets,dict):datasets={}
    out=[]
    for name,label in DATASET_LABELS.items():
        values=datasets.get(name) or {}
        if not isinstance(values,dict):values={}
        rows=values.get('rows')
        fetched=values.get('retrieved_at')
        out.append({'key':name,'label':label,'file':FILES[name],
                    'available':DATASET_TABLES[name] in names,
                    'rows':rows if isinstance(rows,int) and rows>=0 else None,
                    'retrieved_at':fetched if isinstance(fetched,(float,int)) and fetched>0 else None})
    return out


def norm(s):
    return title_norm.strict(s or '')   # 0.6.273: title_norm (Schlüssel im Archiv-Index unverändert)
def number(s):return None if s in (None,'\\N','') else int(s)

# 0.6.246 (probe_06245_erkennung: DW-Beiträge „Deutschland“, 7–17 min, als IMDb tt4445154 „Deutschland 83“, Folgen 42 min,
# erkannt – der Name kam nur über einen Kurznamen im Archiv): ein Sendername, der nur der Anfang des IMDb-Titels ist (weder
# Haupt- noch Originaltitel), zählt nur, wenn die Laufzeit zur IMDb-Folgenlaufzeit passt. Beides zusammen ist das sichere
# Merkmal; ein gleichnamiger Titel oder eine passende Laufzeit allein ändern nichts.
SHORT_NAME_LOW=.5
SHORT_NAME_HIGH=2.5
def short_name_contradiction(name,basics,duration):
    """True, wenn name nur ein Kurzname des IMDb-Titels basics (primaryTitle/originalTitle/runtimeMinutes) ist und die Dauer
    des Angebots nicht zur Folgenlaufzeit passt (< SHORT_NAME_LOW oder > SHORT_NAME_HIGH mal)."""
    try:
        minutes=int(basics['runtimeMinutes'] or 0);duration=float(duration or 0)
    except (TypeError,ValueError,KeyError,IndexError):return False
    if not (1<=minutes<=240 and duration>0):return False
    q=norm(name)
    titles={norm(basics['primaryTitle']),norm(basics['originalTitle'])}-{''}
    if not q or q in titles:return False
    # 0.6.247 (BEFUND-06246: „Terra X“ → „Terra X – Rätsel alter Weltkulturen“, „Deville“ → „Deville Late Night“, „krass nass!“,
    # „Einsame Herzen (Lonely Hearts)“ sind dieselben Sendungen mit Untertitel – 972 Terra-X-Werke wären zerfallen): nur ein
    # reiner Nummern-Zusatz („Deutschland 83/86/89“) macht aus dem Kurznamen ein anderes Werk
    if not any(t.startswith(q+' ') and re.fullmatch(r'\d{1,4}',t[len(q)+1:]) for t in titles):return False
    ratio=duration/(minutes*60)
    return ratio<SHORT_NAME_LOW or ratio>SHORT_NAME_HIGH

NUMBERING=re.compile(r'(?i)\bS\d{1,4}[ /._-]*E\d{1,4}\b|\b\d{1,2}x\d{1,4}\b|\b(?:Staffel\s*\d+\W{0,3})?(?:Folge|Episode)\s*\d+(?:\s*/\s*\d+)?\b')

def episode_name(raw):
    """Broadcaster episode title without numbering decoration.

    Mediatheken label episodes as "Titel (S01/E12)", "Folge 12: Titel" or
    "Titel (Folge 12)"; IMDb lists only "Titel". The numbers stay separate
    evidence and are compared with IMDb's numbering, never copied into the name.
    A show-title prefix is removed only with an explicit delimiter (see below).
    """
    value=NUMBERING.sub(' ',str(raw or ''))
    value=re.sub(r'\(\s*\)|\[\s*\]','',value)
    value=' '.join(value.split()).strip(' ()-:–—|.,')
    # 0.6.366 (BEFUND-06365 H1: „Padoue (Italie“): eine Klammer mitten im Namen bleibt geschlossen
    if value.count('(')>value.count(')'):value+=')'
    return value

MONTH_NUMBERS={'januar':1,'jänner':1,'februar':2,'feber':2,'märz':3,'maerz':3,'april':4,'mai':5,'juni':6,'juli':7,
               'august':8,'september':9,'oktober':10,'november':11,'dezember':12}
ENGLISH_MONTHS=('January','February','March','April','May','June','July','August','September','October',
                'November','December')
TITLE_DATE=re.compile(r'(?i)(?<![\w/.])(?:([0-3]?\d)([./])([01]?\d)\2((?:19|20)\d{2})|vom\s+(?:(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag),?\s+)?([0-3]?\d)\.\s*('
                      +'|'.join(MONTH_NUMBERS)+r')\s+((?:19|20)\d{2}))(?![\w/]|\.\d)')

def title_date(raw):
    """Calendar date named in a broadcaster title ("vom 19.11.2026", "(13/11/2026)", "vom 2. Februar 2025").

    Returns (match text, year, month, day) or None. Only one unambiguous full date counts.
    """
    found=list(TITLE_DATE.finditer(str(raw or '')))
    if len(found)!=1:return None
    m=found[0]
    try:
        if m.group(1):day,month,year=int(m.group(1)),int(m.group(3)),int(m.group(4))
        else:day,month,year=int(m.group(5)),MONTH_NUMBERS[m.group(6).casefold()],int(m.group(7))
        time.strptime('%04d-%02d-%02d'%(year,month,day),'%Y-%m-%d')
    except (KeyError,ValueError):return None
    return m.group(0),year,month,day

def dated_episode_name(raw):
    """IMDb's name for an episode of a daily or weekly programme: "Episode dated 19 November 2026".

    0.6.41: talk shows, magazines and news programmes are often listed this way in IMDb; their
    Mediathek editions carry the same date in the title ("3nach9 vom 14.11.2026"). The name probe
    is still exact and must return exactly one episode of the already identified series.
    """
    date=title_date(raw)
    if not date:return ''
    _,year,month,day=date
    return 'Episode dated %d %s %d'%(day,ENGLISH_MONTHS[month-1],year)

def episode_search_terms(row,meta,show_title):
    """Exact IMDb name probes: raw title, show prefix removed, numbering removed.

    No fuzzy assignment: IMDb's episode query must still return exactly one row,
    and supplied season/episode numbers and runtimes remain authoritative.
    0.6.41: also without accessibility/version labels and counters (metadata.query_title:
    "Donna Leon (12) – Das Gesetz der Lagune", "… - Audiodeskription"), and the IMDb
    name of a dated edition ("Episode dated …") as the last probe.
    """
    import metadata
    titles=(meta.get('episode_title'),row.get('title'))
    seen=set();out=[]
    for raw in titles:
        if not isinstance(raw,str) or not raw.strip():continue
        possibilities=[raw]
        quiet=metadata.query_title(raw)
        if quiet and quiet!=raw:possibilities.append(quiet)
        if show_title:
            for value in list(possibilities):
                prefix=re.match(r'^\s*'+re.escape(str(show_title))+r'\s*[:\-–—|]\s*(.+?)\s*$',value,re.I)
                if prefix:possibilities.append(prefix.group(1))
        possibilities+=[episode_name(x) for x in list(possibilities)]
        # 0.6.70 (Mac-Testkopie 21.11.2026, Dahoam is Dahoam 2.471 von 2.545 ohne Treffer):
        # "Menu à la Française · 17.08.15 | Folge 1562" – the original air date follows the episode name.
        possibilities+=[AIR_DATE_TAIL.sub('',x) for x in list(possibilities) if AIR_DATE_TAIL.search(x)]
        for name in possibilities:
            value=norm(name)
            # A bare number ("12") or the show title itself names no episode.
            if not value or value.isdigit() or (show_title and value==norm(show_title)):continue
            if value not in seen:
                seen.add(value);out.append(value)
    for raw in titles:
        dated=norm(dated_episode_name(raw))
        if dated and dated not in seen:
            seen.add(dated);out.append(dated)
    return out

AIR_DATE_TAIL=re.compile(r'\s*[·|]\s*[0-3]?\d\.[01]?\d\.(?:\d{2}|(?:19|20)\d{2})\b.*$')
AIR_DATE=re.compile(r'(?<![\d.])([0-3]?\d)\.([01]?\d)\.(\d{2}|(?:19|20)\d{2})(?![\d.])')
# Daily soaps count their episodes through: "Folge 4556", "Folge (4612)", "Sturm der Liebe (4602)", "… | Folge 1562".
# 0.6.71 (Mac-Prüfung 0.6.70): repeats on ONE are titled „Episode 1140“ (934 open Sturm-der-Liebe episodes).
ABSOLUTE_NUMBER=re.compile(r'(?i)\b(?:Folge|Episode)\s*\(?\s*(\d{1,5})\s*\)?(?!\s*/)|^[^()]{2,80}\((\d{3,5})\)\s*$')

def _row_value(r,k):
    try:return r[k]
    except (KeyError,IndexError,TypeError):return None

PLACEHOLDER_EPISODE=re.compile(r'(?i)^episode\s*#\s*\d')
STALE_PLACEHOLDER_YEARS=15

def numbered_title(e,row,meta):
    """IMDb's episode title; for a placeholder ("Episode #1.4556") the broadcaster's name or "Folge N"."""
    title=e['primaryTitle'] or ''
    if title and not re.match(r'(?i)^episode\s*#?\s*\d',title):return title
    raw=re.sub(r'(?i)\b(?:Folge|Episode)\s*\(?\s*\d{1,5}\s*\)?|\(\s*\d{3,5}\s*\)','',str(meta.get('episode_title') or row.get('title') or ''))
    own=AIR_DATE_TAIL.sub('',episode_name(raw)).strip(' ()-:–—|.,')
    if own and norm(own) in ('audiodeskription','hörfassung','gebärdensprache'):own=''
    return own if own and norm(own)!=norm(row.get('topic') or meta.get('title') or '') else 'Folge %s'%e['episodeNumber']

# 0.6.75 (Mac-Abfrage Runde 3): Eisenbahn-Romantik lists its episodes as "1092. Mit dem Schienenbus an den
# Bodensee - …" or "1090 Mit der Nordlandsbahn …"; the Mediathek title carries the name without the running number.
RUNNING_PREFIX=re.compile(r'^\s*\d{1,4}(?:\.\s*|\s+)(?=[^\W\d_])')

PART_NUMBER=re.compile(r'(?i)\b(?:teil|part|folge|episode)\s*\d+|\b\d{1,3}\s*$|\(\s*\d{1,3}\s*\)')

def title_key(value):
    """norm() with "Teil 1" → "1" ("Dampfwolken über Osteuropa - Teil 1" = "Dampfwolken über Osteuropa 1")."""
    return re.sub(r'\bteil (\d+)\b',r'\1',norm(value))

def running_free(title):
    """IMDb episode title without a leading running number ("1092. Name" → "Name"), or ''."""
    title=str(title or '')
    return title[RUNNING_PREFIX.match(title).end():].strip() if RUNNING_PREFIX.match(title) else ''

def absolute_episode(row,meta):
    """Absolute episode number named by the broadcaster, or None (never from "Teil 2/3" or "(2/6)")."""
    for raw in (row.get('title'),meta.get('episode_title')):
        m=ABSOLUTE_NUMBER.search(str(raw or ''))
        if m:
            n=int(m.group(1) or m.group(2))
            if n>0:return n
    return None

def air_year(row,meta):
    """Year of an original air date in the title ("· 17.08.15 |"), or None."""
    for raw in (row.get('title'),meta.get('episode_title')):
        m=AIR_DATE.search(str(raw or ''))
        if m:
            y=int(m.group(3));return y+2000 if y<100 else y
    return None

SERIES_TYPES=('tvSeries','tvMiniSeries')
IMDB_ID=re.compile(r'tt\d{1,12}')

def series_reference(meta):
    """IMDb ID of the already identified series, if the identity names one."""
    if meta.get('provider') in ('IMDb Offline','OMDb') and IMDB_ID.fullmatch(str(meta.get('reference_id') or '')):
        return str(meta['reference_id'])
    if IMDB_ID.fullmatch(str(meta.get('imdb_id') or '')):return str(meta['imdb_id'])
    return ''

SCHEMA='CREATE TABLE title_basics(tconst TEXT PRIMARY KEY,titleType TEXT,primaryTitle TEXT,originalTitle TEXT,isAdult INTEGER,startYear INTEGER,endYear INTEGER,runtimeMinutes INTEGER,genres TEXT); CREATE TABLE title_ratings(tconst TEXT PRIMARY KEY,averageRating REAL,numVotes INTEGER); CREATE TABLE title_episode(tconst TEXT PRIMARY KEY,parentTconst TEXT,seasonNumber INTEGER,episodeNumber INTEGER); CREATE TABLE names(name TEXT,tconst TEXT,title TEXT,localized INTEGER); CREATE TABLE title_akas(titleId TEXT,ordering INTEGER,title TEXT,region TEXT,language TEXT,types TEXT,attributes TEXT,isOriginalTitle INTEGER); CREATE TABLE title_crew(tconst TEXT PRIMARY KEY,directors TEXT,writers TEXT); CREATE TABLE title_principals(tconst TEXT,ordering INTEGER,nconst TEXT,category TEXT,job TEXT,characters TEXT); CREATE TABLE name_basics(nconst TEXT PRIMARY KEY,primaryName TEXT,birthYear INTEGER,deathYear INTEGER,primaryProfession TEXT,knownForTitles TEXT); CREATE TABLE snapshot(updated REAL,details TEXT); PRAGMA user_version=2;'

def seed_file(path):
    """0.6.42: Create the staging archive with a finished SQLite header instead of an empty file.

    Björn (20.11.2026, 0.6.40): the weekly update on /Volumes/Docking-2 failed with „attempt to
    write a readonly database“ on the first CREATE TABLE of a brand-new building.db. On exFAT/FAT
    macOS derives the file ID of an empty file from its directory entry and of a non-empty file from
    its first cluster, so the ID changes with the first write and SQLite reports the file as moved
    (SQLITE_READONLY_DBMOVED). A file that already holds the schema keeps its ID. The schema is
    built in a temporary file on the system disk (a few KB) and copied, which works on every Python.
    """
    import tempfile
    with tempfile.TemporaryDirectory(prefix='mediathekatlas-imdb-') as tmp:
        seed=Path(tmp)/'seed.db'
        c=sqlite3.connect(seed)
        try:c.executescript('PRAGMA journal_mode=DELETE; '+SCHEMA)
        finally:c.close()
        data=seed.read_bytes()
    with open(path,'wb') as f:
        f.write(data);f.flush();os.fsync(f.fileno())

UPDATE_MARGIN=2*1000**3
SPACE_RECHECK=900   # 0.6.143: Platz alle 15 min neu prüfen (ohne Download)
def update_space(archive_bytes):
    """0.6.79: free bytes the weekly update needs next to an archive of ``archive_bytes`` (new archive + 2 GB)."""
    return int(archive_bytes)+UPDATE_MARGIN if archive_bytes else 0

def _free_bytes(folder):
    # 0.6.132: the space estimate uses the Finder value (macOS frees purgeable space for the download on demand)
    import system_monitor
    return system_monitor.free_bytes(folder)

def build(path,files,progress=lambda **k:None,cancelled=lambda:False):
    seed_file(path)
    c=sqlite3.connect(path)
    try:
        c.executescript('PRAGMA journal_mode=DELETE; PRAGMA temp_store=FILE; PRAGMA cache_size=-32768;')
        counts={}
        for kind in HEADERS:
            rows=[];names=[];count=0
            with gzip.open(files[kind],'rt',encoding='utf-8',newline='') as f:
                reader=csv.reader(f,delimiter='\t',quoting=csv.QUOTE_NONE)
                if next(reader,None)!=HEADERS[kind]:raise ValueError('IMDb: unerwartetes Dateiformat '+kind)
                for r in reader:
                    if len(r)!=len(HEADERS[kind]):raise ValueError('IMDb: beschädigte Datenzeile '+kind)
                    count+=1
                    if kind=='basics':
                        rows.append((r[0],r[1],r[2],r[3],number(r[4]),number(r[5]),number(r[6]),number(r[7]),None if r[8]=='\\N' else r[8]))
                        names.extend((norm(t),r[0],t,0) for t in set(r[2:4]) if t!='\\N')
                    elif kind=='ratings':rows.append((r[0],float(r[1]),int(r[2])))
                    elif kind=='episode':rows.append((r[0],r[1],number(r[2]),number(r[3])))
                    elif kind=='akas':
                        rows.append(tuple(None if x=='\\N' else x for x in r));names.append((norm(r[2]),r[0],r[2],1))
                    elif kind=='people':rows.append((r[0],r[1],number(r[2]),number(r[3]),None if r[4]=='\\N' else r[4],None if r[5]=='\\N' else r[5]))
                    else:rows.append(tuple(None if x=='\\N' else x for x in r))
                    if count%5000==0:
                        flush(c,kind,rows,names);progress(phase='importing',dataset=kind,rows=count)
                        if cancelled():raise InterruptedError('IMDb-Import beendet')
                        if shutil.disk_usage(Path(path).parent).free<512*1024**2:raise OSError('IMDb: weniger als 512 MiB freier Speicher; bitte Speicher freigeben, das bisherige Archiv bleibt nutzbar')
                flush(c,kind,rows,names)
            if not count:raise ValueError('IMDb: leerer Datensatz '+kind)
            counts[kind]=count
        progress(phase='indexing',dataset='',rows=0)
        c.set_progress_handler(lambda:int(cancelled()),10000)
        c.executescript('CREATE INDEX principals_title ON title_principals(tconst,ordering); CREATE INDEX name_lookup ON names(name); CREATE INDEX episode_parent ON title_episode(parentTconst,seasonNumber,episodeNumber);')
        if c.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('IMDb-Datenbankprüfung fehlgeschlagen')
        details={'datasets':{kind:{'rows':count,'retrieved_at':files[kind].stat().st_mtime}
                            for kind,count in counts.items()},'metadata_version':1}
        c.execute('INSERT INTO snapshot VALUES(?,?)',(time.time(),json.dumps(details,separators=(',',':'))));c.commit()
        return counts
    finally:c.close()

def flush(c,kind,rows,names):
    if rows:c.executemany('INSERT INTO '+('name_basics' if kind=='people' else 'title_'+kind)+' VALUES('+','.join('?' for _ in rows[0])+')',rows)
    if names:c.executemany('INSERT INTO names VALUES(?,?,?,?)',names)
    c.commit();rows.clear();names.clear()

class Archive:
    def __init__(self,root,stop,on_update=lambda:None,folder=None,available=True):
        # 0.6.30: eigener Speicherort (folder); available=False = eingestellter Ort nicht erreichbar,
        # dann ohne Archiv weiterarbeiten und nie still ein neues, leeres Archiv anlegen.
        self.root=Path(folder) if folder else Path(root)/'imdb';self.available=bool(available)
        if self.available:self.root.mkdir(parents=True,exist_ok=True)
        self.path=self.root/'imdb_archive.db';self.stop=stop;self.on_update=on_update
        self._timing=[0,0.0,0.0]  # Abfragen, Summe Sekunden, langsamste
        self.locate=None  # server: lambda -> (Ordner, erreichbar)
        self._reader_local=threading.local()  # one read-only connection and bounded caches per worker
        self._metrics_lock=threading.Lock();self._metrics={'reader_opens':0,'query_hits':0,'query_misses':0,'credits_hits':0,'credits_misses':0}
        self.lock=threading.Lock();self.wake=threading.Event();self.state={'phase':'waiting'};self.retry_at=0;self.updated=0;self.version=0;self.failures=0
        self.dataset_details=[{'key':name,'label':label,'file':FILES[name],
                               'available':False,'rows':None,'retrieved_at':None}
                              for name,label in DATASET_LABELS.items()]
        if not self.available:self.state={'phase':'unavailable','error':'IMDb-Archiv nicht erreichbar: '+str(self.root)}
        elif self.path.exists():
            try:
                with sqlite3.connect(self.path) as c:
                    self.updated=c.execute('SELECT updated FROM snapshot').fetchone()[0]
                    self.dataset_details=read_snapshot_details(c)
                    self.state={'phase':'ready'}
                    self.version=c.execute('PRAGMA user_version').fetchone()[0]
            except sqlite3.Error:self.state={'phase':'error','error':'Vorhandenes IMDb-Archiv nicht lesbar'}
    def busy(self):
        with self.lock:return self.state.get('phase') in ('downloading','importing','indexing','retrying')
    def timing(self):
        n,total,worst=self._timing
        return {'queries':n,'average_ms':round(total/n*1000,1) if n else None,'slowest_ms':round(worst*1000,1) if n else None}
    def relocate(self,folder,available=True):
        """Archiv liest ab sofort am neuen Ort (nach Umzug oder wenn das Laufwerk zurück ist)."""
        folder=Path(folder);path=folder/'imdb_archive.db'
        updated=0;details=self.dataset_details;version=0;state={'phase':'waiting'}
        if not available:state={'phase':'unavailable','error':'IMDb-Archiv nicht erreichbar: '+str(folder)}
        elif path.exists():
            try:
                c=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
                try:
                    updated=c.execute('SELECT updated FROM snapshot').fetchone()[0]
                    details=read_snapshot_details(c);version=c.execute('PRAGMA user_version').fetchone()[0]
                finally:c.close()
                state={'phase':'ready'}
            except sqlite3.Error:state={'phase':'error','error':'IMDb-Archiv am neuen Ort nicht lesbar'}
        with self.lock:
            self.root=folder;self.path=path;self.available=bool(available)
            self.updated=updated if available else 0;self.version=version;self.dataset_details=details;self.state=state
        self._timing=[0,0.0,0.0]
        diagnostics.event('imdb_archive_location',path=str(folder),available=bool(available),ready=bool(updated))
        self.on_update()
    def _lost(self,exc):
        # Laufwerk im Betrieb verschwunden: Abgleich ohne Archiv, bis es wieder da ist.
        with self.lock:
            if not self.available:return
            self.available=False;self.updated=0
            self.state={'phase':'unavailable','error':'IMDb-Archiv nicht erreichbar: '+str(self.root)}
        diagnostics.error('imdb_archive_unavailable',exc,path=str(self.root))
    def _count(self,kind):
        with self._metrics_lock:self._metrics[kind]+=1
    def status(self):
        with self._metrics_lock:performance=dict(self._metrics)
        with self.lock:
            state={**self.state}
            updated=self.updated;version=self.version;retry_at=self.retry_at
            datasets=[dict(entry) for entry in self.dataset_details]
        try:size=self.path.stat().st_size if updated else 0
        except OSError:size=0
        staged=[]
        for kind in HEADERS:
            full=self.root/(kind+'.tsv.gz')
            part=self.root/(kind+'.tsv.gz.part')
            try:
                complete=full.stat().st_size if full.exists() else 0
                partial=part.stat().st_size if part.exists() else 0
            except OSError:complete=partial=0
            staged.append({'key':kind,'downloaded_bytes':complete,'partial_bytes':partial})
        # 0.6.79 (Nachtdiagnose 21.11.2026: 23,9 GB frei bei 21,9 GB Archiv): the weekly update builds building.db
        # next to the archive; with less free space than its size + 2 GB it fails (the old archive stays usable).
        need=update_space(size) if updated else 0
        free=_free_bytes(self.root) if need else None
        return {**state,'staged_downloads':staged,'updated':updated,
                'update_space_bytes':need,'free_bytes':free,'space_short':bool(need and free is not None and free<need),
                'next_update':max(updated+WEEK if version==VERSION else 0,retry_at) if updated or retry_at else None,
                'ready':bool(updated),'path':str(self.path),'performance':performance,'timing':self.timing(),'available':self.available,
                'datasets':datasets,'archive_bytes':size,'archive_version':version}
    def progress(self,**kw):
        with self.lock:self.state.update(kw)
    def request(self):
        with self.lock:
            if self.state.get('phase') in ('downloading','importing','indexing'):return False
            self.wake.set();return True
    def due(self,now=None):
        return (time.time() if now is None else now)>=max(self.updated+WEEK if self.version==VERSION else 0,self.retry_at)
    def loop(self):
        import storage_locations
        while not self.stop.is_set():
            requested=self.wake.is_set();self.wake.clear()
            import task_control
            if not self.available:
                # Ort wieder erreichbar? Dann ohne Neustart weiterarbeiten.
                if self.locate:
                    try:
                        folder,ok=self.locate()
                        if ok:self.relocate(folder,True)
                    except Exception as e:diagnostics.error('imdb_archive_locate_failed',e)
                self.wake.wait(30);continue
            if task_control.paused('imdb') or storage_locations.imdb_held():
                self.wake.wait(30);continue
            if requested or self.due():self.update()
            self.wake.wait(30)
    def fetch(self,kind,path):
        """Resume partial IMDb files, retry transient failures, retain successful files.

        A transient network loss should not restart hundreds of megabytes of
        completed transfers. Cached complete files are kept for one week while
        the initial database import has not yet succeeded.
        """
        if path.exists() and time.time()-path.stat().st_mtime<7*86400:return
        for attempt in range(3):
            if self.stop.is_set():raise InterruptedError('IMDb-Import beendet')
            try:
                self._fetch_once(kind,path,attempt)
                return
            except (urllib.error.URLError,TimeoutError,ConnectionError,EOFError,ValueError) as exc:
                # Do not repeatedly retry non-transient 4xx failures or malformed data.
                if isinstance(exc,urllib.error.HTTPError) and exc.code not in (408,429,500,502,503,504):
                    raise
                if isinstance(exc,ValueError) and str(exc)!='IMDb-Download unvollständig':
                    raise
                if attempt==2:raise
                self.progress(phase='retrying',dataset=kind,attempt=attempt+2,
                              error='Verbindung unterbrochen; vorhandener Teil-Download bleibt erhalten')
                if self.stop.wait(1+2*attempt):raise InterruptedError('IMDb-Import beendet') from None

    def _fetch_once(self,kind,path,attempt=0):
        part=path.with_name(path.name+'.part');have=part.stat().st_size if part.exists() else 0
        self.progress(phase='downloading',dataset=kind,received=have,total=0,
                      error='',rows=0,attempt=attempt+1)
        with core.open_url(BASE+FILES[kind],**({'headers':{'Range':'bytes=%d-'%have}} if have else {})) as response:
            resumed=bool(have and getattr(response,'status',200)==206)
            if not resumed:have=0
            length=int(response.headers.get('Content-Length') or 0)
            total=have+length if length else 0
            if length and shutil.disk_usage(self.root).free<length+512*1024**2:
                raise OSError('IMDb: zu wenig freier Speicher für restlichen Download und 512 MiB Reserve; bisheriges Archiv bleibt nutzbar')
            with part.open('ab' if resumed else 'wb') as f:
                received=have;last=0
                while True:
                    if self.stop.is_set():raise InterruptedError('IMDb-Import beendet')
                    block=response.read(1024*1024)
                    if not block:break
                    if shutil.disk_usage(self.root).free<len(block)+512*1024**2:
                        raise OSError('IMDb: zu wenig freier Speicher (mindestens 512 MiB frei lassen); das bisherige Archiv bleibt nutzbar')
                    f.write(block);received+=len(block)
                    if time.monotonic()-last>.5:self.progress(received=received,total=total);last=time.monotonic()
        if total and received!=total:raise ValueError('IMDb-Download unvollständig')
        os.replace(part,path)
    def staged_bytes(self):
        n=0
        for kind in HEADERS:
            for p in (self.root/(kind+'.tsv.gz'),self.root/(kind+'.tsv.gz.part')):
                try:n+=p.stat().st_size if p.exists() else 0
                except OSError:pass
        return n
    def space_gate(self):
        """0.6.143 (M1-Air-Diagnose 26.11.2026: 14,6 GB frei, 23,8 GB nötig, Update lud trotzdem 1,4 GB und füllte die
        Platte bis unter 512 MiB): vor dem Update prüfen, ob neben dem Archiv genug Platz ist. Bereits geladene
        Zwischendateien zählen als vorhanden. Gibt (nötig, frei) zurück, wenn es nicht reicht, sonst None."""
        if not self.updated:return None
        try:size=self.path.stat().st_size
        except OSError:return None
        need=update_space(size);free=_free_bytes(self.root)
        if not need or free is None or free+self.staged_bytes()>=need:return None
        return need,free
    def update(self):
        short=self.space_gate()
        if short:
            need,free=short
            with self.lock:
                before=self.state.get('phase')
                self.retry_at=time.time()+SPACE_RECHECK
                self.state={'phase':'waiting_space','error':'','need_bytes':need,'free_bytes':free,'retry_at':self.retry_at}
            if before!='waiting_space':
                diagnostics.event('imdb_archive_waiting_space',need_bytes=need,free_bytes=free,staged_bytes=self.staged_bytes())
            return False
        with self.lock:
            if self.state.get('phase')=='waiting_space':self.state={'phase':'ready' if self.updated else 'waiting'}
        staging=self.root/'building.db';files={};done=False
        try:
            staging.unlink(missing_ok=True)
            staging.with_name(staging.name+'-journal').unlink(missing_ok=True)
            for kind in HEADERS:
                if self.stop.is_set():raise InterruptedError('IMDb-Import beendet')
                path=self.root/(kind+'.tsv.gz');files[kind]=path
                self.fetch(kind,path)
            counts=build(staging,files,self.progress,self.stop.is_set)
            if self.stop.is_set():raise InterruptedError('IMDb-Import beendet')
            with staging.open('rb') as f:os.fsync(f.fileno())
            os.replace(staging,self.path)
            with sqlite3.connect(self.path) as c:
                updated=c.execute('SELECT updated FROM snapshot').fetchone()[0]
                details=read_snapshot_details(c)
            with self.lock:
                self.updated=updated
                self.dataset_details=details
                self.version=VERSION;self.retry_at=0;self.failures=0
            done=True;self.progress(phase='ready',counts=counts,error='')
            diagnostics.event('imdb_archive_updated',counts=counts)
            self.on_update()
        except InterruptedError as e:
            # 0.6.56: ending the app (or the download being stopped) is no failure: no back-off, no error entry;
            # downloaded parts stay and are continued next time (Mac check 20.11.2026: "imdb_archive_failed" on quit).
            self.progress(phase='ready' if self.updated else 'waiting',error='')
            diagnostics.event('imdb_archive_interrupted',reason=str(e))
        except Exception as e:
            # Back off 1 h, 2 h, 4 h … up to a day instead of downloading 1 GB again every hour.
            self.failures+=1
            self.retry_at=time.time()+min(86400,3600*2**(self.failures-1));self.progress(phase='error',error=core.safe_error(e),retry_at=self.retry_at)
            diagnostics.error('imdb_archive_failed',e,attempt=self.failures,sqlite_error=getattr(e,'sqlite_errorname',''),folder_free=_free_bytes(self.root))
            # 0.6.143: fertige Downloads bleiben auch bei Platzmangel erhalten (die Platzprüfung vor dem nächsten Versuch
            # zählt sie mit); vorher wurden sie gelöscht und beim nächsten Versuch über Mobilfunk erneut geladen.
        finally:
            staging.unlink(missing_ok=True)
            staging.with_name(staging.name+'-journal').unlink(missing_ok=True)
            if done:
                for p in files.values():p.unlink(missing_ok=True);p.with_name(p.name+'.part').unlink(missing_ok=True)
    def _reader(self):
        """Reuse a read-only SQLite handle per worker; reopen after atomic snapshot replacement."""
        try:st=self.path.stat()
        except OSError as e:
            self._lost(e);raise
        identity=(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)
        opened=getattr(self._reader_local,'opened',None)
        if opened and opened[0]==identity:return opened[1]
        if opened:opened[1].close()
        c=sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True)
        c.row_factory=sqlite3.Row
        self._reader_local.opened=(identity,c)
        self._count('reader_opens')
        self._reader_local.queries={}
        self._reader_local.credits={}
        return c
    def writers(self,tconst):
        """0.6.343: Namen aus title_crew.writers (Buch) – nur um einen Regie-Widerspruch zu entkräften, nie als Beleg."""
        return self.directors(tconst,field='writers')
    def directors(self,tconst,field='directors'):
        """0.6.340: Namen der Regie eines Titels (title_crew.directors); leer, wenn das Archiv keine führt."""
        try:
            crew=self._lookup('SELECT '+field+' FROM title_crew WHERE tconst=?',(tconst,),(field,tconst))
            ids=[x for x in str((crew[0][0] if crew else '') or '').split(',') if x.startswith('nm')][:8]
            out=[]
            for person in ids:
                name=self._lookup('SELECT primaryName FROM name_basics WHERE nconst=?',(person,),('person',person))
                if name and name[0][0]:out.append(name[0][0])
            return out
        except sqlite3.OperationalError:return []
    def _lookup(self,sql,params,key):
        """Cache raw exact-match rows, never episode-specific final decisions."""
        cache=getattr(self._reader_local,'queries',None)
        if cache is None:
            # 0.6.114: a thread's first lookup opens its reader (before: AttributeError outside the worker threads)
            self._reader();cache=self._reader_local.queries
        if key in cache:
            self._count('query_hits');return cache[key]
        self._count('query_misses')
        started=time.monotonic()
        try:hits=self._reader_local.opened[1].execute(sql,params).fetchall()
        except sqlite3.OperationalError as e:
            if not self.path.exists():self._lost(e)
            raise
        spent=time.monotonic()-started;t=self._timing
        t[0]+=1;t[1]+=spent;t[2]=max(t[2],spent)
        if len(cache)>=1024:cache.clear()
        cache[key]=hits
        return hits
    def _credits(self,c,tconst):
        """Reuse series credits without sharing mutable lists across candidates."""
        from copy import deepcopy
        cache=self._reader_local.credits
        if tconst not in cache:
            self._count('credits_misses')
            if len(cache)>=256:cache.clear()
            cache[tconst]=credits(c,tconst)
        else:self._count('credits_hits')
        return deepcopy(cache[tconst])
    def _episode(self,row,meta,series,show_title):
        """Episode fields for one IMDb series: unique name probe, then unique SxxExx."""
        eps=[];matched_name=''
        for epname in episode_search_terms(row,meta,show_title):
            matched_name=epname
            eps=self._lookup('SELECT DISTINCT e.*,b.primaryTitle,b.runtimeMinutes FROM names n JOIN title_episode e ON e.tconst=n.tconst JOIN title_basics b ON b.tconst=e.tconst WHERE e.parentTconst=? AND n.name=? LIMIT 2', (series,epname),('episode',series,epname))
            if eps:break
        number_fallback=False
        if len(eps)!=1 and not isinstance(meta.get('season'),int) and not isinstance(meta.get('episode'),int):
            eps=self.running_numbered(series,episode_search_terms(row,meta,show_title)) or eps
        # SxxExx from the offer can identify the canonical episode even if
        # the broadcaster does not provide its official episode title.
        if len(eps)!=1 and isinstance(meta.get('season'),int) and isinstance(meta.get('episode'),int) and meta['season']>=0 and meta['episode']>0:
            eps=self._lookup('SELECT e.*,b.primaryTitle,b.runtimeMinutes FROM title_episode e JOIN title_basics b ON b.tconst=e.tconst WHERE e.parentTconst=? AND e.seasonNumber=? AND e.episodeNumber=? LIMIT 2',
                             (series,meta['season'],meta['episode']),('episode_numbers',series,meta['season'],meta['episode']))
            number_fallback=len(eps)==1
        # 0.6.73 (Mac-Prüfung 0.6.71): core.EPISODE reads a three-digit "Episode 500"/"Folge 610" as episode
        # 500 without a season, which skipped this branch for all Sturm-der-Liebe repeats 215–999. Such a
        # number is the same absolute number, so it is accepted when it agrees with the title's.
        if len(eps)!=1 and not isinstance(meta.get('season'),int) and meta.get('episode') in (None,absolute_episode(row,meta)):
            # 0.6.70: a daily soap numbered absolutely in one IMDb season (Sturm der Liebe 1–4,678, Dahoam is
            # Dahoam 1–3,833, all in season 1). The broadcaster's absolute number names exactly that episode;
            # an original air date in the title must agree with IMDb's year (±1).
            n=absolute_episode(row,meta)
            if n and self.single_season(series):
                found=self._lookup('SELECT e.*,b.primaryTitle,b.runtimeMinutes,b.startYear FROM title_episode e JOIN title_basics b ON b.tconst=e.tconst WHERE e.parentTconst=? AND e.seasonNumber=1 AND e.episodeNumber=? LIMIT 2',
                                   (series,n),('episode_absolute',series,n))
                year=air_year(row,meta)
                if len(found)==1 and (year is None or found[0]['startYear'] is None or abs(found[0]['startYear']-year)<=1):
                    # The broadcaster's own episode name, if any, must be one of IMDb's names for that episode
                    # (the name probe above would have found it otherwise; a different name is a contradiction).
                    own=numbered_title({'primaryTitle':'','episodeNumber':n},row,meta)
                    named=not own.startswith('Folge ')
                    if not named or self._lookup('SELECT 1 FROM names WHERE name=? AND tconst=? LIMIT 1',(norm(own),found[0]['tconst']),('episode_name',norm(own),found[0]['tconst'])):
                        eps=found;number_fallback=True
        # 0.6.202/0.6.203 (Mac-Probe 06202, BEFUND-06202 Weg 0.6.183 → 0.6.202: ZDF-Making-ofs „Backstage“ als IMDb „Backstage“
        # 1999–2000 „Episode #1.n“ bestätigt – auch über die Folgenliste, nicht nur Staffel/Folge): eine Platzhalter-Folge einer seit
        # über 15 Jahren beendeten Reihe ohne echte Folgentitel bestätigt auf keinem Weg etwas
        if len(eps)==1 and PLACEHOLDER_EPISODE.match(_row_value(eps[0],'primaryTitle') or '') and self.stale_placeholder_series(series,row):
            eps=[];number_fallback=False
        out={}
        if len(eps)==1:
            e=eps[0];season=e['seasonNumber'];episode=e['episodeNumber']
            if e['runtimeMinutes'] and row.get('duration'):
                out['episode_runtime_seconds']=e['runtimeMinutes']*60
                out['runtime_mismatch']=abs(e['runtimeMinutes']*60-row['duration'])>max(300,e['runtimeMinutes']*6)
                out['runtime_agrees']=not out['runtime_mismatch']
            if season is not None and episode and (meta.get('season') in (None,season)) and (meta.get('episode') in (None,episode)):
                out.update(season=season,episode=episode,episode_verified=True,
                           episode_title=(numbered_title(e,row,meta) if number_fallback else episode_name(meta.get('episode_title') or row['title']) or meta.get('episode_title') or row['title']),
                           episode_reference_id=e['tconst'],
                           reason='IMDb-Episode anhand eindeutiger Staffel-/Folgenummer bestätigt' if number_fallback else 'Serien- und Episodentitel im IMDb-Archiv eindeutig zugeordnet')
            if not number_fallback and matched_name.startswith('episode dated '):
                # The IMDb name carries no title of its own; keep the broadcaster's edition title.
                out.update(episode_match='date',episode_title=meta.get('episode_title') or row['title'],
                           reason='IMDb-Ausgabe anhand des Sendedatums im Titel eindeutig zugeordnet')
        return out
    def _episode_list(self,series):
        self._reader()
        rows=self._lookup('SELECT e.*,b.primaryTitle,b.runtimeMinutes FROM title_episode e JOIN title_basics b ON b.tconst=e.tconst WHERE e.parentTconst=? LIMIT 6001',
                          (series,),('episode_list',series))
        return rows if rows and len(rows)<=6000 else []
    def _title_keys(self,series):
        """Per episode: (row, full key, main key) – running number removed where the series numbers its titles
        (≥ 20 such titles; "1. FC Köln" alone is no convention), main key = the part before " - " unless the
        subtitle carries a part number or the main part is too short to name one episode."""
        rows=self._episode_list(series)
        free=[running_free(r['primaryTitle']) for r in rows]
        numbered=sum(1 for v in free if v)>=20
        out=[]
        for r,v in zip(rows,free):
            base=(v if numbered and v else '') or str(r['primaryTitle'] or '')
            main,sep,sub=base.partition(' - ')
            mk=title_key(main) if sep and main.strip() and sub.strip() and not PART_NUMBER.search(sub) else ''
            if len(mk.split())<3 and len(mk)<15:mk=''
            out.append((r,title_key(base),mk))
        return out
    def running_numbered_series(self,series):
        """0.6.75/0.6.76: True if the episode list fallback can apply (titles with running number or subtitle)."""
        keys=self._title_keys(series)
        return sum(1 for r,full,mk in keys if mk or full!=title_key(r['primaryTitle']))>=20
    def running_numbered(self,series,terms):
        """0.6.75/0.6.76: the one episode of the series whose IMDb title names the offer exactly.

        Mac-Prüfung 0.6.75, Eisenbahn-Romantik: IMDb "1092. Mit dem Schienenbus …" (running number), "Wolken, Wolle,
        Wales - Auf der Cambrian Line nach Aberystwyth" (offer without the subtitle), "Dampfwolken über Osteuropa 1"
        (offer "… - Teil 1"). Exact keys only: the whole title (running number removed), then the main part before
        " - " if no other episode of the series shares that main part. Nothing if two episodes fit; a subtitle with a
        part number ("- Teil 2") never shortens. The list is read once per series and thread (≤ 6,000 episodes)."""
        keys=self._title_keys(series)
        if not keys:return []
        wanted={title_key(t) for t in terms}-{''}
        full=[r for r,k,_ in keys if k in wanted]
        if full:return full if len({r['tconst'] for r in full})==1 else []
        mains={}
        for r,_,mk in keys:
            if mk:mains.setdefault(mk,[]).append(r)
        found=[rs[0] for mk,rs in mains.items() if mk in wanted and len(rs)==1]
        return found if len(found)==1 else []
    def dated_format(self,series):
        """0.6.75: (True, runtime seconds or None) if IMDb lists the series as a dated daily/weekly programme.

        At least 50 episodes, at least 80 % of them named "Episode dated …" (Kaffee oder Tee?, Landesschau
        Baden-Württemberg, Gesichter & Geschichten); a scripted series is never listed that way."""
        self._reader()
        rows=self._lookup("SELECT COUNT(*) n,SUM(b.primaryTitle LIKE 'Episode dated %') dated,(SELECT runtimeMinutes FROM title_basics WHERE tconst=?) runtime FROM title_episode e JOIN title_basics b ON b.tconst=e.tconst WHERE e.parentTconst=?",
                          (series,series),('dated_format',series))
        if not rows:return (False,None)
        n=rows[0]['n'] or 0;dated=rows[0]['dated'] or 0;runtime=rows[0]['runtime']
        return (n>=50 and dated*5>=n*4,runtime*60 if runtime else None)
    def old_miniseries(self,series,row=None,year=None):
        """0.6.77: True for an IMDb miniseries with at most 10 episodes that ended more than 15 years before the
        offer's broadcast (or ``year``)."""
        if year is None:
            try:year=time.gmtime(int((row or {}).get('timestamp'))).tm_year
            except (TypeError,ValueError,OverflowError,OSError):return False
        self._reader()
        info=self._lookup('SELECT titleType,startYear,endYear,(SELECT COUNT(*) FROM (SELECT 1 FROM title_episode WHERE parentTconst=? LIMIT 11)) n FROM title_basics WHERE tconst=?',
                          (series,series),('miniseries',series))
        if not info or info[0]['titleType']!='tvMiniSeries':return False
        ended=info[0]['endYear'] or info[0]['startYear']
        return bool(ended and year-ended>15 and (info[0]['n'] or 0)<=10)
    def single_season(self,series):
        """True if IMDb lists all numbered episodes of the series in season 1 (absolute numbering, ≥ 100)."""
        rows=self._lookup('SELECT seasonNumber,MAX(episodeNumber) top FROM title_episode WHERE parentTconst=? AND seasonNumber IS NOT NULL GROUP BY seasonNumber LIMIT 2',
                          (series,),('seasons',series))
        return len(rows)==1 and rows[0]['seasonNumber']==1 and (rows[0]['top'] or 0)>=100
    def stale_placeholder_series(self,series,row=None,year=None):
        """0.6.202: True if IMDb names (almost) all episodes of the series only „Episode #s.e“ and the series ended more
        than STALE_PLACEHOLDER_YEARS before the broadcast (offer timestamp or ``year``): its numbers alone prove no episode."""
        if year is None:
            # 0.6.203: ohne Sendezeit (Angebot ohne timestamp) gilt das laufende Jahr – ein Mediathek-Angebot läuft jetzt
            try:year=time.gmtime(int((row or {}).get('timestamp'))).tm_year
            except (TypeError,ValueError,OverflowError,OSError):year=time.gmtime().tm_year
        info=self._lookup('SELECT startYear,endYear FROM title_basics WHERE tconst=?',(series,),('series_years',series))
        if not info:return False
        # ohne Endjahr läuft die Reihe noch (Sturm der Liebe: nur „Episode #1.n“, seit 2005) – nie veraltet
        ended=info[0]['endYear']
        if not ended or year-ended<=STALE_PLACEHOLDER_YEARS:return False
        rows=self._lookup("SELECT COUNT(*) n,SUM(b.primaryTitle LIKE 'Episode #%') p FROM title_episode e JOIN title_basics b ON b.tconst=e.tconst WHERE e.parentTconst=?",
                          (series,),('placeholder_share',series))
        n=(rows[0]['n'] or 0) if rows else 0;p=(rows[0]['p'] or 0) if rows else 0
        return n>0 and p*10>=n*9
    def has_episodes(self,series):
        return bool(self._lookup('SELECT 1 FROM title_episode WHERE parentTconst=? LIMIT 1',(series,),('has_episodes',series)))
    def series_has_episodes(self,meta):
        """True if IMDb lists single episodes for the series ``meta`` names (by IMDb ID, else exact title within one
        year, as episode_evidence locates it); False if not or unknown to IMDb; None while the archive is not ready."""
        if not self.updated:return None
        # 0.6.114 (Mac-Prüfung 0.6.113 E3): the format/sweep thread had no reader; _lookup raised AttributeError
        # ('queries'), which sendung_has_episodes took for "archive not ready" – B2 never filed anything there.
        self._reader()
        known=series_reference(meta)
        if known:return self.has_episodes(known)
        title=meta.get('title') or ''
        hits=self._lookup('SELECT DISTINCT b.* FROM names n JOIN title_basics b ON b.tconst=n.tconst WHERE n.name=? AND b.titleType IN (?,?) LIMIT 21',(norm(title),*SERIES_TYPES),('series_title',norm(title)))
        if len(hits)>20:return False
        year=meta.get('year')
        if isinstance(year,int) and not isinstance(year,bool):
            hits=[h for h in hits if h['startYear'] is None or abs(h['startYear']-year)<=1]
        return any(self.has_episodes(h['tconst']) for h in hits)
    def episode_evidence(self,row,meta):
        """Episode of an already identified series; the series identity is never replaced.

        The episode queue holds works whose series is known from TMDB, TVDB,
        IMDb or the broadcaster. Their stored year is the identifying
        provider's first-air year, which IMDb often lists one year apart; a
        strict year comparison rejected every IMDb episode (cause of the
        near-zero hit rate up to 0.6.23). The series is located by its IMDb ID
        when known, otherwise by exact title within one year. A verified result
        keeps title, year, provider and reference of the work and only adds the
        episode fields.
        """
        result={'candidates':[],'series':0,'series_with_episodes':0,'ambiguous':False}
        if not self.updated or meta.get('kind')!='series':return result
        c=self._reader()
        title=meta.get('title') or row.get('topic') or row.get('title') or ''
        known=series_reference(meta)
        if known:
            hits=self._lookup('SELECT b.* FROM title_basics b WHERE b.tconst=? AND b.titleType IN (?,?)',(known,*SERIES_TYPES),('series_id',known))
        else:
            hits=self._lookup('SELECT DISTINCT b.* FROM names n JOIN title_basics b ON b.tconst=n.tconst WHERE n.name=? AND b.titleType IN (?,?) LIMIT 21',(norm(title),*SERIES_TYPES),('series_title',norm(title)))
            if len(hits)>20:return result
            year=meta.get('year')
            if isinstance(year,int) and not isinstance(year,bool):
                hits=[h for h in hits if h['startYear'] is None or abs(h['startYear']-year)<=1]
        result['series']=len(hits)
        found=[]
        for h in hits:
            if not self.has_episodes(h['tconst']):continue
            result['series_with_episodes']+=1
            fields=self._episode(row,meta,h['tconst'],title)
            if fields.get('episode_verified'):found.append((h,fields))
        if len({f['episode_reference_id'] for _,f in found})>1:
            result['ambiguous']=True;return result
        for h,fields in found[:1]:
            m={**meta,**fields,'similarity':1.0,'year_mismatch':False,'confidence':'high',
               'episode_source':'IMDb Offline','imdb_series_id':h['tconst']}
            m.setdefault('runtime_mismatch',False);m.setdefault('runtime_agrees',False)
            if not meta.get('imdb_id') and (known or len(hits)==1):m['imdb_id']=h['tconst']
            if self.version>=2:m.update(self._credits(c,fields['episode_reference_id']))
            result['candidates'].append(m)
        return result
    def movie_runtime(self,tconst):
        """0.6.138: IMDb runtime of one film in seconds, or None (stored suggestions of older versions lack it)."""
        if not self.updated or not str(tconst or '').startswith('tt'):return None
        rows=self._lookup('SELECT runtimeMinutes FROM title_basics WHERE tconst=?',(tconst,),('runtime',tconst))
        try:minutes=int(rows[0]['runtimeMinutes']) if rows and rows[0]['runtimeMinutes'] else 0
        except (TypeError,ValueError):minutes=0
        return minutes*60 if 1<=minutes<=600 else None
    def genres(self,tconst):
        """0.6.127: IMDb genres of one title (genre backfill for matched works without genre)."""
        if not self.updated or not str(tconst or '').startswith('tt'):return []
        rows=self._lookup('SELECT genres FROM title_basics WHERE tconst=?',(tconst,),('genres',tconst))
        return [g for g in (rows[0]['genres'] or '').split(',') if g and g!='\\N'] if rows else []
    def candidates(self,row,meta):
        if not self.updated:return []
        c=self._reader()
        title=meta.get('title') or row.get('topic') or row.get('title');types=('tvSeries','tvMiniSeries') if meta.get('kind')=='series' else ('movie','tvMovie') if meta.get('kind')=='movie' else ('tvSeries','tvMiniSeries','movie','tvMovie')
        hits=self._lookup('SELECT DISTINCT b.*,r.averageRating,r.numVotes FROM names n JOIN title_basics b ON b.tconst=n.tconst LEFT JOIN title_ratings r ON r.tconst=b.tconst WHERE n.name=? AND b.titleType IN ('+','.join('?' for _ in types)+') LIMIT 21', (norm(title),*types),('title',norm(title),types))
        crowded=False
        if len(hits)>20:
            # 0.6.378 (PROBE-06378-HALTEGRUND: 3sat „Zero - Fernsehfilm, Deutschland 2020“, „Black Box - Spielfilm, Deutschland
            # 2022“ – mehr als 20 gleichnamige Filme, der richtige fehlte ganz): nennt der Sender das Jahr, zählen nur die
            # Filme dieses Jahres ±1. Unter ihnen muss genau EINER zur Laufzeit passen, sonst bleiben alle nur Vorschlag.
            year=meta.get('year')
            if types!=('movie','tvMovie') or not isinstance(year,int) or isinstance(year,bool):return []
            hits=self._lookup('SELECT DISTINCT b.*,r.averageRating,r.numVotes FROM names n JOIN title_basics b ON b.tconst=n.tconst LEFT JOIN title_ratings r ON r.tconst=b.tconst WHERE n.name=? AND b.titleType IN (?,?) AND b.startYear BETWEEN ? AND ? LIMIT 21', (norm(title),*types,year-1,year+1),('title_year',norm(title),year))
            if not hits or len(hits)>20:return []
            crowded=True
        import metadata
        named=metadata.named_directors(' '.join(str(row.get(k) or '') for k in ('title','description')))
        out=[]
        for h in hits:
            kind='series' if h['titleType'] in ('tvSeries','tvMiniSeries') else 'movie'
            m={**meta,'title':title,'kind':kind,'year':h['startYear'],'provider':'IMDb Offline','reference_id':h['tconst'],'genres':(h['genres'] or '').split(',') if h['genres'] else [],'genre_source':'IMDb Offline','similarity':1.0,'confidence':'high','year_mismatch':bool(meta.get('year') and h['startYear'] and meta['year']!=h['startYear']),'episode_verified':False,'runtime_agrees':False,'runtime_mismatch':False,'rating':h['averageRating'],'votes':h['numVotes'],'reason':'Exakter Titel im lokalen IMDb-Archiv','season':None,'episode':None,'poster':'','episode_reference_id':None}
            if kind=='series' and h['runtimeMinutes'] and 1<=h['runtimeMinutes']<=240:
                # A separately catalogued series runtime is informative, but
                # never proves an individual video is a full episode.
                m['reference_runtime_seconds']=h['runtimeMinutes']*60
            if kind=='movie' and h['runtimeMinutes'] and 1<=h['runtimeMinutes']<=600:
                # 0.6.138 (Mac-Prüfung 0.6.136: More than Honey blieb „prüfen“): the two-year rule compares with the
                # IMDb runtime (matching.year_two_runtime); a separate field, reference_runtime_seconds stays series-only
                m['imdb_runtime_seconds']=h['runtimeMinutes']*60
            # 0.6.335: the film's own IMDb genres, kept apart from ``genres`` (which later steps may fill from the
            # broadcaster) – catalog.runtime_explained accepts a shortened documentary only on IMDb's word
            if kind=='movie' and h['genres']:m['imdb_genres']=[g for g in h['genres'].split(',') if g]
            if kind=='movie' and named:
                # 0.6.340: der Sender nennt die Regie – Abgleich mit der IMDb-Regie als Beleg für oder gegen diesen Film
                verdict=metadata.director_agrees(named,self.directors(h['tconst']))
                # 0.6.343 (BEFUND-06342 H1: „Helden der Meere“ – der Sender nennt den Autor, IMDb führt ihn als Buch):
                # steht der Name beim Buch dieses Films, widerspricht er nicht – er belegt aber auch nichts
                if verdict is False and metadata.director_agrees(named,self.writers(h['tconst'])):verdict=None
                if verdict is not None:m['director_agrees']=verdict
            if kind=='movie' and h['runtimeMinutes'] and row.get('duration'):
                delta=abs(h['runtimeMinutes']*60-row['duration']);m['runtime_agrees']=delta<=max(300,h['runtimeMinutes']*6);m['runtime_mismatch']=not m['runtime_agrees']
            if kind=='series':m.update(self._episode(row,meta,h['tconst'],title))
            if kind=='series' and not m.get('episode_verified') and short_name_contradiction(title,h,row.get('duration')):
                m.update(identity_contradicted=True,confidence='possible',
                         reason='Nur Kurzname der IMDb-Reihe „%s“ und Laufzeit passt nicht; nur mit bestätigter Folge'%h['primaryTitle'])
            elif kind=='series' and not m.get('episode_verified') and self.old_miniseries(h['tconst'],row):
                # 0.6.77 (Mac-Abfrage Runde 3): KiKA „stark!“ (2026, „S13/E05“) took IMDb „Stark“, a 3-part
                # miniseries of 1993, from the title alone. Such a series needs an episode of its own as proof.
                m.update(identity_contradicted=True,confidence='possible',
                         reason='Gleichnamige IMDb-Miniserie lange vor dem Sendetermin; nur mit bestätigter Folge')
            if self.version>=2:
                m['show_credits']=self._credits(c,h['tconst']) if kind=='series' else {}
                m.update(self._credits(c,m.get('episode_reference_id') or h['tconst']) if kind=='movie' or m.get('episode_verified') else {})
            out.append(m)
        if crowded:
            fits=[m for m in out if m.get('runtime_agrees') and not m.get('runtime_mismatch')]
            for m in out:
                m['crowded_title']=True
                if len(fits)!=1 or m is not fits[0]:m.update(similarity=.9,confidence='possible',reason='Viele gleichnamige Filme im lokalen IMDb-Archiv; Jahr des Senders ±1, Laufzeit nicht eindeutig')
                else:m['reason']='Viele gleichnamige Filme im lokalen IMDb-Archiv; einziger mit Jahr des Senders ±1 und passender Laufzeit'
        return out


def credits(c,tconst):
    result={'cast':[],'directors':[],'writers':[]}
    for r in c.execute("SELECT p.*,n.primaryName FROM title_principals p JOIN name_basics n ON n.nconst=p.nconst WHERE p.tconst=? ORDER BY p.ordering",(tconst,)):
        if r['category'] in ('actor','actress','self'):
            try:roles=json.loads(r['characters'] or '[]')
            except (ValueError,TypeError):roles=[]
            result['cast'].append({'name':r['primaryName'],'role':', '.join(roles) if isinstance(roles,list) else '', 'imdb_id':r['nconst']})
    crew=c.execute('SELECT directors,writers FROM title_crew WHERE tconst=?',(tconst,)).fetchone()
    if crew:
        for field in ('directors','writers'):
            for person in (crew[field] or '').split(','):
                name=c.execute('SELECT primaryName FROM name_basics WHERE nconst=?',(person,)).fetchone()
                if name:result[field].append(name[0])
    return result
