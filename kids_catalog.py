"""0.6.46 Kinderfilme und Kinderserien in der Kinderecke (Björn, 20.11.2026: „Kinderfilme und -serien
sollen auch in der Kinderecke verfügbar sein“).

Bis 0.6.45 zeigte die Kinderecke (/kinder, web/kids.*) nur die fertig geladenen Videos der YouTube-Abos
im Profil „Kinder“. Dieses Modul ergänzt Filme und Serien aus dem gemeinsamen Katalog (unified_index):

* Aufgenommen wird nur, was dort unter der festen Kategorie „Kinder“ steht. Diese Kategorie ist bewusst
  streng (categories.refine, catalog.category_clause, 0.5.103): nur eindeutige Kinder-Signale, nie neben
  Horror/Thriller/Krimi/Erotik/Krieg, höchstens FSK 6, und erst nach dem Abgleich der Metadaten
  („Unklassifiziert“ kommt nie hinein). „Familie“ allein reicht nicht.
* Nur Quellen, die im eigenen Player ohne Kopierschutz laufen: ARD/ZDF & Co., Netzkino, Pluto TV,
  JustWatch TV, Rakuten TV, TOGGO, Plex, ServusTV. Joyn, RTL+ und Crunchyroll öffnen nur beim Anbieter,
  YouTube-Katalogtitel nur im YouTube-Player mit fremden Vorschlägen: Beides führt aus der Kinderecke
  hinaus und bleibt draußen. Eine fertige Offline-Kopie spielt automatisch lokal (streaming.resolve).
* Serienfolgen von ARD/ZDF werden je Folge noch einmal geprüft: eine Folge mit Ausschluss-Genre erscheint
  nicht, auch wenn die Serie als Ganzes passt (0.6.91: Folgen ohne eigene Kinder-Einordnung bleiben drin).
* 0.6.98: Eine ARD/ZDF-Reihe muss selbst eindeutig Kinderprogramm sein (show_is_kids); ein einzelnes Werk mit
  „Kinder“ öffnet keine Nachrichten- oder Talkreihe mehr.
* 0.6.91: Als eindeutiges Kinder-Signal zählt auch der Sender (KiKA) oder eine Kinder-/Märchenreihe des Angebots
  (catalog.kids_signal_clause), weil erkannte Filme nur die Referenz-Genres tragen.
* Folgen und Abspielen gibt es nur für Titel, die gerade in dieser Liste stehen (``allowed``): Die
  Kinderecke kann so keine beliebigen Katalogeinträge öffnen.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

REF_KEYS = ('offer', 'netzkino', 'pluto', 'justwatch', 'rakuten', 'toggo', 'plex', 'servustv', 'job',
            'samsung', 'redbulltv', 'lokal')   # 0.6.99: Live-Sender (Samsung TV Plus, Red Bull TV); 0.6.182: Lokale Medien
SOURCES = ('mediatheken', 'lokal', 'netzkino', 'pluto', 'justwatch', 'rakuten', 'toggo', 'plex', 'servustv')
# 0.6.182 (Björn 29.11.2026: „Serien und Filme aus lokalen Archiven auch in der Kinderecke“; vorsichtige Variante): ein
# lokaler Titel kommt von selbst nur mit der Kategorie „Kinder“ hinein (wie jede Plattform, über den gemeinsamen Index).
# Familien-, Animations- und Zeichentricktitel ohne diese Kategorie stehen in der Elternansicht unter „Wartet auf
# Freigabe“ und kommen nach „Freigeben“ einzeln hinein (Kachelwahl tile:lokal:<id>); „Sperren“ nimmt sie wieder heraus.
LOCAL_HINT = re.compile(r'(?i)famil|animat|zeichentrick|trickfilm|kinder|children|kids|märchen|maerchen')
CATEGORY = 'Kinder'
# 0.6.91: 240 je Art schnitt die Liste nach dem Titel ab: Mit großen Kinderkatalogen von Pluto TV, Rakuten und
# JustWatch endete sie bei „D…“, Märchenfilme wie „Die Gänsemagd“ oder „Schneewittchen“ kamen nie an.
MAX_TITLES = 1500         # je Art (Filme, Serien)
MAX_EPISODES = 400
MAX_MERGED_EPISODES = 1600   # 0.6.164: Obergrenze einer Kachel mit gleichnamigen Teilen
TTL = 120.0
_SAFE_ID = re.compile(r'^[A-Za-z0-9_.:\-]{1,200}$')

_LOCK = threading.Lock()
_CACHE = {}               # root -> (monotonic, shelf)
_BUILDING = set()         # 0.6.81: Wurzeln, deren Liste gerade im Hintergrund erneuert wird


# 0.6.164 (Mac-Prüfung 0.6.162: 18 Kinderreihen mit demselben Bild): TheTVDB liefert für Reihen ohne Bild ein
# Platzhalterbild (…/images/missing/series.jpg); das ist kein Bild der Reihe und zählt wie keines.
PLACEHOLDER_PICTURES = ('/images/missing/',)


def _https(value):
    value = str(value or '')
    if any(p in value for p in PLACEHOLDER_PICTURES):
        return ''
    return value if value.startswith('https://') and len(value) <= 600 and not any(ch in value for ch in ' <>"\'') else ''


def _year(value):
    try:
        year = int(str(value or '')[:4])
    except (TypeError, ValueError):
        return None
    return year if 1880 <= year <= 2100 else None


def _seconds(value):
    try:
        value = int(float(value or 0))
    except (TypeError, ValueError):
        return 0
    return value if 0 < value < 86400 else 0


def watch_key(ref):
    """Schlüssel für Weiterschauen (watch_state.KEY): '<quelle>:<id>' wie im großen Player."""
    for name, value in (ref or {}).items():
        key = '%s:%s' % (name, value)
        if _SAFE_ID.fullmatch(key):
            return key
    return ''


def _tile(source, kind, title, year, poster, ref=None, series=None, duration=0):
    entry = {'source': source, 'kind': kind, 'title': str(title or 'Ohne Titel')[:200], 'year': _year(year),
             'poster': _https(poster), 'duration': _seconds(duration)}
    if ref:
        entry['ref'] = ref
        entry['key'] = watch_key(ref)
    if series:
        entry['series'] = series
    entry['id'] = '%s:%s' % (source, (ref or series or {}).get('id') or next(iter((ref or series or {}).values()), ''))
    return entry


def _platform_ok(source, item, view, limit):
    """0.6.109 (Mac-Prüfung 0.6.106): Plattform-Titel nach der AKTUELLEN Altersgrenze und strengerer Serienregel.

    * Die Kategorie „Kinder“ der Plattform-Kataloge wird beim Abgleich mit der damaligen Grenze berechnet; bei
      Grenze 6 blieben Netzkino-Filme mit FSK 12 („Run The Race“, „Die Bockreiter“) drin. Jetzt zählt die eigene
      FSK-Angabe des Anbieters gegen die Grenze im Elternbereich.
    * Serien kommen nicht über den Altersweg (Familie + FSK): Pluto-Familienserien für Erwachsene („Familie Dr. Kleist“,
      „Eine himmlische Familie“, „Moesha“, „Sabrina“) – nur mit Kinder-Genre bzw. Familie + Animation des Anbieters.
      TOGGO ist Kindersender und immer zugelassen."""
    import categories
    import portal_reference
    if source == 'toggo':
        return True
    age = portal_reference.age_of(item)
    if age is not None and age > limit:
        return False
    if item.get('kind') == 'series' or view == 'series':
        labels = []
        for many in (item.get('source_genres'), item.get('genres')):
            if isinstance(many, (list, tuple)):
                labels.extend(str(x) for x in many[:20])
        if isinstance(item.get('genre'), str):
            labels.extend(portal_reference.split_labels(item['genre']))
        return 'Kinder' in categories.refine(categories.of_labels(labels), age)
    return True


def _from_offer(offer, view, limit=None):
    """Kachel aus einem Angebot des gemeinsamen Katalogs; None, wenn es hier nicht abspielbar ist."""
    offer = _dict(offer)
    source, item = offer.get('source'), _dict(offer.get('item'))
    if source not in SOURCES:
        return None
    if source != 'mediatheken' and limit is not None and not _platform_ok(source, item, view, limit):
        return None
    if source == 'mediatheken':
        meta, src = _dict(item.get('metadata')), _dict(item.get('source'))
        title = meta.get('title') or src.get('title')
        if item.get('series_parent') or view == 'series':
            show = str(item.get('show_key') or '')
            if not show or len(show) > 200:
                return None
            return _tile(source, 'series', title, meta.get('year'), meta.get('poster'), series={'show': show})
        if not item.get('available') and not item.get('downloaded'):
            return None
        tile = _tile(source, 'movie', title, meta.get('year'), meta.get('poster'), ref={'offer': str(item.get('id') or '')},
                     duration=src.get('duration'))
        if item.get('downloaded'):
            tile['downloaded'] = True      # 0.6.132: lokale Kopie spielt auch ohne aktives Angebot
            if item.get('file_state') == 'missing':
                tile['file_missing'] = True    # 0.6.152: Datei verschoben/gelöscht – nicht „geladen“
        return tile
    item_id = str(item.get('id') or '')
    if source == 'netzkino':
        if item.get('kind') == 'series' or view == 'series':
            key = str(item.get('series_key') or '')
            if not re.fullmatch(r'series-[a-f0-9]{24}', key):
                return None
            return _tile(source, 'series', item.get('title'), item.get('year'), item.get('poster'), series={'id': key})
        if not re.fullmatch(r'[a-f0-9]{32}', item_id):
            return None
        return _tile(source, 'movie', item.get('title'), item.get('year'), item.get('poster'), ref={'netzkino': item_id},
                     duration=item.get('duration'))
    if not item_id or len(item_id) > 200:
        return None
    if item.get('kind') == 'series' or view == 'series':
        # 0.6.112 (Mac-Prüfung 0.6.109: alle 231 TOGGO- und 18 Rakuten-Reihen öffneten ohne Folge, Kopierschutz):
        # eine Reihe, die der Anbieter als nicht abspielbar führt, erscheint nicht (Kopierschutz wird nicht umgangen)
        # 0.6.182: eine lokale Serie trägt selbst nie „abspielbar“ (nur ihre Folgen); offline = Freigabe nicht erreichbar
        if (item.get('offline_share') if source == 'lokal' else item.get('playable') in (0, False)) or item.get('drm') in (1, True):
            return None
        return _local_picture(_tile(source, 'series', item.get('title'), item.get('year'), item.get('poster'), series={'id': item_id}), item)
    if item.get('playable') in (0, False, None) or item.get('kind') == 'channel':
        return None
    return _local_picture(_tile(source, 'movie', item.get('title'), item.get('year'), item.get('poster'), ref={source: item_id},
                                duration=item.get('duration')), item)


def _local_picture(tile, item):
    """0.6.185: Cover-Datei eines lokalen Titels (kids.js lädt sie über /api/kids-image?lokal=…, auch ohne Netz)."""
    local = str(item.get('local_poster') or '')
    if tile['source'] == 'lokal' and not tile.get('poster') and re.fullmatch(r'/api/kids-image\?lokal=[fse][0-9a-f]{20}', local):
        tile['lokal_picture'] = local.rsplit('=', 1)[1]      # 0.6.188: auch das Cover einer anderen Fassung
    return tile


def build(root, db, modules=None, merge=True, page=None):
    """{'movies': [...], 'series': [...], 'pending': bool} aus unified_index (Kategorie „Kinder“)."""
    if page is None:
        import unified_index
        page = unified_index.page
    out, pending = {}, False
    limit = _current_limit(db)
    timings = {}
    for view in ('movies', 'series'):
        started = time.monotonic()
        tiles, pend = _collect(root, db, page, view, merge, modules, limit)
        try:
            present = {t['id'] for t in tiles} | {'title:' + _title_key(t.get('title')) for t in tiles}
            tiles += _allowed_local(root, db, view, present, modules, limit)
        except Exception as exc:          # das lokale Archiv kostet nie die Liste
            _skipped({'source': 'lokal'}, exc)
        timings['collect_' + view] = round(time.monotonic() - started, 2)
        pending = pending or pend
        out[view] = tiles[:MAX_TITLES]
    return _finish(db, root, out, pending, timings)


def _local_module(modules):
    return (modules or {}).get('lokal') if isinstance(modules, dict) else None


def _local_choices(db):
    if db is None:
        return {}
    import kids_rules
    with db() as c:
        kids_rules.ensure(c)
        return {r[0][5:]: r[1] for r in c.execute("SELECT key,choice FROM kids_choices WHERE key LIKE 'tile:lokal:%'")}


def local_auto(item, limit):
    """0.6.184 (Björn 29.11.2026, FSK lokaler Filme): ein lokaler Familien-/Animationstitel mit bekannter Freigabe bis zur
    Altersgrenze kommt von selbst in die Kinderecke (ohne Freigabe bleibt es bei der Warteliste)."""
    import categories
    age = item.get('fsk')
    if not isinstance(age, int) or isinstance(age, bool) or limit is None or age > limit or age > categories.FAMILY_MAX_AGE:
        return False
    cats = [str(x) for x in item.get('categories') or ()]
    labels = ' '.join(cats + [str(item.get('genre') or '')] + [str(x) for x in item.get('source_genres') or ()])
    if 'Kinder' in cats or not LOCAL_HINT.search(labels):
        return False
    return not any(bad in cats for bad in categories.NOT_FOR_KIDS) and not word_blocked(item.get('title'))


def _allowed_local(root, db, view, present, modules, limit=None):
    """Lokale Titel, die die Eltern einzeln freigegeben haben (ohne eigene Kategorie „Kinder“), und seit 0.6.184
    Familie/Animation mit bekannter FSK bis zur Grenze (local_auto)."""
    mod = _local_module(modules)
    if mod is None:
        return []
    choices = _local_choices(db)
    allowed = {k for k, v in choices.items() if v == 'allow'}
    blocked = {k for k, v in choices.items() if v == 'block'}
    if not allowed and limit is None:
        return []
    out = []
    for item in mod.listing(root, view, limit='all').get('items') or []:
        tile = _from_offer({'source': 'lokal', 'item': item}, view)
        if tile and tile['id'] not in present and tile['id'] not in blocked and (
                tile['id'] in allowed or local_auto(item, limit) or _local_kids_missed(item, tile, present, view, limit)):
            try:
                tile['group'] = group_of({'offers': [{'source': 'lokal', 'item': item}]})
            except Exception:
                tile['group'] = 'mehr'
            tile['local'] = True
            tile['freigabe'] = tile['id'] in allowed
            if not tile['freigabe']:
                tile['fsk'] = item.get('fsk')
            out.append(tile)
    return out


def _local_kids_missed(item, tile, present, view, limit):
    """0.6.188 (Mac-Prüfung 0.6.187: „Die Schule der magischen Tiere“ 1+2 mit Kategorie „Kinder“ fehlten, kids_local_missing):
    ein lokaler Titel der Kategorie „Kinder“, den der gemeinsame Index nicht unter „Kinder“ führt (z. B. mit einem
    gleichnamigen Katalogwerk anderer Genres zusammengeführt), kommt hier hinein – mit denselben Grenzen wie dort."""
    import categories
    cats = [str(x) for x in item.get('categories') or ()]
    if 'Kinder' not in cats or limit is None or ('title:' + _title_key(tile.get('title'))) in present:
        return False
    if any(bad in cats for bad in categories.NOT_FOR_KIDS) or word_blocked(item.get('title')):
        return False
    age = item.get('fsk')
    if isinstance(age, int) and not isinstance(age, bool) and age > limit:
        return False
    return _platform_ok('lokal', item, view, limit)


def add_local(root, db, modules, item_id=None):
    """0.6.188 (Mac-Prüfung 0.6.187: Freigabe aus der Warteliste erst nach 39,7 s sichtbar): eine freigegebene lokale
    Kachel kommt sofort in die bisherige Liste; der Neuaufbau im Hintergrund ordnet sie danach ein. 0.6.191 (Mac-Prüfung
    0.6.190: nach Altersgrenze 6 → 12 Narnia erst nach ~19 s): ohne ``item_id`` alle nun erlaubten lokalen Kacheln."""
    key = str(root)
    target = 'lokal:%s' % item_id if item_id else None
    try:
        limit = _current_limit(db)
        found = {view: [t for t in _allowed_local(root, db, view, set(), modules, limit) if target is None or t['id'] == target]
                 for view in ('movies', 'series')}
    except Exception:
        return False
    with _LOCK:
        last = _LAST.get(key)
        if not last or not any(found.values()):
            return False
        value = dict(last)
        for view, tiles in found.items():
            have = {t.get('id') for t in value.get(view) or ()}
            value[view] = list(value.get(view) or ()) + [t for t in tiles if t['id'] not in have]
        _LAST[key] = value
        hit = _CACHE.get(key)
        _CACHE[key] = (hit[0] if hit else float('-inf'), value)
    return True


def _shown(root):
    """Kennungen und Titel der fertigen Kinderliste (zuletzt gebaut) oder None, solange keine fertig ist."""
    with _LOCK:
        value = _LAST.get(str(root))
    if not value:
        return None
    ids, titles = set(), set()
    for view in ('movies', 'series'):
        for t in value.get(view) or ():
            ids.add(str(t.get('id') or ''))
            if t.get('lokal_picture'):
                ids.add('lokal:%s' % t['lokal_picture'])
            titles.add(str(t.get('title') or '').casefold())
    return ids, titles


def local_visible(root, item_id):
    """0.6.187 (Mac-Prüfung 0.6.186): bei gesperrter Kinderecke (Eltern-PIN) liefert /api/kids-image nur Cover von
    lokalen Titeln, die die Kinderecke gerade zeigt."""
    shown = _shown(root)
    return bool(shown) and ('lokal:%s' % item_id) in shown[0]


def local_waiting(root, c, modules=None):
    """Lokale Familien-/Animationstitel ohne Kategorie „Kinder“, über die noch niemand entschieden hat (Elternansicht)."""
    import categories
    import kids_rules
    mod = _local_module(modules)
    if mod is None:
        return []
    kids_rules.ensure(c)
    chosen = {r[0][5:] for r in c.execute("SELECT key FROM kids_choices WHERE key LIKE 'tile:lokal:%'")}
    limit = kids_rules.max_age(c)
    shown = _shown(root)
    out = []
    for view, label in (('movies', 'Film'), ('series', 'Serie')):
        for item in mod.listing(root, view, limit='all').get('items') or []:
            cats = [str(x) for x in item.get('categories') or ()]
            labels = ' '.join(cats + [str(item.get('genre') or '')] + [str(x) for x in item.get('source_genres') or ()])
            tid = 'lokal:%s' % item.get('id')
            if item.get('offline_share') or local_auto(item, limit):
                continue          # 0.6.183 (Mac-Prüfung 0.6.182, e): Freigabe nicht erreichbar – Freigeben hätte keine Wirkung
            # 0.6.187 (Mac-Prüfung 0.6.186: „Nur PG Familienfilm“ mit Kategorie „Kinder“ stand weder in der Kinderecke
            # noch hier): ein Titel der Kategorie „Kinder“, den die fertige Kinderliste nicht zeigt, steht hier
            missing = ('Kinder' in cats and shown is not None and tid not in shown[0]
                       and str(item.get('title') or '').casefold() not in shown[1])
            if tid in chosen or ('Kinder' in cats and not missing) or not (missing or LOCAL_HINT.search(labels)):
                continue
            if any(bad in cats for bad in categories.NOT_FOR_KIDS) or word_blocked(item.get('title')):
                continue
            genres = ', '.join(x for x in cats if x not in ('Film', 'Serie'))[:80]
            if missing:
                out.append({'kind': 'tile', 'id': tid, 'title': item.get('title') or 'Ohne Titel', 'year': item.get('year'),
                            'type': label, 'source': 'lokal', 'works': item.get('episode_count') or len(item.get('versions') or ()) or 1,
                            'reason': 'Lokale Medien · Kategorie „Kinder“, aber nicht in der Kinderecke – bitte selbst entscheiden',
                            'age': item.get('fsk')})
                continue
            out.append({'kind': 'tile', 'id': tid, 'title': item.get('title') or 'Ohne Titel', 'year': item.get('year'),
                        'type': label, 'source': 'lokal', 'works': item.get('episode_count') or len(item.get('versions') or ()) or 1,
                        'reason': 'Lokale Medien · %s – ohne Kategorie „Kinder“, bitte selbst entscheiden' % (genres or 'Familie/Animation'),
                        'age': item.get('fsk')})
    out.sort(key=lambda e: str(e['title']).casefold())
    lost = [e['title'] for e in out if 'Kategorie „Kinder“, aber' in e['reason']]
    if lost:
        try:                      # 0.6.187: Ursache am Mac eingrenzen (welche Kindertitel die Liste nicht aufnahm)
            import diagnostics
            diagnostics.event('kids_local_missing', count=len(lost), titles=lost[:10])
        except Exception:
            pass
    return out


def _collect(root, db, page, view, merge, modules, limit, attempts=3):
    """Kacheln einer Art aus dem gemeinsamen Index, Seite für Seite.

    0.6.116 (Prüfvermerk 0.6.115: nach dem Start fehlten 2,5 min lang neun Kinderserien K…S, dazu „Dein Song 2023/
    2024/2025“ als eigene Kacheln): der Index wurde zwischen zwei Seiten neu aufgebaut (Namensheilung der Erkennung),
    die Seitenzählung verrutschte und ein Block wurde übersprungen. Ändert sich der Index-Stand beim Blättern, wird die
    Art neu gelesen; gelingt kein ruhiger Durchlauf, gilt die Liste als vorläufig (kurz zwischengespeichert)."""
    for attempt in range(attempts):
        tiles, pending, moved = _collect_once(root, db, page, view, merge, modules, limit)
        if not moved:
            return tiles, pending
    return tiles, True


def _collect_once(root, db, page, view, merge, modules, limit):
    pending, index = False, None
    tiles, seen, offset = [], set(), 0
    while len(tiles) < MAX_TITLES:
        data = page(root, db, kind=view, genre=CATEGORY, sort='title', offset=offset, merge_duplicates=merge, modules=modules)
        if index is None:
            index = data.get('index')
        elif data.get('index') != index:
            return tiles, pending, True
        items = data.get('items') or []
        pending = pending or bool(data.get('pending'))
        for entry in items:
            # die erste abspielbare Quelle eines zusammengeführten Titels (Reihenfolge des Katalogs)
            try:
                tile = next((t for t in (_from_offer(o, view, limit) for o in _dict(entry).get('offers') or []) if t), None)
            except Exception as exc:   # 0.6.103: ein Titel mit unerwarteter Form wird übersprungen, nie die ganze Liste
                _skipped(entry, exc)
                tile = None
            if tile and tile['id'] not in seen:
                seen.add(tile['id'])
                if _dict(entry).get('local') or tile['source'] == 'lokal':
                    tile['local'] = True            # 0.6.148: geladen (unified_index/local_titles)
                if not tile.get('poster'):          # 0.6.121: Bild eines anderen Angebots desselben Titels
                    tile['poster'] = _entry_poster(entry)
                try:
                    tile['group'] = group_of(entry)
                except Exception as exc:   # 0.6.103: eine unerwartete Angebotsform kostet nie die ganze Liste
                    _skipped(entry, exc)
                    tile['group'] = 'mehr'
                tiles.append(tile)
        offset += len(items)
        if not items or offset >= int(data.get('total') or 0):
            break
    return tiles, pending, False


def _offer_poster(offer):
    offer = _dict(offer)
    item = _dict(offer.get('item'))
    if offer.get('source') == 'mediatheken':
        return _https(_dict(item.get('metadata')).get('poster'))
    return _https(item.get('poster'))


def _entry_poster(entry):
    """Erstes brauchbares Bild unter allen Angeboten eines zusammengeführten Titels (wie die Werkliste)."""
    return next((p for p in (_offer_poster(o) for o in _dict(entry).get('offers') or []) if p), '')


def _title_key(title):
    return re.sub(r'[^0-9a-zäöüß]+', '', str(title or '').casefold())


def _fill_pictures(db, out):
    """0.6.121 (Björn 23.11.2026: „einige Serien oder Filme haben nur den Buchstaben als Bild“): Kacheln ohne Bild
    bekommen, wo vorhanden, ein Bild aus dem eigenen Bestand – Mediatheken-Reihe: das Bild einer anderen Folge bzw. des
    erkannten Werks derselben Reihe; sonst das Bild einer gleichnamigen Kachel derselben Art (z. B. dieselbe Reihe
    unter zweitem Schlüssel oder bei einem anderen Anbieter). IMDb liefert keine Bilder; ohne Bild bei TMDB/TVDB/
    Fanart.tv/Wikidata/Anbieter bleibt der Anfangsbuchstabe."""
    shows = [t for t in out.get('series') or [] if not t.get('poster') and t.get('source') == 'mediatheken'
             and (t.get('series') or {}).get('show')]
    if shows and db is not None:
        try:
            with db() as c:
                for t in shows:
                    row = c.execute("SELECT json_extract(meta,'$.poster') FROM works WHERE show_key=? AND "
                                    "json_extract(meta,'$.poster') LIKE 'https://%' AND json_extract(meta,'$.poster') NOT LIKE '%/images/missing/%' "
                                    "ORDER BY (kind='series') DESC, rowid LIMIT 1",
                                    (t['series']['show'],)).fetchone()
                    if row:
                        t['poster'] = _https(row[0])
        except Exception:
            pass
        stored = _stored_pictures(db)      # 0.6.146: Bild der Sendung von der ARD-/ZDF-Mediathek
        for t in shows:
            if not t.get('poster'):
                t['poster'] = _https((stored.get(t['series']['show']) or {}).get('url'))
    # 0.6.146: gleichnamige Kachel auch über Filme und Serien hinweg (zuerst dieselbe Art)
    known = {view: {} for view in ('movies', 'series')}
    for view in known:
        for t in out.get(view) or []:
            if t.get('poster'):
                known[view].setdefault(_title_key(t.get('title')), t['poster'])
    for view, other in (('movies', 'series'), ('series', 'movies')):
        for t in out.get(view) or []:
            if not t.get('poster'):
                key = _title_key(t.get('title'))
                t['poster'] = known[view].get(key) or known[other].get(key, '')


# 0.6.146 (Björn 26.11.2026, Bild „Tiere & Natur“/„Wissen“: „Checker Reportagen“, „Carolin testet“, „Die wilde Natur“ …
# weiter nur mit Anfangsbuchstaben): Mediatheken-Reihen, die nirgends im Bestand ein Bild haben (kein Werk der Reihe
# mit Bild, TMDB/TVDB ohne Eintrag), bekommen das Bild der Sendung bzw. einer Folge von der ARD- oder ZDF-Mediathek
# (broadcaster.lookup_limited: dieselbe gedrosselte, pausierbare Abfrage wie die Erkennung). KiKA, arte und 3sat
# bleiben ohne Abfrage (keine freigegebene Schnittstelle). Ergebnis und Fehlschlag merkt sich catalog_state.
PICTURES_KEY = 'kids_pictures'
PICTURE_RETRY = 7 * 86400     # eine Reihe ohne Bild wird nach einer Woche wieder gefragt
PICTURE_BATCH = 20            # Abfragen je Durchgang (das Stundenlimit teilt sie sich mit der Erkennung)
PICTURE_OFFERS = 6            # Angebote je Reihe, die höchstens versucht werden
LAST_FETCH = {'stopped': False}


def _stored_pictures(db):
    if db is None:
        return {}
    try:
        import catalog
        with db() as c:
            value = catalog.get_state(c, PICTURES_KEY, {}) or {}
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _missing_shows(shelf):
    """Mediatheken-Reihen der zuletzt gebauten Liste ohne Bild: [(show_key, Titel)]."""
    seen, out = set(), []
    for t in (shelf or {}).get('series') or []:
        show = str((t.get('series') or {}).get('show') or '')
        if t.get('source') == 'mediatheken' and show and not t.get('poster') and show not in seen:
            seen.add(show);out.append((show, str(t.get('title') or '')))
    return out


_PHRASE = lambda t: re.sub(r'\s+', ' ', re.sub(r'[^0-9a-zäöüß]+', ' ', str(t or '').casefold())).strip()


YOUTUBE_INDEX_ROWS = 20000   # 0.6.156: neueste Videos je Tabelle, einmal je Lauf gelesen


_SEGMENTS = re.compile(r'\s*(?:\||\s[-–—]\s|:|\(|\)|\[|\]|#|/)\s*')
_ARTICLES = {'der', 'die', 'das', 'den', 'dem', 'ein', 'eine', 'und', 'mit', 'the', 'a'}
_GENERIC = {'serie', 'serien', 'folge', 'folgen', 'film', 'filme', 'show', 'sendung', 'kinder', 'spass', 'spaß', 'lernen',
            'wissen', 'video', 'videos', 'clip', 'clips', 'shorts', 'staffel', 'trailer', 'spezial'}


def _segments(title):
    """Teile eines Videotitels zwischen „|“, „ – “, „:“, Klammern, „#“ als Wortfolgen."""
    return [p for p in (_PHRASE(x) for x in _SEGMENTS.split(str(title or ''))) if p]


def youtube_index(root, rows=YOUTUBE_INDEX_ROWS):
    """0.6.156 (Mac-Prüfung 0.6.155, Air: Bildabruf lief über 8 h nicht durch): Titel und Vorschaubilder des eigenen
    YouTube-Bestands EINMAL je Lauf lesen statt je Reihe eine Verbindung und zwei LIKE-Suchen.
    0.6.157: [(Titelteile, Bild, streng)] – streng für den YouTube-Katalog (ganze Filme, „Die drei Musketiere der Neuzeit“),
    dort muss ein Titelteil genau der Reihenname sein; bei Abo-Videos genügt ein Titelteil, der mit ihm beginnt."""
    try:
        import youtube
        ydb = youtube._connect(root)
    except Exception:
        return []
    out = []
    try:
        if ydb.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='youtube_abo_videos'").fetchone():
            out += [(t, p, False) for t, p in ydb.execute(
                "SELECT title, poster FROM youtube_abo_videos WHERE poster LIKE 'https://i.ytimg.com/%' ORDER BY found DESC LIMIT ?", (rows,))]
        out += [(t, p, True) for t, p in ydb.execute(
            "SELECT title, poster FROM youtube_items WHERE poster LIKE 'https://i.ytimg.com/%' ORDER BY seen DESC LIMIT ?", (rows,))]
    except Exception:
        pass
    finally:
        ydb.close()
    return [(_segments(t), _https(p), strict) for t, p, strict in out if _https(p).startswith('https://i.ytimg.com/')]


def _specific(phrase):
    """0.6.157 (Mac-Prüfung 0.6.156: „Die Serie“ ← TOGGO-Short, „Lernen mit Spaß“): ohne ein eigenes Wort (≥ 4 Buchstaben,
    kein Allerweltswort) ist ein Reihenname zu allgemein für die Bildsuche."""
    return any(len(w) >= 4 and w not in _GENERIC for w in phrase.split(' ') if w not in _ARTICLES)


def youtube_picture(root, title, index=None):
    """0.6.152 (Mac-Prüfung 0.6.147: KiKA-Reihen wie „Checker Tobi“, „Anna, Paula, Pia …“ bleiben ohne Bild, KiKA wird
    nicht abgefragt): Vorschaubild eines YouTube-Videos aus dem eigenen Bestand (Kinder-Abos, YouTube-Katalog).
    Kein Netz; Bilder nur von i.ytimg.com. '' ohne Treffer. 0.6.156: ``index`` aus youtube_index (einmal je Lauf).
    0.6.157: Treffer nur über einen ganzen Titelteil (siehe youtube_index), nicht irgendwo im Titel."""
    phrase = _PHRASE(title)
    if len(phrase) < 6 or ' ' not in phrase and len(phrase) < 10 or not _specific(phrase):
        return ''       # zu kurz/zu allgemein („Anna“, „Wissen“, „Die Serie“)
    for parts, url, strict in (youtube_index(root) if index is None else index):
        for part in parts:
            # 0.6.158 (Mac-Prüfung 0.6.157: „Die wilde Natur“ ← „… | Pia und die wilde Natur | BR“ ging verloren): bei
            # Abo-Videos darf der Titelteil mit dem Reihennamen beginnen oder enden
            if part == phrase or (not strict and (part.startswith(phrase + ' ') or part.endswith(' ' + phrase))):
                return url
    return ''


PICTURE_SECONDS = 120   # 0.6.156: ein Lauf endet spätestens nach 2 min (Rest beim nächsten Lauf)


def fetch_missing_pictures(root, db, now=None, limit=PICTURE_BATCH, lookup=None, youtube=None):
    """Bilder für Reihen ohne Bild holen (Hintergrund, stündlich). Gibt (gefunden, gefragt, ohne Sender-Seite) zurück;
    ``LAST_FETCH['stopped']``: Sender-Abfrage pausiert/Stundenlimit, dann früher erneut versuchen."""
    import catalog
    import broadcaster
    now = time.time() if now is None else now
    lookup = lookup or (lambda row: broadcaster.lookup_limited(row, purpose='pictures'))
    if youtube is None:
        cache = []

        def youtube(title):
            if not cache:
                cache.append(youtube_index(root))
            return youtube_picture(root, title, cache[0])
    began = time.monotonic()
    LAST_FETCH['stopped'] = False
    via_youtube = 0
    with _LOCK:
        shelf = _LAST.get(str(root))
    stored = _stored_pictures(db)
    found = asked = no_page = 0
    names = []
    for show, title in _missing_shows(shelf):
        entry = stored.get(show) or {}
        # 0.6.152: Fehlschläge älterer Versionen (ohne YouTube-Rückfall, ohne 'v') gleich erneut versuchen
        if entry.get('url') or (entry.get('v') == 2 and now - float(entry.get('at') or 0) < PICTURE_RETRY):
            continue
        if asked >= limit or time.monotonic() - began > PICTURE_SECONDS:
            break
        try:
            with db() as c:
                rows = [json.loads(r[0]) for r in c.execute(
                    "SELECT o.payload FROM offers o JOIN works w ON w.id=o.work_id WHERE w.show_key=? AND o.active=1 "
                    "ORDER BY o.seen DESC LIMIT 40", (show,))]
        except Exception:
            continue
        rows = [r for r in rows if isinstance(r, dict) and broadcaster.reference(r)][:PICTURE_OFFERS]
        url, stopped = '', False
        if not rows:
            no_page += 1
        if LAST_FETCH['stopped'] and rows:
            # 0.6.155 (Mac-Prüfung 0.6.152, Air: „asked 1, stopped true“ ohne Ergebnis): Sender heute nicht mehr fragen,
            # aber das Vorschaubild aus dem eigenen YouTube-Bestand trotzdem nehmen; ohne Bild nichts merken
            url = youtube(title)
            if url:
                via_youtube += 1;stored[show] = {'url': url, 'at': now, 'v': 2};found += 1
            continue
        for row in rows:
            asked += 1
            try:
                info = lookup(row) or {}
            except broadcaster.Unavailable:
                stopped = True;break          # pausiert oder Stundenlimit: später weiter, nichts merken
            except Exception:
                continue
            url = _https(info.get('series_image')) or _https(info.get('image'))
            if url:
                break
        if stopped:
            LAST_FETCH['stopped'] = True
            url = youtube(title)
            if url:
                via_youtube += 1;stored[show] = {'url': url, 'at': now, 'v': 2};found += 1
            continue
        if not url:          # ohne Senderseite oder ohne Sendungsbild: Vorschaubild aus dem eigenen YouTube-Bestand
            url = youtube(title)
            via_youtube += bool(url)
        if not rows and not url:
            names.append(title[:60])
        stored[show] = {'url': url, 'at': now, 'v': 2}
        found += bool(url)
    if found or no_page or asked:
        try:
            with db() as c:
                catalog.set_state(c, PICTURES_KEY, stored)
        except Exception:
            pass
    try:   # 0.6.156: das Ereignis kommt bei jedem Lauf (auch ohne fehlende Bilder), mit Dauer
        import diagnostics
        diagnostics.event('kids_pictures_fetched', found=found, asked=asked, without_sender_page=no_page,
                          from_youtube=via_youtube, stopped=LAST_FETCH['stopped'], seconds=round(time.monotonic() - began, 2),
                          examples_without_page=names[:10], known=sum(1 for v in stored.values() if v.get('url')))
    except Exception:
        pass
    return found, asked, no_page


def _finish(db, root, out, pending, timings=None):
    # 0.6.165 (Air-Diagnose 27.11. abends, K1: Aufbau 12–15 s statt 5,7 s): Dauer je Schritt für kids_shelf_refreshed
    timings = {} if timings is None else timings
    clock = [time.monotonic()]

    def lap(name):
        now = time.monotonic()
        timings[name] = round(timings.get(name, 0) + now - clock[0], 2)
        clock[0] = now
    out['series'] = _kids_shows(db, out['series'], timings, root=root)
    lap('kids_shows')
    _fill_pictures(db, out)
    lap('pictures')
    out['series'] = _drop_empty_platform_series(root, db, out['series'])
    out['movies'], out['series'] = _word_safe(db, out['movies']), _word_safe(db, out['series'])
    lap('word_safe')
    out['movies'] = _prefer_kids_offers(db, out['movies'])
    out['movies'] = _playable_films(db, out['movies'])
    out['movies'] = _drop_unplayable_platform_films(db, out['movies'])
    lap('films')
    out['movies'] = _parent_blocks(db, out['movies'])
    out['movies'], numbered = numbered_series(out['movies'])       # 0.6.148: „NN. Reihenname …“ als eine Serie
    out['series'] = _parent_blocks(db, out['series'] + numbered)
    out['series'] = merge_twin_series(out['series'])                # 0.6.162: gleichnamige Reihen als eine Kachel
    lap('blocks_numbered_twins')
    _mark_local(db, out)
    lap('mark_local')
    _fold_small_groups(out)
    out['timings'] = timings
    out['groups'] = [{'id': g, 'name': name, 'icon': icon} for g, name, icon, _ in GROUPS
                     if any(t.get('group') == g for v in ('movies', 'series') for t in out[v])]
    out['pending'] = pending
    # 0.6.115 (Mac-Prüfung 0.6.114: zwei Skriptläufe direkt nacheinander 548/629 → 553/614): Stempel der Liste, damit
    # eine Prüfung erkennt, ob sich die Liste während des Laufs neu aufgebaut hat (Erkennung/Altersfreigaben im Hintergrund)
    import hashlib
    ids = sorted(t['id'] for v in ('movies', 'series') for t in out[v])
    out['stamp'] = hashlib.sha1('\n'.join(ids).encode('utf-8')).hexdigest()[:12]
    out['built'] = round(time.time())
    return out


EMPTY_TTL = 7 * 86400   # 0.6.114: so lange bleibt eine leer geöffnete Plattform-Serie ausgeblendet, dann neuer Versuch


def _drop_empty_platform_series(root, db, tiles):
    """0.6.114 (Mac-Prüfung 0.6.113, K3: „The Beverly Hillbillies“ (JustWatch) öffnete ohne Folge): Plattform-Serien
    heraus, die beim letzten Öffnen keine abspielbare Folge hatten (kids_empty_series) bzw. deren JustWatch-Folgen schon
    geladen und alle nicht abspielbar sind. Ohne Netz."""
    plat = [t for t in tiles if t.get('source') != 'mediatheken' and (t.get('series') or {}).get('id')]
    if not plat:
        return tiles
    drop = set()
    if db is not None:
        try:
            import kids_rules
            with db() as c:
                kids_rules.ensure(c)
                since = time.time() - EMPTY_TTL
                empty = {(r[0], r[1]) for r in c.execute('SELECT source, id FROM kids_empty_series WHERE checked>?', (since,))}
            drop |= {t['id'] for t in plat if (t['source'], str(t['series']['id'])) in empty}
        except Exception:
            pass
    jw = [t for t in plat if t['source'] == 'justwatch']
    if jw and root:
        try:
            import justwatch
            gone = justwatch.series_without_playable(root, [t['series']['id'] for t in jw])
            drop |= {t['id'] for t in jw if str(t['series']['id']) in gone}
        except Exception:
            pass
    return [t for t in tiles if t['id'] not in drop] if drop else tiles


UNPLAYABLE = re.compile(r'(?i)\bdrm\b|drm-|kopierschutz|widevine|nicht mehr verfügbar')


def note_unplayable(c, ref, error):
    """0.6.135 (Mac-Prüfung 0.6.134: 12 Netzkino-/Plex-Filme mit Kopierschutz und einer „nicht mehr verfügbar“ standen
    als Kachel, der Kopierschutz zeigt sich erst beim Abspielen): ein Plattform-Film, dessen Abspielen am Kopierschutz
    oder an fehlender Verfügbarkeit scheitert, wird EMPTY_TTL lang aus der Liste genommen (wie leere Plattform-Serien).
    Netzfehler zählen nicht. Kopierschutz wird nicht umgangen. Returns True, wenn vermerkt."""
    if not isinstance(ref, dict) or len(ref) != 1:
        return False
    (name, value), = ref.items()
    if name in ('offer', 'job') or name not in SOURCES:
        return False
    import hls_guard
    if not (isinstance(error, hls_guard.DrmProtected) or UNPLAYABLE.search(str(error))):
        return False
    import kids_rules
    kids_rules.ensure(c)
    c.execute('INSERT OR REPLACE INTO kids_unplayable VALUES(?,?,?,?)', (name, str(value), time.time(), str(error)[:200]))
    invalidate()
    try:
        import diagnostics
        diagnostics.event('kids_tile_hidden', source=name, id=str(value)[:80], reason=str(error)[:160])
    except Exception:
        pass
    return True


def _drop_unplayable_platform_films(db, tiles):
    """0.6.135: Plattform-Filme ohne Wiedergabe (note_unplayable) für EMPTY_TTL aus der Liste."""
    plat = [t for t in tiles if t.get('source') not in ('mediatheken', None) and isinstance(t.get('ref'), dict)]
    if not plat or db is None:
        return tiles
    try:
        import kids_rules
        with db() as c:
            kids_rules.ensure(c)
            gone = {(r[0], r[1]) for r in c.execute('SELECT source, id FROM kids_unplayable WHERE checked>?',
                                                     (time.time() - EMPTY_TTL,))}
    except Exception:
        return tiles
    if not gone:
        return tiles
    drop = {t['id'] for t in plat for (n, v) in t['ref'].items() if (n, str(v)) in gone}
    return [t for t in tiles if t['id'] not in drop]


def _note_empty_series(c, source, series_id, empty):
    """Leer geöffnete Plattform-Serie merken (nächste Liste ohne sie) bzw. wieder freigeben."""
    import kids_rules
    kids_rules.ensure(c)
    known = c.execute('SELECT 1 FROM kids_empty_series WHERE source=? AND id=?', (source, str(series_id))).fetchone()
    if empty:
        c.execute('INSERT OR REPLACE INTO kids_empty_series VALUES(?,?,?)', (source, str(series_id), time.time()))
        if not known:
            invalidate()
    elif known:
        c.execute('DELETE FROM kids_empty_series WHERE source=? AND id=?', (source, str(series_id)))
        invalidate()


def _current_limit(db):
    """Altersgrenze aus dem Elternbereich (Standard 12)."""
    import categories
    import kids_rules
    if db is None:
        return categories.KIDS_MAX_AGE
    try:
        with db() as c:
            return kids_rules.max_age(c)
    except Exception:
        return categories.KIDS_MAX_AGE


# 0.6.93 (Björn, 22.11.2026: „für Filme und Serien noch eine Gruppierung, die es meiner Tochter leichter macht, etwas
# zu finden, also nicht zu granular, aber auch nicht alles in einem Ordner“): wenige feste Gruppen mit Bild-Symbol,
# abgeleitet aus den Kategorien (categories.py) und Texten des Katalogs (Titel, Reihe, Rohgenres), ohne KI.
# Jeder Titel steht in genau einer Gruppe (die erste passende); Gruppen mit weniger als MIN_GROUP Titeln gehen in
# „Noch mehr“, damit es nicht zu fein wird.
GROUPS = (
    ('maerchen', 'Märchen', '🏰', re.compile(r'(?i)m(?:ä|a|ae)rchen|fairy ?tale|sechs auf einen streich|grimm|andersen|prinzessin|princess')),
    ('trick', 'Zeichentrick', '🎨', re.compile(r'(?i)\banim|zeichentrick|trickfilm|cartoon|\banime\b')),
    ('tiere', 'Tiere & Natur', '🐾', re.compile(r'(?i)\btiere?\b|animal|natur|wildlife|\bzoo\b|bauernhof|\bpferd|\bhund|\bkatze')),
    ('wissen', 'Wissen', '🔬', re.compile(r'(?i)wissen|doku|documentar|science(?! ?fiction)|\bchecker|sendung mit der maus|löwenzahn|planet schule|experiment|erklär')),
    ('abenteuer', 'Abenteuer', '🗺️', re.compile(r'(?i)abenteuer|adventure|fantasy|action|science.?fiction|piraten|ritter|drache|weltraum')),
    ('lustig', 'Lustiges', '😂', re.compile(r'(?i)kom(?:ö|o|oe)die|comedy|lustig|witzig|sitcom|slapstick')),
    ('mehr', 'Noch mehr', '⭐', None),
)
GROUP_CATEGORIES = {'trick': {'Animation'}, 'tiere': {'Natur & Tiere'}, 'wissen': {'Wissen & Technik', 'Dokumentation'},
                    'abenteuer': {'Abenteuer', 'Fantasy', 'Action', 'Science-Fiction'}, 'lustig': {'Komödie'}}
MIN_GROUP = 3


def _dict(value):
    return value if isinstance(value, dict) else {}


_SKIP_LOGGED = set()


def _skipped(entry, exc):
    """Einen übersprungenen Titel protokollieren (je Fehlerart einmal je Programmlauf)."""
    kind = '%s: %s' % (type(exc).__name__, str(exc)[:120])
    if kind in _SKIP_LOGGED:
        return
    _SKIP_LOGGED.add(kind)
    try:
        import diagnostics
        diagnostics.event('kids_title_skipped', error=kind, title=str(_dict(entry).get('title') or '')[:80])
    except Exception:
        pass


def _signals(entry):
    """(Kategorien, Text) aller Angebote eines zusammengeführten Titels.

    0.6.103 (Björn 22.11.2026 mit 0.6.99: Kinderecke leer, Live-Sender „'str' object has no attribute 'get'“): bei
    Plattform-Angeboten ist ``item['source']`` ein Text (Anbietername), kein Angebot wie bei den Mediatheken. Jedes Feld
    wird deshalb nur gelesen, wenn es die erwartete Form hat."""
    cats, text = set(), [str(entry.get('title') or '')]
    for offer in entry.get('offers') or []:
        item = _dict(_dict(offer).get('item'))
        for c in item.get('categories') or []:
            if isinstance(c, str):
                cats.add(c)
        meta, src = _dict(item.get('metadata')), _dict(item.get('source'))
        for value in (item.get('title'), item.get('genre'), meta.get('title'), src.get('topic'), src.get('title')):
            if isinstance(value, str):
                text.append(value)
        for many in (item.get('source_genres'), meta.get('genres'), item.get('genres')):
            if isinstance(many, (list, tuple)):
                text.extend(str(x) for x in many[:20])
    return cats, ' | '.join(text)[:2000]


DOCU = re.compile(r'(?i)\bdoku|documentar')


def group_of(entry):
    """Gruppe eines Katalogtitels: Märchen vor Zeichentrick (Märchen gibt es auch gezeichnet), sonst Kategorie oder Text."""
    cats, text = _signals(entry)
    for gid, _name, _icon, rx in GROUPS:
        if rx is None:
            return gid
        if gid == 'trick' and ('Dokumentation' in cats or DOCU.search(text)):
            continue      # 0.6.121: „Asterix und Co. – Die Comicwelten des Albert Uderzo“ ist eine Doku, kein Trickfilm
        if (GROUP_CATEGORIES.get(gid, set()) & cats) or rx.search(text):
            return gid
    return 'mehr'


def _mark_local(db, out):
    """0.6.148 (Björn 26.11.2026: „bitte auch geladene Videos bei der Anzeige bevorzugen, also geladene Filme und
    Serien“; M1 Air mobil im Auto, oft ohne Netz): Kacheln mit lokaler Kopie tragen ``local`` (aus dem gemeinsamen
    Index, local_titles). Die Kinderecke stellt sie in jeder Reihe nach vorn, markiert sie und bevorzugt sie in
    „Mehr davon“. Nummern-Serie: geladen, sobald einer ihrer Filme geladen ist."""
    for t in out.get('movies') or []:
        if _has_file(t):
            t['local'] = True
    for t in out.get('series') or []:
        if any(f.get('local') or _has_file(f) for f in t.get('films') or ()):
            t['local'] = True


def _has_file(t):
    """0.6.152 (Mac-Prüfung 0.6.149: Downloads galten auch ohne Datei als geladen): nur mit vorhandener Datei."""
    return bool(t.get('downloaded')) and not t.get('file_missing')


def _fold_small_groups(out):
    counts = {}
    for view in ('movies', 'series'):
        for t in out.get(view) or []:
            counts[t.get('group')] = counts.get(t.get('group'), 0) + 1
    for view in ('movies', 'series'):
        for t in out.get(view) or []:
            if counts.get(t.get('group'), 0) < MIN_GROUP:
                t['group'] = 'mehr'


# 0.6.148 (Björn 26.11.2026, Bild „Abenteuer“: „die verwegene sollten als serie zusammengefasst werden“): Anbieter
# führen Folgen einer Reihe oft als einzelne Filme mit vorangestellter Nummer („10. Die verwegenen Vier auf heißer
# Spur“, „2. Die verwegenen Vier reißen aus“). Mindestens NUMBERED_MIN solche Filme desselben Anbieters mit
# gemeinsamem Titelanfang (mindestens zwei Wörter) werden zu EINER Serienkachel; ihre Folgen sind genau diese Filme,
# nach Nummer sortiert. Abspielen, Weiterschauen und Prüfung bleiben je Film wie vorher (gleiche ref/key).
NUMBERED = re.compile(r'^\s*(\d{1,3})\s*[.):]\s+(\S.*)$')
NUMBERED_MIN = 3
NUMBERED_PREFIX = 'nummern-'


def _word(w):
    return re.sub(r'[^\w]+', '', w.casefold().replace('ß', 'ss'))


# 0.6.162 (Björn 27.11.2026, Bild „Animanimals“ zweimal: „teilweise werden sie doppelt dargestellt, der Inhalt ist
# aber unterschiedlich“): der gemeinsame Katalog führt nie zwei Angebote derselben Quelle zusammen; zwei Mediatheken-
# Reihen gleichen Namens unter verschiedenen Reihenschlüsseln (Sender, Schreibweise) blieben zwei Kacheln mit je einem
# Teil der Folgen. Gleichnamige Serienkacheln (gleicher Titel ohne Satzzeichen/Groß-Klein) werden EINE Kachel; die
# übrigen hängen als ``twins`` an ihr, /api/kids-episodes liefert die Folgen aller, doppelte Folgen nur einmal.
# Verschiedene Namen werden nie verschmolzen; Nummern-Serien (aus Filmen) bleiben, wie sie sind.
def _twin_rank(t):
    return (t.get('source') != 'mediatheken', not t.get('poster'), not t.get('local'))


def merge_twin_series(tiles):
    by_key, out = {}, []
    for t in tiles:
        key = _title_key(t.get('title'))
        sid = str((t.get('series') or {}).get('id') or '')
        if not key or sid.startswith(NUMBERED_PREFIX):
            out.append(t)
            continue
        by_key.setdefault(key, []).append(t)
        if len(by_key[key]) == 1:
            out.append(t)
    for key, group in by_key.items():
        if len(group) < 2:
            continue
        group.sort(key=_twin_rank)
        head = group[0]
        head['twins'] = [{'source': t['source'], 'series': dict(t.get('series') or {}), 'block': t.get('block') or block_target(t)}
                         for t in group[1:]]
        head['local'] = any(t.get('local') for t in group) or head.get('local', False)
        if not head.get('poster'):
            head['poster'] = next((t['poster'] for t in group if t.get('poster')), '')
        index = next(i for i, t in enumerate(out) if _title_key(t.get('title')) == key
                     and not str((t.get('series') or {}).get('id') or '').startswith(NUMBERED_PREFIX))
        out[index] = head
    return out


def numbered_series(movies):
    """(übrige Filme, neue Serienkacheln) – siehe NUMBERED."""
    import hashlib
    clusters = {}
    for t in movies:
        m = NUMBERED.match(str(t.get('title') or ''))
        if not m or not isinstance(t.get('ref'), dict):
            continue
        words = m.group(2).split()
        norm = [_word(w) for w in words]
        if len(norm) < 2 or not norm[0] or not norm[1]:
            continue
        clusters.setdefault((t['source'], norm[0], norm[1]), []).append((int(m.group(1)), words, norm, t))
    used, series = set(), []
    for (source, _a, _b), members in clusters.items():
        if len({n for n, *_ in members}) < NUMBERED_MIN:
            continue
        members.sort(key=lambda m: (m[0], m[3].get('title') or ''))
        size = min(len(m[2]) for m in members)
        common = 0
        while common < size and all(m[2][common] == members[0][2][common] for m in members):
            common += 1
        name = ' '.join(members[0][1][:common]).rstrip(' -–—:,;.')
        if common < 2 or len(name) < 8:
            continue
        key = NUMBERED_PREFIX + hashlib.sha1(('%s|%s' % (source, ' '.join(members[0][2][:common]))).encode('utf-8')).hexdigest()[:16]
        films = []
        for number, words, _norm, t in members:
            ep = _episode(source, t['ref'], ' '.join(words), None, number, t.get('poster'), t.get('duration'))
            for extra in ('channel', 'weg', 'downloaded', 'file_missing', 'local'):
                if t.get(extra):
                    ep[extra] = t[extra]
            films.append(ep)
            used.add(t['id'])
        groups = [m[3].get('group') or 'mehr' for m in members]
        tile = _tile(source, 'series', name, min((m[3].get('year') or 9999) for m in members),
                     next((m[3].get('poster') for m in members if m[3].get('poster')), ''), series={'id': key})
        tile['group'] = max(groups, key=groups.count)
        tile['films'] = films
        tile['numbered'] = len(films)
        series.append(tile)
    if series:
        try:
            import diagnostics
            diagnostics.event('kids_numbered_series', series=len(series), films=len(used),
                              names=['%s (%d)' % (t['title'], t['numbered']) for t in series[:10]])
        except Exception:
            pass
    return [t for t in movies if t['id'] not in used], series


def shelf(root, db, modules=None, merge=True, page=None, fresh=False):
    """Zwischengespeichert (TTL), damit die Kinderecke beim Neuladen jede Minute nichts neu aufbaut.

    0.6.81 (Nachtdiagnose 21.11.2026: /api/kids 15,2 s): Ist die Liste älter als TTL, antwortet die Kinderecke
    sofort mit der bisherigen und baut die neue im Hintergrund (höchstens ein Aufbau gleichzeitig). Nur ohne
    jede Liste (erster Aufruf nach dem Start, vom Server vorab gebaut) oder mit ``fresh`` wird gewartet.
    """
    key = str(root)
    now = time.monotonic()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and not fresh:
            age = now - hit[0]
            if age <= (5.0 if hit[1].get('pending') else TTL):
                return hit[1]
            # 0.6.168 (Mac-Prüfung 0.6.167: kids_slow_parts „shelf“ 4,2–11,2 s je Aufruf): auch eine noch unfertige
            # Liste (pending, Katalog baut nach einer Änderung bis 90 s auf) wird im Hintergrund erneuert – vorher
            # baute jeder Aufruf nach 5 s die ganze Liste wartend neu, mehrere Aufrufe auch gleichzeitig
            if key not in _BUILDING:
                _BUILDING.add(key)
                threading.Thread(target=_refresh, args=(root, db, modules, merge, page), daemon=True,
                                 name='kids_shelf_refresh').start()
            if hit[0] == float('-inf') and not hit[1].get('pending'):
                return dict(hit[1], renewing=True)   # 0.6.188: nach Freigabe/Sperre – die Seite fragt gleich wieder
            return hit[1]
    value = _build_store(root, db, modules, merge, page, via='wartend')
    with _LOCK:
        hit = _CACHE.get(key)
    return hit[1] if hit and value.get('pending') else value     # 0.6.181: ggf. die bisherige fertige Liste


_GEN = [0]   # 0.6.112: eine vor invalidate() begonnene Liste wird nicht gespeichert (alte Altersgrenze/Freigabe)


def _build_store(root, db, modules, merge, page, via='hintergrund', follow=True):
    gen = _GEN[0]
    started = time.monotonic()
    value = build(root, db, modules, merge, page)
    seconds = time.monotonic() - started
    with _LOCK:
        kept = KEPT.pop(str(root), 0)
        postponed = POSTPONED.pop(str(root), 0)
        deferred = DEFERRED.pop(str(root), 0)
        changed = _CHANGED.pop(str(root), None) or [via]
    if seconds >= 2:            # 0.6.82 (Mac-Prüfung 0.6.81): langsame Erneuerung in der Diagnose sichtbar
        try:                    # 0.6.168: auch wartende Aufbauten (vorher nur der Hintergrund)
            import diagnostics
            diagnostics.event('kids_shelf_refreshed', seconds=round(seconds, 2), movies=len(value.get('movies') or []),
                              series=len(value.get('series') or []), pending=bool(value.get('pending')), via=via,
                              steps=value.get('timings') or {}, kept_before=kept,
                              postponed_before=postponed, deferred_before=deferred, changed=changed)
        except Exception:
            pass
    _report_undone(value)
    if value.get('pending'):
        if follow:
            _follow_up(root, db, modules, merge, page)
    else:
        with _LOCK:
            _FOLLOW.pop(str(root), None)
    with _LOCK:
        old = (_LAST.get(str(root)) if not value.get('pending') else None)
        if not value.get('pending'):
            _LAST[str(root)] = value
            _KEEP_OLD[0] = 0.0
            _NARROW.clear()
            _REMOVED.pop(str(root), None)
        shown = value
        if value.get('pending') and _LAST.get(str(root)) and time.monotonic() < _KEEP_OLD[0]:
            # 0.6.181: bisherige fertige Liste statt Zwischenstand (Nachläufe bauen weiter); 0.6.183: ohne Gesperrtes
            shown = _narrowed(_LAST[str(root)], _NARROW)
        if gen == _GEN[0]:
            _CACHE[str(root)] = (time.monotonic(), shown)
    if old is not None and old.get('stamp') != value.get('stamp'):
        _log_change(old, value)
    return value


_LAST = {}   # 0.6.115: zuletzt fertige Liste je Datenordner (für kids_list_changed)
_NARROW = []   # 0.6.183: Sperrziele seit der letzten fertigen Liste (wirken auf die gezeigte bisherige Liste)


def _log_change(old, new):
    """0.6.115: welche Titel bei einem Neuaufbau hinzukamen bzw. wegfielen (Diagnose; je Seite bis 15 Titel)."""
    try:
        import diagnostics
        before = {t['id']: t for v in ('movies', 'series') for t in old.get(v) or []}
        after = {t['id']: t for v in ('movies', 'series') for t in new.get(v) or []}
        label = lambda t: '%s [%s%s]' % (t.get('title'), t.get('source'), ', ' + str(t.get('weg') or t.get('basis')) if (t.get('weg') or t.get('basis')) else '')
        added = [label(after[k]) for k in sorted(set(after) - set(before))]
        removed = [label(before[k]) + ' – ' + DROPPED.get(k, 'nicht_im_katalog') for k in sorted(set(before) - set(after))]
        diagnostics.event('kids_list_changed', movies=len(new.get('movies') or []), series=len(new.get('series') or []),
                          added=len(added), removed=len(removed), added_titles=added[:15], removed_titles=removed[:15])
    except Exception:
        pass


# 0.6.171 (Mac-Prüfung 0.6.169: nach dem Start nur die vorläufige Liste mit 14 Serien, die volle erst nach einem Besuch;
# seit 0.6.168 bekam der erste Besucher diese vorläufige Liste statt zu warten): eine noch unfertige Liste wird von selbst
# alle PENDING_RETRY Sekunden im Hintergrund erneuert, bis sie fertig ist (höchstens PENDING_FOLLOW Sekunden lang).
PENDING_RETRY = 10.0
PENDING_FOLLOW = 30 * 60.0
_FOLLOW = {}   # Datenordner -> Beginn der Nachläufe


def _follow_up(root, db, modules, merge, page):
    key = str(root)
    now = time.monotonic()
    with _LOCK:
        began = _FOLLOW.setdefault(key, now)
        if now - began > PENDING_FOLLOW or key in _BUILDING:
            return False
        _BUILDING.add(key)
    timer = threading.Timer(PENDING_RETRY, _follow_run, args=(_GEN[0], root, db, modules, merge, page))
    timer.daemon = True
    timer.name = 'kids_shelf_follow'
    timer.start()
    return True


def _follow_run(gen, root, db, modules, merge, page):
    if gen != _GEN[0]:              # nach invalidate() baut der nächste Aufruf ohnehin neu
        with _LOCK:
            _BUILDING.discard(str(root))
        return
    _refresh(root, db, modules, merge, page)


# 0.6.176 (Diagnose Pro 29.11.2026, K1: Neuaufbau alle 3 min in 10–19 s während der YouTube-Downloads): eine abgelaufene
# Liste wird nur neu gebaut, wenn sich ihre Eingaben geändert haben – Inhalt der beiden Kinder-Listen des gemeinsamen
# Index (Titel, Angebote, geladen), Werke/Angebote/Genres des Katalogs und die Altersgrenze. Sonst gilt die bisherige
# Liste weiter, höchstens KEEP_MAX Sekunden seit dem letzten echten Aufbau (Bilder, Titeländerungen, Ablauf).
KEEP_MAX = 15 * 60.0
_INPUTS = {}    # Datenordner -> (Eingaben-Stempel, monotonic des Aufbaus)
KEPT = {}       # Datenordner -> Zahl der seit dem letzten Aufbau beibehaltenen Listen (Diagnose)


RENEWING = 'renewing'      # 0.6.185: _inputs während der Index-Erneuerung (Aufschub statt Neuaufbau)
RENEW_RETRY = 15.0         # Sekunden bis zur nächsten Prüfung, solange der gemeinsame Index erneuert
# 0.6.187 (Mac-Prüfung 0.6.186): Änderungen, die nur der Hintergrund bemerkt (Erkennung stuft Werke um, Nachladen von
# Cover/FSK), werden gebündelt – höchstens ein solcher Neuaufbau je REBUILD_MIN. Freigeben, Sperren, Altersgrenze und neu
# eingelesene lokale Titel gehen über invalidate() und wirken sofort.
REBUILD_MIN = 5 * 60.0
DEFERRED = {}              # Datenordner -> Zahl der gebündelten (verschobenen) Änderungen seit dem letzten Aufbau
_CHANGED = {}              # Datenordner -> geänderte Stempel-Teile des letzten Aufbaus (Diagnose kids_shelf_refreshed)


def _local_stamp(root, db, modules, limit):
    """0.6.187 (Mac-Prüfung 0.6.186: „lokal“ bei jedem Durchlauf geändert, weil das TMDB-Nachladen online_poster/
    online_age aller Titel schreibt): nur, was die Kinderecke aus dem lokalen Archiv wirklich zeigt – die von selbst oder
    nach Freigabe aufgenommenen Kacheln mit Bild und FSK. Titel der Kategorie „Kinder“ stehen im Index-Inhalt."""
    out = []
    for view in ('movies', 'series'):
        tiles = _allowed_local(root, db, view, set(), modules, limit)
        out.append(tuple(sorted((t['id'], t.get('poster') or '', t.get('lokal_picture') or '', t.get('fsk')) for t in tiles)))
    return tuple(out)


def _inputs(root, db, modules, merge, page):
    """Stempel der Eingaben einer Liste: Tupel benannter Teile, RENEWING (Index erneuert gerade) oder None (unbekannt:
    dann wird gebaut)."""
    if page is None:
        import unified_index
        page = unified_index.page
    stamp = []
    try:
        import unified_index
        # die Abfrage stößt die Erneuerung eines veralteten Index an (ohne sie bliebe er veraltet)
        pages = [page(root, db, kind=view, genre=CATEGORY, sort='title', offset=0, merge_duplicates=merge, modules=modules)
                 for view in ('movies', 'series')]
        if any(unified_index.renewing(root, view, CATEGORY) for view in ('movies', 'series')):
            return RENEWING      # der Index baut gerade neu: sein Inhalt kann sich noch ändern
        for view, data in zip(('movies', 'series'), pages):
            if data.get('pending') or not data.get('content'):
                return None
            stamp.append(('index_' + view, data['content']))
        # 0.6.187 (Mac-Prüfung 0.6.186: Neuaufbau alle 2:10 min mit changed works/genres während der Erkennung): Werke,
        # Angebote und Genres des ganzen Katalogs zählen nicht mehr – was davon die Kinderecke betrifft, steht im Inhalt
        # der beiden Kinder-Listen des Index; Randfälle (Folgen einer Reihe) frischt KEEP_MAX auf.
        limit = _current_limit(db)
        stamp.append(('limit', limit))
        mod = _local_module(modules)
        if mod is not None:          # 0.6.182: neu eingelesene lokale Titel und Freigaben ändern die Liste
            stamp.append(('lokal', _local_stamp(root, db, modules, limit)))
            stamp.append(('lokal_choices', tuple(sorted(_local_choices(db).items()))))
    except Exception:
        return None
    return tuple(stamp)


def _changed_parts(old, new):
    if not old or not isinstance(new, tuple):
        return ['erster'] if new is not None and not old else ['unbekannt']
    before = dict(old)
    return [name for name, value in new if before.get(name) != value] or ['alter']


def _postpone(root, db, modules, merge, page):
    """0.6.185: solange der gemeinsame Index erneuert, gilt die bisherige fertige Liste; nach RENEW_RETRY wird geprüft."""
    key = str(root)
    with _LOCK:
        _BUILDING.add(key)
    timer = threading.Timer(RENEW_RETRY, _postponed_run, args=(_GEN[0], root, db, modules, merge, page))
    timer.daemon = True
    timer.name = 'kids_shelf_postpone'
    timer.start()


def _postponed_run(gen, root, db, modules, merge, page):
    if gen != _GEN[0]:
        with _LOCK:
            _BUILDING.discard(str(root))
        return
    _refresh(root, db, modules, merge, page)


def _refresh(root, db, modules, merge, page):
    pending = False
    postpone = False
    key = str(root)
    try:
        gen = _GEN[0]
        stamp = _inputs(root, db, modules, merge, page)
        keep = False
        with _LOCK:
            hit, known = _CACHE.get(key), _INPUTS.get(key)
            usable = bool(hit and not hit[1].get('pending') and known and time.monotonic() - known[1] < KEEP_MAX
                          and gen == _GEN[0])
            if usable and stamp == RENEWING:
                POSTPONED[key] = POSTPONED.get(key, 0) + 1
                postpone = keep = True
            elif usable and known[0] == stamp:
                _CACHE[key] = (time.monotonic(), hit[1])
                KEPT[key] = KEPT.get(key, 0) + 1
                keep = True
            elif usable and isinstance(stamp, tuple) and time.monotonic() - known[1] < REBUILD_MIN:
                _CACHE[key] = (time.monotonic(), hit[1])     # bündeln: bisherige Liste bis REBUILD_MIN nach dem Aufbau
                DEFERRED[key] = DEFERRED.get(key, 0) + 1
                keep = True
        if not keep:               # sonst gilt die bisherige Liste weiter (ggf. Aufschub nach dem finally)
            if stamp == RENEWING:
                stamp = None
            with _LOCK:
                # 0.6.188: nach invalidate() ist der Anlass bekannt (Freigabe, Sperre, neu eingelesen …)
                _CHANGED[key] = ([_REASON[0]] if not known and _REASON[0] else
                                 _changed_parts(known[0] if known else None, stamp))
                _REASON[0] = ''
            value = _build_store(root, db, modules, merge, page, follow=False)
            pending = bool(value.get('pending'))
            with _LOCK:
                if pending or stamp is None:
                    _INPUTS.pop(key, None)
                else:
                    _INPUTS[key] = (stamp, time.monotonic())
    except Exception:
        pass                       # die bisherige Liste bleibt; der nächste Aufruf versucht es erneut
    finally:
        with _LOCK:
            _BUILDING.discard(str(root))
    if postpone:
        _postpone(root, db, modules, merge, page)
    if pending:
        _follow_up(root, db, modules, merge, page)


POSTPONED = {}  # Datenordner -> Zahl der Aufschübe während Index-Erneuerung seit dem letzten Aufbau (Diagnose)


# 0.6.181 (Mac-Prüfung 0.6.180: nach der Freigabe von Heidi ca. 70 s Zwischenstand mit 14 Serien, bis der Katalog neu
# gebaut war): nach einer Änderung, die nur Titel hinzufügt (Freigabe, Sperre zurückgenommen), zeigt die Kinderecke bis
# zur fertigen neuen Liste die bisherige fertige Liste statt des Zwischenstands. Einschränkungen (Sperre, niedrigere
# Altersgrenze) zeigen nie die alte Liste.
KEEP_OLD_SECONDS = 300.0
_KEEP_OLD = [0.0]


def _narrowed(value, targets):
    """0.6.183: die bisherige fertige Liste ohne die eben gesperrten Kacheln (Sperrziel ``block`` wie in der Elternansicht)."""
    if not targets:
        return value
    drop = {(t.get('kind'), str(t.get('id'))) for t in targets}

    def keep(t):
        b = t.get('block') or {}
        return (b.get('kind'), str(b.get('id'))) not in drop and ('tile', str(t.get('id'))) not in drop
    out = dict(value)
    for view in ('movies', 'series'):
        out[view] = [t for t in value.get(view) or [] if keep(t)]
    return out


def _target_keys(targets):
    return {(t.get('kind'), str(t.get('id'))) for t in targets or ()}


def _removed_by(value, targets):
    """{view: [(Position, Kachel)]} der Kacheln, die ``_narrowed`` für diese Ziele herausnimmt."""
    drop = _target_keys(targets)
    out = {}
    for view in ('movies', 'series'):
        for i, t in enumerate(value.get(view) or []):
            b = t.get('block') or {}
            if (b.get('kind'), str(b.get('id'))) in drop or ('tile', str(t.get('id'))) in drop:
                out.setdefault(view, []).append((i, t))
    return out


def _restored(value, removed):
    out = dict(value)
    for view, items in removed.items():
        tiles = list(value.get(view) or [])
        have = {str(t.get('id')) for t in tiles}
        for i, t in sorted(items, key=lambda x: x[0]):
            if str(t.get('id')) not in have:
                tiles.insert(min(i, len(tiles)), t)
        out[view] = tiles
    return out


_REMOVED = {}   # 0.6.184: {Datenordner: {Sperrziel: herausgenommene Kacheln}} bis zur nächsten fertigen Liste


_REASON = ['']   # 0.6.188: Anlass des letzten invalidate() für changed in kids_shelf_refreshed


def drop_local(ids):
    """0.6.257 (Mac-Prüfung 0.6.256, P3: ein freigegebener Privattitel stand nach dem Ausschluss noch ~3 min in /api/kids):
    Kacheln ausgetragener lokaler Titel sofort aus jeder fertigen Liste nehmen; der nächste Abruf baut im Hintergrund neu.
    Anders als ``narrow`` merkt sich das nichts – wird derselbe Ordner wieder eingetragen, erscheinen die Titel normal."""
    drop = {'lokal:%s' % i for i in ids or ()}
    if not drop:
        return 0

    def keep(t):
        ref = t.get('ref') if isinstance(t.get('ref'), dict) else {}
        return t.get('id') not in drop and not (t.get('source') == 'lokal' and 'lokal:%s' % ref.get('id') in drop)

    def cut(value):
        if not isinstance(value, dict):
            return value, 0
        out, n = dict(value), 0
        for view in ('movies', 'series'):
            rows = value.get(view) or []
            out[view] = [t for t in rows if keep(t)]
            n += len(rows) - len(out[view])
        return out, n
    removed = 0
    with _LOCK:
        for root, last in list(_LAST.items()):
            _LAST[root], n = cut(last)
            removed += n
        for root, (_, shelf) in list(_CACHE.items()):
            shelf, n = cut(shelf)
            _CACHE[root] = (float('-inf'), shelf)        # sofort ohne die Titel, gilt als veraltet
            removed += n
        _GEN[0] += 1
    return removed


def invalidate(widen=False, narrow=None, restore=None, reason=''):
    """Liste verwerfen (der nächste Aufruf baut neu). ``widen``: die Änderung fügt nur Titel hinzu – bis die neue Liste
    fertig ist, gilt die bisherige fertige weiter (kein Zwischenstand). ``narrow`` (0.6.183, Mac-Prüfung 0.6.181: nach
    einer Sperre ~20 s „14 Serien“): Sperrziele {'kind','id'} – bis zur neuen Liste gilt die bisherige ohne sie.
    ``restore`` (0.6.184, Mac-Prüfung 0.6.183 a: Heidi nach „Zurücknehmen“ direkt nach der Sperre erst nach 2:23 min
    zurück, weil der Neuaufbau bei laufender Erkennung dauert): die eben herausgenommenen Kacheln dieser Ziele kommen
    sofort an ihre Stelle in der bisherigen Liste zurück."""
    with _LOCK:
        if narrow:
            for root, last in list(_LAST.items()):
                saved = _REMOVED.setdefault(root, {})
                for target in narrow:
                    found = _removed_by(last, [target])
                    if found:
                        saved[(target.get('kind'), str(target.get('id')))] = found
                _LAST[root] = _narrowed(last, narrow)
            _NARROW.extend(narrow)
        elif restore:
            keys = _target_keys(restore)
            for root, last in list(_LAST.items()):
                saved = _REMOVED.get(root) or {}
                for k in keys:
                    if k in saved:
                        last = _restored(last, saved.pop(k))
                _LAST[root] = last
            _NARROW[:] = [t for t in _NARROW if (t.get('kind'), str(t.get('id'))) not in keys]
        else:
            _NARROW.clear()
        _KEEP_OLD[0] = time.monotonic() + KEEP_OLD_SECONDS if (widen or narrow) else 0.0
        _GEN[0] += 1
        _REASON[0] = reason or ('zurück' if restore else 'sperre' if narrow else 'freigabe' if widen else 'zurückgesetzt')
        if widen or narrow or restore:
            # 0.6.188 (Mac-Prüfung 0.6.187: ein Abruf wartete 32 s, Freigabe erst nach 39,7 s sichtbar): die bisherige
            # fertige Liste (ohne Gesperrtes, mit Zurückgenommenem) antwortet sofort und gilt als veraltet – der nächste
            # Abruf baut im Hintergrund neu, keiner wartet
            for root in list(_CACHE):
                last = _LAST.get(root)
                if last:
                    _CACHE[root] = (float('-inf'), last)
                else:
                    _CACHE.pop(root, None)
        else:
            _CACHE.clear()
        _FOLLOW.clear()
        _INPUTS.clear()
        if reason != 'lokal_neu':
            # 0.6.211 (Air-Diagnose 1.12., K6: der einmalige Lokal-Nachlauf löste einen zweiten vollen Aufbau aus, 16,6 s):
            # neue lokale Dateien ändern keine Mediatheken-Reihe – deren Ergebnisse bleiben gemerkt
            _SHOW_MEMO.clear()
            _MEMO_GEN[0] += 1
            _drop_memo_files()


def _listed(data, source, kind, field, value):
    tiles = data.get('movies', []) + data.get('series', [])
    if any(t['source'] == source and (t.get(kind) or {}).get(field) == value for t in tiles):
        return True
    # 0.6.148: Filme, die zu einer Nummern-Serie zusammengefasst sind, bleiben abspielbar
    return kind == 'ref' and any(t['source'] == source and (f.get('ref') or {}).get(field) == value
                                 for t in data.get('series', []) for f in t.get('films') or ())


def allowed_ref(data, ref, c=None):
    """Darf die Kinderecke diesen Film abspielen? Nur, was in ihrer Liste steht (oder eine geprüfte Folge).

    0.6.109 (Mac-Prüfung 0.6.106: „ARD Livestream“ über die Reihe „Livestream“ abspielbar): mit Verbindung ``c``
    prüft der Server ein Mediatheken-Angebot zusätzlich je Werk nach derselben Regel wie die Liste."""
    if not isinstance(ref, dict) or len(ref) != 1:
        return False
    (name, value), = ref.items()
    source = 'mediatheken' if name == 'offer' else name
    if (name, str(value)) in _LIVE_SEEN:          # 0.6.99: zuletzt ausgelieferte Kinder-Live-Sender (nur „Fernsehen“)
        return True
    if not (_listed(data, source, 'ref', name, value) or (source, str(value)) in _EPISODES_SEEN):
        return False
    if c is not None and name == 'offer':
        return offer_allowed(c, str(value))
    return True


def offer_allowed(c, offer_id, clause=None):
    """Ein Mediatheken-Angebot ist in der Kinderecke zulässig (siehe work_allowed)."""
    row = c.execute('SELECT work_id FROM offers WHERE id=?', (str(offer_id),)).fetchone()
    return bool(row) and work_allowed(c, row[0], str(offer_id), clause)


def work_allowed(c, work_id, offer_id=None, clause=None):
    """EINE Entscheidung je Werk/Angebot für Liste, Folgenliste, /api/kids-play und Nachladen (0.6.109).

    ``work_id``: works.id (Film oder Folge der Mediatheken); ``offer_id``: optional das konkrete Angebot (dann zählen
    dessen Sender und Titel, sonst alle aktiven Angebote des Werks). False für: Livestream, von den Eltern gesperrt,
    Sperrwort im Titel ohne Kindersender/Elternfreigabe, Folge außerhalb von show_basis/excluded_works, Film ohne
    Kinder-Regel (catalog.category_clause „Kinder“)."""
    import catalog
    import kids_rules
    w = c.execute('SELECT id, kind, show_key, title FROM works WHERE id=?', (str(work_id),)).fetchone()
    if not w:
        return False
    wid, kind, show, title = w[0], w[1], w[2], w[3]
    live, live_args = kids_rules.live_clause()
    if c.execute('SELECT 1 FROM works w WHERE w.id=? AND ' + live, [wid] + live_args).fetchone():
        return False
    if offer_id:
        offers = c.execute("SELECT lower(trim(json_extract(payload,'$.channel'))), json_extract(payload,'$.title') FROM offers "
                           "WHERE id=? AND work_id=?", (str(offer_id), wid)).fetchall()
        if not offers:
            return False
    else:
        offers = c.execute("SELECT lower(trim(json_extract(payload,'$.channel'))), json_extract(payload,'$.title') FROM offers "
                           "WHERE work_id=? AND active=1", (wid,)).fetchall()
    allowed = bool(c.execute("SELECT 1 FROM kids_choices WHERE key=? AND choice='allow'", ('work:' + wid,)).fetchone())
    # 0.6.113 (Mac-Prüfung 0.6.112: Young Crime/POV/#Ukraine spielten das ZDF-/WDR-/rbtv-Angebot eines Werks, das über
    # seinen KiKA-Zwilling zugelassen war): hat das Werk ein aktives Kindersender-Angebot, ist nur dieses zulässig
    twin = kids_offer(c, wid)
    own_kids = any(ch in _kids_channels() for ch, _ in offers)
    # 0.6.134 (Mac-Prüfung 0.6.132, Björns Märchen: Regentrude, Schweinehirt, Sechs Schwäne … 32 Filme mit 404 „Dieses
    # Video gibt es in der Kinderecke nicht“): ein Werk mit mehreren KiKA-Angeboten ließ nur das mit der kleinsten id zu,
    # die Liste zeigte aber ein anderes. Ein Angebot vom Kindersender ist immer zulässig; abgelehnt wird nur ein
    # Angebot eines anderen Senders, wenn es einen Kindersender-Zwilling gibt.
    if offer_id and twin and twin[0] != str(offer_id) and not allowed and not own_kids:
        return False
    kids_channel = allowed or own_kids
    if not kids_channel and (word_blocked(title) or any(word_blocked(t) for _, t in offers)):
        return False
    if kind == 'series' and show:
        return episode_paths(c, show).get(wid) is not None
    clause, args = clause or catalog.category_clause(c, CATEGORY)   # 0.6.132: für eine ganze Liste einmal gelesen
    return bool(c.execute('SELECT 1 FROM works w WHERE w.id=? AND (%s)' % clause, [wid] + list(args)).fetchone())


def kids_offer(c, work_id):
    """(offer_id, Sender) des aktiven Kindersender-Angebots eines Werks (KiKA vor TOGGO/ZDFtivi, stabil) oder None.
    Die Kinderecke spielt und lädt bei solchen Werken immer dieses Angebot (0.6.113)."""
    chans = sorted(_kids_channels())
    row = c.execute("SELECT id, json_extract(payload,'$.channel') FROM offers WHERE work_id=? AND active=1 "
                    "AND lower(trim(json_extract(payload,'$.channel'))) IN (%s) ORDER BY id LIMIT 1" % ','.join('?' * len(chans)),
                    [str(work_id)] + chans).fetchone()
    return (row[0], str(row[1] or '')) if row else None


_EPISODES_SEEN = set()    # (quelle, id) der zuletzt ausgelieferten, geprüften Folgen
_LIVE_SEEN = set()        # 0.6.99: (ref-Name, id) der zuletzt ausgelieferten Kinder-Live-Sender


def live(c, root):
    """0.6.99: Kinder- und Familiensender (live_tv.kids_stations); merkt sie für /api/kids-play."""
    import live_tv
    stations = live_tv.kids_stations(c, root)
    _LIVE_SEEN.clear()
    for st in stations:
        (name, value), = st['ref'].items()
        _LIVE_SEEN.add((name, str(value)))
    return stations


def _remember(source, episodes):
    for e in episodes:
        (name, value), = e['ref'].items()
        _EPISODES_SEEN.add(('mediatheken' if name == 'offer' else name, value))
    while len(_EPISODES_SEEN) > 20000:
        _EPISODES_SEEN.pop()


def episodes(root, c, data, source, series_id, marks=None):
    """Folgen einer Kinderserie aus der Liste, sortiert; nur abspielbare und (ARD/ZDF) einzeln geprüfte."""
    marks = marks or {}
    field = 'show' if source == 'mediatheken' and not str(series_id).startswith(NUMBERED_PREFIX) else 'id'
    if source not in SOURCES or not _listed(data, source, 'series', field, series_id):
        raise ValueError('Diese Serie gibt es in der Kinderecke nicht')
    out = _episodes_of(root, c, data, source, series_id)
    # 0.6.162: Folgen gleichnamiger Reihen (merge_twin_series) dazu, jede Folge nur einmal
    tile = next((t for t in data.get('series', []) if t['source'] == source and (t.get('series') or {}).get(field) == series_id), None)
    generic = _title_key((tile or {}).get('title'))
    # 0.6.166 (Mac-Prüfung 0.6.165: TMNT bei Pluto „Ein Dino kommt selten allein…“ S3E1/S3E324, je 1350 s): dieselbe Folge
    # doppelt auch innerhalb EINER Reihe – gleiche Regel wie zwischen Zwillingen
    seen, by_title, own = set(), {}, []
    for e in out:
        ident = _episode_identity(e)
        if ident in seen or _same_episode(e, by_title.get(_title_key(e.get('title'))) or (), generic):
            continue
        seen.add(ident)
        own.append(e)
        by_title.setdefault(_title_key(e.get('title')), []).append(e)
    out = own
    for twin in (tile or {}).get('twins') or []:
        tsrc, tser = twin.get('source'), twin.get('series') or {}
        tid = tser.get('show') if tsrc == 'mediatheken' else tser.get('id')
        if tsrc not in SOURCES or not tid:
            continue
        try:
            more = _episodes_of(root, c, data, tsrc, tid)
        except Exception:                 # eine Zwillingsreihe kostet nie die Folgen der Kachel
            continue
        for e in more:
            ident = _episode_identity(e)
            if ident in seen or _same_episode(e, by_title.get(_title_key(e.get('title'))) or (), generic):
                continue
            seen.add(ident)
            out.append(e)
            by_title.setdefault(_title_key(e.get('title')), []).append(e)
    if (tile or {}).get('twins'):
        out.sort(key=lambda e: (e.get('season') is None, e.get('season') or 0, e.get('episode') is None, e.get('episode') or 0))
    # 0.6.164 (Mac-Prüfung 0.6.162, Befund A: Schloss Einstein 608 → 400): eine zusammengeführte Kachel darf je Teil
    # MAX_EPISODES Folgen zeigen, sonst schnitt die Grenze die zweite Reihe fast ganz ab
    cap = MAX_EPISODES * (1 + len((tile or {}).get('twins') or []))
    out = [e for e in out if e['key']][:min(cap, MAX_MERGED_EPISODES)]
    for e in out:
        mark = marks.get(e['key']) or {}
        e['done'] = bool(mark.get('done'))
        e['pos'] = 0 if e['done'] else (mark.get('pos') or 0)
        e['progress'] = round(min(1, e['pos'] / e['duration']), 3) if e['duration'] and e['pos'] else 0
    _remember(source, out)
    return {'source': source, 'series': series_id, 'episodes': out}


def _episode_identity(e):
    """Gleiche Folge unter zwei Reihenschlüsseln: gleiche Staffel/Folge und gleicher Titel, sonst gleicher Abspielschlüssel."""
    title = _title_key(e.get('title'))
    if title:
        return ('t', e.get('season'), e.get('episode'), title)
    return ('k', e.get('key'))


NUMBER_TITLE = re.compile(r'^(?:folge|teil|episode|ep|staffel|part)?\d*$')   # „Folge 5“, „Teil 2“, „5“ (Schlüssel ohne Leerzeichen)
SAME_LENGTH = 10   # 0.6.165: Sekunden – gleiche Dauer gilt trotz anderer Folgennummer als dieselbe Folge


def _same_episode(e, others, generic=''):
    """0.6.164 (Mac-Prüfung 0.6.162, Befund B: Checkpoint 0 → 13 gleichnamige Folgen, KiKA/WDR): dieselbe Folge aus der
    Zwillingsreihe trägt oft keine oder andere Staffel-/Folgennummern. Gleicher Titel gilt als dieselbe Folge, außer
    beide haben Folgennummern und die unterscheiden sich, oder beide haben eine Dauer, die mehr als 90 s abweicht."""
    key = _title_key(e.get('title'))
    if not key:
        return False
    for o in others:
        same_length = bool(e.get('duration') and o.get('duration')
                           and abs(float(e['duration']) - float(o['duration'])) <= SAME_LENGTH)
        # 0.6.165 (Mac-Prüfung 0.6.164: ZDF-tivi und KiKA zählen dieselbe Folge um 1–9 verschoben, Conni S1E5/S1E6,
        # beide 685 s): gleicher Titel und gleiche Dauer = dieselbe Folge, auch bei anderer Nummer – außer der
        # Folgentitel ist nur der Reihenname (dann entscheiden die Nummern)
        if e.get('episode') is not None and o.get('episode') is not None and \
                (e.get('season'), e.get('episode')) != (o.get('season'), o.get('episode')) and \
                not (same_length and key != generic and not NUMBER_TITLE.match(key)):
            continue
        if e.get('duration') and o.get('duration') and abs(float(e['duration']) - float(o['duration'])) > 90:
            continue
        return True
    return False


def twin_targets(root, kind, value):
    """0.6.164 (Mac-Prüfung 0.6.162 Punkt 4: Heidi gesperrt → nach Neuaufbau stand der Zwilling allein da): Sperrziele
    der gleichnamigen Teile einer Kachel, deren Sperrziel (kind, value) ist; aus der zuletzt gebauten Liste."""
    with _LOCK:
        hit = _CACHE.get(str(root))
        data = hit[1] if hit else _LAST.get(str(root))
    for t in (data or {}).get('series') or []:
        if t.get('twins') and t.get('block') == {'kind': kind, 'id': value}:
            return [dict(x['block']) for x in t['twins'] if isinstance(x.get('block'), dict)]
    return []


def apply_to_twins(c, root, kind, value, choice, title=''):
    """Sperren/Freigeben einer zusammengeführten Kachel gilt für alle ihre Teile; Zurücknehmen nimmt auch die
    Einträge gleichen Namens zurück (die Teile stehen dann nicht mehr in der Liste). Gibt die Zahl der Teile zurück."""
    import kids_rules
    if choice in ('', None, 'none'):
        row = c.execute('SELECT title, choice FROM kids_choices WHERE key=?', ('%s:%s' % (kind, value),)).fetchone()
        if row and row[1] == 'block' and _title_key(row[0] or title):
            # 0.6.167 (Mac-Prüfung 0.6.166: „back“ zählte den gleichnamigen Netzkino-Film): nach Kachel-Schlüssel prüfen
            tile = 'mediatheken:' + value if kind == 'show' else value if kind == 'tile' else ''
            UNDONE.add((_title_key(row[0] or title), tile))
        if not row or not _title_key(row[0]):
            return 0
        title_key, done = _title_key(row[0]), 0
        for k, t in c.execute('SELECT key, title FROM kids_choices WHERE choice=? AND key!=?', (row[1], '%s:%s' % (kind, value))).fetchall():
            if _title_key(t) == title_key:
                kids_rules.choose(c, k.split(':', 1)[0], k.split(':', 1)[1], '')   # 0.6.165: ersetzte Wahl zurück
                done += 1
        return done
    targets = twin_targets(root, kind, value)
    for target in targets:
        kids_rules.choose(c, target['kind'], str(target['id']), choice, title)
    return len(targets)


def _episodes_of(root, c, data, source, series_id):
    """Folgen EINER Reihe (ohne Listenprüfung; die macht episodes())."""
    out = []
    if str(series_id).startswith(NUMBERED_PREFIX):
        # 0.6.148: Nummern-Serie aus Filmkacheln – die Folgen sind die (schon geprüften) Filme der Liste
        tile = next(t for t in data.get('series', []) if t['source'] == source and t['series'].get('id') == series_id)
        out = [dict(f) for f in tile.get('films') or []]
        if c is not None and any(_dict(f.get('ref')).get('offer') for f in out):
            try:
                ids = [str(f['ref']['offer']) for f in out if _dict(f.get('ref')).get('offer')]
                import local_titles
                present = local_titles.present_downloads(c)
                here = {r[0] for r in c.execute('SELECT o.id, o.work_id FROM offers o JOIN downloaded_items d ON d.identity=o.work_id '
                                                'WHERE o.id IN (%s)' % ','.join('?' * len(ids)), ids) if r[1] in present}
            except Exception:
                here = set()
            for f in out:
                if _has_file(f) or str(_dict(f.get('ref')).get('offer')) in here:
                    f['local'] = True
    elif source == 'mediatheken':
        import catalog
        paths = episode_paths(c, series_id)
        show = catalog.show_detail(c, series_id, limit=MAX_EPISODES)
        for e in show.get('episodes') or []:
            path = paths.get(e.get('work_id'))
            if path is None or not (e.get('available') or e.get('downloaded')):
                continue
            meta, src = _dict(e.get('metadata')), _dict(e.get('source'))
            title = meta.get('episode_title') or src.get('title') or meta.get('title')
            # 0.6.106: Folgentitel mit heiklen Wörtern („Täter“, „Verhütung“) nur von Kindersendern oder mit Freigabe
            if word_blocked(title) and path not in ('freigabe', 'sender') and str(src.get('channel') or '').strip().lower() not in _kids_channels():
                continue
            offer_id, channel = str(e.get('id') or ''), str(src.get('channel') or '')
            if path == 'sender' and channel.strip().lower() not in _kids_channels():
                twin = kids_offer(c, e.get('work_id'))       # 0.6.113: den KiKA-Zwilling spielen, nicht ZDF/WDR/rbtv
                if not twin:
                    continue
                offer_id, channel = twin
            ep = _episode('mediatheken', {'offer': offer_id}, title, meta.get('season'), meta.get('episode'),
                          meta.get('poster') or _dict(show.get('show')).get('poster'), src.get('duration'))
            if e.get('downloaded') and e.get('file_state') != 'missing':
                ep['local'] = True                                  # 0.6.148: geladene Folge markieren (0.6.152: mit Datei)
            ep['channel'] = channel[:60]                            # 0.6.109: für die Prüfung je Folge sichtbar
            ep['weg'] = path                                        # 0.6.112: Zulassungsweg (episode_paths)
            out.append(ep)
    else:
        import portal_title
        model = portal_title.model(root, source, series_id)
        for e in model.get('episodes') or []:
            if not e.get('playable') or not e.get('id'):
                continue
            if source != 'toggo' and word_blocked(e.get('title')):   # 0.6.109: Pluto „Let's Talk About Sex“
                continue
            ref = {source: e['id']}
            out.append(_episode(source, ref, e.get('title'), e.get('season'), e.get('episode'), e.get('poster'), e.get('duration')))
        if not any('nicht aktualisiert' in str(n) for n in model.get('notes') or []):   # Netzfehler: nichts merken
            try:
                _note_empty_series(c, source, series_id, not any(e['key'] for e in out))
            except Exception:
                pass
    return out


# 0.6.98 (Mac-Prüfung 0.6.91 nicht bestanden: „Politik“, „NACHTCAFÉ“, „heute“, „Aktuelle Kamera“, „Abendschau“
# öffneten Hunderte Folgen mit Nachrichten und Beiträgen über Krankheit und Krieg). Eine Reihe stand schon in 0.6.90
# in der Liste, sobald EIN Werk „Kinder“ trug (Politik 11 von 2.047, heute 16 von 12.005, Abendschau 2 von 432 –
# Genre aus Beschreibung/Beitragstitel, broadcaster.genres); 0.6.91 öffnete dann alle Folgen. Jetzt:
# * Eine ARD/ZDF-Reihe gehört nur hinein, wenn sie selbst eindeutig Kinderprogramm ist: unter den letzten
#   SHOW_SAMPLE Werken sind mindestens SHOW_SHARE der eingeordneten Kinderprogramm (Kinder-Regel oder KiKA/TOGGO/
#   Kinderreihe); Werke ohne Einordnung oder nur mit kinderfreundlichen Kategorien zählen nicht dagegen.
# * Nachrichten-, Talk-, Politik- und Magazinnamen (NOT_KIDS_SHOW) nie, außer der Name sagt Kinder (logo!, KiKA).
# * Je Folge: eine Folge mit Ausschluss-Genre oder mit einer Kategorie außerhalb von KIDS_FRIENDLY (Nachrichten,
#   Talk, Drama, Dokumentation …) erscheint nur, wenn sie selbst Kinderprogramm ist.
SHOW_SHARE = 0.8
SHOW_SAMPLE = 100
KIDS_FRIENDLY = ('Kinder', 'Familie', 'Animation', 'Abenteuer', 'Fantasy', 'Komödie', 'Natur & Tiere',
                 'Wissen & Technik', 'Musik', 'Musical')
NOT_KIDS_SHOW = re.compile(
    r'(?i)\b(?:heute|tagesschau|tagesthemen|nachrichten|news|journal|politik\w*|abendschau|landesschau|aktuelle kamera|'
    r'brisant|frontal|zib|nachtcaf[eé]|3nach9|extra 3|talk\w*|magazin\w*|review|schlager\w*|crisis|maischberger|'
    r'lanz|illner|hart aber fair|presseclub|kontraste|panorama|monitor|plusminus|report|mex|markt|reportage\w*|'
    r'kriminal\w*|aktenzeichen|tatort|polizeiruf|wetter|sportschau|sportstudio)\b')
# 0.6.106: „Kinder“/„Kids“ im Namen hebt die Namenssperre nicht mehr auf (Kinderarmut, Kinderärzte, Kindernachrichten
# kommen nur über ein KiKA-Angebot, das show_is_kids vorher prüft)
KIDS_NAME = re.compile(r'(?i)\bkika\b|logo!|\btivi\b|sendung mit der maus|sandmännchen|checker|toggo')


# 0.6.106 (Mac-Prüfung 0.6.105): Sicherheitsnetz über Titel, Reihen- und Folgentitel. Nur Angebote von Kindersendern
# (KiKA, TOGGO, ZDFtivi) sind ausgenommen, damit „Der Krieg und ich“ von KiKA bleibt.
BAD_WORDS = re.compile(
    r'(?i)porno|\bsex|missbrauch|\bdoping|\btäter|\bkrebs|\bkrieg|\bmord|\bkrimi|verhütung|vergewaltig|\bgewalt|'
    r'\bdrogen|\bsuizid|selbstmord|\bterror|\bnackt|\berotik|\bleiche|\bsterbe|\btöte|\bwaffe|\bamok|prostitu|\bfolter|'
    r'\bhorror|\bzombie|\bmonster|\bkiller|\bblut|lügde|\bgeheimsache|\bcrime|\bprostitution|\bentführ|\bkidnapp')


def word_blocked(title):
    return bool(BAD_WORDS.search(str(title or '')))


def _kids_channels():
    import kids_rules
    return set(kids_rules.ALWAYS_CHANNELS)


def _from_kids_channel(c, tile):
    """Ausnahme von der Wortsperre: Kindersender (Mediatheken: Angebot bzw. Reihe; TOGGO immer) oder Elternfreigabe."""
    if tile.get('source') == 'toggo':
        return True
    if tile.get('source') != 'mediatheken' or c is None:
        return False
    chans = sorted(_kids_channels())
    cond = "lower(trim(json_extract(o.payload,'$.channel'))) IN (%s)" % ','.join('?' * len(chans))
    ref, series = _dict(tile.get('ref')), _dict(tile.get('series'))
    # Elternfreigabe geht vor
    if ref.get('offer') and c.execute("SELECT 1 FROM offers o JOIN kids_choices k ON k.key='work:'||o.work_id AND k.choice='allow' "
                                      "WHERE o.id=?", (ref['offer'],)).fetchone():
        return True
    if series.get('show') and c.execute("SELECT 1 FROM kids_choices WHERE key=? AND choice='allow'", ('show:' + series['show'],)).fetchone():
        return True
    if ref.get('offer'):
        return bool(c.execute('SELECT 1 FROM offers o WHERE o.id=? AND ' + cond, [ref['offer']] + chans).fetchone())
    if series.get('show'):
        return bool(c.execute('SELECT 1 FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1 WHERE w.show_key=? AND '
                              + cond + ' LIMIT 1', [series['show']] + chans).fetchone())
    return False


def block_target(tile):
    """0.6.113: was „Sperren“ in der Elternansicht für eine sichtbare Kachel sperrt – Mediatheken-Film: das Werk,
    Mediatheken-Reihe: die ganze Reihe (wirkt auch auf Abspielen und Nachladen), Plattform: die Kachel."""
    if tile.get('source') == 'mediatheken':
        if (tile.get('series') or {}).get('show'):
            return {'kind': 'show', 'id': tile['series']['show']}
        if tile.get('work'):
            return {'kind': 'work', 'id': tile['work']}
    return {'kind': 'tile', 'id': tile.get('id')}


def _parent_blocks(db, tiles):
    """0.6.113: von den Eltern gesperrte Plattform-Kacheln heraus; jede Kachel trägt ihr Sperrziel (``block``)."""
    for t in tiles:
        t['block'] = block_target(t)
    if db is None:
        return tiles
    import kids_rules
    with db() as c:
        blocked = kids_rules.blocked_tiles(c)
    return [t for t in tiles if t.get('id') not in blocked] if blocked else tiles


def _prefer_kids_offers(db, tiles):
    """0.6.113: Mediatheken-Filme mit KiKA-Zwilling zeigen und spielen das Kindersender-Angebot; jede Kachel nennt den
    Sender ihres Angebots (Prüfung). Ohne Datenbank unverändert."""
    films = [t for t in tiles if t.get('source') == 'mediatheken' and _dict(t.get('ref')).get('offer')]
    if not films or db is None:
        return tiles
    import kids_rules
    with db() as c:
        try:
            ctx = kids_rules.explain_context(c)      # 0.6.114: einmal je Liste, nicht je Film
        except Exception:
            ctx = None
        for t in films:
            row = c.execute("SELECT work_id, json_extract(payload,'$.channel') FROM offers WHERE id=?", (t['ref']['offer'],)).fetchone()
            if not row:
                continue
            t['work'] = row[0]                                       # 0.6.113: Sperrziel der Elternansicht
            t['channel'] = str(row[1] or '')[:60]
            try:
                t['weg'] = kids_rules.explain(c, row[0], ctx) if ctx else None   # 0.6.113: Zulassungsweg (Prüfung)
            except Exception:
                t['weg'] = None
            if t['channel'].strip().lower() in _kids_channels():
                continue
            twin = kids_offer(c, row[0])
            if twin:
                t['ref'] = {'offer': twin[0]}
                t['key'] = watch_key(t['ref'])
                t['channel'] = twin[1][:60]
    return tiles


def _playable_films(db, tiles):
    """0.6.132 (Björn 25.11.2026: „in der Kinderecke waren gestern einige Märchen nicht mehr abspielbar, auch wenn sie
    noch in der Übersicht waren“): die Filmkacheln kommen aus dem gemeinsamen Index, abgespielt wird nach dem
    aktuellen Stand der Datenbank (/api/kids-play → offer_allowed, streaming.resolve). Ein Mediatheken-Film, dessen
    Angebot nicht mehr aktiv ist (ohne lokale Kopie) oder den work_allowed inzwischen ablehnt (Werk umgestuft, Genre
    geheilt, Sperrwort, Angebot gelöscht), erscheint nicht mehr. Ereignis kids_tiles_unplayable nennt Titel und Grund."""
    films = [t for t in tiles if t.get('source') == 'mediatheken' and _dict(t.get('ref')).get('offer')]
    if not films or db is None:
        return tiles
    drop = {}
    try:
        import catalog
        with db() as c:
            clause = catalog.category_clause(c, CATEGORY)
            for t in films:
                offer = str(t['ref']['offer'])
                row = c.execute('SELECT active FROM offers WHERE id=?', (offer,)).fetchone()
                if not row:
                    drop[t['id']] = (t, 'Angebot fehlt')
                elif not row[0] and not t.get('downloaded'):
                    drop[t['id']] = (t, 'Angebot nicht mehr aktiv')
                elif not offer_allowed(c, offer, clause):
                    drop[t['id']] = (t, 'nicht mehr zugelassen')
    except Exception:
        return tiles                   # Prüfung gescheitert: Liste unverändert, nie leer
    if not drop:
        return tiles
    try:
        import diagnostics
        reasons = {}
        for _, why in drop.values():
            reasons[why] = reasons.get(why, 0) + 1
        diagnostics.event('kids_tiles_unplayable', movies=len(drop), reasons=reasons,
                          titles=['%s [%s]' % (t.get('title'), why) for t, why in list(drop.values())[:20]])
    except Exception:
        pass
    return [t for t in tiles if t['id'] not in drop]


def _word_safe(db, tiles):
    """Titel mit heiklen Wörtern (BAD_WORDS) heraus, außer vom Kindersender."""
    hits = [t for t in tiles if word_blocked(t.get('title'))]
    if not hits:
        return tiles
    if db is None:
        drop = {t['id'] for t in hits if t.get('source') != 'toggo'}
    else:
        with db() as c:
            drop = {t['id'] for t in hits if not _from_kids_channel(c, t)}
    return [t for t in tiles if t['id'] not in drop]


def show_name_blocked(title):
    title = str(title or '')
    return bool(NOT_KIDS_SHOW.search(title)) and not KIDS_NAME.search(title)


# MATERIALIZED erst ab SQLite 3.35 (ältere NAS-Pythons): dort ohne Schlüsselwort, Ergebnis gleich
_MATERIALIZED = 'MATERIALIZED ' if sqlite3.sqlite_version_info >= (3, 35) else ''


def _work_query(c):
    """Abfrage je Reihe vorbereiten (Kategorie-Etiketten und Kinderreihen einmal lesen, nicht je Reihe)."""
    import catalog
    import categories
    kids, kids_args = catalog.category_clause(c, CATEGORY)
    sig, sig_args = catalog.kids_signal_clause(c)
    labels = catalog.category_labels(c)
    bad = [r for name in categories.NOT_FOR_KIDS for r in labels.get(name) or []]
    bad_sql = ('EXISTS(SELECT 1 FROM work_genres b WHERE b.work_id=w.id AND b.genre IN (%s))' % ','.join('?' * len(bad))) if bad else '0'
    import kids_rules
    live, live_args = kids_rules.live_clause()
    # 0.6.109: Livestreams zählen nie als Kinderprogramm (auch nicht „KiKA Livestream“) und fallen immer heraus
    chans = list(kids_rules.ALWAYS_CHANNELS)
    sender = ("EXISTS(SELECT 1 FROM offers k WHERE k.work_id=w.id AND k.active=1 "
              "AND lower(trim(json_extract(k.payload,'$.channel'))) IN (%s))" % ','.join('?' * len(chans)))
    # 0.6.168 (Mac-Prüfung 0.6.167: kids_shows weiter 7,08 s): Livestream- und Ausschluss-Prüfung je Werk EINMAL
    # (vorher 4× bzw. 2× je Werk); Reihe und Grenze als ?1/?2 vorn. Synthetisch 300 Reihen/15.245 Werke 1,20 → 0,88 s.
    sql = ("WITH p(show, lim) AS (SELECT ?1, ?2), "
           "f AS %s(SELECT w.id AS id, w.rowid AS r, %s AS live, %s AS bad FROM works w, p WHERE w.show_key=p.show) "
           "SELECT f.id, (NOT f.live AND ((%s) OR ((%s) AND NOT f.bad))) AS kids, (f.live OR f.bad) AS bad, "
           "(SELECT group_concat(g.genre, char(31)) FROM work_genres g WHERE g.work_id=w.id) AS genres, "
           "(NOT f.live AND %s) AS sender, f.live AS live FROM f JOIN works w ON w.id=f.id "
           "ORDER BY f.r DESC LIMIT (SELECT lim FROM p)" % (_MATERIALIZED, live, bad_sql, kids, sig, sender))
    return sql, list(live_args) + bad + list(kids_args) + list(sig_args) + chans, {}


def _work_rows(c, show_key, limit=None, query=None):
    """[(work_id, kids, against)] je Werk der Reihe (neueste zuerst)."""
    return [r[:3] for r in _work_facts(c, show_key, limit, query)]


def _work_facts(c, show_key, limit=None, query=None):
    """[(work_id, kids, against, sender, live)] je Werk der Reihe (neueste zuerst); sender = eigenes Angebot vom
    Kindersender (nicht Livestream)."""
    sql, args, names_of = query or _work_query(c)
    if query is not None:
        # 0.6.167: dieselbe Reihe einmal je Aufbau lesen. 0.6.168-Messung am Mac: facts 3,43 s für 40.184 Werke –
        # die Stichprobe (show_basis) liest daher nur noch ihre SHOW_SAMPLE Werke, nicht die ganze Reihe
        full = names_of.get(('facts', show_key))
        if full is not None:
            return full[:limit] if limit else list(full)
        if limit:
            part = names_of.get(('facts', show_key, limit))
            if part is None:
                part = names_of[('facts', show_key, limit)] = _read_facts(c, sql, args, names_of, show_key, limit)
            return list(part)
        full = names_of[('facts', show_key)] = _read_facts(c, sql, args, names_of, show_key, None)
        return list(full)
    return _read_facts(c, sql, args, names_of, show_key, limit)


def _read_facts(c, sql, args, names_of, show_key, limit):
    import categories
    began = time.monotonic()
    out = []
    friendly = set(KIDS_FRIENDLY)
    for wid, is_kids, is_bad, genres, sender, live in c.execute(sql, [show_key, int(limit or -1)] + list(args)):
        names = set()
        for raw in (genres or '').split('\x1f'):
            if raw:
                if raw not in names_of:
                    names_of[raw] = set(categories.of_label(raw))
                names |= names_of[raw]
        # „kids“ folgt der Kinder-Regel (catalog.category_clause): 0.6.99 lässt KiKA/TOGGO und Elternfreigaben
        # auch neben einem Ausschluss-Genre zu, sonst schließt die Regel es selbst aus
        against = not is_kids and (bool(is_bad) or bool(names - friendly))
        out.append((wid, bool(is_kids), against, bool(sender), bool(live)))
    _part('facts', began)
    names_of[('read', show_key)] = names_of.get(('read', show_key), 0) + len(out)   # 0.6.169: gelesene Werke
    return out


def show_basis(c, show_key, title='', query=None):
    """Warum eine Mediatheken-Reihe in der Kinderecke steht – oder None.

    0.6.109 (Mac-Prüfung 0.6.106: „Livestream“, „WUMMS“, „Sportschau“, „POV · Deine Geschichte zählt“, „Young Crime“,
    „#Ukraine · Mein Land im Krieg“ standen mit ALLEN Folgen drin, weil einzelne Angebote von KiKA kamen). Der
    Kindersender gilt je Folge, nicht je Reihe:
    * 'freigabe': von den Eltern freigegeben – alle Folgen außer Ausschluss-Genres und Sperren.
    * 'reihe': bekannte Kinderreihe (categories.KNOWN_KIDS_SERIES im Reihennamen oder im Thema eines Angebots) –
      Folgen wie bisher (Ausschluss-Genres und fremde Kategorien heraus).
    * Nachrichten-/Sportnamen (NOT_KIDS_SHOW) sonst nie.
    * 'anteil': mindestens SHOW_SHARE der eingeordneten letzten Werke sind Kinderprogramm (0.6.98) – Folgen wie 'reihe'.
    * 'gemischt': sonst nur, wenn Folgen ein eigenes Angebot vom Kindersender haben, und dann NUR die selbst
      zugelassenen Folgen (Young Crime: 24 KiKA, 34 ZDF)."""
    import catalog
    import kids_rules
    if kids_rules.show_allowed(c, show_key):
        return 'freigabe'
    title = title or _show_title(c, show_key)
    if catalog.KIDS_TOPIC.search(str(title or '')) or _curated_topic(c, show_key, query[2] if query else None):
        return 'reihe'
    if show_name_blocked(title):
        return None
    if youth_show(title):
        # 0.6.112: Jugend-/Reportageformate (Young Crime, POV, ECHT) nur mit Folgen vom Kindersender, und dann nur diese
        return 'jugend' if _kids_channel_works(c, show_key, mixed=False) else None
    rows = _work_rows(c, show_key, SHOW_SAMPLE, query)
    kids = sum(1 for _, k, _ in rows if k)
    against = sum(1 for _, k, a in rows if a and not k)
    if not kids:
        return None
    if _kids_channel_works(c, show_key):
        # Kindersender und andere Sender in einer Reihe (WUMMS: 2 KiKA, 174 ARD/funk ohne Genre): nur die eigenen
        # Kinder-Folgen, auch wenn der Anteil unter den eingeordneten hoch aussieht
        return 'gemischt'
    if kids >= SHOW_SHARE * (kids + against):
        return 'anteil'               # 0.6.98: die Reihe ist selbst Kinderprogramm (≥ 80 % der eingeordneten)
    return None


def _kids_channel_works(c, show_key, mixed=True):
    """Hat die Reihe Folgen vom Kindersender UND (mixed) Folgen ohne Kindersender-Angebot (gemischte Reihe)?"""
    import kids_rules
    began = time.monotonic()
    live, live_args = kids_rules.live_clause()
    chans = list(kids_rules.ALWAYS_CHANNELS)
    on_kids = ("EXISTS(SELECT 1 FROM offers k WHERE k.work_id=w.id AND k.active=1 "
               "AND lower(trim(json_extract(k.payload,'$.channel'))) IN (%s))" % ','.join('?' * len(chans)))
    has = lambda neg: c.execute("SELECT 1 FROM works w WHERE w.show_key=? AND %s%s AND NOT %s LIMIT 1" % (neg, on_kids, live),
                                [show_key] + chans + live_args).fetchone()
    try:
        return bool(has('') and (has('NOT ') or not mixed))
    finally:
        _part('channels', began)


def _curated_topic(c, show_key, memo=None):
    import catalog
    topics = catalog.kids_topics(c)
    if not topics:
        return False
    if memo is not None:
        # 0.6.167 (Mac-Prüfung 0.6.165: Reihenprüfung 6,7 s von 13,7 s): einmal je Aufbau alle Reihen mit Kinder-Thema
        # lesen statt je Reihe eine Abfrage mit bis zu 5.000 Themen als Parameter
        key = ('curated_shows', len(topics))
        if key not in memo:
            memo[key] = {r[0] for r in c.execute(
                "SELECT DISTINCT w.show_key FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1 "
                "WHERE w.show_key IS NOT NULL AND json_extract(o.payload,'$.topic') IN (SELECT value FROM json_each(?))",
                (json.dumps(list(topics)),))}
        return show_key in memo[key]
    return bool(c.execute("SELECT 1 FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1 WHERE w.show_key=? "
                          "AND json_extract(o.payload,'$.topic') IN (%s) LIMIT 1" % ','.join('?' * len(topics)),
                          [show_key] + list(topics)).fetchone())


def show_is_kids(c, show_key, title='', query=None):
    """Gehört die ARD/ZDF-Reihe in die Kinderecke? (show_basis; Elternfreigabe/-sperre gehen vor)"""
    return show_basis(c, show_key, title, query) is not None


def _kids_shows(db, tiles, timings=None, root=None):
    """Nur Reihen der Mediatheken behalten, die selbst Kinderprogramm sind (eine Verbindung für alle)."""
    shows = [t for t in tiles if t.get('source') == 'mediatheken' and (t.get('series') or {}).get('show')]
    if not shows or db is None:
        return tiles
    # 0.6.168 (Mac-Prüfung 0.6.167: kids_shows 7,08 s, Optimierung wirkte nicht): Teilzeiten messen statt raten –
    # query/facts/channels/basis/episodes und die langsamsten Reihen gehen mit kids_shelf_refreshed in steps
    parts = {'query': 0.0, 'facts': 0.0, 'channels': 0.0, 'basis': 0.0, 'episodes': 0.0}
    printing = 0.0
    slow = []
    reused = 0
    _PARTS[0] = parts
    try:
        with db() as c:
            began = time.monotonic()
            query = _work_query(c)
            parts['query'] = time.monotonic() - began
            memo = _show_memo(db)
            # 0.6.211 (BEFUND-06210: Aufbau nach Neustart 10–14 s, reused 0): Ergebnis je Reihe überlebt den Neustart, solange
            # Regeln, Altersgrenze, Wahl der Eltern und die Reihe selbst gleich sind
            signature = _memo_signature(c, query) if root else None
            if root and not memo['shows'] and not memo.get('loaded'):
                memo['shows'].update(_load_memo(root, signature))
            memo['loaded'] = True
            began = time.monotonic()
            prints = _show_prints(c, [t['series']['show'] for t in shows])
            printing = time.monotonic() - began
            for k, v in memo['curated'].items():     # Kinder-Themen aller Reihen: einmal je Merkzeit statt je Aufbau
                query[2].setdefault(k, v)
            drop = set()
            for t in shows:
                started = time.monotonic()
                show = t['series']['show']
                mark = (prints.get(show), t.get('title'))
                known = memo['shows'].get(show)
                if known and known[0] == mark:
                    basis, ok = known[1], known[2]
                    reused += 1
                    middle = time.monotonic()
                else:
                    basis = show_basis(c, show, t.get('title'), query)
                    middle = time.monotonic()
                    parts['basis'] += middle - started
                    ok = basis is not None and _has_episode(c, show, basis, query)
                    memo['shows'][show] = (mark, basis, ok)
                # 0.6.112 (Mac-Prüfung 0.6.109: „#Ukraine · Mein Land im Krieg“ mit 0 Folgen): ohne eine zulässige,
                # abspielbare Folge keine Kachel
                if not ok:
                    drop.add(t['id'])
                    # 0.6.166 (Mac-Prüfung 0.6.165: Heidi nach Zurücknehmen weg): Grund je weggelassener Reihe
                    DROPPED[t['id']] = 'keine_zulassung' if basis is None else 'keine_folge:' + basis
                    DROPPED_TITLES[t['id']] = _title_key(t.get('title'))
                else:
                    t['basis'] = basis
                    DROPPED.pop(t['id'], None)
                done = time.monotonic()
                parts['episodes'] += done - middle
                works = query[2].get(('read', t['series']['show']), 0)
                slow.append((done - started, str(t.get('title') or '')[:40], works))
            for k, v in query[2].items():
                if isinstance(k, tuple) and k and k[0] == 'curated_shows':
                    memo['curated'][k] = v
            if root and reused < len(shows):
                _save_memo(root, signature, memo['shows'])
    finally:
        _PARTS[0] = None
    if timings is not None:
        # basis/episodes enthalten facts und channels (dort mitgezählt)
        timings['kids_shows_parts'] = {k: round(v, 2) for k, v in parts.items()}
        timings['kids_shows_count'] = len(shows)
        timings['kids_shows_reused'] = reused
        timings['kids_shows_fingerprint'] = round(printing, 3)
        timings['kids_shows_works'] = sum(w for _, _, w in slow)
        timings['kids_shows_slowest'] = ['%s|%d|%.2f' % (title, works, sec) for sec, title, works in
                                         sorted(slow, reverse=True)[:5]]
    return [t for t in tiles if t['id'] not in drop]


# 0.6.176 (Diagnose Pro 29.11.2026, K1: kids_shows 4,6–12,1 s je Aufbau, „4 1/2 Freunde“ 1–2 s – die erste Reihe, die die
# Kinder-Themen aller Reihen liest): Ergebnis je Reihe gemerkt, solange sich ihre Werke, aktiven Angebote und Genres
# nicht ändern (eine Abfrage für alle Reihen); die Kinder-Themen einmal je Merkzeit. Sperren/Freigaben/Altersgrenze
# (invalidate) und spätestens SHOW_MEMO_TTL leeren das Gedächtnis.
# 0.6.179 (Mac-Prüfung 0.6.176: alle 15 min voller Aufbau 10,5 s, kids_shows 5 s ohne Wiederverwendung): das Gedächtnis
# hängt am Fingerabdruck jeder Reihe; die Merkzeit fällt nicht mehr mit KEEP_MAX zusammen.
SHOW_MEMO_TTL = 60 * 60.0
_SHOW_MEMO = {}   # db -> {'at', 'gen', 'shows': {show_key: (marke, basis, ok)}, 'curated': {...}}


_MEMO_GEN = [0]   # 0.6.211: wie _GEN, aber ohne „lokal_neu“ (lokale Dateien ändern keine Mediatheken-Reihe)
MEMO_FILE = 'kids_show_memo.json'
MEMO_FILE_MAX_AGE = 24 * 3600.0


def _show_memo(db):
    now = time.monotonic()
    with _LOCK:
        memo = _SHOW_MEMO.get(db)
        if not memo or memo['gen'] != _MEMO_GEN[0] or now - memo['at'] > SHOW_MEMO_TTL:
            memo = _SHOW_MEMO[db] = {'at': now, 'gen': _MEMO_GEN[0], 'shows': {}, 'curated': {},
                                     'loaded': bool(memo)}   # nach Ablauf/Regeländerung nicht erneut von der Platte
            while len(_SHOW_MEMO) > 4:
                _SHOW_MEMO.pop(next(iter(_SHOW_MEMO)))
        return memo


def _memo_signature(c, query):
    """Alles außer der Reihe selbst, wovon das Ergebnis je Reihe abhängt: Programmstand, Abfrage (Kategorien, Kinder-Signale,
    Ausschlüsse), Altersgrenze, Live-Schalter, Wahl der Eltern, Altersangaben, leere/unspielbare Reihen, Kinder-Themen."""
    import hashlib
    import catalog
    import kids_rules
    import version
    parts = [version.VERSION, query[0], json.dumps(query[1], default=str)]
    try:
        parts.append(json.dumps([kids_rules.max_age(c), kids_rules.live_enabled(c)]))
        for sql in ("SELECT key,choice FROM kids_choices ORDER BY key",
                    "SELECT COUNT(*),TOTAL(age),TOTAL(checked>0),MAX(rowid) FROM reference_ages",
                    "SELECT COUNT(*),TOTAL(checked),MAX(rowid) FROM kids_empty_series",
                    "SELECT COUNT(*),TOTAL(checked),MAX(rowid) FROM kids_unplayable"):
            parts.append(json.dumps([tuple(r) for r in c.execute(sql).fetchall()], default=str))   # Row-Objekte nie per str()
        parts.append(json.dumps(sorted(catalog.kids_topics(c))))
    except Exception:
        return None
    return hashlib.sha1('\x1f'.join(parts).encode('utf-8')).hexdigest()


def _load_memo(root, signature):
    _MEMO_ROOTS.add(str(root))   # auch eine nur gelesene Datei verwirft invalidate()
    if not signature:
        return {}
    try:
        path = Path(root) / MEMO_FILE
        if time.time() - path.stat().st_mtime > MEMO_FILE_MAX_AGE:
            return {}
        data = json.loads(path.read_text(encoding='utf-8'))
        if data.get('signature') != signature:
            return {}
        return {show: ((tuple(mark[0]) if isinstance(mark[0], list) else mark[0], mark[1]), basis, bool(ok))
                for show, (mark, basis, ok) in data.get('shows', {}).items()}
    except Exception:
        return {}


def _save_memo(root, signature, shows):
    if not signature:
        return
    _MEMO_ROOTS.add(str(root))
    try:
        path = Path(root) / MEMO_FILE
        tmp = path.with_name(path.name + '.tmp')
        tmp.write_text(json.dumps({'signature': signature, 'shows': {k: [list(v[0]), v[1], v[2]] for k, v in shows.items()}},
                                  default=list), encoding='utf-8')
        os.replace(tmp, path)
    except Exception:
        pass


def _show_prints(c, shows):
    """{show_key: (Werke, höchste rowid, aktive Angebote, Genres)} – ändert sich, sobald sich eine Reihe ändert."""
    if not shows:
        return {}
    try:
        return {r[0]: tuple(r[1:]) for r in c.execute(
            "SELECT w.show_key, COUNT(*), MAX(w.rowid), "
            "TOTAL((SELECT COUNT(*) FROM offers o WHERE o.work_id=w.id AND o.active=1)), "
            "TOTAL((SELECT COUNT(*) FROM work_genres g WHERE g.work_id=w.id)), "
            "TOTAL(length(w.title)), group_concat(DISTINCT w.kind) "
            "FROM works w WHERE w.show_key IN (SELECT value FROM json_each(?)) GROUP BY w.show_key",
            (json.dumps(sorted(set(shows))),))}
    except Exception:
        return {}


_MEMO_ROOTS = set()


def _drop_memo_files():
    for root in list(_MEMO_ROOTS):
        try:
            (Path(root) / MEMO_FILE).unlink()
        except OSError:
            pass


_PARTS = [None]   # 0.6.168: Teilzeiten des laufenden _kids_shows (None = nicht messen)


def _part(name, began):
    parts = _PARTS[0]
    if parts is not None:
        parts[name] = parts.get(name, 0.0) + time.monotonic() - began


DROPPED = {}   # 0.6.166: Kachel-Kennung -> Grund, aus dem letzten Aufbau (kids_list_changed)
DROPPED_TITLES = {}   # Kachel-Kennung -> Titelschlüssel
UNDONE = set()   # 0.6.166: Titelschlüssel zurückgenommener Sperren; der nächste fertige Aufbau meldet, ob sie wieder da sind


def _report_undone(value):
    """Nach „Zurücknehmen“: ist die Reihe wieder in der Liste, sonst warum nicht (Diagnose kids_undo_result)."""
    if not UNDONE or value.get('pending'):
        return
    wanted = set(UNDONE)
    UNDONE.clear()
    tiles = value.get('movies', []) + value.get('series', [])
    ids = {t.get('id') for t in tiles}
    ids |= {'%s:%s' % (x.get('source'), (x.get('series') or {}).get('show') or (x.get('series') or {}).get('id'))
            for t in tiles for x in t.get('twins') or []}
    try:
        import diagnostics
        for k, tile in sorted(wanted):
            same = sorted(t.get('id') for t in tiles if _title_key(t.get('title')) == k)
            back = tile in ids if tile else bool(same)
            reasons = sorted('%s=%s' % (i, DROPPED[i]) for i, tk in DROPPED_TITLES.items() if tk == k and i in DROPPED)
            diagnostics.event('kids_undo_result', title=k[:80], tile=tile, back=back, same_title=same[:6],
                              reasons=[] if back else (reasons[:6] or ['nicht_im_katalog']))
    except Exception:
        pass


# 0.6.112 (Mac-Prüfung 0.6.109: Young Crime zeigte 5 ZDF-Folgen, POV eine WDR-Folge „Rechtsextremismus unter
# Jugendlichen“): Jugend- und Reportageformate sind kein Kinderprogramm. Nur Folgen vom Kindersender oder mit
# Elternfreigabe; der Rest steht auf der Warteliste.
YOUTH_SHOW = re.compile(r'(?i)young crime|\bpov\b|deine geschichte zählt|\becht\b|\bjugend\w*|\bteens?\b|\bdrunter & drüber\b')


def youth_show(title):
    return bool(YOUTH_SHOW.search(str(title or '')))


_PATHS = {}   # 0.6.113: (Verbindung, Datenstand, Reihe) -> Wege; Nachladen fragt work_allowed je Folge (132 × ≈ 45 ms)


def _data_key(c):
    """Ändert sich mit jedem Schreiben (eigene Verbindung: total_changes, andere: PRAGMA data_version)."""
    try:
        path = c.execute('PRAGMA database_list').fetchone()[2] or ''
        if not path:
            return None            # :memory: – nie zwischenspeichern
        return (path, id(c), c.execute('PRAGMA data_version').fetchone()[0], c.total_changes, _GEN[0])
    except Exception:
        return None


def episode_paths(c, show_key, basis=None, query=None):
    """Weg je Folge (siehe _episode_paths); gleicher Datenstand derselben Verbindung wird nicht neu berechnet."""
    key = _data_key(c)
    if key is not None and basis is None:
        hit = _PATHS.get((key, show_key))
        if hit is not None:
            return hit
    value = _episode_paths(c, show_key, basis, query)
    if key is not None and basis is None:
        if len(_PATHS) > 256:
            _PATHS.clear()
        _PATHS[(key, show_key)] = value
    return value


def _episode_paths(c, show_key, basis=None, query=None):
    """{work_id: Weg oder None} je Folge einer Mediatheken-Reihe – EINE Entscheidung für Folgenliste, kids-play,
    Nachladen und Prüfung. Wege: 'freigabe' (Eltern), 'sender' (eigenes Angebot vom Kindersender), 'reihe' (bekannte
    Kinderreihe bzw. freigegebene Reihe), 'regel' (Kinder-Regel je Werk: Referenz-Genre, Familie + FSK, Kinderreihe im
    Thema), 'anteil' (Reihe zu ≥ 80 % Kinderprogramm, Folge selbst noch nicht eingeordnet). None = nicht zulässig.

    * Livestreams und gesperrte Folgen/Reihen: nie.
    * 'jugend' (Young Crime, POV, ECHT): nur 'sender'/'freigabe'.
    * 'gemischt' (Kindersender + andere Sender): 'sender', 'regel', 'freigabe'.
    * 'anteil': dazu nicht eingeordnete Folgen ohne fremde Kategorie ('anteil').
    * 'reihe'/'freigabe': jede Folge ohne Ausschluss-Genre/fremde Kategorie."""
    import kids_rules
    query = query or _work_query(c)        # 0.6.114: _kids_shows reicht die Abfrage durch (einmal je Liste)
    facts = _work_facts(c, show_key, None, query)
    blocked = kids_rules.blocked_works(c, show_key)
    if basis is None and blocked is not None:
        basis = show_basis(c, show_key, _show_title(c, show_key), query)
    if blocked is None or basis is None:
        return {f[0]: None for f in facts}
    allowed = _allowed_works(c, show_key)
    return {f[0]: _path(f, blocked, allowed, basis) for f in facts}


def _allowed_works(c, show_key):
    return {r[0] for r in c.execute("SELECT substr(k.key,6) FROM kids_choices k JOIN works w ON w.id=substr(k.key,6) "
                                    "WHERE k.choice='allow' AND k.key LIKE 'work:%' AND w.show_key=?", (show_key,))}


def _path(fact, blocked, allowed, basis):
    """Weg EINER Folge (siehe _episode_paths)."""
    wid, kids, against, sender, live = fact
    if live or wid in blocked:
        return None
    if wid in allowed:
        return 'freigabe'
    if sender:
        return 'sender'
    if basis == 'jugend':
        return None
    if kids:
        return 'regel'
    if basis in ('reihe', 'freigabe') and not against:
        return basis
    if basis == 'anteil' and not against:
        return 'anteil'
    return None


def _has_episode(c, show_key, basis, query=None):
    """Mindestens eine zulässige Folge mit aktivem Angebot, deren Titel nicht gesperrt ist (außer Kindersender/Freigabe).

    0.6.169 (Mac-Messung 0.6.168: facts 3,43 s, logo! 3.631 Werke): nicht mehr alle Folgen bewerten, sondern die
    neuesten in Stücken von HAS_EPISODE_CHUNK, bis eine passt – gleiche Antwort, meist nach dem ersten Stück."""
    import kids_rules
    if basis is None:
        return False
    blocked = kids_rules.blocked_works(c, show_key)
    if blocked is None:
        return False
    allowed = _allowed_works(c, show_key)
    sql, args, names_of = query or _work_query(c)
    full = names_of.get(('facts', show_key))
    chans = _kids_channels()
    offset, limit = 0, HAS_EPISODE_CHUNK
    while True:
        if full is not None:
            facts = full[offset:limit]
        else:
            # je Stück die vierfache Menge lesen (100, 400, 1.600 …), damit große Reihen nicht quadratisch kosten
            read = _work_facts(c, show_key, limit, (sql, args, names_of))
            facts = read[offset:]
        if not facts:
            return False
        paths = {f[0]: _path(f, blocked, allowed, basis) for f in facts}
        # Folgen vom Kindersender oder mit Freigabe: Sperrwörter gelten dort nicht (wie episodes/work_allowed)
        if any(p in ('freigabe', 'sender') and _active(c, wid) for wid, p in paths.items()):
            return True
        ok = [wid for wid, path in paths.items() if path]
        if ok:
            for wid, title, otitle, ch in c.execute(
                    "SELECT w.id, w.title, json_extract(o.payload,'$.title'), lower(trim(json_extract(o.payload,'$.channel'))) "
                    "FROM works w JOIN offers o ON o.work_id=w.id AND o.active=1 WHERE w.id IN (%s)" % ','.join('?' * len(ok)), ok):
                if ch in chans or not word_blocked(otitle):
                    return True
        if offset + len(facts) < limit:
            return False
        offset, limit = limit, limit * 4
        HAS_EPISODE_CHUNK_GROWTH[0] += 1


HAS_EPISODE_CHUNK = 100
HAS_EPISODE_CHUNK_GROWTH = [0]   # Diagnose/Test: wie oft ein weiteres Stück nötig war


def _active(c, wid):
    return bool(c.execute('SELECT 1 FROM offers WHERE work_id=? AND active=1 LIMIT 1', (wid,)).fetchone())


def excluded_works(c, show_key):
    """Folgen einer Reihe, die nicht in die Kinderecke gehören (episode_paths ohne Weg)."""
    return {wid for wid, path in episode_paths(c, show_key).items() if path is None}


def _live_works(c, show_key):
    import kids_rules
    live, args = kids_rules.live_clause()
    return {r[0] for r in c.execute('SELECT w.id FROM works w WHERE w.show_key=? AND ' + live, [show_key] + args)}


def _show_title(c, show_key):
    row = c.execute('SELECT title FROM works WHERE show_key=? ORDER BY rowid DESC LIMIT 1', (show_key,)).fetchone()
    return row[0] if row else ''


def _episode(source, ref, title, season, episode, poster, duration):
    def num(v, hi):
        return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= hi else None
    season, episode = num(season, 999), num(episode, 9999)
    label = str(title or 'Folge')[:200]
    return {'source': source, 'ref': ref, 'key': watch_key(ref), 'title': label, 'season': season, 'episode': episode,
            'poster': _https(poster), 'duration': _seconds(duration)}


def with_progress(data, marks):
    """Kopie der Liste mit Abspielstand (Weiterschauen) je Film."""
    out = {'pending': data.get('pending', False), 'groups': data.get('groups') or [], 'renewing': bool(data.get('renewing')),
           'stamp': data.get('stamp'), 'built': data.get('built')}          # 0.6.115: Stempel für die Prüfung
    for view in ('movies', 'series'):
        rows = []
        for t in data.get(view) or []:
            t = dict(t)
            t.pop('films', None)          # 0.6.148: Folgen der Nummern-Serie liefert /api/kids-episodes
            # 0.6.149: der große Player merkt ARD/ZDF-Filme unter der Werk-Kennung – dort Angefangenes zählt hier auch
            mark = marks.get(t.get('key') or '') or (marks.get(str(t['work'])) if t.get('work') else None) or {}
            t['done'] = bool(mark.get('done'))
            t['pos'] = 0 if t['done'] else (mark.get('pos') or 0)
            t['progress'] = round(min(1, t['pos'] / t['duration']), 3) if t.get('duration') and t['pos'] else 0
            rows.append(t)
        out[view] = rows
    return out
