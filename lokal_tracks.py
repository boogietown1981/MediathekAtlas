"""Ton- und Untertitelspuren des lokalen Archivs im Hintergrund lesen und fehlende Spurangaben in vorhandene NFO eintragen
(0.6.249, Björn 1.12.2026 19:37: „bei der nfo, wenn dort keine Ton- und Untertitelspuren erfasst sind, möchte ich, dass diese
ergänzt werden, auch ohne dass ich dies extra bestätige“ und „sehe ich den Fortschritt der gescannten Dateien irgendwo?“).

* liest jede Datei des Archivs einmal mit ffprobe (lokal_details.media, zwischengespeichert nach Größe + Änderungszeit) –
  gedrosselt (eine Datei nach der anderen, Pause dazwischen), wiederaufnehmbar (gelesene stehen im Zwischenspeicher);
* eine **vorhandene** NFO ohne <audio>/<subtitle> bekommt die Spuren unter <fileinfo><streamdetails>; alles andere der NFO
  bleibt (Kommentare, unbekannte Felder), vorhandene Spurangaben werden nie überschrieben, die alte NFO bleibt einmal als
  „….nfo.bak“ daneben; nur wenn der Ordner beschreibbar ist, sonst still übersprungen (gezählt);
* ohne NFO wird im Archiv nichts angelegt (bleibt auf Klick); eine NFO, die einen anderen Film beschreibt, bleibt unberührt;
* ausgehängte Freigabe: deren Dateien werden übersprungen und beim nächsten Lauf nachgeholt;
* Fortschritt für „Lokale Medien“: gelesen/gesamt, NFO ergänzt, letzte Datei, Fehler.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import lokal
import lokal_details
import nfo_streams

PAUSE = 0.5                 # Sekunden zwischen zwei Dateien (schont Freigaben und ältere Geräte)
EVERY = 6 * 3600            # danach alle 6 h (neue Dateien), oder direkt nach einem Einlesen
FIRST_WAIT = 600            # erst 10 min nach dem Start
# 0.6.279 (Diagnose 0.6.266 M4, N1): Zustand und Protokoll ohne Datei- oder NFO-Namen – der Zustand landet in status.json und
# im Diagnose-Export, Namen privater Dateien dürfen dort nicht stehen. Nur Zähler und allgemeine Hinweise.
STATE = {'running': False, 'total': 0, 'read': 0, 'nfo_added': 0, 'nfo_skipped': 0, 'errors': 0,
         'last_error': '', 'started': 0.0, 'finished': 0.0}
_LOCK = threading.Lock()
_WAKE = threading.Event()


def state():
    return dict(STATE)


def wake():
    """Nach einem Einlesen: neue Dateien bald lesen."""
    _WAKE.set()


def _parse(raw):
    return nfo_streams.parse(raw)


def add_tracks(nfo_path, media):
    """Neue Bytes der NFO mit den fehlenden Bild-/Ton-/Untertitelangaben oder None (nichts zu tun, unlesbar, fremdes Format,
    nicht sicher einzufügen). 0.6.253: ein Weg mit den Downloads (nfo_streams); jeder fehlende Typ einzeln (Code-Review F2)."""
    if not media or not (media.get('audio') or media.get('subtitles')):
        return None
    try:
        if os.path.getsize(nfo_path) > lokal.NFO_MAX:
            return None
        raw = Path(nfo_path).read_bytes()
    except OSError:
        return None

    def build(missing):
        holder = ET.Element('x')
        lokal_details.streamdetails(holder, {'video': media.get('video') if 'video' in missing else None,
                                             'audio': media.get('audio') if 'audio' in missing else [],
                                             'subtitles': media.get('subtitles') if 'subtitle' in missing else []},
                                    media.get('duration') if 'video' in missing else 0)
        sd = holder.find('fileinfo/streamdetails')
        return list(sd) if sd is not None else []
    return nfo_streams.complete(raw, build)


def _write(nfo, data):
    nfo_streams.write(nfo, data, backup=True)      # 0.6.267: ein Schreibweg mit den Downloads


def _items(root):
    db = lokal._connect(root)
    try:
        return [dict(r) for r in db.execute("SELECT id, kind, path, folder, size, mtime FROM lokal_items "
                                            "WHERE kind IN ('movie','episode') AND state='ok' ORDER BY folder, path")]
    finally:
        db.close()


def _cached_ids(root):
    db = lokal_details._connect(root)
    try:
        return {r[0]: (r[1], r[2]) for r in db.execute('SELECT id, size, mtime FROM lokal_media')}
    finally:
        db.close()


def _fresh(row, hit):
    return bool(hit) and hit[0] == row.get('size') and abs((hit[1] or 0) - (row.get('mtime') or 0)) < 1


def run_once(root, stop=None, pause=PAUSE, probe=None, event=None):
    """Ein Durchgang über das Archiv. probe(root, item_id) → Spuren (Tests); Standard lokal_details.media."""
    if not _LOCK.acquire(blocking=False):
        return None
    try:
        rows = _items(root)
        cached = _cached_ids(root)
        STATE.update(running=True, total=len(rows), read=sum(1 for r in rows if _fresh(r, cached.get(r['id']))), nfo_added=0,
                     nfo_skipped=0, errors=0, last_error='', started=time.time(), finished=0.0)
        if probe is None and not lokal_details._ffprobe():
            STATE['last_error'] = 'ffprobe fehlt – Tonspuren lassen sich nicht lesen (Einstellungen → Werkzeuge)'
            return dict(STATE)
        folders = lokal.dirs(root)
        skip = lokal.excludes(root)          # 0.6.256: in ausgeschlossenen Unterordnern wird nie etwas geschrieben
        down = set()
        for row in rows:
            if stop is not None and stop.is_set():
                break
            folder = row.get('folder') or ''
            if folder in down:
                continue
            path = row.get('path') or ''
            if not lokal.allowed(path, folders) or any(lokal._inside(path, e) for e in skip):
                continue
            try:
                here = os.path.isfile(path)
            except OSError:
                here = False
            if not here:
                try:
                    if not os.path.isdir(folder) or not any(True for _ in os.scandir(folder)):
                        down.add(folder)      # Freigabe ausgehängt: später
                except OSError:
                    down.add(folder)
                continue
            fresh = _fresh(row, cached.get(row['id']))
            try:
                media = probe(root, row['id']) if probe else lokal_details.media(root, row['id'])
            except ValueError as exc:
                STATE['errors'] += 1
                STATE['last_error'] = _hint(exc)
                continue
            if not fresh and media.get('source') != 'nfo':
                STATE['read'] += 1
            if media.get('source') != 'nfo':
                _complete_nfo(root, row, media)
            if not fresh and stop is not None and stop.wait(pause):
                break
        return dict(STATE)
    finally:
        STATE.update(running=False, finished=time.time())
        if event and (STATE['nfo_added'] or STATE['errors'] or STATE['nfo_skipped']):
            event('lokal_tracks_checked', **{k: STATE[k] for k in ('total', 'read', 'nfo_added', 'nfo_skipped', 'errors', 'last_error')})
        _LOCK.release()


import errno as _errno
_OS_TEXT = {_errno.ENOENT: 'Datei nicht gefunden', _errno.EACCES: 'keine Berechtigung', _errno.EPERM: 'keine Berechtigung',
            _errno.EROFS: 'Freigabe nur lesbar', _errno.ENOSPC: 'kein Speicherplatz frei', _errno.EIO: 'Lesefehler auf dem Datenträger',
            _errno.ETIMEDOUT: 'Zeitüberschreitung (Freigabe langsam?)', _errno.EBUSY: 'Datei gerade belegt',
            _errno.ENOTDIR: 'Ordner nicht gefunden', _errno.EISDIR: 'Ordner statt Datei'}


def _hint(exc):
    """Fehlertext ohne Pfad: bei OSError nur die Systemmeldung, sonst die (allgemeine) Meldung ohne Pfadteile."""
    if isinstance(exc, OSError):
        # 0.6.280 (Mac-Befund 0.6.279 H3): Systemmeldung deutsch statt „No such file or directory“
        return _OS_TEXT.get(exc.errno, 'Systemfehler %s' % (exc.errno if exc.errno is not None else type(exc).__name__))
    text = str(exc)
    if os.sep in text or '/' in text or '\\' in text:
        head = text.split(':', 1)[0]
        return head[:120] if head != text and not any(ch in head for ch in '/\\') else type(exc).__name__
    return text[:120]


def _complete_nfo(root, row, media):
    nfo = lokal_details._row_nfo(row)
    if not nfo:
        return False
    nfo = Path(nfo)
    data = add_tracks(nfo, media)
    if data is None:
        return False
    if not os.access(nfo.parent, os.W_OK) or not os.access(nfo, os.W_OK):
        STATE['nfo_skipped'] += 1
        return False
    try:
        _write(nfo, data)
    except OSError as exc:
        STATE['nfo_skipped'] += 1
        STATE['last_error'] = 'NFO nicht beschreibbar: ' + _hint(exc)
        return False
    STATE['nfo_added'] += 1
    # Merker der NFO nachziehen, damit das nächste Einlesen sie nicht als „geändert“ neu bearbeitet
    path = row.get('path') or ''
    try:
        single = sum(1 for p in Path(path).parent.iterdir() if p.suffix.lower() in lokal.VIDEO) == 1
        db = lokal._connect(root)
        try:
            with db:
                db.execute('UPDATE lokal_items SET nfo_mtime=? WHERE id=?', (lokal._nfo_stamp(path, single), row['id']))
        finally:
            db.close()
    except OSError:
        pass
    return True


def loop(root, stop, event=None, error=None, ready=None, first_wait=FIRST_WAIT):
    if stop.wait(first_wait):
        return
    while not stop.is_set():
        if (ready is None or ready()) and lokal.dirs(root) and not lokal.state(root).get('running'):
            try:
                run_once(root, stop, event=event)
            except Exception as exc:
                if error:
                    error('lokal_tracks', exc)
            _WAKE.clear()
            waited = 0
            while waited < EVERY and not stop.is_set():
                if _WAKE.wait(30):
                    break
                waited += 30
        elif stop.wait(60):
            return
