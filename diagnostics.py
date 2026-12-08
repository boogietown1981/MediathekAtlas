"""Bounded local event log; exports exclude settings, database and media URLs."""
from version import VERSION
import io,json,logging,logging.handlers,platform,re,threading,time,traceback,zipfile
from pathlib import Path
_lock=threading.RLock();_root=None;_home=None;_secrets=set();_private=set()
logger=logging.getLogger('atlas');logger.setLevel(logging.INFO);logger.propagate=False;logger.addHandler(logging.NullHandler())

def register_secrets(*values):
    with _lock:_secrets.update(str(v) for v in values if v)

def register_private(*paths):
    """0.6.260 (BEFUND-06259: status.json im Diagnose-Export nannte den ausgeschlossenen Ordner „…/Privat“): Pfade
    ausgeschlossener Ordner erscheinen in Protokoll und Export nur als „[ausgeschlossener Ordner]“. Ersetzt die Liste."""
    with _lock:
        _private.clear();_private.update(str(p).rstrip('/\\') for p in paths if p and len(str(p).rstrip('/\\'))>=4)
def _count_only(v):
    """0.6.298 (Pro-Diagnose 8.12. D1: db_episode_stats.by_provider tvdb/tmdb = „[REDACTED]“): Zahlen oder Zahlenlisten unter einem
    Schlüsselnamen wie „tmdb“ sind Zähler, kein Geheimnis – Schlüssel und Kennwörter sind Text."""
    if v is None or isinstance(v,(bool,int,float)):return True
    return isinstance(v,(list,tuple)) and all(x is None or isinstance(x,(bool,int,float)) for x in v)
def clean(value):
    if isinstance(value,dict):return {k:('[REDACTED]' if re.search(r'(?i)token|password|secret|api.?key|authorization|tmdb|omdb|tvdb',k) and not _count_only(v) else clean(v)) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [clean(v) for v in value]
    if not isinstance(value,str):return value
    with _lock:
        for secret in _secrets:value=value.replace(secret,'[REDACTED]')
        for p in sorted(_private,key=len,reverse=True):value=value.replace(p,'[ausgeschlossener Ordner]')
    value=value.replace(str(Path.home()),'~')
    value=re.sub(r'https?://[^\s\"\'<>]+','[URL]',value)
    value=re.sub(r'(?i)((?:api.?key|token|password|authorization)\s*[=:]\s*)\S+',r'\1[REDACTED]',value)
    return value[:12000]
LOG_BYTES=4*1024*1024;LOG_BACKUPS=7
def setup(root,home=None):
    # 0.6.25: startup.log liegt im Startordner (HOME), auch wenn der Datenordner umgezogen ist.
    global _root,_home
    _root=Path(root);_root.mkdir(parents=True,exist_ok=True);_home=Path(home) if home else None
    for h in list(logger.handlers):logger.removeHandler(h);h.close()
    # 0.6.42: 8 × 4 MB statt 4 × 2 MB. Björns Nachtdiagnose (20.11.2026) reichte bei voller
    # Erkennung nur 2,5 h zurück (rund 2,5 MB/h); 32 MB fassen eine Nacht. Im ZIP komprimiert ~3 MB.
    h=logging.handlers.RotatingFileHandler(_root/'diagnostic.jsonl',maxBytes=LOG_BYTES,backupCount=LOG_BACKUPS,encoding='utf-8');logger.addHandler(h)
_LEVELS=('DEBUG','INFO','WARNING','ERROR','CRITICAL')
def event(name,/,level='INFO',**fields):
    # 0.6.61: positional-only, so a field called "name" (db_backup_created) is a field, not a TypeError.
    # 0.5.74: a field that happens to be called "level" (e.g. a quality level "1.6 Mbit/s") must never
    # break the request that logs it: keep it as a field and log at INFO.
    if level not in _LEVELS:fields['level_value']=str(level)[:40];level='INFO'
    with _lock:logger.log(getattr(logging,level),json.dumps(clean({'time':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'level':level,'event':name,**fields}),ensure_ascii=False))
def error(name,exc,/,**fields):
    event(name,'ERROR',error_type=type(exc).__name__,error=str(exc),traceback=''.join(traceback.format_exception(type(exc),exc,exc.__traceback__)),**fields)
def forget(marks,min_len=4):
    """0.6.259 (Mac-Prüfung 0.6.257: ausgetragene Privattitel blieben in diagnostic.jsonl und gingen mit in den
    Diagnose-Export): Zeilen aller Protokolldateien streichen, die einen der Texte enthalten (wie sie im Protokoll stehen,
    also nach clean() und JSON-Schreibweise). Texte unter min_len Zeichen zählen nicht (zu viele Fehltreffer). Die
    laufende Datei wird an Ort und Stelle neu geschrieben, damit der offene Protokollschreiber weiterarbeitet.
    Gibt die Zahl gestrichener Zeilen zurück."""
    if not _root:return 0
    needles=set()
    for m in marks or ():
        m=str(m or '').strip()
        if len(m)<min_len:continue
        for v in (m,clean(m)):
            needles.add(v.encode('utf-8'));needles.add(json.dumps(v,ensure_ascii=False)[1:-1].encode('utf-8'))
    needles={n for n in needles if len(n)>=min_len}
    if not needles:return 0
    dropped=0
    with _lock:
        for h in logger.handlers:
            try:h.flush()
            except Exception:pass
        for p in sorted(_root.glob('diagnostic.jsonl*')):
            try:
                with p.open('r+b') as f:
                    data=f.read()
                    if not any(n in data for n in needles):continue
                    keep=[]
                    for line in data.splitlines(keepends=True):
                        if any(n in line for n in needles):dropped+=1
                        else:keep.append(line)
                    body=b''.join(keep)
                    f.seek(0);f.write(body);f.write(b'\0'*(len(data)-len(body)));f.flush()
                    f.truncate(len(body))
            except OSError:
                continue
    return dropped
def tail():
    if not _root:return ''
    with _lock:
        p=_root/'diagnostic.jsonl'
        if not p.exists():return ''
        with p.open('rb') as f:
            f.seek(max(0,p.stat().st_size-128*1024));data=f.read()
        return '\n'.join(data.decode('utf-8',errors='replace').splitlines()[-400:])
# 0.6.298 (Pro-Diagnose 8.12. N1b): Zeilen älterer Fassungen (lokal_tracks_checked bis 0.6.266) trugen Dateinamen in last_error;
# beim Export werden sie nachträglich geschwärzt, die Protokolldatei selbst bleibt unverändert.
_OLD_FILE_FIELD=re.compile(r'[^\s\'"]*[/\\][^/\\]*\.[A-Za-z0-9]{2,4}\b|[^\s/\\]+\.(?:mkv|mp4|m4v|avi|mov|ts|wmv|mpg|mpeg|webm|nfo)\b',re.I)
def _export_log(data):
    out=[]
    for line in data.split(b'\n'):
        if b'"lokal_tracks_checked"' in line:
            try:row=json.loads(line.decode('utf-8'))
            except ValueError:row=None
            if isinstance(row,dict) and isinstance(row.get('last_error'),str) and _OLD_FILE_FIELD.search(row['last_error']):
                row['last_error']='[Meldung mit Dateiname entfernt]'
                line=json.dumps(row,ensure_ascii=False).encode('utf-8')
        out.append(line)
    return b'\n'.join(out)
def export(snapshot):
    # Read-only platform snapshots for both UI export and offline diagnostics CLI.
    # Never initialize a DB, query a website or attach catalogue/stream files.
    try:
        from diagnostic_extensions import collect
        snapshot={**snapshot,**collect(_root)}
    except (OSError,ValueError,RuntimeError) as exc:
        snapshot={**snapshot,'platform_diagnostics':{'error_type':type(exc).__name__}}
    try:
        # 0.6.143: Arbeitsspeicher, Auslagerung, Rosetta und Datenbankgrößen (vorher nur in der Oberfläche sichtbar)
        import system_monitor
        snapshot={**snapshot,'machine_details':system_monitor.machine_details()}
        if _root:snapshot['databases']=system_monitor.databases(_root)
    except Exception as exc:
        snapshot={**snapshot,'machine_details':{'error_type':type(exc).__name__}}
    out=io.BytesIO()
    with _lock,zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('status.json',json.dumps(clean({'version':VERSION,'system':platform.system(),'machine':platform.machine(),'python':platform.python_version(),**snapshot}),ensure_ascii=False,indent=2))
        if _root:
            for p in sorted(_root.glob('diagnostic.jsonl*')):z.writestr(p.name,_export_log(p.read_bytes()))
            startup=next((p for p in ((_home or _root)/'startup.log',_root/'startup.log') if p.exists()),None)
            if startup:
                with startup.open('rb') as f:
                    f.seek(max(0,startup.stat().st_size-128*1024));z.writestr('startup.txt',clean(f.read().decode('utf-8',errors='replace')))
        z.writestr('README.txt','Diagnose MediathekAtlas. Enthält Ereignisse und technischen Status. Keine Datenbank, Einstellungen, API-Schlüssel oder Medien. Protokoll vor Weitergabe bei Bedarf prüfen. Zeitangaben UTC.\n')
    return out.getvalue()
