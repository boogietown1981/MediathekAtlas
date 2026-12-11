"""Local work/episode catalogue, alternative offers and conservative matching."""
import title_norm
import collections,hashlib,json,re,sqlite3,threading,time
import core
SCHEMA='''
CREATE TABLE IF NOT EXISTS downloaded_items(identity TEXT PRIMARY KEY,path TEXT,finished REAL);
CREATE TABLE IF NOT EXISTS scan_seen(id TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS format_dirty(work_id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS film_hints(work_id TEXT PRIMARY KEY,score INTEGER NOT NULL,reason TEXT);
CREATE TABLE IF NOT EXISTS metadata_leases(work_id TEXT PRIMARY KEY,owner TEXT NOT NULL,expires REAL NOT NULL);
CREATE INDEX IF NOT EXISTS metadata_leases_expiry ON metadata_leases(expires);
CREATE INDEX IF NOT EXISTS film_hint_score ON film_hints(score,work_id);
CREATE TABLE IF NOT EXISTS work_aliases(old_id TEXT PRIMARY KEY,new_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS offer_availability(offer_id TEXT PRIMARY KEY,available_until TEXT,source TEXT,checked REAL);
CREATE TABLE IF NOT EXISTS artwork_checks(work_id TEXT PRIMARY KEY,next_try REAL);
CREATE TABLE IF NOT EXISTS artwork_cache(id TEXT PRIMARY KEY,payload TEXT,checked REAL);
CREATE TABLE IF NOT EXISTS works(id TEXT PRIMARY KEY,title TEXT,kind TEXT,year INTEGER,show_key TEXT,meta TEXT,state TEXT DEFAULT 'pending',next_try REAL DEFAULT 0,attempts INTEGER DEFAULT 0,updated REAL,topic TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS offers(id TEXT PRIMARY KEY,work_id TEXT,payload TEXT,special TEXT,rank INTEGER,seen REAL,active INTEGER DEFAULT 1);
CREATE INDEX IF NOT EXISTS offer_work ON offers(work_id,active,rank DESC);
CREATE TABLE IF NOT EXISTS series_templates(topic TEXT,provider TEXT,reference TEXT,meta TEXT,PRIMARY KEY(topic,provider,reference));
CREATE TABLE IF NOT EXISTS metadata_priority(work_id TEXT PRIMARY KEY,requested REAL);
CREATE TABLE IF NOT EXISTS series_focus(show_key TEXT PRIMARY KEY,until REAL,remaining INTEGER,updated REAL);
CREATE TABLE IF NOT EXISTS episode_queue(work_id TEXT PRIMARY KEY,next_try REAL NOT NULL DEFAULT 0,attempts INTEGER NOT NULL DEFAULT 0,last_outcome TEXT NOT NULL DEFAULT 'pending',updated REAL NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS episode_queue_due ON episode_queue(next_try,work_id);
-- The work state is the source of truth: manual matches, format classification,
-- merges and deletion automatically remove stale episode tasks.
CREATE TRIGGER IF NOT EXISTS episode_queue_work_insert AFTER INSERT ON works
WHEN NEW.kind='series' AND NEW.state='identified'
 AND NULLIF(json_extract(NEW.meta,'$.reference_id'),'') IS NOT NULL
 AND json_type(NEW.meta,'$.deferred_providers') IS NULL
 AND COALESCE(json_extract(NEW.meta,'$.episode_verified'),0)=0
 AND COALESCE(json_extract(NEW.meta,'$.video_role_needs_review'),0)=0
BEGIN
 INSERT INTO episode_queue(work_id) SELECT NEW.id
 WHERE NOT EXISTS(SELECT 1 FROM episode_queue WHERE work_id=NEW.id);
END;
CREATE TRIGGER IF NOT EXISTS episode_queue_work_update AFTER UPDATE OF id,kind,state,meta ON works
BEGIN
 DELETE FROM episode_queue WHERE work_id=OLD.id AND
    (NEW.id!=OLD.id OR NEW.kind!='series' OR NEW.state!='identified'
     OR NULLIF(json_extract(NEW.meta,'$.reference_id'),'') IS NULL
     OR json_type(NEW.meta,'$.deferred_providers') IS NOT NULL
     OR COALESCE(json_extract(NEW.meta,'$.episode_verified'),0)!=0
     OR COALESCE(json_extract(NEW.meta,'$.video_role_needs_review'),0)!=0);
 INSERT INTO episode_queue(work_id)
 SELECT NEW.id WHERE NEW.kind='series' AND NEW.state='identified'
  AND NULLIF(json_extract(NEW.meta,'$.reference_id'),'') IS NOT NULL
  AND json_type(NEW.meta,'$.deferred_providers') IS NULL
  AND COALESCE(json_extract(NEW.meta,'$.episode_verified'),0)=0
 AND COALESCE(json_extract(NEW.meta,'$.video_role_needs_review'),0)=0
 AND NOT EXISTS(SELECT 1 FROM episode_queue WHERE work_id=NEW.id);
END;
CREATE TRIGGER IF NOT EXISTS episode_queue_work_delete AFTER DELETE ON works
BEGIN DELETE FROM episode_queue WHERE work_id=OLD.id; END;

CREATE INDEX IF NOT EXISTS work_first_pass ON works(attempts,state,kind,next_try);
-- 0.6.35: work_identity_recheck (0.6.29/0.6.31) is no longer part of SCHEMA, see IDENTITY_INDEX_SQL.
CREATE INDEX IF NOT EXISTS work_queue ON works(kind,state,next_try);
CREATE INDEX IF NOT EXISTS work_type ON works(kind,title);
CREATE INDEX IF NOT EXISTS work_retry ON works(state,next_try);
CREATE INDEX IF NOT EXISTS work_show ON works(show_key);
CREATE INDEX IF NOT EXISTS work_listing ON works(kind,show_key,id,title,year,state);
CREATE TABLE IF NOT EXISTS work_genres(work_id TEXT,genre TEXT,PRIMARY KEY(work_id,genre));
CREATE INDEX IF NOT EXISTS genre_index ON work_genres(genre,work_id);
CREATE TABLE IF NOT EXISTS catalog_state(key TEXT PRIMARY KEY,value TEXT);
CREATE TABLE IF NOT EXISTS mesh_downloads(key TEXT PRIMARY KEY,node TEXT,name TEXT,state TEXT,until REAL,path TEXT,size INTEGER,hlc INTEGER,local TEXT,works TEXT);
CREATE TABLE IF NOT EXISTS mesh_download_works(work_id TEXT PRIMARY KEY,key TEXT);
CREATE TABLE IF NOT EXISTS mesh_results(work_id TEXT PRIMARY KEY,rank INTEGER,providers INTEGER,hlc INTEGER,node TEXT,payload TEXT);
CREATE TABLE IF NOT EXISTS mesh_episodes(work_id TEXT PRIMARY KEY,until INTEGER NOT NULL,archive INTEGER NOT NULL,sender INTEGER NOT NULL DEFAULT 0,node TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mesh_conflicts(work_id TEXT PRIMARY KEY,node TEXT NOT NULL,name TEXT NOT NULL,payload TEXT NOT NULL,seen REAL NOT NULL);
'''
SPECIAL=re.compile(r'(?i)\b(audiodeskription|audio[- ]?description|hörfassung|hörfilm|gebärdensprache|gebärdenfassung)\b|\((?:AD|DGS)\)')
SUFFIX=re.compile(r'(?i)\s*[([](?:mit\s+)?(?:audiodeskription|audio[- ]?description|hörfassung|hörfilm|gebärdensprache|gebärdenfassung|AD|DGS|HD|UHD|4K|untertitel(?:n)?|UT|OmU|OV|Originalversion(?:\s+mit\s+Untertitel(?:n)?)?|Originalfassung(?:\s+mit\s+Untertitel(?:n)?)?|Original\s+mit\s+Untertitel(?:n)?|VOST(?:F)?|VO-?ST)[)\]]\s*')
EP=re.compile(r'(?i)\bS(\d{1,2})[\s/._-]*E(\d{1,4})\b|\b(\d{1,2})x(\d{1,4})\b|\bStaffel\s*(\d+)\D{1,20}Folge\s*(\d+)\b')
GENRES={'Krimi':r'\b(?:krimi|kriminalfilm|krimiserie|tatort|polizeiruf)\b','Komödie':r'\b(?:komödie|comedy|sitcom)\b','Drama':r'\b(?:drama|melodram)\b','Thriller':r'\bthriller\b','Science-Fiction':r'\b(?:science.fiction|sci.fi)\b','Fantasy':r'\bfantasy\b','Animation':r'\b(?:animation|zeichentrick|anime)\b','Dokumentation':r'\b(?:dokumentation|dokumentarfilm|dokumentarserie|doku)\b','Kinder':r'\b(?:kinderfilm|kinderserie)\b','Familie':r'\bfamilienfilm\b','Romantik':r'\b(?:liebesfilm|romantik|romantische komödie)\b'}

def key(s):return title_norm.loose(s or '')   # 0.6.273: gleiche Fassung wie portal_sources.title_key
def digest(s):return hashlib.sha256(s.encode()).hexdigest()[:28]
def cleaned(s):return re.sub(r'\s+',' ',SUFFIX.sub('',core.clean(s))).strip(' -')
def special(row):
    m=SPECIAL.search(str(row.get('title',''))+' '+str(row.get('topic','')))
    return ('Gebärdensprache' if m and re.search(r'(?i)gebär|DGS',m.group()) else 'Audiodeskription') if m else ''
def links(row):
    out=[]
    for field,label,q in [('url_video_hd','HD',720),('url_video','Standard',480),('url_video_low','Klein',240)]:
        url=row.get(field)
        if url and url not in [x['url'] for x in out]:
            match=re.search(r'(?i)(2160|1080|720|480|360)p\b',url);height=int(match.group(1)) if match else 0
            out.append({'url':url,'quality':label,'height_hint':height,'supported':not re.search(r'(?i)\.(?:m3u8|mpd)(?:\?|$)',url),'score':height or q})
    return sorted(out,key=lambda x:(x['supported'],x['score']),reverse=True)
def ranking(row):
    l=links(row)
    return (0 if special(row) else 1000000)+(100000 if l and l[0]['supported'] else 0)+(l[0]['score'] if l else 0)

# 0.6.78 (Mac-Abfrage K12, 21.11.2026): SWR/WDR „Planet Schule“ files every programme under the portal topic
# "planet schule"; the title is "<Folgentitel> · <Reihe>" (also "⋅"). 182 of 200 sampled offers carry the series
# that way ("Achtung! Experiment", "Big Cities", "total phänomenal", "Knietzsche, der kleinste Philosoph der Welt").
PORTAL_TOPICS={'planet schule'}
PORTAL_SEPARATOR=re.compile(r'\s+[·⋅•]\s+')
def portal_series(topic,title):
    """(episode title, series) for an offer of a school/education portal titled "<Folge> · <Reihe>", else None."""
    if key(topic) not in PORTAL_TOPICS:return None
    parts=PORTAL_SEPARATOR.split(str(title or ''))
    if len(parts)<2:return None
    series=parts[-1].strip(' -');episode=' · '.join(parts[:-1]).strip(' -')
    if not (2<=len(series)<=80) or not episode or key(series)==key(topic):return None
    return episode,series

def portal_identity(m,topic=''):
    """0.6.84: a series identity that is only the portal („planet schule“ ARD Mediathek, TVDB „Planet Schule“).
    0.6.87: or a subject word that is the offer's topic (IMDb series „Doku“ for the ZDF topic „Doku“)."""
    if not m or m.get('kind')!='series':return False
    name=key(m.get('title'))
    if name in PORTAL_TOPICS:return True
    if name not in TEMPLATE_GENERIC:return False
    # 0.6.118 (Mac-Prüfung 0.6.117: 1.045 Fußball-/Skibeiträge mit der ZDF-Seite „Schwimmen“ als Serie): a subject
    # word is no programme identity under any topic unless IMDb or TVDB know it as a series. A sport may be a real
    # series („Formel 1“, TVDB 387219); a subject word named like the topic stays excluded even then (IMDb „Doku“, 0.6.87).
    if not database_series(m):return True
    return name not in _metadata.SPORT_WORDS and bool(topic) and name==key(topic)

def database_series(m):
    """0.6.118: True if IMDb or TVDB know the identity as a series (an IMDb tt-ID or a TVDB reference)."""
    m=m or {}
    if str(m.get('imdb_id') or '').startswith('tt'):return True
    if m.get('provider') in ('TVDB','OMDb','IMDb Offline') and m.get('reference_id'):return True
    return bool(m.get('tvdb_id'))

def template_topic(topic,title=''):
    """0.6.84: True if a series template may be learned or used for this topic.

    Mac-Prüfung 0.6.82: the template learned for the topic „planet schule“ (ARD Mediathek, the portal) gave every
    re-recognised work under that topic the portal identity again within seconds (series_template_candidate), and
    propagate_series carried it to all works of the Reihe („Natur nah“: 99 works). A portal or section topic
    names no series; an offer titled „<Folge> · <Reihe>“ names its own."""
    import metadata
    if not topic or key(topic) in PORTAL_TOPICS or key(topic) in TEMPLATE_GENERIC or metadata.generic_topic(topic):return False
    return not portal_series(topic,title)

# 0.6.86 (Diagnose MacBook Air 22.11.2026, 0.6.85): templates „Sport“ and „Masterclass“ – subjects, not series
# („Lisy Christl – Masterclass Kostümbild …“ belongs to the film). Single words naming a subject or a kind of
# programme are never learned as a series template; real one-word Sendungen („Puls“, „Bounce“) stay possible.
TEMPLATE_GENERIC={'sport','sports','masterclass','kultur','wissen','geschichte','gesellschaft','unterhaltung','comedy',
    'kabarett','satire','konzert','konzerte','interview','interviews','talk','doku','dokus','dokumentation','dokumentationen',
    'reportage','reportagen','nachrichten','news','magazin','magazine','kinder','familie','ratgeber','verbraucher',
    'gesundheit','wirtschaft','religion','sendungen','videos','clips','highlights','extras','bonus','trailer','shorts',
    'wissenschaft','technik','digital','umwelt','klima','literatur','theater','oper','tanz','kunst','architektur','essen',
    'kochen','garten','reisen','dokumentarfilm','dokumentarfilme','kurzfilm','kurzfilme','spielfilme','fernsehfilme','europa'}
import metadata as _metadata
TEMPLATE_GENERIC|=_metadata.SPORT_WORDS   # 0.6.117: „Schwimmen“ (Air 23.11.2026, 1.144 Werke)

def generic_identity_works(c,after='',limit=500):
    """0.6.86: identified works whose series identity is a subject word (template „Sport“).
    0.6.118 (Mac-Prüfung 0.6.117): whatever their topic („Schwimmen“ on Fußball/Ski offers), but never an identity
    IMDb or TVDB know as a series („Formel 1“, TVDB 387219) – those rows are left out.
    0.6.117 also reset Wikidata-only Sendungen named like their topic (Tell-Star, Cinema Strikes Back, Berichte vom Tage):
    that pass is gone, they are real programmes. Read only; (rows with best offer payload, last id or None)."""
    marks=','.join('?'*len(TEMPLATE_GENERIC))
    rows=c.execute("""SELECT w.*,(SELECT o.payload FROM offers o WHERE o.work_id=w.id AND o.active=1 ORDER BY o.rank DESC LIMIT 1) payload
        FROM works w WHERE w.id>? AND w.state='identified' AND w.kind='series' AND lower(w.title) IN (%s)
        ORDER BY w.id LIMIT ?"""%marks,(after,*sorted(TEMPLATE_GENERIC),limit)).fetchall()
    last=rows[-1]['id'] if rows else None
    keep=[]
    for row in rows:
        try:m=json.loads(row['meta'] or '{}')
        except (TypeError,ValueError):continue
        if portal_identity(dict(m,kind='series',title=row['title']),row['topic']):keep.append(row)
    return keep,last

UNDO_GENERIC_REASON='Thema ist keine Serie (%s); neu erkennen (0.6.87)'
def undo_generic_reset_works(c,shows,after=0,limit=500):
    """0.6.118: works 0.6.117 reset as „Thema ist keine Serie“ although their name is a real programme (Tell-Star,
    Formel 1, Sonntagsmärchen; generic_templates_v06117 'shows'). Read only; (rows, last id or None)."""
    titles=[t for t in shows if key(t) not in TEMPLATE_GENERIC or key(t) in REAL_SPORT_SERIES]
    if not titles:return [],None
    reasons=[UNDO_GENERIC_REASON%t for t in titles]
    marks=','.join('?'*len(reasons))
    rows=c.execute("""SELECT id,state,meta FROM works WHERE id>? AND state IN ('pending','retry','review','format')
        AND json_extract(meta,'$.reason') IN (%s) ORDER BY id LIMIT ?"""%marks,(after,*reasons,limit)).fetchall()
    return rows,(rows[-1]['id'] if rows else None)
# Sports words that are also real series at IMDb/TVDB; a reset under such a name is undone (it is recognised again).
REAL_SPORT_SERIES={'formel 1','formel e'}

def drop_portal_templates(c):
    """0.6.84: forget templates learned for a portal/section topic or with a portal identity (returns count)."""
    gone=0
    for topic,provider,ref,meta in c.execute('SELECT topic,provider,reference,meta FROM series_templates').fetchall():
        try:m=json.loads(meta or '{}')
        except (TypeError,ValueError):m={}
        if not template_topic(topic) or portal_identity(m,topic):
            gone+=c.execute('DELETE FROM series_templates WHERE topic=? AND provider=? AND reference=?',(topic,provider,ref)).rowcount
    return gone

def portal_reseed(c,limit=500,after=''):
    """0.6.78, once (see PORTAL_TOPICS): automatic works of a portal topic whose series is in the title are
    recognised again from the sender data. User decisions, matches and confirmed episodes stay.
    Returns (changed, last id or None)."""
    # 0.6.85 (Mac-Prüfung 0.6.84): also works whose identity is the portal under another or an empty topic
    # („Sarah Baatout … · Women of Science“ TVDB 461332 matched, „Rafik Schami · Der Erzähler“ ARD „Planet Schule“).
    marks=','.join('?'*len(PORTAL_TOPICS))
    rows=c.execute("""SELECT * FROM works WHERE id>? AND (lower(topic) IN (%s) OR lower(title) IN (%s)) ORDER BY id LIMIT ?"""
                   %(marks,marks),(after,*sorted(PORTAL_TOPICS),*sorted(PORTAL_TOPICS),limit)).fetchall()
    changed=0
    for row in rows:
        # 0.6.81 (Mac-Prüfung 0.6.78: 15 Werke „Das kleine 1x1 der Artenkunde“ blieben „Planet Schule“): an automatic
        # match whose identity is the portal itself is no match of the programme; a user's choice ('manual') stays.
        portal=key(row['title']) in PORTAL_TOPICS
        if row['state']=='matched' and portal:pass
        elif row['state'] not in ('pending','retry','review','identified','format'):continue
        try:m=json.loads(row['meta'] or '{}')
        except (TypeError,ValueError):continue
        if m.get('scan_requested'):continue
        # 0.6.82 (Mac-Prüfung 0.6.81): an episode "confirmed" against the portal itself (TVDB „Planet Schule“) or a
        # contribution of the Sendung „planet schule“ (ARD Mediathek) is no evidence for the programme.
        if m.get('episode_verified') and not portal:continue
        if row['state']=='format' and not portal and m.get('format_grouping') not in ('single','contribution','part',None):continue
        source=best_source(c,row['id'])
        if not source:continue
        if portal and key(source.get('topic') or row['topic']) not in PORTAL_TOPICS:
            source=dict(source,topic=next(iter(PORTAL_TOPICS)))      # read the title as the portal names it
        if not portal_series(source.get('topic') or row['topic'],cleaned(source.get('title'))):
            # 0.6.92 (Mac-Prüfung 0.6.87, echter Bestand): „Religionen der Welt: …“ without „·“ stayed a contribution
            # of the Sendung „planet schule“. Such a filing is recognised again from the work's own title; an ARD
            # identification without a series in the title stays (0.6.85, Mac-Prüfung 0.6.87: 113 such, accepted).
            if not portal or row['state']!='format':continue
        fresh=seed(source)
        if key(fresh.get('title')) in PORTAL_TOPICS:
            fresh.update(kind='unknown',title=cleaned(source.get('title')) or row['title'],episode_title='')
        if row['kind']=='series' and key(row['title'])==key(fresh['title']):continue
        fresh['reason']='Reihe aus dem Titel (Planet Schule); neu erkennen'
        changed+=c.execute("UPDATE works SET title=?,kind=?,show_key=?,meta=?,state='pending',next_try=0,attempts=0 WHERE id=?",
                           (fresh['title'],fresh['kind'],showkey(fresh),json.dumps(fresh),row['id'])).rowcount
    return changed,(rows[-1]['id'] if rows else None)

SHORT_FILM=re.compile(r'(?i)\b(?:kurzfilm\w*|short|animationsfilm\w*|trickfilm\w*)\b')
FILM_SHORTEST=1200
FILM_FEATURE=60*60   # 0.6.125: Spielfilmlänge
NUMBERED_EPISODE=re.compile(r'^\s*\d{1,3}\.\s+(?!(?:Jänner|Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)\b)\S',re.I)
SERIES_PARTS=re.compile(r'\(\s*(\d{1,3})\s*/\s*(\d{1,3})\s*\)')
PIPE_EPISODE=re.compile(r'^\s*(.+?)\s+\|\s+(.+?)\s*(?:\(\s*\d{1,3}\s*\))?\s*$')

def pipe_episode(title,topic):
    """0.6.234: „Folgentitel | Reihe“ (ZDF/MediathekView: „Der letzte Wille | Brokenwood – Mord in Neuseeland“, „Tödliche Niederlage
    | Brokenwood – Mord in Neuseeland (5)“), wobei die Reihe das Thema des Angebots ist (Schreibweise und Zähler egal) und das
    Thema eine Sendung, keine Rubrik – eine Folge dieser Reihe, kein eigener Film. Reihenfilme (Tatort …) bleiben über
    mark_series_films in der Filmliste."""
    import metadata
    m=PIPE_EPISODE.match(str(title or ''))
    if not m or not topic or metadata.generic_topic(topic):return False
    reihe=key(m.group(2));episode=key(m.group(1))
    return bool(reihe) and reihe==key(topic) and bool(episode) and episode!=reihe

PIPE_SERIES_MIN=3   # erkannte Serienwerke der Reihe mit Datenbank-Kennung

def pipe_series(c,topic,cache=None):
    """0.6.235 (BEFUND-06234: 0.6.234 nahm mit pipe_episode auch echte Reihenfilme aus der Filmliste – „Der rote Regen | Toni Costa –
    Kommissar auf Ibiza“, „Ein Baby für alle | Neu in unserer Familie (1)“, „Geschäft mit dem Tod | Der Bremerhaven-Krimi“, „Prime Time
    | Ein Fall für Annika Bengtzon“): „Folgentitel | Reihe“ ist nur dann eine Folge, wenn die Reihe als Serie belegt ist –
    ≥ PIPE_SERIES_MIN erkannte Serienwerke dieses Namens mit Datenbank-Kennung (Brokenwood: IMDb tt3640276; Reihenfilm-Markierung
    egal, 0.6.236) und kein Werk des Themas schon als Film erkannt. Auch „LOVEMOBIL … | STRG_F“ (Folge der Reportagereihe) zählt."""
    k=key(topic)
    if cache is not None and k in cache:return cache[k]
    first=str(topic or '').strip()[:4]
    n=0
    for title,meta in c.execute("""SELECT title,meta FROM works WHERE kind='series' AND state IN ('identified','matched','manual')
            AND substr(title,1,4)=? AND json_valid(meta)""",(first,)):
        if key(title)!=k:continue
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        # 0.6.236 (BEFUND-06235): keine Reihenfilm-Sperre – Brokenwood-Folgen in Spielfilmlänge tragen selbst series_film/reihe_episode;
        # echte Reihenfilme (Toni Costa, Bremerhaven-Krimi) haben keine erkannten Serienwerke oder schon ein erkanntes Film-Werk
        if m.get('provider') in DATABASE_SERIES_PROVIDERS and m.get('reference_id'):n+=1
    ok=n>=PIPE_SERIES_MIN
    if ok and c.execute("""SELECT 1 FROM works w JOIN offers o ON o.work_id=w.id WHERE w.kind='movie'
            AND w.state IN ('identified','matched','manual') AND json_valid(o.payload) AND json_extract(o.payload,'$.topic')=? LIMIT 1""",
            (topic,)).fetchone():ok=False
    if cache is not None:cache[k]=ok
    return ok

PIPE_EPISODE_REASON='Folge der Serie (Titel „Folge | Reihe“, Reihe als Serie belegt); neu einordnen (0.6.235)'

def reseed_pipe_episodes(c,after='',limit=500,cache=None):
    """0.6.235: offene Film-Werke „Folgentitel | Reihe“ unter dem Thema einer belegten Serie (pipe_series) werden als Folge dieser
    Serie neu erkannt (Art Serie, Titel = Reihe, Folgentitel bleibt). Nur diese Werke – keine anderen Film-Regeln. Läuft bei jedem
    Format-Durchgang (neue Angebote kommen mit Filmwort als Film an). Returns (changed, samples, last id)."""
    cache={} if cache is None else cache
    rows=c.execute("""SELECT * FROM works WHERE id>? AND kind='movie' AND state IN ('pending','retry','review') AND title LIKE '% | %'
        ORDER BY id LIMIT ?""",(after,limit)).fetchall()
    changed=0;samples=[]
    for row in rows:
        try:m=json.loads(row['meta'] or '{}')
        except (TypeError,ValueError):continue
        if m.get('scan_requested'):continue
        source=best_source(c,row['id'])
        if not source:continue
        title=str(source.get('title') or '');topic=str(source.get('topic') or row['topic'] or '')
        if not pipe_episode(title,topic) or not pipe_series(c,topic,cache):continue
        fresh=seed(source,shape=False)
        part=PIPE_EPISODE.match(title)
        fresh.update(kind='series',title=cleaned(topic),year=None,episode_title=part.group(1).strip() if part else title,reason=PIPE_EPISODE_REASON)
        if c.execute("""UPDATE works SET title=?,kind='series',show_key=?,meta=?,state='pending',attempts=0,next_try=0
                WHERE id=? AND state IN ('pending','retry','review')""",(fresh['title'],showkey(fresh),json.dumps(fresh),row['id'])).rowcount:
            changed+=1
            if len(samples)<20:samples.append(title[:80])
    return changed,samples,(rows[-1]['id'] if rows else None)

def film_shaped(row,title,topic,desc):
    """0.6.123 (Björn 23.11.2026, Bildschirmfoto „Filme > Unbekannt“): a film word in the broadcaster's text made
    „10 vor 10 vom 02.06.2022“ (25 min), „18.00 Uhr (22.01.2019)“, „67. Nordische Filmtage starten in Lübeck“ (4 min)
    and „11er Haus (4/5)“ films. A dated edition, a numbered part or a video under 20 minutes (unless it is called a
    short film) is no film; such a work stays of unknown kind and the Sendung rules file it."""
    import metadata
    if DATED.search(title) or DATED_DAY.search(title):return False
    try:duration=int(row.get('duration') or 0)
    except (TypeError,ValueError):duration=0
    # 0.6.125 (Mac-Prüfung 0.6.123: 489 Werke umgestuft, 244 davon ab 80 min – „Der Amsterdam-Krimi (2)“,
    # „Wo ist Anne Frank – Teil 1/2“, Löwenzahn- und Bullerbü-Filme): from feature length on a numbered part is a
    # film of a film series; only a dated edition is no film.
    # 0.6.132 (Diagnose Air 0.6.131: 56 zurückgeholte „Filme“ waren alle Folgen von Krimireihen – „Brokenwood (7/20)“,
    # „Rebecka Martinsson (02/08)“, „Inspector Mathias (3/9)“ – und blieben als Film ohne Kandidat „prüfen“): a part
    # n of m with m ≥ 3 is an episode of a series at any length; two-parters („Teil 1/2“, „(2)“) may still be films.
    parts=SERIES_PARTS.search(title)
    if parts and int(parts.group(2))>=3:return False
    if duration>=FILM_FEATURE:return True
    # 0.6.213 (Björn 1.12.2026, „ARD, ZDF & Co. → Filme“: „22. Rikkis Geheimnis“ aus „H2O - Plötzlich Meerjungfrau“, 23 min):
    # „NN. Titel“ unter dem Namen einer Sendung ist eine Folge dieser Sendung, kein Film. Unter Film-Rubriken
    # („Filme“, „Fernsehfilm“, „Filme in der ARD“) bleibt es ein Film (KiKA „1. Der Aufbruch“ …).
    if NUMBERED_EPISODE.match(title) and topic and key(topic)!=key(title) and not metadata.generic_topic(topic):
        import broadcaster
        if not broadcaster.CONTAINER.search(topic):return False
    if EDITION_NUMBERING.search(title) or metadata.PART.search(title):return False
    if 0<duration<FILM_SHORTEST and not SHORT_FILM.search(' '.join((title,topic,desc[:200]))):return False
    return True

def seed(row,shape=True):
    title=cleaned(row.get('title'));topic=cleaned(row.get('topic'));desc=core.clean(row.get('description',''));m=core.identify({**row,'title':title})
    ep=EP.search(title);reihe=portal_series(topic,title)
    if m['kind']=='series' and topic and not ep and key(m['title'])==key(topic):
        # 0.6.87: core.identify names the topic as series when the text says „Serie“; a subject or section topic
        # („Doku“, „Sport“, „Serien“) is no series – the numbered part of the title may be one.
        import metadata
        if metadata.generic_topic(topic):
            part=metadata.part_series(title)
            if part and not metadata.generic_topic(part):m.update(title=part)
            else:m.update(kind='unknown',title=title,episode_title='')
    if reihe:
        # 0.6.78: Planet Schule names the series after the dot ("Das schnelle Pendel · Achtung! Experiment").
        m.update(kind='series',year=None,title=reihe[1],episode_title=reihe[0])
        if ep:
            nums=[int(x) for x in ep.groups() if x is not None]
            m.update(season=nums[0],episode=nums[1])
    elif ep:
        nums=[int(x) for x in ep.groups() if x is not None]
        m.update(kind='series',year=None,season=nums[0],episode=nums[1],title=topic or EP.sub('',title).strip(' ()-'),episode_title=title)
    elif key(topic) in ('tatort','polizeiruf 110'):m.update(kind='series',title=topic,episode_title=title,year=None)
    if m['kind']=='unknown':
        intro=topic+' '+re.sub(r'(?i)\b(?:drama|thriller|western)\b','',desc[:220])
        if re.search(r'(?i)\b(?:spielfilm|fernsehfilm|komödie|thriller|drama|western|liebesfilm|dokumentarfilm)\b',intro):m['kind']='movie'
        elif re.search(r'(?i)\b(?:serie|serien|sitcom|dokumentarserie|fernsehserie|krimiserie)\b',intro):
            import metadata
            if topic and metadata.generic_topic(topic):
                # 0.6.49: "Fernsehfilme und Serien - Serien" (SRF, 830 works), "Serie e fiction - Serie" (ARTE) name
                # a section, not the series: 4,600 checks in one afternoon for the section name found nothing.
                part=metadata.part_series(title)
                if part and not metadata.generic_topic(part):m.update(kind='series',title=part,episode_title=title)
            else:m.update(kind='series',title=topic or title,episode_title=title)
        elif re.search(r'(?i)\b(?:nachrichten|tagesschau|wetter|sportstudio|trailer|teaser|podcast|pressekonferenz|tagesthemen|gottesdienst|magazin)\b',topic+' '+title):m['kind']='other'
    if re.search(r'(?i)^\s*(?:trailer|teaser|vorschau)\b',title):m.update(kind='other',title=title,year=None,season=None,episode=None)
    if shape and m['kind']=='movie' and not film_shaped(row,title,topic,desc):m.update(kind='unknown',title=title,year=None)
    if m['kind']=='movie' and not m.get('year'):
        y=re.search(r'\((19\d{2}|20\d{2})\)$',title)
        if y:m.update(year=int(y.group(1)),title=title[:y.start()].strip())
    genre_hint=topic
    # Narrative words such as 'Drama beim Fußball' are not genre labels.
    if re.match(r'(?i)^(?:Drama|Thriller|Komödie|Dokumentarfilm|Krimi|Science-Fiction|Fantasy|Animation)\s*(?:[.,|:·]|(?:Deutschland|Frankreich|USA|Großbritannien|Österreich|Schweiz)\b|(?:19|20)\d{2}\b)',desc):genre_hint+=' '+desc[:100]
    m['genres']=[g for g,rx in GENRES.items() if re.search(rx,genre_hint,re.I)]
    m.update(genre_source='Senderhinweis' if m['genres'] else 'Unbekannt',title=cleaned(m['title']),episode_title=cleaned(m.get('episode_title','')))
    import video_causality
    role=video_causality.explicit_format(row)
    if role:
        # Keep the programme name as a relation, not as a verified full episode.
        if topic:m['related_series_title']=topic
        m.update(role,kind='other',title=title,episode_verified=False,
                 season=None,episode=None,episode_reference_id=None)
    return m

def mark_explicit_extra(c,w,source):
    """Safely repair an earlier automatic series recognition of a trailer/clip.

    Only provisional automatic states may change. Never undo a user decision
    or replace a verified downloaded episode without review.
    """
    if not w or w['state'] in ('manual','matched'):return False
    import video_causality
    role=video_causality.explicit_format(source)
    if not role:return False
    m=json.loads(w['meta'] or '{}')
    if source.get('topic'):m['related_series_title']=source['topic']
    m.update(role,kind='other',title=cleaned(source.get('title')) or m['title'],
             episode_verified=False,season=None,episode=None,episode_reference_id=None,
             reason='Kurzformat ausdrücklich im Sendertitel gekennzeichnet; keine vollständige Folge')
    c.execute("""UPDATE works SET title=?,kind='other',show_key=?,meta=?,state='format',
        next_try=0 WHERE id=?""",(m['title'],showkey(m),json.dumps(m),w['id']))
    return True


def origin_meta(c,row,families=None):
    """Seed metadata of an offer as on import (including a unique series template) and the template used.
    0.6.223 (R1/R2): no template of a broadcaster family foreign to the offer's channel. families: cache dict, or False for
    offers already known (their work exists; skips the check on every import)."""
    m=seed(row);template=None
    if m['kind'] in ('unknown','series') and 300<=int(row.get('duration') or 0)<=3900 and template_topic(row.get('topic'),cleaned(row.get('title'))):
        options=c.execute('SELECT meta FROM series_templates WHERE topic=? LIMIT 2',(key(row.get('topic')),)).fetchall()
        if len(options)==1:template=json.loads(options[0][0])
        if template and families is not False and foreign_to_identity(c,row.get('channel'),template,families):template=None
        if template and short_name_conflict(template,row):template=None      # 0.6.248 (BEFUND-06247)
    if template and not m.get('video_role'):
        m.update(kind='series',episode_title=m.get('episode_title') or row['title'])
        for k in ('title','year','provider','reference_id','poster','genres','genre_source','reference_runtime_seconds'):m[k]=template.get(k)
        m['genres']=normalized_genres(m.get('genres'))
    return m,template


def defer_sender_siblings(c,topic,work_id,providers,until):
    """0.6.89: works of the same Reihe (topic) that wait only for the same broadcaster wait until its allowance
    renews (``until``, spread over 30 min) instead of asking again one by one. Works never checked and works
    with other open providers stay as they are. Returns the number postponed."""
    if not topic or not providers:return 0
    marks=','.join('?'*len(providers))
    return max(0,c.execute("""UPDATE works SET next_try=?+abs(random())%1800 WHERE topic=? AND id!=? AND state='retry' AND next_try<?
        AND json_type(meta,'$.deferred_providers')='array'
        AND NOT EXISTS(SELECT 1 FROM json_each(works.meta,'$.deferred_providers') d WHERE d.value NOT IN ("""+marks+"""))
        AND COALESCE(json_array_length(meta,'$.metadata_warnings'),0)=0""",
        (float(until),topic,work_id,float(until),*providers)).rowcount)

def series_template_candidate(c,row,source):
    """Get a uniquely verified series identity already learned from another episode.

    Never transfer another episode's season/number, verification flag or description.
    """
    topic=source.get('topic') or ''
    if row['kind'] not in ('unknown','series') or not topic:return None
    import video_causality
    if video_causality.explicit_format(source):return None
    if not 300<=int(source.get('duration') or 0)<=3900:return None
    if key(topic)==key(source.get('title')):return None
    if not template_topic(topic,cleaned(source.get('title'))):return None
    templates=c.execute('SELECT meta FROM series_templates WHERE topic=? LIMIT 2',(key(topic),)).fetchall()
    if len(templates)!=1:return None
    known=json.loads(templates[0][0])
    if known.get('kind')!='series' or key(known.get('title'))!=key(topic):return None
    if not known.get('reference_id') or not known.get('provider'):return None
    if foreign_to_identity(c,source.get('channel'),known):return None     # 0.6.223 (R1/R2)
    if short_name_conflict(known,source):return None     # 0.6.248 (BEFUND-06247: DW „Deutschland“ kam über die Vorlage zurück)
    own=json.loads(row['meta'])
    if own.get('year') and known.get('year') and own['year']!=known['year']:return None
    for k in ('title','year','provider','reference_id','poster','genres','genre_source','show_description','reference_runtime_seconds'):
        if k in known:own[k]=known[k]
    own['kind']='series'
    own['episode_title']=own.get('episode_title') or source.get('title') or ''
    # Only one known series identity is shared; episode evidence remains offer-specific.
    own['episode_verified']=False
    own.pop('episode_reference_id',None)
    own['reason']='Serienidentität aus bereits bestätigter Folge übernommen; Episode noch zu prüfen'
    return own

def origin_ids(c,work_id):
    """Work IDs the offers of a (possibly merged) work had on import; the same on every instance."""
    out=set()
    for (payload,) in c.execute('SELECT payload FROM offers WHERE work_id=?',(work_id,)).fetchall():
        row=json.loads(payload)
        try:out.add(identity(row,origin_meta(c,row)[0]))
        except (KeyError,TypeError,ValueError):continue
    return sorted(out) or [work_id]

def identity(row,m):
    base=m['kind']+'|'+key(m['title'])+'|'+str(m.get('year') or '?')
    if m['kind']=='series':
        ep='s%s-e%s'%(m['season'],m['episode']) if m.get('season') is not None and m.get('episode') is not None else key(m.get('episode_title') or row['title'])
        return digest(base+'|'+ep)
    if m.get('year'):return digest(base)
    desc=key(row.get('description'))[:180]
    evidence=desc if len(desc)>45 else str(row.get('url_website') or row.get('url_video') or row.get('_id'))
    return digest(base+'|'+evidence)
def showkey(m):return digest(key(m['title'])+'|'+str(m.get('year') or '?')) if m['kind']=='series' else ''
def set_state(c,k,v):c.execute('INSERT OR REPLACE INTO catalog_state VALUES(?,?)',(k,json.dumps(v)))
def get_state(c,k,default=None):
    r=c.execute('SELECT value FROM catalog_state WHERE key=?',(k,)).fetchone();return json.loads(r[0]) if r else default

def ingest(c,rows,seen=None):
    seen=time.time() if seen is None else seen;ids=[];families={}
    for raw in rows:
        row=dict(raw)
        if not links(row) or not row.get('title'):continue
        oid=digest(str(row.get('channel'))+'|'+str(row.get('url_video') or row.get('url_video_hd') or row.get('url_website'))+'|'+row['title']);row['_id']=oid
        old=c.execute('SELECT work_id FROM offers WHERE id=?',(oid,)).fetchone()
        m,template=origin_meta(c,row,False if old else families)
        wid=old[0] if old else identity(row,m)
        cur=c.execute('INSERT OR IGNORE INTO works(id,title,kind,year,show_key,meta,updated) VALUES(?,?,?,?,?,?,?)',(wid,m['title'],m['kind'],m.get('year'),showkey(m),json.dumps(m),seen))
        if cur.rowcount:update_film_hint(c,wid,m,row)
        c.execute('UPDATE works SET topic=? WHERE id=?',(row.get('topic',''),wid))
        if cur.rowcount:
            if m.get('video_role'):
                # Distinct extra, neither a series episode nor a movie match.
                c.execute("UPDATE works SET state='format' WHERE id=?",(wid,))
            elif template:c.execute("UPDATE works SET state='identified' WHERE id=?",(wid,))
            for genre in m['genres']:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,genre))
        if str(row.get('topic') or '').strip() in LIVE_TOPICS:mark_live(c,wid)
        c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,special=excluded.special,rank=excluded.rank,seen=excluded.seen,active=1',(oid,wid,json.dumps(row),special(row),ranking(row),seen));ids.append(oid)
        c.execute("UPDATE episode_queue SET next_try=? WHERE work_id=? AND last_outcome='no_offer'",(seen,wid))   # 0.6.279 N2
    return ids

LIVE_TOPICS=('Livestream','Livestreams','livestream','LIVESTREAM','Live-Stream')

def mark_live(c,wid=None):
    """Broadcaster live streams (topic "Livestream", 0.5.50) are no works: shown in the Live-TV tab,
    never sent to TMDB/TVDB/IMDb. Manual and confirmed decisions stay untouched."""
    sql=("UPDATE works SET kind='other',state='format',next_try=0,meta=json_set(COALESCE(NULLIF(meta,''),'{}'),"
         "'$.kind','other','$.live',json('true'),'$.reason','Livestream des Senders; erscheint im Reiter Live-TV und wird nicht abgeglichen.') "
         "WHERE topic IN (%s) AND state NOT IN ('manual','matched','format')"%','.join('?'*len(LIVE_TOPICS)))
    args=list(LIVE_TOPICS)
    if wid is not None:sql+=' AND id=?';args.append(wid)
    return c.execute(sql,args).rowcount

def begin_snapshot(c):
    """Collect feed IDs separately: an interrupted import must never retire existing offers."""
    c.execute('DELETE FROM scan_seen')

def ingest_incremental(c,rows,seen,changes):
    """Only changed/new offers need full seed, classification and payload writes.

    Stable IDs use channel, primary media URL and title exactly as in ingest().
    Identical offers are recorded in scan_seen without rewriting works or offers.
    """
    dirty=get_state(c,'format_cursor')=='complete'
    for row in rows:
        if not links(row) or not row.get('title'):continue
        oid=digest(str(row.get('channel'))+'|'+str(row.get('url_video') or row.get('url_video_hd') or row.get('url_website'))+'|'+row['title'])
        payload=json.dumps({**row,'_id':oid})
        old=c.execute('SELECT payload,active FROM offers WHERE id=?',(oid,)).fetchone()
        c.execute('INSERT OR IGNORE INTO scan_seen VALUES(?)',(oid,))
        if old and old['payload']==payload:
            category='unchanged' if old['active'] else 'reactivated'
            changes[category]=changes.get(category,0)+1
            continue
        if old:category='changed' if old['active'] else 'reactivated'
        else:category='added'
        changes[category]=changes.get(category,0)+1
        ingest(c,[row],seen)
        if dirty:
            c.execute('INSERT OR IGNORE INTO format_dirty SELECT work_id FROM offers WHERE id=?',(oid,))

def finish_snapshot(c,seen,changes):
    """Deactivate missing IDs only after the complete list was parsed successfully."""
    changes=dict(changes)
    retired=c.execute('UPDATE offers SET active=0 WHERE active=1 AND NOT EXISTS(SELECT 1 FROM scan_seen s WHERE s.id=offers.id)')
    changes['removed']=retired.rowcount
    c.execute('UPDATE offers SET active=1,seen=? WHERE active=0 AND EXISTS(SELECT 1 FROM scan_seen s WHERE s.id=offers.id)',(seen,))
    c.execute('DELETE FROM scan_seen')
    changes.update({k:v for k,v in episode_queue_offers(c).items() if v})   # nur wenn etwas ruht/zurückkommt
    set_state(c,'last_import_diff',changes)
    return changes

# 0.6.279 (Diagnose 0.6.266 M4, N2): fällige Einträge der Folgen-Schlange, deren Werk kein aktives Angebot mehr hat, nimmt kein
# Arbeiter (pick verlangt ein aktives Angebot) und nichts räumte sie weg – 6.152 „fällig“, aber nirgends gezählt. Sie ruhen jetzt
# als 'no_offer' und werden wieder fällig, sobald ein Angebot des Werks zurückkommt (Import oder ingest).
EPISODE_NO_OFFER_REST=365*86400

def episode_queue_offers(c,now=None):
    """Fällige Einträge ohne aktives Angebot ruhen lassen, ruhende mit Angebot wieder einplanen. Returns Zähler."""
    now=time.time() if now is None else now
    parked=c.execute("""UPDATE episode_queue SET last_outcome='no_offer',next_try=? WHERE next_try<=? AND last_outcome!='no_offer'
        AND NOT EXISTS(SELECT 1 FROM offers o WHERE o.work_id=episode_queue.work_id AND o.active=1)""",(now+EPISODE_NO_OFFER_REST,now)).rowcount
    back=c.execute("""UPDATE episode_queue SET next_try=? WHERE last_outcome='no_offer' AND next_try>?
        AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=episode_queue.work_id AND o.active=1)""",(now,now)).rowcount
    return {'episode_queue_parked':parked,'episode_queue_back':back}

def offer_expiry(c,oid):
    r=c.execute('SELECT available_until,source,checked FROM offer_availability WHERE offer_id=?',(oid,)).fetchone()
    return {'available_until':r[0],'availability_source':r[1],'availability_checked_at':r[2]} if r and r[0] else {}

def source(c,oid):
    r=c.execute('SELECT payload FROM offers WHERE id=?',(oid,)).fetchone()
    if not r:return None
    row=json.loads(r[0]);row.update(offer_expiry(c,oid));return row

def download_identity(m):
    return canonical(m) or digest(json.dumps([m.get('kind'),key(m.get('title','')),m.get('year'),m.get('season'),m.get('episode')]))

def mark_downloaded(c,job):
    invalidate_listings()
    identities={download_identity(job['metadata'])}
    source_id=job.get('source',{}).get('_id')
    found=c.execute('SELECT work_id FROM offers WHERE id=?',(source_id,)).fetchone()
    if found:identities.add(found[0])
    path=job.get('path') or job.get('target') or ''
    # A stale completed job may be replayed at startup after the user has moved
    # and re-linked the movie. Never replace an existing usable link with an
    # older path that cannot be found. Preserve unavailable references as well
    # until a verified replacement exists.
    from pathlib import Path
    try:valid=bool(path and Path(path).is_file())
    except OSError:valid=False
    for identity in identities:
        previous=c.execute('SELECT path FROM downloaded_items WHERE identity=?',(identity,)).fetchone()
        if previous and previous[0] and previous[0]!=path and not valid:continue
        c.execute('INSERT OR REPLACE INTO downloaded_items VALUES(?,?,?)',(identity,path,time.time()))

def mesh_download_row(c,meta,work_id=None):
    """Latest Verbund download record for a title: by download identity, else by the sender's work IDs."""
    r=c.execute('SELECT * FROM mesh_downloads WHERE key=?',(download_identity(meta),)).fetchone()
    if not r and work_id:r=c.execute('SELECT d.* FROM mesh_download_works w JOIN mesh_downloads d ON d.key=w.key WHERE w.work_id=?',(work_id,)).fetchone()
    return r

def mesh_download(c,meta,work_id=None):
    """Download state of this title on another instance of the Verbund, or None."""
    r=mesh_download_row(c,meta,work_id)
    r=r and (r['node'],r['name'],r['state'],r['until'],r['path'],r['local'])
    if not r or r[0]==get_state(c,'mesh_node_id') or r[2]=='release' or (r[2]=='claim' and r[3]<time.time()):return None
    return {'name':r[1],'state':'loading' if r[2]=='claim' else 'local' if r[5] else 'transfer' if r[4] else 'remote'}

# 0.6.398 (BEFUND-06396 H1: 23 von 273 Kacheln liehen das TVDB-„kein Bild“ …/images/missing/series.jpg; es steht an 12.856
# Werken in 360 Gruppen): das Platzhalterbild zählt überall wie kein Bild – die Anzeige lässt es weg (Buchstaben-Kachel statt
# grauem Einheitsbild), Kacheln leihen es nicht, die Bildsuche speichert es nicht mehr. Gespeicherte Einträge bleiben stehen.
PLACEHOLDER_POSTER='/images/missing/'
def real_poster(url):
    return url if isinstance(url,str) and url and PLACEHOLDER_POSTER not in url else ''
def without_placeholder(meta):
    if isinstance(meta,dict) and meta.get('poster') and not real_poster(meta.get('poster')):
        meta=dict(meta);meta.pop('poster')
    # 0.6.399 (BEFUND-06398: auf 10 Serienseiten noch in den Vorschlägen): auch Vorschläge zeigen ihn nicht
    if isinstance(meta,dict) and any(isinstance(s,dict) and s.get('poster') and not real_poster(s.get('poster')) for s in meta.get('suggestions') or []):
        meta=dict(meta,suggestions=[{k:v for k,v in s.items() if k!='poster'} if isinstance(s,dict) and s.get('poster') and not real_poster(s.get('poster')) else s
                                    for s in meta['suggestions']])
    # 0.6.401 (BEFUND-06399 H3): auch die zurückgestellten Vorschläge (unknown_before.suggestions, 1.390 Werke)
    if isinstance(meta,dict) and isinstance(meta.get('unknown_before'),dict):
        inner=without_placeholder(meta['unknown_before'])
        if inner is not meta['unknown_before']:meta=dict(meta,unknown_before=inner)
    return meta

def item(c,w):
    # A canonical merge may remove a work between listing and the detail query.
    # Treat that as an absent row, never turn a routine refresh into HTTP 500.
    if w is None:return None
    r=c.execute('SELECT * FROM offers WHERE work_id=? ORDER BY active DESC,rank DESC,seen DESC LIMIT 1',(w['id'],)).fetchone()
    if not r:return None
    row=json.loads(r['payload']);row.update(offer_expiry(c,r['id']));count=c.execute('SELECT COUNT(*) FROM offers WHERE work_id=?',(w['id'],)).fetchone()[0]
    saved=c.execute('SELECT path FROM downloaded_items WHERE identity=?',(w['id'],)).fetchone()
    file_state=None
    if saved:
        import local_library
        file_state=local_library.file_state(saved['path'])
    meta=without_placeholder(json.loads(w['meta']))
    import categories
    checked=bool(w['attempts']) or w['state'] in ('matched','manual','identified','review','format')
    # 0.6.5: audio/subtitle languages of all listed versions (regular, OmU, ARTE.FR …) of this work
    versions=[(o['id'],json.loads(o['payload'])) for o in c.execute('SELECT id,payload FROM offers WHERE work_id=? AND active=1 LIMIT 40',(w['id'],))] or [(r['id'],row)]
    import languages
    try:langs=languages.for_mediathek(None,versions,meta)
    except Exception:langs=None
    return {'id':r['id'],'work_id':w['id'],'source':row,'metadata':meta,'categories':categories.classify((),meta.get('genres') or [],checked),'offer_count':count,'languages':langs,'available':bool(r['active']),'state':w['state'],'downloaded':bool(saved),'file_state':file_state,'mesh_download':mesh_download(c,json.loads(w['meta']),w['id']),'special':r['special'],'best':links(row)[0] if links(row) else None,'show_key':w['show_key'],'links':links(row)}

def media_equivalence_key(row,special_kind='',active=True):
    """Exact playable media identity; do not strip signed URL query strings.

    Different accessibility editions, subtitles, timing, channel, or any
    playable rendition are never collapsed just because both say 'ARD HD'.
    """
    media=tuple((field,str(row.get(field) or '')) for field in
                ('url_video','url_video_hd','url_video_low','url_subtitle'))
    if not any(value for field,value in media if field!='url_subtitle'):return None
    return (row.get('channel',''),special_kind,active,int(row.get('duration') or 0),
            media)

def alternatives(c,wid):
    w=c.execute('SELECT * FROM works WHERE id=?',(wid,)).fetchone()
    if not w:raise ValueError('Werk nicht gefunden')
    out=[];by_media={}
    meta=without_placeholder(json.loads(w['meta']))
    for r in c.execute('SELECT * FROM offers WHERE work_id=? ORDER BY active DESC,rank DESC,seen DESC',(wid,)):
        row=json.loads(r['payload']);row.update(offer_expiry(c,r['id']))
        active=bool(r['active'])
        key_=media_equivalence_key(row,r['special'],active)
        if key_ is not None and key_ in by_media:
            entry=out[by_media[key_]]
            entry['same_media_count']+=1
            entry['offer_ids'].append(r['id'])
            continue
        entry={'id':r['id'],'work_id':wid,'source':row,'metadata':meta,
               'special':r['special'],'available':active,'links':links(row),
               'same_media_count':1,'offer_ids':[r['id']]}
        if key_ is not None:by_media[key_]=len(out)
        out.append(entry)
    return out

SHOW_FIELDS=('title','year','kind','provider','reference_id','imdb_id','poster','fanart','genres','genre_source','rating','votes','rating_source','ratings','networks','studios','show_credits','artwork_provider','show_description',
           'sender_audience','film_series','wikipedia_de','wikidata_qid','fs_path')   # 0.6.262: genre_sources
STATE_ORDER={'manual':0,'matched':1,'identified':2,'review':3,'retry':4,'pending':5,'format':6}

def series_credits_from_works(metas,limit=40):
    """Series credits assembled from the works' own cast/directors/writers (0.6.57)."""
    from collections import Counter
    out={}
    for field,cap in (('cast',limit),('directors',8),('writers',8)):
        count=Counter();first={}
        for i,m in enumerate(metas):
            seen=set()
            for p in m.get(field) or []:
                name=' '.join(str((p.get('name') if isinstance(p,dict) else p) or '').split())[:120]
                if not name or name in seen:continue
                seen.add(name);count[name]+=1
                if name not in first:first[name]=(i,{})
                if isinstance(p,dict):
                    for k in ('role','imdb_id'):
                        if isinstance(p.get(k),str) and p[k] and k not in first[name][1]:first[name][1][k]=p[k]
        names=sorted(count,key=lambda n:(-count[n],first[n][0]))[:cap]
        if not names:continue
        if field=='cast':
            out[field]=[{'name':n,**first[n][1]} for n in names]
        else:out[field]=names
    if out:out['source']='works'
    return out

def show_detail(c,show,archive=False,limit=1000):
    """Series page: show-level metadata assembled from its episodes plus all episodes by season.

    Episode descriptions are never used as series description; only a provider series overview
    (show_description) or, for broadcaster series, the Sendereihe text (series_description).
    """
    if not show:raise ValueError('Serie fehlt')
    where='w.show_key=?'+('' if archive else ' AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)')
    rows=c.execute('SELECT w.* FROM works w WHERE '+where,(show,)).fetchall()
    if not rows:raise ValueError('Serie nicht gefunden')
    metas=[(r,without_placeholder(json.loads(r['meta']))) for r in rows]
    ranked=sorted(metas,key=lambda x:(STATE_ORDER.get(x[0]['state'],9),not x[1].get('poster'),not x[1].get('fanart')))
    summary={'show_key':show}
    for field in SHOW_FIELDS:
        for _,m in ranked:
            v=m.get(field)
            if v not in (None,'',[],{}):summary[field]=v;break
    credits=summary.get('show_credits')
    if not isinstance(credits,dict) or not (credits.get('cast') or credits.get('directors')):
        # 0.6.57 (Mac check of 0.6.55, "Der Pass", TMDB 85526): without series credits the page fell silent although
        # the works carry cast and directors. People named in most works come first (regulars before guests).
        fallback=series_credits_from_works([m for _,m in ranked])
        if fallback:summary['show_credits']=fallback
    if not summary.get('show_description'):
        # Broadcaster series carry the Sendereihe text on each episode; the most frequent one wins.
        from collections import Counter
        texts=Counter((m.get('series_description') or '').strip() for _,m in metas);texts.pop('',None)
        if texts:summary['show_description']=texts.most_common(1)[0][0]
    def order(x):
        m=x[1];return (m.get('season') if m.get('season') is not None else 99999,m.get('episode') if m.get('episode') is not None else 99999,m.get('episode_title',''))
    episodes=[];seasons={};channels=set()
    for w,m in sorted(metas,key=order)[:limit]:
        entry=item(c,w)
        if not entry:continue
        entry.update(episodes=1,series_parent=False);episodes.append(entry)
        season=m.get('season') if isinstance(m.get('season'),int) else None
        seasons.setdefault(season,0);seasons[season]+=1
    for (payload,) in c.execute('SELECT o.payload FROM offers o JOIN works w ON w.id=o.work_id WHERE '+where+('' if archive else ' AND o.active=1'),(show,)):
        channel=json.loads(payload).get('channel')
        if channel:channels.add(channel)
    import languages
    summary['languages']=languages.combine([e.get('languages') for e in episodes])   # 0.6.5
    summary.update(state=ranked[0][0]['state'],episode_count=len(rows),downloaded=sum(1 for e in episodes if e['downloaded']),available=sum(1 for e in episodes if e['available']),
                   channels=sorted(channels),seasons=[{'season':k,'episodes':v} for k,v in sorted(seasons.items(),key=lambda kv:(kv[0] is None,kv[0] or 0))],truncated=len(rows)>limit)
    return {'show':summary,'episodes':episodes,'work_ids':[w['id'] for w,_ in ranked[:48]]}

# 0.5.55: grouped catalogue pages from memory. Björn's diagnosis (12.11.2026): /api/catalog took
# 7-31 s on every call (239 times in six hours) because each page grouped and sorted all ~680,000
# works again. The grouped order per filter is now computed once, served from memory and renewed
# in the background (stale-while-revalidate), so paging and returning to the view are immediate.
LISTING_DB=None            # set by the server: context-manager factory for background refreshes
LISTING_TTL=600.0
LISTING_SEARCH_TTL=120.0
LISTING_SLOW=1.5             # seconds: from here on an outdated page is served while it is renewed
_LISTING_MAX=32
_LISTING={}                # key -> {'rows':[(id,episodes)],'built':monotonic,'busy':bool,'used':monotonic}
_LISTING_LOCK=threading.Lock()
_LISTING_BUILD=threading.Lock()   # one heavy aggregation at a time
_LISTING_STATS={'hits':0,'builds':0,'background':0,'last_seconds':0.0,'restored':0,'pending':0}
# 0.5.57: the slow aggregations survive a restart. Björn (12.11.2026): after the start the
# catalogues took very long. Every start grouped the whole catalogue again before the first
# page could be shown. The last result is now read from this file, shown at once and renewed
# in the background.
LISTING_FILE=None          # set by the server through load_listings()
LISTING_WAIT=0.6           # seconds a caller with wait=False gives a first aggregation
_LISTING_KEEP=6
_LISTING_QUEUED={}         # key -> Event, first aggregations running in the background
_LISTING_FAILED={}         # key -> (monotonic, exception) of a failed background aggregation
# 0.6.167 (Mac-Prüfung 0.6.165/0.6.166, Heidi: nach Sperren und Zurücknehmen blieb die Reihe bis zu 10 min bzw. bis zum
# Neustart weg; HEIDI-EINGRENZUNG-06166): eine Aggregation, die VOR invalidate_listings() begann (während der Sperre),
# speicherte ihr Ergebnis danach als frisch – LISTING_TTL lang. Stand je Änderung; ältere Ergebnisse werden verworfen.
_LISTING_GEN=[0]

class ListingPending(Exception):
    """The grouped list is being computed in the background; ask again in a moment."""

def _listing_build(c,where,args,grouping,order):
    started=time.monotonic()
    base='SELECT MIN(w.id) AS id,COUNT(*) AS episodes FROM works w WHERE '+where+' GROUP BY '+grouping
    # 0.6.137: in the Filme list a Reihenfilm carries its film title and year („Der Usedom-Krimi – Mörderische Brandung“)
    shown=MOVIE_TITLE_SQL+','+MOVIE_YEAR_SQL if grouping==MOVIE_GROUPING else 'w.title,w.year'
    rows=[(r[0],r[1],r[2],r[3]) for r in c.execute('SELECT g.id,g.episodes,'+shown+' FROM ('+base+') g JOIN works w ON w.id=g.id ORDER BY '+order,args)]
    seconds=time.monotonic()-started
    _LISTING_STATS['builds']+=1;_LISTING_STATS['last_seconds']=round(seconds,2)
    return rows,seconds

def _listing_persist():
    path=LISTING_FILE
    if path is None:return
    with _LISTING_LOCK:
        keep=sorted(((k,e) for k,e in _LISTING.items() if e['seconds']>=LISTING_SLOW and not e.get('search')),key=lambda ke:-ke[1]['used'])[:_LISTING_KEEP]
        data=[{'key':[k[0],list(k[1]),k[2],k[3]],'rows':e['rows'],'seconds':e['seconds']} for k,e in keep]
    try:
        tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps({'version':1,'saved':time.time(),'entries':data},separators=(',',':')),encoding='utf-8');tmp.replace(path)
    except OSError:pass   # only the next start is slower

def load_listings(path):
    """Read the lists of the last run. They count as outdated: shown at once, renewed on first use."""
    global LISTING_FILE
    from pathlib import Path
    LISTING_FILE=Path(path)
    try:stored=json.loads(LISTING_FILE.read_text(encoding='utf-8'))
    except (OSError,ValueError):return 0
    count=0;now=time.monotonic()
    if not isinstance(stored,dict) or stored.get('version')!=1:return 0
    with _LISTING_LOCK:
        for entry in stored.get('entries') or []:
            try:
                where,args,grouping,order=entry['key'];rows=[(str(r[0]),int(r[1]),r[2],r[3]) for r in entry['rows']]
                _LISTING[(where,tuple(args),grouping,order)]={'rows':rows,'built':float('-inf'),'busy':False,'used':now,'seconds':max(float(entry.get('seconds') or 0),LISTING_SLOW),'search':False}
                count+=1
            except (KeyError,TypeError,ValueError,IndexError):continue
    _LISTING_STATS['restored']=count
    return count

def _listing_store(key,rows,seconds,search=False,gen=None):
    now=time.monotonic()
    with _LISTING_LOCK:
        if gen is not None and gen!=_LISTING_GEN[0]:
            if key in _LISTING:_LISTING[key]['busy']=False
            return False                # begun before a change: never stored as fresh
        _LISTING[key]={'rows':rows,'built':now,'busy':False,'used':now,'seconds':seconds,'search':search}
        while len(_LISTING)>_LISTING_MAX:
            _LISTING.pop(min(_LISTING,key=lambda k:_LISTING[k]['used']))
    if seconds>=LISTING_SLOW and not search:_listing_persist()
    return True

def _listing_refresh(key,where,args,grouping,order,search=False,gen=None,done=None):
    gen=_LISTING_GEN[0] if gen is None else gen
    try:
        import contextlib
        with (contextlib.nullcontext() if search else _LISTING_BUILD):   # 0.6.148: Suchen ohne Build-Sperre
            if gen!=_LISTING_GEN[0]:return   # 0.6.167: changed while waiting for the build lock – a newer build follows
            with LISTING_DB() as c:rows,seconds=_listing_build(c,where,args,grouping,order)
        if _listing_store(key,rows,seconds,search,gen):_LISTING_STATS['background']+=1
    except Exception as exc:
        with _LISTING_LOCK:
            if key in _LISTING:_LISTING[key]['busy']=False
            if gen==_LISTING_GEN[0]:
                _LISTING_FAILED[key]=(time.monotonic(),exc)   # shown to a caller that does not wait
                while len(_LISTING_FAILED)>_LISTING_MAX:_LISTING_FAILED.pop(next(iter(_LISTING_FAILED)))
    finally:
        with _LISTING_LOCK:
            if key in _LISTING and gen!=_LISTING_GEN[0]:_LISTING[key]['busy']=False
            # 0.6.167: only remove our own marker – after a change a newer first build may be queued under the key
            if done is None or _LISTING_QUEUED.get(key) is done:done=_LISTING_QUEUED.pop(key,None) or done
        if done:done.set()

def _listing_groups(c,where,args,grouping,order,search=False,wait=True):
    # Without a server (tests, tools) every call reads the database directly.
    if LISTING_DB is None:return _listing_build(c,where,args,grouping,order)[0]
    key=(where,tuple(args),grouping,order);now=time.monotonic()
    with _LISTING_LOCK:
        entry=_LISTING.get(key)
        if entry:
            entry['used']=now;age=now-entry['built']
            if age<=(LISTING_SEARCH_TTL if search else LISTING_TTL):
                _LISTING_STATS['hits']+=1;return entry['rows']
            # Outdated: quick aggregations are simply repeated, slow ones answer from memory
            # at once and are renewed in the background. 0.6.144 (Mac-Prüfung 0.6.142, Air: Filme 54 s direkt nach dem
            # Reihenfilm-Markierlauf): a quick one too while another aggregation holds _LISTING_BUILD (Kinderecke,
            # zusammengeführter Index) – before, the request queued behind them for the whole time.
            # 0.6.152 (Mac-Prüfung 0.6.147, Air: Serien nach 10 min einmal 7,1 s): nur gealtert (TTL, nichts geändert) →
            # ebenfalls sofort aus dem Speicher und im Hintergrund erneuern; nach einer Änderung (invalidate_listings)
            # wird eine schnelle Liste weiter gleich neu gebaut.
            aged=entry['built']!=float('-inf')
            if entry['seconds']>=LISTING_SLOW or (not search and (aged or _LISTING_BUILD.locked())):
                if not entry['busy']:
                    entry['busy']=True
                    threading.Thread(target=_listing_refresh,args=(key,where,list(args),grouping,order,search,_LISTING_GEN[0]),daemon=True,name='catalog_listing_refresh').start()
                _LISTING_STATS['hits']+=1;return entry['rows']
        if not wait and not search:   # 0.6.148: eine Suche wird gleich gebaut (klein, ohne _LISTING_BUILD)
            failed=_LISTING_FAILED.get(key)
            if failed and now-failed[0]<=30:raise failed[1]   # do not repeat a failing aggregation at once
            # The caller (merged dashboard) shows the other sources first: compute in the
            # background, give a quick aggregation a moment, otherwise report "pending".
            done=_LISTING_QUEUED.get(key)
            if done is None:
                done=_LISTING_QUEUED[key]=threading.Event()
                threading.Thread(target=_listing_refresh,args=(key,where,list(args),grouping,order,search,_LISTING_GEN[0],done),daemon=True,name='catalog_listing_first').start()
    if not wait and not search:
        done.wait(LISTING_WAIT)
        with _LISTING_LOCK:
            entry=_LISTING.get(key)
            if entry:return entry['rows']   # new, or the outdated one while the new one is computed
            failed=_LISTING_FAILED.get(key)
        if failed and failed[0]>=now:raise failed[1]
        _LISTING_STATS['pending']+=1
        raise ListingPending()
    gen=_LISTING_GEN[0]
    if search:
        # 0.6.144 (Mac-Prüfung 0.6.142, Air: erste Suche 6,5–10 s): a search is a small, selective aggregation on the
        # caller's connection; it no longer waits for a heavy one (Kinderecke, ganze Filmliste) to finish.
        rows,seconds=_listing_build(c,where,args,grouping,order)
        _listing_store(key,rows,seconds,search,gen)
        return rows
    with _LISTING_BUILD:
        with _LISTING_LOCK:
            entry=_LISTING.get(key)
            if entry and entry['built']>now and gen==_LISTING_GEN[0]:return entry['rows']   # built while waiting
        gen=_LISTING_GEN[0]
        rows,seconds=_listing_build(c,where,args,grouping,order)
    _listing_store(key,rows,seconds,search,gen)
    return rows

# 0.6.396 (Björn 11.12.2026: „viele Serien, die kein Bild anzeigen, manche haben ein Bild, wenn man die Serie aufklappt“):
# die Serienkachel zeigt das Werk mit der kleinsten Kennung ihrer Gruppe; hat gerade dieses kein Bild, blieb die Kachel leer,
# auch wenn andere Folgen eines tragen. Die Kachel leiht sich dann das häufigste Bild der Gruppe (erkannte Werke zuerst).
# Nur Anzeige, nichts wird gespeichert.
TILE_POSTER_TTL=600.0
_TILE_POSTER={}
def tile_poster(c,show):
    """Bild für eine Serienkachel ohne eigenes Bild: das häufigste Bild der Werke dieser Kachel, erkannte vor offenen; '' wenn
    keines. Zehn Minuten gemerkt (auch „keines“), invalidate_listings verwirft."""
    if not show:return ''
    now=time.monotonic()
    with _LISTING_LOCK:
        hit=_TILE_POSTER.get(show)
        if hit and now-hit[0]<=TILE_POSTER_TTL:return hit[1]
    row=c.execute("""SELECT json_extract(meta,'$.poster') AS p,COUNT(*) AS n,
        MIN(CASE WHEN state IN ('manual','matched','identified') THEN 0 ELSE 1 END) AS open FROM works
        WHERE show_key=? AND kind='series' AND json_valid(meta) AND COALESCE(json_extract(meta,'$.poster'),'')<>''
        AND json_extract(meta,'$.poster') NOT LIKE '%/images/missing/%'
        GROUP BY p ORDER BY open,n DESC,p LIMIT 1""",(show,)).fetchone()
    poster=row[0] if row and isinstance(row[0],str) else ''
    with _LISTING_LOCK:
        if len(_TILE_POSTER)>5000:_TILE_POSTER.clear()
        _TILE_POSTER[show]=(now,poster)
    return poster

def borrow_tile_poster(c,entry,show):
    """Serienkachel ohne eigenes Bild bekommt das Bild ihrer Gruppe (nur im Eintrag, nicht in der Datenbank)."""
    m=entry.get('metadata') or {}
    if m.get('poster'):return entry
    borrowed=tile_poster(c,show)
    if borrowed:entry['metadata']=dict(m,poster=borrowed,poster_borrowed=True)
    return entry

def invalidate_listings(drop=False):
    """After an import, a download or a manual change: renew on next use. Slow aggregations keep
    answering from memory while they are renewed in the background."""
    if drop:
        import languages
        languages.forget_filters()   # 0.6.5: language filter of the unified catalogue
    with _LISTING_LOCK:
        _LISTING_GEN[0]+=1               # 0.6.167: aggregations begun before this change are not stored
        _TILE_POSTER.clear()
        _LISTING_FAILED.clear()
        # waiting callers wake up; a new request starts a fresh first build instead of waiting for the old one
        for done in _LISTING_QUEUED.values():done.set()
        _LISTING_QUEUED.clear()
        if drop:_LISTING.clear()
        else:
            for key,entry in list(_LISTING.items()):
                # 0.6.148 (Mac-Prüfung 0.6.144: Suche nach dem Markierlauf veraltet): Suchen sind klein und werden neu
                # gebaut (ohne _LISTING_BUILD), statt veraltet aus dem Speicher zu kommen
                if entry.get('search'):_LISTING.pop(key)
                else:entry['built']=float('-inf')

def drop_genre_listings():
    """0.6.264 (BEFUND-06263: Filter „Ohne Genre“ zeigte nach dem Nachtrag noch 414 statt 383 – langsame Listen antworten nach
    invalidate_listings einmal aus dem Speicher): nach einem Genre-Nachtrag werden die Listen mit Genre-Filter verworfen und
    beim nächsten Aufruf neu gebaut (wenige Sekunden), alle übrigen bleiben."""
    with _LISTING_LOCK:
        for key in [k for k in _LISTING if 'work_genres' in str(k[0])]:
            _LISTING.pop(key,None)

def listing_cache_stats():
    with _LISTING_LOCK:return {**_LISTING_STATS,'entries':len(_LISTING)}


# 0.6.137 (Björn 26.11.2026, Entscheidung „In der Reihe und unter Filme“): Reihenfilme – „Der Usedom-Krimi“, „Die Füchsin“,
# „Die drei von der Müllabfuhr“ – are series works (each film one entry of its Reihe, IMDb lists them as TV series).
# They stay in their Reihe and are listed one by one under Filme as well (meta.series_film, mark_series_films).
MOVIE_VIEW_SQL="(w.kind='movie' OR (w.kind='series' AND json_valid(w.meta) AND json_extract(w.meta,'$.series_film')=1))"
# Partial index for the second half (built after start, build_deferred_indexes); „GROUP BY +w.id“ keeps the plan on the
# kind indexes (multi-index OR) – a plain w.id made SQLite scan all works by primary key (0.5 → 2.2 s on 686k works).
SERIES_FILM_INDEX_SQL="CREATE INDEX IF NOT EXISTS work_series_film ON works(kind,id) WHERE kind='series' AND json_valid(meta) AND json_extract(meta,'$.series_film')=1"
SERIES_FILM_TEXT=re.compile(r'(?i)^\W*(?:zweiteilige[rs]?\s+)?(?:spielfilm|fernsehfilm)\b')
SERIES_FILM_TITLE=re.compile(r'(?i)\s[-–]\s(?:spielfilm|fernsehfilm),')
SERIES_FILM_MIN=80*60
# 0.6.141 (Mac-Prüfung 0.6.140: Rebecka Martinsson, Maria Wern, Brokenwood blieben unter Filme – ihre Angebote tragen nur
# IMDbs „(Sxx/Eyy)“ wie Praxis mit Meerblick): a Reihenfilm is a German-language TV film – the broadcaster's film
# label names Germany, Austria or Switzerland among the production countries („Spielfilm Deutschland 2023“, „Spielfilm
# Dänemark/Norwegen/Deutschland 2008“). Foreign crime series shown as films („Fernsehfilm Schweden 2018“) stay episodes.
SERIES_FILM_COUNTRY=re.compile(r'(?i)(?:spielfilm|fernsehfilm)[,\s]+(?:[^\d.,;:]{0,80}?)\b(?:deutschland|brd|ddr|österreich|schweiz)\b')
# 0.6.142 (Mac-Prüfung 0.6.141: Tatort „Flash“/„Hochamt für Toni“ – BR „Spielfilm | Krimi 2021“ ohne Land –, WDR
# „Fernsehfilm Deutschand 2024“ fielen heraus): only a named country list without a German-language country excludes;
# no country at all counts as German-language, a country name one or two letters off counts as that country.
SERIES_FILM_COUNTRIES=re.compile(r'(?i)(?:spielfilm|fernsehfilm)[,\s]+((?:[^\W\d_]+[ /,-]+){0,5}?[^\W\d_]+)\s*,?\s+(?:19|20)\d\d\b')
DACH=('deutschland','brd','ddr','österreich','schweiz','bundesrepublik')

def series_film_german(text):
    """True unless the film label names production countries and none of them is German-language."""
    if SERIES_FILM_COUNTRY.search(text):return True
    m=SERIES_FILM_COUNTRIES.search(text)
    if not m:return True
    import difflib
    for name in re.split(r'[ /,-]+',m.group(1).casefold()):
        if len(name)>=6 and any(difflib.SequenceMatcher(None,name,d).ratio()>=.85 for d in DACH if len(d)>=6):return True
    return False

SERIES_FILM_TITLE_YEAR=re.compile(r'\(((?:19|20)\d\d)\)')
SERIES_FILM_STATES=('identified','matched','manual')

SERIES_FILM_YEAR=re.compile(r'(?i)(?:spielfilm|fernsehfilm)\b[^.]{0,80}?\b((?:19|20)\d\d)\b')
MOVIE_GROUPING='+w.id'
MOVIE_TITLE_SQL="CASE WHEN w.kind='series' THEN COALESCE(json_extract(w.meta,'$.series_film_title'),w.title) ELSE w.title END"
MOVIE_YEAR_SQL="CASE WHEN w.kind='series' THEN json_extract(w.meta,'$.series_film_year') ELSE w.year END"

# 0.6.140 (Mac-Prüfung 0.6.138: Rebecka Martinsson „Del 1“, Maria Wern, Brokenwood, Mord auf Shetland „Folge 3“ unter
# Filme): a Reihe whose offers count parts („(02/08)“, „Del 1“, „Folge 3“) is an episodic series – none of its works is
# a Reihenfilm. A two-parter („(1/2)“) stays possible; IMDb's own „(S05/E06)“ says nothing (Praxis mit Meerblick).
EPISODIC_MARK=re.compile(r'(?i)\bdel\s+\d|\bfolge\s+\d')
SERIES_FILM_NEW=re.compile(r'(?i)\s*·\s*neu\b')
SERIES_FILM_SPLIT=re.compile(r'\s+[|·–—-]\s+|\s*[|·–—]\s*|:\s+')

def episodic_show(c,show_key,cache=None):
    if cache is not None and show_key in cache:return cache[show_key]
    marks=0;out=False
    for (title,) in c.execute("""SELECT json_extract(o.payload,'$.title') FROM works w JOIN offers o ON o.work_id=w.id
        WHERE w.show_key=? LIMIT 5000""",(show_key,)):
        title=str(title or '')
        parts=SERIES_PARTS.search(title)
        if parts and int(parts.group(2))>=3:out=True;break
        if EPISODIC_MARK.search(title):
            marks+=1
            if marks>=2:out=True;break
    if cache is not None:cache[show_key]=out
    return out

def series_film_part(title,reihe):
    """0.6.140: the film's own name from the offer title – Reihe, parentheses („(9)“, „(S01/E02)“, „(Originalversion)“,
    „(klare Sprache)“), „· NEU“ and 3sat's „- Spielfilm, …“ removed. „Altlasten (9) – Die Drei von der Müllabfuhr“ → „Altlasten“."""
    t=cleaned(title)
    if SERIES_FILM_TITLE.search(t):t=SERIES_FILM_TITLE.split(t)[0]
    t=SERIES_FILM_NEW.sub(' ',t)
    t=re.sub(r'\([^)]*\)|\[[^\]]*\]',' ',t)
    # 0.6.141 (Brokenwood „… – Die Familienfehde – Brokenwood – Mord in Neuseeland“): the Reihe in any dash spelling
    if reihe.strip():
        words=[re.escape(w) for w in re.split(r'[\s\-–—]+',reihe.strip()) if w]
        if words:t=re.sub(r'(?i)(?<!\w)'+r'[\s\-–—,]+'.join(words)+r'(?!\w)',' – ',t)
    reihe_key=key(reihe)
    pieces=[p.strip(' -–') for p in SERIES_FILM_SPLIT.split(t)]
    pieces=[p for p in pieces if p and key(p)!=reihe_key]
    film=' – '.join(pieces).strip()
    if reihe_key and key(film).startswith(reihe_key+' '):film=film[len(reihe):].strip(' -–:')
    return re.sub(r'\s+',' ',film).strip()

SERIES_FILM_OVERLAP_MIN=2

def series_film_name(reihe,film):
    """0.6.237 (Mac-Prüfung 0.6.236: „Brokenwood - Mord in Neuseeland – Mord in Neuseeland: Die Vogelscheuche“): Reihe and
    film name joined once. A film name that begins with the whole Reihe or with its last words (≥ 2 words, any dash or
    colon spelling) loses that repeat; a film name equal to the Reihe stays the Reihe."""
    reihe=re.sub(r'\s+',' ',str(reihe or '')).strip();film=re.sub(r'\s+',' ',str(film or '')).strip()
    if not reihe:return film
    if not film or key(film)==key(reihe) or key(reihe).startswith(key(film)+' '):return reihe
    words=[w for w in re.split(r'[\s\-–—:,|·]+',reihe) if w]
    for n in range(len(words),0,-1):
        if n<len(words) and n<SERIES_FILM_OVERLAP_MIN:break
        pattern=r'(?i)^\W*'+r'[\s\-–—:,|·]+'.join(re.escape(w) for w in words[-n:])+r'(?!\w)[\s\-–—:,|·]*'
        m=re.match(pattern,film)
        if m and key(film[m.end():]):film=film[m.end():].strip();break
    # 0.6.379 (Air-Diagnose 0.6.366 T1: „Mord im Revier – Ein Ruhrpott-Krimi – Mord im Revier – Das Horrorhaus von Hünxe –
    # Ein Ruhrpott-Krimi“): besteht die Reihe aus mehreren Teilen, fallen dieselben Teile aus dem Filmnamen weg
    own={key(p) for p in SERIES_FILM_PIECES.split(reihe) if key(p)}
    if len(own)>1:
        rest=[p.strip() for p in SERIES_FILM_PIECES.split(film) if key(p) and key(p) not in own]
        if rest and len(rest)<len([p for p in SERIES_FILM_PIECES.split(film) if key(p)]):film=' – '.join(rest)
    return reihe if key(film)==key(reihe) else reihe+' – '+film
SERIES_FILM_PIECES=re.compile(r'\s+[-–—|·]\s+')

def series_film_core(name,reihe):
    """0.6.241: Schlüssel des Film-Namens ohne führende Wörter der Reihe („brokenwood mord in neuseeland blutiges pink“ und
    „brokenwood blutiges pink“ → „blutiges pink“); Teil-Angabe „(1/2)“ bleibt."""
    words=set(key(reihe or '').split())
    toks=key(name).split()
    i=0
    while i<len(toks)-1 and toks[i] in words:i+=1
    return ' '.join(toks[i:])

def series_film_repair(name,reihe):
    """0.6.237: a stored Filme name „<Reihe> – <rest>“ rebuilt with series_film_name (older works keep their own name)."""
    name=str(name or '');reihe_key=key(reihe or '')
    if not reihe_key:return name
    at=name.find(' – ')
    while at>0:
        if key(name[:at])==reihe_key:return series_film_name(name[:at],name[at+3:])
        at=name.find(' – ',at+3)
    return name

def series_film(c,wid,meta=None,cache=None):
    """0.6.137: a recognized series work is a Reihenfilm when the broadcaster calls it a (zweiteiliger) Spiel- or
    Fernsehfilm (start of its text, or 3sat's „- Spielfilm, Land Jahr“), its longest offer runs ≥ 80 min and film_shaped
    accepts it (no part n of m ≥ 3, no dated edition). Mehrteiler without that text („Das Adlon“, „Bodyguard (2/3)“) stay
    episodes only. Returns {'title','year','key'} for the Filme list („Der Usedom-Krimi – Mörderische Brandung“) or None.
    0.6.140: not in an episodic Reihe (episodic_show), film name from the offer title (series_film_part; IMDb's episode
    title may be another one – Rebecka Martinsson), no film that is a film work of its own (cache['movies'])."""
    cache={} if cache is None else cache
    source=film_source(c,wid)
    if not source:return None
    try:duration=int(source.get('duration') or 0)
    except (TypeError,ValueError):return None
    if duration<SERIES_FILM_MIN:return None
    title=str(source.get('title') or '');topic=str(source.get('topic') or '');desc=core.clean(source.get('description',''))
    if not (SERIES_FILM_TEXT.search(desc) or SERIES_FILM_TITLE.search(title)):return None
    if not series_film_german(desc[:200] if SERIES_FILM_TEXT.search(desc) else title):return None
    if not film_shaped(source,title,topic,desc):return None
    if EPISODIC_MARK.search(title):return None
    meta=meta or {}
    row=c.execute('SELECT show_key FROM works WHERE id=?',(wid,)).fetchone()
    if row and row[0] and episodic_show(c,row[0],cache.setdefault('episodic',{})):return None
    reihe=str(meta.get('title') or topic).strip()
    film=series_film_part(title,reihe) or series_film_part(str(meta.get('episode_title') or ''),reihe)
    # a two-parter keeps its part („Tatort – Unvergänglich (1/2)“, „Lost in Fuseta (2/2)“)
    two=SERIES_PARTS.search(title) or re.search(r'(?i)\bteil\s+(\d)\b',title) or (
        re.match(r'(?i)\W*zweiteilig',desc) and re.search(r'\((\d)\)\s*$',cleaned(title)))
    part=' ('+two.group(1)+'/2)' if two else ''
    if not key(film) and part:film=reihe   # the two-parter is named like its Reihe
    film_key=key(film+part)
    if not key(film) or key(film)==key(reihe) and not part:return None   # no own film name: an edition, not a film
    if 'movies' not in cache:
        cache['movies']=[' '+key(t)+' ' for (t,) in c.execute("""SELECT w.title FROM works w WHERE w.kind='movie'
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)""") if t]
    padded=' '+key(film)+' '
    if key(film)!=key(reihe) and len(key(film))>=4 and any(padded in m for m in cache['movies']):return None   # „Kassensturz“ is a film work of its own
    found=SERIES_FILM_YEAR.search(desc) or SERIES_FILM_YEAR.search(title) or SERIES_FILM_TITLE_YEAR.search(title)   # 0.6.141: „Abbruchkante (2023)“
    name=series_film_name(reihe,film)+part
    return {'title':name[:200],'year':int(found.group(1)) if found else None,'key':film_key}

REIHE_FILM_MIN_SECONDS=60*60
REIHE_FILM_DOKU_GENRES=('Dokumentation','Reportage')

def reihe_doku(c,wid):
    """0.6.395 (Pro-M4-Diagnose 11.12.2026 R1b, PROBE-06395-REIHENFILME: 3 von 242, alle falsch – „Wahnsinn am Everest“ 91 min,
    „Berlin – Schicksalsjahre einer Stadt“ 88 min, „Sagenhaft – Die Oder“ 89 min): eine lange Folge einer Doku-Reihe ist kein
    Reihenfilm. Gilt nur für den Weg über den Folgen-Beleg (reihe_episode); nennt der Sender den Teil selbst Film, bleibt er."""
    return bool(c.execute('SELECT 1 FROM work_genres WHERE work_id=? AND genre IN (%s) LIMIT 1'%','.join('?'*len(REIHE_FILM_DOKU_GENRES)),
                          (wid,*REIHE_FILM_DOKU_GENRES)).fetchone())
SERIES_FILM_CANDIDATES="""(w.state IN ('identified','matched','manual') AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id
    AND CAST(json_extract(o.payload,'$.duration') AS INTEGER)>=?) OR json_valid(w.meta) AND (json_extract(w.meta,'$.series_film')=1
    OR json_extract(w.meta,'$.reihe_episode')=1))"""

def mark_series_films(c,after='',limit=500,cache=None):
    """0.6.137, every format pass with the genre backfill: sets or clears meta.series_film (with series_film_title and
    series_film_year for the Filme list) on series works. Returns (changed, samples, last id).
    0.6.140: only works with a feature-length offer or the flag are read (Air 78 → few min); one Reihenfilm per Reihe and
    film name – „Geisternetze (26)“ and „… · NEU“, Fassungen („Originalversion“, „klare Sprache“) are one film; the first
    work (smallest id) of a run keeps the flag. Pass one cache to all batches of a run."""
    cache={} if cache is None else cache
    seen=cache.setdefault('seen',{})
    rows=c.execute("SELECT w.id,w.state,w.meta,w.show_key FROM works w WHERE w.id>? AND w.kind='series' AND "+SERIES_FILM_CANDIDATES+
                   " ORDER BY w.id LIMIT ?",(after,SERIES_FILM_MIN,limit)).fetchall()
    changed=0;samples=[]
    for row in rows:
        try:m=json.loads(row['meta'] or '{}')
        except (TypeError,ValueError):continue
        was=(m.get('series_film_title'),m.get('series_film_year')) if m.get('series_film') else None
        info=series_film(c,row['id'],m,cache) if row['state'] in SERIES_FILM_STATES else None
        if (not info and m.get('reihe_episode') and row['state'] in SERIES_FILM_STATES
                and int((film_source(c,row['id']) or {}).get('duration') or 0)>=REIHE_FILM_MIN_SECONDS and not reihe_doku(c,row['id'])):
            # 0.6.382 (BEFUND-06381 R1, Air-Diagnose 11.12.): nur ab 60 min – seit 0.6.365 tragen auch gewöhnliche Folgen von
            # 20–59 min den Reihen-Beleg (Kommissar Freytag 25 min, Enquêtes archéologiques 26 min) und standen in der
            # Serienkachel UND als „Reihenfilm“ in der Filmliste
            # 0.6.180: ein Film, der als IMDb-Folge seiner Reihe erkannt wurde (reihe_episode), bleibt Reihenfilm – auch ohne
            # „Spielfilm“-Text des Senders; Werke aus 0.6.177/0.6.178 ohne Filmeintrag bekommen ihn hier nachträglich
            reihe=str(m.get('title') or '').strip()
            name=(series_film_repair(m.get('series_film_title'),reihe) if m.get('series_film_title') else
                  series_film_name(reihe,str(m.get('episode_title') or '')) if reihe else str(m.get('episode_title') or ''))
            info={'title':name[:200],'year':m.get('series_film_year'),'key':key(name)}
        if info:
            # 0.6.141 (Mac-Prüfung 0.6.140: Praxis mit Meerblick „Die Kämpferin (20) (S04/E02)“ und „(S01/E20)“ in zwei
            # Serienwerken verschiedener Reihenschlüssel): one film per Reihe name and film name (with part), not per show_key
            unit=(key(info['title']),)
            # 0.6.241 (BEFUND-06237: „Brokenwood – Blutiges Pink“ neben „Brokenwood - Mord in Neuseeland – Blutiges Pink“ – Werke
            # derselben Kachel mit verschieden langem Reihennamen): je Kachel auch nur ein Film je Film-Name ohne Reihenwörter
            film_unit=('show',row['show_key'],series_film_core(info['title'],m.get('title'))) if row['show_key'] else None
            if film_unit and not film_unit[2]:film_unit=None
            taken=[u for u in (unit,film_unit) if u and u in seen and seen[u]!=row['id']]
            if taken:info=None
            else:
                seen[unit]=row['id']
                if film_unit:seen[film_unit]=row['id']
        now=(info['title'],info['year']) if info else None
        if now==was:continue
        for k in ('series_film','series_film_title','series_film_year'):m.pop(k,None)
        if info:m.update(series_film=1,series_film_title=info['title'],series_film_year=info['year'])
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),row['id']))
        changed+=1
        if len(samples)<20:samples.append({'title':now[0] if now else str(m.get('title') or '')[:80],'year':now[1] if now else None,'film':bool(info)})
    return changed,samples,(rows[-1]['id'] if rows else None)

def as_series_film(entry):
    """0.6.140 (Mac-Prüfung 0.6.138: API-Jahr Tatort 1970, Usedom 2014): in the Filme list a Reihenfilm carries the film's
    title and year in its metadata, the Reihe stays in series_title."""
    m=entry.get('metadata') or {}
    if m.get('kind')!='series' or not m.get('series_film'):return entry
    # 0.6.157 (Mac-Prüfung 0.6.156: Reihenfilme in der Suche als „Serie · 1 Folgen“): unter Filme ist er ein Film
    entry['metadata']=dict(m,series_title=m.get('title'),title=m.get('series_film_title') or m.get('title'),
                           year=m.get('series_film_year'),kind='movie',season=None,episode=None)
    entry['series_film']=True
    return entry

def listing(c,query='',kind='',genre='',show='',offset=0,archive=False,state='',sort='title',downloaded='hide',collection='',index_only=False,wait=True):
    clauses=[];args=[]
    if downloaded=='hide':clauses.append('NOT EXISTS(SELECT 1 FROM downloaded_items di WHERE di.identity=w.id)')
    elif downloaded=='only':clauses.append('EXISTS(SELECT 1 FROM downloaded_items di WHERE di.identity=w.id)')
    if not archive:clauses.append('EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)')
    if collection in ('cinema','series'):
        clauses.append("w.kind=? AND w.state IN ('matched','manual','identified') AND CAST(json_extract(w.meta,'$.rating') AS REAL)>=7.5 AND CAST(json_extract(w.meta,'$.rating') AS REAL)<=10 AND ((COALESCE(json_extract(w.meta,'$.rating_source'),json_extract(w.meta,'$.provider')) IN ('IMDb','IMDb Offline','OMDb') AND CAST(json_extract(w.meta,'$.votes') AS INTEGER)>=10000) OR (json_extract(w.meta,'$.rating_source')='TMDB' AND CAST(json_extract(w.meta,'$.votes') AS INTEGER)>=1000))")
        args.append('movie' if collection=='cinema' else 'series')
    if kind=='movie':clauses.append(MOVIE_VIEW_SQL)   # 0.6.137: Reihenfilme also under Filme
    elif kind:clauses.append('w.kind=?');args.append(kind)
    elif not query and not state:clauses.append("w.kind IN ('movie','series')")
    if state=='recognized':clauses.append("w.state IN ('matched','manual','identified')")
    elif state=='pending':clauses.append("w.state IN ('pending','retry')")
    elif state=='review':clauses.append("w.state='review'")
    elif state=='format':clauses.append("w.state='format'")
    if query:
        # 0.6.140 (Mac-Prüfung 0.6.138: Suche „Altlasten“ 0 Treffer): also the film name of a Reihenfilm (partial index)
        clauses.append("(w.title LIKE ? OR w.topic LIKE ? OR w.id IN (SELECT id FROM works WHERE kind='series' AND json_valid(meta)"
                       " AND json_extract(meta,'$.series_film')=1 AND json_extract(meta,'$.series_film_title') LIKE ?))")
        args.extend(['%'+query[:150]+'%']*3)
    if genre:
        clause,values=category_clause(c,genre)
        clauses.append(clause);args.extend(values)
    if show:clauses.append('w.show_key=?');args.append(show)
    where=' AND '.join(clauses);offset=max(0,int(offset));grouping='w.id' if show else MOVIE_GROUPING if kind=='movie' else "CASE WHEN w.kind='series' THEN w.show_key ELSE w.id END"
    if show:
        rows=c.execute('SELECT w.* FROM works w WHERE '+where,args).fetchall()
        def episode_order(w):
            m=json.loads(w['meta']);return (m.get('season') if m.get('season') is not None else 99999,m.get('episode') if m.get('episode') is not None else 99999,m.get('episode_title',''))
        rows.sort(key=episode_order);out=[]
        for w in rows[offset:offset+48]:
            entry=item(c,w)
            if entry:entry.update(episodes=1,series_parent=False);out.append(entry)
        return {'items':out,'total':len(rows),'offset':offset}
    order={'title':'w.title COLLATE NOCASE','year':'w.year DESC,w.title COLLATE NOCASE','recognized':"CASE WHEN w.state IN ('manual','matched') THEN 0 WHEN w.state='identified' THEN 1 ELSE 2 END,w.title COLLATE NOCASE"}.get(sort,'w.title COLLATE NOCASE')
    if kind=='movie':order=order.replace('w.year',MOVIE_YEAR_SQL).replace('w.title',MOVIE_TITLE_SQL)   # 0.6.137: Reihenfilm by its film title
    groups=_listing_groups(c,where,args,grouping,order,bool(query),wait)
    if index_only:return groups   # (id, episodes, title, year) of every group, for unified_index
    total=len(groups);rows=[{'id':r[0],'episodes':r[1]} for r in groups[offset:offset+48]];out=[]
    for row in rows:
        w=c.execute('SELECT * FROM works WHERE id=?',(row['id'],)).fetchone()
        if w is None:continue  # merged by another worker after the paged query
        entry=item(c,w)
        if entry:
            entry.update(episodes=row['episodes'],series_parent=w['kind']=='series' and not show and kind!='movie')
            if kind=='movie':as_series_film(entry)
            elif entry['series_parent']:borrow_tile_poster(c,entry,w['show_key'])
            out.append(entry)
    return {'items':out,'total':total,'offset':offset}

# 0.5.83: a work counts as classified once the reference check ran (attempts) or produced a state.
# Before that it is listed under categories.UNCLASSIFIED, regardless of the broadcaster's labels.
CLASSIFIED_SQL="(w.attempts>0 OR w.state IN ('matched','manual','identified','review','format'))"

# 0.6.91 (Björn, 22.11.2026: „ich sehe keine Märchen etc. die schon erkannt wurden“): a recognized film carries
# only the reference genres. IMDb has no „Kinder“ genre – a Märchenfilm of „Sechs auf einen Streich“ is
# „Family, Fantasy“ there – so it never reached the Kinder category although the broadcaster files it as
# children's programme. The kids channel or a kids/Märchen topic of an active offer now counts as a clear signal.
# Merged works lose works.topic (a new id), so the signal is read from the offers, which move with the work.
# 0.6.106 (Mac-Prüfung 0.6.105: „Generation Porno - Was unsere Kinder online sehen“, „Die Kinder von Lügde“, „Geheimsache
# Doping: Kinder“, „Ein Herz für Kinder“ in der Kinderecke): das Wort „Kinder“ oder „für Kinder“ in einem Reihen- oder
# Themennamen ist nie ein Signal, auch kein allgemeines „Märchen“. Nur die gepflegte Liste bekannter Kinderreihen
# (categories.KNOWN_KIDS_SERIES, eine Liste für Sender-Genre, Themensignal und Kinderecke) und die Kindersender zählen.
import categories as _categories
KIDS_SHOWS=_categories.KNOWN_KIDS_SERIES
KIDS_TOPIC=re.compile(r'(?i)'+KIDS_SHOWS)
KIDS_SIGNAL_TTL=3600.0
_KIDS_SIGNAL={}            # database file -> (monotonic, topics)
_KIDS_SIGNAL_LOCK=threading.Lock()

def kids_topics(c):
    """Topics (Sendereihen) of active offers that name children's programme (cached one hour)."""
    try:path=c.execute('PRAGMA database_list').fetchone()[2] or ':memory:'
    except Exception:path=':memory:'
    now=time.monotonic()
    with _KIDS_SIGNAL_LOCK:
        hit=_KIDS_SIGNAL.get(path)
        if hit and now-hit[0]<=KIDS_SIGNAL_TTL and path!=':memory:':return hit[1]
    # The offers, not works.topic: a recognized work moved to its canonical id keeps no topic, and a Reihe whose films
    # are all recognized (Sechs auf einen Streich) would vanish. One read of the offers per hour (~1 s per 600,000).
    topics=sorted({t for (t,) in c.execute("SELECT DISTINCT json_extract(payload,'$.topic') FROM offers WHERE active=1")
                   if isinstance(t,str) and t and len(t)<=200 and KIDS_TOPIC.search(t)})[:5000]
    with _KIDS_SIGNAL_LOCK:_KIDS_SIGNAL[path]=(now,topics)
    return topics

# 0.6.106 (Durchsicht Kinderecke 22.11.): Sendungs-Ablagen (state 'format') zählen nur über das Angebot – Kindersender
# oder ein Thema aus dieser schmalen Liste –, nie über ein abgeleitetes Genre oder „… für Kinder“ im Namen.
FORMAT_KIDS_TOPIC=KIDS_TOPIC     # seit der gemeinsamen Liste dieselbe Menge (kein allgemeines „Märchen“)

def format_kids_signal_clause(c):
    """SQL (on works w): an active offer from a kids channel or with a topic of FORMAT_KIDS_TOPIC (subset of KIDS_TOPIC)."""
    topics=[t for t in kids_topics(c) if FORMAT_KIDS_TOPIC.search(t)];channels=sorted(KIDS_CHANNELS)
    cond="lower(json_extract(k.payload,'$.channel')) IN (%s)"%','.join('?'*len(channels))
    if topics:cond="(%s OR json_extract(k.payload,'$.topic') IN (%s))"%(cond,','.join('?'*len(topics)))
    return 'EXISTS(SELECT 1 FROM offers k WHERE k.work_id=w.id AND k.active=1 AND %s)'%cond,channels+topics

def kids_signal_invalidate():
    with _KIDS_SIGNAL_LOCK:_KIDS_SIGNAL.clear()

def kids_signal_clause(c):
    """0.6.91: SQL (on works w) – an active offer comes from a kids channel or a kids/Märchen topic."""
    topics=kids_topics(c);channels=sorted(KIDS_CHANNELS)
    cond="lower(json_extract(k.payload,'$.channel')) IN (%s)"%','.join('?'*len(channels))
    if topics:cond='(%s OR json_extract(k.payload,\'$.topic\') IN (%s))'%(cond,','.join('?'*len(topics)))
    return 'EXISTS(SELECT 1 FROM offers k WHERE k.work_id=w.id AND k.active=1 AND %s)'%cond,channels+topics

def category_labels(c):
    """Fixed category -> raw genres stored in work_genres that name it (genre index, small)."""
    import categories
    out={}
    for (raw,) in c.execute('SELECT DISTINCT genre FROM work_genres'):
        for name in categories.of_label(raw):out.setdefault(name,[]).append(raw)
    return out

# 0.6.263 (Mac-Befund 0.6.262 L1: Filter „Ohne Genre“ bei Reihen 188–240 s – die korrelierte Unterabfrage prüfte je
# genrelosem Werk alle Folgen seiner Reihe, bei SR info mit ~3.000 Folgen quadratisch): die Menge der Reihen mit Genre
# einmal je Abfrage bilden (nicht korreliert, SQLite legt sie einmal als Zwischenindex an), wie tree()
SHOWS_WITH_GENRE=("SELECT s.show_key FROM work_genres g JOIN works s ON s.id=g.work_id "
                  "WHERE s.kind='series' AND COALESCE(s.show_key,'')!=''")

def category_clause(c,genre):
    """SQL filter for a fixed category, 'Unklassifiziert', 'Sonstige' or (classic tree in
    Verwaltung → Werkkatalog) one raw genre exactly as stored."""
    import categories
    text=str(genre).strip()
    if text==categories.LEGACY_UNKNOWN or text==NO_GENRE:
        # 0.6.261 (Björn 1.12.: „Unbekannt“ bei Reihen änderte sich nach dem Genre-Nachtrag kaum): eine Reihe ist nur
        # unbekannt, wenn keine ihrer Folgen ein Genre trägt – wie tree() zählt
        return ("NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id) AND (w.kind!='series' OR COALESCE(w.show_key,'')='' OR "
                "w.show_key NOT IN ("+SHOWS_WITH_GENRE+"))"),[]
    if text==UNKNOWN_EPISODES:
        return ("NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id) AND w.kind='series' AND COALESCE(w.show_key,'')!='' AND "
                "w.show_key IN ("+SHOWS_WITH_GENRE+")"),[]
    if text==categories.UNCLASSIFIED:
        return 'NOT '+CLASSIFIED_SQL,[]
    labels=category_labels(c)
    if text==categories.OTHER:
        known=[raw for names in labels.values() for raw in names]
        if not known:return CLASSIFIED_SQL,[]
        return (CLASSIFIED_SQL+' AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id AND g.genre IN (%s))'
                %','.join('?'*len(known))),known
    def has(names):
        raw=[r for n in names for r in labels.get(n) or []]
        if not raw:return '0',[]
        return 'EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id AND g.genre IN (%s))'%','.join('?'*len(raw)),raw
    if text in ('Kinder','Familie'):
        # 0.5.103: same rules as categories.refine (Kinder also for Familie + Animation; never next to
        # Horror/Thriller/Krimi/Erotik/Krieg, Familie never next to Horror/Erotik).
        own,own_args=has([text])
        if text=='Kinder':
            fam,fam_args=has(['Familie']);ani,ani_args=has(['Animation'])
            # 0.6.91: the broadcaster's own kids signal (KiKA, Märchen-Reihen, Kinderfilme) also counts, read from
            # the offers because a recognized work keeps only the reference genres (IMDb knows no „Kinder“).
            sig,sig_args=kids_signal_clause(c)
            own='(%s OR (%s AND %s) OR %s)'%(own,fam,ani,sig);own_args=own_args+fam_args+ani_args+sig_args
            # 0.6.99 (Björn: „im Zweifel nicht, ich gebe dann manuell frei“): only recognized works, by kids signal or by
            # a proven age rating up to the parents' limit (any category); parents' release/block on top (kids_rules).
            import kids_rules
            return kids_rules.kids_clause(c,own,own_args,has)
        bad,bad_args=has(categories.NOT_FOR_KIDS if text=='Kinder' else categories.NOT_FOR_FAMILY)
        return CLASSIFIED_SQL+' AND '+own+' AND NOT '+bad,own_args+bad_args
    if text in categories.CATEGORIES:
        clause,raw=has([text])
        if not raw:return '0',[]
        return CLASSIFIED_SQL+' AND '+clause,raw
    return 'EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id AND g.genre=?)',[text]

def category_tree(c):
    """[{kind, genre, n}] with the fixed categories (series counted once per show), like tree().
    0.5.103: the rules over the whole title (categories.refine: no 'Kinder' next to Horror/Krimi …)
    apply to the union of all labels of a film or show."""
    import categories
    rows=c.execute("SELECT w.kind,CASE WHEN w.kind='series' THEN w.show_key ELSE w.id END unit,"+CLASSIFIED_SQL+
                   " classified,g.genre,CASE WHEN w.kind='series' AND json_valid(w.meta) AND json_extract(w.meta,'$.series_film')=1 THEN w.id END film"
                   " FROM works w LEFT JOIN work_genres g ON g.work_id=w.id"
                   " WHERE w.kind IN ('movie','series') AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)")
    found={}
    for kind,unit,classified,genre,film in rows:
        # 0.6.137: a Reihenfilm counts once in its Reihe and once as a film (like listing(kind='movie'))
        for entry in [found.setdefault((kind,unit),[False,set()])]+([found.setdefault(('movie',film),[False,set()])] if film else []):
            if classified:
                entry[0]=True
                if genre:entry[1].update(categories.of_label(genre))
    counts={}
    for (kind,unit),(checked,names) in found.items():
        names=categories.refine(names) if checked else [categories.UNCLASSIFIED]
        for name in names or [categories.OTHER]:counts[(kind,name)]=counts.get((kind,name),0)+1
    out=[{'kind':kind,'genre':name,'n':n} for (kind,name),n in counts.items()]
    out.sort(key=lambda r:(r['kind'],categories.sort_key(r['genre'])))
    return out

NO_GENRE='Ohne Genre'   # 0.6.261 (Björn 1.12.: ein erkannter Titel ohne Genre ist nicht „Unbekannt“)
UNKNOWN_EPISODES='Ohne Genre (einzelne Folgen)'

def tree(c):
    """[{kind, genre, n}] der Rohgenres (Verwaltung → Werkkatalog), Reihen einmal je Kachel (show_key).
    0.6.261 (Björn 1.12.2026: „warum hat sich an den unbekannten Serien nichts geändert“ – 3.586 Reihen „Unbekannt“, weil
    jede Reihe mit auch nur einer Folge ohne Genre zählte): eine Reihe ist „Ohne Genre“, wenn keine ihrer Folgen ein Genre
    trägt; Reihen mit Genre, aber einzelnen Folgen ohne, stehen getrennt unter „Ohne Genre (einzelne Folgen)“. Der Name
    „Unbekannt“ entfällt (ein erkannter Titel ohne Genre ist nicht unbekannt); alte Links mit „Unbekannt“ gehen weiter."""
    rows=[dict(r) for r in c.execute("SELECT w.kind,COALESCE(g.genre,'"+NO_GENRE+"') genre,COUNT(DISTINCT CASE WHEN w.kind='series' THEN w.show_key ELSE w.id END) n FROM works w LEFT JOIN work_genres g ON g.work_id=w.id WHERE EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1) GROUP BY w.kind,g.genre")]
    series_unknown=next((r for r in rows if r['kind']=='series' and r['genre']==NO_GENRE),None)
    if series_unknown:
        known={k for (k,) in c.execute("SELECT DISTINCT w.show_key FROM works w JOIN work_genres g ON g.work_id=w.id WHERE w.kind='series' AND COALESCE(w.show_key,'')!=''")}
        open_shows={k for (k,) in c.execute("""SELECT DISTINCT COALESCE(w.show_key,'') FROM works w WHERE w.kind='series'
            AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id) AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)""")}
        partial=sum(1 for k in open_shows if k and k in known)
        series_unknown['n']=len(open_shows)-partial
        if not series_unknown['n']:rows.remove(series_unknown)
        if partial:rows.append({'kind':'series','genre':UNKNOWN_EPISODES,'n':partial})
    return rows

def queue_blockers(c,now=None):
    """0.6.113 (Mac-Prüfung 0.6.108: Arbeiter „waiting“ bei 4.854 pending): open works (pending/retry) per kind and the
    first reason the recognition selection (CatalogService.pick) leaves them out, in its order. 'other' is never
    selected by design (clips go through the Sendung pass). Uses the index work_retry(state,next_try)."""
    now=time.time() if now is None else now
    out={}
    for kind,reason,n in c.execute("""SELECT w.kind,
            CASE WHEN w.kind NOT IN ('movie','series','unknown') THEN 'not_selected_kind'
                 WHEN w.next_try>? THEN 'not_due'
                 WHEN EXISTS(SELECT 1 FROM episode_queue q WHERE q.work_id=w.id) THEN 'episode_queue'
                 WHEN NOT EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1) THEN 'no_active_offer'
                 WHEN EXISTS(SELECT 1 FROM metadata_leases l WHERE l.work_id=w.id AND l.expires>?) THEN 'leased'
                 ELSE 'selectable' END,COUNT(*)
            FROM works w WHERE w.state IN ('pending','retry') GROUP BY 1,2""",(now,now)):
        out.setdefault(kind,{})[reason]=n
    return out

def stats(c):
    """One indexed classification pass, instead of separate full-work scans for each tile."""
    grouped=c.execute('SELECT kind,state,COUNT(*) n FROM works GROUP BY kind,state').fetchall()
    kinds={};states={}
    pending=0
    for kind,state,n in grouped:
        kinds[kind]=kinds.get(kind,0)+n
        states[state]=states.get(state,0)+n
        if kind!='other' and state in ('pending','retry'):pending+=n
    first=c.execute("""SELECT COUNT(*) FROM works w
        WHERE w.attempts=0 AND w.kind IN ('movie','series','unknown')
          AND w.state IN ('pending','retry','identified')
          AND NOT EXISTS(SELECT 1 FROM episode_queue q WHERE q.work_id=w.id)
          AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)""").fetchone()[0]
    return {
        'types':kinds,'works':sum(kinds.values()),
        'offers':c.execute('SELECT COUNT(*) FROM offers WHERE active=1').fetchone()[0],
        'last_import_diff':get_state(c,'last_import_diff',{}),
        'movie_duplicates_merged':get_state(c,'movie_dedup_total_v0521',0),
        'film_hints':c.execute("""SELECT COUNT(*) FROM film_hints h JOIN works w ON w.id=h.work_id
            WHERE w.kind='unknown' AND w.state IN ('pending','retry','identified')""").fetchone()[0],
        'first_pass_remaining':first,
        'identified':states.get('identified',0),
        'matched':states.get('matched',0)+states.get('manual',0),
        'pending':pending,
        'review':states.get('review',0),
        'formats':states.get('format',0),
        'sync':get_state(c,'sync',{'phase':'waiting'}),
        'last_complete':get_state(c,'last_complete',0),
        'unknown_sweep':get_state(c,'unknown_sweep',{})
    }

def canonical(m):
    if m.get('state')=='work_identified':return None
    if m.get('kind')=='series' and not m.get('episode_verified') and m.get('state')!='user_confirmed':return None
    if not m.get('reference_id') or m.get('provider') not in ('TMDB','OMDb','TVDB','IMDb Offline'):return None
    base=('OMDb' if m['provider']=='IMDb Offline' else m['provider'])+'|'+m['kind']+'|'+str(m['reference_id'])
    if m['kind']=='series':
        if m.get('season') is None or m.get('episode') is None:return None
        base+='|s%s-e%s'%(m['season'],m['episode'])
    elif isinstance(m.get('film_part'),int) and not isinstance(m.get('film_part'),bool):
        base+='|t%d'%m['film_part']   # 0.6.181: Teil eines Mehrteilers, dem IMDb nur einen Film zuordnet
    return digest(base)

def _letters(text):return [ch for ch in str(text or '') if ch.isalpha()]
def _all_upper(text):
    letters=_letters(text);return bool(letters) and all(ch.isupper() for ch in letters)
def _all_lower(text):
    letters=_letters(text);return bool(letters) and all(ch.islower() for ch in letters)
def _camel(text):
    """A stylised brand spelling: a lower-case letter followed by a capital inside one word (KiKA, ZDFinfo, iPad)."""
    return bool(re.search(r'[a-zäöüß][A-ZÄÖÜ]',str(text or '')))

def broadcaster_spelling(title,topic):
    """0.6.106/0.6.109: TMDB „KIKA LIVE“, KiKA „KiKA LIVE“ – a series named like the broadcaster's Reihe except for
    upper/lower case may take the broadcaster's spelling. None if nothing to change.

    0.6.109 (Mac-Prüfung A1 an 0.6.106: 29.878 Werke, 137 Namen, rund die Hälfte schlechter – „MDR SACHSENSPIEGEL“,
    „PRESSECLUB“, „ZDFinfo doku“, „Wims“): only an unstyled name (ganz groß oder ganz klein) becomes a mixed spelling,
    never the other way round; from ganz groß only to a stylised brand spelling (KiKA), not to plain title case
    („UNBUBBLE“ bleibt). kulturzeit → Kulturzeit, scobel → Scobel, maischberger → Maischberger, KIKA LIVE → KiKA LIVE."""
    title=str(title or '');topic=str(topic or '').strip()
    if not title or not topic or title==topic or title.casefold()!=topic.casefold():return None
    if _all_upper(topic) or _all_lower(topic):return None
    if _all_lower(title):
        # Mac-Prüfung S an 0.6.109: „rbb aktuell“ → „rbb AKTUELL“ ist keine bessere Schreibweise – aus ganz klein nur,
        # wenn dabei kein Wort ganz in Großbuchstaben entsteht (Abkürzungen bis 3 Buchstaben wie „SWR“ erlaubt)
        if any(len(w)>3 and _all_upper(w) for w in re.findall(r'\w+',topic)):return None
        return topic
    if _all_upper(title) and _camel(topic):return topic
    return None

# 0.6.314: Ruhezeit einer Folge, deren Zusammenführung episode_holder_conflict sperrt (catalog_service, Ergebnis 'holder_conflict'),
# und Schutz gegen ein Fluten des Protokolls: dasselbe Ereignis für dieselbe Folge höchstens einmal je Stunde.
EPISODE_HOLDER_REST=30*86400
_MERGE_BLOCKED_SEEN={}
_MERGE_BLOCKED_LOCK=threading.Lock()

def _merge_blocked_event(m,now=None):
    key=(str(m.get('title') or '')[:90],m.get('season'),m.get('episode'))
    now=time.time() if now is None else now
    with _MERGE_BLOCKED_LOCK:
        last=_MERGE_BLOCKED_SEEN.get(key)
        if last is not None and now-last<3600:
            _MERGE_BLOCKED_SEEN[key+('n',)]=_MERGE_BLOCKED_SEEN.get(key+('n',),0)+1
            return False
        repeats=_MERGE_BLOCKED_SEEN.pop(key+('n',),0)
        if len(_MERGE_BLOCKED_SEEN)>5000:_MERGE_BLOCKED_SEEN.clear()
        _MERGE_BLOCKED_SEEN[key]=now
    import diagnostics
    diagnostics.event('catalog_episode_merge_blocked',title=key[0],season=key[1],episode=key[2],**({'repeats_last_hour':repeats} if repeats else {}))
    return True

def save_metadata(c,wid,m,state='manual'):
    m={k:v for k,v in m.items() if k not in ('suggestions','metadata_warnings')}
    row=c.execute('SELECT * FROM works WHERE id=?',(wid,)).fetchone()
    if not row:return
    if state!='manual' and m.get('state')!='user_confirmed' and FOREIGN_IDS&{str(m.get('reference_id') or ''),str(m.get('imdb_id') or '')}:
        # 0.6.338: letzte Sperre für alle Wege (Vorlage, Geschwister, Verbund, Import) – eine als fremd bekannte Kennung
        # wird für diesen Sender nicht gespeichert; das Werk bleibt, wie es ist. Von Hand gewählt bleibt erlaubt.
        if work_foreign_identity(c,wid,m):
            _foreign_blocked_event(m);return
    previous=json.loads(row['meta'])
    if any(previous.get(k)!=m.get(k) for k in ('title','kind','year','reference_id','provider')):
        c.execute('DELETE FROM artwork_checks WHERE work_id=?',(wid,))
        m.pop('fanart',None);m.pop('artwork_provider',None)
        for field in ('networks','studios','ratings','imdb_id','discovery_enriched','show_description'):
            if m.get(field)==previous.get(field):m.pop(field,None)
    elif (state!='manual' and not normalized_genres(m.get('genres')) and normalized_genres(previous.get('genres'))
          and previous.get('reference_id') and str(previous.get('state') or '')!='format'):
        # 0.6.374 (Air-Diagnose 0.6.366 G-P: rund 7.500 Werke – SWR Aktuell, Sport-Arena, Landesschau – verloren bei der
        # Wiederholungsprüfung ihr Genre und bekamen es erst beim nächsten Genre-Durchgang wieder, etwa täglich seit 1.12.):
        # dieselbe Kennung wird erneut gespeichert, der Anbieter nennt diesmal kein Genre – das vorhandene Genre und seine
        # Quelle bleiben. Bei anderer Kennung, Art oder anderem Titel gilt wie bisher nur, was die neue Kennung mitbringt.
        m['genres']=list(previous['genres'])
        if previous.get('genre_source'):m['genre_source']=previous['genre_source']
    spelled=broadcaster_spelling(m.get('title'),row['topic'] if 'topic' in row.keys() else '') if m.get('kind')=='series' else None
    if spelled:m['title']=spelled
    original_dest=canonical(m) or wid
    alias=c.execute('SELECT new_id FROM work_aliases WHERE old_id=?',(original_dest,)).fetchone()
    dest=alias[0] if alias else original_dest
    old=c.execute('SELECT state,meta,attempts,next_try FROM works WHERE id=?',(dest,)).fetchone()
    if (old and dest!=wid and m.get('kind')=='series' and state!='manual' and m.get('state')!='user_confirmed'
            and episode_holder_conflict(c,wid,dest,m)):
        # 0.6.298: nicht zusammenführen – das Werk bleibt mit seiner Reihe erkannt, die Folge offen („lieber offen als falsch verbunden“)
        m=dict(m,episode_verified=False,state='work_identified',reason=EPISODE_HOLDER_REASON,episode_conflict=EPISODE_HOLDER_REASON)
        if state=='matched':state='identified'
        _merge_blocked_event(m)
        dest=wid;alias=None
        old=c.execute('SELECT state,meta,attempts,next_try FROM works WHERE id=?',(dest,)).fetchone()
    if old and old['state']=='manual' and state!='manual':
        m=json.loads(old['meta']);state='manual'
    elif old and old['state']=='matched' and state=='identified':
        # Never downgrade an already confirmed film to a weaker work-only result.
        m=json.loads(old['meta']);state='matched'
    elif old and m.get('kind')=='movie' and state in ('matched','manual','identified'):
        previous_dest=json.loads(old['meta'])
        identity_agrees=(previous_dest.get('kind')=='movie' and (
            (previous_dest.get('provider')==m.get('provider') and
             previous_dest.get('reference_id') and previous_dest.get('reference_id')==m.get('reference_id'))
            or bool(alias and original_dest!=dest)))
        if identity_agrees and state!='manual':
            incoming=normalized_genres(m.get('genres') or [])
            combined=normalized_genres(incoming+list(previous_dest.get('genres') or []))
            m['genres']=combined
            if len(combined)>len(incoming):m['genre_source']='Mehrere bestätigte Quellen'
    # Retain attempt history when a provisional work moves to a canonical ID.
    # Otherwise every merge silently turns a repeat into an apparent first pass.
    seen_attempts=max(int(row['attempts'] or 0),int(old['attempts'] or 0) if old else 0)
    due=max(float(row['next_try'] or 0),float(old['next_try'] or 0) if old else 0)
    # 0.6.92 (Befund Kinderecke-Thread 22.11.2026): a move to the canonical ID created the new row without the
    # offer topic (works.topic ''), so topic rules (Reihe, Kinderecke, Sendung) no longer saw the work.
    c.execute("""INSERT INTO works(id,title,kind,year,show_key,meta,state,updated,attempts,next_try,topic)
        VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
        title=excluded.title,kind=excluded.kind,year=excluded.year,show_key=excluded.show_key,
        meta=excluded.meta,state=excluded.state,updated=excluded.updated,
        attempts=MAX(works.attempts,excluded.attempts),
        topic=CASE WHEN COALESCE(works.topic,'')='' THEN excluded.topic ELSE works.topic END""",
        (dest,m['title'],m['kind'],m.get('year'),showkey(m),json.dumps(m),state,time.time(),seen_attempts,due,row['topic'] or ''))
    c.execute('DELETE FROM work_genres WHERE work_id=?',(dest,))
    m['genres']=normalized_genres(m.get('genres'))
    c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),dest))
    for genre in m.get('genres',[]):c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(dest,genre))
    if dest!=wid:
        c.execute('INSERT OR IGNORE INTO downloaded_items SELECT ?,path,finished FROM downloaded_items WHERE identity=?',(dest,wid))
        c.execute('UPDATE offers SET work_id=? WHERE work_id=?',(dest,wid))
        c.execute('INSERT OR REPLACE INTO work_aliases VALUES(?,?)',(wid,dest))
        c.execute('UPDATE work_aliases SET new_id=? WHERE new_id=?',(dest,wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,));c.execute('DELETE FROM works WHERE id=?',(wid,))
    if m.get('kind')!='unknown':
        c.execute('DELETE FROM film_hints WHERE work_id IN (?,?)',(wid,dest))
    if m.get('kind')=='movie' and state in ('matched','manual','identified'):
        return reconcile_movie_duplicates(c,dest)
    return dest

def _movie_evidence(c,w):
    """Return per-work evidence, not merely a matching genre or a title string."""
    if not w or w['kind']!='movie' or w['state'] not in ('matched','manual','identified') or not w['year']:
        return None
    m=json.loads(w['meta'] or '{}')
    if m.get('kind')!='movie' or m.get('year')!=w['year']:return None
    durations=[int(r[0]) for r in c.execute(
        "SELECT json_extract(payload,'$.duration') FROM offers WHERE work_id=? AND active=1",
        (w['id'],)) if isinstance(r[0],(float,int)) and r[0]>600]
    imdb=str(m.get('imdb_id') or (m.get('reference_id') if m.get('provider') in ('IMDb Offline','OMDb') else '') or '').strip()
    return {'row':w,'meta':m,'title_key':key(w['title']),'durations':durations,'imdb_id':imdb,
            'ref':str(m.get('reference_id') or ''),'provider':str(m.get('provider') or '')}

def _same_confirmed_movie(a,b):
    """Two entries may merge only with shared film evidence; genres never prove identity."""
    if not a or not b or a['title_key']!=b['title_key'] or a['row']['year']!=b['row']['year']:
        return False
    if a['row']['state']=='manual' and b['row']['state']=='manual':
        # Two separately edited records are kept until the user explicitly resolves them.
        return False
    if a['provider']==b['provider'] and a['ref'] and b['ref'] and a['ref']!=b['ref']:
        return False
    if a['imdb_id'] and b['imdb_id'] and a['imdb_id']!=b['imdb_id']:
        return False
    if a['imdb_id'] and a['imdb_id']==b['imdb_id']:return True
    if a['provider']==b['provider'] and a['ref'] and a['ref']==b['ref']:return True
    # Different verified providers: identical film title, release year and close
    # broadcaster runtimes give independent evidence. Without runtimes, no merge.
    if a['row']['state'] not in ('matched','manual') or b['row']['state'] not in ('matched','manual'):
        return False
    if not a['ref'] or not b['ref'] or not a['durations'] or not b['durations']:
        return False
    return any(abs(x-y)<=min(300,max(x,y)*.05) for x in a['durations'] for y in b['durations'])

def _merge_confirmed_movie(c,a,b):
    """Preserve offers, downloads, manual changes, metadata and genre evidence."""
    def score(v):
        m=v['meta'];w=v['row']
        return (w['state']=='manual',w['id']==canonical(m),w['state']=='matched',
                bool(m.get('poster')),len(m.get('genres') or []))
    keep,other=sorted((a,b),key=score,reverse=True)
    target=keep['row']['id'];old=other['row']['id']
    preferred=dict(keep['meta']);extra=other['meta']
    # Manual genre edits are authoritative. Otherwise a verified provider's
    # smaller genre list must not erase previously verified genres.
    if keep['row']['state']!='manual':
        previous=normalized_genres(preferred.get('genres') or [])
        combined=normalized_genres(previous+list(extra.get('genres') or []))
        preferred['genres']=combined
        if combined!=previous:preferred['genre_source']='Mehrere bestätigte Quellen'
    for field in ('poster','fanart','description','show_description','rating','rating_source',
                  'votes','imdb_id','networks','studios','show_credits','ratings'):
        if preferred.get(field) in (None,'',[],{}):
            if extra.get(field) not in (None,'',[],{}):preferred[field]=extra[field]
    c.execute('UPDATE works SET meta=?,updated=? WHERE id=?',(json.dumps(preferred),time.time(),target))
    c.execute('DELETE FROM work_genres WHERE work_id=?',(target,))
    for genre in normalized_genres(preferred.get('genres') or []):
        c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(target,genre))
    c.execute('UPDATE offers SET work_id=? WHERE work_id=?',(target,old))
    c.execute('INSERT OR IGNORE INTO downloaded_items SELECT ?,path,finished FROM downloaded_items WHERE identity=?',(target,old))
    c.execute('INSERT OR IGNORE INTO artwork_checks SELECT ?,next_try FROM artwork_checks WHERE work_id=?',(target,old))
    c.execute('INSERT OR IGNORE INTO format_dirty SELECT ? FROM format_dirty WHERE work_id=?',(target,old))
    c.execute('INSERT OR REPLACE INTO work_aliases VALUES(?,?)',(old,target))
    c.execute('UPDATE work_aliases SET new_id=? WHERE new_id=?',(target,old))
    set_state(c,'movie_dedup_total_v0521',get_state(c,'movie_dedup_total_v0521',0)+1)
    for table,field in (('work_genres','work_id'),('artwork_checks','work_id'),
                        ('metadata_priority','work_id'),('format_dirty','work_id')):
        c.execute('DELETE FROM '+table+' WHERE '+field+'=?',(old,))
    c.execute('DELETE FROM works WHERE id=?',(old,))
    return target

# 0.6.213 (Björn 1.12.2026, Bildschirmfoto „ARD, ZDF & Co. → Filme“: „3 1/2 Stunden“ und „12 heißt: Ich liebe dich“ doppelt;
# Probe vom M4, 85 Titel mit mehreren Film-Werken): dieselbe Fernsehfassung lag in zwei Werken, weil
#  - die Titel nur in Satzzeichen abweichen („3 ½ Stunden“/„3 1/2 Stunden“, „Zielfahnder: …“/„Zielfahnder - …“) – gesucht
#    wurde nur nach genau gleichem Titel,
#  - IMDb und TMDB ein Jahr auseinanderliegen (12 heißt … 2007/2008, Der Waldmacher 2021/2022) – bei gleicher Laufzeit auf
#    wenige Sekunden,
#  - ein Werk noch „prüfen“ ist (3sat-Angebot ohne Treffer) und das andere schon erkannt (ARD), bei sekundengleicher Laufzeit,
#  - zwei Werke denselben Eintrag tragen (Wikidata Q…, TMDB-Nummer, ARD-crid mit „/audiodeskription“) oder
#  - eine Hör-/Audiodeskriptionsfassung desselben Senders und derselben Sendung eine andere Beschreibung hat.
# Lieber offen lassen als falsch verbinden: immer gleicher Titelschlüssel, nie zwei verschiedene Einträge desselben
# Anbieters oder zwei IMDb-Nummern, Laufzeiten müssen passen (je unsicherer die Werke, desto enger).
TWIN_STATES=('matched','manual','identified','review','retry','pending')
TWIN_NEAR_YEAR_SECONDS=10      # Jahr ±1 zwischen zwei erkannten Werken
TWIN_OPEN_SECONDS=6            # ein Werk noch ohne bestätigten Eintrag
TWIN_OPEN_MIN=40*60            # … nur bei Filmlänge
TWIN_LONG_TITLE=15          # 0.6.215: Titelschlüssel ab 15 Zeichen …
TWIN_LONG_MIN=60*60         # … ab Spielfilmlänge …
TWIN_LONG_SHARE=.02         # … ±2 % Laufzeit für ein noch offenes Werk
TWIN_SPECIAL_SECONDS=3         # Hörfassung/Audiodeskription desselben Senders und derselben Sendung
TWIN_GROUP_MAX=12
ARD_VERSION_SUFFIX=re.compile(r'/(?:audiodeskription|gebaerdensprache|gebärdensprache|originalversion|untertitel)$',re.I)

def twin_reference(provider,ref):
    """ARD-crids der Fassungen tragen die crid des Films plus „/audiodeskription“ (base64) – gleiche Kennung des Films."""
    ref=str(ref or '')
    if provider!='ARD Mediathek' or not ref:return ref
    import base64,binascii
    try:raw=base64.urlsafe_b64decode(ref+'='*(-len(ref)%4)).decode('utf-8')
    except (binascii.Error,UnicodeDecodeError,ValueError):return ref
    if not raw.startswith('crid://'):return ref
    return ARD_VERSION_SUFFIX.sub('',raw)

def _twin_evidence(c,w):
    if not w or w['kind']!='movie' or w['state'] not in TWIN_STATES:return None
    try:m=json.loads(w['meta'] or '{}')
    except (TypeError,ValueError):return None
    if m.get('kind')!='movie' or m.get('video_role') or m.get('live'):return None
    offers=[]
    for payload,special_kind in c.execute('SELECT payload,special FROM offers WHERE work_id=? AND active=1',(w['id'],)):
        try:offers.append((json.loads(payload),special_kind or ''))
        except (TypeError,ValueError):continue
    if not offers:return None
    durations=sorted({int(r.get('duration')) for r,_ in offers if isinstance(r.get('duration'),(int,float)) and r.get('duration')>=300})
    provider=str(m.get('provider') or '')
    ref=str(m.get('reference_id') or '') if provider not in ('MediathekViewWeb','') else ''
    imdb=str(m.get('imdb_id') or (ref if provider in ('IMDb Offline','OMDb') else '') or '').strip()
    year=w['year'] if isinstance(w['year'],int) else None
    return {'row':w,'meta':m,'title_key':key(w['title']),'durations':durations,'imdb_id':imdb,'year':year,
            'ref':twin_reference(provider,ref),'provider':provider,
            'verified':w['state'] in ('matched','manual') and bool(ref),
            'all_special':all(sp for _,sp in offers),
            'senders':{(key(r.get('channel')),key(r.get('topic'))) for r,_ in offers}}

def _close(a,b,limit):
    return any(abs(x-y)<=(limit(x,y) if callable(limit) else limit) for x in a['durations'] for y in b['durations'])
def _usual(x,y):return min(300,max(x,y)*.05)

def same_movie_twin(a,b):
    """Gleiche Fernsehfassung eines Films in zwei Werken? Regeln siehe oben; im Zweifel False."""
    if not a or not b or a['row']['id']==b['row']['id'] or a['title_key']!=b['title_key'] or not a['title_key']:return False
    if a['row']['state']=='manual' and b['row']['state']=='manual':return False
    if a['provider']==b['provider'] and a['ref'] and b['ref'] and a['ref']!=b['ref']:return False
    if a['imdb_id'] and b['imdb_id'] and a['imdb_id']!=b['imdb_id']:return False
    ya,yb=a['year'],b['year']
    if ya and yb and abs(ya-yb)>1:return False
    if not a['durations'] or not b['durations']:
        # ohne Laufzeit nur bei derselben Kennung und demselben Jahr
        return bool(ya and ya==yb and ((a['imdb_id'] and a['imdb_id']==b['imdb_id']) or
                                       (a['provider']==b['provider'] and a['ref'] and a['ref']==b['ref'])))
    if (a['imdb_id'] and a['imdb_id']==b['imdb_id']) or (a['provider']==b['provider'] and a['ref'] and a['ref']==b['ref']):
        return _close(a,b,_usual) if not (ya and ya==yb) else True
    if a['verified'] and b['verified']:
        if ya and ya==yb:return _close(a,b,_usual)
        return bool(ya and yb) and _close(a,b,TWIN_NEAR_YEAR_SECONDS)
    if ya and yb and ya!=yb:return False
    if (a['all_special'] or b['all_special']) and a['senders']&b['senders'] and _close(a,b,TWIN_SPECIAL_SECONDS):
        return True
    if min(a['durations'])<TWIN_OPEN_MIN or min(b['durations'])<TWIN_OPEN_MIN:return False
    if _close(a,b,TWIN_OPEN_SECONDS):return True
    # 0.6.215 (BEFUND-06211-06213, Doppel-Rest: „Der Zürich-Krimi: Borchert und der fatale Irrtum“ 5367/5281 s,
    # „Vogelperspektiven“ 5394/5308 s – Sender schneiden Vor-/Abspann verschieden): bei einem langen, unverwechselbaren
    # Titel und Spielfilmlänge genügen ±2 %
    return (len(a['title_key'])>=TWIN_LONG_TITLE and min(a['durations'])>=TWIN_LONG_MIN and min(b['durations'])>=TWIN_LONG_MIN
            and _close(a,b,lambda x,y:max(x,y)*TWIN_LONG_SHARE))

def _merge_twin_group(c,rows):
    """Werke einer Titelgruppe paarweise zusammenführen, bis nichts mehr passt. Gibt [(behalten, Titel)] zurück."""
    merged=[];ev=[_twin_evidence(c,r) for r in rows];ev=[e for e in ev if e]
    changed=True
    while changed and len(ev)>1:
        changed=False
        for i in range(len(ev)):
            for j in range(i+1,len(ev)):
                if same_movie_twin(ev[i],ev[j]):
                    target=_merge_confirmed_movie(c,ev[i],ev[j])
                    merged.append((target,ev[i]['row']['title']))
                    gone={ev[i]['row']['id'],ev[j]['row']['id']}-{target}
                    keep=c.execute('SELECT * FROM works WHERE id=?',(target,)).fetchone()
                    ev=[e for k,e in enumerate(ev) if k not in (i,j) and e['row']['id'] not in gone]
                    fresh=_twin_evidence(c,keep)
                    if fresh:ev.append(fresh)
                    changed=True;break
            if changed:break
    return merged

def reconcile_movie_duplicates(c,wid,max_candidates=40):
    """Merge conservative, independently verified duplicates of one movie.

    Ambiguous films (missing year/runtime, different years, mismatched provider
    references) remain separate. 0.6.213: candidates by title key (Satzzeichen) and year ±1 over the movie index;
    open works without year are left to merge_movie_twins after the import.
    """
    w=c.execute('SELECT * FROM works WHERE id=?',(wid,)).fetchone()
    if not w or w['kind']!='movie' or not w['year']:return wid
    k=key(w['title'])
    ids=[r[0] for r in c.execute("""SELECT id,title FROM works WHERE kind='movie' AND year BETWEEN ? AND ?
          AND state IN ('matched','manual','identified','review','retry','pending') AND id<>?""",
          (w['year']-1,w['year']+1,wid)) if key(r[1])==k]
    if not ids or len(ids)>max_candidates:return wid  # too ambiguous, leave intact
    rows=[w]+[c.execute('SELECT * FROM works WHERE id=?',(i,)).fetchone() for i in ids]
    done=_merge_twin_group(c,rows)
    if not done:return wid
    # the work that holds the original offers now
    alias=c.execute('SELECT new_id FROM work_aliases WHERE old_id=?',(wid,)).fetchone()
    return alias[0] if alias and not c.execute('SELECT 1 FROM works WHERE id=?',(wid,)).fetchone() else wid

def merge_movie_twins(c,limit_groups=None):
    """0.6.213: one pass over all film works, grouped by title key (no network, ~0.2 s for 20,000 works).
    Returns (merged, samples)."""
    groups={}
    for wid,title in c.execute("SELECT id,title FROM works WHERE kind='movie' AND state IN ('matched','manual','identified','review','retry','pending')"):
        groups.setdefault(key(title),[]).append(wid)
    merged=[];checked=0
    for k,ids in groups.items():
        if len(ids)<2 or len(ids)>TWIN_GROUP_MAX or not k:continue
        checked+=1
        if limit_groups and checked>limit_groups:break
        rows=[r for r in (c.execute('SELECT * FROM works WHERE id=?',(i,)).fetchone() for i in ids) if r]
        merged+=_merge_twin_group(c,rows)
    if merged:invalidate_listings()
    return len(merged),[t for _,t in merged[:20]]

def deduplicate_movie_batch(c,limit=200):
    """Incremental one-time upgrade of older catalogues, bounded per transaction."""
    state='movie_dedup_cursor_v0521';cursor=get_state(c,state,0)
    if cursor=='complete':return 0,0
    rows=c.execute("""SELECT rowid,id FROM works WHERE rowid>? AND kind='movie'
          AND year IS NOT NULL AND state IN ('matched','manual','identified')
          ORDER BY rowid LIMIT ?""",(cursor,limit)).fetchall()
    before=get_state(c,'movie_dedup_total_v0521',0)
    for row in rows:
        cursor=row['rowid']
        if not c.execute('SELECT 1 FROM works WHERE id=?',(row['id'],)).fetchone():continue
        reconcile_movie_duplicates(c,row['id'])
    set_state(c,state,cursor if rows else 'complete')
    return len(rows),get_state(c,'movie_dedup_total_v0521',0)-before

def match_meta(meta,source=None):
    """Diagnose Air 23.11.2026 (0.6.116: 18 von 18 3sat-Filmen mit Titelzusatz „prüfen“): the work's own meta has no
    year – only the search copy took the year from „… - Spielfilm, USA 1993“ (0.6.97). Without it a film is matched
    only when the running time agrees (8 Mile on the Pro did, „Lauf Junge lauf“ on the Air did not). Matching uses the
    title year like a broadcaster year; ±1 still needs the running time (matching.year_close)."""
    if not meta or meta.get('year') or meta.get('kind') not in ('movie','unknown'):return meta
    import metadata
    year=metadata.film_suffix_year(meta.get('title')) or metadata.film_suffix_year((source or {}).get('title'))
    return dict(meta,year=year) if year else meta

# 0.6.181 (Probelauf probe_0679 Teil B, Diagnose Pro 29.11.2026 V6/V9): zwei harmlose Laufzeit-Widersprüche bei Filmen.
# Mehrteiler: „Spuren der Rache (1/2)“ 87 min, IMDb-Film „Spuren der Rache“ 176 min – jeder Teil ist ein Teil des Films
# (IMDb führt die Gesamtlänge). TV-Fassung: „Der weite Himmel - Spielfilm, USA 1952“ 115 min, IMDb 140 min – Titel und
# Jahr nennt der Sender selbst; Fernsehfassungen sind gekürzt, Dokumentarfilme oft auf 52 min (Die Giacomettis 52/104).
RUNTIME_PART=re.compile(r'\(\s*0?(\d)\s*/\s*0?(\d)\s*\)')
# 0.6.183 (Mac-Prüfung 0.6.181, b): die ARD nennt dieselben Teile auch kurz „Spuren der Rache (1)“, „Das Konto (2)“ – die
# Zahl der Teile ergibt dann allein die IMDb-Gesamtlänge (genau ein n von 2 bis 4 passt, ±15 %).
RUNTIME_PART_SHORT=re.compile(r'\(\s*0?([1-4])\s*\)')
RUNTIME_PART_TOLERANCE=.15
RUNTIME_CUT=(.7,1.3)
RUNTIME_CUT_DOC=(.45,1.3)
RUNTIME_EXPLAIN_MIN=40*60
# 0.6.333 (PROBE-06332-LAUFZEIT, 25 offene Filme mit einzigem Einwand Laufzeit, am Mac von Hand): Dokumentarfilme laufen
# im Fernsehen gekürzt (52/90, 57/94, 60/95) – 12 von 12 mit Verhältnis 0,5–0,9 waren derselbe Film, auch ohne Jahr des
# Senders. Nur mit IMDb-Genre Documentary, exaktem Titel und genau einem gleichnamigen IMDb-Film. Bewusst NICHT: Spielfilme
# ohne Jahr (gleichnamige Remakes; Der Medicus 91/155 ist ein Teil), Langfassungen (2 von 4 unklar), unter 0,5 (fremd).
# 0.6.334: nur für Werke, die schon als Film eingeordnet sind – die Probe prüfte nur diese; „unbekannte“ Werke (ARD
# „Dokumentationen“: „Geparden“ 43 min gegen einen IMDb-Film von 1989) erst nach eigener Probe (probe_06334_laufzeit_unbekannt).
RUNTIME_DOC_CUT=(.5,.9)
# 0.6.335 (PROBE-06334-LAUFZEIT-UNBEKANNT, 208 Werke, am Mac von Hand): auch für „unbekannte“ Werke – 37 von 37 mit
# IMDb-Genre Documentary und 0,5–0,9 derselbe Film. ALLE Fremden dort (Geparden ≠ Disney „Cheetah“, Turbulencia,
# Großstadtspatzen) haben bei IMDb kein Documentary: das Genre zählt deshalb nur aus dem IMDb-Eintrag selbst
# (``imdb_genres``), nie aus Senderangaben oder der Rubrik „Dokumentationen“. Dazu die Langfassung 1,1–1,25 (ARTE zeigt
# 52 min, IMDb führt 43–44): 22 derselbe, der eine Fremde ohne Documentary.
RUNTIME_DOC_LONG=(1.1,1.25)
RUNTIME_DIRECTOR=(.4,1.8)
RUNTIME_NOT_A_CUT=re.compile(r'(?i)\bkurzfilm\b|\bkurzfassung\b|\bausschnitt\b|\bteil\s*\d|\bfolge\s*\d')
RUNTIME_DOC_LONG_YEARS=10
def doc_long_recent(source,c):
    """0.6.346 (BEFUND-06345 H2: ARD „Elizabeth Taylor“, 51 min, neue Doku → IMDb-Fernsehfilm „Elizabeth Taylor“ 1996, 43 min):
    die Langfassung (Sender zeigt mehr als IMDb führt) gilt nur für einen Film der letzten zehn Jahre vor der Ausstrahlung –
    eine alte gleichnamige Doku in längerer Fassung ist fast immer ein anderer Film. Ohne Sendedatum oder Jahr: nicht."""
    try:
        year=int(c.get('year') or 0);aired=time.gmtime(float(source.get('timestamp') or 0)).tm_year if source.get('timestamp') else 0
    except (TypeError,ValueError,OverflowError,OSError):return False
    return bool(year and aired and 0<=aired-year+1 and aired-year<=RUNTIME_DOC_LONG_YEARS)
def runtime_explained(meta,source,rows):
    """``rows`` with the running-time contradiction of at most one IMDb film cleared when a Mehrteiler part or the
    broadcaster's own title and year explain it (marked ``runtime_explained``); otherwise ``rows`` unchanged."""
    import metadata
    source=source or {};meta=meta or {}
    if meta.get('kind') not in ('movie','unknown'):return rows
    title=str(source.get('title') or meta.get('title') or '')
    try:duration=int(float(source.get('duration') or 0))
    except (TypeError,ValueError):return rows
    if duration<RUNTIME_EXPLAIN_MIN:return rows
    part=RUNTIME_PART.search(title)
    parts=int(part.group(2)) if part and 1<=int(part.group(1))<=int(part.group(2))<=4 and int(part.group(2))>=2 else 0
    short=None if part else (RUNTIME_PART_SHORT.search(title) or metadata.PART_ORDINAL.search(title))
    number=int(part.group(1)) if parts else (int(next(g for g in short.groups() if g)) if short else 0)
    year=metadata.film_suffix_year(title) or metadata.film_suffix_year(meta.get('title'))
    doc=bool(re.search(r'(?i)\bDokumentarfilm\b',title))
    found=[]
    for i,c in enumerate(rows):
        if c.get('kind')!='movie' or c.get('provider')!='IMDb Offline' or not c.get('runtime_mismatch'):continue
        try:ref=float(c.get('imdb_runtime_seconds') or 0);similarity=float(c.get('similarity') or 0)
        except (TypeError,ValueError):continue
        # 0.6.183 (Mac-Prüfung 0.6.181, a: „Die Giacomettis – Eine außergewöhnliche Künstlerfamilie – Dokumentarfilm von
        # Susanna Fanzun, Schweiz 2023“): der Treffer über einen Titelteil (metadata.film_part_candidates) wurde nur wegen
        # der Laufzeit auf 0,9 gesetzt; mit Senderjahr = IMDb-Jahr zählt er für die Fassungsregel wie ein exakter Titel
        part_hit=bool(c.get('title_part')) and not parts and not short and year and str(c.get('year'))==str(year)
        if not ref or (similarity<.999 and not part_hit):continue
        if short:
            # Teilezahl aus der Gesamtlänge; Jahr ±1 (ARD „Das Konto“ 2003, IMDb 2004) – die Länge belegt den Film
            if meta.get('year') and c.get('year') and abs(int(meta['year'])-int(c['year']))>1:continue
            fits=[n for n in range(max(2,number),5) if abs(n*duration-ref)<=RUNTIME_PART_TOLERANCE*ref]
            if len(fits)==1:found.append((i,'mehrteiler',fits[0]))
            continue
        if meta.get('year') and c.get('year') and str(meta['year'])!=str(c['year']):continue
        if parts and abs(parts*duration-ref)<=RUNTIME_PART_TOLERANCE*ref:found.append((i,'mehrteiler',parts))
        elif not parts and year and str(c.get('year'))==str(year):
            lo,hi=RUNTIME_CUT_DOC if doc else RUNTIME_CUT
            if lo<=duration/ref<=hi:found.append((i,'fassung',0))
        elif (not parts and not year and similarity>=.999 and not c.get('title_part') and not RUNTIME_NOT_A_CUT.search(title)
                and 'documentary' in {str(g).casefold() for g in (c.get('imdb_genres') or [])}
                and (RUNTIME_DOC_CUT[0]<=duration/ref<=RUNTIME_DOC_CUT[1]
                     or RUNTIME_DOC_LONG[0]<=duration/ref<=RUNTIME_DOC_LONG[1] and doc_long_recent(source,c))
                and sum(1 for o in rows if o.get('kind')=='movie' and o.get('provider')=='IMDb Offline'
                        and float(o.get('similarity') or 0)>=.999)==1):
            found.append((i,'doku_fassung' if duration<ref else 'doku_langfassung',0))
        elif (not parts and c.get('director_agrees') is True and similarity>=.999 and not c.get('title_part')
                and not RUNTIME_NOT_A_CUT.search(title) and RUNTIME_DIRECTOR[0]<=duration/ref<=RUNTIME_DIRECTOR[1]
                and sum(1 for o in rows if o.get('director_agrees') is True)==1):
            # 0.6.340 (PROBE-06340-FILM-VON: 5 von 6 sicher derselbe Film, der sechste ein 2-Minuten-Trailer): der Sender
            # nennt die Regie dieses Films – eine andere Fassung (Hirschfeld 52/90, Lotte Tobisch 42/29)
            found.append((i,'regie',0))
    if len(found)!=1:return rows
    # a second film of the same title and year without contradiction would make the choice ambiguous: leave it to matching
    i,why,parts=found[0]
    out=list(rows)
    fixed=dict(out[i],runtime_mismatch=False,runtime_agrees=True,runtime_explained=why)
    if out[i].get('title_part') and float(out[i].get('similarity') or 0)<.999:
        fixed.update(similarity=1.0,confidence='high')
    if why=='mehrteiler':
        # each part stays a work of its own (canonical id with the part), named with its part for the Mehrteiler tile
        fixed.pop('video_role_needs_review',None)
        fixed.update(film_part=number,film_parts=parts,title='%s (%d/%d)'%(fixed.get('title') or '',number,parts))
    out[i]=fixed
    return out

SHORT_FILM_LABEL=re.compile(r'(?i)\s[-–]\s+Kurzfilm\b')
SHORT_FILM_YEAR_RANGE=(600,45*60)
def short_film_year(meta,source,rows):
    """0.6.344 (PROBE-06344-OFFENE-GRUENDE, Film 5: Affenmädchen, Käfigtiger, Kreuzende Linien, Genau wie früher, Mrs.
    McCutcheon, Ba Ham – 3sat „… - Kurzfilm, Deutschland 2020“, Datenbank 2021): der Sender nennt das Produktionsjahr eines
    Kurzfilms, die Datenbank das Jahr der Festivalpremiere. matching.year_close gilt erst ab 40 min; hier: der Sender nennt
    das Video selbst „Kurzfilm“ mit Jahr, das Video läuft 10–45 min, genau ein Film-Kandidat trägt das Folgejahr, sein
    Titel stimmt, seine Laufzeit passt, und kein Film-Kandidat trägt das Senderjahr. Gegenproben der Probe bleiben offen:
    Schabernack 2022 → 1936, Outside 2024 → 1994."""
    source=source or {};meta=meta or {}
    if meta.get('kind') not in ('movie','unknown') or not SHORT_FILM_LABEL.search(str(source.get('title') or '')):return rows
    try:year=int(meta.get('year'));duration=float(source.get('duration') or 0)
    except (TypeError,ValueError):return rows
    if not SHORT_FILM_YEAR_RANGE[0]<=duration<=SHORT_FILM_YEAR_RANGE[1]:return rows
    films=[(i,c) for i,c in enumerate(rows) if c.get('kind')=='movie']
    if any(str(c.get('year') or '')==str(year) for _,c in films):return rows
    def fits(c):
        try:similar=float(c.get('similarity') or 0)>=.985
        except (TypeError,ValueError):similar=False
        return (similar and str(c.get('year') or '')==str(year+1) and c.get('runtime_agrees') and not c.get('runtime_mismatch')
                and not c.get('title_part') and c.get('director_agrees') is not False)
    hits=[(i,c) for i,c in films if fits(c)]
    # derselbe Film bei zwei Anbietern (TMDB und IMDb) zählt einmal
    if not hits or len({str(c.get('title') or '').casefold() for _,c in hits})!=1 or len({c.get('provider') for _,c in hits})!=len(hits):return rows
    out=list(rows)
    for i,c in hits:out[i]=dict(c,year_mismatch=False,year_explained='kurzfilm')
    return out

def short_film_works(c):
    """0.6.344: offene Werke mit aktivem Angebot „… - Kurzfilm, <Land> <Jahr>“, deren gespeicherte Vorschläge die Regel
    short_film_year erfüllen würden – einmal neu suchen. Nichts wird zugeordnet."""
    out=[]
    for wid,meta in c.execute("""SELECT id,meta FROM works WHERE kind IN ('movie','unknown') AND state IN ('review','retry')
            AND json_valid(meta) AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=works.id AND o.active=1 AND o.payload LIKE '%Kurzfilm%')""").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        source=best_source(c,wid) or {}
        rows=[dict(x,source_duration_seconds=x.get('source_duration_seconds') or source.get('duration')) for x in m.get('suggestions') or [] if isinstance(x,dict)]
        judged=match_meta({k:v for k,v in m.items() if k!='suggestions'},source)
        if any(r.get('year_explained')=='kurzfilm' for r in short_film_year(judged,source,rows)):out.append(wid)
    return out

def director_part_works(c):
    """0.6.344: offene Film-/unbekannte Werke ab 40 min ohne IMDb-Film als Vorschlag, deren Angebot die Regie nennt und
    deren Titel aus mehreren Teilen besteht – einmal neu suchen (metadata.film_part_director_candidates)."""
    import metadata
    out=[]
    for wid,meta in c.execute("""SELECT id,meta FROM works WHERE kind IN ('movie','unknown') AND state IN ('review','retry')
            AND json_valid(meta) AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=works.id AND o.active=1)""").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        if any(isinstance(s,dict) and s.get('kind')=='movie' and s.get('provider')=='IMDb Offline' for s in m.get('suggestions') or []):continue
        source=best_source(c,wid) or {}
        try:
            if float(source.get('duration') or 0)<40*60:continue
        except (TypeError,ValueError):continue
        if not metadata.film_title_parts(metadata.query_title(source.get('title') or m.get('title'))):continue
        if metadata.named_directors(' '.join(str(source.get(k) or '') for k in ('title','description'))):out.append(wid)
    return out

def year_film_works(c):
    """0.6.378: offene Filme ab 40 min mit aktivem Angebot, deren Sender das Jahr nennt (Feld oder Titelzusatz) und die
    keinen IMDb-Film als Vorschlag haben – einmal neu suchen (mehr als 20 gleichnamige Filme: imdb_archive.candidates mit
    Jahr; Titelteil mit Jahr: metadata.film_part_year_candidates). Nur Art Film; nichts wird zugeordnet."""
    import metadata
    out=[]
    for wid,title,meta in c.execute("""SELECT id,title,meta FROM works WHERE kind='movie' AND state IN ('review','retry')
            AND json_valid(meta) AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=works.id AND o.active=1)""").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        if any(isinstance(s,dict) and s.get('kind')=='movie' and s.get('provider')=='IMDb Offline' for s in m.get('suggestions') or []):continue
        source=best_source(c,wid) or {}
        try:
            if float(source.get('duration') or 0)<40*60:continue
        except (TypeError,ValueError):continue
        year=m.get('year')
        if (isinstance(year,int) and not isinstance(year,bool)) or metadata.film_suffix_year(source.get('title') or m.get('title') or title):out.append(wid)
    return out

SENDER_SLOT_SERIES=frozenset({'phoenix history','phoenix plus'})
SERIES_RUNTIME_FAR=(15*60,40*60,4)
def series_guards(meta,source,rows):
    """0.6.346 (BEFUND-06345 H1/H3): zwei Merkmale an Serien-Kandidaten ohne bestätigte Folge.
    ``sender_slot``: die „Serie“ ist ein Sendeplatz (SENDER_SLOT_SERIES) – Dokumentarfilme darunter sind eigene Filme.
    ``series_runtime_far``: das Werk ist nicht schon Serie, das Video läuft ab 40 min, die Serie hat Folgen bis 15 min und
    das Video ist mindestens viermal so lang – außer der Sender führt das Video selbst unter dieser Sendung (Thema =
    Serienname, Videotitel ein anderer)."""
    source=source or {};meta=meta or {}
    fold=lambda v:' '.join(re.sub(r'[\W_]+',' ',str(v or '').casefold()).split())
    topic=fold(source.get('topic'));own=fold(source.get('title'))
    try:duration=float(source.get('duration') or 0)
    except (TypeError,ValueError):duration=0
    short,long_,factor=SERIES_RUNTIME_FAR
    out=[]
    for r in rows:
        if r.get('kind')=='series' and not r.get('episode_verified'):
            name=fold(r.get('title'));extra={}
            if name in SENDER_SLOT_SERIES:extra['sender_slot']=True
            try:ref=float(r.get('reference_runtime_seconds') or 0)
            except (TypeError,ValueError):ref=0
            if (meta.get('kind')!='series' and 0<ref<=short and duration>=long_ and duration>=factor*ref
                    and not (topic and topic==name and own!=topic)):extra['series_runtime_far']=True
            if extra:r=dict(r,**extra)
        out.append(r)
    return out

def exact_now_works(c,archive,limit=2000):
    """0.6.346 (BEFUND-06345: „Love around the World - Dokumentarfilm von Davor und Andela Rostuha,“ blieb ohne Vorschlag in
    „prüfen“, obwohl der heutige Suchtitel den IMDb-Film exakt trifft – keine einmalige Neu-Suche erfasste es): offene
    Film-/unbekannte Werke ab 40 min OHNE IMDb-Vorschlag, deren heutiger Suchtitel im IMDb-Archiv mindestens einen Film
    findet – einmal neu suchen. Nichts wird zugeordnet."""
    import metadata
    out=[]
    for wid,kind,meta in c.execute("""SELECT id,kind,meta FROM works WHERE kind IN ('movie','unknown') AND state IN ('review','retry')
            AND json_valid(meta) AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0 AND meta NOT LIKE '%IMDb Offline%'
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=works.id AND o.active=1)""").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        source=best_source(c,wid) or {}
        try:
            if float(source.get('duration') or 0)<40*60:continue
        except (TypeError,ValueError):continue
        title=metadata.query_title(source.get('title') or m.get('title'))
        if not title:continue
        try:hits=archive.candidates(source,{'kind':'movie','title':title})
        except Exception:continue
        if any(h.get('kind')=='movie' for h in hits):out.append(wid)
        if len(out)>=limit:break
    return out

def film_named_series(meta,source,rows):
    """0.6.341 (BEFUND-06340 H1): nennt das Angebot „Film von <Name>“, bekommt jeder Serien-Kandidat ohne bestätigte Folge
    das Merkmal ``film_director_named`` (matching.FILM_NOT_SERIES_ISSUE) – das Einzelwerk bleibt offen, statt die
    gleichnamige Serie zu werden. Nicht, wenn der Sender das Video selbst unter dieser Sendung führt (Thema = gesuchter
    Name und der Videotitel ein anderer: „Terra X“ – „Film von …“ steht dort bei jeder Folge) oder das Werk schon Serie ist."""
    import metadata,matching
    source=source or {};meta=meta or {}
    if meta.get('kind') not in ('movie','unknown'):return rows
    if not metadata.named_directors(' '.join(str(source.get(k) or '') for k in ('title','description')),film_only=True):return rows
    fold=lambda v:' '.join(re.sub(r'[\W_]+',' ',str(v or '').casefold()).split())
    topic=fold(source.get('topic'));own=fold(source.get('title'))
    def programme(r):
        # der Sender führt das Video selbst unter dieser Sendung: Thema = Serienname, oder Titel „Serie – Folge“ (0.6.342)
        name=fold(r.get('title'))
        return bool(name and (topic==name and own!=topic or own.startswith(name+' ') and len(own)>len(name)+3))
    out=[];removed=False
    for r in rows:
        if r.get('kind')=='series' and not r.get('episode_verified') and not programme(r):
            r=dict(r,film_director_named=True);removed=True
        elif r.get('kind')=='movie' and r.get('director_agrees') is False:removed=True
        out.append(r)
    # 0.6.342 (BEFUND-06341 H1: ARD „Pumas“, Puma-Doku, „Film von …“ → IMDb-Film „Pumas“ ohne Jahr, Laufzeit, Regie – die
    # gleichnamige Serie fiel durch den Einwand oben weg, der leere Film blieb allein übrig): ein Film-Kandidat ohne Jahr,
    # Laufzeit und Regie-Beleg ist bei „Film von …“ kein Treffer; fiel in dieser Runde ein Gegner über die Regie weg,
    # braucht der verbleibende Film einen Beleg (Regie stimmt, Laufzeit passt oder Jahr des Senders).
    year=str(meta.get('year') or '')
    for i,r in enumerate(out):
        if r.get('kind')!='movie' or r.get('director_agrees') is not None:continue
        proof=bool(r.get('runtime_agrees') and not r.get('runtime_mismatch')) or bool(year and str(r.get('year') or '')==year)
        empty=not r.get('year') and not matching.reference_runtime(r)
        if (empty or removed) and not proof:out[i]=dict(r,film_unproven=True)
    return out

SENDUNG_FILM_RUBRIC=re.compile(r'(?i)film|kino|cin[eé]ma|movie')
def sendung_film(meta,source,rows):
    """0.6.361 (PROBE-06361-HALTEGRUND, Handprüfung: SRF-Gesprächssendung „nachtwach“, Ausgabe „Bald“ (53 min) → TMDB-Spielfilm
    „Bald“ 2024 – der einzige Fehlgriff unter 231): ein Werk unbekannter Art, das der Sender unter einer benannten Sendung
    führt (Thema weder Rubrik noch Film-Rubrik noch der Titel selbst), wird nur mit Laufzeitbeleg zum gleichnamigen Film.
    Film-Kandidaten ohne Beleg bekommen ``sendung_film_unproven`` (matching.SENDUNG_FILM_ISSUE) und bleiben Vorschlag."""
    import metadata
    source=source or {};meta=meta or {}
    if meta.get('kind')!='unknown':return rows
    topic=str(source.get('topic') or '').strip();tk=key(topic);name=key(metadata.query_title(source.get('title') or meta.get('title') or ''))
    if not tk or not name or metadata.generic_topic(topic) or tk in FORMAT_GENERIC or SENDUNG_FILM_RUBRIC.search(topic):return rows
    if tk==name or name.startswith(tk+' ') or tk.startswith(name+' '):return rows
    # 0.6.362 (BEFUND-06361: nach dem Wegfall des Films gewann die gleichnamige SERIE ohne Einwand – „Hypnose“ (DW) → IMDb-
    # Serie 2007, „Menschen“ (SRF Fensterplatz) → 1982, „Aids“ (Schlips) → 2011, 10 von 10 falsch): eine Serie, die wie der
    # BEITRAG heißt (nicht wie die Sendung), gilt ebenso nur mit bestätigter Folge
    out=[]
    for r in rows:
        if (r.get('kind')=='movie' and not (r.get('runtime_agrees') and not r.get('runtime_mismatch'))
                and not r.get('runtime_explained') and r.get('director_agrees') is not True):
            r=dict(r,sendung_film_unproven=True)
        elif r.get('kind')=='series' and not r.get('episode_verified') and key(r.get('title'))==name:   # nur der ganze Beitragstitel
            r=dict(r,sendung_series_unproven=True)
        out.append(r)
    return out

COUNTED_PARTS_MIN=3
def counted_parts_film(meta,source,rows):
    """0.6.380 (PROBE-06380-SERIE-ALS-FILM: ARTE „Mum - Saison 1 (1/6)“, „Trigonometry (1/8)“, „Everything’s Gonna Be Okay -
    Saison 1 (3/10)“, ORF „The Team (1/4)“ – jede Folge wurde der gleichnamige Film, gleiche Kennung legte alle Folgen zu
    EINEM Film-Werk zusammen): zählt der Sender Teil n von N mit N ≥ 3, ist ein gleichnamiger Film nur dann dieses Werk, wenn
    seine Länge die Teile erklärt (runtime_explained „mehrteiler“: Der Medicus). Sonst counted_parts_film
    (matching.COUNTED_PARTS_ISSUE) – der Film bleibt Vorschlag. Zweiteiler „(1/2)“ sind nicht betroffen."""
    source=source or {}
    parts=SERIES_PARTS.search(str(source.get('title') or (meta or {}).get('title') or ''))
    if not parts or int(parts.group(2))<COUNTED_PARTS_MIN or not 1<=int(parts.group(1))<=int(parts.group(2)):return rows
    return [dict(r,counted_parts_film=True) if r.get('kind')=='movie' and r.get('runtime_explained')!='mehrteiler' else r for r in rows]

def director_explained(meta,source,rows):
    """0.6.341 (BEFUND-06340 H2: „Hirschfeld – Unbekannter Bekannter“, „Der Wettbewerb“ – Regie stimmt, das Jahr des Senders
    weicht ab): die Regie des Senders passt zu genau einem gleichnamigen IMDb-Film (exakter Titel, Video ab 40 min,
    Längenverhältnis RUNTIME_DIRECTOR). Dann erklärt sie auch ein abweichendes Jahr (Sender nennt Produktions- oder
    Sendejahr) und die Laufzeit. Nicht, wenn ein anderer gleichnamiger Film ohne Regie-Widerspruch genau das Senderjahr trägt."""
    source=source or {};meta=meta or {}
    if meta.get('kind') not in ('movie','unknown'):return rows
    title=str(source.get('title') or meta.get('title') or '')
    try:duration=int(float(source.get('duration') or 0))
    except (TypeError,ValueError):return rows
    if duration<RUNTIME_EXPLAIN_MIN or RUNTIME_NOT_A_CUT.search(title) or RUNTIME_PART.search(title):return rows
    agreeing=[i for i,c in enumerate(rows) if c.get('director_agrees') is True]
    if len(agreeing)!=1:return rows
    i=agreeing[0];c=rows[i]
    try:ref=float(c.get('imdb_runtime_seconds') or 0);similarity=float(c.get('similarity') or 0)
    except (TypeError,ValueError):return rows
    if c.get('kind')!='movie' or c.get('provider')!='IMDb Offline' or similarity<.999 or (c.get('title_part') and not c.get('director_part')):return rows
    year=meta.get('year')
    differs=bool(c.get('year_mismatch') or (year and c.get('year') and str(year)!=str(c['year'])))
    if ref:
        if not RUNTIME_DIRECTOR[0]<=duration/ref<=RUNTIME_DIRECTOR[1]:return rows
    else:
        # 0.6.342 (BEFUND-06341 H2: „Der Wettbewerb“, Sender 2012, IMDb-Fernsehfilm 2011 ohne Laufzeit): ohne IMDb-Laufzeit
        # genügen Regie und exakter Titel nur für ein Jahr Abstand
        try:
            if abs(int(year)-int(c.get('year')))>1:return rows
        except (TypeError,ValueError):return rows
    if not differs and not c.get('runtime_mismatch'):return rows
    if differs and any(j!=i and o.get('kind')=='movie' and o.get('director_agrees') is not False and year and str(o.get('year'))==str(year)
                       for j,o in enumerate(rows)):return rows
    fixed=dict(c)
    if differs:fixed.update(year_mismatch=False,year_explained='regie')
    if c.get('runtime_mismatch'):fixed.update(runtime_mismatch=False,runtime_agrees=True,runtime_explained='regie')
    out=list(rows);out[i]=fixed
    return out

KEPT_SUGGESTIONS_MAX=10
def kept_suggestions(meta,result):
    """0.6.345 (BEFUND-06344: Kurzfilme mit TMDB-Vorschlag – nach einer Neu-Suche ohne Netz waren die Vorschläge weg, das
    Werk stand leer in „später erneut“): bleibt ein Werk offen, behalten die gespeicherten Vorschläge eines Netz-Anbieters,
    der in dieser Runde NICHT geantwortet hat (kein Schlüssel, Pause, Fehler, kein Netz), ihren Platz – markiert mit
    ``kept_from_earlier``. Hat der Anbieter geantwortet (auch ohne Treffer), gilt seine neue Antwort."""
    result=result or {}
    answered={str(x.get('provider')) for x in result.get('provider_checks') or [] if isinstance(x,dict) and x.get('status') in ('checked','negative_cache')}
    answered|={str(x.get('provider')) for x in result.get('candidates') or [] if isinstance(x,dict) and not x.get('unanswered_rival') and not x.get('kept_from_earlier')}
    have={(str(x.get('provider')),str(x.get('reference_id'))) for x in result.get('candidates') or [] if isinstance(x,dict)}
    out=[]
    for s in (meta or {}).get('suggestions') or []:
        if not isinstance(s,dict) or not s.get('reference_id'):continue
        provider=str(s.get('provider') or '')
        if not provider or provider in ('IMDb Offline','MediathekViewWeb') or provider in answered:continue
        if (provider,str(s.get('reference_id'))) in have:continue
        have.add((provider,str(s.get('reference_id'))))
        out.append(dict(s,kept_from_earlier=True))
        if len(out)>=KEPT_SUGGESTIONS_MAX:break
    return out

def unanswered_rivals(meta,chosen,result):
    """0.6.336 (BEFUND-06335 H1: PHOENIX-Doku „Alhambra“ → Spielfilm 1940, SRF „Dinner for One“ → Drama 2021, bei einer
    Suche ohne Netz): gespeicherte Film-Vorschläge einer früheren Runde, deren Anbieter in dieser Runde NICHT geantwortet
    hat (kein Schlüssel, Pause, Fehler, kein Netz) und die einen anderen Film meinen als ``chosen`` (Jahr weicht um mehr
    als 1 ab). Solange es sie gibt, entscheidet eine unvollständige Suche nicht – das Werk bleibt offen und behält die
    Vorschläge. Hat der Anbieter geantwortet, gilt seine neue Antwort und der alte Vorschlag verfällt."""
    if not chosen or chosen.get('kind')!='movie' or (meta or {}).get('kind') not in ('movie','unknown'):return []
    try:year=int(chosen.get('year') or 0)
    except (TypeError,ValueError):year=0
    if not year:return []
    answered={str(x.get('provider')) for x in result.get('provider_checks') or [] if isinstance(x,dict) and x.get('status') in ('checked','negative_cache')}
    answered|={str(x.get('provider')) for x in result.get('candidates') or [] if isinstance(x,dict)}
    # 0.6.337 (BEFUND-06336 H1: „Emily“ 2022 und „Widerstandskämpfer im Ruhestand“ IMDb 1983/TMDB 1985 unnötig
    # zurückgehalten): passt die Laufzeit des gewählten Films (auch als erklärte Fassung), ist ein Vorschlag im Abstand
    # von zwei Jahren derselbe Film, und ein stummer Anbieter, der den gewählten Film selbst schon vorgeschlagen hatte,
    # stellt keine Gegner. Ohne Laufzeitbeleg (Alhambra: Doku 43 min gegen Spielfilm 1940) bleibt es bei der strengen Regel.
    proven=bool(chosen.get('runtime_agrees') or chosen.get('runtime_explained')) and not chosen.get('runtime_mismatch')
    near=2 if proven else 1
    out=[];agreeing=set()
    for s in (meta or {}).get('suggestions') or []:
        if not isinstance(s,dict) or s.get('kind')!='movie' or not s.get('reference_id'):continue
        provider=str(s.get('provider') or '')
        if not provider or provider in ('IMDb Offline','MediathekViewWeb') or provider==chosen.get('provider') or provider in answered:continue
        try:other=int(s.get('year') or 0)
        except (TypeError,ValueError):other=0
        # 0.6.357 (BEFUND-06356 H2: „Unter einem Dach (3) · NEU“ – Reihenfilm mit Laufzeitbeleg blieb offen, weil drei
        # gespeicherte TMDB-Filme „Unter einem Dach“ als Rivalen galten, obwohl ihre Laufzeit dem Angebot widerspricht):
        # ein Vorschlag, dessen eigene Laufzeit widerspricht, ist kein Rivale eines Films MIT Laufzeitbeleg
        if proven and (s.get('runtime_mismatch') or 'Laufzeit widersprüchlich' in (s.get('plausibility_issues') or [])):continue
        if other and abs(other-year)>near:out.append(dict(s,unanswered_rival=True))
        elif other and proven:agreeing.add(provider)
    return [s for s in out if s.get('provider') not in agreeing]

def auto_choice(meta,rows):
    import matching
    return matching.choose(meta,rows)

def work_choice(meta,rows):
    import matching
    return matching.choose(meta,rows,work_only=True)

def propagate_series(c,old_show,m):
    # Transfer work metadata, never a sibling's episode number or episode plot.
    common={k:m[k] for k in ('title','year','provider','reference_id','poster','genres','genre_source','show_description','reference_runtime_seconds') if k in m}
    moved_to=set()
    for row in c.execute("SELECT * FROM works WHERE show_key=? AND state NOT IN ('manual','matched')",(old_show,)).fetchall():
        own=json.loads(row['meta'])
        # 0.6.205: a guest of the tile (apply_topic_tiles marks it tile_guest) keeps its own identity; the tile's own works and
        # works without identity follow as before
        if own.get('tile_guest') and (own.get('provider'),str(own.get('reference_id') or ''))!=(m.get('provider'),str(m.get('reference_id') or '')):continue
        # Every recognised episode propagates again; rewriting unchanged siblings made this quadratic per series.
        unchanged=all(own.get(k)==v for k,v in common.items())
        # 0.6.58 (Björns Diagnose 20.11. nachts: „BR retro“ 399-mal in 4,5 min neu eingeordnet, 165.000
        # gezählte Beiträge): an edition, contribution or extra already filed with its Sendung ('format') was
        # set back to 'identified' by every further recognition in the same series. It returned to the
        # episode queue and was filed again a few seconds later. Such a work keeps its filing; only the
        # shared series data follow.
        if row['state'] in ('identified','format') and unchanged:continue
        own.update(common)
        save_metadata(c,row['id'],own,'format' if row['state']=='format' else 'identified')
        if not own.get('tile_guest') and own.get('kind')=='series':moved_to.add(showkey(own))
    follow_host(c,old_show,moved_to)

GUEST_HOSTED="""SELECT 1 FROM works WHERE show_key=? AND (NOT json_valid(meta) OR COALESCE(json_extract(meta,'$.tile_guest'),0)=0)
    AND id!=? LIMIT 1"""

def follow_host(c,old_show,moved_to=()):
    """0.6.216 (BEFUND-06215, Brokenwood: 6 Gäste in einer eigenen Kachel „Brokenwood“ 2014, die Gastgeber unter „Brokenwood –
    Mord in Neuseeland“): bekommt die Gastgeber-Kennung einen neuen Titel/ein neues Jahr, wandert die Kachel (show_key) der
    Gastgeber mit – Gäste (tile_guest) blieben bisher in der alten, nun leeren Kachel zurück. Hat die alte Kachel keinen Gastgeber
    mehr, ziehen sie mit, wenn die Gastgeber gemeinsam in genau eine neue Kachel gingen (Gast bleibt Gast), sonst zurück zu ihrer
    eigenen Kennung."""
    if not old_show or c.execute(GUEST_HOSTED,(old_show,'')).fetchone():return 0
    guests=[r[0] for r in c.execute("SELECT id FROM works WHERE show_key=? AND json_valid(meta) AND json_extract(meta,'$.tile_guest')=1",(old_show,))]
    if not guests:return 0
    targets={t for t in moved_to if t and t!=old_show}
    if len(targets)==1:
        target=targets.pop()
        return sum(c.execute('UPDATE works SET show_key=? WHERE id=?',(target,w)).rowcount for w in guests)
    return release_guests(c,guests)

def release_guests(c,wids):
    """Gäste einer Kachel ohne Gastgeber: zurück in die Kachel ihrer eigenen Kennung (Titel/Jahr), Gast-Markierung weg. Die
    Kachel-Läufe (topic_tile_moves, identity_tile_moves) setzen sie danach wieder richtig zu."""
    done=0
    for wid in wids:
        row=c.execute('SELECT meta,show_key FROM works WHERE id=?',(wid,)).fetchone()
        if not row:continue
        try:m=json.loads(row[0] or '{}')
        except ValueError:continue
        m.pop('tile_guest',None)
        own=showkey(dict(m,kind='series')) if m.get('title') else row[1]
        done+=c.execute('UPDATE works SET show_key=?,meta=? WHERE id=?',(own or row[1],json.dumps(m),wid)).rowcount
    return done

def rehome_orphans(c,wids):
    """0.6.232 (BEFUND-06231 Z1, „Vanished – Vertraust du ihm“: die Gastgeber wechselten durch die Erkennung die Kachel, ohne dass
    der Gast mitzog; der Lauf löste ihn als verwaist und ended_db_tile_moves setzte ihn gleich wieder zu – Pendeln): ein verwaister
    Gast zieht direkt (als Gast) in die Kachel seiner Gastgeber, wenn es genau eine andere Kachel mit Nicht-Gästen gleichen Titels und
    gleichen führenden Themas gibt und die Sender passen (channel_fits). Sonst bleibt er für release_guests. → (umgezogen, Rest)."""
    by_show={}
    for wid in wids:
        row=c.execute('SELECT show_key,title,topic FROM works WHERE id=?',(wid,)).fetchone()
        if row:by_show.setdefault(row[0],[]).append((wid,row[1],row[2]))
    moved=0;rest=[]
    for old,items in by_show.items():
        titles=sorted({t for _,t,_ in items if t})
        topics={topic_key(tp) for _,_,tp in items}
        target=None
        if titles and len(topics)==1:
            cands={show for show,topic in c.execute("""SELECT show_key,topic FROM works WHERE kind='series' AND show_key!=?
                    AND COALESCE(show_key,'')!='' AND (NOT json_valid(meta) OR COALESCE(json_extract(meta,'$.tile_guest'),0)=0)
                    AND title IN (%s)"""%','.join('?'*len(titles)),(old,*titles)) if topic_key(topic) in topics}
            if len(cands)==1:
                target=cands.pop()
                channels=_tile_channels(c,{old,target})
                if not channel_fits(channels.get(old),channels.get(target)):target=None
        if not target:
            rest+=[w for w,_,_ in items];continue
        for wid,_,_ in items:moved+=c.execute('UPDATE works SET show_key=? WHERE id=?',(target,wid)).rowcount
    return moved,rest

def orphan_guests(c):
    """0.6.216: Gäste in Kacheln ohne einen einzigen Gastgeber (Brokenwood seit 0.6.207). [work id]."""
    out=[]
    shows=[r[0] for r in c.execute("SELECT DISTINCT show_key FROM works WHERE kind='series' AND COALESCE(show_key,'')!='' AND json_valid(meta) "
                                   "AND json_extract(meta,'$.tile_guest')=1")]
    for show in shows:
        if c.execute(GUEST_HOSTED,(show,'')).fetchone():continue
        out+=[r[0] for r in c.execute("SELECT id FROM works WHERE show_key=? AND json_valid(meta) AND json_extract(meta,'$.tile_guest')=1",(show,))]
    return out

def focus_series(c,show_key,limit=24,cooldown=1800):
    """Boost a *bounded* number of sibling episodes after verified show recognition.

    It does not reset next_try, override user-prioritised work, or force an
    unbounded recheck of an entire long-running show.
    """
    if not show_key:return False
    now=time.time()
    old=c.execute('SELECT until FROM series_focus WHERE show_key=?',(show_key,)).fetchone()
    if old and old[0]>now:return False
    eligible=c.execute("""SELECT 1 FROM works w WHERE w.show_key=?
        AND w.kind='series' AND w.state IN ('pending','retry','identified')
        AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)
        LIMIT 1""",(show_key,)).fetchone()
    if not eligible:return False
    c.execute('INSERT OR REPLACE INTO series_focus VALUES(?,?,?,?)',
              (show_key,now+cooldown,int(limit),now))
    return True

def focus_take(c,show_key):
    if not show_key:return
    c.execute('UPDATE series_focus SET remaining=MAX(0,remaining-1) WHERE show_key=?',(show_key,))

def prioritize(c,ids=None,show=''):
    count=0
    if show:ids=[r[0] for r in c.execute('SELECT id FROM works WHERE show_key=?',(show,))]
    for wid in (ids or [])[:1000]:
        row=c.execute('SELECT state FROM works WHERE id=?',(wid,)).fetchone()
        if not row or row[0] in ('manual','matched'):continue
        # An explicit request must never be reclassified by the automatic
        # format scanner while a user is waiting for this particular work.
        m=json.loads(c.execute('SELECT meta FROM works WHERE id=?',(wid,)).fetchone()[0])
        # 0.6.49: a sweep decision (Sendungsbeitrag, Einzelsendung) is undone; set-aside suggestions return.
        restored=restore_unknown(m)
        if restored:
            title,kind,m=restored
            c.execute("UPDATE works SET title=?,kind=?,show_key='',state='pending' WHERE id=?",(title,kind,wid))
            c.execute('DELETE FROM episode_queue WHERE work_id=?',(wid,))
        if not m.get('scan_requested') or restored:
            m['scan_requested']=True
            c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
        c.execute("UPDATE works SET state=CASE WHEN state='identified' THEN state ELSE 'pending' END,next_try=0 WHERE id=?",(wid,))
        c.execute('INSERT OR IGNORE INTO metadata_priority VALUES(?,?)',(wid,time.time()))
        c.execute("UPDATE episode_queue SET next_try=0 WHERE work_id=?",(wid,))
        count+=1
    return count

# Recurring broadcast formats (news, regional and service magazines). Their single contributions are
# not in any film database; they are grouped under their format and not queried (diagnosis 0.4.7).
FORMAT_WORDS=re.compile(r'(?i)\b(?:nachrichten|tagesschau|tagesthemen|aktuell|journal|heute|wetter|sportschau|sportstudio|magazin|lokalzeit|abendschau|landesschau|hessenschau|regional|drehscheibe|morgenmagazin|mittagsmagazin|pressekonferenz|gottesdienst|podcast|kompakt|update|live)\b')
FORMAT_GENERIC={'film','filme','spielfilm','serien','serie','fernsehfilm','mediathek','zdf','ard','3sat','arte','kika','kino','dokumentation','dokumentationen','doku','dokus','reportage','sonstiges','sonstige','unterhaltung','filme im ersten'}
TRAILER=re.compile(r'(?i)^\s*(?:trailer|teaser|vorschau)\b')
# 0.6.39 (Björn, 19.11.2026, diagnosis sample): dated editions of magazines were queried as films at
# IMDb, TMDB, TVDB and Wikidata and ended "ohne Treffer" – "28 minutes - … (13/11/2026)", "ttt vom
# 2. Februar 2025", "Studio 2 vom 16.11.2026", "Hier und heute | 12.08.2025", "Invitation au voyage -
# 04/11/2026". A full calendar date in the title marks one edition of a recurring Sendung; a film or a
# drama episode is not titled with its broadcast date.
# 0.6.44 (Diagnose 20.11.2026 abends): Austrian month names ("erLesen – Sendung vom 26. Jänner 2025") and a
# weekday after "vom" ("logo! vom Montag, 16. Februar 2026") were not read as a date.
MONTHS='januar|jänner|februar|feber|märz|maerz|april|mai|juni|juli|august|september|oktober|november|dezember'
WEEKDAY=r'(?:(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag),?\s+)?'
DATED=re.compile(r'(?i)(?<![\w/.])(?:[0-3]?\d[./][01]?\d[./](?:19|20)\d{2}|vom\s+'+WEEKDAY+r'[0-3]?\d\.\s*(?:'+MONTHS+r')\s+(?:19|20)\d{2})(?![\w/]|\.\d)')
# "hallo hessen – Teil 1 vom 15.04.2026": the part number belongs to the dated edition, it is no episode number.
EDITION_PART=re.compile(r'(?i)\b(?:teil|part)\s*\d{1,2}\s+(?=vom\s)')

def foreign_version(source):
    """True for an ARTE language version other than German (ARTE.FR, ARTE.ES, ARTE.IT, ARTE.PL, ARTE.EN)."""
    import languages
    if source.get('_foreign_only') is False:return False
    return languages.CHANNEL_LANGUAGE.get(str(source.get('channel') or '').strip().upper(),'de')!='de'

# 0.6.41 (Björn, 19.11.2026: Episodensuche 2,4 % zugeordnet, 66 % ohne Treffer, 32 % unsicher). The 6,104
# series identified in the diagnosis window were 82 % editions of news and regional magazines ("SWR Aktuell
# Rheinland-Pfalz" 1,795, "buten un binnen | regionalmagazin" 1,211, "MDR Sachsenspiegel" 901, "DER TAG in
# Berlin & Brandenburg" 746, …); 91 % of the runtime suspicions were 1–6 minute clips of 28-minute
# Sendungen. Neither has an episode of its own in any database. They are filed as edition or contribution
# of their (already identified) Sendung once the IMDb probe found nothing, never as a matched episode.
FORMAT_SERIES=re.compile(r'(?i)magazin|nachrichten|\b(?:vor ort|der tag|infos?|spezial|extra|report|reportage)\b')
# 0.6.75: also the ZDF year count "(S2026/E38)" (Forum am Freitag); a numbered offer is never a contribution.
EDITION_NUMBERING=re.compile(r'(?i)\b(?:folge|episode|teil|part)\s*\d+|\(\s*\d{1,3}\s*(?:/\s*\d{1,3}\s*)?\)|\bS\d{1,4}\s*[/._-]?\s*E\d{1,4}\b')

def format_series(name):
    """True for the title of a recurring news, regional or service programme (not a scripted series)."""
    k=key(cleaned(name))
    if not k or k in FORMAT_GENERIC:return False
    return k in NEWS_TOPICS or bool(FORMAT_WORDS.search(k) or FORMAT_SERIES.search(k))

def sendung_with_editions(c,show_key,minimum=3):
    """True once a series has several works filed as editions of a Sendung (cheap, uses work_show)."""
    if not show_key:return False
    return len(c.execute("SELECT 1 FROM works WHERE show_key=? AND state='format' LIMIT ?",(show_key,minimum)).fetchall())>=minimum

def broadcast_day(title,source):
    """True if the date named in the title is the offer's broadcast date (within three days)."""
    import imdb_archive
    date=imdb_archive.title_date(title)
    try:stamp=int(source.get('timestamp') or 0)
    except (TypeError,ValueError):return False
    if not date or stamp<=0:return False
    try:named=time.mktime((date[1],date[2],date[3],12,0,0,0,0,-1))
    except (OverflowError,ValueError):return False
    return abs(named-stamp)<=3*86400

# 0.6.68 (Mac-Gegenprüfung 0.6.65, 21.11.2026): regional magazines name the day without the year
# ("buten un binnen vom 23. Oktober", "… vom 23.10."). Only with the offer's own broadcast day (±3 days).
DATED_DAY=re.compile(r'(?i)(?<![\w/.])vom\s+'+WEEKDAY+r'(?:([0-3]?\d)\.\s*('+MONTHS+r')|([0-3]?\d)\.([01]?\d)\.)(?!\s*(?:19|20)?\d{2}\b)(?![\w/])')
# Talk shows named by their guest ("THADEUSZ lang & breit - Gast: Dr. Emily Haber", "… – Zu Gast: …",
# "THADEUSZ lang & breit: Britische Autorin Jacinta Nandi ist zu Gast"): 39 of 39 unresolved samples.
GUEST=re.compile(r'(?i)^(.+?)\s*[-–—:|]\s*(?:(?:zu\s+)?gast\s*:\s*\S|.{3,160}\bist\s+zu\s+gast\s*$)')

def broadcast_day_short(title,source):
    """True if a day named without year ("vom 23. Oktober", "vom 23.10.") is the offer's broadcast day (±3 days)."""
    m=DATED_DAY.search(str(title or ''))
    try:stamp=int(source.get('timestamp') or 0)
    except (TypeError,ValueError):return False
    if not m or stamp<=0:return False
    import imdb_archive
    day=int(m.group(1) or m.group(3));month=imdb_archive.MONTH_NUMBERS.get((m.group(2) or '').lower()) or int(m.group(4) or 0)
    if not 1<=month<=12 or not 1<=day<=31:return False
    year=time.localtime(stamp).tm_year
    for y in (year-1,year,year+1):                     # "vom 31. Dezember" shown on 2 January
        try:named=time.mktime((y,month,day,12,0,0,0,0,-1))
        except (OverflowError,ValueError):continue
        if abs(named-stamp)<=3*86400:return True
    return False

def guest_edition(title,series,topic):
    """True for "<Sendung> - (Zu) Gast: …" / "<Sendung>: … ist zu Gast" of exactly this Sendung."""
    m=GUEST.match(str(title or ''))
    return bool(m) and key(cleaned(m.group(1))) in {key(cleaned(series)),key(cleaned(topic))}-{''}

def recurring_edition(meta,source,sendung=False,clip_limit=600):
    """'edition', 'segment' or None for an identified series work without an episode of its own.

    edition: the offer names a calendar date ("Sachsenspiegel vom 19.11.2026"; a drama episode is not
    titled with its broadcast date, see DATED) or only repeats the name of a news/magazine Sendung.
    segment: a clip shorter than 10 minutes of a news/magazine Sendung ("buten un binnen": 2-4 minute
    contributions next to the 28-minute edition). Numbered offers (S01E02, Folge 3, (2/6)) never qualify;
    neither does a work the user asked to check, a verified episode or a trailer. sendung=True: the
    series is known to publish dated editions ("MDR Sachsenspiegel" has no format word in its name).
    clip_limit (0.6.75): longer bound for a contribution when IMDb lists the Sendung only as dated editions
    (Kaffee oder Tee?: 8–17-minute recipe clips next to the two-hour edition).
    """
    if not source or meta.get('kind')!='series' or meta.get('scan_requested') or meta.get('episode_verified'):return None
    if isinstance(meta.get('episode'),int) and not isinstance(meta.get('episode'),bool) and meta['episode']>0:return None
    title=cleaned(source.get('title'))
    if not title or TRAILER.search(title):return None
    if DATED.search(title) or DATED_DAY.search(title):title=EDITION_PART.sub('',title)
    if EDITION_NUMBERING.search(title) or EP.search(title):return None
    series=meta.get('title') or '';topic=source.get('topic') or ''
    recurring=sendung or format_series(series) or format_series(topic)
    if not DATED.search(title) and DATED_DAY.search(title) and broadcast_day_short(title,source):
        # 0.6.68: day without year – the Sendung's name must lead the title, or the Sendung is a known format
        named=any(key(title).startswith(k) for k in {key(cleaned(series)),key(cleaned(topic))}-{''})
        if recurring or named:return 'edition'
    if guest_edition(title,series,topic):return 'edition'
    if DATED.search(title):
        # A scripted episode may carry a historic date ("Die Nacht vom 9. November 1989"); outside a known
        # news/magazine Sendung the date must be the offer's own broadcast day (±3 days).
        return 'edition' if recurring or broadcast_day(title,source) else None
    if not recurring:return None
    if key(title) in {key(cleaned(series)),key(cleaned(topic))}:return 'edition'
    duration=int(source.get('duration') or 0)
    if 0<duration<clip_limit:return 'segment'
    return None

def dated_rule(role,source,clip_limit):
    """0.6.76: 'imdb_dated_v0677' if only the longer bound of a dated IMDb Sendung made the offer a contribution."""
    try:duration=int(source.get('duration') or 0)
    except (TypeError,ValueError):duration=0
    return 'imdb_dated_v0677' if role=='segment' and clip_limit and duration>=600 else None

DATED_SEGMENT_RULES=('imdb_dated_v0676','imdb_dated_v0677')
def dated_segments(c,after='',limit=500):
    """0.6.78: contributions filed by the longer bound of 0.6.75/0.6.76/0.6.77 for a re-check: rows
    (work, best active offer payload). 0.6.75 set no format_rule; its contributions are the IMDb-identified ones
    of at least 10 minutes (the ordinary bound is 600 s). Read only."""
    return c.execute("""SELECT w.*,(SELECT o.payload FROM offers o WHERE o.work_id=w.id AND o.active=1
            ORDER BY o.rank DESC LIMIT 1) payload FROM works w
        WHERE w.id>? AND w.state='format' AND w.kind='series' AND json_extract(w.meta,'$.format_grouping')='segment'
          AND (json_extract(w.meta,'$.format_rule') IN (?,?)
               OR (json_extract(w.meta,'$.format_rule') IS NULL AND json_extract(w.meta,'$.provider')='IMDb Offline'
                   AND json_extract(w.meta,'$.reference_id') LIKE 'tt%'))
        ORDER BY w.id LIMIT ?""",(after,*DATED_SEGMENT_RULES,limit)).fetchall()

def has_episode(m):
    """0.6.79: a work with a concrete or confirmed episode (season/episode number, provider episode id)."""
    e=m.get('episode')
    return bool(m.get('episode_verified') or m.get('episode_reference_id')
                or (isinstance(e,int) and not isinstance(e,bool) and e>0))

def clip_episodes(c,after='',limit=500):
    """0.6.79: works filed by the clip rule of 0.6.77 that carry an episode number (Mac-Prüfung 0.6.78: Moin Piet 11,
    Doc Fischer 6, automatically confirmed via TMDB). Read only."""
    return c.execute("""SELECT * FROM works WHERE id>? AND state='format' AND json_extract(meta,'$.format_rule')='clip_show_v0677'
        AND CAST(COALESCE(json_extract(meta,'$.episode'),0) AS INTEGER)>0 ORDER BY id LIMIT ?""",(after,limit)).fetchall()

def undo_segment(c,row,reason,mark='v0678'):
    """0.6.78: take back an automatic contribution filing; the work is an identified series work again and
    the episode queue (trigger) checks it with the current rules. User decisions are never touched."""
    if row['state']!='format':return False
    try:m=json.loads(row['meta'] or '{}')
    except (TypeError,ValueError):return False
    if m.get('scan_requested') or m.get('episode_verified') or m.get('format_grouping')!='segment':return False
    for k in ('format_grouping','format_rule'):m.pop(k,None)
    m.update(state='identified',reason=reason,format_undone=mark)
    return c.execute("UPDATE works SET meta=?,state='identified',next_try=0 WHERE id=? AND state='format'",
                     (json.dumps(m),row['id'])).rowcount>0

def relabel_segment(c,row,rule):
    try:m=json.loads(row['meta'] or '{}')
    except (TypeError,ValueError):return False
    if m.get('format_rule')==rule:return False
    m['format_rule']=rule
    return c.execute("UPDATE works SET meta=? WHERE id=? AND state='format'",(json.dumps(m),row['id'])).rowcount>0

def mark_recurring_edition(c,row,meta,source,role,rule=None):
    """File an identified series work as edition/contribution of its Sendung (state 'format').

    The series identity (title, year, provider, reference) stays; the work leaves the episode queue
    through its trigger. Only provisional 'identified' works change, never a user decision.
    """
    m={k:v for k,v in meta.items() if k not in ('suggestions','metadata_warnings')}
    series=m.get('title') or cleaned(source.get('topic'))
    edition=cleaned(source.get('title'))
    if key(edition)==key(series) and source.get('timestamp'):
        try:edition+=' · '+time.strftime('%d.%m.%Y',time.localtime(int(source['timestamp'])))
        except (TypeError,ValueError,OverflowError,OSError):pass
    m.update(state='format',format_grouping='edition' if role=='edition' else 'segment',
             episode_title=edition or m.get('episode_title'),episode_verified=False,
             episode_reference_id=None,video_role_needs_review=False,
             reason=('Ausgabe der Sendung „%s“; Sendungsausgaben haben keine eigene Episodenkennung.' if role=='edition'
                     else 'Beitrag der Sendung „%s“; keine eigene Folge.')%series)
    # 0.6.76: which rule filed it, so a diagnosis can tell the new bound from earlier filing (Mac-Prüfung K5)
    if rule:m['format_rule']=rule
    else:m.pop('format_rule',None)
    return c.execute("UPDATE works SET meta=?,state='format',next_try=0 WHERE id=? AND state='identified'",
                     (json.dumps(m),row['id'])).rowcount>0

def refile_reset_edition(c,row,meta):
    """0.6.58: 'edition'/'segment' for an identified work that still carries its earlier filing, else None.

    Up to 0.6.55 every further recognition in a series set the editions and contributions already filed with
    their Sendung back to 'identified' (propagate_series). Their metadata kept the filing (state 'format',
    format_grouping); the episode queue files them again at once instead of checking IMDb and the sender.
    A user's rescan (scan_requested) or a confirmed episode is never undone.
    """
    role=meta.get('format_grouping')
    if role not in ('edition','segment') or meta.get('state')!='format':return None
    # 0.6.68: a filed contribution later flagged as a short clip (18 BR24 works in the Mac check) is still
    # the contribution it was filed as; mark_recurring_edition clears the flag.
    if meta.get('scan_requested') or meta.get('episode_verified'):return None
    if row['state']!='identified':return None
    if meta.get('video_role_needs_review'):
        meta=dict(meta,video_role_needs_review=False)
        done=c.execute("UPDATE works SET state='format',next_try=0,meta=? WHERE id=? AND state='identified'",
                       (json.dumps(meta),row['id'])).rowcount
        return role if done else None
    done=c.execute("UPDATE works SET state='format',next_try=0 WHERE id=? AND state='identified'",(row['id'],)).rowcount
    return role if done else None

def reset_editions(c,limit=5000):
    """0.6.65: ids of identified works that still carry their earlier filing (see refile_reset_edition).

    Read only. Reset editions are often old news editions whose offers have expired; the episode queue never
    takes a work without an active offer, so they waited there for ever (Mac-Gegenprüfung 0.6.58: 777 stayed).
    """
    return [r[0] for r in c.execute("""SELECT w.id FROM works w
        WHERE w.kind='series' AND w.state='identified' AND json_extract(w.meta,'$.state')='format'
          AND json_extract(w.meta,'$.format_grouping') IN ('edition','segment')
          AND COALESCE(json_extract(w.meta,'$.scan_requested'),0)=0 LIMIT ?""",(limit,))]

def editions_waiting(c,limit=5000,after='',refs=()):
    """0.6.68: queued works checked before the new edition rules (DATED_DAY, GUEST) that they now cover.

    Read only; returns (ids, last id). They waited 7–31 days as "ohne Treffer" (Mac check: THADEUSZ, buten un
    binnen); the episode queue files them on its next turn once they are due again."""
    rows=c.execute("""SELECT q.work_id,w.meta,(SELECT o.payload FROM offers o WHERE o.work_id=q.work_id AND o.active=1
            ORDER BY o.rank DESC LIMIT 1) payload
        FROM episode_queue q JOIN works w ON w.id=q.work_id
        WHERE q.work_id>? AND q.last_outcome IN ('unresolved','episodes_mismatch','sendung_only') ORDER BY q.work_id LIMIT ?""",(after,limit)).fetchall()
    out=[]
    for row in rows:
        if not row[2]:continue
        try:meta=json.loads(row[1] or '{}');source=json.loads(row[2])
        except (TypeError,ValueError):continue
        title=str(source.get('title') or '')
        # 0.6.70: daily soaps with an absolute number („Folge 4556“) of an IMDb-identified series
        import imdb_archive
        if str(meta.get('reference_id') or '').startswith('tt') and imdb_archive.ABSOLUTE_NUMBER.search(title):
            out.append(row[0]);continue
        # 0.6.75: series whose IMDb listing the new rules cover (dated Sendung, running-numbered titles)
        if refs and str(meta.get('reference_id') or '') in refs:
            out.append(row[0]);continue
        if not (DATED_DAY.search(title) or GUEST.match(title)):continue
        if recurring_edition(meta,source)=='edition':out.append(row[0])
    return out,(rows[-1][0] if rows else None)

# 0.6.83 (Mac-Abfrage Runde 4, 21.11.2026): „Hallo Niedersachsen“ 4.442 Beiträge von 1–4 Minuten waren „ohne
# Treffer“: no format word in the name, no IMDb episode list, no runtime to compare. Kids' short series (5–7-minute
# cartoons) look the same by length, so kids channels and genres never qualify, and the rule applies only after
# IMDb listed no episode for the series.
KIDS_CHANNELS={'kika','kika.de','zdf-tivi','zdftivi','toggo','super rtl'}
KIDS_GENRES=('kinder','kids','children','family','familie','animation','zeichentrick')
FICTION_TOPIC=re.compile(r'(?i)serie|fiktion|fiction|kurz und witzig|kinder|kids|zeichentrick|animation|comedy|sketch')
def clip_sendung_show(c,show_key,exclude_work='',limit=128):
    """0.6.83: True if a Sendung publishes almost only short clips: at least 20 active offers, at least 90 % shorter
    than 10 minutes, median below 5 minutes (bounded, indexed sample; read only).

    0.6.85 (Mac-Prüfung 0.6.84): a series of short episodes looks the same by length – JoNaLu-Minis (pre-school
    cartoon, channel „ZDF“, no genre), ARTE „Alte Schachteln aus Belgien“/„Bilder allein zuhaus“ (rubric „Kurz und
    witzig“), „Erklär’s mir“ (Planet Schule). A contribution belongs to a Sendung that also broadcasts whole
    editions (Hallo Niedersachsen): at least one active offer of 20 minutes or more is required."""
    if not show_key:return False
    if not c.execute("""SELECT 1 FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1
        WHERE w.show_key=? AND CAST(json_extract(o.payload,'$.duration') AS INTEGER)>=1200 LIMIT 1""",(show_key,)).fetchone():return False
    rows=c.execute("""SELECT CAST(json_extract(o.payload,'$.duration') AS INTEGER) d
        FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1
        WHERE w.show_key=? AND w.id!=? LIMIT ?""",(show_key,exclude_work,min(max(20,int(limit)),256))).fetchall()
    values=sorted(float(r[0]) for r in rows if r[0] and r[0]>0)
    if len(values)<20:return False
    short=sum(1 for v in values if v<600)
    return short*10>=len(values)*9 and values[len(values)//2]<300

def clip_sendung_offer(meta,source):
    """0.6.83: the offer itself may be a contribution of a clip Sendung (short, no number, no kids programme)."""
    if not source or meta.get('kind')!='series' or meta.get('scan_requested') or has_episode(meta):return False
    if str(source.get('channel') or '').strip().lower() in KIDS_CHANNELS:return False
    # 0.6.85: fiction and kids rubrics, portals and sections name no news/magazine Sendung
    topic=str(source.get('topic') or '')
    if not template_topic(topic) or FICTION_TOPIC.search(topic):return False
    genres=' '.join(str(g) for g in (meta.get('genres') or [])).lower()
    if any(w in genres for w in KIDS_GENRES):return False
    title=cleaned(source.get('title'))
    if not title or TRAILER.search(title) or EDITION_NUMBERING.search(title) or EP.search(title):return False
    try:duration=int(source.get('duration') or 0)
    except (TypeError,ValueError):return False
    return 0<duration<600

def clip_sendung_filed(c,after='',limit=200):
    """0.6.85: show keys of works filed by clip_sendung_v0683, in id order (read only); (keys, last id or None)."""
    rows=c.execute("""SELECT id,show_key FROM works WHERE id>? AND state='format'
        AND json_extract(meta,'$.format_rule')='clip_sendung_v0683' ORDER BY id LIMIT ?""",(after,limit)).fetchall()
    return sorted({r[1] for r in rows if r[1]}),(rows[-1][0] if rows else None)

def undo_clip_sendung(c,show_key):
    """0.6.85: take back all clip_sendung_v0683 filings of a Sendung the rule no longer covers (one transaction, so
    no sibling is filed again by the „Sendung with editions“ rule meanwhile). Returns the number taken back."""
    if clip_sendung_show(c,show_key):
        rows=c.execute("""SELECT w.*,(SELECT o.payload FROM offers o WHERE o.work_id=w.id AND o.active=1 ORDER BY o.rank DESC LIMIT 1) payload
            FROM works w WHERE w.show_key=? AND w.state='format' AND json_extract(w.meta,'$.format_rule')='clip_sendung_v0683'""",(show_key,)).fetchall()
        rows=[r for r in rows if not (r['payload'] and clip_sendung_offer(dict(json.loads(r['meta'] or '{}'),state=None),json.loads(r['payload'])))]
    else:
        rows=c.execute("""SELECT * FROM works WHERE show_key=? AND state='format'
            AND json_extract(meta,'$.format_rule')='clip_sendung_v0683'""",(show_key,)).fetchall()
    return sum(1 for r in rows if undo_segment(c,r,'Kurzserie oder Kinderprogramm; Beitrags-Einordnung zurückgenommen (0.6.85)','v0685'))

def parked_refilable(c,limit=2000,after=''):
    """0.6.83: queue entries parked as „ohne Treffer“ (up to 30 days) that the current rules file as edition or
    contribution. Read only; returns (ids, last id or None).

    Mac-Abfrage Runde 4: 99.533 entries "unresolved", only 72 of them due – most were checked by an older version
    (logo! „vom Donnerstag, 4. Juni 2026“ is an edition today). The episode queue decides again with today's rules."""
    rows=c.execute("""SELECT q.work_id,w.meta,w.show_key,(SELECT o.payload FROM offers o WHERE o.work_id=q.work_id
            AND o.active=1 ORDER BY o.rank DESC LIMIT 1) payload
        FROM episode_queue q JOIN works w ON w.id=q.work_id
        WHERE q.work_id>? AND q.last_outcome IN ('unresolved','no_imdb_episodes','episodes_mismatch','sendung_only') AND q.next_try>?
          AND w.state='identified' ORDER BY q.work_id LIMIT ?""",(after,time.time(),limit)).fetchall()
    out=[];sendung={};clips={}
    for wid,raw,show,payload in rows:
        if not payload:continue
        try:meta=json.loads(raw or '{}');source=json.loads(payload)
        except (TypeError,ValueError):continue
        if show not in sendung:sendung[show]=sendung_with_editions(c,show)
        if recurring_edition(meta,source,sendung[show]):out.append(wid);continue
        if clip_sendung_offer(meta,source):
            if show not in clips:clips[show]=clip_sendung_show(c,show)
            if clips[show]:out.append(wid)
    return out,(rows[-1][0] if rows else None)

def unresolved_imdb_series(c):
    """0.6.75: IMDb series IDs of queue entries without a result (read only, one pass over the queue)."""
    return [r[0] for r in c.execute("""SELECT DISTINCT json_extract(w.meta,'$.reference_id') FROM episode_queue q
        JOIN works w ON w.id=q.work_id WHERE q.last_outcome IN ('unresolved','episodes_mismatch')
        AND json_extract(w.meta,'$.provider')='IMDb Offline' AND json_extract(w.meta,'$.reference_id') LIKE 'tt%'""")]

def reset_identity(c,row,source,reason):
    """0.6.77: forget a provisional automatic series identity; the work is recognised again from the sender data.

    Only 'identified' works without a confirmed episode change; user decisions and matches stay."""
    if row['state']!='identified':return False
    m=json.loads(row['meta'] or '{}')
    if m.get('episode_verified') or m.get('scan_requested'):return False
    fresh=seed(source);fresh['reason']=reason
    return c.execute("UPDATE works SET title=?,kind=?,show_key=?,meta=?,state='pending',next_try=0 WHERE id=? AND state='identified'",
                     (fresh['title'],fresh['kind'],showkey(fresh),json.dumps(fresh),row['id'])).rowcount>0

def requeue_from_source(c,row,source,reason):
    """0.6.118: undo of an automatic reset – the work is recognised again from the sender data, with a fresh attempt
    count (also when a format rule filed it meanwhile). User decisions and matches are never touched."""
    if row['state'] not in ('pending','retry','review','format'):return False
    fresh=seed(source);fresh['reason']=reason
    return c.execute("""UPDATE works SET title=?,kind=?,show_key=?,meta=?,state='pending',attempts=0,next_try=0
        WHERE id=? AND state IN ('pending','retry','review','format')""",
                     (fresh['title'],fresh['kind'],showkey(fresh),json.dumps(fresh),row['id'])).rowcount>0

def reseed_non_films(c,after='',limit=500):
    """0.6.123, once: open works taken for films although they are dated editions, numbered parts or short videos
    (film_shaped) get their sender seed again – the Sendung rules then file them. Returns (changed, samples, last id)."""
    rows=c.execute("""SELECT * FROM works WHERE id>? AND kind='movie' AND state IN ('pending','retry','review') ORDER BY id LIMIT ?""",
                   (after,limit)).fetchall()
    changed=0;samples=[]
    for row in rows:
        try:m=json.loads(row['meta'] or '{}')
        except (TypeError,ValueError):continue
        if m.get('scan_requested'):continue
        source=film_source(c,row['id'])   # 0.6.128: running time of the longest offer
        # 0.6.125 (Mac-Prüfung 0.6.123): only works that film_shaped itself rejects – 0.6.123 took every work whose
        # sender seed is not „movie“, also films the recognition had made films (Löwenzahn, Bullerbü, „It Follows“).
        if not source or film_shaped(source,str(source.get('title') or ''),str(source.get('topic') or ''),str(source.get('description') or '')):continue
        if requeue_from_source(c,row,source,NON_FILM_REASON):
            changed+=1
            if len(samples)<20:samples.append(str(source.get('title') or '')[:80])
    return changed,samples,(rows[-1]['id'] if rows else None)
NON_FILM_REASON='Kein Film (Ausgabe, nummerierter Teil oder Kurzbeitrag); neu einordnen (0.6.123)'

CLIP_FILM_REASON='Kurzer Ausschnitt unter 10 min, kein vollständiger Film; neu einordnen (0.6.218)'

def reseed_clip_films(c,after='',limit=500):
    """0.6.218, once (BEFUND-06217, ZDF „Jurassic Park“ 168 s als Film identified): automatisch erkannte Film-Werke (nicht
    bestätigt, nicht vom Nutzer), deren längstes Angebot unter matching.CLIP_MAX_SECONDS läuft und deren Quelle keinen kurzen
    Film nennt, werden aus den Senderdaten neu erkannt. Returns (changed, samples, last id)."""
    import matching
    rows=c.execute("""SELECT * FROM works WHERE id>? AND kind='movie' AND state IN ('identified','pending','retry','review') ORDER BY id LIMIT ?""",
                   (after,limit)).fetchall()
    changed=0;samples=[]
    for row in rows:
        try:m=json.loads(row['meta'] or '{}')
        except (TypeError,ValueError):continue
        if m.get('scan_requested') or not m.get('reference_id'):continue
        source=film_source(c,row['id'])
        if not source:continue
        try:duration=int(source.get('duration') or 0)
        except (TypeError,ValueError):continue
        if not matching.clip_as_film(dict(m,kind='movie',source_duration_seconds=duration)):continue
        if SHORT_FILM.search(' '.join(str(source.get(k) or '') for k in ('title','topic','description'))[:600]):continue
        fresh=seed(source);fresh['reason']=CLIP_FILM_REASON
        if c.execute("""UPDATE works SET title=?,kind=?,show_key=?,meta=?,state='pending',attempts=0,next_try=0
                WHERE id=? AND state IN ('identified','pending','retry','review')""",
                (fresh['title'],fresh['kind'],showkey(fresh),json.dumps(fresh),row['id'])).rowcount:
            changed+=1
            if len(samples)<20:samples.append('%s (%d s)'%(str(source.get('title') or '')[:80],duration))
    return changed,samples,(rows[-1]['id'] if rows else None)

SHORT_NAME_REASON='Sendername ist nur ein Kurzname der IMDb-Reihe und die Laufzeit passt nicht; neu einordnen (0.6.246)'

def short_name_conflict(known,source):
    """0.6.248: dieselbe Prüfung wie imdb_archive.candidates/reseed_short_name_series für übernommene Identitäten (Vorlage):
    IMDb-Kennung, deren Titel nur Name + Nummer ist („Deutschland“ → „Deutschland 83“), und das Angebot passt nicht zur
    Folgenlaufzeit. Ohne IMDb-Archiv False (nichts verwerfen, was sich nicht belegen lässt)."""
    if known.get('provider')!='IMDb Offline' or not str(known.get('reference_id') or '').startswith('tt'):return False
    import imdb_archive
    archive=imdb_archive.ACTIVE
    if not (getattr(archive,'updated',0) and hasattr(archive,'_lookup')):return False
    ref=str(known['reference_id'])
    try:basics=archive._lookup('SELECT * FROM title_basics WHERE tconst=?',(ref,),('basics',ref))
    except Exception:return False
    if not basics:return False
    name=str(known.get('title') or source.get('topic') or source.get('title') or '')
    try:return bool(imdb_archive.short_name_contradiction(name,basics[0],source.get('duration')))
    except Exception:return False

def reseed_short_name_series(c,after='',limit=500):
    """0.6.246, einmal (probe_06245_erkennung, DW „Deutschland“ → „Deutschland 83“): automatisch erkannte, unbestätigte IMDb-Serienwerke,
    deren Sendername nur ein Kurzname des IMDb-Titels ist und deren Angebot nicht zur Folgenlaufzeit passt
    (imdb_archive.short_name_contradiction), werden aus den Senderdaten neu erkannt. Ohne IMDb-Archiv nichts.
    Returns (changed, samples, last id)."""
    import imdb_archive
    archive=imdb_archive.ACTIVE
    if not (getattr(archive,'updated',0) and hasattr(archive,'_lookup')):return 0,[],None
    rows=c.execute("""SELECT * FROM works WHERE id>? AND kind='series' AND state='identified' ORDER BY id LIMIT ?""",(after,limit)).fetchall()
    changed=0;samples=[];confirmed={}
    for row in rows:
        try:m=json.loads(row['meta'] or '{}')
        except (TypeError,ValueError):continue
        if m.get('provider')!='IMDb Offline' or not str(m.get('reference_id') or '').startswith('tt'):continue
        if m.get('episode_verified') or m.get('scan_requested'):continue
        source=best_source(c,row['id'])
        if not source:continue
        try:basics=archive._lookup('SELECT * FROM title_basics WHERE tconst=?',(str(m['reference_id']),),('basics',str(m['reference_id'])))
        except Exception:basics=None
        if not basics:continue
        name=str(m.get('title') or source.get('topic') or source.get('title') or '')   # wie imdb_archive.candidates
        if not imdb_archive.short_name_contradiction(name,basics[0],source.get('duration')):continue
        # 0.6.247 (BEFUND-06246): eine Kennung mit bestätigten oder abgeglichenen Folgen bleibt ganz unberührt
        ref=str(m['reference_id'])
        if ref not in confirmed:
            confirmed[ref]=c.execute("""SELECT 1 FROM works WHERE kind='series' AND json_valid(meta)
                AND json_extract(meta,'$.provider') IN ('IMDb Offline','OMDb') AND CAST(json_extract(meta,'$.reference_id') AS TEXT)=?
                AND (state IN ('matched','manual') OR COALESCE(json_extract(meta,'$.episode_verified'),0)=1) LIMIT 1""",(ref,)).fetchone() is not None
        if confirmed[ref]:continue
        fresh=seed(source);fresh['reason']=SHORT_NAME_REASON
        # 0.6.253 (BEFUND-06251-06252 D1: danach fand die Neu-Erkennung TVDB 294801 „Deutschland“ (2015) = dieselbe Reihe
        # „Deutschland 83“): Name und Startjahr der widerlegten Reihe bleiben am Werk; matching.issues lässt keinen Kandidaten
        # dieser Reihe (gleicher Name, gleiches Startjahr) aus TVDB/TMDB/Wikidata ohne bestätigte Folge mehr zu
        b=basics[0]
        try:start=int(b['startYear']) if b['startYear'] not in (None,'','\\N') else None
        except (TypeError,ValueError,IndexError,KeyError):start=None
        fresh['short_name_block']={'ref':ref,'year':start,'names':sorted({imdb_archive.norm(name),imdb_archive.norm(b['primaryTitle']),imdb_archive.norm(b['originalTitle'])}-{''})}
        if c.execute("""UPDATE works SET title=?,kind=?,show_key=?,meta=?,state='pending',attempts=0,next_try=0
                WHERE id=? AND state='identified'""",(fresh['title'],fresh['kind'],showkey(fresh),json.dumps(fresh),row['id'])).rowcount:
            c.execute('DELETE FROM episode_queue WHERE work_id=?',(row['id'],))
            changed+=1
            if len(samples)<20:samples.append('%s → %s (%s s)'%(str(source.get('title') or '')[:60],basics[0]['primaryTitle'],source.get('duration')))
    return changed,samples,(rows[-1]['id'] if rows else None)

def film_source(c,wid):
    """0.6.128 (Diagnose Pro 0.6.127: „Kurzer Prozess – Righteous Kill – Spielfilm, USA 2008“ fiel aus den Filmen,
    weil das beste Angebot ein kurzer Ausschnitt mit vollem Titel war): the best offer, with the running time of the
    longest offer of the work (active ones first) – a film with a trailer stays a film."""
    source=best_source(c,wid)
    if not source:return None
    longest=0
    for active in (1,0):
        for (payload,) in c.execute('SELECT payload FROM offers WHERE work_id=? AND active=?',(wid,active)):
            try:longest=max(longest,int(json.loads(payload).get('duration') or 0))
            except (TypeError,ValueError):continue
        if longest:break
    try:own=int(source.get('duration') or 0)
    except (TypeError,ValueError):own=0
    return dict(source,duration=max(longest,own))

def restore_reseeded_films(c,after='',limit=500):
    """0.6.125, only where the 0.6.123 heal ran (Prüfkopien; Björns Geräte hatten 0.6.123 nie): open works of unknown
    or series kind whose sender offer names a film (seed) and that film_shaped accepts become films again, as before
    0.6.123. Matches, user decisions and filed works stay. Returns (restored, samples, last id)."""
    # 0.6.128 (Diagnose Pro 0.6.127, „Kurzer Prozess“ unsichtbar): also works the sweep filed meanwhile as Beitrag
    # (state 'format' with unknown_before – such a work came from kind unknown, a seed film only through the reseed),
    # judged by the longest offer; a filed work only from feature length on.
    rows=c.execute("""SELECT * FROM works WHERE id>? AND (kind IN ('unknown','series') AND state IN ('pending','retry','review')
        OR state='format' AND json_extract(meta,'$.unknown_before') IS NOT NULL) ORDER BY id LIMIT ?""",(after,limit)).fetchall()
    restored=0;samples=[]
    for row in rows:
        try:m=json.loads(row['meta'] or '{}')
        except (TypeError,ValueError):continue
        if m.get('scan_requested') or m.get('episode_verified'):continue
        source=film_source(c,row['id'])
        if not source:continue
        title=str(source.get('title') or '')
        filed=row['state']=='format'
        if filed and (int(source.get('duration') or 0)<FILM_FEATURE or not _film_seed_ignoring_shape(source)):continue
        if m.get('reason')!=NON_FILM_REASON and not _film_seed_ignoring_shape(source):continue
        if not film_shaped(source,title,str(source.get('topic') or ''),str(source.get('description') or '')):continue
        fresh=seed(source)
        if fresh['kind']!='movie':
            # a work still carrying the 0.6.123 reason was a film before (often by recognition, not by the seed)
            fresh=_film_seed_ignoring_shape(source) or (dict(fresh,kind='movie') if m.get('reason')==NON_FILM_REASON else None)
            if not fresh:continue
        fresh['reason']='Film wiederhergestellt (0.6.128, Rücknahme der Filmregel 0.6.123/0.6.125)'
        if c.execute("""UPDATE works SET title=?,kind='movie',show_key=?,meta=?,state='pending',attempts=0,next_try=0
            WHERE id=? AND state IN ('pending','retry','review','format')""",(fresh['title'],showkey(fresh),json.dumps(fresh),row['id'])).rowcount:
            c.execute('DELETE FROM work_genres WHERE work_id=?',(row['id'],))
            for g in fresh.get('genres') or []:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(row['id'],g))
            restored+=1
            if len(samples)<20:samples.append(title[:80])
    return restored,samples,(rows[-1]['id'] if rows else None)

def _film_seed_ignoring_shape(source):
    """The seed 0.6.122 made: a film by the sender's words alone (film_shaped not applied), else None."""
    m=seed(source,shape=False)
    return m if m['kind']=='movie' else None

def refile_reset_editions(c,ids):
    """File the given works again (one short write transaction); returns {'edition': n, 'segment': n}."""
    done={'edition':0,'segment':0}
    for wid in ids:
        row=c.execute('SELECT id,state,meta FROM works WHERE id=?',(wid,)).fetchone()
        if not row:continue
        try:meta=json.loads(row['meta'] or '{}')
        except (TypeError,ValueError):continue
        role=refile_reset_edition(c,row,meta)
        if role:done[role]+=1
    return done

def format_contribution(m,source,topic_works):
    """True for a single contribution of a recurring format, e.g. one edition of "aktuell (16 Uhr)"."""
    topic=cleaned(source.get('topic'));title=cleaned(source.get('title'))
    import metadata
    if m.get('kind') not in ('unknown','other') or m.get('scan_requested') or not topic or key(topic) in FORMAT_GENERIC or metadata.RUBRIC.match(topic):return False
    if TRAILER.search(title):return False
    if DATED.search(title) and topic_works>=2:return True
    # 0.6.39: 41 % of the failed checks in Björn's diagnosis were ARTE's French, Spanish, Italian, Polish
    # and English versions ("Le dessous des images - …", "ARTE Reportaje - …", "Green, ma non troppo - …").
    # The German version of the same programme is its own work and is checked; the foreign versions of
    # a recurring Sendung (three or more works, shorter than a feature film) join it instead.
    if foreign_version(source) and topic_works>=3 and 0<int(source.get('duration') or 0)<3600:return True
    clip=m.get('kind')=='other';duration=int(source.get('duration') or 0)
    # 0.5.80 (Björn: news and magazine clips belong to their Sendung, not to "Weitere Sendungen"):
    # editions titled like their Sendung ("Landesschau" / "Landesschau") count once there are several,
    # and a clip the import already recognised as news/magazine material ('other') joins its Sendung
    # even as the only edition so far.
    if key(topic)==key(title):return bool(FORMAT_WORDS.search(topic)) and topic_works>=2
    if FORMAT_WORDS.search(topic):return topic_works>=(1 if clip else 2)
    if clip and duration<1200 and topic_works>=2:return True
    return duration<600 and topic_works>=3

def broadcaster_format(m,source,topic_works):
    """True for an episode of a news or magazine Sendung that only the broadcaster's Mediathek identified.

    Diagnosis 0.5.15: 3,215 editions of "Schleswig-Holstein Magazin" were each queried at the ARD
    Mediathek again and took two thirds of the recognition queue without improving any result."""
    import broadcaster
    if m.get('kind')!='series' or m.get('provider') not in broadcaster.PROVIDERS or m.get('scan_requested'):return False
    topic=cleaned(source.get('topic'))
    if not topic or key(topic) in FORMAT_GENERIC or key(topic)!=key(m.get('title')):return False
    return bool(FORMAT_WORDS.search(topic)) and topic_works>=2

# Exact, established news programmes. An approximate title match or a word such
# as "heute" alone is NOT enough to classify a film or a scripted series.
# Keep this list short; each addition needs a positive and negative regression.
NEWS_TOPICS={
    'heute journal','heute in deutschland','heute in europa','hallo deutschland',
    'tagesschau','tagesthemen','heute','zdf heute','zdfheute',
    'nachtmagazin','morgenmagazin','ard morgenmagazin','zdf morgenmagazin',
    'mittagsmagazin','ard mittagsmagazin','zdf mittagsmagazin'
}
FILM_RUBRICS={
    'spielfilm','spielfilme','fernsehfilm','fernsehfilme','kino','großes kino',
    'filme','filme im ersten','film im ersten','filme im mdr','kino kino'
}
FILM_PHRASE=re.compile(
    r'(?i)\b(?:spielfilm|fernsehfilm|kinofilm|filmkomödie|kinodrama|'
    r'filmklassiker|kinoklassiker|dokumentarfilm|literaturverfilmung)\b')

def is_news_contribution(row,source=None):
    """Only explicitly known news programmes; preserve manually verified episodes.

    Run before contacting external APIs and as a format-migration fallback. A
    generic 'heute' inside a film title or synopsis never qualifies.
    """
    if not row or row['state'] in ('manual','matched','format') or row['kind'] not in ('unknown','other','series'):
        return False
    meta=json.loads(row['meta'] or '{}')
    if meta.get('scan_requested') or meta.get('episode_verified'):return False
    if source is None:return False
    topic=key(cleaned(source.get('topic')))
    if topic not in NEWS_TOPICS:return False
    duration=int(source.get('duration') or 0)
    return duration==0 or 60<=duration<=7200

def mark_news_format(c,row,source):
    """Skip pointless movie-API lookups for a specific news programme edition.

    No metadata is discarded: keep the original text, ratings and credits, but
    do not imply that its episode has an external episode ID.
    """
    if not is_news_contribution(row,source):return False
    if c.execute('SELECT 1 FROM metadata_priority WHERE work_id=?',(row['id'],)).fetchone():return False
    m=json.loads(row['meta'] or '{}')
    topic=cleaned(source.get('topic'))
    m['kind']='series';m['title']=topic;m['episode_title']=m.get('episode_title') or cleaned(source.get('title')) or topic
    m['state']='format';m['format_grouping']='news'
    m['reason']='Regelmäßige Nachrichtensendung: kein erneuter Film-/Serienanbieterabgleich erforderlich'
    m.pop('suggestions',None);m.pop('metadata_warnings',None)
    if not m.get('provider'):m['provider']='Sendung'
    m['episode_verified']=False
    m.pop('episode_reference_id',None)
    c.execute("""UPDATE works SET title=?,kind='series',show_key=?,meta=?,state='format',
        next_try=0 WHERE id=?""",(topic,showkey(m),json.dumps(m),row['id']))
    c.execute('DELETE FROM metadata_priority WHERE work_id=?',(row['id'],))
    c.execute('DELETE FROM film_hints WHERE work_id=?',(row['id'],))
    c.execute('DELETE FROM series_focus WHERE show_key=?',(row['show_key'],))
    return True

def film_likelihood(source):
    """Priority hint only, never a proof of film identity or an auto-match."""
    if not source:return 0,''
    topic=key(source.get('topic'))
    if topic in NEWS_TOPICS or FORMAT_WORDS.search(topic):return 0,''
    duration=int(source.get('duration') or 0)
    if not 2400<=duration<=15000:return 0,''
    if topic in FILM_RUBRICS:return 3,'Explizite Filmrubrik'
    if topic in FORMAT_GENERIC:return 0,''
    desc=core.clean(source.get('description',''))[:260]
    if FILM_PHRASE.search(desc):return 2,'Ausdrücklicher Filmhinweis im Sendertext'
    return 0,''

def update_film_hint(c,wid,meta,source):
    if meta.get('kind')!='unknown':return
    score,reason=film_likelihood(source)
    if score>=2:
        c.execute('INSERT OR REPLACE INTO film_hints VALUES(?,?,?)',(wid,score,reason))
    else:c.execute('DELETE FROM film_hints WHERE work_id=?',(wid,))

def backfill_film_hints(c,limit=400):
    """Resume-friendly, bounded upgrade of existing unknown work hints."""
    cursor=get_state(c,'film_hint_cursor_v0524',0)
    if cursor=='complete':return 0
    rows=c.execute("""SELECT rowid AS rid,id,meta FROM works
        WHERE rowid>? AND kind='unknown' ORDER BY rowid LIMIT ?""",(cursor,limit)).fetchall()
    for row in rows:
        cursor=row['rid']
        offer=c.execute('SELECT payload FROM offers WHERE work_id=? AND active=1 ORDER BY rank DESC LIMIT 1',(row['id'],)).fetchone()
        if offer:
            update_film_hint(c,row['id'],json.loads(row['meta']),json.loads(offer[0]))
    set_state(c,'film_hint_cursor_v0524',cursor if rows else 'complete')
    return len(rows)

# 0.6.106 (Mac-Abfrage Kinderreihen 22.11.2026): KiKA führt Ableger einer Reihe unter eigenem Thema – „KiKA LIVE fordert
# heraus“, „KiKA LIVE präsentiert“, „KiKA LIVE #ZuHauseUmDieWelt“, „KiKA LIVE - Fragen an die Astronautinnen“ (11 Reihen
# mit 2–9 Werken neben der Hauptreihe mit 641). Auf Kindersendern laufen sie unter der Hauptreihe, wenn es sie mit
# mindestens SPIN_OFF_MIN Werken gibt; der Ableger bleibt im Folgentitel sichtbar.
SPIN_OFF_MIN=20
def parent_sendung(c,fmt,source):
    """(show_key, title) of the main Reihe a kids-channel spin-off „<Reihe> <Zusatz>“ belongs to, else None."""
    if str((source or {}).get('channel') or '').strip().lower() not in KIDS_CHANNELS:return None
    import metadata
    words=str(fmt or '').split()
    for n in range(len(words)-1,1,-1):
        prefix=' '.join(words[:n]).rstrip(' -–:#·|').strip()
        if len(prefix.split())<2 or len(prefix)<5 or key(prefix)==key(fmt) or metadata.generic_topic(prefix):continue
        r=c.execute("SELECT show_key,title,COUNT(*) FROM works WHERE topic=? AND kind='series' AND COALESCE(show_key,'')!='' "
                    "GROUP BY show_key ORDER BY 3 DESC LIMIT 1",(prefix,)).fetchone()
        if r and r[2]>=SPIN_OFF_MIN:return r[0],r[1]
    return None

MULTIPART_MIN=3          # Teile „1.“ … „n.“
MULTIPART_DAYS=70        # alle Teile innerhalb dieser Tage gesendet
MULTIPART_SPREAD=0.15    # Laufzeit je Teil höchstens so weit vom Median
_NAME_STOP={'der','die','das','ein','eine','einer','als','doch','dabei','in','im','am','auf','mit','nach','vor','bei','und','aber',
            'auch','jetzt','dann','zu','zum','zur','vom','von','für','über','unter','sie','er','es','wir','ihr','sein','seine','ihre'}
_NAME_RUN=re.compile(r'\b([A-ZÄÖÜ][\wäöüßÅåØøÆæ\'-]+(?:\s+[A-ZÄÖÜ][\wäöüßÅåØøÆæ\'-]+)+)')

def _multipart_name(descs):
    """Name der Reihe aus den Beschreibungen: die früheste Folge großgeschriebener Wörter (≥ 2) in der Beschreibung des ersten
    Teils, deren erstes Wort in JEDER Beschreibung vorkommt (Nils Holgersson: „Nils Holgersson ist 13 …“, sonst „Nils …“).
    Kein Name → None (dann bleibt alles, wie es ist)."""
    first,others=descs[0],descs[1:]
    for m in _NAME_RUN.finditer(first):
        words=m.group(1).split()
        while words and words[0].lower() in _NAME_STOP:words=words[1:]
        if len(words)<2:continue
        head=re.compile(r'\b'+re.escape(words[0])+r'\b')
        if all(head.search(d) for d in others):return ' '.join(words[:4])
    return None

def multipart_film_parts(c):
    """0.6.236 (Björns Liste, probe_06234_filmteile: KiKA unter „Filme“ „1. Der Aufbruch“, „2. Die Reise“, „3. Die Bewährung“, „4. Die
    Heimkehr“, je ~57 min, wöchentlich gesendet, als vier einzelne Filme zum Prüfen): offene Film-Werke „N. Titel“ unter einer
    Film-Rubrik desselben Senders, durchnummeriert 1 … n (n ≥ MULTIPART_MIN, jede Nummer einmal), Laufzeiten ähnlich, alle innerhalb
    MULTIPART_DAYS Tagen gesendet, und die Beschreibungen nennen dieselbe Reihe (_multipart_name) – das sind Teile eines Mehrteilers,
    keine Filme. → [(work id, Reihe, Teil)]. Read only."""
    import metadata
    groups={}
    for row in c.execute("""SELECT id,title FROM works WHERE kind='movie' AND state IN ('pending','retry','review')
            AND title GLOB '[0-9]*. *'""").fetchall():
        if not NUMBERED_EPISODE.match(row['title'] or ''):continue
        source=best_source(c,row['id'])
        if not source:continue
        topic=str(source.get('topic') or '')
        if not (FILM_TOPIC.search(topic) or metadata.generic_topic(topic)):continue
        groups.setdefault((str(source.get('channel') or '').lower(),key(topic)),[]).append((row['id'],source))
    out=[]
    for items in groups.values():
        parts={}
        for wid,source in items:
            n=int(re.match(r'\s*(\d+)',str(source.get('title') or '')).group(1))
            parts.setdefault(n,[]).append((wid,source))
        numbers=sorted(parts)
        if len(numbers)<MULTIPART_MIN or numbers!=list(range(1,len(numbers)+1)) or any(len(v)!=1 for v in parts.values()):continue
        seq=[parts[n][0] for n in numbers]
        try:
            durations=sorted(int(s.get('duration') or 0) for _,s in seq)
            stamps=[int(s.get('timestamp') or 0) for _,s in seq]
        except (TypeError,ValueError):continue
        median=durations[len(durations)//2]
        if not median or any(abs(d-median)>MULTIPART_SPREAD*median for d in durations):continue
        if min(stamps)<=0 or max(stamps)-min(stamps)>MULTIPART_DAYS*86400:continue
        name=_multipart_name([str(s.get('description') or '') for _,s in seq])
        if not name:continue
        out+=[(wid,name,n) for n,(wid,_) in zip(numbers,seq)]
    return out

MULTIPART_REASON='Teil {n} des Mehrteilers „{name}“ (Teile 1–{total} unter einer Filmrubrik, Beschreibungen nennen die Reihe); kein eigener Film (0.6.236).'

def file_multipart_parts(c,parts):
    """Legt die Teile aus multipart_film_parts als Teile ihres Mehrteilers ab (Sendung, Art Serie, Folge = Teil). Kein
    Datenbankabgleich – ein gleichnamiger Zeichentrick o. ä. bekäme sonst die Kennung. Gibt die Zahl geänderter Werke."""
    total={}
    for _,name,n in parts:total[name]=max(total.get(name,0),n)
    done=0
    for wid,name,n in parts:
        row=c.execute('SELECT * FROM works WHERE id=?',(wid,)).fetchone()
        if not row or row['state'] not in ('pending','retry','review') or row['kind']!='movie':continue
        source=best_source(c,wid)
        try:m=json.loads(row['meta'] or '{}')
        except ValueError:m={}
        m.update(season=1,episode=n)
        file_under_sendung(c,row,m,source,name,grouping='part',reason=MULTIPART_REASON.format(n=n,name=name,total=total[name]))
        done+=1
    return done

def file_under_sendung(c,row,m,source,fmt,grouping=None,reason=None):
    """File one offer's work as contribution of the Sendung ``fmt`` (state 'format', provider 'Sendung')."""
    import broadcaster
    hints=broadcaster.genres(fmt,source.get('title',''),names=(fmt,))
    m={k:v for k,v in m.items() if k not in ('suggestions','metadata_warnings','deferred_providers')}
    edition=cleaned(source.get('title'))
    if key(edition)==key(fmt) and source.get('timestamp'):
        # Editions named like the Sendung are told apart by their broadcast date.
        try:edition+=' · '+time.strftime('%d.%m.%Y',time.localtime(int(source['timestamp'])))
        except (TypeError,ValueError,OverflowError,OSError):pass
    parent=parent_sendung(c,fmt,source)
    if parent:
        m['sendung_name']=fmt
        if not key(edition).startswith(key(fmt)):edition=fmt+': '+edition
        fmt=parent[1]
    m.update(kind='series',title=fmt,episode_title=edition,year=None,season=m.get('season'),episode=m.get('episode'),provider='Sendung',reference_id=None,
             state='format',genres=normalized_genres(hints or m.get('genres')),genre_source='Sender (abgeleitet)' if hints else m.get('genre_source','Unbekannt'),
             reason=reason or 'Beitrag der Sendung „'+fmt+'“; wird nicht mit Filmdatenbanken abgeglichen.')
    if grouping:m['format_grouping']=grouping
    c.execute("UPDATE works SET title=?,kind='series',year=NULL,show_key=?,meta=?,state='format',next_try=0 WHERE id=?",(fmt,parent[0] if parent else showkey(m),json.dumps(m),row['id']))
    c.execute('DELETE FROM work_genres WHERE work_id=?',(row['id'],))
    for g in m['genres']:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(row['id'],g))
    c.execute('DELETE FROM film_hints WHERE work_id=?',(row['id'],))
    return m

# Raise when the format rules change: existing catalogues then get one more format pass.
FORMAT_REV=6   # 0.6.113: clips ('other') never end open (file_open_clip); 0.5.80: clips ('other') and editions named like their Sendung; 0.6.39: dated editions (also after a check without hit)
def assign_formats(c,limit=500):
    """Group news and magazine contributions under their format and take them out of the provider scan."""
    import broadcaster
    if get_state(c,'format_rev',0)<FORMAT_REV:set_state(c,'format_cursor',0);set_state(c,'format_rev',FORMAT_REV)
    cursor=get_state(c,'format_cursor',0)
    dirty_mode=cursor=='complete'
    if dirty_mode:
        rows=c.execute('SELECT w.rowid AS rid,w.* FROM format_dirty f JOIN works w ON w.id=f.work_id ORDER BY w.rowid LIMIT ?',(limit,)).fetchall()
        if not rows:
            # Also discard stale dirty references after merged/deleted works.
            c.execute('DELETE FROM format_dirty WHERE NOT EXISTS(SELECT 1 FROM works w WHERE w.id=format_dirty.work_id)')
            return 0,0
    else:
        rows=c.execute("SELECT rowid AS rid,* FROM works WHERE rowid>? ORDER BY rowid LIMIT ?",(cursor,limit)).fetchall()
    counts={};assigned=0
    for row in rows:
        cursor=row['rid']
        if dirty_mode:c.execute('DELETE FROM format_dirty WHERE work_id=?',(row['id'],))
        # 0.6.39: a check without any hit ('review' without suggestions) may still be a Sendung's edition.
        open_work=row['kind'] in ('unknown','other') and row['state'] in ('pending','retry','review')
        if not open_work and not (row['kind']=='series' and row['state']=='identified'):continue
        best=c.execute('SELECT payload FROM offers WHERE work_id=? ORDER BY active DESC,rank DESC LIMIT 1',(row['id'],)).fetchone()
        if not best:continue
        source=json.loads(best[0])
        if foreign_version(source):
            # Only when no German version of the same work is listed.
            channels={str(x[0] or '').strip().upper() for x in c.execute("SELECT json_extract(payload,'$.channel') FROM offers WHERE work_id=?",(row['id'],))}
            source['_foreign_only']=all(foreign_version({'channel':ch}) for ch in channels)
        if open_work and row['state']=='review':
            # A check found nothing usable; only the 0.6.39 rules (dated edition, foreign ARTE version) apply.
            meta=json.loads(row['meta'] or '{}')
            if meta.get('suggestions') or meta.get('scan_requested') or not (DATED.search(cleaned(source.get('title'))) or foreign_version(source)):continue
        if mark_news_format(c,row,source):
            assigned+=1
            continue
        m=json.loads(row['meta']);topic=row['topic'] or source.get('topic') or ''
        if topic not in counts:counts[topic]=c.execute('SELECT COUNT(*) FROM works WHERE topic=?',(topic,)).fetchone()[0]
        if not open_work:
            if not broadcaster_format(m,source,counts[topic]):continue
            # Keep the broadcaster's programme data (picture, description, genres); only stop the rechecks.
            m={k:v for k,v in m.items() if k not in ('suggestions','metadata_warnings')}
            m.update(state='format',reason='Ausgabe der Sendung „'+m['title']+'“ ('+m['provider']+'); wird nicht einzeln abgeglichen.')
            c.execute("UPDATE works SET meta=?,state='format',next_try=0 WHERE id=?",(json.dumps(m),row['id']))
            assigned+=1;continue
        if row['kind']=='other' and NUMBERED_PART.search(cleaned(source.get('title'))) and open_full_programme(c,row,m,source):
            # 0.6.116: a numbered whole programme („Wetter extrem (1/3)“) is an episode, before any Sendung rule
            assigned+=1;continue
        if row['kind']=='other' and programme_extra(c,row,m,source):
            assigned+=1;continue
        if not format_contribution(m,source,counts[topic]):
            if row['kind']=='other' and (open_full_programme(c,row,m,source) or file_open_clip(c,row,m,source)):assigned+=1
            continue
        file_under_sendung(c,row,m,source,cleaned(source.get('topic')))
        assigned+=1
    if not dirty_mode:set_state(c,'format_cursor',cursor if rows else 'complete')
    return len(rows),assigned

# 0.6.116 (Mac-Prüfung 0.6.114: 128 von 900 „Extra zu …“ waren 25 min oder länger, meist ganze Sendungen –
# „Brombeerland (9/14) – Die Pressekonferenz“ 39 min, „Wetter extrem (1/3)“, Terra Xpress XXL, „27 – Das europäische
# Magazin“): the import's clip words („Pressekonferenz“, „Podcast“, „Magazin“) do not make a whole programme a clip.
FULL_PROGRAMME_SECONDS=25*60
NUMBERED_PART=re.compile(r'\(\s*\d{1,3}\s*/\s*\d{1,3}\s*\)')
AUDIO_CLIP=re.compile(r'(?i)podcast|\baudio\b|hörspiel')
PRESS_CLIP=re.compile(r'(?i)pressekonferenz|pressestatement|\bstatement\b')
def full_programme(source):
    """True for an offer that is a whole programme: ≥ 25 min, or numbered „(n/m)“ and ≥ 10 min. Never a trailer or a
    podcast („Podcast mit Nachklang (4316)“ of „Rote Rosen“ must not become a Folge); a press conference only numbered."""
    title=cleaned(source.get('title'))
    try:duration=int(source.get('duration') or 0)
    except (TypeError,ValueError):duration=0
    # 0.6.117 (Mac-Prüfung 0.6.116: „Trailer Park“, 55 min, lag als Extra unter „Theater und Tanz“): a title that only
    # begins with „Trailer“ is a trailer when it is short.
    if (TRAILER.search(title) and duration<FULL_PROGRAMME_SECONDS) or AUDIO_CLIP.search(title):return False
    numbered=bool(NUMBERED_PART.search(title))
    if PRESS_CLIP.search(title) and not numbered:return False
    return duration>=FULL_PROGRAMME_SECONDS or (duration>=600 and numbered)

def open_full_programme(c,row,m,source):
    """A whole programme the import took for a clip is recognised like any work of unknown kind (pending, first pass);
    a Sendung rule (format_contribution) still files it first. Returns True when reopened."""
    if row['kind']!='other' or row['state'] not in ('pending','format') or m.get('scan_requested') or not full_programme(source):return False
    m={k:v for k,v in m.items() if k not in ('format_grouping','related_series_title','state','reason')}
    m.update(kind='unknown',full_programme_v06116=True,reason='Ganze Sendung (nicht nur ein Clip); wird erkannt.')
    c.execute("UPDATE works SET kind='unknown',state='pending',attempts=0,next_try=0,meta=? WHERE id=?",(json.dumps(m),row['id']))
    return True

def restore_sendung_spelling(c):
    """0.6.117, once: Sendung filings with a database identity (sendung_identity, B2 since 0.6.113) named in the
    database's spelling get the broadcaster's spelling of their topic back („Kikaninchen“ → „KiKANiNCHEN“).
    show_key is unchanged (it is built from the normalised name). Returns {old: new}."""
    out={}
    for row in c.execute("""SELECT id,title,topic,meta FROM works WHERE state='format' AND kind='series'
            AND json_type(meta,'$.sendung_identity')='object' AND COALESCE(topic,'')!=''""").fetchall():
        topic=cleaned(row['topic'])
        if not topic or row['title']==topic or key(row['title'])!=key(topic):continue
        m=json.loads(row['meta'] or '{}');m['title']=topic
        reason=str(m.get('reason') or '')
        if reason:m['reason']=reason.replace('„'+str(row['title'])+'“','„'+topic+'“')
        c.execute('UPDATE works SET title=?,meta=? WHERE id=?',(topic,json.dumps(m),row['id']))
        out[row['title']]=topic
    return out

BRAND_CASE=re.compile(r'[a-zäöüß][A-ZÄÖÜ]')
def brand_spelling(t):
    """0.6.119: a deliberate brand spelling – a capital after a small letter inside a word („KiKANiNCHEN“, „kulturMATINEE“)."""
    return bool(BRAND_CASE.search(str(t or '')))

def unify_show_spelling(c):
    """0.6.118 (Mac-Prüfung 0.6.117: „KiKANiNCHEN“ 50 and „Kikaninchen“ 368 works under one show_key).
    0.6.119 (Mac-Prüfung 0.6.118: the majority rule turned it the wrong way round – „Kikaninchen“ 418, „Reporter“ →
    „reporter“, „FORUM WIRTSCHAFT“ → „forum wirtschaft“, „Trailer: SAARTHEMA“): only towards a deliberate brand spelling.
    A Reihe whose titles or topics carry exactly one brand spelling (brand_spelling) gets it for its plainly written
    variants; every other case difference stays as it is. User decisions stay. Idempotent; returns {old: new}.
    0.6.120 (Mac-Prüfung 0.6.119: ARD/MDR „Mittagsmagazin“ 289 works took SRF's „MittagsMagazin“ – one show_key over
    several senders): only works of a sender that itself writes the brand spelling (title or topic) are renamed; also
    clips and extras under the Reihe (3 „Kikaninchen“ of kind 'other' were left)."""
    shows={}
    for show,title,n in c.execute("""SELECT show_key,title,COUNT(*) FROM works WHERE COALESCE(show_key,'')!=''
            AND state!='manual' GROUP BY show_key,title"""):
        shows.setdefault(show,[]).append((title,n))
    topic_brands={}
    for show,topic in c.execute("""SELECT show_key,topic FROM works WHERE COALESCE(show_key,'')!=''
            AND COALESCE(topic,'')!='' GROUP BY show_key,topic"""):
        if brand_spelling(topic):topic_brands.setdefault(show,[]).append(cleaned(topic))
    out={}
    for show,titles in shows.items():
        by_key={}
        for title,n in titles:by_key.setdefault(key(title),[]).append(title)
        for k,variants in by_key.items():
            plain=[t for t in variants if not brand_spelling(t)]
            if not plain:continue
            brands={t for t in variants+[t for t in topic_brands.get(show,()) if key(t)==k] if brand_spelling(t)}
            if len(brands)!=1:continue
            target=brands.pop()
            channels={}
            for w in c.execute("""SELECT w.id,w.title,w.topic,(SELECT lower(trim(json_extract(o.payload,'$.channel'))) FROM offers o
                    WHERE o.work_id=w.id ORDER BY o.active DESC,o.rank DESC LIMIT 1) channel FROM works w WHERE w.show_key=?""",(show,)):
                channels[w['id']]=(w['channel'] or '',w['title']==target or cleaned(w['topic'])==target)
            brand_senders={ch for ch,brand in channels.values() if brand and ch}
            if not brand_senders:continue
            for title in plain:
                changed=False
                for w in c.execute("SELECT id,meta FROM works WHERE show_key=? AND title=? AND state!='manual'",(show,title)).fetchall():
                    if channels.get(w['id'],('',False))[0] not in brand_senders:continue
                    changed=True
                    try:m=json.loads(w['meta'] or '{}')
                    except (TypeError,ValueError):continue
                    m['title']=target
                    reason=str(m.get('reason') or '')
                    if reason:m['reason']=reason.replace('„'+str(title)+'“','„'+target+'“')
                    c.execute('UPDATE works SET title=?,meta=? WHERE id=?',(target,json.dumps(m),w['id']))
                if changed:out[title]=target
    return out

INVISIBLE=re.compile('[\u00ad\u200b\u200c\u200d\u2060\ufeff]')
def _breaks(title):
    return len(re.findall(r'(?<=\w)[\s\-–.]+(?=\w)',str(title or '')))
def _shouting(title):
    letters=[ch for ch in str(title or '') if ch.isalpha()]
    return len(letters)>1 and all(ch.isupper() for ch in letters)
def spelling_score(title,others=()):
    """0.6.128/0.6.130: how acceptable a spelling is next to the other variants – 0 is fine, below is worse.
    Mac-Prüfung 0.6.129 (Nachtcafé → NACHTCAFÉ, but also „Nacht café“ must not beat „Nachtcafé“): capitals only are
    worse; a run-together lower-case spelling („eishockeyaktuell“, „sportarena“) is worse than a variant with word
    breaks or capitals. Otherwise the number of works decides."""
    title=str(title or '');penalty=0
    if _shouting(title):penalty-=1
    if not any(ch.isupper() for ch in title) and any(o!=title and (_breaks(o)>_breaks(title) or any(ch.isupper() for ch in o) and not _shouting(o)) for o in others):penalty-=1
    return penalty
def spacing_differs(old,new):
    """0.6.130: only a different word break or an invisible character is a spacing change – a case-only change
    (same key) is left to unify_show_spelling."""
    return key(old)!=key(new) or bool(INVISIBLE.search(str(old or '')))
def best_spelling(counts):
    """{title: works} -> the most readable spelling, ties by number of works; invisible characters removed."""
    clean={}
    for title,n in counts.items():
        k=INVISIBLE.sub('',str(title or '')).strip()
        if k:clean[k]=clean.get(k,0)+n
    return max(clean.items(),key=lambda x:(spelling_score(x[0],clean),x[1],x[0]))[0]

def respace_show_titles(c):
    """0.6.128, in the spelling pass: a Reihe whose title lost its word breaks („eishockeyaktuell“ from 0.6.127) or
    carries an invisible character gets the readable spelling from its own works' topics (same letters). Returns {old: new}."""
    out={}
    rows=c.execute("""SELECT show_key,title,topic,COUNT(*) n FROM works WHERE kind='series' AND COALESCE(show_key,'')!=''
        AND state!='manual' AND (title NOT LIKE '% %' OR title LIKE ?) GROUP BY show_key,title,topic""",('%\u00ad%',)).fetchall()
    by_show={}
    for r in rows:by_show.setdefault((r['show_key'],r['title']),{})[cleaned(r['topic'] or '')]=r['n']
    for (show,title),topics in by_show.items():
        k=key(INVISIBLE.sub('',title)).replace(' ','')
        options={title:1}
        for topic,n in topics.items():
            if topic and key(INVISIBLE.sub('',topic)).replace(' ','')==k:options[topic]=n
        better=best_spelling(options)
        # 0.6.131 (Mac-Prüfung 0.6.130, Rückweg nach 0.6.129: MAKRO → „makro“, NACHTCAFÉ → „NACHTCAFé“): the 0.6.130
        # undo of capitals is gone – it could not know the former spelling. Only spacing and invisible characters.
        if better==title or not spacing_differs(title,better):continue
        if spelling_score(better,options)<spelling_score(INVISIBLE.sub('',title),options):continue
        for w in c.execute("SELECT id,meta FROM works WHERE show_key=? AND title=? AND state!='manual'",(show,title)).fetchall():
            try:m=json.loads(w['meta'] or '{}')
            except (TypeError,ValueError):continue
            m['title']=better
            reason=str(m.get('reason') or '')
            if reason:m['reason']=reason.replace('„'+title+'“','„'+better+'“')
            c.execute('UPDATE works SET title=?,meta=? WHERE id=?',(better,json.dumps(m),w['id']))
        out[title]=better
    return out

def merge_spacing_variants(c):
    """0.6.127 (Björn 23.11.2026, Mac-Abfrage: „#BR24 Zeitreise“ 150 Werke f07074db… und „#BR24Zeitreise“ 79 Werke
    17964125… als zwei Reihen): Reihen desselben Senders, deren Titel sich nur in Leerzeichen unterscheiden (gleiches
    Jahr), werden eine Reihe – unter dem Schlüssel mit den meisten Werken. Nie bei verschiedenen Datenbank-Identitäten
    (IMDb/TVDB), nie über Sender hinweg; Nutzerentscheidungen bleiben. Idempotent; returns {old title: new title}."""
    groups={}
    for show,title,year,n in c.execute("""SELECT show_key,title,year,COUNT(*) FROM works WHERE kind='series'
            AND COALESCE(show_key,'')!='' AND state!='manual' GROUP BY show_key,title"""):
        k=key(title).replace(' ','')
        if len(k)<4:continue
        g=groups.setdefault((k,year),{})
        title_n=g.setdefault(show,{})
        title_n[title]=title_n.get(title,0)+n
    out={}
    for (k,year),shows in groups.items():
        if len(shows)<2:continue
        info={}
        for show in shows:
            refs=set();channels=set()
            for r in c.execute("""SELECT w.state,json_extract(w.meta,'$.provider') provider,json_extract(w.meta,'$.reference_id') ref,
                    (SELECT lower(trim(json_extract(o.payload,'$.channel'))) FROM offers o WHERE o.work_id=w.id
                     ORDER BY o.active DESC,o.rank DESC LIMIT 1) channel FROM works w WHERE w.show_key=?""",(show,)):
                if r['channel']:channels.add(r['channel'])
                if r['ref'] and r['provider'] in ('IMDb Offline','TVDB','TMDB','OMDb'):refs.add(str(r['ref']))
            info[show]=(refs,channels,sum(shows[show].values()))
        all_refs=set().union(*(v[0] for v in info.values()))
        if len(all_refs)>1:continue
        target=max(info,key=lambda s:(bool(info[s][0]),info[s][2],s))
        # 0.6.128 (Diagnose Pro 0.6.127: „eishockeyaktuell“, „sportarena“, weicher Trennstrich in „Son­ne“): the better
        # spelling wins, not the larger group – word breaks and capitals first, invisible characters removed.
        merged={s for s in info if s==target or (info[s][1] and info[s][1]&info[target][1])}
        target_title=best_spelling({tt:n for s in merged for tt,n in shows[s].items()})
        for show,(refs,channels,_) in info.items():
            if show!=target and (not channels or not (channels & info[target][1])):continue
            for w in c.execute("SELECT id,title,meta FROM works WHERE show_key=? AND state!='manual'",(show,)).fetchall():
                try:m=json.loads(w['meta'] or '{}')
                except (TypeError,ValueError):continue
                old=w['title']
                # 0.6.131 (Mac-Prüfung 0.6.130: KiKA „ECHT“ 174, WDR „Echt?“ 13 und MDR „Echt“ 13 wurden alle „Echt?“):
                # only a real spacing variant moves – a case or punctuation variant (same key) stays where and as it is.
                if not spacing_differs(old,target_title):continue
                m['title']=target_title
                reason=str(m.get('reason') or '')
                if reason and old:m['reason']=reason.replace('„'+str(old)+'“','„'+target_title+'“')
                c.execute('UPDATE works SET title=?,show_key=?,meta=? WHERE id=?',(target_title,target,json.dumps(m),w['id']))
                if old!=target_title:out[old]=target_title
    return out

def reopen_full_programmes(c,limit=100000):
    """0.6.116, once: whole programmes 0.6.113/0.6.114 filed as „Extra zu …“ or clip are reopened. Returns (n, samples)."""
    rows=c.execute("""SELECT * FROM works WHERE kind='other' AND state='format'
        AND (json_extract(meta,'$.format_grouping')='clip' OR json_extract(meta,'$.reason') LIKE 'Extra zu „%'
             OR json_extract(meta,'$.reason') LIKE 'Trailer/Vorschau%') LIMIT ?""",(limit,)).fetchall()
    n=0;samples=[]
    for row in rows:
        m=json.loads(row['meta'] or '{}')
        if m.get('scan_requested'):continue
        source=best_source(c,row['id'])
        if not source or not open_full_programme(c,row,m,source):continue
        n+=1
        if len(samples)<20:samples.append({'title':str(source.get('title') or '')[:80],'duration':int(source.get('duration') or 0)})
    return n,samples

def programme_extra(c,row,m,source):
    """0.6.114 (Mac-Prüfung 0.6.113 E2: „Extra: Interview mit Lucia Chiarla“ wurde Beitrag einer Sendung „Es geht um
    Luis“ – so heißt ein Film): a clip whose topic is the topic of a recognised film or series (not a Sendung) is an
    extra of that programme, never a new Sendung of the same name."""
    if row['kind']!='other' or row['state']!='pending' or m.get('scan_requested'):return False
    if full_programme(source):return False     # 0.6.116: a whole programme is no extra
    topic=row['topic'] or source.get('topic') or ''
    # news/magazine clips keep joining their Sendung (0.5.80), even when a database knows the Sendung as series
    if not topic or FORMAT_WORDS.search(cleaned(topic)) or key(topic) in FORMAT_GENERIC:return False
    real=c.execute("""SELECT 1 FROM works WHERE topic=? AND id!=? AND state IN ('matched','manual')
        AND (kind='movie' OR (kind='series' AND json_extract(meta,'$.provider') IN ('TMDB','TVDB','IMDb Offline','OMDb'))) LIMIT 1""",
        (topic,row['id'])).fetchone()
    if not real:return False
    name=cleaned(source.get('topic')) or topic
    m.update(kind='other',state='format',episode_verified=False,related_series_title=name,
             reason='Extra zu „'+name+'“ (Interview, Ausschnitt, Trailer); keine vollständige Sendung, wird nicht abgeglichen.')
    c.execute("UPDATE works SET meta=?,state='format',next_try=0 WHERE id=?",(json.dumps(m),row['id']))
    return True

def file_open_clip(c,row,m,source):
    """0.6.113 (Mac-Prüfung 0.6.108, Rückstau-Abfrage: 2.414 Werke der Art 'other' pending mit 0 Versuchen – Trailer,
    Vorschauen, Podcasts, Pressekonferenzen): the recognition never selects clips (CatalogService.pick), so a clip the
    Sendung rules (format_contribution) leave out stayed open for good. Now it ends as extra (trailer/preview) or clip
    (format_grouping 'clip', not 'single': the Einzelsendung recheck must not file it as Folge of a real series).
    Never a user decision or a requested check; „Erneut prüfen“ (prioritize) still checks it on request."""
    if row['kind']!='other' or row['state']!='pending' or m.get('scan_requested'):return False
    title=cleaned(source.get('title'));topic=cleaned(source.get('topic'))
    if TRAILER.search(title) and not full_programme(source):
        if topic:m['related_series_title']=topic
        m.update(kind='other',state='format',episode_verified=False,
                 reason='Trailer/Vorschau'+(' zu „'+topic+'“' if topic else '')+'; keine vollständige Sendung, wird nicht abgeglichen.')
        c.execute("UPDATE works SET meta=?,state='format',next_try=0 WHERE id=?",(json.dumps(m),row['id']))
        return True
    # 0.6.113: not under the Sendung – a podcast of „Rote Rosen“ (1.056 works) would turn into a Folge of the series.
    if topic:m['related_series_title']=topic
    m.update(kind='other',state='format',format_grouping='clip',episode_verified=False,
             reason='Clip (Podcast, Pressekonferenz, Ausschnitt); keine vollständige Sendung, wird nicht abgeglichen.')
    c.execute("UPDATE works SET meta=?,state='format',next_try=0 WHERE id=?",(json.dumps(m),row['id']))
    return True

FILM_TRAILER_LONGEST=600
FILM_SUFFIX_SQL=("""(title LIKE '% - Spielfilm,%' OR title LIKE '% - Fernsehfilm,%' OR title LIKE '% - Dokumentarfilm%'
             OR title LIKE '% - Animationsfilm,%' OR title LIKE '% - Fernsehspiel,%' OR title LIKE '% - Stummfilm,%' OR title LIKE '% - Musikfilm,%'
             OR title LIKE '% – Spielfilm,%' OR title LIKE '% – Fernsehfilm,%' OR title LIKE '% – Dokumentarfilm%')""")
def file_film_trailers(c):
    """0.6.130 (Mac-Prüfung 0.6.129: „Kurzer Prozess – Righteous Kill – Spielfilm, USA 2008“ hat nur ein 3sat-Angebot von
    162 s, ebenso Fight Club, Hamilton): a work named like a 3sat film whose longest offer runs under 10 minutes is the
    trailer of that film – filed as Trailer (kind other, state format) instead of „prüfen“. If a long offer arrives
    later, the work is opened again as film. User decisions, matches and requested checks stay. Returns (filed, reopened, samples)."""
    import metadata
    filed=reopened=0;samples=[]
    for row in c.execute("""SELECT * FROM works WHERE state IN ('pending','retry','review','format') AND kind IN ('movie','unknown','other')
            AND """+FILM_SUFFIX_SQL).fetchall():
        try:m=json.loads(row['meta'] or '{}')
        except (TypeError,ValueError):continue
        if m.get('scan_requested'):continue
        source=film_source(c,row['id'])
        if not source or not metadata.film_suffix_year(source.get('title') or row['title']):continue
        longest=int(source.get('duration') or 0)
        if m.get('film_trailer'):
            if longest>=FILM_SHORTEST and row['state']=='format':
                fresh=seed(source);fresh['reason']='Vollständiger Film eingetroffen; neu prüfen (0.6.130)'
                c.execute("UPDATE works SET title=?,kind=?,show_key=?,meta=?,state='pending',attempts=0,next_try=0 WHERE id=?",
                          (fresh['title'],fresh['kind'],showkey(fresh),json.dumps(fresh),row['id']));reopened+=1
            continue
        if row['state']=='format' or not 0<longest<FILM_TRAILER_LONGEST:continue
        if SHORT_FILM.search(' '.join((str(source.get('title') or ''),str(source.get('topic') or ''),str(source.get('description') or '')[:200]))):continue
        film=metadata.FILM_SUFFIX.sub('',cleaned(source.get('title') or row['title'])).strip(' -–')
        m.update(kind='other',state='format',film_trailer=True,episode_verified=False,related_film_title=film,
                 reason='Trailer zum Film „'+film+'“ (nur ein kurzes Angebot); kein vollständiger Film, wird nicht abgeglichen.')
        c.execute("UPDATE works SET kind='other',meta=?,state='format',next_try=0 WHERE id=?",(json.dumps(m),row['id']))
        filed+=1
        if len(samples)<20:samples.append(str(row['title'])[:80])
    return filed,reopened,samples

def restart_formats(c):set_state(c,'format_cursor',0)

# 0.6.43 (Björn, 20.11.2026, Nachtdiagnose 0.6.40 auf dem MacBook Air): 38,727 offene Werke blieben
# „Noch zuordnen“ (Art unbekannt), 95 % davon Einzelbeiträge von SRF, ARTE, ORF und 3Sat. Der Import
# erkennt die Art nur an Wörtern wie „Spielfilm“, „Serie“ oder „Nachrichten“; die Anbieter (IMDb, TMDB,
# TVDB, Wikidata) kennen Magazinbeiträge, Reportagen und Einzelsendungen nicht. Bisher galten die
# Sendungsregeln nur für Nachrichten-/Magazinwörter, Beiträge unter 10 Minuten und datierte Ausgaben –
# und nur beim Import, wenn die Sendung schon genug Werke hatte. Nach einem Abgleich ohne Treffer wird
# die Art jetzt aus der Sendung bestimmt:
#   Sendung mit mehreren Werken → Ausgabe, Beitrag (< 10 Min.), Teil (nummeriert) oder Folge der Sendung
#   Sendung nur mit diesem Werk oder Sammelrubrik („Dokumentation“, „Kultur - …“) → Einzelsendung
#   ausdrücklicher Filmhinweis (Filmrubrik, „Spielfilm“ im Sendertext, 40–250 Min.) → Film
# Nur Werke, die schon geprüft wurden (attempts>0) und weder Vorschläge noch Anbieterfehler haben;
# nie Benutzerentscheidungen oder angeforderte Prüfungen. „Erneut prüfen“ hebt die Einordnung auf.
UNKNOWN_SWEEP_INTERVAL=6*3600
UNKNOWN_DEFERRABLE={'ARD Mediathek','ZDF Mediathek','OMDb'}
FILM_TOPIC=re.compile(r'(?i)\b(?:film|filme|spielfilm|spielfilme|fernsehfilm|fernsehfilme|kinofilm|kino|cinema|cinéma|movie|movies)\b')
UNKNOWN_GROUPINGS={'edition':'Ausgabe','segment':'Beitrag','part':'Teil','contribution':'Folge','single':'Einzelsendung','movie':'Film'}

def unknown_open_reason(row,m):
    """None if a work of unknown kind may be classified locally, else the reason it waits."""
    hard=unknown_hard_reason(row,m)
    if hard:return hard
    if m.get('suggestions'):return 'suggestions'
    if m.get('metadata_warnings'):return 'warnings'
    return None

def unknown_hard_reason(row,m):
    """Reasons no rule may override: user decision, user request, unchecked, provider still to come."""
    if row['state'] in ('manual','matched','format','identified'):return 'state'
    if m.get('scan_requested') or m.get('live'):return 'requested'
    if not int(row['attempts'] or 0):return 'unchecked'
    if set(m.get('deferred_providers') or [])-UNKNOWN_DEFERRABLE:return 'deferred'
    return None

# 0.6.49 (Diagnose 20.11.2026 abends, M3 Pro): after the 0.6.43 sweep 21,189 works stayed "Art unbekannt",
# 19,113 of them only because of film database suggestions (14,270) or an old provider error (4,756).
# Most suggestions of a magazine contribution are no evidence against its Sendung: a feature film of the
# same name that is 80 minutes longer, a fuzzy title, or the Sendung itself listed several times at IMDb
# ("DOK", "Forum", "Talkabout" – three series of that name, so no automatic choice). Such suggestions are
# set aside, not deleted: they stay in the work (unknown_before) and "Erneut prüfen" brings them back.
# A suggestion that could be right (same title as a film of matching length, another series of exactly
# this title) keeps the work open. Einzelsendungen and films are never decided against a suggestion.
# 0.6.78 (Mac-Prüfung 0.6.77): rev 6 for the Wikidata rule of 0.6.77; without the raise the sweep waited up to
# UNKNOWN_SWEEP_INTERVAL (6 h) after the update, so the check saw no effect within 30 minutes.
UNKNOWN_RULES_REV=9              # 0.6.175: gleichnamige Serien (namesake_sendung), Sendung vorn im Titel unter einer Rubrik (title_sendung), Rubrikname als Serie; 0.6.108: re-pass for 0.6.97 rules (Mac-Prüfung B2: never ran on existing works); 0.6.88: Sendungsvorschlag → Folge; raise when the rules change: the next sweep then runs at once
SENDUNG_GROUPINGS=('edition','segment','part','contribution')
UNKNOWN_SUGGESTION_MIN_WORKS=3   # a Sendung with at least this many works outweighs weak suggestions
UNKNOWN_WARNING_ATTEMPTS=3       # a provider error that came back on this many checks no longer blocks

# 0.6.49 correction (Gegenprobe an einer Kopie von Björns Datenbank, 20.11.2026): "the Sendung itself" set aside
# 5,561 works whose suggestion was the right series – NACHTCAFÉ (IMDb tt0862613), 1 gegen 100, Sag die Wahrheit
# (TVDB with matching episode titles), Teletubbies, frontal. A series suggestion of the Sendung's name is evidence
# for the work, not against it. Only an old namesake whose start lies decades before the broadcast (Top Secret
# 1954, Made in Germany 1963, Arena 1975) or after it is no evidence. In doubt the work stays open.
UNKNOWN_NAMESAKE_YEARS=50

def broadcast_year(source):
    try:return time.localtime(int(source.get('timestamp') or 0)).tm_year if int(source.get('timestamp') or 0)>0 else None
    except (TypeError,ValueError,OverflowError,OSError):return None

def _year(value):
    m=re.search(r'(?<!\d)(18\d\d|19\d\d|20\d\d|210\d)(?!\d)',str(value or ''))
    return int(m.group(1)) if m else None

def suggestion_brief(s):
    """The fields of a suggestion that decide the rule, for the diagnosis (no descriptions or pictures)."""
    if not isinstance(s,dict):return {'invalid':True}
    out={k:s.get(k) for k in ('provider','kind','title','year','reference_id','similarity','confidence','runtime_mismatch',
                               'year_mismatch','episode_verified','season','episode') if s.get(k) not in (None,'',False)}
    if 'title' in out:out['title']=str(out['title'])[:80]
    return out

def old_wikidata_suggestion(s):
    """0.6.77 (Nachtdiagnose 21.11.2026): Wikidata suggestions stored before the film/programme filter of 0.6.58
    ("Malik Harris", "Midge Ure", "Sophie & The Giants", "Großkatzen" as kind movie) held 6.121 works without a
    kind. Without the filter's stamp an "unknown_type" item with only possible confidence is no evidence."""
    return (isinstance(s,dict) and s.get('provider')=='Wikidata' and s.get('evidence_type')=='unknown_type'
            and s.get('confidence')!='high' and not s.get('wikidata_rev'))

def suggestion_weak(s,source,sendung,work_title=''):
    """True if a film database suggestion is no evidence against filing the work under ``sendung``."""
    if not isinstance(s,dict):return True
    if old_wikidata_suggestion(s):return True
    kind=s.get('kind')
    try:similarity=float(s.get('similarity') or 0)
    except (TypeError,ValueError):similarity=0.0
    if kind=='movie' and sendung and work_title and key(s.get('title'))==key(sendung) and key(work_title)!=key(sendung):
        # A film named like the Sendung ("Top Secret!" 1984 for the episodes of "Top Secret"): one film cannot
        # be each of the Sendung's differently titled episodes.
        return True
    if kind=='series':
        # Episode evidence (TVDB/IMDb episode titles, season and episode) is never weak.
        if s.get('episode_verified') or (s.get('season') is not None and s.get('episode') is not None):return False
        # Third Gegenprobe (20.11.2026): Wikidata answers a generic Sendung name with the concept itself
        # ("Reise" Q36875808, "Musik" Q638 for 1,277 works of 3sat), confidence "possible" and no year.
        if s.get('provider')=='Wikidata' and s.get('confidence')!='high' and not _year(s.get('year')):return True
        # Only the Sendung's exact name counts as the Sendung; a fuzzy match is no evidence ("...von oben" →
        # TMDB "3 von oben", similarity 0.889, held 3sat's 2023–2025 "… von oben" films open).
        same=bool(sendung) and key(s.get('title'))==key(sendung)
        if same or similarity>=.985:
            # The Sendung's own name: only a namesake far outside the broadcast period is no evidence.
            year=_year(s.get('year'));aired=broadcast_year(source)
            if year and aired and (year>aired+1 or aired-year>=UNKNOWN_NAMESAKE_YEARS):return True
            return False
        return True
    if kind=='movie':
        if s.get('runtime_mismatch') or s.get('year_mismatch'):return True
        duration=int(source.get('duration') or 0)
        return similarity<.985 and 0<duration<2400
    return similarity<.985

def unknown_recheck_set_aside(c):
    """Once after the 0.6.49 correction: works the first 0.6.49 sweep filed against a suggestion that is no
    longer weak are open again, with their suggestions and their earlier state. Returns the number reopened."""
    if get_state(c,'unknown_set_aside_fix_v0649b'):return 0
    reopened=0;kept=[]
    rows=c.execute("""SELECT * FROM works WHERE state='format' AND kind IN ('series','other')
        AND json_extract(meta,'$.unknown_before.rev')=2 AND json_extract(meta,'$.unknown_before.suggestions') IS NOT NULL""").fetchall()
    for row in rows:
        m=json.loads(row['meta'] or '{}');before=m.get('unknown_before') or {}
        source=best_source(c,row['id']) or {}
        name=m.get('title') if row['kind']=='series' else ''
        work_title=cleaned(source.get('title'))
        weak=[suggestion_weak(x,source,name,work_title) for x in before.get('suggestions') or []]
        if all(weak):
            if len(kept)<25:kept.append({'title':work_title[:80],'sendung':str(name)[:80],'duration':int(source.get('duration') or 0),
                                         'year_aired':broadcast_year(source),'suggestions':[suggestion_brief(x) for x in (before.get('suggestions') or [])[:3]]})
            continue
        restored=restore_unknown(m)
        if not restored:continue
        title,kind,meta=restored
        c.execute("UPDATE works SET title=?,kind=?,show_key='',meta=?,state=?,next_try=0 WHERE id=?",
                  (title,kind,json.dumps(meta),before.get('state') or ('retry' if before.get('metadata_warnings') else 'review'),row['id']))
        c.execute('DELETE FROM episode_queue WHERE work_id=?',(row['id'],))
        reopened+=1
    set_state(c,'unknown_set_aside_fix_v0649b',{'reopened':reopened,'checked':len(rows),'kept':len(rows)-reopened,
                                                 'kept_samples':kept,'at':time.time()})
    return reopened

def unknown_soft_check(row,m,source,grouping,name,topic_works):
    """None if suggestions/provider errors do not stand against ``grouping``, else the reason to wait."""
    suggestions=[x for x in (m.get('suggestions') or []) if x]
    if suggestions:
        if grouping not in SENDUNG_GROUPINGS:
            # Analyse der Datenbankkopie (20.11.2026, 13,004 open works): under a rubric the series lookup asks for
            # the rubric name; Wikidata answers with the concept ("Reise", "Musik", "Wirtschaft", hr-Sinfonieorchester,
            # 4,684 works) and TVDB/TMDB with fuzzy names ("Politik" → "POLITI", "Politika"). Series hits of that
            # kind say nothing about the work itself; an Einzelsendung may be decided against them. A film
            # suggestion still keeps it open (it may be the programme itself).
            # 0.6.175 (Mac-Abfrage: ZDF „Sport“ 306 Werke, IMDb-Serien „Sport“ 2001/2013): eine Serie, die nur so heißt wie
            # die Rubrik selbst, sagt über den Beitrag nichts
            rubric=key(cleaned(source.get('topic')))
            # 0.6.175 (Diagnose V4): unter „ARTE Concert - …“ ein Konzert; TMDB nennt dafür ungenau benannte „Filme“
            # (französische Konzerttitel, Ähnlichkeit 0,86–0,96) – kein Beleg gegen die Einzelsendung
            concert=rubric.startswith('arte concert')
            if grouping=='single' and all(isinstance(x,dict) and ((x.get('kind')=='series' and (suggestion_weak(x,source,'',cleaned(source.get('title')))
                                                                                              or (rubric and key(x.get('title'))==rubric)))
                                                                   or (concert and x.get('kind')=='movie' and float(x.get('similarity') or 0)<.985))
                                          for x in suggestions):
                pass
            else:return 'suggestions_no_sendung'
        elif topic_works<UNKNOWN_SUGGESTION_MIN_WORKS:return 'suggestions_small_sendung'
        elif not all(suggestion_weak(x,source,name,cleaned(source.get('title'))) for x in suggestions):return 'suggestions'
    if m.get('metadata_warnings') and int(row['attempts'] or 0)<UNKNOWN_WARNING_ATTEMPTS and not wikidata_only_warnings(m):return 'warnings'
    return None

def wikidata_only_warnings(m):
    """0.6.89 (Diagnose Pro 22.11.2026: 4.177 ARD works held as „warnings“, the warnings in the log only
    „Wikidata: HTTP 429“ from the rate-limit series of 21.11.): a Wikidata error alone does not hold a work open;
    IMDb Offline, TMDB and TVDB answered, and Wikidata alone never decides a kind."""
    warnings=[str(w) for w in (m.get('metadata_warnings') or [])]
    return bool(warnings) and all(w.startswith('Wikidata:') for w in warnings)

# 0.6.88 (Diagnose Pro 22.11.2026: 4.692 Werke ohne Art „mit Sendungsvorschlag“, SRF 2.215, ARTE.DE 1.451):
# the suggestion that holds the work open is the Sendung itself (exact name, broadcast period). Then the work is a
# Folge of that series: identified with the series' identity, the episode queue looks for the episode.
SENDUNG_SUGGESTION_ORDER=('IMDb Offline','TVDB','TMDB','OMDb','Wikidata')

# 0.6.97 (Mac-Prüfung 0.6.88, nicht bestanden: 74 von 1.223 Werken falsch): Wikidata nannte einzelne Folgen fremder
# Serien („Wahrheit oder Pflicht“ Q50386201, „Zurück zur Natur“ Q62122968, „Verkehrte Welt“, „Die Bruderschaft“,
# „Das Tribunal“ – 61 Werke), IMDb Namensvettern ohne Jahr („Headhunter“ tt24510162, „Lipstick“ tt14445290) und unter
# dem Thema „3sat“ (nur der Sender) einen Namensvetter („Entführt“ tt3625998). Keine dieser Quellen genügt allein.
SENDER_TOPICS={'3sat','ard','zdf','arte','kika','srf','orf','phoenix','dw','br','hr','mdr','ndr','rbb','sr','swr','wdr','one',
               'zdfneo','zdfinfo','tagesschau24','ard-alpha','mediathek','ard mediathek','zdf mediathek','filme im ersten'}

def sender_topic(source):
    """True if the offer's topic only names the broadcaster or its Mediathek (no Sendung)."""
    topic=key(cleaned(source.get('topic')))
    return bool(topic) and (topic in SENDER_TOPICS or topic in PORTAL_TOPICS or topic==key(source.get('channel')))

def sendung_suggestion_ok(x,source):
    """The rules 0.6.97 adds for the chosen suggestion: no Wikidata, a year, a topic that is more than the sender."""
    return (x.get('provider')!='Wikidata' and _year(x.get('year')) is not None and not sender_topic(source))

def sendung_suggestion(m,source,sendung):
    """The series suggestion to identify a work of unknown kind with, or None.

    Only when every suggestion that is no weak evidence (suggestion_weak) is a series with exactly the Sendung's
    name and with a reference, and no database names two different series of that name (namesakes stay open).
    0.6.97: Wikidata suggestions never decide (they stay evidence), the chosen one needs a year, and an offer filed
    only under its sender („3sat“) is never identified this way."""
    if not sendung or not template_topic(sendung) or sender_topic(source):return None
    work_title=cleaned(source.get('title'))
    strong=[x for x in (m.get('suggestions') or []) if isinstance(x,dict) and not suggestion_weak(x,source,sendung,work_title)]
    if not strong:return None
    refs={}
    for x in strong:
        if x.get('kind')!='series' or key(x.get('title'))!=key(sendung) or not x.get('reference_id') or not x.get('provider'):return None
        refs.setdefault(x['provider'],set()).add(str(x['reference_id']))
    if any(len(v)>1 for v in refs.values()):return None
    usable=[x for x in strong if sendung_suggestion_ok(x,source)]
    if not usable:return None
    rank={p:i for i,p in enumerate(SENDUNG_SUGGESTION_ORDER)}
    return sorted(usable,key=lambda x:rank.get(x.get('provider'),len(rank)))[0]

# 0.6.175 (Diagnose Pro 29.11.2026 E1, Mac-Abfrage ohne-art-vorschlaege-0675: 8.416 Werke ohne Art seit einer Woche
# unverändert). Was SRF „Arena“ (290 Werke), „Club“ (265), „DOK“, „1 gegen 100“, „Einstein“, DW „Made in Germany“, ZDF
# „frontal“, „Teletubbies“, ARTE „In Therapie“, „Catastrophe“, „The Paradise“ … festhält, sind gleichnamige Serien: IMDb
# kennt acht Serien „Arena“ (1954 … 2023), fünf „Einstein“, drei „Club“. Keine davon lässt sich automatisch wählen
# (sendung_suggestion: Namensvettern bleiben offen) – aber jede sagt nur: es gibt eine Sendung dieses Namens. Gegen das
# Ablegen als Folge der Sendung des Senders spricht keine. Ab NAMESAKE_MIN_WORKS Werken unter dem Thema wird die Folge
# deshalb unter der Sendung abgelegt, ohne Datenbankkennung; die Vorschläge bleiben in unknown_before („Erneut prüfen“).
# Offen bleibt, was ein Film oder eine andere Serie sein könnte oder eine belegte Folge (Staffel/Folge) hat.
NAMESAKE_MIN_WORKS=10

def topic_median(c,topic,memo):
    """Median duration (s) of the active offers of a topic (up to 400 works), cached per sweep; None if unknown."""
    if topic in memo:return memo[topic]
    values=[]
    for r in c.execute(
        "SELECT json_extract(o.payload,'$.duration') FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1 "
        "WHERE w.topic=? AND json_extract(o.payload,'$.duration')>0 LIMIT 400",(topic,)):
        try:values.append(int(float(r[0])))
        except (TypeError,ValueError):pass
    values=sorted(v for v in values if v>0)
    memo[topic]=values[len(values)//2] if len(values)>=3 else None
    return memo[topic]

NAMESAKE_SPREAD=3.0
NAMESAKE_LONG=60*60
def namesake_sendung(m,source,sendung,topic_works,median=None):
    """True if the only suggestions that hold a work open are series of the Sendung's own name (namesakes).

    0.6.176 (Mac-Prüfung 0.6.175: ORF „History“ mit 89-/94-min-Dokus, ZDF „Panorama“ mit 33-s-Clip neben 95-min-Doku):
    eine Folge dauert ungefähr so lange wie die anderen Werke des Themas (``median`` in s, Faktor NAMESAKE_SPREAD);
    sonst ist das Thema eher eine Rubrik und das Werk bleibt offen."""
    if not sendung or topic_works<NAMESAKE_MIN_WORKS or sender_topic(source):return False
    duration=int(source.get('duration') or 0)
    # 0.6.179 (Mac-Prüfung 0.6.176: DW „Made in Germany“ 118 → 4, „Shift“ 74 → 0, ARTE-Serien-Rubriken → 0 – kürzere oder
    # längere Folgen neben Clips bzw. anderen Serien der Rubrik): nur ein abendfüllendes Werk weit über dem Themen-Median
    # (Dokumentation oder Film unter einem Sendungsnamen) bleibt offen; kürzere Werke sind Folgen oder Clips der Sendung.
    if median and duration>=NAMESAKE_LONG and duration>median*NAMESAKE_SPREAD:return False
    work_title=cleaned(source.get('title'))
    strong=[x for x in (m.get('suggestions') or []) if isinstance(x,dict) and not suggestion_weak(x,source,sendung,work_title)]
    if not strong:return False
    want=key(sendung);exact=False
    import metadata
    numbered=bool(metadata.RUBRIC_SERIES.match(cleaned(source.get('topic'))) and metadata.PART.search(str(source.get('title') or '')))
    for x in strong:
        # eine nummerierte Folge („The Paradise - Staffel 2 (7/8)“) unter einer Serienrubrik ist kein gleichnamiger Film
        if x.get('kind')=='movie' and numbered:continue
        if x.get('kind')!='series':return False
        if x.get('episode_verified') or (x.get('season') is not None and x.get('episode') is not None):return False
        name=key(x.get('title'))
        if name==want:exact=True
        # „Twin Peaks“ neben „Twin Peaks: The Return“: dieselbe Sendung in kürzerer oder längerer Schreibweise
        elif not (name and want and (name.startswith(want+' ') or want.startswith(name+' '))):return False
    return exact

# 0.6.175 (Mac-Abfrage: ARTE.DE „Kino – Rund um den Film“ 318 Werke „Blow up - …“, „Entdeckung der Welt – Kulinarik“
# 225 Werke „Küchen der Welt - …“): unter einer ARTE-Rubrik steht der Name der Sendung vorn im Titel. Nennen die
# Filmdatenbanken eine Serie genau dieses Namens, ist das Werk ein Beitrag dieser Sendung, keine Einzelsendung.
TITLE_SENDUNG=re.compile(r'^(.{3,60}?)\s+[-–]\s+\S')
def title_sendung(m,source):
    """Name of the Sendung at the start of the title, when a database names a series of exactly that name."""
    found=TITLE_SENDUNG.match(cleaned(source.get('title')))
    if not found:return ''
    name=found.group(1).strip()
    import metadata
    if metadata.generic_topic(name) or key(name) in FORMAT_GENERIC or key(name) in TEMPLATE_GENERIC:return ''
    for x in m.get('suggestions') or []:
        if isinstance(x,dict) and x.get('kind')=='series' and key(x.get('title'))==key(name):return name
    return ''

YEAR_CLOSE_REASON='Film: Titel und Laufzeit stimmen, Jahr ein Jahr versetzt (Produktions-/Erscheinungsjahr)'
YEAR_TWO_REASON='Film: Titel exakt und Laufzeit stimmen, Jahr zwei Jahre versetzt (Produktions-/Erscheinungsjahr, 0.6.135)'
def undo_short_year_close(c):
    """0.6.108, once: films matched by the 0.6.97 year rule from a clip (< matching.YEAR_CLOSE_MIN_SECONDS: SRF „Dai,
    domanda!“ „Sport“ 9 min, „Moda“ 10 min) are recognised again from the sender data. Returns [(id,title)]."""
    import matching
    out=[]
    for row in c.execute("SELECT * FROM works WHERE kind='movie' AND state='matched' AND json_extract(meta,'$.reason')=?",(YEAR_CLOSE_REASON,)).fetchall():
        offer=c.execute('SELECT payload FROM offers WHERE work_id=? AND active=1 ORDER BY rank DESC LIMIT 1',(row['id'],)).fetchone()
        if not offer:continue
        source=json.loads(offer[0] or '{}')
        try:duration=float(source.get('duration') or 0)
        except (TypeError,ValueError):duration=0
        if duration>=matching.YEAR_CLOSE_MIN_SECONDS:continue
        fresh=seed(source);fresh['reason']='0.6.108: Kurzclip, kein Film (Jahr-±1-Regel zurückgenommen)';fresh['year_close_undone_v06108']=True
        c.execute("UPDATE works SET title=?,kind=?,year=?,show_key=?,meta=?,state='pending',next_try=0 WHERE id=?",
                  (fresh['title'],fresh['kind'],fresh.get('year'),showkey(fresh),json.dumps(fresh),row['id']))
        out.append((row['id'],row['title']))
    return out

def imdb_runtime(tconst):
    try:
        import imdb_archive
        archive=imdb_archive.ACTIVE
        return archive.movie_runtime(tconst) if archive is not None and hasattr(archive,'movie_runtime') else None
    except Exception:return None

def rematch_movie_suggestions(c,after='',limit=500):
    """0.6.97, once: films „prüfen“ whose stored suggestions the year rule (matching.year_close) now accepts are
    matched. Returns (matched, last id or None)."""
    rows=c.execute("""SELECT * FROM works WHERE id>? AND kind='movie' AND state='review'
        AND json_array_length(meta,'$.suggestions')>0 ORDER BY id LIMIT ?""",(after,limit)).fetchall()
    done=0
    for row in rows:
        m=json.loads(row['meta'] or '{}')
        if m.get('scan_requested'):continue
        offer=c.execute("SELECT json_extract(payload,'$.duration') FROM offers WHERE work_id=? AND active=1 ORDER BY rank DESC LIMIT 1",(row['id'],)).fetchone()
        try:duration=float(offer[0]) if offer and offer[0] else 0
        except (TypeError,ValueError):duration=0
        usable=[dict(x,source_duration_seconds=x.get('source_duration_seconds') or duration) for x in m.get('suggestions') or []
                if isinstance(x,dict) and x.get('kind')=='movie']
        # 0.6.138: suggestions stored before 0.6.138 lack the IMDb runtime of the two-year rule (More than Honey)
        for x in usable:
            if x.get('provider')=='IMDb Offline' and not x.get('imdb_runtime_seconds'):
                runtime=imdb_runtime(x.get('reference_id'))
                if runtime:x['imdb_runtime_seconds']=runtime
        judged=match_meta(m,{'title':row['title']})
        # 0.6.135: stored suggestions get the title-part comparison too (Wallander „… 01 - …“)
        import metadata
        parts=metadata.film_title_parts(metadata.query_title(judged.get('title') or row['title']))
        qmeta=dict(judged,title=metadata.query_title(judged.get('title') or row['title']))
        usable=[metadata.raise_part_similarity(qmeta,x,parts) for x in usable]
        chosen=auto_choice(judged,usable)
        if not chosen or chosen.get('kind')!='movie':continue
        if str(chosen.get('year'))==str(judged.get('year')):chosen.update(state='auto_matched',reason='Titel und Jahr aus dem Sendertitel stimmen überein')
        else:
            try:two=abs(int(chosen.get('year'))-int(judged.get('year')))==2
            except (TypeError,ValueError):two=False
            chosen.update(state='auto_matched',year_close=True,reason=YEAR_TWO_REASON if two else YEAR_CLOSE_REASON)
        save_metadata(c,row['id'],chosen,'matched');done+=1
    return done,(rows[-1]['id'] if rows else None)

def undo_year_two(c):
    """0.6.136, once (only copies that ran 0.6.135; Björn never had it): films matched by the 0.6.135 two-year rule
    that the narrowed rule (IMDb archive, running time within 8 %) no longer accepts – „Black Box“ 2022 → US-Film 2020 –
    are recognised again from the sender data. Returns [(id, title)]."""
    import matching
    out=[]
    for row in c.execute("SELECT * FROM works WHERE kind='movie' AND state='matched' AND json_extract(meta,'$.reason')=?",(YEAR_TWO_REASON,)).fetchall():
        m=json.loads(row['meta'] or '{}')
        source=film_source(c,row['id'])
        if not source:continue
        judged=match_meta({'title':source.get('title'),'kind':'movie'},source)
        cand=dict(m,source_duration_seconds=m.get('source_duration_seconds') or source.get('duration'))
        if matching.year_close(judged,cand):continue
        fresh=seed(source);fresh['reason']='0.6.136: Jahr zwei Jahre versetzt ohne passende IMDb-Laufzeit, neu prüfen'
        c.execute("UPDATE works SET title=?,kind=?,show_key=?,meta=?,state='pending',attempts=0,next_try=0 WHERE id=?",
                  (fresh['title'],fresh['kind'],showkey(fresh),json.dumps(fresh),row['id']))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(row['id'],))
        out.append((row['id'],str(source.get('title') or '')[:80]))
    return out

def sender_reihe_film_works(c):
    """0.6.331: offene Filme, deren gespeicherter Vorschlag die Sendereihe von der Senderseite ist und nur an „Medienart
    widerspricht der Quelle“ scheiterte – matching.sender_reihe_for_film lässt sie jetzt zu. Einmal neu suchen."""
    import matching
    out=[]
    for wid,meta in c.execute("""SELECT id,meta FROM works WHERE kind='movie' AND state IN ('review','retry') AND json_valid(meta)
            AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0 AND meta LIKE '%Sendereihe laut%'"""):
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        for s in m.get('suggestions') or []:
            if not isinstance(s,dict) or s.get('plausibility_issues')!=['Medienart widerspricht der Quelle']:continue
            if matching.sender_reihe_for_film(m,dict(s,evidence_type='broadcaster_page')):out.append(wid);break
    return out

def duplicate_provider_works(c):
    """0.6.326: offene Werke, deren gespeicherte Vorschläge matching.duplicate_provider_choice jetzt entscheiden könnte (ein
    Anbieter führt die Sendung doppelt, ein anderer eindeutig, alle mit bestätigter Folge) – einmal neu suchen."""
    import matching
    out=[]
    for wid,meta in c.execute("""SELECT id,meta FROM works WHERE state='review' AND kind IN ('series','unknown') AND json_valid(meta)
            AND json_type(meta,'$.suggestions')='array' AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0""").fetchall():
        good=[x for x in json.loads(meta).get('suggestions') or [] if isinstance(x,dict) and not x.get('plausibility_issues')
              and x.get('kind')=='series' and x.get('episode_verified')]
        # gespeicherte Vorschläge tragen nicht immer Staffel/Folge – hier zählt nur die Form, entschieden wird bei der neuen Suche
        refs={}
        for x in good:refs.setdefault(x.get('provider'),set()).add(str(x.get('reference_id')))
        if any(len(v)>1 for v in refs.values()) and any(len(v)==1 for v in refs.values()):out.append(wid)
    return out

def query_noise_works(c,changed=None):
    """0.6.175: ids of open films/unknown works the new search-title rules search differently (searched again once).
    0.6.322: ``changed`` = Prüfung einer späteren Regelrunde (metadata.query_noise_v06322)."""
    import metadata
    rows=c.execute("""SELECT id,title FROM works WHERE kind IN ('movie','unknown') AND state IN ('review','retry')
        AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0""").fetchall()
    changed=changed or metadata.query_noise_v06175
    return [r[0] for r in rows if changed(r[1])]

# 0.6.177 (Diagnose Pro 29.11.2026, Probelauf probe_0675 Teil C: 370 ARD-Filme „prüfen“ sind Folgen einer IMDb-Serie –
# „Bretonisches Gold – Kommissar Dupin“, „Der Geheimcode – Harter Brocken“, „Hotel Heidelberg – Kommen und Gehen“,
# „Die Zweitgeborenen (9) - Daheim in den Bergen“): eine Fernsehfilmreihe steht bei IMDb als Serie mit dem Film als
# Folge. Findet sich ohne bestätigten Film genau EINE belegte Folge (Reihe und Folgentitel exakt, beide Reihenfolgen),
# wird das Werk diese Folge; als Reihenfilm (mark_series_films) bleibt es unter Filme und steht zugleich in der Reihe.
REIHE_SPLIT=re.compile(r'\s+[–|-]\s+')
# 0.6.184 (Diagnose Pro 29.11.2026 nachmittags, R2: 381 Reihenfilme „später erneut“, dieselben Reihen in anderer
# Schreibweise erkannt): „Daheim in den Bergen: Alte Pfade – Neue Wege“ (Reihe vor dem Doppelpunkt), „Donna Leon 82) –
# Venezianische Scharade“ (Tippfehler im Sendertitel), „Offene Rechnungen – Mankells Wallander“ (Vorsatz „Mankells“),
# „Maria Wern, Kripo Gotland - Eine andere Welt“ (Komma-Zusatz). Die Belegregel bleibt: genau EINE IMDb-Folge mit
# exaktem Folgentitel unter exaktem Reihennamen.
REIHE_STRAY=re.compile(r'\s*\(?\s*\d{1,3}\s*\)\s*$')
REIHE_POSSESSIVE=re.compile(r'^([A-ZÄÖÜ][a-zäöüß]{3,}s)\s+(\S.{2,})$')
REIHE_NOT_POSSESSIVE=frozenset('eines keines meines alles altes neues gutes böses gross großes kleines letztes erstes anders bis'.split())
def reihe_names(name):
    """The Reihe name and its spelling variants (stray number, comma addition, possessive author prefix)."""
    out=[]
    for value in (name,REIHE_STRAY.sub('',name).strip()):
        for cut in (value,value.split(',')[0].strip()):
            if len(cut)>=3 and cut not in out:out.append(cut)
    for value in list(out):
        m=REIHE_POSSESSIVE.match(value)
        if m and not m.group(1).endswith('es') and m.group(1).casefold() not in REIHE_NOT_POSSESSIVE and m.group(2) not in out:out.append(m.group(2))
    return out
def reihe_pairs(title):
    """(Reihe, Folge) pairs a film title can name: „A – B“ both ways, „Reihe: Folge“, each with the name variants."""
    import metadata
    text=metadata.query_title(title or '')
    raw=[]
    parts=[x.strip() for x in REIHE_SPLIT.split(text) if x.strip()]
    if len(parts)==2:raw+=[(parts[1],parts[0]),(parts[0],parts[1])]
    head,sep,tail=text.partition(': ')
    if sep and head.strip() and tail.strip() and ': ' not in tail:raw.append((head.strip(),tail.strip()))
    out=[]
    for series,ep in raw:
        ep=REIHE_STRAY.sub('',ep).strip() or ep
        for name in reihe_names(series):
            if (name,ep) not in out:out.append((name,ep))
    return out
REIHE_ORIGINAL_HEAD=re.compile(r'^\s*[^().!?]{3,80}?\b(?:19|20)\d\d\s*\(([^()]{5,140})\)')
def reihe_original_episode(description):
    """The original episode title from a description head „Gattung Land Jahr (Originalreihe - Originalfolge)“, else None."""
    hit=REIHE_ORIGINAL_HEAD.match(str(description or ''))
    if not hit:return None
    head,sep,ep=hit.group(1).rpartition(' - ')
    ep=ep.strip()
    return ep if sep and len(head.strip())>=3 and len(ep)>=3 else None
REIHE_COUNTRY_TAIL=re.compile(r"\s*\(\s*[^\W\d_][^\W\d_' -]{2,28}\)\s*$")
# 0.6.369 (PROBE-06369: „(mit Untertitel)“, „(Originalversion …)“, „(Staffel 2018, Folge 3)“): jede Schlussklammer
REIHE_ANY_TAIL=re.compile(r"(?:\s*\([^()]{2,60}\))+\s*$")
REIHE_COUNT_TAIL=re.compile(r'(?i)\s*\((?:[\s,]*(?:Staffel|Folge|Episode|Teil)(?:\s*\d+(?:\s*/\s*\d+)?)?)+[\s,]*\)?\s*$')
REIHE_PART_NUMBER=re.compile(r'(?i)\b(?:Folge|Teil|Episode)\s*(\d{1,3})\b|\((\d{1,2})\s*/\s*\d{1,2}\)')
def reihe_part_number(title):
    found=REIHE_PART_NUMBER.findall(str(title or ''))
    return int(found[-1][0] or found[-1][1]) if found else None
def reihe_part_twins(c,wid,title):
    """0.6.379 (Air-Diagnose 0.6.375 A1: „Abenteuer Alpen – Die Skitour des Lebens (Staffel 2018, Folge 1/2/3)“ – alle drei
    Teile bekamen dieselbe IMDb-Folge S1/E1): True, wenn in derselben Sendung ein anderes Werk mit aktivem Angebot denselben
    Titel mit einer ANDEREN Teilnummer trägt. Dann führt der Sender mehrere Teile unter einem Folgetitel, die Datenbank nur
    eine Folge – der Titel allein belegt für keinen der Teile etwas."""
    import metadata
    own=reihe_part_number(title)
    if own is None:return False
    plain=lambda t:key(REIHE_ANY_TAIL.sub('',metadata.query_title(str(t or ''))))
    base=plain(title)
    row=c.execute('SELECT show_key FROM works WHERE id=?',(wid,)).fetchone()
    if not base or not row or not row[0]:return False
    for (other,) in c.execute("""SELECT json_extract(o.payload,'$.title') FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1
            WHERE w.show_key=? AND w.id!=? LIMIT 5000""",(row[0],wid)):
        n=reihe_part_number(other)
        if n is not None and n!=own and plain(other)==base:return True
    return False
def reihe_episode(m,source,strict=False):
    """(meta, candidate) of the one IMDb episode a film „Folge – Reihe“ is, or None.
    0.6.365 ``strict`` (BEFUND-06364: „Galapagos - Verstecktes Paradies“, „Mordshunger … : Der Heiler“ – Art unbekannt, der
    Beleg wurde nie versucht): auch für Art „unbekannt“, dann NUR der strenge Beleg (genau eine IMDb-Folge mit genau
    diesem Titel unter genau dieser Reihe), keine ungeprüfte Reihe, kein Filmeintrag der Reihe."""
    import imdb_archive,matching,metadata
    if (m or {}).get('kind') not in (('movie','unknown','series') if strict else ('movie',)) or not getattr(imdb_archive.ACTIVE,'updated',0):return None
    source=source or {}
    if m.get('kind')=='series':
        # 0.6.369 (PROBE-06369 Gruppe 4: 23 offene Serienwerke „Reihe – Folge“ mit Reihe UND Folge im Archiv – „Wahnsinn am
        # Everest – Die Sherpas (Staffel 8, Folge 4)“, „Geheimnisse des BND: Braune Schatten (S01/E01)“): bei Art Serie
        # steht im Werk schon das Thema als Titel; gelesen wird der Angebotstitel. Die Zählung des Senders zählt nicht.
        m=dict(m,title=metadata.query_title(source.get('title') or '') or m.get('title'))
    # 0.6.360 (BEFUND-06359: „Junge Liebe · Der Ranger (5)“, „Tod einer Nonne – Die Diplomatin in Rom“ unter Sendung „Die
    # Diplomatin“ – IMDb führt sie als Folgen der Serie): „·“ trennt, und die Sendung ist zusätzlich Reihe. Die Sendung
    # zählt nur für den strengen Beleg (genau eine IMDb-Folge mit exaktem Titel), nicht für die ungeprüfte Reihe unten.
    base=reihe_pairs(REIHE_DOT.sub(' – ',str(m.get('title') or '')))
    pairs=base+[p for p in reihe_title_pairs(m.get('title'),source.get('topic')) if p not in base]
    if strict:
        # 0.6.369 (PROBE-06369: „Die Kanarischen Inseln - Teneriffa - Im Reich des Feuers“, Thema „Dokumentationen“): drei
        # Teile ohne Reihen-Thema – der erste Teil (oder die ersten zwei) ist die Reihe. Nur für den strengen Beleg.
        parts=[x.strip() for x in REIHE_SPLIT.split(REIHE_DOT.sub(' – ',str(m.get('title') or ''))) if x.strip()]
        if len(parts)==3:
            for p in ((parts[0],parts[1]+' - '+parts[2]),(parts[0]+' - '+parts[1],parts[2]),(parts[0],parts[2])):
                if p not in pairs:pairs.append(p)
    if not pairs:return None
    # 0.6.364 (BEFUND-06363/PROBE-06364: Brokenwood „Mörderische Seiten“ – IMDb führt die Folge nur als „A Real Page
    # Turner“; die ARD nennt den Originaltitel im Kopf der Beschreibung „Spielfilm Neuseeland 2019 (Brokenwood Mysteries -
    # A Real Page Turner)“): die Originalfolge aus genau dieser Klammerform zählt zusätzlich als Folgetitel der schon
    # genannten Reihen – nur für den strengen Beleg. Freie Suche im Beschreibungstext traf 8 von 15 falsch → nicht gebaut.
    # 0.6.365 (BEFUND-06364 H1: die Kachel hieß „… – A Real Page Turner“, die Suche nach „Mörderische Seiten“ fand die Folge
    # nicht mehr): ``shown`` merkt den Folgetitel des Angebots zu jeder zusätzlichen Lesart – er bleibt der gezeigte Titel
    shown={}
    original=reihe_original_episode(source.get('description'))
    if original:
        for series,ep in list(pairs):
            if (series,original) not in pairs:pairs.append((series,original));shown[(series,original)]=ep
    # 0.6.365 (BEFUND-06364: „Jardins d'ici et d'ailleurs - Villa d'Este (Italie)“, „… La Roche Guyon (France)“ – IMDb führt
    # die Folge ohne den Länderzusatz): Folgetitel ohne die Schlussklammer aus Wörtern als zweite Lesart, nur strenger Beleg
    for series,ep in list(pairs):
        bare=(REIHE_ANY_TAIL if strict else REIHE_COUNTRY_TAIL).sub('',ep).strip()
        if bare!=ep and len(bare)>=4 and (series,bare) not in pairs:pairs.append((series,bare));shown[(series,bare)]=shown.get((series,ep),ep)
    # 0.6.380 (BEFUND-06379: „Abenteuer Alpen – Die Skitour des Lebens (Staffel 2018, Folge 2)“ – IMDb führt die Teile als „Die
    # Skitour des Lebens 2“/„… 3“): Folgetitel + Teilnummer des Senders als weitere Lesart, nur strenger Beleg. Trifft sie,
    # zählt nur sie (der Titel ohne Nummer ist dann Teil 1).
    numbered=set();part=reihe_part_number(source.get('title')) if strict else None
    if part and part>=2:
        for series,ep in list(pairs):
            bare=REIHE_ANY_TAIL.sub('',REIHE_COUNT_TAIL.sub('',ep)).strip();p=(series,'%s %d'%(bare,part))
            if len(bare)>=4 and not re.search(r'\d\s*$',bare) and p not in pairs:
                pairs.append(p);numbered.add(p);shown[p]='%s (%d)'%(bare,part)
    row={'title':m.get('title'),'topic':source.get('topic') or '','duration':int(source.get('duration') or 0) or None,
         'timestamp':source.get('timestamp'),'source_title':source.get('title') or ''}
    found={};by_number=set()
    for series,ep in pairs:
        if len(series)<3 or len(ep)<2 or metadata.generic_topic(series) or key(series) in FORMAT_GENERIC:continue
        meta=dict(m,kind='series',title=series,episode_title=ep,season=None,episode=None,year=None)
        for cand in imdb_archive.ACTIVE.candidates(row,meta):
            if cand.get('episode_verified') and matching.verified(meta,cand):
                keep=shown.get((series,ep))
                # 0.6.379 (Air-Diagnose 0.6.375 T2: „Das Heli-Business (, Folge)“, „… (Staffel 2018, Folge)“): der Rest der
                # Zählung des Senders gehört nicht in den gezeigten Folgetitel
                tidy=REIHE_COUNT_TAIL.sub('',keep or ep).strip()
                if tidy and tidy!=(keep or ep):keep=tidy
                # 0.6.366 (BEFUND-06365: im Werk stand weiter „A Real Page Turner“): auch der Kandidat trägt den Folgetitel des Angebots
                spot=(cand.get('reference_id'),cand.get('season'),cand.get('episode'))
                if (series,ep) in numbered:by_number.add(spot);cand=dict(cand,reihe_part_numbered=True)
                found.setdefault(spot,(dict(meta,episode_title=keep or ep),dict(cand,episode_title=keep) if keep else cand))
    if by_number:found={k:v for k,v in found.items() if k in by_number}
    if strict:
        if len(found)!=1:return None
        meta,cand=next(iter(found.values()))
        if m.get('kind')=='series':
            # 0.6.370 (BEFUND-06369: Weltspiegel, Literaturclub, „daten der woche“ – die Sendung selbst bekam über EINE
            # Folge eine andere Kennung): der Beleg gilt bei Art Serie nur für eine Reihe, die NICHT das Thema ist
            # („Abenteuer Alpen“ unter „DOK“); die Sendung des Themas behält, was sie hat. Das Werk steht dann für sich
            # (reihe_solo): seine Kennung geht nie auf das Thema, die Vorlage oder Geschwister über.
            if key(source.get('topic')) in (key(meta.get('title')),key(cand.get('title'))):return None
            return meta,dict(cand,reihe_episode=True,reihe_solo=True)
        return (meta,dict(cand,reihe_episode=True)) if m.get('kind')=='unknown' else _reihe_result(m,meta,cand)
    if not found:
        # 0.6.190 (Probe 06188 A): „Der Prag-Krimi: Wasserleiche“ (IMDb-Folge heißt „Der Prag-Krimi - Wasserleiche“),
        # „Blutiger Schnee (1) – Mordach“ (IMDb „Blutiger Schnee – Teil 1“), dann Reihe ohne passenden Folgentitel
        # („Offene Rechnungen – Mankells Wallander“, „Maria Wern, Kripo Gotland – Totenwache“: IMDb kennt nur die
        # schwedischen Folgentitel) → erkannt als Reihenfilm dieser Reihe, Folge ungeprüft
        return _reihe_extended(m,row,base) if base else None
    if len(found)!=1:return None
    meta,cand=next(iter(found.values()))
    return _reihe_result(m,meta,cand)

# 0.6.193 (Mac-Prüfung 0.6.192: „Largo Winch: Die Burma Verschwörung – Spielfilm“, „Homo Sapiens – Dokumentarfilm von
# Nikolaus Geyrhalter“, „Ein Schloss am Wörthersee – Der Film – Kinofilm, Österreich 1992“ als Folge einer Serie): ein Titel,
# der sich selbst Film nennt, ist kein ungeprüfter Reihenfilm
REIHE_FILM_MARK=re.compile(r'(?i)\b(?:spielfilm|kinofilm|dokumentarfilm|der film)\b')
REIHE_PART=re.compile(r'\(\s*0?(\d{1,2})\s*(?:/\s*0?\d{1,2}\s*)?\)')
REIHE_SERIES_MIN_SECONDS=40*60   # 0.6.192: 40 statt 50 min (Maria Wern 45 min bei IMDb)
# Fassungsangaben sind weder Reihe noch Folge („Pakt der Wölfe – Director's Cut“, „Apocalypse Now – Final Cut“)
REIHE_EDITION=re.compile(r"(?i)\b(?:director'?s cut|final cut|extended|redux|kinofassung|langfassung|fassung|originalversion|"
                         r"audiodeskription|untertitel|omu|ov|remastered|restaurierte?)\b")
def _reihe_result(m,meta,cand):
    # 0.6.180 (Mac-Prüfung 0.6.177: Hotel Heidelberg 11 → 1 unter Filme, alle „… – Kommissar Dupin“ weg): der Reihenfilm
    # trägt seinen Filmeintrag gleich mit (Björn 26.11.: einzeln unter Filme UND in der Reihe); mark_series_films behält ihn
    import metadata as _md
    year=m.get('year') or _md.film_suffix_year(m.get('title'))
    return meta,dict(cand,reihe_episode=True,series_film=1,series_film_title=series_film_name(meta['title'],meta['episode_title'])[:200],
                     series_film_year=year if isinstance(year,int) and not isinstance(year,bool) else None)

def _reihe_ep_is_film(archive,ep,duration,series_runtime=0):
    """0.6.193 (Mac-Prüfung 0.6.192: „Edgar Wallace: Der Zinker“ (1963) → Serie „The Edgar Wallace Mystery Theatre“,
    „Largo Winch: Die Burma Verschwörung“ → Serie „Largo Winch“): der Folgenteil ist bei IMDb ein Kinofilm gleichen Namens
    mit passender Laufzeit (±15 %) – dann ist es dieser Film, keine Folge einer Reihe."""
    if not ep or not duration:return False
    # 0.6.198 (Probe 06198: „Eifersucht – Mankells Wallander“, „Inspector Mathias – Mord in Wales: Treibjagd“, „Gefahr im
    # Verzug – Der Kroatien-Krimi“ offen – irgendein Kinofilm „Eifersucht“ passt immer): passt die Laufzeit der Reihe zum Film
    # (±25 %), ist es eine Folge der Reihe; nur sonst entscheidet der gleichnamige Kinofilm
    if series_runtime and abs(series_runtime-duration)<=duration*.25:return False
    import imdb_archive
    name=imdb_archive.norm(ep)
    rows=archive._lookup("SELECT DISTINCT b.runtimeMinutes FROM names n JOIN title_basics b ON b.tconst=n.tconst WHERE n.name=? AND b.titleType='movie'",
                         (name,),('reihe_ep_film',name))
    return any(r[0] and abs(r[0]*60-duration)<=duration*.15 for r in rows)

def _reihe_extended(m,row,pairs):
    """0.6.190: (meta, candidate) by series-name + episode name, by part number, or the Reihe alone (unverified); else None."""
    import imdb_archive,metadata
    archive=imdb_archive.ACTIVE;norm=imdb_archive.norm
    part=REIHE_PART.search(str(m.get('title') or ''))
    k=int(part.group(1)) if part else None
    found={};series_only={};seen=[];readings={}
    topic_key=key(str(row.get('topic') or ''))
    for series,ep in pairs:
        if len(series)<3 or len(ep)<2 or metadata.generic_topic(series) or key(series) in FORMAT_GENERIC:continue
        if REIHE_EDITION.search(series) or REIHE_EDITION.search(ep):continue
        meta=dict(m,kind='series',title=series,episode_title=ep,season=None,episode=None,year=None)
        cands=[c for c in archive.candidates(row,meta) if c.get('kind')=='series']
        if len(cands)>1 and topic_key and topic_key in {key(n) for n in reihe_names(series)}:
            # 0.6.194 (Mac-Prüfung 0.6.193: „Sherlock – Das letzte Problem“ unter Thema „Sherlock“ blieb offen – drei Reihen
            # „Sherlock“): nennt das Thema die Reihe, gilt unter gleichnamigen die eine mit Folgen und passender Laufzeit (±25 %)
            duration=row.get('duration') or 0
            fit=[c for c in cands if duration and c.get('reference_runtime_seconds')
                 and abs(c['reference_runtime_seconds']-duration)<=duration*.25 and archive.has_episodes(c.get('reference_id'))]
            if len(fit)==1:cands=fit
        if cands:seen.append('%s:%d:%s'%(series[:40],len(cands),','.join(str((c.get('reference_runtime_seconds') or 0)//60) for c in cands[:3])))
        if len(cands)!=1:continue                     # nur ein eindeutiger Reihenname
        cand=cands[0];sid=cand.get('reference_id')
        eps=archive._lookup('SELECT DISTINCT e.tconst,e.seasonNumber,e.episodeNumber FROM names n JOIN title_episode e ON e.tconst=n.tconst WHERE n.name=? AND e.parentTconst=? LIMIT 3',
                            (norm(series+' '+ep),sid),('reihe_combined',norm(series+' '+ep),sid))
        how='Reihe und Folge als ein IMDb-Folgentitel'
        if not eps and k:
            start=norm(ep)
            rows=archive._lookup('SELECT DISTINCT e.tconst,e.seasonNumber,e.episodeNumber,n.name FROM names n JOIN title_episode e ON e.tconst=n.tconst WHERE n.name>? AND n.name<? AND e.parentTconst=? LIMIT 40',
                                 (start+' ',start+' \uffff',sid),('reihe_prefix',start,sid))
            hit={}
            for r in rows:
                rest=r['name'][len(start):].split()
                digits=[t for t in rest if t.isdigit()]
                if digits==[str(k)]:hit[r['tconst']]=r
            eps=list(hit.values());how='Folgentitel mit Teil %d'%k
        if len(eps)==1 and eps[0]['episodeNumber']:
            e=eps[0]
            found.setdefault(e['tconst'],(meta,dict(cand,season=e['seasonNumber'],episode=e['episodeNumber'],episode_verified=True,
                                                    episode_reference_id=e['tconst'],episode_title=ep,
                                                    reason='IMDb-Folge eindeutig (%s)'%how)))
        elif not eps and archive.has_episodes(sid):
            # 0.6.191 (Mac-Prüfung 0.6.190: „Das Sacher – In bester Gesellschaft (1/2)“ → „Symphonie“ 1986, ohne Folgen):
            # nur eine Reihe, die IMDb mit Folgen führt
            series_only.setdefault(sid,(meta,cand))
            # 0.6.202 (Probe 06198 B: „Brokenwood - Mord in Neuseeland: Im Freien Fall“ unter Thema „Brokenwood – Mord in
            # Neuseeland“ offen als thema_andere_reihe – dieselbe Reihe auch als „Brokenwood“ gefunden, nur diese Lesart blieb)
            readings.setdefault(sid,[]).append((meta,cand))
    if len(found)==1:
        meta,cand=next(iter(found.values()))
        return _reihe_result(m,meta,cand)
    why=''
    duration=row.get('duration') or 0
    topic=str(row.get('topic') or '')
    if series_only and topic and any(key(topic) in {key(n) for n in reihe_names(series)} for series,_ in pairs):
        # 0.6.193 (Mac-Prüfung 0.6.192: „Frischer Wind (1) – Schule am Meer“ unter Thema „Schule am Meer“ → Reihe „Frischer
        # Wind“; „Studio 6 – Ein Fall für Annika Bengtzon“ → „Studio 6“; „Sherlock – Das letzte Problem“ → Miniserie „Das
        # letzte Problem“): nennt das Sender-Thema eine Seite des Titels, ist nur diese Seite die Reihe
        named={k for n in reihe_names(topic) for k in (key(n),)}
        # 0.6.203 (BEFUND-06202: zwei Kacheln „Brokenwood“ 28 / „Brokenwood – Mord in Neuseeland“ 9, gleiche Kennung): der
        # Kandidat (Name der Reihe) bleibt der der ersten Lesart, nur der Folgentitel kommt aus der Lesart, die das Thema nennt
        kept={}
        for sid in series_only:
            named_reading=next((v for v in readings.get(sid,[series_only[sid]]) if key(v[0]['title']) in named),None)
            if named_reading is None:continue
            first=series_only[sid]
            ep=named_reading[0]['episode_title']
            kept[sid]=(dict(first[0],episode_title=ep),dict(first[1],episode_title=ep))
        series_only=kept
        if not series_only and not found:why='thema_andere_reihe'
    if len(series_only)>1 and duration:
        # 0.6.192 (Mac-Prüfung 0.6.191: „Mörder ohne Gesicht – Kommissar Wallander“ → Reihe „Kommissar Wallander“ 90 min und
        # gleichnamige Miniserie „Mörder ohne Gesicht“ 208 min): es gilt die eine Reihe, deren Laufzeit zum Film passt (±25 %)
        fitting={sid:v for sid,v in series_only.items()
                 if v[1].get('reference_runtime_seconds') and abs(v[1]['reference_runtime_seconds']-duration)<=duration*.25}
        if len(fitting)==1:series_only=fitting
    if why:pass
    elif found:why='mehrere_folgen'
    elif len(series_only)!=1:why='reihe_%d'%len(series_only)
    elif REIHE_FILM_MARK.search('%s %s'%(m.get('title') or '',row.get('source_title') or '')):why='film_angabe'
    else:
        meta,cand=next(iter(series_only.values()))
        runtime=cand.get('reference_runtime_seconds') or 0
        # 0.6.192 („Maria Wern, Kripo Gotland“ IMDb 45 min – in Deutschland als 90-min-Filme; „Die Inselärztin“ ohne
        # Laufzeit): Reihen ab 40 min, ohne IMDb-Laufzeit nur mit mehrwortigem Namen
        if duration<3600:why='film_kurz'
        elif runtime and runtime<REIHE_SERIES_MIN_SECONDS:why='reihe_kurz'
        elif not runtime and len(meta['title'].split())<2:why='reihe_ohne_laufzeit'
        elif len(meta['title'])<6:why='name_kurz'
        elif _reihe_ep_is_film(archive,meta.get('episode_title'),duration,runtime):why='folge_ist_film'
        # 0.6.194 (Mac-Prüfung 0.6.193: „Steve McQueen – Król luzu“ → Miniserie „Steve McQueen“ ohne Jahr mit 1 Folge):
        # eine Reihe hat mindestens zwei IMDb-Folgen
        elif len(archive._lookup('SELECT tconst FROM title_episode WHERE parentTconst=? LIMIT 2',(cand.get('reference_id'),),
                                 ('reihe_two_episodes',cand.get('reference_id'))))<2:why='reihe_eine_folge'
    if why:
        if seen:
            # 0.6.191 (Mac-Prüfung 0.6.190: „Mörder ohne Gesicht – Kommissar Wallander“, „Maria Wern, Kripo Gotland –
            # Totenwache“ offen, Ursache aus der Cloud nicht erkennbar): Grund im Protokoll
            try:
                import diagnostics
                diagnostics.event('catalog_reihe_open',title=str(m.get('title') or '')[:90],why=why,
                                  duration_min=int((row.get('duration') or 0)//60),series=seen[:4])
            except Exception:pass
        return None
    meta,out=_reihe_result(m,meta,dict(cand,season=None,episode=None,episode_verified=False,episode_reference_id=None,
                                         reason='Reihe „%s“ eindeutig; Folge bei IMDb nicht unter diesem Titel'%meta['title']))
    out['reihe_unverified']=True
    return meta,out

# 0.6.183 (Mac-Abfrage 29.11.2026: „Der Usedom-Krimi“ zweimal unter Serien – „Engelmacher (3)“ hing an der ARD-Kennung der
# Reihe mit eigenem Jahr, 27 Reihenfilme an tt7845932): trägt eine Reihe desselben Namens und Themas schon eine
# Datenbank-Kennung (IMDb, TVDB, TMDB), wird ein Werk, für das nur die Sender-Kennung spricht, ihr Teil (erkannt, die
# Folge bleibt ungeprüft) statt einer zweiten Reihe.
DATABASE_SERIES_PROVIDERS=('IMDb Offline','TVDB','TMDB','OMDb')
def topic_database_series(c,title,topic):
    """meta of the matched series of this name and topic with a database identity (most works), else None."""
    if not title or not topic:return None
    marks=','.join('?'*len(DATABASE_SERIES_PROVIDERS))
    row=c.execute("""SELECT meta,COUNT(*) n FROM works WHERE kind='series' AND topic=? AND state IN ('matched','manual')
        AND json_valid(meta) AND json_extract(meta,'$.provider') IN (%s) GROUP BY json_extract(meta,'$.reference_id')
        ORDER BY n DESC LIMIT 2"""%marks,(topic,*DATABASE_SERIES_PROVIDERS)).fetchall()
    if len(row)!=1:return None
    m=json.loads(row[0][0])
    return m if key(m.get('title'))==key(title) else None

def prefer_database_series(c,recognized,source,verified_ok=False):
    """A sender-only series identity (ARD/ZDF Mediathek) joins the database series of the same name and topic.
    Returns the adjusted candidate (episode unverified) or None when nothing changes."""
    import broadcaster
    if not recognized or recognized.get('kind')!='series' or recognized.get('provider') not in broadcaster.PROVIDERS:return None
    # 0.6.192 (Mac-Prüfung 0.6.191: Serien matched 33.895 → 33.831 – PUR+, Werkel-Ferkel, logo!, Leschs Kosmos …): eine vom
    # Sender eindeutig bestätigte Folge bleibt, wie sie ist; nur ungeprüfte Sender-Werke treten der Datenbank-Reihe bei
    # (verified_ok: der Dienst lässt eine neu bestätigte Folge nur beitreten, wenn IMDb die Folge in der Reihe bestätigt)
    if recognized.get('episode_verified') and not verified_ok:return None
    found=topic_database_series(c,recognized.get('title'),(source or {}).get('topic'))
    if not found:return None
    out=dict(recognized)
    for k in ('title','year','provider','reference_id','poster','genres','genre_source','show_description','reference_runtime_seconds'):
        if k in found:out[k]=found[k]
    out.update(season=None,episode=None,episode_verified=False,episode_reference_id=None,
               reason='Reihe mit Datenbank-Kennung (%s); Folge ungeprüft'%found.get('reference_id'))
    return out

SENDER_MAJORITY_MIN=5
def topic_sender_series(c,title,topic):
    """0.6.197: (meta, works) of the one sender series (ARD/ZDF Mediathek identity) of this name and topic, else None."""
    import broadcaster
    if not title or not topic:return None
    rows=c.execute("""SELECT meta,COUNT(*) n FROM works WHERE kind='series' AND topic=? AND state IN ('matched','identified','manual')
        AND json_valid(meta) AND json_extract(meta,'$.provider') IN (%s) GROUP BY json_extract(meta,'$.reference_id')
        ORDER BY n DESC LIMIT 2"""%','.join('?'*len(broadcaster.PROVIDERS)),(topic,*broadcaster.PROVIDERS)).fetchall()
    if len(rows)!=1 or rows[0][1]<SENDER_MAJORITY_MIN:return None
    m=json.loads(rows[0][0])
    return (m,rows[0][1]) if key(m.get('title'))==key(title) else None

def _imdb_series_without_episodes(recognized):
    import imdb_archive
    archive=imdb_archive.ACTIVE
    ref=str(recognized.get('reference_id') or '')
    if recognized.get('provider')!='IMDb Offline' or not ref.startswith('tt') or not getattr(archive,'updated',0):return False
    try:return not archive.has_episodes(ref)
    except Exception:return False

def prefer_sender_series(c,recognized,source):
    """0.6.197 (Mac-Probe Henke’s Corner): an unverified IMDb series without any IMDb episodes – no episode can ever be
    confirmed there – joins the sender series of the same name and topic that already holds most works. None otherwise."""
    if not recognized or recognized.get('kind')!='series' or recognized.get('episode_verified'):return None
    if not _imdb_series_without_episodes(recognized):return None
    found=topic_sender_series(c,recognized.get('title'),(source or {}).get('topic'))
    if not found:return None
    meta,count=found
    own=c.execute("""SELECT COUNT(*) FROM works WHERE kind='series' AND json_valid(meta) AND json_extract(meta,'$.reference_id')=?""",
                  (recognized.get('reference_id'),)).fetchone()[0]
    if own>=count:return None
    out=dict(recognized)
    for k in ('title','year','provider','reference_id','poster','genres','genre_source','show_description'):
        if k in meta:out[k]=meta[k]
    out.update(season=None,episode=None,episode_verified=False,episode_reference_id=None,
               reason='Senderreihe (%d Werke); IMDb %s ohne Folgen'%(count,recognized.get('reference_id')))
    return out

def sender_majority_works(c):
    """0.6.197: ids of identified series works under an IMDb series without episodes beside a sender series of the same
    name and topic (one grouped read of the sender series, then only the works of those topics)."""
    import broadcaster
    topics={}
    for topic,meta,n in c.execute("""SELECT topic,meta,COUNT(*) n FROM works WHERE kind='series' AND topic!='' AND state IN ('matched','identified','manual')
            AND json_valid(meta) AND json_extract(meta,'$.provider') IN (%s) GROUP BY topic,json_extract(meta,'$.reference_id')
            HAVING n>=?"""%','.join('?'*len(broadcaster.PROVIDERS)),(*broadcaster.PROVIDERS,SENDER_MAJORITY_MIN)).fetchall():
        topics.setdefault(topic,[]).append(json.loads(meta))
    out=[];empty={}
    for topic,found in topics.items():
        if len(found)!=1:continue
        for wid,meta in c.execute("""SELECT id,meta FROM works WHERE kind='series' AND topic=? AND state='identified' AND json_valid(meta)
                AND json_extract(meta,'$.provider')='IMDb Offline' AND COALESCE(json_extract(meta,'$.episode_verified'),0)=0""",(topic,)).fetchall():
            m=json.loads(meta)
            if key(m.get('title'))!=key(found[0].get('title')):continue
            ref=m.get('reference_id')
            if ref not in empty:empty[ref]=_imdb_series_without_episodes(m)
            if empty[ref]:out.append(wid)
    return out

# 0.6.198 (Probe 06198 am Mac: 477 Titel mit mehreren Serienkennungen gleichen Namens und Themas – „NDR Info“ IMDb 5.590 +
# ARD 481, „Forum am Freitag“ IMDb ohne Folgen 489 + ZDF 85 mit bestätigten Folgen, „Berlin und wir!“ TVDB 49 + ZDF 34 + IMDb 3):
# eine Sendung (gleiches Thema, gleicher Name) hat eine Kennung. Ungeprüfte Werke („identified“, keine bestätigte Folge) einer
# schwächeren Kennung treten der führenden bei; bestätigte Folgen und Handzuordnungen bleiben, wie sie sind.
TOPIC_MAJORITY_MIN=5          # führende Kennung: mindestens so viele Werke
TOPIC_MAJORITY_RATIO=3        # ohne besonderen Grund: mindestens dreimal so viele Werke wie die beitretende Kennung

def _identity_stats(rows):
    """[(meta, n, confirmed)] grouped by (provider, reference_id) → list of dicts."""
    out={}
    for meta,n,confirmed in rows:
        try:m=json.loads(meta)
        except (TypeError,ValueError):continue
        ref=(m.get('provider') or '',str(m.get('reference_id') or ''))
        if not ref[1]:continue
        e=out.setdefault(ref,{'meta':m,'provider':ref[0],'reference_id':ref[1],'works':0,'confirmed':0})
        e['works']+=int(n or 0);e['confirmed']+=int(confirmed or 0)
    return list(out.values())

def _topic_target(ids,no_episodes):
    """The leading identity of one Sendung: one with confirmed episodes (most works), else the one with most works –
    an IMDb series without IMDb episodes leads only when nothing else is there."""
    usable=[e for e in ids if not no_episodes(e)] or ids
    # 0.6.202: eine Kennung mit bestätigten Folgen führt nur mit mindestens TOPIC_MAJORITY_MIN Werken (Kulturzeit: TVDB mit 1
    # bestätigten Folge neben IMDb mit 4.242 Werken)
    confirmed=[e for e in usable if e['confirmed'] and e['works']>=TOPIC_MAJORITY_MIN]
    # zwei bestätigte Datenbank-Reihen mit verschiedenen Jahren (auch kleine): nicht entscheidbar, alles bleibt
    years=set()
    for e in usable:
        if not e['confirmed']:continue
        if e['provider'] not in DATABASE_SERIES_PROVIDERS:continue
        try:years.add(int(e['meta'].get('year')))
        except (TypeError,ValueError):pass
    if years and max(years)-min(years)>1:return None
    return max(confirmed or usable,key=lambda e:(e['works'],e['confirmed'],e['reference_id']))

def _topic_may_join(src,dst,no_episodes):
    """May the unverified works of identity src join dst? Never between two entries of the same database (two „Heidi“), never
    between database series whose years lie apart; a sender identity joins a database series with confirmed episodes,
    an IMDb series without episodes joins any leading identity, otherwise only a clear majority (×3)."""
    import broadcaster
    if dst is None or src is dst or src['provider']==dst['provider']:return False
    if dst['works']<TOPIC_MAJORITY_MIN:return False
    sender=src['provider'] in broadcaster.PROVIDERS
    if not sender and dst['provider'] not in broadcaster.PROVIDERS:
        a,b=src['meta'].get('year'),dst['meta'].get('year')
        try:
            if a and b and abs(int(a)-int(b))>1:return False
        except (TypeError,ValueError):pass
    if sender and dst['provider'] in DATABASE_SERIES_PROVIDERS and dst['confirmed']:return True
    if no_episodes(src):return True
    return dst['works']>=TOPIC_MAJORITY_RATIO*max(1,src['works'])

def _no_episodes_check():
    cache={}
    def check(e):
        k=(e['provider'],e['reference_id'])
        if k not in cache:
            cache[k]=_imdb_series_without_episodes({'provider':e['provider'],'reference_id':e['reference_id']})
            if not cache[k] and e['provider']=='IMDb Offline':
                # 0.6.203 (BEFUND-06202, Backstage): eine lange beendete IMDb-Reihe nur mit „Episode #s.e“-Platzhaltern kann keine
                # aktuelle Folge bestätigen – sie zählt wie eine Reihe ohne Folgen (führt nicht, tritt bei)
                import imdb_archive
                archive=imdb_archive.ACTIVE
                try:cache[k]=bool(getattr(archive,'updated',0) and hasattr(archive,'stale_placeholder_series')
                                  and archive.stale_placeholder_series(e['reference_id']))
                except Exception:cache[k]=False
        return cache[k]
    return check

def _topic_identities(c,topic,title):
    rows=c.execute("""SELECT meta,COUNT(*),SUM(CASE WHEN state IN ('matched','manual') THEN 1 ELSE 0 END) FROM works
        WHERE kind='series' AND topic=? AND state IN ('matched','identified','manual') AND json_valid(meta)
        GROUP BY json_extract(meta,'$.provider'),json_extract(meta,'$.reference_id')""",(topic,)).fetchall()
    k=key(title)
    return [e for e in _identity_stats(rows) if key(e['meta'].get('title'))==k]

def _joined_meta(m,dst,reason):
    out=dict(m)
    for k in ('title','year','provider','reference_id','poster','genres','genre_source','show_description','reference_runtime_seconds'):
        if k in dst['meta']:out[k]=dst['meta'][k]
        elif k in ('poster','show_description','reference_runtime_seconds'):out.pop(k,None)
    out.update(season=None,episode=None,episode_verified=False,episode_reference_id=None,reason=reason,topic_majority_v06198=True)
    return out

CHANNEL_SHARE=0.25
_ARD_FAMILY={'ard','das erste','br','hr','mdr','ndr','rbb','sr','swr','wdr','radio bremen','rb','ard-alpha','tagesschau24','one','dw'}
_SHARED={'kika','funk','funk.net','phoenix','arte','arte.de','arte.fr','3sat'}
CHANNEL_FAMILIES={
    'ard':_ARD_FAMILY|_SHARED,
    'zdf':{'zdf','zdfneo','zdfinfo','zdf-tivi','zdftivi'}|_SHARED,
    'orf':{'orf','orf1','orf 1','orf2','orf 2','orf iii','3sat'},
    'srf':{'srf','srf 1','srf1','srf zwei','srf info','3sat'},
}

def channel_families(ch):
    """0.6.210: Senderfamilien (Mac-Vorschlag zu 0.6.209): ARD = Das Erste, Dritte, ARD-alpha, tagesschau24, ONE, DW; ZDF = ZDF,
    ZDFneo, ZDFinfo, ZDF-tivi; gemeinsam KiKA, funk, phoenix, ARTE, 3sat; ORF und SRF je mit 3sat. Unbekannter Sender → leer."""
    ch=str(ch or '').strip().lower()
    return {f for f,members in CHANNEL_FAMILIES.items() if ch in members}

def channel_fits(guest,host):
    """0.6.209/0.6.210: passen die Sender der Gast-Werke zur Gastgeber-Seite? Gesperrt wird nur familienfremd: der häufigste Sender
    der Gäste und die Sender, die beim Gastgeber führen oder ≥ CHANNEL_SHARE seiner Angebote halten, haben keine gemeinsame Familie
    (BR-/ARD-„Rundschau“ in der SRF-Kachel). Gleiche Familie (MDR Garten ARD/MDR, Sesamstraße NDR/KiKA), unbekannte Sender oder fehlende
    Angaben → passt."""
    if not guest or not host:return True
    lead=max(guest.items(),key=lambda x:(x[1],x[0]))[0]
    total=sum(host.values());hlead=max(host.items(),key=lambda x:(x[1],x[0]))[0]
    if lead==hlead or host.get(lead,0)>=CHANNEL_SHARE*total:return True
    mine=channel_families(lead)
    theirs=set()
    for ch,n in host.items():
        if ch==hlead or n>=CHANNEL_SHARE*total:
            fam=channel_families(ch)
            if not fam:return True
            theirs|=fam
    return not mine or bool(mine&theirs)

# 0.6.223 (BEFUND-06222 R1/R2): eine Datenbank-Kennung gehört der Senderfamilie, die ihre Werke führt. Gleichnamige Sendungen
# anderer Familien (BR-„Rundschau“ neben SRF-„Rundschau“ TVDB 323197, BR-„PULS“ neben SRF-„Puls“ TMDB 206710) bekommen sie nicht
# über Vorlage, Themen-Mehrheit oder Themen-Geschwister.
WORK_CHANNEL_SQL="""(SELECT lower(trim(json_extract(o.payload,'$.channel'))) FROM offers o WHERE o.work_id=works.id AND o.active=1
    AND json_valid(o.payload) GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1)"""

def work_channels(c,wids,chunk=500):
    """{work id: führender Sender} wie WORK_CHANNEL_SQL (häufigster Sender der aktiven Angebote, kleingeschrieben), für viele Werke
    in wenigen Abfragen. Bei Gleichstand der alphabetisch erste. 0.6.245."""
    out={};wids=list(wids)
    for start in range(0,len(wids),chunk):
        part=wids[start:start+chunk];best={}
        for wid,ch,n in c.execute("""SELECT work_id,lower(trim(json_extract(payload,'$.channel'))),COUNT(*) FROM offers
                WHERE work_id IN (%s) AND active=1 AND json_valid(payload) GROUP BY 1,2"""%','.join('?'*len(part)),part):
            b=best.get(wid)
            if b is None or n>b[1] or n==b[1] and (ch or '')<(b[0] or ''):best[wid]=(ch,n)
        for wid,(ch,_) in best.items():out[wid]=ch
    return out

def host_families(channels):
    """{sender: Zahl} → Familien des führenden Senders und der Sender mit ≥ CHANNEL_SHARE (wie channel_fits); ein unbekannter
    darunter oder keine Angaben → leer (dann gilt nichts als fremd)."""
    channels={k:v for k,v in (channels or {}).items() if k}
    if not channels:return set()
    total=sum(channels.values());lead=max(channels.items(),key=lambda x:(x[1],x[0]))[0]
    out=set()
    for ch,n in channels.items():
        if ch==lead or n>=CHANNEL_SHARE*total:
            fam=channel_families(ch)
            if not fam:return set()
            out|=fam
    return out

def family_foreign(channel,families):
    """Sender gehört bekannt keiner der Familien (beide Seiten bekannt)."""
    mine=channel_families(channel)
    return bool(mine and families and not mine&set(families))

def identity_channels(c,meta,cache=None):
    """0.6.225: {sender: [Werke, bestätigte]} der Werke unter dieser Kennung in ihrer Kachel (show_key-Index). cache: dict je Lauf."""
    provider=meta.get('provider');ref=str(meta.get('reference_id') or '')
    if not provider or not ref or not meta.get('title'):return {}
    show=showkey(dict(meta,kind='series'))
    if cache is not None and (show,provider,ref) in cache:return cache[(show,provider,ref)]
    counts={}
    for ch,n,ok in c.execute("SELECT "+WORK_CHANNEL_SQL+""",COUNT(*),TOTAL(state IN ('matched','manual') OR COALESCE(json_extract(meta,'$.episode_verified'),0)=1)
            FROM works WHERE show_key=? AND kind='series' AND json_valid(meta)
            AND json_extract(meta,'$.provider')=? AND CAST(json_extract(meta,'$.reference_id') AS TEXT)=? GROUP BY 1""",(show,provider,ref)):
        if ch:counts[ch]=[n,int(ok)]
    if cache is not None:cache[(show,provider,ref)]=counts
    return counts

def identity_families(c,meta,cache=None):
    """Familien einer Serienkennung aus den Werken ihrer Kachel (host_families)."""
    return host_families({ch:v[0] for ch,v in identity_channels(c,meta,cache).items()})

# 0.6.225 (BEFUND-06224): Senderkennungen gehören der Familie ihres Anbieters (ARD-Mediathek-Kennung „Panorama“ nicht für ZDF).
SENDER_PROVIDER_FAMILIES={'ARD Mediathek':'ard','ZDF Mediathek':'zdf'}

def own_sister_sendung(c,title,mine,cache=None,exclude=None):
    """0.6.224: hat die Senderfamilie ``mine`` eine eigene gleichnamige Sendung ohne Datenbank-Kennung (Kachel des Namens ohne Jahr,
    ≥ FOREIGN_SISTER_MIN Werke ihrer Sender)? show_key-Index. exclude: (Anbieter, Kennung), deren Werke nicht zählen (0.6.226:
    die Senderkennung selbst liegt in derselben Kachel)."""
    show=showkey({'title':title,'kind':'series'})
    ck=('sister',show,tuple(sorted(mine)),exclude)
    if cache is not None and ck in cache:return cache[ck]
    n=0
    prov,ref=exclude or ('','')
    for ch,k in c.execute("SELECT "+WORK_CHANNEL_SQL+""",COUNT(*) FROM works WHERE show_key=? AND kind='series' AND NOT (json_valid(meta)
            AND json_extract(meta,'$.provider') IN (%s) AND COALESCE(json_extract(meta,'$.reference_id'),'')!='')
            AND NOT (json_valid(meta) AND json_extract(meta,'$.provider')=? AND CAST(json_extract(meta,'$.reference_id') AS TEXT)=?) GROUP BY 1"""
            %','.join('?'*len(DATABASE_SERIES_PROVIDERS)),(show,*DATABASE_SERIES_PROVIDERS,prov,str(ref))):
        if ch and channel_families(ch)&mine:n+=k
    out=n>=FOREIGN_SISTER_MIN
    if cache is not None:cache[ck]=out
    return out

def foreign_to_identity(c,channel,meta,cache=None):
    """Passt der Sender eines Angebots nicht zur Kennung ``meta`` (Serienvorlage beim Import und in der Erkennung)?
    0.6.223: fremd = Senderfamilie außerhalb der Familien, die die Kennung führen (BR-„Rundschau“ ← SRF-TVDB).
    0.6.224 (BEFUND-06223 V1): Koproduktionen/Übernahmen nicht abweisen.
    0.6.225 (BEFUND-06224):
    – Senderkennung (ARD/ZDF Mediathek): fremd, wenn der Sender nicht zur Familie des Anbieters gehört (Panorama ARD ← ZDF,
      Klartext ZDF ← ARD, Prisma hr ← ORF, Tagesgespräch BR ← SRF, Aufgeklärt ZDF ← SRF, Reporter funk ← SRF).
    – Datenbank-Kennung: nicht fremd, wenn die Familie die Kennung führt; sonst
      · hat die Familie eine eigene gleichnamige Sendung ohne Datenbank-Kennung: fremd, außer ≥ FOREIGN_SISTER_MIN ihrer Werke unter
        der Kennung sind bestätigt (Puls, Rundschau, Operation Autsch!, Ein Sommer in …),
      · sonst nur dann zugehörig, wenn die Familie unter dieser Kennung schon in der Kachel steht (Tatort ← SRF/ORF, Sturm der Liebe ←
        ORF, Bergdoktor/ESC ← SRF …); kommt sie dort gar nicht vor: fremd."""
    provider=(meta or {}).get('provider')
    if not channel or not provider:return False
    ch=str(channel).strip().lower();mine=channel_families(ch)
    if not mine:return False
    if provider in SENDER_PROVIDER_FAMILIES:
        if not meta.get('reference_id'):return False
        # 0.6.227 (BEFUND-06226): die Minderheits-Ausnahme aus 0.6.226 (V2) übernahm alte Erkennungsfehler (Tagesgespräch BR ← SRF 9)
        # und half Kafka (ORF 32 %) nicht – zurückgenommen. Übernahmen fremder Sender werden ohne Vorlage normal gesucht.
        if SENDER_PROVIDER_FAMILIES[provider] in mine:return False
        # 0.6.241 (V2 neu, BEFUND-06225: Der Bergdoktor ZDF ← SRF 8, Kafka NDR ← ORF 6 alle matched): Übernahme/Koproduktion, wenn die
        # Familie unter der Kennung schon mit ≥ FOREIGN_SISTER_MIN bestätigten Folgen steht und mindestens die Hälfte ihrer Werke
        # dort bestätigt ist – ohne Anteilsgrenze (Kafka 32 %). Ein alter Erkennungsfehler (Tagesgespräch BR ← SRF 9, nur erkannt,
        # nicht bestätigt) erfüllt das nicht; eigene gleichnamige Sendung der Familie bleibt ein Ausschluss.
        chans=identity_channels(c,meta,cache)
        n=sum(v[0] for k,v in chans.items() if channel_families(k)&mine)
        ok=sum(v[1] for k,v in chans.items() if channel_families(k)&mine)
        if ok>=FOREIGN_SISTER_MIN and 2*ok>=n and not own_sister_sendung(c,meta.get('title'),mine,cache,(provider,str(meta['reference_id']))):
            return False
        return True
    if provider not in DATABASE_SERIES_PROVIDERS:return False
    chans=identity_channels(c,meta,cache)
    fams=host_families({k:v[0] for k,v in chans.items()})
    if not fams or not family_foreign(ch,fams):return False
    n=confirmed=0
    for k,(works,ok) in chans.items():
        if channel_families(k)&mine:n+=works;confirmed+=ok
    if own_sister_sendung(c,meta.get('title'),mine,cache):return confirmed<FOREIGN_SISTER_MIN
    return n==0

def prefer_topic_majority(c,recognized,source):
    """0.6.198, live path: an unverified series result joins the leading identity of the same name and topic. None otherwise."""
    if not recognized or recognized.get('kind')!='series' or recognized.get('episode_verified'):return None
    topic=(source or {}).get('topic');ref=str(recognized.get('reference_id') or '')
    if not topic or not ref or not recognized.get('provider'):return None
    ids=_topic_identities(c,topic,recognized.get('title'))
    if not ids:return None
    own=next((e for e in ids if e['provider']==recognized.get('provider') and e['reference_id']==ref),None)
    if own is None:
        own={'meta':recognized,'provider':recognized.get('provider'),'reference_id':ref,'works':0,'confirmed':0};ids.append(own)
    no_eps=_no_episodes_check()
    dst=_topic_target(ids,no_eps)
    if not _topic_may_join(own,dst,no_eps):return None
    return _joined_meta(recognized,dst,'Sendung „%s“ unter %s (%d Werke)'%(dst['meta'].get('title'),dst['reference_id'],dst['works']))

def topic_majority_moves(c,tiles=None):
    """0.6.198, once: [(work id, new meta)] of unverified series works whose identity yields to the leading identity of
    their Sendung (same topic, same name). Read only; one grouped read over all series works."""
    rows=c.execute("""SELECT topic,meta,COUNT(*),SUM(CASE WHEN state IN ('matched','manual') THEN 1 ELSE 0 END) FROM works
        WHERE kind='series' AND topic!='' AND state IN ('matched','identified','manual') AND json_valid(meta)
        GROUP BY topic,json_extract(meta,'$.provider'),json_extract(meta,'$.reference_id')""").fetchall()
    by_topic={}
    for topic,meta,n,confirmed in rows:by_topic.setdefault(topic,[]).append((meta,n,confirmed))
    no_eps=_no_episodes_check();moves=[];host_cache={}
    largest={}
    if tiles is not None:
        # 0.6.203 (BEFUND-06202: „Handwerkskunst!“ – unter Thema „Handwerkskunst“ ging ARD zu TMDB (492), unter „Handwerkskunst!“
        # führte ARD (60) und bekam die bestätigten IMDb/TVDB-Folgen – zwei Kacheln): Kachel-Züge nur in die größte Kennung des
        # Namens über alle Themen
        totals={}
        for e in _identity_stats([(meta,n,confirmed) for _,meta,n,confirmed in rows]):
            k=key(e['meta'].get('title'))
            if k:totals[(k,e['provider'],e['reference_id'])]=e['works']
        for (k,p,r),n in totals.items():
            if n>largest.get(k,(0,None))[0]:largest[k]=(n,(p,r))
    for topic,group in by_topic.items():
        if len(group)<2:continue
        clusters={}
        for e in _identity_stats(group):clusters.setdefault(key(e['meta'].get('title')),[]).append(e)
        for k,ids in clusters.items():
            if len(ids)<2 or not k:continue
            dst=_topic_target(ids,no_eps)
            for src in ids:
                if not _topic_may_join(src,dst,no_eps):continue
                reason='Sendung „%s“ unter %s (%d Werke)'%(dst['meta'].get('title'),dst['reference_id'],dst['works'])
                for wid,meta in c.execute("""SELECT id,meta FROM works WHERE kind='series' AND topic=? AND state='identified'
                        AND json_valid(meta) AND json_extract(meta,'$.provider')=? AND json_extract(meta,'$.reference_id')=?
                        AND COALESCE(json_extract(meta,'$.episode_verified'),0)=0""",(topic,src['provider'],src['reference_id'])).fetchall():
                    moves.append((wid,_joined_meta(json.loads(meta),dst,reason),(topic,src['provider'],src['reference_id'])))
                if (tiles is not None and largest.get(k,(0,None))[1]==(dst['provider'],dst['reference_id'])
                        and _tile_host_ok(c,topic,src,dst,host_cache)):
                    # 0.6.202 (Probe 06198 nach 0.6.200: Kulturzeit, Eisenbahn-Romantik, In aller Freundschaft, Biene Maja – die
                    # kleinere Kennung hält nur bestätigte Folgen): sie behalten Kennung, Staffel und Folge, stehen aber in der
                    # Kachel der führenden Kennung (show_key)
                    target=showkey(dict(dst['meta'],kind='series'));moved=False
                    for wid, in c.execute("""SELECT id FROM works WHERE kind='series' AND topic=? AND json_valid(meta)
                            AND (show_key!=? OR COALESCE(json_extract(meta,'$.tile_guest'),0)=0)
                            AND json_extract(meta,'$.provider')=? AND json_extract(meta,'$.reference_id')=?
                            AND (state IN ('matched','manual') OR (state='identified' AND COALESCE(json_extract(meta,'$.episode_verified'),0)=1))""",
                            (topic,target,src['provider'],src['reference_id'])).fetchall():
                        tiles.add(wid,target)
                        moved=True
                    # 0.6.206: auch wenn die bestätigten Folgen schon (seit 0.6.202–0.6.205) in der Kachel stehen
                    if moved or c.execute("""SELECT 1 FROM works WHERE kind='series' AND topic=? AND show_key=? AND json_valid(meta)
                            AND json_extract(meta,'$.provider')=? AND json_extract(meta,'$.reference_id')=? LIMIT 1""",
                            (topic,target,src['provider'],src['reference_id'])).fetchone():_carry_tile(c,topic,src,target,tiles)
            if tiles is not None:_size_host_tiles(c,topic,k,ids,dst,no_eps,largest,tiles)
    return moves

TILE_HOST_ENDED_YEARS=5
def _size_host_tiles(c,topic,k,ids,dst,no_eps,largest,tiles):
    """0.6.205 (Probe 06205 nach 0.6.204: heute journal update IMDb 1060 / ZDF 9 bestätigt, ZDFzeit IMDb 121 / ZDF 25, TRU DOKU,
    hallo deutschland, Wahre Verbrechen TVDB 391 / ZDF 36, Dein Song): führt keine Kennung die andere (bestätigte Senderfolgen, aber
    eine viel größere Datenbank-Reihe), stehen alle Werke der kleineren Kennungen in der Kachel der größten – Kennung, Staffel,
    Folge bleiben. Die größte ist eine Datenbank-Reihe mit ≥ TOPIC_MAJORITY_MIN Werken und ≥ ×3 jeder kleineren, die größte des
    Namens über alle Themen, keine IMDb-Reihe ohne (echte) Folgen und für Senderfolgen keine seit über 5 Jahren beendete IMDb-Reihe
    (Heureka 1986–1991). Nie dieselbe Datenbank, nie Datenbank-Reihen mehr als ein Jahr auseinander."""
    import broadcaster
    host=max(ids,key=lambda e:(e['works'],e['confirmed'],e['reference_id']))
    if host['provider'] in broadcaster.PROVIDERS or host['works']<TOPIC_MAJORITY_MIN or no_eps(host):return
    if largest.get(k,(0,None))[1]!=(host['provider'],host['reference_id']):return
    ended=None;known=host['provider']!='IMDb Offline'
    if host['provider']=='IMDb Offline':
        import imdb_archive
        archive=imdb_archive.ACTIVE
        try:
            if getattr(archive,'updated',0) and hasattr(archive,'_lookup'):
                info=archive._lookup('SELECT startYear,endYear FROM title_basics WHERE tconst=?',(host['reference_id'],),('series_years',host['reference_id']))
                ended=info[0]['endYear'] if info else None;known=bool(info)
        except Exception:ended=None
    target=showkey(dict(host['meta'],kind='series'))
    for src in ids:
        if src is host or src['provider']==host['provider']:continue
        if host['works']<TOPIC_MAJORITY_RATIO*max(1,src['works']):continue
        sender=src['provider'] in broadcaster.PROVIDERS
        if sender and (not known or (ended and ended<time.gmtime().tm_year-TILE_HOST_ENDED_YEARS)):continue
        if not sender:
            a,b=src['meta'].get('year'),host['meta'].get('year')
            try:
                if a and b and abs(int(a)-int(b))>1:continue
            except (TypeError,ValueError):pass
        for wid, in c.execute("""SELECT id FROM works WHERE kind='series' AND topic=? AND state IN ('matched','identified','manual')
                AND json_valid(meta) AND (show_key!=? OR COALESCE(json_extract(meta,'$.tile_guest'),0)=0)
                AND json_extract(meta,'$.provider')=? AND CAST(json_extract(meta,'$.reference_id') AS TEXT)=?""",
                (topic,target,src['provider'],src['reference_id'])).fetchall():
            tiles.add(wid,target)
        _carry_tile(c,topic,src,target,tiles)

def _carry_tile(c,topic,src,target,tiles):
    """0.6.206 (BEFUND-06205: ZDFzeit, hallo deutschland, heute journal update – die Sendungseinträge („format“) blieben unter der
    alten ZDF-Kachel, zwei Kacheln in der Oberfläche): die übrigen Werke der alten Kachel(n) der weichenden Kennung ziehen mit, wenn
    diese Kachel keine fremde Kennung hält – nur Werke desselben Themas (dieselbe Kennung unter anderem Thema bleibt, IAF)."""
    # 0.6.207 (BEFUND-06206: Kachel-Lauf 3,5–6 min): „+kind“ – sonst nimmt SQLite den Index work_listing(kind,…) und liest
    # je Aufruf alle Serienwerke statt der des Themas
    olds=[r[0] for r in c.execute("""SELECT DISTINCT show_key FROM works WHERE +kind='series' AND topic=? AND COALESCE(show_key,'')!='' AND show_key!=?
            AND json_valid(meta) AND json_extract(meta,'$.provider')=? AND CAST(json_extract(meta,'$.reference_id') AS TEXT)=?""",
            (topic,target,src['provider'],str(src['reference_id'])))]
    for show in olds:
        if c.execute("""SELECT 1 FROM works WHERE kind='series' AND show_key=? AND json_valid(meta)
                AND COALESCE(json_extract(meta,'$.reference_id'),'')!='' AND NOT (json_extract(meta,'$.provider')=?
                AND CAST(json_extract(meta,'$.reference_id') AS TEXT)=?) LIMIT 1""",(show,src['provider'],str(src['reference_id']))).fetchone():continue
        for (wid,) in c.execute("SELECT id FROM works WHERE kind='series' AND show_key=? AND topic=?",(show,topic)).fetchall():
            if wid not in tiles.wids:tiles.add(wid,target)

def row_meta(row):
    try:return json.loads(row['meta'] or '{}')
    except (KeyError,IndexError,TypeError,ValueError):return {}

def tile_guest(show,prior,recognized):
    """0.6.202: did the work stand as a guest in another identity's tile (apply_topic_tiles, Kinder-Ableger) and keeps
    its own identity? Then a new recognition must not push that identity onto the hosts of the tile (propagate_series)."""
    try:
        if not show or (prior.get('provider'),str(prior.get('reference_id') or ''))!=(recognized.get('provider'),str(recognized.get('reference_id') or '')):return False
        if not prior.get('reference_id'):return False
        own=showkey(dict(prior,kind='series'))
        return show!=own and show!=showkey(dict(recognized,kind='series'))
    except (KeyError,TypeError):return False

def _tile_host_ok(c,topic,src,dst,cache):
    """0.6.202 (Mac-Probe 06202: ZDF „Heureka“ (aktuell, 1 bestätigte Folge) → IMDb „Heureka!“ 1986–1991 ohne eine bestätigte
    Folge; ZDF-Making-of „Backstage“ → IMDb „Backstage“ 1999–2000, dort nur über „Episode #1.x“-Platzhalter bestätigt):
    vom Sender bestätigte Folgen ziehen nur in die Kachel einer Datenbank-Reihe mit mindestens einer echt bestätigten Folge –
    bei IMDb einer mit eigenem Folgentitel."""
    import broadcaster
    if src['provider'] not in broadcaster.PROVIDERS or dst['provider'] in broadcaster.PROVIDERS:return True
    k=(topic,dst['provider'],dst['reference_id'])
    if k in cache:return cache[k]
    ok=bool(dst['confirmed'])
    if ok and dst['provider'] in ('IMDb Offline','OMDb'):
        import imdb_archive
        archive=imdb_archive.ACTIVE
        refs=[r[0] for r in c.execute("""SELECT DISTINCT json_extract(meta,'$.episode_reference_id') FROM works WHERE kind='series' AND topic=?
                AND state IN ('matched','manual') AND json_valid(meta) AND json_extract(meta,'$.provider')=? AND json_extract(meta,'$.reference_id')=?
                AND json_extract(meta,'$.episode_reference_id') IS NOT NULL LIMIT 200""",(topic,dst['provider'],dst['reference_id'])) if r[0]]
        if refs and getattr(archive,'updated',0):
            try:
                archive._reader()
                named=archive._reader_local.opened[1].execute('SELECT COUNT(*) FROM title_basics WHERE tconst IN (%s) AND primaryTitle NOT LIKE ?'%','.join('?'*len(refs)),
                                                             (*refs,'Episode #%')).fetchone()[0]
                ok=named>0
            except Exception:pass
    cache[k]=ok
    return ok

def placeholder_v06202_works(c):
    """0.6.202, once: ids of works matched to an IMDb episode that IMDb names only „Episode #s.e“ of a series that ended more
    than 15 years before the offer and has no real episode titles (Backstage: ZDF-Making-ofs als „Backstage“ 1999–2000)."""
    import imdb_archive
    archive=imdb_archive.ACTIVE
    if not getattr(archive,'updated',0):return []
    rows=c.execute("""SELECT w.id,json_extract(w.meta,'$.reference_id'),json_extract(w.meta,'$.episode_reference_id') FROM works w
            WHERE w.kind='series' AND w.state='matched' AND json_valid(w.meta) AND json_extract(w.meta,'$.provider')='IMDb Offline'
            AND json_extract(w.meta,'$.episode_reference_id') IS NOT NULL""").fetchall()
    if not rows or not hasattr(archive,'_reader'):return []
    out=[];archive._reader();ix=archive._reader_local.opened[1]
    for wid,series,ep in rows:
        if not series:continue
        t=ix.execute('SELECT primaryTitle FROM title_basics WHERE tconst=?',(ep,)).fetchone()
        if not t or not imdb_archive.PLACEHOLDER_EPISODE.match(t[0] or ''):continue
        stamp=c.execute("SELECT MAX(CAST(json_extract(payload,'$.timestamp') AS INTEGER)) FROM offers WHERE work_id=?",(wid,)).fetchone()[0]
        if archive.stale_placeholder_series(series,{'timestamp':stamp}):out.append(wid)
    return out

def reseed_placeholder_works(c,ids):
    """0.6.203: the works from placeholder_v06202_works start again from the sender data (seed), first in the queue; the series
    template of their topic that names the placeholder series goes. Returns the ids changed."""
    done=[]
    for i,wid in enumerate(ids):
        row=c.execute("SELECT id,meta,topic FROM works WHERE id=? AND state='matched'",(wid,)).fetchone()
        source=best_source(c,wid)
        if not row or not source:continue
        try:old=json.loads(row[1] or '{}')
        except (TypeError,ValueError):old={}
        if old.get('provider')=='IMDb Offline' and old.get('reference_id'):
            c.execute("DELETE FROM series_templates WHERE provider='IMDb Offline' AND reference=?",(str(old['reference_id']),))
        fresh=seed(source);fresh['reason']='IMDb-Platzhalterfolge einer lange beendeten Reihe verworfen; neu erkennen (0.6.203)'
        if c.execute("""UPDATE works SET title=?,kind=?,show_key=?,meta=?,state='pending',attempts=0,next_try=? WHERE id=? AND state='matched'""",
                     (fresh['title'],fresh['kind'],showkey(fresh),json.dumps(fresh),i-1e6,wid)).rowcount:done.append(wid)
    return done

IDENTITY_TILE_KEEP=re.compile(r'(?i)\b(?:staffel|season|teil|part)\s*\d')
_TILE_NAMES={'gen':None,'at':0.0,'titles':{}}
def tile_names(c,ids=None):
    """0.6.205: {work id: [titles]} for every work of a series tile (show_key) that holds works under more than one title
    (Kachel-Züge: „Robin Hood“ / „Robin Hood – Schlitzohr von Sherwood“) – unified_index merges with every name. The titles per
    tile are cached until the listings change (invalidate_listings) or 60 s.
    0.6.208 (BEFUND-06207: Kinderecke-Erstaufbau 6,1 s statt 3,9 s): with ids only those works are looked up (primary key) instead
    of mapping every work of every such tile."""
    now=time.monotonic()
    cached=LISTING_DB is not None
    if cached and _TILE_NAMES['gen']==_LISTING_GEN[0] and now-_TILE_NAMES['at']<60:titles=_TILE_NAMES['titles']
    else:
        titles={}
        for show,title in c.execute("""SELECT show_key,title FROM works WHERE kind='series' AND show_key IN (SELECT show_key FROM works
                WHERE kind='series' AND COALESCE(show_key,'')!='' GROUP BY show_key HAVING COUNT(DISTINCT title)>1) GROUP BY show_key,title"""):
            if title:titles.setdefault(show,[]).append(title)
        if cached:_TILE_NAMES.update(gen=_LISTING_GEN[0],at=now,titles=titles)
    names={}
    if not titles:return names
    if ids is None:
        marks=list(titles)
        for start in range(0,len(marks),500):
            part=marks[start:start+500]
            for wid,show in c.execute("SELECT id,show_key FROM works WHERE kind='series' AND show_key IN (%s)"%','.join('?'*len(part)),part):
                names[wid]=titles[show]
        return names
    ids=list(ids)
    for start in range(0,len(ids),500):
        part=ids[start:start+500]
        for wid,show in c.execute("SELECT id,show_key FROM works WHERE id IN (%s)"%','.join('?'*len(part)),part):
            if show in titles:names[wid]=titles[show]
    return names

def ui_double_tiles(c):
    """0.6.206 (BEFUND-06205: Probe und Tests zählten nur matched/identified – die Oberfläche zeigt jede Serienkachel mit aktivem
    Angebot in jedem Zustand): {Titelschlüssel: Zahl der Kacheln} wie die Serienliste sie bildet (show_key, Titel des ersten Werks),
    nur Schlüssel mit ≥ 2 Kacheln."""
    shows={}
    for show,title in c.execute("""SELECT g.show_key,w.title FROM (SELECT show_key,MIN(id) id FROM works WHERE kind='series'
            AND COALESCE(show_key,'')!='' AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=works.id AND o.active=1) GROUP BY show_key) g
            JOIN works w ON w.id=g.id"""):
        k=key(title)
        if k:shows.setdefault(k,set()).add(show)
    return {k:len(v) for k,v in shows.items() if len(v)>1}

def identity_tile_moves(c):
    """0.6.204 (BEFUND-06203: „Brokenwood“ 31 und „Brokenwood – Mord in Neuseeland“ 6, beide IMDb tt3640276): zwei Kacheln mit
    derselben Datenbank-Serienkennung soll es nicht geben. [(work id, show_key)] der kleineren Kacheln in die größte, wenn ihre
    Namen zusammengehören (gleich oder einer ist der Anfang des anderen). Bleibt: Sender- und Portal-Kennungen, „Staffel n“-/
    „Teil n“-Kacheln, Namen ohne Bezug (eine fremde Kennung ist ein Erkennungsfehler, keine Sendung). Read only."""
    marks=','.join('?'*len(DATABASE_SERIES_PROVIDERS))
    # 0.6.215 (BEFUND-06211-06213, Brokenwood wieder zwei Kacheln, eine tt3640276): IMDb-Kennungen kommen als „IMDb Offline“
    # oder „OMDb“ – dieselbe Nummer ist dieselbe Serie
    rows=c.execute("""SELECT CASE WHEN json_extract(meta,'$.provider') IN ('OMDb','IMDb Offline') THEN 'IMDb' ELSE json_extract(meta,'$.provider') END p,
        json_extract(meta,'$.reference_id') r,show_key,MIN(meta),COUNT(*) n FROM works
        WHERE kind='series' AND state IN ('matched','identified','manual') AND json_valid(meta) AND COALESCE(show_key,'')!=''
        AND json_extract(meta,'$.provider') IN (%s) AND COALESCE(json_extract(meta,'$.reference_id'),'')!=''
        GROUP BY p,r,show_key"""%marks,DATABASE_SERIES_PROVIDERS).fetchall()
    by_id={}
    for p,r,show,meta,n in rows:by_id.setdefault((p,str(r)),[]).append((show,json.loads(meta),n))
    out=[]
    def related(a,b):return a==b or a.startswith(b+' ') or b.startswith(a+' ')
    for (p,r),tiles in by_id.items():
        if len(tiles)<2:continue
        tiles.sort(key=lambda t:(-t[2],t[0]))
        host,hmeta,_=tiles[0]
        if portal_identity(dict(hmeta,kind='series')) or IDENTITY_TILE_KEEP.search(str(hmeta.get('title') or '')):continue
        hk=key(hmeta.get('title'))
        if not hk:continue
        for show,meta,_ in tiles[1:]:
            title=str(meta.get('title') or '')
            if IDENTITY_TILE_KEEP.search(title) or not related(key(title),hk):continue
            # nur reine Kacheln dieser Kennung: Gäste (topic_tile_moves) stehen bewusst in einer fremden Kachel – kein Pendeln
            names=('OMDb','IMDb Offline') if p=='IMDb' else (p,p)
            if c.execute("""SELECT 1 FROM works WHERE kind='series' AND show_key=? AND NOT (json_valid(meta)
                    AND json_extract(meta,'$.provider') IN (?,?) AND CAST(json_extract(meta,'$.reference_id') AS TEXT)=?) LIMIT 1""",(show,*names,r)).fetchone():continue
            for (wid,) in c.execute("""SELECT id FROM works WHERE kind='series' AND show_key=? AND state IN ('matched','identified','manual')
                    AND json_valid(meta) AND json_extract(meta,'$.provider') IN (?,?) AND CAST(json_extract(meta,'$.reference_id') AS TEXT)=?""",(show,*names,r)):
                out.append((wid,host))
    return out

def _norm_identity(m):
    p=m.get('provider');r=str(m.get('reference_id') or '')
    return ('IMDb' if p in ('OMDb','IMDb Offline') else p,r) if p and r else None

def sibling_tile_moves(c,limit=2000):
    """0.6.221 (BEFUND-06220: Doppelkacheln 85 → 89 – „Inspector Barnaby“, „Tinkas Welt“ u. a. bestanden nur aus NEUEN Werken der
    Filmliste, deren ältere Geschwister ein Kachel-Lauf schon als Gäste in eine andere Kachel gesetzt hatte; bis zum nächsten
    6-h-Lauf standen sie allein): neue Werke folgen ihren Geschwistern. Geschwister = Gäste, deren eigene Kachel (showkey aus
    ihren Metadaten, wie release_guests) die Kachel des neuen Werks ist. Nur wenn
    – alle Gäste dieser Herkunft in GENAU EINER Gastkachel stehen,
    – jedes Werk der kleinen Kachel kein Gast ist und eine Kennung trägt, die schon einer dieser Gäste hat (gleiche Regel, die der
      Lauf angewandt hätte – nichts Neues wird verbunden),
    – die kleine Kachel nicht größer ist als die Zahl der Gäste (die Mehrheit bleibt maßgeblich).
    [(work id, show_key)] für apply_topic_tiles. Read only."""
    origin={}
    for wid,show,meta in c.execute("""SELECT id,show_key,meta FROM works WHERE kind='series' AND json_valid(meta)
            AND json_extract(meta,'$.tile_guest')=1 AND COALESCE(show_key,'')!=''"""):
        try:m=json.loads(meta)
        except ValueError:continue
        if not m.get('title'):continue
        own=showkey(dict(m,kind='series'))
        if own==show:continue
        o=origin.setdefault(own,{'hosts':set(),'ids':set(),'n':0})
        o['hosts'].add(show);o['n']+=1
        ident=_norm_identity(m)
        if ident:o['ids'].add(ident)
    out=[]
    for own,o in origin.items():
        if len(o['hosts'])!=1 or not o['ids']:continue
        host=next(iter(o['hosts']))
        rows=c.execute("SELECT id,state,meta FROM works WHERE kind='series' AND show_key=?",(own,)).fetchall()
        if not rows or len(rows)>o['n']:continue
        ok=True
        for wid,state,meta in rows:
            try:m=json.loads(meta or '{}')
            except ValueError:ok=False;break
            if m.get('tile_guest') or state not in ('matched','identified','manual') or _norm_identity(m) not in o['ids']:ok=False;break
        if ok:
            out+=[(r[0],host) for r in rows]
            if len(out)>=limit:break
    return out

EDITION_STATES=('format','review','retry','pending')

def edition_tile_moves(c,tiles=None):
    """0.6.208 (Probe 06207 nach 0.6.207: 539 Doppelkacheln, davon ~375 eine Kachel nur aus Sendungsausgaben – Landesschau
    Baden-Württemberg 76 neben IMDb 9.104, NDR Info, Hamburg Journal, Kulturzeit, WDR aktuell …): eine Kachel, die nur
    Sendungseinträge ohne Datenbank-Kennung hält (Zustand format/offen, Kennung Sender/„Sendung“/MediathekViewWeb/keine), alle unter
    einem Namen, steht in der Kachel der größten Datenbank-Reihe desselben Themas und Namens. Kennungen bleiben.
    Nicht: Kacheln mit erkannten oder bestätigten Werken (phoenix runde, Volle Kanne, Nordreportage), anderes Thema (Nordmagazin –
    Land und Leute), Gastgeber unter 5 Werken, IMDb-Gastgeber unbekannt oder seit über 5 Jahren beendet. [(work id, show_key)].
    0.6.209 (Mac-Vorschau 0.6.208): der Sender der Einträge muss unter den Sendern der Gastgeber-Kachel sein („Rundschau“ BR ≠
    TVDB-Kachel der SRF-Rundschau); ein Thema führt mit ≥ 90 % der Einträge (Sportschau: 1 Eintrag unter „Sportschau Olympia 2026“).
    0.6.210 (Mac-Vorschau 0.6.209): gesperrt nur familienfremd (channel_families) – MDR Garten ARD/MDR, Sesamstraße NDR/KiKA ziehen."""
    tiles=_series_tiles(c) if tiles is None else tiles
    hosts={}
    for show,t in tiles.items():
        if not t['db']:continue
        merged={}
        for g,n in t['groups'].items():
            if g[0] and g[1]:merged[(_compact(g[0]),g[1])]=merged.get((_compact(g[0]),g[1]),0)+n
        for g,n in merged.items():
            if n>hosts.get(g,(0,None))[0]:hosts[g]=(n,show)
    plan=[];checked={}
    for show,t in tiles.items():
        if t['db'] or len(t['keys'])!=1 or not t['states']<=set(EDITION_STATES):continue
        g,lead=_edition_lead(t)
        if not g:continue
        n,host=hosts.get(g,(0,None))
        # 0.6.222 (probe_06221_rest: Erwachsen werden, Heli Retter, Land in Sicht …): eine kleine Datenbank-Reihe (< 5 Werke) nimmt
        # die Einträge auf, wenn sie mindestens so viele Werke hat wie die Ausgaben-Kachel
        if not host or host==show or (n<TOPIC_MAJORITY_MIN and n<t['works']):continue
        if host not in checked:
            topics=set().union(*[v for tk,v in tiles[host]['raw'].items() if _compact(tk)==g[0]] or [{g[0]}])
            checked[host]=_edition_host_ok(c,host,topics)
        if checked[host]:plan.append((show,host))
    if not plan:return []
    channels=_tile_channels(c,{x for pair in plan for x in pair})
    out=[]
    for show,host in plan:
        own=channels.get(show)
        if not own or not channels.get(host) or not channel_fits(own,channels[host]):continue
        for (wid,) in c.execute("SELECT id FROM works WHERE kind='series' AND show_key=?",(show,)):out.append((wid,host))
    return out

EDITION_TOPIC_SHARE=0.9
EDITION_ENDED_VERIFIED_MIN=3   # bestätigte Folgen, ab denen eine beendete IMDb-Reihe Ausgaben aufnimmt (0.6.238)

def _compact(tk):
    """0.6.238 (probe_06236_rest „rbbKultur“ 41 + „rbb Kultur“ 6): Themenschlüssel ohne Leerzeichen."""
    return str(tk or '').replace(' ','')

def _rubric_topic(tk):
    """0.6.238: Rubrik- oder Senderthema („Gesellschaft“, „Natur“, „SR“, „3sat“) – sagt nichts über die Sendung."""
    return bool(tk) and (metadata_generic_topic(tk) or bool(channel_families(tk)))

def metadata_generic_topic(topic):
    import metadata
    return metadata.generic_topic(topic)

def _edition_lead(t):
    """0.6.238 (probe_06236_rest: „rbbKultur“/„rbb Kultur“ 41/6, „Politik und Gesellschaft“ 5 + „Gesellschaft“ 1, „SAARTHEMA“ 3 + „SR“ 2
    blieben neben ihrer Datenbank-Kachel): führende Gruppe (Thema ohne Leerzeichen, Name) einer Ausgaben-Kachel – Anteil
    ≥ EDITION_TOPIC_SHARE der Werke ohne Rubrik-/Senderthema und mindestens die Hälfte aller Werke. ((Thema, Name), Werke) oder (None, 0)."""
    merged={};rubric=0;rubric_groups=set()
    for (tk,tt),n in t['groups'].items():
        if _rubric_topic(tk):
            rubric+=n;rubric_groups.add((_compact(tk),tt))
        merged[(_compact(tk),tt)]=merged.get((_compact(tk),tt),0)+n
    g,lead=max(merged.items(),key=lambda x:(x[1],x[0]))
    if not g[0] or not g[1]:return None,0
    # 0.6.239 (BEFUND-06238: ORF „Formel 1“ – Rubrik „formel 1“, verdichtet „formel1“ nicht mehr als Rubrik erkannt): die
    # Rubrik-Eigenschaft kommt aus den Original-Themen der Gruppe
    if g in rubric_groups:   # Rubrik als führendes Thema: wie bis 0.6.237 (≥ 90 % aller Werke)
        return (g,lead) if lead>=EDITION_TOPIC_SHARE*t['works'] else (None,0)
    rest=t['works']-rubric
    if rest<=0 or lead<EDITION_TOPIC_SHARE*rest or 2*lead<t['works']:return None,0
    return g,lead
SIGN_LANGUAGE=re.compile(r'(?i)\s*[-–(]?\s*in gebärdensprache\)?\s*$')

def topic_key(topic):
    """0.6.222 (probe_06221_rest): Themen vergleichen ohne Schreibweise und Gebärdensprach-Zusatz – „NANO“/„nano“, „Das schaffst du
    nie!“/„… nie“, „Gesichter & Geschichten in Gebärdensprache“ sind dieselbe Sendung."""
    return key(SIGN_LANGUAGE.sub('',str(topic or '')))

def _series_tiles(c):
    """{show_key: {groups: {(Themenschlüssel, Titelschlüssel): Werke}, raw: {Themenschlüssel: {Themen}}, keys, states, db, works,
    manual}} über alle Serienwerke (eine Abfrage)."""
    tiles={}
    # 0.6.244 (BEFUND-06243: Lesung 8,5 s am Mac): mit dem Index work_tile reicht ein Durchlauf über den Index, ohne die
    # Metadaten jedes Serienwerks zu lesen und ohne Sortierung; ohne ihn (vor build_deferred_indexes) wie bisher
    indexed=' INDEXED BY work_tile' if c.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='work_tile'").fetchone() else ''
    for show,topic,title,state,prov,n in c.execute("""SELECT show_key,topic,title,state,"""+_TILE_PROVIDER_SQL+""",
            COUNT(*) FROM works"""+indexed+""" WHERE kind='series' AND COALESCE(show_key,'')!='' GROUP BY show_key,topic,title,state,5"""):
        _tile_add(tiles,show,topic,title,state,prov,n,False)
    for show in list(tiles):_tile_derive(tiles,show)
    return tiles

# 0.6.244: verschachteltes CASE (garantiert erst json_valid, dann json_extract), weil der Ausdruck jetzt auch im Index work_tile steht –
# ein Fehler dort würde jedes Schreiben eines Werks mit kaputten Metadaten abbrechen
_TILE_PROVIDER_SQL="""CASE WHEN json_valid(meta) THEN CASE WHEN COALESCE(json_extract(meta,'$.reference_id'),'')!='' THEN json_extract(meta,'$.provider') END END"""
# 0.6.244: Kachel-Lesung aus dem Index (show_key, topic, title, state, Anbieter) – Ausdruck genau wie in _series_tiles
TILE_INDEX_SQL="CREATE INDEX IF NOT EXISTS work_tile ON works(show_key,topic,title,state,("+_TILE_PROVIDER_SQL+")) WHERE kind='series'"

def _tile_add(tiles,show,topic,title,state,prov,n,derive=True):
    """Zählt n Werke (Thema, Titel, Zustand, Anbieter) in die Kachel show; n < 0 nimmt sie heraus (patch_tiles). Neben den
    Feldern, die die Regeln lesen (groups, raw, keys, states, db, works, wikidata), führt sie Zähler (_state_n, _raw_n), damit
    Herausnehmen genau wieder den Stand einer frischen Lesung ergibt. derive=False: keys/states/raw erst später (_tile_derive)."""
    t=tiles.setdefault(show,{'groups':{},'raw':{},'keys':set(),'states':set(),'db':0,'works':0,'_state_n':{},'_raw_n':{}})
    g=(topic_key(topic),key(title))
    t['groups'][g]=t['groups'].get(g,0)+n
    if t['groups'][g]<=0:del t['groups'][g]
    t['_state_n'][state]=t['_state_n'].get(state,0)+n
    if t['_state_n'][state]<=0:del t['_state_n'][state]
    r=(g[0],topic or '')
    t['_raw_n'][r]=t['_raw_n'].get(r,0)+n
    if t['_raw_n'][r]<=0:del t['_raw_n'][r]
    t['works']+=n
    if prov in DATABASE_SERIES_PROVIDERS:t['db']+=n
    elif prov=='Wikidata':
        t['wikidata']=t.get('wikidata',0)+n
        if t['wikidata']<=0:del t['wikidata']
    if derive:_tile_derive(tiles,show)

def _tile_derive(tiles,show):
    t=tiles.get(show)
    if t is None:return
    if t['works']<=0:
        del tiles[show];return
    t['keys']={x[1] for x in t['groups']}
    t['states']=set(t['_state_n'])
    raw={}
    for (tk,tp) in t['_raw_n']:raw.setdefault(tk,set()).add(tp)
    t['raw']=raw

PATCH_TILES_MAX=3000   # Züge; darüber liest der Kachel-Lauf neu (patch_tiles ~0,2 ms je Werk, Lesung 1–4 s)

def patch_tiles(c,tiles,moves):
    """0.6.233 (BEFUND-06232 L1: nach jeder Regel mit Zügen las der Kachel-Lauf alle Serienkacheln neu, je ~4 s): trägt die Züge
    [(work id, show_key)] VOR dem Schreiben in die gemeinsame Lesung ein – Ergebnis gleich einer frischen _series_tiles-Lesung
    nach apply_topic_tiles. Liest nur die bewegten Werke, zählt gleiche Werkarten zusammen."""
    ids=list(dict(moves));target=dict(moves)
    agg={}
    for start in range(0,len(ids),400):
        part=ids[start:start+400]
        for wid,show,topic,title,state,prov in c.execute("""SELECT id,show_key,topic,title,state,"""+_TILE_PROVIDER_SQL+""" FROM works
                WHERE kind='series' AND id IN (%s)"""%','.join('?'*len(part)),part):
            new=target.get(wid)
            if not new or new==show:continue
            k=(show,new,topic,title,state,prov);agg[k]=agg.get(k,0)+1
    touched=set()
    for (show,new,topic,title,state,prov),n in agg.items():
        if show:_tile_add(tiles,show,topic,title,state,prov,-n,False);touched.add(show)
        _tile_add(tiles,new,topic,title,state,prov,n,False);touched.add(new)
    for show in touched:_tile_derive(tiles,show)
    return tiles

TINY_DB_TILE=TOPIC_MAJORITY_MIN   # Werke; darunter ist eine Datenbank-Kachel „klein“

def small_db_tile_moves(c,tiles=None):
    """0.6.222 (probe_06221_rest nach 0.6.221: 275 Doppelkacheln, ~60 davon eine große Ausgaben-Kachel – „heute plus“ 449,
    „Brandenburg aktuell“ 284, „Alle Wetter!“ 493 – neben einer winzigen Datenbank-Kachel aus 1–4 erkannten Folgen derselben Sendung):
    die winzige Kachel steht in der großen. Umgekehrt (Ausgaben in die Datenbank-Kachel, edition_tile_moves) gilt erst ab 5 Werken.
    Nur wenn
    – die kleine Kachel ausschließlich Werke mit Datenbank-Kennung hält (< 5), keins manuell bestätigt,
    – die große Kachel keine Datenbank-Kennung hat, nur einen Namen trägt und mehr Werke hat,
    – Name und führendes Thema gleich sind (Schreibweise egal) und die Sender familiengleich (channel_fits).
    Kennungen bleiben (Gäste). [(work id, show_key)]. Read only."""
    tiles=_series_tiles(c) if tiles is None else tiles
    big={}
    for show,t in tiles.items():
        if t['db'] or len(t['keys'])!=1:continue
        g,lead=max(t['groups'].items(),key=lambda x:x[1])
        if not g[0] or not g[1] or lead<EDITION_TOPIC_SHARE*t['works']:continue
        if t['works']>big.get(g,(0,None))[0]:big[g]=(t['works'],show)
    plan=[]
    for show,t in tiles.items():
        if not t['db'] or t['db']!=t['works'] or t['works']>=TINY_DB_TILE or 'manual' in t['states'] or len(t['keys'])!=1:continue
        g,lead=max(t['groups'].items(),key=lambda x:x[1])
        if lead!=t['works']:continue                       # alle unter einem Thema
        n,host=big.get(g,(0,None))
        if not host or host==show or n<=t['works']:continue
        plan.append((show,host))
    if not plan:return []
    channels=_tile_channels(c,{x for pair in plan for x in pair})
    out=[]
    for show,host in plan:
        own=channels.get(show)
        if not own or not channels.get(host) or not channel_fits(own,channels[host]):continue
        for (wid,) in c.execute("SELECT id FROM works WHERE kind='series' AND show_key=?",(show,)):out.append((wid,host))
    return out

def _edition_hosts(tiles,allow=lambda t:True):
    """{(Themenschlüssel, Titelschlüssel): (Werke, show_key)} – größte Kachel je Sendung ohne Datenbank-Kennung, ein Name, führendes
    Thema ≥ EDITION_TOPIC_SHARE."""
    big={}
    for show,t in tiles.items():
        if t['db'] or len(t['keys'])!=1 or not allow(t):continue
        g,lead=max(t['groups'].items(),key=lambda x:x[1])
        if not g[0] or not g[1] or lead<EDITION_TOPIC_SHARE*t['works']:continue
        if t['works']>big.get(g,(0,None))[0]:big[g]=(t['works'],show)
    return big

def _tile_identity(c,show):
    """(Anbieter, Kennung, Werke, späteste Sendung) der Werke einer Kachel, wenn alle genau eine Kennung tragen; sonst None."""
    rows=c.execute("""SELECT json_extract(meta,'$.provider'),CAST(json_extract(meta,'$.reference_id') AS TEXT),COUNT(*),
        MAX((SELECT MAX(CAST(json_extract(o.payload,'$.timestamp') AS INTEGER)) FROM offers o WHERE o.work_id=works.id AND json_valid(o.payload)))
        FROM works WHERE kind='series' AND show_key=? AND json_valid(meta) GROUP BY 1,2""",(show,)).fetchall()
    return tuple(rows[0]) if len(rows)==1 and rows[0][1] else None

def ended_db_tile_moves(c,tiles=None,now=None):
    """0.6.226 (probe_06225_rest, „kennungen“: SRF „Zur Nacht“ IMDb 1967 63 + Sendung 52, „Antenne“ 1962 44 + 56, „Mainz bleibt Mainz“
    1965 66 + 41, „Schauplatz“, „myZambo“, „5GEGEN5“, „Zebra“ …): eine Datenbank-Kachel aus genau einer IMDb-Serienkennung, deren Reihe
    laut Archiv seit über TILE_HOST_ENDED_YEARS Jahren beendet ist und deren Werke erst danach gesendet wurden, darf keine Ausgaben
    aufnehmen (Heureka) – sie steht stattdessen in der Ausgaben-Kachel derselben Sendung (gleicher Name, gleiches führendes Thema,
    familiengleich), gleich welche größer ist. Keine manuell bestätigten Werke. Kennungen bleiben (Gäste). Ohne IMDb-Archiv nichts.
    [(work id, show_key)]. Read only."""
    import imdb_archive
    archive=imdb_archive.ACTIVE
    if not (getattr(archive,'updated',0) and hasattr(archive,'_lookup')):return []
    tiles=_series_tiles(c) if tiles is None else tiles
    big=_edition_hosts(tiles)
    year=time.gmtime(now or time.time()).tm_year
    plan=[]
    for show,t in tiles.items():
        if t['db']!=t['works'] or t['works']<TINY_DB_TILE or 'manual' in t['states'] or len(t['keys'])!=1:continue
        g,lead=max(t['groups'].items(),key=lambda x:x[1])
        if lead<EDITION_TOPIC_SHARE*t['works']:continue
        n,host=big.get(g,(0,None))
        if not host or host==show:continue
        ident=_tile_identity(c,show)
        if not ident or ident[0]!='IMDb Offline':continue
        try:info=archive._lookup('SELECT startYear,endYear FROM title_basics WHERE tconst=?',(ident[1],),('series_years',ident[1]))
        except Exception:info=None
        end=info[0]['endYear'] if info else None
        if not end or end>=year-TILE_HOST_ENDED_YEARS:continue
        try:aired=time.gmtime(int(ident[3])).tm_year
        except (TypeError,ValueError,OverflowError,OSError):continue
        if aired<=end+1:
            # 0.6.231 (probe_06230_rest „kennungen“: SRF „Schauplatz“ 1980–1990, „Netto“, „Antenne“, „Ventil“, „Mikado“ …): Archiv-
            # Ausgaben tragen ihr Erstsendedatum. Liegen auch die Ausgaben der anderen Kachel in der Laufzeit der Reihe, ist es dieselbe
            # Sendung; die kleinere Kachel steht in der größeren.
            start=info[0]['startYear'] if info else None
            if not start or not _aired_within(c,host,start,end):continue
            plan.append((show,host) if t['works']<=n else (host,show));continue
        plan.append((show,host))
    return _fitting_moves(c,plan)

ARCHIVE_AIRED_SHARE=0.8

def _aired_within(c,show,start,end):
    """0.6.231: Sind ≥ ARCHIVE_AIRED_SHARE der Werke einer Kachel (späteste Sendung je Werk) in den Jahren start−1 … end+1 gesendet?"""
    years=[]
    for (ts,) in c.execute("""SELECT (SELECT MAX(CAST(json_extract(o.payload,'$.timestamp') AS INTEGER)) FROM offers o WHERE o.work_id=works.id
            AND json_valid(o.payload)) FROM works WHERE kind='series' AND show_key=?""",(show,)):
        try:years.append(time.gmtime(int(ts)).tm_year)
        except (TypeError,ValueError,OverflowError,OSError):years.append(None)
    if not years:return False
    return sum(1 for y in years if y and start-1<=y<=end+1)>=ARCHIVE_AIRED_SHARE*len(years)

def wikidata_tile_moves(c,tiles=None):
    """0.6.226 (probe_06225_rest: KiKA „ENE MENE BU“ Wikidata Q42897625 184 + Sendung 119, zwei Kacheln nur wegen des Jahres der
    Wikidata-Angabe): eine Kachel, deren Werke nur eine Wikidata-Kennung (und Sendungsausgaben) tragen, und die Ausgaben-Kachel derselben
    Sendung (gleicher Name, gleiches führendes Thema, familiengleich) werden eine; die kleinere steht in der größeren. Kennungen bleiben.
    [(work id, show_key)]. Read only."""
    tiles=_series_tiles(c) if tiles is None else tiles
    plain=_edition_hosts(tiles,lambda t:not t.get('wikidata'))
    plan=[]
    for show,t in tiles.items():
        if t['db'] or not t.get('wikidata') or 'manual' in t['states'] or len(t['keys'])!=1:continue
        g,lead=max(t['groups'].items(),key=lambda x:x[1])
        if lead<EDITION_TOPIC_SHARE*t['works']:continue
        n,other=plain.get(g,(0,None))
        if not other or other==show:continue
        plan.append((other,show) if t['works']>=n else (show,other))
    return _fitting_moves(c,plan)

GENERIC_PAIR_MIN_KEY=10   # Zeichen des Titelschlüssels; kürzere Namen („Indien“, „Vietnam“, „Psycho“) sind zu mehrdeutig

def generic_topic_tile_moves(c,tiles=None):
    """0.6.228 (probe_06227_rest, „themen“: 3sat „Wildes Indochina“ IMDb 6 unter „Filme, Dokus, Kabarett“ + Sendung 3 unter „Natur“,
    „Big Pacific“ TVDB 4 (ZDFinfo) + Sendung 4 (3sat, „Natur“), „Techno House Deutschland“, „Mobutu“, „Aufschneider“ … – rund 30
    Fälle): zwei Kacheln desselben Namens, von denen mindestens eine nur ein Rubrik-Thema trägt („Natur“, „Reise“, „Dokumentationen“,
    „Film“, ARTE-Rubriken), werden eine, wenn es zu dem Namen genau eine Datenbank-Kachel (eine Kennung) und genau eine Kachel ohne
    Datenbank-Kennung gibt, der Name eindeutig genug ist (≥ GENERIC_PAIR_MIN_KEY Zeichen), die Sender familiengleich sind und nichts
    manuell bestätigt ist. Die kleinere steht in der größeren (gleich groß: in der Datenbank-Kachel). Kennungen bleiben.
    [(work id, show_key)]. Read only."""
    import metadata
    tiles=_series_tiles(c) if tiles is None else tiles
    by_key={}
    for show,t in tiles.items():
        if len(t['keys'])!=1 or 'manual' in t['states']:continue
        k=next(iter(t['keys']))
        if len(k)<GENERIC_PAIR_MIN_KEY:continue
        by_key.setdefault(k,[]).append(show)
    plan=[]
    for k,shows in by_key.items():
        if len(shows)!=2:continue
        db=[s for s in shows if tiles[s]['db'] and tiles[s]['db']==tiles[s]['works']]
        plain=[s for s in shows if not tiles[s]['db'] and not tiles[s].get('wikidata')]
        if len(db)!=1 or len(plain)!=1:continue
        d,p=db[0],plain[0]
        topics=[]
        for s in (d,p):
            raw=tiles[s]['raw'];g,_=max(tiles[s]['groups'].items(),key=lambda x:x[1])
            topics.append(sorted(raw.get(g[0],{''}))[0])
        if topics[0] and topics[1] and topic_key(topics[0])==topic_key(topics[1]):continue     # gleiches Thema: andere Regeln
        if not any(metadata.generic_topic(t) for t in topics if t):continue
        if c.execute("""SELECT COUNT(DISTINCT json_extract(meta,'$.provider')||':'||json_extract(meta,'$.reference_id')) FROM works
                WHERE kind='series' AND show_key=?""",(d,)).fetchone()[0]!=1:continue
        if not generic_pair_evidence(c,d,p,k):continue        # 0.6.229 G1/G2: gleicher Name allein reicht nicht
        plan.append((p,d) if tiles[p]['works']<=tiles[d]['works'] else (d,p))
    return _fitting_moves(c,plan)

GENERIC_PAIR_DURATION_SHARE=0.005   # 0.6.229: gleiche Folge = Laufzeit bis auf 0,5 % (≈13 s bei 45 min); G1 lag 64 s daneben
# 0.6.230 (BEFUND-06229 B1: „Der Club der singenden Metzger“ nur über „audiodeskription“ belegt): Fassungswörter sind kein Folgentitel
GENERIC_PART=re.compile(r'\b(?:folge|teil|part|episode|staffel|ep|audiodeskription|hörfassung|horfassung|originalversion|originalfassung'
                        r'|gebardensprache|untertitel|untertitelt|omu|ov|dgs|ad|klare sprache|einfache sprache|version|fassung)\b|\b\d+\b')

def _generic_offer_evidence(c,show,name_key):
    """(Folgentitel-Schlüssel, Laufzeiten) der aktiven Angebote einer Kachel. Folgentitel = Angebotstitel ohne den
    Kachelnamen und ohne Teil-/Folgenzähler; zu kurze Reste (< 4 Zeichen) zählen nicht."""
    titles,durations=set(),[]
    for title,duration in c.execute("""SELECT json_extract(o.payload,'$.title'),CAST(json_extract(o.payload,'$.duration') AS INTEGER)
            FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1 WHERE w.kind='series' AND w.show_key=? AND json_valid(o.payload)""",(show,)):
        if duration and duration>0:durations.append(duration)
        rest=' '.join(GENERIC_PART.sub(' ',key(title).replace(name_key,' ')).split())
        if len(rest)>=4:titles.add(rest)
    return titles,durations

def generic_pair_evidence(c,a,b,name_key):
    """0.6.229 (BEFUND-06228 G1 „Die ersten Menschen“: Phoenix-Folge der Reihe „1491“ ≠ Terra-X-Zweiteiler; G2 „Mythos Kongo“
    zwei- gegen dreiteilig): zwei gleichnamige Kacheln sind nur dann dieselbe Sendung, wenn mindestens ein Folgentitel gleich ist
    oder eine Laufzeit bis auf GENERIC_PAIR_DURATION_SHARE übereinstimmt (gleiche Folge, andere Ausstrahlung oder Sprachfassung)."""
    ta,da=_generic_offer_evidence(c,a,name_key)
    tb,db=_generic_offer_evidence(c,b,name_key)
    if ta&tb:return True
    db=sorted(db)
    import bisect
    for x in da:
        i=bisect.bisect_left(db,x*(1-GENERIC_PAIR_DURATION_SHARE))
        if i<len(db) and db[i]<=x*(1+GENERIC_PAIR_DURATION_SHARE):return True
    return False

SENDER_DB_MIN_KEY=5   # Zeichen des Titelschlüssels

def _tile_identities(c,show):
    """{(Anbieter, Kennung): Werke} einer Kachel."""
    return {(p or '',str(r or '')):n for p,r,n in c.execute("""SELECT json_extract(meta,'$.provider'),CAST(json_extract(meta,'$.reference_id') AS TEXT),
        COUNT(*) FROM works WHERE kind='series' AND show_key=? AND json_valid(meta) GROUP BY 1,2""",(show,))}

def _only_family(channels,fam):
    """Führen in der Kachel (führender Sender oder ≥ CHANNEL_SHARE) nur Sender der Familie fam oder gemeinsame/unbekannte Sender?"""
    if not channels:return True
    total=sum(channels.values());lead=max(channels.items(),key=lambda x:(x[1],x[0]))[0]
    for ch,n in channels.items():
        if ch!=lead and n<CHANNEL_SHARE*total or ch in _SHARED:continue
        fams=channel_families(ch)
        if fams and fam not in fams:return False
    return True

def sender_db_tile_moves(c,tiles=None):
    """0.6.230 (probe_06229_rest, Ursache „sender_db“ 40: „Aktuelle Stunde“ WDR-Senderkennung 687 + IMDb 24, „Druckfrisch“, „SWR Sport“,
    „DAS! Rote Sofa“, „Tierärztin Dr. Mertens“, „Feuer & Flamme“, „aspekte“ …): zu einem Namen genau zwei Kacheln – eine, in der eine
    Senderkennung (ARD/ZDF Mediathek) führt und Datenbank-Kennungen höchstens als Splitter (< TINY_DB_TILE Werke) vorkommen, und eine
    reine Datenbank-Kachel. Sie werden eine, wenn das führende Thema gleich ist, beide Kacheln nur Sender der Familie der Senderkennung
    (oder gemeinsame) führen und nichts manuell bestätigt ist. Nicht: Extra 3 (TMDB 490 neben der Senderkennung), Reporter (funk ↔
    SRF/DW), Hungry (anderes Thema). Die kleinere steht in der größeren (gleich groß: in der Datenbank-Kachel). Kennungen bleiben.
    [(work id, show_key)]. Read only."""
    tiles=_series_tiles(c) if tiles is None else tiles
    by_key={}
    for show,t in tiles.items():
        if len(t['keys'])!=1 or 'manual' in t['states']:continue
        k=next(iter(t['keys']))
        if len(k)>=SENDER_DB_MIN_KEY:by_key.setdefault(k,[]).append(show)
    plan=[];fams={}
    for k,shows in by_key.items():
        if len(shows)!=2:continue
        db=[s for s in shows if tiles[s]['works'] and tiles[s]['db']==tiles[s]['works']]
        other=[s for s in shows if s not in db]
        if len(db)!=1 or len(other)!=1:continue
        d,s=db[0],other[0]
        if tiles[s].get('wikidata') or tiles[s]['db']>=TINY_DB_TILE:continue
        lead=lambda x:max(tiles[x]['groups'].items(),key=lambda y:y[1])[0][0]
        if not lead(d) or lead(d)!=lead(s):continue
        ids=_tile_identities(c,s)
        if not ids:continue
        (prov,_),n=max(ids.items(),key=lambda x:x[1])
        if prov not in SENDER_PROVIDER_FAMILIES:continue
        pair=(d,s) if tiles[d]['works']<tiles[s]['works'] else (s,d)
        plan.append(pair);fams[pair]=SENDER_PROVIDER_FAMILIES[prov]
    if not plan:return []
    channels=_tile_channels(c,{x for pair in plan for x in pair})
    plan=[pair for pair in plan if all(_only_family(channels.get(x),fams[pair]) for x in pair)]
    return _fitting_moves(c,plan)

DB_PAIR_YEARS=4   # Jahre; zwei Datenbank-Einträge derselben Sendung weichen oft um ein, zwei Jahre ab (Erstsendung/Produktion)

def db_pair_tile_moves(c,tiles=None):
    """0.6.231 (probe_06230_rest „kennungen“: ARTE „Mit offenen Augen“ TMDB 2023 315 + TVDB 2022 160, „Bergfreundinnen“ TMDB/TVDB,
    „Im Land der Feuerberge“ TMDB 3sat/IMDb ZDFinfo, „Unser Land in den 50ern“ TVDB/IMDb …): zu einem Namen genau zwei reine
    Datenbank-Kacheln, deren führende Kennungen von VERSCHIEDENEN Datenbanken stammen (zwei Kennungen derselben Datenbank sind zwei
    Reihen), deren Jahre höchstens DB_PAIR_YEARS auseinanderliegen, mit gleichem führenden Thema, familiengleich, nichts manuell und mit
    Beleg wie generic_pair_evidence (gleicher Folgentitel oder Laufzeit ±0,5 %). Die kleinere steht in der größeren. Kennungen bleiben.
    [(work id, show_key)]. Read only."""
    tiles=_series_tiles(c) if tiles is None else tiles
    by_key={}
    for show,t in tiles.items():
        if len(t['keys'])!=1 or 'manual' in t['states'] or not t['works'] or t['db']!=t['works']:continue
        k=next(iter(t['keys']))
        if len(k)>=SENDER_DB_MIN_KEY:by_key.setdefault(k,[]).append(show)
    plan=[]
    for k,shows in by_key.items():
        if len(shows)!=2:continue
        a,b=shows
        lead=lambda x:max(tiles[x]['groups'].items(),key=lambda y:y[1])[0][0]
        if not lead(a) or lead(a)!=lead(b):continue
        info=[]
        for x in (a,b):
            row=c.execute("""SELECT json_extract(meta,'$.provider'),CAST(json_extract(meta,'$.year') AS INTEGER),COUNT(*) n FROM works
                WHERE kind='series' AND show_key=? AND json_valid(meta) GROUP BY 1,2 ORDER BY n DESC LIMIT 1""",(x,)).fetchone()
            info.append(row)
        if not info[0] or not info[1] or info[0][0]==info[1][0]:continue
        if info[0][1] and info[1][1] and abs(info[0][1]-info[1][1])>DB_PAIR_YEARS:continue
        if not generic_pair_evidence(c,a,b,k):continue
        plan.append((a,b) if tiles[a]['works']<tiles[b]['works'] or tiles[a]['works']==tiles[b]['works'] and a<b else (b,a))
    return _fitting_moves(c,plan)

TINY_BESIDE_HOST_MIN=20   # Werke der großen Kachel
TINY_BESIDE_FACTOR=5      # die große Kachel hat mindestens so viel mal mehr Werke

def tiny_beside_tile_moves(c,tiles=None):
    """0.6.232 (probe_06231_rest „jahre_db“/„themen“: „ZDF.reportage“ TMDB 176 + TVDB 1 (1994), „NETZ NATUR“ TVDB 103 + IMDb 1 unter
    „3sat“, „Hessenreporter“, „Land der Berge“, „Literaturclub“ TMDB 176 + IMDb 4, „ARTE Reportage“ TVDB 299 + TMDB 2 …): eine winzige
    reine Datenbank-Kachel (< TINY_DB_TILE Werke, eine Kennung, nichts manuell) neben genau einer großen Kachel desselben Namens
    (≥ TINY_BESIDE_HOST_MIN und ≥ TINY_BESIDE_FACTOR-mal so viele Werke) – anders als small_db_tile_moves darf die große eine
    Datenbank-Kennung tragen. Gleiches führendes Thema genügt; trägt die kleine nur ein Rubrik-Thema („3sat“, „Dokumentationen“),
    braucht es den Beleg wie generic (Folgentitel/Laufzeit). Andere echte Themen bleiben getrennt (Nordmagazin – Land und Leute,
    Wir im Saarland – Service, Frontal 21, My Move 3). Name ≥ SENDER_DB_MIN_KEY Zeichen, familiengleich. Kennungen bleiben.
    [(work id, show_key)]. Read only."""
    import metadata
    tiles=_series_tiles(c) if tiles is None else tiles
    by_key={}
    for show,t in tiles.items():
        if len(t['keys'])!=1:continue
        k=next(iter(t['keys']))
        if len(k)>=SENDER_DB_MIN_KEY:by_key.setdefault(k,[]).append(show)
    plan=[]
    for k,shows in by_key.items():
        if len(shows)!=2:continue
        small,big=sorted(shows,key=lambda s:(tiles[s]['works'],s))
        ts,tb=tiles[small],tiles[big]
        if ts['db']!=ts['works'] or ts['works']>=TINY_DB_TILE or 'manual' in ts['states']:continue
        if tb['works']<max(TINY_BESIDE_HOST_MIN,TINY_BESIDE_FACTOR*ts['works']):continue
        gs,lead=max(ts['groups'].items(),key=lambda x:x[1])
        if lead!=ts['works']:continue
        gb,_=max(tb['groups'].items(),key=lambda x:x[1])
        if gs[0]!=gb[0]:
            topic=sorted(ts['raw'].get(gs[0],{''}))[0]
            if not topic or not metadata.generic_topic(topic) or not generic_pair_evidence(c,small,big,k):continue
        if c.execute("""SELECT COUNT(DISTINCT json_extract(meta,'$.provider')||':'||json_extract(meta,'$.reference_id')) FROM works
                WHERE kind='series' AND show_key=?""",(small,)).fetchone()[0]!=1:continue
        plan.append((small,big))
    return _fitting_moves(c,plan)

def _fitting_moves(c,plan):
    if not plan:return []
    channels=_tile_channels(c,{x for pair in plan for x in pair})
    out=[]
    for show,host in plan:
        own=channels.get(show)
        if not own or not channels.get(host) or not channel_fits(own,channels[host]):continue
        for (wid,) in c.execute("SELECT id FROM works WHERE kind='series' AND show_key=?",(show,)):out.append((wid,host))
    return out

def _tile_channels(c,shows):
    """{show_key: {sender: Zahl der aktiven Angebote}} (Kleinschreibung) aus den Angeboten der Werke."""
    out={};shows=list(shows)
    for start in range(0,len(shows),400):
        part=shows[start:start+400]
        for show,ch,n in c.execute("""SELECT w.show_key,lower(trim(json_extract(o.payload,'$.channel'))),COUNT(*) FROM works w
                JOIN offers o ON o.work_id=w.id AND o.active=1 WHERE w.kind='series' AND w.show_key IN (%s) AND json_valid(o.payload)
                GROUP BY 1,2"""%','.join('?'*len(part)),part):
            if ch:out.setdefault(show,{})[ch]=n
    return out

def _edition_host_ok(c,host,topics):
    """Datenbank-Kennung der Gastgeber-Kachel (häufigste unter dem Thema); IMDb: im Archiv bekannt und nicht seit über
    TILE_HOST_ENDED_YEARS Jahren beendet (Heureka). topics: die Schreibweisen des Themas (0.6.222: „NANO“/„nano“)."""
    topics=[topics] if isinstance(topics,str) else sorted(topics)
    row=c.execute("""SELECT json_extract(meta,'$.provider') p,CAST(json_extract(meta,'$.reference_id') AS TEXT) r,COUNT(*) n FROM works
        WHERE kind='series' AND show_key=? AND topic IN (%s) AND json_valid(meta) AND json_extract(meta,'$.provider') IN (%s)
        GROUP BY p,r ORDER BY n DESC LIMIT 1"""%(','.join('?'*len(topics)),','.join('?'*len(DATABASE_SERIES_PROVIDERS))),(host,*topics)+tuple(DATABASE_SERIES_PROVIDERS)).fetchone()
    if not row:return False
    if row[0]!='IMDb Offline':return True
    import imdb_archive
    archive=imdb_archive.ACTIVE
    try:
        if not (getattr(archive,'updated',0) and hasattr(archive,'_lookup')):return False
        info=archive._lookup('SELECT startYear,endYear FROM title_basics WHERE tconst=?',(row[1],),('series_years',row[1]))
    except Exception:return False
    if not info:return False
    ended=info[0]['endYear']
    if not (ended and ended<time.gmtime().tm_year-TILE_HOST_ENDED_YEARS):return True
    # 0.6.238 (probe_06236_rest „Im Knast“ IMDb 2015–2017, 5 von 7 Folgen bestätigt, daneben 2 Ausgaben): eine beendete Reihe, deren
    # Folgen bestätigt sind, ist keine falsche Kennung (Heureka: nichts bestätigt) – die Ausgaben sind Wiederholungen
    verified=c.execute("""SELECT COUNT(*) FROM works WHERE kind='series' AND show_key=? AND json_valid(meta)
        AND json_extract(meta,'$.provider')=? AND CAST(json_extract(meta,'$.reference_id') AS TEXT)=?
        AND COALESCE(json_extract(meta,'$.episode_verified'),0)=1""",(host,row[0],row[1])).fetchone()[0]
    return verified>=EDITION_ENDED_VERIFIED_MIN and 2*verified>=row[2]

def tile_inputs_signature(c):
    """0.6.207 (BEFUND-06206: der Leerlauf-Lauf „eine Sendung – eine Kennung“ + Kacheln wiederholte alle 6 h die volle Arbeit):
    ein Lesedurchgang über die Serienwerke (Zahl, Zustände, Thema, Metadaten-Längen, show_key-Ziffern, verknüpft je Werk) als
    Fingerabdruck der Eingaben. Gleicher Abdruck → nichts hat sich geändert, der Lauf kann entfallen."""
    h="'0123456789abcdef'"
    row=c.execute(("""SELECT COUNT(*),TOTAL(length(meta)),TOTAL(length(topic)),TOTAL(state='matched'),TOTAL(state='identified'),
        TOTAL(state='manual'),TOTAL(state='format'),
        TOTAL((instr(%s,substr(show_key,1,1))*16+instr(%s,substr(show_key,2,1))+instr(%s,substr(show_key,-1,1))*256+1)*(length(meta)%%997+1)),
        TOTAL((instr(%s,substr(show_key,3,1))+1)*(length(topic)%%101+1))
        FROM works WHERE kind='series'""")%(h,h,h,h)).fetchone()
    return [float(x or 0) for x in row]

class _Tiles(list):
    """0.6.207 (BEFUND-06206): Liste der Kachel-Züge mit Mengen für die Doppelt-Prüfung – vorher je Prüfung ein Durchlauf über
    die ganze Liste (quadratisch, Minuten bei vielen Zügen)."""
    def __init__(self):
        super().__init__();self.pairs=set();self.wids=set()
    def add(self,wid,target):
        if (wid,target) in self.pairs:return
        self.pairs.add((wid,target));self.wids.add(wid);self.append((wid,target))

def topic_tile_moves(c):
    """0.6.202: [(work id, show_key)] – bestätigte Folgen einer weichenden Kennung in die Kachel der führenden (read only)."""
    tiles=_Tiles()
    topic_majority_moves(c,tiles)
    return tiles

def apply_topic_tiles(c,tiles):
    """Writes [(work id, show_key)]; the work is marked tile_guest (propagate_series leaves its identity). Counts changed works
    (also a guest placed by 0.6.202–0.6.204 that only gets the mark now)."""
    done=0
    for wid,show in tiles:
        done+=c.execute("""UPDATE works SET show_key=?,meta=json_set(CASE WHEN json_valid(meta) THEN meta ELSE '{}' END,'$.tile_guest',1) WHERE id=?
            AND (show_key!=? OR NOT json_valid(meta) OR COALESCE(json_extract(meta,'$.tile_guest'),0)=0)""",(show,wid,show)).rowcount
    return done

def apply_topic_majority(c,moves):
    """Writes [(work id, meta, (topic, provider, reference))] from topic_majority_moves (only works still identified and
    unverified); the series template of the yielding identity for that topic goes, so new offers are not seeded with it."""
    done=0
    for topic,provider,ref in {x[2] for x in moves}:
        c.execute('DELETE FROM series_templates WHERE topic=? AND provider=? AND reference=?',(key(topic),provider,ref))
    for wid,m,_ in moves:
        cur=c.execute("""UPDATE works SET title=?,year=?,show_key=?,meta=? WHERE id=? AND state='identified'
            AND COALESCE(json_extract(meta,'$.episode_verified'),0)=0""",(m['title'],m.get('year'),showkey(m),json.dumps(m),wid))
        if cur.rowcount:
            done+=1
            c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,))
            for genre in normalized_genres(m.get('genres')):c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,genre))
    return done

def sender_series_works(c):
    """0.6.183: ids of series works identified only by a sender identity whose topic has a database series of that name.
    0.6.192: only unverified ones („identified“, no confirmed episode) – a matched work is never searched again for this."""
    import broadcaster
    out=[]
    for wid,title,topic in c.execute("""SELECT id,json_extract(meta,'$.title'),topic FROM works WHERE kind='series'
            AND state='identified' AND json_valid(meta) AND COALESCE(json_extract(meta,'$.episode_verified'),0)=0
            AND json_extract(meta,'$.provider') IN (%s)"""%
            ','.join('?'*len(broadcaster.PROVIDERS)),broadcaster.PROVIDERS).fetchall():
        if topic_database_series(c,title,topic):out.append(wid)
    return out

FOREIGN_SISTER_MIN=3   # Werke der gleichnamigen Sendung der anderen Familie
FOREIGN_CONFIRMED_SHARE=0.1   # ab diesem Anteil bestätigter Folgen ist die Kennung eine echte Serie

def foreign_identity_moves(c):
    """0.6.223 (BEFUND-06222 R1/R2): ungeprüfte Werke unter einer Datenbank-Serienkennung, deren Sender einer anderen Familie
    angehört als die Familie, die die Kennung führt (BR-„Rundschau“ 8 unter SRF-TVDB 323197, BR/ARD-„PULS“ 33 unter SRF-TMDB
    206710). Nur wenn die andere Familie eine eigene gleichnamige Sendung ohne Datenbank-Kennung hat (≥ FOREIGN_SISTER_MIN Werke) –
    sonst bleibt alles (Koproduktionen, Fiktion über ARD/ZDF/ORF/SRF). Bestätigte, manuelle und abgeglichene Werke bleiben.
    [(work id, Sendungsname, show_key der Schwester, 'Anbieter:Kennung')]. Read only."""
    marks=','.join('?'*len(DATABASE_SERIES_PROVIDERS))
    # 0.6.245 (BEFUND-06244: „foreign“ 8,5 s je Lauf auch ohne Zug): der Sender je Werk (WORK_CHANNEL_SQL, eine Unterabfrage mit
    # zwei Sortierungen je Werk) kostete fast die ganze Zeit. Erst die Kennungen ohne Sender lesen und die senderunabhängigen
    # Ausschlüsse anwenden (zu klein, zu viele bestätigte Folgen), dann die Sender nur für die übrigen Werke in einem Durchgang
    # über die Angebote (work_channels). Ergebnis unverändert.
    ids={}
    for wid,title,state,verified,prov,ref in c.execute(("""SELECT id,title,state,COALESCE(json_extract(meta,'$.episode_verified'),0),
            json_extract(meta,'$.provider'),CAST(json_extract(meta,'$.reference_id') AS TEXT) FROM works
            WHERE kind='series' AND json_valid(meta) AND json_extract(meta,'$.provider') IN (%s)
            AND COALESCE(json_extract(meta,'$.reference_id'),'')!=''""")%marks,DATABASE_SERIES_PROVIDERS):
        e=ids.setdefault((prov,ref),{'channels':{},'works':[],'titles':{}})
        e['works'].append((wid,state,verified));e['titles'][key(title)]=e['titles'].get(key(title),0)+1
    # nur Kennungen von Magazinen/Sendungen: kaum bestätigte Folgen (Tatort, SOKO … mit vielen abgeglichenen Folgen bleiben)
    ids={k:e for k,e in ids.items() if len(e['works'])>=TOPIC_MAJORITY_MIN
         and sum(1 for w in e['works'] if w[1] in ('matched','manual') or w[2])<FOREIGN_CONFIRMED_SHARE*len(e['works'])}
    chan=work_channels(c,[w[0] for e in ids.values() for w in e['works']])
    for e in ids.values():
        e['works']=[(wid,state,verified,chan.get(wid)) for wid,state,verified in e['works']]
        for w in e['works']:
            if w[3]:e['channels'][w[3]]=e['channels'].get(w[3],0)+1
    plan=[]
    for (prov,ref),e in ids.items():
        total=len(e['works'])
        fams=host_families(e['channels'])
        if not fams:continue
        foreign=[w for w in e['works'] if family_foreign(w[3],fams)]
        if not foreign or len(foreign)>=CHANNEL_SHARE*total:continue
        k=max(e['titles'].items(),key=lambda x:x[1])[0]
        todo=[w for w in foreign if w[1]=='identified' and not w[2]]
        if k and todo:plan.append(((prov,ref),k,fams,todo))
    if not plan:return []
    keys={k for _,k,_,_ in plan};sisters={}
    for show,title,n in c.execute("""SELECT show_key,title,COUNT(*) FROM works WHERE kind='series' AND COALESCE(show_key,'')!=''
            AND NOT (json_valid(meta) AND json_extract(meta,'$.provider') IN (%s) AND COALESCE(json_extract(meta,'$.reference_id'),'')!='')
            GROUP BY show_key,title"""%marks,DATABASE_SERIES_PROVIDERS):
        if key(title) in keys:
            t=sisters.setdefault(key(title),{}).setdefault(show,{'works':0,'titles':{}})
            t['works']+=n;t['titles'][title]=t['titles'].get(title,0)+n
    channels=_tile_channels(c,{show for k in keys for show in sisters.get(k,{})})
    out=[]
    for ident,k,fams,todo in plan:
        best={}
        for w in todo:
            mine=channel_families(w[3])
            choice=best.get(frozenset(mine))
            if choice is None:
                for show,t in sorted(sisters.get(k,{}).items(),key=lambda x:-x[1]['works']):
                    sf=host_families(channels.get(show))
                    if t['works']>=FOREIGN_SISTER_MIN and sf and sf&mine and not sf&fams:
                        choice=(max(t['titles'].items(),key=lambda x:x[1])[0],show);break
                best[frozenset(mine)]=choice or ()
            if choice:out.append((w[0],choice[0],choice[1],'%s:%s'%ident))
    return out

def stale_guest_identity_moves(c,now=None):
    """0.6.223 (BEFUND-06222 Helix: WDR-„Helix“ mit tt2758950, der SyFy-Serie 2014–2015, als Gast in der WDR-Ausgaben-Kachel):
    ungeprüfte Gäste mit IMDb-Serienkennung in einer Kachel ganz ohne Datenbank-Kennung, deren IMDb-Reihe seit über
    TILE_HOST_ENDED_YEARS Jahren beendet ist und deren Angebot erst nach dem Ende gesendet wurde. Sie werden Beitrag der Sendung
    der Kachel (Gruppierung bleibt). Ohne IMDb-Archiv nichts. [(work id, Sendungsname, show_key, 'IMDb Offline:tt')]. Read only."""
    import imdb_archive
    archive=imdb_archive.ACTIVE
    if not (getattr(archive,'updated',0) and hasattr(archive,'_lookup')):return []
    year=time.gmtime(now or time.time()).tm_year
    rows=c.execute("""SELECT id,show_key,CAST(json_extract(meta,'$.reference_id') AS TEXT) FROM works WHERE kind='series' AND state='identified'
        AND json_valid(meta) AND COALESCE(json_extract(meta,'$.tile_guest'),0)=1 AND COALESCE(json_extract(meta,'$.episode_verified'),0)=0
        AND json_extract(meta,'$.provider')='IMDb Offline'""").fetchall()
    # 0.6.227 (BEFUND-06226 K1: „Die langen großen Ferien“ 21, „Karen in Action“ 7 – echte Serien, nur wiederholt – verloren die
    # Kennung): „beendet und später gesendet“ allein belegt keine falsche Kennung. Nur winzige Kennungen (< TINY_DB_TILE Werke
    # insgesamt) ohne jede bestätigte Folge – Helix (1), Märchen (1); Gäste aus ended_db_tile_moves (ganze Reihen) bleiben.
    per_ref={}
    for _,_,ref in rows:per_ref[ref]=per_ref.get(ref,0)+1
    rows=[r for r in rows if per_ref[r[2]]<TINY_DB_TILE]
    # 0.6.244 (BEFUND-06243: „stale“ 42–48 s je Kachel-Lauf auch ohne Zug): erst die billigen Prüfungen (Gastgeber über
    # INDEXED BY work_listing statt work_type, das GROUP BY title verleitete SQLite zum Durchsuchen aller Serienwerke;
    # Endjahr aus dem Archiv; Sendejahr), die teure Gesamtzählung je Kennung nur noch für die übrigen Kandidaten und
    # mit Textvorfilter instr(meta,…) vor json_extract. Ergebnis unverändert.
    out=[];hosts={};ended={}
    marks=','.join('?'*len(DATABASE_SERIES_PROVIDERS))
    for wid,show,ref in rows:
        if show not in hosts:
            r=c.execute(("""SELECT title,COUNT(*) n FROM works INDEXED BY work_listing WHERE kind='series' AND show_key=? AND NOT (json_valid(meta)
                AND COALESCE(json_extract(meta,'$.tile_guest'),0)=1) AND NOT (json_valid(meta) AND json_extract(meta,'$.provider') IN (%s)
                AND COALESCE(json_extract(meta,'$.reference_id'),'')!='') GROUP BY title ORDER BY n DESC""")%marks,(show,*DATABASE_SERIES_PROVIDERS)).fetchall()
            hosted=c.execute(("""SELECT COUNT(*) FROM works INDEXED BY work_listing WHERE kind='series' AND show_key=? AND COALESCE(json_extract(meta,'$.tile_guest'),0)=0
                AND json_valid(meta) AND json_extract(meta,'$.provider') IN (%s) AND COALESCE(json_extract(meta,'$.reference_id'),'')!=''""")%marks,
                (show,*DATABASE_SERIES_PROVIDERS)).fetchone()[0]
            hosts[show]=r[0][0] if r and not hosted and r[0][1]>=TOPIC_MAJORITY_MIN else None
        if not hosts[show]:continue
        if ref not in ended:
            try:info=archive._lookup('SELECT startYear,endYear FROM title_basics WHERE tconst=?',(ref,),('series_years',ref))
            except Exception:info=None
            ended[ref]=(info[0]['endYear'] if info else None) or None
        end=ended[ref]
        if not end or end>=year-TILE_HOST_ENDED_YEARS:continue
        source=best_source(c,wid) or {}
        try:aired=time.gmtime(int(source.get('timestamp'))).tm_year
        except (TypeError,ValueError,OverflowError,OSError):continue
        if aired<=end+1:continue
        out.append((wid,hosts[show],show,'IMDb Offline:'+str(ref)))
    # 0.6.227 (BEFUND-06226 K1): nur winzige Kennungen (< TINY_DB_TILE Werke insgesamt) ohne jede bestätigte Folge.
    small={};refs=sorted({m[3].split(':',1)[1] for m in out})
    for start in range(0,len(refs),50):
        part=refs[start:start+50]
        for ref,total,confirmed in c.execute("""SELECT CAST(json_extract(meta,'$.reference_id') AS TEXT),COUNT(*),
                TOTAL(state IN ('matched','manual') OR COALESCE(json_extract(meta,'$.episode_verified'),0)=1) FROM works
                WHERE kind='series' AND (%s) AND json_valid(meta) AND json_extract(meta,'$.provider')='IMDb Offline'
                AND CAST(json_extract(meta,'$.reference_id') AS TEXT) IN (%s) GROUP BY 1"""%(' OR '.join(['instr(meta,?)']*len(part)),
                ','.join('?'*len(part))),(*part,*part)):
            small[ref]=total<TINY_DB_TILE and not confirmed
    return [m for m in out if small.get(m[3].split(':',1)[1])]

def release_foreign_identity(c,moves,reason=None):
    """0.6.223: schreibt foreign_identity_moves/stale_guest_identity_moves: das Werk wird Beitrag der Sendung (wie seine Schwestern,
    Zustand 'format', ohne Datenbankabgleich); die alte Kennung steht als foreign_identity in den Metadaten. Nur Werke, die noch
    ungeprüft erkannt sind. Gibt die Zahl zurück."""
    done=0
    for wid,fmt,show,ident in moves:
        row=c.execute("""SELECT * FROM works WHERE id=? AND kind='series' AND state='identified' AND json_valid(meta)
            AND COALESCE(json_extract(meta,'$.episode_verified'),0)=0""",(wid,)).fetchone()
        if not row:continue
        source=best_source(c,wid)
        if not source:continue
        m=seed(source)
        m['foreign_identity']=ident
        file_under_sendung(c,row,m,source,fmt,reason=reason or ('Kennung %s gehört zu einer gleichnamigen Sendung eines anderen '
                           'Senders; Beitrag der Sendung „%s“ (0.6.223).'%(ident,fmt)))
        c.execute('DELETE FROM episode_queue WHERE work_id=?',(wid,))
        done+=1
    return done

# 0.6.184 (Diagnose Pro 29.11.2026 nachmittags, M1: „Kronprinz Rudolf (1/2)“, „Unschuldig (2/2)“, „Der Club der
# singenden Metzger (1/2)“ blieben „prüfen“ ohne Kandidat): IMDb führt solche Zweiteiler nicht als Film, sondern als
# Miniserie mit n Folgen. Teil k von n = Folge k der EINEN gleichnamigen Miniserie mit genau n Folgen (Jahr ±1, sonst
# ohne Jahr nur bei eindeutigem Namen). Wie ein Reihenfilm steht der Teil weiter unter Filme (Mehrteiler-Kachel).
def miniseries_part(m,source):
    """(meta, candidate) for part k of an n-part TV film that IMDb lists as a miniseries, or None."""
    import imdb_archive,metadata
    archive=imdb_archive.ACTIVE
    if (m or {}).get('kind')!='movie' or not getattr(archive,'updated',0):return None
    title=str((source or {}).get('title') or m.get('title') or '')
    part=RUNTIME_PART.search(title) or RUNTIME_PART.search(str(m.get('title') or ''))
    if not part:return None
    k,n=int(part.group(1)),int(part.group(2))
    if not 1<=k<=n or not 2<=n<=6:return None
    base=metadata.query_title(m.get('title') or title)
    base=re.sub(r'\s+[–-]\s+(?:Spielfilm|Fernsehfilm|Film|Zweiteiler|Mehrteiler)\b.*$','',base).strip()
    # 0.6.190 (Probe 06188 B): „Die Piefke Saga (1/4): Der Skandal“, „Auswandern! … (1/3) - Eine neue Welt“ – der Name steht
    # vor der Teilnummer; IMDb führt Zweiteiler auch als tvSeries mit genau n Folgen („Kronprinz Rudolf“, „Der Club der
    # singenden Metzger“, „Unschuldig“ 2018)
    names=[base]
    raw=str(m.get('title') or title)
    cut=RUNTIME_PART.search(raw)
    head=metadata.query_title(raw[:cut.start()]).strip(' -–:') if cut else ''
    if len(head)>=3 and head!=base and not metadata.generic_topic(head):names.append(head)
    if len(base)<3 or metadata.generic_topic(base):
        names=names[1:]
        if not names:return None
    year=m.get('year') or metadata.film_suffix_year(title)
    archive._reader()
    # 0.6.190 (Diagnose Air 0.6.189, E1: „Die Dasslers (k/2)“ → „Rivals Forever – The Sneaker Battle“, „Das weiße Haus am
    # Rhein (k/2)“ → „Hotel Europa“): eine IMDb-Laufzeit der Folge muss zur Dauer des Teils passen (±20 %, mind. 10 min);
    # angezeigt wird der deutsche Titel (Wiederholungen alter Zweiteiler wie „Kronprinz Rudolf“ 2006 bleiben erkennbar)
    duration=int((source or {}).get('duration') or 0)
    fits=[];why=[]
    for name in names:
        hits=archive._lookup('SELECT DISTINCT b.* FROM names x JOIN title_basics b ON b.tconst=x.tconst WHERE x.name=? AND b.titleType IN (?,?) LIMIT 8',
                             (imdb_archive.norm(name),'tvMiniSeries','tvSeries'),('miniseries_title2',imdb_archive.norm(name)))
        if isinstance(year,int) and not isinstance(year,bool):
            hits=[h for h in hits if h['startYear'] and abs(h['startYear']-year)<=1]
        fits=[]
        for h in hits:
            eps=archive._lookup('SELECT e.*,b.primaryTitle,b.runtimeMinutes FROM title_episode e JOIN title_basics b ON b.tconst=e.tconst WHERE e.parentTconst=? LIMIT 12',
                                (h['tconst'],),('miniseries_eps',h['tconst']))
            if len(eps)!=n:
                why.append('%s:%d_folgen'%(h['tconst'],len(eps)));continue
            numbered=[e for e in eps if e['episodeNumber']==k and e['seasonNumber'] in (None,1)]
            if len(numbered)!=1:
                why.append('%s:folge_%d_fehlt'%(h['tconst'],k));continue
            rt=numbered[0]['runtimeMinutes']
            if rt and duration and abs(rt*60-duration)>max(600,rt*60*.2):
                why.append('%s:laufzeit_%d_statt_%d'%(h['tconst'],rt,duration//60));continue
            fits.append((h,numbered[0]))
        if fits:
            base=name;break
    if len(fits)!=1:
        if why or len(fits)>1:
            # 0.6.191 (Mac-Prüfung 0.6.190: „Das weiße Haus am Rhein (2/2)“, „Die Dasslers“ offen): Grund im Protokoll
            try:
                import diagnostics
                diagnostics.event('catalog_mehrteiler_open',title=str(m.get('title') or '')[:90],part='%d/%d'%(k,n),
                                  fits=len(fits),why=why[:4])
            except Exception:pass
        return None
    h,e=fits[0]
    meta=dict(m,kind='series',title=base,episode_title='Teil %d'%k,season=1,episode=k,year=None)
    cand={**meta,'provider':'IMDb Offline','reference_id':h['tconst'],'year':h['startYear'],
          'genres':(h['genres'] or '').split(',') if h['genres'] else [],'genre_source':'IMDb Offline','similarity':1.0,
          'confidence':'high','year_mismatch':False,'episode_verified':True,'episode_reference_id':e['tconst'],
          'runtime_agrees':False,'runtime_mismatch':False,'poster':'','imdb_series_id':h['tconst'],'episode_source':'IMDb Offline',
          'reason':'Teil %d/%d = Folge %d der IMDb-Miniserie „%s“ (%d Folgen)'%(k,n,k,str(h['primaryTitle'] or '')[:80],n),
          'reihe_episode':True,'series_film':1,'series_film_title':('%s (%d/%d)'%(base,k,n))[:200],
          'series_film_year':year if isinstance(year,int) and not isinstance(year,bool) else h['startYear'],
          'film_part':k,'film_parts':n}
    if e['runtimeMinutes']:cand['episode_runtime_seconds']=e['runtimeMinutes']*60
    return meta,cand

MINISERIES_REASON_V06190='Teil %/% = Folge % der IMDb-Miniserie (%'
def miniseries_v06190_works(c):
    """0.6.190: ids of films matched by the 0.6.184 miniseries rule (English IMDb title, no runtime check) and open films
    „Folge – Reihe“ / „(k/n)“ (new Reihe and Mehrteiler rules, Probe 06188) – searched once again."""
    out=[r[0] for r in c.execute("""SELECT id FROM works WHERE state='matched' AND json_valid(meta)
        AND json_extract(meta,'$.reason') LIKE ?""",(MINISERIES_REASON_V06190,))]
    for wid,title in c.execute("""SELECT id,title FROM works WHERE kind='movie' AND state IN ('review','retry')""").fetchall():
        if RUNTIME_PART.search(title or '') or reihe_pairs(title):out.append(wid)
    return out

def unknown_multipart(m,source):
    """0.6.194: work of unknown kind with a part number (k/n) and at least 60 min – checked as part of a miniseries."""
    title=str((source or {}).get('title') or (m or {}).get('title') or '')
    return bool(RUNTIME_PART.search(title) and int((source or {}).get('duration') or 0)>=3600)

def multipart_unknown_v06193_works(c):
    """0.6.193 (Mac-Prüfung 0.6.192, 3: „Das weiße Haus am Rhein (2/2)“, „Die Dasslers (1/2)/(2/2)“ – Art unbekannt, „zu prüfen“,
    nächster Versuch erst in 4 Wochen): offene Werke unbekannter Art mit Teilnummer (k/n), einmal neu gesucht."""
    return [wid for wid,title in c.execute("""SELECT id,title FROM works WHERE kind='unknown' AND state IN ('review','retry')""").fetchall()
            if RUNTIME_PART.search(title or '')]

def reihe_v06184_works(c):
    """0.6.184: ids of open films the new Reihe spellings (reihe_pairs) or the miniseries rule (k/n) can name."""
    import metadata
    rows=c.execute("""SELECT id,title FROM works WHERE kind='movie' AND state IN ('review','retry')
        AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0""").fetchall()
    out=[]
    for wid,title in rows:
        old=[x for x in REIHE_SPLIT.split(metadata.query_title(title or '')) if x.strip()]
        olds={(old[1].strip(),old[0].strip()),(old[0].strip(),old[1].strip())} if len(old)==2 else set()
        # 0.6.184 (Mac-Prüfung 0.6.183, b/c): auch „, 2. Teil“ und Filme mit Senderjahr („Die Giacomettis – … – Dokumentarfilm
        # von …, Schweiz 2023“), deren Titelteil-Regel aus 0.6.183 ohne Neusuche blieb
        if (RUNTIME_PART.search(title or '') or metadata.PART_ORDINAL.search(title or '') or metadata.film_suffix_year(title)
                or any(p not in olds for p in reihe_pairs(title))):out.append(wid)
    return out

def reihe_v06198_works(c):
    """0.6.198: ids of open films with a Reihe pair („Folge – Reihe“) – searched again once, since the Reihe's runtime now
    outweighs a cinema film of the same name as the episode (Wallander, Inspector Mathias; _reihe_ep_is_film)."""
    rows=c.execute("""SELECT id,title FROM works WHERE kind='movie' AND state IN ('review','retry')
        AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0""").fetchall()
    return [wid for wid,title in rows if reihe_pairs(title or '')]

def runtime_works(c):
    """0.6.181: ids of open films „(k/n)“ or with the broadcaster's „- Spielfilm, Land Jahr“ (searched again once)."""
    import metadata
    rows=c.execute("""SELECT id,title FROM works WHERE kind='movie' AND state IN ('review','retry')
        AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0""").fetchall()
    return [r[0] for r in rows if RUNTIME_PART.search(r[1] or '') or metadata.film_suffix_year(r[1])]

def runtime_doc_works(c,kinds=('movie',)):
    """0.6.333: offene Filme, deren gespeicherter IMDb-Film nur an „Laufzeit widersprüchlich“ scheiterte – einmal neu
    suchen (catalog.runtime_explained lässt gekürzte Dokumentarfilme zu). Es wird nichts zugeordnet.
    0.6.335: ``kinds`` – der zweite Lauf nimmt die „unbekannten“ Werke dazu."""
    out=[]
    for wid,meta in c.execute("""SELECT id,meta FROM works WHERE kind IN (%s) AND state"""%','.join("'%s'"%k for k in kinds if k in ('movie','unknown'))+""" IN ('review','retry') AND json_valid(meta)
            AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0 AND meta LIKE '%Laufzeit widerspr%'"""):
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        if any(isinstance(s,dict) and s.get('plausibility_issues')==['Laufzeit widersprüchlich'] and s.get('kind')=='movie'
               and s.get('provider')=='IMDb Offline' for s in m.get('suggestions') or []):out.append(wid)
    return out

def director_works(c):
    """0.6.340: offene Film-/unbekannte Werke mit einem IMDb-Film als gespeichertem Vorschlag, deren Angebot die Regie
    nennt (metadata.named_directors) – einmal neu suchen; der Abgleich mit der IMDb-Regie entscheidet. Nichts wird zugeordnet."""
    import metadata
    out=[]
    for wid,meta in c.execute("""SELECT id,meta FROM works WHERE kind IN ('movie','unknown') AND state IN ('review','retry')
            AND json_valid(meta) AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0 AND meta LIKE '%IMDb Offline%'
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=works.id AND o.active=1)""").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        if not any(isinstance(s,dict) and s.get('kind')=='movie' and s.get('provider')=='IMDb Offline' for s in m.get('suggestions') or []):continue
        source=best_source(c,wid) or {}
        if metadata.named_directors(' '.join(str(source.get(k) or '') for k in ('title','description'))):out.append(wid)
    return out

def runtime_short_works(c):
    """0.6.183: ids of open films with the short part form „Titel (1)“ (searched again once, catalog_service)."""
    rows=c.execute("""SELECT id,title FROM works WHERE kind='movie' AND state IN ('review','retry')
        AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0""").fetchall()
    return [r[0] for r in rows if RUNTIME_PART_SHORT.search(r[1] or '') and not RUNTIME_PART.search(r[1] or '')]

def reihe_works(c):
    """0.6.177: ids of open films whose search title has the form „A – B“ (searched again once, catalog_service)."""
    import metadata
    rows=c.execute("""SELECT id,title FROM works WHERE kind='movie' AND state IN ('review','retry')
        AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0""").fetchall()
    return [r[0] for r in rows if len([x for x in REIHE_SPLIT.split(metadata.query_title(r[1] or '')) if x.strip()])==2]

def film_suffix_works(c):
    """0.6.97: ids of open films/unknown works whose title carries 3sat's „- Spielfilm, Land Jahr“ (searched again)."""
    import metadata
    rows=c.execute("""SELECT id,title FROM works WHERE kind IN ('movie','unknown') AND state IN ('review','retry','pending')
        AND (title LIKE '% - Spielfilm,%' OR title LIKE '% - Fernsehfilm,%' OR title LIKE '% - Dokumentarfilm%' OR title LIKE '% - Kurzfilm,%'
             OR title LIKE '% - Animationsfilm,%' OR title LIKE '% - Fernsehspiel,%' OR title LIKE '% - Stummfilm,%' OR title LIKE '% - Musikfilm,%')""").fetchall()
    return [r[0] for r in rows if metadata.film_suffix_year(r[1])]

def heal_series_spelling(c):
    """Once (0.6.109): series named like their Reihe except for case take the broadcaster's spelling where
    broadcaster_spelling allows it (most offers). Returns (works, {new name: works}, [(show_key, old, new)]) – the
    pairs are kept in catalog_state so that a later version can undo them exactly."""
    best={}
    for show,title,topic,n in c.execute("SELECT show_key,title,topic,COUNT(*) FROM works WHERE kind='series' AND COALESCE(show_key,'')!='' "
                                        "AND COALESCE(topic,'')!='' AND lower(title)=lower(topic) GROUP BY 1,2,3"):
        if n>best.get((show,title),(0,''))[0]:best[(show,title)]=(n,topic)
    done=0;shows={};pairs=[]
    for (show,title),(n,topic) in best.items():
        if topic==title or not broadcaster_spelling(title,topic):continue      # the most frequent spelling decides, not any spelling
        k=c.execute("UPDATE works SET title=?,meta=json_set(meta,'$.title',?) WHERE show_key=? AND title=?",(topic,topic,show,title)).rowcount
        done+=k;shows[topic]=shows.get(topic,0)+k;pairs.append((show,title,topic))
    return done,shows,pairs

def old_spelling_rule_ran(c):
    """The 0.6.106 spelling rule (Mac-Prüfung A1: rund 15.000 Titel schlechter) ran on this catalogue: its merker
    stored 'spelled' (0.6.109 stores only 'moved' there)."""
    st=get_state(c,'series_names_v06106',None)
    return isinstance(st,dict) and 'spelled' in st

def restore_unstyled_series_titles(c):
    """Once (0.6.109), only where the 0.6.106 rule ran: a series title in ganz groß/ganz klein goes back to a mixed
    spelling found in the work's own offers (Thema oder Titel), the most frequent one. Never anything else: on a
    catalogue without the old rule nothing changes. Returns (works, [(show_key, old, new)])."""
    if not old_spelling_rule_ran(c):return 0,[]
    shows={}
    for show,title in c.execute("SELECT DISTINCT show_key,title FROM works WHERE kind='series' AND COALESCE(show_key,'')!=''"):
        if _all_upper(title) or _all_lower(title):shows[(show,title)]={}
    for (show,title),seen in shows.items():
        for topic,name in c.execute("""SELECT json_extract(o.payload,'$.topic'),json_extract(o.payload,'$.title') FROM works w
                JOIN offers o ON o.work_id=w.id WHERE w.show_key=? AND w.title=?""",(show,title)):
            for text in (topic,name):
                text=str(text or '').strip()
                if text and text.casefold()==title.casefold() and not _all_upper(text) and not _all_lower(text):
                    seen[text]=seen.get(text,0)+1
    done=0;pairs=[]
    for (show,title),seen in shows.items():
        if not seen:continue
        best=max(sorted(seen),key=lambda t:seen[t])
        done+=c.execute("UPDATE works SET title=?,meta=json_set(meta,'$.title',?) WHERE show_key=? AND title=?",(best,best,show,title)).rowcount
        pairs.append((show,title,best))
    return done,pairs

# 0.6.117 (Mac-Prüfung 0.6.115/0.6.116: „Dein Song 2023“, „Dein Song 2024“, „Dein Song 2025“ als eigene Kacheln):
# a broadcaster topic „<Reihe> <Jahr>“ names a Staffel/Jahrgang of the Reihe. Sendung filings of several such years
# with the same stem and sender become one Reihe; the year stays in the Folgentitel. Not for films or database
# identities (only provider 'Sendung'), not for single years („Berlin 1945“), not for events whose year is the
# event („Olympia 2024“, „Fußball-EM 2021“, „Bundestagswahl 2025“), not for years outside 2000..next year.
YEAR_EDITION=re.compile(r'^(?P<stem>.*?\S)[\s\-–:·|,(]+(?P<year>20\d{2})\)?$')
YEAR_EVENT=re.compile(r'(?i)\b(?:olympia\w*|olympische|paralympics|wm|em|weltmeisterschaft\w*|europameisterschaft\w*|'
                      r'world cup|euro|tour de france|wahl\w*|\w*wahl|wahlen|jahresrückblick\w*|rückblick|silvester\w*|'
                      r'neujahr\w*|karneval\w*|fastnacht\w*|fasching\w*|festival\w*|gipfel|spiele)\b')
YEAR_EDITION_MIN_WORKS=2
def year_edition(title):
    """(stem, year) when ``title`` is „<Reihe> <Jahr>“ with a usable stem, else None."""
    import metadata
    mt=YEAR_EDITION.match(str(title or '').strip())
    if not mt:return None
    stem=mt.group('stem').rstrip(' -–:·|,(').strip();year=int(mt.group('year'))
    if not 2000<=year<=time.localtime().tm_year+1:return None
    if len(key(stem))<3 or not re.search(r'[^\W\d_]',stem) or metadata.generic_topic(stem) or YEAR_EVENT.search(stem):return None
    if key(stem) in FORMAT_GENERIC:return None
    return stem,year

def merge_year_editions(c):
    """Idempotent (every format pass): Sendung filings „<Reihe> <Jahr>“ of at least two years (0.6.118: together more than
    YEAR_EDITION_MIN_WORKS works) go under one Reihe „<Reihe>“. Returns (moved, {Reihe: [years]})."""
    groups={}
    for show,title,n in c.execute("""SELECT show_key,title,COUNT(*) FROM works WHERE kind='series' AND state='format'
            AND json_extract(meta,'$.provider')='Sendung' AND title GLOB '*20[0-9][0-9]*' GROUP BY show_key,title"""):
        hit=year_edition(title)
        if not hit:continue
        ch=c.execute("""SELECT lower(trim(json_extract(o.payload,'$.channel'))) FROM works w JOIN offers o ON o.work_id=w.id
            WHERE w.show_key=? AND w.title=? ORDER BY o.active DESC LIMIT 1""",(show,title)).fetchone()
        groups.setdefault(key(hit[0]),[]).append((show,title,hit[0],hit[1],n,ch[0] if ch else ''))
    moved=0;merged={}
    for stem_key,found in groups.items():
        # 0.6.118 (Mac-Prüfung 0.6.117: „Dein Song 2022“–„2026“ with 1–6 works each stayed apart): one work per year is
        # enough when the Reihe has YEAR_EDITION_MIN_WORKS+1 works over at least two years; editions of different
        # senders (ZDF/KiKA) are one Reihe from three years on, otherwise the sender with most works decides.
        years={x[3] for x in found}
        if len(years)<2 or sum(x[4] for x in found)<=YEAR_EDITION_MIN_WORKS:continue
        if len(years)<3:
            senders={}
            for x in found:senders[x[5]]=senders.get(x[5],0)+x[4]
            main=max(senders,key=senders.get)
            found=[x for x in found if x[5] in (main,'')]
            if len({x[3] for x in found})<2:continue
        items=[x[:4] for x in found]
        stem=sorted((x[2] for x in items),key=len)[0]
        own=c.execute("""SELECT show_key,title FROM works WHERE kind='series' AND state='format' AND json_extract(meta,'$.provider')='Sendung'
            AND title=? AND COALESCE(show_key,'')!='' LIMIT 1""",(stem,)).fetchone()
        # 0.6.118: „Dein Song“ appeared twice in the Kinderecke – the Reihe may already be known under its database identity
        own=own or c.execute("""SELECT show_key,title FROM works WHERE kind='series' AND state IN ('identified','matched','format')
            AND lower(title)=lower(?) AND COALESCE(show_key,'')!='' GROUP BY show_key ORDER BY COUNT(*) DESC LIMIT 1""",(stem,)).fetchone()
        target=own[0] if own else showkey({'kind':'series','title':stem})
        if own and key(own[1])==key(stem):stem=own[1]
        for show,title,_,year in items:
            for w in c.execute("SELECT id,meta FROM works WHERE show_key=? AND title=?",(show,title)).fetchall():
                m=json.loads(w['meta'] or '{}')
                if m.get('provider')!='Sendung':continue
                ep=str(m.get('episode_title') or '')
                if not key(ep).startswith(key(title)):ep=title+': '+ep if ep else title
                m.update(title=stem,episode_title=ep,sendung_name=title,year_edition_v06117=year)
                c.execute("UPDATE works SET title=?,show_key=?,meta=? WHERE id=?",(stem,target,json.dumps(m),w['id']));moved+=1
        merged[stem]=sorted({y for *_,y in items})
    n,opened=merge_open_year_editions(c)
    moved+=n
    for stem,years in opened.items():merged[stem]=sorted(set(merged.get(stem,[]))|set(years))
    return moved,merged

YEAR_EDITION_REIHE_MIN=10
def merge_open_year_editions(c):
    """0.6.119 (Mac-Prüfung 0.6.118: „Dein Song 2022“–„2026“, 17 works, all „prüfen“ – merge_year_editions only saw
    filed Sendungen): open works („prüfen“/retry) named „<Reihe> <Jahr>“ are filed as contributions of that Reihe when
    it is known with at least YEAR_EDITION_REIHE_MIN works (any identity), or – without such a Reihe – when they span
    two years with more than YEAR_EDITION_MIN_WORKS works. Returns (moved, {Reihe: [years]})."""
    groups={}
    for row in c.execute("""SELECT * FROM works WHERE state IN ('review','retry') AND kind IN ('series','unknown')
            AND title GLOB '*20[0-9][0-9]*'""").fetchall():
        hit=year_edition(row['title'])
        if hit:groups.setdefault(key(hit[0]),[]).append((row,hit[0],hit[1]))
    moved=0;merged={}
    for stem_key,items in groups.items():
        stem=sorted((x[1] for x in items),key=len)[0]
        known=[r for r in c.execute("""SELECT show_key,title,COUNT(*) n FROM works WHERE kind='series' AND state IN ('identified','matched','format')
                AND title=? COLLATE NOCASE AND COALESCE(show_key,'')!='' GROUP BY show_key ORDER BY n DESC""",(stem,)).fetchall()
               if key(r['title'])==stem_key]
        target=known[0] if known and known[0]['n']>=YEAR_EDITION_REIHE_MIN else None
        if not target and (len({y for *_,y in items})<2 or len(items)<=YEAR_EDITION_MIN_WORKS):continue
        name=target['title'] if target else stem
        for row,_,year in items:
            try:m=json.loads(row['meta'] or '{}')
            except (TypeError,ValueError):continue
            if m.get('scan_requested'):continue
            source=best_source(c,row['id'])
            if not source:continue
            filed=file_under_sendung(c,row,m,source,name,'contribution',
                                     reason='Jahrgang %d der Sendung „%s“; wird nicht mit Filmdatenbanken abgeglichen.'%(year,name))
            ep=str(filed.get('episode_title') or '')
            if not key(ep).startswith(key(row['title'])):ep=row['title']+': '+ep if ep else row['title']
            filed.update(episode_title=ep,sendung_name=row['title'],year_edition_v06119=year)
            show=target['show_key'] if target else showkey({'kind':'series','title':name})
            c.execute("UPDATE works SET title=?,show_key=?,meta=? WHERE id=?",(name,show,json.dumps(filed),row['id']));moved+=1
            merged.setdefault(name,set()).add(year)
    return moved,{k:sorted(v) for k,v in merged.items()}

def heal_kids_spinoffs(c):
    """Once (0.6.106): Sendung filings of kids-channel spin-offs („KiKA LIVE fordert heraus“) move under the main Reihe."""
    moved=0;shows={}
    rows=c.execute("SELECT show_key,title,MIN(id) FROM works WHERE kind='series' AND state='format' AND COALESCE(show_key,'')!='' "
                   "AND json_extract(meta,'$.provider')='Sendung' GROUP BY show_key,title").fetchall()
    for show,title,wid in rows:
        if len(str(title or '').split())<3:continue
        ch=c.execute("SELECT json_extract(o.payload,'$.channel') FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1 "
                     "WHERE w.show_key=? LIMIT 1",(show,)).fetchone()
        parent=parent_sendung(c,title,{'channel':ch[0] if ch else ''})
        if not parent or parent[0]==show:continue
        for w in c.execute("SELECT id,meta FROM works WHERE show_key=? AND title=?",(show,title)).fetchall():
            m=json.loads(w['meta'])
            if m.get('provider')!='Sendung':continue
            ep=str(m.get('episode_title') or '')
            if not key(ep).startswith(key(title)):ep=title+': '+ep if ep else title
            m.update(title=parent[1],episode_title=ep,sendung_name=title,spin_off_v06106=True)
            c.execute("UPDATE works SET title=?,show_key=?,meta=? WHERE id=?",(parent[1],parent[0],json.dumps(m),w['id']));moved+=1
        shows[title]=parent[1]
    return moved,shows

def heal_sendung_suggestions(c,after='',limit=500):
    """0.6.97, once: works 0.6.88–0.6.98 identified or filed from a suggestion the 0.6.97 rules no longer accept are
    open works of unknown kind again (with their suggestions; the next sweep decides with the new rules).
    Returns (reopened, shows {title: n}, last id or None)."""
    rows=c.execute("""SELECT * FROM works WHERE id>? AND (json_extract(meta,'$.sendung_suggestion_v0688')=1
        OR json_type(meta,'$.sendung_identity')='object') ORDER BY id LIMIT ?""",(after,limit)).fetchall()
    reopened=0;shows={}
    for row in rows:
        if row['state'] in ('manual','matched'):continue
        m=json.loads(row['meta'] or '{}')
        if m.get('episode_verified'):continue
        identity=m.get('sendung_identity') if isinstance(m.get('sendung_identity'),dict) else {k:m.get(k) for k in ('provider','reference_id','year')}
        source=best_source(c,row['id']) or {}
        if sendung_suggestion_ok(identity,source):continue
        restored=restore_unknown(m)
        if not restored:continue
        title,kind,meta=restored
        for k in ('sendung_suggestion_v0688','sendung_identity','sendung_grouping'):meta.pop(k,None)
        meta['sendung_suggestion_undone_v0697']=True
        c.execute("UPDATE works SET title=?,kind=?,show_key='',meta=?,state='review',next_try=0 WHERE id=?",(title,kind,json.dumps(meta),row['id']))
        c.execute('DELETE FROM episode_queue WHERE work_id=?',(row['id'],))
        reopened+=1;name=str(m.get('title') or row['title'])[:80];shows[name]=shows.get(name,0)+1
    return reopened,shows,(rows[-1]['id'] if rows else None)

def sendung_has_episodes(suggestion):
    """Whether IMDb lists single episodes for the suggested series (None while the archive is not ready: then the
    work waits, as before 0.6.88). A Wikidata identity without IMDb ID has none to search."""
    import imdb_archive
    archive=imdb_archive.ACTIVE
    if not archive or not getattr(archive,'updated',0):return None
    if suggestion.get('provider')=='Wikidata' and not imdb_archive.series_reference(suggestion):return False
    try:return bool(archive.series_has_episodes({**suggestion,'kind':'series'}))
    except Exception as exc:
        # 0.6.114: never silent – a failing lookup looked like "archive not ready" (Mac-Prüfung 0.6.113 E3)
        global _HAS_EPISODES_LOGGED
        if time.time()-_HAS_EPISODES_LOGGED>600:
            _HAS_EPISODES_LOGGED=time.time()
            import diagnostics
            diagnostics.error('sendung_has_episodes_failed',exc,title=str(suggestion.get('title') or '')[:80])
        return None
_HAS_EPISODES_LOGGED=0

def file_sendung_without_episodes(c,row,m,source,suggestion,sendung,grouping):
    """File ``row`` under the Sendung (state 'format') and keep the Sendung's database identity as a note."""
    # 0.6.117 (Mac-Prüfung 0.6.116: „KiKANiNCHEN“ landete unter „Kikaninchen“): the Sendung keeps the broadcaster's
    # spelling of its name; the database spelling stays in sendung_identity.
    topic=cleaned((source or {}).get('topic'))
    if topic and key(topic)==key(sendung):sendung=topic
    own=dict(m);own['unknown_before']=unknown_before(row,m)
    own['sendung_identity']={k:suggestion.get(k) for k in ('provider','reference_id','title','year') if suggestion.get(k) not in (None,'')}
    label=UNKNOWN_GROUPINGS.get(grouping,'Folge')
    return file_under_sendung(c,row,own,source,sendung,grouping,
        reason=label+' der Sendung „'+sendung+'“ ('+str(suggestion.get('provider'))+' kennt die Sendung, aber keine Einzelfolgen); '
               'wird deshalb nicht einzeln abgeglichen.')

def refile_sendung_suggestions(c,show_key,provider,reference,limit=2000):
    """0.6.92: works 0.6.88 identified as Folge of a suggested Sendung whose series IMDb lists without episodes are
    filed under the Sendung (all of the series at once). Returns the number filed."""
    if not show_key or not provider or not reference:return 0
    rows=c.execute("""SELECT * FROM works WHERE show_key=? AND state='identified' AND json_extract(meta,'$.sendung_suggestion_v0688')=1
        AND json_extract(meta,'$.provider')=? AND CAST(json_extract(meta,'$.reference_id') AS TEXT)=? LIMIT ?""",
        (show_key,provider,str(reference),limit)).fetchall()
    done=0
    for row in rows:
        m=json.loads(row['meta'] or '{}');source=best_source(c,row['id'])
        if not source:continue
        before=m.get('unknown_before') or {}
        identity={k:m.get(k) for k in ('provider','reference_id','title','year') if m.get(k) not in (None,'')}
        base={k:v for k,v in m.items() if k not in ('provider','reference_id','sendung_suggestion_v0688','state')}
        base['unknown_before']=before
        sendung=m.get('title') or row['title']
        file_sendung_without_episodes(c,row,base,source,identity,sendung,m.get('sendung_grouping') or 'contribution')
        done+=1
    return done

def refile_suggested_sendungen(c,after='',limit=5000):
    """0.6.113 (Mac-Prüfung 0.6.108, B2 nicht nachweisbar): the works 0.6.88 identified as Folge of a suggested
    Sendung rest 30 days in the episode queue after their first search (and siblings without the marker park them
    again), so a Sendung without IMDb episodes was never filed. Every such Sendung is decided here at once from the
    local IMDb archive, page by page (show_key > ``after``).
    Returns (refiled works, {Sendung: works}, kept Sendungen, last show_key or None when done; False = archive not ready)."""
    groups=c.execute("""SELECT show_key,json_extract(meta,'$.provider') provider,CAST(json_extract(meta,'$.reference_id') AS TEXT) ref,
            MAX(json_extract(meta,'$.title')) title,MAX(json_extract(meta,'$.year')) year,MAX(json_extract(meta,'$.imdb_id')) imdb_id
        FROM works WHERE state='identified' AND json_extract(meta,'$.sendung_suggestion_v0688')=1 AND show_key>?
        GROUP BY 1,2,3 ORDER BY 1 LIMIT ?""",(after,limit)).fetchall()
    refiled=0;shows={};kept=0
    for g in groups:
        identity={'provider':g['provider'],'reference_id':g['ref'],'title':g['title'],'year':g['year'],'imdb_id':g['imdb_id']}
        episodes=sendung_has_episodes({k:v for k,v in identity.items() if v not in (None,'')})
        if episodes is None:return refiled,shows,kept,False
        if episodes:
            kept+=1;continue
        n=refile_sendung_suggestions(c,g['show_key'],g['provider'],g['ref'],limit=100000)
        refiled+=n
        if n:shows[str(g['title'] or g['show_key'])[:80]]=n
    return refiled,shows,kept,(groups[-1]['show_key'] if len(groups)==limit else None)

def identify_by_sendung(c,row,m,source,suggestion,sendung,grouping):
    """Identify ``row`` as Folge of the suggested series (state 'identified', episode not yet verified)."""
    own={k:v for k,v in m.items() if k not in ('suggestions','metadata_warnings','deferred_providers','format_grouping')}
    own['unknown_before']=unknown_before(row,m)
    for field in ('title','year','provider','reference_id','poster','genres','genre_source','reference_runtime_seconds',
                  'imdb_id','networks','show_description'):
        if suggestion.get(field) not in (None,'',[]):own[field]=suggestion[field]
    label=UNKNOWN_GROUPINGS.get(grouping,'Folge')
    own.update(kind='series',episode_title=cleaned(source.get('title')) or str(row['title'] or ''),season=None,episode=None,
               episode_verified=False,state='work_identified',sendung_suggestion_v0688=True,sendung_grouping=grouping,
               reason=label+' der Sendung „'+str(own.get('title') or sendung)+'“ laut '+str(suggestion.get('provider'))+
                      ' (gleicher Name, passender Zeitraum); die Folge selbst wird noch gesucht.')
    dest=save_metadata(c,row['id'],own,'identified') or row['id']
    # the series identity is settled; the episode queue (not the recognition) works on the Folge
    c.execute('UPDATE works SET next_try=? WHERE id=?',(time.time()+30*86400,dest))
    c.execute('DELETE FROM film_hints WHERE work_id=?',(dest,))
    return dest

def unknown_role(source,topic_works):
    """(grouping, Sendung name) for a checked work of unknown kind; grouping is one of UNKNOWN_GROUPINGS.

    topic_works counts all works under the offer's topic (this one included)."""
    import metadata
    title=cleaned(source.get('title'));topic=cleaned(source.get('topic'))
    duration=int(source.get('duration') or 0)
    sendung=bool(topic) and key(topic) not in FORMAT_GENERIC and not metadata.generic_topic(topic)
    score,_=film_likelihood(source)
    feature=2400<=duration<=15000
    # Explicit film evidence: film rubric/film word in the topic or "Spielfilm" in the broadcaster's text.
    if feature and (score>=2 or (FILM_TOPIC.search(topic) and duration>=3600)) and not DATED.search(title):
        return 'movie',''
    if sendung and topic_works>=2:
        if key(title)==key(topic):
            return ('edition',topic) if topic_works>=3 or format_series(topic) else ('single','')
        if DATED.search(title):return 'edition',topic
        if 0<duration<600:return 'segment',topic
        if EDITION_NUMBERING.search(title) or metadata.PART.search(title):return 'part',topic
        return 'contribution',topic
    # No usable topic: a numbered part names its series ("Österreich - Die ganze Geschichte (7/10): …").
    part=metadata.part_series(title)
    if part and not metadata.generic_topic(part):return 'part',part
    # 0.6.49: an episode from ARTE's/SRF's series section ("Serie e fiction - Serie") is no Einzelsendung.
    if metadata.RUBRIC_SERIES.match(topic):return 'series_rubric',''
    return 'single',''

def unknown_candidates(c):
    """IDs of unknown works that may get a kind, and earlier Einzelsendungen whose Sendung may have grown."""
    rows=c.execute("""SELECT id FROM works WHERE kind='unknown' AND state IN ('pending','retry','review') AND attempts>0""").fetchall()
    singles=c.execute("""SELECT id FROM works WHERE kind='other' AND state='format'
        AND json_extract(meta,'$.format_grouping')='single'""").fetchall()
    return [r[0] for r in rows],[r[0] for r in singles]

def topic_counts(c,topics):
    """Works per raw topic for the given topics: one read pass instead of a table scan per topic."""
    wanted=set(topics);out={}
    if not wanted:return out
    for topic,n in c.execute('SELECT topic,COUNT(*) FROM works GROUP BY topic'):
        if topic in wanted:out[topic]=n
    return out

def best_source(c,wid):
    best=c.execute('SELECT payload FROM offers WHERE work_id=? ORDER BY active DESC,rank DESC LIMIT 1',(wid,)).fetchone()
    return json.loads(best[0]) if best else None

# 0.6.325 (Björns Nachtauftrag 8.12.; Mac-Probe PROBE-06325-SENDER-ZAEHLUNG mit Handprüfung: 2.307 Serienwerke in „prüfen“/
# „später erneut“ tragen eine Staffel-/Folgenangabe des Senders, die keine Filmdatenbank kennt – v. a. SRF. Von den 30 größten
# Sendungen waren 22 glaubwürdig; die 8 anderen: Jahreszahl als Staffel, Sport-Clipnummern, Teil-Zähler in Sammelsendungen,
# Sammelreihe). Solche Folgen werden mit der Zählung des Senders unter ihrer Sendung abgelegt – nur mit eingeschalteter
# Einstellung sender_count, zurücknehmbar (sender_count_undo). „(n/m)“ ist ein Teil-Zähler und zählt nie.
SENDER_COUNT=(re.compile(r'(?i)\(Staffel\s+(\d{1,4}),\s*Folge\s+(\d{1,4})\)'),re.compile(r'(?i)\(S(\d{1,4})\s*/\s*E(\d{1,4})\)'),
              re.compile(r'(?i)\((?:())Folge\s+(\d{1,4})\)'))
SENDER_COUNT_NOTE=re.compile(r'(?i)\s*[-–·|]?\s*\(?\s*(?:mit\s+)?(?:audiodeskription|hörfassung|gebärdensprache|in\s+gebärdensprache|untertitel\w*|originalversion[^)]*)\s*\)?\s*$')
SENDER_COUNT_SPORT=re.compile(r'(?i)\b(?:sport\w*|leichtathletik|tennis|radsport|handball\w*|fu(?:ß|ss)ball\w*|basketball\w*|wintersport|biathlon|ski\w*|'
                              r'eishockey|schwimmen|reiten|turnen|motorsport|formel\s*1|bundesliga|olympia\w*|paralympics|(?:wm|em)\b|'
                              r'weltmeisterschaft\w*|europameisterschaft\w*|champions\s+league|dfb\w*|tour\s+de\s+\w+)')
SENDER_COUNT_MIN=3
# 0.6.327 (BEFUND-06325 H1): Sammelreihen – mehrere Reihen unter EINER Zählung des Senders. Erkennbar an verschiedenen Vorsätzen
# „<Reihe> – “/„<Reihe>: “ in einer Sendung (Guetnachtgschichtli: „Kater Miro – …“, „Giggelibug – …“); „Astrid Lindgren“ (ZDF:
# Bullerbü und Pippi ohne Vorsatz) steht in der kurzen Liste.
# 0.6.328 (BEFUND-06327 H1): „zwei Vorsätze“ allein traf 15 von 19 Sendungen falsch (Staffelthema, Ort, „Tag n:“). Sammelreihe
# ist nur noch: von Hand bestätigte Namen (Mac 9.12.) oder ein Vorsatz, der selbst eine ANDERE Serie im Katalog ist („Kater Miro“).
SENDER_COUNT_COLLECTIONS=frozenset({'astrid lindgren','guetnachtgschichtli','aussenperspektiven','srf bi de lut goldies'})
SENDER_COUNT_PREFIX=re.compile(r'^(.{3,40}?)\s*(?:\s[–-]\s|:\s)')
def _sender_count_prefix(title):
    m=SENDER_COUNT_PREFIX.match(re.sub(r'(?i)^\s*Folge\s+\d+\s*[:·–-]\s*','',str(title or '')))
    return key(m.group(1)) if m else ''
SENDER_COUNT_DATABASES=('TVDB','TMDB','IMDb Offline','IMDb','OMDb','Wikidata','ARD Mediathek','ZDF Mediathek','fernsehserien.de','Sendung')
def sender_count(title):
    """(Staffel, Folge) aus dem Sendertitel – „… (Staffel 6, Folge 3)“, „(S01/E22)“, „(Folge 3)“ (Staffel 1) – oder None.
    Eine Jahreszahl als Staffel („Staffel 2026“) ist keine Staffel; „(2/6)“ ist ein Teil-Zähler."""
    text=str(title or '')
    for rx in SENDER_COUNT:
        m=rx.search(text)
        if not m:continue
        season=int(m.group(1)) if m.group(1) else 1;episode=int(m.group(2))
        if season>=1900 or season<1 or episode<1:return None
        return season,episode
    return None

def _sender_count_name(title):
    """Folgentitel ohne Zählung und ohne Fassungsvermerk – „(Folge 4) (Audiodeskription)“ und „(Staffel 1, Folge 4)“ sind dieselbe Folge."""
    text=str(title or '')
    for _ in range(3):
        before=text
        text=SENDER_COUNT_NOTE.sub('',text)
        for rx in SENDER_COUNT:text=rx.sub('',text)
        if text==before:break
    return key(re.sub(r'(?i)^\s*Folge\s+\d+\s*[:·–-]\s*','',text))

def sender_count_plan(c,minimum=SENDER_COUNT_MIN):
    """Vorschau, nur lesend: {'shows':[{'show_key','title','works':[(id,Staffel,Folge)]}], 'skipped':{Grund: Werke}}."""
    import metadata
    groups={};skipped={}
    def skip(why,n=1):skipped[why]=skipped.get(why,0)+n
    for row in c.execute("SELECT id,title,show_key,meta FROM works WHERE kind='series' AND state='review' AND json_valid(meta)").fetchall():
        m=json.loads(row['meta'] or '{}')
        if m.get('scan_requested') or m.get('episode_verified'):continue
        if m.get('reference_id') and m.get('provider') in SENDER_COUNT_DATABASES:continue
        source=best_source(c,row['id'])
        if not source or not c.execute('SELECT 1 FROM offers WHERE work_id=? AND active=1 LIMIT 1',(row['id'],)).fetchone():continue
        count=sender_count(source.get('title'))
        if not count:
            if any(rx.search(str(source.get('title') or '')) for rx in SENDER_COUNT):skip('Jahreszahl als Staffel')
            continue
        if any(isinstance(x,dict) and not x.get('plausibility_issues') for x in m.get('suggestions') or []):skip('Vorschlag ohne Einwand – bleibt zur Prüfung');continue
        topic=cleaned(source.get('topic'))
        if SENDER_COUNT_SPORT.search(topic) or SENDER_COUNT_SPORT.search(str(row['title'] or '')):skip('Sport-Rubrik (Clip-Nummern)');continue
        if not topic or key(topic) in FORMAT_GENERIC or metadata.generic_topic(topic) or metadata.RUBRIC.match(topic):skip('Thema ist keine Sendung');continue
        if key(topic) in SENDER_COUNT_COLLECTIONS:skip('Sammelreihe (mehrere Reihen unter einer Zählung)');continue
        g=groups.setdefault(row['show_key'] or key(topic),{'title':row['title'],'topic':topic,'works':[],'names':{},'prefixes':{},'versions':set()})
        g['works'].append((row['id'],count[0],count[1]))
        g['names'].setdefault(count,set()).add(_sender_count_name(source.get('title')))
        prefix=_sender_count_prefix(source.get('title'))
        if prefix:g['prefixes'][prefix]=g['prefixes'].get(prefix,0)+1
        if SENDER_COUNT_NOTE.search(str(source.get('title') or '')):g['versions'].add(row['id'])
    known=[]
    def known_shows():
        if not known:known.append({key(t) for (t,) in c.execute("SELECT DISTINCT title FROM works WHERE kind='series'")})
        return known[0]
    shows=[]
    for show,g in groups.items():
        if any(len(names)>1 for names in g['names'].values()):skip('doppelte Zählung in der Sendung (Teil-Zähler)',len(g['works']));continue
        if len(g['names'])<minimum:skip('weniger als %d gezählte Folgen der Sendung'%minimum,len(g['works']));continue
        # 0.6.328: Sammelreihe nur, wenn ein wiederholter Vorsatz selbst eine andere Serie im Katalog ist
        repeated=[p for p,n in g['prefixes'].items() if n>=2 and p!=key(g['topic']) and p!=key(g['title'])]
        if len(g['prefixes'])>=2 and any(p in known_shows() for p in repeated):
            skip('Sammelreihe (mehrere Reihen unter einer Zählung)',len(g['works']));continue
        # 0.6.327 (BEFUND-06325 H2): Hörfassung/Gebärdensprache derselben Folge bleibt offen, wenn die Folge schon ohne Vermerk
        # abgelegt wird – sonst entstünden zwei Folgen mit derselben Nummer
        plain={(s_,e_) for wid,s_,e_ in g['works'] if wid not in g['versions']}
        works=[w for w in g['works'] if w[0] not in g['versions'] or (w[1],w[2]) not in plain]
        if len(works)<len(g['works']):skip('andere Fassung derselben Folge (Hörfassung, Gebärdensprache)',len(g['works'])-len(works))
        shows.append({'show_key':show,'title':g['title'],'works':sorted(works,key=lambda w:(w[1],w[2],w[0]))})
    shows.sort(key=lambda s:(-len(s['works']),s['title'] or ''))
    return {'shows':shows,'works':sum(len(s['works']) for s in shows),'skipped':skipped}

SENDER_COUNT_REASON='Folge der Sendung „%s“ mit der Zählung des Senders (Staffel %d, Folge %d); keine Filmdatenbank kennt die Sendung.'
def sender_count_apply(c,plan=None,now=None):
    """Die Werke der Vorschau unter ihrer Sendung ablegen (state 'format', Zählung des Senders); der Stand davor steht in
    sender_count_before. Returns Anzahl."""
    plan=plan or sender_count_plan(c);now=time.time() if now is None else now
    done=0
    for show in plan['shows']:
        for wid,season,episode in show['works']:
            row=c.execute("SELECT * FROM works WHERE id=? AND kind='series' AND state='review'",(wid,)).fetchone()
            source=best_source(c,wid) if row else None
            if not row or not source:continue
            m=json.loads(row['meta'] or '{}')
            before={'title':row['title'],'kind':row['kind'],'state':row['state'],'show_key':row['show_key'],'year':row['year'],'at':now,
                    'meta':{k:(v[:10] if k=='suggestions' and isinstance(v,list) else v) for k,v in m.items() if k!='sender_count_before'}}
            own=dict(m,season=season,episode=episode,sender_count=True,sender_count_before=before)
            sendung=cleaned(source.get('topic')) or row['title']
            file_under_sendung(c,row,own,source,sendung,'contribution',reason=SENDER_COUNT_REASON%(sendung,season,episode))
            c.execute('DELETE FROM episode_queue WHERE work_id=?',(wid,))
            done+=1
    stats=get_state(c,'sender_count_stats',None) or {'since':now,'filed':0}
    stats['filed']=int(stats.get('filed') or 0)+done;stats['updated']=now
    set_state(c,'sender_count_stats',stats)
    return done

def sender_count_overview(c):
    """{'works_now': jetzt so abgelegte Werke, 'pending': Werke der Vorschau, 'filed','undone'} für Oberfläche und Diagnose."""
    stats=dict(get_state(c,'sender_count_stats',None) or {})
    stats['works_now']=c.execute("""SELECT COUNT(*) FROM works WHERE state='format' AND json_valid(meta)
        AND json_type(meta,'$.sender_count_before')='object'""").fetchone()[0]
    return stats

def sender_count_undo(c,now=None):
    """Alle über die Senderzählung abgelegten Werke auf den Stand davor zurücksetzen („prüfen“). Returns Anzahl."""
    now=time.time() if now is None else now
    undone=0
    for wid,meta in c.execute("""SELECT id,meta FROM works WHERE state='format' AND json_valid(meta)
            AND json_type(meta,'$.sender_count_before')='object'""").fetchall():
        before=json.loads(meta)['sender_count_before']
        c.execute('UPDATE works SET title=?,kind=?,year=?,show_key=?,meta=?,state=?,next_try=0 WHERE id=?',
                  (before.get('title'),before.get('kind') or 'series',before.get('year'),before.get('show_key') or '',json.dumps(before.get('meta') or {}),
                   before.get('state') or 'review',wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,))
        undone+=1
    stats=get_state(c,'sender_count_stats',None) or {'since':now,'filed':0}
    stats['undone']=int(stats.get('undone') or 0)+undone;stats['updated']=now
    set_state(c,'sender_count_stats',stats)
    return undone

def unknown_before(row,m):
    """What the sweep replaces, so that "Erneut prüfen" can restore the open work (0.6.49)."""
    before={'title':row['title'],'kind':row['kind'],'state':row['state'],'rev':UNKNOWN_RULES_REV}
    if m.get('suggestions'):before['suggestions']=list(m['suggestions'])[:10]
    if m.get('metadata_warnings'):before['metadata_warnings']=list(m['metadata_warnings'])[:5]
    return before

def _count(summary,reason,channel,topic=''):
    left=summary.setdefault('remaining',{});left[reason]=left.get(reason,0)+1
    per=summary.setdefault('remaining_channels',{}).setdefault(channel,{});per[reason]=per.get(reason,0)+1
    if topic:
        topics=summary.setdefault('_topics',{});k=(channel,topic,reason);topics[k]=topics.get(k,0)+1

def finish_summary(summary,top=40):
    """Turn the per-topic counters into a short list of the Sendungen with most open works."""
    topics=summary.pop('_topics',{}) or {}
    summary['remaining_topics']=[{'channel':ch,'topic':t[:80],'reason':r,'works':n}
                                 for (ch,t,r),n in sorted(topics.items(),key=lambda x:-x[1])[:top]]
    return summary

def classify_unknown(c,ids,counts,summary=None,singles=False):
    """Give each listed work of unknown kind its kind; returns the number of changed works.

    ``summary`` (dict) collects counts per grouping/channel, remaining reasons per channel and Sendung and a
    few samples (0.6.49: also the works filed despite set-aside suggestions or old provider errors)."""
    summary=summary if summary is not None else {}
    done=summary.setdefault('classified',{});summary.setdefault('remaining',{})
    channels=summary.setdefault('channels',{});samples=summary.setdefault('samples',{})
    aside=summary.setdefault('set_aside',{})
    changed=0;prefix_works={};medians={};pipe_cache={}
    for wid in ids:
        row=c.execute('SELECT * FROM works WHERE id=?',(wid,)).fetchone()
        if not row:continue
        m=json.loads(row['meta'] or '{}')
        if singles:
            if row['kind']!='other' or row['state']!='format' or m.get('format_grouping')!='single':continue
        else:
            if row['kind']!='unknown':continue
            hard=unknown_hard_reason(row,m)
            if hard:
                _count(summary,hard,'Unbekannt');continue
        source=best_source(c,wid)
        if not source:
            _count(summary,'no_offer','Unbekannt');continue
        ch=str(source.get('channel') or 'Unbekannt')
        topic=row['topic'] or source.get('topic') or ''
        grouping,name=unknown_role(source,counts.get(topic,1))
        # 0.6.235 (BEFUND-06234): „Folgentitel | Reihe“ nur bei belegter Serie (pipe_series) eine Folge statt Film
        if grouping=='movie' and pipe_episode(str(source.get('title') or ''),topic) and pipe_series(c,topic,pipe_cache):grouping,name='contribution',cleaned(topic)
        if singles and grouping in ('single','movie','series_rubric'):continue
        if grouping=='series_rubric':
            _count(summary,'series_rubric',ch,cleaned(topic));continue
        soft=None if singles else unknown_soft_check(row,m,source,grouping,name,counts.get(topic,1))
        sendung_works=None
        # 0.6.175: unter einer Rubrik nennt der Titel die Sendung („Blow up - …“, „Küchen der Welt - …“)
        if soft=='suggestions_no_sendung' and grouping=='single':
            prefix=title_sendung(m,source)
            if prefix:
                grouping,name='contribution',prefix
                pk=(topic,key(prefix))
                if pk not in prefix_works:
                    pat=prefix.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
                    prefix_works[pk]=c.execute("SELECT COUNT(*) FROM works WHERE topic=? AND (title LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\')",
                                               (topic,pat+' - %',pat+' – %')).fetchone()[0]
                sendung_works=prefix_works[pk]
                soft=unknown_soft_check(row,m,source,grouping,name,sendung_works)
        namesake=False
        if soft=='suggestions':
            chosen=sendung_suggestion(m,source,name)
            episodes=sendung_has_episodes(chosen) if chosen else None
            if chosen and episodes is not None:
                # 0.6.92 (Zwischendiagnose Pro 0.6.91: 1.100 Folgensuchen, 2 Treffer – Sportpanorama, NZZ Standpunkte,
                # Euromaxx …): a Sendung without single episodes at IMDb has no episode to find; the work is its
                # contribution, filed under the Sendung with the series identity kept as note.
                outcome='sendung_suggestion' if episodes else 'sendung_without_episodes'
                if episodes:identify_by_sendung(c,row,m,source,chosen,name,grouping)
                else:file_sendung_without_episodes(c,row,m,source,chosen,name,grouping)
                changed+=1;done[outcome]=done.get(outcome,0)+1
                channels.setdefault(ch,{});channels[ch][outcome]=channels[ch].get(outcome,0)+1
                bucket=samples.setdefault(outcome,[])
                if len(bucket)<5:bucket.append({'title':str(source.get('title') or '')[:120],'topic':str(source.get('topic') or '')[:80],
                                                 'channel':ch,'suggestion':suggestion_brief(chosen)})
                continue
            if not chosen and namesake_sendung(m,source,name,sendung_works if sendung_works is not None else counts.get(topic,1),
                                               topic_median(c,topic,medians)):
                soft=None;namesake=True
        if soft:
            _count(summary,soft,ch,cleaned(topic))
            if soft=='suggestions':
                # 0.6.49: which suggestion keeps the work open, so that the diagnosis shows the evidence.
                blocking=summary.setdefault('blocking_samples',[])
                if len(blocking)<25:
                    first=next((x for x in m.get('suggestions') or [] if not suggestion_weak(x,source,name,cleaned(source.get('title')))),None)
                    blocking.append({'title':str(source.get('title') or '')[:80],'topic':cleaned(topic)[:80],'channel':ch,
                                     'duration':int(source.get('duration') or 0),'year_aired':broadcast_year(source),
                                     'suggestion':suggestion_brief(first)})
            continue
        if not singles:
            if m.get('suggestions') or m.get('metadata_warnings'):
                why='suggestions' if m.get('suggestions') else 'warnings'
                aside[why]=aside.get(why,0)+1
                # 0.6.78: measurable effect of the 0.6.77 Wikidata rule (Mac-Prüfung: works no longer held by it)
                if any(old_wikidata_suggestion(x) for x in m.get('suggestions') or []):
                    summary['wikidata_old_set_aside']=summary.get('wikidata_old_set_aside',0)+1
            if grouping!='movie':m['unknown_before']=unknown_before(row,m)
        if grouping=='movie':
            m.update(kind='movie',season=None,episode=None,episode_title='',
                     reason='Film laut Sender (Filmrubrik oder Filmhinweis); in den Filmdatenbanken noch nicht gefunden')
            m.pop('format_grouping',None)
            c.execute("UPDATE works SET kind='movie',show_key='',meta=? WHERE id=?",(json.dumps(m),wid))
            c.execute('DELETE FROM film_hints WHERE work_id=?',(wid,))
        elif grouping=='single':
            m={k:v for k,v in m.items() if k not in ('suggestions','metadata_warnings','deferred_providers')}
            m.update(kind='other',state='format',format_grouping='single',title=cleaned(source.get('title')) or m.get('title'),
                     season=None,episode=None,episode_title='',episode_verified=False,
                     reason='Einzelsendung'+(' aus „'+cleaned(source.get('topic'))+'“' if cleaned(source.get('topic')) else '')+
                            '; in den Filmdatenbanken nicht gefunden und keine wiederkehrende Sendung.')
            c.execute("UPDATE works SET title=?,kind='other',show_key='',meta=?,state='format',next_try=0 WHERE id=?",(m['title'],json.dumps(m),wid))
            c.execute('DELETE FROM film_hints WHERE work_id=?',(wid,))
        else:
            label={'edition':'Ausgabe','segment':'Beitrag','part':'Teil','contribution':'Folge'}[grouping]
            if singles:m.pop('format_grouping',None)
            note=''
            before=m.get('unknown_before') or {}
            if namesake:
                summary['namesake']=summary.get('namesake',0)+1
            elif not singles and before.get('suggestions'):
                note=' '+str(len(before['suggestions']))+' Vorschläge der Filmdatenbanken passten nicht (andere Laufzeit, ungenauer Titel oder die Sendung selbst); „Diese Ansicht abgleichen“ oder „Metadaten suchen“ im Dialog „Prüfen & zuordnen“ zeigt sie wieder.'
            file_under_sendung(c,row,m,source,name,grouping,
                               reason=label+' der Sendung „'+name+'“; '+('die Filmdatenbanken kennen mehrere Sendungen dieses Namens und keine eindeutig, '
                                      'deshalb ohne Datenbankkennung abgelegt; „Metadaten suchen“ im Dialog „Prüfen & zuordnen“ zeigt die Vorschläge.' if namesake else
                                      'die Sendung ist in den Filmdatenbanken nicht verzeichnet, deshalb wird sie nicht einzeln abgeglichen.'+note))
        changed+=1;done[grouping]=done.get(grouping,0)+1
        channels.setdefault(ch,{});channels[ch][grouping]=channels[ch].get(grouping,0)+1
        bucket=samples.setdefault(grouping,[])
        if len(bucket)<5:bucket.append({'title':str(source.get('title') or '')[:120],'topic':str(source.get('topic') or '')[:80],
                                         'channel':ch,'duration':int(source.get('duration') or 0)})
    return changed

def restore_unknown(m):
    """Undo a sweep decision for "Erneut prüfen": the work is open again with its earlier suggestions.

    Returns (title, kind, meta) or None for works the sweep did not decide."""
    before=m.get('unknown_before')
    if not isinstance(before,dict) or before.get('kind')!='unknown':return None
    out={k:v for k,v in m.items() if k not in ('unknown_before','format_grouping','provider','reference_id','state','reason')}
    title=before.get('title') or m.get('episode_title') or m.get('title')
    out.update(kind='unknown',title=title,episode_title='',season=None,episode=None,episode_verified=False)
    for k in ('suggestions','metadata_warnings'):
        if before.get(k):out[k]=before[k]
    return title,'unknown',out

def unknown_rubric_fix(c,limit=5000):
    """0.6.49, once: works 0.6.43 filed under an ARTE section as if it were a Sendung, or as Einzelsendung
    from a series section, become open works of unknown kind again; the next sweep decides with the new rules.

    Returns the number of reopened works."""
    if get_state(c,'unknown_rubric_fix_v0649c'):return 0
    import metadata
    names=[r[0] for r in c.execute("SELECT DISTINCT title FROM works WHERE kind='series' AND state='format'") if metadata.generic_topic(r[0]) and r[0]]
    reopened=0
    for name in names:
        for row in c.execute("SELECT * FROM works WHERE kind='series' AND title=? AND state='format'",(name,)).fetchall():
            m=json.loads(row['meta'] or '{}')
            if m.get('provider')!='Sendung' or m.get('format_grouping') not in SENDUNG_GROUPINGS:continue
            reopened+=_reopen(c,row,m)
    for row in c.execute("SELECT * FROM works WHERE kind='other' AND state='format' AND json_extract(meta,'$.format_grouping')='single'").fetchall():
        if not metadata.RUBRIC_SERIES.match(cleaned(row['topic'] or '')):continue
        reopened+=_reopen(c,row,json.loads(row['meta'] or '{}'))
    # Series works named after a section (seed before 0.6.49): checked again under their own title.
    names=[r[0] for r in c.execute("SELECT DISTINCT title FROM works WHERE kind='series' AND state IN ('pending','retry','review')") if r[0] and metadata.generic_topic(r[0])]
    for name in names:
        for row in c.execute("SELECT * FROM works WHERE kind='series' AND title=? AND state IN ('pending','retry','review')",(name,)).fetchall():
            m=json.loads(row['meta'] or '{}')
            if m.get('reference_id') or m.get('scan_requested'):continue
            reopened+=_reopen(c,row,m)
    set_state(c,'unknown_rubric_fix_v0649c',{'reopened':reopened,'at':time.time()})
    return reopened

def _reopen(c,row,m):
    title=m.get('episode_title') if row['kind']=='series' else row['title']
    source=best_source(c,row['id']) or {}
    title=cleaned(source.get('title')) or title or row['title']
    m={k:v for k,v in m.items() if k not in ('format_grouping','provider','reference_id','state','reason','unknown_before')}
    m.update(kind='unknown',title=title,episode_title='',season=None,episode=None,episode_verified=False)
    m={k:v for k,v in m.items() if k not in ('suggestions','metadata_warnings','deferred_providers')}
    # Unchecked again: recognition first asks the film databases under the real title (part/prefix series),
    # only then may the sweep decide.
    c.execute("UPDATE works SET title=?,kind='unknown',show_key='',meta=?,state='pending',attempts=0,next_try=0 WHERE id=?",(title,json.dumps(m),row['id']))
    c.execute('DELETE FROM episode_queue WHERE work_id=?',(row['id'],))
    update_film_hint(c,row['id'],m,source)
    return 1

def unknown_overview(c):
    """Works of unknown kind by state (also those the sweep never sees: unchecked, user decisions).

    0.6.175 (Diagnose Pro 29.11.2026, V5: 2.362 der 8.416 ohne aktives Angebot): works whose offers have all expired
    can no longer be recognised; they are counted apart („… · abgelaufen“) and not in unknown_active."""
    out={}
    for state,checked,active,n in c.execute("""SELECT state,attempts>0,EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1),COUNT(*)
            FROM works w WHERE kind='unknown' GROUP BY 1,2,3"""):
        k=str(state)+('' if checked else ' (ungeprüft)')+('' if active else ' · abgelaufen');out[k]=out.get(k,0)+n
    return out

def unknown_active(overview):
    """Works of unknown kind that still have an active offer (the number the status shows as „noch offen“)."""
    return sum(n for k,n in (overview or {}).items() if not k.endswith(' · abgelaufen'))

KIND_KEYS=('movie','series','unknown','other')
def recognition(c):
    """Recognition per channel and state; formats are counted separately from open works.

    0.5.80 (Björn: "Erkennungsrate je Sender/Medienart"): every channel row also carries ``kinds`` with
    the counters per media type (movie, series, unknown, other). The main counters keep excluding
    'other' (trailers, clips, live streams), which are not meant to be matched; they are listed as ``clips``."""
    try:
        rows=c.execute("SELECT COALESCE(json_extract(o.payload,'$.channel'),'') channel,w.kind,w.state,COUNT(DISTINCT w.id) n FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1 GROUP BY channel,w.kind,w.state").fetchall()
    except sqlite3.OperationalError:
        rows=c.execute("SELECT '' channel,w.kind,w.state,COUNT(*) n FROM works w GROUP BY w.kind,w.state").fetchall()
    out={}
    for r in rows:
        d=out.setdefault(r['channel'] or 'Unbekannt',{'channel':r['channel'] or 'Unbekannt','works':0,'matched':0,'identified':0,'format':0,'open':0,'review':0,'clips':0,
                                                      'kinds':{k:{'works':0,'matched':0,'identified':0,'format':0,'open':0,'review':0} for k in KIND_KEYS}})
        state=r['state'];kind=r['kind'] if r['kind'] in KIND_KEYS else 'unknown'
        key_={'matched':'matched','manual':'matched','identified':'identified','format':'format','review':'review'}.get(state,'open')
        k=d['kinds'][kind];k['works']+=r['n'];k[key_]+=r['n']
        if kind=='other':d['clips']+=r['n'];continue
        d['works']+=r['n'];d[key_]+=r['n']
    return sorted((d for d in out.values() if d['works'] or d['clips']),key=lambda d:-d['works'])

# 0.6.318 (Björn 8.12.2026 21:46: „kommen wir wirklich auch mal an eine 99,9 % Erkennungsrate für bekannte Dateien“): die Quote
# je Sender oben zählt alles, was nicht Clip ist – auch Nachrichten, Magazine und Reportagen, die in keiner Film-/Seriendatenbank
# stehen. Die Erkennungsquote hier zählt nur, was sich überhaupt zuordnen lässt. Regeln (QUOTA_RULES steht wörtlich in der
# Oberfläche und in der Diagnose):
QUOTA_FICTION=frozenset({'Action','Abenteuer','Animation','Drama','Erotik','Fantasy','Horror','Komödie','Krieg','Krimi',
                         'Musical','Mystery','Romantik','Science-Fiction','Thriller','Western'})
QUOTA_NONFICTION=frozenset({'Dokumentation','Natur & Tiere','Wissen & Technik','Politik & Gesellschaft','Nachrichten & Magazine',
                            'Kultur','Musik','Sport','Reise','Ratgeber & Lifestyle','Talk','Show & Unterhaltung','Reality-TV'})
QUOTA_RULES=('Gezählt werden nur Titel mit aktivem Angebot, die sich einer Film- oder Seriendatenbank zuordnen lassen: '
             'Filme mit einem Erzählgenre (z. B. Krimi, Drama, Komödie, Animation), Serienfolgen mit Erzählgenre und ohne Sachgenre sowie als Film eingestufte '
             'Titel ohne Sachgenre. Nicht gezählt: Nachrichten, Magazine, Dokumentationen, Reportagen, Talk, Show, Sport, Kultur '
             '(Titel nur mit Sachgenre), Sendungsbeiträge, Clips, Trailer, Livestreams, Titel mit offener Art und Serienfolgen '
             'ohne Genre. „Erkannt“ = Titel sicher zugeordnet, bei Serien samt Staffel und Folge; „Serie erkannt, Folge offen“ '
             'zählt nicht als erkannt. „Einzelbeitrag ohne Folgenliste“ (seit 0.6.319): Sendung erkannt, aber keine Datenbank führt '
             'für sie eine Folgenliste – solche Titel können keine Folgennummer bekommen und zählen nicht in den Nenner der Quote.')
QUOTA_STATES={'matched':'full','manual':'full','identified':'partial','review':'review'}
def _quota_assignable(kind,fict,nonf):
    # 0.6.319 (BEFUND-06318 Hinweis 2: Nano, Terra X, Rockpalast in der Arbeitsliste): eine Serienfolge zählt nur mit Erzählgenre
    # und ohne Sachgenre; „Historie“ ist kein Erzählgenre mehr (steckt auch in Geschichtsdokus)
    return (bool(fict) and not nonf) if kind=='series' else (bool(fict) or not nonf)
def assignable_quota(c,limit=30):
    """Erkennungsquote nur für zuordenbare Titel: gesamt, je Medienart und je Sender, dazu die Arbeitsliste der häufigsten
    offenen Titel. Ein Lauf über den Katalog (Sekunden bei 700.000 Werken) – nur im Hintergrund aufrufen."""
    import categories
    fict,nonf=[],[]
    for (genre,) in c.execute('SELECT DISTINCT genre FROM work_genres').fetchall():
        cats=set(categories.of_label(genre))
        if cats&QUOTA_FICTION:fict.append(genre)
        elif cats&QUOTA_NONFICTION:nonf.append(genre)
    c.executescript('CREATE TEMP TABLE IF NOT EXISTS q_genre(genre TEXT PRIMARY KEY,f INTEGER);DELETE FROM q_genre;'
                    'CREATE TEMP TABLE IF NOT EXISTS q_work(work_id TEXT PRIMARY KEY,f INTEGER,n INTEGER);DELETE FROM q_work;')
    c.executemany('INSERT OR IGNORE INTO q_genre VALUES(?,?)',[(g,1) for g in fict]+[(g,0) for g in nonf])
    c.execute('INSERT INTO q_work SELECT g.work_id,MAX(q.f),MAX(1-q.f) FROM work_genres g JOIN q_genre q ON q.genre=g.genre GROUP BY g.work_id')
    empty=lambda:{'assignable':0,'full':0,'partial':0,'single':0,'review':0,'open':0}
    def add(d,state,n,kind='',single=0):
        # ein Film mit „Werk erkannt“ ist erkannt; bei einer Serienfolge fehlt dann noch Staffel/Folge. 0.6.319: ruht die
        # Folgensuche mit „Sendung erkannt, keine Datenbank-Folge“ (sendung_only), ist es ein Einzelbeitrag ohne Folgenliste
        d['assignable']+=n
        if kind=='series' and state=='identified' and single:d['single']+=n
        else:d['full' if kind=='movie' and state=='identified' else QUOTA_STATES.get(state,'open')]+=n
    total={'movie':empty(),'series':empty()};excluded={'nonfiction':0,'series_without_genre':0}
    for kind,state,f,nf,single,n in c.execute("""SELECT w.kind,w.state,COALESCE(q.f,0),COALESCE(q.n,0),
            COALESCE(eq.last_outcome,'')='sendung_only',COUNT(*) FROM works w
            LEFT JOIN q_work q ON q.work_id=w.id LEFT JOIN episode_queue eq ON eq.work_id=w.id WHERE w.kind IN ('movie','series')
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1) GROUP BY 1,2,3,4,5""").fetchall():
        if _quota_assignable(kind,f,nf):add(total[kind],state,n,kind,single)
        elif nf:excluded['nonfiction']+=n
        else:excluded['series_without_genre']+=n
    channels={}
    for channel,kind,state,f,nf,single,n in c.execute("""SELECT COALESCE(json_extract(o.payload,'$.channel'),''),w.kind,w.state,COALESCE(q.f,0),
            COALESCE(q.n,0),COALESCE(eq.last_outcome,'')='sendung_only',COUNT(DISTINCT w.id) FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1
            LEFT JOIN q_work q ON q.work_id=w.id LEFT JOIN episode_queue eq ON eq.work_id=w.id
            WHERE w.kind IN ('movie','series') GROUP BY 1,2,3,4,5,6""").fetchall():
        if not _quota_assignable(kind,f,nf):continue
        d=channels.setdefault(channel or 'Unbekannt',{'channel':channel or 'Unbekannt',**empty(),'movie':empty(),'series':empty()})
        add(d,state,n,kind,single);add(d[kind],state,n,kind,single)
    active="EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)"
    open_series=[{'title':r[0],'works':r[1],'review':r[2] or 0} for r in c.execute("""SELECT w.title,COUNT(*) n,SUM(w.state='review')
        FROM works w JOIN q_work q ON q.work_id=w.id AND q.f=1 AND q.n=0 WHERE w.kind='series' AND w.state IN ('pending','retry','review')
        AND """+active+""" GROUP BY w.show_key ORDER BY n DESC,w.title LIMIT ?""",(limit,)).fetchall()]
    episode_open=[{'title':r[0],'works':r[1]} for r in c.execute("""SELECT w.title,COUNT(*) n FROM works w
        JOIN q_work q ON q.work_id=w.id AND q.f=1 AND q.n=0 WHERE w.kind='series' AND w.state='identified' AND """+active+"""
        AND NOT EXISTS(SELECT 1 FROM episode_queue eq WHERE eq.work_id=w.id AND eq.last_outcome='sendung_only')
        GROUP BY w.show_key ORDER BY n DESC,w.title LIMIT ?""",(limit,)).fetchall()]
    open_movies=[{'title':r[0],'year':r[1],'state':r[2]} for r in c.execute("""SELECT w.title,w.year,w.state FROM works w
        LEFT JOIN q_work q ON q.work_id=w.id WHERE w.kind='movie' AND w.state IN ('pending','retry','review')
        AND (COALESCE(q.f,0)=1 OR COALESCE(q.n,0)=0) AND """+active+""" ORDER BY (w.state='review') DESC,w.title LIMIT ?""",(limit,)).fetchall()]
    c.executescript('DROP TABLE IF EXISTS q_genre;DROP TABLE IF EXISTS q_work;')
    all_=empty()
    for k in total.values():
        for f in all_:all_[f]+=k[f]
    return {'rules':QUOTA_RULES,'total':all_,'kinds':total,'excluded':excluded,
            'channels':sorted(channels.values(),key=lambda d:-d['assignable']),
            'worklist':{'series_open':open_series,'episode_open':episode_open,'movies_open':open_movies}}

def recognition_totals(rows):
    """Sum of the channel rows per media type (table "Nach Medienart")."""
    total={k:{'works':0,'matched':0,'identified':0,'format':0,'open':0,'review':0} for k in KIND_KEYS}
    for r in rows or []:
        for k,v in (r.get('kinds') or {}).items():
            if k in total:
                for f in total[k]:total[k][f]+=v.get(f,0)
    return [{'kind':k,**v} for k,v in total.items() if v['works']]

def reclassify_batch(c,limit=500):
    cursor=get_state(c,'reclassify_cursor_v030',0)
    if cursor=='complete':return 0
    rows=c.execute("SELECT rowid AS rid,* FROM works WHERE rowid>? ORDER BY rowid LIMIT ?",(cursor,limit)).fetchall()
    for row in rows:
        cursor=row['rid']
        if row['state'] in ('manual','matched','identified'):continue
        best=c.execute('SELECT payload FROM offers WHERE work_id=? ORDER BY active DESC,rank DESC LIMIT 1',(row['id'],)).fetchone()
        if not best:continue
        source=json.loads(best[0]);m=seed(source)
        c.execute("UPDATE works SET title=?,kind=?,year=?,show_key=?,meta=?,state='pending',next_try=0,topic=? WHERE id=?",(m['title'],m['kind'],m.get('year'),showkey(m),json.dumps(m),source.get('topic',''),row['id']))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(row['id'],))
        for g in m['genres']:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(row['id'],g))
    set_state(c,'reclassify_cursor_v030',cursor if rows else 'complete')
    return len(rows)

GENRE_REFERENCE_PROVIDERS=('IMDb Offline','OMDb','TMDB','TVDB')
def heal_derived_genres(c,after='',limit=500):
    """0.6.135 (Prüfvermerk 0.6.134: Sport-Clip, Sport-Arena, Paris 2024 als Nachrichten, Sportschau Wintersport als
    Talk): sender-derived genres (genre_source „Sender (abgeleitet)“) follow the narrowed broadcaster rule – Nachrichten
    and Talk only from the programme's own name, Sport from the name. Names: work title, Sendung name, topics of its
    active offers. Other derived genres (Dokumentation, Magazin, Kultur, Kinder) stay. Returns (changed, samples, last id)."""
    import broadcaster
    rows=c.execute("""SELECT id,title,meta FROM works WHERE id>? AND json_valid(meta)
        AND json_extract(meta,'$.genre_source')='Sender (abgeleitet)' ORDER BY id LIMIT ?""",(after,limit)).fetchall()
    changed=0;samples=[]
    for row in rows:
        m=json.loads(row['meta'])
        old=list(m.get('genres') or [])
        names=[str(row['title'] or ''),str(m.get('sendung_name') or '')]
        names+=[str(t or '') for (t,) in c.execute("SELECT json_extract(payload,'$.topic') FROM offers WHERE work_id=? AND active=1",(row['id'],))]
        names=[n for n in dict.fromkeys(names) if n]
        # 0.6.136 (Mac-Prüfung 0.6.135): only a Sport name changes anything – Nachrichten/Talk stay as they were
        # (tagesschau24, hessenschau, phoenix vor ort lost them to Kultur or to nothing).
        # 0.6.138 (Mac-Prüfung 0.6.136): a regional news name (broadcaster.NEWS_NAMES) makes Nachrichten instead of Kultur.
        joined=' '.join(names)
        if broadcaster.SPORT_HINT.search(joined):new=['Sport']+[g for g in old if g not in ('Nachrichten','Talk','Sport')]
        elif broadcaster.NEWS_NAMES.search(joined):new=(['Nachrichten']+[g for g in old if g not in ('Nachrichten','Kultur')])[:2]
        else:continue
        if new==old:continue
        m['genres']=new
        if not new:m['genre_source']='Unbekannt'
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),row['id']))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(row['id'],))
        for g in new:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(row['id'],g))
        changed+=1
        if len(samples)<20:samples.append({'title':str(row['title'] or '')[:80],'before':old,'after':new})
    return changed,samples,(rows[-1]['id'] if rows else None)

BACKFILL_SOURCE='Reihe (nachgetragen)'
SERIES_REF_SOURCE='IMDb Offline (Reihe)'   # 0.6.262: Genre der erkannten Reihe für ihre Folgen
BACKFILL_MIN_SIBLINGS=3

def news_backfill_heal(c,after='',limit=500):
    """0.6.183 (Diagnose Pro 0.6.180, G1): aus der Reihe nachgetragene Genres einer regionalen Nachrichtensendung
    (broadcaster.NEWS_NAMES, z. B. „Hallo Niedersachsen“ → „Kultur“) werden „Nachrichten“ wie beim Nachtrag selbst.
    Returns (changed, samples, last id)."""
    import broadcaster
    rows=c.execute("""SELECT id,title,meta FROM works WHERE id>? AND json_valid(meta)
        AND json_extract(meta,'$.genre_source')=? ORDER BY id LIMIT ?""",(after,BACKFILL_SOURCE,limit)).fetchall()
    changed=0;samples=[]
    for row in rows:
        m=json.loads(row['meta'])
        names=' '.join(str(x or '') for x in (row['title'],m.get('title'),m.get('sendung_name')))
        if not broadcaster.NEWS_NAMES.search(names) or broadcaster.SPORT_HINT.search(names):continue
        old=list(m.get('genres') or [])
        if old==['Nachrichten']:continue
        m['genres']=['Nachrichten'];m['genre_source']='Sender (abgeleitet)'
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),row['id']))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(row['id'],))
        c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(row['id'],'Nachrichten'))
        changed+=1
        if len(samples)<20:samples.append({'title':str(row['title'] or '')[:80],'before':old,'after':['Nachrichten']})
    return changed,samples,(rows[-1]['id'] if rows else None)

def _offer_channel(c,work_id):
    row=c.execute("SELECT json_extract(payload,'$.channel') FROM offers WHERE work_id=? AND active=1 ORDER BY rank DESC LIMIT 1",(work_id,)).fetchone()
    return str(row[0] or '') if row else ''

def magazine_backfill_heal(c,after='',limit=500):
    """0.6.184 (Diagnose Pro 0.6.181, G2): aus der Reihe nachgetragene Genres bekannter Wissens-/Technikmagazine
    (broadcaster.MAGAZINE_GENRES: SRF „Einstein“ → Nachrichten, DW „Shift“ → Kultur) werden deren eigenes Genre.
    Returns (changed, samples, last id)."""
    import broadcaster
    rows=c.execute("""SELECT id,title,topic,meta FROM works WHERE id>? AND json_valid(meta)
        AND json_extract(meta,'$.genre_source') IN (?,?) ORDER BY id LIMIT ?""",(after,BACKFILL_SOURCE,'Sender (abgeleitet)',limit)).fetchall()
    changed=0;samples=[]
    for row in rows:
        m=json.loads(row['meta'])
        found=broadcaster.magazine_genres(row['topic'] or m.get('sendung_name') or m.get('title'),_offer_channel(c,row['id']))
        if not found:continue
        old=list(m.get('genres') or [])
        if old==found:continue
        m['genres']=found;m['genre_source']='Sender (abgeleitet)'
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),row['id']))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(row['id'],))
        for g in found:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(row['id'],g))
        changed+=1
        if len(samples)<20:samples.append({'title':str(row['title'] or '')[:80],'before':old,'after':found})
    return changed,samples,(rows[-1]['id'] if rows else None)

def undo_series_genre_backfill(c,limit=500):
    """0.6.132: nimmt alle bis 0.6.131 aus der Reihe nachgetragenen Genres zurück (Werke werden danach von backfill_genres
    mit der strengeren Regel neu bewertet). Returns Anzahl."""
    ids=[r[0] for r in c.execute("""SELECT id FROM works WHERE json_valid(meta)
        AND json_extract(meta,'$.genre_source')=? LIMIT ?""",(BACKFILL_SOURCE,limit))]
    for wid in ids:
        m=json.loads(c.execute('SELECT meta FROM works WHERE id=?',(wid,)).fetchone()[0])
        m.pop('genres',None);m.pop('genre_source',None)
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,))
    return len(ids)

HEADER_SOURCE='Senderangabe (nachgetragen)'
# 0.6.258 (Björn 1.12.: 697 Filme/3.586 Reihen „Unbekannt“, „der grässliche Ghul“ von KiKA): nur die feste Kopfzeile der
# Sender – „Spielfilm Deutschland 2012 …“, „Dokumentation Deutschland 2020 +++“, Titelzusatz „ - Krimidrama, Deutschland
# 2022“ oder „ | Komödie“. Freier Text („der Dokumentarfilm, den der Moderator …“, „spricht über die Komödie …“) zählt nie.
_HEADER_WORD=r'(?P<g>[A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜa-zäöüß][a-zäöüß]+)?)'
_DESC_HEADER=re.compile(r'^\s*'+_HEADER_WORD+r'(?:\s*,\s*|\s+)(?:[A-ZÄÖÜ][\wäöüß./()-]*\s+){1,4}(?:19|20)\d\d(?![\d])')
_TITLE_HEADER=(re.compile(r'\s\|\s'+_HEADER_WORD+r'\s*$'),
               re.compile(r'\s[-–]\s'+_HEADER_WORD+r'\s*,\s*(?:[A-ZÄÖÜ][\wäöüß./()-]*\s+){1,4}(?:19|20)\d\d\)?\s*$'))

def header_genres(title,description):
    """Genre aus der Kopfzeile der Senderangaben (Titelzusatz oder Beschreibungsanfang); [] wenn keins sicher ist."""
    import categories
    words=[]
    for pattern in _TITLE_HEADER:
        hit=pattern.search(str(title or ''))
        if hit:words.append(hit.group('g'))
    hit=_DESC_HEADER.match(str(description or ''))
    if hit:words.append(hit.group('g'))
    for word in words:
        word=header_word(word)
        if word and categories.of_label(word):
            found=normalized_genres([HEADER_CANON.get(word.lower(),word)])
            if found:return found
    return []

# 0.6.259 (BEFUND-06257-06258 G1: „Bundesgartenschau“, „Pre-Show“, „Windsurfen“, „Olympische“, „Musiker“, „Interviews“,
# „Reportagew“, „Comedy-Familienserie“, „Weihnachtskonzert“ … wurden Genres): nur Wörter dieser festen Genre-Liste zählen;
# zusammengesetzte „…-Doku“/„…-Reportage“/„…-Talk“ zählen als ihr Grundwort. Alles andere bleibt offen.
HEADER_GENRE_WORDS=frozenset(w.lower() for w in (
    'Fernsehfilm','TV-Film','Thriller','Psychothriller','Krimi','Krimidrama','Kriminalfilm','Krimikomödie','Drama',
    'Familiendrama','Komödie','Tragikomödie','Romanze','Liebesfilm','Satire','Märchen','Märchenfilm','Western','Horror',
    'Horrorfilm','Science-Fiction','Abenteuer','Abenteuerfilm','Actionfilm','Action','Fantasy','Mystery','Animationsfilm',
    'Animation','Trickfilm','Zeichentrick','Zeichentrickfilm','Kinderfilm','Familienfilm','Historienfilm','Historiendrama',
    'Historie','Kriegsfilm','Biografie','Biopic','Musikfilm','Musical','Melodram','Heimatfilm','Dokumentation',
    'Dokumentarfilm','Doku','Dokudrama','Langzeitdokumentation','Reportage','Reportagen','Podcast','Talk','Talkshow',
    'Kabarett','Comedy','Sitcom','Show','Spielshow','Unterhaltung','Magazin','Nachrichten','Reise','Geschichte'))
# 0.6.260 (BEFUND-06259): Sonderformen auf ihren gewohnten Genre-Namen
HEADER_CANON={'langzeitdokumentation':'Dokumentation','reportagen':'Reportage'}
_HEADER_BASE=(('-dokumentation','Dokumentation'),('-doku','Doku'),('-reportage','Reportage'),('-talk','Talk'))

def header_word(word):
    """Genre-Wort der Kopfzeile oder '' (feste Liste, Zusammensetzungen aufs Grundwort)."""
    w=str(word or '').strip()
    if w.lower() in HEADER_GENRE_WORDS:return w
    for suffix,base in _HEADER_BASE:
        if w.lower().endswith(suffix) and len(w)>len(suffix)+1:return base
    return ''

def _offer_texts(c,work_id):
    """Sender, Rubrik (Thema), Titel und Beschreibung des ersten aktiven Angebots."""
    row=c.execute("SELECT payload FROM offers WHERE work_id=? AND active=1 ORDER BY rank DESC LIMIT 1",(work_id,)).fetchone()
    try:o=json.loads(row[0] or '{}') if row else {}
    except (TypeError,ValueError):o={}
    o=o if isinstance(o,dict) else {}
    return (str(o.get('channel') or ''),str(o.get('topic') or ''),str(o.get('title') or ''),str(o.get('description') or ''))

_RUBRIC_PARTS=re.compile(r'\s*(?:,|&|\+|/|\||\bund\b|\bor\b|\bsowie\b)\s*',re.I)

_FILM_PART=re.compile(r'^(?:(?:spiel|fernseh|kino|kurz|tv-)?filme?|serien?|kino)$',re.I)

def mixed_rubric(topic):
    """True für Rubriken mit mehreren Gattungen („Filme, Dokus, Kabarett“, „Filme & Serien“). 0.6.260 (BEFUND-06259: die
    erste Fassung nahm jedes „und“/„&“/„,“ – „Dokumentationen und Reportagen“, „Bibi und Tina“, „Kultur und Pop“ verloren
    2.444 plausible Genres): gemischt nur, wenn die Teile verschiedene Genres ergeben; ein Filmwort („Filme“, „Spielfilm“)
    zählt als eigene Gattung; ein vorangestellter Bereich („Aktuelles und Gesellschaft - …“) zählt nicht."""
    import broadcaster
    text=str(topic or '')
    if ' - ' in text:text=text.rsplit(' - ',1)[1]
    parts=[p.strip() for p in _RUBRIC_PARTS.split(text) if p.strip()]
    if len(parts)<2:return False
    kinds=set()
    for p in parts:
        if _FILM_PART.match(p):kinds.add(('Film',));continue
        found=broadcaster.genres(p,names=[p])
        if found:kinds.add(tuple(sorted(found)))
    return len(kinds)>1

# 0.6.260 (BEFUND-06259 Punkt 6): Rubriken, die selbst ein Genre sind, das broadcaster nicht kennt
RUBRIC_GENRES={'reise':'Reise','reisen':'Reise','reisereportage':'Reise','reisereportagen':'Reise'}

def derived_genres(c,row,m):
    """0.6.258: Genre eines Werks ohne Kennungs-Genre aus sicheren Senderangaben, in dieser Reihenfolge:
    Kindersender (KiKA, ZDFtivi …) → „Kinder“; Kopfzeile der Senderangaben (header_genres); bei Filmen die Rubrik des
    Angebots, bei Reihen ihr Name (broadcaster.genres nur über Namen – nie aus Beschreibungstext).
    Returns (genres, source, rule)."""
    import broadcaster
    channel,topic,title,description=_offer_texts(c,row['id'])
    if channel.strip().lower() in KIDS_CHANNELS:
        return ['Kinder'],'Sender (abgeleitet)','kindersender'
    found=header_genres(title or row['title'],description)
    if found:return found,HEADER_SOURCE,'kopfzeile'
    if row['kind']=='series':
        names=[str(x or '') for x in (row['title'],m.get('title'),m.get('sendung_name'),topic)]
    else:
        # 0.6.259 (BEFUND-06257-06258 G2: ZDF „Filme, Dokus, Kabarett“ machte Thriller und Komödien zur Dokumentation):
        # eine Rubrik, die mehrere Gattungen aufzählt, ist keine Genrequelle
        names=[] if mixed_rubric(topic) else [topic]   # ein Filmtitel („Heute bin ich Samba“) sagt nichts über das Genre
    names=[n for n in dict.fromkeys(names) if n]
    if row['kind']!='series' and names and RUBRIC_GENRES.get(names[0].strip().lower()):
        return [RUBRIC_GENRES[names[0].strip().lower()]],'Sender (abgeleitet)','rubrik'
    found=broadcaster.genres(*names,names=names) if names else []
    if found:return found,'Sender (abgeleitet)','rubrik' if row['kind']!='series' else 'sendungsname'
    return [],'',''

TMDB_GENRE_SOURCE='TMDB (nachgetragen)'
TMDB_GENRE_RETRY=30*86400

def tmdb_genre_candidates(c,limit=40,now=None):
    """0.6.258 (Genre-Probe 1.12.: 190 Filme und 74 Reihen mit TMDB-Kennung ohne Genre): Werke ohne Genre mit aktivem
    Angebot, deren Kennung von TMDB stammt und die in den letzten 30 Tagen nicht schon gefragt wurden. [(id, kind, tmdb id)]"""
    now=time.time() if now is None else now
    tried=get_state(c,'tmdb_genre_tried',{}) or {}
    out=[]
    for wid,kind,ref in c.execute("""SELECT w.id,w.kind,json_extract(w.meta,'$.reference_id') FROM works w
            WHERE json_valid(w.meta) AND json_extract(w.meta,'$.provider')='TMDB' AND w.state!='manual'
            AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1) ORDER BY w.id"""):
        ref=str(ref or '')
        key=('tv/' if kind=='series' else 'movie/')+ref
        if not ref.isdigit() or (key in tried and now-float(tried[key] or 0)<TMDB_GENRE_RETRY):continue
        if key in {k for _,_,k in out}:continue
        out.append((wid,kind,key))
        if len(out)>=limit:break
    return out

def apply_tmdb_genres(c,answers,now=None):
    """answers: {tmdb key: [Genre-Namen] oder None (Abruf gescheitert)}. Trägt die Genres bei allen Werken ohne Genre mit
    dieser Kennung ein (eine Reihe: alle Folgen). Returns (changed, samples)."""
    now=time.time() if now is None else now
    tried=get_state(c,'tmdb_genre_tried',{}) or {}
    changed=0;samples=[]
    for key,names in answers.items():
        if names is None:continue
        tried[key]=now
        found=normalized_genres(names)
        if not found:continue
        kind='series' if key.startswith('tv/') else 'movie'
        for wid,title,meta in c.execute("""SELECT w.id,w.title,w.meta FROM works w WHERE w.kind=? AND json_valid(w.meta)
                AND json_extract(w.meta,'$.provider')='TMDB' AND json_extract(w.meta,'$.reference_id')=? AND w.state!='manual'
                AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)""",(kind,key.split('/',1)[1])).fetchall():
            m=json.loads(meta)
            m['genres']=found;m['genre_source']=TMDB_GENRE_SOURCE
            c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
            for g in found:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
            changed+=1
            if len(samples)<20:samples.append({'title':str(title or '')[:80],'genres':found,'source':TMDB_GENRE_SOURCE})
    # alte Einträge (über 60 Tage) vergessen, damit der Merker klein bleibt
    tried={k:v for k,v in tried.items() if now-float(v)<2*TMDB_GENRE_RETRY}
    set_state(c,'tmdb_genre_tried',tried)
    return changed,samples

# 0.6.273 (Mac-Befund 0.6.272 Billy Kuckuck): neben der erkannten Folge „Aber bitte mit Sahne!“ (Reihe Billy Kuckuck, S1E3) stand
# ein eigenes FILM-Werk „Billy Kuckuck - Aber bitte mit Sahne“ (TMDB ohne Genre) – dieselbe Sendung zweimal. Ein Film, dessen
# Titel genau „Reihe – Folgentitel“ (oder „Folgentitel – Reihe“) einer erkannten Folge ist und dessen Laufzeit passt (±10 %),
# übernimmt deren Genre und merkt sich die Folge (meta.episode_twin). Zusammenlegen der Werke erst nach Mac-Vorschau.
FILM_EPISODE_SOURCE='Folge derselben Sendung'
FILM_EPISODE_SPREAD=.10
# 0.6.274 (Mac-Befund 0.6.273: „Unter weißen Segeln“-Filme bekamen „Miniserie“/„Seifenoper“): das sind Sendeformen der Reihe,
# keine Genres eines Films – gehen nicht auf den Film über; bleibt sonst nichts, bleibt der Film ohne Genre
FILM_EPISODE_FORMATS=frozenset({'Miniserie','Seifenoper'})
_FILM_EPISODE_SPLIT=re.compile(r'\s+[-–—]\s+|:\s+')
def film_episode_twins(c,work_ids=None,limit=20000):
    """[(film_id, episode_id, genres)] – je Film genau eine passende Folge mit Genre, sonst nichts."""
    import title_norm
    only='';args=[]
    if work_ids is not None:
        args=[str(x) for x in list(work_ids)[:900]]
        if not args:return []
        only='AND w.id IN (%s)'%','.join('?'*len(args))
    films=[];wanted=set()
    for wid,title in c.execute("""SELECT w.id,w.title FROM works w WHERE w.kind='movie' AND w.state!='manual' %s
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1) LIMIT ?"""%only,(*args,limit)):
        parts=_FILM_EPISODE_SPLIT.split(str(title or ''),maxsplit=1)
        if len(parts)!=2:continue
        a,b_=title_norm.strict(parts[0]),title_norm.strict(parts[1])
        if a and b_:films.append((wid,a,b_));wanted.update((parts[0].strip(),parts[1].strip()))
    if not films:return []
    eps={}
    weak=FS_REPLACEABLE+('Senderhinweis','')            # nur Genres aus echter Quelle weitergeben, keine abgeleiteten
    names=sorted(wanted)
    for i in range(0,len(names),400):
        chunk=names[i:i+400]
        for wid,show,ep,genres in c.execute("""SELECT w.id,w.title,json_extract(w.meta,'$.episode_title'),
                (SELECT group_concat(g.genre,'|') FROM work_genres g WHERE g.work_id=w.id)
                FROM works w WHERE w.kind='series' AND w.title IN (%s)
                AND w.state IN ('matched','identified','manual')
                AND COALESCE(json_extract(w.meta,'$.genre_source'),'') NOT IN (%s)"""%(','.join('?'*len(chunk)),','.join('?'*len(weak))),
                [*chunk,*weak]):
            k=(title_norm.strict(show),title_norm.strict(ep))
            if k[1] and genres:eps.setdefault(k,[]).append((wid,sorted(set(genres.split('|'))-FILM_EPISODE_FORMATS)))
    def minutes(wid):
        row=c.execute("SELECT MAX(CAST(json_extract(payload,'$.duration') AS INTEGER)) FROM offers WHERE work_id=? AND active=1",(wid,)).fetchone()
        return (row[0] or 0) if row else 0
    out=[]
    for wid,a,b_ in films:
        hits=eps.get((a,b_),[])+eps.get((b_,a),[])
        if len(hits)!=1:continue
        ep,genres=hits[0]
        fd,ed=minutes(wid),minutes(ep)
        if not fd or not ed or max(fd,ed)/min(fd,ed)-1>FILM_EPISODE_SPREAD:continue
        out.append((wid,ep,genres))
    return out

def film_episode_genres(c,work_ids=None):
    """Genre der Folge für Filmwerke ohne Genre (film_episode_twins). Returns (Paare gefunden, Filme mit neuem Genre, Beispiele)."""
    pairs=film_episode_twins(c,work_ids);changed=0;samples=[]
    film_episode_formats_undo(c,work_ids)
    for wid,ep,genres in pairs:
        if not genres:continue                          # Folge trägt nur Sendeformen (Miniserie/Seifenoper)
        row=c.execute("SELECT title,meta FROM works WHERE id=? AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=works.id)",(wid,)).fetchone()
        m=json.loads(c.execute('SELECT meta FROM works WHERE id=?',(wid,)).fetchone()[0] or '{}')
        if m.get('episode_twin')!=ep:
            m['episode_twin']=ep
            c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
        if not row:continue
        m.update(genres=genres,genre_source=FILM_EPISODE_SOURCE)
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
        for g in genres:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
        changed+=1
        if len(samples)<10:samples.append({'title':str(row[0] or '')[:80],'genres':genres})
    return len(pairs),changed,samples

def film_episode_formats_undo(c,work_ids=None):
    """0.6.274: von 0.6.273 übertragene Sendeformen (FILM_EPISODE_FORMATS) wieder vom Film nehmen – nur Werke mit Quelle
    FILM_EPISODE_SOURCE; bleibt kein Genre, ist der Film wieder ohne Genre (kommt erneut in die Nachschlage-Warteschlange)."""
    only='';args=[]
    if work_ids is not None:
        args=[str(x) for x in list(work_ids)[:900]]
        if not args:return 0
        only='AND w.id IN (%s)'%','.join('?'*len(args))
    formats=sorted(FILM_EPISODE_FORMATS);fixed=0
    for wid,meta in c.execute("""SELECT w.id,w.meta FROM works w WHERE w.kind='movie'
            AND json_extract(w.meta,'$.genre_source')=? %s
            AND EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id AND g.genre IN (%s))"""%(only,','.join('?'*len(formats))),
            (FILM_EPISODE_SOURCE,*args,*formats)).fetchall():
        c.execute('DELETE FROM work_genres WHERE work_id=? AND genre IN (%s)'%','.join('?'*len(formats)),(wid,*formats))
        m=json.loads(meta or '{}');left=[g for g in m.get('genres') or [] if g not in FILM_EPISODE_FORMATS]
        if left:m['genres']=left
        else:m.pop('genres',None);m.pop('genre_source',None)
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid));fixed+=1
    return fixed

SENDER_SERIES_BATCH=300
def show_median_duration(c,show):
    """0.6.324 (BEFUND-06321 H2: „HUNDERTZEHN“ wurde zurückgenommen und im selben Lauf wieder gefüllt – das Urteil hing an der
    zufälligen Probefolge, 466–1.230 s): mittlere Länge (Median) der Folgen einer Reihe aus ihren aktiven Angeboten, je Werk
    ein Angebot; None ohne Längenangabe."""
    import statistics
    values=[]
    for (d,) in c.execute("""SELECT (SELECT json_extract(o.payload,'$.duration') FROM offers o WHERE o.work_id=w.id AND o.active=1
            ORDER BY o.rank LIMIT 1) FROM works w WHERE w.show_key=? AND w.kind='series'""",(show,)):
        try:d=float(d or 0)
        except (TypeError,ValueError):d=0
        if d>0:values.append(d)
    return int(statistics.median(values)) if values else None

def sender_series_candidates(c,stamp,limit=SENDER_SERIES_BATCH,shows=None):
    """0.6.318: Reihen, deren Folgen über die ARD-/ZDF-Seite zugeordnet sind und kein Genre tragen – je Reihe ein Werk mit
    Angebot als Probe; je Archivstand nur einmal gefragt. Returns [(show_key, work id, meta, row)]."""
    import broadcaster
    tried=get_state(c,'sender_series_tried',{}) or {}
    out=[];seen=set()
    for wid,show,meta in c.execute("""SELECT w.id,w.show_key,w.meta FROM works w WHERE w.kind='series' AND COALESCE(w.show_key,'')!=''
            AND w.state!='manual' AND json_valid(w.meta) AND json_extract(w.meta,'$.provider') IN (%s)
            AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1) ORDER BY w.show_key,w.id"""%','.join('?'*len(broadcaster.PROVIDERS)),
            broadcaster.PROVIDERS):
        if show in seen or (shows is None and tried.get(show)==stamp) or (shows is not None and show not in shows):continue
        seen.add(show)
        offer=c.execute('SELECT payload FROM offers WHERE work_id=? AND active=1 ORDER BY rank LIMIT 1',(wid,)).fetchone()
        try:row=json.loads(offer[0]);m=json.loads(meta)
        except (TypeError,ValueError):continue
        row['duration']=show_median_duration(c,show) or row.get('duration')
        out.append((show,wid,m,row))
        if len(out)>=limit:break
    return out

def apply_sender_series(c,answers,stamp):
    """answers: {show_key: Kandidat der IMDb-Reihe oder None}. Trägt Genre und Reihen-Nummer bei allen genrelosen, über die
    Senderseite zugeordneten Folgen der Reihe ein; Kurzbeiträge ohne Folgennummer bekommen kein Erzählgenre (wie 0.6.261).
    Returns (changed, samples)."""
    import broadcaster
    tried=get_state(c,'sender_series_tried',{}) or {}
    changed=0;samples=[]
    for show,pick in answers.items():
        tried[show]=stamp
        found=normalized_genres((pick or {}).get('genres') or [])
        if not found:continue
        n=0
        for wid,meta in c.execute("""SELECT w.id,w.meta FROM works w WHERE w.kind='series' AND w.show_key=? AND w.state!='manual'
                AND json_valid(w.meta) AND json_extract(w.meta,'$.provider') IN (%s)
                AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)"""%','.join('?'*len(broadcaster.PROVIDERS)),
                (show,*broadcaster.PROVIDERS)).fetchall():
            m=json.loads(meta)
            if m.get('episode') is None and set(found)<=BACKFILL_FICTION:
                own_len=c.execute("SELECT MAX(COALESCE(json_extract(payload,'$.duration'),0)) FROM offers WHERE work_id=? AND active=1",(wid,)).fetchone()[0] or 0
                if own_len and own_len<BACKFILL_SHORT_SECONDS:continue
            m.update(genres=found,genre_source=SERIES_REF_SOURCE,sender_series_ref=str(pick.get('reference_id') or ''))
            c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
            for g in found:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
            n+=1
        changed+=n
        if n and len(samples)<10:samples.append({'show':str(show)[:80],'genres':found,'works':n})
    if len(tried)>20000:tried={}
    set_state(c,'sender_series_tried',tried)
    return changed,samples

SENDER_SERIES_RECHECK='sender_series_recheck_v06320'
def sender_series_filled(c):
    """Reihen, deren Genre aus sender_series_ref stammt (0.6.318/0.6.319): [(show_key, work id, meta, row, ref)] – je Reihe und
    Nummer ein Werk als Probe."""
    out=[];seen=set()
    for wid,show,meta in c.execute("""SELECT w.id,w.show_key,w.meta FROM works w WHERE w.kind='series' AND json_valid(w.meta)
            AND COALESCE(json_extract(w.meta,'$.sender_series_ref'),'')!='' AND json_extract(w.meta,'$.genre_source')=?
            ORDER BY w.show_key,w.id""",(SERIES_REF_SOURCE,)):
        m=json.loads(meta);ref=str(m.get('sender_series_ref') or '')
        if (show,ref) in seen:continue
        seen.add((show,ref))
        offer=c.execute('SELECT payload FROM offers WHERE work_id=? ORDER BY active DESC,rank LIMIT 1',(wid,)).fetchone()
        try:row=json.loads(offer[0]) if offer else {}
        except (TypeError,ValueError):row={}
        row['duration']=show_median_duration(c,show) or row.get('duration')
        out.append((show,wid,m,row,ref))
    return out

def sender_series_retract(c,drops):
    """drops: [(show_key, ref)] – das aus dieser Reihen-Nummer nachgetragene Genre wieder nehmen (Werke sind danach ohne Genre
    und ohne sender_series_ref; Zuordnung der Folge, Zustand und alles andere bleiben). Returns (works, samples)."""
    changed=0;samples=[]
    for show,ref in drops:
        n=0
        for wid,meta in c.execute("""SELECT w.id,w.meta FROM works w WHERE w.kind='series' AND w.show_key=? AND json_valid(w.meta)
                AND json_extract(w.meta,'$.sender_series_ref')=? AND json_extract(w.meta,'$.genre_source')=?""",(show,ref,SERIES_REF_SOURCE)).fetchall():
            m=json.loads(meta)
            for k in ('genres','genre_source','sender_series_ref'):m.pop(k,None)
            c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
            c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,));n+=1
        changed+=n
        if n and len(samples)<20:samples.append({'show':str(show)[:80],'ref':ref,'works':n})
    return changed,samples

FILM_SERIES_SOURCE='Filmreihe (einhellig, nachgetragen)'
FILM_SERIES_MIN=2
def _film_series_key(title):
    """„Die Toten am Meer – Tod an der Klippe“ → Schlüssel der Reihe (Teil vor dem ersten Trenner); '' ohne Trenner."""
    pieces=_FILM_EPISODE_SPLIT.split(cleaned(str(title or '')),1)
    if len(pieces)<2 or not pieces[1].strip():return ''
    k=key(pieces[0])
    return k if len(k)>=5 else ''
def film_series_genres(c,work_ids=None):
    """0.6.318 (Björn 8.12.: „Die Toten am Meer – Tod an der Klippe“ – erkannt über TMDB, dort ohne Genre): ein erkannter
    Film „<Reihe> – <Titel>“ ohne Genre übernimmt die Erzählgenres, die ALLE anderen erkannten Filme derselben Filmreihe
    tragen (mindestens FILM_SERIES_MIN Filme mit eigenem Genre aus einer Kennung; nachgetragene Reihen-Genres zählen nicht).
    Kein Raten aus der Beschreibung, keine Sach-Genres, nichts bei Uneinigkeit. Returns (Filme mit neuem Genre, Beispiele)."""
    only='';args=[]
    if work_ids is not None:
        args=[str(x) for x in list(work_ids)[:900]]
        if not args:return 0,[]
        only='AND w.id IN (%s)'%','.join('?'*len(args))
    todo={}
    for wid,title,meta in c.execute("""SELECT w.id,w.title,w.meta FROM works w WHERE w.kind='movie' AND w.state!='manual' AND json_valid(w.meta)
            AND COALESCE(json_extract(w.meta,'$.reference_id'),'')!='' %s
            AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)"""%only,args).fetchall():
        k=_film_series_key(title)
        if k:todo.setdefault(k,[]).append((wid,title,meta))
    if not todo:return 0,[]
    seen={}
    for title,genres in c.execute("""SELECT w.title,group_concat(g.genre,'\x1f') FROM works w JOIN work_genres g ON g.work_id=w.id
            WHERE w.kind='movie' AND json_valid(w.meta) AND COALESCE(json_extract(w.meta,'$.reference_id'),'')!=''
            AND COALESCE(json_extract(w.meta,'$.genre_source'),'') NOT IN (?,?,?) GROUP BY w.id""",(FILM_SERIES_SOURCE,BACKFILL_SOURCE,FEW_SOURCE)):
        k=_film_series_key(title) or key(cleaned(str(title or '')))
        if k in todo:seen.setdefault(k,[]).append(set(str(genres or '').split('\x1f')))
    changed=0;samples=[]
    for k,works in todo.items():
        sets=seen.get(k) or []
        if len(sets)<FILM_SERIES_MIN:continue
        found=sorted(set.intersection(*sets)&QUOTA_FICTION)[:3]
        if not found:continue
        for wid,title,meta in works:
            m=json.loads(meta or '{}')
            m.update(genres=found,genre_source=FILM_SERIES_SOURCE)
            c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
            for g in found:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
            changed+=1
            if len(samples)<10:samples.append({'title':str(title or '')[:80],'genres':found,'films':len(sets)})
    return changed,samples

TMDB_IMDB_SOURCE='IMDb Offline (über IMDb-Nummer des TMDB-Films)'
def backfill_genres(c,imdb_genres=None,after='',limit=500,cache=None,stats=None,work_ids=None):
    """0.6.127 (Björn 23.11.2026: Werkkatalog „Unbekannt“ 2.008 Filme / 4.052 Reihen; Diagnose Air 0.6.120 N-E – das
    sind Werke ganz ohne Rohgenre, z. B. verknüpfte „50 Jahre Roland Kaiser“, „Accept – Hellfest“): Werke mit aktivem
    Angebot und ohne Genre bekommen es nachgetragen – aus dem lokalen IMDb-Archiv, wenn sie mit einer IMDb-Kennung
    verknüpft/erkannt sind, sonst als Folge einer Reihe die Genres, die mindestens die Hälfte der Geschwister mit Genre
    trägt (höchstens drei). Art, Zustand und Identität bleiben. Returns (changed, samples, last id)."""
    # 0.6.271: work_ids – gezielter Nachtrag nur für diese Werke („Genre jetzt nachschlagen“)
    ids=[] if work_ids is None else [str(x) for x in list(work_ids)[:900]]
    only='' if work_ids is None else 'AND w.id IN (%s)'%(','.join('?'*len(ids)) or 'NULL')
    if not after and work_ids is None:
        undone=few_fiction_info_undo(c)          # 0.6.276: Schutzfall Informationssender, einmal je Gesamtlauf
        if undone and stats is not None:stats['few_fiction_info_undo']=undone
    rows=c.execute("""SELECT w.id,w.kind,w.show_key,w.meta,w.title FROM works w WHERE w.id>? AND w.state!='manual'
        AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)
        AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1) %s ORDER BY w.id LIMIT ?"""%only,(after,*ids,limit)).fetchall()
    # 0.6.135 (Prüfvermerk 0.6.134: Nachtrag auf dem Air-Weg 43 min): the siblings' own genres do not change during a
    # run (backfilled ones never count), so the caller may keep one cache across all batches of a run.
    changed=0;samples=[];siblings={} if cache is None else cache
    for row in rows:
        try:m=json.loads(row['meta'] or '{}')
        except (TypeError,ValueError):continue
        found=[];source=''
        ref=str(m.get('episode_reference_id') or m.get('reference_id') or '')
        if imdb_genres and ref.startswith('tt') and m.get('provider') in GENRE_REFERENCE_PROVIDERS:
            try:found=normalized_genres(imdb_genres(ref))
            except Exception:found=[]
            source='IMDb Offline (nachgetragen)'
            # 0.6.262 (Björn 1.12.: „wenn eine Serie eindeutig identifiziert ist …, gehören auch alle Folgen zu diesem
            # Genre“): hat die Folge selbst kein Genre im Archiv, gilt das der erkannten Reihe (Reihenkennung). Folgen ohne
            # eigene Folgenkennung, die viel kürzer als eine Folge sind, bekommen kein Erzählgenre (wie 0.6.261).
            series_ref=str(m.get('reference_id') or '')
            if not found and row['kind']=='series' and series_ref.startswith('tt') and series_ref!=ref:
                try:found=normalized_genres(imdb_genres(series_ref))
                except Exception:found=[]
                source=SERIES_REF_SOURCE
            if found and row['kind']=='series' and not m.get('episode_reference_id') and set(found)<=BACKFILL_FICTION:
                own_len=c.execute("SELECT MAX(COALESCE(json_extract(payload,'$.duration'),0)) FROM offers WHERE work_id=? AND active=1",(row['id'],)).fetchone()[0] or 0
                if own_len and own_len<BACKFILL_SHORT_SECONDS:
                    found=[]
                    if stats is not None:stats['kurzbeitrag_ohne_fiktion']=stats.get('kurzbeitrag_ohne_fiktion',0)+1
            if found and row['kind']=='series' and stats is not None:stats['reihenkennung']=stats.get('reihenkennung',0)+1
        if not found and imdb_genres and row['kind']=='movie' and m.get('provider')=='TMDB' and str(m.get('imdb_id') or '').startswith('tt'):
            # 0.6.315 (PROBE-06314-OHNE-GENRE am M4: 110 TMDB-Filme ohne Genre bei TMDB, 34 davon tragen die IMDb-Nummer desselben
            # Films und das Archiv führt für alle 34 Genres): gleiche Identität, andere Quelle – kein Raten
            try:found=normalized_genres(imdb_genres(str(m['imdb_id'])))
            except Exception:found=[]
            if found:
                source=TMDB_IMDB_SOURCE
                if stats is not None:stats['tmdb_film_imdb_nummer']=stats.get('tmdb_film_imdb_nummer',0)+1
        if not found and row['kind']=='series' and row['show_key']:
            # 0.6.138 (Mac-Prüfung 0.6.136: hessenschau 3.442 ohne Genre): a regional news name is Nachrichten itself
            import broadcaster
            names=' '.join(str(x or '') for x in (row['title'],m.get('title'),m.get('sendung_name')))
            # 0.6.139 (Prüfvermerk 0.6.138: „buten un binnen | sportblitz“ bekam Nachrichten): ein Sportname geht vor
            if broadcaster.NEWS_NAMES.search(names) and not broadcaster.SPORT_HINT.search(names):
                found=['Nachrichten'];source='Sender (abgeleitet)'
            # 0.6.184 (G2): ein bekanntes Wissens-/Technikmagazin trägt sein eigenes Genre statt dem der Geschwister
            else:
                topic=c.execute('SELECT topic FROM works WHERE id=?',(row['id'],)).fetchone()[0]
                found=broadcaster.magazine_genres(topic or m.get('sendung_name') or m.get('title'),_offer_channel(c,row['id']))
                if found:source='Sender (abgeleitet)'
        if not found:
            found,derived_source,rule=derived_genres(c,row,m)
            if found:
                source=derived_source
                if stats is not None:stats[rule]=stats.get(rule,0)+1
        if not found and row['kind']=='series' and row['show_key']:
            if row['show_key'] not in siblings:
                # 0.6.132 (Diagnose Air 0.6.131: „Rudis Rasselbande“, „Kunst + Krempel“ als Nachrichten): nur Geschwister
                # mit eigenem Genre zählen – nachgetragene Genres früherer Stapel schaukelten sich sonst auf –, mindestens
                # BACKFILL_MIN_SIBLINGS davon und ein Genre muss zwei Drittel von ihnen tragen.
                own="""FROM work_genres g JOIN works w ON w.id=g.work_id WHERE w.show_key=?
                    AND COALESCE(json_extract(CASE WHEN json_valid(w.meta) THEN w.meta END,'$.genre_source'),'') NOT IN (?,?)"""
                with_genre=c.execute('SELECT COUNT(DISTINCT g.work_id) '+own,(row['show_key'],BACKFILL_SOURCE,FEW_SOURCE)).fetchone()[0]
                common=c.execute('SELECT g.genre,COUNT(*) n '+own+' GROUP BY g.genre ORDER BY n DESC,g.genre LIMIT 3',
                    (row['show_key'],BACKFILL_SOURCE,FEW_SOURCE)).fetchall()
                picked=[g for g,n in common if n*3>=with_genre*2] if with_genre>=BACKFILL_MIN_SIBLINGS else []
                few=False
                if not picked and 0<with_genre<BACKFILL_MIN_SIBLINGS:
                    picked=few_sibling_genres(c,row['show_key']);few=bool(picked)
                # 0.6.261 (Diagnose 0.6.259: DW-Beiträge von 7 min unter der Reihe „Deutschland“ bekamen Drama/Thriller):
                # typische Länge der Geschwister mit eigenem Genre, um kurze fremde Beiträge zu erkennen
                typical=0
                if picked and set(picked)<=BACKFILL_FICTION:
                    lengths=sorted(float(d or 0) for (d,) in c.execute("""SELECT MAX(COALESCE(json_extract(o.payload,'$.duration'),0))
                        FROM works w JOIN offers o ON o.work_id=w.id WHERE w.show_key=? AND EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)
                        AND COALESCE(json_extract(CASE WHEN json_valid(w.meta) THEN w.meta END,'$.genre_source'),'') NOT IN (?,?) GROUP BY w.id LIMIT 60""",
                        (row['show_key'],BACKFILL_SOURCE,FEW_SOURCE)) if d)
                    typical=lengths[len(lengths)//2] if lengths else 0
                siblings[row['show_key']]=(picked,typical,few)
            found,typical,few=siblings[row['show_key']];source=FEW_SOURCE if few else BACKFILL_SOURCE
            if found and typical:
                own_len=c.execute("SELECT MAX(COALESCE(json_extract(payload,'$.duration'),0)) FROM offers WHERE work_id=? AND active=1",(row['id'],)).fetchone()[0] or 0
                if own_len and own_len<BACKFILL_SHORT_SECONDS and own_len<typical*0.4:
                    found=[]
                    if stats is not None:stats['kurzbeitrag_ohne_fiktion']=stats.get('kurzbeitrag_ohne_fiktion',0)+1
        if not found:continue
        if source==FEW_SOURCE and stats is not None:
            stats['reihe_wenige_einhellig']=stats.get('reihe_wenige_einhellig',0)+1
        m['genres']=found;m['genre_source']=source
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),row['id']))
        for g in found:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(row['id'],g))
        changed+=1
        if len(samples)<20:samples.append({'title':str(row['title'] or '')[:80],'genres':found,'source':source})
    return changed,samples,(rows[-1]['id'] if rows else None)

# 0.6.261: Erzählgenres einer Reihe gehen nicht auf kurze Beiträge über, die viel kürzer als ihre Folgen sind
# (Nachrichtenbeiträge, Ausschnitte unter einer gleichnamigen Fiktionsreihe) – lieber ohne Genre als falsch
BACKFILL_FICTION=frozenset({'Drama','Thriller','Krimi','Romantik','Komödie','Horror','Action','Science-Fiction','Fantasy',
                            'Seifenoper','Abenteuer','Mystery','Western','Krieg','Erotik','Historie'})
BACKFILL_SHORT_SECONDS=20*60

# 0.6.263 (Björn 1.12. 23:10: „wenn eine Serie eindeutig … zu einem Genre gehört, gehören auch alle Folgen dazu“; Mac-Probe
# 0.6.263: 335 der 426 Reihen mit einzelnen Folgen ohne Genre scheiterten an „mindestens 3 Folgen mit eigenem Genre“).
# 0.6.264 (BEFUND-06263 M1: 2.002 Werke in 192 Reihen, 11 von 40 geprüften falsch – übertragen wurden fast immer aus Namen
# abgeleitete Sendergenres: „Fit mit Felix“ → Kultur, „plan b“ → Talk, Sammelthemen „Trailer“/„Beitrag“): mit nur 1–2 Folgen
# zählt nur ein Genre aus einer Kennung (IMDb/TMDB/TVDB/Wikidata …); jede Folge mit eigenem Genre – auch abgeleitet – muss
# es tragen (sonst Widerspruch → nichts); Sammel- und Beitragsthemen sind ausgeschlossen; Riesenreihen mit verschwindender
# Minderheit ebenfalls. Eigene Quelle FEW_SOURCE: zählt nie als Geschwister-Genre und ist mit undo_few_sibling rücknehmbar.
FEW_SIBLINGS_MAX_WORKS=40
FEW_SOURCE='Reihe (einhellig, nachgetragen)'
FEW_REFERENCE_SOURCES=('IMDb Offline','IMDb','TMDB','TVDB','OMDb','Wikidata','IMDb Offline (nachgetragen)','IMDb Offline (Reihe)',
                       'TMDB (nachgetragen)','Wikidata (nachgetragen)')
FEW_CONTAINER=re.compile(r'(?i)\b(?:trailer|teaser|beitr[aä]ge?|clips?|ausschnitte?|highlights?|best of|kurzfassung|vorschau|'
                         r'extras?|bonus|making of|sammlung|mediathek|sendungen|programm(?:tipps?)?|magazin(?:beitr[aä]ge)?)\b')

# 0.6.276 (BEFUND-06264, Schutzfall „Alles, was Recht ist“: PHOENIX-Reihe, 20 von 21 Folgen bekamen Drama/Komödie, weil eine
# einzige Folge per IMDb-Archiv der gleichnamigen Fiktionsserie zugeordnet war): reine Informationssender zeigen keine
# Fiktion – läuft eine Reihe nur dort, breitet die Regel „1–2 einhellige Folgen“ keine Erzählgenres aus (andere bleiben)
FEW_INFO_CHANNELS=frozenset({'phoenix','zdfinfo','tagesschau24'})

# 0.6.277 (BEFUND-06276 P1): ein einzelner fremder Kurzspot (ORF „Information im öffentlichen Interesse“, 1 min) hob den
# Schutz auf – Angebote unter FEW_INFO_SHORT Sekunden zählen nicht, und es reicht ein Anteil von FEW_INFO_SHARE
FEW_INFO_SHORT=180
FEW_INFO_SHARE=0.9

def _show_channels(c,show_key):
    """Angebote je Sender einer Reihe: {sender: [alle, ohne Kurzangebote]}."""
    out={}
    for ch,dur in c.execute("""SELECT json_extract(o.payload,'$.channel'),CAST(json_extract(o.payload,'$.duration') AS INTEGER)
            FROM works w JOIN offers o ON o.work_id=w.id WHERE w.show_key=? AND o.active=1""",(show_key,)):
        entry=out.setdefault(str(ch or '').strip().lower(),[0,0]);entry[0]+=1
        if not dur or dur>=FEW_INFO_SHORT:entry[1]+=1
    return out

def few_info_only(c,show_key):
    chans=_show_channels(c,show_key)
    if not chans:return False
    col=1 if any(v[1] for v in chans.values()) else 0                 # nur Kurzangebote: dann alle zählen
    total=sum(v[col] for v in chans.values())
    info=sum(v[col] for ch,v in chans.items() if ch in FEW_INFO_CHANNELS)
    return total>0 and info>=FEW_INFO_SHARE*total

def few_fiction_info_undo(c):
    """Nimmt nachgetragene Erzählgenres (Quelle FEW_SOURCE) bei Reihen nur auf Informationssendern zurück; andere Genres
    bleiben. Nur eigene, regelbasiert nachgetragene Werte. Returns Zahl der Werke."""
    fixed=0;checked={}
    for wid,show,meta in c.execute("""SELECT id,show_key,meta FROM works WHERE json_valid(meta)
            AND json_extract(meta,'$.genre_source')=?""",(FEW_SOURCE,)).fetchall():
        m=json.loads(meta or '{}');genres=list(m.get('genres') or [])
        if not set(genres)&BACKFILL_FICTION:continue
        if show not in checked:checked[show]=few_info_only(c,show)
        if not checked[show]:continue
        left=[g for g in genres if g not in BACKFILL_FICTION]
        c.execute('DELETE FROM work_genres WHERE work_id=? AND genre IN (%s)'%','.join('?'*len(BACKFILL_FICTION)),(wid,*sorted(BACKFILL_FICTION)))
        if left:m['genres']=left
        else:m['genres']=[];m['genre_source']='Unbekannt'
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid));fixed+=1
    return fixed

def few_sibling_genres(c,show_key):
    import broadcaster
    total,topic=c.execute("""SELECT COUNT(*),MAX(topic) FROM works WHERE show_key=? AND kind='series'
        AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=works.id AND o.active=1)""",(show_key,)).fetchone()
    if not total or (topic and (broadcaster.CONTAINER.search(str(topic)) or FEW_CONTAINER.search(str(topic)))):return []
    own={}
    for wid,meta,genre in c.execute("""SELECT w.id,w.meta,g.genre FROM works w JOIN work_genres g ON g.work_id=w.id
            WHERE w.show_key=? AND w.kind='series'""",(show_key,)):
        try:src=str(json.loads(meta or '{}').get('genre_source') or '')
        except ValueError:src=''
        if src in (BACKFILL_SOURCE,FEW_SOURCE):continue
        entry=own.setdefault(wid,[src,set()]);entry[1].add(genre)
    if not own or len(own)>=BACKFILL_MIN_SIBLINGS:return []
    if total>FEW_SIBLINGS_MAX_WORKS and len(own)*10<total:return []
    if not all(src in FEW_REFERENCE_SOURCES for src,_ in own.values()):return []
    common=set.intersection(*[g for _,g in own.values()])
    if common&BACKFILL_FICTION and few_info_only(c,show_key):common-=BACKFILL_FICTION   # 0.6.276: Schutzfall Informationssender
    return sorted(common)

def undo_few_sibling(c):
    """Nimmt die Genres der Regel „1–2 einhellige Folgen“ zurück (Quelle FEW_SOURCE). Returns Zahl der Werke."""
    ids=[r[0] for r in c.execute("SELECT id FROM works WHERE json_valid(meta) AND json_extract(meta,'$.genre_source')=?",(FEW_SOURCE,))]
    for wid in ids:
        m=json.loads(c.execute('SELECT meta FROM works WHERE id=?',(wid,)).fetchone()[0])
        m['genres']=[];m['genre_source']='Unbekannt'
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,))
    return len(ids)


# 0.6.265: fernsehserien.de (Modul fernsehserien) – Kandidaten und Übernahme
FS_REPLACEABLE=('Sender (abgeleitet)','Reihe (nachgetragen)','Reihe (einhellig, nachgetragen)','Unbekannt')

# 0.6.271 (Koordinator 2.12.: „Warteschlange soll Reihen bevorzugen, die Björn gerade geöffnet hat“): Titelseite ohne Genre
# merkt die Reihe/das Werk 7 Tage vor; fernsehserien.de und Wikidata nehmen diese zuerst
GENRE_INTEREST_DAYS=7;GENRE_INTEREST_MAX=100
def genre_interest_add(c,show='',work_id=None,now=None):
    now=time.time() if now is None else now
    keep={k:t for k,t in (get_state(c,'genre_interest',{}) or {}).items() if now-float(t or 0)<GENRE_INTEREST_DAYS*86400}
    if not show and work_id is not None:
        row=c.execute('SELECT show_key FROM works WHERE id=?',(str(work_id),)).fetchone()
        if not row:return 0
        show=row[0] or '#%s'%work_id
    show=str(show or '')[:200]
    if not show:return 0
    keep[show]=now
    keep=dict(sorted(keep.items(),key=lambda kv:-float(kv[1]))[:GENRE_INTEREST_MAX])
    set_state(c,'genre_interest',keep);return len(keep)
def genre_interest(c,now=None):
    """{show_key oder '#Werk-Id': Zeitpunkt} der zuletzt geöffneten Titelseiten ohne Genre (höchstens 7 Tage)."""
    now=time.time() if now is None else now
    return {k:t for k,t in (get_state(c,'genre_interest',{}) or {}).items() if now-float(t or 0)<GENRE_INTEREST_DAYS*86400}

def fs_candidates(c,limit,found_days,missing_days,now=None,shows=None):
    """Reihen mit aktiven Folgen ohne Genre, größte zuerst, ohne die in der Frist schon geprüften (catalog_state
    fs_checked). shows (0.6.271, gezielter Nachtrag): nur diese Reihen, ohne Frist. [{show_key,title,channels,years}]"""
    import datetime
    now=time.time() if now is None else now
    checked={} if shows is not None else (get_state(c,'fs_checked',{}) or {})
    only='';args=()
    if shows is not None:
        args=tuple(sorted({str(s) for s in shows if s}))[:200]
        if not args:return []
        only='AND w.show_key IN (%s)'%','.join('?'*len(args))
    out=[]
    # 0.6.269 (Mac-Befund F1: Celebrate Culture an Stelle 2.834 von 3.014, ~57 h): abwechselnd eine große Reihe (viele Werke
    # auf einmal) und eine kleine Reihe ganz ohne Genre (kleinste zuerst) – kleine Reihen warten nicht mehr tagelang
    # 0.6.273 (Mac-Befund 0.6.272 F1: Celebrate Culture an Stelle 3.007, weil eine Folge ein abgeleitetes „Kultur“ trug):
    # „ganz ohne Genre“ heißt ohne Genre aus einer echten Quelle – abgeleitete und übertragene zählen nicht
    weak=FS_REPLACEABLE+('Senderhinweis','')
    real=("SELECT s.show_key FROM work_genres g JOIN works s ON s.id=g.work_id WHERE s.kind='series' AND COALESCE(s.show_key,'')!='' "
          "AND COALESCE(json_extract(s.meta,'$.genre_source'),'') NOT IN (%s)"%','.join("'%s'"%x.replace("'","''") for x in weak))
    rows=c.execute("""SELECT w.show_key,MAX(w.title),COUNT(*) n,
            w.show_key IN (%s) any_genre
            FROM works w WHERE w.kind='series'
            AND COALESCE(w.show_key,'')!='' AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1) %s GROUP BY w.show_key ORDER BY n DESC,w.show_key LIMIT 5000"""%(real,only),args).fetchall()
    big=[r for r in rows];small=sorted((r for r in rows if not r[3]),key=lambda r:(r[2],r[0]))
    order=[];seen_keys=set()
    for i in range(max(len(big),len(small))):
        for r in ((big[i] if i<len(big) else None),(small[i] if i<len(small) else None)):
            if r and r[0] not in seen_keys:seen_keys.add(r[0]);order.append(r)
    wanted=genre_interest(c,now) if shows is None else {}
    if wanted:order.sort(key=lambda r:0 if r[0] in wanted else 1)   # zuletzt geöffnete zuerst, sonst Reihenfolge wie oben
    for show,title,n,_any in order:
        seen=checked.get(show)
        if seen and now-float(seen[0])<(found_days if seen[1]=='ok' else missing_days)*86400:continue
        out.append(fs_show_facts(c,show,title))
        if len(out)>=limit:break
    return out

def fs_show_facts(c,show,title):
    """{show_key,title,channels,years} einer Reihe für fernsehserien.judge (aus bis zu 200 aktiven Angeboten)."""
    import datetime
    channels=set();years=set()
    for payload, in c.execute("""SELECT o.payload FROM works w JOIN offers o ON o.work_id=w.id WHERE w.show_key=?
            AND w.kind='series' AND o.active=1 LIMIT 200""",(show,)):
        try:p=json.loads(payload or '{}')
        except ValueError:continue
        if p.get('channel'):channels.add(str(p['channel']))
        try:years.add(datetime.datetime.fromtimestamp(int(p.get('timestamp') or 0)).year if int(p.get('timestamp') or 0)>0 else None)
        except (TypeError,ValueError,OverflowError,OSError):pass
    return {'show_key':show,'title':title,'channels':sorted(channels),'years':sorted(y for y in years if y)}

# 0.6.279 (Koordinator 2.12. nach Probe fs_folgen: Testlauf nur für echte episodische Serien, mit Tagesobergrenze, erst nach
# Björns Ja – Einstellung „fs_episodes“ ist bis dahin aus): Auswahl und Übernahme der Folgen über fernsehserien.de
FS_EPISODE_MIN=5                 # ruhende Folgen je Sendung, darunter lohnt der Abruf nicht
FS_EPISODE_SHOWS_PER_DAY=40      # Sendungen je Tag (je 1–3 Seiten → höchstens ~120 Seiten, unter dem Stundenlimit des Moduls)
FS_EPISODE_INFO_GENRES=frozenset({'Nachrichten','Magazin','Talk','Politik'})
FS_EPISODE_SOURCE='fernsehserien.de: Folgentitel und Erstausstrahlung eindeutig'
FS_EPISODE_REPEAT_SOURCE='fernsehserien.de: Wiederholung, Folgentitel eindeutig, Staffelzählung durch bestätigte Folgen belegt'
FS_EPISODE_PREVIEW_SOURCE='fernsehserien.de: Vorpremiere vor der Erstausstrahlung, Folgentitel eindeutig, Staffelzählung durch bestätigte Folgen belegt'

# 0.6.298 (Mac-Probe 06295 FS2 an Björns Stand: kaum „Folgen passen nicht“, fast alles IMDb Offline „ohne Treffer“; die Auswahl über
# „ohne Treffer“ traf vor allem Magazine und Dokus ohne Ertrag, Simon/Die WG brachten 226 von 229): Sendungen, die nur über „ohne
# Treffer“ hineinkommen, müssen wie eine episodische Serie aussehen – kein Doku-/Info-Genre, Angebote im Mittel ≥ 5 min, mehr als
# 30 % der Angebotstitel mit Folgennummer.
FS_EPISODE_STRICT_GENRES=frozenset({'Nachrichten','Magazin','Talk','Talkshow','Politik','Dokumentation','Dokumentarfilm','Doku',
                                    'Dokudrama','Reportage','Reportagen'})
FS_EPISODE_MIN_SECONDS=300
FS_SENDER_NUMBER=re.compile(r'\(\s*S\s*(\d{1,4})\s*/\s*E\s*(\d{1,4})\s*\)',re.I)
FS_SENDER_NUMBER_REASON='Sendernummer weicht von fernsehserien.de ab'
FS_EPISODE_NUMBER_SHARE=0.3
FS_EPISODE_NUMBER=re.compile(r'\(\s*\d{1,5}\s*\)|\(\s*\d{1,3}\s*/\s*\d{1,3}\s*\)|\b(?:Folge|Episode|Teil)\s+\d+|\b[Ss]\d{1,2}\s*/?\s*[Ee]\d{1,3}\b|^\s*\d{1,3}\.\s')

def fs_episodic_show(c,show):
    """Mittlere Dauer und Nummernanteil der aktiven Angebote einer Sendung (bis 200) – True für eine episodische Serie."""
    import statistics
    durations=[];numbered=total=0
    for (payload,) in c.execute("""SELECT o.payload FROM works w JOIN offers o ON o.work_id=w.id WHERE w.show_key=? AND w.kind='series'
            AND o.active=1 LIMIT 200""",(show,)):
        try:p=json.loads(payload or '{}')
        except ValueError:continue
        total+=1
        numbered+=int(bool(FS_EPISODE_NUMBER.search(str(p.get('title') or ''))))
        if isinstance(p.get('duration'),(int,float)) and not isinstance(p.get('duration'),bool) and p['duration']>0:durations.append(p['duration'])
    if not total or not durations or statistics.median(durations)<FS_EPISODE_MIN_SECONDS:return False
    return numbered/total>FS_EPISODE_NUMBER_SHARE

def fs_episode_candidates(c,limit,found_days=90,missing_days=30,now=None):
    """Sendungen mit ≥ FS_EPISODE_MIN Folgen im Zustand „Folgen passen nicht“ (die Datenbank führt Folgen, die Zuordnung
    scheitert), Datenbankkennung, kein Sammelthema, nicht nur auf Informationssendern, kein reines Info-Format (Genres nur
    Nachrichten/Magazin/Talk/Politik); größte zuerst, ohne die in der Frist geprüften (catalog_state fs_episode_checked).
    0.6.298: danach Sendungen mit ≥ FS_EPISODE_MIN Folgen „ohne Treffer“, nur wenn sie episodisch aussehen (fs_episodic_show,
    kein Genre aus FS_EPISODE_STRICT_GENRES). [{show_key,title,channels,years}]. Nur lesen."""
    import broadcaster
    now=time.time() if now is None else now
    checked=get_state(c,'fs_episode_checked',{}) or {}
    marks=','.join('?'*len(DATABASE_SERIES_PROVIDERS))
    rows=c.execute("""SELECT w.show_key,MAX(w.title),SUM(q.last_outcome='episodes_mismatch') mism,COUNT(*) n,MAX(w.topic)
        FROM episode_queue q JOIN works w ON w.id=q.work_id
        WHERE q.last_outcome IN ('episodes_mismatch','unresolved') AND w.kind='series' AND w.state='identified' AND COALESCE(w.show_key,'')!=''
          AND json_valid(w.meta) AND json_extract(w.meta,'$.provider') IN (%s)
        GROUP BY w.show_key HAVING COUNT(*)>=? ORDER BY (mism>=?) DESC,mism DESC,n DESC,w.show_key LIMIT 4000"""%marks,
        (*DATABASE_SERIES_PROVIDERS,FS_EPISODE_MIN,FS_EPISODE_MIN)).fetchall()
    out=[]
    for show,title,mism,n,topic in rows:
        seen=checked.get(show)
        if seen and now-float(seen[0])<(found_days if seen[1]=='ok' else missing_days)*86400:continue
        if topic and (broadcaster.CONTAINER.search(str(topic)) or FEW_CONTAINER.search(str(topic))):continue
        if few_info_only(c,show):continue
        genres={g for (g,) in c.execute("""SELECT DISTINCT g.genre FROM works w JOIN work_genres g ON g.work_id=w.id
                WHERE w.show_key=? AND w.kind='series'""",(show,))}
        if genres and genres<=FS_EPISODE_INFO_GENRES:continue
        if int(mism or 0)<FS_EPISODE_MIN and (genres&FS_EPISODE_STRICT_GENRES or not fs_episodic_show(c,show)):continue
        out.append(fs_show_facts(c,show,title))
        if len(out)>=limit:break
    return out

def fs_episode_apply(c,cand,path,episodes,why,now=None,archive=None,confirmed=None):
    """Folgen einer Sendung über den Episodenführer bestätigen. Nur Werke dieser Sendung im Zustand „Folgen passen nicht“
    oder „ohne Treffer“; eigene und schon bestätigte bleiben. Keine Bestätigung, wenn unter derselben Kennung schon ein anderes
    Werk mit dieser Staffel/Folge und anderem Titel steht oder das IMDb-Archiv dort einen anderen Folgentitel führt.
    Returns {'confirmed','checked',Grund: Zahl}."""
    import datetime
    import fernsehserien as fs
    import metadata
    now=time.time() if now is None else now
    checked=get_state(c,'fs_episode_checked',{}) or {}
    checked[cand['show_key']]=[now,'ok' if episodes else str(why or 'keine Folgen')[:60]]
    if len(checked)>20000:checked=dict(sorted(checked.items(),key=lambda kv:-float(kv[1][0]))[:20000])
    set_state(c,'fs_episode_checked',checked)
    counts={'confirmed':0,'checked':0}
    if not episodes:return counts
    rows=c.execute("""SELECT w.id,w.meta,(SELECT o.payload FROM offers o WHERE o.work_id=w.id AND o.active=1 ORDER BY o.rank DESC LIMIT 1)
        FROM episode_queue q JOIN works w ON w.id=q.work_id WHERE w.show_key=? AND w.kind='series' AND w.state='identified'
          AND q.last_outcome IN ('episodes_mismatch','unresolved')""",(cand['show_key'],)).fetchall()
    aligned=fs_episode_aligned(c,cand,episodes)
    for wid,meta,payload in rows:
        try:m=json.loads(meta or '{}');p=json.loads(payload or '{}')
        except ValueError:continue
        if m.get('episode_verified') or m.get('provider') not in DATABASE_SERIES_PROVIDERS or not m.get('reference_id'):continue
        counts['checked']+=1
        try:day=datetime.date.fromtimestamp(int(p.get('timestamp') or 0)) if int(p.get('timestamp') or 0)>0 else None
        except (TypeError,ValueError,OverflowError,OSError):day=None
        e,reason=fs.confirm_episode(episodes,p.get('title'),cand['title'],day,
                                    aligned=aligned.get((m.get('provider'),str(m.get('reference_id'))),()))
        if e is not None:
            reason=_fs_episode_conflict(c,wid,m,e,archive,own=metadata.episode_title(str(p.get('title') or ''),str(cand['title'] or '')),episodes=episodes) or reason
            if reason not in fs.CONFIRM_REASONS:e=None
        if e is not None and _offers_disagree(c,wid,episodes,cand['title'],e):
            e,reason=None,MIXED_OFFERS_REASON
        # 0.6.302 (BEFUND-06298 H1: Siebenstein, TMDB-Werk – fs S32E7, Sender „(S17/E08)“): gilt für jede Datenbankkennung, nicht nur IMDb
        if e is not None:
            # 0.6.298 (Mac-Probe 06295: Momente der Geschichte – fernsehserien.de S3E3, Sender „(S09/E01)“, Werk unter IMDb-Kennung):
            # widerspricht die Sendernummer der Zählung des Führers, ist offen, welche Zählung IMDb hat – die IMDb-Nummer könnte
            # später mit einer anderen Folge zusammenstoßen; offen lassen
            sn=FS_SENDER_NUMBER.search(str(p.get('title') or ''))
            # 0.6.303 (BEFUND-06302 H1: BesserEsser „(S2024/E22)“ = Jahres-Staffel, nur andere Zählweise): Staffel ≥ 1900 zählt nicht
            if sn and int(sn.group(1))<1900 and (int(sn.group(1)),int(sn.group(2)))!=(int(e['season']),int(e['episode'])):
                e,reason=None,FS_SENDER_NUMBER_REASON
        counts[reason]=counts.get(reason,0)+1
        if e is None:continue
        # 0.6.281 (Testlauf, Björn 7.12.): vorheriger Stand bleibt am Werk, damit der Testlauf zurückgenommen werden kann
        before={k:m.get(k) for k in FS_EPISODE_BEFORE_FIELDS if k in m}
        verified=dict(m,season=int(e['season']),episode=int(e['episode']),episode_verified=True,state='auto_matched',fs_before=before,
                      episode_title=metadata.episode_title(str(p.get('title') or ''),str(cand['title'] or '')) or e['title'],
                      episode_match='fernsehserien',fs_path=path,fs_episode={k:e.get(k) for k in ('season','episode','title','date')},
                      reason={fs.FIRST_REASON:FS_EPISODE_SOURCE,fs.PREVIEW_REASON:FS_EPISODE_PREVIEW_SOURCE}.get(reason,FS_EPISODE_REPEAT_SOURCE))
        dest=save_metadata(c,wid,verified,'matched') or wid;counts['confirmed']+=1
        if confirmed is not None:confirmed.append((wid,dest))   # 0.6.388: für den Verbund (catalog_service.mesh_publish_confirmed)
    return counts

# 0.6.281 (Björn 7.12. „ja ich stimme zu“): Testlauf der Folgenbestätigung über fernsehserien.de ist an (Einstellung
# „fs_episodes“, abschaltbar), mit Messung des Zugewinns und vollständiger Rücknahme.
FS_EPISODE_BEFORE_FIELDS=('season','episode','episode_verified','episode_title','state','reason','episode_match')
FS_EPISODE_TRIAL_DAYS=30

def fs_episode_trial_add(c,counts,now=None):
    """Zählt einen Lauf in den Testlauf-Stand (catalog_state „fs_episode_trial“). Returns den Stand."""
    now=time.time() if now is None else now
    import fernsehserien as fs
    trial=get_state(c,'fs_episode_trial',None) or {}
    if not trial.get('since'):
        rest=episode_rest_counts(c)
        # Stand vor dem ersten Lauf: die in diesem Lauf bestätigten Folgen ruhten vorher als „Folgen passen nicht“
        trial={'since':now,'mismatch_start':rest.get('episodes_mismatch',0)+int(counts.get('confirmed',0)),'shows':0,'checked':0,'confirmed':0,
               'first':0,'repeat':0,'reasons':{},'days':{}}
    for k in ('shows','checked','confirmed'):trial[k]=int(trial.get(k,0))+int(counts.get(k,0))
    trial['first']=int(trial.get('first',0))+int(counts.get(fs.FIRST_REASON,0))
    trial['repeat']=int(trial.get('repeat',0))+int(counts.get(fs.REPEAT_REASON,0))
    trial['preview']=int(trial.get('preview',0))+int(counts.get(fs.PREVIEW_REASON,0))
    reasons=dict(trial.get('reasons') or {})
    for k,v in counts.items():
        if k in ('shows','checked','confirmed') or k in fs.CONFIRM_REASONS:continue
        reasons[str(k)[:60]]=int(reasons.get(str(k)[:60],0))+int(v)
    trial['reasons']=reasons
    day=time.strftime('%Y-%m-%d',time.localtime(now))
    days=dict(trial.get('days') or {})
    d=days.get(day) or {'shows':0,'confirmed':0}
    days[day]={'shows':int(d['shows'])+int(counts.get('shows',0)),'confirmed':int(d['confirmed'])+int(counts.get('confirmed',0))}
    trial['days']=dict(sorted(days.items())[-FS_EPISODE_TRIAL_DAYS:])
    trial['updated']=now
    set_state(c,'fs_episode_trial',trial)
    return trial

def fs_episode_trial(c):
    """Stand des Testlaufs für Anzeige und Diagnose (nur Zahlen, keine Titel) oder None."""
    trial=get_state(c,'fs_episode_trial',None)
    if not trial or not trial.get('since'):return None
    out={k:trial.get(k) for k in ('since','updated','mismatch_start','shows','checked','confirmed','first','repeat','preview','reasons','days','undone')}
    out['works_now']=c.execute("""SELECT COUNT(*) FROM works WHERE kind='series' AND json_valid(meta)
        AND json_extract(meta,'$.episode_match')='fernsehserien'""").fetchone()[0]
    out['mismatch_now']=episode_rest_counts(c).get('episodes_mismatch',0)
    return out

def fs_episode_undo(c,now=None):
    """Nimmt alle über fernsehserien.de bestätigten Folgen zurück: vorheriger Stand (fs_before), Folgensuche ruht wieder als
    „Folgen passen nicht“. Der Prüfstand je Sendung bleibt (kein erneuter Abruf). Returns Anzahl."""
    undone=episode_source_undo(c,('fernsehserien',),'fs_before',('fs_path','fs_episode'),now)
    now=time.time() if now is None else now
    trial=get_state(c,'fs_episode_trial',None) or {}
    if trial.get('since'):
        trial['undone']=int(trial.get('undone') or 0)+undone;trial['undone_at']=now
        set_state(c,'fs_episode_trial',trial)
    return undone

def mesh_genres_undo(c):
    """0.6.388: vom Verbund übernommene Genres (genre_via='verbund') wieder entfernen – das Werk ist danach wie vorher ohne Genre
    und wird beim nächsten eigenen Nachtrag neu beurteilt. Returns Anzahl."""
    rows=c.execute("SELECT id FROM works WHERE json_valid(meta) AND json_extract(meta,'$.genre_via')='verbund'").fetchall()
    for (wid,) in rows:
        c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,))
        c.execute("UPDATE works SET meta=json_remove(meta,'$.genres','$.genre_source','$.genre_via') WHERE id=?",(wid,))
    return len(rows)

# 0.6.388 (Verbund Stufe 2): Folgen, die das Leitgerät über fernsehserien.de oder TVDB/TMDB-Folgenlisten bestätigt hat, übernimmt
# ein anderes System mit denselben Schutzprüfungen wie lokal (_fs_episode_conflict) und demselben Vorher-Stand, damit die
# Rücknahme-Knöpfe auch dort wirken.
MESH_EPISODE_SOURCES={'fernsehserien':('fs_before',('fs_path','fs_episode'))}
def _mesh_episode_sources():
    out=dict(MESH_EPISODE_SOURCES)
    for match in DB_EPISODE_SOURCE:out[match]=('db_before',('episode_list_ref','db_episode'))
    return out

def mesh_episode_adopt(c,row,shared,archive=None):
    """Bestätigte Folge ``shared`` (aus dem Verbund) auf das Serienwerk ``row`` übernehmen. Returns (True, dest) oder (False, Grund).
    Nur für Quellen mit Rücknahme (fernsehserien.de, TVDB/TMDB-Folgenliste); andere Folgen wie bisher."""
    sources=_mesh_episode_sources()
    match=shared.get('episode_match')
    if match not in sources:return False,'andere Quelle'
    before_key,extra=sources[match]
    try:m=json.loads(row['meta'] or '{}')
    except ValueError:return False,'Werk unlesbar'
    if m.get(before_key):return False,'schon bestätigt'
    # 0.6.389 (BEFUND-06388 H1): geprüft wird mit dem Eintrag, mit dem das Leitgerät geprüft hat (fs_episode bzw. db_episode);
    # ohne ihn (Ereignis von 0.6.388) wie bisher mit dem Folgentitel – kein freies Abschneiden von Nummern („1. Mai“)
    listed=shared.get('fs_episode') if match=='fernsehserien' else shared.get('db_episode')
    e={'season':shared.get('season'),'episode':shared.get('episode'),'title':shared.get('episode_title') or '',
       **{k:v for k,v in (listed if isinstance(listed,dict) else {}).items() if k in ('title','date') and v}}
    try:e['season']=int(e['season']);e['episode']=int(e['episode'])
    except (TypeError,ValueError):return False,'Nummer fehlt'
    why=_fs_episode_conflict(c,row['id'],m,e,archive,own=m.get('episode_title'))
    if why:return False,why
    before={k:m.get(k) for k in FS_EPISODE_BEFORE_FIELDS if k in m}
    verified=dict(m,season=e['season'],episode=e['episode'],episode_verified=True,state='auto_matched',episode_match=match,
                  episode_title=m.get('episode_title') or shared.get('episode_title'),reason=str(shared.get('reason') or '')[:200] or None,
                  **{before_key:before},**{k:shared[k] for k in extra if shared.get(k) is not None})
    if verified.get('reason') is None:verified.pop('reason',None)
    dest=save_metadata(c,row['id'],verified,'matched') or row['id']
    kept=c.execute('SELECT state FROM works WHERE id=?',(dest,)).fetchone()
    if not kept or kept[0]!='matched':return False,'Zusammenführung abgelehnt'
    return True,dest

def db_episode_overview(c):
    """0.6.284 (BEFUND-06283 H1): Zähler des Laufs plus works_now = Werke, die eine Rücknahme jetzt zurücksetzen würde (die Zähler
    zählen Bestätigungen; zusammengeführte oder erneut bestätigte Werke zählen dort mehrfach). None ohne Lauf."""
    stats=get_state(c,'db_episode_stats',None)
    if not stats:return None
    out=dict(stats)
    out['identity_suspects']=len(get_state(c,'identity_suspects',{}) or {})
    out['works_now']=c.execute("""SELECT COUNT(*) FROM works WHERE kind='series' AND json_valid(meta)
        AND json_extract(meta,'$.episode_match') IN (%s) AND json_type(meta,'$.db_before') IS NOT NULL"""%','.join('?'*len(DB_EPISODE_SOURCE)),
        tuple(DB_EPISODE_SOURCE)).fetchone()[0]
    return out

def db_episode_undo(c,now=None):
    """0.6.283 (BEFUND-06282): alle über TVDB/TMDB-Folgenlisten (db_episodes) bestätigten Folgen zurücknehmen (db_before)."""
    undone=episode_source_undo(c,tuple(DB_EPISODE_SOURCE),'db_before',('episode_list_ref','db_episode'),now)
    stats=get_state(c,'db_episode_stats',None)
    if stats:
        stats['undone']=int(stats.get('undone') or 0)+undone;set_state(c,'db_episode_stats',stats)
    return undone

def episode_source_undo(c,matches,before_key,extra=(),now=None):
    """Folgen mit episode_match in ``matches`` auf den gespeicherten Stand ``before_key`` zurücksetzen; die Folgensuche ruht
    danach als „Folgen passen nicht“. Returns Anzahl."""
    now=time.time() if now is None else now
    rows=c.execute("""SELECT id,meta FROM works WHERE kind='series' AND json_valid(meta)
        AND json_extract(meta,'$.episode_match') IN (%s) AND json_type(meta,'$.%s') IS NOT NULL"""%(','.join('?'*len(matches)),before_key),
        tuple(matches)).fetchall()
    undone=0
    for wid,meta in rows:
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        before=m.get(before_key) if isinstance(m.get(before_key),dict) else {}
        restored={k:v for k,v in m.items() if k not in (before_key,*extra,*FS_EPISODE_BEFORE_FIELDS)}
        restored.update({k:v for k,v in before.items() if k in FS_EPISODE_BEFORE_FIELDS})
        restored['episode_verified']=bool(before.get('episode_verified',False))
        # save_metadata stuft ein bestätigtes Werk nie herab – hier ist genau das gewollt (nur dieses Werk selbst)
        c.execute("UPDATE works SET state='identified' WHERE id=?",(wid,))
        dest=save_metadata(c,wid,restored,'identified') or wid
        c.execute("UPDATE episode_queue SET last_outcome='episodes_mismatch',attempts=MAX(attempts,?),next_try=?,updated=? WHERE work_id=?",
                  (EPISODE_REST_ATTEMPTS,now+EPISODE_MISMATCH_REST,now,dest))
        undone+=1
    return undone

# 0.6.282 (Björn 7.12. „ja ich stimme zu“ zu den Folgenquellen; Probe 06281: TVDB/TMDB über die Kennung 98/597, IMDb→TMDB find
# 20/199, Laufzeit-Widerspruch 0): Die Folgensuche fragte TVDB/TMDB nur bei der ersten Erkennung. Jetzt holt ein gedrosselter
# Lauf je Sendung einmal die Folgenliste über die Kennung und bestätigt ruhende Folgen nur bei eindeutigem eigenem Folgentitel
# (fs.title_hit), bekannter Staffel/Nummer, passender Laufzeit und ohne andere Folge unter derselben Nummer.
DB_EPISODE_OUTCOMES={'TVDB':('unresolved','episodes_mismatch','no_imdb_episodes'),
                     'TMDB':('unresolved','episodes_mismatch','no_imdb_episodes'),
                     'IMDb Offline':('sendung_only','no_imdb_episodes','unresolved')}   # 'unresolved' seit 0.6.293 (Probe 06293)
DB_EPISODE_MIN=3            # ruhende Folgen je Sendung
DB_EPISODE_SHOWS_PER_DAY=200
DB_EPISODE_RECHECK_DAYS=30
DB_EPISODE_MATCH={'TVDB':'tvdb','TMDB':'tmdb','IMDb Offline':'tmdb_find'}
DB_EPISODE_SOURCE={'tvdb':'TVDB-Folgenliste der Kennung: Folgentitel eindeutig, Laufzeit passt',
                   'tmdb':'TMDB-Folgenliste der Kennung: Folgentitel eindeutig, Laufzeit passt',
                   'tmdb_find':'TMDB-Folgenliste (über die IMDb-Kennung gefunden): Folgentitel eindeutig, Laufzeit passt'}

def db_episode_candidates(c,limit,providers,now=None):
    """Sendungen (Kennung) mit ≥ DB_EPISODE_MIN ruhenden Folgen, deren Anbieter einen Schlüssel hat; größte zuerst, ohne die in
    DB_EPISODE_RECHECK_DAYS geprüften (catalog_state db_episode_checked). [{show_key,title,provider,ref,n}]. Nur lesen."""
    now=time.time() if now is None else now
    checked=get_state(c,'db_episode_checked',{}) or {}
    out=[]
    for provider in [p for p in DB_EPISODE_OUTCOMES if p in providers]:
        outcomes=DB_EPISODE_OUTCOMES[provider]
        rows=c.execute("""SELECT w.show_key,MAX(w.title),CAST(json_extract(w.meta,'$.reference_id') AS TEXT) r,COUNT(*) n
            FROM episode_queue q JOIN works w ON w.id=q.work_id
            WHERE q.last_outcome IN (%s) AND w.kind='series' AND w.state='identified' AND COALESCE(w.show_key,'')!=''
              AND json_valid(w.meta) AND json_extract(w.meta,'$.provider')=?
            GROUP BY w.show_key,r HAVING COUNT(*)>=? AND COALESCE(r,'')!='' ORDER BY n DESC LIMIT 2000"""%','.join('?'*len(outcomes)),
            (*outcomes,provider,DB_EPISODE_MIN)).fetchall()
        for show,title,ref,n in rows:
            seen=checked.get(provider+':'+ref)
            if seen and now-float(seen[0])<DB_EPISODE_RECHECK_DAYS*86400:continue
            out.append({'show_key':show,'title':title,'provider':provider,'ref':ref,'n':n})
    out.sort(key=lambda x:-x['n'])
    return out[:limit]

def db_episode_apply(c,cand,episodes,complete,list_ref='',now=None,archive=None,confirmed=None):
    """Ruhende Folgen einer Sendung über die Folgenliste ihrer Kennung bestätigen. Returns {'confirmed','checked',Grund: Zahl}."""
    import metadata
    import fernsehserien as fs
    now=time.time() if now is None else now
    key=cand['provider']+':'+cand['ref']
    checked=get_state(c,'db_episode_checked',{}) or {}
    checked[key]=[now,'ok' if episodes and complete else ('unvollständig' if episodes else 'keine Folgenliste'),str(list_ref)[:16]]
    if len(checked)>20000:checked=dict(sorted(checked.items(),key=lambda kv:-float(kv[1][0]))[:20000])
    set_state(c,'db_episode_checked',checked)
    counts={'confirmed':0,'checked':0}
    if not episodes or not complete:
        counts['Folgenliste fehlt oder unvollständig']=1
        return counts
    outcomes=DB_EPISODE_OUTCOMES[cand['provider']]
    rows=c.execute("""SELECT w.id,w.meta,(SELECT o.payload FROM offers o WHERE o.work_id=w.id AND o.active=1 ORDER BY o.rank DESC LIMIT 1)
        FROM episode_queue q JOIN works w ON w.id=q.work_id WHERE w.show_key=? AND w.kind='series' AND w.state='identified'
          AND json_extract(w.meta,'$.provider')=? AND CAST(json_extract(w.meta,'$.reference_id') AS TEXT)=?
          AND q.last_outcome IN (%s)"""%','.join('?'*len(outcomes)),(cand['show_key'],cand['provider'],cand['ref'],*outcomes)).fetchall()
    match=DB_EPISODE_MATCH[cand['provider']]
    def settle(wid,m,p,e,why):
        if e is not None and (e.get('season') is None or not e.get('episode')):e,why=None,'ohne Staffel/Folgennummer'
        if e is not None:
            runtime,duration=e.get('runtime'),p.get('duration')
            if isinstance(runtime,(int,float)) and runtime>0 and isinstance(duration,(int,float)) and duration>0 \
               and abs(runtime*60-duration)>max(300,runtime*6):
                e,why=None,'Laufzeit passt nicht'
        if e is not None:
            why=_fs_episode_conflict(c,wid,m,e,archive,own=metadata.episode_title(str(p.get('title') or ''),str(cand['title'] or '')),episodes=episodes) or ''
            if why:e=None
        if e is not None and _offers_disagree(c,wid,episodes,cand['title'],e):
            e,why=None,MIXED_OFFERS_REASON
        if e is None:
            counts[why or 'ohne Treffer']=counts.get(why or 'ohne Treffer',0)+1;return
        before={k:m.get(k) for k in FS_EPISODE_BEFORE_FIELDS if k in m}
        verified=dict(m,season=int(e['season']),episode=int(e['episode']),episode_verified=True,state='auto_matched',db_before=before,
                      episode_title=metadata.episode_title(str(p.get('title') or ''),str(cand['title'] or '')) or e['title'],
                      episode_match=match,episode_list_ref=str(list_ref or cand['ref']),reason=DB_EPISODE_SOURCE[match],
                      # 0.6.389 (BEFUND-06388 H1): Eintrag der Folgenliste, mit dem geprüft wurde – ein anderes System prüft im Verbund
                      # mit genau diesem Titel (der Folgentitel des Angebots trägt oft ein Nummernpräfix: „12. Das Johannisfest“)
                      db_episode={'season':int(e['season']),'episode':int(e['episode']),'title':str(e.get('title') or '')[:200]})
        dest=save_metadata(c,wid,verified,'matched') or wid;counts['confirmed']+=1
        if confirmed is not None:confirmed.append((wid,dest))   # 0.6.388: für den Verbund (catalog_service.mesh_publish_confirmed)
    # 0.6.292 (BEFUND-06291 H1): reine Nummern erst NACH dem Titelgang prüfen – die Gegenprobe stützt sich auf die Werke, die eben
    # über „Folge N“ bestätigt wurden; sonst greift die Regel beim ersten Lauf nie und die Reihe ruht danach 30 Tage.
    bare_rows=[]
    for wid,meta,payload in rows:
        if not payload:continue
        try:m=json.loads(meta or '{}');p=json.loads(payload or '{}')
        except ValueError:continue
        if m.get('episode_verified'):continue
        counts['checked']+=1
        e,why=fs.title_hit(episodes,p.get('title'),cand['title'])
        if e is None and why=='kein eigener Folgentitel':
            bare=fs.BARE_NUMBER.match(str(metadata.episode_title(str(p.get('title') or ''),str(cand['title'] or '')) or ''))
            if bare:
                bare_rows.append((wid,m,p,int(bare.group(1))));continue
        settle(wid,m,p,e,why)
    if bare_rows:
        position_ok=_bare_number_is_position(c,cand,episodes)
        for wid,m,p,number in bare_rows:
            e=fs.position_entry(episodes,number) if position_ok else None
            settle(wid,m,p,e,'' if e is not None else 'kein eigener Folgentitel')
    stats=get_state(c,'db_episode_stats',None) or {'since':now,'shows':0,'checked':0,'confirmed':0,'by_provider':{}}
    stats['shows']+=1;stats['checked']+=counts['checked'];stats['confirmed']+=counts['confirmed']
    bp=stats['by_provider'].setdefault(match,[0,0]);bp[0]+=counts['checked'];bp[1]+=counts['confirmed']
    stats['updated']=now
    set_state(c,'db_episode_stats',stats)
    _note_identity_suspect(c,cand,episodes,counts,now)
    return counts

IDENTITY_SUSPECT_MIN=50
IDENTITY_SUSPECT_FACTOR=3

def _note_identity_suspect(c,cand,episodes,counts,now):
    """0.6.321 (Mac-Handprüfung: 4.256 Ausgaben „nano“ an einer Telenovela mit 40 Folgen, keine einzige bestätigt): nur
    MERKEN, nichts ändern. Verdächtig ist eine Kennung, deren vollständige Folgenliste viel kürzer ist als die Zahl der Werke
    (mindestens IDENTITY_SUSPECT_MIN Werke, mehr als das IDENTITY_SUSPECT_FACTOR-Fache der Folgen) und an der keine einzige
    Folge bestätigt ist. catalog_state identity_suspects {Anbieter:Kennung: [Zeit, Titel, Werke, Folgen der Liste]} – Grundlage
    für eine Vorschau; zurückgenommen wird nur nach Björns Ja."""
    key=cand['provider']+':'+cand['ref']
    suspects=get_state(c,'identity_suspects',{}) or {}
    total,verified=c.execute("""SELECT COUNT(*),COALESCE(SUM(json_extract(w.meta,'$.episode_verified') IS 1),0) FROM works w
        WHERE w.show_key=? AND w.kind='series' AND json_extract(w.meta,'$.provider')=?
          AND CAST(json_extract(w.meta,'$.reference_id') AS TEXT)=?""",(cand['show_key'],cand['provider'],cand['ref'])).fetchone()
    suspect=total>=IDENTITY_SUSPECT_MIN and total>IDENTITY_SUSPECT_FACTOR*len(episodes) and not verified and not counts.get('confirmed')
    if suspect:
        new=key not in suspects
        suspects[key]=[now,str(cand.get('title') or '')[:80],int(total),len(episodes)]
        if len(suspects)>500:suspects=dict(sorted(suspects.items(),key=lambda kv:-float(kv[1][0]))[:500])
        set_state(c,'identity_suspects',suspects)
        if new:
            import diagnostics
            # 0.6.349 (Air-Diagnose 0.6.337, D2): Sendungsname mitschreiben (kein Dateiname)
            diagnostics.event('identity_suspect',provider=cand['provider'],ref=str(cand['ref'])[:16],works=int(total),episodes=len(episodes),title=str(cand.get('title') or '')[:80])
    elif key in suspects:
        suspects.pop(key);set_state(c,'identity_suspects',suspects)

def fs_episode_aligned(c,cand,episodes):
    """{(Anbieter, Kennung): Staffeln}, deren Zählung im Episodenführer mit mindestens fs.ALIGN_MIN schon auf ANDEREM Weg
    bestätigten Folgen derselben Sendung und Kennung übereinstimmt, ohne Widerspruch. Folgen, die nur über fernsehserien.de
    bestätigt wurden, zählen nicht mit (kein Selbstbeleg)."""
    import fernsehserien as fs
    confirmed={}
    for meta,title in c.execute("""SELECT w.meta,(SELECT json_extract(o.payload,'$.title') FROM offers o WHERE o.work_id=w.id
            ORDER BY o.active DESC,o.rank DESC LIMIT 1) FROM works w WHERE w.show_key=? AND w.kind='series'""",(cand['show_key'],)):
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        if not m.get('episode_verified') or m.get('episode_match')=='fernsehserien' or not m.get('reference_id'):continue
        if m.get('provider') not in DATABASE_SERIES_PROVIDERS or m.get('season') is None or not m.get('episode'):continue
        try:item=(title,int(m['season']),int(m['episode']))
        except (TypeError,ValueError):continue
        confirmed.setdefault((m.get('provider'),str(m.get('reference_id'))),[]).append(item)
    return {k:fs.aligned_seasons(fs.season_alignment(episodes,v,cand['title'])) for k,v in confirmed.items()}

MIXED_OFFERS_REASON='Angebote im Werk mit verschiedenen Folgentiteln'

BARE_POSITION_MIN=3

def _bare_number_is_position(c,cand,episodes):
    """0.6.291 (Probe 06291): eine reine Nummer im Angebotstitel gilt als fortlaufende Position in der Liste nur für eine Reihe, bei der
    schon mindestens BARE_POSITION_MIN bestätigte Werke mit reiner Nummer genau an dieser Position stehen und keines abweicht."""
    import metadata
    import fernsehserien as fs
    agree=0
    for meta,payload in c.execute("""SELECT w.meta,(SELECT o.payload FROM offers o WHERE o.work_id=w.id AND o.active=1 ORDER BY o.rank DESC LIMIT 1)
            FROM works w WHERE w.kind='series' AND json_extract(w.meta,'$.provider')=? AND CAST(json_extract(w.meta,'$.reference_id') AS TEXT)=?
              AND COALESCE(json_extract(w.meta,'$.episode_verified'),0)!=0""",(cand['provider'],cand['ref'])):
        try:m=json.loads(meta or '{}');p=json.loads(payload or '{}')
        except ValueError:continue
        bare=fs.BARE_NUMBER.match(str(metadata.episode_title(str(p.get('title') or ''),str(cand['title'] or '')) or ''))
        if not bare:continue
        e=fs.position_entry(episodes,int(bare.group(1)))
        if e is None or (e.get('season'),e.get('episode'))!=(m.get('season'),m.get('episode')):return False
        agree+=1
    return agree>=BARE_POSITION_MIN

def _offers_disagree(c,wid,episodes,show_title,e):
    """0.6.289 (BEFUND-06288 H1: ZDF.reportage – ein Werk mit vier Reportagen wurde über das beste Angebot als S17E12 bestätigt und
    nahm die drei anderen mit): bestätigt wird nur, wenn kein weiteres aktives Angebot des Werks einen anderen Folgentitel trägt.
    Ein Angebot ohne eigenen Folgentitel zählt nicht dagegen. Nichts wird abgetrennt; das Werk bleibt offen."""
    import fernsehserien as fs
    want=(int(e['season']),int(e['episode']))
    for (payload,) in c.execute('SELECT payload FROM offers WHERE work_id=? AND active=1',(wid,)):
        try:title=json.loads(payload or '{}').get('title')
        except ValueError:continue
        hit,why=fs.title_hit(episodes,title,show_title)
        if hit is None and why=='kein eigener Folgentitel':continue
        if hit is None or hit.get('season') is None or not hit.get('episode') or (int(hit['season']),int(hit['episode']))!=want:
            return True
    return False

IMDB_GENERIC_EPISODE=re.compile(r'(?i)^\s*episode\s*#\s*(\d+)\.(\d+)\s*$')
TRAILING_NOTE=re.compile(r'(?i)\s*\((?!\s*(?:teil|part|folge|episode|kapitel|staffel)\b)([^()\d]*[^\W\d_][^()\d]*)\)\s*$')
IMDB_OTHER_NUMBER_REASON='IMDb führt diese Folge unter anderer Nummer'

def _same_episode_title(held,key,e,own=None):
    """0.6.288 (Probe 06288: 168 von 179 „andere Folge unter dieser Nummer“ waren dieselbe Folge – PUR+/SingAlarm/Y-Kollektiv als
    Fassung „(Gebärdensprache)“/„(Audiodeskription)“, Arthur „32. Das Feuer der Anderen Welt“): der Folgentitel des Werks, das die
    Nummer schon hält, gilt als dieselbe Folge, wenn er oder eine seiner Schreibweisen ohne Fassungszusatz/„N. “-Vorsatz/„ · Reihe“
    genau den Listentitel ergibt; ein Vorsatz muss die Folgennummer sein. Andere Sprache oder anderer Titel bleibt Konflikt."""
    import fernsehserien as fs
    if fs.episode_key(held)==key:return True
    for variant,number in fs.title_variants(str(held or '')):
        if fs.episode_key(variant)!=key:continue
        if number is None or number==int(e.get('episode') or -1):return True
    # 0.6.293 (Probe 06293 Abschnitt 4): (a) IMDb-Platzhalter „Episode #S.E“ genau dieser Nummer, (b) Zusatz in Klammern ohne Ziffern
    # („Abgeschnitten (Coupés du monde)“), (c) Halter und neues Angebot tragen denselben Titel bis auf Fassungszusätze
    # („65. Lawinenhunde“ / „65. Lawinenhunde (Hörfassung“ – die 65 ist eine Laufnummer, nicht die Folgennummer).
    generic=IMDB_GENERIC_EPISODE.match(str(held or ''))
    if generic:return (int(generic.group(1)),int(generic.group(2)))==(int(e.get('season') or -1),int(e.get('episode') or -1))
    note=TRAILING_NOTE.search(str(held or ''))
    if note and fs.episode_key(str(held)[:note.start()])==key:return True
    if own and held:
        def bare(t):
            t=str(t).strip()
            while True:
                u=fs.VERSION_SUFFIX.sub('',t).strip()
                if u==t or not u:return fs.episode_key(t)
                t=u
        if bare(held) and bare(held)==bare(own):return True
    return False

def _holder_offers_differ(c,holder,om,key,e,own,episodes):
    """0.6.294 (BEFUND-06293 H1: 11 falsch zusammengeführte Werke, Schwarzwaldklinik „Die Heimkehr“ + „Udos Konflikt“): ein Halter, der
    über die Sendernummer „(SxxEyy)“ bei IMDb bestätigt wurde, trägt IMDbs Titel dieser Nummer als episode_title, obwohl sein Angebot
    eine andere Folge ist. Deshalb zählen auch die eigenen Folgentitel seiner aktiven Angebote: jeder muss dieselbe Folge ergeben
    (Schreibweise wie _same_episode_title oder Treffer derselben Staffel/Folge in der Liste); Angebote ohne eigenen Titel zählen nicht."""
    import metadata
    import fernsehserien as fs
    show=str(om.get('title') or '')
    want=(int(e['season']),int(e['episode']))
    for (payload,) in c.execute('SELECT payload FROM offers WHERE work_id=? AND active=1',(holder,)):
        try:title=str(json.loads(payload or '{}').get('title') or '')
        except ValueError:continue
        mine=metadata.episode_title(title,show)
        if not mine or fs.BARE_NUMBER.match(mine) or fs.NUMBER_TITLE.match(mine):continue
        if _same_episode_title(mine,key,e,own):continue
        if episodes:
            hit,why=fs.title_hit(episodes,title,show)
            if hit is not None and hit.get('season') is not None and hit.get('episode') and (int(hit['season']),int(hit['episode']))==want:continue
        return True
    return False

LEADING_ARTICLE=re.compile(r'(?i)^(?:der|die|das|ein|eine|the|a|an|le|la|les|il|lo)\s+')
EPISODE_HOLDER_REASON='andere Folge unter dieser Nummer'

# 0.6.303 (BEFUND-06302: Trennungs-Vorschau zerlegte ~45 von 116 „trennbar“ – BLOCKBUSTAZ „Sperma (12/12) - Staffel 2“/„Sperma - Staffel 2
# (S02/E12)“, Sheep „(5/5): Schafe“/„Schafe“, Canasta (19)/(20), Hungry „Stagione 1 (2/6) - Trigger (Originalversion …“, Sendungsname
# als Titel, „Lydia … & Jakob …“ vertauscht, „1. Folge“): dieselbe Titelgleichheit gilt für die Sperre in save_metadata und die Vorschau.
_NUMBER_NOISE=re.compile(r'(?i)\(\s*s\s*\d{1,4}\s*/\s*e\s*\d{1,4}\s*\)|\(\s*\d{1,3}\s*/\s*\d{1,3}\s*\)?|^\s*\d{1,3}\s*/\s*\d{1,3}\s*\)|'
                        r'\(\s*\d{1,4}\s*\)|\b(?:staffel|stagione|saison|season|temporada)\s*\d{1,4}\b|\b(?:folge|episode|teil|part)\s*\d{1,4}\b|'
                        r'^\s*\d{1,3}\.\s*(?:folge|episode|teil)\b|^\s*\d{1,4}\s*\)')
_VERSION_WORDS=frozenset(('audiodeskription','ad','hörfassung','hoerfassung','gebärdensprache','originalversion','originalfassung','original',
                          'omu','ov','untertitel','untertiteln','mit','in','klare','einfache','sprache','englisch','english'))
_GENERIC_TITLE=re.compile(r'(?i)^\s*(?:\d{1,3}\.\s*)?(?:folge|episode|teil|part)?\s*\d{0,4}\s*$')
_TITLE_SPLIT=re.compile(r'\s+[–—-]\s+|:\s+|\s+\|\s+|\s+·\s+')

# 0.6.304 (BEFUND-06303 H1): Teilnummern („Teil 2“, „(2/2)“, „(2)“ bis 9) trennen – sind beide Seiten nummeriert und verschieden, sind es
# verschiedene Teile (Mord am See (1/2)/(2/2), Wer wir sind (1)/(2)); größere „(n)“ sind Zähler des Senders (Canasta (19)/(20)).
_PART_NUMBER=re.compile(r'(?i)\b(?:teil|part)\s*(\d{1,3})\b|\(\s*(\d{1,3})\s*/\s*\d{1,3}\s*(?:\)|$)|^\s*(\d{1,3})\s*/\s*\d{1,3}\s*\)|'
                        r'\(\s*([1-9])\s*(?:\)|$)')
_APOSTROPHE=re.compile(r"[’‘'`´ʼ]")

def _part_numbers(title):
    return {int(next(g for g in m.groups() if g)) for m in _PART_NUMBER.finditer(str(title or ''))}

def _title_core(t,show_key,display=False):
    """Eigener Folgentitel ohne Nummern-Schreibweisen, Fassungs-Klammerzusatz und Sendungsnamen-Teile (0.6.303/0.6.304).
    display=True (0.6.309): Schreibweise unverändert lassen („&“, Apostroph) – für die Anzeige eines Folgentitels."""
    import fernsehserien as fs
    if not display:
        # 0.6.304 (BEFUND-06303): „&“ = „und“ (Eisenbahn-Romantik), Apostroph weg („Mach's“ = „Machs“, Fertig lustig)
        t=_APOSTROPHE.sub('',re.sub(r'\s*&\s*',' und ',t))
    t=_NUMBER_NOISE.sub(' ',t)
    if t.count('(')>t.count(')'):t+=')'
    # Klammerzusatz nur aus Fassungswörtern („(Originalversion mit Untertiteln)“, „(Audiodeskription)“) fällt weg
    t=re.sub(r'\(([^()]*)\)',lambda mm:' ' if set(fs.episode_key(mm.group(1)).split())<=_VERSION_WORDS else mm.group(0),t)
    parts=[x.strip(' -–—:|·') for x in _TITLE_SPLIT.split(t)]
    kept=[]
    for x in parts:
        if x.count(')')>x.count('('):x=x.replace(')','',x.count(')')-x.count('('))   # Rest von „5/5): Schafe“
        k=fs.episode_key(x)
        words=k.split()
        if not words or (show_key and k.replace(' ','')==show_key) or set(words)<=_VERSION_WORDS:continue
        kept.append(re.sub(r'\s{2,}',' ',x).strip())
    return ' – '.join(kept)

def episode_display_title(title,show=''):
    """0.6.309 (BEFUND-06307 H2): lesbarer Folgentitel aus dem Mediathek-Titel – ohne Sendungsnamen, Nummern und Fassungszusatz,
    aber mit „1x1“ & Co. (metadata.episode_title kürzt „1x1“ als Nummer). Leer, wenn nichts Eigenes bleibt."""
    import fernsehserien as fs
    show_key=fs.episode_key(show).replace(' ','') if show else ''
    return _title_core(str(title or ''),show_key,display=True)

def _offer_title_keys(title,show=''):
    """0.6.298: Schlüssel eines eigenen Folgentitels aus der Mediathek – mit Schreibweisen ohne Fassungs-/Sprachzusatz in Klammern
    („(swe)“, „(Französisch)“, „(mit Originalton)“), ohne Artikel vorn, ohne Nummer-Vorsatz und „ · Reihe“.
    0.6.303: ohne Nummern-Schreibweisen („(n/m)“, „(n)“, „(Sxx/Eyy)“, „Staffel/Stagione/Saison n“, „Folge n“), ohne Teile gleich dem
    Sendungsnamen, plus Wortmenge ohne Reihenfolge; nur Sendungsname/Fassung/Nummer („Audiodeskription“, „1. Folge“) = kein Titel."""
    import fernsehserien as fs
    text=str(title or '').strip()
    if text.count('(')>text.count(')'):text+=')'   # metadata.episode_title kürzt die schließende Klammer
    if _GENERIC_TITLE.match(text):return set()
    show_key=fs.episode_key(show).replace(' ','') if show else ''
    def own(t):
        return _title_core(t,show_key)
    out=set()
    for t in [text]+[v for v,_ in fs.title_variants(text)]:
        t=own(t)
        while True:
            note=TRAILING_NOTE.search(t)
            if not note or not t[:note.start()].strip():break
            t=t[:note.start()]
        for u in (t,LEADING_ARTICLE.sub('',t.strip())):
            k=fs.episode_key(u)
            if not k or len(k)<fs.MIN_KEY or k.replace(' ','').isdigit() or set(k.split())<=_VERSION_WORDS:continue
            out.add(k)
            out.add('~'+' '.join(sorted(k.split())))   # gleiche Wörter in anderer Reihenfolge
    # 0.6.305 (BEFUND-06304 H1): ohne Leerzeichen – „hab`alles“/„hab' alles“, „Rock’n’Roll“/„Rock n Roll“.
    # 0.6.307 (Mac zu 0.6.305): nur für den ganzen Titel (nicht den Teil vor „·“ oder ohne Klammerzusatz – „Ukrainekrieg · X“ =
    # „Ukraine-Krieg · Y“, „Room-Tour (Baby Edition)“ = „Roomtour (Mücken Edition)“) und nie mit Ziffern („vom 21.1.2024“ = „vom 2.11.2024“)
    k=fs.episode_key(own(text))
    if out and k and not any(ch.isdigit() for ch in k) and len(k.replace(' ',''))>=fs.MIN_KEY:out.add('='+k.replace(' ',''))
    return out

def _offer_titles_same(a,b,show=''):
    pa,pb=_part_numbers(a),_part_numbers(b)
    if pa and pb and pa!=pb:return False   # 0.6.304 (BEFUND-06303 H1): verschiedene Teile
    ka,kb=_offer_title_keys(a,show),_offer_title_keys(b,show)
    if not ka or not kb or ka&kb:return True
    for x in ka:
        for y in kb:
            if x[:1] in '~=' or y[:1] in '~=':continue
            short,long_=(x,y) if len(x)<=len(y) else (y,x)
            # „Willy Brandt“ / „Bundeskanzler Willy Brandt“: ein ganzer Titel als Anfang oder Ende des anderen
            if len(short)>=8 and (long_.startswith(short+' ') or long_.endswith(' '+short)):return True
    return False

def _own_offer_titles(c,wid,show):
    import metadata
    import fernsehserien as fs
    out=[]
    for (payload,) in c.execute('SELECT payload FROM offers WHERE work_id=? AND active=1',(wid,)):
        try:title=str(json.loads(payload or '{}').get('title') or '')
        except ValueError:continue
        mine=metadata.episode_title(title,show)
        if not mine or fs.BARE_NUMBER.match(mine) or fs.NUMBER_TITLE.match(mine) or not _offer_title_keys(mine,show):continue
        out.append(mine)
    return out

def episode_holder_conflict(c,wid,dest,m):
    """0.6.298 (Mac 8.12., Werkel-Ferkel S1E51 über „Werk und Episode abgeglichen“): save_metadata führt eine bestätigte Folge mit dem
    Werk zusammen, das ihre Nummer schon hält – auf JEDEM Weg (Erkennung, Vorlage, Nachprüfung). True, wenn beide Werke aktive Angebote
    mit eigenem Folgentitel tragen und ein Paar davon keine gemeinsame Schreibweise hat. Angebote ohne eigenen Titel zählen nicht."""
    show=str(m.get('title') or '')
    mine=_own_offer_titles(c,wid,show)
    if not mine:return False
    theirs=_own_offer_titles(c,dest,show)
    return any(not _offer_titles_same(a,b,show) for a in mine for b in theirs)

# 0.6.306 (Björn 8.12. 14:21 „für die 8 ja bitte bauen“): Trennung gemischter Folgen-Werke – dieselbe Regel wie die Vorschau
# werkzeuge/probe_06302_trennung_vorschau.py (Stand 2/3, Mac BEFUND-06304: 138 gemischt, 8 trennbar, alle 8 richtig). Nur „trennbar“
# wird getrennt, „unklar“ bleibt unverändert; die umziehenden Angebote bekommen je Schreibweisen-Gruppe ein neues Werk derselben Sendung
# mit offener Folge, die Folgensuche prüft sie neu.
SPLIT_SENDER_NUMBER=re.compile(r'\(\s*S\s*(\d{1,4})\s*/\s*E\s*(\d{1,4})\s*\)',re.I)
SPLIT_LABEL_WORKS=3        # eigener Titel in ≥3 Werken derselben Sendung = Reihen-Etikett, zählt nicht
SPLIT_MAX_WORKS=40         # Sicherung: mehr „trennbar“ als erwartet → nichts trennen, nur melden (Vorschau erneut ansehen)
SPLIT_REASON='Aus einem gemischten Werk getrennt (andere Folge unter derselben Nummer); Folge wird neu gesucht'

def mixed_work_split_plan(c):
    """Nur lesen: gemischte bestätigte Folgen-Werke und ihr Urteil. Liste von dicts {work_id, meta, show, verdict ('trennbar'|'unklar'),
    groups: [[(offer_id, offer_title, own_title), …], …], keep: Index der bleibenden Gruppe oder None}."""
    import metadata
    import fernsehserien as fs
    works,label=[],{}
    for wid,meta in c.execute("""SELECT id,meta FROM works WHERE kind='series' AND json_valid(meta)
            AND COALESCE(json_extract(meta,'$.episode_verified'),0)!=0""").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        show=str(m.get('title') or '')
        own=[]
        for oid,payload in c.execute('SELECT id,payload FROM offers WHERE work_id=? AND active=1',(wid,)).fetchall():
            try:t=str(json.loads(payload or '{}').get('title') or '')
            except ValueError:continue
            mine=metadata.episode_title(t,show)
            if not mine or fs.BARE_NUMBER.match(mine) or fs.NUMBER_TITLE.match(mine) or not _offer_title_keys(mine,show):continue
            own.append((oid,t,mine))
        if len(own)<2:continue
        works.append((wid,m,show,own))
        for _,_,mine in own:
            for k in _offer_title_keys(mine,show):label.setdefault((show,k),set()).add(wid)
    out=[]
    for wid,m,show,own in works:
        own=[x for x in own if not all(len(label.get((show,k),()))>=SPLIT_LABEL_WORKS for k in _offer_title_keys(x[2],show))]
        if len(own)<2:continue
        groups=[]
        for item in own:
            hits=[g for g in groups if any(_offer_titles_same(item[2],x[2],show) for x in g)]
            merged=[item]
            for g in hits:
                merged+=g;groups.remove(g)
            groups.append(merged)
        if len(groups)<2:continue
        e={'season':m.get('season'),'episode':m.get('episode'),'title':m.get('episode_title')}
        key=fs.episode_key(m.get('episode_title'))
        keep=[i for i,g in enumerate(groups) if any(_same_episode_title(x[2],key,e) or _offer_titles_same(x[2],m.get('episode_title') or '',show)
                                                  for x in g)] if key else []
        verdict='trennbar' if len(keep)==1 else 'unklar'
        if verdict=='trennbar':
            want=(m.get('season'),m.get('episode'))
            def numbers(g):
                return {(int(n.group(1)),int(n.group(2))) for x in g for n in [SPLIT_SENDER_NUMBER.search(x[1])] if n}
            if numbers(groups[keep[0]])-{want} or any(want in numbers(g) for i,g in enumerate(groups) if i!=keep[0]):verdict='unklar'
        out.append({'work_id':wid,'meta':m,'show':show,'verdict':verdict,'groups':groups,'keep':keep[0] if verdict=='trennbar' else None})
    return out

def split_mixed_works_v06306(c,event=None,now=None):
    """Einmal (Björn 8.12.): „trennbar“ eingestufte gemischte Werke trennen. Rücknahme-Daten in catalog_state 'split_mixed_v06306'.
    Returns die Zahl neuer Werke."""
    if get_state(c,'split_mixed_v06306_done',False):return 0
    now=time.time() if now is None else now
    plans=[p for p in mixed_work_split_plan(c) if p['verdict']=='trennbar']
    if len(plans)>SPLIT_MAX_WORKS:
        set_state(c,'split_mixed_v06306_done',{'skipped':len(plans),'at':now})
        if event:event('catalog_split_mixed_skipped',works=len(plans),limit=SPLIT_MAX_WORKS)
        return 0
    undo=[];created=0
    for p in plans:
        wid,m=p['work_id'],p['meta']
        # 0.6.309 (BEFUND-06307 H1): Sendungskennung und Jahr wie das Ursprungswerk – showkey(nm) gab „Meine Freundin Conni“ ohne
        # Jahr eine andere Kennung als die übrigen 94 Conni-Werke (eigene Sendung in der Liste)
        row=c.execute('SELECT topic,show_key,year FROM works WHERE id=?',(wid,)).fetchone()
        for i,g in enumerate(p['groups']):
            if i==p['keep']:continue
            oids=sorted(x[0] for x in g)
            new=digest('split-v06306|'+wid+'|'+'|'.join(oids))
            nm={k:v for k,v in m.items() if k not in ('season','episode','episode_verified','episode_reference_id','episode_match','episode_conflict',
                                                       'fs_before','episode_title','reason','state','overview','episode_overview','runtime')}
            # 0.6.309 (BEFUND-06307 H2): lesbarer Folgentitel („Die Spitzmaus ist keine Maus“ statt „… · Das kleine der Artenkunde“)
            titles=sorted(episode_display_title(x[1],p['show']) or x[2] for x in g)
            if row and row[2] and not nm.get('year'):nm['year']=row[2]
            nm.update(kind='series',episode_verified=False,state='work_identified',episode_title=titles[0],
                      reason=SPLIT_REASON,split_from=wid)
            c.execute("""INSERT OR IGNORE INTO works(id,title,kind,year,show_key,meta,state,updated,attempts,next_try,topic)
                VALUES(?,?,?,?,?,?,'identified',?,0,0,?)""",(new,nm['title'],'series',row[2] if row else nm.get('year'),
                (row[1] if row and row[1] else showkey(nm)),json.dumps(nm),now,row[0] if row else ''))
            for genre in normalized_genres(nm.get('genres')):c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(new,genre))
            c.executemany('UPDATE offers SET work_id=? WHERE id=? AND work_id=?',[(new,oid,wid) for oid in oids])
            c.execute("INSERT OR IGNORE INTO episode_queue(work_id,next_try) VALUES(?,?)",(new,now))
            undo.append({'work':new,'from':wid,'offers':oids});created+=1
    set_state(c,'split_mixed_v06306',undo)
    set_state(c,'split_mixed_v06306_done',{'works':len(plans),'new':created,'at':now})
    if event and plans:event('catalog_split_mixed',works=len(plans),new_works=created,offers=sum(len(u['offers']) for u in undo),
                   shows=sorted({p['show'][:40] for p in plans})[:20])
    return created

# 0.6.338 (Björn 9.12.2026, Entscheidungskarte „Beides, wie in der Vorschau“; PROBE-06321-VORSCHAU mit Handprüfung am Mac):
# vier Sendungen trugen die Kennung einer gleichnamigen fremden Reihe – „nano“ (3sat) die argentinische Telenovela „Nano“
# von 1994, „Starting Point“ (KiKA) die CNN-Morgensendung, „REV“ (DW) die britische Sitcom „Rev.“, „Découverte“ (ARTE) das
# kanadische Magazin. Diese Kennungen nimmt die App für diese Sender nicht mehr an (foreign_identity) und nimmt sie im
# Bestand einmal zurück (retract_foreign_identities, zurücknehmbar). Eine weitere Kennung kommt nur nach Mac-Vorschau und
# Björns Ja in die Liste. Sender: Anfang des Sendernamens in Kleinbuchstaben; leer = alle Sender.
FOREIGN_IDENTITIES=(
    {'name':'Nano','provider':'TMDB','reference':'205001','imdb':'','channels':()},
    {'name':'Starting Point','provider':'','reference':'','imdb':'tt2164979','channels':('kika',)},
    {'name':'REV','provider':'','reference':'','imdb':'tt1588221','channels':('dw',)},
    {'name':'Découverte','provider':'','reference':'','imdb':'tt4651048','channels':('arte',)},
    # 0.6.348 (BEFUND-06338 H1, BEFUND-06347 H1): KiKA-Bastelvideos „Adventskalender“ landeten nach der Rücknahme von
    # „Starting Point“ bei der französischen Musik-Miniserie „Calendrier de l'avent musical“ (deutscher Titel gleich). Nur die
    # Sperre – der einmalige Lauf von 0.6.338 ist auf Bestandsgeräten durch und nimmt hier nichts zurück.
    {'name':'Adventskalender','provider':'','reference':'','imdb':'tt14078262','channels':('kika',)},
    # 0.6.368 (Björn 10.12.2026 9:48, Entscheidungskarte „Ja, alle sechs zurücknehmen“; PROBE-06349-FREMDE-KENNUNGEN mit
    # Handprüfung am Mac): ``round`` – diese Einträge nimmt ein eigener Lauf zurück (retract_foreign_round), nicht der von
    # 0.6.338. Countdown (SRF-Dokureihe 2019) → britische Spielshow 1982, auch über TMDB; Die Assistenzärzte (SRF DOK) →
    # „The Interns“ 1970; ZDF-Sportclip → Fantasy-Webserie „Olympia“; ZDF-Trailer „Hanni & Nanni“ → Zeichentrickserie 1991;
    # KiKA-Buchtipp „Wölfe“ → „Wolf Hall“.
    {'name':'Countdown','provider':'TMDB','reference':'3863','imdb':'tt0138228','channels':('srf',),'round':'v06368'},
    {'name':'Die Assistenzärzte','provider':'','reference':'','imdb':'tt0065305','channels':('srf',),'round':'v06368'},
    {'name':'Olympia','provider':'','reference':'','imdb':'tt2379365','channels':('zdf',),'round':'v06368'},
    {'name':'Hanni und Nanni','provider':'','reference':'','imdb':'tt0493192','channels':('zdf',),'round':'v06368'},
    {'name':'Wölfe','provider':'','reference':'','imdb':'tt3556920','channels':('kika',),'round':'v06368'},
    # 0.6.372 (Björn 10.12.2026 11:49, Entscheidungskarte „Ja, die 47 zurücknehmen“; PROBE-06367-FREMDE-REIHEN): dieselbe
    # fremde US-Serie „Starting Point“ wie oben, bei 47 KiKA-Werken über die TMDB-Kennung – eigener Lauf, eigene Rücknahme
    {'name':'Starting Point','provider':'TMDB','reference':'58266','imdb':'','channels':('kika',),'round':'v06372'},
    # 0.6.383 (Björn 11.12.2026 9:23, Entscheidungskarte „Ja, beides“; PROBE-06350-ARTE-FASSUNGEN, PROBE-06383-VIERZEHN mit
    # Handprüfung am Mac): zwei fremde Magazine als Kennung beliebiger ARTE-Beiträge – „Culture Pop“ (2013) an 25 Werken von
    # ARTE.FR (Tracks, Soundbreaking, Personne ne bouge !, Sugar man …), „Kino+“ (2014) an ARTE.DE-Kurzfilmen und -Filmen
    # (Vier Nächte mit Anna, Père Ubu, Zimmer 108 …). Runde 4, eigene Rücknahme (part='round4').
    {'name':'Culture Pop','provider':'','reference':'','imdb':'tt3168934','channels':('arte',),'round':'v06383'},
    {'name':'Kino+','provider':'','reference':'','imdb':'tt14622282','channels':('arte',),'round':'v06383'},
)
FOREIGN_REASON='Kennung einer gleichnamigen fremden Reihe zurückgenommen (0.6.338); neu erkennen'
# 0.6.347 (Björn 9.12.2026 17:43, Entscheidungskarte „Ja, die drei zurücknehmen“; PROBE-06340-FILM-VON und BEFUND-06340 mit
# Handprüfung am Mac): drei Filme tragen die Kennung eines fremden gleichnamigen Films – der Sender nennt eine andere Regie.
# Gleiche Regeln wie oben: für diese Sender nicht mehr annehmen, im Bestand einmal zurücknehmen (retract_foreign_films,
# zurücknehmbar über dieselbe Rücknahme). Weitere Filme nur nach Mac-Vorschau und Björns Ja.
FOREIGN_FILM_IDENTITIES=(
    {'name':'Monument','provider':'','reference':'','imdb':'tt37775442','channels':('3sat',)},
    {'name':'Im Krieg','provider':'','reference':'','imdb':'tt4092584','channels':('br',)},
    {'name':'Sie sind unter uns','provider':'','reference':'','imdb':'tt0289361','channels':('br',)},
    # 0.6.368 (Karte wie oben): PHOENIX-Beitrag (16 min) → kanadischer Actionfilm; bleibt danach offen
    {'name':'Immigration Game','provider':'','reference':'','imdb':'tt7966706','channels':('phoenix',),'round':'v06368'},
    # 0.6.381 (Björn 11.12.2026 8:08, Entscheidungskarte „Ja, alle acht lösen“; PROBE-06380-SERIE-ALS-FILM): NDR-Zweiteiler über
    # Willy Brandt (2003) → US-Film „Blind Trust“ 1986; ORF-Krimiserie „The Team“ → türkischer Film „Takim“ 2015. Hier nur die
    # Sperre; den Bestand löst dissolve_merged_films.
    {'name':'Im Schatten der Macht','provider':'','reference':'','imdb':'tt0091785','channels':('ndr',),'round':'v06381'},
    {'name':'The Team','provider':'','reference':'','imdb':'tt5074648','channels':('orf',),'round':'v06381'},
    # 0.6.382 (BEFUND-06381 H1): IMDb führt beim Film tt5201714 („Neu in unserer Familie – Ein Baby für alle“, 2016) auch den
    # Titel des ANDEREN ARD-Films „… – Zwei Eltern zu viel“ als deutschen Alternativtitel – nach dem Lösen fielen beide wieder
    # zusammen. ``title``: die Sperre gilt nur für Angebote, deren Titel diese Worte trägt; „Ein Baby für alle“ behält die Kennung.
    {'name':'Neu in unserer Familie','provider':'','reference':'','imdb':'tt5201714','channels':('ard',),'round':'v06382','title':'zwei eltern zu viel'},
    # 0.6.383 (Karte wie oben, Runde 4): ARTE-Fernsehfilm „Ça reste entre nous“ (2023, IMDb tt28106915 mit falsch geschriebenem
    # Alternativtitel) → gleichnamiger Kinofilm 1998; ARTE-Dokumentarfilm „Red River“ (IMDb „Rio Rojo“ 2023) → Film von 2011;
    # Serienfolge „Hungry - Staffel 2 (6/6) - Heart“ → Film „Hungry Heart“ 2014. Die neue Suche wählte die ersten beiden wieder
    # (PROBE-06383-VIERZEHN) – deshalb die Sperre für ARTE.
    {'name':'Ça reste entre nous','provider':'','reference':'','imdb':'tt0120564','channels':('arte',),'round':'v06383'},
    {'name':'Red River','provider':'','reference':'','imdb':'tt1498568','channels':('arte',),'round':'v06383'},
    {'name':'Hungry Heart','provider':'TMDB','reference':'1701999','imdb':'tt3838758','channels':('arte',),'round':'v06383'},
    # 0.6.384 (BEFUND-06383 H1): nach der Rücknahme wählte die Neu-Suche für denselben ARTE-Film (89 min) den gleichnamigen
    # Dokumentarfilm von 2026 ohne Laufzeit – ebenfalls fremd (richtig wäre tt28106915, dessen Titel das Archiv nicht findet)
    {'name':'Ça reste entre nous (2026)','provider':'','reference':'','imdb':'tt40931792','channels':('arte',),'round':'v06384'},
)
FOREIGN_FILM_REASON='Kennung eines gleichnamigen fremden Films zurückgenommen (0.6.347); neu erkennen'
FOREIGN_ROUND='v06368'
FOREIGN_ROUND_RULE='foreign_v06368'
FOREIGN_ROUND_REASON='Kennung einer gleichnamigen fremden Sendung zurückgenommen (0.6.368); neu erkennen'
FOREIGN_ROUND2='v06372'   # 0.6.372: „Starting Point“ (KiKA) über TMDB 58266; Regel 'foreign_v06372', Rücknahme part='round2'
# 0.6.368 (Air-Diagnose 0.6.344, B1: nach der Rücknahme kamen „REV“ und „Starting Point“ über die TVDB-Kennung derselben
# fremden Reihe zurück – ein TVDB-Treffer ohne IMDb-Nummer rutschte durch die Sperre): dieselbe fremde Reihe bei weiteren
# Anbietern, je Eintrag (Name → (Anbieter, Kennung)). Nur die Sperre; am Bestand ändert das nichts.
FOREIGN_ALSO={'REV':(('TVDB','172361'),('TMDB','32539')),'Starting Point':(('TVDB','376291'),),
              'Wölfe':(('TMDB','521163'),),
              # 0.6.373 (Air-Diagnose 0.6.366 B1c; Mac BEFUND-06372: TVDB 266730 = ICI Radio-Canada, imdb tt4651048): am Air
              # kam „Découverte“ 47 s nach der Rücknahme über TVDB zurück und ging über ARTE-Geschwister weiter
              'Découverte':(('TVDB','266730'),)}   # 0.6.369 (BEFUND-06368 H2): TMDB „Wölfe“ 2015 ohne imdb_id   # am Mac bestätigt (PROBE-06367-FREMDE-REIHEN)
FOREIGN_IDS=frozenset([f['imdb'] or f['reference'] for f in FOREIGN_IDENTITIES+FOREIGN_FILM_IDENTITIES]+[f['reference'] for f in FOREIGN_IDENTITIES+FOREIGN_FILM_IDENTITIES if f['reference']]
                      # 0.6.376: auch die weiteren Kennungen – die letzte Sperre in save_metadata (Verbund, Import, Geschwister) sah sie nicht
                      +[ref for pairs in FOREIGN_ALSO.values() for _,ref in pairs])
_FOREIGN_SEEN={}
def _foreign_blocked_event(m):
    """Höchstens einmal je Stunde und Kennung, damit ein Geschwister-Lauf die Diagnose nicht füllt."""
    ref=str(m.get('reference_id') or '');now=time.monotonic()
    if now-_FOREIGN_SEEN.get(ref,-1e9)<3600:return
    _FOREIGN_SEEN[ref]=now
    try:
        import diagnostics
        diagnostics.event('catalog_foreign_identity_blocked',provider=str(m.get('provider') or ''),reference_id=ref,title=str(m.get('title') or '')[:80])
    except Exception:pass
def work_foreign_identity(c,wid,m):
    """Eintrag aus FOREIGN_IDENTITIES/FOREIGN_FILM_IDENTITIES, wenn ``m`` für das Werk ``wid`` (Sender und Angebotstitel aus
    seinen Angeboten) eine als fremd bekannte Kennung trägt; sonst None. Gemeinsame Prüfung von save_metadata und – seit
    0.6.385 – der Übernahme aus dem Verbund (mesh_adopt)."""
    if not FOREIGN_IDS&{str(m.get('reference_id') or ''),str(m.get('imdb_id') or '')}:return None
    lead=c.execute('SELECT '+WORK_CHANNEL_SQL+' FROM works WHERE id=?',(wid,)).fetchone()
    titles=' | '.join(str(t or '') for (t,) in c.execute("SELECT json_extract(payload,'$.title') FROM offers WHERE work_id=? AND json_valid(payload)",(wid,)))
    return foreign_identity(m,(lead[0] if lead else '') or any_channel(c,wid),titles)

def foreign_identity(m,channel='',title=None):
    """Eintrag aus FOREIGN_IDENTITIES, wenn ``m`` eine dort genannte fremde Serien-Kennung trägt und der Sender passt.
    0.6.347: ebenso für Filme aus FOREIGN_FILM_IDENTITIES."""
    if not m or m.get('kind') not in ('series','movie'):return None
    provider=str(m.get('provider') or '');ref=str(m.get('reference_id') or '');imdb=str(m.get('imdb_id') or '')
    ch=str(channel or '').strip().lower()
    for f in (FOREIGN_IDENTITIES if m['kind']=='series' else FOREIGN_FILM_IDENTITIES):
        hit=(f['imdb'] and f['imdb'] in (ref,imdb)) or (f['reference'] and provider==f['provider'] and ref==f['reference']) \
            or (provider,ref) in FOREIGN_ALSO.get(f['name'],())
        if hit and f.get('title') and f['title'] not in str(title or '').lower():continue   # 0.6.382: Eintrag nur für diesen Angebotstitel
        if hit and (not f['channels'] or any(ch.startswith(p) for p in f['channels'])):return f
    return None

# 0.6.376 (Björn 10.12.2026 18:52, Entscheidungskarte „Ja, zurücknehmen“; Air-Diagnose 0.6.366 B1d): REV, Starting Point und
# Découverte kamen am Air nach der Rücknahme von 0.6.338 über eine weitere Kennung derselben fremden Reihe zurück (rund 470
# Werke). Runde 3 nimmt genau die Werke mit einer FOREIGN_ALSO-Kennung dieser drei Namen beim genannten Sender zurück.
FOREIGN_ROUND3='v06376'
FOREIGN_ROUND4B='v06384'   # 0.6.384: Nachtrag zur Runde 4 (ein Film); Regel 'foreign_v06384', Rücknahme gemeinsam mit part='round4'
FOREIGN_ROUND4='v06383'   # 0.6.383: Culture Pop, Kino+ und drei Filme bei ARTE; Regel 'foreign_v06383', Rücknahme part='round4'
FOREIGN_ROUND3_NAMES=('REV','Starting Point','Découverte')
def foreign_also(m,channel=''):
    """Name aus FOREIGN_ROUND3_NAMES, wenn ``m`` (Serie) eine FOREIGN_ALSO-Kennung dieses Namens trägt und der Sender zum Eintrag
    des Namens passt; sonst None."""
    pair=(str(m.get('provider') or ''),str(m.get('reference_id') or ''));ch=str(channel or '').strip().lower()
    for name in FOREIGN_ROUND3_NAMES:
        if pair not in FOREIGN_ALSO.get(name,()):continue
        for f in FOREIGN_IDENTITIES:
            if f['name']==name and (not f['channels'] or any(ch.startswith(p) for p in f['channels'])):return name
    return None

def foreign_own(f,m,channel=''):
    """0.6.372: trägt ``m`` genau die eigene Kennung des Eintrags ``f`` (Anbieter + Kennung bzw. IMDb-Nummer als Kennung,
    nicht nur als Beigabe imdb_id und nicht FOREIGN_ALSO) beim passenden Sender? Für Läufe, deren Eintrag sich mit einem
    älteren überschneidet („Starting Point“ über IMDb und über TMDB)."""
    provider=str(m.get('provider') or '');ref=str(m.get('reference_id') or '');ch=str(channel or '').strip().lower()
    hit=(f['imdb'] and f['imdb']==ref) or (f['reference'] and provider==f['provider'] and ref==f['reference'])
    return bool(hit and (not f['channels'] or any(ch.startswith(p) for p in f['channels'])))

def without_foreign(candidates,channel,title=None):
    """0.6.352: Kandidaten/Vorschläge ohne die für diesen Sender als fremd bekannten Kennungen. 0.6.382: ``title`` = Titel
    des Angebots, für Einträge mit Titelbedingung."""
    return [x for x in candidates or [] if not (isinstance(x,dict) and foreign_identity(x,channel,title))]

def drop_foreign_suggestions(c):
    """0.6.352 (PROBE-06352 H1): offene Werke, deren gespeicherte Vorschläge eine für ihren Sender gesperrte Kennung nennen –
    der Vorschlag geht weg, sonst ändert sich nichts (ein Werk in „prüfen“ ohne übrigen Vorschlag geht nach „später erneut“).
    Returns (Werke, entfernte Vorschläge)."""
    like=' OR '.join(["meta LIKE '%"+i+"%'" for i in sorted(FOREIGN_IDS)])
    works=removed=0
    for row in c.execute("SELECT id,state,meta,"+WORK_CHANNEL_SQL+" AS lead_channel FROM works WHERE state IN ('review','retry','pending') AND json_valid(meta) AND ("+like+")").fetchall():
        try:m=json.loads(row['meta'] or '{}')
        except ValueError:continue
        old=m.get('suggestions') or []
        if not old:continue
        new=without_foreign(old,row['lead_channel'] or any_channel(c,row['id']))
        if len(new)==len(old):continue
        m['suggestions']=new
        c.execute('UPDATE works SET meta=?,state=? WHERE id=?',(json.dumps(m),'retry' if row['state']=='review' and not new else row['state'],row['id']))
        works+=1;removed+=len(old)-len(new)
    return works,removed

RETRACTION_TABLE='CREATE TABLE IF NOT EXISTS identity_retractions(work_id TEXT PRIMARY KEY,rule TEXT,before TEXT,at REAL)'
def _retraction_before(c,row):
    return json.dumps({'title':row['title'],'kind':row['kind'],'year':row['year'],'show_key':row['show_key'],'state':row['state'],
                       'attempts':row['attempts'],'next_try':row['next_try'],'meta':row['meta'],
                       'genres':[g for (g,) in c.execute('SELECT genre FROM work_genres WHERE work_id=? ORDER BY genre',(row['id'],))]})

def foreign_identity_plan(c,round=None):
    """Vorschau: [(work_id, Name der fremden Kennung)] – Serienwerke mit einer Kennung aus FOREIGN_IDENTITIES beim passenden
    Sender; von Hand bestätigte Werke (manual, user_confirmed) bleiben. 0.6.368: nur die Einträge des Laufs ``round``
    (ohne Angabe die des ersten Laufs von 0.6.338) – und nur ihre eigene Kennung, nicht FOREIGN_ALSO."""
    if round==FOREIGN_ROUND3:
        # 0.6.376: die weiteren Kennungen (FOREIGN_ALSO) der drei Namen – als Kennung des Werks, beim Sender des Eintrags
        like=' OR '.join(sorted({"meta LIKE '%"+ref+"%'" for name in FOREIGN_ROUND3_NAMES for _,ref in FOREIGN_ALSO.get(name,())}))
        out=[]
        for row in c.execute("SELECT id,meta,"+WORK_CHANNEL_SQL+" AS lead_channel FROM works WHERE kind='series' AND state!='manual' AND json_valid(meta) AND ("+like+")").fetchall():
            try:m=json.loads(row['meta'] or '{}')
            except ValueError:continue
            if m.get('state')=='user_confirmed':continue
            name=foreign_also(m,row['lead_channel'] or any_channel(c,row['id']))
            if name:out.append((row['id'],name))
        return out
    mine=[f for f in FOREIGN_IDENTITIES if f.get('round')==round]
    if not mine:return []
    like=' OR '.join(["meta LIKE '%"+i+"%'" for f in mine for i in (f['imdb'],f['reference']) if i])
    out=[]
    for row in c.execute("SELECT id,meta,"+WORK_CHANNEL_SQL+" AS lead_channel FROM works WHERE kind='series' AND state!='manual' AND json_valid(meta) AND ("+like+")").fetchall():
        try:m=json.loads(row['meta'] or '{}')
        except ValueError:continue
        if m.get('state')=='user_confirmed':continue
        channel=row['lead_channel'] or any_channel(c,row['id'])
        f=foreign_identity(dict(m,kind='series'),channel)
        if round==FOREIGN_ROUND2:
            # 0.6.372: der ältere Eintrag gleichen Namens träfe zuerst (imdb_id als Beigabe) – hier zählt die eigene Kennung
            own=[x for x in mine if foreign_own(x,m,channel)]
            if own:out.append((row['id'],own[0]['name']))
            continue
        if f and f in mine and (str(m.get('provider') or ''),str(m.get('reference_id') or '')) not in FOREIGN_ALSO.get(f['name'],()):
            out.append((row['id'],f['name']))
    return out

def any_channel(c,wid):
    """0.6.339 (BEFUND-06338 H2): Sender eines Werks auch aus nicht mehr aktiven Angeboten – ein Werk ohne aktives Angebot
    hatte keinen Sender und entging der senderbezogenen Sperre."""
    row=c.execute("""SELECT lower(trim(json_extract(payload,'$.channel'))) FROM offers WHERE work_id=? AND json_valid(payload)
        GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1""",(wid,)).fetchone()
    return (row[0] if row else '') or ''

def musical_genre_plan(c):
    """Vorschau: Serienwerke mit TVDB-Kennung, TVDB als Genre-Quelle und „Musical“ als einzigem Genre (Rockpalast, Pop Around
    the Clock …) – nach metadata.tvdb_series_genres sind das Musiksendungen."""
    return [r[0] for r in c.execute("""SELECT w.id FROM works w WHERE w.kind='series' AND json_valid(w.meta)
        AND json_extract(w.meta,'$.provider')='TVDB' AND COALESCE(json_extract(w.meta,'$.genre_source'),'TVDB')='TVDB'
        AND (SELECT group_concat(g.genre,'|') FROM work_genres g WHERE g.work_id=w.id)='Musical'""")]

def retract_foreign_identities(c,event=None,now=None):
    """Einmal (Merker foreign_identities_v06338): fremde Kennungen zurücknehmen – das Werk wird aus seinem Angebot neu
    angelegt und neu gesucht, die Vorlagen der Kennung entfallen – und „Musical“ allein auf „Musik“ berichtigen. Der Stand
    davor steht je Werk in identity_retractions (undo_foreign_identities). Returns (zurückgenommen, berichtigt)."""
    first=not get_state(c,'foreign_identities_v06338',False)
    # 0.6.339 (BEFUND-06338 H2): ein Nachlauf für Werke ohne aktives Angebot (Sender jetzt aus allen Angeboten); nur die
    # fremden Kennungen, und nicht, wenn die Berichtigung von Hand zurückgenommen wurde
    if not first:return _retract_foreign_leftovers(c,event,now),0
    now=time.time() if now is None else now
    c.execute(RETRACTION_TABLE)
    retracted=collections.Counter();order=0
    for wid,name in foreign_identity_plan(c):
        row=c.execute('SELECT * FROM works WHERE id=?',(wid,)).fetchone();source=best_source(c,wid)
        if not row or not source:continue
        fresh=seed(source);fresh['reason']=FOREIGN_REASON
        c.execute('INSERT OR REPLACE INTO identity_retractions VALUES(?,?,?,?)',(wid,'foreign',_retraction_before(c,row),now))
        c.execute("UPDATE works SET title=?,kind=?,year=?,show_key=?,meta=?,state='pending',attempts=0,next_try=? WHERE id=?",
                  (fresh['title'],fresh['kind'],fresh.get('year'),showkey(fresh),json.dumps(fresh),order-1e6,wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,))
        for g in fresh.get('genres') or []:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
        c.execute('DELETE FROM episode_queue WHERE work_id=?',(wid,))
        retracted[name]+=1;order+=1
    templates=[]
    for topic,provider,ref,meta in c.execute('SELECT topic,provider,reference,meta FROM series_templates').fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        # die Vorlage gilt je Thema, nicht je Sender: mit der Kennung entfällt sie ganz
        if any((foreign_identity(dict(m,kind='series',provider=provider,reference_id=ref),p) or {'round':1}).get('round') is None for f in FOREIGN_IDENTITIES for p in (f['channels'] or ('',))):
            templates.append([topic,provider,ref,meta])
            c.execute('DELETE FROM series_templates WHERE topic=? AND provider=? AND reference=?',(topic,provider,ref))
    music=0
    for wid in musical_genre_plan(c):
        row=c.execute('SELECT * FROM works WHERE id=?',(wid,)).fetchone()
        m=json.loads(row['meta'] or '{}')
        c.execute('INSERT OR IGNORE INTO identity_retractions VALUES(?,?,?,?)',(wid,'musical',_retraction_before(c,row),now))
        m['genres']=['Musik']
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,));c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,'Musik'))
        music+=1
    for topic,provider,ref,meta in c.execute("SELECT topic,provider,reference,meta FROM series_templates WHERE provider='TVDB'").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        if m.get('genres')==['Musical']:
            templates.append([topic,provider,ref,meta]);m['genres']=['Musik']
            c.execute('UPDATE series_templates SET meta=? WHERE topic=? AND provider=? AND reference=?',(json.dumps(m),topic,provider,ref))
    set_state(c,'foreign_identities_templates',templates)
    set_state(c,'foreign_identities_v06338',{'retracted':sum(retracted.values()),'by_name':dict(retracted),'musical':music,'templates':len(templates),'at':now})
    set_state(c,'foreign_identities_v06339',{'retracted':0,'with':'v06338','at':now})
    if event and (retracted or music or templates):event('catalog_foreign_identities_retracted',works=sum(retracted.values()),by_name=dict(retracted),musical=music,templates=len(templates))
    return sum(retracted.values()),music

def _retract_foreign_leftovers(c,event=None,now=None):
    """Nachlauf 0.6.339, einmal: Werke, die der erste Lauf nicht sah (kein aktives Angebot). Returns Anzahl."""
    if get_state(c,'foreign_identities_v06339',False):return 0
    now=time.time() if now is None else now
    done=get_state(c,'foreign_identities_v06338',None) or {}
    n=0
    if 'undone' not in done:
        c.execute(RETRACTION_TABLE)
        by=dict(done.get('by_name') or {})
        for wid,name in foreign_identity_plan(c):
            row=c.execute('SELECT * FROM works WHERE id=?',(wid,)).fetchone();source=best_source(c,wid)
            if not row or not source:continue
            fresh=seed(source);fresh['reason']=FOREIGN_REASON
            c.execute('INSERT OR REPLACE INTO identity_retractions VALUES(?,?,?,?)',(wid,'foreign',_retraction_before(c,row),now))
            c.execute("UPDATE works SET title=?,kind=?,year=?,show_key=?,meta=?,state='pending',attempts=0,next_try=? WHERE id=?",
                      (fresh['title'],fresh['kind'],fresh.get('year'),showkey(fresh),json.dumps(fresh),n-1e6,wid))
            c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,))
            for g in fresh.get('genres') or []:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
            c.execute('DELETE FROM episode_queue WHERE work_id=?',(wid,))
            by[name]=int(by.get(name) or 0)+1;n+=1
        if n:set_state(c,'foreign_identities_v06338',dict(done,retracted=int(done.get('retracted') or 0)+n,by_name=by))
    set_state(c,'foreign_identities_v06339',{'retracted':n,'at':now})
    if event and n:event('catalog_foreign_identities_retracted',works=n,leftovers=True)
    return n

def foreign_film_plan(c,round=None):
    """Vorschau 0.6.347: ([(work_id, Name)], übersprungen) – Film-Werke mit einer Kennung aus FOREIGN_FILM_IDENTITIES, deren
    Angebote ALLE vom genannten Sender stammen. Trägt dasselbe Werk auch ein Angebot eines anderen Senders (dort kann es der
    echte Film sein), bleibt es stehen und wird gezählt. Von Hand bestätigte Werke bleiben."""
    mine=[f for f in FOREIGN_FILM_IDENTITIES if f.get('round')==round]   # 0.6.368: je Lauf
    if not mine:return [],0
    like=' OR '.join(["meta LIKE '%"+f['imdb']+"%'" for f in mine])
    out=[];skipped=0
    for row in c.execute("SELECT id,meta FROM works WHERE kind='movie' AND state!='manual' AND json_valid(meta) AND ("+like+")").fetchall():
        try:m=json.loads(row['meta'] or '{}')
        except ValueError:continue
        if m.get('state')=='user_confirmed':continue
        channels={str(ch or '').strip().lower() for (ch,) in c.execute("SELECT json_extract(payload,'$.channel') FROM offers WHERE work_id=? AND json_valid(payload)",(row['id'],))}
        hits=[foreign_identity(dict(m,kind='movie'),ch) for ch in channels]
        hits=[h if h in mine else None for h in hits]
        if not channels or not any(hits):continue
        if not all(hits):skipped+=1;continue
        out.append((row['id'],hits[0]['name']))
    return out,skipped

def retract_foreign_films(c,event=None,now=None):
    """Einmal (Merker foreign_films_v06347): die drei fremden Film-Kennungen zurücknehmen – das Werk wird aus seinem Angebot
    neu angelegt und neu gesucht; der Stand davor steht in identity_retractions (undo_foreign_identities). Returns Anzahl."""
    if get_state(c,'foreign_films_v06347',False):return 0
    now=time.time() if now is None else now
    c.execute(RETRACTION_TABLE)
    plan,skipped=foreign_film_plan(c)
    by=collections.Counter();n=0
    for wid,name in plan:
        row=c.execute('SELECT * FROM works WHERE id=?',(wid,)).fetchone();source=best_source(c,wid)
        if not row or not source:continue
        fresh=seed(source);fresh['reason']=FOREIGN_FILM_REASON
        c.execute('INSERT OR REPLACE INTO identity_retractions VALUES(?,?,?,?)',(wid,'foreign_film',_retraction_before(c,row),now))
        c.execute("UPDATE works SET title=?,kind=?,year=?,show_key=?,meta=?,state='pending',attempts=0,next_try=? WHERE id=?",
                  (fresh['title'],fresh['kind'],fresh.get('year'),showkey(fresh),json.dumps(fresh),n-1e6,wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,))
        for g in fresh.get('genres') or []:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
        by[name]+=1;n+=1
    set_state(c,'foreign_films_v06347',{'retracted':n,'by_name':dict(by),'skipped':skipped,'at':now})
    if event and (n or skipped):event('catalog_foreign_films_retracted',works=n,by_name=dict(by),skipped=skipped)
    return n

def retract_foreign_round(c,event=None,now=None,round=None):
    """0.6.368, einmal (Merker foreign_round_v06368; Björn 10.12.2026 „Ja, alle sechs zurücknehmen“): die Serien- und
    Film-Kennungen der Einträge mit ``round`` zurücknehmen – das Werk wird aus seinem Angebot neu angelegt und neu gesucht,
    Vorlagen dieser Kennungen entfallen. Der Stand davor steht in identity_retractions unter eigener Regel
    (undo_foreign_identities part='round'). Returns Anzahl."""
    # 0.6.372: ``round`` – ohne Angabe der Lauf von 0.6.368; FOREIGN_ROUND2 = „Starting Point“ über TMDB (Björn 10.12. 11:49)
    round=round or FOREIGN_ROUND;rule='foreign_'+round
    kept='foreign_round_templates' if round==FOREIGN_ROUND else 'foreign_round_templates_'+round
    if get_state(c,'foreign_round_'+round,False):return 0
    now=time.time() if now is None else now
    c.execute(RETRACTION_TABLE)
    films,skipped=foreign_film_plan(c,round)
    by=collections.Counter();n=0
    for wid,name in foreign_identity_plan(c,round)+films:
        row=c.execute('SELECT * FROM works WHERE id=?',(wid,)).fetchone();source=best_source(c,wid)
        if not row or not source:continue
        fresh=seed(source);fresh['reason']=FOREIGN_ROUND_REASON.replace('0.6.368','0.6.'+round[3:])
        before=_retraction_before(c,row)
        # 0.6.384 (BEFUND-06383 H2): die Neu-Suche kann das Werk in ein anderes überführen (gleiche Kennung) – dann fehlte es
        # bei der Rücknahme. Seine Angebote und die übrigen Spalten reisen jetzt mit (undo_foreign_identities legt es wieder an).
        before=json.dumps(dict(json.loads(before),topic=row['topic'],updated=row['updated'],
                               offers=[o for (o,) in c.execute('SELECT id FROM offers WHERE work_id=? ORDER BY id',(wid,))],
                               # 0.6.386 (BEFUND-06384 K1): Verweise früherer Werk-Kennungen auf dieses Werk
                               aliases_in=[o for (o,) in c.execute('SELECT old_id FROM work_aliases WHERE new_id=? ORDER BY old_id',(wid,))]))
        # 0.6.377 (BEFUND-06376 H1): die Tabelle hat je Werk EINEN Eintrag – der eines früheren Laufs (0.6.338) wurde hier
        # überschrieben und kam mit der Rücknahme dieser Runde nicht zurück. Er reist jetzt mit und wird dann wieder eingesetzt.
        earlier=c.execute('SELECT rule,before,at FROM identity_retractions WHERE work_id=? AND rule!=?',(wid,rule)).fetchone()
        if earlier:before=json.dumps(dict(json.loads(before),earlier=[earlier[0],earlier[1],earlier[2]]))
        c.execute('INSERT OR REPLACE INTO identity_retractions VALUES(?,?,?,?)',(wid,rule,before,now))
        c.execute("UPDATE works SET title=?,kind=?,year=?,show_key=?,meta=?,state='pending',attempts=0,next_try=? WHERE id=?",
                  (fresh['title'],fresh['kind'],fresh.get('year'),showkey(fresh),json.dumps(fresh),n-1e6,wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,))
        for g in fresh.get('genres') or []:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
        c.execute('DELETE FROM episode_queue WHERE work_id=?',(wid,))
        # 0.6.384 (BEFUND-06383 H4): ein Beitrag der Art „other“ wird von der Suche nie abgeholt – er gehört in den
        # Sendungs-Durchgang (assign_formats), sonst bliebe er dauerhaft „wartend“
        if fresh['kind']=='other':c.execute('INSERT OR IGNORE INTO format_dirty VALUES(?)',(wid,))
        by[name]+=1;n+=1
    templates=[]
    for topic,provider,ref,meta in c.execute('SELECT topic,provider,reference,meta FROM series_templates').fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        probe=dict(m,kind='series',provider=provider,reference_id=ref)
        if any(bool(foreign_also(probe,p)) if round==FOREIGN_ROUND3 else
               ((foreign_identity(probe,p) or {}).get('round')==round) if round==FOREIGN_ROUND else (f.get('round')==round and foreign_own(f,probe,p))
               for f in FOREIGN_IDENTITIES for p in (f['channels'] or ('',))):
            templates.append([topic,provider,ref,meta])
            c.execute('DELETE FROM series_templates WHERE topic=? AND provider=? AND reference=?',(topic,provider,ref))
    set_state(c,kept,templates)
    set_state(c,'foreign_round_'+round,{'retracted':n,'by_name':dict(by),'skipped':skipped,'templates':len(templates),'at':now})
    if event and (n or skipped or templates):event('catalog_foreign_round_retracted',round=round,works=n,by_name=dict(by),skipped=skipped,templates=len(templates))
    return n

# 0.6.368 (Björn 10.12.2026 9:48, Entscheidungskarte „Ja, Klammern ergänzen“; PROBE-06367-KLAMMERN: 1.708 erkannte Folgen mit
# „(“ ohne „)“ im Folgetitel, bei 1.490 geht der Angebotstitel direkt mit „)“ weiter – „Der geheimnisvolle Bungalow (6/30“):
# nur die Schlussklammer anhängen, und nur wo ein Angebot des Werks den Titel genau so weiterführt. Kennung, Zustand und
# alles andere bleiben. Der Stand davor steht in episode_bracket_heals (undo_episode_brackets).
BRACKET_TABLE='CREATE TABLE IF NOT EXISTS episode_bracket_heals(work_id TEXT PRIMARY KEY,before TEXT,after TEXT,at REAL)'
def episode_bracket_plan(c):
    """Vorschau: [(work_id, Folgetitel, Folgetitel mit Schlussklammer)]."""
    out=[]
    for wid,meta in c.execute("""SELECT id,meta FROM works WHERE json_valid(meta) AND json_extract(meta,'$.episode_title') LIKE '%(%'
            AND json_extract(meta,'$.episode_title') NOT LIKE '%)'""").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        ep=str(m.get('episode_title') or '')
        if not ep or ep.count('(')!=ep.count(')')+1:continue
        if any(ep+')' in str(t or '') for (t,) in c.execute("SELECT json_extract(payload,'$.title') FROM offers WHERE work_id=? AND json_valid(payload)",(wid,))):
            out.append((wid,ep,ep+')'))
    return out

def heal_episode_brackets(c,event=None,now=None):
    """Einmal (Merker episode_brackets_v06368). Returns Anzahl berichtigter Folgetitel."""
    if get_state(c,'episode_brackets_v06368',False):return 0
    now=time.time() if now is None else now
    c.execute(BRACKET_TABLE);n=0
    for wid,before,after in episode_bracket_plan(c):
        m=json.loads(c.execute('SELECT meta FROM works WHERE id=?',(wid,)).fetchone()[0]);m['episode_title']=after
        c.execute('INSERT OR REPLACE INTO episode_bracket_heals VALUES(?,?,?,?)',(wid,before,after,now))
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid));n+=1
    set_state(c,'episode_brackets_v06368',{'healed':n,'at':now})
    if event and n:event('catalog_episode_brackets_healed',works=n)
    return n

def undo_episode_brackets(c,event=None,now=None):
    """Rücknahme: der Folgetitel von davor kommt zurück, wo er seither nicht anders geschrieben wurde. Returns Anzahl."""
    now=time.time() if now is None else now
    try:rows=c.execute('SELECT work_id,before,after FROM episode_bracket_heals').fetchall()
    except sqlite3.OperationalError:return 0
    n=0
    for wid,before,after in rows:
        cur=c.execute('SELECT meta FROM works WHERE id=?',(wid,)).fetchone()
        try:m=json.loads(cur[0]) if cur else None
        except ValueError:m=None
        if not m or m.get('episode_title')!=after:continue
        m['episode_title']=before
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid));n+=1
    c.execute('DELETE FROM episode_bracket_heals')
    done=get_state(c,'episode_brackets_v06368',None) or {}
    set_state(c,'episode_brackets_v06368',dict(done,undone=n,undone_at=now))
    if event:event('catalog_episode_brackets_undone',works=n)
    return n

def foreign_identities_overview(c):
    """Für Oberfläche und Diagnose: Ergebnis des Laufs und wie viele Werke sich noch zurücksetzen lassen. 0.6.348 (BEFUND-06347
    H3): ``restorable`` zählt nur Serien/Genre, die Filme stehen getrennt in ``films_restorable``."""
    done=get_state(c,'foreign_identities_v06338',None)
    if not done:return {'done':False,'restorable':0}
    try:
        left=c.execute("SELECT COUNT(*) FROM identity_retractions WHERE rule IN ('foreign','musical')").fetchone()[0]
        left_films=c.execute("SELECT COUNT(*) FROM identity_retractions WHERE rule='foreign_film'").fetchone()[0]
    except sqlite3.OperationalError:left=left_films=0
    films=get_state(c,'foreign_films_v06347',None) or {}   # 0.6.347
    out=dict(done,done=True,restorable=left,films=int(films.get('retracted') or 0),films_done=bool(films),films_restorable=left_films)
    if 'undone' in films:out['films_undone']=films['undone']
    # 0.6.368: der Lauf der sechs weiteren Kennungen und die ergänzten Schlussklammern, je mit eigener Rücknahme
    rnd=get_state(c,'foreign_round_'+FOREIGN_ROUND,None) or {};br=get_state(c,'episode_brackets_v06368',None) or {}
    try:left_round=c.execute('SELECT COUNT(*) FROM identity_retractions WHERE rule=?',(FOREIGN_ROUND_RULE,)).fetchone()[0]
    except sqlite3.OperationalError:left_round=0
    try:left_br=c.execute('SELECT COUNT(*) FROM episode_bracket_heals').fetchone()[0]
    except sqlite3.OperationalError:left_br=0
    out['round']=dict({k:rnd[k] for k in ('retracted','by_name','skipped','undone') if k in rnd},done=bool(rnd),restorable=left_round)
    out['brackets']=dict({k:br[k] for k in ('healed','undone') if k in br},done=bool(br),restorable=left_br)
    # 0.6.372: „Starting Point“ (KiKA) über TMDB
    r2=get_state(c,'foreign_round_'+FOREIGN_ROUND2,None) or {}
    try:left2=c.execute('SELECT COUNT(*) FROM identity_retractions WHERE rule=?',('foreign_'+FOREIGN_ROUND2,)).fetchone()[0]
    except sqlite3.OperationalError:left2=0
    out['round2']=dict({k:r2[k] for k in ('retracted','by_name','undone') if k in r2},done=bool(r2),restorable=left2)
    # 0.6.376: REV, Starting Point, Découverte über die weiteren Kennungen
    r3=get_state(c,'foreign_round_'+FOREIGN_ROUND3,None) or {}
    try:left3=c.execute('SELECT COUNT(*) FROM identity_retractions WHERE rule=?',('foreign_'+FOREIGN_ROUND3,)).fetchone()[0]
    except sqlite3.OperationalError:left3=0
    out['round3']=dict({k:r3[k] for k in ('retracted','by_name','undone') if k in r3},done=bool(r3),restorable=left3)
    # 0.6.383: Culture Pop, Kino+ und drei Filme bei ARTE; die fünf zusammengelegten Film-Paare
    r4=get_state(c,'foreign_round_'+FOREIGN_ROUND4,None) or {}
    try:left4=c.execute('SELECT COUNT(*) FROM identity_retractions WHERE rule IN (?,?)',('foreign_'+FOREIGN_ROUND4,'foreign_'+FOREIGN_ROUND4B)).fetchone()[0]
    except sqlite3.OperationalError:left4=0
    out['round4']=dict({k:r4[k] for k in ('retracted','by_name','skipped','undone') if k in r4},done=bool(r4),restorable=left4)
    r4b=get_state(c,'foreign_round_'+FOREIGN_ROUND4B,None) or {}   # 0.6.384: der Nachtrag zählt in derselben Zeile mit
    if r4b.get('retracted'):
        out['round4']['retracted']=int(out['round4'].get('retracted') or 0)+int(r4b['retracted'])
        out['round4']['by_name']=dict(out['round4'].get('by_name') or {},**(r4b.get('by_name') or {}))
    fp=get_state(c,FILM_PAIRS_MARK,None) or {}
    try:left_fp=c.execute('SELECT COUNT(*) FROM film_pair_merges').fetchone()[0]
    except sqlite3.OperationalError:left_fp=0
    out['pairs']=dict({k:fp[k] for k in ('merged','by_name','skipped','undone') if k in fp},done=bool(fp),restorable=left_fp)
    # 0.6.381: die acht gelösten Film-Einträge
    mf=get_state(c,MERGED_FILMS_MARK,None) or {}
    try:left_mf=c.execute('SELECT COUNT(*) FROM merged_film_splits').fetchone()[0]
    except sqlite3.OperationalError:left_mf=0
    out['merged']=dict({k:mf[k] for k in ('dissolved','offers','new_works','by_name','skipped','undone','too_many') if k in mf},done=bool(mf),restorable=left_mf)
    return out

def undo_foreign_identities(c,event=None,now=None,part=None):
    """Rücknahme des Laufs: jedes Werk bekommt Titel, Art, Kennung, Zustand und Genres von davor zurück (auch wenn es
    inzwischen neu erkannt wurde; von Hand bestätigte Werke bleiben), die Vorlagen kommen wieder. Der Merker bleibt, damit
    der Lauf nicht von selbst erneut startet. 0.6.348 (BEFUND-06347 H3): ``part`` 'series' nimmt nur den Serien-/Genre-Lauf
    von 0.6.338 zurück, 'films' nur die Filme von 0.6.347; ohne Angabe beides. Returns Anzahl Werke."""
    now=time.time() if now is None else now
    where={'films':" WHERE rule='foreign_film'",'series':" WHERE rule IN ('foreign','musical')",
           'round':" WHERE rule='"+FOREIGN_ROUND_RULE+"'",'round2':" WHERE rule='foreign_"+FOREIGN_ROUND2+"'",
           'round3':" WHERE rule='foreign_"+FOREIGN_ROUND3+"'",'round4':" WHERE rule IN ('foreign_"+FOREIGN_ROUND4+"','foreign_"+FOREIGN_ROUND4B+"')"}.get(part,'')   # 0.6.372: 'round2'   # 0.6.368: 'round' = die sechs Kennungen vom 10.12.
    try:rows=c.execute('SELECT work_id,before FROM identity_retractions'+where).fetchall()
    except sqlite3.OperationalError:return 0
    if not rows:return 0
    n=0;earlier=[]
    for wid,before in rows:
        b=json.loads(before)
        if part and b.get('earlier'):earlier.append((wid,*b['earlier']))   # 0.6.377: Eintrag eines früheren Laufs kommt zurück
        cur=c.execute('SELECT state FROM works WHERE id=?',(wid,)).fetchone()
        if not cur and 'offers' in b:
            # 0.6.384 (BEFUND-06383 H2): das Werk ging inzwischen in ein anderes über – wieder anlegen, seine Angebote von
            # damals zurückholen (ein von Hand bestätigtes Werk behält sie), den Verweis lösen, ein dabei geleertes Werk entfernen
            homes={}
            for oid in b['offers']:
                at=c.execute('SELECT o.work_id,w.state FROM offers o LEFT JOIN works w ON w.id=o.work_id WHERE o.id=?',(oid,)).fetchone()
                if at and at[0]!=wid and at[1]!='manual':homes[oid]=at[0]
            if not homes:continue
            c.execute('INSERT INTO works(id,title,kind,year,show_key,meta,state,updated,attempts,next_try,topic) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                      (wid,b['title'],b['kind'],b['year'],b['show_key'],b['meta'],b['state'],b.get('updated') or now,b.get('attempts') or 0,b.get('next_try') or 0,b.get('topic') or ''))
            for oid in homes:c.execute('UPDATE offers SET work_id=? WHERE id=?',(wid,oid))
            c.execute('DELETE FROM work_aliases WHERE old_id=?',(wid,))
            # 0.6.386 (BEFUND-06384 K1): Verweise, die vorher auf dieses Werk zeigten, zogen beim Überführen zum Zielwerk mit
            for old in b.get('aliases_in') or []:c.execute('UPDATE work_aliases SET new_id=? WHERE old_id=? AND new_id IN (%s)'%','.join('?'*len(set(homes.values()))),(wid,old,*sorted(set(homes.values()))))
            for other in sorted(set(homes.values())):
                if (c.execute('SELECT 1 FROM offers WHERE work_id=?',(other,)).fetchone()
                        or c.execute('SELECT 1 FROM downloaded_items WHERE identity=?',(other,)).fetchone()):continue
                for table in ('work_genres','film_hints','episode_queue'):c.execute('DELETE FROM '+table+' WHERE work_id=?',(other,))
                c.execute('DELETE FROM work_aliases WHERE new_id=?',(other,))
                c.execute("DELETE FROM works WHERE id=? AND state!='manual'",(other,))
            for g in b.get('genres') or []:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
            n+=1;continue
        if not cur or cur[0]=='manual':continue
        c.execute('UPDATE works SET title=?,kind=?,year=?,show_key=?,meta=?,state=?,attempts=?,next_try=? WHERE id=?',
                  (b['title'],b['kind'],b['year'],b['show_key'],b['meta'],b['state'],b.get('attempts') or 0,b.get('next_try') or 0,wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,))
        for g in b.get('genres') or []:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
        n+=1
    c.execute('DELETE FROM identity_retractions'+where)
    for wid,rule,before,at in earlier:c.execute('INSERT OR IGNORE INTO identity_retractions VALUES(?,?,?,?)',(wid,rule,before,at))
    if part in (None,'round') and get_state(c,'foreign_round_'+FOREIGN_ROUND,None):
        for topic,provider,ref,meta in get_state(c,'foreign_round_templates',[]) or []:
            c.execute('INSERT OR REPLACE INTO series_templates VALUES(?,?,?,?)',(topic,provider,ref,meta))
        set_state(c,'foreign_round_templates',[])
        done=get_state(c,'foreign_round_'+FOREIGN_ROUND,None) or {}
        set_state(c,'foreign_round_'+FOREIGN_ROUND,dict(done,undone=n,undone_at=now))
    if part in (None,'round2') and get_state(c,'foreign_round_'+FOREIGN_ROUND2,None):
        for topic,provider,ref,meta in get_state(c,'foreign_round_templates_'+FOREIGN_ROUND2,[]) or []:
            c.execute('INSERT OR REPLACE INTO series_templates VALUES(?,?,?,?)',(topic,provider,ref,meta))
        set_state(c,'foreign_round_templates_'+FOREIGN_ROUND2,[])
        done=get_state(c,'foreign_round_'+FOREIGN_ROUND2,None) or {}
        set_state(c,'foreign_round_'+FOREIGN_ROUND2,dict(done,undone=n,undone_at=now))
    if part in (None,'round3') and get_state(c,'foreign_round_'+FOREIGN_ROUND3,None):   # 0.6.376
        for topic,provider,ref,meta in get_state(c,'foreign_round_templates_'+FOREIGN_ROUND3,[]) or []:
            c.execute('INSERT OR REPLACE INTO series_templates VALUES(?,?,?,?)',(topic,provider,ref,meta))
        set_state(c,'foreign_round_templates_'+FOREIGN_ROUND3,[])
        done=get_state(c,'foreign_round_'+FOREIGN_ROUND3,None) or {}
        set_state(c,'foreign_round_'+FOREIGN_ROUND3,dict(done,undone=n,undone_at=now))
    if part in (None,'round4') and get_state(c,'foreign_round_'+FOREIGN_ROUND4,None):   # 0.6.383
        for topic,provider,ref,meta in get_state(c,'foreign_round_templates_'+FOREIGN_ROUND4,[]) or []:
            c.execute('INSERT OR REPLACE INTO series_templates VALUES(?,?,?,?)',(topic,provider,ref,meta))
        set_state(c,'foreign_round_templates_'+FOREIGN_ROUND4,[])
        done=get_state(c,'foreign_round_'+FOREIGN_ROUND4,None) or {}
        set_state(c,'foreign_round_'+FOREIGN_ROUND4,dict(done,undone=n,undone_at=now))
    if part in ('round','round2','round3','round4'):pass
    elif part!='films':
        for topic,provider,ref,meta in get_state(c,'foreign_identities_templates',[]) or []:
            c.execute('INSERT OR REPLACE INTO series_templates VALUES(?,?,?,?)',(topic,provider,ref,meta))
        set_state(c,'foreign_identities_templates',[])
        done=get_state(c,'foreign_identities_v06338',None) or {}
        set_state(c,'foreign_identities_v06338',dict(done,undone=n,undone_at=now))
    else:
        films=get_state(c,'foreign_films_v06347',None) or {}
        set_state(c,'foreign_films_v06347',dict(films,undone=n,undone_at=now))
    if event:event('catalog_foreign_identities_undone',works=n,part=part or 'all')
    return n

# 0.6.381 (Björn 11.12.2026 8:08, Entscheidungskarte „Ja, alle acht lösen“; PROBE-06380-SERIE-ALS-FILM und BEFUND-06380 mit
# Handprüfung am Mac): acht Film-Einträge tragen die Angebote mehrerer Folgen oder zweier Filme unter EINER Film-Kennung – fünf
# ARTE-Serien (alle Folgen als ein gleichnamiger Film), die ORF-Serie „The Team“, der NDR-Zweiteiler „Im Schatten der Macht“
# (fremder Film) und zwei ARD-Filme „Neu in unserer Familie“. Der Eintrag wird gelöst: jedes Angebot bekommt das Werk, das es
# beim Einlesen bekäme, und wird neu gesucht; der Film-Eintrag entfällt. Was davor war, steht in merged_film_splits
# (undo_merged_films). ``counted``: nur wenn JEDES Angebot des Werks eine Teilzählung „(n/N)“ trägt – ein echter Film unter
# derselben Kennung bleibt. Weitere Einträge nur nach Mac-Vorschau und Björns Ja.
MERGED_FILMS=(
    {'name':"Everything's Gonna Be Okay",'provider':'TMDB','reference':'528946','channels':('arte',),'counted':True},
    {'name':'Mum','provider':'TMDB','reference':'1594876','channels':('arte',),'counted':True},
    {'name':'Trigonometry','provider':'IMDb','reference':'tt14584606','channels':('arte',),'counted':True},
    {'name':'Canis familiaris','provider':'TMDB','reference':'537594','channels':('arte',),'counted':True},
    {'name':'Hungry','provider':'TMDB','reference':'1242855','channels':('arte',),'counted':True},
    {'name':'The Team','provider':'IMDb','reference':'tt5074648','channels':('orf',),'counted':True},
    {'name':'Im Schatten der Macht','provider':'IMDb','reference':'tt0091785','channels':('ndr',),'counted':True},
    {'name':'Neu in unserer Familie','provider':'IMDb','reference':'tt5201714','channels':('ard',),'counted':False},
)
MERGED_FILMS_MARK='merged_films_v06381'
MERGED_FILMS_MAX_OFFERS=600   # Sicherung: die Vorschau zählte 152 Angebote – bei einem Vielfachen nichts lösen, nur melden
MERGED_TABLE='CREATE TABLE IF NOT EXISTS merged_film_splits(work_id TEXT PRIMARY KEY,name TEXT,before TEXT,at REAL)'
MERGED_IMDB_PROVIDERS=('IMDb Offline','IMDb','OMDb')
def merged_film_entry(m):
    """Eintrag aus MERGED_FILMS, wenn ``m`` (Film) genau dessen Kennung als eigene Kennung trägt."""
    if not m or m.get('kind')!='movie':return None
    provider=str(m.get('provider') or '');ref=str(m.get('reference_id') or '')
    for f in MERGED_FILMS:
        if ref==f['reference'] and (provider in MERGED_IMDB_PROVIDERS if f['provider']=='IMDb' else provider==f['provider']):return f
    return None

def merged_film_plan(c):
    """Vorschau, nur lesen: ([{'work_id','name','offers':[(Angebot, Titel, Sender)]}], übersprungen). Ein Werk zählt nur, wenn
    es ein Film mit der Kennung eines Eintrags ist, nicht von Hand bestätigt wurde, ALLE Angebote vom Sender des Eintrags
    stammen, kein Download daran hängt und – bei ``counted`` – jedes Angebot eine Teilzählung „(n/N)“ trägt."""
    like=' OR '.join(["meta LIKE '%"+f['reference']+"%'" for f in MERGED_FILMS])
    out=[];skipped=0
    for row in c.execute("SELECT id,state,meta FROM works WHERE kind='movie' AND json_valid(meta) AND ("+like+") ORDER BY id").fetchall():
        try:m=json.loads(row['meta'] or '{}')
        except ValueError:continue
        f=merged_film_entry(m)
        if not f:continue
        offers=[]
        for oid,payload in c.execute('SELECT id,payload FROM offers WHERE work_id=? ORDER BY id',(row['id'],)).fetchall():
            try:p=json.loads(payload or '{}')
            except ValueError:p={}
            offers.append((oid,str(p.get('title') or ''),str(p.get('channel') or '')))
        if not offers:continue
        ok=(row['state']!='manual' and m.get('state')!='user_confirmed'
            and all(ch.strip().lower().startswith(f['channels']) for _,_,ch in offers)
            and (not f['counted'] or all(SERIES_PARTS.search(t) for _,t,_ in offers))
            and not c.execute('SELECT 1 FROM downloaded_items WHERE identity=?',(row['id'],)).fetchone())
        if not ok:skipped+=1;continue
        out.append({'work_id':row['id'],'name':f['name'],'offers':offers})
    return out,skipped

MERGED_FILMS_MARK2='merged_films_v06382'   # 0.6.382: „Neu in unserer Familie“ noch einmal, jetzt mit der Titel-Sperre
MERGED_FILMS_AGAIN=('Neu in unserer Familie',)
def dissolve_merged_films(c,event=None,now=None,mark=None,names=None):
    """Einmal (Merker merged_films_v06381): die Film-Einträge aus merged_film_plan lösen. Jedes Angebot zieht in das Werk, das
    ingest ihm heute gäbe (identity aus dem Angebot; ein neues Werk startet wie frisch eingelesen und wird gesucht), der
    geleerte Film-Eintrag und die Verweise alter Werk-Kennungen auf ihn entfallen. Returns Zahl gelöster Einträge."""
    # 0.6.382: ``mark``/``names`` – ein weiterer Lauf nur für die genannten Einträge unter eigenem Merker. Auf einem Gerät, das
    # 0.6.381 nie gestartet hat, löst der erste Lauf alle acht und der zweite findet nichts mehr.
    mark=mark or MERGED_FILMS_MARK
    if get_state(c,mark,False):return 0
    now=time.time() if now is None else now
    c.execute(MERGED_TABLE)
    plan,skipped=merged_film_plan(c)
    if names is not None:plan=[p for p in plan if p['name'] in names];skipped=0
    total=sum(len(p['offers']) for p in plan)
    if total>MERGED_FILMS_MAX_OFFERS:
        set_state(c,mark,{'dissolved':0,'too_many':total,'skipped':skipped,'at':now})
        if event:event('catalog_merged_films_skipped',offers=total,limit=MERGED_FILMS_MAX_OFFERS)
        return 0
    by={};moved=made=0;families={}
    for p in plan:
        wid=p['work_id']
        work=c.execute('SELECT * FROM works WHERE id=?',(wid,)).fetchone()
        if not work:continue
        before={'work':{k:work[k] for k in work.keys()},
                'genres':[g for (g,) in c.execute('SELECT genre FROM work_genres WHERE work_id=? ORDER BY genre',(wid,))],
                'aliases':[[a,b] for a,b in c.execute('SELECT old_id,new_id FROM work_aliases WHERE new_id=? ORDER BY old_id',(wid,))],
                'offers':[],'created':[]}
        c.execute('DELETE FROM work_aliases WHERE new_id=?',(wid,))
        for oid,_,_ in p['offers']:
            row=json.loads(c.execute('SELECT payload FROM offers WHERE id=?',(oid,)).fetchone()[0]);row['_id']=oid
            m,template=origin_meta(c,row,families)
            new=identity(row,m)
            if new==wid:continue
            cur=c.execute('INSERT OR IGNORE INTO works(id,title,kind,year,show_key,meta,updated,topic) VALUES(?,?,?,?,?,?,?,?)',
                          (new,m['title'],m['kind'],m.get('year'),showkey(m),json.dumps(m),now,row.get('topic','')))
            if cur.rowcount:
                update_film_hint(c,new,m,row)
                if m.get('video_role'):c.execute("UPDATE works SET state='format' WHERE id=?",(new,))
                elif template:c.execute("UPDATE works SET state='identified' WHERE id=?",(new,))
                for genre in m['genres']:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(new,genre))
                before['created'].append(new);made+=1
            c.execute('UPDATE offers SET work_id=? WHERE id=? AND work_id=?',(new,oid,wid))
            before['offers'].append(oid);moved+=1
        if not c.execute('SELECT 1 FROM offers WHERE work_id=?',(wid,)).fetchone():
            for table in ('work_genres','film_hints','episode_queue'):c.execute('DELETE FROM '+table+' WHERE work_id=?',(wid,))
            c.execute('DELETE FROM works WHERE id=?',(wid,))
        earlier=c.execute('SELECT before FROM merged_film_splits WHERE work_id=?',(wid,)).fetchone()
        if earlier:
            # derselbe Eintrag war schon einmal gelöst und fiel wieder zusammen: der Stand von damals bleibt der Stand „davor“
            first=json.loads(earlier[0]);first['created']=sorted(set(first.get('created') or [])|set(before['created']))
            first['offers']=sorted(set(first.get('offers') or [])|set(before['offers']));before=first
        c.execute('INSERT OR REPLACE INTO merged_film_splits VALUES(?,?,?,?)',(wid,p['name'],json.dumps(before),now))
        by[p['name']]=by.get(p['name'],0)+1
    n=sum(by.values())
    set_state(c,mark,{'dissolved':n,'offers':moved,'new_works':made,'by_name':by,'skipped':skipped,'at':now})
    if event and (n or skipped):event('catalog_merged_films_dissolved',mark=mark,works=n,offers=moved,new_works=made,by_name=by,skipped=skipped)
    return n

def undo_merged_films(c,event=None,now=None):
    """Rücknahme: der Film-Eintrag kommt mit allen Spalten und Genres von davor zurück, seine Angebote ziehen wieder zu ihm
    (auch wenn sie inzwischen neu erkannt wurden; ein von Hand bestätigtes Werk behält seine Angebote), dabei geleerte Werke
    entfallen, die Verweise alter Werk-Kennungen kommen wieder. Der Merker bleibt. Returns Zahl wiederhergestellter Einträge."""
    now=time.time() if now is None else now
    try:rows=c.execute('SELECT work_id,before FROM merged_film_splits ORDER BY work_id').fetchall()
    except sqlite3.OperationalError:return 0
    if not rows:return 0
    n=0
    for wid,before in rows:
        b=json.loads(before);cols=list(b['work'])
        cur=c.execute('SELECT state FROM works WHERE id=?',(wid,)).fetchone()
        if not (cur and cur[0]=='manual'):
            c.execute('INSERT OR REPLACE INTO works(%s) VALUES(%s)'%(','.join(cols),','.join('?'*len(cols))),[b['work'][k] for k in cols])
            c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,))
            for g in b.get('genres') or []:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
        left=set()
        for oid in b.get('offers') or []:
            at=c.execute('SELECT o.work_id,w.state FROM offers o LEFT JOIN works w ON w.id=o.work_id WHERE o.id=?',(oid,)).fetchone()
            if not at or at[0]==wid or at[1]=='manual':continue
            c.execute('UPDATE offers SET work_id=? WHERE id=?',(wid,oid));left.add(at[0])
        for other in sorted(left|set(b.get('created') or [])):   # auch ein vom Lauf angelegtes Werk, das inzwischen leer ist
            if (c.execute('SELECT 1 FROM offers WHERE work_id=?',(other,)).fetchone()
                    or c.execute('SELECT 1 FROM downloaded_items WHERE identity=?',(other,)).fetchone()):continue
            for table in ('work_genres','film_hints','episode_queue'):c.execute('DELETE FROM '+table+' WHERE work_id=?',(other,))
            c.execute('DELETE FROM work_aliases WHERE new_id=?',(other,))
            c.execute("DELETE FROM works WHERE id=? AND state!='manual'",(other,))
        for old,new in b.get('aliases') or []:c.execute('INSERT OR REPLACE INTO work_aliases VALUES(?,?)',(old,new))
        n+=1
    c.execute('DELETE FROM merged_film_splits')
    done=get_state(c,MERGED_FILMS_MARK,None) or {}
    set_state(c,MERGED_FILMS_MARK,dict(done,undone=n,undone_at=now))
    if event:event('catalog_merged_films_undone',works=n)
    return n

# 0.6.383 (Björn 11.12.2026 9:23, Entscheidungskarte „Ja, beides“; BEFUND-06357 H1, PROBE-06383-VIERZEHN): derselbe Film liegt
# in zwei Einträgen – einer über die IMDb-Nummer, einer über die TMDB-Kennung, die dieselbe IMDb-Nummer als Beigabe trägt.
# save_metadata legt sie nicht zusammen (canonical bildet die Zielkennung aus Anbieter und Kennung). Diese fünf Paare werden
# einmal zusammengelegt; es bleibt der von Hand bestätigte Eintrag („Der Grüffelo“, mit Download), sonst wie bei
# _merge_confirmed_movie. Die frühere Werk-Kennung verweist danach auf den bleibenden Eintrag (work_aliases), neue Angebote
# desselben Films kommen so von selbst dorthin. Der Stand davor steht in film_pair_merges (undo_film_pairs).
FILM_PAIRS=(
    {'name':'The Beatles: Eight Days a Week','imdb':'tt2531318','tmdb':'391698'},
    {'name':'Sturm auf das Kapitol','imdb':'tt15520020','tmdb':'879535'},
    {'name':'Darling Companion','imdb':'tt1730687','tmdb':'89325'},
    {'name':'Das falsche Versprechen vom Aufstieg','imdb':'tt35673141','tmdb':'1430184'},
    {'name':'Der Grüffelo','imdb':'tt1461418','tmdb':'28118'},
)
FILM_PAIRS_MARK='film_pairs_v06383'
FILM_PAIRS_TABLE='CREATE TABLE IF NOT EXISTS film_pair_merges(work_id TEXT PRIMARY KEY,name TEXT,before TEXT,at REAL)'
def film_pair_plan(c):
    """Vorschau, nur lesen: ([(Name, IMDb-Werk, TMDB-Werk)], übersprungen). Ein Paar zählt nur, wenn es je GENAU EIN Film-Werk
    mit der IMDb-Nummer als Kennung und mit der TMDB-Kennung samt derselben IMDb-Nummer als Beigabe gibt, beide erkannt
    (matched/manual/identified) und nicht beide von Hand bestätigt."""
    out=[];skipped=0
    for f in FILM_PAIRS:
        a=[];b=[]
        for row in c.execute("SELECT id,state,meta FROM works WHERE kind='movie' AND state IN ('matched','manual','identified') AND json_valid(meta) AND meta LIKE ? ORDER BY id",('%'+f['imdb']+'%',)).fetchall():
            try:m=json.loads(row['meta'] or '{}')
            except ValueError:continue
            provider=str(m.get('provider') or '');ref=str(m.get('reference_id') or '')
            if provider in MERGED_IMDB_PROVIDERS and ref==f['imdb']:a.append(row)
            elif provider=='TMDB' and ref==f['tmdb'] and str(m.get('imdb_id') or '')==f['imdb']:b.append(row)
        if not a and not b or (a and not b) or (b and not a):continue
        if len(a)!=1 or len(b)!=1 or (a[0]['state']=='manual' and b[0]['state']=='manual'):skipped+=1;continue
        out.append((f['name'],a[0]['id'],b[0]['id']))
    return out,skipped

def _pair_side(c,wid):
    row=c.execute('SELECT * FROM works WHERE id=?',(wid,)).fetchone()
    return {'work':{k:row[k] for k in row.keys()},
            'genres':[g for (g,) in c.execute('SELECT genre FROM work_genres WHERE work_id=? ORDER BY genre',(wid,))],
            'offers':[o for (o,) in c.execute('SELECT id FROM offers WHERE work_id=? ORDER BY id',(wid,))],
            'aliases':[[a,b] for a,b in c.execute('SELECT old_id,new_id FROM work_aliases WHERE new_id=? OR old_id=? ORDER BY old_id',(wid,wid))],
            'downloads':[list(r) for r in c.execute('SELECT identity,path,finished FROM downloaded_items WHERE identity=?',(wid,))]}

def merge_film_pairs(c,event=None,now=None):
    """Einmal (Merker film_pairs_v06383). Returns Zahl zusammengelegter Paare."""
    if get_state(c,FILM_PAIRS_MARK,False):return 0
    now=time.time() if now is None else now
    c.execute(FILM_PAIRS_TABLE)
    plan,skipped=film_pair_plan(c);by={}
    for name,a,b in plan:
        sides=[_pair_side(c,a),_pair_side(c,b)]
        ev=[{'row':c.execute('SELECT * FROM works WHERE id=?',(w,)).fetchone()} for w in (a,b)]
        for e in ev:e['meta']=json.loads(e['row']['meta'] or '{}')
        target=_merge_confirmed_movie(c,ev[0],ev[1])
        c.execute('INSERT OR REPLACE INTO film_pair_merges VALUES(?,?,?,?)',(target,name,json.dumps({'sides':sides,'gone':b if target==a else a}),now))
        by[name]=1
    set_state(c,FILM_PAIRS_MARK,{'merged':len(by),'by_name':by,'skipped':skipped,'at':now})
    if event and (by or skipped):event('catalog_film_pairs_merged',works=len(by),by_name=by,skipped=skipped)
    return len(by)

def undo_film_pairs(c,event=None,now=None):
    """Rücknahme: beide Einträge stehen wieder da wie davor (alle Spalten, Genres, Angebote, Verweise alter Werk-Kennungen,
    Download-Vermerke). Angebote, die erst nach dem Zusammenlegen dazukamen, bleiben beim bleibenden Eintrag. Der Merker
    bleibt. Returns Zahl wiederhergestellter Paare."""
    now=time.time() if now is None else now
    try:rows=c.execute('SELECT work_id,before FROM film_pair_merges ORDER BY work_id').fetchall()
    except sqlite3.OperationalError:return 0
    if not rows:return 0
    n=0
    for target,before in rows:
        b=json.loads(before);ids=[s['work']['id'] for s in b['sides']]
        c.execute('DELETE FROM work_aliases WHERE old_id=? AND new_id=?',(b['gone'],target))
        for s in b['sides']:
            wid=s['work']['id'];cols=list(s['work'])
            c.execute('INSERT OR REPLACE INTO works(%s) VALUES(%s)'%(','.join(cols),','.join('?'*len(cols))),[s['work'][k] for k in cols])
            c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,))
            for g in s['genres']:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
            for oid in s['offers']:c.execute('UPDATE offers SET work_id=? WHERE id=? AND work_id IN (?,?)',(wid,oid,ids[0],ids[1]))
            for old,new in s['aliases']:c.execute('INSERT OR REPLACE INTO work_aliases VALUES(?,?)',(old,new))
            c.execute('DELETE FROM downloaded_items WHERE identity=?',(wid,))
            for row in s['downloads']:c.execute('INSERT OR REPLACE INTO downloaded_items VALUES(?,?,?)',row)
        n+=1
    c.execute('DELETE FROM film_pair_merges')
    done=get_state(c,FILM_PAIRS_MARK,None) or {}
    set_state(c,FILM_PAIRS_MARK,dict(done,undone=n,undone_at=now))
    if event:event('catalog_film_pairs_undone',works=n)
    return n

# 0.6.350 (Mac-Probe PROBE-06350-ARTE-FASSUNGEN mit Handprüfung, 10.12.2026): ARTE führt dieselbe Sendung je Sprache als
# eigenes Angebot (ARTE.DE/.FR/.EN/.ES/.IT/.PL) mit derselben Programmnummer in der Adresse („…/videos/123456-000-A/…“; die
# letzten drei Ziffern sind die Folge). 153 Nummern/198 offene Werke hatten eine erkannte Schwesterfassung, 40 von 40
# Beispielen dieselbe Sendung, auf die Minute gleich lang. Die offene Fassung übernimmt die Kennung der erkannten – nur wenn
# alle erkannten Fassungen dieser Nummer dieselbe Kennung tragen, die Längen übereinstimmen und das offene Werk nur Angebote
# dieser Nummer hat. Eine Reihen-Kennung an einer Nummer „-000“ ohne bestätigte Folge wird nicht weitergegeben (Fehlmuster der
# Probe: „Culture Pop“/„Kino+“ an Spielfilmen).
ARTE_NUMBER=re.compile(r'(?<!\d)(\d{6}-\d{3})-[A-Z]\b')
ARTE_SIBLING_REASON='Kennung der ARTE-Sprachfassung mit gleicher Programmnummer übernommen'
ARTE_SIBLING_PROVIDERS=('TVDB','TMDB','IMDb Offline','IMDb','OMDb')
ARTE_SIBLING_SLACK=(120,.03)
def arte_number(offer):
    m=ARTE_NUMBER.search(str((offer or {}).get('url_website') or ''))
    return m.group(1) if m else ''

def arte_sibling_plan(c):
    """Read only. {'adopt':[(offenes Werk, erkanntes Werk, Programmnummer)], 'clash':n, 'length':n, 'mixed':n, 'reihe':n}."""
    by={};seen=collections.Counter()
    for wid,payload in c.execute("""SELECT work_id,payload FROM offers WHERE active=1 AND json_valid(payload)
            AND lower(json_extract(payload,'$.channel')) LIKE 'arte%'"""):
        try:o=json.loads(payload)
        except ValueError:continue
        number=arte_number(o)
        if not number:continue
        seen[(wid,number)]+=1
        try:length=int(o.get('duration') or 0)
        except (TypeError,ValueError):length=0
        by.setdefault(number,{}).setdefault(wid,[str(o.get('channel') or ''),length,str(o.get('title') or '')])
    out={'adopt':[],'clash':0,'length':0,'mixed':0,'reihe':0}
    for number,works in by.items():
        if len(works)<2:continue
        rows={}
        for wid in works:
            row=c.execute('SELECT id,kind,state,meta FROM works WHERE id=?',(wid,)).fetchone()
            if not row:continue
            try:m=json.loads(row['meta'] or '{}')
            except ValueError:continue
            rows[wid]=(row['state'],m)
        open_ids=[w for w,(state,m) in rows.items() if state in ('review','retry') and m.get('state')!='user_confirmed' and not m.get('scan_requested')]
        if not open_ids:continue
        donors=[w for w,(state,m) in rows.items() if state in ('identified','matched','manual') and m.get('reference_id')
                and m.get('provider') in ARTE_SIBLING_PROVIDERS and m.get('kind') in ('movie','series')]
        if not donors:continue
        keys={(rows[w][1].get('kind'),rows[w][1].get('provider'),str(rows[w][1].get('reference_id')),rows[w][1].get('season'),rows[w][1].get('episode')) for w in donors}
        if len(keys)>1:out['clash']+=len(open_ids);continue
        donor=sorted(donors,key=lambda w:({'manual':0,'matched':1}.get(rows[w][0],2),w))[0];dm=rows[donor][1]
        if dm['kind']=='series' and number.endswith('-000') and not dm.get('episode_verified'):out['reihe']+=len(open_ids);continue
        for wid in open_ids:
            if c.execute('SELECT COUNT(*) FROM offers WHERE work_id=? AND active=1',(wid,)).fetchone()[0]!=seen[(wid,number)]:out['mixed']+=1;continue
            a,b=works[wid][1],works[donor][1]
            if not a or not b or abs(a-b)>max(ARTE_SIBLING_SLACK[0],ARTE_SIBLING_SLACK[1]*max(a,b)):out['length']+=1;continue
            if foreign_identity(dm,works[wid][0],works[wid][2]):continue
            # 0.6.382 (BEFUND-06381 H2: „Hungry - Stagione 2 (6/6)“ bekam von der deutschen Fassung den Film „Hungry Heart“):
            # zählt der Sender Teil n von N ab drei Teilen, ist das eine Serienfolge – keine Film-Kennung vom Geschwister
            parts=SERIES_PARTS.search(works[wid][2])
            if dm['kind']=='movie' and parts and int(parts.group(2))>=COUNTED_PARTS_MIN:out['counted']=out.get('counted',0)+1;continue
            out['adopt'].append((wid,donor,number))
    return out

def adopt_arte_siblings(c,event=None,plan=None):
    """Die offenen Sprachfassungen aus arte_sibling_plan bekommen die Kennung ihrer erkannten Schwester (save_metadata: gleiche
    Filme/Folgen werden wie sonst zu einem Werk). Returns Anzahl."""
    plan=arte_sibling_plan(c) if plan is None else plan
    n=0;samples=[]
    for wid,donor,number in plan['adopt']:
        row=c.execute('SELECT state,meta,title,show_key,kind FROM works WHERE id=?',(donor,)).fetchone()
        mine=c.execute('SELECT state,title FROM works WHERE id=?',(wid,)).fetchone()
        if not row or not mine or mine['state'] not in ('review','retry') or row['state'] not in ('identified','matched','manual'):continue
        m={k:v for k,v in json.loads(row['meta']).items() if k not in ('suggestions','metadata_warnings','scan_requested')}
        if m.get('state')=='user_confirmed':m['state']='auto_matched'
        m['reason']=ARTE_SIBLING_REASON;m['arte_sibling']=number
        dest=save_metadata(c,wid,m,'identified' if row['state']=='identified' else 'matched')
        if row['kind']=='series' and row['show_key'] and dest:
            # 0.6.351 (BEFUND-06350 H1, „Agree to Disagree!“): save_metadata rechnet den Reihenschlüssel aus der Kennung neu –
            # die Reihe des erkannten Werks kann (Schreibweise, Jahr) unter einem anderen Schlüssel stehen; dann entstand eine
            # zweite Kachel mit einer Folge. Reihenschlüssel und Titel des erkannten Werks behalten.
            c.execute("UPDATE works SET show_key=?,title=? WHERE id=? AND kind='series'",(row['show_key'],row['title'],dest))
        n+=1
        if len(samples)<10:samples.append([str(mine['title'] or '')[:50],str(m.get('title') or '')[:50]])
    if event and n:event('catalog_arte_siblings_adopted',works=n,clash=plan['clash'],length=plan['length'],mixed=plan['mixed'],reihe=plan['reihe'],samples=samples)
    return n

# 0.6.353 (Mac-Probe PROBE-06352-OFFENE-GRUENDE, Handprüfung: Filme mit einzigem Einwand „Titel nicht eindeutig genug“ waren
# 8 von 12 derselbe Film, nur anders geschrieben – „Filmstunde 23“/„Filmstunde_23“, „Mädchen aus dem Regenwald“/„Das Mädchen
# …“, „Postcard Killings“/„The Postcard Killings“, „Rock & Roll“/„Rock’n’Roll“, „Largo Winch: Die Burma Verschwörung“/„Largo
# Winch II – Die Burma-Verschwörung“, „Der Schimpansen-Komplex“/„… 2014“). Gleich geschrieben heißt: nach Kleinschreibung,
# ohne Satzzeichen, ohne führenden Artikel und ohne „und/&/’n’“ dieselben Wörter; zusätzlich darf genau eine Seite eine
# Fortsetzungszahl (2–9, II–X) tragen, wenn mindestens drei Wörter übrig sind, und der Datenbanktitel sein eigenes Jahr.
# Nur für genau einen Film mit Laufzeitbeleg und Jahr, und nur wenn kein anderer Film schon eindeutig heißt.
SPELLING_AND=re.compile(r"(?i)\s*(?:[’'`´]n[’'`´]|&|\bund\b|\band\b|\bet\b)\s*")
SPELLING_ARTICLES=frozenset(('der','die','das','the','le','la','les'))
SPELLING_SEQUEL=frozenset(('2','3','4','5','6','7','8','9','ii','iii','iv','v','vi','vii','viii','ix','x'))
SPELLING_RANGE=(.85,.985)
def spelling_words(title):
    words=re.findall(r'\w+',SPELLING_AND.sub(' ',str(title or '').casefold().replace('_',' ')))
    return words[1:] if len(words)>1 and words[0] in SPELLING_ARTICLES else words

def same_spelling(a,b,year=None):
    """True, wenn zwei Titel bis auf Schreibweise dieselben Wörter haben (siehe oben). ``year``: Jahr des Datenbanktitels ``b``."""
    x,y=spelling_words(a),spelling_words(b)
    if year and len(y)>1 and y[-1]==str(year) and (not x or x[-1]!=str(year)):y=y[:-1]
    if not x or not y:return False
    if x==y:return True
    for long,short in ((x,y),(y,x)):
        if len(long)==len(short)+1 and len(short)>=3:
            for i,w in enumerate(long):
                if w in SPELLING_SEQUEL and long[:i]+long[i+1:]==short and not any(t in SPELLING_SEQUEL for t in short):return True
    return False

def spelling_explained(meta,source,rows):
    """``rows``; genau ein Film-Kandidat, der nur anders geschrieben ist, bekommt ``title_spelling`` (matching.issues lässt
    dann den Einwand „Titel nicht eindeutig genug“ fallen). Sonst unverändert."""
    import metadata
    meta=meta or {};source=source or {}
    if meta.get('kind') not in ('movie','unknown'):return rows
    query=metadata.query_title(str(source.get('title') or meta.get('title') or ''))
    if not query:return rows
    found={}
    for i,c in enumerate(rows):
        if c.get('kind')!='movie':continue
        try:similarity=float(c.get('similarity') or 0)
        except (TypeError,ValueError):continue
        if similarity>=SPELLING_RANGE[1]:return rows          # ein anderer Film heißt schon eindeutig so
        if similarity<SPELLING_RANGE[0] or c.get('runtime_agrees') is not True or not c.get('year') or c.get('title_part'):continue
        if same_spelling(query,c.get('title'),c.get('year')):found.setdefault((str(c.get('provider')),str(c.get('reference_id'))),[]).append(i)
    if len(found)!=1:return rows
    out=list(rows)
    for i in next(iter(found.values())):out[i]=dict(out[i],title_spelling=True)
    return out

def spelling_works(c):
    """0.6.353: offene Film-/unbekannte Werke mit aktivem Angebot, deren gespeicherte Vorschläge die Regel spelling_explained
    erfüllen würden – einmal neu suchen. Nichts wird zugeordnet."""
    out=[]
    for wid,meta in c.execute("""SELECT id,meta FROM works WHERE kind IN ('movie','unknown') AND state IN ('review','retry')
            AND json_valid(meta) AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0 AND meta LIKE '%"suggestions"%'
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=works.id AND o.active=1)""").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        rows=[x for x in m.get('suggestions') or [] if isinstance(x,dict)]
        if not rows:continue
        source=best_source(c,wid) or {}
        if any(r.get('title_spelling') for r in spelling_explained({k:v for k,v in m.items() if k!='suggestions'},source,rows)):out.append(wid)
    return out

def contradicted_rival_works(c):
    """0.6.358 (BEFUND-06357): offene Film-/unbekannte Werke mit aktivem Angebot, die ein gespeicherter Rivale mit
    widersprechender Laufzeit festhielt (unanswered_rivals vor 0.6.357) – einmal neu suchen. Nichts wird zugeordnet."""
    out=[]
    for wid,meta in c.execute("""SELECT id,meta FROM works WHERE kind IN ('movie','unknown') AND state IN ('review','retry')
            AND json_valid(meta) AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0 AND meta LIKE '%"unanswered_rival"%'
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=works.id AND o.active=1)""").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        if any(isinstance(s,dict) and s.get('unanswered_rival') and (s.get('runtime_mismatch') or 'Laufzeit widersprüchlich' in (s.get('plausibility_issues') or []))
               for s in m.get('suggestions') or []):out.append(wid)
    return out

REIHE_DOT=re.compile(r'\s+·\s+')
REIHE_ANY_SPLIT=re.compile(r'\s+[–|·-]\s*|\s*[–|·]\s+|:\s+|\s+I\s+')
def reihe_topic_rest(name,topic):
    """0.6.363 (PROBE-06363-PORTALREIHE: „Mörderische Seiten | Brokenwood – Mord in Neuseeland: Mörderische Seiten“, „Ewig Dein I
    Wolfsland“ (großes I statt |), „Mord im Revier – Die tote Braut | Ein Ruhrpott-Krimi“): (Reihen-Namen, Folgetitel), wenn
    der Titel nach Abzug aller Teile, die Stücke des Sendungsnamens sind, genau EINEN Teil übrig lässt; sonst None."""
    tk=' '+key(topic)+' '
    parts=[x.strip() for x in REIHE_ANY_SPLIT.split(name) if x.strip()]
    own=[];rest=[]
    for part in parts:
        pk=key(part)
        if not pk:continue
        if ' '+pk+' ' in tk:
            if part not in own:own.append(part)
        elif pk not in [key(r) for r in rest]:rest.append(part)
    if not own or len(rest)!=1 or len(rest[0])<3:return None
    names=[]
    for n in [topic]+reihe_names(topic)+own:
        if len(n)>=4 and n not in names:names.append(n)
    return names,rest[0]
# 0.6.377 (PROBE-06376-REIHENFILME-PORTAL: „Kinderlieb (1991)“, „Duisburg Ruhrort (1981)“ unter Sendung „Tatort Schimanski |
# restauriert in HD“ = Tatort-Folgen 250 und 126; „Herz ist Gold“ unter „Komödienstadel“ = „Der Komödienstadel“ Folge 111):
# die Sendung heißt etwas anders als die Reihe der Filmdatenbank. Nur für den Fall „Titel nennt keine Reihe“: Rubrikzusatz
# hinter „|“ weg, Reihe auch mit Artikel; und nur wenn der Titel selbst ein Jahr „(1991)“ trägt, auch das erste Wort einer
# zweiwortigen Sendung („Tatort“). Es bleibt beim Beleg: genau eine Folge mit genau diesem Titel und passender Laufzeit.
REIHE_TITLE_YEAR=re.compile(r'\s*\((?:19|20)\d{2}\)\s*$')
def reihe_sendung_names(topic,dated=False):
    base=str(topic or '').split(' | ')[0].strip()
    out=[]
    for n in reihe_names(base):
        if n not in out:out.append(n)
        if not re.match(r'(?i)(?:der|die|das|ein|eine|the)\s',n) and ' ' not in n:
            for article in ('Der','Die','Das'):
                if article+' '+n not in out:out.append(article+' '+n)
    words=base.split()
    if dated and len(words)==2 and len(words[0])>=5 and words[0] not in out:out.append(words[0])
    return out

def reihe_title_pairs(title,topic=None):
    """0.6.355: (Reihe, Folge) pairs for metadata.film_reihe_title_candidates – from the title, else the Sendung as Reihe.
    0.6.359 (PROBE-06359-OFFENE-TITEL: „Junge Liebe · Der Ranger (5)“ unter Sendung „Der Ranger - Paradies Heimat“,
    „Gefährliche Lügen – Die Diplomatin in Rom“ unter „Die Diplomatin“): „·“ trennt wie ein Gedankenstrich, und die Sendung
    ist zusätzlich Reihe für jeden Titelteil, der nicht selbst (ein Stück von) ihr Name ist."""
    import metadata
    raw=metadata.query_title(title or '')
    name=REIHE_DOT.sub(' – ',raw);topic=str(topic or '').strip()
    pairs=reihe_pairs(name)
    if not topic or not name or metadata.generic_topic(topic) or key(topic) in FORMAT_GENERIC:return pairs
    tk=key(topic)
    rest=reihe_topic_rest(raw,topic)      # 0.6.363
    extra=[(n,rest[1]) for n in rest[0]] if rest else []
    if not pairs:
        if extra or tk==key(name):return extra
        bare=REIHE_TITLE_YEAR.sub('',name).strip() or name   # 0.6.377
        out=[(n,name) for n in reihe_names(topic)]
        for n in reihe_sendung_names(topic,dated=bare!=name):
            for ep in (name,bare):
                if (n,ep) not in out and key(n)!=key(ep):out.append((n,ep))
        return out
    parts=[x.strip() for x in REIHE_SPLIT.split(name) if x.strip()]
    if len(parts)==2:
        for part in parts:
            pk=key(part)
            if not pk or pk==tk or tk.startswith(pk+' ') or pk.startswith(tk+' '):continue
            for n in [topic]+reihe_names(topic):
                if (n,part) not in pairs:pairs.append((n,part))
    return pairs+[p for p in extra if p not in pairs]

def reihe_sendung_works(c):
    """0.6.377: offene Film-/unbekannte Werke ab 40 min mit aktivem Angebot, deren Titel keine Reihe nennt und deren Sendung
    erst mit reihe_sendung_names eine weitere Lesart bekommt (Artikel, Rubrikzusatz, erstes Wort bei Jahr im Titel) – einmal
    neu suchen. Nichts wird zugeordnet."""
    import metadata
    out=[]
    for wid,title,meta in c.execute("""SELECT id,title,meta FROM works WHERE kind IN ('movie','unknown') AND state IN ('review','retry')
            AND json_valid(meta) AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=works.id AND o.active=1)""").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        source=best_source(c,wid) or {}
        topic=str(source.get('topic') or '').strip()
        if not topic or metadata.generic_topic(topic) or key(topic) in FORMAT_GENERIC:continue
        try:
            if float(source.get('duration') or 0)<40*60:continue
        except (TypeError,ValueError):continue
        name=REIHE_DOT.sub(' – ',metadata.query_title(m.get('title') or title or ''))
        if not name or reihe_pairs(name) or key(topic)==key(name):continue
        dated=bool(REIHE_TITLE_YEAR.search(name))
        if dated or set(reihe_sendung_names(topic))-set(reihe_names(topic)):out.append(wid)
    return out

def reihe_title_works(c,series=False):
    """0.6.354: offene Film-/unbekannte Werke ab 40 min mit aktivem Angebot, Titel „Folge – Reihe“ / „Reihe: Folge“ oder
    Sendungsnamen – einmal neu suchen; 0.6.356: auch mit IMDb-Film als Vorschlag (ein fremder Folgetitel-Film stand im Weg) (metadata.film_reihe_title_candidates). Nichts wird zugeordnet."""
    # 0.6.371 (BEFUND-06370: neu gesuchte Serienwerke fanden ohne Netz die IMDb-Serie des Themas, daraus wurde eine Vorlage
    # und 441 erkannte Werke wechselten die Kennung – Weltspiegel, Literaturclub): Serienwerke werden NICHT neu gesucht.
    # ``series=True`` nennt sie getrennt, für den reinen Beleg-Durchgang (Service.prove_reihe_series).
    out=[]
    for wid,title,meta,kind in c.execute("""SELECT id,title,meta,kind FROM works WHERE kind IN ('movie','unknown','series') AND state IN ('review','retry')
            AND json_valid(meta) AND COALESCE(json_extract(meta,'$.scan_requested'),0)=0
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=works.id AND o.active=1)""").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:continue
        if (kind=='series')!=bool(series):continue
        source=best_source(c,wid) or {}
        # 0.6.369: Serienwerke nach ihrem Angebotstitel (im Werk steht das Thema), dreiteilige Titel auch ohne Reihen-Thema
        name=source.get('title') if kind=='series' else (m.get('title') or title)
        if kind=='series':
            # 0.6.370 (BEFUND-06369: 3.074 Werke neu gesucht, 1.731 von „prüfen“ auf „später erneut“): nur Titel, die selbst
            # eine Reihe nennen, die nicht das Thema ist – nur dort kann der Beleg greifen
            import metadata
            shown=REIHE_DOT.sub(' – ',metadata.query_title(str(name or '')) or '')
            if not any(key(s)!=key(source.get('topic')) for s,_ in reihe_pairs(shown)) and len(REIHE_SPLIT.split(shown))!=3:continue
        elif not reihe_title_pairs(name,source.get('topic')) and len(REIHE_SPLIT.split(str(name or '')))!=3:continue
        try:
            if float(source.get('duration') or 0)<(40 if kind=='movie' else 20)*60:continue   # 0.6.365: unbekannt ab 20 min
        except (TypeError,ValueError):continue
        out.append(wid)
    return out

def with_active_offer(c,ids):
    """0.6.348: die Werke aus ``ids`` (Reihenfolge bleibt), die ein aktives Angebot haben."""
    ids=list(ids);have=set()
    for i in range(0,len(ids),500):
        part=ids[i:i+500]
        have.update(w for (w,) in c.execute('SELECT DISTINCT work_id FROM offers WHERE active=1 AND work_id IN (%s)'%','.join('?'*len(part)),part))
    return [w for w in ids if w in have]

def heal_stranded_pending(c,now=None):
    """0.6.348 (BEFUND-06347 H2): Werke „pending“ mit negativem next_try (so reihen nur die einmaligen Neu-Suchen und
    Rücknahmen ein) und ohne aktives Angebot holt die Identitätssuche nie ab. Zurück nach „prüfen“ (gespeicherte Vorschläge)
    bzw. „später erneut“; sonst ändert sich nichts am Werk. Returns Anzahl."""
    now=time.time() if now is None else now
    n=0
    for wid,meta in c.execute("""SELECT id,meta FROM works WHERE state='pending' AND next_try<0
            AND NOT EXISTS(SELECT 1 FROM offers o WHERE o.work_id=works.id AND o.active=1)""").fetchall():
        try:m=json.loads(meta or '{}')
        except ValueError:m={}
        c.execute('UPDATE works SET state=?,next_try=? WHERE id=?',('review' if m.get('suggestions') else 'retry',now,wid));n+=1
    return n

def complete_round_before(c):
    """0.6.387, einmal (Merker round_before_v06387; BEFUND-06386 H1): Einträge der Runde 4, die noch unter 0.6.383 entstanden,
    kennen Angebote, Rubrik und eingehende Verweise ihres Werks nicht – ging das Werk später in ein anderes über, fehlte es
    bei der Rücknahme. Für Werke, die es noch gibt, wird das nachgetragen (Angebote wechseln ihr Werk nur beim Überführen).
    Am Bestand ändert sich nichts. Returns Anzahl ergänzter Einträge."""
    if get_state(c,'round_before_v06387',False):return 0
    try:rows=c.execute('SELECT work_id,before FROM identity_retractions WHERE rule IN (?,?)',('foreign_'+FOREIGN_ROUND4,'foreign_'+FOREIGN_ROUND4B)).fetchall()
    except sqlite3.OperationalError:rows=[]
    n=0
    for wid,before in rows:
        try:b=json.loads(before)
        except ValueError:continue
        row=c.execute('SELECT topic,updated FROM works WHERE id=?',(wid,)).fetchone()
        if 'offers' in b or not row:continue
        b.update(topic=row[0],updated=row[1],offers=[o for (o,) in c.execute('SELECT id FROM offers WHERE work_id=? ORDER BY id',(wid,))],
                 aliases_in=[o for (o,) in c.execute('SELECT old_id FROM work_aliases WHERE new_id=? ORDER BY old_id',(wid,))])
        c.execute('UPDATE identity_retractions SET before=? WHERE work_id=?',(json.dumps(b),wid));n+=1
    set_state(c,'round_before_v06387',{'works':n,'at':time.time()})
    return n

def heal_stranded_clips(c):
    """0.6.384, einmal (Merker stranded_clips_v06384; BEFUND-06383 H4): Beiträge der Art „other“, die eine Rücknahme auf
    „wartend“ gesetzt hat (negatives next_try), holt die Suche nie ab – sie gehen in den Sendungs-Durchgang (assign_formats).
    Am Werk selbst ändert sich nichts. Returns Anzahl."""
    if get_state(c,'stranded_clips_v06384',False):return 0
    n=c.execute("INSERT OR IGNORE INTO format_dirty SELECT id FROM works WHERE kind='other' AND state='pending' AND next_try<0").rowcount
    set_state(c,'stranded_clips_v06384',{'works':n,'at':time.time()})
    return n

def split_mixed_works_undo(c):
    """Rücknahme der Trennung: Angebote zurück ins Ursprungswerk, neue Werke entfernen (nur solange sie noch so heißen)."""
    undo=get_state(c,'split_mixed_v06306',[]) or [];n=0
    for u in undo:
        if not c.execute('SELECT 1 FROM works WHERE id=?',(u['from'],)).fetchone():continue
        c.executemany('UPDATE offers SET work_id=? WHERE id=? AND work_id=?',[(u['from'],oid,u['work']) for oid in u['offers']])
        if not c.execute('SELECT 1 FROM offers WHERE work_id=?',(u['work'],)).fetchone():
            c.execute('DELETE FROM work_genres WHERE work_id=?',(u['work'],));c.execute('DELETE FROM works WHERE id=?',(u['work'],))
        n+=1
    set_state(c,'split_mixed_v06306',[])
    return n

def _fs_episode_conflict(c,wid,m,e,archive=None,own=None,episodes=None):
    """Grund, warum die Folge trotz Treffer nicht bestätigt wird, sonst None."""
    import fernsehserien as fs
    key=fs.episode_key(e.get('title'))
    # 0.6.296 (Mac 8.12., Werkel-Ferkel): Zustand neutral wie beim Speichern (state='auto_matched') – mit 'work_identified' gab
    # canonical() None, die Halter-Prüfung entfiel, und save_metadata führte mit dem Werk einer anderen Folge zusammen
    other=canonical(dict(m,kind='series',season=int(e['season']),episode=int(e['episode']),episode_verified=True,state='auto_matched'))
    if other:   # wie save_metadata: einem Umzug des Ziels folgen
        alias=c.execute('SELECT new_id FROM work_aliases WHERE old_id=?',(other,)).fetchone()
        if alias:other=alias[0]
    if other and other!=wid:
        row=c.execute('SELECT meta FROM works WHERE id=?',(other,)).fetchone()
        if row:
            try:om=json.loads(row[0] or '{}')
            except ValueError:om={}
            if not _same_episode_title(om.get('episode_title'),key,e,own):return 'andere Folge unter dieser Nummer'
            if _holder_offers_differ(c,other,om,key,e,own,episodes):return 'andere Folge unter dieser Nummer'
    if archive is not None and m.get('provider')=='IMDb Offline' and str(m.get('reference_id') or '').startswith('tt'):
        try:listing=archive._episode_list(str(m['reference_id']))
        except Exception:listing=[]
        elsewhere=here=False
        for r in listing or []:
            try:same=int(r['seasonNumber'] or -1)==int(e['season']) and int(r['episodeNumber'] or -1)==int(e['episode'])
            except (TypeError,ValueError,KeyError,IndexError):same=False
            # 0.6.294 (BEFUND-06293 H3): IMDb-Platzhalter „Episode #S.E“ und Titel mit Klammerzusatz gelten wie beim Halter als dieselbe Folge
            if same and not _same_episode_title(r['primaryTitle'],key,e):return 'IMDb führt unter dieser Nummer eine andere Folge'
            # 0.6.293 (Probe 06293: 86 Fälle, Kinder vom Alstertal, WaPo Bodensee …): IMDb führt denselben Titel unter einer ANDEREN
            # Staffel/Folge – das Werk ist über die IMDb-Kennung geschlüsselt, die fremde Zählung käme sonst hinein.
            try:numbered=int(r['seasonNumber'])>=0 and int(r['episodeNumber'])>0
            except (TypeError,ValueError,KeyError,IndexError):numbered=False
            if numbered and key and fs.episode_key(r['primaryTitle'])==key:
                if same:here=True
                else:elsewhere=True
        if elsewhere and not here:return IMDB_OTHER_NUMBER_REASON
    return None

def fs_apply(c,results,source,now=None):
    """results: [(Kandidat, Pfad, Angaben oder None, Grund, Folgen)]. Returns (Werke mit Genre, Folgen zugeordnet, Beispiele)."""
    import metadata
    import fernsehserien as fs
    now=time.time() if now is None else now
    checked=get_state(c,'fs_checked',{}) or {}
    changed=matched=replaced=0;samples=[]
    for cand,path,info,why,episodes in results:
        show=cand['show_key']
        checked[show]=[now,'ok' if info else why[:60]]
        if len(samples)<15:samples.append({'reihe':str(cand['title'])[:80],'genres':(info or {}).get('genres') or [],
                                           'grund':why[:100],'folgen':len(episodes)})
        if not info:continue
        by_title={}
        for e in episodes:by_title.setdefault(fs.episode_key(e['title']),[]).append(e)
        for wid,meta,title in c.execute("""SELECT w.id,w.meta,(SELECT json_extract(o.payload,'$.title') FROM offers o
                WHERE o.work_id=w.id ORDER BY o.active DESC LIMIT 1) FROM works w WHERE w.show_key=? AND w.kind='series'
                AND w.state!='manual'""",(show,)).fetchall():
            m=json.loads(meta or '{}');dirty=False
            m['fs_path']=path;dirty=True
            has=c.execute('SELECT 1 FROM work_genres WHERE work_id=? LIMIT 1',(wid,)).fetchone()
            # Björns Regel: das Genre der eindeutig erkannten Reihe gilt für alle Folgen – es ersetzt auch aus Namen
            # abgeleitete oder von Geschwistern übertragene Genres, nie Kennungs-Genres oder eigene Zuordnungen
            weak=has and m.get('genre_source') in FS_REPLACEABLE
            if not has or weak:
                if weak:c.execute('DELETE FROM work_genres WHERE work_id=?',(wid,));replaced+=1
                m['genres']=info['genres'];m['genre_source']=source
                for g in info['genres']:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,g))
                changed+=1
            hits=by_title.get(fs.episode_key(metadata.episode_title(str(title or ''),str(cand['title'] or ''))) or '\0') or []
            if len(hits)==1 and not m.get('fs_episode'):
                e=hits[0];m['fs_episode']={k:e.get(k) for k in ('season','episode','title','date')};matched+=1
            if dirty:c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
    if len(checked)>20000:checked=dict(sorted(checked.items(),key=lambda kv:-float(kv[1][0]))[:20000])
    set_state(c,'fs_checked',checked)
    if samples:samples[0]['ersetzt_gesamt']=replaced
    return changed,matched,samples


def heal_header_canon(c):
    """0.6.261 (BEFUND-06260 H3): vor 0.6.260 gespeicherte Kopfzeilen-Genres in der Schreibweise von HEADER_CANON
    („Langzeitdokumentation“ → „Dokumentation“, „Reportagen“ → „Reportage“). Einmal (Merker header_canon_v06261).
    Returns die Zahl geänderter Werke."""
    if get_state(c,'header_canon_v06261',False):return 0
    changed=0
    for old,new in HEADER_CANON.items():
        for (wid,) in c.execute('SELECT work_id FROM work_genres WHERE lower(genre)=?',(old,)).fetchall():
            c.execute('DELETE FROM work_genres WHERE work_id=? AND lower(genre)=?',(wid,old))
            c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,new))
            row=c.execute('SELECT meta FROM works WHERE id=?',(wid,)).fetchone()
            if row:
                try:m=json.loads(row[0] or '{}')
                except ValueError:m={}
                m['genres']=list(dict.fromkeys(new if str(g).lower()==old else g for g in m.get('genres') or []))
                c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
            changed+=1
    set_state(c,'header_canon_v06261',True)
    return changed

def normalized_genres(values):
    from metadata import genres
    return genres(values or [])

def split_kids_family(c):
    """0.5.103 (Björn): the stored label 'Kinder & Familie' mixed TMDB 'Family' with real children's
    programmes. Labels derived from the broadcaster (KiKA, 'Kinderfilm', 'Kinderserie') become 'Kinder',
    everything else (reference genres such as TMDB 'Family') 'Familie'. Runs once."""
    old='Kinder & Familie'
    ids=[r[0] for r in c.execute('SELECT work_id FROM work_genres WHERE genre=?',(old,))]
    for wid in ids:
        row=c.execute('SELECT meta FROM works WHERE id=?',(wid,)).fetchone()
        m=json.loads(row[0] or '{}') if row else {}
        kids=m.get('genre_source') in ('Senderhinweis','Sender (abgeleitet)')
        new='Kinder' if kids else 'Familie'
        c.execute('DELETE FROM work_genres WHERE work_id=? AND genre=?',(wid,old))
        c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,new))
        if row:
            m['genres']=sorted({new if g==old else g for g in (m.get('genres') or [])})
            c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
    return len(ids)

def merge_genre_spellings(c):
    """Fold genres stored under older or provider-specific spellings into one canonical name."""
    from metadata import genre_names
    changes={}
    for (genre,) in c.execute('SELECT DISTINCT genre FROM work_genres').fetchall():
        names=genre_names(genre)
        if names!=[genre]:changes[genre]=names
    touched=set()
    for genre,names in changes.items():
        ids=[r[0] for r in c.execute('SELECT work_id FROM work_genres WHERE genre=?',(genre,))]
        for wid in ids:
            for name in names:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)',(wid,name))
        c.execute('DELETE FROM work_genres WHERE genre=?',(genre,));touched.update(ids)
    for wid in touched:
        row=c.execute('SELECT meta FROM works WHERE id=?',(wid,)).fetchone()
        if not row:continue
        m=json.loads(row[0] or '{}');m['genres']=normalized_genres(m.get('genres'))
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
    for topic,provider,ref,meta in c.execute('SELECT topic,provider,reference,meta FROM series_templates').fetchall():
        m=json.loads(meta or '{}');g=normalized_genres(m.get('genres'))
        if g!=m.get('genres'):m['genres']=g;c.execute('UPDATE series_templates SET meta=? WHERE topic=? AND provider=? AND reference=?',(json.dumps(m),topic,provider,ref))
    return len(changes)

def recover_download_queue(c):
    """Keep untouched queued jobs runnable after a crash; never replay an in-flight job blindly."""
    c.execute("UPDATE jobs SET state='interrupted' WHERE state IN ('downloading','tagging')")
    
# Same rule as the episode_queue triggers and work_identity_recheck: an identified work outside
# the episode queue. Must stay textually identical to the index so SQLite can use it.
IDENTITY_RECHECK="""w.state='identified' AND NOT (
 w.kind='series' AND NULLIF(json_extract(w.meta,'$.reference_id'),'') IS NOT NULL
 AND json_type(w.meta,'$.deferred_providers') IS NULL
 AND COALESCE(json_extract(w.meta,'$.episode_verified'),0)=0
 AND COALESCE(json_extract(w.meta,'$.video_role_needs_review'),0)=0)"""

# 0.6.29 (Björn, Datenbank auf USB-Laufwerk): identified works that are NOT in the episode queue.
# The identity selector used to walk all ~220,000 queued series row by row before finding none.
# 0.6.35: Building this index reads every work once. On Björn's 5.5 GB catalog.db on a USB drive
# that took many minutes *before* the web server started, so 0.6.34 looked hung ("Programm
# reagiert nicht"). The server now builds it in the background after start (build_deferred_indexes);
# until then Service.pick leaves out the identified re-checks.
IDENTITY_INDEX='work_identity_recheck'
IDENTITY_INDEX_SQL="""CREATE INDEX IF NOT EXISTS work_identity_recheck ON works(kind,next_try) WHERE state='identified' AND NOT (
 kind='series' AND NULLIF(json_extract(meta,'$.reference_id'),'') IS NOT NULL
 AND json_type(meta,'$.deferred_providers') IS NULL
 AND COALESCE(json_extract(meta,'$.episode_verified'),0)=0
 AND COALESCE(json_extract(meta,'$.video_role_needs_review'),0)=0);"""
# Visible state of the one-time background maintenance (shown in /api/state and the UI).
MAINTENANCE={'phase':'idle'}

def index_ready(c,name=IDENTITY_INDEX):
    """True when the deferred index exists in this database (sqlite_master is small and cached)."""
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name=?",(name,)).fetchone() is not None

LEGACY_LIMIT='0.6.140'
LEGACY_SENTINELS=('episode_queue_recheck_v0641','truncated_notes_v06121')
LEGACY_HINT={'text':''}
LEGACY_TEXT=('Diese Datenbank hat einige einmalige Umstellungen aus Versionen vor '+LEGACY_LIMIT+' nicht durchlaufen; diese Version '
    'enthält sie nicht mehr. Bitte zuerst eine Zwischenversion (0.6.140 bis 0.6.327) installieren, einmal starten und danach '
    'wieder auf die aktuelle Version aktualisieren. Es geht nichts verloren; bis dahin können ältere Einordnungen unberichtigt '
    'bleiben.')

def note_app_version(c,version,event=None):
    """0.6.328 (Björn 8.12.: Grenzversion der Einmal-Läufe = 0.6.140; ältere Geräte bekommen einen Hinweis): merkt beim Start die
    Programmversion (catalog_state app_version). Eine Datenbank, die Werke hat, noch keinen Versionsmerker trägt und der ein
    Merker der abgebauten Läufe fehlt (LEGACY_SENTINELS – diese Läufe setzten ihn auf jedem Gerät, auch ohne Treffer), hat diese
    Läufe nie gesehen: catalog_state legacy_start bleibt stehen, bis eine Zwischenversion sie nachgeholt hat (dann sind die
    Merker da und der Hinweis verschwindet von selbst). LEGACY_HINT['text'] trägt den Hinweis für die Oberfläche. An den
    Werken wird nichts geändert. Eine frische Installation (keine Werke) bekommt nur den Versionsmerker."""
    present={k for (k,) in c.execute('SELECT key FROM catalog_state WHERE key IN (%s)'%','.join('?'*len(LEGACY_SENTINELS)),LEGACY_SENTINELS)}
    complete=len(present)==len(LEGACY_SENTINELS)
    legacy=get_state(c,'legacy_start',None)
    if legacy and complete:
        c.execute("DELETE FROM catalog_state WHERE key='legacy_start'");legacy=None
    elif not legacy and not complete and not get_state(c,'app_version',None) and c.execute('SELECT 1 FROM works LIMIT 1').fetchone():
        legacy={'at':time.time(),'version':str(version),'missing':sorted(set(LEGACY_SENTINELS)-present)};set_state(c,'legacy_start',legacy)
        if event:event('legacy_database',limit=LEGACY_LIMIT,missing=len(legacy['missing']))
    set_state(c,'app_version',str(version))
    LEGACY_HINT['text']=LEGACY_TEXT if legacy else ''
    return bool(legacy)

def heal_derived_kids_v0696(c,event=None,merker='kids_genre_heal_v0696',version='0.6.98'):
    """0.6.98 (Mac-Prüfung 0.6.91): „Kinder“ that the broadcaster rule took from a description or an edition title
    (NACHTCAFÉ 302 of 302 works, Politik 11, heute 16, Abendschau 2) is removed again. Kept when the programme's
    own name (series or Sendung title, offer topic) names children's programme or an offer comes from a kids
    channel. Only genre_source „Sender (abgeleitet)“; reference genres and the user's own choices stay. Runs once,
    after the server start (genre index, only works labelled „Kinder“)."""
    if get_state(c,merker,False):return 0
    import broadcaster
    ids=[r[0] for r in c.execute("SELECT work_id FROM work_genres WHERE genre='Kinder'")]
    fixed=0
    for wid in ids:
        row=c.execute('SELECT meta FROM works WHERE id=?',(wid,)).fetchone()
        if not row:continue
        try:m=json.loads(row[0] or '{}')
        except ValueError:continue
        if m.get('genre_source')!='Sender (abgeleitet)':continue
        names=[str(m.get('title') or '')]
        kids_channel=False
        for (payload,) in c.execute('SELECT payload FROM offers WHERE work_id=? AND active=1',(wid,)):
            try:o=json.loads(payload or '{}')
            except ValueError:continue
            names.append(str(o.get('topic') or ''))
            kids_channel=kids_channel or str(o.get('channel') or '').strip().lower() in KIDS_CHANNELS
        if kids_channel or broadcaster.KIDS_HINT.search(' '.join(names)):continue
        c.execute("DELETE FROM work_genres WHERE work_id=? AND genre='Kinder'",(wid,))
        m['genres']=[g for g in (m.get('genres') or []) if g!='Kinder']
        if not m['genres']:m['genre_source']='Unbekannt'
        c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
        fixed+=1
    set_state(c,merker,True)
    if event and ids:event('kids_genre_heal',version=version,checked=len(ids),removed=fixed)
    return fixed

def heal_derived_kids_v06106(c,event=None):
    """0.6.106 (Mac-Prüfung 0.6.105): the name rule itself was too wide (kinder\\w*: „Die Kinder von Lügde“,
    „Kinderärzte im Einsatz“, „Geheimsache Doping: Kinder“). Same pass as 0.6.98 with the narrowed rule, once."""
    if not get_state(c,'kids_genre_heal_v0696',False):set_state(c,'kids_genre_heal_v0696',True)   # one pass covers both
    return heal_derived_kids_v0696(c,event,'kids_genre_heal_v06106','0.6.106')

# 0.6.88 (Diagnosen 22.11.2026: Pro 121.780 / Air 116.533 Einträge, 0 fällig): an episode search without a hit
# rests 30 days (7 with spent sender allowance), its siblings without IMDb episode list 30–37 days. Asking again
# before new data only repeats the answer. New data is the weekly IMDb archive: what was checked against an
# older archive becomes due again, spread over ARCHIVE_RECHECK_SPREAD so that new works keep their place.
ARCHIVE_RECHECK_SPREAD=3*86400
ARCHIVE_RECHECK_OUTCOMES=('unresolved','unresolved_remote')

# 0.6.279 (Probe Folgen-Warteschlange 2.12.: 122.407 Einträge, 78.372 kreisen ab 3 Versuchen in 2.733 Sendungen, weil „ohne
# Treffer“ nur neu eingeplant wird und jede Woche mit dem neuen IMDb-Archiv wiederkommt). Zwei Ruhezustände der Warteschlange –
# das Werk selbst bleibt unverändert erkannt (Sendung erkannt, Folge NICHT bestätigt, episode_verified bleibt 0):
#  'sendung_only'       Sendung erkannt, keine Datenbank-Folge: nach EPISODE_REST_ATTEMPTS Versuchen, wenn die Reihe nur eine
#                       Senderkennung (ARD/ZDF Mediathek) hat oder das IMDb-Archiv für sie keine Folgen führt (Nachrichten,
#                       Magazine, Talk, Parlament). Ruht EPISODE_FINAL_REST; kommt zurück, sobald das Archiv Folgen der Reihe
#                       kennt (release_no_episode_siblings) – je Sendung prüft ein Vertreter das bei jedem neuen Archiv.
#                       Neue Folgen einer Sendung mit ≥ EPISODE_REST_ATTEMPTS ruhenden Geschwistern erben den Zustand nach ihrer
#                       ersten Suche.
#  'episodes_mismatch'  Folgen passen nicht: die Datenbank führt Folgen, die Zuordnung scheitert (In aller Freundschaft, Terra X).
#                       Ruht EPISODE_MISMATCH_REST statt jede Woche wiederzukommen; wird gezählt, damit die Lücke sichtbar bleibt.
EPISODE_REST_ATTEMPTS=3
EPISODE_FINAL_REST=365*86400
EPISODE_MISMATCH_REST=90*86400
EPISODE_REST_OUTCOMES=('sendung_only','episodes_mismatch')

IMDB_EPISODE_PROVIDERS=('IMDb Offline','OMDb')

def heal_sendung_only_v06280(c,event=None,now=None):
    """Einmal: 'sendung_only' bei TVDB-/TMDB-Kennungen (H2) wieder fällig machen – über 6 h verteilt."""
    if get_state(c,'heal_sendung_only_v06280',False):return 0
    now=time.time() if now is None else now
    ids=[r[0] for r in c.execute("""SELECT q.work_id FROM episode_queue q JOIN works w ON w.id=q.work_id
        WHERE q.last_outcome='sendung_only' AND COALESCE(json_extract(w.meta,'$.provider'),'') NOT IN (%s)"""
        %','.join('?'*(len(IMDB_EPISODE_PROVIDERS)+len(SENDER_PROVIDER_FAMILIES))),(*IMDB_EPISODE_PROVIDERS,*SENDER_PROVIDER_FAMILIES))]
    for i,wid in enumerate(ids):
        c.execute("UPDATE episode_queue SET last_outcome='unresolved',attempts=0,next_try=? WHERE work_id=?",
                  (now+(i*6*3600.0/max(1,len(ids)) if len(ids)>1 else 0),wid))
    set_state(c,'heal_sendung_only_v06280',True)
    if event and ids:event('episode_queue_heal',version='0.6.280',works=len(ids))
    return len(ids)

def episode_rest(c,work_id,show_key,meta,imdb_without_episodes):
    """Ruhezustand für eine Folgensuche ohne Treffer: ('sendung_only'|'episodes_mismatch', Sekunden) oder None (wie bisher
    'unresolved'). Nur lesen."""
    row=c.execute('SELECT attempts FROM episode_queue WHERE work_id=?',(work_id,)).fetchone()
    attempts=(int(row[0]) if row else 0)+1
    # 0.6.280 (Mac-Befund 0.6.279 H2: Die WG, TVDB 382574, ruhte 365 Tage, weil das IMDb-Archiv keine Folgen kennt – TVDB führt
    # sie): „IMDb ohne Folgen“ belegt nur bei einer IMDb-Kennung, dass es keine Datenbankfolgen gibt
    imdb_ref=meta.get('provider') in IMDB_EPISODE_PROVIDERS
    sendung=bool(imdb_without_episodes) and imdb_ref or meta.get('provider') in SENDER_PROVIDER_FAMILIES
    if sendung:
        if attempts>=EPISODE_REST_ATTEMPTS:return 'sendung_only',EPISODE_FINAL_REST
        if show_key and meta.get('provider') and meta.get('reference_id'):
            resting=c.execute("""SELECT COUNT(*) FROM (SELECT 1 FROM episode_queue q JOIN works w ON w.id=q.work_id
                WHERE q.last_outcome='sendung_only' AND w.show_key=? AND w.id!=? AND json_extract(w.meta,'$.provider')=?
                AND CAST(json_extract(w.meta,'$.reference_id') AS TEXT)=? LIMIT ?)""",
                (show_key,work_id,meta['provider'],str(meta['reference_id']),EPISODE_REST_ATTEMPTS)).fetchone()[0]
            if resting>=EPISODE_REST_ATTEMPTS:return 'sendung_only',EPISODE_FINAL_REST
        return None
    if attempts>=EPISODE_REST_ATTEMPTS:return 'episodes_mismatch',EPISODE_MISMATCH_REST
    return None

def episode_rest_counts(c):
    """{'sendung_only': n, 'episodes_mismatch': n} – für Verwaltung und Diagnose."""
    out={k:0 for k in EPISODE_REST_OUTCOMES}
    for o,n in c.execute("SELECT last_outcome,COUNT(*) FROM episode_queue WHERE last_outcome IN (?,?) GROUP BY 1",EPISODE_REST_OUTCOMES):
        out[o]=n
    return out

def archive_recheck_ids(c,archive_updated,now=None):
    """Queue entries checked against an IMDb archive older than ``archive_updated`` that rest beyond now.

    Every entry „ohne Treffer“ comes back; of a series whose siblings rest as 'no_imdb_episodes' only one entry
    per series (the first) when none of its entries comes back anyway: its answer decides for the siblings
    (CatalogService.release_siblings / defer_series_without_episodes). Ordered oldest check first."""
    now=time.time() if now is None else now
    if not archive_updated:return []
    # 0.6.279: 'sendung_only' wie 'no_imdb_episodes' mit einem Vertreter je Sendung – außer bei Senderkennungen (ARD/ZDF
    # Mediathek), deren Ruhe hängt nicht am IMDb-Archiv
    rows=c.execute("""SELECT q.work_id,q.last_outcome,w.show_key FROM episode_queue q JOIN works w ON w.id=q.work_id
        WHERE q.updated>0 AND q.updated<? AND q.next_try>?
          AND (q.last_outcome IN ('unresolved','unresolved_remote','no_imdb_episodes') OR q.last_outcome='sendung_only'
               AND COALESCE(json_extract(w.meta,'$.provider'),'') NOT IN (%s))
        ORDER BY q.updated,q.work_id"""%','.join('?'*len(SENDER_PROVIDER_FAMILIES)),
        (float(archive_updated),now,*SENDER_PROVIDER_FAMILIES)).fetchall()
    shows={r['show_key'] for r in rows if r['last_outcome'] in ARCHIVE_RECHECK_OUTCOMES and r['show_key']}
    out=[]
    for r in rows:
        if r['last_outcome'] in ARCHIVE_RECHECK_OUTCOMES:out.append(r['work_id'])
        elif r['show_key'] and r['show_key'] not in shows:
            shows.add(r['show_key']);out.append(r['work_id'])
    return out

def release_no_episode_siblings(c,show_key,provider,reference,now=None,spread=6*3600):
    """IMDb now lists episodes for this series: its siblings that rest as 'no_imdb_episodes' are due again
    (spread over ``spread`` seconds). Returns the number released."""
    if not show_key or not provider or not reference:return 0
    now=time.time() if now is None else now
    # 0.6.279: ruhende 'sendung_only' kommen mit zurück, außer bei Senderkennungen (ihre Ruhe hängt nicht an IMDb-Folgen)
    outcomes=('no_imdb_episodes',) if provider in SENDER_PROVIDER_FAMILIES else ('no_imdb_episodes','sendung_only')
    ids=[r[0] for r in c.execute("""SELECT q.work_id FROM episode_queue q JOIN works w ON w.id=q.work_id
        WHERE q.last_outcome IN (%s) AND q.next_try>? AND w.show_key=?
          AND json_extract(w.meta,'$.provider')=? AND CAST(json_extract(w.meta,'$.reference_id') AS TEXT)=?"""%','.join('?'*len(outcomes)),
        (*outcomes,now,show_key,provider,str(reference)))]
    c.executemany('UPDATE episode_queue SET next_try=? WHERE work_id=?',
                  [(now+(i*spread/max(1,len(ids)) if len(ids)>1 else 0),w) for i,w in enumerate(ids)])
    return len(ids)

def episode_queue_overview(c,now=None):
    """Why the episode queue rests (0.6.88): entries per last outcome and the next due time."""
    now=time.time() if now is None else now
    waiting={str(o or 'pending'):n for o,n in c.execute('SELECT last_outcome,COUNT(*) FROM episode_queue WHERE next_try>? GROUP BY last_outcome',(now,))}
    nxt=c.execute('SELECT MIN(next_try) FROM episode_queue WHERE next_try>?',(now,)).fetchone()[0]
    return {'waiting':waiting,'next_due':float(nxt) if nxt else None}

def build_deferred_indexes(connect,event=None,error=None):
    """Create indexes that need a full table pass, after the server is reachable.
    connect() returns a context-managed connection. Readers keep working (WAL); writers wait."""
    with connect() as c:
        heal_sendung_only_v06280(c,event)
    try:
        with connect() as c:
            if split_mixed_works_v06306(c,event):
                import kids_catalog,unified_index;invalidate_listings(drop=True);unified_index.invalidate();kids_catalog.invalidate()
    except Exception as e:
        if error:error('catalog_split_mixed_failed',e)
    try:
        with connect() as c:
            complete_round_before(c)   # 0.6.387 (BEFUND-06386 H1): nur Vorher-Stand ergänzen, vor allem anderen
            if any(retract_foreign_identities(c,event)) | bool(retract_foreign_films(c,event)) | bool(retract_foreign_round(c,event)) | bool(retract_foreign_round(c,event,round=FOREIGN_ROUND2)) | bool(retract_foreign_round(c,event,round=FOREIGN_ROUND3)) | bool(heal_episode_brackets(c,event)) | bool(dissolve_merged_films(c,event)) | bool(dissolve_merged_films(c,event,mark=MERGED_FILMS_MARK2,names=MERGED_FILMS_AGAIN)) | bool(retract_foreign_round(c,event,round=FOREIGN_ROUND4)) | bool(merge_film_pairs(c,event)) | bool(retract_foreign_round(c,event,round=FOREIGN_ROUND4B)) | bool(heal_stranded_clips(c)):
                heal_stranded_pending(c)   # 0.6.348 (BEFUND-06347 H2): zurückgenommene Werke ohne aktives Angebot nicht „pending“ lassen
                import kids_catalog,unified_index;invalidate_listings(drop=True);drop_genre_listings();unified_index.invalidate();kids_catalog.invalidate()
    except Exception as e:
        if error:error('catalog_foreign_identities_failed',e)
    try:
        with connect() as c:
            if heal_derived_kids_v0696(c,event) | heal_derived_kids_v06106(c,event):
                import kids_catalog,unified_index;invalidate_listings(drop=True);unified_index.invalidate();kids_catalog.invalidate()
    except Exception as e:
        if error:error('kids_genre_heal_failed',e)
    try:
        with connect() as c:c.execute(SERIES_FILM_INDEX_SQL)   # 0.6.137, < 1 s on 686k works
    except Exception as e:
        if error:error('catalog_series_film_index_failed',e,index='work_series_film')   # the list also works without it
    try:
        with connect() as c:c.execute(TILE_INDEX_SQL)   # 0.6.244, Kachel-Lesung ohne Metadaten; ~1 s auf 620k Werken
    except Exception as e:
        if error:error('catalog_tile_index_failed',e,index='work_tile')   # die Kachel-Läufe gehen auch ohne ihn
    with connect() as c:
        if index_ready(c):MAINTENANCE.update(phase='done');return True
    started=time.time();MAINTENANCE.clear()
    MAINTENANCE.update(phase='running',started=started,
        text='Datenbank wird einmalig für die schnellere Erkennung vorbereitet (neuer Index). '
             'Auf externen Laufwerken kann das einige Minuten dauern; die Oberfläche bleibt bedienbar, '
             'Erkennung und Speichern können solange warten.')
    if event:event('catalog_index_build_started',index=IDENTITY_INDEX)
    try:
        with connect() as c:c.execute(IDENTITY_INDEX_SQL)
    except Exception as e:
        MAINTENANCE.update(phase='failed',seconds=round(time.time()-started,1),
            text='Datenbank-Index konnte nicht angelegt werden; die Erkennung läuft ohne ihn langsamer weiter. Details im Protokoll.')
        if error:error('catalog_index_build_failed',e,index=IDENTITY_INDEX)
        return False
    MAINTENANCE.update(phase='done',seconds=round(time.time()-started,1),text='')
    if event:event('catalog_index_build_finished',index=IDENTITY_INDEX,seconds=MAINTENANCE['seconds'])
    return True

def initialize(c,defer_heavy=False):
    # defer_heavy=False (tests, tools): build the identity index at once; the server defers it.
    _initialize(c)
    if not defer_heavy:
        c.execute(IDENTITY_INDEX_SQL)

def _initialize(c):
    c.executescript(SCHEMA)
    # SQLite CREATE TRIGGER IF NOT EXISTS does not replace older definitions.
    # Rebuild once, preserving all queue rows, retries and user choices.
    if not get_state(c,'episode_queue_causality_triggers_v0531',False):
        c.executescript("""DROP TRIGGER IF EXISTS episode_queue_work_insert;
            DROP TRIGGER IF EXISTS episode_queue_work_update;
            DROP TRIGGER IF EXISTS episode_queue_work_delete;""")
        c.executescript(SCHEMA)
        c.execute("""DELETE FROM episode_queue WHERE EXISTS
            (SELECT 1 FROM works w WHERE w.id=episode_queue.work_id
             AND COALESCE(json_extract(w.meta,'$.video_role_needs_review'),0)!=0)""")
        set_state(c,'episode_queue_causality_triggers_v0531',True)
    # Recreate the trigger definitions without altering existing queue rows.
    # Outer UPSERT conflict handling must never override an inner OR IGNORE.
    if not get_state(c,'episode_queue_safe_upsert_v05311',False):
        c.executescript("""DROP TRIGGER IF EXISTS episode_queue_work_insert;
            DROP TRIGGER IF EXISTS episode_queue_work_update;
            DROP TRIGGER IF EXISTS episode_queue_work_delete;""")
        c.executescript(SCHEMA)
        set_state(c,'episode_queue_safe_upsert_v05311',True)
    if 'topic' not in [r[1] for r in c.execute('PRAGMA table_info(works)')]:c.execute("ALTER TABLE works ADD COLUMN topic TEXT DEFAULT ''")
    if not get_state(c,'artwork_discovery_refresh_v047',False):
        c.execute('DELETE FROM artwork_checks');c.execute('DELETE FROM artwork_cache');set_state(c,'artwork_discovery_refresh_v047',True)
    c.execute('CREATE INDEX IF NOT EXISTS work_topic ON works(topic)')
    mark_live(c)
    if not get_state(c,'genre_spellings_v053',False):merge_genre_spellings(c);set_state(c,'genre_spellings_v053',True)
    if not get_state(c,'kids_family_split_v0103',False):split_kids_family(c);set_state(c,'kids_family_split_v0103',True)
    # One-time migration of existing identified episodes; no destructive resets.
    if not get_state(c,'episode_queue_migrated_v0528',False):
        c.execute("""INSERT OR IGNORE INTO episode_queue(work_id)
            SELECT id FROM works WHERE kind='series' AND state='identified'
            AND NULLIF(json_extract(meta,'$.reference_id'),'') IS NOT NULL
            AND json_type(meta,'$.deferred_providers') IS NULL
            AND COALESCE(json_extract(meta,'$.episode_verified'),0)=0
            AND COALESCE(json_extract(meta,'$.video_role_needs_review'),0)=0""")
        set_state(c,'episode_queue_migrated_v0528',True)
    # 0.6.24: the episode search now finds episodes it rejected before (provider
    # year vs. IMDb start year, numbering in the title). Re-check the earlier
    # "unresolved" results once instead of waiting 30 days; their attempt
    # history stays. Magazine editions are postponed per series in one step.
    if not get_state(c,'episode_queue_recheck_v0624',False):
        c.execute("UPDATE episode_queue SET next_try=0 WHERE last_outcome IN ('unresolved','retry')")
        set_state(c,'episode_queue_recheck_v0624',True)

def review_listing(c,query='',state='open',offset=0):
    """Flat work/episode list: do not hide unresolved episodes behind a series parent."""
    clauses=['EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1)'];args=[]
    if state=='open':clauses.append("w.state IN ('pending','retry','review','identified')")
    elif state in ('pending','retry','review','identified','manual','matched','format'):clauses.append('w.state=?');args.append(state)
    if query:
        # 0.6.140 (Mac-Prüfung 0.6.138: Suche „Altlasten“ 0 Treffer): also the film name of a Reihenfilm (partial index)
        clauses.append("(w.title LIKE ? OR w.topic LIKE ? OR w.id IN (SELECT id FROM works WHERE kind='series' AND json_valid(meta)"
                       " AND json_extract(meta,'$.series_film')=1 AND json_extract(meta,'$.series_film_title') LIKE ?))")
        args.extend(['%'+query[:150]+'%']*3)
    where=' AND '.join(clauses);offset=max(0,int(offset))
    total=c.execute('SELECT COUNT(*) FROM works w WHERE '+where,args).fetchone()[0]
    rows=c.execute('SELECT w.* FROM works w WHERE '+where+' ORDER BY w.title COLLATE NOCASE,w.id LIMIT 48 OFFSET ?',args+[offset]).fetchall()
    return {'items':[entry for w in rows for entry in [item(c,w)] if entry],'total':total,'offset':offset}
