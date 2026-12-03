"""Genre-Rückfall aus offenen, strukturierten Quellen (0.6.262).

Anlass: Björn 1.12.2026 („Billy Kuckuck … zumindest der Rückfall auf Wiki bringt schon deutlich mehr Daten und auch
Genre“; „Anna im Land der tausend Seen … gibt es direkt bei ARD“). Mac-Probe 0.6.262 (probe_06262_quellen.json):
Wikidata kennt nur einen kleinen Teil der Kennungen ohne Genre (291 gefragt → 43 Objekte, 24 mit Genre), die
ARD-Sendungsseite führt kein Genre, aber ein Kinderkennzeichen (isChildContent) mit Zielgruppe und FSK.

Zwei Wege, beide nur für Werke ohne Genre, gedrosselt und mit Merker (je Kennung höchstens alle 30 Tage):

* Wikidata über die vorhandene Kennung (TMDB-Film P4947, TMDB-Serie P4983, IMDb P345, eigene Wikidata-Kennung):
  Genre (P136, nur Genres, die die App kennt – alles andere wird verworfen), Regie (P57), Drehbuch (P58), Reihe (P179)
  und der deutsche Wikipedia-Artikel als Beleg. Kein Titelabgleich, keine Kennung wird geändert. Liefert eine Kennung
  mehr als ein Wikidata-Objekt, gilt sie als unklar und wird übergangen.
* ARD-Sendungsseite (page-gateway, im Stundenlimit von broadcaster): isChildContent → Genre „Kinder“ mit eigener Quelle
  „ARD (Kinderinhalt)“. Für die Kinderecke zählt das wie ein abgeleitetes Genre (kids_rules.DERIVED_SOURCES): der Titel
  kommt höchstens auf die Warteliste, Eltern geben frei. Zielgruppe (Alter von/bis) und FSK stehen als Info am Werk.

Keine KI, keine freie Websuche, keine Titel an Dritte außer der Kennung (Wikidata) bzw. der Senderkennung (ARD).
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse

SPARQL = 'https://query.wikidata.org/sparql'
RETRY = 30 * 86400
BATCH = 120                 # Kennungen je SPARQL-Abfrage
WIKIDATA_SOURCE = 'Wikidata (nachgetragen)'
ARD_SOURCE = 'ARD (Kinderinhalt)'
PROPS = {('movie', 'TMDB'): 'P4947', ('series', 'TMDB'): 'P4983', ('movie', 'IMDb'): 'P345', ('series', 'IMDb'): 'P345',
         ('movie', 'IMDb Offline'): 'P345', ('series', 'IMDb Offline'): 'P345'}
QID = re.compile(r'Q\d{1,12}')
TT = re.compile(r'tt\d{5,10}')

# ------------------------------------------------------------------ Genre-Namen aus Wikidata (englische Bezeichnung)

# Wörter, die ein Genre nur näher bestimmen; ein unbekanntes davon schadet nicht („psychological thriller“ → Thriller).
# Nur diese Vorsätze tragen selbst ein Genre bei – „family drama“ ist ein Drama für Erwachsene, kein Familienfilm.
_MODIFIERS = {'crime': 'Krimi', 'romantic': 'Romantik', 'historical': 'Historie', 'war': 'Kriegsfilm', 'action': 'Action',
              'science fiction': 'Science-Fiction', 'sci-fi': 'Science-Fiction', 'fantasy': 'Fantasy', 'horror': 'Horror',
              'comedy': 'Komödie', 'musical': 'Musical', 'animated': 'Animation', "children's": 'Kinder',
              'mystery': 'Mystery', 'adventure': 'Abenteuer', 'western': 'Western', 'biographical': 'Biografie',
              'documentary': 'Dokumentation'}
_WHOLE = {"children's": 'Kinder', 'children': 'Kinder', 'family': 'Familie', 'historical': 'Historie',
          'biographical': 'Biografie', 'biopic': 'Biografie', 'animated': 'Animation', 'animation': 'Animation',
          'police procedural': 'Krimi', 'detective fiction': 'Krimi', 'whodunit': 'Krimi', 'crime fiction': 'Krimi',
          'telenovela': 'Seifenoper', 'soap opera': 'Seifenoper', 'sitcom': 'Komödie', 'mockumentary': 'Komödie',
          'slasher': 'Horror', 'talk show': 'Talk', 'game show': 'Spielshow', 'quiz show': 'Spielshow',
          'reality television': 'Reality-TV', 'news program': 'Nachrichten', 'news programme': 'Nachrichten',
          'romance': 'Romantik', 'romantic': 'Romantik', 'sci-fi': 'Science-Fiction', 'erotic': 'Erotik',
          'documentary': 'Dokumentation', 'docudrama': 'Dokumentation', 'nature documentary': 'Dokumentation',
          'travel documentary': 'Reise', 'cooking show': 'Kochen', 'cooking': 'Kochen', 'sports': 'Sport',
          'short film': 'Kurzfilm', 'musical': 'Musical', 'music': 'Musik', 'concert film': 'Musik',
          'satire': 'Satire', 'political satire': 'Satire', 'parody': 'Satire', 'spoof': 'Satire', 'comedy-drama': ['Komödie', 'Drama'],
          'comedy drama': ['Komödie', 'Drama'], 'romantic comedy': ['Romantik', 'Komödie'],
          'crime thriller': ['Krimi', 'Thriller'], 'crime drama': ['Krimi', 'Drama']}
# „… film“, „… television series“ usw. nennen nur das Medium
_MEDIUM = re.compile(r"\s+(?:television|tv|web)?\s*(?:film|films|movie|series|serial|program|programme|show|miniseries|anime)$")
_NOT_A_GENRE = {'television series', 'film', 'tv series', 'miniseries', 'television program',
                'teen', 'lgbt-related', 'lgbtq-related', 'christmas', 'coming-of-age story', 'independent', 'heimatfilm',
                'feature film', 'television film', 'tv film', 'made-for-tv'}


def _known():
    from metadata import GENRES
    return set(GENRES.values())


def _single(text):
    from metadata import genre_names
    if not text or text in _NOT_A_GENRE:
        return []
    if text in _WHOLE:
        hit = _WHOLE[text]
        return list(hit) if isinstance(hit, list) else [hit]
    names = genre_names(text)
    return names if names and set(names) <= _known() else []


def genre(label):
    """Kanonische Genres (Liste) für eine englische Wikidata-Genre-Bezeichnung, [] wenn die App sie nicht sicher kennt."""
    text = ' '.join(str(label or '').lower().replace('\u2019', "'").split())
    if not text or text in _NOT_A_GENRE:
        return []
    core = _MEDIUM.sub('', text).strip()
    for probe in (text, core):
        found = _single(probe)
        if found:
            return found
    words = core.split()
    if len(words) < 2 or core in _NOT_A_GENRE:
        return []
    # Grundwort am Ende („psychological thriller“, „legal drama“); ein Vorsatz zählt nur aus _MODIFIERS
    head = _single(words[-1])
    if not head:
        return []
    rest = ' '.join(words[:-1])
    return sorted(set(head + ([_MODIFIERS[rest]] if rest in _MODIFIERS else [])))


def genres(labels):
    out = set()
    for label in labels or []:
        out.update(genre(label))
    return sorted(out)


# ------------------------------------------------------------------ Wikidata über Kennung

def candidates(c, limit=600, now=None, work_ids=None):
    """Werke ohne Genre mit aktivem Angebot und einer Kennung, die Wikidata führt; je Kennung höchstens alle 30 Tage.
    work_ids (0.6.271, gezielter Nachtrag „Genre jetzt nachschlagen“): nur diese Werke, ohne die 30-Tage-Sperre.
    Returns {(prop, kennung): kind}."""
    import catalog
    now = time.time() if now is None else now
    tried = {} if work_ids is not None else (catalog.get_state(c, 'wikidata_genre_tried', {}) or {})
    only, ids = '', []
    if work_ids is not None:
        ids = [str(x) for x in work_ids][:900]
        if not ids:
            return {}
        only = 'AND w.id IN (%s)' % ','.join('?' * len(ids))
    wanted = list(catalog.genre_interest(c, now)) if work_ids is None else []   # 0.6.271: zuletzt geöffnete zuerst
    marks = ','.join('?' * len(wanted)) or "''"
    out = {}
    for kind, provider, ref in c.execute(
            """SELECT w.kind,json_extract(w.meta,'$.provider'),json_extract(w.meta,'$.reference_id') FROM works w
            WHERE json_valid(w.meta) AND w.kind IN ('movie','series') AND w.state!='manual'
            AND json_extract(w.meta,'$.provider') IN ('TMDB','IMDb','IMDb Offline','Wikidata')
            AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)
            AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1) %s
            GROUP BY 1,2,3 ORDER BY MAX(w.show_key IN (%s) OR ('#'||w.id) IN (%s)) DESC""" % (only, marks, marks), ids + wanted + wanted):
        ref = str(ref or '').strip()
        if provider == 'Wikidata':
            prop = 'item' if QID.fullmatch(ref) else None
        else:
            prop = PROPS.get((kind, provider))
            if prop == 'P345' and not TT.fullmatch(ref):
                prop = None
            if prop in ('P4947', 'P4983') and not ref.isdigit():
                prop = None
        if not prop:
            continue
        key = '%s:%s' % (prop, ref)
        if key in tried and now - float(tried[key] or 0) < RETRY:
            continue
        out[(prop, ref)] = kind
        if len(out) >= limit:
            break
    return out


def _label(var):
    return ('OPTIONAL { ?%(v)s rdfs:label ?%(v)sde FILTER(LANG(?%(v)sde)="de") } '
            'OPTIONAL { ?%(v)s rdfs:label ?%(v)smul FILTER(LANG(?%(v)smul)="mul") } '
            'OPTIONAL { ?%(v)s rdfs:label ?%(v)sen FILTER(LANG(?%(v)sen)="en") } '
            'BIND(COALESCE(?%(v)sde,?%(v)smul,?%(v)sen) AS ?%(v)sl) ') % {'v': var}


def sparql_query(prop, ids):
    values = ' '.join(('wd:%s' % x) if prop == 'item' else '"%s"' % x.replace('"', '') for x in ids)
    bind = 'VALUES ?item { %s } BIND(STRAFTER(STR(?item), "entity/") AS ?id)' % values if prop == 'item' else \
        'VALUES ?id { %s } ?item wdt:%s ?id .' % (values, prop)
    return ('SELECT ?id ?item (GROUP_CONCAT(DISTINCT ?gen;separator="|") AS ?genres) '
            '(GROUP_CONCAT(DISTINCT ?dl;separator="|") AS ?directors) (GROUP_CONCAT(DISTINCT ?wl;separator="|") AS ?writers) '
            '(SAMPLE(?sl) AS ?series) (SAMPLE(?art) AS ?article) WHERE { %s '
            'OPTIONAL { ?item wdt:P136 ?g . ?g rdfs:label ?gen FILTER(LANG(?gen)="en") } '
            'OPTIONAL { ?item wdt:P57 ?d . %s } OPTIONAL { ?item wdt:P58 ?w . %s } OPTIONAL { ?item wdt:P179 ?s . %s } '
            'OPTIONAL { ?art schema:about ?item ; schema:isPartOf <https://de.wikipedia.org/> } '
            '} GROUP BY ?id ?item') % (bind, _label('d'), _label('w'), _label('s'))


def fetch(prop, ids, version='', timeout=30):
    """SPARQL-Abfrage für einen Stapel Kennungen (Netz). Returns bindings."""
    import core
    url = SPARQL + '?' + urllib.parse.urlencode({'query': sparql_query(prop, ids), 'format': 'json'})
    headers = {'Accept': 'application/sparql-results+json',
               'User-Agent': 'MediathekAtlas/%s (lokale Mediathek-App)' % (version or '0')}
    with core.open_url(url, None, headers, timeout=timeout) as r:
        raw = r.read(8_000_000)
    return (json.loads(raw.decode('utf-8')).get('results') or {}).get('bindings') or []


def _split(value, limit=8):
    seen = []
    for part in str(value or '').split('|'):
        part = ' '.join(part.split())[:120]
        if part and part not in seen and not QID.fullmatch(part):
            seen.append(part)
    return seen[:limit]


def parse(bindings):
    """bindings → {kennung: {qid, genres, directors, writers, series, dewiki}}; Kennungen mit mehreren Objekten fehlen."""
    by_id = {}
    for b in bindings or []:
        ref = (b.get('id') or {}).get('value') or ''
        item = ((b.get('item') or {}).get('value') or '').rsplit('/', 1)[-1]
        if not ref or not QID.fullmatch(item):
            continue
        by_id.setdefault(ref, []).append((item, b))
    out = {}
    for ref, rows in by_id.items():
        if len({i for i, _ in rows}) != 1:
            continue                                   # eine Kennung, zwei Objekte: unklar, lieber nichts
        item, b = rows[0]
        v = lambda k: (b.get(k) or {}).get('value') or ''
        article = v('article')
        out[ref] = {'qid': item, 'genres': genres(_split(v('genres'), 20)), 'raw_genres': _split(v('genres'), 6), 'directors': _split(v('directors')),
                    'writers': _split(v('writers')), 'series': _split(v('series'), 1)[0] if _split(v('series'), 1) else '',
                    'dewiki': article if article.startswith('https://de.wikipedia.org/') else ''}
    return out


def apply(c, asked, answers, now=None):
    """asked: {(prop, kennung): kind} (alle gefragten, auch ohne Antwort); answers: {kennung: Fund} oder None für einen
    gescheiterten Stapel (dann nicht als gefragt merken). Trägt Genre (nur bei Werken ohne Genre), Regie, Drehbuch, Reihe
    und Wikipedia-Link nach. Returns (Werke mit neuem Genre, Werke mit neuen Angaben, Beispiele)."""
    import catalog
    now = time.time() if now is None else now
    tried = catalog.get_state(c, 'wikidata_genre_tried', {}) or {}
    with_genre = touched = 0
    samples = []
    for (prop, ref), kind in asked.items():
        if answers is None or ref in answers.get('_failed', ()):
            continue
        tried['%s:%s' % (prop, ref)] = now
        found = answers.get(ref)
        if not found:
            continue
        if prop == 'item':
            where, args = "json_extract(w.meta,'$.provider')='Wikidata'", ()
        elif prop == 'P345':
            where, args = "json_extract(w.meta,'$.provider') IN ('IMDb','IMDb Offline')", ()
        else:
            where, args = "json_extract(w.meta,'$.provider')='TMDB'", ()
        for wid, title, meta in c.execute(
                """SELECT w.id,w.title,w.meta FROM works w WHERE w.kind=? AND json_valid(w.meta) AND w.state!='manual'
                AND %s AND json_extract(w.meta,'$.reference_id')=?
                AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)""" % where,
                (kind,) + args + (ref,)).fetchall():
            m = json.loads(meta)
            changed = False
            if found['genres']:
                m['genres'] = found['genres']
                m['genre_source'] = WIKIDATA_SOURCE
                for g in found['genres']:
                    c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)', (wid, g))
                with_genre += 1
                changed = True
            for key in ('directors', 'writers'):
                if found[key] and not m.get(key):
                    m[key] = found[key]
                    changed = True
            if found['series'] and not m.get('film_series'):
                m['film_series'] = found['series']
                changed = True
            if found['dewiki'] and not m.get('wikipedia_de'):
                m['wikipedia_de'] = found['dewiki']
                changed = True
            if changed:
                m.setdefault('wikidata_qid', found['qid'])
                c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), wid))
                touched += 1
                if len(samples) < 20:
                    samples.append({'title': str(title or '')[:80], 'genres': found['genres'], 'wikidata': found.get('raw_genres') or [], 'qid': found['qid'],
                                    'directors': found['directors'][:2]})
    tried = {k: t for k, t in tried.items() if now - float(t) < 2 * RETRY}
    catalog.set_state(c, 'wikidata_genre_tried', tried)
    return with_genre, touched, samples


# ------------------------------------------------------------------ ARD-Sendungsseite: Kinderkennzeichen

def ard_audience(page):
    """Kinderkennzeichen, Zielgruppe und FSK aus einem ARD-page-gateway-Item (Feldnamen laut Mac-Probe 0.6.262:
    isChildContent, targetAudienceAgeMin/Max, fskRating – auf der Seite und am Player-Widget bzw. dessen Sendung)."""
    if not isinstance(page, dict):
        return None
    widgets = page.get('widgets') if isinstance(page.get('widgets'), list) else []
    player = next((w for w in widgets if isinstance(w, dict) and str(w.get('type') or '').startswith('player')), None) or {}
    show = player.get('show') if isinstance(player.get('show'), dict) else {}

    def flag(v):
        return v is True or str(v).lower() == 'true'

    def age(v):
        try:
            n = int(v)
        except (TypeError, ValueError):
            return None
        return n if 0 <= n <= 99 else None
    child = flag(page.get('isChildContent')) or flag(player.get('isChildContent')) or flag(show.get('isChildContent'))
    fsk = str(page.get('fskRating') or player.get('maturityContentRating') or '').strip().upper()
    fsk = fsk if re.fullmatch(r'FSK\d{1,2}', fsk) else ''
    lo, hi = age(page.get('targetAudienceAgeMin')), age(page.get('targetAudienceAgeMax'))
    # 0.6.264 (BEFUND-06263 M2: die Folge „Happy Birthday, Sesamstraße!“ machte 124 Sinfoniekonzerte der Reihe „Klassik“ zu
    # Kinderinhalt): das Kennzeichen der Sendung (show.isChildContent) gilt für die Reihe, das der Folge nur für sie selbst
    return {'child': child, 'show_child': flag(show.get('isChildContent')), 'age_min': lo, 'age_max': hi, 'fsk': fsk}


def audience_text(a):
    """„5–13 Jahre · Kinderinhalt (ARD)“ für die Titelseite, '' ohne Angabe."""
    if not isinstance(a, dict):
        return ''
    parts = []
    lo, hi = a.get('age_min'), a.get('age_max')
    if lo is not None and hi is not None and hi < 99:
        parts.append('%d–%d Jahre' % (lo, hi))
    elif lo is not None:
        parts.append('ab %d Jahren' % lo)
    if a.get('child'):
        parts.append('Kinderinhalt')
    if a.get('fsk'):
        parts.append('FSK ' + a['fsk'][3:])
    return (' · '.join(parts) + ' (ARD)') if parts else ''


# 0.6.263/0.6.264 (Mac-Befund K1: „Anna im Land der tausend Seen“ kam spät; eine Wortliste zog Landesschau, BRISANT und
# Klassik vor): nur echte Hinweise ziehen vor – Kindersender, eine bekannte Kinderreihe im Sendungsnamen (nicht im
# Folgentitel). Sonst gilt die Reihenfolge des Bestands; die ARD-Abfrage läuft dafür stündlich (catalog_service).
def ard_priority(row):
    import catalog
    import categories
    channel = str(row.get('channel') or '').strip().lower()
    if channel in catalog.KIDS_CHANNELS:
        return 0
    if re.search(r'(?i)\b(?:' + categories.KNOWN_KIDS_SERIES + r')\b', str(row.get('topic') or '')):
        return 1
    return 2


def ard_candidates(c, limit=60, now=None):
    """Werke ohne Genre mit aktivem ARD-Angebot: je Reihe (show_key) bzw. Film ein Angebot, Kinderhinweise zuerst.
    Returns [(Schlüssel, kind, show_key oder '', work_id, payload)]."""
    import broadcaster
    import catalog
    now = time.time() if now is None else now
    tried = catalog.get_state(c, 'ard_kids_tried', {}) or {}
    found = {}
    for wid, kind, show, payload in c.execute(
            """SELECT w.id,w.kind,COALESCE(w.show_key,''),o.payload FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1
            WHERE w.kind IN ('movie','series') AND w.state!='manual'
            AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=w.id)
            AND json_extract(o.payload,'$.url_website') LIKE '%ardmediathek.de/%' ORDER BY w.id"""):
        key = ('show:' + show) if kind == 'series' and show else 'work:%s' % wid
        if key in tried and now - float(tried[key] or 0) < RETRY:
            continue
        row = json.loads(payload or '{}')
        prio = ard_priority(row)
        if key in found and found[key][0] <= prio:
            continue
        if not broadcaster.reference(row):
            continue
        found[key] = (prio, len(found) if key not in found else found[key][1], (key, kind, show if kind == 'series' else '', wid, row))
    return [entry for _, _, entry in sorted(found.values(), key=lambda x: (x[0], x[1]))][:limit]


def ard_apply(c, answers, now=None):
    """answers: {Schlüssel: (kind, show_key, work_id, Angaben oder None=Seite fehlt)}; gescheiterte Abrufe fehlen.
    Returns (Werke mit Genre „Kinder“, Beispiele)."""
    import catalog
    now = time.time() if now is None else now
    tried = catalog.get_state(c, 'ard_kids_tried', {}) or {}
    changed, samples = 0, []
    for key, (kind, show, wid, info) in answers.items():
        tried[key] = now
        if not info:
            continue
        if kind == 'series' and show:
            rows = c.execute("""SELECT id,title,meta FROM works WHERE kind='series' AND show_key=? AND state!='manual'
                AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=works.id)""", (show,)).fetchall()
        else:
            rows = c.execute("""SELECT id,title,meta FROM works WHERE id=? AND state!='manual'
                AND NOT EXISTS(SELECT 1 FROM work_genres g WHERE g.work_id=works.id)""", (wid,)).fetchall()
        whole_show = bool(info.get('show_child'))
        for rid, title, meta in rows:
            m = json.loads(meta or '{}')
            own = rid == wid
            child = info.get('child') if own else whole_show
            note = audience_text(info) if own else ('Kinderinhalt (ARD-Sendung)' if whole_show else '')
            if note:
                m['sender_audience'] = note
            if child:
                m['genres'] = ['Kinder']
                m['genre_source'] = ARD_SOURCE
                c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)', (rid, 'Kinder'))
                changed += 1
                if len(samples) < 20:
                    samples.append({'title': str(title or '')[:80], 'audience': note})
            if note or child:
                c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), rid))
    tried = {k: t for k, t in tried.items() if now - float(t) < 2 * RETRY}
    catalog.set_state(c, 'ard_kids_tried', tried)
    return changed, samples
