"""IMDb/TVDB/TMDB/OMDb/Wikidata-Abgleich für Titel lokaler Filmarchive (0.6.151).

Dieselbe Umsetzung wie bei den Film-Plattformen (portal_enrichment): Titel und Jahr aus NFO bzw. Dateiname, konservativ
nur eine eindeutige Referenz; Folgen nutzen den Bericht ihrer Serie; Berichte in lokal.sqlite3."""
from __future__ import annotations

import time

import portal_enrichment as engine
import lokal

SPEC = engine.Spec(name=lokal.NAME, key='lokal', items='lokal_items', checks='lokal_reference_checks',
                   connect=lokal._connect, valid_id=lambda v: bool(lokal.VALID_ID.fullmatch(v)),
                   last_success=lambda db: 0)
UNCHECKED = engine.UNCHECKED


def cached(root, item_id):
    return engine.cached(SPEC, root, item_id)


def all_cached(root):
    return engine.all_cached(SPEC, root)


def _nfo_ids(root, item_id):
    """IMDb-/TMDB-Nummer aus der NFO-Datei des Titels (Folgen: ihrer Serie)."""
    db = lokal._connect(root)
    try:
        row = engine.subject(SPEC, db, item_id)
    finally:
        db.close()
    return (row.get('imdb_id') or ''), (row.get('tmdb_id') or ''), row


def archive_candidate(tconst, row):
    """Kandidat direkt über die IMDb-Nummer aus dem lokalen IMDb-Archiv (ohne Netz); None ohne Archiv/Treffer."""
    import imdb_archive
    archive = imdb_archive.ACTIVE
    if not archive or not getattr(archive, 'updated', 0):
        return None
    try:
        hit = archive._reader().execute('SELECT b.*,r.averageRating,r.numVotes FROM title_basics b LEFT JOIN title_ratings r '
                                        'ON r.tconst=b.tconst WHERE b.tconst=?', (tconst,)).fetchone()
    except Exception:
        return None
    if not hit:
        return None
    kind = 'series' if hit['titleType'] in ('tvSeries', 'tvMiniSeries') else 'movie'
    return {'title': row.get('title') or hit['primaryTitle'], 'kind': kind, 'year': hit['startYear'], 'provider': 'IMDb Offline',
            'reference_id': tconst, 'genres': (hit['genres'] or '').split(',') if hit['genres'] else [],
            'genre_source': 'IMDb Offline', 'similarity': 1.0, 'confidence': 'high', 'year_mismatch': False,
            'episode_verified': False, 'runtime_agrees': False, 'runtime_mismatch': False, 'rating': hit['averageRating'],
            'votes': hit['numVotes'], 'reason': 'IMDb-Nummer aus der NFO-Datei', 'season': None, 'episode': None,
            'poster': '', 'episode_reference_id': None}


def nfo_lookup(lookup, imdb_id, tmdb_id, row, archive=archive_candidate):
    """Steht in der NFO-Datei eine IMDb-/TMDB-Nummer, gilt sie: andere Nummern desselben Anbieters fallen weg
    (kein „mehrdeutig“), fehlt der Treffer, kommt er direkt aus dem IMDb-Archiv."""
    if not imdb_id and not tmdb_id:
        return lookup

    def wrapped(row_arg, meta, settings):
        result = dict(lookup(row_arg, meta, settings) or {})
        keep = []
        for cand in result.get('candidates') or []:
            provider, ref = cand.get('provider'), str(cand.get('reference_id') or '')
            if imdb_id and provider in ('IMDb Offline', 'OMDb') and ref != imdb_id:
                continue
            if tmdb_id and provider == 'TMDB' and ref.split('/')[-1] != tmdb_id:
                continue
            keep.append(cand)
        if imdb_id and not any(c.get('provider') == 'IMDb Offline' for c in keep):
            extra = archive(imdb_id, row)
            if extra:
                keep.insert(0, extra)
        result['candidates'] = keep
        return result
    return wrapped


def _gone(exc):
    return isinstance(exc, ValueError) and 'nicht im Katalog' in str(exc)


def enrich(root, item_id, settings, *, lookup=None, now=None, force=False, fetch=None, archive=archive_candidate):
    # 0.6.195 (Mac-Prüfung 0.6.194: 11× ERROR „Lokales Archiv-Titel nicht im Katalog“ beim Neu-Einlesen eines großen Ordners):
    # ein Titel aus der Warteschlange, den das Einlesen inzwischen ersetzt oder entfernt hat, wird still übersprungen
    try:
        imdb_id, tmdb_id, row = _nfo_ids(root, item_id)
    except ValueError as exc:
        if _gone(exc):
            return {'status': 'gone', 'offline_only': True}
        raise
    offline_only = False
    if lookup is None:
        # 0.6.193 (Diagnose Air 30.11., L5: 9,4 Titel/min): eine IMDb-Nummer aus der NFO, die das IMDb-Archiv kennt,
        # gilt ohne Onlineabfrage (TVDB/TMDB/OMDb würden sie nur bestätigen)
        hit = archive(imdb_id, row) if imdb_id else None
        if hit:
            offline_only = True
            lookup = lambda *_a: {'candidates': [], 'warnings': [], 'provider_checks': [], 'deferred_providers': []}
        else:
            import core
            lookup = core.candidates
    try:
        result = engine.enrich(SPEC, root, item_id, settings, lookup=nfo_lookup(lookup, imdb_id, tmdb_id, row, archive), now=now, force=force)
    except ValueError as exc:
        if _gone(exc):
            return {'status': 'gone', 'offline_only': True}
        raise
    if result.get('cached'):
        offline_only = True
    try:
        art = artwork(root, item_id, settings, fetch=fetch, now=now, report=result)
        if art.get('status') not in ('complete', 'skip', 'no_key'):
            offline_only = False
    except Exception as exc:       # das Nachladen kostet nie den Abgleich
        if _gone(exc):
            return {**result, 'offline_only': offline_only}
        try:
            import diagnostics
            diagnostics.error('lokal_artwork_failed', exc)
        except Exception:
            pass
    # Planer: ohne Netzabfrage kein 6-s-Abstand (planner.enrich_step)
    return {**result, 'offline_only': offline_only}


# ------------------------------------------------------------------ Cover und Altersfreigabe (0.6.184)
# Björn 29.11.2026: lokale Filme ohne Cover („dann wäre eine Erwartung, dass ein Cover online nachgeladen wird“) und
# ohne FSK („Die Unglaublichen, Die Schlümpfe, Die Eiskönigin“). Über die Kennung aus NFO oder Abgleich: TMDB-Datensatz
# (deutsches Plakat, Freigabe DE aus release_dates bzw. content_ratings); ohne TMDB-Kennung über die IMDb-Nummer
# (TMDB find). Gespeichert in lokal.sqlite3 (online_poster, online_age), nie in den Archivordnern.
ARTWORK_TTL = 30 * 86400
ARTWORK_RETRY = 86400
TMDB_IMAGE = 'https://image.tmdb.org/t/p/w500'


def _needs(row):
    poster = not lokal.https_image(row.get('poster')) and not lokal.https_image(row.get('online_poster'))
    age = not (row.get('age') is not None and 'FSK' in str(row.get('age_source') or '')) and row.get('online_age') is None
    return poster, age


def known_ids(row, report):
    """(IMDb-Nummer, TMDB-Nummer) aus NFO, sonst aus dem eindeutigen Abgleich."""
    import portal_reference
    imdb, tmdb = str(row.get('imdb_id') or ''), str(row.get('tmdb_id') or '')
    sel = portal_reference.selected(report) or {}
    ref = str(sel.get('reference_id') or '')
    if not imdb and sel.get('provider') in ('IMDb Offline', 'OMDb') and lokal.IMDB.fullmatch(ref):
        imdb = ref
    if not tmdb and sel.get('provider') == 'TMDB' and ref.split('/')[-1].isdigit():
        tmdb = ref.split('/')[-1]
    if not imdb and lokal.IMDB.fullmatch(str(((report or {}).get('metadata') or {}).get('imdb_id') or '')):
        imdb = report['metadata']['imdb_id']
    return (imdb if lokal.IMDB.fullmatch(imdb) else ''), (tmdb if tmdb.isdigit() else '')


def tmdb_age(data, series):
    """Freigabe DE aus einem TMDB-Datensatz (strengste Angabe); None ohne deutsche Angabe."""
    import categories
    ages = []
    if series:
        for r in ((data.get('content_ratings') or {}).get('results') or []):
            if r.get('iso_3166_1') == 'DE':
                ages.append(categories.age_of(r.get('rating')))
    else:
        for r in ((data.get('release_dates') or {}).get('results') or []):
            if r.get('iso_3166_1') == 'DE':
                ages += [categories.age_of(x.get('certification')) for x in r.get('release_dates') or [] if str(x.get('certification') or '').strip()]
    ages = [a for a in ages if a is not None]
    return max(ages) if ages else None


def artwork(root, item_id, settings, *, fetch=None, now=None, report=None):
    """Cover und Freigabe eines lokalen Films/einer Serie nachladen (höchstens alle 30 Tage). Rückgabe: Zusammenfassung."""
    now = time.time() if now is None else float(now)
    db = lokal._connect(root)
    try:
        row = engine.subject(SPEC, db, item_id)
    finally:
        db.close()
    if row.get('kind') not in ('movie', 'series'):
        return {'status': 'skip'}
    need_poster, need_age = _needs(row)
    if not need_poster and not need_age:
        return {'status': 'complete'}
    if report is None or report.get('status') is None:
        report = cached(root, row['id'])
    key = str((settings or {}).get('tmdb') or '')
    found = {'checked': now}
    status = 'no_key'
    if key:
        if fetch is None:
            import core
            fetch = core.tmdb
        series = row['kind'] == 'series'
        imdb, tmdb = known_ids(row, report)
        status = 'no_id'
        try:
            if not tmdb and imdb:
                hit = fetch('find/' + imdb, key, {'external_source': 'imdb_id'}) or {}
                results = hit.get('tv_results' if series else 'movie_results') or []
                if len(results) == 1 and str(results[0].get('id') or '').isdigit():
                    tmdb = str(results[0]['id'])
            if tmdb:
                endpoint = 'tv' if series else 'movie'
                data = fetch('%s/%s' % (endpoint, tmdb), key, {'append_to_response': 'content_ratings' if series else 'release_dates'}) or {}
                path = str(data.get('poster_path') or '')
                if path.startswith('/') and not any(ch in path for ch in '<>"\' '):
                    found['poster'] = TMDB_IMAGE + path
                found['age'] = tmdb_age(data, series)
                status = 'ok'
        except Exception:
            found['checked'] = now - ARTWORK_TTL + ARTWORK_RETRY     # Dienst gestört: morgen erneut
            status = 'error'
    db = lokal._connect(root)
    try:
        with db:
            db.execute("""UPDATE lokal_items SET online_checked=?,
                online_poster=CASE WHEN ?!='' THEN ? ELSE online_poster END,
                online_age=COALESCE(?,online_age),
                online_age_source=CASE WHEN ? IS NOT NULL THEN 'TMDB (FSK)' ELSE online_age_source END WHERE id=?""",
                       (found['checked'], found.get('poster', ''), found.get('poster', ''), found.get('age'), found.get('age'), row['id']))
    finally:
        db.close()
    return {'status': status, 'poster': bool(found.get('poster')), 'age': found.get('age')}


def artwork_pending(root, limit=10, now=None):
    """Filme/Serien ohne Cover oder ohne deutsche Freigabe, seit 30 Tagen nicht nachgefragt."""
    now = time.time() if now is None else float(now)
    db = lokal._connect(root)
    try:
        # 0.6.187 (Mac-Prüfung 0.6.184): auch Titel einer gerade nicht eingehängten Freigabe (das Nachladen braucht nur
        # die Kennung); ein Cover aus dem Archivordner muss nicht nachgeladen werden
        rows = db.execute("""SELECT id FROM lokal_items WHERE kind IN ('movie','series') AND state IN ('ok','offline') AND online_checked<?
            AND ((poster NOT LIKE 'https://%' AND online_poster='' AND local_poster='') OR (online_age IS NULL AND NOT (age IS NOT NULL AND age_source LIKE '%FSK%')))
            ORDER BY online_checked, title LIMIT ?""", (now - ARTWORK_TTL, max(1, int(limit)))).fetchall()
    finally:
        db.close()
    return [r[0] for r in rows]


def _current(root, ids):
    """0.6.193: nur Titel, die es noch gibt (entfernte Dateien, state 'gone', kosten keine Abgleichszeit)."""
    if not ids:
        return []
    db = lokal._connect(root)
    try:
        keep = {r[0] for r in db.execute("SELECT id FROM lokal_items WHERE state IN ('ok','offline') AND id IN (%s)"
                                         % ','.join('?' * len(ids)), list(ids))}
    finally:
        db.close()
    return [i for i in ids if i in keep]


def pending(root, limit=10, now=None):
    out = _current(root, engine.pending(SPEC, root, limit * 3, now))[:limit]
    if len(out) < limit:
        out += [i for i in artwork_pending(root, limit - len(out), now) if i not in out]
    return out


def metrics(root):
    """Wie bei den Plattformen, aber nur Titel, die es noch gibt (0.6.193: Dashboard-Zahlen)."""
    import json
    db = engine._conn(SPEC, root)
    try:
        listed = db.execute("SELECT COUNT(*) FROM lokal_items WHERE kind IN ('movie','series') AND state IN ('ok','offline')").fetchone()[0]
        rows = db.execute("""SELECT r.payload, r.checked FROM lokal_reference_checks r JOIN lokal_items i ON i.id=r.item_id
            WHERE i.kind IN ('movie','series') AND i.state IN ('ok','offline')""").fetchall()
        stored = db.execute('SELECT COUNT(*) FROM lokal_reference_checks').fetchone()[0]
    finally:
        db.close()
    counts, newest, oldest = {}, 0.0, 0.0
    for payload, checked in rows:
        try:
            status = json.loads(payload).get('status')
        except (ValueError, AttributeError):
            status = 'invalid'
        counts[status] = counts.get(status, 0) + 1
        checked = float(checked or 0)
        newest = max(newest, checked)
        oldest = checked if not oldest else min(oldest, checked)
    return {'checked': sum(counts.values()), 'by_status': counts, 'last_checked': newest, 'oldest_checked': oldest,
            'stored': stored, 'listed': int(listed or 0)}


def diagnosis(root):
    """0.6.193 (L4): Abschnitt „lokal“ der Diagnose – Stand, Abgleich nach Art und NFO, Namensmuster (ohne Dateinamen)."""
    import json
    out = {'state': lokal.state(root)}
    db = engine._conn(SPEC, root)
    try:
        by = {}
        for kind, nfo, payload in db.execute("""SELECT i.kind, i.nfo, r.payload FROM lokal_items i
                LEFT JOIN lokal_reference_checks r ON r.item_id=i.id WHERE i.kind IN ('movie','series') AND i.state IN ('ok','offline')"""):
            try:
                status = json.loads(payload).get('status') if payload else 'unchecked'
            except (ValueError, AttributeError):
                status = 'invalid'
            key = '%s/%s' % (kind, 'nfo' if nfo else 'ohne_nfo')
            by.setdefault(key, {})[status] = by.setdefault(key, {}).get(status, 0) + 1
        out['reference_by_kind'] = by
        patterns = {'movie_like_episode': 0, 'movie_without_year': 0, 'episode_without_number': 0, 'episodes_without_season': 0}
        for kind, title, year, season, episode in db.execute("""SELECT kind, title, year, season, episode FROM lokal_items
                WHERE kind IN ('movie','episode') AND state IN ('ok','offline')"""):
            if kind == 'movie':
                patterns['movie_like_episode'] += bool(lokal.EP_WORD.search(title or '') or lokal.LEAD_NUMBER.match(title or ''))
                patterns['movie_without_year'] += not year
            else:
                patterns['episode_without_number'] += episode is None
                patterns['episodes_without_season'] += season is None
        out['patterns'] = patterns
        out['series_in_several_folders'] = db.execute("""SELECT COUNT(*) FROM (SELECT LOWER(title) t FROM lokal_items
            WHERE kind='series' AND state IN ('ok','offline') GROUP BY t HAVING COUNT(DISTINCT folder)>1)""").fetchone()[0]
    finally:
        db.close()
    try:     # 0.6.199: doppelte Kacheln mit Kennungen (Björn 30.11.: „Filme doppelt“)
        out['duplicates'] = lokal.duplicate_candidates(root)
    except Exception as e:
        out['duplicates'] = {'error': str(e)[:200]}
    return out


def _wiki_rows(root):
    reports = all_cached(root)
    db = lokal._connect(root)
    try:
        rows = [dict(r) for r in db.execute("SELECT * FROM lokal_items WHERE kind IN ('movie','series') AND state IN ('ok','offline')")]
    finally:
        db.close()
    return [(r, known_ids(r, reports.get(r['id']))[0]) for r in rows]


def wiki_refs(root, all_refs=False):
    """IMDb-Nummern lokaler Titel ohne deutsche Freigabe – für die Wikidata-FSK-Runde (kids_rules.fetch_round).
    ``all_refs``: alle Nummern (Abgleich der gespeicherten Freigaben)."""
    out = []
    for row, imdb in _wiki_rows(root):
        if imdb and (all_refs or _needs(row)[1]) and imdb not in out:
            out.append(imdb)
    return out


def store_wiki_ages(root, ages):
    """Wikidata-FSK (ref → Alter oder None) an die lokalen Titel schreiben. Rückgabe: Anzahl geänderter Titel."""
    changed = []
    for row, imdb in _wiki_rows(root):
        if imdb and imdb in ages and row.get('wiki_age') != ages[imdb]:
            changed.append((ages[imdb], row['id']))
    if changed:
        db = lokal._connect(root)
        try:
            with db:
                db.executemany('UPDATE lokal_items SET wiki_age=? WHERE id=?', changed)
        finally:
            db.close()
    return len(changed)
