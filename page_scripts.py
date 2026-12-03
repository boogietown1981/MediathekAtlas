"""Puts the page's own scripts into the page (0.5.74); the list of scripts is server.SCRIPTS."""
import re

def inline_scripts(html,folder,scripts):
    """0.5.74: the page carries its own scripts instead of fetching some twenty files.

    Björn (12.11.2026, Chrome): single scripts did not arrive (first player.js, then netzkino_detail.js), so
    buttons failed. With the scripts inside the page nothing can go missing: either the page arrives or not.
    Each file stays its own <script> (same order, an error in one does not stop the others) and keeps its
    name in error messages through sourceURL. A file that cannot be read keeps its ordinary tag.
    """
    def one(match):
        name=match.group(1)
        if '/'+name not in scripts:return match.group(0)
        try:code=(folder/name).read_text(encoding='utf-8')
        except (OSError,UnicodeDecodeError):return match.group(0)
        return '<script data-file="%s">%s\n//# sourceURL=/%s\n</script>'%(name,code.replace('</script','<\\/script'),name)
    return re.sub(r'<script src="/([a-z_]+\.js)"></script>',one,html)


# ------------------------------------------------------------------ 0.6.266: Startseite zwischenspeicherbar (Code-Review L1)
# Die Seite (799 KB, 43 Skripte) wurde bei jedem Aufruf neu zusammengesetzt und unkomprimiert geschickt. Jetzt: einmal je
# Dateistand zusammensetzen, gzip einmal je Inhalt, Dateien (Stil, Skripte) mit ETag → 304 ohne erneute Übertragung.
# Die Skripte bleiben in der Seite (0.5.74: einzelne Dateien kamen bei Björn nicht an).
import gzip as _gzip
import hashlib as _hashlib
import threading as _threading

_LOCK = _threading.Lock()
_PAGES = {}
_PACKED = {}
COMPRESS_MIN = 1400
COMPRESSIBLE = ('text/', 'application/javascript', 'application/json', 'image/svg+xml')


def _stamp(paths):
    out = []
    for p in paths:
        try:
            st = p.stat()
            out.append((str(p), st.st_mtime_ns, st.st_size))
        except OSError:
            out.append((str(p), 0, 0))
    return tuple(out)


def page(html_path, folder, scripts):
    """Seite mit eingebetteten Skripten – nur neu zusammengesetzt, wenn sich eine der Dateien geändert hat."""
    paths = [html_path] + [folder / s[1:] for s in scripts]
    stamp = _stamp(paths)
    with _LOCK:
        hit = _PAGES.get(str(html_path))
        if hit and hit[0] == stamp:
            return hit[1]
    body = inline_scripts(html_path.read_text(encoding='utf-8'), folder, scripts)
    with _LOCK:
        _PAGES[str(html_path)] = (stamp, body)
    return body


def packed(body, ctype, accept_encoding):
    """(Inhalt, ETag, Kodierung): gzip, wenn der Browser es kann und es sich lohnt; Ergebnis je Inhalt zwischengespeichert."""
    tag = '"%s"' % _hashlib.sha1(body).hexdigest()[:20]
    wants = 'gzip' in str(accept_encoding or '').lower()
    if not wants or len(body) < COMPRESS_MIN or not str(ctype).startswith(COMPRESSIBLE):
        return body, tag, ''
    with _LOCK:
        hit = _PACKED.get(tag)
    if hit is None:
        hit = _gzip.compress(body, compresslevel=6, mtime=0)
        with _LOCK:
            if len(_PACKED) > 64:
                _PACKED.clear()
            _PACKED[tag] = hit
    return hit, tag, 'gzip'
