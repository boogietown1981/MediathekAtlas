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
Einhängeordner. Nur SMB 2/3 (macOS spricht SMB1 nicht mehr an); NFS, Windows und Linux folgen in Schritt 2/3 –
dort meldet ``available()`` den Grund.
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


class ShareError(ValueError):
    """Verständliche Meldung für die Oberfläche."""


def available(platform=None):
    """(geht, Grund) – Schritt 1 nur auf dem Mac."""
    platform = platform or sys.platform
    if platform == 'darwin':
        return True, ''
    if platform.startswith('linux'):
        return False, ('Auf diesem System bitte die Freigabe wie gewohnt einbinden (NAS: Freigaben liegen meist schon lokal, '
                       'z. B. /volume1/…) und dann den Ordner auswählen. Einbinden aus MediathekAtlas folgt für Linux.')
    return False, 'Einbinden aus MediathekAtlas folgt für Windows; bis dahin die Freigabe als Laufwerk verbinden und den Ordner auswählen.'


def _run(args, runner=None, timeout=COMMAND_TIMEOUT, stdin=None):
    runner = runner or subprocess.run
    try:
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


def discover(seconds=DISCOVER_SECONDS, popen=subprocess.Popen, platform=None):
    """[{name, host, port}] der SMB-Server im lokalen Netz (Bonjour)."""
    ok, _ = available(platform)
    if not ok:
        return []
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
    line = _keychain_line(['add-internet-password', '-U', '-a', user, '-s', host, '-r', KEYCHAIN_PROTOCOL,
                           '-l', host + ' (MediathekAtlas)', '-T', '/sbin/mount_smbfs', '-T', '/usr/bin/smbutil',
                           '-w', password])
    r = _run(['security', '-i'], runner, stdin=line + 'quit\n')
    if r.returncode != 0 or 'error' in (r.stderr or '').lower():
        raise ShareError('Zugangsdaten konnten nicht im Schlüsselbund gespeichert werden')
    return True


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


def resolve_addr(host, timeout=None):
    """Erste Adresse des Namens; '' = Name unbekannt, None = keine Antwort in der Zeit (Hilfsfaden – ein hängendes
    mDNS hält die Oberfläche nicht auf)."""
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


def _check_reachable(host):
    _REASON.pop(host, None)
    if reachable(host):
        return
    reason = _REASON.pop(host, None)
    # ein Name ohne Antwort (mDNS gibt auf) ist für den Nutzer ebenso „nicht gefunden“
    if reason == 'name' or (reason is None and not resolves(host)):
        raise ShareError('Servername „%s“ nicht gefunden – Schreibweise prüfen oder die IP-Adresse des Servers eingeben' % host)
    raise ShareError('Server nicht erreichbar (keine Antwort auf Port 445 innerhalb von %d s)' % REACH_SECONDS)


def shares(host, user='', guest=False, runner=None):
    host, user = clean_host(host), clean_user(user)
    _check_reachable(host)
    r = _run(['smbutil', 'view', '-N'] + (['-G'] if guest else []) + [_url(host, user=user, guest=guest)], runner)
    if r.returncode != 0:
        raise ShareError(_explain(r.stderr or r.stdout, guest))
    return parse_view(r.stdout)


def _explain(text, guest=False):
    t = str(text or '').lower()
    if 'authentication' in t or 'auth' in t or 'permission' in t or 'password' in t:
        # 0.6.215 (BEFUND-06214 A1): beim Gast-Zugang gibt es weder Benutzer noch Passwort
        if guest:
            return 'Dieser Server erlaubt keinen Gast-Zugang – bitte mit Benutzer und Passwort anmelden'
        return 'Anmeldung abgelehnt – Benutzername oder Passwort prüfen'
    if 'no route' in t or 'timed out' in t or 'not resolve' in t or 'unknown host' in t or 'host is down' in t:
        return 'Server nicht erreichbar'
    if 'no such file' in t or 'not found' in t:
        return 'Diese Freigabe gibt es auf dem Server nicht'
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


def mount(root, host, share, user='', guest=False, runner=None, now=None):
    """Freigabe einbinden und merken; gibt den Eintrag zurück (``mountpoint`` = Archivordner)."""
    ok, why = available()
    if not ok:
        raise ShareError(why)
    host, share, user = clean_host(host), clean_share(share), clean_user(user)
    if not guest and not user:
        raise ShareError('Benutzername angeben – oder „Als Gast“ wählen')
    point = mountpoint_for(root, host, share)
    with _LOCK:
        items = load(root)
        entry = next((s for s in items if s['host'].casefold() == host.casefold() and s['share'] == share), None)
        if entry is None:
            entry = {'id': '%s/%s' % (host, share), 'host': host, 'share': share, 'user': user, 'guest': bool(guest),
                     'mountpoint': str(point), 'added': int(now or time.time())}
            items.append(entry)
        else:
            entry.update(user=user, guest=bool(guest))
            point = Path(entry['mountpoint'])
        _attach(entry, point, runner)
        _save(root, items)
    _event('netshare_mounted', host=host, share=share, guest=bool(guest))
    return dict(entry, mounted=True)


def _attach(entry, point, runner):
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
    r = _run(['mount_smbfs', '-N', '-o', 'nobrowse', url, str(point)], runner)
    if r.returncode != 0 and not mounted(point):
        raise ShareError(_explain(r.stderr or r.stdout, bool(entry.get('guest'))))


def unmount(entry, runner=None):
    point = entry.get('mountpoint')
    if not point or mounted(point) is False:
        return False
    r = _run(['umount', str(point)], runner)
    if r.returncode != 0:
        r = _run(['diskutil', 'unmount', str(point)], runner)
    return r.returncode == 0


def remove(root, share_id, runner=None):
    """Freigabe trennen und vergessen; gibt den Einhängeordner zurück (zum Austragen aus den Archivordnern)."""
    with _LOCK:
        items = load(root)
        entry = next((s for s in items if s.get('id') == share_id), None)
        if entry is None:
            raise ShareError('Diese Freigabe ist nicht eingetragen')
        unmount(entry, runner)
        try:
            Path(entry['mountpoint']).rmdir()      # nur der leere Einhängeordner, nie Inhalte
        except OSError:
            pass
        _save(root, [s for s in items if s is not entry])
    _event('netshare_removed', host=entry['host'], share=entry['share'])
    return entry['mountpoint']


def ensure(root, runner=None):
    """Vor dem Einlesen/beim Start: fehlende Freigaben wieder einbinden. Gibt {id: Zustand} zurück; wirft nie."""
    out = {}
    if not available()[0]:
        return out
    try:
        items = load(root)
    except Exception:
        return out
    for entry in items:
        point = Path(entry['mountpoint'])
        state = mounted(point)
        if state:
            out[entry['id']] = 'eingebunden'
            continue
        if state is None:
            out[entry['id']] = 'hängt – Server antwortet nicht'
            continue
        try:
            with _LOCK:
                _attach(entry, point, runner)
            out[entry['id']] = 'wieder eingebunden'
        except ShareError as e:
            out[entry['id']] = str(e)
    again = [k for k, v in out.items() if v == 'wieder eingebunden']
    failed = {k: v for k, v in out.items() if v not in ('eingebunden', 'wieder eingebunden')}
    if again or failed:
        _event('netshare_ensure', remounted=len(again), failed=len(failed), reasons=sorted(set(failed.values()))[:3])
    return out


def state(root):
    ok, why = available()
    items = []
    for s in load(root):
        state = mounted(s['mountpoint'])
        items.append({**s, 'mounted': bool(state), 'hanging': state is None})
    return {'available': ok, 'reason': why, 'shares': items}


def _event(name, **fields):
    try:
        import diagnostics
        diagnostics.event(name, **fields)
    except Exception:
        pass
