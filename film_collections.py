"""Filmreihen/Sammlungen auf der Filmseite (0.6.250, Björn 1.12.2026: „Sammlungen von Filmen anlegen, wo es sinnvoll
Sammlungen gibt“; auf der Seite stand „Filmreihe: Marvel's The Avengers Filmreihe“ nur als Text).

* Quelle der Zugehörigkeit: NFO <set> (Kodi/Jellyfin; Jellyfin auch mit tmdbcolid) – das, was der Film selbst sagt;
* Teile der Reihe: TMDB-Sammlung (collection/<id>, mit Björns TMDB-Zugang), sonst die Filme des Archivs mit derselben
  <set>-Angabe. Eine Sammlung ohne Kennung wird bei TMDB nur bei genau einem gleichnamigen Treffer genommen.
* je Teil: im Archiv vorhanden (öffnen/abspielen) oder fehlt (im Katalog suchen). Nur lesen, nichts wird geschrieben.
"""
from __future__ import annotations

import json
import re
import unicodedata

import lokal

IMAGE = 'https://image.tmdb.org/t/p/w342'
MAX_PARTS = 40


def key(text):
    text = unicodedata.normalize('NFKD', str(text or '').replace('ß', 'ss')).encode('ascii', 'ignore').decode().casefold()
    return ' '.join(re.findall(r'[a-z0-9]+', text))


def _set_key(name):
    """„Marvel's The Avengers Filmreihe“ = „The Avengers Collection“ = „Avengers“ (Wortlaut der Reihenbezeichnung ohne Zusatz)."""
    k = key(name)
    k = re.sub(r'\b(filmreihe|reihe|collection|sammlung|kollektion|saga|trilogie|trilogy)\b', ' ', k)
    return ' '.join(k.split())


def local_parts(root, name):
    """Filme des Archivs mit derselben <set>-Angabe, nach Jahr."""
    want = _set_key(name)
    if not want:
        return []
    db = lokal._connect(root)
    try:
        rows = [dict(r) for r in db.execute(
            "SELECT id, title, year, imdb_id, tmdb_id, state, local_poster, nfo_people FROM lokal_items "
            "WHERE kind='movie' AND state IN ('ok','offline') AND nfo_people LIKE '%\"set\"%'")]
    finally:
        db.close()
    out, seen = [], set()
    for r in sorted(rows, key=lambda r: (r['state'] != 'ok', r['year'] or 9999, r['title'] or '')):
        try:
            people = json.loads(r['nfo_people'] or '{}')
        except ValueError:
            continue
        if _set_key(people.get('set')) != want:
            continue
        ident = (key(r['title']), r['year'])
        if ident in seen:           # Fassungen desselben Films: eine Zeile
            continue
        seen.add(ident)
        out.append({'title': r['title'], 'year': r['year'], 'local_id': r['id'], 'playable': r['state'] == 'ok',
                    'imdb_id': r['imdb_id'] or '', 'tmdb_id': r['tmdb_id'] or '', 'set_id': people.get('set_id') or '',
                    'local_poster': '/api/kids-image?lokal=%s' % r['id'] if r['local_poster'] else ''})
    return sorted(out, key=lambda p: (p['year'] or 9999, p['title'] or ''))


def tmdb_parts(collection_id, api_key, fetch=None):
    import core
    data = (fetch or core.tmdb)('collection/%s' % collection_id, api_key)
    parts = []
    for p in (data.get('parts') or [])[:MAX_PARTS]:
        date = str(p.get('release_date') or '')
        parts.append({'title': str(p.get('title') or p.get('original_title') or '')[:200],
                      'year': int(date[:4]) if date[:4].isdigit() else None, 'tmdb_id': str(p.get('id') or ''),
                      'poster': IMAGE + p['poster_path'] if str(p.get('poster_path') or '').startswith('/') else ''})
    parts.sort(key=lambda p: (p['year'] or 9999, p['title']))
    return str(data.get('name') or '')[:200], parts


def find_collection(name, api_key, fetch=None):
    """TMDB-Sammlung zu einem Reihennamen – nur bei genau einem Treffer mit gleichem Kern."""
    import core
    want = _set_key(name)
    if not want:
        return ''
    hits = (fetch or core.tmdb)('search/collection', api_key, {'query': name}).get('results') or []
    same = [h for h in hits if _set_key(h.get('name')) == want]
    return str(same[0]['id']) if len(same) == 1 else ''


MAX_ID_LOOKUPS = 12


def _by_ids(root, parts, used, api_key, fetch=None):
    """0.6.255 (Mac-Prüfung 0.6.253: „Marvel's The Avengers“ 2012 weiter „fehlt“ – seine Archiv-NFO hat kein <set>, nur
    die IMDb-Kennung): offene TMDB-Teile über die Kennung mit dem ganzen Archiv abgleichen. Erst TMDB-Kennung des Archivs,
    dann die IMDb-Kennung des Teils (TMDB movie/<id>/external_ids) – nur für Teile, zu denen das Archiv einen Film
    desselben Jahres (±1) mit IMDb-Kennung hat, höchstens MAX_ID_LOOKUPS Abrufe. Nur gleiche Kennung verbindet."""
    import core
    open_parts = [p for p in parts if not p.get('local_id') and p.get('tmdb_id')]
    if not open_parts:
        return
    db = lokal._connect(root)
    try:
        rows = [dict(r) for r in db.execute(
            "SELECT id, year, imdb_id, tmdb_id, state, local_poster FROM lokal_items WHERE kind='movie' "
            "AND state IN ('ok','offline') AND (imdb_id LIKE 'tt%' OR tmdb_id<>'')")]
    finally:
        db.close()
    rows = [r for r in rows if r['id'] not in used]
    rows.sort(key=lambda r: r['state'] != 'ok')                    # vorhandene Fassung vor ausgehängter

    def take(p, r):
        used.add(r['id'])
        p.update(local_id=r['id'], playable=r['state'] == 'ok',
                 local_poster='/api/kids-image?lokal=%s' % r['id'] if r['local_poster'] else '')
    lookups = 0
    for p in open_parts:
        r = next((r for r in rows if r['id'] not in used and str(r['tmdb_id'] or '') == p['tmdb_id']), None)
        if r:
            take(p, r)
            continue
        near = [r for r in rows if r['id'] not in used and str(r['imdb_id'] or '').startswith('tt') and p.get('year')
                and r['year'] and abs(r['year'] - p['year']) <= 1]
        if not near or lookups >= MAX_ID_LOOKUPS:
            continue
        lookups += 1
        try:
            imdb = str(((fetch or core.tmdb)('movie/%s/external_ids' % p['tmdb_id'], api_key) or {}).get('imdb_id') or '')
        except Exception:
            continue
        r = next((r for r in near if r['imdb_id'] == imdb), None) if imdb.startswith('tt') else None
        if r:
            take(p, r)


def collection(root, name, tmdb_id='', api_key='', fetch=None):
    local = local_parts(root, name)
    tmdb_id = str(tmdb_id or next((p['set_id'] for p in local if p.get('set_id')), '') or '')
    out = {'name': name, 'source': 'NFO', 'parts': local}
    if not api_key:
        return out
    try:
        if not tmdb_id.isdigit():
            tmdb_id = find_collection(name, api_key, fetch)
        if not tmdb_id:
            return out
        title, parts = tmdb_parts(tmdb_id, api_key, fetch)
    except Exception as exc:          # TMDB nicht erreichbar: die Teile im Archiv reichen
        out['note'] = 'TMDB gerade nicht erreichbar (%s)' % str(exc)[:80]
        return out
    if not parts:
        return out
    used = set()
    for p in parts:
        hit = next((l for l in local if l['local_id'] not in used and (
            (l['tmdb_id'] and l['tmdb_id'] == p['tmdb_id']) or
            (key(l['title']) == key(p['title']) and (not l['year'] or not p['year'] or abs(l['year'] - p['year']) <= 1)))), None)
        if hit:
            used.add(hit['local_id'])
            p.update(local_id=hit['local_id'], playable=hit['playable'], local_poster=hit['local_poster'])
    # 0.6.253 (Mac-Prüfung 0.6.251 F1: „Marvel's The Avengers“ 2012 stand als „fehlt“, obwohl im Archiv – NFO nur mit IMDb-Kennung,
    # TMDB nennt den Teil anders): ein Archivfilm dieser Filmreihe (laut eigener NFO) passt zu dem einzigen noch offenen TMDB-Teil
    # desselben Jahres
    for l in local:
        if l['local_id'] in used or not l['year']:
            continue
        same = [p for p in parts if not p.get('local_id') and p['year'] == l['year']]
        if len(same) == 1:
            used.add(l['local_id'])
            same[0].update(local_id=l['local_id'], playable=l['playable'], local_poster=l['local_poster'])
    _by_ids(root, parts, used, api_key, fetch)
    extra = [l for l in local if l['local_id'] not in used]      # im Archiv, aber nicht in der TMDB-Liste
    return {'name': title or name, 'source': 'TMDB', 'tmdb_id': tmdb_id,
            'parts': sorted(parts + extra, key=lambda p: (p['year'] or 9999, p['title'] or ''))}
