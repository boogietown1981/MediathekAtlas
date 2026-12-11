"""0.6.399 (Björn 11.12.2026 19:38, Entscheidungskarte „Ja, Vorschaubild der Sendungsseite“): Bild für Serienkacheln ohne Bild
von der öffentlichen Seite des Angebots bei SRF, ORF, ARTE, 3sat und KiKA.

PROBE-06398-SEITENBILDER (41 Abrufe am Mac, nur HTML ohne JavaScript): diese fünf liefern ein Vorschaubild (og:image) –
fast immer das Bild der Folge; KiKA zusätzlich ein Sendungsbild auf der Sendungsseite /<sendung>. 2.203 der 2.471 Kacheln
ohne Bild und ohne ARD-/ZDF-Angebot liegen bei diesen fünf. Nicht dabei: phoenix (Bild erst per JavaScript), SR (alte
Adressen 404), SRF-Sendungsseite (braucht eine Sendungs-ID), 3sat-Sendungsseite (nur nach Weiterleitung verlässlich).

Sicherheit: nur feste Seiten-Hosts (SITES), nur https; das Bild muss auf dem festen Bild-Server des Senders liegen
(IMAGE_HOSTS je Sender) und dessen Pfadform haben – sonst kein Bild. Gedrosselt über broadcaster (Stundenlimit je Sender,
Pause nach Fehlern, höchstens zwei Abrufe je Sekunde insgesamt)."""
import html
import re
import time
import urllib.parse

import broadcaster

SITES = {
    'www.srf.ch': ('SRF Seite', ('il.srgssr.ch',)),
    'on.orf.at': ('ORF Seite', ('api-tvthek.orf.at',)),
    'www.arte.tv': ('ARTE Seite', ('api-cdn.arte.tv',)),
    'www.3sat.de': ('3sat Seite', ('www.3sat.de',)),
    'www.kika.de': ('KiKA Seite', ('www.kika.de',)),
}
IMAGE_HOSTS = tuple(sorted({h for _, hosts in SITES.values() for h in hosts}))
# SQL-Teil für aktive Angebote dieser Seiten (Tabelle offers o)
OFFER_SQL = '(' + ' OR '.join("o.payload LIKE '%%://%s/%%'" % h for h in sorted(SITES)) + ')'
GENERIC = re.compile(r'(?i)fallback|placeholder|platzhalter|logo|default')
_ARTE = re.compile(r'^/img/v2/image/([A-Za-z0-9]{6,40})/\d{2,4}x\d{2,4}$')
ARTE_SIZE = '940x530'
_PICTURE_FILE = re.compile(r'(?i)\.(?:jpe?g|png|webp)$')


_SAFE = "/%:@!$&()*+,;=~-._"


def site(row):
    """(Seiten-Host, Anbietername, Adresse) für ein Angebot einer der festen Seiten, sonst None. Die Adresse ist immer
    https und ASCII: 0.6.401 (BEFUND-06399) – Umlaute im Pfad (258 SRF-Adressen brachen vor dem Senden mit
    UnicodeEncodeError ab und galten als gefragt) und Apostrophe (883 SRF-Adressen) werden kodiert, http-Adressen dieser
    festen Hosts (3sat 811, ARTE 665 Angebote) als https gefragt."""
    url = str((row or {}).get('url_website') or '').strip()
    if len(url) > 1000 or re.search(r'[\s<>"\\]', url):
        return None
    try:
        p = urllib.parse.urlsplit(url)
        host, port = (p.hostname or '').lower(), p.port
    except ValueError:
        return None
    if p.scheme not in ('https', 'http') or host not in SITES or p.username or p.password:
        return None
    if port not in (None, 443 if p.scheme == 'https' else 80):
        return None
    if len([x for x in p.path.split('/') if x]) < 2:
        return None
    path = urllib.parse.quote(p.path, safe=_SAFE)
    query = urllib.parse.quote(p.query, safe=_SAFE + '?')
    return host, SITES[host][0], 'https://' + host + path + ('?' + query if query else '')


def pages(host, url):
    """Seiten, die nacheinander gefragt werden: die Seite der Folge; bei KiKA danach die Staffelseite
    /<sendung>/<staffel>, falls die Folge nicht mehr da ist. 0.6.401 (BEFUND-06399 H1): nicht mehr die Sendungsseite
    /<sendung> zuerst – 180 Kacheln teilten sich 90 Seiten (team-timster 46, die-wg 22), /filme, /videos, /erwachsene,
    /kika-live sind Sammelseiten, und „Abenteuer Griechenland“ bekam das Bild einer anderen Staffel."""
    if host == 'www.kika.de':
        parts = [x for x in urllib.parse.urlsplit(url).path.split('/') if x]
        if len(parts) >= 4 and parts[2] == 'videos' and all(re.fullmatch(r'[a-z0-9][a-z0-9-]{1,80}', x) for x in parts[:2]):
            return [url, 'https://www.kika.de/%s/%s' % (parts[0], parts[1])]
    return [url]


def image(host, url):
    """Bildadresse der Seite prüfen und in die feste Form bringen; '' wenn sie nicht vom Bild-Server des Senders kommt."""
    url = str(url or '').strip()
    if not url or len(url) > 1500 or re.search(r'[\s<>"\']', url):
        return ''
    try:
        p = urllib.parse.urlsplit(url)
        ihost, port = (p.hostname or '').lower(), p.port
    except ValueError:
        return ''
    if p.scheme != 'https' or ihost not in SITES[host][1] or p.username or p.password or port not in (None, 443):
        return ''
    if GENERIC.search(p.path):
        return ''
    if ihost == 'api-cdn.arte.tv':
        # ARTE liefert das Vorschaubild mit eingebranntem Titel (?type=TEXT&watermark=true) – ohne Zusatz und kleiner
        m = _ARTE.match(p.path)
        return 'https://api-cdn.arte.tv/img/v2/image/%s/%s' % (m[1], ARTE_SIZE) if m else ''
    if ihost == 'il.srgssr.ch':
        return url if p.path.rstrip('/') == '/images' and 'imageUrl=' in p.query else ''
    if ihost == 'api-tvthek.orf.at':
        return url.split('?')[0] if p.path.startswith('/assets/') and _PICTURE_FILE.search(p.path) else ''
    if ihost == 'www.3sat.de':
        return url.split('?')[0] if p.path.startswith('/assets/') else ''
    if ihost == 'www.kika.de':
        return url.split('?')[0] if _PICTURE_FILE.search(p.path) else ''
    return ''


def image_from_html(host, text):
    for tag in broadcaster._META_IMAGE.findall(text or ''):
        m = broadcaster._CONTENT.search(tag)
        found = image(host, html.unescape(m[1])) if m else ''
        if found:
            return found
    return ''


def picture_limited(row):
    """(Bildadresse oder '', gefragt). Wirft broadcaster.Unavailable, wenn der Sender pausiert oder das Stundenlimit
    erreicht ist (dann später erneut)."""
    hit = site(row)
    if not hit:
        return '', False
    host, provider, url = hit
    for page in pages(host, url):
        key = (provider, page)
        with broadcaster._LOCK:
            cached = broadcaster._CACHE.get(key)
        if cached and time.time() - cached[0] < broadcaster.CACHE_SECONDS:
            found = cached[1] or ''
        else:
            broadcaster._charge(provider, 'pictures')
            raw = broadcaster._fetch(provider, page, headers={'Accept': 'text/html'}, limit=broadcaster.PAGE_LIMIT, truncate=True)
            found = image_from_html(host, raw.decode('utf-8', 'replace')) if raw else ''
            with broadcaster._LOCK:
                if len(broadcaster._CACHE) >= 4096:
                    broadcaster._CACHE.pop(next(iter(broadcaster._CACHE)))
                broadcaster._CACHE[key] = (time.time(), found)
        if found:
            return found, True
    return '', True
