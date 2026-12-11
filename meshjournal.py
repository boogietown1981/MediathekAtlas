"""Shared recognition results between MediathekAtlas instances via a synced folder.

Each instance writes only below nodes/<node-id>/ and reads the other node
directories. No file is ever written by two devices, so MeshSync (or any other
folder sync) never produces conflict copies. The SQLite catalog stays local.

Segments are appended as events-NNNNNN.jsonl.partial (skipped by MeshSync) and
published by an atomic rename. Published segments are immutable.
"""
import gzip
import hmac
import hashlib, json, math, os, platform, re, secrets, shutil, subprocess, sys, threading, time
from pathlib import Path

FORMAT = 'mediathekatlas-events-v1'
FORMAT_FILE = 'mediathekatlas-sync.json'
MESHSYNC_MARKER = '.meshsync-folder'
PARTS = 256
STALE = 900                 # a node without heartbeat for 15 min loses its partitions
SEGMENT_BYTES = 2 * 1024 * 1024
STAGED_GZ_BYTES = 8 * 1024 * 1024   # 0.6.56: compressed + staged: open segment grows locally, ~1 MB .gz in the shared folder
SEGMENT_AGE = 300           # bounded file count for MeshSync: at most 288 segments per node and day
MAX_LINE = 256 * 1024
READ_LIMIT = 5000           # events per import round, keeps weak NAS responsive
HEARTBEAT = 300
RECEIPT = 'archive.receipt'   # 0.5.95: signed proof of an Archive.org copy (archive_receipts); older versions skip the unknown type
EPISODE = 'episode.result'    # 0.6.56: "no episode found until …" from another system; older versions skip the unknown type
GENRE = 'genre.result'        # 0.6.387: Genre-Nachtrag des Leitgeräts (TMDB, Wikidata, fernsehserien.de, ARD); ältere Versionen überspringen ihn
TYPES = ('match.result', 'match.manual', 'download.claim', 'download.done', 'download.release', RECEIPT, EPISODE, GENRE)
LEAD_FRESH = 24 * 3600       # 0.6.387: Leitgerät/rechnendes Gerät gilt so lange nach seinem letzten Lebenszeichen
GENRE_ITEMS = 50
QUIET = 30 * 86400            # 0.6.386: ein Knoten ohne Lebenszeichen seit 30 Tagen hält die Verschlüsselung nicht mehr auf
GAP_WAIT = 6 * 3600           # 0.6.56: a missing earlier segment (still syncing) holds back later ones this long
ICLOUD_SUFFIX = '.icloud'     # evicted iCloud Drive file on macOS ≤ 13: ".<name>.icloud"
DOWNLOAD_TYPES = TYPES[2:5]
CLAIM_SECONDS = 7200          # a claim expires unless renewed, so a crashed node never blocks a title for long
CLAIM_RENEW = 1800
_HEX64 = re.compile(r'^[0-9a-f]{64}$')
RANK = {'manual': 4, 'matched': 3, 'identified': 2, 'review': 1}
_NODE = re.compile(r'^[0-9a-f]{32}$')
_SEGMENT = re.compile(r'^events-(\d{6})\.jsonl(\.gz)?$')   # 0.6.56: .gz once every node reads it (shares "gzip")
_EVICTED = re.compile(r'^\.(events-(\d{6})\.jsonl(?:\.gz)?|node\.json)\.icloud$')
_fetch_requested = {}


def host_id(salt=''):
    """Fingerprint of this computer (0.6.56), keyed with a random value of this catalogue.

    Used only to notice a data folder that was copied to a second computer: both copies would
    otherwise write under the same node ID. Not reversible to the computer name."""
    return hashlib.sha256(('mediathekatlas-host|%s|%s' % (salt, platform.node().lower().removesuffix('.local'))).encode()).hexdigest()[:16]


def default_name(salt=''):
    """Neutral device name for node.json when the user has not chosen one (no computer or user name)."""
    kind = 'Mac' if sys.platform == 'darwin' else 'Windows-PC' if sys.platform.startswith('win') else 'System'
    return '%s %s' % (kind, host_id(salt)[:4].upper())


def segment_path(directory, number):
    """Published segment file (plain or compressed) or None."""
    for name in ('events-%06d.jsonl' % number, 'events-%06d.jsonl.gz' % number):
        p = Path(directory) / name
        if p.is_file(): return p
    return None


# 0.6.385 (Björn 11.12.2026, Variante A): Ereignisdateien mit einem gemeinsamen Verbund-Schlüssel verschlüsseln, damit der
# Cloud-Anbieter (iCloud, OneDrive, …) nur unlesbare Dateien sieht. Nur Python-Standardbibliothek (auch alte NAS):
# Schlüsselstrom SHAKE-256(Schlüssel ‖ Nonce), Echtheit HMAC-SHA256 über Kopf, Nonce und Geheimtext (encrypt-then-MAC).
SEALED = b'MAENC1\n'
SECRET_PREFIX = 'MAV1-'
_SECRETS = {}                 # Fingerabdruck → Schlüssel; gesetzt vom Dienst (set_secrets), gelesen von segment_lines


class Locked(OSError):
    """Verschlüsselte Datei, zu der hier kein (passender) Verbund-Schlüssel eingetragen ist."""


def parse_secret(text):
    """Verbund-Schlüssel aus dem angezeigten Code (MAV1-…, 64 Hex-Zeichen, Bindestriche/Leerzeichen egal) oder None."""
    t = re.sub(r'[\s-]', '', str(text or '')).lower()
    if t.startswith(SECRET_PREFIX.lower().rstrip('-')): t = t[len(SECRET_PREFIX) - 1:]
    return bytes.fromhex(t) if re.fullmatch(r'[0-9a-f]{64}', t) else None


def show_secret(key):
    h = key.hex().upper()
    return SECRET_PREFIX + '-'.join(h[i:i + 8] for i in range(0, 64, 8))


def new_secret():
    return secrets.token_bytes(32)


def _derive(key, label):
    return hmac.new(key, b'mediathekatlas-verbund:' + label, hashlib.sha256).digest()


def fingerprint(key):
    """Kurze öffentliche Kennung des Schlüssels (verrät ihn nicht), steht als enc:<fp> in node.json."""
    return _derive(key, b'id')[:8].hex()


def _xor(data, stream):
    n = len(data)
    return (int.from_bytes(data, 'big') ^ int.from_bytes(stream, 'big')).to_bytes(n, 'big') if n else b''


def seal(key, data):
    fp = bytes.fromhex(fingerprint(key)); nonce = secrets.token_bytes(16)
    body = _xor(data, hashlib.shake_256(_derive(key, b'enc') + nonce).digest(len(data)))
    head = SEALED + fp + nonce
    return head + body + hmac.new(_derive(key, b'mac'), head + body, hashlib.sha256).digest()


def unseal(data, keys=None):
    """Klartext einer verschlüsselten Datei; Locked ohne passenden Schlüssel, ValueError bei verfälschtem Inhalt."""
    if len(data) < len(SEALED) + 8 + 16 + 32: raise ValueError('Verschlüsselte Datei unvollständig')
    fp = data[len(SEALED):len(SEALED) + 8].hex(); key = (_SECRETS if keys is None else keys).get(fp)
    if key is None: raise Locked('Verbund-Schlüssel fehlt')
    head, body, tag = data[:len(SEALED) + 24], data[len(SEALED) + 24:-32], data[-32:]
    if not hmac.compare_digest(tag, hmac.new(_derive(key, b'mac'), head + body, hashlib.sha256).digest()):
        raise ValueError('Verschlüsselte Datei verfälscht')
    return _xor(body, hashlib.shake_256(_derive(key, b'enc') + head[-16:]).digest(len(body)))


def set_secrets(keys):
    """Schlüssel, mit denen dieses System lesen kann (der eigene, bei einem Wechsel auch der vorige)."""
    _SECRETS.clear(); _SECRETS.update({fingerprint(k): k for k in keys if k})


def segment_lines(path):
    data = path.read_bytes()
    if data.startswith(SEALED): data = unseal(data)
    if path.name.endswith('.gz'):
        with gzip.GzipFile(fileobj=__import__('io').BytesIO(data)) as f: data = f.read(64 * 1024 * 1024)
    return data.splitlines()


SF_DATALESS = 0x40000000      # macOS: content lives only in iCloud ("Download entfernen"), same file name
FETCH_TIMEOUT = 20            # 0.6.61: longest wait for macOS to fetch an evicted file in one round
_fetching = {}                # str(path) -> (thread, result box); a fetch keeps running across rounds


def dataless(path):
    """0.6.61: evicted iCloud file of macOS 14+ – no ".icloud" placeholder, the file keeps its name and
    size but has no local content (SF_DATALESS). Reading it makes macOS download it, which can take long."""
    try: st = os.stat(path)
    except OSError: return False
    return bool(getattr(st, 'st_flags', 0) & SF_DATALESS)


def fetch_lines(path, timeout=None):
    """segment_lines with a time limit. A plain local file is read directly. An evicted (dataless) one is
    read in a helper thread: macOS downloads it on that read; if this takes longer than the limit,
    TimeoutError is raised and the next round waits for the same thread instead of starting a second one."""
    if not dataless(path) and str(path) not in _fetching: return segment_lines(path)
    key = str(path); entry = _fetching.get(key)
    if entry is None:
        request_download(path)
        box = {}
        def run():
            try: box['rows'] = segment_lines(path)
            except BaseException as e: box['error'] = e
        t = threading.Thread(target=run, daemon=True, name='mesh-fetch'); t.start()
        entry = _fetching[key] = (t, box)
    t, box = entry
    t.join(FETCH_TIMEOUT if timeout is None else timeout)
    if t.is_alive(): raise TimeoutError('iCloud lädt die Datei noch')
    _fetching.pop(key, None)
    if 'error' in box: raise box['error']
    return box['rows']


def request_download(path):
    """Ask iCloud Drive to download an evicted file (no-op elsewhere, at most every 10 min per file)."""
    key = str(path)
    if sys.platform != 'darwin' or time.monotonic() - _fetch_requested.get(key, -1e9) < 600: return False
    _fetch_requested[key] = time.monotonic()
    tool = shutil.which('brctl')
    if not tool: return False
    try: subprocess.Popen([tool, 'download', key], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError: return False
    return True


def evicted(directory):
    """Names of evicted iCloud placeholders in a node directory -> {'segments': {n}, 'node': bool}."""
    out = {'segments': set(), 'node': False}
    try: names = os.listdir(directory)
    except OSError: return out
    for name in names:
        m = _EVICTED.match(name)
        if not m: continue
        request_download(Path(directory) / name)
        if m.group(2): out['segments'].add(int(m.group(2)))
        else: out['node'] = True
    return out


class MeshError(ValueError):
    """Sync folder missing, offline or not prepared."""


def new_node_id():
    return secrets.token_hex(16)


def _write_atomic(path, data):
    temp = path.with_name(path.name + '.' + secrets.token_hex(4) + '.partial')
    with temp.open('xb') as f:
        f.write(data); f.flush(); os.fsync(f.fileno())
    os.replace(temp, path)


def check_folder(path, create=False):
    """Validate the sync folder. Never creates the folder itself: a missing
    mount must not turn into an empty local directory that then gets synced."""
    text = str(path or '').strip()
    if not text: raise MeshError('Kein Verbundordner angegeben')
    p = Path(text).expanduser()
    if not p.is_absolute(): raise MeshError('Bitte einen absoluten Pfad für den Verbundordner angeben')
    if p.is_symlink(): raise MeshError('Der Verbundordner darf kein symbolischer Link sein')
    if not p.is_dir(): raise MeshError('Verbundordner fehlt oder Laufwerk ist nicht verbunden')
    if not os.access(p, os.R_OK | os.W_OK | os.X_OK): raise MeshError('Keine Schreibrechte im Verbundordner')
    info = p / FORMAT_FILE
    if info.is_file():
        try: fmt = json.loads(info.read_text(encoding='utf-8')).get('format', '')
        except (OSError, ValueError, AttributeError): raise MeshError('Formatdatei im Verbundordner ist beschädigt')
        if fmt.rsplit('-v', 1)[-1] != FORMAT.rsplit('-v', 1)[-1]:
            raise MeshError('Verbundordner nutzt ein anderes Format (%s)' % str(fmt)[:60])
    elif (p / MESHSYNC_MARKER).is_file() or create:
        _write_atomic(info, json.dumps({'format': FORMAT, 'created': int(time.time())}).encode())
    else:
        raise MeshError('Ordner ist kein MeshSync-Ordner. Ordner zuerst in MeshSync verbinden oder ausdrücklich als Verbundordner einrichten.')
    (p / 'nodes').mkdir(exist_ok=True)
    return p.resolve()


CLOUD_SUBFOLDER = 'MediathekAtlas-Verbund'


def cloud_folders(home=None):
    """Synced cloud folders on this computer that can carry the Verbund (0.6.56).

    Every computer of the same person sees the same folder, so the Verbund needs no network
    share and no open port; computers that are off catch up when they come back."""
    home = Path(home or Path.home())
    found = []
    def add(label, base):
        try:
            if base.is_dir() and not base.is_symlink() and os.access(base, os.W_OK | os.X_OK):
                path = base / CLOUD_SUBFOLDER
                if all(f['path'] != str(path) for f in found): found.append({'id': 'cloud%d' % len(found), 'label': label, 'path': str(path), 'exists': path.is_dir()})
        except OSError: pass
    add('iCloud Drive', home / 'Library' / 'Mobile Documents' / 'com~apple~CloudDocs')
    add('iCloud Drive', home / 'iCloudDrive')                     # iCloud für Windows
    storage = home / 'Library' / 'CloudStorage'                   # macOS File Provider (Dropbox, OneDrive, Google Drive, Synology Drive)
    try: providers = sorted(storage.iterdir()) if storage.is_dir() else []
    except OSError: providers = []
    for d in providers:
        name = d.name
        if name.startswith('GoogleDrive-'):
            for sub in ('My Drive', 'Meine Ablage'): add('Google Drive', d / sub)
        elif name.startswith('OneDrive'): add('OneDrive', d)
        elif name.startswith('Dropbox'): add('Dropbox', d)
        elif name.startswith('SynologyDrive'): add('Synology Drive', d)
    for label, name in (('Dropbox', 'Dropbox'), ('OneDrive', 'OneDrive'), ('Synology Drive', 'SynologyDrive')):
        add(label, home / name)
    return found


def partition(work_id):
    head = str(work_id)[:2]
    if re.fullmatch(r'[0-9a-f]{2}', head): return int(head, 16)
    return hashlib.sha256(str(work_id).encode()).digest()[0]


def _rate(value):
    try: n = float(value)
    except (TypeError, ValueError): return 0.0
    return min(1e6, max(0.0, n)) if math.isfinite(n) else 0.0


def owners(members):
    """Partition owners, same method as MeshSync hubwork.owners(): at least one
    partition per participant, the remainder by measured rate."""
    ids = sorted(members)[:64]
    if not ids: return []
    measured = sorted(_rate(members[i]) for i in ids if _rate(members[i]) > 0)
    initial = measured[len(measured) // 2] if measured else 1.0
    weights = {i: max(initial / 16, _rate(members[i]) or initial) for i in ids}
    total = sum(weights.values()); remaining = PARTS - len(ids)
    quota = {i: 1 + int(remaining * weights[i] / total) for i in ids}
    for i in sorted(ids, key=lambda i: (-(remaining * weights[i] / total % 1), i))[:PARTS - sum(quota.values())]: quota[i] += 1
    return [i for i in ids for _ in range(quota[i])]


TIER = {4: 2, 3: 1, 2: 1, 1: 0}   # 0.6.385: manuell > automatisch erkannt (bestätigt/erkannt) > „nichts gefunden“ (review)


def rules_number(text):
    """0.6.385: Regel-Stand eines Ergebnisses = App-Version, die es berechnet hat ('0.6.385' → 6385); 0 = unbekannt
    (Ereignisse älterer Versionen tragen keinen)."""
    m = re.fullmatch(r'(\d{1,2})\.(\d{1,3})\.(\d{1,4})', str(text or '').strip())
    return int(m.group(1)) * 10 ** 7 + int(m.group(2)) * 10 ** 4 + int(m.group(3)) if m else 0


def order(rank, providers, hlc, node, rules=None):
    """Total order of competing results; every node converges to the maximum.

    0.6.385: innerhalb derselben Stufe (manuell / automatisch / review) gewinnt der neuere Regel-Stand vor Rang, Anbieterzahl
    und Zeit – ein Gerät mit alter Version überstimmt kein Ergebnis einer neueren mehr, und eine Neu-Suche nach neuen Regeln
    ersetzt ein altes „bestätigt“. Die erste Stelle bleibt eine Zahl (Spalte mesh_results.rank)."""
    rank = int(rank)
    return (TIER.get(rank, 0) * 10 ** 10 + rules_number(rules) * 10 + rank, len(providers or []), int(hlc), str(node))


def stored_order(row):
    """Reihenfolge einer gespeicherten Zeile (rank, providers, hlc, node); Zeilen vor 0.6.385 trugen nur den Rang 1–4."""
    rank, providers, hlc, node = row
    rank = int(rank or 0)
    if rank < 10: rank = TIER.get(rank, 0) * 10 ** 10 + rank
    return (rank, int(providers or 0), int(hlc or 0), str(node or ''))


def quiet(info, now=None):
    """0.6.386 (BEFUND-06385 H1): Knoten ohne node.json oder ohne Lebenszeichen seit QUIET – ein alter, nicht mehr genutzter
    Knotenordner im Verbundordner verhinderte sonst die Verschlüsselung dauerhaft."""
    now = time.time() if now is None else now
    try: return not isinstance(info, dict) or now - float(info.get('time') or 0) > QUIET
    except (TypeError, ValueError): return True


def event_rules(event):
    return rules_number((event.get('data') or {}).get('rules')) if isinstance(event, dict) else 0


def _plain(value, depth=0):
    if value is None or isinstance(value, (bool, int, float)): return not isinstance(value, float) or math.isfinite(value)
    if isinstance(value, str): return len(value) <= 20000
    if depth > 6: return False
    if isinstance(value, list): return len(value) <= 200 and all(_plain(v, depth + 1) for v in value)
    if isinstance(value, dict): return len(value) <= 200 and all(isinstance(k, str) and len(k) <= 64 and _plain(v, depth + 1) for k, v in value.items())
    return False


def clean_meta(meta):
    """Remote metadata is data only: plain JSON, known kinds, bounded size."""
    if not isinstance(meta, dict) or not _plain(meta): return None
    if meta.get('kind') not in ('movie', 'series', 'unknown', 'other') or not isinstance(meta.get('title'), str) or not meta['title'].strip(): return None
    for key in ('year', 'season', 'episode'):
        if meta.get(key) is not None and (isinstance(meta[key], bool) or not isinstance(meta[key], int)): return None
    return dict(meta)


# 0.6.56 (Mac check 20.11.2026: 6.4 KB per result, 1.6 GB per device): only what another system needs to take
# over the decision. Display data (descriptions, credits, ratings, artwork) stays local; the receiver keeps its
# own offer data and fetches the rest with its own enrichment. Older receivers accept the slim form as well.
SHARE_FIELDS = ('title', 'kind', 'year', 'provider', 'reference_id', 'imdb_id', 'imdb_series_id', 'season', 'episode',
                'episode_title', 'episode_reference_id', 'episode_verified', 'episode_match', 'genres', 'genre_source',
                'reference_runtime_seconds', 'state', 'video_role', 'video_role_needs_review', 'format_grouping',
                'deferred_providers', 'sender_provider', 'sender_page_id', 'sender_item_verified',
                'fs_path', 'fs_episode', 'episode_list_ref', 'db_episode')   # 0.6.388: Folgen des Leitgeräts mit Rücknahme-Angaben
SUGGESTION_FIELDS = ('provider', 'reference_id', 'kind', 'title', 'year', 'similarity', 'imdb_id')
SHARE_TEXT = 300
SUGGESTIONS_SHARED = 3


def _short(value):
    if isinstance(value, str): return value[:SHARE_TEXT]
    if isinstance(value, list): return [_short(v) for v in value[:20]]
    return value


def share_meta(meta, outcome):
    """Slim copy of a result's metadata for the journal (a few hundred bytes)."""
    out = {k: _short(meta[k]) for k in SHARE_FIELDS if meta.get(k) not in (None, '', [], {})}
    if outcome == 'review' and isinstance(meta.get('suggestions'), list):
        out['suggestions'] = [{k: _short(c[k]) for k in SUGGESTION_FIELDS if isinstance(c, dict) and c.get(k) not in (None, '')}
                              for c in meta['suggestions'][:SUGGESTIONS_SHARED] if isinstance(c, dict)]
    return out


def episode_meta(meta):
    """A confirmed single episode (season/episode or a dated IMDb episode), not just the series."""
    return bool(meta.get('episode_verified')) and (isinstance(meta.get('episode'), int) or bool(meta.get('episode_match')))


def safe_relative(text):
    """Relative POSIX path inside a sync folder, or None."""
    if not isinstance(text, str) or not 0 < len(text) <= 1024 or '\\' in text or text.startswith('/'): return None
    parts = text.split('/')
    if any(p in ('', '.', '..') or any(ord(ch) < 32 for ch in p) for p in parts): return None
    return text


def valid_download(kind, d):
    if not isinstance(d.get('key'), str) or not 0 < len(d['key']) <= 64: return False
    works = d.get('works', [])
    if not isinstance(works, list) or len(works) > 8 or not all(isinstance(w, str) and 0 < len(w) <= 64 for w in works): return False
    if not isinstance(d.get('title', ''), str) or len(d.get('title', '')) > 300: return False
    if kind == 'download.claim': return isinstance(d.get('until'), int) and not isinstance(d['until'], bool)
    if kind == 'download.done':
        if d.get('path') is not None and safe_relative(d['path']) is None: return False
        if d.get('sha256') is not None and not (isinstance(d['sha256'], str) and _HEX64.match(d['sha256'])): return False
        return isinstance(d.get('size'), int) and not isinstance(d['size'], bool) and d['size'] >= 0
    return True


def sync_root(path):
    """Nearest enclosing MeshSync folder (directory with a marker), or None."""
    try: p = Path(path).expanduser().resolve()
    except (OSError, RuntimeError): return None
    for d in (p, *p.parents):
        marker = d / MESHSYNC_MARKER
        try:
            if marker.is_file() and not marker.is_symlink(): return d
        except OSError: return None
    return None


def valid_episode(d):
    works = d.get('works')
    if not isinstance(works, list) or not 0 < len(works) <= 8 or not all(isinstance(w, str) and 0 < len(w) <= 64 for w in works): return False
    if d.get('outcome') != 'unresolved' or not isinstance(d.get('sender', False), bool): return False
    for key in ('until', 'archive'):
        if not isinstance(d.get(key), int) or isinstance(d[key], bool) or d[key] < 0: return False
    return d.get('dest') is None or (isinstance(d['dest'], str) and len(d['dest']) <= 64)


def valid_genre(d):
    items = d.get('items')
    if not isinstance(items, list) or not 0 < len(items) <= GENRE_ITEMS: return False
    for i in items:
        if not isinstance(i, dict) or not isinstance(i.get('work'), str) or not 0 < len(i['work']) <= 64: return False
        g = i.get('genres')
        if not isinstance(g, list) or not 0 < len(g) <= 12 or not all(isinstance(x, str) and 0 < len(x) <= 40 for x in g): return False
        if i.get('source') is not None and (not isinstance(i['source'], str) or len(i['source']) > 40): return False
    return d.get('rules') is None or (isinstance(d['rules'], str) and len(d['rules']) <= 20)


def fresh(info, now=None, limit=LEAD_FRESH):
    now = time.time() if now is None else now
    try: return isinstance(info, dict) and now - float(info.get('time') or 0) <= limit
    except (TypeError, ValueError): return False


def computing(info):
    """Knoten, der als „rechnet mit“ eingestellt ist und erkennt – nur solche halten ein „übernimmt nur“-Gerät vom Rechnen ab
    (zwei „übernimmt nur“-Geräte im Rückfall schalten sich so nicht gegenseitig ab)."""
    return isinstance(info, dict) and info.get('recognizing') is True and info.get('role', 'compute') != 'follow'


def leader(nodes, now=None):
    """0.6.387: Leitgerät für die Tagesläufe (fernsehserien.de, Folgenlisten, Genre-Nachtrag über Netzquellen) = rechnender
    Knoten mit Lebenszeichen in den letzten 24 h und höchstem (Regel-Stand, Anbieterzahl, Knoten); None ohne solchen."""
    best = None
    for nid, info in (nodes or {}).items():
        # rechnet gerade (auch ein „übernimmt nur“-Gerät im Rückfall); „übernimmt nur“ im Normalfall meldet recognizing=False
        if not isinstance(info, dict) or info.get('recognizing') is not True or not fresh(info, now): continue
        key = (rules_number(info.get('rules')), len(info.get('providers') or []), str(nid))
        if best is None or key > best[0]: best = (key, nid)
    return best[1] if best else None


def budget_others(nodes, own, now=None):
    """0.6.388: Summe der Tagesbudgets (node.json „budget“: {Art: {Datum: n}}) der anderen Systeme mit Lebenszeichen in 24 h."""
    out = {}
    for nid, info in (nodes or {}).items():
        if nid == own or not fresh(info, now) or not isinstance(info.get('budget'), dict): continue
        for kind, days in info['budget'].items():
            if not isinstance(days, dict): continue
            for day, n in days.items():
                if isinstance(n, int) and not isinstance(n, bool) and 0 <= n < 10000:
                    out.setdefault(str(kind), {})[str(day)] = out.get(str(kind), {}).get(str(day), 0) + n
    return out


# 0.6.391 (Verbund Stufe 3): Hauptstand – Endstand je Werk im Ordner hauptstand/ neben nodes/ (ältere Versionen lesen nur
# nodes/ und übersehen ihn). Neue oder lange stille Systeme spielen ihn zuerst ein und lesen danach die Ereignisse ab den Cursorn.
SNAPSHOT_DIR = 'hauptstand'
SNAPSHOT_FORMAT = 'mediathekatlas-hauptstand-v1'
_SNAPSHOT = re.compile(r'^([0-9a-f]{32})-(\d{10})\.jsonl\.gz$')


def snapshots(root):
    """Gültig benannte Hauptstand-Dateien, neueste zuerst: [(Zeit, Knoten, Pfad)]."""
    d = Path(root) / SNAPSHOT_DIR
    try: names = os.listdir(d)
    except OSError: return []
    out = []
    for name in names:
        m = _SNAPSHOT.match(name)
        if m: out.append((int(m.group(2)), m.group(1), d / name))
    return sorted(out, reverse=True)


def write_snapshot(root, node, header, lines, secret=None, now=None, tmp_dir=None):
    """Schreibt einen Hauptstand atomar (zuerst lokal bzw. .partial, dann Umbenennung); der Name trägt Knoten und Zeit, zwei
    Leitgeräte überschreiben sich also nie. ``lines``: iterierbare JSON-Objekte. Returns (Pfad, Einträge, Bytes)."""
    now = int(time.time() if now is None else now)
    d = Path(root) / SNAPSHOT_DIR; d.mkdir(exist_ok=True)
    final = d / ('%s-%010d.jsonl.gz' % (node, now))
    tmp = Path(tmp_dir or d) / (final.name + '.partial')
    count = 0
    with gzip.open(tmp, 'wb', compresslevel=6) as f:
        f.write((json.dumps(dict(header, format=SNAPSHOT_FORMAT, node=node, time=now), ensure_ascii=False, separators=(',', ':')) + '\n').encode())
        for obj in lines:
            raw = (json.dumps(obj, ensure_ascii=False, separators=(',', ':')) + '\n').encode()
            if len(raw) <= MAX_LINE: f.write(raw); count += 1
    data = tmp.read_bytes()
    if secret: data = seal(secret, data)
    _write_atomic(final, data)
    if tmp.exists(): tmp.unlink()
    return final, count, len(data)


def read_snapshot(path):
    """(Kopf, Zeilen-Iterator) eines Hauptstands, gestreamt (700.000 Werke ergeben einige 100 MB Text). Locked ohne Schlüssel,
    ValueError bei verfälschter oder fremder Datei."""
    import io
    data = Path(path).read_bytes()
    if data.startswith(SEALED): data = unseal(data)
    f = gzip.GzipFile(fileobj=io.BytesIO(data))
    try: head = json.loads(f.readline() or b'null')
    except (OSError, EOFError, ValueError) as e: raise ValueError('Hauptstand unlesbar') from e
    if not isinstance(head, dict) or head.get('format') != SNAPSHOT_FORMAT: raise ValueError('Kein Hauptstand')
    if not isinstance(head.get('cursors'), dict): raise ValueError('Hauptstand ohne Cursor')
    def rows():
        for raw in f:
            raw = raw.rstrip(b'\n')
            if raw and len(raw) <= MAX_LINE: yield raw
    return head, rows()


PRUNE_AGE = 30 * 86400      # 0.6.393 (Björn 11.12.2026): eigene Segmente erst, wenn ein Hauptstand sie seit 30 Tagen abdeckt
PRUNE_MAX = 200             # höchstens so viele Dateien je Runde
PRUNE_KEEP = 2              # die zwei neuesten lesbaren Hauptstände bleiben immer


def own_segments(directory):
    """[(Nummer, Pfad)] der veröffentlichten eigenen Segmente – nur exakt events-NNNNNN.jsonl(.gz), keine Links, kein .partial."""
    out = []
    try: names = os.listdir(directory)
    except OSError: return out
    for name in names:
        m = _SEGMENT.match(name)
        path = Path(directory) / name
        if m and not path.is_symlink() and path.is_file(): out.append((int(m.group(1)), path))
    return sorted(out)


def prune_plan(root, node, nodes, head_of, now=None, limit=PRUNE_MAX):
    """Was dieses System löschen darf: {'segments': [Pfad], 'snapshots': [Pfad], 'bytes': n, 'blocked': Grund oder None}.

    Gelöscht wird nur Eigenes. Ein Segment nur, wenn (a) jeder lesbare Hauptstand ab dem jüngsten, der mindestens PRUNE_AGE
    alt ist (Zeit aus dem Dateinamen, nicht mtime), es über seinen Cursor abdeckt und (b) jeder nicht stille Knoten im Ordner es
    laut node.json ('read') gelesen hat – fehlt die Angabe oder ist node.json unlesbar, wird nichts gelöscht. Das jüngste
    eigene Segment bleibt immer. head_of(Pfad) liefert den Kopf eines Hauptstands oder None (nicht lesbar)."""
    now = time.time() if now is None else now
    root = Path(root); plan = {'segments': [], 'snapshots': [], 'bytes': 0, 'blocked': None}
    readable = [(at, nid, path, head) for at, nid, path in snapshots(root) for head in [head_of(path)] if head is not None]
    ref = next((i for i, (at, _, _, _) in enumerate(readable) if at <= now - PRUNE_AGE), None)
    if ref is None:
        plan['blocked'] = 'no_snapshot'; return plan
    cover = None
    for at, nid, path, head in readable[:ref + 1]:
        cur = (head.get('cursors') or {}).get(node)
        try: n = int(cur[0])
        except (TypeError, ValueError, IndexError):
            plan['blocked'] = 'not_covered'; return plan
        cover = n if cover is None else min(cover, n)
    bound = cover
    try: dirs = sorted(d for d in (root / 'nodes').iterdir() if _NODE.match(d.name) and d.name != node)
    except OSError:
        plan['blocked'] = 'folder'; return plan
    for d in dirs:
        info = nodes.get(d.name)
        if d.is_symlink(): continue
        if not isinstance(info, dict):
            plan['blocked'] = 'no_cursor:' + d.name; return plan          # node.json fehlt/unlesbar: nie als Zustimmung zählen
        try:
            if now - float(info.get('time') or 0) > QUIET: continue        # seit 30 Tagen still: lädt später den Hauptstand
        except (TypeError, ValueError): pass
        read = info.get('read')
        try: n = int(read[node])
        except (TypeError, ValueError, KeyError):
            plan['blocked'] = 'no_cursor:' + d.name; return plan
        if n < bound: bound = n; plan['waiting'] = d.name
    own = own_segments(root / 'nodes' / node)
    newest = own[-1][0] if own else 0
    for number, path in own:
        if number >= bound or number >= newest or len(plan['segments']) >= limit: break
        try: plan['bytes'] += path.stat().st_size
        except OSError: continue
        plan['segments'].append(path)
    keep = {path for _, _, path, _ in readable[:max(PRUNE_KEEP, ref + 1)]}
    ref_at = readable[ref][0]
    for at, nid, path in snapshots(root):
        if nid == node and path not in keep and at < ref_at and len(plan['segments']) + len(plan['snapshots']) < limit:
            try: plan['bytes'] += path.stat().st_size
            except OSError: continue
            plan['snapshots'].append(path)
    if not plan['segments'] and not plan['snapshots'] and plan.get('waiting'): plan['blocked'] = 'unread:' + plan['waiting']
    return plan


def prune(plan):
    """Löscht die Dateien eines prune_plan. Bricht beim ersten Fehler ab. Returns (Dateien, Bytes, Fehler oder None)."""
    files = 0; size = 0
    for path in plan['segments'] + plan['snapshots']:
        try:
            if path.is_symlink(): raise OSError('Verknüpfung')
            n = path.stat().st_size; path.unlink(); files += 1; size += n
        except FileNotFoundError: continue
        except OSError as e: return files, size, e
    return files, size, None


def valid_event(event, node):
    if not isinstance(event, dict) or event.get('v') != 1 or event.get('node') != node: return False
    if event.get('type') not in TYPES or not isinstance(event.get('data'), dict): return False
    if not isinstance(event.get('seq'), int) or not isinstance(event.get('hlc'), int): return False
    d = event['data']
    if event['type'] in DOWNLOAD_TYPES: return valid_download(event['type'], d)
    if event['type'] == RECEIPT:
        import archive_receipts
        return archive_receipts.valid_data(d)
    if event['type'] == EPISODE: return valid_episode(d)
    if event['type'] == GENRE: return valid_genre(d)
    if not isinstance(d.get('work'), str) or not 0 < len(d['work']) <= 64: return False
    if d.get('outcome') not in RANK or clean_meta(d.get('meta')) is None: return False
    if d.get('dest') is not None and (not isinstance(d['dest'], str) or len(d['dest']) > 64): return False
    if d.get('rules') is not None and (not isinstance(d['rules'], str) or len(d['rules']) > 20): return False
    return isinstance(d.get('providers', []), list)


class Journal:
    def __init__(self, root, node_id, name='', staging=None):
        if not _NODE.match(node_id): raise MeshError('Ungültige Knotenkennung')
        self.root = Path(root); self.node = node_id; self.name = str(name or '')[:80]
        self.dir = self.root / 'nodes' / node_id
        self.dir.mkdir(parents=True, exist_ok=True)
        # 0.6.56: with a cloud folder (iCloud Drive, Dropbox, …) the open segment is written in the
        # local data folder and only the finished segment is moved into the shared folder; a growing
        # file there would be uploaded again after every result.
        self.staging = Path(staging) if staging else None
        if self.staging: self.staging.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock(); self.seq = 0; self.hlc = 0; self.opened = 0
        self.segment = 1; self.size = 0; self.gaps = {}; self.waiting = {}; self.locked = {}
        self.compress = False   # set by the service once every node of the folder reads .gz (0.6.56)
        self.secret = None      # 0.6.385: Verbund-Schlüssel dieses Systems (bytes) oder None
        self.encrypt = False    # 0.6.385: vom Dienst gesetzt, sobald jedes System im Ordner denselben Schlüssel meldet
        self._recover()

    def _published(self):
        return sorted({int(m.group(1)) for m in map(_SEGMENT.match, os.listdir(self.dir)) if m})

    def _recover(self):
        published = self._published()
        where = self.staging or self.dir
        partial = sorted(int(p.name[7:13]) for p in where.glob('events-??????.jsonl.partial'))
        if self.staging:
            for number in partial[:]:
                # Crash between publishing and removing the staged copy: it is already in the folder.
                if number in published: (where / ('events-%06d.jsonl.partial' % number)).unlink(); partial.remove(number)
            if len(partial) > 1:
                # Only one segment is ever open; older leftovers are merged into it, nothing is dropped.
                parts = [where / ('events-%06d.jsonl.partial' % n) for n in partial]
                data = b''.join(p.read_bytes().rstrip(b'\n') + b'\n' for p in parts if p.stat().st_size)
                _write_atomic(parts[-1], data)
                for p in parts[:-1]: p.unlink()
                partial = partial[-1:]
            expected = (published[-1] if published else 0) + 1
            if partial and partial[-1] != expected:
                # Staged segment from another Verbund folder: continue this folder's numbering without a gap.
                os.replace(where / ('events-%06d.jsonl.partial' % partial[-1]), where / ('events-%06d.jsonl.partial' % expected))
                partial[-1] = expected
        last = None
        if partial:
            self.segment = partial[-1]; path = self._partial()
            data = path.read_bytes()
            if data and not data.endswith(b'\n'):           # crash mid-line: drop the torn tail
                data = data[:data.rfind(b'\n') + 1]
                with path.open('r+b') as f: f.truncate(len(data))
            self.size = len(data); self.opened = time.time() if data else 0
            last = data.splitlines()[-1] if data.strip() else None
        elif published:
            self.segment = published[-1] + 1
        if last is None and published:
            try: lines = segment_lines(segment_path(self.dir, published[-1]))
            except (Locked, ValueError): lines = []   # 0.6.385: eigenes verschlüsseltes Segment ohne Schlüssel – Zähler aus node.json
            last = lines[-1] if lines else None
            if last is None:
                try: info = json.loads((self.dir / 'node.json').read_text(encoding='utf-8'))
                except (OSError, ValueError): info = {}
                if isinstance(info, dict) and isinstance(info.get('seq'), int): self.seq = info['seq']; self.hlc = int(time.time() * 1000)
        if last:
            try: event = json.loads(last); self.seq = int(event['seq']); self.hlc = int(event['hlc'])
            except (ValueError, KeyError, TypeError): pass

    def _partial(self):
        return (self.staging or self.dir) / ('events-%06d.jsonl.partial' % self.segment)

    def tick(self, seen=0):
        """Hybrid logical clock in milliseconds."""
        self.hlc = max(int(time.time() * 1000), self.hlc + 1, int(seen) + 1)
        return self.hlc

    def append(self, kind, data):
        if kind not in TYPES: raise ValueError('Unbekannter Ereignistyp')
        with self.lock:
            self.seq += 1
            event = {'v': 1, 'id': '%s:%d' % (self.node, self.seq), 'node': self.node, 'seq': self.seq,
                     'hlc': self.tick(), 'type': kind, 'data': data}
            line = (json.dumps(event, ensure_ascii=False, separators=(',', ':')) + '\n').encode()
            if len(line) > MAX_LINE: self.seq -= 1; raise ValueError('Ereignis zu groß')
            # 0.6.56: the size limit holds also within a round (backfill wrote 13 MB segments before).
            if self.size and self.size + len(line) > self.limit(): self._publish()
            with self._partial().open('ab') as f:
                f.write(line); f.flush(); os.fsync(f.fileno())
            self.size += len(line); self.opened = self.opened or time.time()
            return event

    def limit(self):
        """Size of the open segment before it is published. Cloud folders (iCloud & Co.) handle a few larger
        files better than hundreds of small ones; uncompressed or written straight into the shared folder
        (NAS, MeshSync) segments stay at 2 MB, which also bounds what a direct connection transfers."""
        return STAGED_GZ_BYTES if (self.compress or self.encrypt) and self.staging else SEGMENT_BYTES

    def _publish(self):
        partial = self._partial(); raw = partial.read_bytes()
        if self.encrypt and self.secret:
            # 0.6.385: verschlüsselt immer komprimiert (Endung .gz bleibt, der Inhalt beginnt mit SEALED)
            _write_atomic(self.dir / ('events-%06d.jsonl.gz' % self.segment), seal(self.secret, gzip.compress(raw, 6, mtime=0))); partial.unlink()
        elif self.compress:
            _write_atomic(self.dir / ('events-%06d.jsonl.gz' % self.segment), gzip.compress(raw, 6, mtime=0)); partial.unlink()
        elif self.staging:
            _write_atomic(self.dir / ('events-%06d.jsonl' % self.segment), raw); partial.unlink()
        else: os.replace(partial, self.dir / ('events-%06d.jsonl' % self.segment))
        self.segment += 1; self.size = 0; self.opened = 0

    def flush(self, force=False):
        """Publish the open segment once it is large or old enough."""
        with self.lock:
            if not self.size: return False
            if not force and self.size < self.limit() and time.time() - self.opened < SEGMENT_AGE: return False
            self._publish()
            return True

    def usage(self):
        """Bytes and files of the published journal: (own, all nodes)."""
        own = total = files = 0
        try: dirs = list((self.root / 'nodes').iterdir())
        except OSError: return {'own': 0, 'total': 0, 'files': 0}
        for d in dirs:
            try: entries = list(os.scandir(d))
            except OSError: continue
            for e in entries:
                if not _SEGMENT.match(e.name): continue
                try: size = e.stat().st_size
                except OSError: continue
                total += size; files += 1
                if d.name == self.node: own += size
        return {'own': own, 'total': total, 'files': files}

    def heartbeat(self, info):
        node = {'format': FORMAT, 'node': self.node, 'name': self.name, 'time': int(time.time()), 'seq': self.seq, **info}
        _write_atomic(self.dir / 'node.json', json.dumps(node, ensure_ascii=False).encode())

    def nodes(self):
        out = {}
        for d in sorted((self.root / 'nodes').iterdir()):
            if not _NODE.match(d.name) or d.is_symlink() or not d.is_dir(): continue
            if not (d / 'node.json').exists(): evicted(d)
            try:
                info = json.loads(b'\n'.join(fetch_lines(d / 'node.json', timeout=5)).decode('utf-8'))
                if isinstance(info, dict) and info.get('node') == d.name and info.get('format') == FORMAT: out[d.name] = info
            except (OSError, ValueError): continue
        return out

    def members(self, nodes=None, now=None):
        """Recognizing nodes with a recent heartbeat, mapped to their measured rate."""
        now = time.time() if now is None else now
        nodes = self.nodes() if nodes is None else nodes
        out = {}
        for nid, info in nodes.items():
            try: fresh = abs(now - float(info.get('time', 0))) < STALE
            except (TypeError, ValueError): fresh = False
            if (fresh or nid == self.node) and info.get('recognizing') is True: out[nid] = _rate(info.get('rate'))
        return out

    def assignment(self, members):
        """Partitions this node owns. Alone (or before peers are visible) it owns all."""
        if not members or self.node not in members: return set() if members else set(range(PARTS))
        return {i for i, owner in enumerate(owners(members)) if owner == self.node}

    def read(self, cursors, limit=READ_LIMIT, now=None):
        """New events of other nodes after cursors {node: [segment, line]}.

        0.6.56: segments are numbered without gaps. If a later segment arrives before an earlier
        one (cloud folder, MeshSync, direct connection), reading that node waits for the missing
        one instead of skipping it for good; after GAP_WAIT it is given up. Evicted iCloud files
        are requested and waited for the same way."""
        now = time.time() if now is None else now
        events = []; cursors = {k: list(v) for k, v in (cursors or {}).items()}; invalid = 0; seen = 0
        self.waiting = {}; self.locked = {}
        for d in sorted((self.root / 'nodes').iterdir()):
            nid = d.name
            if nid == self.node or not _NODE.match(nid) or d.is_symlink() or not d.is_dir(): continue
            seg, line = cursors.get(nid, [0, 0])[:2]
            try: names = os.listdir(d)
            except OSError: continue
            numbers = sorted({int(m.group(1)) for m in map(_SEGMENT.match, names) if m})
            away = evicted(d)['segments'] if any(n.endswith(ICLOUD_SUFFIX) for n in names) else set()
            for number in numbers:
                if number < seg: continue
                if number > seg:
                    expected = seg + 1 if seg else 1
                    missing = [n for n in range(expected, number) if n not in numbers]
                    if missing or (number > expected and set(range(expected, number)) & away):
                        since = self.gaps.setdefault((nid, expected), now)
                        if now - since < GAP_WAIT:
                            self.waiting[nid] = expected; break
                    seg, line = number, 0
                # 0.6.61: evicted files (macOS 14+: dataless under the same name) are fetched with a time
                # limit; a slow or failed download is waited for (status "wartet") and tried again next round.
                try: rows = fetch_lines(segment_path(d, number))
                except (OSError, EOFError, TypeError, AttributeError, gzip.BadGzipFile, ValueError) as e:
                    # 0.6.385: verschlüsselt ohne passenden Schlüssel (Locked) oder verfälscht: wartet, nichts wird übersprungen
                    self.waiting[nid] = number
                    if isinstance(e, (Locked, ValueError)): self.locked[nid] = number
                    break
                for raw in rows[line:]:
                    line += 1
                    try: event = json.loads(raw) if len(raw) <= MAX_LINE else None
                    except ValueError: event = None
                    if valid_event(event, nid): events.append(event); seen = max(seen, event['hlc'])
                    else: invalid += 1
                    if len(events) >= limit: break
                cursors[nid] = [seg, line]
                if len(events) >= limit: break
            if nid not in self.waiting and away and (max(away) >= (cursors.get(nid, [0])[0] or 1)): self.waiting[nid] = min(away)
            if len(events) >= limit: break
        if seen:
            with self.lock: self.tick(seen)
        return events, cursors, invalid
