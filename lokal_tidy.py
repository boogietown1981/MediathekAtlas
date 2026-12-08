"""Erkannte lokale Filme: Dateiname, Filmordner und NFO an die Kennung anpassen – nur nach Vorschau und Klick (0.6.316).

Björn 8.12.2026 20:12/20:13: „generell gilt auch für eingebundene Filme, wenn sie erkannt werden, dass der Name und Struktur
sowie NFO geprüft und angepasst werden“ – „nach Vorschau und Klick“. Von selbst geschieht nichts:

* ``plan`` rechnet nur (liest Ordnerlisten, ändert nichts) und nennt je Film, was sich ändern würde, und je übergangenem
  Film den Grund.
* ``apply`` führt ausschließlich die vom Nutzer angekreuzten Vorschläge aus und rechnet sie vorher selbst neu (der Browser
  schickt nur Kennungen, keine Pfade). Jede Umbenennung steht im Protokoll ``lokal_tidy_log``; ``undo`` nimmt die letzte
  Anpassung zurück.

Angepasst wird nur bei sicherer Kennung (genau ein gültiger Treffer des Abgleichs, portal_reference.selected) mit Jahr:

* Datei → „Titel (Jahr)[ - Fassung Auflösung Codec Ton].ext“; Begleitdateien mit demselben Stamm (NFO, Untertitel,
  „-poster.jpg“ …) gehen mit;
* Filmordner → „Titel (Jahr)“, aber nur wenn der Film allein in einem eigenen Unterordner liegt (flache Archive bleiben flach,
  eingetragene Archivordner werden nie umbenannt);
* NFO → anlegen, wenn sie fehlt; berichtigen (alte bleibt als „.bak-…“), wenn sie einen anderen Film beschreibt, keine Kennung
  trägt oder einer anderen Kennung widerspricht. Eine passende NFO bleibt unberührt.

Bewusst übergangen (lieber offen lassen als falsch anfassen): Teile (CD1/CD2), mehrere Fassungen mit demselben Zielnamen,
Folgen und Serien, Dateien außerhalb der eingetragenen Ordner, nicht erreichbare Dateien, vorhandene Ziele. Es wird nichts
gelöscht und nichts verschoben – nur im selben Ordner umbenannt. Verlauf, Merkliste, Abgleich und Spuren-Zwischenspeicher
ziehen auf die neue Kennung der Datei um.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import unicodedata
from pathlib import Path

import lokal

SCHEMA = '''CREATE TABLE IF NOT EXISTS lokal_tidy_log(n INTEGER PRIMARY KEY AUTOINCREMENT, batch TEXT NOT NULL, at REAL NOT NULL,
  old_id TEXT NOT NULL, new_id TEXT NOT NULL, moves TEXT NOT NULL, nfo TEXT NOT NULL DEFAULT '{}', undone REAL NOT NULL DEFAULT 0,
  check_row TEXT NOT NULL DEFAULT '')'''
MAX_APPLY = 500
NAME_MAX = 180                     # Zeichen des Dateistamms; alle üblichen Dateisysteme tragen 255 Bytes je Name
_BAD = re.compile(r'[\\*?"<>|\x00-\x1f]')
_SIDE_NEXT = '.-'                  # „Film.nfo“, „Film.de.srt“, „Film-poster.jpg“


def _connect(root):
    db = lokal._connect(root)
    db.execute(SCHEMA)
    return db


def _nfc(text):
    return unicodedata.normalize('NFC', str(text or ''))


def safe_name(text):
    """Titel als Datei-/Ordnername für macOS, Windows, Linux und NAS-Freigaben (ohne / \\ : * ? " < > |, kein Punkt am Ende)."""
    text = _nfc(text).replace(' : ', ' - ').replace(': ', ' - ').replace(':', '-').replace('/', '-')
    text = re.sub(r'\s+', ' ', _BAD.sub('', text)).strip(' .')
    return text[:NAME_MAX].rstrip(' .')


def _tokens(stem):
    """Fassung, Auflösung, Codec und Ton aus dem alten Namen bleiben erhalten (die App liest daraus die Fassungs-Beschriftung)."""
    out = []
    for rx in (lokal._EDITION, lokal._RES, lokal._CODEC, lokal._AUDIO):
        m = rx.search(stem)
        if m:
            out.append(m.group(1))
    return out


def _tail(stem, year):
    """0.6.317 (BEFUND-06316 H3: „… - 1080p - MPEG Video DTS-HD“ verlor „MPEG Video“): alles, was im alten Namen hinter dem Jahr
    steht, bleibt wörtlich erhalten. Steht kein Jahr im Namen, lässt sich der Rest nicht sicher vom Titel trennen – dann bleiben
    die erkannten Merkmale (Fassung, Auflösung, Codec, Ton)."""
    last = None
    for m in lokal.YEAR.finditer(stem):
        if int(m.group(1)) in (year - 1, year, year + 1):
            last = m
    if last is None or last.start() == 0:
        return ' '.join(_tokens(stem))
    return _BAD.sub('', stem[last.end():]).strip(' .-_()[]')


def target_stem(title, year, old_stem=''):
    base = '%s (%s)' % (safe_name(title), int(year))
    extra = _tail(old_stem, int(year))
    return (base + (' - ' + extra if extra else ''))[:NAME_MAX + 60].rstrip(' .')


def _spelling_only(a, b):
    """0.6.317 (BEFUND-06316 H1: 2.086 Vorschläge, fast nur „Titel - (Jahr) - …“ statt „Titel (Jahr) - …“): dieselben Wörter in
    derselben Reihenfolge, das Jahr steht schon in Klammern, nur Trennzeichen oder Groß-/Kleinschreibung sind anders – kein Grund,
    eine Datei oder einen Ordner umzubenennen. Namen ohne „(Jahr)“ („heat.1995.bdrip“) werden weiter vorgeschlagen."""
    return bool(re.search(r'\((?:19|20)\d\d\)', a)) and lokal._norm_words(a) == lokal._norm_words(b)


def _sure(report):
    """(Titel, Jahr, {art: kennung}) der sicheren Zuordnung, sonst None."""
    import portal_reference
    import lokal_details
    sel = portal_reference.selected(report)
    if not sel:
        return None
    meta = (report or {}).get('metadata') or {}
    title, year = sel.get('title') or meta.get('title'), sel.get('year') or meta.get('year')
    tag = lokal_details.PROVIDER_TAG.get(sel.get('provider'))
    if not title or not safe_name(title) or not tag or not sel.get('reference_id'):
        return None
    try:
        year = int(year)
    except (TypeError, ValueError):
        return None
    if not 1880 <= year <= 2100:
        return None
    ids = {tag: str(sel['reference_id']).split('/')[-1]}
    if str(meta.get('imdb_id') or '').startswith('tt'):
        ids.setdefault('imdb', str(meta['imdb_id']))
    return str(title), year, ids


def _close(a, b):
    """Derselbe Titel in derselben Sprache, nur anders geschrieben oder kürzer („ostwind aufbruch“ / „Ostwind – Aufbruch nach Ora“)?"""
    wa = set(lokal._norm_words(a)) - lokal._STOP
    wb = set(lokal._norm_words(b)) - lokal._STOP
    if not wa or not wb:
        return False
    return wa <= wb or wb <= wa or len(wa & wb) / len(wa | wb) >= 0.6


def name_title(row_title, ref_title):
    """Titel für Datei, Ordner und NFO: der Titel der Kennung, wenn der gezeigte Titel nur eine andere Schreibweise ist; steht
    der Titel der Kennung in einer anderen Sprache („Der Pate“ / „The Godfather“), bleibt der gezeigte Titel."""
    return ref_title if not row_title or _close(row_title, ref_title) else str(row_title)


def _nfo_action(row, ids):
    """'' (passt), 'anlegen' oder 'berichtigen'."""
    if row.get('nfo_note'):
        return 'berichtigen'             # 0.6.212: NFO beschreibt einen anderen Film
    if not row.get('nfo'):
        return 'anlegen'
    have = {'imdb': row.get('imdb_id') or '', 'tmdb': str(row.get('tmdb_id') or '')}
    if not have['imdb'] and not have['tmdb']:
        return 'berichtigen'             # NFO ohne Kennung
    for tag, value in ids.items():
        if have.get(tag) and have[tag] != value:
            return 'berichtigen'         # NFO nennt eine andere Kennung
    return ''


def _listing(folder, cache):
    if folder not in cache:
        try:
            names = [n for n in os.listdir(folder) if not n.startswith('._')]
        except OSError:
            names = None
        cache[folder] = names
    return cache[folder]


def _sidecars(folder, names, stem):
    """Begleitdateien eines Videos: gleicher Stamm, danach „.“ oder „-“; gehört eine Datei eher zu einem Video mit längerem
    Stamm („Film-2.mkv“ neben „Film.mkv“), bleibt sie dort."""
    stems = [os.path.splitext(n)[0] for n in names if os.path.splitext(n)[1].lower() in lokal.VIDEO]
    out = []
    for n in names:
        if os.path.splitext(n)[1].lower() in lokal.VIDEO or not n.startswith(stem) or len(n) <= len(stem) or n[len(stem)] not in _SIDE_NEXT:
            continue
        if any(len(s) > len(stem) and n.startswith(s) and len(n) > len(s) and n[len(s)] in _SIDE_NEXT for s in stems):
            continue
        if n.endswith('.partial') or os.path.isdir(os.path.join(folder, n)):
            continue
        out.append(n)
    return sorted(out)


def _same(a, b):
    return _nfc(a) == _nfc(b)


def _exists_other(target, source):
    """Gibt es das Ziel schon als andere Datei? (Auf macOS/Windows zeigt ein nur in Groß-/Kleinschreibung anderer Name auf dieselbe.)"""
    if not os.path.lexists(target):
        return False
    try:
        return not os.path.samefile(target, source)
    except OSError:
        return True


def _proposal(root, row, report, folders, cache, others, minutes=None):
    """Vorschlag für eine Zeile: {'id', …, 'moves': [[von, nach], …]} oder {'id', 'skip': Grund}."""
    base = {'id': row['id'], 'title': row.get('title') or '', 'year': row.get('year')}
    sure = _sure(report)
    if not sure:
        return {**base, 'skip': 'keine sichere Kennung'}
    ref_title, year, ids = sure
    title = name_title(row.get('title'), ref_title)
    if not safe_name(title):
        return {**base, 'skip': 'keine sichere Kennung'}
    path = row.get('path') or ''
    p = Path(path)
    guess = lokal.parse_name(path)
    file_year = guess.get('year')
    if file_year and abs(int(file_year) - year) > 1:
        return {**base, 'skip': 'Jahr im Dateinamen passt nicht zur Kennung'}
    if row.get('nfo') and not row.get('nfo_note'):
        # 0.6.317 (BEFUND-06316 H4: „Peter Pan und Wendy“ mit NFO-Kennung von „Peter & Wendy“ 2015): stammt die Kennung aus der
        # NFO, darf der Dateiname kein Wort tragen, das weder im gezeigten noch im Titel der Kennung steht – sonst kann die NFO
        # einen anderen Film meinen; ebenso, wenn die Datei deutlich anders lang ist als der Film der Kennung
        words = set(lokal._norm_words(guess.get('title'))) - lokal._STOP
        known = [set(lokal._norm_words(t)) - lokal._STOP for t in (row.get('title'), ref_title)]
        # 0.6.319 (BEFUND-06317 H2: „Angels & Demons (2009)/Illuminati.mp4“ – ohne Jahr im Dateinamen nimmt parse_name den
        # englischen Ordnertitel): passt der Dateistamm selbst zum gezeigten oder zum Titel der Kennung, wird nicht übergangen
        stem_words = set(lokal._norm_words(lokal.strip_group_tag(p.stem))) - lokal._STOP
        stem_fits = bool(stem_words) and any(stem_words <= k for k in known if k)
        if words and not stem_fits and not any(words <= k for k in known if k):
            return {**base, 'skip': 'Dateiname passt nicht sicher zur NFO-Kennung'}
        want = minutes.get(ids.get('imdb') or '', 0) if minutes else 0
        have = (row.get('duration') or 0) / 60.0
        if want >= 20 and have >= 20 and not lokal._EDITION.search(p.stem) and abs(have - want) / want > lokal.REFERENCE_RUNTIME_SPREAD:
            return {**base, 'skip': 'Laufzeit passt nicht zur NFO-Kennung'}
    if lokal._part_key(p.stem) or lokal._PART.search(p.stem):
        return {**base, 'skip': 'Teil eines mehrteiligen Titels'}
    if lokal.parse_name(path).get('kind') == 'episode':
        return {**base, 'skip': 'Dateiname wie eine Folge'}
    if not lokal.allowed(path, folders):
        return {**base, 'skip': 'liegt nicht in einem eingetragenen Ordner'}
    names = _listing(str(p.parent), cache)
    if names is None or p.name not in names:
        return {**base, 'skip': 'Datei nicht erreichbar'}
    stem = target_stem(title, year, p.stem)
    moves, folder = [], str(p.parent)
    cosmetic = False
    if _same(p.stem, stem):
        pass
    elif _spelling_only(p.stem, stem):
        cosmetic, stem = True, p.stem
    else:
        for n in [p.name] + _sidecars(folder, names, p.stem):
            moves.append([os.path.join(folder, n), os.path.join(folder, stem + n[len(p.stem):])])
    # Filmordner: nur ein eigener Unterordner mit genau diesem einen Video, nie ein eingetragener Archivordner
    videos = [n for n in names if os.path.splitext(n)[1].lower() in lokal.VIDEO]
    new_dir = folder
    wanted = '%s (%s)' % (safe_name(title), year)
    is_root = any(_same(os.path.normpath(folder), os.path.normpath(f)) for f in folders)
    if (len(videos) == 1 and not is_root and not others(folder, row['id']) and not _spelling_only(p.parent.name, wanted)
            and lokal.allowed(str(p.parent.parent), folders)):
        new_dir = str(p.parent.parent / wanted)
    new_path = os.path.join(new_dir, (stem + p.suffix) if moves else p.name)
    nfo = _nfo_action(row, ids)
    if not moves and new_dir == folder and not nfo:
        return {**base, 'ok': True, 'cosmetic': cosmetic}
    for src, dst in moves:
        if _exists_other(dst, src):
            return {**base, 'skip': 'Zielname ist schon vergeben'}
    if new_dir != folder and _exists_other(new_dir, folder):
        return {**base, 'skip': 'Zielordner ist schon vergeben'}
    return {**base, 'new_title': title, 'ref_title': ref_title, 'new_year': year, 'ids': ids, 'file': p.name, 'new_file': os.path.basename(new_path),
            'dir': folder, 'new_dir': new_dir if new_dir != folder else '', 'sidecars': max(0, len(moves) - 1), 'nfo': nfo,
            'moves': moves, 'dir_move': [folder, new_dir] if new_dir != folder else None, 'path': path, 'new_path': new_path,
            'folder': row.get('folder') or ''}


def plan(root, ids=None):
    """Vorschau: {'items': [Vorschläge], 'skipped': {Grund: Zahl}, 'ok': n, 'checked': n}. Ändert nichts."""
    import lokal_enrichment        # legt die Abgleich-Tabelle an (SPEC)
    import portal_enrichment as engine
    folders = lokal.dirs(root)
    db = _connect(root)
    try:
        db.row_factory = sqlite3.Row
        sql = "SELECT * FROM lokal_items WHERE kind='movie' AND state='ok' AND path IS NOT NULL"
        if ids is not None:
            ids = [i for i in ids if lokal.VALID_ID.fullmatch(str(i))][:MAX_APPLY]
            rows = []
            for start in range(0, len(ids), 400):
                part = ids[start:start + 400]
                rows += db.execute(sql + ' AND id IN (%s)' % ','.join('?' * len(part)), part).fetchall()
        else:
            rows = db.execute(sql + ' ORDER BY path').fetchall()
        rows = [dict(r) for r in rows]
        paths = [r[0] for r in db.execute("SELECT path FROM lokal_items WHERE path IS NOT NULL")] if rows else []
        # nur Abgleichsberichte, die zur heutigen Zeile gehören (Titel/Jahr seit dem Abgleich unverändert)
        reports = {}
        try:
            stored = db.execute('SELECT item_id, identity, payload FROM lokal_reference_checks').fetchall() if rows else []
        except sqlite3.OperationalError:
            stored = []
        keys = {r['id']: engine._key(engine.identity(r)) for r in rows}
        for item_id, ident, payload in stored:
            if keys.get(item_id) == ident:
                try:
                    reports[item_id] = json.loads(payload)
                except ValueError:
                    pass
    finally:
        db.close()

    # 0.6.317 (BEFUND-06316: 27 s allein für diese Frage, jede Zeile gegen alle Pfade): einmal je Pfad alle Ordner darüber zählen
    under = {}
    for q in paths:
        d = os.path.dirname(q)
        while d and d != os.path.dirname(d):
            under[d] = under.get(d, 0) + 1
            d = os.path.dirname(d)

    def others(folder, item_id):
        """Liegt in der Datenbank noch etwas anderes in oder unter diesem Ordner?"""
        return under.get(str(folder).rstrip('/\\') or str(folder), 0) > 1
    tconsts = sorted({str(r.get('imdb_id')) for r in rows if str(r.get('imdb_id') or '').startswith('tt')})
    minutes = lokal._reference_minutes(tconsts) if tconsts else {}
    cache, items, skipped, ok, cosmetic = {}, [], {}, 0, 0
    for row in rows:
        try:
            p = _proposal(root, row, reports.get(row['id']), folders, cache, others, minutes)
        except (OSError, ValueError):
            p = {'id': row['id'], 'skip': 'Datei nicht erreichbar'}
        if p.get('skip'):
            skipped[p['skip']] = skipped.get(p['skip'], 0) + 1
        elif p.get('ok'):
            ok += 1
            cosmetic += 1 if p.get('cosmetic') else 0
        else:
            items.append(p)
    # zwei Dateien mit demselben Ziel (zwei Fassungen ohne unterscheidbare Angabe): keine von beiden
    seen = {}
    for p in items:
        seen.setdefault(_nfc(p['new_path']).casefold(), []).append(p)
    clash = {id(p) for group in seen.values() if len(group) > 1 for p in group}
    if clash:
        skipped['mehrere Dateien mit demselben Zielnamen'] = len(clash)
        items = [p for p in items if id(p) not in clash]
    return {'items': items, 'skipped': skipped, 'ok': ok, 'cosmetic': cosmetic, 'checked': len(rows)}


def public(p):
    """Vorschlag für die Oberfläche (keine vollständigen Bewegungslisten)."""
    out = {k: p.get(k) for k in ('id', 'title', 'year', 'new_title', 'new_year', 'file', 'new_file', 'dir', 'new_dir', 'sidecars', 'nfo')}
    out['other_title'] = p['ref_title'] if p.get('ref_title') and p['ref_title'] != p.get('new_title') else ''
    return out


# ------------------------------------------------------------------ ausführen

def _rename(src, dst):
    if _exists_other(dst, src):
        raise OSError('Ziel vorhanden')
    os.rename(src, dst)


def _back(done):
    for src, dst in reversed(done):
        try:
            if os.path.lexists(dst) and not _exists_other(src, dst):
                os.rename(dst, src)
        except OSError:
            pass


def _rekey(root, old, new, new_path, catalog_db=None):
    """Alles, was an der Kennung der Datei hängt, zieht mit (Kennung = Prüfsumme des Pfads)."""
    if old == new:
        return
    db = _connect(root)
    try:
        import lokal_details
        db.execute(lokal_details.SCHEMA)
        with db:
            db.execute('DELETE FROM lokal_items WHERE id=?', (new,))
            db.execute('UPDATE lokal_items SET id=?, path=? WHERE id=?', (new, new_path, old))
            for table, column in (('lokal_reference_checks', 'item_id'), ('lokal_media', 'id'), ('lokal_online_ok', 'id')):
                try:
                    db.execute('DELETE FROM %s WHERE %s=?' % (table, column), (new,))
                    db.execute('UPDATE %s SET %s=? WHERE %s=?' % (table, column, column), (new, old))
                except sqlite3.OperationalError:
                    pass
            try:
                db.execute('UPDATE lokal_media SET path=? WHERE id=?', (new_path, new))
            except sqlite3.OperationalError:
                pass
    finally:
        db.close()
    try:
        import watch_state
        with watch_state._db(root) as c:
            tail_old, tail_new = 'lokal:' + old, 'lokal:' + new
            for (key,) in c.execute("SELECT key FROM entries WHERE key=? OR (key LIKE 'kp%' AND substr(key,-?)=?)",
                                    (tail_old, len(':' + tail_old), ':' + tail_old)).fetchall():
                fresh = key[:-len(tail_old)] + tail_new
                c.execute('DELETE FROM entries WHERE key=?', (fresh,))
                c.execute('UPDATE entries SET key=? WHERE key=?', (fresh, key))
    except Exception:
        pass
    if catalog_db is not None:
        try:
            with catalog_db() as c:
                if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='kids_choices'").fetchone():
                    c.execute('DELETE FROM kids_choices WHERE key=?', ('tile:lokal:' + new,))
                    c.execute('UPDATE kids_choices SET key=? WHERE key=?', ('tile:lokal:' + new, 'tile:lokal:' + old))
        except Exception:
            pass


def _restore(root, path, folder):
    """Zeile aus Datei und NFO neu lesen; ein Abgleich mit unveränderter Identität bleibt gültig."""
    p = Path(path)
    single = sum(1 for q in p.parent.iterdir() if q.suffix.lower() in lokal.VIDEO and not q.name.startswith('._')) == 1
    info = lokal.describe(path, single)
    if info.get('kind') != 'movie':
        return
    info['nfo_mtime'] = lokal._nfo_stamp(path, single)
    st = os.stat(path)
    db = _connect(root)
    try:
        with db:
            lokal._store(db, folder, path, st.st_size, st.st_mtime, info, time.time())
    finally:
        db.close()


def _check_row(root, item_id):
    db = _connect(root)
    try:
        row = db.execute('SELECT checked, identity, payload FROM lokal_reference_checks WHERE item_id=?', (item_id,)).fetchone()
    except sqlite3.OperationalError:
        row = None
    finally:
        db.close()
    return list(row) if row else None


def _put_check(root, item_id, check):
    """Abgleich von vor der Anpassung wieder einsetzen – er gilt nur, wenn die Zeile wieder dieselbe Identität hat (der Abgleich
    prüft das beim Lesen selbst)."""
    if not check:
        return
    db = _connect(root)
    try:
        with db:
            db.execute('INSERT OR REPLACE INTO lokal_reference_checks(item_id,checked,identity,payload) VALUES(?,?,?,?)',
                       (item_id, check[0], check[1], check[2]))
    except sqlite3.OperationalError:
        pass
    finally:
        db.close()


def _keep_check(root, item_id, check):
    """0.6.317 (BEFUND-06316 H2: nach „NFO berichtigen“ war der Abgleich weg – die neue NFO ändert Titel/Jahr der Zeile, damit galt
    der Bericht nicht mehr, bis zum nächsten Abgleich „keine sichere Kennung“): der Bericht gehört weiter zu diesem Film (die NFO
    wurde gerade aus ihm geschrieben) und wird unter der neuen Identität der Zeile abgelegt."""
    if not check:
        return
    import portal_enrichment as engine
    db = _connect(root)
    try:
        db.row_factory = sqlite3.Row
        row = db.execute('SELECT * FROM lokal_items WHERE id=?', (item_id,)).fetchone()
        if row:
            with db:
                db.execute('INSERT OR REPLACE INTO lokal_reference_checks(item_id,checked,identity,payload) VALUES(?,?,?,?)',
                           (item_id, check[0], engine._key(engine.identity(dict(row))), check[2]))
    except sqlite3.OperationalError:
        pass
    finally:
        db.close()


def _digest(path):
    try:
        return hashlib.sha1(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ''


def apply(root, ids, now=None, catalog_db=None, runner=None):
    """Die angekreuzten Vorschläge ausführen. Gibt {'batch', 'done', 'failed': [{id, reason}], …} zurück."""
    import lokal_details
    if lokal._ACTIVE:
        raise ValueError('Das Einlesen läuft gerade – bitte danach noch einmal anpassen.')
    now = time.time() if now is None else now
    ids = [str(i) for i in ids or () if lokal.VALID_ID.fullmatch(str(i))][:MAX_APPLY]
    if not ids:
        raise ValueError('Kein Film gewählt')
    todo = plan(root, ids)['items']
    batch = time.strftime('%Y%m%d-%H%M%S', time.localtime(now))
    out = {'batch': batch, 'done': 0, 'renamed': 0, 'folders': 0, 'nfo': 0, 'failed': []}
    for p in todo:
        done, nfo_log = [], {}
        new_id = lokal._hash('f', p['new_path'])
        check = _check_row(root, p['id'])
        try:
            for src, dst in p['moves']:
                _rename(src, dst)
                done.append([src, dst])
            if p['dir_move']:
                _rename(*p['dir_move'])
                done.append(list(p['dir_move']))
        except OSError as e:
            _back(done)
            out['failed'].append({'id': p['id'], 'title': p['title'], 'reason': 'Umbenennen nicht möglich (%s)' % (e.strerror or 'Fehler')})
            continue
        try:
            _rekey(root, p['id'], new_id, p['new_path'], catalog_db)
            if p['nfo']:
                kw = {'runner': runner} if runner else {}
                result = lokal_details.write_nfo(root, new_id, now=now, title=p['new_title'], **kw)
                target = os.path.join(os.path.dirname(p['new_path']), result['nfo'])
                nfo_log = {'target': target, 'backup': result.get('backup') or '', 'sha1': _digest(target)}
                out['nfo'] += 1
            else:
                _restore(root, p['new_path'], p['folder'])
            _keep_check(root, new_id, check)
        except (ValueError, OSError, sqlite3.Error) as e:
            # die Umbenennung steht und bleibt rücknehmbar; nur die NFO kam nicht zustande
            out['failed'].append({'id': new_id, 'title': p['title'], 'reason': 'umbenannt, NFO nicht geschrieben: %s' % str(e)[:160]})
        db = _connect(root)
        try:
            with db:
                db.execute('INSERT INTO lokal_tidy_log(batch,at,old_id,new_id,moves,nfo,check_row) VALUES(?,?,?,?,?,?,?)',
                           (batch, now, p['id'], new_id, json.dumps(done, ensure_ascii=False), json.dumps(nfo_log, ensure_ascii=False),
                            json.dumps(check, ensure_ascii=False) if check else ''))
        finally:
            db.close()
        out['done'] += 1
        out['renamed'] += 1 if p['moves'] else 0
        out['folders'] += 1 if p['dir_move'] else 0
    out['skipped'] = len(ids) - len(todo)
    _invalidate()
    return out


def _invalidate():
    lokal._GROUPS.clear()
    try:
        import local_titles
        local_titles.invalidate()
    except Exception:
        pass


def last(root):
    """Die letzte noch nicht zurückgenommene Anpassung: {'batch', 'at', 'items'} oder None."""
    db = _connect(root)
    try:
        row = db.execute('SELECT batch, MAX(at), COUNT(*) FROM lokal_tidy_log WHERE undone=0 AND batch='
                         '(SELECT batch FROM lokal_tidy_log WHERE undone=0 ORDER BY n DESC LIMIT 1)').fetchone()
    finally:
        db.close()
    return {'batch': row[0], 'at': row[1], 'items': row[2]} if row and row[0] else None


def undo(root, batch=None, now=None, catalog_db=None):
    """Eine Anpassung (Vorgabe: die letzte) zurücknehmen: NFO wie vorher, Namen wie vorher. Was seither von Hand geändert wurde
    (Datei fehlt, alter Name wieder vergeben, NFO bearbeitet), bleibt stehen und wird gemeldet."""
    if lokal._ACTIVE:
        raise ValueError('Das Einlesen läuft gerade – bitte danach noch einmal versuchen.')
    now = time.time() if now is None else now
    info = last(root)
    batch = batch or (info or {}).get('batch')
    if not batch:
        raise ValueError('Es gibt keine Anpassung, die zurückgenommen werden kann.')
    db = _connect(root)
    try:
        rows = db.execute('SELECT n, old_id, new_id, moves, nfo, check_row FROM lokal_tidy_log WHERE batch=? AND undone=0 ORDER BY n DESC',
                          (batch,)).fetchall()
    finally:
        db.close()
    if not rows:
        raise ValueError('Diese Anpassung ist schon zurückgenommen.')
    out = {'batch': batch, 'undone': 0, 'failed': []}
    for n, old_id, new_id, moves, nfo, check in rows:
        moves, nfo, check = json.loads(moves), json.loads(nfo or '{}'), json.loads(check) if check else None
        problem = ''
        try:
            if nfo.get('target'):
                target = nfo['target']
                if _digest(target) != nfo.get('sha1'):
                    problem = 'NFO wurde seither geändert und bleibt'
                elif nfo.get('backup'):
                    os.replace(os.path.join(os.path.dirname(target), nfo['backup']), target)
                else:
                    os.remove(target)
            for src, dst in reversed(moves):
                if not os.path.lexists(dst):
                    raise OSError('fehlt')
                _rename(dst, src)
        except OSError:
            out['failed'].append({'id': new_id, 'reason': 'nicht mehr am erwarteten Ort oder alter Name vergeben'})
            continue
        old_path = next((src for src, dst in moves if os.path.splitext(src)[1].lower() in lokal.VIDEO), None)
        db = _connect(root)
        try:
            row = db.execute('SELECT folder, path FROM lokal_items WHERE id=?', (new_id,)).fetchone()
        finally:
            db.close()
        if old_path is None and row:          # nur der Ordner hieß anders
            folder_move = moves[-1] if moves else None
            old_path = os.path.join(folder_move[0], os.path.basename(row[1])) if folder_move else row[1]
        if row and old_path:
            try:
                _rekey(root, new_id, old_id, old_path, catalog_db)
                _restore(root, old_path, row[0])
                _put_check(root, old_id, check)
            except (OSError, sqlite3.Error, ValueError):
                pass
        db = _connect(root)
        try:
            with db:
                db.execute('UPDATE lokal_tidy_log SET undone=? WHERE n=?', (now, n))
        finally:
            db.close()
        out['undone'] += 1
        if problem:
            out['failed'].append({'id': old_id, 'reason': problem})
    _invalidate()
    return out
