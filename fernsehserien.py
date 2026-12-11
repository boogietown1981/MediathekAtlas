"""Reihen-Genre und Folgenliste von fernsehserien.de (0.6.265).

Freigabe: Björn 1.12.2026 22:44 („ja … das Ganze wird nur für mich privat genutzt, nicht gewerblich“); robots.txt verbietet
für „*“ nichts, das Impressum erlaubt den Inhalt zum privaten Gebrauch. Gemessener Seitenaufbau (BEFUND-06263, 32 Seiten):
schema.org-Microdata – Reihe itemtype TVSeries mit <meta itemprop="genre" content="…"> (mehrfach), startDate, endDate,
numberOfEpisodes; Episodenführer /<reihe>/episodenguide mit TVSeason/TVEpisode (episodeNumber, Folgentitel, Erstausstrahlung
als Text). Die Grobgattung („Dokuserien“, „Show-/Talk-/Musikserien“) ist grob, die Feingenres sind brauchbar.

Regeln:
* schonend: höchstens ein Abruf je PAUSE s, höchstens HOURLY Seiten je Stunde; nach 403/429/Netzfehler eine Stunde Pause;
  jede Seite dauerhaft zwischengespeichert (fernsehserien.sqlite3 im Datenordner), gefunden 90 Tage, nicht gefunden 30 Tage;
* nur Fakten: Genres, Start-/Endjahr, Zahl der Folgen, je Folge Staffel/Nummer/Titel/Erstausstrahlung – keine Texte, keine Bilder;
* Treffer nur bei gleichem Namen UND einem Sender der Reihe im Bereich der Reihe auf der Seite UND Startjahr nicht nach unseren
  Sendungen; sonst „prüfen“ (keine Übernahme). Namensgleichheit („Flohmarkt“ als Kinderserie) fällt so heraus;
* die Daten bleiben auf Björns Geräten: eigener Zwischenspeicher, Quelle SOURCE an den Werken (Verbund nur eigene Geräte),
  nicht im Diagnose-Export (nur Zahlen und Sendungsnamen); für die Kinderecke zählt das Genre wie ein abgeleitetes.
"""
from __future__ import annotations
import title_norm

import html
import json
import re
import sqlite3
import threading
import time
import unicodedata
from pathlib import Path

BASE = 'https://www.fernsehserien.de'
SOURCE = 'fernsehserien.de'
PAUSE = 3.0
HOURLY = 200
FOUND_DAYS = 90
MISSING_DAYS = 30
ERROR_PAUSE = 3600
MAX_PAGE = 3_000_000
_LOCK = threading.Lock()
_STATE = {'last': 0.0, 'hour': 0.0, 'used': 0, 'paused_until': 0.0}

# Feingenres → Genre der App. Grobgattungen (enden auf „serien“) zählen nur, wenn kein Feingenre passt.
GENRES = {
    'dokumentation': 'Dokumentation', 'dokureihe': 'Dokumentation', 'dokumentarfilm': 'Dokumentation',
    'reportage': 'Reportage', 'reportagen': 'Reportage',
    'kunst & kultur': 'Kultur', 'kultur': 'Kultur', 'kunst': 'Kultur',
    'gespräch & diskussion': 'Talk', 'talkshow': 'Talk', 'talk': 'Talk', 'interview': 'Talk',
    'show': 'Show', 'unterhaltungsshow': 'Show', 'samstagabendshow': 'Show',
    'magazin': 'Magazin', 'boulevardmagazin': 'Magazin', 'verbrauchermagazin': 'Magazin', 'regionalmagazin': 'Magazin',
    'politik': 'Politik', 'politikmagazin': 'Politik',
    'nachrichten & information': 'Nachrichten', 'nachrichten': 'Nachrichten', 'nachrichtenmagazin': 'Nachrichten',
    'wetter': 'Nachrichten',
    'familienserie': 'Familie', 'familie': 'Familie', 'kinderserie': 'Kinder', 'kindersendung': 'Kinder',
    'krimi': 'Krimi', 'krimiserie': 'Krimi', 'polizeiserie': 'Krimi', 'comedy': 'Komödie', 'sitcom': 'Komödie',
    'comedyserie': 'Komödie', 'drama': 'Drama', 'dramaserie': 'Drama', 'thriller': 'Thriller',
    'science-fiction': 'Science-Fiction', 'fantasy': 'Fantasy', 'mystery': 'Mystery', 'horror': 'Horror',
    'western': 'Western', 'abenteuer': 'Abenteuer', 'action': 'Action', 'zeichentrick': 'Animation',
    'animation': 'Animation', 'anime': 'Animation', 'daily soap': 'Seifenoper', 'soap': 'Seifenoper',
    'telenovela': 'Seifenoper', 'doku-soap': 'Reality-TV', 'reality': 'Reality-TV', 'castingshow': 'Reality-TV',
    'quizshow': 'Spielshow', 'spielshow': 'Spielshow', 'gameshow': 'Spielshow', 'sport': 'Sport',
    'musik': 'Musik', 'musiksendung': 'Musik', 'konzert': 'Musik', 'kabarett': 'Kabarett', 'satire': 'Satire',
    'reise': 'Reise', 'reisemagazin': 'Reise', 'kochshow': 'Kochen', 'kochen': 'Kochen', 'natur': 'Natur',
    'tiere': 'Natur', 'wissenschaft': 'Wissenschaft', 'wissen': 'Wissenschaft', 'wissensmagazin': 'Wissenschaft',
    'geschichte': 'Historie', 'historie': 'Historie', 'religion': 'Religion', 'heimat': 'Heimat',
}
COARSE = {'dokuserien': 'Dokumentation', 'kinderserien': 'Kinder', 'krimiserien': 'Krimi', 'comedyserien': 'Komödie',
          'dramaserien': 'Drama', 'animationsserien': 'Animation', 'zeichentrickserien': 'Animation'}

# Sender der Filmliste → Schreibweisen auf fernsehserien.de
# 0.6.312 (Probe 06313, M4-Zwischenspeicher 2.097 Seiten: SF 1 7×, SF zwei 2×, SF DRS 1×): ältere Schweizer Sendernamen = SRF
CHANNELS = {'ard': ('Das Erste', 'ARD'), 'das erste': ('Das Erste', 'ARD'), 'zdf': ('ZDF',), 'zdfinfo': ('ZDFinfo', 'ZDF'),
            'zdfneo': ('ZDFneo', 'ZDF'), '3sat': ('3sat',), 'arte.de': ('arte',), 'arte.fr': ('arte',), 'arte': ('arte',),
            'br': ('BR', 'BR Fernsehen'), 'swr': ('SWR',), 'sr': ('SR', 'SR Fernsehen'), 'ndr': ('NDR',), 'wdr': ('WDR',),
            'mdr': ('MDR',), 'hr': ('hr', 'hr-fernsehen'), 'rbb': ('rbb',), 'radio bremen tv': ('Radio Bremen',),
            'phoenix': ('phoenix',), 'kika': ('KiKA', 'Kinderkanal'), 'one': ('ONE', 'One'), 'tagesschau24': ('tagesschau24',),
            'orf': ('ORF',), 'srf': ('SRF', 'SF 1', 'SF zwei', 'SF DRS'), 'dw': ('DW', 'Deutsche Welle'), 'alpha': ('ARD alpha', 'BR alpha')}


def norm(text):
    return title_norm.strict(html.unescape(str(text or '')), ampersand=False)


def slugs(title):
    """Adressen für einen Sendungsnamen: „Celebrate Culture - Black SHEroes“ → celebrate-culture-black-sheroes; „&“/„+“ auch als „und“."""
    out = []
    for variant in (str(title or ''), re.sub(r'\s*[&+]\s*', ' und ', str(title or ''))):
        t = variant.lower().replace('ä', 'ae').replace('ö', 'oe').replace('ü', 'ue').replace('ß', 'ss')
        t = unicodedata.normalize('NFKD', t).encode('ascii', 'ignore').decode()
        s = re.sub(r'[^a-z0-9]+', '-', t).strip('-')
        if s and s not in out:
            out.append(s)
    return out


# ------------------------------------------------------------------ Seiten lesen (nur Fakten)

def _attr(tag, name):
    m = re.search(r'\b%s\s*=\s*"([^"]*)"' % name, tag) or re.search(r"\b%s\s*=\s*'([^']*)'" % name, tag)
    return html.unescape(m.group(1)).strip() if m else ''


def _props(chunk, prop):
    """Werte eines itemprop: content-Attribut (meta/time) oder Text des Elements."""
    out = []
    for m in re.finditer(r'<(\w+)\b([^>]*\bitemprop\s*=\s*"(?:[^"]*\s)?%s(?:\s[^"]*)?"[^>]*)>' % re.escape(prop), chunk):
        tag = m.group(2)
        value = _attr(tag, 'content') or _attr(tag, 'datetime')
        if not value and m.group(1).lower() not in ('meta', 'link'):
            end = chunk.find('</%s' % m.group(1), m.end())
            inner = chunk[m.end():end if 0 < end < m.end() + 600 else m.end() + 300]
            value = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', inner)).split())
        if value:
            out.append(value)
    return out


def _year(text):
    m = re.search(r'\b(19\d\d|20\d\d)\b', str(text or ''))
    return int(m.group(1)) if m else None


def parse_series(page):
    """{name, genres_raw, genres, start, end, episodes, region, guide} aus einer Reihenseite; None ohne TVSeries."""
    m = re.search(r'itemtype\s*=\s*"https?://schema\.org/TVSeries"', page)
    if not m:
        return None
    region = page[m.start():m.start() + 40000]
    region = re.sub(r'(?is)<script.*?</script>|<style.*?</style>', ' ', region)
    names = _props(region, 'name')
    title = re.search(r'(?is)<title>(.*?)</title>', page)
    name = names[0] if names else (html.unescape(title.group(1)).split(' – fernsehserien.de')[0].strip() if title else '')
    raw = []
    for g in _props(region, 'genre'):
        for part in re.split(r'\s*,\s*', g):
            if part and part not in raw:
                raw.append(part)
    start = _year((_props(region, 'startDate') or [''])[0])
    end = _year((_props(region, 'endDate') or [''])[0])
    try:
        episodes = int(re.sub(r'\D', '', (_props(region, 'numberOfEpisodes') or [''])[0]) or 0) or None
    except ValueError:
        episodes = None
    text = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', region)).split())
    return {'name': name, 'genres_raw': raw[:12], 'genres': genres(raw), 'start': start, 'end': end, 'episodes': episodes,
            'channels_text': text[:20000], 'guide': '/episodenguide' in page}


def genres(raw):
    fine, coarse = [], []
    for label in raw or []:
        k = ' '.join(str(label).casefold().split())
        if k in GENRES:
            fine.append(GENRES[k])
        elif k in COARSE:
            coarse.append(COARSE[k])
    return sorted(set(fine or coarse))


def parse_guide(page):
    """[{season, episode, title, date}] aus dem Episodenführer (TVEpisode-Blöcke; Staffel aus dem vorangehenden TVSeason)."""
    out = []
    marks = [(m.start(), 'season') for m in re.finditer(r'itemtype\s*=\s*"https?://schema\.org/TVSeason"', page)]
    marks += [(m.start(), 'episode') for m in re.finditer(r'itemtype\s*=\s*"https?://schema\.org/TVEpisode"', page)]
    marks.sort()
    season = None
    for i, (pos, kind) in enumerate(marks):
        chunk = page[pos:marks[i + 1][0] if i + 1 < len(marks) else pos + 4000]
        if kind == 'season':
            num = (_props(chunk, 'seasonNumber') or [''])[0]
            season = int(num) if num.isdigit() else season
            continue
        num = (_props(chunk, 'episodeNumber') or [''])[0]
        name = (_props(chunk, 'name') or [''])[0]
        date = re.search(r'\b(\d{2}\.\d{2}\.\d{4})\b', re.sub(r'<[^>]+>', ' ', chunk))
        if not name:
            continue
        out.append({'season': season, 'episode': int(num) if num.isdigit() else None, 'title': name[:200],
                    'date': date.group(1) if date else ''})
    return out[:2000]


# ------------------------------------------------------------------ Zwischenspeicher und Abruf

def _connect(root):
    db = sqlite3.connect(Path(root) / 'fernsehserien.sqlite3', timeout=30)
    db.execute('CREATE TABLE IF NOT EXISTS pages(path TEXT PRIMARY KEY, status INTEGER NOT NULL, fetched REAL NOT NULL, data TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS shows(show_key TEXT PRIMARY KEY, path TEXT, outcome TEXT NOT NULL, checked REAL NOT NULL, '
               'data TEXT)')
    return db


def cached(root, path, now=None):
    now = time.time() if now is None else now
    db = _connect(root)
    try:
        row = db.execute('SELECT status,fetched,data FROM pages WHERE path=?', (path,)).fetchone()
    finally:
        db.close()
    if not row:
        return None
    days = FOUND_DAYS if row[0] == 200 else MISSING_DAYS
    if now - row[1] > days * 86400:
        return None
    return row[0], (json.loads(row[2]) if row[2] else None)


def store(root, path, status, data, now=None):
    db = _connect(root)
    try:
        with db:
            db.execute('INSERT OR REPLACE INTO pages VALUES(?,?,?,?)', (path, status, time.time() if now is None else now,
                                                                       json.dumps(data, ensure_ascii=False) if data else None))
    finally:
        db.close()


class Paused(RuntimeError):
    """Pause (Stundenlimit, Sperre oder Netzfehler) – später weiter, nichts gemerkt."""


def fetch(path, opener=None, stop=None):
    """Eine Seite (Text) oder None bei 404; gedrosselt, Pause nach Fehlern. opener(url) → (status, text) für Tests."""
    now = time.time()
    with _LOCK:
        if now < _STATE['paused_until']:
            raise Paused('fernsehserien.de pausiert')
        if now - _STATE['hour'] >= 3600:
            _STATE['hour'], _STATE['used'] = now, 0
        if _STATE['used'] >= HOURLY:
            raise Paused('Stundenlimit')
        wait = _STATE['last'] + PAUSE - time.monotonic()
        _STATE['used'] += 1
    if wait > 0:
        if stop is not None:
            if stop.wait(wait):
                raise Paused('beendet')
        else:
            time.sleep(wait)
    with _LOCK:
        _STATE['last'] = time.monotonic()
    try:
        status, text = (opener or _open)(BASE + path)
    except Exception as exc:
        with _LOCK:
            _STATE['paused_until'] = time.time() + ERROR_PAUSE
        raise Paused('Netzfehler: %s' % str(exc)[:80]) from None
    if status == 404 or status == 410:
        return None
    if status in (403, 429) or status >= 500 or status != 200:
        with _LOCK:
            _STATE['paused_until'] = time.time() + ERROR_PAUSE
        raise Paused('HTTP %d' % status)
    if re.search(r'(?i)captcha|cf-challenge|are you a robot', text[:20000]):
        with _LOCK:
            _STATE['paused_until'] = time.time() + ERROR_PAUSE
        raise Paused('Abfrage verlangt eine Bestätigung')
    return text


def _open(url):
    import core
    import urllib.error
    try:
        with core.open_url(url, None, {'Accept': 'text/html'}, timeout=30) as r:
            return r.status, r.read(MAX_PAGE).decode('utf-8', 'replace')
    except urllib.error.HTTPError as exc:
        exc.close()
        return exc.code, ''


def series_page(root, title, opener=None, stop=None, now=None):
    """(Pfad, Angaben) der Reihenseite zu einem Sendungsnamen – aus dem Zwischenspeicher oder abgerufen; (None, None) ohne Seite."""
    for slug in slugs(title):
        path = '/' + slug
        hit = cached(root, path, now)
        if hit is None:
            text = fetch(path, opener, stop)
            data = parse_series(text) if text else None
            store(root, path, 200 if data else 404, data, now)
            hit = (200 if data else 404, data)
        if hit[0] == 200 and hit[1]:
            return path, hit[1]
    return None, None


def guide(root, path, opener=None, stop=None, now=None):
    gpath = path + '/episodenguide'
    hit = cached(root, gpath, now)
    if hit is None:
        text = fetch(gpath, opener, stop)
        episodes = parse_guide(text) if text else []
        store(root, gpath, 200 if text else 404, {'episodes': episodes} if text else None, now)
        return episodes
    return (hit[1] or {}).get('episodes') or []


# ------------------------------------------------------------------ Abgleich

NAME_SUBTITLE = re.compile(r'\s+[–—-]\s+')


def name_norm(text):
    """0.6.298 (Mac-Probe 06295 FS1: „Elefant, Tiger & Co.“ abgelehnt, weil die Seite „Elefant, Tiger und Co.“ schreibt): „&“ = „und“."""
    return norm(re.sub(r'\s*&\s*', ' und ', html.unescape(str(text or ''))))


def subtitle_name(name, title):
    """0.6.295 (Air-Diagnose 8.12. FS1: 13 von 80 Sendungen „anderer Name“, z. B. „NANO – Die Welt von morgen“ für „nano“): der
    Seitenname ist unser Sendungsname plus Untertitel nach Gedankenstrich. Nur in dieser Richtung; Sender und Jahre prüft judge weiter."""
    parts = NAME_SUBTITLE.split(str(name or ''), maxsplit=1)
    return len(parts) == 2 and bool(parts[1].strip()) and bool(name_norm(title)) and name_norm(parts[0]) == name_norm(title)


def judge(info, title, channels, years, need_genre=True):
    """(angenommen, Grund). Name gleich, Sender der Reihe im Bereich der Reihe genannt, Start nicht nach unseren Sendungen.
    need_genre=False (0.6.279, Folgen): die Seite muss kein verwertbares Genre tragen."""
    if not info:
        return False, 'keine Seite'
    if name_norm(info.get('name')) != name_norm(title) and not subtitle_name(info.get('name'), title):
        return False, 'anderer Name: ' + str(info.get('name') or '')[:80]
    text = info.get('channels_text') or ''
    names = set()
    for ch in channels:
        names.update(CHANNELS.get(str(ch or '').strip().lower(), (str(ch or '').strip(),)))
    names = {n for n in names if n}
    if not names or not any(re.search(r'(?<![\w-])%s(?![\w-])' % re.escape(n), text) for n in names):
        return False, 'Sender nicht auf der Seite (%s)' % ', '.join(sorted(names))[:80]
    newest = max((y for y in years if y), default=None)
    if info.get('start') and newest and info['start'] > newest + 1:
        return False, 'Reihe beginnt erst %d' % info['start']
    if need_genre and not info.get('genres'):
        return False, 'kein verwertbares Genre (%s)' % ', '.join(info.get('genres_raw') or [])[:80]
    return True, 'Name, Sender und Jahre passen'


def episode_key(text):
    return norm(re.sub(r'\(\s*\d+\s*\)\s*$', '', str(text or '')))


# ------------------------------------------------------------------ 0.6.279: Folge über Titel und Erstausstrahlung bestätigen
# (Probe 2.12.: 45.530 Folgen echter Serien kreisen, weil die Datenbank-Folgentitel nicht passen – In aller Freundschaft, Schloss
# Einstein). Bestätigt wird nur, was eindeutig ist: genau eine Folge mit diesem Titel im Episodenführer, Erstausstrahlung höchstens
# DATE_TOLERANCE Tage neben dem Sendedatum des Angebots (Wiederholungen bleiben offen), Staffel und Folgennummer bekannt.
DATE_TOLERANCE = 1
MIN_KEY = 4


def _day(text):
    import datetime
    try:
        return datetime.datetime.strptime(str(text or ''), '%d.%m.%Y').date()
    except ValueError:
        return None


# 0.6.279 (Mac-Gegenprobe 2.12.: in Mediatheken sind die meisten Angebote Wiederholungen; beim Bergdoktor zählt Staffel 3 bei
# fernsehserien.de um eine Folge versetzt gegenüber der Datenbank): eine Wiederholung gilt nur mit zweitem Beleg – in ihrer Staffel
# stimmen mindestens ALIGN_MIN schon auf anderem Weg bestätigte Folgen mit der Nummerierung des Führers überein, keine widerspricht.
ALIGN_MIN = 3
REPEAT_REASON = 'Wiederholung, Folgentitel eindeutig, Staffelzählung bestätigt'
FIRST_REASON = 'Folgentitel und Erstausstrahlung eindeutig'
# 0.6.284 (BEFUND-06283 H2: „Angebot vor der Erstausstrahlung“ 5 → 95 – Mediatheken stellen Folgen oft vor der Fernsehausstrahlung
# ein): eine Vorpremiere gilt nur mit demselben zweiten Beleg wie eine Wiederholung (Staffelzählung bestätigt) und höchstens
# PREVIEW_DAYS Tage vor der Erstausstrahlung laut Führer; sonst bleibt sie offen.
PREVIEW_DAYS = 60
PREVIEW_REASON = 'Vorpremiere, Folgentitel eindeutig, Staffelzählung bestätigt'
CONFIRM_REASONS = (FIRST_REASON, REPEAT_REASON, PREVIEW_REASON)


# 0.6.282 (BEFUND-06281 H1: „4. Die Kriegerin“ gegen „Die Kriegerin“ S1E4, „Überleben · Krieg der Träume“ gegen „Überleben“,
# „(Hörfassung)“): Schreibweisen des Angebots, die der Führer nicht kennt. Nur wenn der genaue Titel fehlt, und eine vorangestellte
# Nummer muss dann zur Folgennummer passen.
LEAD_NUMBER = re.compile(r'^\s*(\d{1,3})\.\s+(?=\S)')
DOT_SUFFIX = re.compile(r'\s+·\s+[^·]+$')
VERSION_SUFFIX = re.compile(r'(?i)(?:\s*[\(\[]|\s+[-–]\s*)(?:hörfassung|audiodeskription|mit audiodeskription|gebärdensprache|mit gebärdensprache|'
                            r'in gebärdensprache|originalfassung|original mit untertiteln|omu|ov|untertitel\w*|mit untertiteln|'
                            r'klare sprache|einfache sprache)[\)\]]?\s*$')   # metadata.episode_title kürzt die schließende Klammer


def title_variants(text):
    """[(Titel, Nummer oder None)] – Schreibweisen ohne Nummer-Vorsatz, „ · Reihe“ und Fassungszusatz, ohne den Titel selbst."""
    text = str(text or '').strip()
    out = []
    number = None
    m = LEAD_NUMBER.match(text)
    if m:
        number = int(m.group(1))
    # 0.6.290 (BEFUND-06289 H1: „… (Hörfassung) (Audiodeskription)“): mehrere Fassungszusätze nacheinander abziehen
    stripped = text
    while True:
        shorter = VERSION_SUFFIX.sub('', stripped)
        if shorter == stripped or not shorter.strip():
            break
        stripped = shorter
    for t in (text, stripped):
        for u in (t, DOT_SUFFIX.sub('', t)):
            v = LEAD_NUMBER.sub('', u) if number is not None else u
            for w in (u, v):
                w = w.strip()
                if w and w != text and w not in [x for x, _ in out]:
                    out.append((w, number if w is v.strip() and number is not None else None))
    return out


# 0.6.390 (BEFUND-06389 H1, „Eisbär, Affe & Co.“: die Angebote „Umzug“ und „Umzug (1)“ wurden beide als S02/E09 „Umzug“ bestätigt
# und zu einem Werk zusammengelegt; die Liste führt daneben „Umzug (II)“): episode_key lässt eine Teilnummer „(1)“ fallen. Führt
# die Liste unter demselben Namen mehrere Teile, muss die Teilnummer des Angebots zu der des Listeneintrags passen.
# 0.6.391 (BEFUND-06390 H1): nur 1–9 bzw. I–X – eine größere Zahl in Klammern ist eine Folgennummer („(99)“), keine Teilnummer
PART_MARK = re.compile(r'\(\s*([1-9]|[IVX]{1,4})\s*\)\s*$')
_ROMAN = {'I': 1, 'II': 2, 'III': 3, 'IV': 4, 'V': 5, 'VI': 6, 'VII': 7, 'VIII': 8, 'IX': 9, 'X': 10}
PART_REASON = 'Teilnummer passt nicht'


def part_number(text):
    m = PART_MARK.search(str(text or ''))
    if not m:
        return None
    return int(m.group(1)) if m.group(1).isdigit() else _ROMAN.get(m.group(1))


def part_base(text):
    return norm(PART_MARK.sub('', str(text or '')))


def part_mismatch(episodes, own, hit):
    """True, wenn die Liste unter dem Namen von ``own`` mehrere Teile führt und die Teilnummer nicht zu ``hit`` passt."""
    base = part_base(own)
    if not base or sum(1 for e in episodes or [] if part_base(e.get('title')) == base) < 2:
        return False
    return part_number(own) != part_number(hit.get('title'))


def title_hit(episodes, offer_title, show_title):
    """(Folge, Grund) nur über den Folgentitel (eindeutig im Führer), ohne Datum."""
    import metadata
    own = metadata.episode_title(str(offer_title or ''), str(show_title or ''))
    key = episode_key(own)
    bare = BARE_NUMBER.match(str(own or ''))
    if bare:
        return _numbered_entry(episodes, int(bare.group(1)))
    if len(key) < MIN_KEY or key.replace(' ', '').isdigit() or key == episode_key(show_title):
        return None, 'kein eigener Folgentitel'
    hits = [e for e in episodes or [] if episode_key(e.get('title')) == key]
    if not hits:
        for variant, number in title_variants(own):
            vkey = episode_key(variant)
            if len(vkey) < MIN_KEY or vkey.replace(' ', '').isdigit() or vkey == episode_key(show_title):
                continue
            found = [e for e in episodes or [] if episode_key(e.get('title')) == vkey]
            if not found:
                continue
            if len(found) > 1:
                return None, 'Titel mehrdeutig'
            # 0.6.283 (BEFUND-06282 N1: „65. Lawinenhunde“ = S5E13 – der Vorsatz ist oft die fortlaufende Folgennummer; 598 von
            # 700 Ablehnungen passten genau zur Position im Führer, Das Dschungelbuch 0/101 zu Recht abgelehnt)
            if number is not None and found[0].get('episode') is not None and int(found[0]['episode']) != number \
               and running_number(episodes, found[0]) != number:
                return None, 'Nummer im Titel weicht ab'
            if part_mismatch(episodes, variant, found[0]):
                return None, PART_REASON
            return _unique_number(episodes, found[0])
        return None, 'Titel nicht im Episodenführer'
    if len(hits) > 1:
        return None, 'Titel mehrdeutig'
    if part_mismatch(episodes, own, hits[0]):
        return None, PART_REASON
    return _unique_number(episodes, hits[0])


# 0.6.287 (Probe 06286 b: „Schloss Einstein (1067)“ – die Liste führt die Folge als „Folge 1067“ [S27E15]): ein Angebot, dessen
# Folgentitel nur eine Nummer ist, passt zu genau einem Listeneintrag „Folge N“/„Episode N“ mit derselben Nummer – sonst offen.
BARE_NUMBER = re.compile(r'^\s*\(?\s*(\d{1,5})\s*\)?\s*$')
NUMBER_TITLE = re.compile(r'(?i)^\s*(?:folge|episode|ep\.?)\s*(\d{1,5})\s*$')


def _numbered_entry(episodes, number):
    found = [e for e in episodes or [] if (lambda m: m and int(m.group(1)) == number)(NUMBER_TITLE.match(str(e.get('title') or '')))]
    if not found:
        return None, 'kein eigener Folgentitel'
    if len(found) > 1:
        return None, 'Titel mehrdeutig'
    return _unique_number(episodes, found[0])


def position_entry(episodes, number):
    """0.6.291 (Probe 06291: Panda, Gorilla & Co. „(136)“ – die Nummer ist die fortlaufende Position in der Liste, Gegenprobe 58/58 und
    Schloss Einstein 67/67): Listeneintrag an fortlaufender Position ``number`` (Zählweise wie running_number), nur aus den lückenlosen
    Staffeln ab 1 (eine abgesetzte Staffel wie 51 hinten zählt nicht). None, wenn es ihn nicht gibt."""
    numbers = set()
    for x in episodes or []:
        try:
            s, n = int(x.get('season')), int(x.get('episode'))
        except (TypeError, ValueError):
            continue
        if s >= 1 and n >= 1:
            numbers.add((s, n))
    ordered = sorted(numbers)
    if not 1 <= number <= len(ordered):
        return None
    seasons, run = sorted({s for s, _ in ordered}), 0
    for s in seasons:
        if s != run + 1:
            break
        run = s
    season, episode = ordered[number - 1]
    if season > run:
        return None
    found = [x for x in episodes if (x.get('season'), x.get('episode')) == (season, episode)]
    return found[0] if len(found) == 1 else None


def running_number(episodes, e):
    """Fortlaufende Nummer der Folge im Führer (Staffel ≥ 1, nach Staffel und Folge, jede Nummer einmal), sonst None."""
    try:
        key = (int(e['season']), int(e['episode']))
    except (TypeError, ValueError, KeyError):
        return None
    numbers = set()
    for x in episodes or []:
        try:
            s, n = int(x.get('season')), int(x.get('episode'))
        except (TypeError, ValueError):
            continue
        if s >= 1 and n >= 1:
            numbers.add((s, n))
    ordered = sorted(numbers)
    return ordered.index(key) + 1 if key in numbers and key[0] >= 1 else None


def _unique_number(episodes, e):
    """0.6.283 (BEFUND-06282 N2: PUR+ S9E35 dreimal in der TVDB-Liste): eine mehrfach vergebene Staffel/Nummer belegt nichts."""
    if e.get('season') is None or not e.get('episode'):
        return e, ''
    same = sum(1 for x in episodes or [] if x.get('season') == e['season'] and x.get('episode') == e['episode'])
    return (None, 'Nummer mehrfach vergeben') if same > 1 else (e, '')


def season_alignment(episodes, confirmed, show_title):
    """{Staffel: [stimmt, widerspricht]} aus schon bestätigten Folgen [(Angebotstitel, Staffel, Folge)] derselben Reihe."""
    out = {}
    for title, season, episode in confirmed or []:
        e, _ = title_hit(episodes, title, show_title)
        if e is None or e.get('season') is None or not e.get('episode') or season is None or not episode:
            continue
        entry = out.setdefault(int(e['season']), [0, 0])
        entry[0 if (int(e['season']), int(e['episode'])) == (int(season), int(episode)) else 1] += 1
        if int(season) != int(e['season']):
            out.setdefault(int(season), [0, 0])[1] += 1
    return out


def aligned_seasons(alignment):
    return {s for s, (ok, bad) in (alignment or {}).items() if ok >= ALIGN_MIN and not bad}


def confirm_episode(episodes, offer_title, show_title, offer_day, tolerance=DATE_TOLERANCE, aligned=()):
    """(Folge, Grund): Folge = Eintrag des Episodenführers ({season, episode, title, date}) oder None. aligned: Staffeln, deren
    Zählung mit schon bestätigten Folgen übereinstimmt (aligned_seasons) – nur dort zählt eine Wiederholung."""
    e, why = title_hit(episodes, offer_title, show_title)
    if e is None:
        return None, why
    first = _day(e.get('date'))
    if not first or not offer_day:
        return None, 'ohne Datum'
    if e.get('season') is None or not e.get('episode'):
        return None, 'ohne Staffel/Folgennummer'
    if (first - offer_day).days > tolerance:
        if (first - offer_day).days <= PREVIEW_DAYS and int(e['season']) in set(aligned or ()):
            return e, PREVIEW_REASON
        return None, 'Angebot vor der Erstausstrahlung'
    if abs((offer_day - first).days) > tolerance:
        if int(e['season']) in set(aligned or ()):
            return e, REPEAT_REASON
        return None, 'Datum weicht ab (Wiederholung?)'
    return e, FIRST_REASON
