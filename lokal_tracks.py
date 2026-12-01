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

PAUSE = 0.5                 # Sekunden zwischen zwei Dateien (schont Freigaben und ältere Geräte)
EVERY = 6 * 3600            # danach alle 6 h (neue Dateien), oder direkt nach einem Einlesen
FIRST_WAIT = 600            # erst 10 min nach dem Start
STATE = {'running': False, 'total': 0, 'read': 0, 'nfo_added': 0, 'nfo_skipped': 0, 'errors': 0, 'last_file': '',
         'last_error': '', 'started': 0.0, 'finished': 0.0}
_LOCK = threading.Lock()
_WAKE = threading.Event()


def state():
    return dict(STATE)


def wake():
    """Nach einem Einlesen: neue Dateien bald lesen."""
    _WAKE.set()


def _parse(raw):
    """XML mit Kommentaren und Verarbeitungsanweisungen (bleiben beim Zurückschreiben erhalten)."""
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    parser.feed(raw)
    return parser.close()


def add_tracks(nfo_path, media):
    """Neue Bytes der NFO mit den fehlenden Ton-/Untertitelangaben oder None (nichts zu tun, unlesbar, fremdes Format)."""
    if not media or not (media.get('audio') or media.get('subtitles')):
        return None
    try:
        if os.path.getsize(nfo_path) > lokal.NFO_MAX:
            return None
        raw = Path(nfo_path).read_bytes()
    except OSError:
        return None
    text = raw.decode('utf-8', 'replace')
    start = text.find('<')
    if start < 0 or '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper():
        return None
    try:
        root = _parse(text[start:].strip())
    except ET.ParseError:
        return None
    if root.tag not in ('movie', 'episodedetails'):
        return None
    sd = root.find('fileinfo/streamdetails')
    have = {e.tag for e in (list(sd) if sd is not None else [])}
    if 'audio' in have or 'subtitle' in have:
        return None                 # Spurangaben stehen schon drin: nie überschreiben
    new = ET.Element('x')
    lokal_details.streamdetails(new, {'video': None if 'video' in have else media.get('video'),
                                      'audio': media.get('audio'), 'subtitles': media.get('subtitles')},
                                0 if 'video' in have else media.get('duration'))
    items = list(new.find('fileinfo/streamdetails'))
    if sd is None:
        info = root.find('fileinfo')
        if info is None:
            info = ET.SubElement(root, 'fileinfo')
        sd = ET.SubElement(info, 'streamdetails')
    sd.extend(items)
    ET.indent(root)
    # Kommentare vor dem Wurzelelement (gehören nicht zum Baum) bleiben ebenfalls stehen
    body = text[start:].strip()
    head = body[:body.find('<' + root.tag)] if ('<' + root.tag) in body else ''
    if head.startswith('<?xml'):
        head = head[head.find('?>') + 2:] if '?>' in head else ''
    head = head.strip()
    return (b"<?xml version='1.0' encoding='utf-8'?>\n" + (head.encode('utf-8') + b'\n' if head else b'')
            + ET.tostring(root, encoding='utf-8'))


def _write(nfo, data):
    backup = nfo.with_name(nfo.name + '.bak')
    if not backup.exists():
        tmp = backup.with_name(backup.name + '.partial')
        tmp.write_bytes(nfo.read_bytes())
        os.replace(tmp, backup)
    tmp = nfo.with_name(nfo.name + '.partial')
    tmp.write_bytes(data)
    os.replace(tmp, nfo)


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
                     nfo_skipped=0, errors=0, last_file='', last_error='', started=time.time(), finished=0.0)
        if probe is None and not lokal_details._ffprobe():
            STATE['last_error'] = 'ffprobe fehlt – Tonspuren lassen sich nicht lesen (Einstellungen → Werkzeuge)'
            return dict(STATE)
        folders = lokal.dirs(root)
        down = set()
        for row in rows:
            if stop is not None and stop.is_set():
                break
            folder = row.get('folder') or ''
            if folder in down:
                continue
            path = row.get('path') or ''
            if not lokal.allowed(path, folders):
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
                STATE['last_error'] = '%s: %s' % (os.path.basename(path), str(exc)[:120])
                continue
            if not fresh and media.get('source') != 'nfo':
                STATE['read'] += 1
                STATE['last_file'] = os.path.basename(path)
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
        STATE['last_error'] = '%s: %s' % (nfo.name, str(exc)[:120])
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
