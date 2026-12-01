"""Ausgetragene lokale Titel überall entfernen (0.6.256).

Björn 1.12.2026: beim Einlesen einer ganzen Freigabe kamen Privatvideos als Filme in die App. Wird ein Ordner ausgetragen
oder ein Unterordner ausgeschlossen, löscht lokal.apply_folders die Einträge der lokalen Medien; hier verschwinden sie auch
aus allem, was Kennungen lokaler Titel aufbewahrt:

* Verlauf, Weiterschauen, Merkliste und Anheften (watch.sqlite3, Schlüssel ``lokal:<id>``, auch je Kinderprofil ``kp<n>:lokal:<id>``);
* Freigaben/Sperren einzelner lokaler Kacheln der Kinderecke (kids_choices ``tile:lokal:<id>``);
* das Personenverzeichnis (people.sqlite, catalog_refs mit Quelle „lokal“).

Katalog, Kacheln und Kinderecke lesen den gemeinsamen Index; der wird vom Aufrufer neu aufgebaut. Es wird keine Datei
gelöscht. Jeder Teil läuft für sich: ein Fehler in einem kostet die anderen nicht.
"""
from __future__ import annotations

import re

ID = re.compile(r'^[a-z][0-9a-f]{20}$')


def _chunks(ids, size=400):
    for start in range(0, len(ids), size):
        yield ids[start:start + size]


def purge(root, ids, catalog_db=None):
    """Gibt die Zahl der entfernten Einträge je Bereich zurück."""
    ids = sorted({str(i) for i in ids or () if ID.match(str(i))})
    out = {'items': len(ids), 'watch': 0, 'kids': 0, 'people': 0, 'errors': 0}
    if not ids:
        return out
    try:
        import watch_state
        with watch_state._db(root) as c:
            for part in _chunks(ids):
                keys = ['lokal:' + i for i in part]
                out['watch'] += c.execute('DELETE FROM entries WHERE key IN (%s)' % ','.join('?' * len(keys)), keys).rowcount
                for i in part:
                    out['watch'] += c.execute("DELETE FROM entries WHERE key LIKE 'kp%' AND substr(key,-?)=?",
                                              (len(':lokal:' + i), ':lokal:' + i)).rowcount
    except Exception:
        out['errors'] += 1
    if catalog_db is not None:
        try:
            with catalog_db() as c:
                if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='kids_choices'").fetchone():
                    for part in _chunks(ids):
                        keys = ['tile:lokal:' + i for i in part]
                        out['kids'] += c.execute('DELETE FROM kids_choices WHERE key IN (%s)' % ','.join('?' * len(keys)), keys).rowcount
        except Exception:
            out['errors'] += 1
    try:
        import people
        with people._LOCK:
            db = people._db(root)
            try:
                with db:
                    for part in _chunks(ids):
                        out['people'] += db.execute("DELETE FROM catalog_refs WHERE source='lokal' AND id IN (%s)"
                                                    % ','.join('?' * len(part)), part).rowcount
            finally:
                db.close()
    except Exception:
        out['errors'] += 1
    try:
        import diagnostics
        diagnostics.event('lokal_purged', **out)
    except Exception:
        pass
    return out
