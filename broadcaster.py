"""Programme data from the ARD and ZDF Mediatheken for the broadcasters' own productions.

The film list links every offer to its Mediathek page. The JSON behind that page names the show
(Sendereihe), episode numbers, synopsis and images, which TMDB, TVDB and IMDb usually lack for
magazines, news and documentaries. Endpoints follow the public web/app clients (reference: yt-dlp
ard.py/zdf.py, MediathekView MServer); they are undocumented and may change, so every field is optional.
"""
import datetime,html,json,re,threading,time,urllib.parse
import categories,core,diagnostics
PROVIDERS=('ARD Mediathek','ZDF Mediathek')
IMAGE_HOSTS={'api.ardmediathek.de','img.ardmediathek.de','www.zdf.de','epg-image.zdf.de','www.zdfheute.de'}
ARD_ITEM='https://api.ardmediathek.de/page-gateway/pages/ard/item/'
ZDF_TOKEN='https://zdf-prod-futura.zdf.de/mediathekV2/token'
ZDF_GRAPHQL='https://api.zdf.de/graphql'
ZDF_QUERY='''query VideoByCanonical($canonical: String!) {
  videoByCanonical(canonical: $canonical) {
    canonical title leadParagraph editorialDate
    teaser { description image { list } }
    episodeInfo { episodeNumber seasonNumber }
    smartCollection { canonical title }
    currentMedia { nodes { ... on VodMedia { duration } } }
  }
}'''
# Containers of unrelated films are no Sendereihe ("Filme im MDR", "Spielfilme", "Dokus").
CONTAINER=re.compile(r'(?i)^(?:(?:spiel)?filme?|dokus?|dokumentation(?:en)?|serien?|reportagen?|kino|mediathek)\b|\bfilme im\b|\bfilm-?highlights?\b')
GENRE_HINTS=[(re.compile(r'(?i)\b(?:tagesschau\w*|tagesthemen|nachrichten|aktuell|heute(?:[- ]journal)?|zdfheute\w*|journal|wetter)\b'),'Nachrichten'),
             (re.compile(r'(?i)\b(?:doku\w*|dokumentation\w*|reportage\w*|terra x|planet e)\b'),'Dokumentation'),
             (re.compile(r'(?i)\b(?:magazin\w*|servicezeit|ratgeber|verbraucher\w*|markt)\b'),'Magazin'),
             (re.compile(r'(?i)\b(?:talk\w*|gespräch\w*|interview\w*|stöckl|lanz|maischberger|illner)\b'),'Talk'),
             # 0.6.106 (Durchsicht Kinderecke 22.11.: „Kinderärzte im Einsatz“, „Kinderarmut in Deutschland“ trugen als
             # Sendungs-Ablage „Kinder“): nur Namen, die Kinderprogramm sagen, nicht jedes Wort mit „kinder…“
             (re.compile(r'(?i)\bkinder(?:film|filme|serie|serien|kino|programm|sendung|sendungen|nachrichten|lieder|hörspiel|quiz|reporter)\b|'
                         + categories.KNOWN_KIDS_SERIES),'Kinder'),
             (re.compile(r'(?i)\b(?:kultur\w*|literatur\w*|philosophie|scobel|musik\w*|konzert\w*)\b'),'Kultur')]
_CACHE={};_LOCK=threading.Lock();_REQUEST_LOCK=threading.Lock();_PAUSED={};_TOKEN={};_LAST=[0.0]
CACHE_SECONDS=86400;PAUSE_SECONDS=900;MIN_INTERVAL=.5
# Automated requests require explicit permission and share a capped provider budget.
AUTOMATED_HOURLY_LIMIT=120
_AUTOMATED_BUDGET={}

class Unavailable(RuntimeError):
    """Mediathek temporarily unreachable; the work is retried later instead of being marked unknown."""

class BudgetExhausted(Unavailable):
    """0.6.44: the hourly allowance for unattended lookups is used up; the Mediathek itself is reachable.

    Not an outage: with 120 lookups per hour and >100,000 queued works the allowance is used up in minutes,
    so callers must not postpone every further work on it (diagnosis 20.11.2026: 15,000 retries in 70 min).
    """

def reference(row):
    """Return (provider, id) for an offer whose website is an ARD or ZDF Mediathek video page."""
    url=str(row.get('url_website') or '')
    try:p=urllib.parse.urlsplit(url)
    except ValueError:return None
    host=(p.hostname or '').lower();path=[x for x in p.path.split('/') if x]
    if p.scheme!='https' or not path:return None
    if host in ('www.ardmediathek.de','ardmediathek.de') and ('video' in path or 'player' in path):
        ident=path[-1]
        return ('ARD Mediathek',ident) if re.fullmatch(r'[A-Za-z0-9]{8,200}',ident) else None
    if host in ('www.zdf.de','zdf.de'):
        ident=path[-1][:-5] if path[-1].endswith('.html') else path[-1]
        # 0.6.216 (BEFUND-06215: neue ZDF-Adressen wie /dokus/10-fakten-zum-christentum-movie-100 – ohne /video/ und ohne
        # .html): der letzte Abschnitt mit der dreistelligen ZDF-Endung (-100, -102 …) ist die Kennung der Seite
        if path[0] in ('video','play') or path[-1].endswith('.html') or (len(path)>=2 and re.search(r'-\d{3}$',ident)):
            return ('ZDF Mediathek',ident) if re.fullmatch(r'[a-z0-9][a-z0-9-]{2,200}',ident) else None
    return None

def zdf_page(row):
    """Adresse der ZDF-Seite eines Angebots (auch Formen, die reference() nicht kennt), sonst ''."""
    url=str(row.get('url_website') or '')
    try:p=urllib.parse.urlsplit(url);host=(p.hostname or '').lower();port=p.port
    except ValueError:return ''
    if p.scheme!='https' or host not in ('www.zdf.de','zdf.de') or p.username or p.password or port not in (None,443):return ''
    return url if len([x for x in p.path.split('/') if x])>=2 else ''

def imported_reference(row):
    """Sender page identity from an existing import, never a live API request."""
    ref=reference(row)
    if ref:return ref
    try:p=urllib.parse.urlsplit(str(row.get('url_website') or ''))
    except ValueError:return None
    providers={'www.arte.tv':'arte','arte.tv':'arte',
               'www.3sat.de':'3sat','3sat.de':'3sat',
               'www.kika.de':'KiKA','kika.de':'KiKA'}
    try:
        provider=providers.get((p.hostname or '').lower())
        permitted_port=p.port in (None,443)
    except ValueError:return None
    if not provider or p.scheme!='https' or p.username or p.password or not permitted_port:
        return None
    if not p.path or len(p.path)<5:return None
    # Other participating broadcasters are passive-only until they offer an
    # authorized metadata interface. A stable path hash is NOT a verified episode ID.
    ident='link:'+core.hashlib.sha256(p.path.encode()).hexdigest()[:24]
    return (provider,ident)


def imported_episode_evidence(row,meta):
    """Read existing MediathekViewWeb offer metadata without contacting a sender.

    A linked video is not evidence for a numbered episode. Never auto-confirm
    season/episode from this source alone.
    """
    if meta.get('kind')!='series' or not meta.get('reference_id'):return None
    ref=imported_reference(row)
    if not ref:return None
    topic=_text(row.get('topic'))
    if not topic or CONTAINER.search(topic):return None
    if core.title_similarity(topic,meta.get('title') or '')<.985:return None
    return {'sender_provider':ref[0],'sender_page_id':ref[1],
            'sender_evidence':'imported_offer','sender_episode_title':_text(row.get('title')),
            'sender_item_verified':False}


def automated_retry_at(provider):
    with _LOCK:
        start,used=_AUTOMATED_BUDGET.get(provider,(0,0))
        return max(start+3600 if used>=AUTOMATED_HOURLY_LIMIT else 0,
                   _PAUSED.get(provider,0))


# 0.6.152 (Mac-Prüfung 0.6.147, Pro: Kinderecke-Bilder „asked 1, found 0“ – die Erkennung hatte das Stundenlimit schon
# verbraucht): solange die Kinderecke Bilder sucht (letzte Anfrage < 2 h), bleiben ihr PICTURE_RESERVE der 120 Abfragen je
# Stunde; die Erkennung nutzt dann höchstens 100. Gesamtgrenze unverändert 120 je Stunde und Anbieter.
PICTURE_RESERVE=20
_PICTURE_DEMAND={}

def lookup_limited(row,purpose='recognition'):
    """Capped opt-in unattended lookup; user-initiated lookups stay separate."""
    ref=reference(row)
    if not ref:return None
    provider=ref[0]
    with _LOCK:
        cached=_CACHE.get(ref)
        if cached and time.time()-cached[0]<CACHE_SECONDS:return cached[1]
    _charge(provider,purpose)
    return lookup(row)

def _charge(provider,purpose):
    # A paused provider must not consume the hourly allowance.
    if status(provider)['paused']:raise Unavailable(provider+' pausiert')
    with _LOCK:
        now=time.time()
        if purpose=='pictures':_PICTURE_DEMAND[provider]=now
        start,used=_AUTOMATED_BUDGET.get(provider,(now,0))
        if now-start>=3600:start,used=now,0
        limit=AUTOMATED_HOURLY_LIMIT
        if purpose!='pictures' and now-_PICTURE_DEMAND.get(provider,0)<7200:limit-=PICTURE_RESERVE
        if used>=limit:
            raise BudgetExhausted(provider+': automatisches Stundenlimit erreicht')
        _AUTOMATED_BUDGET[provider]=(start,used+1)

# 0.6.216 (BEFUND-06215: ZDF lieferte 0 Senderbilder, auch bei erkannter .html-Kennung wie Jurassic Park/Oasis): liefern die
# ZDF-Programmdaten kein Bild (oder kennt reference() die Adresse nicht), gilt das Vorschaubild der öffentlichen Seite
# (og:image) – dasselbe Bild, das die Seite beim Teilen zeigt. Ein Abruf je Film, im selben Stundenlimit.
PAGE_LIMIT=2*1024*1024
_META_IMAGE=re.compile(r'<meta\b[^>]*?(?:property|name)\s*=\s*["\'](?:og:image(?::secure_url)?|twitter:image)["\'][^>]*>',re.I)
_CONTENT=re.compile(r'\bcontent\s*=\s*["\']([^"\']+)["\']',re.I)

ZDF_IMAGE_WIDTH=768
_ZDF_SIZE=re.compile(r'~(\d{3,4})x(\d{3,4})(?=$|[?#&/])')

def zdf_small(url):
    """0.6.218: ZDF-Bildadressen (…/assets/…~1920x1080) in der Fassung ~768x432 – 65 statt 271 KB."""
    try:host=(urllib.parse.urlsplit(url).hostname or '').lower()
    except ValueError:return url
    if not (host=='zdf.de' or host.endswith('.zdf.de')):return url
    # 0.6.219 (BEFUND-06218 Z1: „Die drei Musketiere – Milady“ mit „~original“ blieb groß): auch die Originalfassung
    m=re.search(r'~original(?=$|[?#&/])',url) if '/assets/' in url else None
    if m:return url[:m.start()]+'~768x432'+url[m.end():]
    m=_ZDF_SIZE.search(url)
    if not m or int(m[1])<=ZDF_IMAGE_WIDTH or int(m[1])*9!=int(m[2])*16:return url
    return url[:m.start()]+'~768x432'+url[m.end():]

def page_image_from_html(text):
    for tag in _META_IMAGE.findall(text or ''):
        m=_CONTENT.search(tag)
        url=_image(html.unescape(m[1]).strip()) if m else ''
        if url:return zdf_small(url)
    return ''

def page_image(row):
    url=zdf_page(row)
    if not url:return ''
    key=('ZDF Seite',url)
    with _LOCK:cached=_CACHE.get(key)
    if cached and time.time()-cached[0]<CACHE_SECONDS:return cached[1] or ''
    raw=_fetch('ZDF Mediathek',url,headers={'Accept':'text/html'},limit=PAGE_LIMIT,truncate=True)
    image=page_image_from_html(raw.decode('utf-8','replace')) if raw else ''
    with _LOCK:
        if len(_CACHE)>=4096:_CACHE.pop(next(iter(_CACHE)))
        _CACHE[key]=(time.time(),image)
    return image

def picture_limited(row,series=False):
    """Senderbild eines Angebots für die Bildsuche: (Adresse oder '', gefragt, Weg 'api'/'page'/''). gefragt=False, wenn das
    Angebot weder eine ARD-/ZDF-Kennung noch eine ZDF-Seite hat – dann wurde nichts abgerufen.
    0.6.397: series=True (Serienkachel) nimmt das Bild der Sendung vor dem Bild der einzelnen Folge."""
    ref=reference(row);asked=False
    if ref:
        info=lookup_limited(row,purpose='pictures') or {};asked=True
        url=str((series and info.get('series_image')) or info.get('image') or '')
        if url or ref[0]!='ZDF Mediathek':return url,True,'api' if url else ''
    if not zdf_page(row):return '',asked,''
    with _LOCK:cached=_CACHE.get(('ZDF Seite',zdf_page(row)))
    if not cached:_charge('ZDF Mediathek','pictures')
    url=page_image(row)
    return url,True,'page' if url else ''


def status(provider):
    with _LOCK:until=_PAUSED.get(provider,0)
    return {'paused':until>time.time(),'retry_at':until if until>time.time() else None}

def _fetch(provider,url,data=None,headers=None,limit=4*1024*1024,truncate=False):
    if status(provider)['paused']:raise Unavailable(provider+' pausiert')
    with _REQUEST_LOCK:
        # Be a polite client of a public service: at most two requests per second in total.
        wait=_LAST[0]+MIN_INTERVAL-time.monotonic()
        if wait>0:time.sleep(wait)
        _LAST[0]=time.monotonic()
        try:
            with core.open_url(url,data,{'Accept':'application/json',**(headers or {})}) as r:raw=r.read(limit+1)
        except core.urllib.error.HTTPError as e:
            e.close()
            if e.code in (404,410):return None
            if e.code in (401,403,429) or e.code>=500:_pause(provider,'HTTP '+str(e.code))
            raise Unavailable(provider+': HTTP '+str(e.code)) from None
        except (core.urllib.error.URLError,TimeoutError,OSError):
            _pause(provider,'network');raise Unavailable(provider+': Netzwerkfehler') from None
    if len(raw)>limit:
        if truncate:return raw[:limit]
        raise ValueError(provider+': Antwort zu groß')
    return raw

def _request(provider,url,data=None,headers=None):
    raw=_fetch(provider,url,data,headers)
    if raw is None:return None
    try:return json.loads(raw)
    except (ValueError,UnicodeDecodeError):raise ValueError(provider+': keine gültige Antwort') from None

def _pause(provider,reason):
    with _LOCK:_PAUSED[provider]=time.time()+PAUSE_SECONDS
    diagnostics.event('provider_access_error','WARNING',provider=provider,reason=reason)

def _text(value):
    return core.clean(value) if isinstance(value,str) else ''

def _image(url):
    url=str(url or '').replace('{width}','1280')
    p=urllib.parse.urlsplit(url)
    try:host=p.hostname or '';port=p.port
    except ValueError:return ''
    # 0.6.216: ZDF-Bilder kommen je nach Seite von verschiedenen zdf.de-Unterdomänen
    return url if p.scheme=='https' and (host in IMAGE_HOSTS or host.endswith('.zdf.de')) and not p.username and port in (None,443) else ''

def _episode_numbers(title):
    m=re.search(r'\(S(\d+)/E(\d+)\)',title)
    if m:return int(m[1]),int(m[2])
    m=re.search(r'\((?:Folge |Teil )?(\d+)(?:/\d+)?\)|\bFolge (\d+)(?:/\d+)?(?::| -|) ',title)
    return (None,int(m[1] or m[2])) if m else (None,None)

def expiry_iso(value):
    """Accept an explicit content expiry timestamp, never a broadcast or token expiry."""
    if isinstance(value,dict):
        for key in ('dateTime','datetime','endDate','date','end','value'):
            if key in value:return expiry_iso(value[key])
        return ''
    if isinstance(value,(int,float)) and not isinstance(value,bool):
        if not 946684800<=value<=4102444800:return ''
        return datetime.datetime.fromtimestamp(value,datetime.timezone.utc).isoformat().replace('+00:00','Z')
    if not isinstance(value,str):return ''
    value=value.strip()
    if re.fullmatch(r'\d{2}\.\d{2}\.\d{4}',value):
        try:return datetime.datetime.strptime(value,'%d.%m.%Y').date().isoformat()
        except ValueError:return ''
    if re.fullmatch(r'\d{4}-\d\d-\d\d',value):
        try:return datetime.date.fromisoformat(value).isoformat()
        except ValueError:return ''
    try:
        dt=datetime.datetime.fromisoformat(value.replace('Z','+00:00'))
        if dt.tzinfo is None:return ''  # unknown time zone: never invent a deadline
        if not 2000<=dt.year<=2100:return ''
        return dt.isoformat().replace('+00:00','Z')
    except ValueError:return ''

def explicit_expiry(*sources):
    """Read only explicit availability keys from the broadcaster's programme object."""
    keys=('availableUntil','availableTo','availabilityEnd','availabilityUntil','expirationDate')
    for source in sources:
        if not isinstance(source,dict):continue
        for key in keys:
            if key in source:
                value=expiry_iso(source[key])
                if value:return value
        if isinstance(source.get('availability'),dict):
            value=explicit_expiry(source['availability'])
            if value:return value
    return ''

def parse_ard(page):
    """Normalise an ARD page-gateway item (embedded=false, mcV6=true)."""
    widgets=page.get('widgets') if isinstance(page,dict) else None
    player=next((w for w in widgets or [] if isinstance(w,dict) and w.get('type') in ('player_ondemand','player_live')),None)
    if not player:return None
    media=((player.get('mediaCollection') or {}).get('embedded') or {});meta=media.get('meta') or {}
    show=player.get('show') if isinstance(player.get('show'),dict) else {}
    title=_text(meta.get('title') or player.get('title') or page.get('title'))
    series=_text(meta.get('seriesTitle') or show.get('title'))
    season,episode=_episode_numbers(_text(page.get('title') or title))
    images=meta.get('images') if isinstance(meta.get('images'),list) else []
    show_image=(show.get('image') or {}).get('src') if isinstance(show.get('image'),dict) else ''
    duration=meta.get('durationSeconds')
    return {'provider':'ARD Mediathek','title':title,'series':series,'series_id':_text(show.get('id')),
            'series_description':_text(show.get('synopsis') or show.get('longSynopsis')) if series else '',
            'description':_text(meta.get('synopsis') or player.get('synopsis')),'season':season,'episode':episode,
            'image':_image(images[0].get('url') if images and isinstance(images[0],dict) else ''),'series_image':_image(show_image),
            'duration':duration if isinstance(duration,int) and duration>0 else None,'channel':_text(meta.get('clipSourceName')),
            'broadcast':_text(meta.get('broadcastedOnDateTime') or player.get('broadcastedOn')),
            'available_until':explicit_expiry(meta,media,player),
            # 0.6.262 (Mac-Probe: isChildContent, Zielgruppe, FSK – kein Genre): genre_sources.ard_audience
            'audience':_audience(page)}

def _audience(page):
    try:
        import genre_sources
        return genre_sources.ard_audience(page)
    except Exception:
        return None

def parse_zdf(data):
    """Normalise a ZDF GraphQL videoByCanonical node."""
    video=((data or {}).get('data') or {}).get('videoByCanonical') if isinstance(data,dict) else None
    if not isinstance(video,dict):return None
    images=((video.get('teaser') or {}).get('image') or {}).get('list') or {}
    def width(item):
        m=re.match(r'(\d+)x',str(item[0]));return 10**6 if item[0]=='original' else int(m[1]) if m else 0
    # 0.6.218 (BEFUND-06217: ~1920x1080 = 271 KB, Kachel lud 3–4 s): die kleinste Fassung ab ZDF_IMAGE_WIDTH, sonst die größte
    ranked=sorted(images.items(),key=width) if isinstance(images,dict) else []
    wide=[kv for kv in ranked if ZDF_IMAGE_WIDTH<=width(kv)<10**6]
    image=next((_image(u) for _,u in wide+ranked[::-1] if _image(u)),'')
    info=video.get('episodeInfo') or {};collection=video.get('smartCollection') or {}
    nodes=(video.get('currentMedia') or {}).get('nodes') or [];duration=next((n.get('duration') for n in nodes if isinstance(n,dict) and isinstance(n.get('duration'),int)),None)
    def number(v):return v if isinstance(v,int) and v>=0 else None
    return {'provider':'ZDF Mediathek','title':_text(video.get('title')),'series':_text(collection.get('title')),'series_id':_text(collection.get('canonical')),
            'description':_text(video.get('leadParagraph') or (video.get('teaser') or {}).get('description')),
            'season':number(info.get('seasonNumber')),'episode':number(info.get('episodeNumber')) or None,'image':image,'series_image':'',
            'duration':duration if duration and duration>0 else None,'channel':'ZDF','broadcast':_text(video.get('editorialDate')),
            'available_until':explicit_expiry(video)}

def _zdf_token():
    with _LOCK:token=dict(_TOKEN)
    if not token or token.get('expires',0)<time.time()+60:
        data=_request('ZDF Mediathek',ZDF_TOKEN) or {}
        if not isinstance(data.get('token'),str):raise Unavailable('ZDF Mediathek: kein API-Token')
        expires=data.get('expires') if isinstance(data.get('expires'),(int,float)) else time.time()+3600
        token={'value':str(data.get('type') or 'Bearer')+' '+data['token'],'expires':expires}
        diagnostics.register_secrets(data['token'])
        with _LOCK:_TOKEN.clear();_TOKEN.update(token)
    return token['value']

def lookup(row):
    """Programme data for one offer, or None when its page is not an ARD/ZDF video or unknown there."""
    ref=reference(row)
    if not ref:return None
    with _LOCK:cached=_CACHE.get(ref)
    if cached and time.time()-cached[0]<CACHE_SECONDS:return cached[1]
    provider,ident=ref
    if provider=='ARD Mediathek':
        result=parse_ard(_request(provider,ARD_ITEM+urllib.parse.quote(ident)+'?embedded=false&mcV6=true') or {})
    else:
        body=json.dumps({'operationName':'VideoByCanonical','query':ZDF_QUERY,'variables':{'canonical':ident}}).encode()
        result=parse_zdf(_request(provider,ZDF_GRAPHQL,body,{'Api-Auth':_zdf_token(),'Apollo-Require-Preflight':'true','Content-Type':'application/json'}))
    if result:result['reference_id']=ident
    with _LOCK:
        if len(_CACHE)>=4096:_CACHE.pop(next(iter(_CACHE)))
        _CACHE[ref]=(time.time(),result)
    return result

KIDS_HINT=next(p for p,g in GENRE_HINTS if g=='Kinder')

# 0.6.135 (Prüfvermerk 0.6.134: „Sport-Clip“ 41.000 Werke, „Sport-Arena“, „Paris 2024“ als Nachrichten, „Sportschau
# Wintersport“ als Talk – „aktuell“ oder „Interview“ in einem Beitragstitel bzw. einer Beschreibung): Sport kommt aus
# dem Namen der Sendung und verdrängt dann Nachrichten und Talk.
# 0.6.136 (Mac-Prüfung 0.6.135: tagesschau24, hessenschau, DER TAG, „Politik“ → Kultur, phoenix vor ort ohne Genre):
# Nachrichten und Talk kommen wieder wie bis 0.6.134 auch aus Beitragstitel und Beschreibung; nur Sport aus dem
# Namen verdrängt sie.
SPORT_HINT=re.compile(r'(?i)\b(?:sport\w*|\w*(?:winter|motor|kampf|rad|wasser|schnee|extrem|frauen|behinderten|para)sport\w*|'
                      r'olympi\w*|paris 2024|fußball\w*|bundesliga|eishockey|handball|biathlon|formel 1|leichtathletik|tennis)\b')
NAME_ONLY=('Kinder',)
# 0.6.138 (Mac-Prüfung 0.6.136: „DER TAG in Berlin & Brandenburg“ Kultur, hessenschau ohne Genre): regionale
# Nachrichtensendungen, deren Name kein Nachrichtenwort trägt; nur aus dem Namen. Sie sind Nachrichten, ein „Kultur“
# aus der Beschreibung („Politik, Wirtschaft, Kultur“) entfällt. BR24 nicht (#BR24 Zeitreise ist Geschichte).
# 0.6.183 (Diagnose Pro 0.6.180, G1: „Hallo Niedersachsen“ 5.288 Werke mit „Kultur“ aus der Reihe nachgetragen): weitere
# Regional- und Ländermagazine der Dritten mit täglichen Nachrichten.
# 0.6.184 (Diagnose Pro 0.6.181, G2: DW „Shift“ → Kultur, SRF „Einstein“ → Nachrichten aus den Geschwistern): Wissens- und
# Technikmagazine, deren Name allein kein Genre verrät. Gilt nur für genau diesen Sendungsnamen beim genannten Sender.
MAGAZINE_GENRES=(
    ('einstein',('srf',),['Wissenschaft']),
    ('shift',('dw',),['Technik']),
    ('nano',('3sat',),['Wissenschaft']),
    ('quarks',('wdr','ard'),['Wissenschaft']),
    ('xenius',('arte',),['Wissenschaft']),
    ('odysso',('swr',),['Wissenschaft']),
    ('w wie wissen',('ard','das erste'),['Wissenschaft']),
    ('planet e.',('zdf',),['Wissenschaft']),
    ('puls',('srf',),['Wissenschaft']),
    ('ttt - titel thesen temperamente',('ard','das erste'),['Kultur']),   # Mac-Prüfung 0.6.183 (e): 402 ohne Genre
    ('ttt',('ard','das erste'),['Kultur']),
)
def magazine_genres(name,channel):
    """Genres of a known science/technology magazine (exact name, its own channel), else []."""
    import catalog
    want=catalog.key(name);where=str(channel or '').casefold()
    for title,channels,genres in MAGAZINE_GENRES:
        if want==catalog.key(title) and any(where==c or where.startswith(c+' ') or where.startswith(c+'-') for c in channels):
            return list(genres)
    return []
NEWS_NAMES=re.compile(r'(?i)\b(?:hessenschau|abendschau|rbb24|lokalzeit|sachsenspiegel|nordmagazin|buten un binnen|'
                      r'der tag in berlin|brandenburg aktuell|regionalzeit|landesschau aktuell|hallo niedersachsen|'
                      r'schleswig-holstein magazin|sh magazin|hamburg journal|th(?:ü|ue)ringen journal|sachsen-anhalt heute|'
                      r'mdr sachsen-anhalt heute|aktuelle stunde|swr aktuell|rheinland-pfalz aktuell|baden-w(?:ü|ue)rttemberg aktuell|'
                      r'aktueller bericht|niedersachsen 18(?:\.|:)00|ndr info|mv heute|br24 rundschau|frankenschau aktuell)\b')

def genres(*texts,names=None):
    """Genre hints from programme texts. 0.6.98 (Mac-Prüfung 0.6.91: NACHTCAFÉ, Politik, heute, Abendschau in der
    Kinderecke): „Kinder“ only from the programme's own name (Sendereihe, Thema, Sendung) given as ``names``, never
    from a description or a single edition title – „Wenn Kinder pflegen“ in a talk show is no children's programme.
    Without ``names`` every text counts as before (callers that pass only names)."""
    text=' '.join(t for t in texts if t)
    own=' '.join(t for t in (texts if names is None else names) if t)
    out=[]
    sport=names is not None and bool(SPORT_HINT.search(own))
    news=names is not None and not sport and bool(NEWS_NAMES.search(own))
    if sport:out.append('Sport')
    if news:out.append('Nachrichten')
    for pattern,genre in GENRE_HINTS:
        if sport and genre in ('Nachrichten','Talk'):continue
        if news and genre in ('Nachrichten','Kultur'):continue
        if pattern.search(own if genre in NAME_ONLY else text):out.append(genre)
    if 'Kinder' in out and len(out)>1:
        # the name says children's programme: that is the label the Kinderecke needs, keep it within the two
        out=['Kinder']+[g for g in out if g!='Kinder']
    return out[:2]

SERIES_EDITION_TAIL=re.compile(r'(?i)\s*[|–-]\s*(?:digital\s+)?restauriert(?:e\s+fassung)?(?:\s+in\s+(?:hd|4k|uhd))?\s*$')
def series_name(name):
    """0.6.332 (BEFUND-06331 H2): the Sendereihe „Tatort Schimanski | restauriert in HD“ is the series „Tatort
    Schimanski“ – a note about the restored edition is no part of the name. Only this one trailing note goes; an
    empty rest keeps the name as it was."""
    name=str(name or '')
    short=SERIES_EDITION_TAIL.sub('',name).strip()
    return short if len(short)>=3 else name

def candidate(row,meta,info):
    """Turn programme data into a conservative catalogue candidate.

    The data describes exactly this offer, so a matching Sendereihe identifies the work with high
    confidence. Broadcast dates are never used as release years.
    """
    if not info:return None
    series=info.get('series') or ''
    topic=row.get('topic') or ''
    own_series=bool(series and not CONTAINER.search(series) and core.title_similarity(series,topic or series)>=.985 and core.title_similarity(series,info.get('title') or '')<.985)
    # 0.6.82 (Mac-Prüfung 0.6.81): the ARD page names the portal („planet schule“) as series of every programme; 256
    # works lost the series from their title („Wasserinsekten · Natur nah“) again. A portal or section is no series.
    import metadata
    if own_series and metadata.generic_topic(series):own_series=False
    hints=genres(series,topic,info.get('description','')[:300],names=(series,topic))
    base={**meta,'provider':info['provider'],'description':info.get('description') or meta.get('description',''),'genres':hints,'genre_source':'Sender (abgeleitet)' if hints else meta.get('genre_source','Unbekannt'),
          'poster':info.get('series_image') or info.get('image') or meta.get('poster',''),'year_mismatch':False,'evidence_type':'broadcaster_page','confidence':'high',
          'broadcast':info.get('broadcast',''),'channel_source':info.get('channel',''),'series_description':info.get('series_description','')}
    duration=info.get('duration');own=row.get('duration')
    runtime_agrees=bool(duration and own and abs(duration-own)<=max(120,own*.05))
    if own_series:
        title=series if core.title_similarity(series,meta.get('title') or '')<.985 else meta.get('title') or series
        title=series_name(title)
        c={**base,'title':title,'kind':'series','year':None,'reference_id':info.get('series_id') or 'reihe:'+core.hashlib.sha256(series.casefold().encode()).hexdigest()[:16],
           'episode_title':info.get('title') or meta.get('episode_title') or row.get('title',''),'similarity':max(core.title_similarity(meta.get('title') or '',series),core.title_similarity(topic,series)),
           'season':info.get('season') if info.get('season') is not None else meta.get('season'),'episode':info.get('episode') if info.get('episode') is not None else meta.get('episode'),
           'runtime_agrees':runtime_agrees,'runtime_mismatch':bool(duration and own and not runtime_agrees),'episode_scan_complete':True,
           'sender_provider':info['provider'],'sender_page_id':info.get('reference_id'),
           'sender_item_verified':bool(info.get('reference_id') and runtime_agrees
               and core.title_similarity(info.get('title') or '',row.get('title') or '')>=.85),
           'sender_evidence':'original_sender_page',
           'reason':'Sendereihe laut '+info['provider']+'; Angaben zu genau diesem Angebot.'}
        # The page is this very episode: its own numbering counts as verified episode evidence.
        c['episode_verified']=bool(runtime_agrees and
            isinstance(info.get('season'),int) and info['season']>=0 and
            isinstance(info.get('episode'),int) and info['episode']>0 and
            c.get('season')==info['season'] and c.get('episode')==info['episode'])
        return c
    # Only enrich offers already classified as films; a single news or magazine clip is no film.
    if meta.get('kind')!='movie':return None
    return {**base,'title':info.get('title') or meta.get('title'),'kind':'movie','year':None,'reference_id':info.get('reference_id'),
            'similarity':core.title_similarity(meta.get('title') or '',info.get('title') or ''),'runtime_agrees':runtime_agrees,
            'runtime_mismatch':bool(duration and own and not runtime_agrees),'episode_verified':False,'episode_title':'',
            'reason':'Einzelsendung laut '+info['provider']+'; Angaben zu genau diesem Angebot.'}
