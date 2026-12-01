"""Personenseite (0.6.219, Björn 1.12.2026: „mehr Infos zu Schauspielern/Regie nach Vorbild Infuse/Jellyfin“).

Ein Klick auf eine Person der Besetzung öffnet ihre Seite: Foto, Lebensdaten, Berufe, Kurzbiografie und vor allem die
Titel, in denen sie mitwirkt und die es hier gibt (Mediatheken-Katalog und lokales Archiv), dazu „Bekannt für“.

Quellen und Regeln (eine falsche Person ist schlimmer als keine):

* Identität nur über die IMDb-Personenkennung (``nm…``) aus der Besetzung. Ohne Kennung zeigt die Seite nur den Namen
  und die Rolle im geöffneten Titel – keine Namenssuche.
* Lebensdaten, Berufe, „Bekannt für“: lokales IMDb-Archiv (name_basics, title_basics; beides Primärschlüssel-Zugriffe).
* Mitwirkung in Katalogtiteln: ein eigener Index ``person_credits`` in ``people.sqlite``. Das IMDb-Archiv hat keinen
  Index auf title_principals.nconst (eine Abfrage je Person läse ~90 Mio. Zeilen); deshalb werden einmal die
  Besetzungen der Titel gelesen, die es im Katalog gibt (Zugriff über tconst, indiziert), danach nur neue Titel.
* Biografie, Geburtstag/-ort und Foto: TMDB (nur mit TMDB-Schlüssel), exakt über ``find/nm…``; deutsch, sonst englisch.
  Ergebnis 30 Tage im Zwischenspeicher, „nichts gefunden“ 7 Tage. Das Foto läuft wie die Besetzungsfotos über den
  lokalen Bildspeicher (cast_photos, /api/cast-photo).
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path

NM = re.compile(r'^nm\d{5,10}$')
TT = re.compile(r'^tt\d{5,10}$')
BIO_TTL = 30 * 86400
MISS_TTL = 7 * 86400
INDEX_EVERY = 6 * 3600
INDEX_BATCH = 400
MAX_TITLES = 200
_LOCK = threading.Lock()
STATUS = {'indexed': 0, 'titles': 0, 'at': 0.0, 'running': False, 'error': ''}

PROFESSIONS = {
    'actor': 'Schauspiel', 'actress': 'Schauspiel', 'director': 'Regie', 'writer': 'Drehbuch', 'producer': 'Produktion',
    'composer': 'Musik', 'cinematographer': 'Kamera', 'editor': 'Schnitt', 'self': 'Auftritt als sich selbst',
    'casting_director': 'Besetzung', 'production_designer': 'Szenenbild', 'costume_designer': 'Kostüm',
    'music_department': 'Musik', 'soundtrack': 'Filmmusik', 'stunts': 'Stunts', 'animation_department': 'Animation',
    'archive_footage': 'Archivaufnahmen', 'executive': 'Produktion', 'assistant_director': 'Regieassistenz',
}
CATEGORY = {'actor': 'Rolle', 'actress': 'Rolle', 'self': 'Als sich selbst', 'director': 'Regie', 'writer': 'Drehbuch',
            'producer': 'Produktion', 'composer': 'Musik', 'cinematographer': 'Kamera', 'editor': 'Schnitt',
            'archive_footage': 'Archivaufnahmen', 'archive_sound': 'Archivton'}
SERIES_TYPES = ('tvSeries', 'tvMiniSeries')


def _db(root):
    db = sqlite3.connect(str(Path(root) / 'people.sqlite'), timeout=10)
    db.executescript('''
        CREATE TABLE IF NOT EXISTS person_bio(nconst TEXT PRIMARY KEY, data TEXT, checked REAL);
        CREATE TABLE IF NOT EXISTS person_credits(nconst TEXT, tconst TEXT, category TEXT, role TEXT, ordering INTEGER,
                                                  PRIMARY KEY(nconst, tconst, category));
        CREATE INDEX IF NOT EXISTS person_credits_title ON person_credits(tconst);
        CREATE TABLE IF NOT EXISTS credit_titles(tconst TEXT PRIMARY KEY, checked REAL);
        CREATE TABLE IF NOT EXISTS person_state(name TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS catalog_refs(tconst TEXT, source TEXT, id TEXT, kind TEXT, title TEXT, year INTEGER,
                                                poster TEXT, PRIMARY KEY(tconst, source, id));
    ''')
    return db


def _archive():
    """Read-only connection to the local IMDb archive, or None (not downloaded, unreachable)."""
    try:
        import imdb_archive
        archive = imdb_archive.ACTIVE
        if not archive or not getattr(archive, 'updated', 0) or not archive.path.exists():
            return None
        c = sqlite3.connect(Path(archive.path).resolve().as_uri() + '?mode=ro', uri=True, timeout=10)
        c.row_factory = sqlite3.Row
        return c
    except Exception:
        return None


# ------------------------------------------------------------------ Index der Mitwirkung in Katalogtiteln
def catalog_titles(c):
    """{tconst: [(source, id, kind, title, year, poster)]} – Titel mit IMDb-Kennung im Katalog (erkannte/bestätigte Werke;
    Serien einmal je Kachel) und im lokalen Archiv (siehe local_titles)."""
    out = {}
    seen_shows = set()
    for wid, kind, title, year, show, meta in c.execute(
            "SELECT id,kind,title,year,show_key,meta FROM works WHERE state IN ('matched','manual','identified') "
            "AND kind IN ('movie','series') AND json_valid(meta) AND (json_extract(meta,'$.reference_id') LIKE 'tt%' "
            "OR json_extract(meta,'$.imdb_id') LIKE 'tt%')"):
        try:
            m = json.loads(meta or '{}')
        except ValueError:
            continue
        tt = ''
        if m.get('provider') in ('IMDb Offline', 'OMDb') and TT.match(str(m.get('reference_id') or '')):
            tt = str(m['reference_id'])
        elif TT.match(str(m.get('imdb_id') or '')):
            tt = str(m['imdb_id'])
        if not tt:
            continue
        if kind == 'series':
            if not show or (tt, show) in seen_shows:
                continue
            seen_shows.add((tt, show))
            out.setdefault(tt, []).append(('show', show, 'series', m.get('title') or title, m.get('year') or year, m.get('poster') or ''))
        else:
            out.setdefault(tt, []).append(('work', wid, 'movie', m.get('title') or title, m.get('year') or year, m.get('poster') or ''))
    return out


def local_titles(root):
    """{tconst: [('lokal', id, kind, title, year, poster)]} aus der Datenbank der lokalen Medien (Kennung aus der NFO).
    0.6.253 (Code-Review 0.6.252 F1): die Datei heißt lokal.sqlite3 (lokal._connect) – vorher wurde nie ein lokaler Film gefunden.
    0.6.255 (Mac-Prüfung 0.6.253): auch Filme einer gerade ausgehängten Freigabe (state 'offline') wie in der Archivliste."""
    out = {}
    path = Path(root) / 'lokal.sqlite3'
    if not path.exists():
        return out
    try:
        db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)
        try:
            cols = {r[1] for r in db.execute('PRAGMA table_info(lokal_items)')}
            extra = ','.join(c if c in cols else "''" for c in ('online_poster', 'local_poster'))
            for iid, kind, title, year, poster, online, local, tt in db.execute(
                    "SELECT id,kind,title,year,poster,%s,imdb_id FROM lokal_items WHERE imdb_id LIKE 'tt%%' AND kind='movie' "
                    "AND state IN ('ok','offline')" % extra):
                if TT.match(tt or ''):
                    art = poster or online or (('/api/kids-image?lokal=%s' % iid) if local else '')
                    out.setdefault(tt, []).append(('lokal', iid, 'movie', title, year, art))
        finally:
            db.close()
    except sqlite3.Error:
        pass
    return out


def _lokal_present(root, ids):
    path = Path(root) / 'lokal.sqlite3'
    if not path.exists():
        return set()
    out = set()
    try:
        db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)
        try:
            for start in range(0, len(ids), 500):
                part = ids[start:start + 500]
                out |= {r[0] for r in db.execute("SELECT id FROM lokal_items WHERE id IN (%s) AND state IN ('ok','offline')"
                                                  % ','.join('?' * len(part)), part)}
        finally:
            db.close()
    except sqlite3.Error:
        return set()
    return out


def index_titles(root, archive, tconsts, now=None):
    """Besetzung und Stab der genannten Titel aus dem IMDb-Archiv in person_credits übernehmen. Gibt die Zahl zurück."""
    now = time.time() if now is None else now
    rows = []
    for tt in tconsts:
        for r in archive.execute('SELECT ordering,nconst,category,characters FROM title_principals WHERE tconst=? ORDER BY ordering', (tt,)):
            role = ''
            if r['characters']:
                try:
                    chars = json.loads(r['characters'])
                    role = ', '.join(str(x) for x in chars[:3]) if isinstance(chars, list) else ''
                except ValueError:
                    role = ''
            rows.append((r['nconst'], tt, r['category'] or '', role, r['ordering'] or 0))
        crew = archive.execute('SELECT directors,writers FROM title_crew WHERE tconst=?', (tt,)).fetchone()
        if crew:
            for field, cat in (('directors', 'director'), ('writers', 'writer')):
                for i, nm in enumerate((crew[field] or '').split(',')):
                    if NM.match(nm.strip()):
                        rows.append((nm.strip(), tt, cat, '', 100 + i))
    with _LOCK:
        db = _db(root)
        try:
            with db:
                db.executemany('INSERT OR IGNORE INTO person_credits VALUES(?,?,?,?,?)', rows)
                db.executemany('INSERT OR REPLACE INTO credit_titles VALUES(?,?)', [(tt, now) for tt in tconsts])
        finally:
            db.close()
    return len(tconsts)


def build_index(root, catalog_db, stop=None, batch=INDEX_BATCH, pause=.2):
    """Neue Katalogtitel in den Personenindex (inkrementell). catalog_db: Kontextmanager für die Katalogdatenbank."""
    archive = _archive()
    if archive is None:
        STATUS.update(error='IMDb-Archiv nicht bereit')
        return 0
    STATUS.update(running=True, error='')
    done = 0
    try:
        with catalog_db() as c:
            refs = catalog_titles(c)
        for tt, entries in local_titles(root).items():
            refs.setdefault(tt, []).extend(entries)
        titles = set(refs)
        with _LOCK:
            db = _db(root)
            try:
                known = {r[0] for r in db.execute('SELECT tconst FROM credit_titles')}
                # Zuordnung IMDb-Kennung → Katalogtitel für die Personenseite (der Katalog hat keinen Index auf die
                # Kennung im JSON; so liest die Seite nur Primärschlüssel)
                with db:
                    db.execute('DELETE FROM catalog_refs')
                    db.executemany('INSERT OR IGNORE INTO catalog_refs VALUES(?,?,?,?,?,?,?)',
                                   [(tt, *e) for tt, entries in refs.items() for e in entries])
            finally:
                db.close()
        todo = sorted(titles - known)
        for start in range(0, len(todo), batch):
            if stop is not None and stop.is_set():
                break
            done += index_titles(root, archive, todo[start:start + batch])
            if stop is not None and stop.wait(pause):
                break
        STATUS.update(indexed=done, titles=len(titles), at=time.time())
        with _LOCK:
            db = _db(root)
            try:
                with db:
                    db.execute('INSERT OR REPLACE INTO person_state VALUES(?,?)', ('index', json.dumps({'titles': len(titles), 'at': time.time()})))
            finally:
                db.close()
        if done:
            try:
                import diagnostics
                diagnostics.event('people_index_built', titles=done, catalog_titles=len(titles))
            except Exception:
                pass
    finally:
        STATUS['running'] = False
        archive.close()
    return done


def index_loop(root, catalog_db, stop, first_wait=180):
    """Hintergrund: nach dem Start (erst nach first_wait s) und dann alle INDEX_EVERY s neue Titel nachtragen."""
    if stop.wait(first_wait):
        return
    while not stop.is_set():
        try:
            build_index(root, catalog_db, stop)
        except Exception as exc:   # nie den Server stören
            STATUS.update(error=exc.__class__.__name__, running=False)
        if stop.wait(INDEX_EVERY):
            return


# ------------------------------------------------------------------ Person
def imdb_person(archive, nconst):
    r = archive.execute('SELECT * FROM name_basics WHERE nconst=?', (nconst,)).fetchone()
    if not r:
        return None
    professions = []
    for p in (r['primaryProfession'] or '').split(','):
        label = PROFESSIONS.get(p.strip())
        if label and label not in professions:
            professions.append(label)
    known = []
    for tt in (r['knownForTitles'] or '').split(','):
        tt = tt.strip()
        if not TT.match(tt):
            continue
        b = archive.execute('SELECT tconst,titleType,primaryTitle,startYear FROM title_basics WHERE tconst=?', (tt,)).fetchone()
        if b:
            known.append({'imdb_id': tt, 'title': b['primaryTitle'], 'year': b['startYear'],
                          'kind': 'series' if b['titleType'] in SERIES_TYPES else 'movie'})
    return {'name': r['primaryName'], 'birth_year': r['birthYear'], 'death_year': r['deathYear'],
            'professions': professions, 'known_for': known}


def tmdb_person(root, key, nconst, tmdb=None, now=None):
    """Biografie und Foto von TMDB (zwischengespeichert). {} ohne Schlüssel oder ohne eindeutigen Treffer."""
    now = time.time() if now is None else now
    with _LOCK:
        db = _db(root)
        try:
            row = db.execute('SELECT data,checked FROM person_bio WHERE nconst=?', (nconst,)).fetchone()
        finally:
            db.close()
    if row:
        data = json.loads(row[0] or '{}')
        if now - (row[1] or 0) < (BIO_TTL if data else MISS_TTL):
            return data
    if not key:
        return json.loads(row[0] or '{}') if row else {}
    if tmdb is None:
        import core

        def tmdb(path, params):
            return core.tmdb(path, key, params)
    data = {}
    try:
        hits = tmdb('find/' + nconst, {'external_source': 'imdb_id'}).get('person_results') or []
        if len(hits) == 1 and hits[0].get('id'):
            pid = hits[0]['id']
            de = tmdb('person/%s' % pid, {'language': 'de-DE'}) or {}
            bio, lang = (de.get('biography') or '').strip(), 'de'
            if not bio:
                en = tmdb('person/%s' % pid, {'language': 'en-US'}) or {}
                bio, lang = (en.get('biography') or '').strip(), 'en'
            import cast_photos
            data = {'tmdb_id': pid, 'biography': bio[:4000], 'biography_language': lang if bio else '',
                    'birthday': de.get('birthday') or '', 'deathday': de.get('deathday') or '',
                    'place_of_birth': de.get('place_of_birth') or '',
                    'photo': cast_photos._photo(de.get('profile_path') or hits[0].get('profile_path'))}
    except Exception as exc:     # offline, Kontingent: nichts speichern, beim nächsten Öffnen erneut
        return {'error': exc.__class__.__name__, **(json.loads(row[0] or '{}') if row else {})}
    with _LOCK:
        db = _db(root)
        try:
            with db:
                db.execute('INSERT OR REPLACE INTO person_bio VALUES(?,?,?)', (nconst, json.dumps(data), now))
        finally:
            db.close()
    return data


def credits_of(root, nconst):
    with _LOCK:
        db = _db(root)
        try:
            return db.execute('SELECT tconst,category,role,ordering FROM person_credits WHERE nconst=? ORDER BY tconst', (nconst,)).fetchall()
        finally:
            db.close()


def resolve_in_title(archive, tconst, name):
    """IMDb-Kennung einer Person, die nur mit Namen in einem Titel mit bekannter IMDb-Kennung steht (lokale NFO,
    Plattformseiten): nur unter den Mitwirkenden genau dieses Titels und nur bei genau einem gleichen Namen."""
    if not TT.match(str(tconst or '')) or not name:
        return ''
    import cast_photos
    want = cast_photos.fold(name)
    hits = set()
    for r in archive.execute('SELECT p.nconst,n.primaryName FROM title_principals p JOIN name_basics n ON n.nconst=p.nconst '
                             'WHERE p.tconst=?', (tconst,)):
        if cast_photos.fold(r['primaryName']) == want:
            hits.add(r['nconst'])
    crew = archive.execute('SELECT directors,writers FROM title_crew WHERE tconst=?', (tconst,)).fetchone()
    for nm in ','.join(x or '' for x in (crew or ('', ''))).split(','):
        nm = nm.strip()
        if NM.match(nm) and nm not in hits:
            r = archive.execute('SELECT primaryName FROM name_basics WHERE nconst=?', (nm,)).fetchone()
            if r and cast_photos.fold(r[0]) == want:
                hits.add(nm)
    return hits.pop() if len(hits) == 1 else ''


def person(root, catalog_db, nconst, name='', key='', tmdb=None, tconst=''):
    """Alles für die Personenseite. Ohne nconst nur über den Titel, aus dem die Seite geöffnet wurde (resolve_in_title);
    sonst nur der Name – keine freie Namenssuche."""
    out = {'name': name, 'imdb_id': '', 'professions': [], 'known_for': [], 'titles': [], 'biography': '',
           'index': dict(STATUS, pending=not STATUS['at']), 'tmdb_configured': bool(key)}
    if not NM.match(str(nconst or '')) and name and TT.match(str(tconst or '')):
        archive = _archive()
        if archive is not None:
            try:
                nconst = resolve_in_title(archive, tconst, name)
            finally:
                archive.close()
    if not NM.match(str(nconst or '')):
        out['note'] = 'Für diese Person gibt es keine IMDb-Kennung – weitere Angaben sind nicht eindeutig zuzuordnen.'
        return out
    out['imdb_id'] = nconst
    if not out['index'].get('at'):
        with _LOCK:
            db = _db(root)
            try:
                saved = db.execute("SELECT value FROM person_state WHERE name='index'").fetchone()
            finally:
                db.close()
        if saved:
            try:
                out['index'].update({k: v for k, v in json.loads(saved[0]).items() if k == 'at'})
            except ValueError:
                pass
    archive = _archive()
    info = None
    if archive is not None:
        try:
            info = imdb_person(archive, nconst)
        finally:
            archive.close()
        if info:
            out.update({k: v for k, v in info.items() if v not in (None, '')})
    else:
        out['note'] = 'Das IMDb-Archiv ist noch nicht geladen – Lebensdaten und Titel folgen danach.'
    bio = tmdb_person(root, key, nconst, tmdb)
    for k in ('biography', 'biography_language', 'birthday', 'deathday', 'place_of_birth', 'error'):
        if bio.get(k):
            out[k] = bio[k]
    import cast_photos
    if not bio.get('photo'):
        # schon als Besetzungsfoto bekannt (gleicher Schlüssel nm…): ohne TMDB-Abfrage verwenden
        with cast_photos._LOCK:
            db = cast_photos._db(Path(root))
            try:
                known = db.execute('SELECT url FROM photos WHERE key=?', (nconst,)).fetchone()
            finally:
                db.close()
        if known and cast_photos.file_name(known[0]):
            out['photo_file'] = cast_photos.file_name(known[0])
    else:
        out['photo_file'] = cast_photos.file_name(bio['photo'])
        # das Foto wird wie ein Besetzungsfoto lokal gespeichert und über /api/cast-photo geladen
        with cast_photos._LOCK:
            db = cast_photos._db(Path(root))
            try:
                with db:
                    cast_photos._store(db, nconst, bio['photo'], '', time.time())
            finally:
                db.close()
    if not info and not bio.get('tmdb_id') and not out.get('note') and not bio.get('error'):
        # 0.6.220 (BEFUND-06219 P2): Kennung weder im IMDb-Archiv noch bei TMDB
        out['note'] = 'Zu dieser Person liegen keine Angaben vor (weder im IMDb-Archiv noch bei TMDB).'
    rows = credits_of(root, nconst)
    if rows:
        catalog = catalog_titles_for(root, catalog_db, {r[0] for r in rows})
        seen = set()
        for tt, cat, role, _ in rows:
            for src, ident, kind, title, year, poster in catalog.get(tt, []):
                key_ = (src, ident)
                label = (CATEGORY.get(cat, cat) + (': ' + role if role and cat in ('actor', 'actress') else '')) if cat else ''
                if label and src == 'show' and cat not in ('actor', 'actress'):
                    # 0.6.220 (BEFUND-06219 P1): Regie/Buch/Auftritt bei einer Serie gilt meist nur für einzelne Folgen
                    label += ' (einzelne Folgen)'
                if key_ in seen:
                    for t in out['titles']:
                        if (t['source'], t['id']) == key_ and label and label not in t['roles']:
                            t['roles'].append(label)
                    continue
                seen.add(key_)
                out['titles'].append({'source': src, 'id': ident, 'kind': kind, 'title': title, 'year': year, 'poster': poster,
                                      'imdb_id': tt, 'roles': [label] if label else []})
        out['titles'].sort(key=lambda t: (-(int(t['year']) if str(t['year'] or '').isdigit() else 0), str(t['title'])))
        out['titles'] = out['titles'][:MAX_TITLES]
    here = {t['imdb_id'] for t in out['titles']}
    for k in out['known_for']:
        k['in_catalog'] = k['imdb_id'] in here
    return out


def catalog_titles_for(root, catalog_db, tconsts):
    """{tconst: [(source, id, kind, title, year, poster)]} aus der beim Indexlauf gespeicherten Zuordnung; Filmwerke werden
    über den Primärschlüssel nachgelesen (Titel/Bild aktuell, gelöschte oder nicht mehr erkannte fallen weg)."""
    out = {}
    if not tconsts:
        return out
    tconsts = sorted(tconsts)
    with _LOCK:
        db = _db(root)
        try:
            rows = []
            for start in range(0, len(tconsts), 500):
                part = tconsts[start:start + 500]
                rows += db.execute('SELECT tconst,source,id,kind,title,year,poster FROM catalog_refs WHERE tconst IN (%s)'
                                   % ','.join('?' * len(part)), part).fetchall()
        finally:
            db.close()
    works = [r[2] for r in rows if r[1] == 'work']
    current = {}
    if works:
        with catalog_db() as c:
            for start in range(0, len(works), 500):
                part = works[start:start + 500]
                for wid, title, year, state, meta in c.execute(
                        'SELECT id,title,year,state,meta FROM works WHERE id IN (%s)' % ','.join('?' * len(part)), part):
                    if state not in ('matched', 'manual', 'identified'):
                        continue
                    try:
                        m = json.loads(meta or '{}')
                    except ValueError:
                        m = {}
                    current[wid] = (m.get('title') or title, m.get('year') or year, m.get('poster') or '')
    # 0.6.256: lokale Titel nur, solange sie in den lokalen Medien stehen (ein ausgetragener Ordner fällt sofort weg)
    lokal_ids = [r[2] for r in rows if r[1] == 'lokal']
    present = _lokal_present(root, lokal_ids) if lokal_ids else set()
    for tt, src, ident, kind, title, year, poster in rows:
        if src == 'lokal' and ident not in present:
            continue
        if src == 'work':
            if ident not in current:
                continue
            title, year, poster = current[ident]
        out.setdefault(tt, []).append((src, ident, kind, title, year, poster))
    return out
