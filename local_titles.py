"""0.6.148 (Björn 26.11.2026: „bitte auch geladene Videos bei der Anzeige bevorzugen, also geladene Filme und Serien“,
auf Nachfrage: auch im normalen Katalog): welche Titel eine lokale Kopie haben, für die Reihenfolge der Listen.

Grundlage wie beim Abspielen (streaming.resolve): ARD/ZDF & Co. über ``downloaded_items`` (je Werk; eine Reihe gilt als
geladen, sobald eine ihrer Folgen geladen ist), Plattform-Kopien (Netzkino, Pluto, Plex, ServusTV, Red Bull TV …) über
fertige Aufträge der gemeinsamen Warteschlange mit ``<origin>_id`` und vorhandener Datei. Nur lesen, ohne Netz."""
from __future__ import annotations

import json
from pathlib import Path

CHUNK = 500


_CACHE = {}
TTL = 30.0
# 0.6.185 (Mac 0.6.182, K3: der lokale Teil des gemeinsamen Index kostete nach jedem fertigen Download die Prüfung
# aller geladenen Dateien): eine einmal geprüfte Datei gilt RESTAT Sekunden; neue Pfade werden sofort geprüft. Die
# Reihen zu den geladenen Werken werden nur neu gesucht, wenn sich die geladenen Werke geändert haben.
RESTAT = 600.0
_STAT = {}      # Pfad -> (monotonic der Prüfung, vorhanden)
_SERIES = {}    # 'series' -> (frozenset geladener Werke, Ergebnis)
STAT_MAX = 200000


def invalidate():
    _CACHE.clear()


def forget_files():
    """Alle Dateiprüfungen verwerfen (Tests; Umzug des Datenordners)."""
    _STAT.clear()
    _SERIES.clear()


def _is_file(path):
    import time
    now = time.monotonic()
    hit = _STAT.get(path)
    if hit and now - hit[0] < RESTAT:
        return hit[1]
    try:
        found = Path(path).is_file()
    except (OSError, ValueError):
        found = False
    if len(_STAT) >= STAT_MAX:
        _STAT.clear()
    _STAT[path] = (now, found)
    return found


def portal_copies_cached(c):
    """portal_copies, höchstens TTL alt (jeder Index-Aufbau fragte sonst alle fertigen Aufträge ab)."""
    import time
    hit = _CACHE.get('portal')
    if hit and time.monotonic() - hit[0] < TTL:
        return hit[1]
    value = portal_copies(c)
    _CACHE['portal'] = (time.monotonic(), value)
    return value


def portal_copies(c):
    """{(quelle, id)} fertiger Plattform-Kopien, deren Datei noch da ist."""
    import netzkino_downloads
    out = set()
    try:
        rows = c.execute("SELECT payload FROM jobs WHERE state='done' AND json_valid(payload) AND json_extract(payload,'$.origin') IN (%s)"
                         % ','.join('?' * len(netzkino_downloads.PORTAL_LICENSES)), list(netzkino_downloads.PORTAL_LICENSES)).fetchall()
    except Exception:
        return out
    for (payload,) in rows:
        try:
            job = json.loads(payload)
        except (TypeError, ValueError):
            continue
        origin = job.get('origin') if isinstance(job, dict) else None
        if origin not in netzkino_downloads.PORTAL_LICENSES:
            continue
        item = str(job.get(origin + '_id') or '')
        path = job.get('path') or job.get('target') or ''
        if item and path and _is_file(str(path)):
            out.add((origin, item))
    return out


def present_downloads(c):
    """0.6.152 (Mac-Prüfung 0.6.149: Mediathek-Downloads galten auch ohne Datei als geladen, Abspielen meldete
    „Datei wurde verschoben“): nur Einträge, deren Datei noch da ist – wie bei den Plattform-Kopien. Höchstens TTL alt."""
    import time
    hit = _CACHE.get('downloads')
    if hit and time.monotonic() - hit[0] < TTL:
        return hit[1]
    out = set()
    for identity, path in c.execute('SELECT identity, path FROM downloaded_items'):
        if path and _is_file(str(path)):
            out.add(identity)
    _CACHE['downloads'] = (time.monotonic(), out)
    return out


def local_works(c, series=False):
    """works.id mit lokaler Kopie (Datei vorhanden); ``series``: dazu alle Werke einer Reihe, von der eine Folge geladen
    ist. Wenige Abfragen über die (kleine) Tabelle downloaded_items, nie je Katalogeintrag."""
    try:
        done = present_downloads(c)
        if not done or not series:
            return set(done)
        frozen = frozenset(done)
        memo = _SERIES.get('series')
        import time
        if memo and memo[0] == frozen and time.monotonic() - memo[2] < RESTAT:   # neue Folgen geladener Reihen: ≤ RESTAT
            return set(memo[1])
        found = list(done)
        shows = set()
        for i in range(0, len(found), CHUNK):
            part = found[i:i + CHUNK]
            shows |= {r[0] for r in c.execute('SELECT DISTINCT show_key FROM works WHERE show_key IS NOT NULL AND id IN (%s)'
                                              % ','.join('?' * len(part)), part)}
        out = set(done)
        shows = list(shows)
        for i in range(0, len(shows), CHUNK):
            part = shows[i:i + CHUNK]
            out |= {r[0] for r in c.execute('SELECT id FROM works WHERE show_key IN (%s)' % ','.join('?' * len(part)), part)}
        _SERIES['series'] = (frozen, frozenset(out), time.monotonic())
        return out
    except Exception:
        return set()


def mark_entries(c, entries, series=False):
    """Einträge des gemeinsamen Index (unified_index.merge) mit lokaler Kopie: setzt ``local`` und gibt die Anzahl zurück."""
    works = local_works(c, series)
    portal = portal_copies_cached(c)
    n = 0
    for e in entries:
        hit = False
        for o in e['offers']:
            if o.get('source') == 'mediatheken':
                hit = str(o.get('id')) in works
            elif o.get('source') == 'lokal':
                hit = True                  # 0.6.151: Titel eines lokalen Filmarchivs liegen immer als Datei vor
            else:
                hit = (o.get('source'), str((o.get('item') or {}).get('id') or '')) in portal
            if hit:
                break
        if hit:
            e['local'] = True
            n += 1
        else:
            e.pop('local', None)
    return n


def local_first(items):
    """Geladene Einträge vorn, sonst Reihenfolge unverändert (stabil)."""
    return sorted(items, key=lambda e: not e.get('local'))
