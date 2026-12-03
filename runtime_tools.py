"""Resolve media tools for Finder launches, including keg-only Homebrew installs."""
import os, re, shutil, subprocess, sys, threading, time
from pathlib import Path
_CACHE = {}

def candidates(name, explicit=None, prefixes=None):
    if name not in ('ffmpeg', 'ffprobe'):raise ValueError('Unbekanntes Werkzeug')
    out=[]
    if explicit:out.append(str(Path(explicit).expanduser()))
    override=os.environ.get('MEDIATHEKATLAS_'+name.upper())
    if override:out.append(str(Path(override).expanduser()))
    # Desktop package managers first, then NAS packages: SynoCommunity ffmpeg7/6/5,
    # Entware (/opt) on Synology and QNAP. The NAS launcher can also set MEDIATHEKATLAS_FFMPEG.
    prefixes=prefixes if prefixes is not None else ('/opt/homebrew','/usr/local','/opt/local','/home/linuxbrew/.linuxbrew',
        '/var/packages/ffmpeg7/target','/var/packages/ffmpeg6/target','/var/packages/ffmpeg5/target','/var/packages/ffmpeg/target','/opt')
    for prefix in prefixes:
        for sub in ('opt/ffmpeg-full/bin','opt/ffmpeg/bin','bin'):
            out.append(str(Path(prefix)/sub/name))
    normal=shutil.which(name)
    if normal:out.append(normal)
    for prefix in prefixes:
        for formula in ('ffmpeg-full','ffmpeg'):
            folder=Path(prefix)/'Cellar'/formula
            if folder.is_dir():
                for p in sorted(folder.glob('*/bin/'+name),reverse=True):out.append(str(p))
    return list(dict.fromkeys(out))

def inspect_tool(path, name):
    try:
        if not Path(path).is_file() or not os.access(path,os.X_OK):return None
        result=subprocess.run([path,'-version'],capture_output=True,text=True,timeout=5)
        first=(result.stdout or result.stderr).splitlines()
        line=first[0] if first else ''
        if result.returncode or not re.match(re.escape(name)+r' version\s',line):
            return {'path':path,'ok':False,'error':'Vorhanden, aber nicht ausführbar oder falsches Programm'}
        return {'path':str(Path(path).resolve()),'ok':True,'version':line[:180]}
    except (OSError,subprocess.SubprocessError):
        return {'path':path,'ok':False,'error':'Start fehlgeschlagen (Architektur, Bibliotheken oder Ausführungsrechte prüfen)'}

def status(name,explicit=None,refresh=False):
    key=(name,explicit,os.environ.get('PATH'),os.environ.get('MEDIATHEKATLAS_'+name.upper()))
    now=time.monotonic()
    if not refresh and key in _CACHE and now-_CACHE[key][0]<30:return _CACHE[key][1]
    tried=[];failed=[]
    for path in candidates(name,explicit):
        tried.append(path);result=inspect_tool(path,name)
        if result and result['ok']:
            result['failed_candidates']=failed;_CACHE[key]=(now,result);return result
        if result:failed.append(result)
    # Support a custom Homebrew prefix when its brew is visible in PATH.
    brew=shutil.which('brew')
    if brew:
        for formula in ('ffmpeg-full','ffmpeg'):
            try:
                r=subprocess.run([brew,'--prefix',formula],capture_output=True,text=True,timeout=3)
                if r.returncode==0 and Path(r.stdout.strip()).is_absolute():
                    path=str(Path(r.stdout.strip())/'bin'/name)
                    if path not in tried:
                        tried.append(path);result=inspect_tool(path,name)
                        if result and result['ok']:
                            result['failed_candidates']=failed;_CACHE[key]=(now,result);return result
                        if result:failed.append(result)
            except (OSError,subprocess.SubprocessError):pass
    result={'ok':False,'path':None,'error':('Gefunden, aber nicht startbar' if failed else 'In den geprüften Pfaden nicht gefunden'),'failed_candidates':failed,'searched':tried}
    _CACHE[key]=(now,result);return result

def resolve(name):return status(name).get('path')

def report(refresh=False):
    return {'python':{'ok':True,'path':sys.executable,'version':sys.version.split()[0]},
            'ffmpeg':status('ffmpeg',refresh=refresh),'ffprobe':status('ffprobe',refresh=refresh)}


_REPORT = {'at': float('-inf'), 'value': None, 'busy': False}
_REPORT_LOCK = threading.Lock()


def _refresh_report():
    try:
        value = report(refresh=True)
        with _REPORT_LOCK:
            _REPORT.update(at=time.monotonic(), value=value)
    except Exception:  # a failed probe keeps the last answer
        pass
    finally:
        with _REPORT_LOCK:
            _REPORT['busy'] = False


def cached_report(max_age=60):
    """Tool report for dashboard polling (0.6.9).

    report() starts ``ffmpeg -version`` and ``ffprobe -version`` (and possibly ``brew --prefix``)
    once its 30-second cache has run out, i.e. on nearly every /api/state poll. The dashboard now
    gets the last answer at once and the probe runs in the background; only the very first call
    waits for it.
    """
    with _REPORT_LOCK:
        value = _REPORT['value']
        if value is not None and (time.monotonic() - _REPORT['at'] <= max_age or _REPORT['busy']):
            return value
        if value is not None:
            _REPORT['busy'] = True
    if value is None:
        value = report()
        with _REPORT_LOCK:
            _REPORT.update(at=time.monotonic(), value=value)
        return value
    threading.Thread(target=_refresh_report, daemon=True, name='runtime_tools').start()
    return value


def refreshed_report():
    """Explicit check from the settings page: probe now and keep the answer for the dashboard."""
    value = report(refresh=True)
    with _REPORT_LOCK:
        _REPORT.update(at=time.monotonic(), value=value)
    return value


# ------------------------------------------------------------------ 0.6.270: ein ffprobe-Aufruf (Code-Review 0.6.252 D3)
# Vorher bauten downloads, streaming, tracks, lokal_details und encoder je eigene Befehlszeilen (Zeitgrenzen 25–120 s).
# Jetzt ein Aufruf; jede Stelle behält ihre Zeitgrenze und ihre eigene Fehlermeldung.
import json as _json


class ProbeFailed(ValueError):
    """kind: 'missing' (kein ffprobe), 'start', 'timeout', 'exit' (Rückgabewert), 'json'."""
    def __init__(self, kind, message=''):
        super().__init__(message or kind)
        self.kind = kind


def probe_json(target, binary=None, timeout=60, streams_only=False, headers=None, runner=None):
    """ffprobe-Antwort (dict) einer Datei oder Adresse. ``binary`` None → runtime_tools.resolve('ffprobe')."""
    binary = binary or resolve('ffprobe')
    if not binary:
        raise ProbeFailed('missing')
    args = [str(binary), '-v', 'error', '-print_format', 'json', '-show_streams']
    if not streams_only:
        args.append('-show_format')
    if headers and str(target).startswith('http'):
        args += ['-headers', ''.join('%s: %s\r\n' % kv for kv in headers.items())]
    try:
        done = (runner or subprocess.run)(args + [str(target)], capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ProbeFailed('timeout') from None
    except OSError:
        raise ProbeFailed('start') from None
    if done.returncode:
        raise ProbeFailed('exit')
    try:
        data = _json.loads(done.stdout)
    except ValueError:
        raise ProbeFailed('json') from None
    if not isinstance(data, dict):
        raise ProbeFailed('json')
    return data
