"""0.6.242: Senderbilder (ARD/ZDF) einmal lokal zwischenspeichern und über die App ausliefern.

Anlass: BEFUND-06218 Z2 – ein ZDF-Bild braucht ungecacht rund 1,3 s vom Senderserver; im Ansehen-Modus und in der Filmliste
erscheint das Cover dadurch spät. Neu gefundene Senderbilder (artwork.sender_pictures) und je Durchgang einige schon
gespeicherte werden im Hintergrund geladen; die Oberfläche fragt ``/api/sender-image?u=…`` (window.atlasArtUrl) und bekommt
die Datei vom eigenen Rechner – fehlt sie, holt der Server sie einmal (oder leitet an die Senderadresse weiter).

Sicherheit: nur feste Bild-Server der Sender (HOSTS), nur https, nur Bilddateien (JPEG/PNG/WebP, ≤ MAX_BYTES); kein
offener Weiterleiter. Platz: höchstens MAX_TOTAL, älteste Dateien gehen zuerst.
"""
import hashlib
import os
import re
import time
import urllib.parse
from pathlib import Path

HOSTS = ('img.ardmediathek.de', 'api.ardmediathek.de', 'www.zdf.de', 'epg-image.zdf.de', 'www.zdfheute.de',
         # 0.6.399: Bild-Server der Seitenbilder (site_pictures.IMAGE_HOSTS)
         'il.srgssr.ch', 'api-tvthek.orf.at', 'api-cdn.arte.tv', 'www.3sat.de', 'www.kika.de')
DIR = ('cache', 'sender_images')
MAX_BYTES = 4 * 1024 * 1024
MAX_TOTAL = 300 * 1024 * 1024
PRUNE_TO = 0.8
FETCH_TIMEOUT = 12
PREFETCH = 30


def allowed(url):
    if not isinstance(url, str) or len(url) > 2000 or re.search(r'[\s<>"\']', url):
        return False
    try:
        u = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    try:
        port = u.port
    except ValueError:
        return False
    # 0.6.243 (BEFUND-06242 S1): nur der Standardport 443 – kein „img.ardmediathek.de:8443“
    return (u.scheme == 'https' and (u.hostname or '') in HOSTS and not u.username and not u.password and port in (None, 443)
            and (u.netloc.rsplit('@', 1)[-1].lower() in (u.hostname, u.hostname + ':443')))


class _Redirect(__import__('urllib.request').request.HTTPRedirectHandler):
    """0.6.243 (BEFUND-06242 S2): Umleitungen nur zu erlaubten Sender-Bildservern (allowed), sonst Abbruch."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise ValueError('Umleitung zu fremder Adresse')
        import core
        core.public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url):
    import urllib.request
    import core
    core.public_url(url)
    req = urllib.request.Request(url, headers={'User-Agent': core.UA})
    return urllib.request.build_opener(_Redirect()).open(req, timeout=FETCH_TIMEOUT)


def folder(root):
    return Path(root).joinpath(*DIR)


def path_for(root, url):
    return folder(root) / (hashlib.sha256(url.encode('utf-8')).hexdigest()[:32] + '.img')


def kind(data):
    if data[:3] == b'\xff\xd8\xff':
        return 'image/jpeg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'
    return None


def cached(root, url):
    """(Bytes, Inhaltstyp) aus dem Zwischenspeicher oder None."""
    if not allowed(url):
        return None
    p = path_for(root, url)
    try:
        data = p.read_bytes()
    except OSError:
        return None
    t = kind(data)
    return (data, t) if t else None


def fetch(root, url, opener=None):
    """Einmal laden und ablegen; (Bytes, Typ) oder None. Wirft nie."""
    if not allowed(url):
        return None
    hit = cached(root, url)
    if hit:
        return hit
    try:
        if opener is None:
            opener = _open
        with opener(url) as r:
            data = r.read(MAX_BYTES + 1)
    except Exception:
        return None
    t = kind(data) if len(data) <= MAX_BYTES else None
    if not t:
        return None
    target = path_for(root, url)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix('.part%d' % os.getpid())
        tmp.write_bytes(data)
        os.replace(tmp, target)
    except OSError:
        return (data, t)
    prune(root)
    return (data, t)


def prune(root, limit=None):
    """Ältere Dateien löschen, wenn der Ordner größer als MAX_TOTAL ist (nur eigene *.img). Gibt die Zahl gelöschter zurück."""
    limit = MAX_TOTAL if limit is None else limit
    try:
        files = [(p.stat().st_mtime, p.stat().st_size, p) for p in folder(root).glob('*.img')]
    except OSError:
        return 0
    total = sum(s for _, s, _ in files)
    if total <= limit:
        return 0
    gone = 0
    for _, size, p in sorted(files):
        if total <= limit * PRUNE_TO:
            break
        try:
            p.unlink();total -= size;gone += 1
        except OSError:
            pass
    return gone


def prefetch(root, urls, limit=PREFETCH, opener=None):
    """Fehlende Bilder laden (höchstens ``limit``); gibt (geladen, schon da) zurück."""
    got = have = 0
    for url in urls:
        if got >= limit:
            break
        if not allowed(url):
            continue
        if path_for(root, url).exists():
            have += 1;continue
        if fetch(root, url, opener):
            got += 1
        time.sleep(0.05)
    return got, have


def missing_posters(c, root, limit=PREFETCH):
    """Senderbilder von Filmen, die noch nicht im Zwischenspeicher liegen (neueste zuerst)."""
    out = []
    for (url,) in c.execute("""SELECT json_extract(meta,'$.poster') FROM works WHERE kind='movie' AND json_valid(meta)
            AND json_extract(meta,'$.poster_source')='Sender' ORDER BY updated DESC LIMIT 5000"""):
        if allowed(url) and not path_for(root, url).exists():
            out.append(url)
            if len(out) >= limit:
                break
    return out
