"""Spurprüfung von Archive.org-Uploads im Hintergrund (Bestandsaufnahme Archive Media L4).

Aus ArchiveMedia (``remote_probe_enabled``, ``probe_daily_mb`` 512, Teilabruf höchstens 8 MB): Ton- und
Untertitelsprachen gespeicherter Uploads werden ohne Klick ermittelt, mit derselben begrenzten Teilprüfung wie der Knopf
„Spuren prüfen“ (``portal_sources.probe_archive_variant``) – nie ein ganzer Film, nie ein Download.

Standard **aus**: Einschalten ist die Bestätigung, die der Knopf sonst je Datei verlangt. Ein Tagesbudget begrenzt die
Datenmenge; je Upload wird eine Videodatei geprüft (die größte prüfbare), Trailer/Clips (``archive_triage``) nie.
Ein Fehlschlag (nicht erreichbar) ruht 7 Tage; ein Upload ohne prüfbare Datei wird nicht erneut angefasst. Läuft im gemeinsamen Planer (``planner.EnrichJob``) mit dessen Pausen.
"""
import datetime
import json
import time

import portal_sources

DEFAULT_DAILY_MB = 512
MAX_DAILY_MB = 4096
REST = 7 * 86400
SCHEMA = """
CREATE TABLE IF NOT EXISTS archive_probe_queue (
 item_id TEXT PRIMARY KEY,
 state TEXT NOT NULL,
 reason TEXT NOT NULL DEFAULT '',
 filename TEXT NOT NULL DEFAULT '',
 bytes INTEGER NOT NULL DEFAULT 0,
 tried REAL NOT NULL);
"""


def initialize(c):
    c.executescript(SCHEMA)


def _get(c, key, default):
    row = c.execute('SELECT value FROM portal_runtime WHERE setting=?', (key,)).fetchone()
    return row[0] if row else default


def _put(c, key, value):
    c.execute('INSERT INTO portal_runtime(setting,value) VALUES(?,?) ON CONFLICT(setting) DO UPDATE SET value=excluded.value',
              (key, str(value)))


def _today(now):
    return datetime.date.fromtimestamp(now).isoformat()


def status(c, now=None):
    now = time.time() if now is None else float(now)
    initialize(c)
    used = json.loads(_get(c, 'probe_used', '{}') or '{}')
    used_bytes = int(used.get('bytes') or 0) if used.get('day') == _today(now) else 0
    daily = int(_get(c, 'probe_daily_mb', DEFAULT_DAILY_MB))
    counts = dict(c.execute('SELECT state,COUNT(*) FROM archive_probe_queue GROUP BY state').fetchall())
    return {'enabled': _get(c, 'probe_auto', '0') == '1', 'daily_mb': daily, 'used_mb': round(used_bytes / 1048576, 1),
            'budget_left': used_bytes + portal_sources.MAX_PROBE_BYTES <= daily * 1048576,
            'checked': counts.get('done', 0), 'skipped': counts.get('skipped', 0), 'failed': counts.get('error', 0),
            'per_file_mb': portal_sources.MAX_PROBE_BYTES // 1048576}


def configure(c, enabled=None, daily_mb=None):
    initialize(c)
    if daily_mb is not None:
        try:
            daily_mb = int(daily_mb)
        except (TypeError, ValueError):
            raise ValueError('Tagesbudget bitte als Zahl in MB angeben') from None
        if not 16 <= daily_mb <= MAX_DAILY_MB:
            raise ValueError('Tagesbudget: 16 bis %d MB' % MAX_DAILY_MB)
        _put(c, 'probe_daily_mb', daily_mb)
    if enabled is not None:
        _put(c, 'probe_auto', '1' if enabled is True else '0')
    return status(c)


def _spend(c, amount, now):
    used = json.loads(_get(c, 'probe_used', '{}') or '{}')
    day = _today(now)
    total = (int(used.get('bytes') or 0) if used.get('day') == day else 0) + int(amount)
    _put(c, 'probe_used', json.dumps({'day': day, 'bytes': total}))


def candidates(c, sorted_out=(), limit=20, now=None):
    """Uploads without a stored track probe, newest first; resting failures and Trailer/Clips left out."""
    now = time.time() if now is None else float(now)
    initialize(c)
    rows = c.execute("""SELECT i.id FROM portal_items i
        WHERE i.source='internet_archive'
          AND NOT EXISTS (SELECT 1 FROM portal_video_probes p WHERE p.item_id=i.id)
          AND NOT EXISTS (SELECT 1 FROM archive_probe_queue q WHERE q.item_id=i.id AND (q.state IN ('done','skipped') OR q.tried>?))
        ORDER BY i.updated DESC LIMIT ?""", (now - REST, int(limit) * 3 + len(sorted_out))).fetchall()
    skip = set(sorted_out)
    return [r[0] for r in rows if r[0] not in skip][:int(limit)]


def pick_variant(detail):
    """The largest video file that can be probed in parts (the main feature, not a sample)."""
    fits = [v for v in (detail or {}).get('video_variants') or []
            if v.get('technical_probe_available') and int(v.get('size_bytes') or 0) > portal_sources.MAX_PROBE_BYTES]
    return max(fits, key=lambda v: int(v.get('size_bytes') or 0)) if fits else None


def check(c, item_id, now=None, fetch_detail=None, probe=None):
    """Probe one upload within the daily budget; records the outcome. Returns the report or a reason."""
    now = time.time() if now is None else float(now)
    state = status(c, now)
    if not state['enabled']:
        return {'state': 'off'}
    if not state['budget_left']:
        return {'state': 'budget'}
    fetch_detail = fetch_detail or portal_sources.fetch_archive_detail
    probe = probe or portal_sources.probe_archive_variant

    def note(result, reason='', filename='', used=0):
        c.execute("""INSERT INTO archive_probe_queue(item_id,state,reason,filename,bytes,tried) VALUES(?,?,?,?,?,?)
            ON CONFLICT(item_id) DO UPDATE SET state=excluded.state,reason=excluded.reason,filename=excluded.filename,
            bytes=excluded.bytes,tried=excluded.tried""", (item_id, result, reason[:200], filename, int(used), now))
        return {'state': result, 'reason': reason, 'filename': filename}

    row = c.execute("SELECT external_id FROM portal_items WHERE id=? AND source='internet_archive'", (item_id,)).fetchone()
    if not row:
        return note('skipped', 'Upload nicht mehr gespeichert')
    detail = portal_sources.archive_saved_detail(c, item_id)['detail']
    if not detail:
        try:
            detail = fetch_detail(row[0])
        except ValueError as exc:
            return note('error', str(exc))
        portal_sources.save_archive_detail(c, item_id, detail)
    variant = pick_variant(detail)
    if not variant:
        return note('skipped', 'Keine prüfbare Videodatei (zu klein oder Größe unbekannt)')
    try:
        report = probe(c, item_id, variant['filename'], acknowledged=True)
    except ValueError as exc:
        return note('error', str(exc), variant['filename'])
    used = int(report.get('bytes_sampled') or 0)
    _spend(c, used, now)
    result = note('done', report.get('state') or '', variant['filename'], used)
    result.update(audio=report.get('audio_languages_from_tracks') or [], subtitles=report.get('subtitle_languages_from_tracks') or [])
    return result


def background(main_db, root_sorted_out=None):
    """(pending, enrich) for ``planner.EnrichJob``; ``root_sorted_out(root)`` names uploads that are no film or series."""
    def pending(root, limit=20):
        with main_db() as c:
            state = status(c)
            if not state['enabled'] or not state['budget_left']:
                return []
            skip = root_sorted_out(root) if root_sorted_out else ()
            return candidates(c, skip, limit)

    def enrich(root, item_id, settings):
        with main_db() as c:
            return check(c, item_id)
    return pending, enrich
