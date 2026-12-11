"""Lokale Filmarchive auf eigenen Ordnern und Netzwerkfreigaben (0.6.151).

Björn (26.11.2026): „Erkennung bzw. Einbinden von lokalen Filmarchiven auf Shares ermöglichen; wenn dort schon
NFO-Dateien sind, können diese gleich genutzt werden, wenn hier noch keine sind, werden sie eben gescannt und
zugeordnet.“

* Ordner (auch eingehängte SMB-/NFS-Freigaben, NAS-Pfade) stehen in ``lokal.sqlite3`` (Einstellungen → „Lokale
  Filmarchive“). Gelesen wird nur: nichts umbenennen, verschieben, löschen und keine NFO schreiben.
* Kodi-/Jellyfin-NFO (``<Datei>.nfo``, ``movie.nfo``, ``tvshow.nfo``, Folgen ``<episodedetails>``) liefern Titel, Jahr,
  IMDb-/TMDB-Kennung, Staffel/Folge, Handlung, Genres, Laufzeit und ein https-Bild. Ohne NFO: Datei- und Ordnername
  („Titel (2010)“, „Titel.2010.1080p…“, „Serie S01E02“, „Serie/Staffel 1/…“).
* Zugeordnet wird wie bei den Film-Plattformen (lokal_enrichment → portal_enrichment: IMDb offline, TVDB, TMDB …);
  der Katalog führt die Titel als eigene Quelle „Lokales Archiv“, zusammengeführt mit gleichen Titeln anderer Anbieter
  und als geladen vorn (local_titles).
* Inkrementell: unveränderte Dateien (Größe, Änderungszeit) werden nicht neu gelesen. Ist eine Freigabe nicht
  erreichbar, bleiben ihre Titel erhalten und gelten als „offline“; nur in einem erreichbaren Ordner fehlende Dateien
  gelten als entfernt (ausgeblendet, nicht gelöscht).
* Abspielen über den eigenen Player (streaming.resolve, MKV und Co. per ffmpeg umgewandelt), nur Dateien innerhalb
  der eingetragenen Ordner.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
import unicodedata
from pathlib import Path

import portal_reference
import provider_base

NAME = 'Lokales Archiv'
VIDEO = frozenset({'.mkv', '.mp4', '.m4v', '.webm', '.mov', '.avi', '.ts', '.m2ts', '.mpg', '.mpeg', '.wmv', '.flv', '.divx'})
SKIP_DIR = re.compile(r'(?i)^(?:\..*|@eadir|#recycle|#snapshot|\$recycle\.bin|system volume information|lost\+found|'
                      r'extras?|featurettes?|behind the scenes|deleted scenes|trailers?|samples?)$')
# 0.6.153 (Mac-Prüfung 0.6.151: „Metropolis (1927)/sample.mkv“ als zweiter Film): auch am Namensanfang
# (nur der ganze Name „sample.mkv“, „trailer-2.mp4“ – „Trailer Park Boys S01E01“ bleibt)
SKIP_FILE = re.compile(r'(?i)(?:^\._|[-._ ](?:sample|trailer)(?:[-._ ]|$)|^(?:sample|trailer)s?(?:[-._ ]?\d+)?\.[a-z0-9]+$)')
MIN_SIZE = 20 * 1000 * 1000            # kleinere Dateien sind Vorschauen/Beispiele
NFO_MAX = 1024 * 1024
VALID_ID = re.compile(r'^[fes][0-9a-f]{20}$')
RESCAN = 6 * 3600                       # Freigaben alle 6 Stunden auf Änderungen prüfen (Standard)
# 0.6.182 (Björn 29.11.2026: „rotierende Scanaufträge wie bei den Online-Quellen“): Rhythmus in Verwaltung → Aufgaben
RHYTHMS = (1, 3, 6, 12, 24, 168, 0)      # Stunden; 0 = nur von Hand
RHYTHM_LABEL = {1: 'stündlich', 3: 'alle 3 Stunden', 6: 'alle 6 Stunden', 12: 'alle 12 Stunden', 24: 'täglich',
                168: 'wöchentlich', 0: 'nur von Hand'}


def rhythm(root):
    db = _connect(root)
    try:
        value = _int(_get(db, 'rhythm_hours', str(RESCAN // 3600)), RESCAN // 3600)
    finally:
        db.close()
    return value if value in RHYTHMS else RESCAN // 3600


def set_rhythm(root, hours):
    hours = _int(hours, -1)
    if hours not in RHYTHMS:
        raise ValueError('Unbekannter Rhythmus')
    db = _connect(root)
    try:
        with db:
            _set(db, 'rhythm_hours', hours)
            last = float(_get(db, 'last_attempt', '0') or 0)
            _set(db, 'next_attempt', (last + hours * 3600) if hours and last else (0 if hours else 0))
    finally:
        db.close()
    return hours
MAX_DIRS = 20
SCHEMA = '''
CREATE TABLE IF NOT EXISTS lokal_items(
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, year INTEGER, duration INTEGER,
  genre TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '', poster TEXT NOT NULL DEFAULT '',
  series_id TEXT, season INTEGER, episode INTEGER, imdb_id TEXT NOT NULL DEFAULT '', tmdb_id TEXT NOT NULL DEFAULT '',
  nfo INTEGER NOT NULL DEFAULT 0, path TEXT, folder TEXT NOT NULL DEFAULT '', size INTEGER, mtime REAL,
  state TEXT NOT NULL DEFAULT 'ok', seen REAL NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS lokal_items_kind ON lokal_items(kind, state);
CREATE INDEX IF NOT EXISTS lokal_items_series ON lokal_items(series_id);
CREATE INDEX IF NOT EXISTS lokal_items_folder ON lokal_items(folder);
CREATE TABLE IF NOT EXISTS lokal_state(name TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS lokal_online_ok(id TEXT PRIMARY KEY, at REAL NOT NULL);
'''
_ACTIVE = False
_SYNC_LOCK = threading.Lock()
# 0.6.193 (Diagnose Air 30.11.: Movie-4 und Serien-1/2/3 während des Einlesens von Movie-1–3 gespeichert und erst nach
# 6 h eingelesen): ein Wunsch während eines Laufs wird vorgemerkt, der Lauf liest danach noch einmal ein
_AGAIN = False
_PROGRESS = {}


# 0.6.184 (Björn 29.11.2026: „ein paar ohne Cover … dann wäre eine Erwartung, dass ein Cover online nachgeladen wird“;
# „Die Unglaublichen, Die Schlümpfe, Die Eiskönigin keine FSK“): Altersfreigabe aus der NFO (age, age_source) und aus
# dem Netz (TMDB-Freigabe DE, Wikidata-FSK über die IMDb-Nummer) sowie ein nachgeladenes Cover – alles nur in
# lokal.sqlite3, nichts in den Archivordnern.
EXTRA_COLUMNS = (('age', 'INTEGER'), ('age_source', "TEXT NOT NULL DEFAULT ''"), ('online_age', 'INTEGER'),
                 ('online_age_source', "TEXT NOT NULL DEFAULT ''"), ('online_poster', "TEXT NOT NULL DEFAULT ''"),
                 ('online_checked', 'REAL NOT NULL DEFAULT 0'), ('wiki_age', 'INTEGER'),
                 ('local_poster', "TEXT NOT NULL DEFAULT ''"), ('nfo_mtime', 'REAL NOT NULL DEFAULT 0'),
                 ('nfo_note', "TEXT NOT NULL DEFAULT ''"), ('nfo_people', "TEXT NOT NULL DEFAULT ''"))   # 0.6.212: NFO eines anderen Films
_MIGRATED = set()
_MIGRATE_LOCK = threading.Lock()
DESCRIBE_VERSION = '6319'          # einmal alle NFO neu lesen (0.6.184 Altersfeld, http-Bilder; 0.6.185 Cover-Datei; 0.6.193 Folgen ohne SxxEyy;
                                   # 0.6.212 NFO eines anderen Films; 0.6.250 Bewertungen und Filmreihe; 0.6.315 Teil 2 ff. wie Teil 1, Gruppenkürzel;
                                   # 0.6.317 Teil 1 mit Folgen-NFO ohne Staffel/Folge neben Film-Teilen = Film)
MULTI_FILE_COLLECTION = 'mehrfach'    # 0.6.199: Auswahl „Mehrere Dateien“ (nur Lokales Archiv)
NFO_COLLECTION = 'nfo'               # 0.6.212: Auswahl „NFO prüfen“ (nur Lokales Archiv)
AGAIN_SECONDS = 600                # nicht fertig eingelesen (Zeitgrenze): Fortsetzung nach 10 min statt nach dem Rhythmus


def _connect(root):
    db = provider_base.connect(root, 'lokal.sqlite3', private=True)
    db.executescript(SCHEMA)
    key = str(root)
    if key not in _MIGRATED:
        # 0.6.197 (CI-Klicktest: 500 auf /api/lokal-platform): zwei gleichzeitige Anfragen an eine frische Datenbank
        # wollten dieselbe Spalte anlegen („duplicate column name“) – Anlage unter Sperre, vorhandene Spalte ist kein Fehler
        with _MIGRATE_LOCK:
            if key not in _MIGRATED:
                have = {r[1] for r in db.execute('PRAGMA table_info(lokal_items)')}
                for name, decl in EXTRA_COLUMNS:
                    if name not in have:
                        try:
                            db.execute('ALTER TABLE lokal_items ADD COLUMN %s %s' % (name, decl))
                        except sqlite3.OperationalError as e:
                            if 'duplicate column' not in str(e).lower():
                                raise
                db.commit()
                _MIGRATED.add(key)
    return db


def _get(db, key, default=''):
    row = db.execute('SELECT value FROM lokal_state WHERE name=?', (key,)).fetchone()
    return row[0] if row else default


def _set(db, key, value):
    db.execute('INSERT INTO lokal_state(name,value) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value',
               (key, str(value)))


def _hash(prefix, text):
    return prefix + hashlib.sha1(text.encode('utf-8', 'surrogateescape')).hexdigest()[:20]


# ------------------------------------------------------------------ Ordner

def _unc_share(p):
    drive = str(getattr(p, 'drive', '') or '')
    return drive.startswith(('\\\\', '//')) and len([x for x in re.split(r'[\\/]+', drive) if x]) == 2


def clean_dirs(values):
    """Absolute Ordner, ohne Laufwerkswurzel, ohne Doppelte; Text (eine Zeile je Ordner) oder Liste."""
    if isinstance(values, str):
        values = values.splitlines()
    out = []
    for value in list(values or [])[:MAX_DIRS * 2]:
        text = str(value or '').strip()
        if not text:
            continue
        p = Path(text).expanduser()
        if not p.is_absolute():
            raise ValueError('Bitte absolute Pfade angeben (z. B. /Volumes/Filme)')
        # 0.6.239: eine Windows-Freigabe (\\\\server\\freigabe, netshares) ist ein Ordner, kein ganzes Laufwerk
        if p == Path(p.anchor) and not _unc_share(p):
            raise ValueError('Ein ganzes Laufwerk („%s“) bitte nicht – den Ordner mit den Filmen angeben' % text)
        text = str(p)
        if text not in out:
            out.append(text)
    return out[:MAX_DIRS]


def dirs(root):
    db = _connect(root)
    try:
        try:
            value = json.loads(_get(db, 'dirs', '[]'))
        except ValueError:
            value = []
        return [str(v) for v in value if isinstance(v, str)]
    finally:
        db.close()


def set_dirs(root, values):
    """Ordner speichern; ein entfernter Ordner nimmt seine Titel aus dem Katalog (Dateien bleiben unberührt)."""
    return apply_folders(root, values)[0]


MAX_EXCLUDES = 200


def _inside(path, folder):
    """Liegt ``path`` im Ordner ``folder`` (oder ist es)? Reiner Textvergleich der Pfade, ohne Zugriff aufs Laufwerk."""
    path, folder = str(path or '').rstrip('/\\'), str(folder or '').rstrip('/\\')
    return bool(folder) and (path == folder or path.startswith(folder + '/') or path.startswith(folder + '\\'))


def excludes(root):
    """0.6.256 (Björn 1.12.: Privatvideos in einer Freigabe): Unterordner eingetragener Ordner, die nie eingelesen werden."""
    db = _connect(root)
    try:
        try:
            value = json.loads(_get(db, 'excludes', '[]'))
        except ValueError:
            value = []
        return [str(v) for v in value if isinstance(v, str)]
    finally:
        db.close()


def apply_folders(root, values, exclude=None):
    """Archivordner und ausgeschlossene Unterordner speichern. Titel eines entfernten Ordners oder aus einem
    ausgeschlossenen Unterordner kommen sofort aus der Datenbank (Dateien bleiben unberührt); ohne ``exclude`` bleiben die
    bisherigen Ausschlüsse, soweit sie noch in einem Ordner liegen. Gibt (Ordner, Ausschlüsse, entfernte Einträge) zurück."""
    new = clean_dirs(values)
    old_ex = excludes(root) if exclude is None else exclude
    if isinstance(old_ex, str):
        old_ex = old_ex.splitlines()
    ex = []
    for value in list(old_ex or [])[:MAX_EXCLUDES * 2]:
        text = str(value or '').strip()
        if not text or not Path(text).is_absolute():
            continue
        text = str(Path(text))
        # nur echte Unterordner eines eingetragenen Ordners; ein Ordner selbst wird ausgetragen, nicht ausgeschlossen
        if text not in ex and text not in new and any(_inside(text, f) for f in new):
            ex.append(text)
    ex = ex[:MAX_EXCLUDES]
    db = _connect(root)
    try:
        # 0.6.257 (Mac-Prüfung 0.6.256, P2): gelöschte Zeilen werden überschrieben, nicht nur als frei markiert
        db.execute('PRAGMA secure_delete=ON')
        with db:
            _set(db, 'dirs', json.dumps(new))
            _set(db, 'excludes', json.dumps(ex))
            removed = []
            for row in db.execute('SELECT id, kind, path, folder, title, year FROM lokal_items').fetchall():
                iid, kind, path, folder = row[0], row[1], row[2], row[3]
                if folder not in new or (kind != 'series' and path and any(_inside(path, e) for e in ex)):
                    removed.append({'id': iid, 'kind': kind, 'title': row[4], 'year': row[5], 'path': path or ''})
            ids = [r['id'] for r in removed]
            for start in range(0, len(ids), 400):
                part = ids[start:start + 400]
                db.execute('DELETE FROM lokal_items WHERE id IN (%s)' % ','.join('?' * len(part)), part)
            # eine Serie ohne verbleibende Folge geht mit
            empty = [dict(id=r[0], kind='series', title=r[1], year=r[2]) for r in db.execute(
                "SELECT s.id, s.title, s.year FROM lokal_items s WHERE s.kind='series' AND NOT EXISTS("
                "SELECT 1 FROM lokal_items e WHERE e.series_id=s.id)")]
            for r in empty:
                db.execute('DELETE FROM lokal_items WHERE id=?', (r['id'],))
            removed += empty
            # P2: Abgleichsberichte und ffprobe-Zwischenspeicher (mit vollem Dateipfad) dieser Titel
            ids = [r['id'] for r in removed]
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ('lokal_reference_checks', 'lokal_media', 'lokal_online_ok'):
                if table not in tables:
                    continue
                column = 'item_id' if table == 'lokal_reference_checks' else 'id'
                for start in range(0, len(ids), 400):
                    part = ids[start:start + 400]
                    db.execute('DELETE FROM %s WHERE %s IN (%s)' % (table, column, ','.join('?' * len(part))), part)
            _set(db, 'next_attempt', 0)
        if removed:
            try:
                db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            except sqlite3.Error:
                pass
    finally:
        db.close()
    return new, ex, removed


def allowed(path, folders):
    """Liegt die Datei (aufgelöst) in einem der Ordner? Symbolische Verweise nach draußen zählen nicht."""
    try:
        real = os.path.realpath(path)
    except (OSError, ValueError):
        return False
    for folder in folders:
        try:
            base = os.path.realpath(folder)
            if os.path.commonpath((real, base)) == base:
                return True
        except (OSError, ValueError):
            continue
    return False


# ------------------------------------------------------------------ Namen und NFO

TAGS = re.compile(r'(?i)[ ._\-\[\(](?:2160p|1080p|1080i|720p|576p|480p|4k|uhd|hdr|hdr10|dv|bluray|blu-ray|bdrip|brrip|'
                  r'web-?dl|web-?rip|webrip|hdtv|dvdrip|dvd|remux|x264|x265|h\.?264|h\.?265|hevc|avc|aac|ac3|dts|'
                  r'truehd|atmos|german|deutsch|dl|ml|multi|subbed|uncut|extended|directors\.?cut|proper|repack|'
                  r'internal|complete)(?=$|[ ._\-\]\)])')
YEAR = re.compile(r'(?:^|[ ._\-\(\[])((?:19[2-9]|20[0-4])\d)(?=$|[ ._\-\)\]])')
EPISODE = re.compile(r'(?i)(?:^|[ ._\-])s(\d{1,2})[ ._\-]?e(\d{1,3})|(?:^|[ ._\-])(\d{1,2})x(\d{2,3})(?=$|[ ._\-])')
SEASON_DIR = re.compile(r'(?i)^(?:season|staffel|series|serie)[ ._\-]*(\d{1,2})$|^s(\d{1,2})$')
IMDB = re.compile(r'\b(tt\d{7,10})\b')
# 0.6.193 (Diagnose Air 30.11., L2): Folgen ohne „S01E02“ – „Staffel 2/01 - Mord.mkv“, „Staffel 2/Folge 2.mkv“, unter tvshow.nfo
EP_WORD = re.compile(r'(?i)(?:^|[ ._\-])(?:folge|episode|ep|e|teil|part)[ ._\-]*(\d{1,3})(?=$|[ ._\-])')
LEAD_NUMBER = re.compile(r'^(\d{1,3})(?=$|[ ._\-])')


def _episode_name(path):
    """Dateiname „Serie - S01E02 …“: Folgenangabe mit Seriennamen davor (0.6.182)."""
    stem = Path(path).stem
    ep = EPISODE.search(stem)
    return bool(ep and _words(stem[:ep.start()]))


def _words(text):
    text = re.sub(r'[._]+', ' ', str(text or ''))
    return re.sub(r'\s+', ' ', text).strip(' -–[]()')


# 0.6.315 (Björn 8.12., Foto „[a4e]Chinese Ghost Story“): ein Gruppen- bzw. Veröffentlichungskürzel in eckigen Klammern am
# Anfang („[a4e]Titel“, „[SubGroup] Titel - 01“) ist kein Teil des Titels. Nur kurze Kürzel ohne Leerzeichen; „[Rec]“ als
# ganzer Name bleibt (danach muss noch Text folgen).
GROUP_TAG = re.compile(r'^\s*\[[A-Za-z0-9][A-Za-z0-9._&+-]{0,19}\][\s_]*(?=[^\s_])')     # 0.6.317: „[A-Flux]_Titel“ ohne führenden Unterstrich


def strip_group_tag(text):
    return GROUP_TAG.sub('', str(text or ''), count=1)


# 0.6.315 (Mac-Probe PROBE-LOKAL-SERIENFILME-0812: 15 Dateien in Serienordnern als Film, fast nur Teil 2 ff. – Hogfather CD2,
# Going Postal Part 2, Arslan Senki Part B, Cosprayer DVD 02 …; Teil 1 daneben ist eine Folge mit eigener NFO): Teilangabe im
# Dateinamen, auch mit Buchstaben („Part B“) und als „DVD 02“.
SIBLING_PART = re.compile(r'(?i)(?:^|[ ._\-\[\(])(cd|disc|disk|dvd|part|teil|pt)[ ._-]?(\d{1,2}|[a-d])(?=$|[ ._\-\]\)])')


def _part_key(stem):
    """(Name ohne Teilangabe in Kleinbuchstaben, Teilnummer, Wort) oder None ohne Teilangabe."""
    m = None
    for m in SIBLING_PART.finditer(stem):
        pass
    if not m:
        return None
    value = m.group(2).lower()
    number = int(value) if value.isdigit() else ord(value) - 96
    base = re.sub(r'[\W_]+', ' ', unicodedata.normalize('NFC', strip_group_tag(stem[:m.start()] + ' ' + stem[m.end():]))).strip().casefold()
    return (base, number, m.group(1).lower()) if base and number else None


_DISC_WORDS = ('cd', 'disc', 'disk', 'dvd')


def clean_part_title(title, any_word=False):
    """0.6.319 (BEFUND-06317 H1b/H1c: Teil 1 hieß „Terry.Pratchett's.Hogfather.CD2“, „[a4e]Chinese Ghost Story“): Titel eines
    Films in mehreren Dateien ohne Gruppenkürzel und ohne Teilangabe am Ende; Punkte/Unterstriche statt Leerzeichen werden
    Leerzeichen. Bleibt nichts übrig, gilt der Titel unverändert."""
    text = strip_group_tag(str(title or '')).strip()
    last = None
    for last in SIBLING_PART.finditer(text):
        pass
    # „Teil 1“/„Part 2“ kann zum Filmtitel gehören (Heiligtümer des Todes – Teil 1): nur Datenträger-Angaben entfallen,
    # außer der Titel stammt aus der NFO eines anderen Teils (any_word)
    if last and not text[last.end():].strip(' ._-[]()') and (any_word or last.group(1).lower() in _DISC_WORDS):
        text = text[:last.start()]
    if ' ' not in text.strip():
        text = re.sub(r'[._]+', ' ', text)
    text = text.strip(' ._-')
    return text or str(title or '')


def first_part_sibling(path):
    """Teil 1 (bzw. der kleinste kleinere Teil) derselben Aufnahme im selben Ordner, oder None."""
    p = Path(path)
    own = _part_key(p.stem)
    if not own or own[1] < 2:
        return None
    best = None
    try:
        names = os.listdir(p.parent)
    except OSError:
        return None
    for name in names:
        q = p.parent / name
        if name == p.name or q.suffix.lower() not in VIDEO or name.startswith('._'):
            continue
        key = _part_key(q.stem)
        if key and key[0] == own[0] and key[1] < own[1] and (best is None or key[1] < best[0]):
            best = (key[1], q)
    return best[1] if best else None


def movie_part_sibling(path):
    """0.6.317 (BEFUND-06315: Steamboy CD1, Porco Rosso CD1, Hogfather CD1 … lagen als Folgen von Sammelserien, weil ihre NFO
    <episodedetails> ohne Staffel und Folge ist; CD2 daneben trägt eine <movie>-NFO): die gelesene <movie>-NFO eines anderen Teils
    derselben Aufnahme im selben Ordner, oder None. Nur für Dateien mit Teilangabe."""
    p = Path(path)
    own = _part_key(p.stem)
    if not own:
        return None
    try:
        names = sorted(os.listdir(p.parent))
    except OSError:
        return None
    for name in names:
        q = p.parent / name
        if name == p.name or q.suffix.lower() not in VIDEO or name.startswith('._'):
            continue
        key = _part_key(q.stem)
        if key and key[0] == own[0] and key[1] != own[1] and (q.with_suffix('.nfo').name in names):
            other = read_nfo(q.with_suffix('.nfo'))
            if other.get('tag') == 'movie':
                return other
    return None


def loose_episode(path, season=None):
    """0.6.193: Folge ohne SxxEyy im Namen (Datei in einem Staffelordner oder unter tvshow.nfo). Nummer aus „Folge n“,
    „Episode n“, „E n“, „Teil n“ oder einer führenden Zahl („01 - Mord“); der Rest ist der Folgentitel."""
    p = Path(path)
    stem = p.stem
    cut = TAGS.search(stem)
    head = stem[:cut.start()] if cut else stem
    number, title = None, _words(head)
    found = EP_WORD.search(head)
    if found:
        number, title = int(found.group(1)), _words(head[found.end():]) or _words(head[:found.start()])
    else:
        lead = LEAD_NUMBER.match(head)
        if lead:
            number, title = int(lead.group(1)), _words(head[lead.end():])
    parent = p.parent
    if SEASON_DIR.match(parent.name):
        parent = parent.parent
    show = _words(parent.name)
    year = YEAR.search(show)
    if year and year.start() > 0:
        show = _words(show[:year.start()]) or show
    return {'kind': 'episode', 'show': show, 'season': season, 'episode': number, 'title': title,
            'year': int(year.group(1)) if year else None, 'loose': True}


def parse_name(path):
    """Titel, Jahr und (Folge) aus Datei- und Ordnernamen, ohne Netz."""
    p = Path(path)
    stem = strip_group_tag(p.stem)       # 0.6.315
    ep = EPISODE.search(stem)
    if ep:
        season = int(ep.group(1) or ep.group(3))
        episode = int(ep.group(2) or ep.group(4))
        show = _words(stem[:ep.start()])
        rest = _words(TAGS.split(stem[ep.end():])[0])
        if YEAR.fullmatch(' ' + rest) or re.fullmatch(r'\(?(?:19|20)\d\d\)?', rest or ''):
            rest = ''                      # 0.6.196: „Testserie S01E01 (2010)“ – das Jahr ist kein Folgentitel
        parent = p.parent
        if not show or SEASON_DIR.match(parent.name):
            if SEASON_DIR.match(parent.name):
                parent = parent.parent
            show = show or _words(parent.name)
        year = YEAR.search(show)
        if year:
            show = _words(show[:year.start()]) or show
        return {'kind': 'episode', 'show': show, 'season': season, 'episode': episode, 'title': rest,
                'year': int(year.group(1)) if year else None}
    season_dir = SEASON_DIR.match(p.parent.name)
    if season_dir and _words(p.parent.parent.name):
        return loose_episode(path, int(season_dir.group(1) or season_dir.group(2)))
    for name in (stem, strip_group_tag(p.parent.name)):
        # 0.6.261 (BEFUND-06260 H1: „Kopflos … (1997) - 2026-10-08T…“ bekam 2026): ein Datum mit Monat und Tag (Aufnahme-
        # oder Download-Zeitpunkt) ist kein Erscheinungsjahr
        name = DATE_STAMP.sub(' ', name)
        cut = TAGS.search(name)
        head = name[:cut.start()] if cut else name
        year = None
        for y in YEAR.finditer(head):
            year = y
        if year and year.start() > 0:
            return {'kind': 'movie', 'title': _words(head[:year.start()]), 'year': int(year.group(1))}
    stem = DATE_STAMP.sub(' ', stem)
    cut = TAGS.search(stem)
    return {'kind': 'movie', 'title': _words(stem[:cut.start()] if cut else stem), 'year': None}


DATE_STAMP = re.compile(r'(?<!\d)(?:19|20)\d\d[-._](?:0[1-9]|1[0-2])[-._](?:0[1-9]|[12]\d|3[01])'
                        r'(?:[T _-]?[0-2]\d[-:.h]?[0-5]\d(?:[-:.m]?[0-5]\d)?(?:[.,]\d+)?Z?)?(?!\d)')


def _text(node, tag):
    found = node.find(tag)
    return (found.text or '').strip() if found is not None and found.text else ''


# 0.6.184: Bildadressen alter NFO-Dateien stehen oft noch auf http:// (Kodi, tinyMediaManager). Bekannte Bilddienste
# liefern dasselbe Bild über https; andere http-Adressen und lokale Pfade bleiben unbenutzt.
HTTPS_HOSTS = ('image.tmdb.org', 'assets.fanart.tv', 'artworks.thetvdb.com', 'www.thetvdb.com', 'thetvdb.com',
               'm.media-amazon.com', 'ia.media-imdb.com', 'images-na.ssl-images-amazon.com', 'upload.wikimedia.org')


def https_image(value):
    url = str(value or '').strip()
    if re.fullmatch(r'https://[A-Za-z0-9.-]+/\S+', url) and not re.search(r'[<>"\']', url):
        return url
    m = re.fullmatch(r'http://([A-Za-z0-9.-]+)(/\S+)', url)
    if m and m.group(1).lower() in HTTPS_HOSTS and not re.search(r'[<>"\']', url):
        return 'https://' + m.group(1).lower() + m.group(2)
    return ''


# Altersfreigabe in Kodi-/Jellyfin-/Emby-NFO: <mpaa> („FSK 12“, „Germany:12“, „de/12“, „Rated PG-13“, „PG“),
# <certification> („Germany:6 / USA:PG“), <fsk>, <contentrating>. Deutsche Angabe zählt vor der amerikanischen.
AGE_TAGS = ('mpaa', 'certification', 'fsk', 'contentrating', 'officialrating')
_DE_AGE = re.compile(r'(?i)^(?:germany|deutschland|de|ger|fsk)\s*[:/ -]?\s*(?:fsk\s*[-: ]?\s*)?(?:ab\s*)?(0|6|12|16|18)\b')
_FSK_AGE = re.compile(r'(?i)\bfsk\s*[-: ]?\s*(?:ab\s*)?(0|6|12|16|18)\b|\bfreigegeben ab (0|6|12|16|18)\b|\bohne altersbeschränkung\b')
_US_AGE = {'G': 0, 'TV-Y': 0, 'TV-G': 0, 'TV-Y7': 6, 'PG': 6, 'TV-PG': 6, 'PG-13': 12, 'TV-14': 12, 'R': 16, 'TV-MA': 16, 'NC-17': 18}


def nfo_age(values):
    """(Alter, Quelle) aus den Altersfeldern einer NFO; None ohne verwertbare Angabe."""
    german, us = None, None
    for value in values:
        for part in re.split(r'\s*[/|,;]\s*(?=[A-Za-z])', str(value or '').strip()):
            part = part.strip()
            if not part:
                continue
            m = _DE_AGE.match(part) or _FSK_AGE.search(part)
            if m:
                age = next((int(g) for g in m.groups() if g is not None), 0)
                german = age if german is None else max(german, age)
                continue
            text = re.sub(r'(?i)^(?:rated\s+|us(?:a)?\s*[:/]\s*)', '', part).strip().upper()
            if text in _US_AGE:
                us = _US_AGE[text] if us is None else max(us, _US_AGE[text])
    if german is not None:
        return german, 'NFO (FSK)'
    if us is not None:
        return us, 'NFO (US-Freigabe)'
    return None


def read_nfo(path):
    """Kodi-/Jellyfin-NFO lesen; {} bei Fehler. Reiner URL-Text: nur die IMDb-Kennung."""
    try:
        if os.path.getsize(path) > NFO_MAX:
            return {}
        raw = Path(path).read_bytes()
    except OSError:
        return {}
    text = raw.decode('utf-8', 'replace')
    # 0.6.254 (Code-Review S4): ein sicherer Leser für alle NFO (nfo_streams.safe_root) – beachtet die Kodierung im Kopf
    import nfo_streams
    node = nfo_streams.safe_root(raw)
    if node is None:
        m = IMDB.search(text)
        return {'imdb_id': m.group(1)} if m else {}
    out = {'tag': node.tag.lower()}
    for key in ('title', 'originaltitle', 'showtitle', 'plot', 'outline'):
        if _text(node, key):
            out[key] = _text(node, key)
    for key in ('year', 'season', 'episode', 'runtime'):
        value = _text(node, key)
        if value.isdigit():
            out[key] = int(value)
    if 'year' not in out:
        m = re.match(r'((?:19|20)\d\d)', _text(node, 'premiered') or _text(node, 'aired'))
        if m:
            out['year'] = int(m.group(1))
    genres = [(g.text or '').strip() for g in node.findall('genre') if g.text and g.text.strip()]
    if genres:
        out['genres'] = genres[:10]
    found = nfo_streams.ids(node)       # 0.6.267: ein Kennungsleser mit den Downloads (Code-Review D4)
    if IMDB.fullmatch(found.get('imdb', '')):
        out['imdb_id'] = found['imdb']
    tmdb = nfo_streams.tmdb(node)         # 0.6.273: Reihenfolge tmdb/themoviedb wie bis 0.6.266
    if tmdb.isdigit():
        out['tmdb_id'] = tmdb
    for thumb in list(node.findall('thumb')) + list(node.findall('art/poster')):
        if thumb.tag == 'thumb' and thumb.get('aspect') not in (None, '', 'poster'):
            continue
        url = https_image(thumb.text) or https_image(thumb.get('preview'))
        if url:
            out['poster'] = url[:600]
            break
    # 0.6.187 (Mac-Prüfung 0.6.184: <fsk>12</fsk> als nackte Zahl nicht erkannt): im Feld <fsk> ist eine Zahl die FSK
    age = nfo_age([('FSK ' + el.text.strip()) if t == 'fsk' and (el.text or '').strip().isdigit() else el.text
                   for t in AGE_TAGS for el in node.iter(t)])
    if age:
        out['age'], out['age_source'] = age
    # 0.6.212 (Björn 1.12.: „mehr Infos zu den Schauspielern und Regisseuren … nach dem Vorbild von Infuse oder Jellyfin“):
    # Mitwirkende der NFO (Kodi/Jellyfin: <actor><name/><role/><thumb/></actor>, <director>, <credits>/<writer>)
    cast = []
    for actor in node.findall('actor')[:60]:
        name = _text(actor, 'name')
        if name:
            cast.append({'name': name[:120], 'role': _text(actor, 'role')[:120],
                         'thumb': (https_image(_text(actor, 'thumb')) or '')[:600]})
    if cast:
        out['cast'] = cast
    for key, tags in (('directors', ('director',)), ('writers', ('credits', 'writer'))):
        names = list(dict.fromkeys((e.text or '').strip()[:120] for t in tags for e in node.findall(t) if (e.text or '').strip()))
        if names:
            out[key] = names[:12]
    for key in ('tagline', 'studio', 'country', 'set'):
        value = _text(node, key) if key != 'set' else (_text(node.find('set'), 'name') if node.find('set') is not None
                                                        and len(node.find('set')) else _text(node, 'set'))
        if value:
            out[key] = value[:200]
    seconds = node.find('fileinfo/streamdetails/video/durationinseconds')
    if seconds is not None and (seconds.text or '').strip().isdigit():
        out['seconds'] = int(seconds.text.strip())
    node_set = node.find('set')
    if node_set is not None and str(node_set.get('tmdbcolid') or '').isdigit():
        out['set_id'] = node_set.get('tmdbcolid')              # 0.6.250: TMDB-Sammlung (Jellyfin)
    # 0.6.250 (Björn 1.12.: „Bewertungen von Rotten Tomatoes etc.“): Kodi/Jellyfin schreiben <ratings><rating name max>
    ratings = []
    for r in node.findall('ratings/rating')[:12]:
        try:
            value = float((_text(r, 'value') or '').replace(',', '.'))
            top = float(r.get('max') or 10)
        except ValueError:
            continue
        votes = _text(r, 'votes').replace('.', '').replace(',', '')
        ratings.append({'name': (r.get('name') or 'default').strip().lower()[:40], 'value': value, 'max': top,
                        'votes': int(votes) if votes.isdigit() else 0})
    if not ratings:
        try:
            legacy = float((_text(node, 'rating') or '').replace(',', '.'))
            ratings.append({'name': 'default', 'value': legacy, 'max': 10, 'votes': 0})
        except ValueError:
            pass
    if ratings:
        out['ratings'] = ratings
    return out


def _nfo_stamp(path, single_in_folder, nfo_names=None):
    """0.6.196 (Mac-Prüfung 0.6.195: geänderte NFO ohne geänderte Videodatei wurde nicht neu gelesen): Änderungszeit der
    NFO-Datei des Videos (0 ohne NFO); weicht sie vom gespeicherten Stand ab, wird die Datei neu gelesen.
    0.6.276: ``nfo_names`` – NFO-Dateinamen des Ordners aus dem Auflisten (walk); dann wird nur gefragt, was es gibt
    (keine vergebliche Rückfrage nach movie.nfo bzw. fehlender NFO – auf Freigaben/Dropbox je ein Netzweg)."""
    p = Path(path)
    stamp = 0.0
    for candidate in [p.with_suffix('.nfo')] + ([p.parent / 'movie.nfo'] if single_in_folder else []):
        if nfo_names is not None and candidate.name not in nfo_names:
            continue
        try:
            stamp = max(stamp, float(int(candidate.stat().st_mtime)))
        except OSError:
            continue
    return stamp


def _nfo_for(path, names):
    p = Path(path)
    for candidate in [p.with_suffix('.nfo')] + [p.parent / n for n in names]:
        if candidate.is_file():
            return candidate
    return None


# 0.6.185 (NFO-Probe Pro 29.11.2026: Archiv flach in einem Ordner, je Film „<Dateiname>-poster.jpg“, bei 57 Filmen ohne
# https-Bild in der NFO das einzige Cover): Cover-Datei neben dem Video, immer über den Dateistamm; poster.jpg/folder.jpg
# nur, wenn das Video allein im Ordner liegt (sonst gehörte das Bild nicht sicher zu diesem Film). Nur lesen.
POSTER_SUFFIXES = ('.jpg', '.jpeg', '.png', '.webp')
POSTER_MAX = 12 * 1024 * 1024


def local_poster(path, single_in_folder=False):
    """Pfad der Cover-Datei zu einer Videodatei oder ''."""
    p = Path(path)
    names = [p.stem + '-poster' + ext for ext in POSTER_SUFFIXES[:2]] + [p.stem + '.jpg']
    if single_in_folder:
        names += ['poster.jpg', 'folder.jpg', 'cover.jpg']
    for name in names:
        candidate = p.parent / name
        try:
            if candidate.is_file():
                return str(candidate)
        except OSError:
            continue
    return ''


def _show_poster(path):
    """Cover einer Serie: poster.jpg/folder.jpg im Serien- oder Staffelordner."""
    p = Path(path).parent
    for folder in (p.parent, p):
        for name in ('poster.jpg', 'folder.jpg'):
            try:
                if (folder / name).is_file():
                    return str(folder / name)
            except OSError:
                continue
    return ''


def poster_file(root, item_id):
    """Cover-Datei eines lokalen Titels zum Ausliefern (nur in eingetragenen Archivordnern, nur Bilder) oder None."""
    item_id = str(item_id or '')
    if not re.fullmatch(r'[fse][0-9a-f]{20}', item_id):
        return None
    db = _connect(root)
    try:
        row = db.execute('SELECT local_poster FROM lokal_items WHERE id=?', (item_id,)).fetchone()
    finally:
        db.close()
    path = row[0] if row else ''
    if not path or Path(path).suffix.lower() not in POSTER_SUFFIXES or not allowed(path, dirs(root)):
        return None
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > POSTER_MAX:
            return None
    except OSError:
        return None
    return Path(path)


def _show_nfo(path):
    p = Path(path).parent
    for folder in (p, p.parent):
        candidate = folder / 'tvshow.nfo'
        if candidate.is_file():
            return candidate
    return None


def describe(path, single_in_folder=True, siblings=True):
    """Alles Bekannte zu einer Videodatei: NFO zuerst, sonst der Name."""
    guess = parse_name(path)
    nfo_path = _nfo_for(path, ('movie.nfo',) if single_in_folder else ())
    nfo = read_nfo(nfo_path) if nfo_path else {}
    if nfo.get('title'):
        nfo['title'] = strip_group_tag(nfo['title']) or nfo['title']       # 0.6.315: „[a4e]Chinese Ghost Story“
    # 0.6.315 (Mac-Probe 8.12.): Teil 2 ff. ohne eigene NFO, dessen Teil 1 im selben Ordner eine Folge ist, gehört zu derselben
    # Folge (vorher Film nach dem Dateinamen, z. B. „Hogfather CD2“ neben der Folge „Hogfather CD1“). Ist Teil 1 ein Film,
    # bleibt alles wie bisher (group_parts fasst die Teile zusammen). „CD2“/„Part 2“/„Teil 2“ = dieselbe Folge; „DVD 2“/„Disc 2“ =
    # dieselbe Serie, Folge offen (lieber offen als falsch verbunden).
    if siblings and not nfo and guess['kind'] == 'movie':
        first = first_part_sibling(path)
        if first is not None:
            lead = describe(str(first), False, siblings=False)
            if lead.get('kind') == 'episode':
                own = _part_key(Path(path).stem)
                out = {**lead, 'duration': None, 'nfo': False, 'part_of': first.name, 'part': own[1]}
                out['title'] = ('%s (Teil %d)' % (lead.get('title') or '', own[1])).strip()
                if own[2] in ('dvd', 'disc', 'disk'):
                    # eine weitere Scheibe derselben Serie kann eine andere Folge sein: Serie und Staffel von Teil 1, Folge offen
                    out.update(episode=None, title='%s %d' % ('DVD' if own[2] == 'dvd' else 'Disc', own[1]), summary='')
                return out
    if siblings and guess['kind'] == 'movie' and nfo.get('tag') == 'episodedetails' and 'season' not in nfo and 'episode' not in nfo:
        twin = movie_part_sibling(path)
        if twin:
            # ein Film in mehreren Dateien: Titel, Jahr und Kennungen wie beim anderen Teil (group_parts fasst sie zusammen),
            # die gemessene Laufzeit bleibt die dieser Datei; die NFO-Datei wird nicht angefasst
            nfo = {**twin, 'seconds': nfo.get('seconds'), 'runtime': nfo.get('runtime', 0)}
            nfo['title'] = clean_part_title(nfo.get('title'), any_word=True)
    if guess['kind'] == 'movie' and nfo.get('tag') not in ('movie', 'episodedetails') and _show_nfo(path):
        guess = loose_episode(path)          # 0.6.193: Ordner mit tvshow.nfo enthält Folgen
    # 0.6.182 (Mac-Probe 29.11.: 19 Dateien „Die Schurken von nebenan - S01E01 …“ mit <movie>-NFO und Serien-TMDB-Kennung
    # lagen als Filme): eine Staffel-/Folgenangabe im Dateinamen mit Seriennamen davor gilt auch bei <movie>-NFO als Folge
    if nfo.get('tag') == 'episodedetails' or (guess['kind'] == 'episode' and (nfo.get('tag') != 'movie' or (guess.get('show') and not guess.get('loose')))):
        show_nfo = _show_nfo(path)
        show = read_nfo(show_nfo) if show_nfo else {}
        out = {'kind': 'episode', 'show': show.get('title') or nfo.get('showtitle') or guess.get('show') or _words(Path(path).parent.name),
               'show_year': show.get('year') or guess.get('year'), 'show_imdb': show.get('imdb_id', ''),
               'show_genres': show.get('genres') or [], 'show_plot': show.get('plot', ''), 'show_poster': show.get('poster', ''),
               'show_local_poster': _show_poster(path),
               'show_age': (show['age'], show.get('age_source', '')) if show.get('age') is not None else None,
               'season': nfo.get('season', guess.get('season')), 'episode': nfo.get('episode', guess.get('episode')),
               'title': nfo.get('title') or guess.get('title') or '', 'summary': nfo.get('plot', ''),
               'duration': nfo.get('seconds') or (nfo.get('runtime', 0) * 60) or None, 'nfo': bool(nfo or show)}
        return out
    # 0.6.212 (Björn 1.12.: „Age of Ultron“ zweimal; Mac-Befund: „Marvel's The Avengers (2012).mp4“, „Ostwind (2017).mp4“ und
    # „Rico, Oskar und die Tieferschatten - (2014)“ tragen NFO-Dateien eines anderen Films – Age of Ultron 2015, Ostwind 2013,
    # Predator: Badlands 2025): widerspricht das Jahr im Dateinamen dem Jahr der NFO um mehr als ein Jahr, beschreibt die NFO
    # einen anderen Film. Dann gelten Name und Jahr der Datei; Kennungen, Inhalt, Genres, Freigabe und Cover der NFO entfallen
    # (der Abgleich sucht über den Dateinamen neu). Nur die gemessene Laufzeit der Datei aus der NFO bleibt.
    if nfo and nfo.get('year') and guess.get('year') and abs(int(nfo['year']) - int(guess['year'])) > 1:
        other = '%s (%s)' % (nfo.get('title') or nfo.get('originaltitle') or 'anderer Film', nfo['year'])
        return {'kind': 'movie', 'title': guess['title'] or Path(path).stem, 'year': guess.get('year'), 'imdb_id': '',
                'tmdb_id': '', 'genres': [], 'summary': '', 'poster': '', 'local_poster': '', 'duration': nfo.get('seconds') or None,
                'age': None, 'nfo': False, 'nfo_note': 'NFO-Datei beschreibt einen anderen Film: %s – Angaben aus dem Dateinamen' % other[:160]}
    movie_title = nfo.get('title') or guess['title'] or Path(path).stem
    if _part_key(Path(path).stem):
        movie_title = clean_part_title(movie_title)       # 0.6.319: alle Teile tragen denselben Titel ohne „CD2“/Kürzel
    return {'kind': 'movie', 'title': movie_title,
            'year': nfo.get('year') or guess.get('year'), 'imdb_id': nfo.get('imdb_id', ''), 'tmdb_id': nfo.get('tmdb_id', ''),
            'genres': nfo.get('genres') or [], 'summary': nfo.get('plot') or nfo.get('outline', ''),
            'poster': nfo.get('poster', ''), 'local_poster': local_poster(path, single_in_folder),
            'duration': nfo.get('seconds') or (nfo.get('runtime', 0) * 60) or None,
            'age': (nfo['age'], nfo.get('age_source', '')) if nfo.get('age') is not None else None, 'nfo': bool(nfo),
            'people': _people(nfo)}


def _people(nfo):
    """0.6.212: Mitwirkende und Zusatzangaben der NFO als JSON-Text für die Spalte nfo_people ('' ohne Angaben)."""
    data = {k: nfo[k] for k in ('cast', 'directors', 'writers', 'tagline', 'studio', 'country', 'set', 'set_id', 'ratings') if nfo.get(k)}
    return json.dumps(data, ensure_ascii=False) if data else ''


# ------------------------------------------------------------------ Einlesen

def walk(folder, deadline=None, stats=None, skip=()):
    """Videodateien unterhalb des Ordners: [(Pfad, Größe, Änderungszeit, Videos im selben Ordner)].
    Folgt keinen symbolisch verknüpften Ordnern, überspringt Papierkörbe, Extras und Beispiele.
    ``stats['small']``: übergangene Videos unter MIN_SIZE (0.6.153: in der Oberfläche genannt).
    ``skip``: ausgeschlossene Unterordner (0.6.256) – dort wird nicht hineingeschaut."""
    skip = {str(x).rstrip('/\\') for x in skip or ()}
    out, stack = [], [folder]
    nfos = stats.setdefault('nfo_names', {}) if stats is not None else {}     # 0.6.276: {Ordner: {NFO-Namen}}
    while stack:
        if deadline and time.monotonic() > deadline:
            raise TimeoutError('Zeitbudget')
        current = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        videos = []
        nfos[current] = {e.name for e in entries if e.name[-4:].lower() == '.nfo'}
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    if not SKIP_DIR.match(entry.name) and entry.path.rstrip('/\\') not in skip:
                        stack.append(entry.path)
                elif entry.is_file(follow_symlinks=False) and os.path.splitext(entry.name)[1].lower() in VIDEO \
                        and not SKIP_FILE.search(entry.name):
                    st = entry.stat(follow_symlinks=False)
                    if st.st_size >= MIN_SIZE:
                        videos.append((entry.path, st.st_size, st.st_mtime))
                    elif stats is not None:
                        stats['small'] = stats.get('small', 0) + 1
            except OSError:
                continue
        out += [(p, s, m, len(videos)) for p, s, m in videos]
        if not videos:
            nfos.pop(current, None)
    return out


def _reachable(folder):
    """Ordner da und lesbar (eine abgemeldete Freigabe: Einhängepunkt fehlt oder ist leer und nicht lesbar)."""
    try:
        os.listdir(folder)
        return os.path.isdir(folder)
    except OSError:
        return False


def scan(root, now=None, seconds=1800.0, describe_fn=None):
    """Alle Ordner einlesen (inkrementell). Gibt eine Zusammenfassung je Ordner zurück."""
    now = time.time() if now is None else now
    describe_fn = describe_fn or describe
    started = time.monotonic()
    deadline = started + seconds
    summary = []
    db = _connect(root)
    try:
        described = _get(db, 'describe_version')
        per_folder = {r[0][len('describe_version:'):]: r[1] for r in
                      db.execute("SELECT name, value FROM lokal_state WHERE name LIKE 'describe_version:%'")}
    finally:
        db.close()
    folders = dirs(root)
    skip = excludes(root)
    _PROGRESS.clear()
    _PROGRESS.update(started=now, folders=len(folders), folder_no=0, folder='', files=0, done=0)
    try:
        import diagnostics
        diagnostics.event('lokal_scan_started', folders=len(folders))
    except Exception:
        pass
    for folder in folders:
        _PROGRESS.update(folder_no=_PROGRESS['folder_no'] + 1, folder=folder, files=0, done=0, phase='Ordner durchsuchen')
        entry = {'folder': folder, 'reachable': _reachable(folder), 'new': 0, 'changed': 0, 'gone': 0, 'files': 0}
        db = _connect(root)
        try:
            if not entry['reachable']:
                with db:
                    entry['offline'] = db.execute("UPDATE lokal_items SET state='offline' WHERE folder=? AND state='ok'",
                                                  (folder,)).rowcount
                summary.append(entry)
                continue
            try:
                small = {}
                walk_started = time.monotonic()
                files = walk(folder, deadline, small, [e for e in skip if _inside(e, folder)])
                entry['small'] = small.get('small', 0)
                # 0.6.276 (Koordinator 2.12.: Einlesen ohne neue Dateien 8–14 min): Zeit je Abschnitt, um zu sehen, ob das
                # Auflisten oder das Prüfen je Datei dauert
                entry['walk_seconds'] = round(time.monotonic() - walk_started, 2)
                nfo_names = small.get('nfo_names', {})
            except TimeoutError:
                entry['incomplete'] = True
                summary.append(entry)
                continue
            known = {r['path']: dict(r) for r in db.execute(
                "SELECT id,kind,path,size,mtime,state,nfo_mtime,title,year,nfo FROM lokal_items WHERE folder=? AND kind IN ('movie','episode') "
                "AND state!='gone'", (folder,))}
            if not files and any(r['state'] != 'gone' for r in known.values()):
                # Leerer Einhängepunkt (Freigabe auf Linux/NAS nicht eingehängt): nichts als gelöscht werten, nur offline
                entry['reachable'] = False
                with db:
                    entry['offline'] = db.execute("UPDATE lokal_items SET state='offline' WHERE folder=? AND state='ok'",
                                                  (folder,)).rowcount
                summary.append(entry)
                continue
        finally:
            db.close()
        rows, touched, retired = [], [], []
        # 0.6.187 (Mac-Prüfung 0.6.184: mit einer nicht eingehängten Freigabe las jeder Lauf alle NFO neu): Stand je Ordner
        fresh_describe = described != DESCRIBE_VERSION and per_folder.get(folder) != DESCRIBE_VERSION
        _PROGRESS.update(files=len(files), done=0, phase='Dateien lesen')
        read_started = time.monotonic()
        stamp = lambda p, single: _nfo_stamp(p, single, nfo_names.get(os.path.dirname(p)))
        for path, size, mtime, siblings in files:
            # 0.6.193 (L6): die Zeitgrenze gilt auch beim Lesen der NFO-Dateien (große Serienordner auf Freigaben);
            # Gelesenes wird gespeichert, der Rest folgt im nächsten Lauf (nach 10 min)
            if time.monotonic() > deadline:
                entry['incomplete'] = True
                break
            entry['files'] += 1
            _PROGRESS['done'] = entry['files']
            old = known.pop(path, None)
            if old and not fresh_describe and old['size'] == size and abs((old['mtime'] or 0) - mtime) < 1 and not (
                    old['kind'] == 'movie' and _episode_name(path)) and stamp(path, siblings == 1) == (old.get('nfo_mtime') or 0) and not (
                    old['kind'] == 'episode' and re.fullmatch(r'\(?(?:19|20)\d\d\)?', old.get('title') or '')) and not (
                    # 0.6.261 (H1): Filme mit Datumsanhang im Namen, deren Jahr vorher aus dem Datum kam, einmal neu lesen
                    old['kind'] == 'movie' and not old.get('nfo') and DATE_STAMP.search(os.path.basename(path)) and
                    parse_name(path).get('year') != old.get('year')):
                # 0.6.197 (Mac-Prüfung 0.6.196): Folgen, die vor 0.6.196 „2010“ hießen, einmal neu lesen
                touched.append(old['id'])
                continue
            try:
                info = describe_fn(path, siblings == 1)
                info['nfo_mtime'] = stamp(path, siblings == 1)
            except Exception:
                continue
            if old and old['id'] != _hash('e' if info['kind'] == 'episode' else 'f', path):
                retired.append(old['id'])          # 0.6.182: Datei wechselt von Film zu Folge (neue Kennung)
            rows.append((path, size, mtime, info))
            entry['changed' if old else 'new'] += 1
        entry['read_seconds'] = round(time.monotonic() - read_started, 2)
        db = _connect(root)
        try:
            with db:
                for i in range(0, len(touched), 500):
                    part = touched[i:i + 500]
                    db.execute("UPDATE lokal_items SET seen=?, state='ok' WHERE id IN (%s)" % ','.join('?' * len(part)), [now] + part)
                for path, size, mtime, info in rows:
                    _store(db, folder, path, size, mtime, info, now)
                for old_id in retired:
                    db.execute("UPDATE lokal_items SET state='gone' WHERE id=?", (old_id,))
                for old in ([] if entry.get('incomplete') else known.values()):
                    if old['state'] != 'gone':
                        db.execute("UPDATE lokal_items SET state='gone' WHERE id=?", (old['id'],))
                        entry['gone'] += 1
                _series(db, folder, now)
                if not entry.get('incomplete'):
                    _set(db, 'describe_version:' + folder, DESCRIBE_VERSION)
        finally:
            db.close()
        summary.append(entry)
    db = _connect(root)
    try:
        with db:
            if all(e['reachable'] and not e.get('incomplete') for e in summary):
                _set(db, 'last_success', now)
                _set(db, 'describe_version', DESCRIBE_VERSION)
            _set(db, 'last_attempt', now)
            hours = _int(_get(db, 'rhythm_hours', str(RESCAN // 3600)), RESCAN // 3600)
            hours = hours if hours in RHYTHMS else RESCAN // 3600
            _set(db, 'next_attempt', time.time() + AGAIN_SECONDS if any(e.get('incomplete') for e in summary)
                 else (now + hours * 3600 if hours else 0))
            _set(db, 'last_result', 'ok' if summary and all(e['reachable'] for e in summary) else ('partial' if summary else 'empty'))
            # 0.6.182: Hinweis wie bei den Plattformen (Aufgaben-Zeile); ein erfolgreicher Lauf löscht den alten
            away = [e['folder'] for e in summary if not e['reachable']]
            cut = [e['folder'] for e in summary if e.get('incomplete')]
            _set(db, 'last_error', ('Nicht erreichbar: %s' % ', '.join(away))[:200] if away else
                 ('Nicht fertig eingelesen (Zeitgrenze): %s' % ', '.join(cut))[:200] if cut else '')
            _set(db, 'last_summary', json.dumps(summary))
    finally:
        db.close()
    try:
        import diagnostics
        diagnostics.event('lokal_scan', folders=len(summary), files=sum(e['files'] for e in summary),
                          new=sum(e['new'] for e in summary), changed=sum(e['changed'] for e in summary),
                          gone=sum(e['gone'] for e in summary), offline=sum(1 for e in summary if not e['reachable']),
                          incomplete=sum(1 for e in summary if e.get('incomplete')),
                          small=sum(e.get('small', 0) for e in summary),
                          walk_seconds=round(sum(e.get('walk_seconds', 0) for e in summary), 2),
                          read_seconds=round(sum(e.get('read_seconds', 0) for e in summary), 2), seconds=round(time.monotonic() - started, 2))
    except Exception:
        pass
    return summary


def _store(db, folder, path, size, mtime, info, now):
    _store_item(db, folder, path, size, mtime, info, now)
    db.execute('UPDATE lokal_items SET nfo_mtime=? WHERE id=?',
               (info.get('nfo_mtime') or 0, _hash('e' if info['kind'] == 'episode' else 'f', path)))


def _store_item(db, folder, path, size, mtime, info, now):
    if info['kind'] == 'episode':
        show = info['show'] or 'Unbekannte Serie'
        series_id = _hash('s', folder + '\x00' + show.casefold())
        title = info['title'] or ('Folge %s' % info['episode'] if info.get('episode') is not None else Path(path).stem)
        db.execute('''INSERT INTO lokal_items(id,kind,title,year,duration,genre,summary,poster,series_id,season,episode,imdb_id,
            tmdb_id,nfo,path,folder,size,mtime,state,seen) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'ok',?)
            ON CONFLICT(id) DO UPDATE SET kind=excluded.kind,title=excluded.title,duration=excluded.duration,summary=excluded.summary,
            series_id=excluded.series_id,season=excluded.season,episode=excluded.episode,nfo=excluded.nfo,size=excluded.size,
            mtime=excluded.mtime,state='ok',seen=excluded.seen''',
                   (_hash('e', path), 'episode', title[:240], None, info.get('duration'), '', info.get('summary', '')[:4000], '',
                    series_id, info.get('season'), info.get('episode'), '', '', int(info.get('nfo', False)), path, folder,
                    size, mtime, now))
        # Angaben der Serie (tvshow.nfo) merken; _series legt die Serienzeile an
        age = info.get('show_age') or (None, '')
        db.execute('''INSERT INTO lokal_items(id,kind,title,year,genre,summary,poster,imdb_id,nfo,folder,state,seen,age,age_source,
            local_poster) VALUES(?,'series',?,?,?,?,?,?,?,?,'ok',?,?,?,?) ON CONFLICT(id) DO UPDATE SET
            local_poster=CASE WHEN excluded.local_poster!='' THEN excluded.local_poster ELSE lokal_items.local_poster END,
            age=COALESCE(excluded.age,lokal_items.age),
            age_source=CASE WHEN excluded.age IS NOT NULL THEN excluded.age_source ELSE lokal_items.age_source END,
            year=COALESCE(excluded.year,lokal_items.year),
            genre=CASE WHEN excluded.genre!='' THEN excluded.genre ELSE lokal_items.genre END,
            summary=CASE WHEN excluded.summary!='' THEN excluded.summary ELSE lokal_items.summary END,
            poster=CASE WHEN excluded.poster!='' THEN excluded.poster ELSE lokal_items.poster END,
            imdb_id=CASE WHEN excluded.imdb_id!='' THEN excluded.imdb_id ELSE lokal_items.imdb_id END,
            nfo=MAX(excluded.nfo,lokal_items.nfo),seen=excluded.seen''',
                   (series_id, show[:240], info.get('show_year'), ', '.join(info.get('show_genres') or []),
                    info.get('show_plot', '')[:4000], info.get('show_poster', ''), info.get('show_imdb', ''),
                    int(bool(info.get('show_imdb') or info.get('show_genres'))), folder, now, age[0], age[1],
                    info.get('show_local_poster', '')))
        return
    age = info.get('age') or (None, '')
    _forget_identity(db, _hash('f', path), info)
    db.execute('''INSERT INTO lokal_items(id,kind,title,year,duration,genre,summary,poster,imdb_id,tmdb_id,nfo,path,folder,size,
        mtime,state,seen,age,age_source,local_poster,nfo_note,nfo_people) VALUES(?,'movie',?,?,?,?,?,?,?,?,?,?,?,?,?,'ok',?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
        title=excluded.title,age=excluded.age,age_source=excluded.age_source,local_poster=excluded.local_poster,nfo_note=excluded.nfo_note,
        nfo_people=excluded.nfo_people,
        year=excluded.year,duration=excluded.duration,genre=excluded.genre,summary=excluded.summary,poster=excluded.poster,
        imdb_id=excluded.imdb_id,tmdb_id=excluded.tmdb_id,nfo=excluded.nfo,size=excluded.size,mtime=excluded.mtime,
        state='ok',seen=excluded.seen''',
               (_hash('f', path), info['title'][:240], info.get('year'), info.get('duration'), ', '.join(info.get('genres') or []),
                info.get('summary', '')[:4000], info.get('poster', ''), info.get('imdb_id', ''), info.get('tmdb_id', ''),
                int(info.get('nfo', False)), path, folder, size, mtime, now, age[0], age[1], info.get('local_poster', ''),
                info.get('nfo_note', '')[:300], info.get('people', '')[:60000]))


def _forget_identity(db, item_id, info):
    """0.6.212: wechselt ein Film Titel, Jahr oder NFO-Kennung (NFO eines anderen Films erkannt, NFO ersetzt), gelten Abgleich,
    nachgeladenes Cover und Online-Freigabe des alten Films nicht mehr – sonst zeigte die Kachel weiter dessen Cover und Bewertung."""
    old = db.execute('SELECT title, year, imdb_id, tmdb_id FROM lokal_items WHERE id=?', (item_id,)).fetchone()
    if not old or (old[0], old[1], old[2] or '', old[3] or '') == (info['title'][:240], info.get('year'), info.get('imdb_id', ''),
                                                                    info.get('tmdb_id', '')):
        return False
    db.execute("UPDATE lokal_items SET online_poster='', online_age=NULL, online_age_source='', online_checked=0, wiki_age=NULL "
               "WHERE id=?", (item_id,))
    try:
        db.execute('DELETE FROM lokal_reference_checks WHERE item_id=?', (item_id,))
    except sqlite3.OperationalError:     # Abgleich-Tabelle noch nicht angelegt
        pass
    return True


def _series(db, folder, now):
    """Serienzeilen: erreichbar, solange eine Folge da ist; ohne Folge ausgeblendet."""
    db.execute("""UPDATE lokal_items SET state=CASE WHEN EXISTS(SELECT 1 FROM lokal_items e WHERE e.series_id=lokal_items.id
        AND e.state='ok') THEN 'ok' WHEN EXISTS(SELECT 1 FROM lokal_items e WHERE e.series_id=lokal_items.id AND e.state='offline')
        THEN 'offline' ELSE 'gone' END, seen=CASE WHEN EXISTS(SELECT 1 FROM lokal_items e WHERE e.series_id=lokal_items.id
        AND e.state='ok') THEN ? ELSE seen END WHERE kind='series' AND folder=?""", (now, folder))


# ------------------------------------------------------------------ Katalog (Schnittstelle wie die Film-Plattformen)

def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _summary(root, row, reports=None):
    import lokal_enrichment
    report = (reports if reports is not None else lokal_enrichment.all_cached(root)).get(row['id'])
    # NFO mit IMDb-Nummer (Kodi/Jellyfin-Scraper): ihre Genres gelten wie bei JustWatch als eingeordnet
    out = portal_reference.summary(row.get('genre'), report, identified=bool(row.get('imdb_id')), age=row.get('fsk'))
    if not https_image(row.get('poster')) and not row.get('local_poster'):   # 0.6.185: Cover-Datei geht vor
        # 0.6.184: Cover aus dem Abgleich (TMDB/TVDB/Wikidata-Treffer), wenn weder NFO noch Nachladen eines hatten
        found = https_image(((report or {}).get('metadata') or {}).get('poster'))
        if found:
            out['poster'] = found
            out['poster_source'] = 'Abgleich'
    return out


def effective_age(row):
    """(Alter, Quelle): deutsche NFO-Angabe, TMDB-Freigabe DE, Wikidata-FSK, zuletzt die US-Freigabe der NFO."""
    row = row or {}
    nfo, source = row.get('age'), str(row.get('age_source') or '')
    if nfo is not None and 'FSK' in source:
        return nfo, source
    if row.get('online_age') is not None:
        return row['online_age'], row.get('online_age_source') or 'TMDB'
    if row.get('wiki_age') is not None:
        return row['wiki_age'], 'Wikidata (FSK)'
    if nfo is not None:
        return nfo, source or 'NFO'
    return None, ''


def _public(row):
    row = dict(row)
    row['fsk'], row['age_source'] = effective_age(row)
    row['poster'] = https_image(row.get('poster')) or ('' if row.get('local_poster') else https_image(row.get('online_poster')))
    # 0.6.185: Cover-Datei aus dem Archivordner (über /api/kids-image?lokal=…; auch ohne Netz, z. B. M1 Air im Auto)
    row['local_poster'] = ('/api/kids-image?lokal=%s' % row['id']) if row.get('local_poster') else ''
    # 0.6.185 (NFO-Probe Pro: 9 Filme nur „PG“): eine US-Freigabe ist keine FSK – sie steht als Hinweis da, die Karte
    # zeigt kein „FSK n“ und die Kinderecke nimmt den Titel nicht von selbst auf (Warteliste der Elternansicht)
    if row['fsk'] is not None and 'US' in str(row.get('age_source') or ''):
        row['us_age'], row['fsk'] = row['fsk'], None
    row['file_name'] = os.path.basename(row.get('path') or '')     # 0.6.212 (Björn 1.12.): Dateiname immer sichtbar
    for key in ('age', 'online_age', 'online_age_source', 'online_poster', 'online_checked', 'wiki_age', 'nfo_people'):
        row.pop(key, None)
    row['playable'] = 1 if row['kind'] in ('movie', 'episode') and row['state'] == 'ok' else 0
    row['offline_share'] = row['state'] == 'offline'
    row['local'] = True
    row.pop('path', None)
    if row.get('imdb_id') and not IMDB.fullmatch(row['imdb_id']):
        row['imdb_id'] = ''
    return row


# ------------------------------------------------------------------ Fassungen (0.6.182)
# Björn 29.11.2026: „doppelte Filme in unterschiedlichen Codierungen oder Auflösungen sollen unter einer Kachel
# auftauchen … bei lokalen“. Regeln nach der Probe an seinem Archiv (probe_lokal_doppel, 604 Dateien, 67 Gruppen):
# gleiche Kennung (Zuordnung oder NFO); gleiche Fassung (Director's Cut, Kinofassung …) und gleiche Teilnummer; Laufzeit
# höchstens 10 % verschieden; ein Jahr im Dateinamen passt zum Jahr der Kennung (±1: „Marvel's The Avengers (2012)“
# unter Age of Ultron, „Ostwind (2017)“ unter Ostwind 2013); der Dateititel teilt mindestens ein Wort mit dem Titel
# (Predator: Badlands ≠ „Rico, Oskar und die Tieferschatten“); verschiedene Endnummern („Spring 1“/„Spring 2“) trennen.
RES_RANK = (('2160', 6), ('4k', 6), ('uhd', 6), ('1440', 5), ('1080', 4), ('720', 3), ('576', 2), ('540', 2), ('480', 1), ('sd', 1))
_RES = re.compile(r'(?i)(?:^|[ ._\-\[\(])(2160p|4k|uhd|1440p|1080[pi]|720p|576[pi]|540p|480p)(?=$|[ ._\-\]\)])')
_CODEC = re.compile(r'(?i)(?:^|[ ._\-\[\(])(x265|h\.?265|hevc|x264|h\.?264|avc|av1|xvid|divx|vc-?1|mpeg-?2)(?=$|[ ._\-\]\)])')
_AUDIO = re.compile(r'(?i)(?:^|[ ._\-\[\(])(e-?ac-?3|ac-?3|dts(?:-?hd)?|truehd|atmos|aac|flac|mp3)(?=$|[ ._\-\]\)])')
_EDITION = re.compile(r"(?i)(?:^|[ ._\-\[\(])(director'?s[ ._-]?cut|extended|uncut|unrated|kinofassung|theatrical|final[ ._-]?cut|"
                      r"special[ ._-]?edition|imax|3d|ultimate[ ._-]?edition|redux|langfassung|ungek(?:ü|ue)rzt)(?=$|[ ._\-\]\)])")
_PART = re.compile(r'(?i)(?:^|[ ._\-\[\(])(?:cd|disc|disk|part|teil|pt)[ ._-]?(\d{1,2})(?=$|[ ._\-\]\)])|\((\d{1,2})\s*/\s*\d{1,2}\)')
_STOP = frozenset('der die das the and und ein eine von vom zum zur des dem den mit auf aus for off from les la le el'.split())
VERSION_SPREAD = 0.35     # 0.6.195 (Björn 30.11.: „Fassungen innerhalb eines Films“): Schnittfassungen bis ±35 % in einer Kachel;
                          # größer (Hobbit 161/81 min) = Teile eines geteilten Films, eigene Kacheln


def _norm_words(text):
    # macOS liefert Dateinamen zerlegt (NFD: „o“ + Trema) – vor dem Vergleich zusammensetzen
    text = unicodedata.normalize('NFKC', str(text or '')).casefold().replace('ß', 'ss').replace('ä', 'ae').replace('ö', 'oe').replace('ü', 'ue')
    return re.sub(r'[^0-9a-z]+', ' ', text).split()


def _file_facts(path):
    """Merkmale einer Datei aus ihrem Namen (nur Name, keine Dateizugriffe)."""
    name = os.path.basename(str(path or ''))
    stem, ext = os.path.splitext(name)
    first = lambda rx: (rx.search(stem).group(1).lower().replace('.', '').replace('-', '') if rx.search(stem) else '')
    part = _PART.search(stem)
    guess = parse_name(path) if path else {'title': '', 'year': None}
    words = _norm_words(guess.get('title'))
    res = first(_RES)
    return {'file': name[:200], 'ext': ext.lower().lstrip('.'), 'res': res, 'codec': first(_CODEC), 'audio': first(_AUDIO),
            'edition': re.sub(r'[ ._-]', '', first(_EDITION)).replace("'", ''),
            'part': (part.group(1) or part.group(2)).lstrip('0') if part else '',
            'name_year': guess.get('year'), 'name_words': words, 'episode': guess.get('kind') == 'episode',
            'dir': os.path.dirname(str(path or '')), 'name_title': str(guess.get('title') or ''),
            'tail': words[-1] if words and words[-1].isdigit() and len(words) > 1 else ''}


def _res_rank(res):
    res = str(res or '').lower()
    return next((rank for key, rank in RES_RANK if res.startswith(key)), 0)


def version_label(row):
    """„2160p · H.265 · MKV · 18,2 GB“ – fehlende Angaben entfallen."""
    f = row.get('_facts') or {}
    codec = {'x265': 'H.265', 'h265': 'H.265', 'hevc': 'H.265', 'x264': 'H.264', 'h264': 'H.264', 'avc': 'H.264',
             'av1': 'AV1', 'xvid': 'XviD', 'divx': 'DivX', 'vc1': 'VC-1', 'mpeg2': 'MPEG-2'}.get(f.get('codec'), '')
    audio = {'eac3': 'E-AC-3', 'ac3': 'AC-3', 'dts': 'DTS', 'dtshd': 'DTS-HD', 'truehd': 'TrueHD', 'atmos': 'Atmos',
             'aac': 'AAC', 'flac': 'FLAC', 'mp3': 'MP3'}.get(f.get('audio'), '')
    size = row.get('size') or 0
    gb = ('%.1f GB' % (size / 1e9)).replace('.', ',') if size >= 1e9 else ('%d MB' % round(size / 1e6) if size else '')
    edition = {'directorscut': "Director's Cut", 'extended': 'Extended', 'uncut': 'Uncut', 'theatrical': 'Kinofassung',
               'kinofassung': 'Kinofassung'}.get(f.get('edition'), '')
    return ' · '.join(x for x in (f.get('res', '').replace('4k', '2160p').replace('uhd', '2160p'), codec, audio,
                                  (f.get('ext') or '').upper(), gb, edition) if x) or (f.get('file') or 'Datei')


def _ref_keys(row):
    """Alle Kennungen einer Datei in einer Schreibweise (0.6.199: „IMDb Offline:tt…“ aus dem Abgleich und „imdb:tt…“ aus der
    NFO waren zwei Schlüssel für denselben Film – „101 Dalmatiner“ ×2 mit gleichem Cover)."""
    keys = []
    ref = row.get('reference') or {}
    rid, provider = str(ref.get('id') or ''), str(ref.get('provider') or '')
    if rid:
        if rid.startswith('tt') or provider in ('IMDb Offline', 'OMDb', 'IMDb'):
            keys.append('imdb:' + rid)
        elif provider == 'TMDB':
            keys.append('tmdb:' + rid)
        else:
            keys.append('%s:%s' % (provider.casefold(), rid))
    if row.get('imdb_id'):
        keys.append('imdb:' + str(row['imdb_id']))
    if row.get('tmdb_id'):
        keys.append('tmdb:' + str(row['tmdb_id']))
    return list(dict.fromkeys(keys))


def _ref_key(row):
    keys = _ref_keys(row)
    return keys[0] if keys else ''


def _canonical_keys(rows):
    """{Titel-id: Schlüssel}: Dateien, die eine Kennung teilen (NFO-IMDb hier, Abgleich-TMDB mit derselben IMDb dort), haben
    denselben Schlüssel (kleinster Schlüssel der verbundenen Gruppe)."""
    parent = {}

    def find(k):
        while parent.setdefault(k, k) != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    for row in rows:
        keys = _ref_keys(row)
        for k in keys[1:]:
            a, b = find(keys[0]), find(k)
            if a != b:
                parent[max(a, b)] = min(a, b)
    return {row['id']: find(_ref_keys(row)[0]) for row in rows if _ref_keys(row)}


def _ref_year(row):
    year = (row.get('reference') or {}).get('year')
    return year if isinstance(year, int) else row.get('year')


def _fits_reference(row):
    """Eine Datei darf überhaupt mit anderen zusammengehen: Jahr im Dateinamen passt zur Kennung, Titelwort gemeinsam."""
    f = row['_facts']
    year = _ref_year(row)
    if f.get('name_year') and year and abs(f['name_year'] - year) > 1:
        return False
    words = {w for w in f.get('name_words') or () if len(w) > 2 and w not in _STOP}
    known = _title_words((row.get('reference') or {}).get('title')) | _title_words(row.get('title'))
    if not words or not known or bool(words & known):
        return True
    # 0.6.269 (Mac-Befund D1: „Star Wars_ Eine Neue Hoffnung (Episode IV)“, „Frozen“ unter „Die Eiskönigin“): mit eigener
    # NFO-Kennung darf die Datei mit anderen gehen – aber nur bei gleicher Kennung und gleicher Laufzeit (_strong_pair)
    if row.get('imdb_id'):
        f['loose_words'] = True
        return True
    return False


def _title_words(text):
    return {w for w in _norm_words(text) if len(w) > 2 and w not in _STOP}


def _same_version_group(a, b):
    return not _version_conflict(a, b)


def _ordered_title_words(text):
    return [w for w in _norm_words(text) if len(w) > 2 and w not in _STOP]


def _franchise_prefix(longer, shorter, known):
    """0.6.265 (Björn 1.12.: „Das Imperium schlägt zurück“ ×3, zwei Kacheln): „Star Wars Episode V - Das Imperium schlägt zurück“
    ist derselbe Film wie „Das Imperium schlägt zurück“ – der Zusatz steht als Reihenname VOR dem vollständigen Titel der
    Kennung. Ein Zusatz HINTER dem Titel („Barbie Dreamtopia - Chelsea im Traumland“) bleibt ein anderer Film."""
    if not shorter or len(longer) <= len(shorter) or longer[-1] != shorter[-1] or not set(shorter) <= known:
        return False
    # Diagnose 0.6.259: „Star Wars Episode VII - Das Erwachen der Macht“ neben „Star Wars - Das Erwachen der Macht“ – der Zusatz
    # darf auch zwischen den Titelwörtern stehen, solange der Titel in Reihenfolge enthalten ist und mit demselben Wort endet
    rest = iter(longer)
    return all(word in rest for word in shorter)


STRONG_SPREAD = 0.02


def _strong_pair(a, b):
    """0.6.269 (Mac-Befund D1, Vorschlag Mac): dieselbe IMDb-Nummer aus der eigenen NFO beider Dateien und dieselbe Laufzeit
    (±2 %) ist derselbe Film – unabhängig von den Wörtern im Dateinamen („Star Wars_ … (Episode V)“, englischer Dateiname,
    „Mad Max 2“/„Mad Max II“). Teile (CD1/CD2, „Spring 1“/„Spring 3“) und Jahr im Dateinamen trennen weiter."""
    ia, ib = str(a.get('imdb_id') or ''), str(b.get('imdb_id') or '')
    da, db_ = a.get('duration') or 0, b.get('duration') or 0
    return bool(ia and ia == ib and da and db_ and max(da, db_) / min(da, db_) - 1 <= STRONG_SPREAD)


COPY_SIZE_SPREAD = 0.02


def _same_copy(a, b):
    """0.6.300 (BEFUND-06299-lokal-doppel: Mad Max, Mad Max II, Donnerkuppel je 2× – „Mad Max 1“ neben „Mad Max“, selber Ordner,
    gleiche Kennung, Größe und Laufzeit): eine Endnummer nur auf einer Seite trennt nicht, wenn beide Dateien praktisch gleich groß
    (±2 %) und gleich lang (±2 %) sind und in der Kennungsgruppe keine weitere Datei eine andere Endnummer trägt (lone_tail)."""
    fa, fb = a['_facts'], b['_facts']
    if bool(fa['tail']) == bool(fb['tail']) or not (fa.get('lone_tail') or fb.get('lone_tail')):
        return False
    sa, sb = a.get('size') or 0, b.get('size') or 0
    da, db_ = a.get('duration') or 0, b.get('duration') or 0
    return bool(sa and sb and da and db_ and max(sa, sb) / min(sa, sb) - 1 <= COPY_SIZE_SPREAD
                and max(da, db_) / min(da, db_) - 1 <= STRONG_SPREAD)


def _version_conflict(a, b):
    """Grund, warum zwei Dateien derselben Kennung KEINE Fassungen voneinander sind ('' = Fassungen)."""
    fa, fb = a['_facts'], b['_facts']
    strong = _strong_pair(a, b)
    ta, tb = _title_words(a.get('title')), _title_words(b.get('title'))
    if ta and tb and not ta & tb and not strong:   # eigene Titel ohne gemeinsames Wort (Folgen einer Serie mit Serien-Kennung)
        return 'Titel ohne gemeinsames Wort'
    if (fa.get('loose_words') or fb.get('loose_words')) and not strong:
        return 'Dateiname ohne gemeinsames Wort mit dem Titel der Kennung'
    # 0.6.195: eine andere Schnittfassung (Director's Cut, Kinofassung …) ist eine Fassung desselben Films (Björn 30.11.)
    if fa['part'] != fb['part']:
        return 'Teilnummer verschieden'
    if fa['tail'] != fb['tail'] and (fa['tail'] and fb['tail'] or not strong) and not _same_copy(a, b):
        return 'Endnummer verschieden'
    if fa.get('name_year') and fb.get('name_year') and abs(fa['name_year'] - fb['name_year']) > 1:
        return 'Jahr im Dateinamen verschieden'
    # 0.6.183 (Mac-Prüfung 0.6.182: „Barbie Dreamtopia - Chelsea im Traumland“ unter „Barbie: Dreamtopia“): trägt nur eine
    # Datei einen Zusatz von mindestens zwei Wörtern, der im Titel der Kennung nicht vorkommt, ist es ein anderer Film
    na, nb = _title_words(' '.join(fa.get('name_words') or ())), _title_words(' '.join(fb.get('name_words') or ()))
    known = _title_words((a.get('reference') or {}).get('title')) | _title_words(a.get('title')) | _title_words(b.get('title'))
    prefixed = False
    if na and nb and (na < nb or nb < na) and len((na ^ nb) - known) >= 2 and not strong:
        oa, ob = _ordered_title_words(' '.join(fa.get('name_words') or ())), _ordered_title_words(' '.join(fb.get('name_words') or ()))
        longer, shorter = (oa, ob) if len(oa) > len(ob) else (ob, oa)
        if not _franchise_prefix(longer, shorter, known):
            return 'Zusatztitel in einer Datei'
        prefixed = True
    # 0.6.261: verschiedene Teilnamen bzw. -nummern im Dateinamen selbst („Splendid Spring 1“/„… 2“ unter einem Ordnertitel)
    pa, pb = ' '.join(_norm_words(_part_name(a))), ' '.join(_norm_words(_part_name(b)))
    # mit _strong_pair nur über Ordner hinweg: Teile einer Disc liegen im selben Ordner (Four Seasons)
    if pa and pb and pa != pb and not prefixed and not (strong and fa.get('dir') != fb.get('dir')):
        return 'Teilname verschieden'
    da, db_ = a.get('duration') or 0, b.get('duration') or 0
    if da and db_ and max(da, db_) / min(da, db_) - 1 > VERSION_SPREAD:
        return 'Laufzeit mehr als 35 %% verschieden (%d/%d min)' % (round(da / 60), round(db_ / 60))
    return ''


# 0.6.273 (Mac-Befund 0.6.272 D1: Star Wars ×5, Eiskönigin, 101 Dalmatiner blieben trotz gleicher NFO-Kennung und Laufzeit zwei
# Kacheln; why verglich nur die führende Datei): Trenngründe, die auch gleiche NFO-Kennung + Laufzeit nicht aufheben
HARD_CONFLICTS = ('Teilnummer verschieden', 'Endnummer verschieden', 'Jahr im Dateinamen verschieden', 'Laufzeit mehr als 35')


def _hard_conflict(a, b):
    why = _version_conflict(a, b)
    if why.startswith(HARD_CONFLICTS):
        return why
    # Teilname im selben Ordner: Teile einer Disc (Four Seasons) – bleibt hart
    if why == 'Teilname verschieden' and a['_facts'].get('dir') == b['_facts'].get('dir'):
        return why
    return ''


def _soft_ok(p, q, members):
    """Ein weicher Trenngrund zwischen p und q zählt nicht, wenn eine dritte Datei r der Kachel mit p dieselbe NFO-Kennung und
    Laufzeit hat und q nach den normalen Regeln zu r passt (oder umgekehrt) – p und q sind dann über r derselbe Film."""
    return any((_strong_pair(p, r) and _same_version_group(q, r)) or (_strong_pair(q, r) and _same_version_group(p, r))
               for r in members if r is not p and r is not q)


def _pair_ok(p, q, members):
    if _same_version_group(p, q) or _strong_pair(p, q) and not _hard_conflict(p, q):
        return True
    return not _hard_conflict(p, q) and _soft_ok(p, q, members)


def _joins(row, cluster):
    """Passt die Datei in die Kachel? Zu jeder Datei ohne Trenngrund, als eindeutig gleiche Datei (gleiche NFO-Kennung und
    Laufzeit) ohne harten Grund – oder (0.6.273) über eine dritte Datei, die mit einer der beiden eindeutig gleich ist und zur
    anderen passt. Weiche Gründe (Titelwörter, Zusatztitel, Teilname über Ordner) heben sich nur so auf; harte nie.
    Barbie Dreamtopia/„… – Chelsea“ bleibt getrennt: die Chelsea-Datei passt zu keiner Dreamtopia-Datei."""
    members = cluster + [row]
    return all(_pair_ok(row, m, members) for m in cluster)


def _clusters_merge(a, b):
    members = a + b
    linked = any(_same_version_group(x, y) or _strong_pair(x, y) for x in a for y in b)
    return linked and all(_pair_ok(x, y, members) for x in a for y in b)


def _name_key(row):
    """(Titelwörter, Jahr) aus Kennung, NFO oder Dateiname – None ohne Jahr oder Titel."""
    year = _ref_year(row) or row['_facts'].get('name_year')
    words = ' '.join(_norm_words(row.get('title')))
    return (words, int(year)) if words and isinstance(year, int) else None


def _quality(row):
    return (row.get('state') == 'ok', _res_rank(row['_facts'].get('res')), row.get('size') or 0, row['id'])


# 0.6.274 (Mac-Befund 0.6.273: „101 Dalmatiner“ – eine Fassung 79 min = Zeichentrickfilm 1961, ihre NFO trägt die Kennung des
# Realfilms 1996): weicht eine Fassung (beide ohne Schnittfassungs-Namen) um mehr als RUNTIME_HINT_SPREAD von der führenden ab, zeigt die
# Kachel einen Hinweis „NFO-Kennung prüfen“. Nur Anzeige – Kachel, Kennung und NFO bleiben unverändert.
RUNTIME_HINT_SPREAD = 0.15


def runtime_hint(cluster):
    """{'text', 'ids'} für Fassungen mit deutlich anderer Laufzeit als die führende (cluster[0]), sonst None."""
    lead = cluster[0].get('duration') or 0
    if not lead or (cluster[0].get('_facts') or {}).get('edition'):
        return None
    off = [r for r in cluster[1:] if r.get('duration') and not (r.get('_facts') or {}).get('edition')
           and max(r['duration'], lead) / min(r['duration'], lead) - 1 > RUNTIME_HINT_SPREAD]
    if not off:
        return None
    mins = sorted({round(r['duration'] / 60) for r in off})
    # 0.6.275 (Mac-Befund 0.6.274, Shining 120/144 ohne NFO-Kennung): ohne eigene NFO-Kennung neutral (andere Schnittfassung)
    nfo = {r['id'] for r in off if r.get('imdb_id') or r.get('tmdb_id')}
    # 0.6.276 (Mac-Befund 0.6.275 B1: Shining/Diktator/Kingsman tragen dieselbe Kennung wie die führende Fassung – das tut die
    # falsche Dalmatiner-NFO aber auch; aus der Kennung allein ist Schnittfassung und falsche NFO nicht zu unterscheiden):
    # mit Kennung beide Möglichkeiten nennen, ohne Kennung nur die Schnittfassung
    reason = ('andere Schnittfassung oder falsche NFO-Kennung? Bitte prüfen' if nfo
              else 'möglicherweise eine andere Schnittfassung')
    return {'ids': {r['id'] for r in off}, 'nfo': nfo,
            'text': 'Laufzeit %s statt %d min – %s; MediathekAtlas ändert nichts.' % (
                '/'.join('%d' % m for m in mins) + ' min' if len(mins) > 1 else '%d min' % mins[0], round(lead / 60), reason)}


# 0.6.279 (Air-Diagnose 0.6.278, LD2: Susi und Strolch 76 min unter der Kennung von 2019, 101 Dalmatiner 79 min unter der von
# 1996, Dumbo 112 min unter der von 1941 – als eigene Kacheln ohne jeden Hinweis): Laufzeit der Datei gegen die Laufzeit, die
# das IMDb-Archiv zur Kennung nennt. Nur Anzeige „NFO-Kennung prüfen“; Kachel, Kennung und NFO bleiben unverändert.
REFERENCE_RUNTIME_SPREAD = 0.25
_REF_MINUTES = {}


def _reference_minutes(tconsts):
    """{tt: Minuten} aus dem lokalen IMDb-Archiv (ohne Netz); fehlt das Archiv, leer."""
    want = [t for t in tconsts if t not in _REF_MINUTES]
    if want:
        try:
            import imdb_archive
            archive = imdb_archive.ACTIVE
            reader = archive._reader() if archive and getattr(archive, 'updated', 0) else None
        except Exception:
            reader = None
        if reader is None:
            return {t: _REF_MINUTES[t] for t in tconsts if t in _REF_MINUTES}
        if len(_REF_MINUTES) > 50000:
            _REF_MINUTES.clear()
        for i in range(0, len(want), 500):
            chunk = want[i:i + 500]
            try:
                found = dict(reader.execute('SELECT tconst, runtimeMinutes FROM title_basics WHERE tconst IN (%s)'
                                            % ','.join('?' * len(chunk)), chunk).fetchall())
            except Exception:
                return {t: _REF_MINUTES[t] for t in tconsts if t in _REF_MINUTES}
            for t in chunk:
                try:
                    _REF_MINUTES[t] = int(found.get(t) or 0)
                except (TypeError, ValueError):
                    _REF_MINUTES[t] = 0
    return {t: _REF_MINUTES.get(t, 0) for t in tconsts}


def _row_tconst(row):
    if str(row.get('imdb_id') or '').startswith('tt'):
        return str(row['imdb_id'])
    return next((k[5:] for k in _ref_keys(row) if k.startswith('imdb:tt')), '')


def reference_runtime_hints(rows, minutes=None):
    """Hinweis an Kacheln, deren Datei deutlich anders lang ist als der Film der Kennung. Nicht bei Teilen, Schnittfassungen
    mit Namen, Kacheln mit eigenem Fassungs-Hinweis und Dateien unter 20 min."""
    todo = []
    for r in rows:
        f = r.get('_facts') or {}
        if r.get('runtime_hint') or r.get('parts') or f.get('part') or f.get('edition') or f.get('episode'):
            continue
        if (r.get('duration') or 0) < 1200:
            continue
        t = _row_tconst(r)
        if t:
            todo.append((r, t))
    if not todo:
        return rows
    ref = minutes if minutes is not None else _reference_minutes(sorted({t for _, t in todo}))
    for r, t in todo:
        want = (ref.get(t) or 0) * 60
        have = r['duration']
        if want and max(want, have) / min(want, have) - 1 > REFERENCE_RUNTIME_SPREAD:
            # 0.6.280 (Mac-Befund 0.6.279 H1: Die zwei Türme 235/179, Der mit dem Wolf tanzt 237/181 = Langfassungen)
            why = ('andere Fassung (z. B. Extended) oder falsche NFO-Kennung?' if have > want
                   else 'falsche NFO-Kennung oder gekürzte Fassung?')
            r['runtime_hint'] = ('Datei %d min, der Film der Kennung %d min – %s Bitte prüfen; MediathekAtlas ändert nichts.'
                                 % (round(have / 60), round(want / 60), why))
            r['runtime_reference_off'] = True
    return rows


# 0.6.310 (BEFUND-06299-lokal-doppel, M4: „2012“ – Kachel 1 mit NFO-Kennung tmdb:124082 und Jahr 2012, 158 min; Kachel 2 „2012“ (2009,
# tt1190080), ebenfalls 158 min): gleicher Titel, gleiche Laufzeit (±TWIN_SPREAD), verschiedene Kennungen – wahrscheinlich derselbe Film
# mit falscher NFO-Kennung an einer Kachel. Hinweis an der Kachel, deren Kennung nicht durch das IMDb-Archiv (Laufzeit) gestützt ist;
# sind beide gestützt oder beide nicht, an keiner bzw. an beiden ohne IMDb-Kennung. Nur Anzeige; Kachel, Kennung und NFO bleiben.
TWIN_SPREAD = 0.02


def twin_tile_hints(rows, minutes=None):
    groups = {}
    for r in rows:
        f = r.get('_facts') or {}
        if r.get('parts') or f.get('part') or f.get('edition') or f.get('episode') or (r.get('duration') or 0) < 1200:
            continue
        words = ' '.join(_norm_words(r.get('title')))
        if words and _ref_keys(r):
            groups.setdefault(words, []).append(r)
    # 0.6.311 (BEFUND-06310: „2012“ blieb unmarkiert, weil die richtige Kachel zwei Fassungen hat – 151,4 und 158,0 min – und
    # nur die Laufzeit der Hauptfassung zählte): alle Fassungen einer Kachel vergleichen
    def lengths(r):
        return {d for d in [r.get('duration')] + [v.get('duration') for v in r.get('versions') or []] if d and d > 0}

    def match(a, b):
        hits = [(x, y) for x in lengths(a) for y in lengths(b) if max(x, y) / min(x, y) - 1 <= TWIN_SPREAD]
        return min(hits, key=lambda h: max(h) / min(h)) if hits else None
    pairs = []
    for g in groups.values():
        for i, a in enumerate(g):
            for b in g[i + 1:]:
                m = None if set(_ref_keys(a)) & set(_ref_keys(b)) else match(a, b)
                if m:
                    pairs.append((a, b, {id(a): m[0], id(b): m[1]}))
    if not pairs:
        return rows
    tconsts = sorted({t for a, b, _ in pairs for t in (_row_tconst(a), _row_tconst(b)) if t})
    ref = minutes if minutes is not None else _reference_minutes(tconsts)

    def backed(r):
        t = _row_tconst(r)
        want = (ref.get(t) or 0) * 60 if t else 0
        return bool(want) and any(max(want, d) / min(want, d) - 1 <= REFERENCE_RUNTIME_SPREAD for d in lengths(r))
    for a, b, same in pairs:
        for weak, strong in ((a, b), (b, a)):
            if backed(weak) or weak.get('runtime_hint'):
                continue
            if backed(strong) or not _row_tconst(weak):
                weak['runtime_hint'] = ('Gleicher Titel und gleiche Laufzeit (%d min) wie eine andere Kachel mit anderer Kennung – '
                                        'vielleicht derselbe Film mit falscher NFO-Kennung. Bitte prüfen; MediathekAtlas ändert nichts.'
                                        % round(same[id(weak)] / 60))
                weak['runtime_reference_off'] = True
                weak['twin_hint'] = True
    return rows


def group_versions(rows):
    """Filme gleicher Kennung als Fassungen einer Kachel: die beste (abspielbar, höchste Auflösung, größte Datei) bleibt
    mit ``versions`` (alle Fassungen, beste zuerst), die übrigen entfallen aus der Liste. Reihenfolge bleibt erhalten."""
    canon = _canonical_keys(rows)
    rk = lambda r: canon.get(r['id'], '')
    buckets = {}
    for row in rows:
        key = rk(row)
        if key and row.get('_facts') and not row['_facts'].get('episode') and _fits_reference(row):
            buckets.setdefault(key, []).append(row)
    # 0.6.195 (Björn 30.11.: „101 Dalmatiner“ (1996) ×2, „Ab in den Knast“ (2006) ×3 als eigene Kacheln, während der Abgleich
    # mit ~9 Titeln/min noch lief): ohne Kennung gilt gleicher Titel + gleiches Jahr als derselbe Film; eine Datei ohne
    # Kennung tritt der einen Kennung gleichen Titels und Jahres bei. Zwei verschiedene Kennungen werden nie verbunden.
    by_name = {}
    for row in rows:
        if row.get('_facts') and not row['_facts'].get('episode'):
            nk = _name_key(row)
            if nk:
                by_name.setdefault(nk, []).append(row)
    for nk, members in by_name.items():
        if len(members) < 2:
            continue
        keys = {rk(r) for r in members if rk(r) and _fits_reference(r)}
        loose = [r for r in members if not rk(r)]
        if len(keys) > 1:
            # 0.6.199: gleicher Titel und gleiches Jahr mit Kennungen verschiedener Datenbanken (eine Datei per NFO bei IMDb, die
            # andere per Abgleich bei TMDB) ist derselbe Film; zwei Einträge derselben Datenbank bleiben getrennt (Remakes)
            providers = [k.split(':', 1)[0] for k in keys]
            if len(set(providers)) < len(providers):
                continue
            ordered = sorted(keys)
            for other in ordered[1:]:
                buckets.setdefault(ordered[0], []).extend(buckets.pop(other, []))
            keys = {ordered[0]}
        if not loose:
            continue
        target = next(iter(keys)) if keys else 'name:%s:%s' % nk
        buckets.setdefault(target, []).extend(loose)
    # 0.6.196 (Mac-Prüfung 0.6.195: „2 Fast 2 Furious“ ohne Jahr im Namen neben „(2003)“): eine Datei ohne Jahr und ohne
    # Kennung tritt der einen Kennung desselben Titels bei – nur wenn es genau eine gibt
    by_words = {}
    for row in rows:
        if row.get('_facts') and not row['_facts'].get('episode'):
            words = ' '.join(_norm_words(row.get('title')))
            if words:
                by_words.setdefault(words, []).append(row)
    for members in by_words.values():
        yearless = [r for r in members if not rk(r) and not _name_key(r)]
        keys = {rk(r) for r in members if rk(r) and _fits_reference(r)}
        keys = {k for k in keys if k in buckets} or keys
        if yearless and len(keys) == 1:
            buckets.setdefault(next(iter(keys)), []).extend(yearless)
        elif yearless and not keys:
            # 0.6.300 (BEFUND-06299-lokal-doppel: „Star Wars Vintage: Ewoks“ 2×, beide ohne Kennung, gleiche Größe und Laufzeit, Jahr nur
            # bei einer): ohne jede Kennung tritt die Datei ohne Jahr der einen Datei(gruppe) gleichen Titels MIT Jahr bei
            named = {_name_key(r) for r in members if not rk(r) and _name_key(r)}
            if len(named) == 1:
                nk = next(iter(named))
                target = 'name:%s:%s' % nk
                if target not in buckets:
                    buckets[target] = [r for r in members if not rk(r) and _name_key(r) == nk]
                buckets[target].extend(yearless)
    in_dir = {}
    for r in rows:
        if r.get('_facts') and r['_facts'].get('dir'):
            in_dir.setdefault(r['_facts']['dir'], set()).add(rk(r))
    drop = set()
    for bkey, members in buckets.items():
        if len(members) < 2:
            continue
        # 0.6.261: Teile mit eigenem Namen im eigenen Ordner („Splendid Spring“, „… Summer“) sind keine Fassungen
        if _named_parts(members, in_dir, bkey):
            continue
        tails = {r['_facts']['tail'] for r in members if r['_facts'].get('tail')}
        for r in members:
            r['_facts']['lone_tail'] = len(tails) == 1 and not str(r['_facts'].get('part') or '')
        clusters = []
        # 0.6.196 (Mac-Prüfung 0.6.195: 160 / 178 Extended / 240 min → „240+178“ und „160“ allein, weil die größte Datei
        # zuerst kam): nach Laufzeit gruppieren (kürzeste zuerst, ohne Laufzeit zuletzt), die beste Fassung führt die Kachel
        for row in sorted(members, key=lambda r: (not r.get('duration'), r.get('duration') or 0)):
            home = next((c for c in clusters if _joins(row, c)), None)
            if home is None:
                clusters.append([row])
            else:
                home.append(row)
        # 0.6.273: Reihenfolge darf nicht entscheiden – Kacheln nachträglich zusammenlegen, wenn jedes Paar nach _joins passt
        merged = True
        while merged and len(clusters) > 1:
            merged = False
            for i in range(len(clusters)):
                for j in range(i + 1, len(clusters)):
                    a_, b_ = clusters[i], clusters[j]
                    if _clusters_merge(a_, b_):
                        a_.extend(b_)
                        del clusters[j]
                        merged = True
                        break
                if merged:
                    break
        for cluster in clusters:
            if len(cluster) < 2:
                continue
            # 0.6.197 (Mac-Prüfung 0.6.196: „2 Fast 2 Furious.mp4“ ohne Jahr führte die Kachel, die dann kein Jahr zeigte):
            # eine Datei mit Kennung führt, unter ihnen die beste
            # 0.6.200 (Mac-Prüfung 0.6.199: Paddington-Kachel trug nur tmdb, weil die TMDB-Datei vorn stand): eine Datei mit
            # IMDb-Nummer führt vor einer nur mit TMDB
            # 0.6.201 (Mac-Prüfung 0.6.200: der Abgleich gab der TMDB-Datei dieselbe tt-Nummer, 720p entschied wieder): zuerst die
            # Datei mit IMDb-Nummer aus der eigenen NFO, dann die mit IMDb-Nummer aus dem Abgleich
            cluster.sort(key=lambda r: (bool(rk(r)), bool(r.get('imdb_id')), any(k.startswith('imdb:') for k in _ref_keys(r)),
                                        _quality(r)), reverse=True)
            main = cluster[0]
            minutes = {round((r.get('duration') or 0) / 60) for r in cluster if r.get('duration')}
            spread = len(minutes) > 1 and max(minutes) - min(minutes) > max(2, min(minutes) * .03)
            label = lambda r: version_label(r) + (' · %d min' % round(r['duration'] / 60) if spread and r.get('duration') else '')
            main['versions'] = [{'id': r['id'], 'label': label(r), 'file': r['_facts']['file'], 'duration': r.get('duration'),
                                 'playable': r.get('playable', 0), 'offline_share': r.get('offline_share', False),
                                 'resolution': r['_facts'].get('res') or ''} for r in cluster]
            hint = runtime_hint(cluster)
            if hint:
                main['runtime_hint'] = hint['text']
                for v in main['versions']:
                    if v['id'] in hint['ids']:
                        v['runtime_off'] = 'nfo' if v['id'] in hint['nfo'] else 'cut'
            # 0.6.188 (Mac-Prüfung 0.6.187: Narnia ohne FSK, weil nur eine Nebenfassung eine NFO-Freigabe hatte): dieselbe
            # Kachel übernimmt Freigabe (die strengste deutsche) und Cover aus den anderen Fassungen
            if main.get('fsk') is None:
                aged = [r for r in cluster[1:] if isinstance(r.get('fsk'), int)]
                if aged:
                    best = max(aged, key=lambda r: r['fsk'])
                    main['fsk'], main['age_source'] = best['fsk'], best.get('age_source') or ''
                    main.pop('us_age', None)
                elif main.get('us_age') is None:
                    us = [r for r in cluster[1:] if isinstance(r.get('us_age'), int)]
                    if us:
                        main['us_age'] = max(r['us_age'] for r in us)
            # 0.6.201: fehlt der führenden Datei eine Kennung aus der NFO, gilt die einer anderen Fassung (Bewertung, Altersangabe)
            for field in ('imdb_id', 'tmdb_id'):
                if not main.get(field):
                    main[field] = next((r[field] for r in cluster[1:] if r.get(field)), main.get(field) or '')
            if not main.get('poster') and not main.get('local_poster'):
                donor = next((r for r in cluster[1:] if r.get('poster') or r.get('local_poster')), None)
                if donor:
                    main['poster'], main['local_poster'] = donor.get('poster') or '', donor.get('local_poster') or ''
            drop |= {r['id'] for r in cluster[1:]}
    return group_parts([r for r in rows if r['id'] not in drop], rows)


# ------------------------------------------------------------------ Teile eines Titels (0.6.261)
# Björn 1.12.2026 22:33: „The Four Seasons“ 4× (54/62 min, eine Kennung) ist der Rip einer Blu-ray mit vier Teilen
# (Frühling … Winter) – eine Kachel mit Teil 1–4, nicht vier Kacheln und nicht vier Fassungen. Teile sind Dateien derselben
# Kennung im selben Ordner, die keine Fassungen voneinander sind, und zwar nur, wenn es eindeutig ist:
#  a) jede trägt eine eigene Teil- oder Endnummer („CD1“/„CD2“, „Part 2“, „Splendid Spring 1“ … „4“), oder
#  b) der Ordner gehört ganz diesem Titel (keine Datei einer anderen oder gar keiner Kennung) und jede Datei hat einen eigenen
#     Teilnamen aus Wörtern (≥3 Buchstaben), der nicht im Titel steht („Splendid Spring.mkv“ … in „The Four Seasons (2002)/“).
# Ein Jahr im Dateinamen, das nicht zur Kennung passt, schließt aus (Ostwind 2013/2017). Im Zweifel bleiben es eigene Kacheln.
SEASON_ORDER = {'fruehling': 1, 'fruehjahr': 1, 'spring': 1, 'sommer': 2, 'summer': 2, 'herbst': 3, 'autumn': 3, 'fall': 3,
                'winter': 4}


def _part_name(row):
    """Teilname aus dem Dateinamen ohne die Wörter des Titels: „Splendid Spring 1“."""
    f = row['_facts']
    title = _norm_words(row.get('title')) + _norm_words((row.get('reference') or {}).get('title'))
    known = set(title)
    # Dateiname selbst (der erkannte Titel kann aus dem Ordnernamen stammen: „The Four Seasons (2002)/Splendid Spring.mkv“)
    stem = unicodedata.normalize('NFKC', os.path.splitext(f.get('file') or '')[0])
    stem = re.sub(r'\[[^\]]*\]|\((?:19|20)\d\d\)|(?<!\d)(?:19|20)\d\d(?!\d)', ' ', stem)
    for rx in (_RES, _CODEC, _AUDIO):
        stem = rx.sub(' ', stem)
    words = [w for w in re.split(r'[\s._\-–—:()\[\],]+', stem) if w]
    # 0.6.273 (Probe D1 am Mac: „Terminator 2 … 240p“, „Die Eiskönigin … Kopieren 1“): jede Auflösung (auch 240p/360p) und
    # Kopie-Vermerke („Kopie 2“, „Kopieren 1“, „copy“) samt ihrer Nummer sind kein Teilname
    kept, skip_number = [], False
    for w in words:
        low = w.casefold()
        if _ANY_RES.fullmatch(low) or low in _COPY_WORDS:
            skip_number = low in _COPY_WORDS
            continue
        if skip_number and w.isdigit():
            skip_number = False
            continue
        skip_number = False
        kept.append(w)
    rest = [w for w in kept if not (_norm_words(w) and set(_norm_words(w)) <= known | _RELEASE_WORDS)]
    return ' '.join(rest).strip()[:80]


_ANY_RES = re.compile(r'\d{3,4}[pi]|[248]k|uhd|hd|sd|fullhd')
_COPY_WORDS = frozenset(('kopie', 'kopieren', 'copy', 'kopia', 'copie'))


# Wörter, die eine Fassung beschreiben, keinen Teil (Sprache, Schnitt, Bearbeitung)
_RELEASE_WORDS = frozenset('german deutsch english englisch dl ger eng multi dubbed subbed ov omu omdu untertitel sub subs dual '
                           'theatrical kinofassung extended uncut unrated directors cut final special edition imax 3d remastered '
                           'restored remux bluray blu ray bdrip brrip webrip web dl hdtv dvdrip dvd'.split())


def _part_marker(row):
    """Teil- oder Endnummer; eine Endnummer, die zum Titel gehört („Rio 2“), zählt nicht."""
    f = row['_facts']
    if str(f.get('part') or '').isdigit():
        return int(f['part'])
    # Endnummer aus dem Dateinamen selbst (der erkannte Titel kann vom Ordner stammen)
    own = _norm_words(_part_name(row))
    tail = own[-1] if own and own[-1].isdigit() else str(f.get('tail') or '')
    title = set(_norm_words(row.get('title'))) | set(_norm_words((row.get('reference') or {}).get('title')))
    return int(tail) if tail.isdigit() and tail not in title else None


def _named_parts(members, in_dir, key):
    """Alle Dateien im selben, nur diesem Titel gehörenden Ordner, jede mit eigenem Teilnamen aus Wörtern."""
    dirs_ = {r['_facts'].get('dir') for r in members}
    if len(members) < 2 or len(dirs_) != 1 or not next(iter(dirs_)) or in_dir.get(next(iter(dirs_))) != {key}:
        return False
    names = [' '.join(_norm_words(_part_name(r))) for r in members]
    return all(any(len(w) >= 3 and w.isalpha() for w in n.split()) for n in names) and len(set(names)) == len(names)


def _part_order(row):
    f = row['_facts']
    marker = _part_marker(row)
    season = next((SEASON_ORDER[w] for w in _norm_words(_part_name(row)) if w in SEASON_ORDER), 9)
    return (marker if marker is not None else 99, season, (f.get('file') or '').casefold())


def _join_unkeyed_parts(groups, in_dir):
    """0.6.285 (Air-Diagnose 7.12. abends, LD1b: Firefox/Rookie – ein Teil bekam später eine Kennung, der andere nicht, und die
    Kachel zerfiel wieder): Teile ohne Kennung (CD1/CD2 …) schließen sich der Kennung an, wenn im Ordner genau diese eine Kennung
    vorkommt, alle Teile eine ausdrückliche Teilnummer tragen und Titel und Jahr (±1) übereinstimmen. Nur Anzeige: Kennung und NFO
    der Dateien bleiben unverändert."""
    for nkey in [k for k in groups if k[0].startswith('name:')]:
        folder = nkey[1]
        keys = in_dir.get(folder, set()) - {''}
        if len(keys) != 1:
            continue
        target = (next(iter(keys)), folder)
        keyed = groups.get(target)
        loose = groups[nkey]
        if not keyed or not all(str(r['_facts'].get('part') or '').isdigit() for r in keyed + loose):
            continue
        names = {_name_key(r) for r in loose}
        keyed_names = {_name_key(r) for r in keyed}
        if len(names) != 1 or None in keyed_names or None in names:
            continue
        words, year = next(iter(names))
        if not all(w == words and abs(y - year) <= 1 for w, y in keyed_names):
            continue
        keyed.extend(loose)
        del groups[nkey]


def group_parts(rows, all_rows=None):
    """Kacheln (nach der Fassungs-Gruppierung) derselben Kennung im selben Ordner als Teile einer Kachel: Teil 1 führt die
    Kachel mit ``parts`` (alle Teile in Reihenfolge, je mit ihren Fassungen); die übrigen Teile entfallen aus der Liste."""
    all_rows = rows if all_rows is None else all_rows
    canon = _canonical_keys(all_rows)
    rk = lambda r: canon.get(r['id'], '')
    # welche Kennungen in einem Ordner vorkommen ('' = Datei ohne Kennung)
    in_dir = {}
    for r in all_rows:
        f = r.get('_facts')
        if f and f.get('dir'):
            in_dir.setdefault(f['dir'], set()).add(rk(r))
    groups = {}
    for r in rows:
        f = r.get('_facts')
        if not f or f.get('episode') or not f.get('dir'):
            continue
        if not rk(r):
            # 0.6.279 (Air-Diagnose 0.6.278, LD1: neun Filme in zwei Teilen ohne Kennung – Firefox, Heartbreak Ridge … – blieben
            # zwei Kacheln): ohne Kennung nur mit ausdrücklicher Teilnummer (CD1/CD2, part1/part2) bei gleichem Titel und
            # gleichem Jahr im selben Ordner; Teilnamen aus Wörtern brauchen weiter eine Kennung
            nk = _name_key(r)
            if str(f.get('part') or '').isdigit():
                # 0.6.319 (BEFUND-06317 H1: Steamboy, Devil Man, Porco Rosso … ohne Kennung und ohne Jahr blieben zwei Kacheln;
                # Teil 2 trägt oft noch „… CD2“ im NFO-Titel): zuerst zählt der Dateiname ohne Teilangabe – gleicher Namensstamm
                # im selben Ordner mit ausdrücklicher Teilnummer –, sonst wie bisher gleicher Titel und gleiches Jahr
                pk = _part_key(os.path.splitext(str(f.get('file') or ''))[0])
                if pk:
                    groups.setdefault(('name:stem:' + pk[0], f['dir']), []).append(r)
                elif nk:
                    groups.setdefault(('name:%s|%d' % nk, f['dir']), []).append(r)
            continue
        year = _ref_year(r)
        if f.get('name_year') and year and abs(f['name_year'] - year) > 1:
            continue
        groups.setdefault((rk(r), f['dir']), []).append(r)
    _join_unkeyed_parts(groups, in_dir)
    drop = set()
    for (key, folder), members in groups.items():
        if len(members) < 2:
            continue
        markers = [_part_marker(r) for r in members]
        numbered = None not in markers and len(set(markers)) == len(markers)
        named = not key.startswith('name:') and _named_parts(members, in_dir, key)
        if not numbered and not named:
            continue
        # zwei Dateien gleicher Laufzeit und gleichen Teilnamens wären Fassungen – das hat group_versions schon entschieden
        members = sorted(members, key=_part_order)
        main = members[0]
        total = sum(r.get('duration') or 0 for r in members)
        main['parts'] = [{'id': r['id'], 'number': i, 'name': _part_name(r), 'file': r['_facts']['file'],
                          'duration': r.get('duration'), 'playable': r.get('playable', 0),
                          'offline_share': r.get('offline_share', False),
                          'versions': r.get('versions') or [], 'runtime_hint': r.get('runtime_hint') or ''}
                         for i, r in enumerate(members, 1)]
        main.pop('runtime_hint', None)        # 0.6.274: Hinweis gehört zum Teil, nicht zum ganzen Titel
        main['parts_duration'] = total or None
        if not main.get('poster') and not main.get('local_poster'):
            donor = next((r for r in members[1:] if r.get('poster') or r.get('local_poster')), None)
            if donor:
                main['poster'], main['local_poster'] = donor.get('poster') or '', donor.get('local_poster') or ''
        if main.get('fsk') is None:
            aged = [r for r in members[1:] if isinstance(r.get('fsk'), int)]
            if aged:
                best = max(aged, key=lambda r: r['fsk'])
                main['fsk'], main['age_source'] = best['fsk'], best.get('age_source') or ''
        drop |= {r['id'] for r in members[1:]}
    rows = [r for r in rows if r['id'] not in drop]
    rows = _cross_folder_parts(rows, rk)
    return _split_as_version(rows, rk)


PART_SIZE_SPREAD = 0.15


def _parts_entry(members):
    return [{'id': r['id'], 'number': i, 'name': _part_name(r), 'file': r['_facts']['file'], 'duration': r.get('duration'),
             'playable': r.get('playable', 0), 'offline_share': r.get('offline_share', False),
             'versions': r.get('versions') or [], 'runtime_hint': r.get('runtime_hint') or ''} for i, r in enumerate(members, 1)]


def _cross_folder_parts(rows, rk):
    """0.6.300 (BEFUND-06299-lokal-doppel, Björn 8.12.: „Ab in den Knast“ ×3 – „cd1“ und „cd2“ in zwei verschiedenen Ordnern): Teile
    derselben Kennung über Ordner hinweg nur, wenn es eindeutig ist – jede Datei trägt eine ausdrückliche Teilnummer (CD1/CD2,
    part1/part2 …), die Nummern sind genau 1..n, alle haben dieselbe Endung und fast dieselbe Größe (±15 %), es gibt je Nummer
    genau eine Datei, UND derselbe Film liegt auch als ganze Datei vor (dann wird die geteilte Fassung dessen zweite Fassung,
    _split_as_version). Ohne ganze Datei bleiben Teile in verschiedenen Ordnern wie seit 0.6.261 getrennt."""
    whole = {rk(r) for r in rows if rk(r) and r.get('_facts') and not r['_facts'].get('episode') and not r.get('parts')
             and not str(r['_facts'].get('part') or '').isdigit()}
    by_key = {}
    for r in rows:
        f = r.get('_facts')
        if not f or f.get('episode') or r.get('parts') or not rk(r) or not str(f.get('part') or '').isdigit():
            continue
        by_key.setdefault(rk(r), []).append(r)
    drop = set()
    for key, members in by_key.items():
        if len(members) < 2 or len({r['_facts'].get('dir') for r in members}) < 2 or key not in whole:
            continue
        numbers = sorted(int(r['_facts']['part']) for r in members)
        if numbers != list(range(1, len(members) + 1)) or len({r['_facts'].get('ext') for r in members}) != 1:
            continue
        sizes = [r.get('size') or 0 for r in members]
        if not all(sizes) or max(sizes) / min(sizes) - 1 > PART_SIZE_SPREAD:
            continue
        members = sorted(members, key=lambda r: int(r['_facts']['part']))
        main = members[0]
        main['parts'] = _parts_entry(members)
        main.pop('runtime_hint', None)
        # gleiche Laufzeit bei allen Teilen = Laufzeit der Kennung, nicht der Dateien – dann keine Summe
        durations = [r.get('duration') or 0 for r in members]
        main['parts_duration'] = (sum(durations) or None) if len(set(durations)) > 1 else (durations[0] or None)
        main['parts_folders'] = len({r['_facts'].get('dir') for r in members})
        drop |= {r['id'] for r in members[1:]}
    return [r for r in rows if r['id'] not in drop]


def _split_as_version(rows, rk):
    """0.6.300: ein Titel als ganze Datei UND als Teile (CD1+CD2) derselben Kennung ist ein Film in zwei Fassungen – eine Kachel.
    Die ganze Datei führt (spielt ohne Wechsel); die geteilte Fassung steht unter „Fassungen“ mit ihren Teilen (``parts`` im
    Eintrag). Nur bei genau einer geteilten Fassung und passender Gesamtlaufzeit (±35 %, sofern bekannt)."""
    split = {}
    for r in rows:
        if len(r.get('parts') or []) > 1 and rk(r):
            split.setdefault(rk(r), []).append(r)
    drop = set()
    for r in rows:
        f = r.get('_facts') or {}
        key = rk(r)
        if not key or r.get('parts') or f.get('episode') or str(f.get('part') or '').isdigit() or len(split.get(key, [])) != 1:
            continue
        other = split[key][0]
        if other['id'] in drop:
            continue
        whole, total = r.get('duration') or 0, other.get('parts_duration') or 0
        if whole and total and max(whole, total) / min(whole, total) - 1 > VERSION_SPREAD:
            continue
        versions = r.get('versions') or [{'id': r['id'], 'label': version_label(r), 'file': f.get('file'), 'duration': r.get('duration'),
                                          'playable': r.get('playable', 0), 'offline_share': r.get('offline_share', False),
                                          'resolution': f.get('res') or ''}]
        parts = other['parts']
        label = '%d Teile (%s)' % (len(parts), (other['_facts'].get('ext') or '').upper() or 'Datei')
        versions = versions + [{'id': other['id'], 'label': label, 'file': ' + '.join(p['file'] for p in parts),
                                'duration': other.get('parts_duration'), 'playable': min(p.get('playable', 0) for p in parts),
                                'offline_share': any(p.get('offline_share') for p in parts), 'resolution': '', 'parts': parts}]
        r['versions'] = versions
        for field in ('poster', 'local_poster', 'imdb_id', 'tmdb_id'):
            if not r.get(field) and other.get(field):
                r[field] = other[field]
        if r.get('fsk') is None and isinstance(other.get('fsk'), int):
            r['fsk'], r['age_source'] = other['fsk'], other.get('age_source') or ''
        drop.add(other['id'])
    return [r for r in rows if r['id'] not in drop]


def _merge_versions(root):
    try:
        import ui_prefs
        return bool(ui_prefs.load(root).get('merge_duplicates', True))
    except Exception:
        return True


def listing(root, view='movies', query='', offset=0, limit=60, genre='', sort='title', collection='', versions=None, keep_facts=False):
    kind = 'series' if view == 'series' else 'movie'
    offset = max(0, min(_int(offset, 0) or 0, 1000000))
    limit = 1000000 if limit == 'all' else max(1, min(_int(limit, 60) or 60, 200))
    db = _connect(root)
    try:
        sql = "SELECT * FROM lokal_items WHERE kind=? AND state IN ('ok','offline')"
        args = [kind]
        if query:
            sql += ' AND (title LIKE ? OR genre LIKE ?)'
            like = '%' + str(query)[:100] + '%'
            args += [like, like]
        rows = []
        for r in db.execute(sql + ' ORDER BY title COLLATE NOCASE', args):
            public = _public(r)
            if kind == 'movie':
                public['_facts'] = _file_facts(r['path'])
            rows.append(public)
        if kind == 'series' and rows:
            counts = dict(db.execute("SELECT series_id, COUNT(*) FROM lokal_items WHERE kind='episode' AND state IN ('ok','offline') "
                                     "GROUP BY series_id"))
            for r in rows:
                r['episode_count'] = counts.get(r['id'], 0)
            rows = [r for r in rows if r['episode_count']]
    finally:
        db.close()
    import lokal_enrichment
    reports = lokal_enrichment.all_cached(root)
    for row in rows:
        row.update(_summary(root, row, reports))
    if kind == 'movie':
        if versions is None:
            versions = _merge_versions(root)
        if versions:
            rows = group_versions(rows)
        rows = reference_runtime_hints(rows)
        rows = twin_tile_hints(rows)
        for r in rows:
            r.setdefault('version_label', version_label(r))
            if not keep_facts:
                r.pop('_facts', None)
    counts = portal_reference.facets(rows)
    if collection == NFO_COLLECTION:
        # 0.6.212 (Björn 1.12.: falsche NFO erkennen und korrigieren): NFO eines anderen Films oder gar keine NFO
        rows = [r for r in rows if (r.get('nfo_note') or not r.get('nfo') or r.get('runtime_reference_off'))
                and portal_reference.matches(r, genre)]
    elif collection == MULTI_FILE_COLLECTION:
        # 0.6.199 (Björn 30.11.: „Filme mit mehr als einer Datei kennzeichnen“): nur Kacheln mit mehreren Dateien – zum Aufräumen
        rows = [r for r in rows if len(r.get('versions') or []) > 1 and portal_reference.matches(r, genre)]
    else:
        rows = [r for r in rows if portal_reference.matches(r, genre) and portal_reference.in_collection(r, collection, kind)]
    if sort == 'year':
        rows.sort(key=lambda r: (-(r.get('year') or 0), r['title'].casefold()))
    return {'items': rows[offset:offset + limit], 'total': len(rows), 'offset': offset, 'view': view, 'genre_counts': counts}


_GROUPS = {}


def version_groups(root, seconds=30.0):
    """0.6.202: {Datei-id: Kachel-id} der Fassungen zusammengelegter Filme (für Weiterschauen); 30 s zwischengespeichert."""
    now = time.monotonic()
    hit = _GROUPS.get(str(root))
    if hit and now - hit[0] < seconds:
        return hit[1]
    out = {}
    try:
        for r in listing(root, 'movies', limit='all')['items']:
            for v in (r.get('versions') or []) + [p for p in r.get('parts') or []] + \
                    [v for p in r.get('parts') or [] for v in p.get('versions') or []]:
                if v.get('id') and v['id'] != r['id']:
                    out[v['id']] = r['id']
    except Exception:
        out = {}
    _GROUPS[str(root)] = (now, out)
    return out


def duplicate_candidates(root, limit=80):
    """0.6.199 (Björn 30.11. 20:16: Filme im Dashboard weiter doppelt, Diagnose ohne Hinweis welche): Kacheln, die nach der
    Fassungs-Gruppierung denselben Titel tragen – je Kachel Titel, Jahr, Kennungen, Laufzeit, Ordnernummer, Abgleich, Fassungen.
    Ohne Dateipfade; für den Diagnose-Abschnitt „lokal“."""
    folders = dirs(root)
    items = listing(root, 'movies', limit='all', keep_facts=True)['items']
    canon = _canonical_keys(items)
    # 0.6.273 (Mac-Befund D1): Grund gegen JEDE Datei der anderen Kachel, nicht nur gegen die führende
    raw = {r['id']: r for r in listing(root, 'movies', limit='all', versions=False, keep_facts=True)['items']}
    for r in raw.values():
        _fits_reference(r)
    files = lambda t: [raw[v['id']] for v in (t.get('versions') or [{'id': t['id']}]) if v.get('id') in raw] or [t]
    canon = _canonical_keys(list(raw.values())) or canon
    groups = {}
    for r in items:
        words = ' '.join(_norm_words(r.get('title')))
        if words:
            groups.setdefault(words, []).append(r)
    out = []
    for words, members in sorted(groups.items(), key=lambda x: -len(x[1])):
        if len(members) < 2:
            continue
        out.append([{'title': str(r.get('title') or '')[:90], 'year': r.get('year'), 'keys': _ref_keys(r),
                     'reference_year': (r.get('reference') or {}).get('year'), 'min': round((r.get('duration') or 0) / 60),
                     'folder': (folders.index(r.get('folder')) + 1) if r.get('folder') in folders else None,
                     'status': r.get('reference_status'), 'versions': len(r.get('versions') or []) or 1,
                     # 0.6.265: warum diese Kachel nicht mit der ersten der Gruppe zusammengelegt ist (Regelname, ohne Dateinamen)
                     'why': tile_split_reason(files(members[0]), files(r), canon) if i else ''} for i, r in enumerate(members)])
        for r in members:
            r.pop('_facts', None)
        if len(out) >= limit:
            break
    return {'tiles': len(items), 'same_title_groups': sum(1 for m in groups.values() if len(m) > 1), 'examples': out}


def tile_split_reason(left, right, canon=None):
    """0.6.273: Trenngründe zwischen allen Dateien zweier Kacheln (verschiedene Gründe mit „ · “; der Grund der führenden
    Dateien zuerst). Hält keine Regel ein Paar auseinander, steht „keine Regel trennt“."""
    reasons = []
    for a in left:
        for b in right:
            why = split_reason(a, b, canon)
            if why and not why.startswith('keine Regel') and why not in reasons:
                reasons.append(why)
    return ' · '.join(reasons[:4]) or split_reason(left[0], right[0], canon)


def split_reason(a, b, canon=None):
    """0.6.265: Regel, die zwei Kacheln gleichen Titels getrennt hält – für die Diagnose („Das Imperium schlägt zurück“ ×2)."""
    fa, fb = a.get('_facts'), b.get('_facts')
    if not fa or not fb:
        return 'ohne Dateimerkmale'
    if fa.get('episode') or fb.get('episode'):
        return 'als Folge erkannt'
    canon = canon if canon is not None else _canonical_keys([a, b])
    ka, kb = canon.get(a['id'], ''), canon.get(b['id'], '')
    if ka != kb:
        if ka and kb:
            same_db = ka.split(':', 1)[0] == kb.split(':', 1)[0]
            return 'verschiedene Kennungen derselben Datenbank' if same_db else 'verschiedene Kennungen (%s/%s)' % (
                ka.split(':', 1)[0], kb.split(':', 1)[0])
        return 'eine Datei ohne Kennung, Titel oder Jahr weichen ab'
    for row in (a, b):
        if not _fits_reference(row):
            f = row['_facts']
            year = _ref_year(row)
            if f.get('name_year') and year and abs(f['name_year'] - year) > 1:
                return 'Jahr im Dateinamen passt nicht zur Kennung (%s/%s)' % (f['name_year'], year)
            return 'Dateiname ohne gemeinsames Wort mit dem Titel der Kennung'
    return _version_conflict(a, b) or ('eigene Teile' if a.get('parts') or b.get('parts') else 'keine Regel trennt (Gruppierung aus oder über dritte Datei)')


def _row(db, item_id):
    row = db.execute('SELECT * FROM lokal_items WHERE id=?', (item_id,)).fetchone()
    return dict(row) if row else None


def item(root, item_id):
    import lokal_enrichment
    if not VALID_ID.fullmatch(str(item_id or '')):
        raise ValueError('Ungültiger Titel im lokalen Archiv')
    db = _connect(root)
    try:
        row = _row(db, item_id)
        if not row or row['state'] == 'gone':
            raise ValueError('Titel nicht (mehr) im lokalen Archiv; Ordner neu einlesen')
        parent = _row(db, row['series_id']) if row.get('series_id') else None
    finally:
        db.close()
    report = lokal_enrichment.cached(root, item_id)
    versions, parts, hint = [], [], ''
    if row['kind'] == 'movie':
        try:     # 0.6.182: Fassungen derselben Kachel (gleiche Regeln wie die Liste); 0.6.261: Teile eines Titels
            for other in listing(root, 'movies', limit='all')['items']:
                for part in other.get('parts') or [{'id': other['id'], 'versions': other.get('versions') or []}]:
                    if part['id'] == item_id or any(v['id'] == item_id for v in part.get('versions') or ()):
                        versions, parts = part.get('versions') or [], other.get('parts') or []
                        hint = part.get('runtime_hint') or ('' if other.get('parts') else other.get('runtime_hint') or '')
                        break
                if versions or parts:
                    break
        except Exception:
            versions, parts, hint = [], [], ''
    base = parent if row['kind'] == 'episode' and parent else row
    base_public = _public(base)
    summary = _summary(root, base_public, {base['id']: report})
    public = _public(row)
    if row['kind'] == 'episode' and parent:
        public['fsk'], public['age_source'] = base_public['fsk'], base_public['age_source']
    # 0.6.212 (Björn 1.12.: „Freigabe gerade nicht erreichbar“ bei eingehängter Freigabe bzw. „Nur beim Anbieter abspielbar“):
    # ob die Datei da ist, entscheidet ein Blick jetzt, nicht der Stand des letzten Einlesens
    import lokal_details
    public['file'] = lokal_details.file_facts(row, dirs(root)) if row['kind'] in ('movie', 'episode') else None
    if public['file']:
        public['playable'] = 1 if public['file']['reachable'] else 0
        public['offline_share'] = not public['file']['reachable']
        if public['file'].get('problem'):
            public['notes'] = [public['file']['problem']]
        try:
            public['media'] = lokal_details.cached_media(root, item_id, row)
        except Exception:
            public['media'] = None
    try:
        public['people'] = json.loads(row.get('nfo_people') or '{}') if row['kind'] == 'movie' else {}
    except ValueError:
        public['people'] = {}
    return {'item': {**public, **summary, 'poster': public['poster'] or base_public['poster'] or summary.get('poster') or '', 'versions': versions, 'parts': parts,
                     'runtime_hint': hint, 'version_label': version_label({**row, '_facts': _file_facts(row.get('path'))})},
            'series': _public(parent) if parent else None, 'reference': report}


def episodes(root, series_id):
    if not VALID_ID.fullmatch(str(series_id or '')):
        raise ValueError('Ungültige Serie im lokalen Archiv')
    db = _connect(root)
    try:
        rows = [_public(r) for r in db.execute(
            "SELECT * FROM lokal_items WHERE series_id=? AND kind='episode' AND state IN ('ok','offline') "
            "ORDER BY season, episode, title", (series_id,))]
    finally:
        db.close()
    return {'items': rows}


def play_source(root, item_id):
    """Datei zum Abspielen (streaming.resolve); nur innerhalb der eingetragenen Ordner und erreichbar."""
    if not VALID_ID.fullmatch(str(item_id or '')):
        raise ValueError('Ungültiger Titel im lokalen Archiv')
    db = _connect(root)
    try:
        row = _row(db, item_id)
    finally:
        db.close()
    if not row or row['kind'] not in ('movie', 'episode') or row['state'] == 'gone':
        raise ValueError('Titel nicht im lokalen Archiv')
    path = row['path'] or ''
    if not allowed(path, dirs(root)):
        raise ValueError('Datei liegt nicht in einem eingetragenen Archivordner')
    if not os.path.isfile(path):
        raise ValueError('Freigabe nicht erreichbar oder Datei verschoben: %s' % row['folder'])
    title = row['title'] + (' (%s)' % row['year'] if row.get('year') else '')
    return {'kind': 'file', 'path': path, 'title': title, 'duration': row.get('duration') or 0, 'provider': 'lokal'}


def age_stamp(root):
    """Fingerabdruck der nachgeladenen Freigaben (Kinderecke baut neu, wenn sich eine ändert; 0.6.184)."""
    db = _connect(root)
    try:
        return tuple(db.execute("SELECT COUNT(online_age), TOTAL(online_age), COUNT(wiki_age), TOTAL(wiki_age), COUNT(age) "
                                "FROM lokal_items WHERE kind IN ('movie','series')").fetchone())
    finally:
        db.close()


def ids(root):
    """Kennungen aller abspielbaren Titel (Filme, Folgen, Serien mit Folgen) – für „geladen zuerst“."""
    db = _connect(root)
    try:
        return {r[0] for r in db.execute("SELECT id FROM lokal_items WHERE state IN ('ok','offline')")}
    finally:
        db.close()


# ------------------------------------------------------------------ Planer (wie die Plattform-Kataloge)

def state(root):
    db = _connect(root)
    try:
        try:
            summary = json.loads(_get(db, 'last_summary', '[]'))
        except ValueError:
            summary = []
        counts = dict(db.execute("SELECT kind, COUNT(*) FROM lokal_items WHERE state IN ('ok','offline') GROUP BY kind"))
        nfo = db.execute("SELECT COUNT(*) FROM lokal_items WHERE kind IN ('movie','episode') AND nfo=1 AND state IN ('ok','offline')").fetchone()[0]
        offline = db.execute("SELECT COUNT(*) FROM lokal_items WHERE kind IN ('movie','episode') AND state='offline'").fetchone()[0]
        # 0.6.175 (Mac-Prüfung 0.6.174): ein entfernter Ordner stand bis zum nächsten Einlesen weiter in der Liste
        configured = dirs(root)
        seen = {e.get('folder') for e in summary if isinstance(e, dict)}
        summary = [e for e in summary if isinstance(e, dict) and e.get('folder') in configured]
        summary += [{'folder': f, 'reachable': True, 'pending': True} for f in configured if f not in seen]
        # 0.6.308 (Pro-Diagnose M4 8.12. L4): „erreichbar“ stammte vom letzten Einlesen, obwohl die Netzfreigabe seit Stunden fehlte –
        # Ordner in einer Freigabe, die die letzte Prüfung (alle 10 min) nicht eingebunden fand, gelten als nicht erreichbar
        shares_down = 0
        try:
            import netshares
            down = netshares.down_points(root)
        except Exception:
            down = {}
        if down:
            for e in summary:
                why = next((v for p, v in down.items() if netshares.inside(e.get('folder'), p)), None)
                if why:
                    e['reachable'] = False
                    e['share_down'] = str(why)[:120]
                    shares_down += 1
        # 0.6.315 (L4b, M4 8.12.: nach dem Wiedereinbinden blieb „nicht erreichbar“ bis zum Ende des Einlesens stehen): ein Ordner,
        # den das letzte Einlesen nicht erreichte, dessen Freigabe die Prüfung danach aber eingebunden fand, gilt als erreichbar
        try:
            up = netshares.up_points(root) if any(e.get('reachable') is False and not e.get('share_down') for e in summary) else {}
        except Exception:
            up = {}
        if up:
            scanned = float(_get(db, 'last_attempt', '0') or 0)
            for e in summary:
                if e.get('reachable') is False and not e.get('share_down') and any(
                        stamp >= scanned and netshares.inside(e.get('folder'), p) for p, stamp in up.items()):
                    e.update(reachable=True, pending=True, share_back=True)
        hours = _int(_get(db, 'rhythm_hours', str(RESCAN // 3600)), RESCAN // 3600)
        hours = hours if hours in RHYTHMS else RESCAN // 3600
        if _ACTIVE:
            for e in summary:
                if e.get('pending'):
                    e['waiting'] = True      # 0.6.193: wird in diesem Lauf oder direkt danach eingelesen
        return {'running': _ACTIVE, 'queued': _AGAIN, 'progress': dict(_PROGRESS) if _ACTIVE else {}, 'auto': bool(hours), 'rhythm': hours, 'rhythm_label': RHYTHM_LABEL[hours],
                'rhythms': [{'hours': h, 'label': RHYTHM_LABEL[h]} for h in RHYTHMS], 'dirs': configured,
                'excludes': excludes(root),
                'last_attempt': float(_get(db, 'last_attempt', '0') or 0), 'last_success': float(_get(db, 'last_success', '0') or 0),
                'next_attempt': float(_get(db, 'next_attempt', '0') or 0), 'last_result': _get(db, 'last_result', 'never'),
                'last_error': _get(db, 'last_error'), 'folders': summary,
                'movies': counts.get('movie', 0), 'series': counts.get('series', 0), 'episodes': counts.get('episode', 0),
                'with_nfo': nfo, 'offline': offline, 'shares_down': shares_down, 'tracks': _tracks_state()}
    finally:
        db.close()


def _tracks_state():
    """0.6.249: Fortschritt des Spurenlaufs (lokal_tracks) für „Lokale Medien“."""
    try:
        import lokal_tracks
        return lokal_tracks.state()
    except Exception:
        return {}


def should_sync(root, now=None):
    now = time.time() if now is None else now
    if _ACTIVE:
        return False
    s = state(root)
    if not s['dirs']:
        return False
    # 0.6.193: ein eingetragener, noch nie eingelesener Ordner wartet nicht auf den Rhythmus
    if any(f.get('pending') for f in s['folders']):
        return True
    return s['auto'] and now >= s['next_attempt']


def _scan_once(root):
    try:
        import netshares      # 0.6.214: eigene Netzfreigaben vor dem Einlesen wieder einbinden (nach Ruhezustand)
        netshares.ensure(root)
    except Exception:
        pass
    try:
        return scan(root)
    except Exception as exc:
        try:
            import diagnostics
            diagnostics.error('lokal_scan_failed', exc)
        except Exception:
            pass
        db = _connect(root)
        try:
            with db:
                _set(db, 'last_error', str(exc)[:200]);_set(db, 'last_result', 'error');_set(db, 'next_attempt', time.time() + 600)
        finally:
            db.close()
        return None


def _run(root):
    global _ACTIVE, _AGAIN
    try:
        import task_control
        task_control.note('catalog:lokal', 'Liest die Archivordner ein')
    except Exception:
        pass
    summary, changed = None, False
    try:
        while True:
            summary = _scan_once(root)
            changed = changed or bool(summary and any(e.get('new') or e.get('gone') or e.get('offline') for e in summary))
            with _SYNC_LOCK:
                if not _AGAIN:
                    _ACTIVE = False
                    break
                _AGAIN = False       # 0.6.193: während des Laufs gespeicherte Ordner / „Jetzt einlesen“
    finally:
        with _SYNC_LOCK:
            _ACTIVE = False
            _PROGRESS.clear()
        try:
            import unified_index
            import local_titles
            local_titles.invalidate();unified_index.invalidate(soft=True)
        except Exception:
            pass
        if changed:
            try:
                import lokal_tracks
                lokal_tracks.wake()          # 0.6.249: Spuren neuer Dateien bald lesen
            except Exception:
                pass
        try:
            import task_control
            task_control.note('catalog:lokal', '')
            # 0.6.183 (Mac-Prüfung 0.6.182, d): neu eingelesene lokale Kindertitel ohne Warten auf den nächsten Neuaufbau;
            # bis die neue Liste fertig ist, gilt die bisherige
            # 0.6.188: nur neue/verschwundene Dateien (ein Neu-Lesen aller NFO zählt „changed“ und übernimmt der Stempel)
            if changed:
                import kids_catalog
                kids_catalog.invalidate(widen=True, reason='lokal_neu')
        except Exception:
            pass


def start_sync(root):
    """Einlesen starten; läuft schon eines, wird ein Nachlauf vorgemerkt (0.6.193) und False zurückgegeben."""
    global _ACTIVE, _AGAIN
    with _SYNC_LOCK:
        if _ACTIVE:
            _AGAIN = True
            return False
        _ACTIVE = True
    threading.Thread(target=_run, args=(root,), daemon=True, name='lokal_scan').start()
    return True


MODULE = sys.modules[__name__]
