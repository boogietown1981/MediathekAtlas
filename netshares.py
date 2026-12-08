"""0.6.214: Netzfreigaben direkt in MediathekAtlas einbinden – Schritt 1: macOS, SMB (Björn 1.12.2026).

Wunsch: „Ordner hinzufügen“ soll Server und Freigaben im Netz durchsuchen und die gewählte Freigabe als echtes
Netzlaufwerk einbinden, das verfügbar bleibt – statt sie vorher im Finder einzuhängen. Vorschlag (Variante C,
berichte/vorschlag-netzfreigaben-2026-12-01.md), Björns Entscheidung 1.12. 8:13 Uhr: Zugangsdaten im Schlüsselbund
speichern; AFP nicht mehr anbieten.

Ablauf (macOS):

* ``discover()``: Server per Bonjour (``dns-sd -B _smb._tcp``, ein paar Sekunden), jeweils aufgelöst
  (``dns-sd -L``) zu Rechnername und Port. Ein getippter Servername bleibt der Rückfall.
* ``save_login()``: Benutzer und Passwort gehen einmal an den Server und von dort über die Standardeingabe von
  ``security -i`` in den Schlüsselbund (Internet-Passwort, Protokoll „smb “) – nie in die Befehlszeile, nie in eine
  Datei, nie ins Protokoll. Gast-Zugang ohne Passwort.
* ``shares()``: Freigabeliste des Servers (``smbutil view -N``, Anmeldung aus dem Schlüsselbund), nur Laufwerke,
  keine versteckten ($) Freigaben.
* ``mount()``: ``mount_smbfs -N`` in einen eigenen Ordner der App (``<Datenordner>/mounts/<server>-<freigabe>``),
  ohne Administratorrechte, sichtbar nur für MediathekAtlas (``nobrowse``). Der Ordner wird dann wie jeder andere als
  Archivordner eingetragen (lokal.set_dirs); der Rest der App bleibt unverändert (ffprobe, Abspielen, NFO).
* ``ensure()``: beim Start, alle 10 min (server.netshares_keepalive) und vor jedem Einlesen wieder einbinden, wenn eine Freigabe nach Ruhezustand/Netzwechsel
  fehlt. Ist der Server nicht erreichbar, bleibt alles wie bei einem ausgehängten Laufwerk („nicht erreichbar“, Titel
  bleiben); es wird nie etwas gelöscht.
* ``unmount()``/``remove()``: trennen und aus der Liste nehmen (Schlüsselbund-Eintrag bleibt, wie im Finder).

Gespeichert wird in ``<Datenordner>/netshares.json`` nur Server, Freigabe, Benutzername, Gast ja/nein und der
Einhängeordner. Nur SMB 2/3 (macOS spricht SMB1 nicht mehr an); NFS folgt in Schritt 3.

0.6.239 – Schritt 2: Windows und Linux (Vorschlag Variante C).

* Durchsuchen: eigene mDNS-Abfrage (``mdns_browse``, reines Python, Multicast 224.0.0.251:5353) nach ``_smb._tcp`` – ohne
  ``dns-sd``; NAS und Samba-Server melden sich dort meist. Getippter Name bleibt der Rückfall.
* Windows: Zugangsdaten in die Windows-Anmeldeinformationsverwaltung (``CredWriteW``, Typ „Domänenkennwort“ je Server –
  derselbe Speicher wie „net use … /savecred“), nie in eine Befehlszeile. Freigabeliste über ``NetShareEnum`` (Rückfall
  ``net view``); Verbinden mit ``net use \\server\freigabe /persistent:no`` ohne Passwort (Windows nimmt den gespeicherten
  Eintrag); Archivordner ist der UNC-Pfad ``\\server\freigabe`` – kein Laufwerksbuchstabe, keine Administratorrechte.
* Linux (Desktop mit GVfs): Passwort in den Schlüsselbund des Desktops (``secret-tool``, Secret Service; über die
  Standardeingabe), Einbinden mit ``gio mount smb://server/freigabe`` (Anmeldung über die Standardeingabe, kein Root),
  Archivordner ist der GVfs-Pfad (``/run/user/<uid>/gvfs/smb-share:…``, aus ``gio info``). Freigabeliste mit ``smbclient -g -L``
  (Passwort über die Umgebung PASSWD, nie in der Befehlszeile) oder ``gio list``. Ohne GVfs (NAS, Server ohne Desktop):
  ``available()`` erklärt fstab/autofs bzw. die lokale Ordnerauswahl.

0.6.240 – Schritt 3: NFS (macOS, Linux). Exporte über ``showmount -e`` (Rückfall: Pfad eintippen), keine Anmeldung (NFS
prüft am Server die Adresse). macOS: ``mount_nfs -o nobrowse`` in den eigenen Ordner; lehnt das System das ohne
Administratorrechte ab (Server verlangt privilegierte Ports), bindet der Finder-Weg (``mount volume "nfs://…"``) unter
/Volumes ein. Linux: ``gio mount nfs://server/export`` (GVfs). Windows: Hinweis auf „Client für NFS“. Server-Suche
zusätzlich nach ``_nfs._tcp``.
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

FILE = 'netshares.json'
MOUNT_DIR = 'mounts'
DISCOVER_SECONDS = 3.0
RESOLVE_SECONDS = 2.0
COMMAND_TIMEOUT = 30
KEYCHAIN_SECONDS = 180     # 0.6.246: Zeit für eine macOS-Abfrage zum Schlüsselbund
REACH_SECONDS = 4
MOUNT_CHECK_SECONDS = 3
KEEPALIVE_SECONDS = 600
MAX_SHARES = 40
KEYCHAIN_PROTOCOL = 'smb '          # Protokoll-Kennung des Schlüsselbunds für SMB (vier Zeichen, wie der Finder)
_HOST = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,251}[A-Za-z0-9])?$')
_IPV6 = re.compile(r'^[0-9A-Fa-f:]{2,39}$')
_SHARE = re.compile(r'^[^\x00-\x1f/\\:*?"<>|]{1,80}$')
_USER = re.compile(r'^[^\x00-\x1f/\\:@"]{1,64}$')
_LOCK = threading.Lock()
# 0.6.298 (Pro-Diagnose 8.12. NS1: nach dem NAS-Ausfall alle 3 Freigaben alle 10 min „Anmeldung abgelehnt“ = 18 Fehlanmeldungen je
# Stunde – NAS-Sperren für wiederholte Fehlanmeldungen (Synology/QNAP „Auto Block“, Kontosperre) könnten greifen): nach einer
# Ablehnung ruht dieser Server mit diesem Benutzer, 30 min, dann jeweils doppelt so lang, höchstens 24 h; die übrigen Freigaben
# desselben Servers und Benutzers werden in dieser Runde nicht versucht. Neu anmelden (mount) hebt die Pause auf.
AUTH_REASON = 'Anmeldung abgelehnt – Benutzername oder Passwort prüfen'
AUTH_PAUSE_FIRST = 1800
AUTH_PAUSE_MAX = 3600        # 0.6.315 (NS3, M4 8.12.: Pause wuchs bis 4 h, „Jetzt einlesen“ band sofort ein): höchstens 1 h
_AUTH_PAUSE = {}
# 0.6.308 (Pro-Diagnose M4 8.12. NS1b: 11:10 Netz weg, 11:30–12:01 NAS nicht erreichbar, ab 12:11 alle 3 Freigaben „Anmeldung
# abgelehnt“ bis 14:11 – dasselbe Passwort klappte um 09:15 per „Jetzt einlesen“): eine Ablehnung kurz nach einer Netzunterbrechung
# (Server hing oder war nicht erreichbar) ist eher ein Übergang als ein falsches Passwort – sofort einmal nach kurzer Wartezeit erneut
# versuchen und danach nur bis zur nächsten Runde (10 min) ruhen, höchstens AUTH_OUTAGE_TRIES-mal; danach wie bisher 30 min doppelt.
# 0.6.309: bei falschem Passwort damit höchstens 5 Fehlanmeldungen in ~30 min.
OUTAGE_WINDOW = 3600
AUTH_RETRY_SECONDS = 15
AUTH_PAUSE_AFTER_OUTAGE = 540
AUTH_OUTAGE_TRIES = 3     # 0.6.309 (BEFUND-06308): bei wirklich falschem Passwort höchstens 1+1+3 Fehlanmeldungen vor der 30-min-Pause
_OUTAGE = {}
# 0.6.308 (L4): letzter Zustand je Freigabe aus ensure (für den Lokal-Status ohne erneuten Zugriff)
LAST = {}
# 0.6.315 (NS3): Schlüsselbund gesperrt (Mac im Ruhezustand/gesperrt) – mount_smbfs -N bekäme kein Kennwort und die Anmeldung
# würde abgelehnt. Dann gar nicht erst anmelden (keine Fehlanmeldung am NAS, keine Pause), nächste Runde wieder prüfen.
_KEYCHAIN_WAIT = set()
KEYCHAIN_LOCKED_REASON = 'wartet auf entsperrten Mac (Schlüsselbund gesperrt) – „Jetzt einlesen“ versucht es sofort'
PERMISSION_REASON = 'Zugriff verweigert (Einhängeordner oder Rechte der Freigabe) – kein Passwortfehler'


def resume():
    """0.6.299: „Jetzt einlesen“ (Hand) versucht alle Freigaben sofort wieder, auch während einer Anmelde-Pause (Björn 8.12.:
    nach einem Netzwechsel nicht warten müssen)."""
    _AUTH_PAUSE.clear()
    _KEYCHAIN_WAIT.clear()


def _keychain_state(host, user, runner=None):
    """0.6.308 (NS1b): Ist der Schlüsselbund-Eintrag für mount_smbfs lesbar? Abfrage ohne Kennwort (fragt nie). 'vorhanden',
    'fehlt', 'gesperrt' (Schlüsselbund gesperrt, z. B. nach Ruhezustand) oder 'unbekannt'."""
    if _os() != 'mac' or not user:
        return ''
    try:
        r = _run(['security', 'find-internet-password', '-a', user, '-s', host, '-r', KEYCHAIN_PROTOCOL], runner, timeout=10)
    except Exception:
        return 'unbekannt'
    if r.returncode == 0:
        return 'vorhanden'
    text = (str(r.stderr or '') + str(r.stdout or '')).lower()
    if r.returncode == 44 or 'could not be found' in text:
        return 'fehlt'
    if 'interaction is not allowed' in text or 'locked' in text or r.returncode in (36, 51):
        return 'gesperrt'
    return 'unbekannt'
PLATFORM = None                     # Tests: 'darwin' / 'win32' / 'linux'
SECRET_TOOL_ATTRS = ('protocol', 'smb')


def _os(platform=None):
    """'mac', 'windows' oder 'linux' (anderes → 'other')."""
    p = platform or PLATFORM or sys.platform
    if p == 'darwin':
        return 'mac'
    if p.startswith('win'):
        return 'windows'
    if p.startswith('linux'):
        return 'linux'
    return 'other'


class ShareError(ValueError):
    """Verständliche Meldung für die Oberfläche."""


def available(platform=None):
    """(geht, Grund). macOS (Schritt 1), Windows und Linux mit GVfs (Schritt 2)."""
    kind = _os(platform)
    if kind in ('mac', 'windows'):
        return True, ''
    if kind == 'linux':
        import shutil
        if shutil.which('gio') and _session_bus():
            return True, ''
        return False, ('Auf diesem System (ohne Desktop-Sitzung mit GVfs, z. B. NAS oder Server) bitte die Freigabe über das System '
                       'einbinden – NAS: Freigaben liegen meist schon lokal (z. B. /volume1/…); sonst dauerhaft über /etc/fstab '
                       '(„//server/freigabe /mnt/freigabe cifs credentials=/root/.smbcred,ro 0 0“) oder autofs – und dann den Ordner auswählen.')
    return False, 'Einbinden aus MediathekAtlas ist auf diesem System nicht möglich; die Freigabe über das System verbinden und den Ordner auswählen.'


def _session_bus():
    """Linux: läuft eine Desktop-Sitzung (D-Bus), über die GVfs und der Schlüsselbund erreichbar sind?"""
    if os.environ.get('DBUS_SESSION_BUS_ADDRESS'):
        return True
    try:
        return Path('/run/user/%d/bus' % os.getuid()).exists()
    except (AttributeError, OSError):
        return False


def _run(args, runner=None, timeout=COMMAND_TIMEOUT, stdin=None, env=None):
    runner = runner or subprocess.run
    try:
        if env is not None:
            return runner(args, input=stdin, capture_output=True, text=True, timeout=timeout, env=env)
        return runner(args, input=stdin, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ShareError('Keine Antwort vom Server (Zeitüberschreitung)')
    except FileNotFoundError:
        raise ShareError('Werkzeug fehlt auf diesem System: ' + str(args[0]))


def clean_host(host):
    text = str(host or '').strip()
    text = re.sub(r'^(?:smb|cifs)://', '', text, flags=re.I).strip('/')
    text = text.split('/')[0]
    if '@' in text:
        text = text.rsplit('@', 1)[1]
    if text.startswith('[') and text.endswith(']'):
        text = text[1:-1]
    if not text or not (_HOST.match(text) or _IPV6.match(text)):
        raise ShareError('Bitte einen Servernamen oder eine IP-Adresse angeben (z. B. nas.local oder 192.168.1.10)')
    return text


def clean_share(share):
    text = str(share or '').strip().strip('/')
    if not _SHARE.match(text) or text in ('.', '..'):
        raise ShareError('Ungültiger Freigabename')
    return text


def clean_user(user):
    text = str(user or '').strip()
    if text and not _USER.match(text):
        raise ShareError('Ungültiger Benutzername')
    return text


def _quote(text):
    """URL-Teil für smb://… (Leerzeichen, Umlaute)."""
    import urllib.parse
    return urllib.parse.quote(text, safe='')


def _url(host, share='', user='', guest=False):
    who = 'guest:' if guest else (_quote(user) if user else '')
    netloc = (who + '@' if who else '') + ('[%s]' % host if ':' in host else host)
    return '//' + netloc + ('/' + _quote(share) if share else '')


# ---------------------------------------------------------------- Durchsuchen
_BROWSE = re.compile(r'\sAdd\s+\d+\s+\d+\s+(\S+)\s+_smb\._tcp\.\s+(.+?)\s*$')
_REACHED = re.compile(r'can be reached at\s+(\S+?)\.?:(\d+)')


def _timed(args, seconds, popen=subprocess.Popen):
    """Ausgabe eines Befehls, der von selbst nicht endet (dns-sd), nach ``seconds`` Sekunden."""
    try:
        proc = popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    except FileNotFoundError:
        return ''
    try:
        out, _ = proc.communicate(timeout=seconds)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
    return out or ''


def parse_browse(text):
    names = []
    for line in str(text or '').splitlines():
        m = _BROWSE.search(line)
        if m and m.group(2) not in names:
            names.append(m.group(2))
    return names


def parse_resolve(text):
    m = _REACHED.search(str(text or ''))
    return (m.group(1), int(m.group(2))) if m else None


# ---------------------------------------------------------------- mDNS ohne dns-sd (0.6.239: Windows/Linux)
MDNS_ADDR = ('224.0.0.251', 5353)
SMB_SERVICE = '_smb._tcp.local'


def _dns_name(labels):
    out = b''
    for label in labels.split('.'):
        raw = label.encode('utf-8')[:63]
        out += bytes([len(raw)]) + raw
    return out + b'\x00'


def mdns_query(service=SMB_SERVICE):
    """Eine mDNS-Anfrage (PTR, Antwort per Unicast erbeten)."""
    import struct
    return struct.pack('!HHHHHH', 0, 0, 1, 0, 0, 0) + _dns_name(service) + struct.pack('!HH', 12, 0x8001)


def _read_name(data, pos, depth=0):
    """(Name, Position danach) mit Kompression; wirft ValueError bei kaputten Paketen."""
    labels = []
    end = None
    hops = 0
    while True:
        if pos >= len(data):
            raise ValueError('kurz')
        n = data[pos]
        if n == 0:
            pos += 1
            break
        if n & 0xC0 == 0xC0:
            if pos + 1 >= len(data):
                raise ValueError('kurz')
            if end is None:
                end = pos + 2
            pos = ((n & 0x3F) << 8) | data[pos + 1]
            hops += 1
            if hops > 20:
                raise ValueError('Schleife')
            continue
        pos += 1
        labels.append(data[pos:pos + n].decode('utf-8', 'replace'))
        pos += n
    return '.'.join(labels), (end if end is not None else pos)


def parse_mdns(data):
    """Datensätze eines mDNS-Pakets: [(Name, Typ, Wert)] – PTR → Name, SRV → (Port, Ziel), A/AAAA → Adresse."""
    import socket
    import struct
    out = []
    try:
        _, flags, qd, an, ns, ar = struct.unpack('!HHHHHH', data[:12])
        pos = 12
        for _ in range(qd):
            _, pos = _read_name(data, pos)
            pos += 4
        for _ in range(an + ns + ar):
            name, pos = _read_name(data, pos)
            rtype, _, _, length = struct.unpack('!HHIH', data[pos:pos + 10])
            pos += 10
            rdata = data[pos:pos + length]
            if rtype == 12:
                out.append((name, 12, _read_name(data, pos)[0]))
            elif rtype == 33 and length >= 7:
                port = struct.unpack('!H', rdata[4:6])[0]
                out.append((name, 33, (port, _read_name(data, pos + 6)[0])))
            elif rtype == 1 and length == 4:
                out.append((name, 1, socket.inet_ntoa(rdata)))
            elif rtype == 28 and length == 16:
                out.append((name, 28, socket.inet_ntop(socket.AF_INET6, rdata)))
            pos += length
    except (ValueError, struct.error, OSError, IndexError):
        pass
    return out


def servers_from_records(records, service=SMB_SERVICE):
    """[{name, host, port}] aus gesammelten Datensätzen."""
    low = service.casefold()
    instances = [v for n, t, v in records if t == 12 and n.casefold() == low]
    srv = {n.casefold(): v for n, t, v in records if t == 33}
    out = {}
    for inst in instances:
        name = inst[:-len(service) - 1] if inst.casefold().endswith('.' + low) else inst.split('.')[0]
        port, target = srv.get(inst.casefold(), (445, name + '.local'))
        host = target.rstrip('.')
        if name and name not in out:
            try:
                out[name] = {'name': name, 'host': clean_host(host), 'port': int(port)}
            except ShareError:
                continue
    return sorted(out.values(), key=lambda s: s['name'].casefold())


def mdns_browse(seconds=DISCOVER_SECONDS, sock=None):
    """SMB-Server per mDNS ohne Hilfsprogramm: eine Anfrage (zweimal gesendet), Antworten ``seconds`` lang sammeln."""
    import socket
    own = sock is None
    if own:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
            sock.bind(('', 0))
        except OSError:
            return []
    records = []
    try:
        query = mdns_query()
        deadline = time.monotonic() + seconds
        for _ in range(2):
            try:
                sock.sendto(query, MDNS_ADDR)
            except OSError:
                return []
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            sock.settimeout(min(left, 0.5))
            try:
                data, _ = sock.recvfrom(9000)
            except socket.timeout:
                continue
            except OSError:
                break
            records += parse_mdns(data)
    finally:
        if own:
            sock.close()
    return servers_from_records(records)


def discover(seconds=DISCOVER_SECONDS, popen=subprocess.Popen, platform=None, sock=None):
    """[{name, host, port}] der SMB-Server im lokalen Netz (Bonjour; Windows/Linux über mdns_browse)."""
    ok, _ = available(platform)
    if not ok:
        return []
    if _os(platform) != 'mac':
        return mdns_browse(seconds, sock)
    names = parse_browse(_timed(['dns-sd', '-B', '_smb._tcp', 'local.'], seconds, popen))
    out = []
    for name in names[:30]:
        found = parse_resolve(_timed(['dns-sd', '-L', name, '_smb._tcp', 'local.'], RESOLVE_SECONDS, popen))
        if found:
            out.append({'name': name, 'host': found[0], 'port': found[1]})
    return sorted(out, key=lambda s: s['name'].casefold())


# ---------------------------------------------------------------- Schlüsselbund
def _keychain_line(args):
    """Eine Zeile für ``security -i`` (Argumente in doppelten Anführungszeichen, \\ und " maskiert)."""
    return ' '.join('"%s"' % str(a).replace('\\', '\\\\').replace('"', '\\"') for a in args) + '\n'


def save_login(host, user, password, runner=None):
    """Benutzer/Passwort für ``host`` im Schlüsselbund ablegen (ersetzt einen vorhandenen Eintrag)."""
    host, user = clean_host(host), clean_user(user)
    if not user or not password:
        raise ShareError('Benutzername und Passwort angeben – oder „Als Gast“ wählen')
    if '\n' in password or '\r' in password or '\x00' in password:
        raise ShareError('Das Passwort enthält ein Zeichen, das nicht gespeichert werden kann')
    try:
        import diagnostics
        diagnostics.register_secrets(password)
    except Exception:
        pass
    kind = _os()
    if kind == 'windows':
        if not _win_cred_write(host, user, password):
            raise ShareError('Zugangsdaten konnten nicht in der Windows-Anmeldeinformationsverwaltung gespeichert werden')
        return True
    if kind == 'linux':
        return _linux_save(host, user, password, runner)
    # 0.6.246 (Björn 1.12. 19:04, 0.6.245: macOS fragte „security möchte die Zugriffsrechte des Objekts ‚192.168.1.14
    # (MediathekAtlas)‘ ändern“ und die App meldete nach Sekunden „Zugangsdaten konnten nicht … gespeichert werden“): ein
    # vorhandener Eintrag wurde mit -U samt -T überschrieben – das ändert seine Zugriffsrechte, und dafür will macOS das
    # Schlüsselbund-Passwort. Jetzt: vorhandenen Eintrag (Abfrage ohne Kennwort, fragt nie) löschen und neu anlegen; eine
    # macOS-Abfrage darf bis KEYCHAIN_SECONDS dauern. Klappt das Ersetzen nicht, bleibt der alte Eintrag und es geht weiter.
    ident = ['-a', user, '-s', host, '-r', KEYCHAIN_PROTOCOL]
    started = time.monotonic()
    exists = _run(['security', 'find-internet-password'] + ident, runner, timeout=15).returncode == 0
    removed = exists and _run(['security', 'delete-internet-password'] + ident, runner, timeout=KEYCHAIN_SECONDS).returncode == 0
    line = _keychain_line(['add-internet-password'] + ident + ['-l', host + ' (MediathekAtlas)', '-T', '/sbin/mount_smbfs',
                                                           '-T', '/usr/bin/smbutil', '-w', password])
    r = _run(['security', '-i'], runner, timeout=KEYCHAIN_SECONDS, stdin=line + 'quit\n')
    # 0.6.248 (Diagnose Björn 1.12. 19:35, 0.6.247: 8 × „saved false, quit: returned 1“, aber der Eintrag war da und
    # „Freigaben anzeigen“ ohne Passwort fand 18 Freigaben): der Rückgabecode von „security -i … quit“ sagt nichts über das
    # Speichern. Maßgeblich ist, ob der Eintrag danach da ist (Abfrage ohne Kennwort, fragt nie); Meldungen nur zum Protokoll.
    said = '\n'.join(x for x in (r.stderr or '').splitlines() if not x.strip().lower().startswith('quit'))
    saved = _run(['security', 'find-internet-password'] + ident, runner, timeout=15).returncode == 0
    TRACE['keychain'] = {'seconds': round(time.monotonic() - started, 2), 'existed': exists, 'replaced': bool(removed),
                         'saved': saved, 'returncode': r.returncode, 'message': _tail(said)}
    if saved and removed is False and exists:
        TRACE['keychain']['kept_old'] = True
        return False
    if saved:
        return True
    raise ShareError('Zugangsdaten konnten nicht im Schlüsselbund gespeichert werden – fragt macOS nach dem Schlüsselbund, '
                     'bitte mit dem Anmeldepasswort des Macs bestätigen und „Freigaben anzeigen“ erneut klicken')


# ---------------------------------------------------------------- Freigaben
def parse_view(text):
    """Freigaben aus ``smbutil view``: nur Laufwerke („Disk“), keine versteckten mit $."""
    out = []
    started = False
    for line in str(text or '').splitlines():
        if re.match(r'^\s*Share\s+Type', line):
            started = True
            continue
        if not started or re.match(r'^\s*-{3,}', line) or not line.strip():
            continue
        m = re.match(r'^(.+?)\s{2,}(Disk|Pipe|Printer|Device)\b', line.rstrip())
        if not m:
            continue
        name = m.group(1).strip()
        if m.group(2) == 'Disk' and not name.endswith('$') and name not in out:
            out.append(name)
    return out[:MAX_SHARES]


def reachable(host, port=445, timeout=None):
    """0.6.215 (BEFUND-06214 A2: nicht erreichbare IP wartete 30 s): kurze Vorprüfung, ob der SMB-Port antwortet.
    0.6.217 (BEFUND-06216 N1: Tippfehler „itso-hom.local“ nach 9 s „nicht erreichbar“): zuerst der Name mit eigenem Zeitlimit
    (RESOLVE_SECONDS), dann die Verbindung zur Adresse; der Grund eines Fehlschlags steht in _REASON[host] ('name'/'port')."""
    import socket
    addr = resolve_addr(host)
    if not addr:
        _REASON[host] = 'name'
        return False
    try:
        with socket.create_connection((addr, port), timeout=REACH_SECONDS if timeout is None else timeout):
            return True
    except OSError:
        _REASON[host] = 'port'
        return False


_REASON = {}
RESOLVE_SECONDS = 6      # mDNS (.local) gibt nach rund 5 s auf


# 0.6.246 (Diagnose Pro 1.12. 18:01, 0.6.245: „Freigaben anzeigen“ brach nach 6,07 s ab – genau RESOLVE_SECONDS –, obwohl
# „Server suchen“ den Server per Bonjour gefunden hatte; der Grund stand nirgends): jeder Schritt landet in TRACE (Dauer,
# Ergebnis), die Oberfläche protokolliert ihn bei einem Fehler (netshare_list_failed/netshare_mount_failed). Unter macOS fragt
# ein .local-Name ohne Antwort zusätzlich mDNSResponder direkt (dns-sd -G); bleibt auch das stumm, gilt er wie bisher als
# nicht gefunden (Tippfehler, BEFUND-06216 N1).
TRACE = {}
_ADDR = re.compile(r'\s(\d{1,3}(?:\.\d{1,3}){3}|[0-9a-fA-F]*:[0-9a-fA-F:]+(?:%\S+)?)\s+\d+\s*$')
DNS_SD_ADDR_SECONDS = 3


def parse_addr(text, host):
    """Erste IPv4-, sonst IPv6-Adresse aus ``dns-sd -G v4v6 <host>``."""
    want = host.rstrip('.').casefold()
    v4, v6 = [], []
    for line in str(text or '').splitlines():
        if ' Add ' not in line or want not in line.casefold():
            continue
        m = _ADDR.search(line)
        if m:
            (v6 if ':' in m.group(1) else v4).append(m.group(1))
    return (v4 + v6 + [''])[0]


def _dns_sd_wanted(host):
    return _os() == 'mac' and (host or '').casefold().rstrip('.').endswith('.local')


def _dns_sd_addr(host, popen=subprocess.Popen, seconds=None, done=None):
    if not _dns_sd_wanted(host):
        return ''
    return _first_addr(['dns-sd', '-G', 'v4v6', host], host, DNS_SD_ADDR_SECONDS if seconds is None else seconds, popen, done)


def _first_addr(args, host, seconds, popen=subprocess.Popen, done=None):
    """dns-sd endet nie von selbst: Zeilen lesen, bis eine Adresse kommt, die Zeit um ist oder ``done`` von außen gesetzt
    wird (Aufrufer braucht die Antwort nicht mehr) – dann beenden."""
    import threading
    try:
        proc = popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    except (FileNotFoundError, PermissionError):
        return ''
    found = {'addr': ''}
    done = done or threading.Event()

    def read():
        try:
            for line in proc.stdout:
                addr = parse_addr(line, host)
                if addr:
                    found['addr'] = addr
                    break
        except (OSError, ValueError):
            pass
        done.set()
    threading.Thread(target=read, name='netshares_dns_sd_read', daemon=True).start()
    done.wait(seconds)
    try:
        proc.kill()
        proc.wait(timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return found['addr']


# 0.6.252 (CI macos-15, test_v06217): der dns-sd-Rückfall lief erst nach der Namensauflösung und hängte bis zu 3 s an –
# ein Tippfehler („nicht gefunden“) dauerte so wieder über 3 s. Jetzt fragt dns-sd parallel und innerhalb derselben
# Zeitgrenze; sagt getaddrinfo schnell „unbekannt“, wartet die Abfrage höchstens DNS_SD_GRACE Sekunden nach.
DNS_SD_GRACE = 1.0


def resolve_addr(host, timeout=None):
    """Erste Adresse des Namens; '' = Name unbekannt, None = keine Antwort in der Zeit (Hilfsfaden – ein hängendes
    mDNS hält die Oberfläche nicht auf)."""
    import threading
    budget = RESOLVE_SECONDS if timeout is None else timeout
    started = time.monotonic()
    side, helper, finished = {}, None, threading.Event()
    if _dns_sd_wanted(host) and not re.fullmatch(r'[0-9.]+|[0-9a-fA-F]*:[0-9a-fA-F:]*', host or ''):
        def ask_dns_sd():
            try:
                side['addr'] = _dns_sd_addr(host, seconds=max(.1, min(budget, DNS_SD_ADDR_SECONDS + 3)), done=finished)
            except (OSError, ValueError):
                side['addr'] = ''
        helper = threading.Thread(target=ask_dns_sd, name='netshares_dns_sd', daemon=True)
        helper.start()
    try:
        return _resolve_with(host, timeout, budget, started, side, helper)
    finally:
        finished.set()          # dns-sd beenden, sobald die Antwort feststeht (kein Prozess läuft nach)


def _resolve_with(host, timeout, budget, started, side, helper):
    addr = _resolve_addr(host, timeout)
    TRACE['resolve'] = {'seconds': round(time.monotonic() - started, 2), 'result': 'ok' if addr else ('timeout' if addr is None else 'unknown')}
    if not addr and helper is not None:
        left = max(0.0, budget - (time.monotonic() - started))
        helper.join(min(left, DNS_SD_GRACE) if addr == '' else left)
        alt = side.get('addr') or ''
        TRACE['dns_sd'] = {'seconds': round(time.monotonic() - started, 2), 'result': 'ok' if alt else 'none'}
        if alt:
            return alt
    return addr


def _resolve_addr(host, timeout=None):
    import socket
    import threading
    if re.fullmatch(r'[0-9.]+|[0-9a-fA-F]*:[0-9a-fA-F:]*', host or ''):
        return host
    out = {}

    def ask():
        try:
            infos = socket.getaddrinfo(host, 445, proto=socket.IPPROTO_TCP)
            out['addr'] = infos[0][4][0] if infos else ''
        except (OSError, UnicodeError, IndexError):
            out['addr'] = ''
    t = threading.Thread(target=ask, name='netshares_resolve', daemon=True)
    t.start()
    t.join(RESOLVE_SECONDS if timeout is None else timeout)
    return out.get('addr')


def resolves(host, timeout=None):
    """0.6.216 (BEFUND-06215 A2): lässt sich der Servername auflösen? True/False, None = keine Antwort in der Zeit."""
    addr = resolve_addr(host, timeout)
    return None if addr is None else bool(addr)


def _check_reachable(host, port=445):
    _REASON.pop(host, None)
    started = time.monotonic()
    ok = reachable(host) if port == 445 else reachable(host, port)
    reason = _REASON.pop(host, None)
    TRACE['reach'] = {'seconds': round(time.monotonic() - started, 2), 'result': 'ok' if ok else (reason or 'unknown'), 'port': port}
    if ok:
        return
    # ein Name ohne Antwort (mDNS gibt auf) ist für den Nutzer ebenso „nicht gefunden“
    if reason == 'name' or (reason is None and not resolves(host)):
        raise ShareError('Servername „%s“ nicht gefunden – Schreibweise prüfen oder die IP-Adresse des Servers eingeben' % host)
    raise ShareError('Server nicht erreichbar (keine Antwort auf Port %d innerhalb von %d s)' % (port, REACH_SECONDS))


def shares(host, user='', guest=False, runner=None):
    host, user = clean_host(host), clean_user(user)
    _check_reachable(host)
    kind = _os()
    if kind == 'windows':
        return _win_shares(host, guest, runner)
    if kind == 'linux':
        return _linux_shares(host, user, guest, runner)
    started = time.monotonic()
    r = _run(['smbutil', 'view', '-N'] + (['-G'] if guest else []) + [_url(host, user=user, guest=guest)], runner)
    TRACE['smbutil'] = {'seconds': round(time.monotonic() - started, 2), 'returncode': r.returncode,
                        'message': _tail(r.stderr or r.stdout) if r.returncode else ''}
    if r.returncode != 0:
        raise ShareError(_explain(r.stderr or r.stdout, guest))
    return parse_view(r.stdout)


def _tail(text):
    """Letzte Zeile einer Werkzeug-Meldung fürs Protokoll (ohne Kennwörter: diagnostics.register_secrets)."""
    lines = [x.strip() for x in str(text or '').splitlines() if x.strip()]
    return lines[-1][:200] if lines else ''


def trace_reset():
    TRACE.clear()


def trace():
    return {k: dict(v) for k, v in TRACE.items()}


def _explain(text, guest=False):
    t = str(text or '').lower()
    # 0.6.308 (NS2): „Permission denied“ (Einhängeordner, Rechte der Freigabe) ist kein Passwortfehler – nicht pausieren
    if 'permission denied' in t and not any(w in t for w in ('authentication', 'password', 'login failed', 'logon failure', 'nt_status_logon')):
        return PERMISSION_REASON
    if ('authentication' in t or 'auth' in t or 'permission' in t or 'password' in t or 'login failed' in t or 'logon failure' in t
            or 'systemfehler 1326' in t or 'system error 1326' in t or 'zugriff verweigert' in t or 'access denied' in t
            or 'access is denied' in t or 'nt_status_logon' in t or 'nt_status_access_denied' in t):
        # 0.6.215 (BEFUND-06214 A1): beim Gast-Zugang gibt es weder Benutzer noch Passwort
        if guest:
            return 'Dieser Server erlaubt keinen Gast-Zugang – bitte mit Benutzer und Passwort anmelden'
        return AUTH_REASON
    if ('no route' in t or 'timed out' in t or 'not resolve' in t or 'unknown host' in t or 'host is down' in t
            or 'error 53' in t or 'systemfehler 53' in t or 'netzwerkpfad wurde nicht gefunden' in t or 'network path was not found' in t
            or 'nt_status_host_unreachable' in t or 'nt_status_io_timeout' in t):
        return 'Server nicht erreichbar'
    if 'no such file' in t or 'not found' in t or 'bad_network_name' in t or 'error 67' in t or 'systemfehler 67' in t:
        return 'Diese Freigabe gibt es auf dem Server nicht'
    if 'error 1219' in t or 'systemfehler 1219' in t:
        return 'Zu diesem Server besteht schon eine Verbindung mit anderen Zugangsdaten – diese zuerst trennen (net use)'
    if 'already mounted' in t or 'file exists' in t:
        return 'Die Freigabe ist dort schon eingebunden'
    return 'Einbinden fehlgeschlagen' + (': ' + str(text).strip().splitlines()[-1][:160] if str(text or '').strip() else '')


# ---------------------------------------------------------------- Liste der eingebundenen Freigaben
def _path(root):
    return Path(root) / FILE


def load(root):
    try:
        data = json.loads(_path(root).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return [s for s in data if isinstance(s, dict) and s.get('host') and s.get('share') and s.get('mountpoint')] \
        if isinstance(data, list) else []


def _save(root, items):
    target = _path(root)
    tmp = target.with_suffix('.json.partial')
    # nie ein Passwort: nur diese Felder
    keep = [{k: s.get(k) for k in ('id', 'host', 'share', 'user', 'guest', 'mountpoint', 'added')} for s in items]
    for k, s_ in zip(keep, items):
        if s_.get('protocol') == 'nfs':
            k['protocol'] = 'nfs'
    tmp.write_text(json.dumps(keep, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, target)


def _slug(text):
    return re.sub(r'[^A-Za-z0-9._-]+', '_', text).strip('._') or 'freigabe'


def mountpoint_for(root, host, share):
    return Path(root) / MOUNT_DIR / ('%s-%s' % (_slug(host.split('.')[0]), _slug(share)))


def mounted(path, timeout=None):
    """True/False; None, wenn die Prüfung hängt (0.6.215, BEFUND-06214 A5: ismount() kann auf einer hängenden SMB-Verbindung
    blockieren) – dann in einem eigenen Faden mit Zeitlimit."""
    result = []

    def check():
        try:
            result.append(os.path.ismount(str(path)))
        except OSError:
            result.append(False)
    t = threading.Thread(target=check, daemon=True, name='netshare_ismount')
    t.start()
    t.join(MOUNT_CHECK_SECONDS if timeout is None else timeout)
    return result[0] if result else None


def mount(root, host, share, user='', guest=False, runner=None, now=None, protocol='smb'):
    """Freigabe einbinden und merken; gibt den Eintrag zurück (``mountpoint`` = Archivordner)."""
    nfs = protocol == 'nfs'
    ok, why = available_nfs() if nfs else available()
    if not ok:
        raise ShareError(why)
    if nfs:
        host, share, user, guest = clean_host(host), clean_export(share), '', True
    else:
        host, share, user = clean_host(host), clean_share(share), clean_user(user)
    if not guest and not user:
        raise ShareError('Benutzername angeben – oder „Als Gast“ wählen')
    point = _nfs_point_for(root, host, share) if nfs else _point_for(root, host, share)
    _AUTH_PAUSE.pop((host.casefold(), str(user or '').casefold()), None)   # 0.6.298: neu anmelden hebt die Pause auf
    with _LOCK:
        items = load(root)
        entry = next((s for s in items if s['host'].casefold() == host.casefold() and s['share'] == share
                      and (s.get('protocol') == 'nfs') == nfs), None)
        if entry is None:
            entry = {'id': ('%s:%s' if nfs else '%s/%s') % (host, share), 'host': host, 'share': share, 'user': user,
                     'guest': bool(guest), 'mountpoint': str(point), 'added': int(now or time.time())}
            if nfs:
                entry['protocol'] = 'nfs'
            items.append(entry)
        else:
            entry.update(user=user, guest=bool(guest))
            point = Path(entry['mountpoint'])
        found = _attach(entry, point, runner)
        if found and str(found) != entry['mountpoint']:
            entry['mountpoint'] = str(found)
        _save(root, items)
    _event('netshare_mounted', host=host, share=share, guest=bool(guest), system=_os(), protocol='nfs' if nfs else 'smb')
    return dict(entry, mounted=True)


def _point_for(root, host, share):
    kind = _os()
    if kind == 'windows':
        return unc_path(host, share)
    if kind == 'linux':
        return gvfs_path(host, share)
    return mountpoint_for(root, host, share)


def _up(point):
    """Ist die Freigabe da? macOS: Einhängepunkt; Windows/Linux: der UNC-/GVfs-Ordner antwortet (mit Zeitlimit)."""
    return mounted(point) if _os() == 'mac' else _accessible(point)


def _accessible(path, timeout=None):
    """True/False; None, wenn der Zugriff hängt (eigener Faden mit Zeitlimit)."""
    result = []

    def check():
        try:
            result.append(os.path.isdir(str(path)))
        except OSError:
            result.append(False)
    t = threading.Thread(target=check, daemon=True, name='netshare_access')
    t.start()
    t.join(MOUNT_CHECK_SECONDS if timeout is None else timeout)
    return result[0] if result else None


def _attach(entry, point, runner):
    kind = _os()
    if entry.get('protocol') == 'nfs':
        return _nfs_attach(entry, point, runner)
    if kind != 'mac':
        state = _up(point)
        if state:
            return point
        if state is None:
            raise ShareError('Die Verbindung hängt – der Server antwortet nicht')
        _check_reachable(entry['host'])
        if kind == 'windows':
            return _win_attach(entry, point, runner)
        return _linux_attach(entry, point, runner)
    state = mounted(point)
    if state:
        return
    if state is None:
        raise ShareError('Die Verbindung hängt – der Server antwortet nicht')
    _check_reachable(entry['host'])
    try:
        point.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ShareError('Einhängeordner nicht anlegbar: %s' % e)
    url = _url(entry['host'], entry['share'], entry.get('user') or '', bool(entry.get('guest')))
    started = time.monotonic()
    r = _run(['mount_smbfs', '-N', '-o', 'nobrowse', url, str(point)], runner)
    TRACE['mount_smbfs'] = {'seconds': round(time.monotonic() - started, 2), 'returncode': r.returncode,
                            'message': _tail(r.stderr or r.stdout) if r.returncode else ''}
    if r.returncode != 0 and not mounted(point):
        raise ShareError(_explain(r.stderr or r.stdout, bool(entry.get('guest'))))


def unmount(entry, runner=None):
    point = entry.get('mountpoint')
    kind = _os()
    if entry.get('protocol') == 'nfs':
        if kind == 'linux':
            return _run(['gio', 'mount', '-u', nfs_uri(entry['host'], entry['share'])], runner).returncode == 0
        if not point or mounted(point) is False:
            return False
        r = _run(['umount', str(point)], runner)
        if r.returncode != 0:
            r = _run(['diskutil', 'unmount', str(point)], runner)
        return r.returncode == 0
    if kind == 'windows':
        r = _run(['net', 'use', unc_path(entry['host'], entry['share']), '/delete', '/y'], runner)
        return r.returncode == 0
    if kind == 'linux':
        r = _run(['gio', 'mount', '-u', smb_uri(entry['host'], entry['share'])], runner)
        return r.returncode == 0
    if not point or mounted(point) is False:
        return False
    r = _run(['umount', str(point)], runner)
    if r.returncode != 0:
        r = _run(['diskutil', 'unmount', str(point)], runner)
    return r.returncode == 0


def inside(folder, point):
    """0.6.253: liegt der Archivordner in der eingebundenen Freigabe (die Freigabe selbst oder ein Unterordner)?"""
    folder, point = str(folder or ''), str(point or '').rstrip('/\\')
    if not point:
        return False
    if folder == point:
        return True
    return folder.startswith(point + '/') or folder.startswith(point + '\\')


def remove(root, share_id, runner=None):
    """Freigabe trennen und vergessen; gibt den Einhängeordner zurück (zum Austragen aus den Archivordnern)."""
    with _LOCK:
        items = load(root)
        entry = next((s for s in items if s.get('id') == share_id), None)
        if entry is None:
            raise ShareError('Diese Freigabe ist nicht eingetragen')
        unmount(entry, runner)
        own = Path(root) / MOUNT_DIR
        try:
            # nur der leere eigene Einhängeordner (macOS), nie Inhalte, nie ein UNC-/GVfs-Pfad
            if _os() == 'mac' and Path(entry['mountpoint']).parent == own:
                Path(entry['mountpoint']).rmdir()
        except OSError:
            pass
        _save(root, [s for s in items if s is not entry])
    _event('netshare_removed', host=entry['host'], share=entry['share'])
    return entry['mountpoint']


def ensure(root, runner=None, now=None):
    """Vor dem Einlesen/beim Start: fehlende Freigaben wieder einbinden. Gibt {id: Zustand} zurück; wirft nie."""
    out = {}
    if not available()[0]:
        return out
    try:
        items = load(root)
    except Exception:
        return out
    messages, keychain = set(), {}
    for entry in items:
        point = Path(entry['mountpoint']) if _os() == 'mac' else entry['mountpoint']
        if entry.get('protocol') == 'nfs' and not available_nfs()[0]:
            out[entry['id']] = 'NFS auf diesem System nicht verfügbar'
            continue
        host_key = str(entry.get('host') or '').casefold()
        clock = now or time.time()
        state = _up(point)
        if state:
            out[entry['id']] = 'eingebunden'
            continue
        if state is None:
            out[entry['id']] = 'hängt – Server antwortet nicht'
            _OUTAGE[host_key] = clock
            continue
        who = (host_key, str(entry.get('user') or '').casefold())
        paused = _AUTH_PAUSE.get(who)
        if paused and not entry.get('guest') and clock < paused[0]:
            out[entry['id']] = '%s (Pause bis %s; „Jetzt einlesen“ oder neu anmelden versucht es sofort)' % (
                AUTH_REASON, time.strftime('%H:%M', time.localtime(paused[0])))
            continue
        after_outage = clock - _OUTAGE.get(host_key, -1e12) < OUTAGE_WINDOW
        if who in _KEYCHAIN_WAIT:
            # nach einer Ablehnung bei gesperrtem Schlüsselbund: erst wieder anmelden, wenn er lesbar ist (keine Fehlanmeldung)
            if host_key not in keychain:
                keychain[host_key] = _keychain_state(entry['host'], entry.get('user') or '', runner)
            if keychain[host_key] == 'gesperrt':
                out[entry['id']] = KEYCHAIN_LOCKED_REASON
                continue
            _KEYCHAIN_WAIT.discard(who)
        for attempt in (0, 1):
            TRACE.pop('mount_smbfs', None)
            try:
                with _LOCK:
                    _attach(entry, point, runner)
                out[entry['id']] = 'wieder eingebunden'
                _AUTH_PAUSE.pop(who, None)
                _OUTAGE.pop(host_key, None)
                break
            except ShareError as e:
                out[entry['id']] = str(e)
                tail = (TRACE.get('mount_smbfs') or {}).get('message')
                if tail:
                    messages.add(str(tail)[:160])     # 0.6.308 (NS2): Meldung von mount_smbfs (ohne Kennwort) ins Protokoll
                if str(e).startswith('Server nicht erreichbar') or str(e).startswith('Servername') or 'hängt' in str(e):
                    _OUTAGE[host_key] = clock
                    break
                if str(e) != AUTH_REASON or entry.get('guest'):
                    break
                # 0.6.309 (BEFUND-06308): der sofortige zweite Versuch nur bei der ersten Ablehnung nach dem Ausfall
                if attempt == 0 and after_outage and not paused and AUTH_RETRY_SECONDS >= 0:
                    time.sleep(AUTH_RETRY_SECONDS)   # NS1b: Übergang nach Netzrückkehr – gleich noch einmal
                    continue
                keychain[host_key] = keychain.get(host_key) or _keychain_state(entry['host'], entry.get('user') or '', runner)
                if keychain[host_key] == 'gesperrt':
                    # NS3: kein Kennwort verfügbar – das ist kein falsches Passwort; keine Pause, warten bis der Mac entsperrt ist
                    _KEYCHAIN_WAIT.add(who)
                    _AUTH_PAUSE.pop(who, None)
                    out[entry['id']] = KEYCHAIN_LOCKED_REASON
                    break
                count = (paused[1] if paused else 0) + 1
                if after_outage and count <= AUTH_OUTAGE_TRIES:
                    wait = AUTH_PAUSE_AFTER_OUTAGE
                else:
                    wait = min(AUTH_PAUSE_MAX, AUTH_PAUSE_FIRST * 2 ** (max(1, count - (AUTH_OUTAGE_TRIES if after_outage else 0)) - 1))
                _AUTH_PAUSE[who] = (clock + wait, count)
                break
    stamp = now or time.time()
    for k, v in out.items():
        LAST[k] = (v, stamp)
    again = [k for k, v in out.items() if v == 'wieder eingebunden']
    failed = {k: v for k, v in out.items() if v not in ('eingebunden', 'wieder eingebunden')}
    # 0.6.300 (BEFUND-06299): eine Runde, in der nur pausierte Freigaben übersprungen wurden, nicht alle 10 min protokollieren
    tried = again or any(not str(v).startswith(AUTH_REASON + ' (Pause') and v != KEYCHAIN_LOCKED_REASON for v in failed.values()) or bool(messages)
    if tried and (again or failed):
        fields = {'remounted': len(again), 'failed': len(failed), 'reasons': sorted(set(failed.values()))[:3]}
        if messages:
            fields['messages'] = sorted(messages)[:3]
        if any(keychain.values()):
            fields['keychain'] = sorted({v for v in keychain.values() if v})
        _event('netshare_ensure', **fields)
    return out


def up_points(root):
    """0.6.315 (L4b): Einhängepunkte, die die letzte Prüfung eingebunden fand: {Einhängepunkt: Zeitpunkt der Prüfung}."""
    try:
        items = load(root)
    except Exception:
        return {}
    out = {}
    for entry in items:
        last = LAST.get(entry.get('id'))
        if last and last[0] in ('eingebunden', 'wieder eingebunden'):
            out[str(entry.get('mountpoint') or '')] = last[1]
    return out


def down_points(root):
    """0.6.308 (L4): Einhängepunkte, deren letzte Prüfung (ensure) sie nicht eingebunden fand: {Einhängepunkt: Zustand}.
    Liest nur gemerkte Zustände, greift nie auf die Freigabe zu."""
    try:
        items = load(root)
    except Exception:
        return {}
    out = {}
    for entry in items:
        last = LAST.get(entry.get('id'))
        if last and last[0] not in ('eingebunden', 'wieder eingebunden'):
            out[str(entry.get('mountpoint') or '')] = last[0]
    return out


def state(root):
    ok, why = available()
    items = []
    for s in load(root):
        state = _up(s['mountpoint'])
        items.append({**s, 'mounted': bool(state), 'hanging': state is None})
    nfs_ok, nfs_why = available_nfs()
    return {'available': ok, 'reason': why, 'shares': items, 'store': STORE_NAMES.get(_os(), STORE_NAMES['mac']),
            'nfs': nfs_ok, 'nfs_reason': nfs_why, 'system': _os()}


STORE_NAMES = {'mac': 'im Schlüsselbund des Macs', 'windows': 'in der Windows-Anmeldeinformationsverwaltung',
               'linux': 'im Schlüsselbund des Desktops (Secret Service)'}


# ---------------------------------------------------------------- Windows (0.6.239)
CRED_TYPE_DOMAIN_PASSWORD = 2
CRED_PERSIST_LOCAL_MACHINE = 2
STYPE_DISKTREE = 0
STYPE_MASK = 0xFF


def unc_path(host, share):
    return '\\\\%s\\%s' % (host, share)


def _win_cred_write(host, user, password):
    """Anmeldung für den Server in die Windows-Anmeldeinformationsverwaltung (Typ Domänenkennwort, wie „net use /savecred“ –
    Windows nimmt ihn beim Verbinden mit \\\\server selbst). Nie in eine Befehlszeile."""
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return False

    class FILETIME(ctypes.Structure):
        _fields_ = [('lo', wintypes.DWORD), ('hi', wintypes.DWORD)]

    class CREDENTIALW(ctypes.Structure):
        _fields_ = [('Flags', wintypes.DWORD), ('Type', wintypes.DWORD), ('TargetName', wintypes.LPWSTR),
                    ('Comment', wintypes.LPWSTR), ('LastWritten', FILETIME), ('CredentialBlobSize', wintypes.DWORD),
                    ('CredentialBlob', ctypes.c_void_p), ('Persist', wintypes.DWORD), ('AttributeCount', wintypes.DWORD),
                    ('Attributes', ctypes.c_void_p), ('TargetAlias', wintypes.LPWSTR), ('UserName', wintypes.LPWSTR)]
    try:
        blob = password.encode('utf-16-le')
        buf = ctypes.create_string_buffer(blob, len(blob))
        cred = CREDENTIALW(0, CRED_TYPE_DOMAIN_PASSWORD, host, 'MediathekAtlas', FILETIME(0, 0), len(blob),
                           ctypes.cast(buf, ctypes.c_void_p), CRED_PERSIST_LOCAL_MACHINE, 0, None, None, user)
        ok = bool(ctypes.windll.advapi32.CredWriteW(ctypes.byref(cred), 0))
        ctypes.memset(buf, 0, len(blob))
        return ok
    except Exception:
        return False


def _win_share_enum(host):
    """[(Name, Typ)] über NetShareEnum (Stufe 1); None, wenn die Schnittstelle fehlt; ShareError mit Windows-Fehler."""
    try:
        import ctypes
        from ctypes import wintypes
        netapi = ctypes.windll.netapi32
    except Exception:
        return None

    class SHARE_INFO_1(ctypes.Structure):
        _fields_ = [('netname', wintypes.LPWSTR), ('type', wintypes.DWORD), ('remark', wintypes.LPWSTR)]
    buf = ctypes.c_void_p()
    read, total, resume = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
    status = netapi.NetShareEnum('\\\\' + host, 1, ctypes.byref(buf), 0xFFFFFFFF, ctypes.byref(read), ctypes.byref(total),
                                 ctypes.byref(resume))
    if status not in (0, 234):
        raise ShareError(_explain('system error %d' % status))
    try:
        items = ctypes.cast(buf, ctypes.POINTER(SHARE_INFO_1))
        return [(items[i].netname, items[i].type) for i in range(read.value)]
    finally:
        netapi.NetApiBufferFree(buf)


def parse_net_view(text):
    """Freigaben aus „net view \\\\server /all“ (deutsch/englisch): nur Laufwerke, keine mit $."""
    out, started = [], False
    for line in str(text or '').splitlines():
        if re.match(r'^\s*-{5,}', line):
            started = True
            continue
        if not started or not line.strip():
            continue
        m = re.match(r'^(.+?)\s{2,}(Disk|Platte|Datenträger|Print|Drucker|IPC)\b', line.rstrip())
        if not m:
            continue
        name = m.group(1).strip()
        if m.group(2) in ('Disk', 'Platte', 'Datenträger') and not name.endswith('$') and name not in out:
            out.append(name)
    return out[:MAX_SHARES]


def _win_guest(host, runner):
    """Gast: anonyme Sitzung zum Server (leeres Passwort ist kein Geheimnis)."""
    _run(['net', 'use', unc_path(host, 'IPC$'), '', '/user:guest', '/persistent:no'], runner)


def _win_shares(host, guest, runner):
    if guest:
        _win_guest(host, runner)
    found = _win_share_enum(host) if runner is None else None
    if found is not None:
        names = [n for n, t in found if n and (t & STYPE_MASK) == STYPE_DISKTREE and not (t & 0x80000000) and not n.endswith('$')]
        return list(dict.fromkeys(names))[:MAX_SHARES]
    r = _run(['net', 'view', '\\\\' + host, '/all'], runner)
    if r.returncode != 0:
        raise ShareError(_explain(r.stderr or r.stdout, guest))
    return parse_net_view(r.stdout)


def _win_attach(entry, point, runner):
    args = ['net', 'use', point]
    if entry.get('guest'):
        args += ['', '/user:guest']
    r = _run(args + ['/persistent:no'], runner)
    if r.returncode != 0 and not _accessible(point):
        raise ShareError(_explain(r.stderr or r.stdout, bool(entry.get('guest'))))
    return point


# ---------------------------------------------------------------- Linux mit GVfs (0.6.239)
def smb_uri(host, share=''):
    return 'smb://' + ('[%s]' % host if ':' in host else host) + '/' + (_quote(share) if share else '')


def gvfs_path(host, share):
    """Vorgabe des GVfs-Pfads (gio info liefert den echten)."""
    try:
        uid = os.getuid()
    except AttributeError:
        uid = 0
    return '/run/user/%d/gvfs/smb-share:server=%s,share=%s' % (uid, host.lower(), share.lower())


def _secret_args(host, user):
    return list(SECRET_TOOL_ATTRS) + ['server', host, 'user', user]


def _linux_save(host, user, password, runner):
    r = _run(['secret-tool', 'store', '--label', host + ' (MediathekAtlas)'] + _secret_args(host, user), runner, stdin=password)
    if r.returncode != 0:
        raise ShareError('Zugangsdaten konnten nicht im Schlüsselbund des Desktops gespeichert werden (Secret Service, secret-tool)')
    return True


def _linux_password(host, user, runner):
    try:
        r = _run(['secret-tool', 'lookup'] + _secret_args(host, user), runner)
    except ShareError:
        return ''
    return (r.stdout or '').rstrip('\n') if r.returncode == 0 else ''


def _linux_login_input(host, user, runner):
    """Antworten auf die Fragen von gio mount (Benutzer, Domäne, Passwort) – nur über die Standardeingabe."""
    password = _linux_password(host, user, runner)
    if not password:
        raise ShareError('Kein gespeichertes Passwort für %s – bitte erneut mit Benutzer und Passwort anmelden' % host)
    return '%s\n\n%s\n' % (user, password)


def parse_smbclient(text):
    out = []
    for line in str(text or '').splitlines():
        parts = line.split('|')
        if len(parts) >= 2 and parts[0] == 'Disk':
            name = parts[1].strip()
            if name and not name.endswith('$') and name not in out:
                out.append(name)
    return out[:MAX_SHARES]


def _linux_shares(host, user, guest, runner):
    import shutil
    if shutil.which('smbclient') or runner is not None and getattr(runner, 'has_smbclient', False):
        args = ['smbclient', '-g', '-L', '//' + host]
        env = dict(os.environ)
        if guest:
            args.append('-N')
        else:
            args += ['-U', user]
            env['PASSWD'] = _linux_password(host, user, runner)
        r = _run(args, runner, env=env)
        found = parse_smbclient(r.stdout)
        if found or r.returncode == 0:
            return found
        raise ShareError(_explain(r.stderr or r.stdout, guest))
    uri = smb_uri(host)
    mount_args = ['gio', 'mount'] + (['-a'] if guest else []) + [uri]
    _run(mount_args, runner, stdin=None if guest else _linux_login_input(host, user, runner))
    r = _run(['gio', 'list', uri], runner)
    if r.returncode != 0:
        raise ShareError(_explain(r.stderr or r.stdout, guest))
    names = [n.strip().rstrip('/') for n in (r.stdout or '').splitlines()]
    return list(dict.fromkeys(n for n in names if n and not n.endswith('$')))[:MAX_SHARES]


def _linux_attach(entry, point, runner):
    guest = bool(entry.get('guest'))
    uri = smb_uri(entry['host'], entry['share'])
    args = ['gio', 'mount'] + (['-a'] if guest else []) + [uri]
    r = _run(args, runner, stdin=None if guest else _linux_login_input(entry['host'], entry.get('user') or '', runner))
    text = (r.stderr or '') + (r.stdout or '')
    if r.returncode != 0 and 'already mounted' not in text.lower():
        raise ShareError(_explain(text, guest))
    info = _run(['gio', 'info', uri], runner)
    m = re.search(r'(?m)^local path:\s*(.+?)\s*$', info.stdout or '')
    found = m.group(1) if m else point
    if not _accessible(found):
        raise ShareError('Eingebunden, aber der Ordner %s ist nicht lesbar' % found)
    return found


# ---------------------------------------------------------------- NFS (0.6.240, Schritt 3)
NFS_PORT = 2049
NFS_SERVICE = '_nfs._tcp.local'
_EXPORT = re.compile(r'^/[^\x00-\x1f"*?<>|\\]{0,250}$')


def available_nfs(platform=None):
    kind = _os(platform)
    if kind == 'mac':
        return True, ''
    if kind == 'linux':
        return available(platform)
    if kind == 'windows':
        return False, ('NFS unter Windows: die Windows-Funktion „Client für NFS“ einschalten, die Freigabe als Laufwerk verbinden '
                       'und dann den Ordner auswählen – oder die Freigabe per SMB einbinden.')
    return False, available(platform)[1]


def clean_export(path):
    text = str(path or '').strip()
    if text and not text.startswith('/'):
        text = '/' + text
    text = re.sub(r'/{2,}', '/', text).rstrip('/') or '/'
    if not _EXPORT.match(text) or any(p in ('.', '..') for p in text.split('/')):
        raise ShareError('Ungültiger NFS-Export (z. B. /volume1/Filme)')
    return text


def nfs_uri(host, export):
    import urllib.parse
    return 'nfs://' + ('[%s]' % host if ':' in host else host) + urllib.parse.quote(export, safe='/')


def parse_showmount(text):
    """Exporte aus ``showmount -e``: erste Spalte jeder Zeile nach der Kopfzeile."""
    out = []
    for line in str(text or '').splitlines():
        if not line.startswith('/'):
            continue
        m = re.match(r'^(/\S*(?:\s\S+)*?)\s{2,}\S', line.rstrip()) or re.match(r'^(/\S*)', line)
        name = m.group(1).strip()
        if name not in out:
            out.append(name)
    return out[:MAX_SHARES]


def exports(host, runner=None):
    """NFS-Exporte des Servers; leer, wenn showmount fehlt oder der Server sie nicht nennt (dann Pfad eintippen)."""
    ok, why = available_nfs()
    if not ok:
        raise ShareError(why)
    host = clean_host(host)
    _check_reachable(host, NFS_PORT)
    try:
        r = _run(['showmount', '-e', host], runner)
    except ShareError:
        return []
    if r.returncode != 0:
        t = (r.stderr or r.stdout or '').lower()
        if 'program not registered' in t or 'rpc' in t or 'timed out' in t:
            return []
        raise ShareError(_explain(r.stderr or r.stdout))
    return parse_showmount(r.stdout)


def _nfs_point_for(root, host, export):
    if _os() == 'linux':
        return '/run/user/%d/gvfs/nfs:host=%s,prefix=%s' % (os.getuid() if hasattr(os, 'getuid') else 0, host.lower(),
                                                              export.replace('/', '%2F'))
    return mountpoint_for(root, host, export.strip('/') or 'root')


def parse_mount_table(text, host, export):
    """macOS ``mount``: Einhängepunkt von „host:/export on /Volumes/X (nfs, …)“."""
    for line in str(text or '').splitlines():
        m = re.match(r'^(\S+?):(/\S*) on (.+?) \(nfs\b', line)
        if m and m.group(1).casefold() == host.casefold() and m.group(2).rstrip('/') == export.rstrip('/'):
            return m.group(3)
    return None


def _nfs_attach(entry, point, runner):
    kind = _os()
    host, export = entry['host'], entry['share']
    state = mounted(point) if kind == 'mac' else _accessible(point)
    if state:
        return point
    if state is None:
        raise ShareError('Die Verbindung hängt – der Server antwortet nicht')
    _check_reachable(host, NFS_PORT)
    if kind == 'linux':
        uri = nfs_uri(host, export)
        r = _run(['gio', 'mount', uri], runner)
        text = (r.stderr or '') + (r.stdout or '')
        if r.returncode != 0 and 'already mounted' not in text.lower():
            raise ShareError(_explain_nfs(text))
        info = _run(['gio', 'info', uri], runner)
        m = re.search(r'(?m)^local path:\s*(.+?)\s*$', info.stdout or '')
        found = m.group(1) if m else point
        if not _accessible(found):
            raise ShareError('Eingebunden, aber der Ordner %s ist nicht lesbar' % found)
        return found
    # macOS: zuerst unsichtbar im eigenen Ordner, sonst Finder-Weg unter /Volumes
    point = Path(point)
    try:
        point.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ShareError('Einhängeordner nicht anlegbar: %s' % e)
    # 0.6.241 (Koordinator zu 0.6.240): nicht schreibgeschützt – wie bei SMB entscheiden die Rechte am Server; MediathekAtlas schreibt
    # ins Archiv nur auf Klick (NFO berichtigen/anlegen)
    r = _run(['mount_nfs', '-o', 'nobrowse,soft,intr', '%s:%s' % (host, export), str(point)], runner)
    if r.returncode == 0 or mounted(point):
        return point
    first = (r.stderr or '') + (r.stdout or '')
    script = 'mount volume "%s"' % nfs_uri(host, export).replace('"', '')
    r2 = _run(['osascript', '-e', script], runner, timeout=60)
    table = _run(['mount'], runner)
    found = parse_mount_table(table.stdout, host, export)
    if found:
        try:
            point.rmdir()
        except OSError:
            pass
        return found
    raise ShareError(_explain_nfs(first + '\n' + (r2.stderr or '')))


def _explain_nfs(text):
    t = str(text or '').lower()
    if 'permission denied' in t or 'access denied' in t or 'not permitted' in t:
        return ('Der NFS-Server lässt diesen Rechner nicht zu – am Server die Freigabe für die Adresse dieses Rechners erlauben '
                '(Synology: „Verbindungen von nicht privilegierten Ports zulassen“)')
    if 'no such file' in t or 'not found' in t or 'not exported' in t:
        return 'Diesen Export gibt es auf dem Server nicht'
    return _explain(text)


def _event(name, **fields):
    try:
        import diagnostics
        diagnostics.event(name, **fields)
    except Exception:
        pass
