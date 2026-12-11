"""Download queue housekeeping shared by all sources (0.5.43).

Björn (12.11.2026): failed downloads stayed in the queue without a way to delete them, and the
same title appeared several times ("006 am Wolfgangsee" twice). Causes: "Erneut versuchen"
inserted a new job and kept the failed one, and a new order for the same file did not replace an
earlier failed one. Now:

* ``retry`` re-queues the same job (same id, one card);
* ``supersede`` removes earlier failed/cancelled/interrupted jobs for the same target file when a
  job for it is (re)queued, ``dedupe`` cleans up existing duplicates once at start;
* ``remove`` deletes a failed/cancelled/interrupted job from the list (no media files are touched;
  unfinished downloads only ever exist as ``.partial`` staging that is already gone).
"""
from __future__ import annotations

import json
import time

RETRYABLE = ('error', 'cancelled', 'interrupted', 'remote')
_FAILED = "('error','cancelled','interrupted','remote')"


def supersede(c, job):
    """Delete earlier unsuccessful jobs for the same target file. Returns the number removed."""
    target = job.get('target')
    if not target:
        return 0
    return c.execute("DELETE FROM jobs WHERE id<>? AND state IN " + _FAILED +
                     " AND json_extract(payload,'$.target')=?", (job['id'], target)).rowcount


def dedupe(c):
    """Keep one card per target: drop unsuccessful jobs that have a newer or a successful/active twin."""
    return c.execute("DELETE FROM jobs WHERE state IN " + _FAILED + " AND json_extract(payload,'$.target') IS NOT NULL "
                     "AND EXISTS (SELECT 1 FROM jobs o WHERE o.rowid<>jobs.rowid AND "
                     "json_extract(o.payload,'$.target')=json_extract(jobs.payload,'$.target') AND "
                     "(o.state NOT IN " + _FAILED + " OR o.rowid>jobs.rowid))").rowcount


URL_FIELDS = ('url_video_hd', 'url_video', 'url_video_low')


def refresh_source(job, current, links=None):
    """0.6.317 (M4-Diagnose 8.12.: „Erneut versuchen“ scheiterte wieder mit HTTP 403 an derselben ARD-Dateiadresse): ein
    Mediathek-Auftrag trägt die Dateiadressen vom Tag des Einreihens; steht dasselbe Angebot inzwischen mit anderen Adressen im
    Katalog (``current`` = heutiger Angebotseintrag), gelten die neuen. Aufträge mit eigenem Abrufweg (YouTube, Netzkino,
    Portale) bleiben unberührt. Gibt True zurück, wenn sich eine Adresse geändert hat."""
    source = job.get('source')
    if not isinstance(source, dict) or not isinstance(current, dict) or source.get('_resolver'):
        return False
    changed = False
    for field in URL_FIELDS:
        fresh = current.get(field)
        if isinstance(fresh, str) and fresh and fresh != source.get(field):
            source[field] = fresh
            changed = True
    if changed and source.get('_download_url') and links is not None:
        choices = links(source)
        if choices:
            source['_download_url'] = choices[0]['url']
        else:
            source.pop('_download_url', None)
    return changed


SAME_ADDRESS_HINT = ('Die Mediathek nennt für dieses Angebot weiter dieselbe Dateiadresse. Lehnt der Sender sie erneut ab '
                     '(HTTP 403), ist das Video dort zurzeit nicht abrufbar – ein weiterer Versuch hilft dann erst später.')


def retry_fresh(c, job_id, current_of, links=None):
    """0.6.319 (BEFUND-06317 H3): Wiederholen und Auffrischen der Dateiadressen in EINER Transaktion – kein Arbeiter kann
    dazwischen mit der alten Adresse starten. ``current_of(offer id)`` liefert den heutigen Angebotseintrag. Returns
    (job, fresh, hint): hint nur, wenn der Auftrag zuletzt an HTTP 403 scheiterte und die Adresse dieselbe geblieben ist."""
    row = c.execute("SELECT payload FROM jobs WHERE id=? AND state IN " + _FAILED, (job_id,)).fetchone()
    before = json.loads(row[0]) if row else {}
    refused = '403' in str(before.get('error') or '')
    job = retry(c, job_id)
    fresh = False
    source = job.get('source') if isinstance(job.get('source'), dict) else {}
    plain = bool(source.get('_id')) and not source.get('_resolver')
    if plain:
        current = current_of(source['_id'])
        if current and refresh_source(job, current, links):
            c.execute('UPDATE jobs SET payload=? WHERE id=?', (json.dumps(job), job['id']))
            fresh = True
    return job, fresh, (SAME_ADDRESS_HINT if plain and refused and not fresh else '')


def retry(c, job_id):
    row = c.execute("SELECT payload FROM jobs WHERE id=? AND state IN " + _FAILED, (job_id,)).fetchone()
    if not row:
        raise ValueError('Auftrag ist nicht wiederholbar')
    job = json.loads(row[0])
    job.update(state='queued', received=0, total=0, error='', note='', speed=0, eta=None, retries=0, not_before=0, force_now=True)
    c.execute('UPDATE jobs SET payload=?,state=? WHERE id=?', (json.dumps(job), 'queued', job_id))
    supersede(c, job)
    return job


def remove(c, job_id):
    n = c.execute("DELETE FROM jobs WHERE id=? AND state IN " + _FAILED, (job_id,)).rowcount
    if not n:
        raise ValueError('Nur fehlgeschlagene, abgebrochene oder unterbrochene Aufträge können entfernt werden')
    return n


def next_job(c, now=None):
    """Next queued job that may start now: highest priority first, then the oldest. Jobs with
    ``not_before`` in the future (0.5.48: JustWatch titles that the provider only releases at
    night) and jobs put on hold (0.5.55) wait without blocking the others."""
    now = time.time() if now is None else float(now)
    best = None
    for rowid, payload in c.execute("SELECT rowid,payload FROM jobs WHERE state='queued' ORDER BY rowid"):
        job = json.loads(payload)
        if job.get('hold') or float(job.get('not_before') or 0) > now:
            continue
        rank = (-_priority(job), rowid)
        if best is None or rank < best[0]:
            best = (rank, job)
    return best[1] if best else None


def _priority(job):
    try:
        return max(-1, min(2, int(job.get('priority') or 0)))
    except (TypeError, ValueError):
        return 0


def control(c, job_id, action):
    """Queue control for one waiting job (0.5.55): ``first`` (start next), ``raise``/``lower``
    (priority), ``hold`` (wait until released), ``release``."""
    row = c.execute("SELECT payload FROM jobs WHERE id=? AND state='queued'", (job_id,)).fetchone()
    if not row:
        raise ValueError('Nur wartende Aufträge lassen sich umsortieren')
    job = json.loads(row[0])
    if action == 'first':
        job['priority'] = 2
        job.pop('hold', None)
    elif action == 'raise':
        job['priority'] = min(2, _priority(job) + 1)
    elif action == 'lower':
        job['priority'] = max(-1, _priority(job) - 1)
    elif action == 'normal':
        job['priority'] = 0
    elif action == 'hold':
        job['hold'] = True
    elif action == 'release':
        job.pop('hold', None)
    elif action == 'now':
        # Night reservation (JustWatch): try at once instead of waiting for the time window.
        job.pop('not_before', None)
        job.pop('night', None)
        job.pop('hold', None)
        job['force_now'] = True      # 0.6.13: also past a provider pause (download_retry.hold)
    else:
        raise ValueError('Unbekannte Aktion')
    c.execute('UPDATE jobs SET payload=? WHERE id=?', (json.dumps(job), job_id))
    return job


def summary(c, now=None):
    """Counters for the task list: no titles, only the state of the queue."""
    now = time.time() if now is None else float(now)
    out = {'queued': 0, 'held': 0, 'night': 0, 'active': 0, 'failed': 0}
    for state, payload in c.execute("SELECT state,payload FROM jobs WHERE state NOT IN ('done','expired','removed')"):
        if state in ('downloading', 'tagging'):
            out['active'] += 1
        elif state == 'queued':
            job = json.loads(payload)
            if job.get('hold'):
                out['held'] += 1
            elif float(job.get('not_before') or 0) > now:
                out['night'] += 1
            else:
                out['queued'] += 1
        elif state in RETRYABLE:
            out['failed'] += 1
    return out
