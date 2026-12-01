"""Provider answers shared between the film platforms (0.5.49).

Björn (12.11.2026): "wenn wir auf einer Plattform schon Daten zu einem Film geladen bzw.
abgeglichen haben, dann brauchen wir diese nicht nochmal bei einer anderen Plattform abfragen" –
free films overlap between Netzkino, Pluto TV, JustWatch TV (and further sources). The IMDb/TVDB/
TMDB/OMDb/Wikidata answer for one work (kind, normalised title, year) is stored once in
``reference_share.sqlite3``; the next platform evaluates the stored answer with its own catalogue
fields (netzkino_enrichment.analyze) instead of asking the providers again.

Only complete answers are kept (no provider unavailable/deferred), only for titles with a year
(without it two different films of the same name would be mixed), for GOOD_TTL like the reports.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import unicodedata
from pathlib import Path

TTL = 30 * 86400
MAX_PAYLOAD = 400_000


def _connect(root):
    db = sqlite3.connect(Path(root) / 'reference_share.sqlite3', timeout=30)
    db.execute('CREATE TABLE IF NOT EXISTS shared_lookups(key TEXT PRIMARY KEY, stored REAL NOT NULL, '
               'source TEXT NOT NULL, payload TEXT NOT NULL)')
    return db


def key(meta):
    """'' when the title must not be shared (no year, no title, unknown kind)."""
    kind, year = (meta or {}).get('kind'), (meta or {}).get('year')
    raw = unicodedata.normalize('NFKD', str((meta or {}).get('title') or '').casefold())
    title = re.sub(r'[^a-z0-9]+', ' ', ''.join(ch for ch in raw if not unicodedata.combining(ch))).strip()
    if kind not in ('movie', 'series') or not title or not isinstance(year, int):
        return ''
    return '|'.join([kind, title, str(year), str(meta.get('season') or ''), str(meta.get('episode') or '')])


# 0.6.268 (externe Bewertung 2.12., am Code belegt): geteilt werden nur Antworten der Anbieter, nicht die Bewertung des
# Angebots, das zuerst gefragt hat. video_causality.annotate und die Senderprüfung schreiben Laufzeitfelder des ersten
# Angebots in die Kandidaten; ein zweites Angebot (andere Fassung, Kurzfassung, Trailer) übernahm sie ungeprüft.
# Jetzt: diese Felder werden vor dem Speichern entfernt und beim Lesen mit der Laufzeit des fragenden Angebots neu bewertet;
# weicht dessen Laufzeit deutlich ab, gilt der Eintrag nicht (frisch fragen). Antworten mit Anbieterfehler oder Pause
# werden nicht gespeichert. Fehlte beim Speichern ein Anbieterschlüssel, der jetzt eingetragen ist, gilt der Eintrag nicht.
FORMAT = 2
OFFER_FIELDS = ('source_duration_seconds', 'source_runtime_source', 'expected_runtime_seconds', 'expected_runtime_source',
                'runtime_mismatch', 'runtime_agrees', 'runtime_explained', 'video_role', 'video_role_reason',
                'video_role_evidence', 'video_role_needs_review', 'sender_item_verified')
INCOMPLETE = ('error', 'paused', 'unavailable')
PROVIDER_SETTING = {'TMDB': 'tmdb', 'TVDB': 'tvdb', 'OMDb': 'omdb'}


def _seconds(value):
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        return 0
    return v if v > 0 else 0


def _complete(result):
    if not isinstance(result, dict) or result.get('deferred_providers') or result.get('warnings'):
        return False
    return not any(isinstance(c, dict) and c.get('status') in INCOMPLETE for c in result.get('provider_checks') or ())


def _missing_keys(result):
    """Anbieter, die beim Speichern mangels Schlüssel nicht gefragt wurden."""
    return sorted({c.get('provider') for c in (result or {}).get('provider_checks') or ()
                   if isinstance(c, dict) and c.get('status') == 'not_configured' and c.get('provider') in PROVIDER_SETTING})


def _raw(result):
    """Antwort ohne angebotsbezogene Felder. Eine Folge, deren Bestätigung an der Laufzeit des ersten Angebots hing, gilt
    nicht als bestätigt (lieber offen lassen)."""
    out = dict(result)
    cands = []
    for c in result.get('candidates') or ():
        if isinstance(c, dict):
            c = dict(c)
            tied = bool(c.get('runtime_mismatch') or c.get('runtime_agrees') or c.get('sender_item_verified'))
            for f in OFFER_FIELDS:
                c.pop(f, None)
            if tied and c.get('episode_verified'):
                c['episode_verified'] = False
        cands.append(c)
    out['candidates'] = cands
    return out


def _fits(record, row, settings):
    if settings is not None:
        for provider in record.get('missing_keys') or ():
            if str((settings or {}).get(PROVIDER_SETTING.get(provider, ''), '') or '').strip():
                return False
    stored, asking = _seconds(record.get('offer_seconds')), _seconds((row or {}).get('duration'))
    if stored and asking and abs(stored - asking) > max(120, 0.05 * max(stored, asking)):
        return False
    return True


def _annotate(result, row):
    if not row:
        return result
    try:
        import video_causality
    except ImportError:
        return result
    for c in result.get('candidates') or ():
        video_causality.annotate(row, c)
    return result


def get(root, meta, now=None, row=None, settings=None):
    k = key(meta)
    if not k:
        return None
    now = time.time() if now is None else float(now)
    try:
        db = _connect(root)
        try:
            found = db.execute('SELECT stored,source,payload FROM shared_lookups WHERE key=?', (k,)).fetchone()
        finally:
            db.close()
        if not found or now - found[0] > TTL:
            return None
        record = json.loads(found[2])
    except (sqlite3.Error, ValueError, OSError):
        return None
    # Einträge vor 0.6.268 (ohne Format) trugen Bewertungen des ersten Angebots – nicht mehr verwenden
    if not isinstance(record, dict) or record.get('format') != FORMAT or not isinstance(record.get('result'), dict):
        return None
    if not _fits(record, row, settings):
        return None
    result = json.loads(json.dumps(record['result']))
    return {**_annotate(result, row), 'shared_from': found[1]}


def put(root, meta, result, source, now=None, row=None):
    k = key(meta)
    if not k or not _complete(result):
        return False
    record = {'format': FORMAT, 'result': _raw(result), 'offer_seconds': _seconds((row or {}).get('duration')) or None,
              'missing_keys': _missing_keys(result)}
    try:
        payload = json.dumps(record, ensure_ascii=False)
    except (TypeError, ValueError):
        return False
    if len(payload) > MAX_PAYLOAD:
        return False
    try:
        db = _connect(root)
        try:
            with db:
                db.execute('INSERT OR REPLACE INTO shared_lookups VALUES(?,?,?,?)',
                           (k, time.time() if now is None else float(now), str(source)[:40], payload))
        finally:
            db.close()
    except (sqlite3.Error, OSError):
        return False
    return True


def wrap(root, lookup, source, *, now=None, fresh=False):
    """Provider lookup that answers from the shared store first. ``fresh`` (the user pressed
    "Jetzt abgleichen") always asks the providers and renews the stored answer."""
    def shared(row, meta, settings):
        if not fresh:
            hit = get(root, meta, now, row=row, settings=settings)
            if hit is not None:
                return hit
        result = lookup(row, meta, settings)
        put(root, meta, result, source, now, row=row)
        return result
    return shared


def audit(root, drop=False):
    """0.6.268: Messung (und mit drop Heilung) der vorhandenen Einträge: alt (vor 0.6.268, mit Bewertung des ersten Angebots),
    darunter mit Laufzeitwiderspruch bzw. bestätigter Folge, mit Anbieterfehler/Pause gespeichert, ohne Schlüssel gespeichert.
    Heilung entfernt nur Einträge, die nicht mehr verwendet werden – der nächste Abgleich fragt dann die Anbieter."""
    out = {'stored': 0, 'old_format': 0, 'old_runtime_mismatch': 0, 'old_episode_verified': 0, 'old_incomplete': 0,
           'old_missing_keys': 0, 'removed': 0}
    try:
        db = _connect(root)
    except (sqlite3.Error, OSError):
        return out
    try:
        stale = []
        for k, payload in db.execute('SELECT key,payload FROM shared_lookups'):
            out['stored'] += 1
            try:
                record = json.loads(payload)
            except ValueError:
                stale.append(k);continue
            if isinstance(record, dict) and record.get('format') == FORMAT:
                continue
            out['old_format'] += 1;stale.append(k)
            cands = [c for c in (record or {}).get('candidates') or () if isinstance(c, dict)]
            out['old_runtime_mismatch'] += any(c.get('runtime_mismatch') for c in cands)
            out['old_episode_verified'] += any(c.get('episode_verified') for c in cands)
            out['old_incomplete'] += not _complete(record)
            out['old_missing_keys'] += bool(_missing_keys(record))
        if drop and stale:
            with db:
                db.executemany('DELETE FROM shared_lookups WHERE key=?', [(k,) for k in stale])
            out['removed'] = len(stale)
    except sqlite3.Error:
        pass
    finally:
        db.close()
    return out


def stats(root):
    try:
        db = _connect(root)
        try:
            return {'stored': db.execute('SELECT COUNT(*) FROM shared_lookups').fetchone()[0],
                    'by_source': dict(db.execute('SELECT source,COUNT(*) FROM shared_lookups GROUP BY source'))}
        finally:
            db.close()
    except (sqlite3.Error, OSError):
        return {'stored': 0, 'by_source': {}}
