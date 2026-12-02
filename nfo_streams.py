"""Fehlende Bild-/Ton-/Untertitelangaben in eine vorhandene NFO einfügen – ein Weg für Archiv (lokal_tracks) und Downloads
(download_nfo). 0.6.253 (BEFUND-06251-06252 N1/N2, Code-Review 0.6.252 F2/D4): nur der neue Block wird als Text eingefügt,
die übrige Datei bleibt bytegleich (Kodierung samt Umlauten in Latin-1-Dateien, Kopf mit standalone, Einrückung, CRLF, CDATA,
Kommentare); jeder fehlende Typ wird einzeln ergänzt, vorhandene Angaben nie überschrieben. Gelingt das nicht eindeutig oder
ändert sich dabei sonst etwas am Inhalt, bleibt die Datei unberührt (None).
"""
from __future__ import annotations

import codecs
import re
from xml.etree import ElementTree as ET

TYPES = ('video', 'audio', 'subtitle')


def parse(raw):
    """XML aus Bytes (der Parser beachtet encoding= im Kopf), mit Kommentaren und Verarbeitungsanweisungen."""
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    parser.feed(raw)
    return parser.close()


_DECL = re.compile(rb'^\s*<\?xml[^>]*?encoding\s*=\s*["\']([A-Za-z0-9._-]+)["\']')


def encoding(raw):
    """Kodierung der Datei: BOM, sonst encoding= im XML-Kopf, sonst UTF-8 (XML-Standard). None = nicht unterstützt."""
    if raw.startswith(b'\xef\xbb\xbf'):
        return 'utf-8-sig'
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return None                 # UTF-16: selten, lieber nicht anfassen
    m = _DECL.match(raw)
    name = m.group(1).decode('ascii').lower() if m else 'utf-8'
    try:
        return codecs.lookup(name).name
    except LookupError:
        return None


# 0.6.254 (Code-Review 0.6.252 S4/F3): ein sicherer Leser für alle NFO-Leser (DOCTYPE/ENTITY abgewiesen, Kodierung aus dem
# Kopf statt immer UTF-8 – Latin-1-Titel kamen sonst als „Gr��e“ an) und eine Sprachschreibweise (Kodi: ISO 639-2/B, „ger“)
# für Archiv und Downloads.
def safe_root(raw):
    """Wurzelelement einer NFO aus Bytes oder None (leer, DOCTYPE/ENTITY, unlesbar). Text vor dem ersten „<“ (z. B. eine
    IMDb-Adresse in der ersten Zeile) wird übersprungen."""
    if not raw or b'<!DOCTYPE' in raw[:4096].upper() or b'<!ENTITY' in raw.upper():
        return None
    if raw.startswith(b'\xef\xbb\xbf'):
        raw = raw[3:]
    start = raw.find(b'<')
    if start < 0:
        return None
    body = raw[start:]
    try:
        return parse(body)
    except (ET.ParseError, ValueError):
        pass
    try:                            # falsch deklarierte Kodierung: wie bisher als UTF-8 mit Ersatzzeichen lesen
        return ET.fromstring(body.decode('utf-8', 'replace').strip())
    except (ET.ParseError, ValueError):
        return None


def read_root(path, limit=None):
    """safe_root einer Datei; None bei Fehler oder über limit Bytes."""
    import os
    try:
        if limit and os.path.getsize(path) > limit:
            return None
        with open(path, 'rb') as fh:
            return safe_root(fh.read())
    except OSError:
        return None


LANG_B = {'de': 'ger', 'deu': 'ger', 'en': 'eng', 'fr': 'fre', 'fra': 'fre', 'es': 'spa', 'it': 'ita', 'pt': 'por',
          'nl': 'dut', 'nld': 'dut', 'pl': 'pol', 'cs': 'cze', 'ces': 'cze', 'da': 'dan', 'sv': 'swe', 'no': 'nor',
          'fi': 'fin', 'ru': 'rus', 'tr': 'tur', 'el': 'gre', 'ell': 'gre', 'hu': 'hun', 'ro': 'rum', 'ron': 'rum',
          'ja': 'jpn', 'ko': 'kor', 'zh': 'chi', 'zho': 'chi', 'ar': 'ara', 'he': 'heb', 'uk': 'ukr', 'hr': 'hrv',
          'sr': 'srp', 'bg': 'bul', 'sk': 'slo', 'slk': 'slo', 'sq': 'alb', 'sqi': 'alb', 'is': 'ice', 'isl': 'ice',
          'mk': 'mac', 'mkd': 'mac', 'fa': 'per', 'fas': 'per', 'cy': 'wel', 'cym': 'wel', 'ka': 'geo', 'kat': 'geo',
          'hy': 'arm', 'hye': 'arm', 'eu': 'baq', 'eus': 'baq', 'ms': 'may', 'msa': 'may'}


def kodi_lang(code):
    """Sprachangabe wie Kodi/Jellyfin sie in NFO schreiben (ISO 639-2/B): „de“/„deu“ → „ger“; Unbekanntes bleibt."""
    text = str(code or '').strip()
    return LANG_B.get(text.lower(), text)


def present(raw):
    """Vorhandene Spurtypen der NFO (set) oder None (unlesbar/fremd)."""
    try:
        root = parse(raw)
    except (ET.ParseError, ValueError):
        return None
    sd = root.find('fileinfo/streamdetails')
    return {e.tag for e in (list(sd) if sd is not None else [])}


def _canon(root):
    return ET.canonicalize(ET.tostring(root, encoding='unicode'), strip_text=True, with_comments=True)


def complete(raw, build, roots=('movie', 'episodedetails')):
    """Neue Bytes mit den fehlenden Spurangaben oder None. build(missing) → Liste neuer Elemente (<video>/<audio>/<subtitle>)
    nur der Typen in missing (Reihenfolge video, audio, subtitle). Ergänzt wird nur, wenn Ton oder Untertitel fehlen."""
    if b'<!DOCTYPE' in raw[:4096].upper() or b'<!ENTITY' in raw.upper():
        return None
    enc = encoding(raw)
    if not enc:
        return None
    try:
        text = raw.decode(enc)              # streng: eine falsch deklarierte Datei bleibt unberührt
        root = parse(raw)
    except (UnicodeDecodeError, ET.ParseError, ValueError):
        return None
    if root.tag not in roots:
        return None
    info = root.find('fileinfo')
    sd = info.find('streamdetails') if info is not None else None
    have = {e.tag for e in (list(sd) if sd is not None else [])}
    missing = tuple(t for t in TYPES if t not in have)
    if 'audio' not in missing and 'subtitle' not in missing:
        return None
    items = [e for e in (build(missing) or []) if e.tag in missing]
    if not any(e.tag in ('audio', 'subtitle') for e in items):
        return None                 # die Datei selbst hat keine der fehlenden Spuren
    out = _insert(text, root.tag, items, info is not None, sd is not None)
    if out is None:
        return None
    try:
        data = out.encode('utf-8-sig') if enc == 'utf-8-sig' else out.encode(enc, 'xmlcharrefreplace')
        check = parse(data)
    except (UnicodeError, ET.ParseError, ValueError):
        return None
    # Gegenprobe: ohne die neuen Elemente ist der Inhalt genau der alte (sonst nicht schreiben)
    cinfo = check.find('fileinfo')
    csd = cinfo.find('streamdetails') if cinfo is not None else None
    if csd is None or len(csd) < len(items):
        return None
    for e in list(csd)[len(csd) - len(items):]:
        csd.remove(e)
    if sd is None:
        cinfo.remove(csd)
    if info is None:
        check.remove(cinfo)
    if _canon(check) != _canon(root):
        return None
    return data


def _occurs(text, pattern):
    """Fundstellen außerhalb von Kommentaren und CDATA."""
    masked = re.sub(r'<!--.*?-->|<!\[CDATA\[.*?\]\]>', lambda m: ' ' * len(m.group(0)), text, flags=re.S)
    return [m for m in re.finditer(pattern, masked)]


def _insert(text, tag, items, has_info, has_sd):
    nl = '\r\n' if '\r\n' in text else '\n'
    unit = '\t' if re.search(r'\n\t+<', text) else (re.search(r'\n( +)<', text).group(1) if re.search(r'\n( +)<', text) else '  ')

    def block(elements, depth):
        parts = []
        for e in elements:
            e = _copy(e)
            ET.indent(e, space=unit, level=depth)
            parts.append(unit * depth + ET.tostring(e, encoding='unicode'))
        joined = nl.join(parts)
        return joined.replace('\r\n', '\n').replace('\n', nl)

    def line_indent(pos):
        start = text.rfind('\n', 0, pos) + 1
        lead = text[start:pos]
        return lead if lead.strip() == '' else None

    if has_sd:
        close, empty = _occurs(text, r'</streamdetails\s*>'), _occurs(text, r'<streamdetails\s*/>')
        if len(close) + len(empty) != 1:
            return None
        if close:
            pos = close[0].start()
            lead = line_indent(pos)
            if lead is None:
                return text[:pos] + ''.join(ET.tostring(_copy(e), encoding='unicode') for e in items) + text[pos:]
            depth = len(lead) // max(1, len(unit)) + 1
            return text[:pos] + block(items, depth)[len(lead):] + nl + lead + text[pos:]
        m = empty[0]
        lead = line_indent(m.start()) or ''
        depth = len(lead) // max(1, len(unit)) + 1
        return text[:m.start()] + '<streamdetails>' + nl + block(items, depth) + nl + lead + '</streamdetails>' + text[m.end():]
    wrap = ET.Element('streamdetails')
    wrap.extend(items)
    if has_info:
        close, empty = _occurs(text, r'</fileinfo\s*>'), _occurs(text, r'<fileinfo\s*/>')
        if len(close) + len(empty) != 1:
            return None
        if close:
            pos = close[0].start()
            lead = line_indent(pos)
            if lead is None:
                return text[:pos] + ET.tostring(wrap, encoding='unicode') + text[pos:]
            depth = len(lead) // max(1, len(unit)) + 1
            return text[:pos] + block([wrap], depth)[len(lead):] + nl + lead + text[pos:]
        m = empty[0]
        lead = line_indent(m.start()) or ''
        depth = len(lead) // max(1, len(unit)) + 1
        return text[:m.start()] + '<fileinfo>' + nl + block([wrap], depth) + nl + lead + '</fileinfo>' + text[m.end():]
    info = ET.Element('fileinfo')
    info.append(wrap)
    close, empty = _occurs(text, r'</%s\s*>' % tag), _occurs(text, r'<%s(\s[^<>]*)?/>' % tag)
    if len(close) + len(empty) != 1:
        return None
    if close:
        pos = close[0].start()
        lead = line_indent(pos)
        if lead is None:
            return text[:pos] + ET.tostring(info, encoding='unicode') + text[pos:]
        depth = len(lead) // max(1, len(unit)) + 1
        return text[:pos] + block([info], depth)[len(lead):] + nl + lead + text[pos:]
    m = empty[0]
    opening = m.group(0)[:-2].rstrip() + '>'
    return text[:m.start()] + opening + nl + block([info], 1) + nl + '</%s>' % tag + text[m.end():]


def _copy(e):
    c = ET.Element(e.tag, e.attrib)
    c.text, c.tail = e.text, None
    for child in e:
        c.append(_copy(child))
    return c


# ------------------------------------------------------------------ 0.6.267: gemeinsame Kennungen und Schreiben (Code-Review D4)
_TT = re.compile(r'tt\d{5,10}')


def ids(root):
    """{typ: kennung} einer NFO (alle <uniqueid>, dazu <imdbid>/<imdb_id>/<id> mit tt-Nummer und <tmdbid>) – ein Leser für
    Archiv (lokal.read_nfo) und Downloads (download_nfo.nfo_ids)."""
    out = {}
    if root is None:
        return out
    valid = lambda kind, v: bool(_TT.fullmatch(v)) if kind == 'imdb' else (v.isdigit() if kind in ('tmdb', 'themoviedb') else True)
    for u in root.iter('uniqueid'):
        value = (u.text or '').strip()
        kind = (u.get('type') or '').strip().lower() or 'unknown'
        if not value:
            continue
        # 0.6.273 (Mac-Befund 0.6.272 NFO): eine ungültige zweite Angabe verdrängt keine gültige („tt0000000x“ nach der echten)
        if kind in out and valid(kind, out[kind]) and not valid(kind, value):
            continue
        out[kind] = value
    for tag in ('imdbid', 'imdb_id', 'id'):
        value = (root.findtext(tag) or '').strip()
        if _TT.fullmatch(value) and not _TT.fullmatch(out.get('imdb', '')):
            out['imdb'] = value
    value = (root.findtext('tmdbid') or '').strip()
    if value.isdigit() and not (out.get('tmdb') or out.get('themoviedb') or '').isdigit():
        out['tmdb'] = value
    return out


def tmdb(root):
    """Maßgebliche TMDB-Nummer wie bis 0.6.266: die letzte gültige <uniqueid type="tmdb"|"themoviedb">, sonst <tmdbid>."""
    found = ''
    if root is None:
        return found
    for u in root.iter('uniqueid'):
        value = (u.text or '').strip()
        if (u.get('type') or '').strip().lower() in ('tmdb', 'themoviedb') and value.isdigit():
            found = value
    value = (root.findtext('tmdbid') or '').strip()
    return found or (value if value.isdigit() else '')


def write(path, data, backup=False):
    """Atomar schreiben (Zwischendatei + Umbenennen); mit backup einmalig die alte Fassung als „.bak“ daneben."""
    import os
    from pathlib import Path
    path = Path(path)
    if backup and path.exists():
        old = path.with_name(path.name + '.bak')
        if not old.exists():
            tmp = old.with_name(old.name + '.partial')
            tmp.write_bytes(path.read_bytes())
            os.replace(tmp, old)
    tmp = path.with_name(path.name + '.partial')
    tmp.write_bytes(data)
    os.replace(tmp, path)
