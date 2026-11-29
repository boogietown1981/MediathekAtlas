"""0.6.174: Ordner und Dateien per Auswahlfenster statt getipptem Pfad (Björn 29.11.2026).

„Wenn ich Ordner eingebe und verlinke, soll ich nicht immer den macOS- oder Windows-Pfad eingeben müssen, sondern ein
Fenster haben, in dem ich ein Verzeichnis auswähle“ – das gilt für lokale Medien, Downloads, Daten, Verbund, Archive
und alles andere mit Ordnern und Dateien. Tippen bleibt als Rückfall.

Das Fenster selbst ist web/folder_picker.js. Es läuft im Browser, die Ordner liegen aber auf dem Rechner bzw. NAS, auf
dem MediathekAtlas läuft – deshalb listet der Server (nur Namen, nur lesend):

* ``roots()``: Startpunkte – Benutzerordner, eingebundene Laufwerke (/Volumes, Laufwerksbuchstaben, /volume1 …), „/“.
* ``listing(path, mode, exts)``: Unterordner eines Ordners, im Dateimodus auch passende Dateien.
* ``native_choose(mode)``: auf dem Mac (nur wenn Browser und App auf demselben Rechner) zusätzlich der echte
  Finder-Dialog über osascript.

Versteckte Einträge (Punkt am Anfang, ._-Begleitdateien, $RECYCLE.BIN …) werden nicht gezeigt. Große oder langsame
Ordner (Netzwerkfreigaben) werden nach MAX_ENTRIES Einträgen bzw. TIME_BUDGET Sekunden abgeschnitten und so markiert.
Inhalte von Dateien werden nie gelesen. Ein durch die Kinderecke gesperrter Browser erreicht die Adressen nicht."""
import os
import re
import subprocess
import threading
import sys
import time
from pathlib import Path

MAX_ENTRIES = 2000
TIME_BUDGET = 4.0
NATIVE_TIMEOUT = 600
_HIDDEN = {'$recycle.bin', 'system volume information', '@eadir', '#recycle', '#snapshot', '@recycle', '.ds_store',
           'lost+found', '@tmp', '@sharebin', '.trashes', '.spotlight-v100', '.fseventsd'}
_EXT = re.compile(r'^[a-z0-9]{1,8}$')


def _natural(name):
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', name.casefold())]


def hidden(name):
    return not name or name.startswith('.') or name.startswith('._') or name.casefold() in _HIDDEN


def _norm(path):
    text = str(path or '').strip()
    if not text:
        raise ValueError('Kein Ordner angegeben')
    if text.startswith('~'):
        text = os.path.expanduser(text)
    if '\x00' in text:
        raise ValueError('Ungültiger Pfad')
    p = Path(text)
    if not p.is_absolute():
        raise ValueError('Bitte einen vollständigen Pfad angeben (z. B. /Volumes/Filme)')
    return Path(os.path.normpath(str(p)))


def roots(platform=None, home=None):
    """Startpunkte für das Auswahlfenster."""
    platform = platform or sys.platform
    home = Path(home or Path.home())
    out, seen = [], set()

    def add(path, name, kind, **extra):
        key = str(path)
        if key in seen:
            return
        try:
            if not Path(path).is_dir():
                return
        except OSError:
            return
        seen.add(key)
        out.append({'path': key, 'name': name, 'kind': kind, **extra})

    add(home, 'Benutzerordner', 'home')
    for sub, label in (('Movies', 'Filme'), ('Downloads', 'Downloads'), ('Desktop', 'Schreibtisch'), ('Videos', 'Videos'),
                       ('Documents', 'Dokumente')):
        add(home / sub, label, 'home')
    try:
        import storage_locations
        drives = storage_locations.volumes()
    except Exception:   # Laufwerksliste ist nur ein Vorschlag
        drives = []
    for v in drives:
        add(v['path'], v.get('name') or v['path'], 'network' if v.get('network') else 'drive',
            free=v.get('free'), total=v.get('total'))
    if platform == 'darwin':
        add('/Volumes', 'Alle Laufwerke (/Volumes)', 'drive')
    if os.name == 'nt' or platform.startswith('win'):
        for letter in 'CDEFGHIJKLMNOPQRSTUVWXYZ':
            add('%s:\\' % letter, 'Laufwerk %s:' % letter, 'drive')
    else:
        add('/', 'Ganzer Rechner (/)', 'system')
    return out


def listing(path, mode='dir', exts=None, show_hidden=False, budget=TIME_BUDGET, limit=MAX_ENTRIES):
    """Inhalt eines Ordners für das Auswahlfenster (nur Namen). ValueError mit verständlichem Text."""
    mode = 'file' if mode == 'file' else 'dir'
    target = _norm(path)
    wanted = set()
    for e in (exts or ()):
        e = str(e).lower().lstrip('.')
        if _EXT.match(e):
            wanted.add(e)
    try:
        if not target.exists():
            raise ValueError('Diesen Ordner gibt es nicht (mehr) – ist das Laufwerk verbunden?')
        if not target.is_dir():
            raise ValueError('Das ist kein Ordner')
    except OSError as exc:
        raise ValueError('Ordner nicht lesbar: %s' % (exc.strerror or exc))
    dirs, files, truncated = [], [], False
    started = time.monotonic()
    try:
        with os.scandir(target) as it:
            for n, entry in enumerate(it):
                if n >= limit * 4 or (n % 50 == 0 and time.monotonic() - started > budget):
                    truncated = True
                    break
                if not show_hidden and hidden(entry.name):
                    continue
                try:
                    is_dir = entry.is_dir()
                except OSError:
                    continue
                if is_dir:
                    dirs.append({'name': entry.name, 'path': os.path.join(str(target), entry.name)})
                elif mode == 'file':
                    ext = entry.name.rsplit('.', 1)[-1].lower() if '.' in entry.name else ''
                    if wanted and ext not in wanted:
                        continue
                    try:
                        size = entry.stat().st_size
                    except OSError:
                        size = None
                    files.append({'name': entry.name, 'path': os.path.join(str(target), entry.name), 'size': size})
                if len(dirs) + len(files) >= limit:
                    truncated = True
                    break
    except PermissionError:
        raise ValueError('Keine Berechtigung für diesen Ordner. Auf dem Mac ggf. unter Systemeinstellungen → '
                         'Datenschutz & Sicherheit → Dateien und Ordner bzw. Festplattenvollzugriff erlauben.')
    except OSError as exc:
        raise ValueError('Ordner nicht lesbar: %s' % (exc.strerror or exc))
    dirs.sort(key=lambda d: _natural(d['name']))
    files.sort(key=lambda f: _natural(f['name']))
    parent = str(target.parent) if target.parent != target else ''
    writable = os.access(str(target), os.W_OK)
    return {'path': str(target), 'name': target.name or str(target), 'parent': parent, 'dirs': dirs, 'files': files,
            'truncated': truncated, 'writable': writable, 'mode': mode, 'sep': os.sep}


def native_available(network, platform=None):
    """Den echten Finder-Dialog gibt es nur auf dem Mac und nur, wenn Browser und App auf demselben Rechner laufen."""
    platform = platform or sys.platform
    return platform == 'darwin' and not network and os.path.exists('/usr/bin/osascript')


def _applescript(text):
    return text.replace('\\', '\\\\').replace('"', '\\"')


def native_choose(mode='dir', start='', prompt='', runner=subprocess.run):
    """Finder-Dialog „Ordner/Datei wählen“. Rückgabe: Pfad oder '' bei Abbruch."""
    what = 'file' if mode == 'file' else 'folder'
    script = 'POSIX path of (choose %s with prompt "%s"' % (what, _applescript(prompt or
             ('Datei für MediathekAtlas auswählen' if what == 'file' else 'Ordner für MediathekAtlas auswählen')))
    try:
        if start and Path(start).is_dir():
            script += ' default location (POSIX file "%s")' % _applescript(str(start))
    except OSError:
        pass
    script += ')'
    # „activate“ holt den Dialog nach vorn, sonst liegt er hinter dem Browserfenster (ohne fremde App zu steuern,
    # also ohne Rückfrage „… möchte System Events steuern“)
    args = ['/usr/bin/osascript', '-e', 'activate', '-e', script]
    try:
        done = runner(args, capture_output=True, text=True, timeout=NATIVE_TIMEOUT)
    except subprocess.TimeoutExpired:
        return ''
    except OSError as exc:
        raise ValueError('Finder-Dialog nicht verfügbar: %s' % exc)
    if done.returncode != 0:
        if '-128' in (done.stderr or ''):   # Abbrechen
            return ''
        raise ValueError('Finder-Dialog fehlgeschlagen: %s' % ((done.stderr or '').strip()[:200] or done.returncode))
    out = (done.stdout or '').strip()
    if len(out) > 1 and out.endswith('/'):
        out = out[:-1]
    return out


# 0.6.187 (Mac-Prüfung 0.6.186, Finder-Fenster mit Björns Ja: nach 60 s „Der lokale Dienst antwortet seit 60 Sekunden
# nicht“, nach 600 s ohne Klick BrokenPipeError): der Dialog läuft im Hintergrund, die Seite fragt kurz nach dem Stand.
# Keine Anfrage wartet mehr auf den Dialog; höchstens ein Dialog gleichzeitig.
_NATIVE = {'seq': 0, 'id': 0, 'state': None}
_NATIVE_LOCK = threading.Lock()


def native_start(mode='dir', start='', prompt='', runner=None, on_done=None):
    """Startet den Finder-Dialog im Hintergrund; Rückgabe {'id', 'pending'} (ein laufender Dialog wird weiterverwendet)."""
    with _NATIVE_LOCK:
        state = _NATIVE['state']
        if state is not None and state.get('pending'):
            return {'id': _NATIVE['id'], 'pending': True, 'running': True}
        _NATIVE['seq'] += 1
        job = _NATIVE['seq']
        _NATIVE['id'], _NATIVE['state'] = job, {'pending': True}

    def work():
        result = {'pending': False, 'path': '', 'cancelled': True}
        try:
            began = time.monotonic()
            chosen = native_choose(mode, start, prompt, **({'runner': runner} if runner else {}))
            result.update(path=chosen, cancelled=not chosen,
                          timeout=not chosen and time.monotonic() - began >= NATIVE_TIMEOUT - 1)
        except ValueError as exc:
            result.update(error=str(exc))
        with _NATIVE_LOCK:
            if _NATIVE['id'] == job:
                _NATIVE['state'] = result
        if on_done:
            try:
                on_done(result)
            except Exception:
                pass
    threading.Thread(target=work, daemon=True, name='fs_native_choose').start()
    return {'id': job, 'pending': True}


def native_result(job):
    """Stand des Dialogs ``job``: {'pending': True} solange offen, danach {'path', 'cancelled', …} (einmal abholbar)."""
    with _NATIVE_LOCK:
        if _NATIVE['id'] != job or _NATIVE['state'] is None:
            return {'pending': False, 'path': '', 'cancelled': True, 'gone': True}
        state = dict(_NATIVE['state'], id=job)
        if not state.get('pending'):
            _NATIVE['state'] = None
        return state

