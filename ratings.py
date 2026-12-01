"""Bewertungen mehrerer Quellen für die Titelseite (0.6.250, Björn 1.12.2026: „ob wir Bewertungen von Rotten Tomatoes etc.
noch dazu bekommen“; Vorbild Infuse: TMDB · Metacritic · Rotten Tomatoes nebeneinander).

Quellen ohne Schlüssel und ohne Scraping:
* der Abgleich (IMDb-Archiv/TMDB) – wie bisher;
* NFO-Dateien (Kodi/Jellyfin <ratings><rating name="imdb|themoviedb|tomatometerallcritics|metacritic|…" max>);
* Wikidata (CC0): Aussage „Bewertung“ (P444) mit „bewertet durch“ (P447) Rotten Tomatoes bzw. Metacritic, über die
  IMDb-Nummer (P345); je Titel zwischengespeichert (60 Tage, ohne Treffer 14 Tage), nach einem Netzfehler 1 h Pause.
Angezeigt als Kürzel mit Wert, keine fremden Logos.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import urllib.parse
import urllib.request

SPARQL = 'https://query.wikidata.org/sparql'
FRESH_DAYS = 60
EMPTY_DAYS = 14
PAUSE = 3600
TIMEOUT = 8
_PAUSE = [0.0]
SCHEMA = 'CREATE TABLE IF NOT EXISTS title_ratings(ref TEXT PRIMARY KEY, data TEXT NOT NULL, checked REAL NOT NULL)'
TT = re.compile(r'tt\d{5,10}')
ORDER = ('IMDb', 'TMDB', 'Rotten Tomatoes', 'RT Publikum', 'Metacritic', 'Trakt', 'Letterboxd')
SHORT = {'Rotten Tomatoes': 'RT', 'RT Publikum': 'RT Publikum', 'Metacritic': 'Metacritic'}
NAMES = {'imdb': 'IMDb', 'themoviedb': 'TMDB', 'tmdb': 'TMDB', 'tomatometerallcritics': 'Rotten Tomatoes',
         'rottentomatoes': 'Rotten Tomatoes', 'tomatometer': 'Rotten Tomatoes', 'tomatometertopcritics': None,
         'tomatometerallaudience': 'RT Publikum', 'tomatometeraudience': 'RT Publikum', 'metacritic': 'Metacritic',
         'trakt': 'Trakt', 'letterboxd': 'Letterboxd'}


def entry(source, value, top=10, votes=0, origin=''):
    """Einheitlicher Eintrag {source, short, value (Anzeige), score (0..100), votes, origin}; None bei Unsinn."""
    try:
        value, top = float(value), float(top or 10)
    except (TypeError, ValueError):
        return None
    if not 0 < value <= top or top <= 0:
        return None
    score = round(value * 100 / top)
    if source in ('Rotten Tomatoes', 'RT Publikum'):
        text = '%d %%' % score
    elif source == 'Metacritic':
        text = '%d' % score
    else:
        text = ('%.1f' % (value * 10 / top)).replace('.', ',')
    return {'source': source, 'short': SHORT.get(source, source), 'value': text, 'score': score, 'votes': int(votes or 0),
            'origin': origin}


def from_nfo(items):
    out = []
    for r in items or []:
        if not isinstance(r, dict):
            continue
        name = re.sub(r'[^a-z]', '', str(r.get('name') or '').lower())
        source = NAMES.get(name)
        if name == 'default' and float(r.get('max') or 10) == 10:
            source = None                 # ohne Quelle: nicht zuordenbar, lieber weglassen
        e = entry(source, r.get('value'), r.get('max'), r.get('votes'), 'NFO') if source else None
        if e:
            out.append(e)
    return out


def merge(*lists):
    """Je Quelle der erste Eintrag (Reihenfolge der Listen = Vorrang), sortiert nach ORDER."""
    seen = {}
    for lst in lists:
        for e in lst or []:
            if e and e['source'] not in seen:
                seen[e['source']] = e
    return sorted(seen.values(), key=lambda e: ORDER.index(e['source']) if e['source'] in ORDER else 99)


# ------------------------------------------------------------------ Wikidata

def parse(bindings):
    """SPARQL-Ergebnis → [entry]. Rotten Tomatoes: Tomatometer (nicht Publikum), neueste Angabe; Metacritic: Metascore."""
    best = {}
    for b in bindings or []:
        by = (b.get('byLabel') or {}).get('value') or ''
        method = ((b.get('methodLabel') or {}).get('value') or '').lower()
        raw = ((b.get('score') or {}).get('value') or '').strip()
        date = (b.get('date') or {}).get('value') or ''
        if 'rotten tomatoes' in by.lower():
            source = 'RT Publikum' if 'audience' in method or 'publikum' in method else 'Rotten Tomatoes'
        elif 'metacritic' in by.lower():
            if 'user' in method:
                continue
            source = 'Metacritic'
        else:
            continue
        m = re.fullmatch(r'(\d+(?:[.,]\d+)?)\s*(%|/\s*(\d+))?', raw)
        if not m:
            continue
        value = float(m.group(1).replace(',', '.'))
        top = 100.0 if m.group(2) == '%' else float(m.group(3)) if m.group(3) else 100.0
        e = entry(source, value, top, 0, 'Wikidata')
        if e and (source not in best or date > best[source][0]):
            best[source] = (date, e)
    return merge([e for _, e in best.values()])


def _query(ref, version='', timeout=TIMEOUT):
    query = ('SELECT ?score ?byLabel ?methodLabel ?date WHERE { ?film wdt:P345 "%s" ; p:P444 ?st . ?st ps:P444 ?score . '
             'OPTIONAL { ?st pq:P447 ?by } OPTIONAL { ?st pq:P459 ?method } OPTIONAL { ?st pq:P585 ?date } '
             'SERVICE wikibase:label { bd:serviceParam wikibase:language "en" } } LIMIT 60' % ref)
    url = SPARQL + '?' + urllib.parse.urlencode({'query': query, 'format': 'json'})
    req = urllib.request.Request(url, headers={'Accept': 'application/sparql-results+json',
                                               'User-Agent': 'MediathekAtlas/%s (lokale Mediathek-App)' % version})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read(2_000_000).decode('utf-8'))
    return (data.get('results') or {}).get('bindings') or []


def wikidata(c, ref, query=None, now=None, version=''):
    """Bewertungen zu einer IMDb-Nummer (zwischengespeichert). Ohne Netz: Zwischenstand oder []."""
    ref = str(ref or '').strip()
    if not TT.fullmatch(ref):
        return []
    now = time.time() if now is None else now
    c.execute(SCHEMA)
    hit = c.execute('SELECT data, checked FROM title_ratings WHERE ref=?', (ref,)).fetchone()
    cached = json.loads(hit[0]) if hit else None
    if hit and now - hit[1] < (FRESH_DAYS if cached else EMPTY_DAYS) * 86400:
        return cached
    if now < _PAUSE[0]:
        return cached or []
    try:
        found = parse((query or _query)(ref, version))
    except (OSError, ValueError) as exc:
        _PAUSE[0] = now + PAUSE
        try:
            import diagnostics
            diagnostics.event('ratings_wikidata_failed', reason=str(exc)[:160])
        except Exception:
            pass
        return cached or []
    try:
        c.execute('INSERT OR REPLACE INTO title_ratings VALUES(?,?,?)', (ref, json.dumps(found), now))
    except sqlite3.Error:
        pass
    return found
