"""Filmseite lokaler Dateien (0.6.212, Björn 1.12.2026).

* Dateiangaben für die Kopfdaten: Dateiname, Ort, Format, Größe, Merkmale aus dem Namen; erreichbar ja/nein (live geprüft).
* Ton- und Untertitelspuren per ffprobe („in der Gesamtansicht alle verfügbaren Tonspuren und Untertitel … dafür haben wir ja
  ffmpeg“): Sprache, Codec, Kanäle, Standard/erzwungen/Hörgeschädigte; je Datei zwischengespeichert (Größe + Änderungszeit).
* NFO berichtigen bzw. anlegen („die falschen NFO korrigieren und in Zukunft eine Möglichkeit, diese zu erkennen und zu
  korrigieren“): nur auf Klick, nur in eingetragenen Archivordnern, alte NFO vorher als Sicherung daneben. Inhalt aus dem
  Abgleich mit eindeutiger Referenz (IMDb/TMDB/TVDB), Kodi-/Jellyfin-Format.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import lokal

PROBE_TIMEOUT = 25           # Sekunden; Freigaben im Netz lesen den Kopf der Datei
SCHEMA = '''CREATE TABLE IF NOT EXISTS lokal_media(id TEXT PRIMARY KEY, path TEXT NOT NULL, size INTEGER, mtime REAL,
  probed REAL NOT NULL, payload TEXT NOT NULL)'''
CHANNELS = {1: 'Mono', 2: 'Stereo', 3: '2.1', 6: '5.1', 7: '6.1', 8: '7.1'}
CODECS = {'h264': 'H.264', 'hevc': 'H.265', 'av1': 'AV1', 'mpeg2video': 'MPEG-2', 'mpeg4': 'MPEG-4', 'vc1': 'VC-1', 'vp9': 'VP9',
          'aac': 'AAC', 'ac3': 'AC-3', 'eac3': 'E-AC-3', 'dts': 'DTS', 'truehd': 'TrueHD', 'flac': 'FLAC', 'mp3': 'MP3',
          'opus': 'Opus', 'vorbis': 'Vorbis', 'pcm_s16le': 'PCM', 'pcm_s24le': 'PCM',
          'subrip': 'SRT', 'ass': 'ASS', 'ssa': 'SSA', 'mov_text': 'Text (MP4)', 'hdmv_pgs_subtitle': 'PGS (Bild)',
          'dvd_subtitle': 'VobSub (Bild)', 'webvtt': 'WebVTT', 'dvb_subtitle': 'DVB (Bild)'}


def _connect(root):
    db = lokal._connect(root)
    db.execute(SCHEMA)
    return db


def _row(root, item_id):
    if not lokal.VALID_ID.fullmatch(str(item_id or '')):
        raise ValueError('Ungültiger Titel im lokalen Archiv')
    db = lokal._connect(root)
    try:
        row = lokal._row(db, item_id)
    finally:
        db.close()
    if not row or row['kind'] not in ('movie', 'episode') or row['state'] == 'gone':
        raise ValueError('Titel nicht im lokalen Archiv')
    return row


def size_label(size):
    size = int(size or 0)
    return ('%.1f GB' % (size / 1e9)).replace('.', ',') if size >= 1e9 else ('%d MB' % round(size / 1e6) if size else '')


def file_facts(row, folders=None):
    """Dateiangaben einer Zeile aus lokal_items (Film oder Folge) – ohne die Datei zu öffnen; „reachable“ prüft nur, ob sie da ist."""
    path = str(row.get('path') or '')
    folder = str(row.get('folder') or '')
    try:
        here = bool(path) and os.path.isfile(path)
    except OSError:
        here = False
    mounted = True
    if not here and folder:
        try:
            mounted = os.path.isdir(folder) and any(True for _ in os.scandir(folder))
        except OSError:
            mounted = False
    facts = lokal._file_facts(path)
    out = {'name': os.path.basename(path), 'folder': folder, 'path': path,
           'relative': os.path.relpath(os.path.dirname(path), folder) if path and folder and path.startswith(folder) else '',
           'ext': (facts.get('ext') or '').upper(), 'size': int(row.get('size') or 0), 'size_label': size_label(row.get('size')),
           'label': lokal.version_label({**row, '_facts': facts}), 'reachable': here}
    if out['relative'] in ('.', ''):
        out['relative'] = ''
    if not here:
        out['problem'] = ('Freigabe nicht eingehängt: %s' % folder) if not mounted else 'Datei nicht gefunden (verschoben oder gelöscht)'
    if folders is not None and path and not lokal.allowed(path, folders):
        out['problem'] = 'Datei liegt nicht mehr in einem eingetragenen Archivordner'
        out['reachable'] = False
    return out


# ------------------------------------------------------------------ Spuren (ffprobe)

def _ffprobe():
    try:
        import runtime_tools
        return runtime_tools.resolve('ffprobe')
    except Exception:
        return None


def _label_language(code):
    import languages
    c = languages.code(code) if code else ''
    return (c, languages.label(c)) if c else ('', 'Sprache unbekannt')


def summarize(document):
    """Spuren aus einer ffprobe-Antwort (JSON) für die Filmseite."""
    streams = document.get('streams') if isinstance(document, dict) else None
    if not isinstance(streams, list):
        raise ValueError('Die Datei ließ sich nicht lesen')
    fmt = document.get('format') or {}
    out = {'video': None, 'audio': [], 'subtitles': [], 'container': str(fmt.get('format_long_name') or fmt.get('format_name') or '')[:80]}
    try:
        out['duration'] = round(float(fmt.get('duration') or 0))
    except (TypeError, ValueError):
        out['duration'] = 0
    try:
        out['bitrate'] = int(fmt.get('bit_rate') or 0)
    except (TypeError, ValueError):
        out['bitrate'] = 0
    for s in streams:
        if not isinstance(s, dict):
            continue
        typ = s.get('codec_type')
        flags = s.get('disposition') or {}
        tags = {str(k).lower(): str(v) for k, v in (s.get('tags') or {}).items()}
        codec = str(s.get('codec_name') or '')
        if typ == 'video' and not flags.get('attached_pic') and out['video'] is None:
            try:
                num, den = str(s.get('avg_frame_rate') or '0/1').split('/')
                fps = round(float(num) / float(den), 3) if float(den) else 0
            except (ValueError, ZeroDivisionError):
                fps = 0
            hdr = str(s.get('color_transfer') or '') in ('smpte2084', 'arib-std-b67')
            out['video'] = {'codec': CODECS.get(codec, codec.upper()), 'width': int(s.get('width') or 0), 'height': int(s.get('height') or 0),
                            'fps': fps, 'hdr': hdr, 'bit_depth': int(s.get('bits_per_raw_sample') or 0) if str(s.get('bits_per_raw_sample') or '').isdigit() else 0}
        elif typ in ('audio', 'subtitle'):
            code, name = _label_language(tags.get('language') if tags.get('language') not in ('und', 'unk', 'mul', 'zxx') else '')
            entry = {'language': code, 'label': name, 'codec': CODECS.get(codec, codec.upper()), 'title': tags.get('title', '')[:120],
                     'default': bool(flags.get('default')), 'forced': bool(flags.get('forced')),
                     'hearing_impaired': bool(flags.get('hearing_impaired')), 'commentary': bool(flags.get('comment')),
                     'visual_impaired': bool(flags.get('visual_impaired'))}
            if typ == 'audio':
                ch = int(s.get('channels') or 0)
                entry['channels'] = CHANNELS.get(ch, '%d Kanäle' % ch if ch else '')
                out['audio'].append(entry)
            else:
                out['subtitles'].append(entry)
    return out


def track_text(t, audio=True):
    """„Deutsch · E-AC-3 5.1 · Standard“"""
    extra = [t['codec'] + ((' ' + t['channels']) if audio and t.get('channels') else '')]
    if t.get('title') and t['title'].casefold() not in t['label'].casefold():
        extra.append(t['title'])
    for key, text in (('default', 'Standard'), ('forced', 'erzwungen'), ('hearing_impaired', 'für Hörgeschädigte'),
                      ('visual_impaired', 'Audiodeskription'), ('commentary', 'Kommentar')):
        if t.get(key):
            extra.append(text)
    return ' · '.join([t['label']] + [e for e in extra if e])


def rows(media):
    """Zeilen für die Kopfdaten: Bild, Tonspuren, Untertitel."""
    if not media:
        return []
    out = []
    v = media.get('video')
    if v:
        res = '%d×%d' % (v['width'], v['height']) if v.get('width') else ''
        fps = ('%s fps' % ('%g' % v['fps']).replace('.', ',')) if v.get('fps') else ''
        out.append(['Bild', ' · '.join(x for x in (res, v.get('codec'), 'HDR' if v.get('hdr') else '', fps) if x)])
    out.append(['Tonspuren', '; '.join(track_text(t) for t in media.get('audio') or []) or 'keine'])
    out.append(['Untertitel', '; '.join(track_text(t, False) for t in media.get('subtitles') or []) or 'keine in der Datei'])
    return out


def cached_media(root, item_id, row=None):
    row = row or _row(root, item_id)
    db = _connect(root)
    try:
        hit = db.execute('SELECT size, mtime, payload FROM lokal_media WHERE id=?', (item_id,)).fetchone()
    finally:
        db.close()
    if not hit or hit[0] != row.get('size') or abs((hit[1] or 0) - (row.get('mtime') or 0)) >= 1:
        return None
    try:
        return json.loads(hit[2])
    except ValueError:
        return None


def media(root, item_id, ffprobe=None, runner=subprocess.run, now=None):
    """Spuren der Datei (zwischengespeichert); liest sie bei Bedarf mit ffprobe."""
    row = _row(root, item_id)
    known = cached_media(root, item_id, row)
    if known is not None:
        return {**known, 'cached': True}
    path = row.get('path') or ''
    if not lokal.allowed(path, lokal.dirs(root)):
        raise ValueError('Datei liegt nicht in einem eingetragenen Archivordner')
    if not os.path.isfile(path):
        raise ValueError(file_facts(row).get('problem') or 'Datei nicht erreichbar')
    ffprobe = ffprobe or _ffprobe()
    if not ffprobe:
        raise ValueError('ffprobe fehlt – Tonspuren lassen sich nicht lesen (Einstellungen → Werkzeuge)')
    try:
        done = runner([str(ffprobe), '-v', 'error', '-print_format', 'json', '-show_format', '-show_streams', str(path)],
                      capture_output=True, timeout=PROBE_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise ValueError('Die Datei antwortete nicht rechtzeitig (Freigabe langsam?) – später erneut versuchen') from None
    if done.returncode:
        raise ValueError('Die Datei ließ sich nicht lesen')
    try:
        result = summarize(json.loads(done.stdout))
    except ValueError:
        raise ValueError('Die Datei ließ sich nicht lesen') from None
    db = _connect(root)
    try:
        with db:
            db.execute('INSERT OR REPLACE INTO lokal_media VALUES(?,?,?,?,?,?)',
                       (item_id, path, row.get('size'), row.get('mtime'), time.time() if now is None else now,
                        json.dumps(result, ensure_ascii=False)))
    finally:
        db.close()
    return {**result, 'cached': False}


# ------------------------------------------------------------------ NFO berichtigen / anlegen

PROVIDER_TAG = {'IMDb Offline': 'imdb', 'OMDb': 'imdb', 'IMDb': 'imdb', 'TMDB': 'tmdb', 'TVDB': 'tvdb'}


def nfo_document(row, report):
    """Kodi-/Jellyfin-NFO (<movie>) aus dem Abgleich; die gemessene Laufzeit der Datei bleibt."""
    import portal_reference
    sel = portal_reference.selected(report)
    if not sel:
        raise ValueError('Für diesen Film gibt es noch keine eindeutige Zuordnung. Erst „Erneut abgleichen“, dann berichtigen.')
    meta = (report or {}).get('metadata') or {}
    root = ET.Element('movie')

    def add(tag, value, parent=root, **attrs):
        if value not in (None, '', []):
            ET.SubElement(parent, tag, attrs).text = str(value)
    add('title', sel.get('title') or meta.get('title') or row.get('title'))
    add('originaltitle', meta.get('original_title'))
    add('year', sel.get('year') or meta.get('year'))
    add('plot', meta.get('description'))
    if isinstance(meta.get('duration_seconds'), (int, float)) and meta['duration_seconds']:
        add('runtime', round(meta['duration_seconds'] / 60))
    ids = {}
    tag = PROVIDER_TAG.get(sel.get('provider'))
    if tag and sel.get('reference_id'):
        ids[tag] = str(sel['reference_id']).split('/')[-1]
    if meta.get('imdb_id') and str(meta['imdb_id']).startswith('tt'):
        ids.setdefault('imdb', str(meta['imdb_id']))
    for other in report.get('references') or []:
        t = PROVIDER_TAG.get(other.get('provider'))
        if t and other.get('eligible') and other.get('reference_id') and t not in ids:
            ids[t] = str(other['reference_id']).split('/')[-1]
    for i, (t, value) in enumerate(ids.items()):
        add('uniqueid', value, type=t, **({'default': 'true'} if i == 0 else {}))
    for g in meta.get('genres') or []:
        add('genre', g.get('name') if isinstance(g, dict) else g)
    if isinstance(meta.get('rating'), (int, float)):
        rating = ET.SubElement(ET.SubElement(root, 'ratings'), 'rating', {'name': 'imdb' if 'imdb' in ids else 'default', 'max': '10', 'default': 'true'})
        add('value', meta['rating'], rating)
    for key, tag_name in (('directors', 'director'), ('writers', 'credits')):
        for p in meta.get(key) or []:
            add(tag_name, p.get('name') if isinstance(p, dict) else p)
    for p in (meta.get('cast') or [])[:40]:
        actor = ET.SubElement(root, 'actor')
        add('name', p.get('name') if isinstance(p, dict) else p, actor)
        if isinstance(p, dict) and p.get('role'):
            add('role', p['role'], actor)
    add('country', meta.get('country'))
    if meta.get('poster'):
        add('thumb', meta['poster'], aspect='poster')
    if row.get('duration'):
        sd = ET.SubElement(ET.SubElement(ET.SubElement(root, 'fileinfo'), 'streamdetails'), 'video')
        add('durationinseconds', int(row['duration']), sd)
    ET.SubElement(root, 'generator').text = 'MediathekAtlas'
    ET.indent(root)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def _nfo_target(path, single):
    existing = lokal._nfo_for(path, ('movie.nfo',) if single else ())
    return Path(existing) if existing else Path(path).with_suffix('.nfo')


def write_nfo(root, item_id, now=None):
    """NFO der Datei schreiben (berichtigen oder anlegen). Alte NFO bleibt als „….nfo.bak-JJJJMMTT-hhmmss“ daneben."""
    import lokal_enrichment
    row = _row(root, item_id)
    if row['kind'] != 'movie':
        raise ValueError('NFO berichtigen gibt es bisher nur für Filme')
    path = row.get('path') or ''
    if not lokal.allowed(path, lokal.dirs(root)):
        raise ValueError('Datei liegt nicht in einem eingetragenen Archivordner')
    if not os.path.isfile(path):
        raise ValueError(file_facts(row).get('problem') or 'Datei nicht erreichbar')
    report = lokal_enrichment.cached(root, item_id)
    data = nfo_document(row, report)
    siblings = sum(1 for p in Path(path).parent.iterdir() if p.suffix.lower() in lokal.VIDEO) if Path(path).parent.is_dir() else 1
    target = _nfo_target(path, siblings == 1)
    stamp = time.strftime('%Y%m%d-%H%M%S', time.localtime(time.time() if now is None else now))
    backup = None
    if target.exists():
        backup = target.with_name(target.name + '.bak-' + stamp)
        shutil.copy2(target, backup)
    tmp = target.with_name(target.name + '.partial')
    tmp.write_bytes(data)
    os.replace(tmp, target)
    # sofort neu einlesen: Titel, Jahr, Kennungen der Zeile kommen aus der neuen NFO
    info = lokal.describe(path, siblings == 1)
    info['nfo_mtime'] = lokal._nfo_stamp(path, siblings == 1)
    st = os.stat(path)
    db = lokal._connect(root)
    try:
        with db:
            lokal._store(db, row['folder'], path, st.st_size, st.st_mtime, info, time.time())
    finally:
        db.close()
    try:
        import diagnostics
        diagnostics.event('lokal_nfo_written', replaced=bool(backup))
    except Exception:
        pass
    try:
        import local_titles
        local_titles.invalidate()
    except Exception:
        pass
    return {'nfo': target.name, 'backup': backup.name if backup else '', 'title': info.get('title'), 'year': info.get('year')}
