"""NFO-Dateien für heruntergeladene Filme anlegen und nachtragen (0.6.219, Björn 1.12.2026: „NFO für heruntergeladene
Filme anlegen“).

Der Download schreibt seit jeher eine NFO neben die Datei – aber mit dem Wissen von damals. Viele Plattform-Kopien
(Netzkino, Pluto, JustWatch …) und früh geladene Mediathek-Filme tragen darin keine Kennung (``uniqueid``); Jellyfin,
Kodi und Infuse raten dann. Wird das Werk später erkannt, kennt der Katalog die IMDb-/TMDB-Kennung. Dieses Modul
gleicht fertige Film-Downloads ab:

* **fehlende NFO** → aus den Angaben des Downloads (``.metadata.json`` mit Tonspuren/Dauer, sonst dem Auftrag) plus der
  heutigen Katalog-Erkennung neu anlegen;
* **NFO ohne Kennung**, Katalog kennt das Werk jetzt → neu schreiben (Spurangaben der alten NFO bleiben), die alte bleibt
  einmalig als ``.nfo.bak`` daneben;
* **NFO mit anderer Kennung als der Katalog** → nicht anfassen, nur zählen (Prüfung wie bei der lokalen NFO-Prüfung,
  lieber offen lassen als falsch überschreiben);
* NFO mit Kennung, die zum Katalog passt, oder Werk nicht erkannt → nichts tun.

Nur Filme (Folgen hängen an der Serien-NFO und an Episodenkennungen – eigenes Thema). Nur Dateien, die es gibt; nichts
wird gelöscht.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import core

PROVIDER_TYPE = {'TMDB': 'tmdb', 'TVDB': 'tvdb', 'OMDb': 'imdb', 'IMDb Offline': 'imdb'}
TT = re.compile(r'^tt\d{5,10}$')
KNOWN = ('matched', 'manual', 'identified')
# aus dem Katalog übernommene Felder (Identität und was ein Medienserver daraus anzeigt)
CATALOG_FIELDS = ('title', 'year', 'provider', 'reference_id', 'imdb_id', 'description', 'genres', 'poster', 'fanart',
                  'rating', 'votes', 'cast', 'directors', 'writers')
EVERY = 24 * 3600


def _identity(meta):
    """(Typ, Kennung) wie core.nfo sie schreiben würde, sonst None."""
    kind = PROVIDER_TYPE.get(meta.get('provider'))
    if kind and meta.get('reference_id'):
        return kind, str(meta['reference_id'])
    if TT.match(str(meta.get('imdb_id') or '')):
        return 'imdb', str(meta['imdb_id'])
    return None


def nfo_ids(path):
    """{typ: kennung} der vorhandenen NFO; None, wenn sie nicht lesbar ist (dann nie überschreiben)."""
    try:
        root = ET.fromstring(Path(path).read_bytes())
    except (OSError, ET.ParseError):
        return None
    out = {}
    for u in root.iter('uniqueid'):
        if (u.text or '').strip():
            out[(u.get('type') or '').strip().lower() or 'unknown'] = u.text.strip()
    for tag in ('imdbid', 'imdb_id', 'id'):
        n = root.find(tag)
        if n is not None and TT.match((n.text or '').strip()):
            out.setdefault('imdb', n.text.strip())
    return out


def _streams_from(path):
    """Spurangaben einer vorhandenen NFO (fileinfo/streamdetails) für core.nfo."""
    try:
        root = ET.fromstring(Path(path).read_bytes())
    except (OSError, ET.ParseError):
        return []
    out = []
    sd = root.find('fileinfo/streamdetails')
    for item in list(sd) if sd is not None else []:
        s = {'type': item.tag}
        for key in ('codec', 'language'):
            n = item.find(key)
            if n is not None and n.text:
                s[key] = n.text
        out.append(s)
    return out


def _sidecar(video):
    try:
        data = json.loads(Path(video).with_suffix('.metadata.json').read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def catalog_meta(c, job):
    """Heutige Erkennung des Werks zu diesem Download (nur erkannte Filme), sonst None."""
    source = job.get('source') or {}
    found = c.execute('SELECT work_id FROM offers WHERE id=?', (source.get('_id'),)).fetchone() if source.get('_id') else None
    if not found:
        return None
    w = c.execute('SELECT kind,state,meta FROM works WHERE id=?', (found[0],)).fetchone()
    if not w or w[0] != 'movie' or w[1] not in KNOWN:
        return None
    try:
        m = json.loads(w[2] or '{}')
    except ValueError:
        return None
    return m if _identity(m) else None


def merged(job_meta, cat):
    out = dict(job_meta)
    for k in CATALOG_FIELDS:
        if cat.get(k) not in (None, '', []):
            out[k] = cat[k]
    out['kind'] = 'movie'
    return out


def _write(path, data):
    tmp = path.with_name(path.name + '.partial')
    tmp.write_bytes(data)
    os.replace(tmp, path)


def check(c, *, apply=True, now=None):
    """Alle fertigen Film-Downloads prüfen. Gibt eine Zusammenfassung mit Beispielen zurück."""
    now = time.time() if now is None else now
    out = {'checked': 0, 'created': 0, 'updated': 0, 'conflicts': 0, 'unreadable': 0, 'missing_files': 0,
           'unrecognized': 0, 'ok': 0, 'samples': [], 'at': now}

    def sample(kind, video, **extra):
        if len(out['samples']) < 30:
            out['samples'].append({'what': kind, 'file': Path(video).name, **extra})

    for (payload,) in c.execute("SELECT payload FROM jobs WHERE state='done'").fetchall():
        try:
            job = json.loads(payload)
        except ValueError:
            continue
        meta = job.get('metadata') or {}
        if meta.get('kind') != 'movie':
            continue
        video = Path(str(job.get('path') or ''))
        if not str(video) or str(video) == '.':
            continue
        try:
            exists = video.is_file()
        except OSError:
            exists = False
        if not exists:
            out['missing_files'] += 1
            continue
        out['checked'] += 1
        nfo = video.with_suffix('.nfo')
        cat = catalog_meta(c, job)
        want = _identity(cat) if cat else None
        try:
            has_nfo = nfo.is_file()
        except OSError:
            has_nfo = False
        if has_nfo:
            ids = nfo_ids(nfo)
            if ids is None:
                out['unreadable'] += 1
                sample('unlesbar', video)
                continue
            if not want:
                out['unrecognized' if not ids else 'ok'] += 1
                continue
            if ids:
                if want[0] not in ids or ids[want[0]] == want[1]:
                    out['ok'] += 1      # gleiche Kennung oder andere Quelle (z. B. TMDB in der NFO, IMDb im Katalog)
                else:
                    out['conflicts'] += 1
                    sample('abweichend', video, nfo=ids, catalog={want[0]: want[1]})
                continue
            # NFO ohne Kennung, Werk inzwischen erkannt: neu schreiben, Spuren übernehmen, alte NFO einmal sichern
            if apply:
                streams = _streams_from(nfo)
                backup = nfo.with_name(nfo.name + '.bak')
                if not backup.exists():
                    _write(backup, nfo.read_bytes())
                side = _sidecar(video)
                _write(nfo, core.nfo(merged(meta, cat), streams or side.get('streams') or [], side.get('duration')))
            out['updated'] += 1
            sample('ergänzt', video, catalog={want[0]: want[1]})
            continue
        # keine NFO: anlegen (mit Erkennung, falls vorhanden)
        if apply:
            side = _sidecar(video)
            base = side.get('metadata') if isinstance(side.get('metadata'), dict) and side['metadata'].get('kind') == 'movie' else meta
            _write(nfo, core.nfo(merged(base, cat) if cat else {**base, 'kind': 'movie'}, side.get('streams') or [],
                                 side.get('duration')))
        out['created'] += 1
        sample('angelegt', video, catalog={want[0]: want[1]} if want else {})
    return out


def loop(db, stop, event=None, error=None, first_wait=300, ready=None):
    """Nach dem Start (nach den Heilungen) und dann täglich."""
    if stop.wait(first_wait):
        return
    while not stop.is_set():
        if ready is None or ready():
            try:
                with db() as c:
                    result = check(c)
                if event and (result['created'] or result['updated'] or result['conflicts'] or result['unreadable']):
                    event('download_nfo_checked', **{k: v for k, v in result.items() if k not in ('samples', 'at')},
                          samples=result['samples'][:10])
            except Exception as exc:
                if error:
                    error('download_nfo', exc)
            if stop.wait(EVERY):
                return
        elif stop.wait(60):
            return
