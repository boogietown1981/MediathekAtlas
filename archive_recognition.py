"""Werkerkennung für Archive.org-Uploads (0.5.82), aus Archive Media übernommen.

An Archive.org item is an upload, not a work: the same film exists in several uploads, a series
is spread over many of them, the title carries upload counters and release tags, and the "year"
is often the upload date. Until now MediathekAtlas kept the uploads as a plain list
(portal_sources.portal_items). This module puts works on top of them:

- search title for the databases (ArchiveMedia work_title_queries.provider_query_title):
  release tags, upload counters and episode markers are removed, the stored upload stays as it is,
- one work per film (title and year) or series (title), uploads of one series belong together
  (ArchiveMedia series_merge: equal title; after the check also equal reference id),
- the same reference check as every other platform (portal_enrichment over core.candidates,
  shared through reference_share),
- year repair (ArchiveMedia year_repair): when the upload's year finds nothing, the check runs
  once more without it; a unique hit supplies the year of the work,
- anime without a hit are asked at AniList (ArchiveMedia anime_match: unique near-exact title only).

Everything lives in ``archive_works.sqlite3``; the uploads are read from the main database and
never changed. Nothing here allows or starts a download.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path

import diagnostics
import portal_enrichment as engine
from archive_core import anime_match
from archive_core import catalog_identity as identity_rules
from archive_core import catalog_repair as repair_rules
from archive_core import video_triage

DB_NAME = 'archive_works.sqlite3'
SOURCE = 'internet_archive'
VALID_ID = re.compile(r'aw[0-9a-f]{16}')
ANIME_TTL = 30 * 86400
ANIME_RETRY = 6 * 3600

SCHEMA = """
CREATE TABLE IF NOT EXISTS archive_works(
 id TEXT PRIMARY KEY,
 kind TEXT NOT NULL,
 title TEXT NOT NULL,
 year INTEGER,
 duration REAL,
 genre TEXT NOT NULL DEFAULT '',
 summary TEXT NOT NULL DEFAULT '',
 poster TEXT NOT NULL DEFAULT '',
 series_id TEXT,
 seen REAL NOT NULL DEFAULT 0,
 year_claim INTEGER,
 year_state INTEGER NOT NULL DEFAULT 0,
 anime INTEGER NOT NULL DEFAULT 0,
 uploads INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS archive_work_items(
 item_id TEXT PRIMARY KEY,
 work_id TEXT NOT NULL,
 season INTEGER,
 episode INTEGER);
CREATE INDEX IF NOT EXISTS archive_work_items_work ON archive_work_items(work_id);
CREATE TABLE IF NOT EXISTS archive_anime(
 work_id TEXT PRIMARY KEY,
 checked REAL NOT NULL,
 title TEXT NOT NULL,
 payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS archive_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS archive_manual(
 item_id TEXT PRIMARY KEY,
 kind TEXT,
 title TEXT,
 year INTEGER,
 season INTEGER,
 episode INTEGER,
 category TEXT,
 updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS archive_triage(
 item_id TEXT PRIMARY KEY,
 category TEXT NOT NULL,
 origin TEXT NOT NULL,
 reason TEXT NOT NULL DEFAULT '');
"""
# L1/L2 (Bestandsaufnahme Archive Media 8.12.2026, ArchiveMedia assign_variant und video_triage.override):
# archive_manual hält Björns Korrekturen je Upload (Werk: Art/Titel/Jahr/Staffel/Folge; oder nur die Einordnung). Sie gelten
# bei jeder Neuberechnung vor der Automatik und werden nie automatisch geändert. archive_triage ist das Ergebnis der
# letzten Neuberechnung: Uploads, die kein Film und keine Serie sind (Trailer, Clips, Podcasts, Predigten), werden nicht
# als Werk bei IMDb/TVDB/TMDB nachgeschlagen – sonst wird ein Trailer „Titel (1984) Trailer“ als der Film erkannt.
PARSE_VERSION = 'p4'
CATEGORIES = ('main', 'clip', 'podcast', 'religious')
CATEGORY_LABELS = {'main': 'Film oder Serie', 'clip': 'Trailer, Clip oder Kurzvideo', 'podcast': 'Podcast oder Videocast',
                   'religious': 'Predigt, Gottesdienst oder Rezitation'}
TRIAGE_EXTRA = re.compile(r'(?i)\btv[ -]?spots?\b|dvd[ -]?trailers?\b|\btrailers?\d*\b|\bteasers?\b|\bfeaturettes?\b|'
                          r'\bopening credits\b|\bbloopers?\b|\bpromos?\b|\bpromotion(?:al)? videos?\b')
TRAILER_END = re.compile(r'(?i)\b(?:tv[ -])?trailers?\s*\d*\s*$')    # „Serie - Season 1 (1999) HBO TV Trailer“
# year_state: 0 = year of the upload not questioned yet, 1 = questioned, the year stays,
# 2 = the year of the upload found nothing, the work is matched without it (year repair).

ARCHIVE_COUNTER = re.compile(r'^0{2,}\d{2,4}[\s._-]+(.+)$')
SPLIT_COUNTER = re.compile(r'^(?:(?:0|[1-9]\d{0,2})[\s._-]+){1,3}\d{1,4}(?=[A-ZÀ-Þ])(.+)$')
SEASON = re.compile(r'(?i)\b(?:season|staffel|series)[\s._-]*(\d{1,2})\b')
YEAR_TAIL = re.compile(r'\s*[\[(]\s*((?:18|19|20)\d{2})\s*[\])]\s*$')
TECH_TAIL = re.compile(r'(?i)\s*[\[(]?\b(?:1080p|720p|480p|2160p|4k|x264|x265|h\.?264|h\.?265|hevc|blu-?ray|bdrip|dvdrip|vhsrip|webrip|web-dl|hdtv|'
                       r'full movie|ganzer film|complete series|komplette serie|german|deutsch|english|dub|sub(?:bed)?|remastered)\b[\])]?\s*$')
ANIME_HINT = re.compile(r'(?i)\b(?:anime|ova|oav|manga|fansub|sub(?:bed)? ?ita|dual audio)\b')
# Nachtlauf 8./9.12.2026 (Probe mit 11.657 Archive.org-Titeln, werkzeuge/ia-probe): Titel, die die Datenbanken bisher mit
# Anhängen gefragt wurden. Jeder Schritt schneidet nur, wenn davor ein sinnvoller Titel bleibt.
WITH_TRAILERS = re.compile(r'(?i)\s*[\[(]?\s*(?:with|\+|&|and|inkl\.?|mit)\s+(?:the\s+|all\s+|original\s+|bonus\s+)*trailers?\s*[\])]?')
YEAR_PREFIX = re.compile(r'^\s*((?:18|19|20)\d{2})(?:\s*[-–]\s+|\.\s+)(?P<rest>.+)$')    # not „2001: A Space Odyssey“
YEAR_INSIDE = re.compile(r'(?i)\s*[\[(]\s*((?:18|19|20)\d{2})(?:\s+(?:tv[ -])?(?:series|serie|film|movie))?\s*[\])]')
# „(2004-2006)“, „(1983-90)“, „(1999 - present)“: a run of years is a series (at most 40 years; an archive film
# „Lost Landscapes (1897-2025)“ stays a film)
YEAR_RANGE = re.compile(r'(?i)\s*[\[(]\s*((?:18|19|20)\d{2})\s*[-–]\s*((?:18|19|20)?\d{2}|present|heute|now)?\s*[\])]')
COLLECTION_TAIL = re.compile(r'(?i)\s*[-–:]?\s*(?:the\s+)?complete\s+collection\s*$')
SEASON_TAIL = re.compile(r'\s+S(\d{1,2})$')
# Nachtlauf 9.12. (Probe: „You Asked For It - 26 July 1951“ ×8, „Howdy Doody - 1 November 1951“, „Stump the Stars -
# 13 May 1963 (…)“, „''Ozzie and Harriet'' - … (Aired 23 November 1960)“): a show named by its broadcast date. Only a
# full date (day, month, year) counts; the rebuild makes it a series only if the same name has two different dates.
_MONTH_NAMES = ('january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december')
_MONTH = r'(?P<mon>%s|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\.?' % '|'.join(_MONTH_NAMES)
AIR_DATE = re.compile(r'(?i)(?:\(\s*(?:aired\s+)?|\b(?:aired\s+)?)(?:'
                      r'(?P<d1>[0-3]?\d)(?:st|nd|rd|th)?\s+(?:of\s+)?' + _MONTH + r',?\s+(?P<y1>(?:19|20)\d{2})'
                      r'|' + _MONTH.replace('mon>', 'mon2>') + r'\s+(?P<d2>[0-3]?\d)(?:st|nd|rd|th)?,?\s+(?P<y2>(?:19|20)\d{2})'
                      r'|(?P<n1>[01]?\d)/(?P<n2>[0-3]?\d)/(?P<y3>(?:19|20)\d{2}))\b')
QUOTED_SHOW = re.compile(r"(?:''|[\"“„])([^'\"“”„]{2,80})(?:''|[\"”“])")


# „VICTORY AT SEA part 1 of 4“, „1979. Mathias Sandorf (Teil 1)“: parts of one work. „Gangs of Wasseypur - Part 2 (2012)“
# is a film of its own – so only „part N of M“ always counts; „(Teil N)“ only when the rebuild sees two parts.
PART_OF = re.compile(r'(?i)\s*[-–,]?\s*\b(?:part|teil|pt\.?)\s*(\d{1,2})\s+(?:of|von|/)\s+(\d{1,2})\b.*$')
DASH_YEAR = re.compile(r'\s+[-–]\s+((?:18|19|20)\d{2})(?=\s+[-–]\s+|\s*$)')
PART_PAREN = re.compile(r'(?i)\s*\(\s*(?:part|teil)\s*(\d{1,2})\s*\)\s*$')


EPISODE_ROMANCE = re.compile(r'(?i)\b(?:episodio|[ée]pisode|episodi)\s*(\d{1,3})\b')
STRONG_TAGS = (r'dub|dubbed|subbed|subtitled|subtitles|subs|untertitel(?:t)?|omu|vose|vostfr|dublado|legendado|doblada|'
               r'avi|mkv|mp4|m4v|3gp|ogv|divx|xvid|dvdrip|bdrip|webrip|vhsrip|hdtv|colou?rized|remaster(?:ed)?|'
               r'\d{3,4}x\d{3,4}|\d+h\s*\d+m|\d{3,4}[pi]|full\s+hd|hd|dual\s+audio|english\s+(?:dub|subs?)')
LANG_TAGS = (r'english|german|deutsch|french|fran[cç]ais|spanish|italian|japanese|castellano|espa[nñ]ol|portugu[eê]s|pt-br|'
             r'vo|ve|vf|ov|sd|uhd|uncut|restored|silent|stumm|intert[ií]tulos[^)\]]*|intertitles|color|colou?r|b&w|'
             r'(?:english|japanese|german|spanish|french|italian)\s+language|language|[\d.+]+\s*(?:ch|channel)?')
_ANY = r'(?:' + STRONG_TAGS + '|' + LANG_TAGS + r')'
# a whole bracket of tags at the end: „(1080p) (English + Japanese)“, „[Dubbed]“, „(1h 22m, 640x464)“
TAG_GROUP = re.compile(r'(?i)\s*[\[(](?:\s*' + _ANY + r'\b[\s,&/+.-]*(?:and|und|with|in|en|y|e)?\s*)+[\])]\s*$')
# tags without brackets: only the unambiguous ones (a title may end in „Japanese“), languages only after „ - “
TAG_TAIL = re.compile(r'(?i)(?:\s+[-–]\s+(?:' + _ANY + r')\b(?:[\s,&/+.-]+' + _ANY + r'\b)*|'
                      r'[\s.]+(?:' + STRONG_TAGS + r')\b(?:[\s,&/+.-]+' + _ANY + r'\b)*)[\s.]*$')
BARE_YEAR = re.compile(r'[\s.]+((?:18|19|20)\d{2})[\s.]*$')
# Runde 3 (Probe 9.12.): „Driller Killer-Uncut“, „Last Man on Earth-hd“ (Anhang ohne Leerzeichen), „Adı Vasfiye, Turkish
# Movie“, „The Ten Commandments / Blu-ray / x264 / MKV / 720p“, „Home Movie: 003321“ (171 Privataufnahmen ohne Titel)
JOINED_TAG = re.compile(r'(?i)(?<=[A-Za-z0-9])[-_](?:uncut|hd|sd|uncensored|remastered|colou?rized|restored|dvd|vhs)$')
LANG_MOVIE = re.compile(r'(?i),?\s+(?:turkish|hindi|telugu|tamil|malayalam|bengali|punjabi|kannada|marathi|urdu|arabic|egyptian|'
                        r'korean|chinese|iranian|persian|russian|nigerian|nollywood|bollywood|filipino|tagalog|thai|indonesian|'
                        r'greek|polish|yugoslav|soviet)\s+(?:full\s+)?(?:feature\s+)?(?:movie|film)s?$')
SLASH_TECH = re.compile(r'(?i)^(?:blu-?ray|dvd|dvdrip|bdrip|webrip|web-dl|vhs|x26[45]|h\.?26[45]|hevc|xvid|divx|avi|mkv|mp4|'
                        r'\d{3,4}[pi]|4k|uhd|hd|sd|ac3|dts|aac|commentary|subs?|subtitles|dual audio|multi)$')
HOME_MOVIE = re.compile(r'(?i)^\s*home[ -]?movies?\s*[:#-]?\s*\d{2,}\s*$')
LEAD_GROUP = re.compile(r'^\s*\[[A-Za-z0-9 ._-]{1,20}\]\s*')
WHOLE_SERIES = re.compile(r'(?i)\s*[\[(]?\s*\b(?:the\s+)?(?:complete|full|entire|whole)\s+(?:tv\s+)?series\b(?:\s+\d{1,2})?[\])]?|'
                          r'\s*[\[(]?\s*\ball\s+episodes\b(?:\s+collection)?[\])]?|\s*[\[(]?\s*\bkomplette\s+serie\b[\])]?')


def connect(root):
    db = sqlite3.connect(Path(root) / DB_NAME, timeout=15)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def _meta(db, key, default=''):
    row = db.execute('SELECT value FROM archive_meta WHERE key=?', (key,)).fetchone()
    return row[0] if row else default


SPEC = engine.Spec(name='Internet Archive', key='archive', items='archive_works', checks='archive_reference_checks',
                   connect=connect, valid_id=lambda v: bool(VALID_ID.fullmatch(v)),
                   last_success=lambda db: _meta(db, 'last_success', '0'))


def title_key(value):
    return anime_match.folded(value)


def query_title(value):
    """ArchiveMedia provider_query_title: release tags and upload counters away, nothing else."""
    original = str(value or '').strip()
    clean = repair_rules.release_title(original)
    match = ARCHIVE_COUNTER.match(clean) or SPLIT_COUNTER.match(clean)
    if match and identity_rules.meaning_title(match.group(1)):
        return match.group(1).strip()
    return clean


def parse(raw_title, year=None):
    """Upload title -> what the databases are asked: title, year, film or series, episode marks."""
    title = identity_rules.normalize_title(query_title(raw_title))
    season = episode = None
    kind = 'movie'
    mark = identity_rules.EPISODE.search(title)
    if mark:
        try:
            season = int(mark.group('s') or mark.group('s2') or 1)
            episode = int(mark.group('e') or mark.group('e2') or mark.group('e3'))
        except (TypeError, ValueError):
            season = episode = None
    head = title[:mark.start()] if mark else title
    found = SEASON.search(head if mark else title)
    if found:
        season = int(found.group(1))
        head = (head if mark else title)[:found.start()]
    if (mark or found) and identity_rules.meaning_title(head.strip(' -._:,(')):
        # Only a labelled episode or season makes a series; the part before the label is its name.
        kind, title = 'series', head.strip(' -._:,([')
    else:
        season = episode = None
    claimed = None
    # Nachtlauf 8./9.12.: „Titel (with Trailers)“, „1924 - Titel - Regie - VOSE“, „Titel (1983) Anhang“, „Serie Complete Series“
    raw = str(raw_title or '').strip()
    if raw[:1] in '"“„' and kind == 'movie':
        # „"Go West" (1925) starring Buster Keaton“: the quoted part is the title, the rest is cast and credits
        quoted = re.match(r'^["“„]([^"“”]{2,160})["”“]\s*(.*)$', raw)
        found_year = YEAR_INSIDE.match(quoted.group(2)) if quoted else None
        if quoted and identity_rules.meaning_title(quoted.group(1)) and (found_year or not quoted.group(2).strip()):
            # only „"Titel" (Jahr) …“ or „"Titel"“: „"Mister Ed" - Ed the Beneficiary“ is an episode, not a film „Mister Ed“
            title = identity_rules.normalize_title(quoted.group(1))
            if found_year:
                claimed = int(found_year.group(1))
        else:
            title = title.replace('"', '').replace('”', '').replace('“', '').strip()
    if kind == 'movie':
        romance = EPISODE_ROMANCE.search(title)
        head = re.split(r'\s+[-–]\s+', title[:romance.start()].strip(' -._:,'))[-1] if romance else ''
        lead_year = YEAR_PREFIX.match(head) if head else None
        head = lead_year.group('rest').strip(' -._:,') if lead_year and identity_rules.meaning_title(lead_year.group('rest')) else head
        if romance and identity_rules.meaning_title(head):
            kind, title, season, episode = 'series', head, 1, int(romance.group(1))
            if lead_year:
                claimed = int(lead_year.group(1))
    part_of = None
    part = PART_OF.search(title) if kind == 'movie' else None
    if part and 1 <= int(part.group(1)) <= int(part.group(2)) and identity_rules.meaning_title(title[:part.start()].strip(' -._:,')):
        title, part_of = title[:part.start()].strip(' -._:,'), int(part.group(1))
    lead_group = LEAD_GROUP.match(title)
    if lead_group and identity_rules.meaning_title(title[lead_group.end():]):
        title = title[lead_group.end():]
    stripped = WITH_TRAILERS.sub(' ', title).strip(' -._')
    if identity_rules.meaning_title(stripped):
        title = ' '.join(stripped.split())
    whole = WHOLE_SERIES.search(title)
    if whole and kind == 'movie' and identity_rules.meaning_title(title[:whole.start()].strip(' -._:,([')):
        kind, title = 'series', title[:whole.start()].strip(' -._:,([')
    lead = YEAR_PREFIX.match(title)
    if lead:
        rest = lead.group('rest').strip()
        first = re.split(r'\s+[-–]\s+', rest)[0].strip(' -._:,')
        if identity_rules.meaning_title(first) and not first.isdigit():
            claimed, title = int(lead.group(1)), first
    run = YEAR_RANGE.search(title)
    if run and identity_rules.meaning_title(title[:run.start()].strip(' -._:,')):
        start, end = int(run.group(1)), run.group(2) or ''
        end_year = int(end) if end.isdigit() and len(end) == 4 else (start // 100 * 100 + int(end)) if end.isdigit() else None
        if end_year is not None and end_year < start:
            end_year += 100
        if end_year is None or 0 < end_year - start <= 40:
            claimed = claimed or start
            title = title[:run.start()].strip(' -._:,')
            if kind == 'movie' and end_year is not None:
                kind = 'series'
    inside = YEAR_INSIDE.search(title)
    if inside and identity_rules.meaning_title(title[:inside.start()].strip(' -._:,')):
        claimed = claimed or int(inside.group(1))
        if kind == 'movie' and re.search(r'(?i)\bseries|\bserie\b', inside.group(0)):
            kind = 'series'    # „Pathfinders (1972 Series)“
        title = title[:inside.start()].strip(' -._:,')
    square = re.search(r'\s*\[[^\[\]]{1,80}\]\s*$', title)
    if square and identity_rules.meaning_title(title[:square.start()].strip(' -._:,')):
        title = title[:square.start()].strip(' -._:,')    # „Seduction [Erotikon]“: second title or tag in square brackets
    collection = COLLECTION_TAIL.search(title)
    if collection and identity_rules.meaning_title(title[:collection.start()].strip(' -._:,')):
        title = title[:collection.start()].strip(' -._:,')
    season_tail = SEASON_TAIL.search(title)
    if season_tail and kind == 'series' and season is None and identity_rules.meaning_title(title[:season_tail.start()]):
        season, title = int(season_tail.group(1)), title[:season_tail.start()].strip(' -._:,')
    tagged = False
    for _ in range(4):
        group = TAG_GROUP.search(title) or TAG_TAIL.search(title)
        if group and identity_rules.meaning_title(title[:group.start()].strip(' -._:,')):
            title, tagged = title[:group.start()].strip(' -._:,'), True
            continue
        break
    if ' / ' in title:
        parts = [x.strip() for x in title.split(' / ')]
        cut = next((n for n, x in enumerate(parts) if n and SLASH_TECH.match(x)), None)
        if cut and identity_rules.meaning_title(' / '.join(parts[:cut])):
            title = ' / '.join(parts[:cut])
    for pattern in (JOINED_TAG, LANG_MOVIE):
        found = pattern.search(title)
        if found and identity_rules.meaning_title(title[:found.start()].strip(' -._:,')):
            title = title[:found.start()].strip(' -._:,')
    if title.count('(') > title.count(')'):
        cut = title.rfind('(')
        if identity_rules.meaning_title(title[:cut].strip(' -._:,')):
            title = title[:cut].strip(' -._:,')
    # a bare year only counts behind removed tags or between dots („Walled In 2009 Dvdrip“, „Titel. 1957. 720p“) –
    # „Death Race 2000“ keeps its number
    bare = BARE_YEAR.search(title)
    if bare and (tagged or '.' in title[bare.start():bare.start() + 2]) and identity_rules.meaning_title(title[:bare.start()].strip(' -._:,')):
        claimed = claimed or int(bare.group(1))
        title = title[:bare.start()].strip(' -._:,')
    for _ in range(4):
        tail = YEAR_TAIL.search(title)
        if tail and title[:tail.start()].strip(' -._'):
            claimed = claimed or int(tail.group(1))
            title = title[:tail.start()].strip(' -._')
            continue
        tech = TECH_TAIL.search(title)
        if tech and identity_rules.meaning_title(title[:tech.start()].strip(' -._')):
            title = title[:tech.start()].strip(' -._')
            continue
        break
    try:
        year = int(year) if year else None
    except (TypeError, ValueError):
        year = None
    # A year written into the title is the uploader's statement about the work; the item's own
    # year is often the upload date.
    if not claimed and kind == 'movie':
        # „The Odyssey - 1997 - Part 1 of 2 - AVI“, „Metropolis - 1927“: the release cleaner drops the year segment
        dash = DASH_YEAR.search(raw)
        if dash and identity_rules.meaning_title(raw[:dash.start()].strip(' -._:,"')):
            claimed = int(dash.group(1))
    year = claimed or (year if year and 1880 <= year <= 2100 else None)
    result = {'title': title[:240], 'year': year, 'kind': kind, 'season': season, 'episode': episode}
    if part_of:
        result['part'] = part_of
    elif kind == 'movie':
        part = PART_PAREN.search(title)
        if part:
            if identity_rules.meaning_title(title[:part.start()].strip(' -._:,')):
                # decided in rebuild: a part only if the same title and year has another part number
                result['part_candidate'] = (title[:part.start()].strip(' -._:,')[:240], int(part.group(1)))
    return result


def air_date(raw_title):
    """(show name, ISO date) for an upload named by its broadcast date, else None.

    „You Asked For It - 26 July 1951“ → („You Asked For It“, „1951-07-26“); „1960's TV: ''Ozzie and Harriet'' (Sitcom,
    4 November 1964, …)“ → the quoted name. Numeric dates (11/10/1996) count only with a four-digit year; their day/month
    order is unknown, so the date stays a mark without month. A name that is only a word or a number is no show.
    """
    raw = ' '.join(str(raw_title or '').split())[:250]
    found = AIR_DATE.search(raw)
    if not found:
        return None
    quoted = QUOTED_SHOW.search(raw[:found.start()] + ' ' + raw[found.end():])
    if quoted and QUOTED_SHOW.search(raw[:found.start()]):
        name = quoted.group(1)
    else:
        name = re.split(r'\s*\((?:episode|sitcom|aired)\b', re.sub(r'^\([^()]{1,40}\)\s*', '', raw[:found.start()]), flags=re.I)[0]
        name = re.sub(r'\s*[-–:,(]\s*$', '', name.strip()).strip(' -–:,(')
        name = re.sub(r"^''|''$", '', name).strip()
    # „Wednesday, 24th March 1915: …“ is a date, not a show „Wednesday“; „(Sender) Sendung (9/4/2016)“ names the station first
    name = re.sub(r'(?i)[\s,]*\b(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?\.?[\s,]*$', '', name).strip(' -–:,(')
    name = parse(name)['title'] if name else ''
    if not identity_rules.meaning_title(name) or len(name.split()) < 2 and len(name) < 6:
        return None
    if found.group('y3'):
        day = '%s/%s' % (found.group('n1'), found.group('n2'))
        return name, '%s-%s' % (found.group('y3'), day)
    month = found.group('mon') or found.group('mon2')
    number = next(i for i, m in enumerate(_MONTH_NAMES, 1) if m.startswith(month.lower().rstrip('.')[:3]))
    return name, '%s-%02d-%02d' % (found.group('y1') or found.group('y2'), number, int(found.group('d1') or found.group('d2')))


def triage(raw_title):
    """(category, reason) of an upload: 'main' = film or series, else a format that is not looked up.

    ArchiveMedia video_triage.classify, plus: „Titel (with Trailers)“ is a film with trailers, not a trailer
    (Probe 8.12.: 9 Uploads); „TV Spot“, „DVDTrailer“, „Trailer 2“ are trailers (Probe: Titel (1975) TV Spot → Film).
    """
    title = ' '.join(str(raw_title or '').split())[:250]
    cleaned = WITH_TRAILERS.sub(' ', title)
    category, reason = video_triage.classify(cleaned)
    if category == 'main' and HOME_MOVIE.match(cleaned):
        return 'clip', 'Private Aufnahme ohne Titel (Home Movie mit Nummer)'
    if category == 'main' and (TRIAGE_EXTRA.search(cleaned) and not video_triage.FEATURE.search(cleaned)
                               or TRAILER_END.search(cleaned)):
        category, reason = 'clip', 'Trailer, TV-Spot oder Teaser im Titel'
    return category, reason


def manual_entry(kind, title, year=None, season=None, episode=None):
    """Checked manual assignment (ArchiveMedia assign_variant): raises ValueError with a German text."""
    title = ' '.join(str(title or '').split())[:160]
    if not identity_rules.meaning_title(title):
        raise ValueError('Bitte einen aussagekräftigen Film- oder Serientitel eingeben')
    if kind not in ('movie', 'series'):
        raise ValueError('Bitte Film oder Serie auswählen')
    def number(value, low, high, label):
        if value in ('', None):
            return None
        try:
            value = int(value)
        except (TypeError, ValueError):
            raise ValueError('Ungültige Angabe: ' + label) from None
        if not low <= value <= high:
            raise ValueError(label + ' außerhalb des Bereichs')
        return value
    year = number(year, 1880, 2100, 'Jahr')
    if kind == 'series':
        season, episode = number(season, 0, 99, 'Staffel'), number(episode, 1, 999, 'Folge')
        if (season is None) != (episode is None):
            raise ValueError('Staffel und Folge bitte beide angeben oder beide leer lassen')
    else:
        season = episode = None
    return {'kind': kind, 'title': title, 'year': year, 'season': season, 'episode': episode}


def work_id(kind, title, year):
    key = '%s\x00%s\x00%s' % (kind, title_key(title), year if kind == 'movie' and year else '')
    return 'aw' + hashlib.sha1(key.encode()).hexdigest()[:16]


def rebuild(root, uploads, now=None):
    """Recompute works from all stored uploads (dicts with id, title, year, description)."""
    now = time.time() if now is None else float(now)
    works, members, sorted_out = {}, {}, {}
    db = connect(root)
    try:
        manual = {r['item_id']: dict(r) for r in db.execute('SELECT * FROM archive_manual')}
    finally:
        db.close()
    uploads = [item for item in uploads if isinstance(item, dict) and item.get('id')]
    # shows named by broadcast date: a series only if the same name comes with two different dates
    dated = {str(item['id']): air_date(item.get('title')) for item in uploads}
    dates = {}
    for found in filter(None, dated.values()):
        dates.setdefault(title_key(found[0]), set()).add(found[1])
    parsed_all, parts = {}, {}
    for item in uploads:
        parsed = parsed_all[str(item['id'])] = parse(item.get('title'), item.get('year'))
        found = parsed.get('part_candidate')
        if found:
            parts.setdefault((title_key(found[0]), parsed['year']), set()).add(found[1])
    for item in uploads:
        fixed = manual.get(str(item['id'])) or {}
        if fixed.get('title'):
            parsed = {k: fixed[k] for k in ('kind', 'title', 'year', 'season', 'episode')}
        else:
            category, reason = (fixed['category'], 'Von Hand eingeordnet') if fixed.get('category') else triage(item.get('title'))
            if category != 'main':
                sorted_out[str(item['id'])] = (category, 'manual' if fixed.get('category') else 'auto', reason)
                continue
            parsed = parsed_all[str(item['id'])]
            show = dated.get(str(item['id']))
            if show and parsed['kind'] == 'movie' and len(dates.get(title_key(show[0]), ())) >= 2:
                parsed = {'kind': 'series', 'title': show[0], 'year': None, 'season': None, 'episode': None}
            candidate = parsed.get('part_candidate')
            if candidate and len(parts.get((title_key(candidate[0]), parsed['year']), ())) >= 2:
                parsed = dict(parsed, title=candidate[0], part=candidate[1])
        if not identity_rules.meaning_title(parsed['title']):
            continue
        wid = work_id(parsed['kind'], parsed['title'], parsed['year'])
        work = works.setdefault(wid, {'kind': parsed['kind'], 'titles': Counter(), 'year': parsed['year'] if parsed['kind'] == 'movie' else None,
                                      'summary': '', 'anime': False, 'uploads': 0})
        work['titles'][parsed['title']] += 1
        work['uploads'] += 1
        text = ' '.join(str(item.get('description') or '').split())[:2000]
        if len(text) > len(work['summary']):
            work['summary'] = text
        if ANIME_HINT.search(str(item.get('title') or '') + ' ' + text) or anime_match.script_hint(item.get('title'))[0] == 'ja':
            work['anime'] = True
        members[str(item['id'])] = (wid, parsed['season'], parsed['episode'])
    db = engine._conn(SPEC, root)
    try:
        with db:
            known = {r['id']: r for r in db.execute('SELECT id,year_claim,year_state FROM archive_works')}
            for wid, work in works.items():
                title = work['titles'].most_common(1)[0][0]
                old = known.get(wid)
                state = old['year_state'] if old and old['year_claim'] == work['year'] else 0
                db.execute("""INSERT INTO archive_works(id,kind,title,year,summary,seen,year_claim,year_state,anime,uploads)
                    VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,year=excluded.year,
                    summary=excluded.summary,seen=excluded.seen,year_claim=excluded.year_claim,year_state=excluded.year_state,
                    anime=excluded.anime,uploads=excluded.uploads""",
                           (wid, work['kind'], title, None if state == 2 else work['year'], work['summary'], now,
                            work['year'], state, int(work['anime']), work['uploads']))
            gone = [wid for wid in known if wid not in works]
            for wid in gone:
                db.execute('DELETE FROM archive_works WHERE id=?', (wid,))
                db.execute('DELETE FROM archive_reference_checks WHERE item_id=?', (wid,))
                db.execute('DELETE FROM archive_anime WHERE work_id=?', (wid,))
            db.execute('DELETE FROM archive_work_items')
            db.executemany('INSERT INTO archive_work_items(item_id,work_id,season,episode) VALUES(?,?,?,?)',
                           [(item_id, wid, s, e) for item_id, (wid, s, e) in members.items()])
            db.execute('DELETE FROM archive_triage')
            db.executemany('INSERT INTO archive_triage(item_id,category,origin,reason) VALUES(?,?,?,?)',
                           [(item_id,) + entry for item_id, entry in sorted_out.items()])
            db.execute("INSERT INTO archive_meta(key,value) VALUES('last_success',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(now),))
    finally:
        db.close()
    return {'uploads': len(members), 'works': len(works), 'removed': len(gone)}


def sync(root, c, now=None):
    """Rebuild when the stored uploads changed (main database connection ``c``); cheap otherwise."""
    row = c.execute('SELECT COUNT(*),MAX(updated) FROM portal_items WHERE source=?', (SOURCE,)).fetchone()
    # PARSE_VERSION: a new title rule recomputes the works once; manual changes reset the signature (resync)
    signature = '%s:%s:%s' % (PARSE_VERSION, row[0], row[1])
    db = connect(root)
    try:
        if _meta(db, 'signature') == signature:
            return None
    finally:
        db.close()
    uploads = []
    for payload, in c.execute('SELECT metadata FROM portal_items WHERE source=?', (SOURCE,)):
        try:
            uploads.append(json.loads(payload))
        except ValueError:
            continue
    result = rebuild(root, uploads, now)
    db = connect(root)
    try:
        with db:
            db.execute("INSERT INTO archive_meta(key,value) VALUES('signature',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (signature,))
    finally:
        db.close()
    return result


def resync(root, c, now=None):
    """Recompute at once (after a manual change), whatever the stored signature says."""
    db = connect(root)
    try:
        with db:
            db.execute("DELETE FROM archive_meta WHERE key='signature'")
    finally:
        db.close()
    return sync(root, c, now)


def _upload(c, item_id):
    item_id = str(item_id or '')[:200]
    row = c.execute('SELECT metadata FROM portal_items WHERE source=? AND external_id=?', (SOURCE, item_id)).fetchone() \
        if item_id else None
    if not row:
        row = c.execute('SELECT metadata FROM portal_items WHERE source=? AND id=?', (SOURCE, item_id)).fetchone() if item_id else None
    if not row:
        raise ValueError('Archive.org-Upload nicht gefunden')
    try:
        item = json.loads(row[0])
    except ValueError:
        raise ValueError('Archive.org-Upload nicht lesbar') from None
    return item


def _target(root, kind, title, year):
    """The work a (manual) entry joins: existing work with its uploads and reference, or a new one."""
    wid = work_id(kind, title, year if kind == 'movie' else None)
    works, members, reports, anime = _load(root)
    group = _groups(works, reports, anime)
    if wid not in works:
        return {'work_id': wid, 'exists': False, 'title': title, 'kind': kind, 'year': year if kind == 'movie' else None,
                'uploads': 0, 'reference': None}
    head = group[wid]
    size = sum(w['uploads'] for k, w in works.items() if group[k] == head)
    public = _public(works[wid], reports.get(wid) or reports.get(head), anime.get(wid) or anime.get(head), size, head)
    return {'work_id': wid, 'exists': True, 'title': public['title'], 'kind': kind, 'year': public['year'],
            'uploads': size, 'reference': public['reference'], 'status': public['status']}


def assignment(root, c, item_id):
    """What the app made of one upload and what Björn set by hand (no provider traffic)."""
    item = _upload(c, item_id)
    db = connect(root)
    try:
        fixed = db.execute('SELECT * FROM archive_manual WHERE item_id=?', (str(item['id']),)).fetchone()
        sorted_out = db.execute('SELECT category,origin,reason FROM archive_triage WHERE item_id=?', (str(item['id']),)).fetchone()
        member = db.execute('SELECT work_id,season,episode FROM archive_work_items WHERE item_id=?', (str(item['id']),)).fetchone()
    finally:
        db.close()
    category, reason = triage(item.get('title'))
    auto = parse(item.get('title'), item.get('year'))
    current = _target(root, auto['kind'], auto['title'], auto['year'])
    if member:
        work = _work(root, member['work_id'])
        if work:
            current = _target(root, work['kind'], work['title'], work['year_claim'] if work['kind'] == 'movie' else None)
            current.update(season=member['season'], episode=member['episode'])
    return {'id': str(item['id']), 'upload_title': str(item.get('title') or '')[:300], 'upload_year': item.get('year'),
            'automatic': dict(auto, category=category, category_reason=reason, category_label=CATEGORY_LABELS[category]),
            'manual': {k: fixed[k] for k in ('kind', 'title', 'year', 'season', 'episode', 'category')} if fixed else None,
            'category': ({'category': sorted_out['category'], 'origin': sorted_out['origin'], 'reason': sorted_out['reason'],
                          'label': CATEGORY_LABELS.get(sorted_out['category'], sorted_out['category'])} if sorted_out
                         else {'category': 'main', 'origin': 'manual' if fixed and fixed['category'] == 'main' else 'auto',
                               'reason': '', 'label': CATEGORY_LABELS['main']}),
            'work': current if member else None, 'labels': CATEGORY_LABELS}


def assign(root, c, item_id, payload, *, apply=False, now=None):
    """L1: preview (apply=False) or save Björn's assignment of one upload to a film or a series episode."""
    item = _upload(c, item_id)
    entry = manual_entry(payload.get('kind'), payload.get('title'), payload.get('year'), payload.get('season'), payload.get('episode'))
    target = _target(root, entry['kind'], entry['title'], entry['year'])
    result = {'id': str(item['id']), 'entry': entry, 'target': target, 'saved': False}
    if not apply:
        return result
    db = connect(root)
    try:
        with db:
            db.execute("""INSERT INTO archive_manual(item_id,kind,title,year,season,episode,category,updated) VALUES(?,?,?,?,?,?,NULL,?)
                ON CONFLICT(item_id) DO UPDATE SET kind=excluded.kind,title=excluded.title,year=excluded.year,
                season=excluded.season,episode=excluded.episode,category=NULL,updated=excluded.updated""",
                       (str(item['id']), entry['kind'], entry['title'], entry['year'], entry['season'], entry['episode'],
                        time.time() if now is None else float(now)))
    finally:
        db.close()
    resync(root, c, now)
    result.update(saved=True, target=_target(root, entry['kind'], entry['title'], entry['year']))
    return result


def set_category(root, c, item_id, category, now=None):
    """L2: Einordnung von Hand (main/clip/podcast/religious) oder zurück zur Automatik ('auto')."""
    item = _upload(c, item_id)
    if category not in CATEGORIES + ('auto',):
        raise ValueError('Ungültige Einordnung')
    db = connect(root)
    try:
        with db:
            if category == 'auto':
                db.execute('UPDATE archive_manual SET category=NULL WHERE item_id=?', (str(item['id']),))
                db.execute('DELETE FROM archive_manual WHERE item_id=? AND title IS NULL AND category IS NULL', (str(item['id']),))
            else:
                # a new Einordnung replaces a manual work assignment of the same upload (one decision per upload)
                db.execute("""INSERT INTO archive_manual(item_id,category,updated) VALUES(?,?,?)
                    ON CONFLICT(item_id) DO UPDATE SET kind=NULL,title=NULL,year=NULL,season=NULL,episode=NULL,
                    category=excluded.category,updated=excluded.updated""",
                           (str(item['id']), category, time.time() if now is None else float(now)))
    finally:
        db.close()
    resync(root, c, now)
    return assignment(root, c, item['id'])


def undo(root, c, item_id, now=None):
    """Remove every manual decision about one upload; the automatic result applies again."""
    item = _upload(c, item_id)
    db = connect(root)
    try:
        with db:
            removed = db.execute('DELETE FROM archive_manual WHERE item_id=?', (str(item['id']),)).rowcount
    finally:
        db.close()
    resync(root, c, now)
    return dict(assignment(root, c, item['id']), removed=bool(removed))


def _work(root, wid):
    db = engine._conn(SPEC, root)
    try:
        row = db.execute('SELECT * FROM archive_works WHERE id=?', (wid,)).fetchone()
    finally:
        db.close()
    return dict(row) if row else None


def _set_year(root, wid, year, state):
    db = connect(root)
    try:
        with db:
            db.execute('UPDATE archive_works SET year=?,year_state=? WHERE id=?', (year, state, wid))
    finally:
        db.close()


def selected(report):
    """The unique reference of a report, or None."""
    if not isinstance(report, dict) or report.get('status') != 'candidate':
        return None
    return next((r for r in report.get('references') or [] if r.get('eligible')), None)


def enrich(root, item_id, settings, *, lookup=None, now=None, force=False, anime_lookup=None):
    """Reference check of one work, with year repair and the AniList question for anime."""
    now = time.time() if now is None else float(now)
    report = engine.enrich(SPEC, root, item_id, settings, lookup=lookup, now=now, force=force)
    work = _work(root, item_id)
    if work and work['kind'] == 'movie' and work['year'] and (work['year_state'] == 0 or force) and not selected(report) \
            and report.get('status') in ('no_match', 'review'):
        # Year repair: Archive.org often carries the upload date. Ask once without the year;
        # only a unique hit counts (remakes of the same name stay "review").
        _set_year(root, item_id, None, 2)
        second = engine.enrich(SPEC, root, item_id, settings, lookup=lookup, now=now, force=force)
        if selected(second):
            report = second
        else:
            _set_year(root, item_id, work['year'], 1)
            report = engine.enrich(SPEC, root, item_id, settings, lookup=lookup, now=now, force=False)
    if work and work['anime'] and not selected(report):
        _anime(root, work, now, anime_lookup, force)
    return report


def _anime(root, work, now, lookup, force):
    db = connect(root)
    try:
        old = db.execute('SELECT checked,title,payload FROM archive_anime WHERE work_id=?', (work['id'],)).fetchone()
    finally:
        db.close()
    if old and not force and old['title'] == work['title']:
        age = now - old['checked']
        if age < (ANIME_TTL if json.loads(old['payload']).get('id') else ANIME_RETRY):
            return
    try:
        hit = (lookup or anime_match.lookup_anime)(work['title'], work['year_claim'])
    except Exception:
        return    # AniList not reachable: ask again with the next round, store nothing
    payload = {}
    if hit:
        media = hit['media']
        titles = media.get('title') or {}
        payload = {'id': hit['id'], 'score': hit['score'], 'alias': str(hit.get('alias') or '')[:200],
                   'title': str(titles.get('english') or titles.get('romaji') or titles.get('native') or '')[:200],
                   'native': str(titles.get('native') or '')[:200], 'format': str(media.get('format') or '')[:20],
                   'episodes': media.get('episodes') if isinstance(media.get('episodes'), int) else None,
                   'year': media.get('seasonYear') or (media.get('startDate') or {}).get('year')}
    db = connect(root)
    try:
        with db:
            db.execute("""INSERT INTO archive_anime(work_id,checked,title,payload) VALUES(?,?,?,?)
                ON CONFLICT(work_id) DO UPDATE SET checked=excluded.checked,title=excluded.title,payload=excluded.payload""",
                       (work['id'], now, work['title'], json.dumps(payload, ensure_ascii=False)))
    finally:
        db.close()


def cached(root, item_id):
    return engine.cached(SPEC, root, item_id)


def pending(root, limit=10, now=None):
    return engine.pending(SPEC, root, limit, now)


def metrics(root):
    return engine.metrics(SPEC, root)


def sorted_out_ids(root):
    """Uploads that are no film or series (Trailer, Clips, Podcasts; archive_triage) – the track probe skips them."""
    db = connect(root)
    try:
        return {r[0] for r in db.execute('SELECT item_id FROM archive_triage')}
    finally:
        db.close()


def background_pending(main_db):
    """The list of titles to check, after taking over new Archive.org items into the work list and
    noting the uploaders of recognised works (``main_db`` is the server's connection context). Used
    by the shared planner (0.6.0) and by ``loop``."""
    def todo(r, *a, **kw):
        with main_db() as c:
            sync(r, c)
            # ArchiveMedia uploader_priority: note the accounts of recognised works (paused).
            import archive_uploaders
            noted = archive_uploaders.background(r, c)
        if noted and noted['new']:
            diagnostics.event('archive_uploaders_noted', new=noted['new'], works=noted['works'])
        return pending(r, *a, **kw)
    return todo


def loop(root, settings, slots, stop, main_db, *, gap=6.0, idle=1800.0):
    """Background check like every platform; ``main_db`` is the server's connection context."""
    import netzkino_enrichment as shared
    return shared.loop(root, settings, slots, stop, gap=gap, idle=idle,
                       enrich_one=lambda r, i, s, **kw: enrich(r, i, s, **kw), pending_fn=background_pending(main_db), name='archive')


def _load(root):
    db = engine._conn(SPEC, root)
    try:
        works = {r['id']: dict(r) for r in db.execute('SELECT * FROM archive_works')}
        members = {r['item_id']: dict(r) for r in db.execute('SELECT * FROM archive_work_items')}
        reports, anime = {}, {}
        for wid, checked, ident, payload in db.execute('SELECT item_id,checked,identity,payload FROM archive_reference_checks'):
            work = works.get(wid)
            if not work or ident != engine._key(engine.identity(work)):
                continue
            try:
                reports[wid] = json.loads(payload)
            except ValueError:
                continue
        for wid, title, payload in db.execute('SELECT work_id,title,payload FROM archive_anime'):
            if wid in works and works[wid]['title'] == title:
                try:
                    anime[wid] = json.loads(payload)
                except ValueError:
                    continue
    finally:
        db.close()
    return works, members, reports, anime


def _groups(works, reports, anime):
    """ArchiveMedia series_merge: works with the same reference id are one work. work id -> group id."""
    by_ref = {}
    for wid in works:
        ref = selected(reports.get(wid))
        if ref:
            by_ref.setdefault('%s:%s' % (ref['provider'], ref['reference_id']), []).append(wid)
        elif (anime.get(wid) or {}).get('id'):
            by_ref.setdefault('AniList:%s' % anime[wid]['id'], []).append(wid)
    group = {wid: wid for wid in works}
    for ids in by_ref.values():
        head = min(ids, key=lambda w: (-works[w]['uploads'], w))
        for wid in ids:
            group[wid] = head
    return group


def _public(work, report, anime, uploads, group):
    ref = selected(report)
    meta = (report or {}).get('metadata') or {}
    year = work['year_claim']
    year_source = 'upload' if year else ''
    if ref and ref.get('year') and work['kind'] == 'movie' and ref['year'] != year:
        year, year_source = ref['year'], 'reference'
    elif not ref and (anime or {}).get('year') and not year:
        year, year_source = anime['year'], 'anilist'
    out = {'id': work['id'], 'group': group, 'kind': work['kind'], 'title': (ref or {}).get('title') or work['title'],
           'query_title': work['title'], 'year': year, 'year_source': year_source, 'year_upload': work['year_claim'],
           'status': (report or {}).get('status') or 'unchecked', 'uploads': uploads,
           'reference': {'provider': ref['provider'], 'id': ref['reference_id']} if ref else None,
           'rating': meta.get('rating') if ref else None, 'poster': meta.get('poster') if ref else '',
           'anime_hint': bool(work['anime']), 'anilist': anime if (anime or {}).get('id') else None}
    return out


def annotate(root, items):
    """Add ``work`` to listing entries of Archive.org uploads (read only, no provider traffic)."""
    wanted = [x for x in items if isinstance(x, dict) and x.get('source') == SOURCE]
    if not wanted:
        return items
    works, members, reports, anime = _load(root)
    group = _groups(works, reports, anime)
    size = Counter()
    for wid, work in works.items():
        size[group[wid]] += work['uploads']
    db = connect(root)
    try:
        sorted_out = {r['item_id']: dict(r) for r in db.execute('SELECT * FROM archive_triage')}
        fixed = {r[0] for r in db.execute('SELECT item_id FROM archive_manual WHERE title IS NOT NULL')}
    finally:
        db.close()
    for item in wanted:
        other = sorted_out.get(str(item['id']))
        if other:
            item['video_category'] = {'category': other['category'], 'origin': other['origin'], 'reason': other['reason'],
                                      'label': CATEGORY_LABELS.get(other['category'], other['category'])}
        member = members.get(item['id'])
        if not member or member['work_id'] not in works:
            continue
        wid = member['work_id']
        head = group[wid]
        public = _public(works[wid], reports.get(wid) or reports.get(head), anime.get(wid) or anime.get(head), size[head], head)
        public.update(season=member['season'], episode=member['episode'], manual=str(item['id']) in fixed)
        item['work'] = public
    return items


def overview(root, query='', offset=0, limit=40):
    """Works instead of uploads: one entry per (merged) work, largest first."""
    works, members, reports, anime = _load(root)
    group = _groups(works, reports, anime)
    merged = {}
    for wid, work in works.items():
        merged.setdefault(group[wid], []).append(work)
    rows = []
    needle = title_key(query)
    for head, parts in merged.items():
        entry = _public(works[head], reports.get(head), anime.get(head), sum(p['uploads'] for p in parts), head)
        entry['titles'] = sorted({p['title'] for p in parts})[:8]
        if needle and needle not in title_key(entry['title'] + ' ' + ' '.join(entry['titles'])):
            continue
        rows.append(entry)
    rows.sort(key=lambda r: (-r['uploads'], title_key(r['title'])))
    offset = max(0, min(int(offset), 100000))
    limit = max(1, min(int(limit), 60))
    recognised = sum(1 for r in rows if r['reference'] or r['anilist'])
    return {'total': len(rows), 'recognised': recognised, 'offset': offset, 'items': rows[offset:offset + limit]}


def members_of(root, group_id):
    """Upload ids of a (merged) work."""
    if not VALID_ID.fullmatch(str(group_id or '')):
        raise ValueError('Ungültiges Werk')
    works, members, reports, anime = _load(root)
    group = _groups(works, reports, anime)
    rows = sorted((m['season'] or 0, m['episode'] or 0, item_id) for item_id, m in members.items()
                  if group.get(m['work_id']) == group_id)
    return [item_id for _, _, item_id in rows]


def summary(root):
    """Counts for the platform overview and the diagnosis (no titles)."""
    works, members, reports, anime = _load(root)
    group = _groups(works, reports, anime)
    return {'uploads': len(members), 'works': len(set(group.values())),
            'recognised': len({group[w] for w in works if selected(reports.get(w)) or (anime.get(w) or {}).get('id')}),
            'checked': len(reports), 'year_repaired': sum(1 for w in works.values() if w['year_state'] == 2),
            'series': sum(1 for w in works.values() if w['kind'] == 'series'),
            'anilist': sum(1 for a in anime.values() if a.get('id')), **_side_counts(root)}


def _side_counts(root):
    db = connect(root)
    try:
        other = db.execute('SELECT COUNT(*) FROM archive_triage').fetchone()[0]
        manual = db.execute('SELECT COUNT(*) FROM archive_manual').fetchone()[0]
    finally:
        db.close()
    return {'other_videos': other, 'manual': manual}
