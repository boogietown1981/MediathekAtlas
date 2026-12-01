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
import nfo_streams

PROVIDER_TYPE = {'TMDB': 'tmdb', 'TVDB': 'tvdb', 'OMDb': 'imdb', 'IMDb Offline': 'imdb'}
TT = re.compile(r'^tt\d{5,10}$')
KNOWN = ('matched', 'manual', 'identified')
# aus dem Katalog übernommene Felder (Identität und was ein Medienserver daraus anzeigt)
CATALOG_FIELDS = ('title', 'year', 'provider', 'reference_id', 'imdb_id', 'description', 'genres', 'poster', 'fanart',
                  'rating', 'votes', 'cast', 'directors', 'writers')
EVERY = 24 * 3600
PROBE_LIMIT = 200      # 0.6.248: höchstens so viele ffprobe-Aufrufe je Lauf (Downloads ohne Spurangaben im metadata.json)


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
    root = nfo_streams.read_root(path)       # 0.6.254: ein sicherer Leser (Code-Review S4)
    if root is None:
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
    root = nfo_streams.read_root(path)
    if root is None:
        return []
    out = []
    sd = root.find('fileinfo/streamdetails')
    for item in list(sd) if sd is not None else []:
        s = {'type': item.tag}
        for key in ('codec', 'language', 'channels', 'width', 'height'):
            n = item.find(key)
            if n is not None and n.text:
                s[key] = n.text
        out.append(s)
    return out


def _probe_streams(video, probe=None):
    """Spuren der Datei per ffprobe (wie beim Download: downloads.quality_summary); [] wenn das nicht geht."""
    try:
        import downloads
        return downloads.quality_summary((probe or downloads.probe)(video))
    except Exception:
        return []


def add_streams(nfo, streams, duration=None):
    """0.6.248 (Björn 1.12.: „bestehende NFO erkennen … diese Informationen neben anderen Informationen dort mit aufnehmen“):
    fehlende Ton-/Untertitel-/Bildangaben in eine vorhandene NFO eintragen; alles andere bleibt. Gibt die neuen Bytes zurück
    oder None (nichts zu ergänzen, unlesbar). 0.6.253: derselbe bytegenaue Weg wie das Archiv (nfo_streams)."""
    try:
        raw = Path(nfo).read_bytes()
    except OSError:
        return None

    def build(missing):
        types = tuple(t for t in missing if any(s.get('type') == t for s in streams))
        sd = ET.Element('streamdetails')
        if types:
            core.stream_items(sd, streams, duration, types)
        return list(sd)
    return nfo_streams.complete(raw, build)


def _sidecar(video):
    try:
        data = json.loads(Path(video).with_suffix('.metadata.json').read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def catalog_meta(c, job):
    """Heutige Erkennung des Werks zu diesem Download (nur erkannte Filme), sonst None."""
    source = job.get('source') or {}
    # 0.6.220 (BEFUND-06219: 557 Angebots-IDs gab es nicht mehr): das Werk beim Download festgehalten (job.work_id), sonst
    # über das Angebot, sonst über downloaded_items (Werk → Pfad, bleibt beim Verschwinden des Angebots erhalten)
    wids = [job.get('work_id')] if job.get('work_id') else []
    if source.get('_id'):
        wids += [r[0] for r in c.execute('SELECT work_id FROM offers WHERE id=?', (source.get('_id'),))]
    if job.get('path'):
        wids += [r[0] for r in c.execute('SELECT identity FROM downloaded_items WHERE path=?', (str(job['path']),))]
    w = None
    for wid in wids:
        w = c.execute('SELECT kind,state,meta FROM works WHERE id=?', (wid,)).fetchone()
        if w:
            break
    if not w or w[0] != 'movie' or w[1] not in KNOWN:
        return None
    try:
        m = json.loads(w[2] or '{}')
    except ValueError:
        return None
    return m if _identity(m) else None


def job_identity(job):
    """Kennung, die der Auftrag selbst mitbringt (0.6.220, BEFUND-06219 D4: Plex-Kopie mit TMDB im Auftrag): als Metadaten
    für core.nfo ({provider, reference_id} bzw. {imdb_id}) oder None."""
    meta = job.get('metadata') or {}
    if _identity(meta):
        return {k: meta.get(k) for k in ('provider', 'reference_id', 'imdb_id') if meta.get(k)}
    for src in (meta, job.get('source') or {}):
        tt = str(src.get('imdb_id') or '')
        if TT.match(tt):
            return {'imdb_id': tt}
        tmdb = str(src.get('tmdb_id') or '')
        if tmdb.isdigit():
            return {'provider': 'TMDB', 'reference_id': tmdb}
        guid = re.search(r'tmdb://(\d+)', json.dumps([src.get('guids'), src.get('guid')], default=str))
        if guid:
            return {'provider': 'TMDB', 'reference_id': guid.group(1)}
    return None


def under(path, roots):
    """Liegt path in einem der Ordner? (aufgelöst; Symlinks/../ führen nicht hinaus)"""
    try:
        p = Path(path).resolve()
    except (OSError, RuntimeError):
        return False
    for r in roots:
        if not r:
            continue
        try:
            p.relative_to(Path(r).expanduser().resolve())
            return True
        except (ValueError, OSError, RuntimeError):
            continue
    return False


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


def check(c, roots, *, exclude=(), apply=True, now=None, probe=None, probe_limit=PROBE_LIMIT):
    """Alle fertigen Film-Downloads prüfen. Gibt eine Zusammenfassung mit Beispielen zurück.

    roots: die Ordner, in die geschrieben werden darf (aktueller Download- und Zwischenspeicher-Ordner). 0.6.220
    (BEFUND-06219 D1): ein Download, der per „Download wiederfinden“ in ein Archiv verknüpft wurde, in einem alten
    Download-Ordner liegt oder nach einem Umzug anderswo, wird nur gezählt („außerhalb“), nie beschrieben. exclude:
    Archivordner (library_dirs) – auch wenn sie im Download-Ordner liegen, wird dort nichts geschrieben."""
    now = time.time() if now is None else now
    roots = [r for r in (roots or []) if r]
    out = {'checked': 0, 'created': 0, 'updated': 0, 'conflicts': 0, 'unreadable': 0, 'missing_files': 0,
           'unrecognized': 0, 'ok': 0, 'outside': 0, 'tracks_added': 0, 'applied': bool(apply), 'samples': [], 'at': now}
    probes = [0]

    def tracks_of(video, side):
        streams = side.get('streams') or []
        if not any(s.get('type') in ('audio', 'subtitle') for s in streams if isinstance(s, dict)) and probes[0] < probe_limit:
            probes[0] += 1
            streams = _probe_streams(video, probe) or streams
        return streams

    def complete(video, nfo):
        """0.6.248: vorhandene NFO ohne Tonspuren → Spuren eintragen (alte NFO einmal als .nfo.bak)."""
        streams = _streams_from(nfo)
        have = {s['type'] for s in streams}
        if {'audio', 'subtitle'} <= have:
            return False
        side = _sidecar(video)
        # 0.6.255 (Mac-Prüfung 0.6.253): hat die NFO schon Tonspuren, kommen fehlende Untertitel dazu wie im Archiv
        # (vorher stieg der Lauf hier aus). Dann nur aus metadata.json, ohne ffprobe: die meisten Downloads haben
        # keine Untertitel, und der tägliche Lauf soll nicht jede Datei neu messen.
        found = tracks_of(video, side) if 'audio' not in have else (side.get('streams') or [])
        data = add_streams(nfo, found, side.get('duration'))
        if data is None:
            return False
        if apply:
            backup = nfo.with_name(nfo.name + '.bak')
            if not backup.exists():
                _write(backup, nfo.read_bytes())
            _write(nfo, data)
        out['tracks_added'] += 1
        sample('Spuren ergänzt', video)
        return True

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
        if not under(video, roots) or under(video, exclude):
            out['outside'] += 1
            sample('außerhalb', video)
            continue
        out['checked'] += 1
        nfo = video.with_suffix('.nfo')
        cat = catalog_meta(c, job)
        if not cat:
            cat = job_identity(job)      # D4: Kennung, die der Auftrag selbst mitbringt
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
                complete(video, nfo)
                continue
            if ids:
                if want[0] not in ids or ids[want[0]] == want[1]:
                    out['ok'] += 1      # gleiche Kennung oder andere Quelle (z. B. TMDB in der NFO, IMDb im Katalog)
                    complete(video, nfo)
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
                if not any(s['type'] == 'audio' for s in streams):      # 0.6.248: Tonspuren der Datei mit hinein
                    streams = tracks_of(video, side) or streams
                _write(nfo, core.nfo(merged(meta, cat), streams, side.get('duration')))
            out['updated'] += 1
            sample('ergänzt', video, catalog={want[0]: want[1]})
            continue
        # keine NFO: nur mit Erkennung anlegen (0.6.260, Björn 1.12.2026 22:18: „ein NFO soll erst angelegt werden, wenn auch ein
        # Film erkannt wurde“) – ohne Kennung bleibt es bei der metadata.json; vorhandene NFO ohne Kennung bleiben unberührt
        if not want:
            out['unrecognized_without_nfo'] = out.get('unrecognized_without_nfo', 0) + 1
            sample('nicht erkannt – keine NFO', video)
            continue
        if apply:
            side = _sidecar(video)
            base = side.get('metadata') if isinstance(side.get('metadata'), dict) and side['metadata'].get('kind') == 'movie' else meta
            _write(nfo, core.nfo(merged(base, cat) if cat else {**base, 'kind': 'movie'}, tracks_of(video, side),
                                 side.get('duration')))
        out['created'] += 1
        sample('angelegt', video, catalog={want[0]: want[1]} if want else {})
    return out


def _notable(result):
    return (result['created'], result['updated'], result['conflicts'], result['unreadable'], result['outside'])


def loop(db, stop, roots, event=None, error=None, first_wait=300, ready=None):
    """Nach dem Start (nach den Heilungen) und dann täglich. roots(): aktuelle Download-Ordner (Einstellungen).
    Protokolliert nur, wenn geschrieben wurde oder sich die Zahl der Konflikte/Unlesbaren/Außerhalb geändert hat (D3)."""
    if stop.wait(first_wait):
        return
    last = (0, 0, 0, 0, 0)
    while not stop.is_set():
        if ready is None or ready():
            try:
                with db() as c:
                    allowed, excluded = roots()
                    result = check(c, allowed, exclude=excluded)
                if event and (result['created'] or result['updated'] or result['tracks_added'] or _notable(result)[2:] != last[2:]):
                    event('download_nfo_checked', **{k: v for k, v in result.items() if k not in ('samples', 'at')},
                          samples=result['samples'][:10])
                last = _notable(result)
            except Exception as exc:
                if error:
                    error('download_nfo', exc)
            if stop.wait(EVERY):
                return
        elif stop.wait(60):
            return
