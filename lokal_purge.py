"""Ausgetragene lokale Titel überall entfernen (0.6.256).

Björn 1.12.2026: beim Einlesen einer ganzen Freigabe kamen Privatvideos als Filme in die App. Wird ein Ordner ausgetragen
oder ein Unterordner ausgeschlossen, löscht lokal.apply_folders die Einträge der lokalen Medien; hier verschwinden sie auch
aus allem, was Kennungen lokaler Titel aufbewahrt:

* Verlauf, Weiterschauen, Merkliste und Anheften (watch.sqlite3, Schlüssel ``lokal:<id>``, auch je Kinderprofil ``kp<n>:lokal:<id>``);
* Freigaben/Sperren einzelner lokaler Kacheln der Kinderecke (kids_choices ``tile:lokal:<id>``);
* das Personenverzeichnis (people.sqlite, catalog_refs mit Quelle „lokal“);
* 0.6.257 (Mac-Prüfung 0.6.256, P1–P3): die geteilten Abgleichsantworten, die der Abgleich lokaler Titel gespeichert hat
  (reference_share.sqlite3, Quelle „Lokales Archiv“, Schlüssel aus Art/Titel/Jahr); die fertige Kinderecke-Liste
  (sofort, nicht erst nach ihrem Neuaufbau). Gelöscht wird mit secure_delete (überschrieben, nicht nur freigegeben),
  danach wird das WAL geleert. Abgleichsberichte und ffprobe-Zwischenspeicher löscht lokal.apply_folders.
  reference_share geht nicht in den Verbund (nur lokale Datei). Der Negativ-Zwischenspeicher (negative_cache) enthält
  nur Prüfsummen der Suchanfragen und verfällt nach höchstens 7 Tagen.

0.6.259: reference_share wird danach mit VACUUM neu geschrieben (Index-Seiten), und Zeilen des Diagnoseprotokolls mit
Titel, Kennung oder Pfad der ausgetragenen Titel werden gestrichen (diagnostics.forget).

Katalog, Kacheln und Kinderecke lesen den gemeinsamen Index; der wird vom Aufrufer neu aufgebaut. Es wird keine Datei
gelöscht. Jeder Teil läuft für sich: ein Fehler in einem kostet die anderen nicht.
"""
from __future__ import annotations

import re

ID = re.compile(r'^[a-z][0-9a-f]{20}$')


def _chunks(ids, size=400):
    for start in range(0, len(ids), size):
        yield ids[start:start + size]


def _checkpoint(c):
    try:
        c.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    except Exception:
        pass


def purge(root, removed, catalog_db=None):
    """``removed``: Kennungen oder {'id','kind','title','year'} (lokal.apply_folders). Gibt die Zahl der entfernten
    Einträge je Bereich zurück."""
    rows = [r if isinstance(r, dict) else {'id': r} for r in removed or ()]
    ids = sorted({str(r.get('id')) for r in rows if ID.match(str(r.get('id')))})
    out = {'items': len(ids), 'watch': 0, 'kids': 0, 'kids_tiles': 0, 'people': 0, 'shared': 0, 'errors': 0}
    if not ids:
        return out
    try:
        import kids_catalog
        out['kids_tiles'] = kids_catalog.drop_local(ids)
    except Exception:
        out['errors'] += 1
    try:
        import watch_state
        with watch_state._db(root) as c:
            c.execute('PRAGMA secure_delete=ON')
            for part in _chunks(ids):
                keys = ['lokal:' + i for i in part]
                out['watch'] += c.execute('DELETE FROM entries WHERE key IN (%s)' % ','.join('?' * len(keys)), keys).rowcount
                for i in part:
                    out['watch'] += c.execute("DELETE FROM entries WHERE key LIKE 'kp%' AND substr(key,-?)=?",
                                              (len(':lokal:' + i), ':lokal:' + i)).rowcount
        with watch_state._db(root) as c:
            _checkpoint(c)
    except Exception:
        out['errors'] += 1
    if catalog_db is not None:
        try:
            with catalog_db() as c:
                c.execute('PRAGMA secure_delete=ON')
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
                db.execute('PRAGMA secure_delete=ON')
                with db:
                    for part in _chunks(ids):
                        out['people'] += db.execute("DELETE FROM catalog_refs WHERE source='lokal' AND id IN (%s)"
                                                    % ','.join('?' * len(part)), part).rowcount
                _checkpoint(db)
            finally:
                db.close()
    except Exception:
        out['errors'] += 1
    try:
        import lokal
        import portal_enrichment
        import reference_share
        keys = {reference_share.key(portal_enrichment.identity(r)) for r in rows if r.get('kind') and r.get('title')}
        keys.discard('')
        if keys:
            db = reference_share._connect(root)
            try:
                db.execute('PRAGMA secure_delete=ON')
                with db:
                    for k in keys:
                        out['shared'] += db.execute('DELETE FROM shared_lookups WHERE key=? AND source=?',
                                                    (k, lokal.NAME)).rowcount
                _checkpoint(db)
                # 0.6.259 (BEFUND-06257-06258 P2-Rest): die Schlüssel standen trotz secure_delete noch in Seiten des
                # Primärschlüssel-Index – die Datei ist klein (~160 kB), also neu schreiben
                if out['shared']:
                    db.execute('VACUUM')
            finally:
                db.close()
    except Exception:
        out['errors'] += 1
    try:
        # 0.6.259 (BEFUND-06257-06258): Abgleichsmeldungen (provider_complete) nannten die Privattitel im
        # Diagnoseprotokoll und damit im Diagnose-Export – Zeilen mit Titel, Kennung oder Dateipfad entfernen
        import diagnostics
        marks = [str(r.get(k) or '') for r in rows for k in ('id', 'title', 'path')]
        out['log_lines'] = diagnostics.forget(marks)
    except Exception:
        out['errors'] += 1
    try:
        import diagnostics
        diagnostics.event('lokal_purged', **out)
    except Exception:
        pass
    return out
