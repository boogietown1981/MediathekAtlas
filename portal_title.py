"""One title page for every film portal (0.5.42).

Björn (12.11.2026): the details of Netzkino, Pluto TV and JustWatch TV looked different and the
JustWatch dialog was broken; "egal bei welcher Plattform durchgängig … die spezifischen
Informationen je Anbieter nicht verlieren … Backend und Frontend gleich". The catalogue and the
platform tabs therefore open the same title page as the Mediathek works (web/titleview.js hero:
poster, facts line with ★ rating, actions, overview, info list, cast). This module turns the three
detail sources into one model:

* common fields: kind, title, year, duration, age rating, categories (portal_reference), rating,
  description, poster, cast/directors/writers (portal facts first, then the reference report);
* ``provider_facts``: everything only that portal publishes (its genres/categories, access notes,
  original title, live-channel number, links …), shown in the section "Angaben von <Anbieter>";
* ``reference``: the IMDb/TVDB/TMDB/OMDb/Wikidata report (same for all sources);
* ``offline``/``playable``: what the page may offer (30 days offline, player, official page).
"""
from __future__ import annotations

import re

import categories

PROVIDERS = {'lokal': 'Lokales Archiv', 'netzkino': 'Netzkino', 'pluto': 'Pluto TV', 'justwatch': 'JustWatch TV', 'rakuten': 'Rakuten TV', 'youtube': 'YouTube', 'joyn': 'Joyn', 'toggo': 'TOGGO', 'crunchyroll': 'Crunchyroll', 'plex': 'Plex', 'servustv': 'ServusTV', 'redbulltv': 'Red Bull TV', 'dmax': 'DMAX & TLC', 'filmfriend': 'filmfriend', 'dailyme': 'dailyme TV', 'rtlplus': 'RTL+'}
OFFLINE_DAYS = 30
KIND_LABEL = {'movie': 'Film', 'series': 'Serie', 'episode': 'Folge', 'channel': 'Live-Sender'}


def _names(value, limit=24):
    out = []
    for v in value or []:
        name = v.get('name') if isinstance(v, dict) else v
        name = ' '.join(str(name or '').split())
        if name and name not in out:
            out.append(name)
    return out[:limit]


def _text(value, limit=4000):
    return ' '.join(str(value or '').split())[:limit]


def _https(url):
    url = str(url or '')
    return url if url.startswith('https://') else ''


def _year(value):
    try:
        year = int(value)
    except (TypeError, ValueError):
        return None
    return year if 1880 <= year <= 2100 else None


def _cast_ref(report):
    import portal_reference
    sel = portal_reference.selected(report)
    if not sel:
        return None
    meta = (report or {}).get('metadata') or {}
    return {'provider': sel.get('provider') or '', 'reference_id': str(sel.get('reference_id') or '')[:40],
            'imdb_id': str(meta.get('imdb_id') or '')[:20]}


# 0.6.45: providers whose titles play only in their own (DRM) player. A missing ``playable`` field in a row
# used to count as playable, and the click then ended in "Der Player ist nicht geladen".
PROVIDER_PLAYER_ONLY = frozenset({'joyn', 'rtlplus', 'crunchyroll', 'filmfriend', 'dailyme'})


def _base(source, item_id, report):
    import portal_reference
    meta = (report or {}).get('metadata') or {}
    return {'source': source, 'provider': PROVIDERS[source], 'id': item_id, 'kind': 'movie', 'title': '',
            'series': None, 'season': None, 'episode': None, 'year': None, 'duration': None, 'age_rating': '',
            'description': '', 'poster': '', 'fanart': _https(meta.get('backdrop')),
            'categories': [], 'rating': portal_reference.rating(report),
            'cast': _names(meta.get('cast')), 'directors': _names(meta.get('directors')),
            'writers': _names(meta.get('writers')), 'country': _text(meta.get('country'), 80),
            'language': _text(meta.get('original_language'), 80), 'original_title': _text(meta.get('original_title'), 200),
            'provider_facts': [], 'reference': report or {'status': 'unchecked'},
            # 0.5.80: the reference identity lets the title page fetch cast photos (cast_photos.py).
            'cast_ref': _cast_ref(report),
            'playable': False, 'web_url': '', 'offline': {'allowed': False, 'days': OFFLINE_DAYS},
            'notes': []}


def _fill_from_reference(model, report):
    meta = (report or {}).get('metadata') or {}
    if not model['description']:
        model['description'] = _text(meta.get('description'))
    if not model['poster']:
        model['poster'] = _https(meta.get('poster'))
    if not model['year']:
        model['year'] = _year(meta.get('year'))
    if not model['duration'] and isinstance(meta.get('duration_seconds'), (int, float)):
        model['duration'] = int(meta['duration_seconds'])


def _portal(root, source, item_id):
    import portal_reference
    mod = __import__(source)
    data = mod.item(root, item_id)
    it, parent, report = data.get('item') or {}, data.get('series'), data.get('reference') or {}
    m = _base(source, item_id, report)
    m['_row'] = {k: it.get(k) for k in ('id', 'title', 'raw_title', 'language', 'languages') if it.get(k) is not None}
    m.update(kind=it.get('kind') or 'movie', title=_text(it.get('title'), 200), year=_year(it.get('year')),
             duration=it.get('duration') or None, age_rating=_text(it.get('rating'), 20),
             description=_text(it.get('summary')), poster=_https(it.get('poster')),
             season=it.get('season'), episode=it.get('episode'))
    m['categories'] = [c for c in (it.get('categories') or portal_reference.categories(it.get('genre'), report))
                       if not categories.is_special(c)]
    if it.get('score'):
        m['rating'] = it['score']
    if parent:
        m['series'] = {'id': parent.get('id'), 'title': _text(parent.get('title'), 200)}
    if m['kind'] == 'channel':
        # 0.5.65: Joyn channels are listed without a released stream (playable=0).
        m['playable'] = it.get('playable') not in (0, False) and source not in PROVIDER_PLAYER_ONLY
    elif m['kind'] != 'series':
        m['playable'] = it.get('playable') not in (0, False) and source not in PROVIDER_PLAYER_ONLY
        # 0.5.48: JustWatch releases some titles only at night (youth protection): reserve the download.
        # 0.5.52: only with a real time window; without one the title is copy protected (JustWatch player only).
        night = source == 'justwatch' and not m['playable'] and bool(it.get('night'))
        m['protected'] = source == 'justwatch' and not m['playable'] and not night
        m['offline'] = {'allowed': m['playable'] or night, 'days': OFFLINE_DAYS, 'night': night}
        if source == 'youtube':
            # 0.5.53: offline only after Björn's opt-in switch (YouTube terms), independent of embedding.
            m['offline'] = {'allowed': bool(it.get('offline')), 'days': OFFLINE_DAYS, 'night': False}
    m['web_url'] = _https(it.get('web_url'))
    if source == 'lokal':
        # 0.6.151: die Datei liegt schon vor – kein Offline-Laden; Freigabe offline → Hinweis statt Abspielen
        m['offline'] = {'allowed': False, 'days': 0, 'night': False}
        m['notes'] += [_text(n, 300) for n in it.get('notes') or []]
        if it.get('nfo'):
            m['provider_facts'].append(['Angaben', 'NFO-Datei im Archiv'])
        # 0.6.184 (Björn 29.11.2026: „keine FSK bzw. Daten, ab wann der Film geschaut werden sollte“)
        if isinstance(it.get('fsk'), int) and not isinstance(it.get('fsk'), bool):
            m['age_rating'] = 'FSK %d' % it['fsk']
            if it.get('age_source'):       # 0.6.187 (Mac-Prüfung 0.6.184): Quelle auch in der Zeile „Altersfreigabe“
                m['age_rating'] += ' · laut ' + _text(it['age_source'], 60)
                m['provider_facts'].append(['Altersfreigabe laut', _text(it['age_source'], 60)])
        elif isinstance(it.get('us_age'), int) and not isinstance(it.get('us_age'), bool):
            # 0.6.185: US-Freigabe (z. B. „PG“) ist keine FSK – als Hinweis, Kinderecke nur nach Freigabe der Eltern
            m['age_rating'] = 'US-Freigabe ab %d (keine FSK)' % it['us_age']
        if it.get('poster_source') and m.get('poster'):
            m['provider_facts'].append(['Cover', 'aus dem Abgleich nachgeladen'])
            m['cover_note'] = 'aus dem Abgleich nachgeladen'
        local = str(it.get('local_poster') or '')
        if not m.get('poster') and re.fullmatch(r'/api/kids-image\?lokal=[fse][0-9a-f]{20}', local):
            m['local_poster'] = local          # 0.6.185: Cover-Datei aus dem Archivordner
            m['provider_facts'].append(['Cover', 'Datei im Archivordner'])
            # 0.6.187 (Mac-Prüfung 0.6.186): Anbieterangaben stehen eingeklappt – die Herkunft des Covers in der Infozeile
            m['cover_note'] = 'Datei im Archivordner'
        # 0.6.182: gleiche Filme in mehreren Dateien (Auflösung, Codec, Ton) – eine Kachel, Fassung wählbar
        m['versions'] = [{'id': _text(v.get('id'), 40), 'label': _text(v.get('label'), 120), 'file': _text(v.get('file'), 200),
                          'playable': bool(v.get('playable')), 'duration': v.get('duration') or 0,
                          'runtime_off': v.get('runtime_off') if v.get('runtime_off') in ('nfo', 'cut') else '',
                          # 0.6.301 (BEFUND-06300 H1): geteilte Fassung (CD1+CD2) behält ihre Teile – sonst spielte nur CD1
                          'parts': [{'id': _text(p.get('id'), 40), 'number': int(p.get('number') or 0), 'name': _text(p.get('name'), 80),
                                     'file': _text(p.get('file'), 200), 'playable': bool(p.get('playable')), 'duration': p.get('duration') or 0}
                                    for p in v.get('parts') or [] if isinstance(p, dict) and p.get('id')]}
                         for v in it.get('versions') or [] if isinstance(v, dict) and v.get('id')]
        m['runtime_hint'] = _text(it.get('runtime_hint'), 240)     # 0.6.274: nur Hinweis (deutlich andere Laufzeit)
        # 0.6.261 (Björn 1.12.2026: Blu-ray-Rip „The Four Seasons“ in vier Teilen): Teile eines Titels in Reihenfolge
        m['parts'] = [{'id': _text(p.get('id'), 40), 'number': int(p.get('number') or 0), 'name': _text(p.get('name'), 80),
                       'file': _text(p.get('file'), 200), 'playable': bool(p.get('playable')), 'duration': p.get('duration') or 0,
                       'versions': [{'id': _text(v.get('id'), 40)} for v in p.get('versions') or [] if isinstance(v, dict) and v.get('id')]}
                      for p in it.get('parts') or [] if isinstance(p, dict) and p.get('id')]
        if it.get('version_label'):
            m['provider_facts'].append(['Datei', _text(it['version_label'], 120)])
        # 0.6.212 (Björn 1.12.: Dateiangaben „gleich dort“ in den Kopfdaten, Dateiname immer sichtbar, Tonspuren per ffprobe,
        # Schauspieler aus der NFO, falsche NFO erkennen und berichtigen)
        f = it.get('file') or None
        if f:
            m['file'] = {k: f.get(k) for k in ('name', 'folder', 'relative', 'path', 'ext', 'size_label', 'label', 'reachable', 'problem')}
        m['media'] = it.get('media') or None
        if it.get('nfo_note'):
            m['nfo_note'] = _text(it['nfo_note'], 300)
        m['nfo'] = bool(it.get('nfo'))
        people = it.get('people') or {}
        if people.get('cast') and not m['cast']:
            m['cast'] = [_text(p.get('name'), 120) for p in people['cast'] if isinstance(p, dict) and p.get('name')][:40]
        m['cast_roles'] = {_text(p.get('name'), 120): _text(p.get('role'), 120) for p in people.get('cast') or []
                           if isinstance(p, dict) and p.get('name') and p.get('role')}
        for key in ('directors', 'writers'):
            if people.get(key) and not m[key]:
                m[key] = [_text(n, 120) for n in people[key]][:12]
        for key, label in (('tagline', 'Leitsatz'), ('studio', 'Studio')):
            if people.get(key):
                m.setdefault('extra_facts', []).append([label, _text(people[key], 200)])
        if people.get('set'):
            # 0.6.250 (Björn 1.12.: „Sammlungen von Filmen … wo es sinnvoll Sammlungen gibt“): Filmreihe anklickbar
            m['collection'] = {'name': _text(people['set'], 200), 'tmdb_id': _text(people.get('set_id'), 12)}
        m['nfo_ratings'] = people.get('ratings') or []
        if not m.get('country') and people.get('country'):
            m['country'] = _text(people['country'], 80)
    facts = m['provider_facts']
    if it.get('genre'):
        facts.append([PROVIDERS[source] + '-Genre', _text(it['genre'], 200)])
    if it.get('category') and source != 'youtube':   # YouTube: the channel, listed below
        facts.append([PROVIDERS[source] + '-Kategorie', _text(it['category'], 200)])
    if it.get('number'):
        facts.append(['Sendernummer', str(it['number'])])
    if it.get('imdb_id'):
        facts.append(['IMDb-ID laut ' + PROVIDERS[source], _text(it['imdb_id'], 20)])
        # 0.6.57: the provider's own IMDb id (Plex) lets the title page find cast and photos without a reference report.
        own = str(it['imdb_id']).strip()
        if re.fullmatch(r'tt\d{5,10}', own) and m['kind'] in ('movie', 'series'):
            ref = m.get('cast_ref') or {'provider': '', 'reference_id': ''}
            m['cast_ref'] = {**ref, 'imdb_id': ref.get('imdb_id') or own}
    if it.get('imdb_score') is not None and source == 'justwatch':
        votes = it.get('imdb_votes')
        facts.append(['IMDb-Bewertung laut JustWatch', ('%s / 10' % it['imdb_score']) + (' · %s Stimmen' % votes if votes else '')])
    if source == 'justwatch':
        facts.append(['Paket', 'JustWatch TV Free (mit Werbung)'])
        facts.append(['Stream', 'freigegeben' if m['playable'] else 'nur im kopiergeschützten JustWatch-Player (DRM) – hier weder Wiedergabe noch Offline-Kopie'
                      if m.get('protected') else 'Jugendschutz-Zeitfenster (nachts) – Offline-Kopie für die Nacht vormerkbar'])
    if source == 'pluto':
        facts.append(['Angebot', 'Pluto TV, kostenlos mit Werbung'])
    if source == 'rakuten':
        facts.append(['Angebot', 'Rakuten TV, kostenlos mit Werbung' + ('' if m['kind'] == 'channel' else ' (AVOD)')])
        if it.get('drm'):
            facts.append(['Stream', 'nur mit Kopierschutz (Widevine/PlayReady) – bei Rakuten TV ansehen, kein Offline-Speichern'])
            m['notes'].append('Rakuten TV liefert kostenlose Filme und Folgen nur mit Kopierschutz aus; MediathekAtlas umgeht ihn nicht.')
    if source == 'joyn':
        plus = it.get('offer') == 'plus'
        facts.append(['Angebot', 'Joyn+ (mit Joyn-Konto)' if plus else 'Joyn, kostenlos mit Werbung'])
        if it.get('brand'):
            facts.append(['Sender', _text(it['brand'], 120)])
        if it.get('seasons'):
            facts.append(['Staffeln laut Joyn', str(it['seasons'])])
        facts.append(['Stream', 'nur im Joyn-Player (in der Regel mit Kopierschutz) – bei Joyn ansehen, kein Offline-Speichern'])
        m['notes'].append('Joyn spielt Titel nur im eigenen Player ab; MediathekAtlas meldet sich bei Joyn nicht an und umgeht keinen Kopierschutz.')
    if source == 'toggo':
        # 0.5.87: fields of TOGGO's real catalogue (offer, age group, end of the free period).
        plus = it.get('offer') == 'plus'
        facts[:] = [f for f in facts if f[0] != 'Sendernummer']
        facts.append(['Angebot', 'TOGGO, nur mit Abo' if plus else 'TOGGO (Super RTL), kostenlos'])
        if it.get('age_labels'):
            facts.append(['Bereich', ', '.join(_text(a, 60) for a in it['age_labels'])])
        if it.get('rating'):
            facts.append(['Empfohlen', _text(it['rating'], 20) + ' Jahren'])
        if it.get('seasons') and m['kind'] == 'series':
            facts.append(['Staffeln laut TOGGO', str(it['seasons'])])
        if not plus and it.get('until') and m['kind'] != 'series':
            import time
            facts.append(['Kostenlos bis', time.strftime('%d.%m.%Y', time.localtime(it['until']))])
        if it.get('original_title') and not m.get('original_title'):
            m['original_title'] = _text(it['original_title'], 200)
        m['offline'] = {'allowed': False, 'days': 0, 'night': False}   # no offline copies of TOGGO
        if m['kind'] != 'series':
            clear = it.get('drm') == 0 or (it.get('drm') is None and it.get('protection') == 'clear')
            facts.append(['Stream', 'ohne Kopierschutz – läuft im MediathekAtlas-Player' if clear and not plus else
                          'nur mit Kopierschutz (Widevine/PlayReady/FairPlay) – bei TOGGO ansehen'])
        if not m['playable']:
            m['notes'].append('TOGGO liefert Folgen und Filme nur mit Kopierschutz aus; MediathekAtlas umgeht ihn nicht. '
                              'Auf toggo.de laufen sie im Browser' + (' (dieser Titel nur mit Abo).' if plus else '.'))
    if source == 'plex':
        # 0.5.98: copy protection is known per title only after the first play attempt.
        facts.append(['Angebot', 'Plex, kostenlos mit Werbung (ohne Konto)'])
        # 0.6.3: films and episodes without copy protection can be kept offline for 30 days (plex_downloads)
        m['offline'] = {'allowed': m['kind'] in ('movie', 'episode') and it.get('drm') != 1, 'days': OFFLINE_DAYS, 'night': False}
        if m['kind'] not in ('series', 'channel'):
            drm = it.get('drm')
            facts.append(['Stream', 'nur mit Kopierschutz (Widevine) – bei Plex ansehen' if drm == 1 else
                          'ohne Kopierschutz – läuft im MediathekAtlas-Player, %d Tage offline speicherbar' % OFFLINE_DAYS if drm == 0 else
                          'noch nicht geprüft – „Ansehen“ oder „Offline speichern“ prüft, ob Plex den Titel ohne Kopierschutz ausliefert'])
        if not m['playable'] and m['kind'] != 'series':
            m['notes'].append('Plex liefert diesen Titel nur mit Kopierschutz aus; MediathekAtlas umgeht ihn nicht.')
    if source == 'rtlplus':
        # 0.5.102: catalogue with links only; every RTL+ stream uses Widevine.
        facts.append(['Angebot', 'RTL+, nur mit Abo' + (' (in deinem Abo)' if it.get('badge', '').startswith('In deinem') else '')
                      if it.get('offer') == 'abo' else 'RTL+, kostenlos mit Werbung (Gastbereich)'])
        facts.append(['Stream', 'nur mit Kopierschutz (Widevine) – bei RTL+ ansehen'])
        m['offline'] = {'allowed': False, 'days': 0, 'night': False}
        m['notes'].append('RTL+ liefert alle Videos nur mit Kopierschutz aus; MediathekAtlas umgeht ihn nicht. '
                          '„Bei RTL+ ansehen“ öffnet den Titel auf plus.rtl.de.')
    if source in ('servustv', 'redbulltv'):
        # 0.5.101: free, plain HLS; youth protection and geo blocks are named at playback.
        # 0.6.47: Red Bull TV runs on the same platform (redbulltv.py).
        label = PROVIDERS[source]
        facts.append(['Angebot', ('ServusTV On' if source == 'servustv' else label) + ', kostenlos (ohne Konto)'])
        # 0.6.54 (Björn 20.11.2026): the channels offer downloads only in their own apps; MediathekAtlas keeps
        # films and episodes without copy protection as a private copy for 30 days (servustv_downloads),
        # removed at the end of availability at the latest. Live channels never.
        m['offline'] = {'allowed': m['kind'] in ('movie', 'episode') and it.get('drm') != 1 and m['playable'],
                        'days': OFFLINE_DAYS, 'night': False}
        if m['kind'] not in ('series', 'channel'):
            facts.append(['Stream', 'nur mit Kopierschutz – bei %s ansehen' % label if it.get('drm') == 1 else
                          'ohne Kopierschutz – läuft im MediathekAtlas-Player, als private Kopie %d Tage offline speicherbar'
                          % OFFLINE_DAYS])
            m['notes'].append('%s bietet selbst keine Downloads an. Die Offline-Kopie ist nur für dich, bleibt höchstens '
                              '%d Tage und nie länger als der Titel bei %s verfügbar ist; Jugendschutz-Sperrzeiten und '
                              'Geosperren gelten auch für das Speichern.' % (label, OFFLINE_DAYS, label))
            if it.get('published'):
                import time as _t
                facts.append(['Veröffentlicht', _t.strftime('%d.%m.%Y', _t.localtime(float(it['published'])))])
    if source == 'crunchyroll':
        # 0.5.96: catalogue with links only. Free ad-supported plan ended 31.12.2025; streams use Widevine.
        free = it.get('offer') == 'free'
        import ui_prefs
        mine = ui_prefs.load(root).get('abo_crunchyroll')   # 0.5.107: "Meine Abos"
        facts.append(['Angebot', 'Crunchyroll, kostenlos' if free else
                      'Crunchyroll, in deinem Abo' if mine else 'Crunchyroll, nur mit Abo'])
        if it.get('language_labels'):
            facts.append(['Sprache', ', '.join(_text(a, 60) for a in it['language_labels'])])
        if it.get('rating'):
            facts.append(['Altersfreigabe', _text(it['rating'], 20)])
        if it.get('seasons') and m['kind'] == 'series':
            facts.append(['Staffeln laut Crunchyroll', str(it['seasons'])])
        if it.get('episodes_total') and m['kind'] == 'series':
            facts.append(['Folgen laut Crunchyroll', str(it['episodes_total'])])
        m['offline'] = {'allowed': False, 'days': 0, 'night': False}   # no offline copies of Crunchyroll
        if m['kind'] != 'series':
            facts.append(['Stream', 'nur mit Kopierschutz (Widevine) – bei Crunchyroll ansehen'])
        m['notes'].append('Crunchyroll liefert alle Titel nur mit Kopierschutz und seit 1.1.2026 nur mit Abo aus; '
                          'MediathekAtlas umgeht nichts. Gratis-Folgen gibt es auf dem offiziellen YouTube-Kanal (Quelle „YouTube“).')
    if source == 'filmfriend' and m['kind'] in ('movie', 'series'):
        # 0.6.54: the search names no FSK; the detail requests (up to 1200 per run) fill it in over time.
        facts.append(['Altersfreigabe', _text(it['rating'], 20) if it.get('rating') else 'FSK noch unbekannt (wird im Hintergrund nachgeladen)'])
    if source == 'dailyme':
        # 0.6.62: links only; dailyme's player needs its own session and a key per video
        m['offline'] = {'allowed': False, 'days': 0, 'night': False}
        if m['kind'] != 'series':
            facts.append(['Stream', 'nur im dailyme-Player (kostenlos mit Werbung, ohne Anmeldung) – bei dailyme ansehen'])
        m['notes'].append('dailyme TV spielt seine Videos nur im eigenen Player; MediathekAtlas öffnet die Seite bei dailyme.de. '
                          'Offline ansehen geht nur mit dem Offline-Modus der dailyme-App.')
    if source == 'youtube':
        facts.append(['YouTube-Kanal', _text(it.get('category'), 120) or 'unbekannt'])
        facts.append(['Angebot', 'kostenlos auf YouTube, vom Kanal selbst hochgeladen, mit Werbung'])
        if it.get('raw_title') and it['raw_title'] != m['title']:
            facts.append(['Videotitel bei YouTube', _text(it['raw_title'], 300)])
        if it.get('language'):
            facts.append(['Sprache laut YouTube', _text(it['language'], 40)])
        if it.get('published'):
            facts.append(['Hochgeladen', _text(it['published'], 10)])
        facts.append(['Wiedergabe', 'offizieller YouTube-Player' if m['playable'] else _text(it.get('reason') or 'nur auf youtube.com', 200)])
        import youtube
        doubt = youtube.doubtful(report)
        if doubt:
            m['notes'].append(doubt + ' – im YouTube-Katalog ausgeblendet (vermutlich Ausschnitt oder Werbevideo).')
        import youtube_downloads
        if not youtube_downloads.enabled(root):
            m['notes'].append(youtube_downloads.POLICY)
    _fill_from_reference(m, report)
    return m


def _netzkino(root, item_id):
    import netzkino_details, netzkino_enrichment, portal_reference
    try:
        report = netzkino_enrichment.cached(root, item_id)
    except Exception:
        report = {'status': 'unchecked'}
    data = netzkino_details.get(root, item_id)
    d = data.get('details') or {}
    m = _base('netzkino', item_id, report)
    m.update(title=_text(d.get('title'), 200), year=_year(d.get('year')),
             duration=d.get('duration_seconds') or None,
             age_rating=('FSK %s' % d['fsk']) if d.get('fsk') not in (None, '') else '',
             description=_text(d.get('description')), poster=_https(d.get('poster')),
             playable=True, web_url=_https(data.get('page_url')))
    m['offline'] = {'allowed': True, 'days': OFFLINE_DAYS}
    m['categories'] = [c for c in portal_reference.categories(d.get('genres'), report) if not categories.is_special(c)]
    # Netzkino's own credits are more complete than most references.
    for key in ('cast', 'directors', 'writers'):
        if d.get(key):
            m[key] = _names(d[key])
    m['country'] = _text(d.get('country'), 80) or m['country']
    m['language'] = _text(d.get('original_language'), 80) or m['language']
    m['original_title'] = _text(d.get('original_title'), 200) or m['original_title']
    facts = m['provider_facts']
    if d.get('genres'):
        facts.append(['Netzkino-Genres', ', '.join(_names(d['genres']))])
    if d.get('access_types'):
        facts.append(['Zugangshinweis', ', '.join(_names(d['access_types']))])
    facts.append(['Datenstand', ('Detailabruf eingeschränkt (%s)' % data['error_type']) if data.get('error_type')
                  else ('zwischengespeichert' if data.get('cached') else 'aktuell geladen')])
    m['notes'].append('Werkidentität und Wiedergaberechte sind nicht unabhängig bestätigt.')
    # 0.5.45: an explicit episode ("Serie - Folge 3 …") links back to its grouped series page.
    import netzkino
    cls = netzkino.classify_media({'title': d.get('title') or ''})
    if cls.get('media_type') == 'episode' and netzkino.series_id(cls.get('series_title')):
        m.update(kind='episode', season=cls.get('season'), episode=cls.get('episode'),
                 title=_text(cls.get('episode_title'), 200) or m['title'],
                 series={'id': netzkino.series_id(cls['series_title']), 'title': _text(cls['series_title'], 200)})
    _fill_from_reference(m, report)
    return m


def _episode(source, e, series_poster=''):
    """One episode row, the same for every portal (0.5.45)."""
    def num(v, hi):
        try:
            v = int(v)
        except (TypeError, ValueError):
            return None
        return v if 0 <= v <= hi else None
    title = _text(e.get('episode_title') or e.get('title'), 200)
    playable = e.get('playable') not in (0, False) and source not in PROVIDER_PLAYER_ONLY
    night = source == 'justwatch' and not playable and bool(e.get('night'))
    return {'id': str(e.get('id') or ''), 'title': title, 'season': num(e.get('season'), 999),
            'episode': num(e.get('episode'), 9999), 'duration': e.get('duration') or None,
            'year': _year(e.get('year')), 'summary': _text(e.get('summary') or e.get('description'), 1200),
            'poster': _https(e.get('poster')) or series_poster, 'playable': playable,
            'offline': bool(e.get('offline')) if source == 'youtube' else False if source in ('toggo', 'crunchyroll', 'dmax', 'filmfriend', 'dailyme', 'rtlplus') else (playable or night), 'night': night, 'protected': source == 'justwatch' and not playable and not night,
            'web_url': _https(e.get('web_url')), 'badge': _text(e.get('badge'), 40),
            'file_name': _text(e.get('file_name'), 240) if source == 'lokal' else ''}


def _sort_episodes(rows):
    return sorted(rows, key=lambda e: (e['season'] is None, e['season'] or 0, e['episode'] is None, e['episode'] or 0, e['title']))


def _netzkino_series(root, key):
    """Netzkino series are grouped from single titles (netzkino.grouped_catalog)."""
    import netzkino
    data = netzkino.grouped_catalog(root, view='episodes', series_key=key, limit=1000)
    series = data.get('series') or {}
    if not series:
        raise ValueError('Netzkino-Serie nicht im Katalog; bitte Katalog neu laden')
    m = _base('netzkino', key, {'status': 'unchecked'})
    poster = _https(series.get('poster'))
    m.update(kind='series', title=_text(series.get('title'), 200), year=_year(series.get('year')), poster=poster,
             categories=[c for c in series.get('categories') or [] if not categories.is_special(c)])
    items = data.get('items') or []
    m['description'] = next((_text(e.get('summary')) for e in items if e.get('summary')), '')
    m['episodes'] = _sort_episodes([_episode('netzkino', e, poster) for e in items])
    facts = m['provider_facts']
    if series.get('genres'):
        facts.append(['Netzkino-Genres', _text(series['genres'], 200)])
    facts.append(['Folgen bei Netzkino', str(len(items))])
    gaps = ['Staffel %s: Folge %s' % (g.get('season'), ', '.join(str(x) for x in g.get('episodes') or []))
            for g in series.get('numbering_gaps') or []]
    if gaps:
        facts.append(['Fehlende Folgennummern', '; '.join(gaps)])
    m['notes'].append('Netzkino führt Serienfolgen als einzelne Titel; MediathekAtlas fasst sie anhand der Folgentitel zusammen.')
    return m


def model(root, source, item_id):
    if source not in PROVIDERS:
        raise ValueError('Unbekannte Plattform')
    if source == 'netzkino' and str(item_id).startswith('series-'):
        m = _netzkino_series(root, item_id)
    else:
        m = _netzkino(root, item_id) if source == 'netzkino' else _portal(root, source, item_id)
        if m['kind'] == 'series':
            # Episodes belong on the series page, the same for every portal (Björn, 12.11.2026).
            mod = __import__(source)
            data = mod.episodes(root, item_id)
            m['episodes'] = _sort_episodes([_episode(source, e, m['poster']) for e in data.get('items') or []])
            if data.get('error'):
                m['notes'].append('Folgen konnten nicht aktualisiert werden: ' + _text(data['error'], 200))
            if data.get('note'):
                m['notes'].append(_text(data['note'], 300))
    if not m['title']:
        raise ValueError('Titel nicht im Katalog; bitte Katalog neu laden')
    # 0.6.5: audio and subtitle languages (languages.py), with where each statement comes from
    try:
        import languages
        row = {'id': str(item_id), 'title': m['title'], **(m.pop('_row', None) or {})}
        if m.get('series') and m['kind'] == 'episode':
            extra = (m['series'].get('id') or '',)
        else:
            extra = tuple(e['id'] for e in m.get('episodes') or [] if e.get('id'))
        m['languages'] = languages.for_portal(root, source, {**row, 'original_language': m.get('language') or ''},
                                              extra_ids=extra, name=PROVIDERS[source])
    except Exception:
        m.pop('_row', None)
        m['languages'] = None
    m['kind_label'] = KIND_LABEL.get(m['kind'], 'Titel')
    # 0.6.250: Bewertungen mehrerer Quellen (Abgleich, NFO; Wikidata lädt die Seite nach: /api/title-ratings)
    import ratings
    r = m.get('rating') or {}
    m['ratings'] = ratings.merge([ratings.entry(r.get('source') or 'IMDb', r.get('value'), 10, r.get('votes'), 'Abgleich')] if r else [],
                                 ratings.from_nfo(m.pop('nfo_ratings', None)))
    ref = m.get('cast_ref') or {}
    imdb = ref.get('imdb_id') or (ref.get('reference_id') if ref.get('provider') in ('IMDb Offline', 'OMDb') else '')
    m['imdb_id'] = imdb if re.fullmatch(r'tt\d{5,10}', str(imdb or '')) else ''
    if m['original_title'] and m['original_title'] != m['title']:
        m['provider_facts'].insert(0, ['Originaltitel', m['original_title']])
    return m
