"""Artwork enrichment independent of identity matching; never changes title IDs."""
import json,re,time,urllib.parse
from pathlib import Path
import core,diagnostics,metadata
import broadcaster
from archive_core import fanart_client
HOSTS={'assets.fanart.tv','image.tmdb.org','artworks.thetvdb.com','www.thetvdb.com','m.media-amazon.com','ia.media-imdb.com','images.justwatch.com'}|broadcaster.IMAGE_HOSTS|{'il.srgssr.ch','api-tvthek.orf.at','api-cdn.arte.tv','www.3sat.de','www.kika.de'}   # 0.6.399: site_pictures.IMAGE_HOSTS
# Portal artwork (0.5.42): Pluto TV and Netzkino deliver their covers from these hosts.
PORTAL_HOST=re.compile(r'^(?:[a-z0-9-]+\.)*(?:pluto\.tv|netzkino\.de|cloudfront\.net|rakuten\.tv|wuaki\.tv|ytimg\.com|joyn\.de|toggo\.de|imgix\.net|crunchyroll\.com|plex\.tv|servustv\.com|redbull\.com|redbull\.tv|rtlde\.bedrock\.tech|disco-api\.com|loma-cms\.com|dmax\.de|tlc\.de|filmwerte-vod\.b-cdn\.net|dailyme\.de|selocon\.com|daygent\.de|hgtv\.com)$')
def valid(url):
    p=urllib.parse.urlsplit(str(url or ''))
    return p.scheme=='https' and bool(p.hostname) and (p.hostname in HOSTS or bool(PORTAL_HOST.fullmatch(p.hostname))) and not p.username and p.port in (None,443)
def compatible(m,h):
    title=h.get('title') or h.get('name') or ''
    date=str(h.get('release_date') or h.get('first_air_date') or h.get('year') or '')
    return bool(m.get('year') and date[:4]==str(m['year']) and core.title_similarity(m['title'],title)>=.985)
NOT_FOUND=re.compile(r'(?i)\bHTTP 404\b|\b404\b.*not found|nicht gefunden')
NOT_FOUND_RETRY=7*86400   # 0.6.117: a provider without the entry is asked again after a week

def lookup(m,s):
    found={};errors=[];tmdb_id=tvdb_id=None;imdb_id=m.get('reference_id') if m.get('provider') in ('OMDb','IMDb Offline') else m.get('imdb_id')
    if s.get('tvdb') and m['kind']=='series':
        try:
            import tvdb
            def get(path,params=None):return tvdb.request(path,s['tvdb'],s.get('tvdb_pin',''),params).get('data') or {}
            sid=m.get('reference_id') if m.get('provider')=='TVDB' else None
            if not sid:
                hits=get('search',{'query':m['title'],'type':'series','language':'deu','limit':10})
                hits=[h for h in hits if compatible(m,h)]
                if len(hits)==1:sid=hits[0].get('tvdb_id')
            if sid:
                tvdb_id=sid
                d=get('series/'+str(sid)+'/extended')
                if valid(d.get('image')):found['poster']=d['image']
                if d.get('overview'):found['show_description']=str(d['overview'])
                types=get('artwork/types');types={t['id']:str(t.get('name','')).lower() for t in types}
                for a in d.get('artworks') or []:
                    name=types.get(a.get('type'),'');url=a.get('image')
                    if valid(url) and ('background' in name or 'fanart' in name):found.setdefault('fanart',url)
                if found:found['artwork_provider']='TVDB'
        except Exception as e:errors.append(core.safe_error(e))
    if s.get('tmdb') and (not m.get('discovery_enriched') or m.get('rating') is None or not all(m.get(k) or found.get(k) for k in ('poster','fanart')) or (m['kind']=='series' and not m.get('show_description'))):
        try:
            kind='tv' if m['kind']=='series' else 'movie';sid=m.get('reference_id') if m.get('provider')=='TMDB' else None
            if not sid and m.get('reference_id') and m.get('provider') in ('OMDb','IMDb Offline','TVDB'):
                source='tvdb_id' if m['provider']=='TVDB' else 'imdb_id'
                hits=core.tmdb('find/'+str(m['reference_id']),s['tmdb'],{'external_source':source}).get(kind+'_results',[])
                if len(hits)==1:sid=hits[0]['id']
            if not sid and kind=='tv' and str(m.get('sender_series_ref') or '').startswith('tt'):
                # 0.6.318: Folge über die Senderseite zugeordnet, Reihe eindeutig im IMDb-Archiv – Beschreibung/Bilder über die Nummer
                hits=core.tmdb('find/'+str(m['sender_series_ref']),s['tmdb'],{'external_source':'imdb_id'}).get('tv_results',[])
                if len(hits)==1:sid=hits[0]['id']
            if not sid:
                hits=core.tmdb('search/'+kind,s['tmdb'],{'query':m['title']}).get('results',[])
                hits=[h for h in hits if compatible(m,h)]
                if len(hits)==1:sid=hits[0]['id']
            if sid:
                tmdb_id=sid
                d=core.tmdb(kind+'/'+str(sid),s['tmdb'])
                found['networks']=[x['name'] for x in d.get('networks',[]) if x.get('name')]
                found['studios']=[x['name'] for x in d.get('production_companies',[]) if x.get('name')]
                imdb_id=imdb_id or d.get('imdb_id')
                if not imdb_id and s.get('omdb') and not metadata.omdb_status(s['omdb'])['paused']:
                    imdb_id=core.tmdb(kind+'/'+str(sid)+'/external_ids',s['tmdb']).get('imdb_id')
                if kind=='tv' and d.get('overview'):found['show_description']=str(d['overview'])  # German (de-DE) beats TVDB default language
                if d.get('vote_average') is not None:found.update(rating=d['vote_average'],votes=d.get('vote_count'),rating_source='TMDB')
                for field,key,size in [('poster','poster_path','w500'),('fanart','backdrop_path','w1280')]:
                    if not found.get(field) and str(d.get(key) or '').startswith('/'):
                        found[field]='https://image.tmdb.org/t/p/'+size+d[key]
                found['artwork_provider']=('TVDB + TMDB' if found.get('artwork_provider') else 'TMDB')
        except Exception as e:errors.append(core.safe_error(e))
    if imdb_id:found['imdb_id']=imdb_id
    if fanart_keys(s):
        try:fanart_lookup(m,s,found,imdb_id,tmdb_id,tvdb_id)
        except Exception as e:errors.append(core.safe_error(e))
    if s.get('omdb') and imdb_id and not m.get('ratings') and not metadata.omdb_status(s['omdb'])['paused']:
        try:
            d=metadata.omdb({'i':imdb_id},s['omdb'])
            if d and d.get('imdbID')==imdb_id and d.get('Type')==m['kind']:
                found['ratings']=metadata.parse_ratings(d)
        except Exception as e:errors.append(core.safe_error(e))
    return found,errors

def fanart_keys(s):
    """Fanart.tv (0.5.56, from ArchiveMedia v0.10.53): project key and/or personal client key."""
    return bool(s.get('fanart') or s.get('fanart_personal'))

def _fanart_fetch(request):
    headers={k:v for k,v in request.header_items() if k.lower()!='user-agent'}
    with core.open_url(request.full_url,headers=headers,timeout=12) as response:
        if urllib.parse.urlsplit(response.geturl()).hostname!='webservice.fanart.tv':
            raise ValueError('Fanart.tv: unzulässige Weiterleitung')
        content=response.read(1024*1024+1)
    if len(content)>1024*1024:raise ValueError('Fanart.tv: Antwort zu groß')
    return json.loads(content)

def fanart_lookup(m,s,found,imdb_id=None,tmdb_id=None,tvdb_id=None):
    """Posters, backgrounds and logos for an already identified work.

    Only queried with a known IMDb/TVDB/TMDB ID; Fanart.tv must not contradict
    that ID. Images are reference artwork, never proof of a concrete video file.
    """
    kind=m.get('kind')
    if kind not in ('movie','series'):return None
    if m.get('provider')=='TVDB' and not tvdb_id:tvdb_id=m.get('reference_id')
    if m.get('provider')=='TMDB' and not tmdb_id:tmdb_id=m.get('reference_id')
    ids=[('tvdb',tvdb_id),('imdb',imdb_id),('tmdb',tmdb_id)] if kind=='series' else [('imdb',imdb_id),('tmdb',tmdb_id)]
    for source,ident in ids:
        ident=str(ident or '').strip()
        if not ident:continue
        try:result=fanart_client.lookup(kind,ident,source=source,project_key=s.get('fanart',''),personal_key=s.get('fanart_personal',''),fetch=_fanart_fetch)
        except ValueError as e:
            if 'Ungültig' in str(e):continue
            raise
        found['fanart_checked']=True
        if not result or result.get('confidence')=='conflict':
            if result:found['fanart_conflict']=result.get('reason')
            continue
        images=result.get('images') or {}
        used=False
        for field,key in (('poster','poster'),('fanart','background'),('logo','logo')):
            url=(images.get(key) or {}).get('url')
            if valid(url) and not (m.get(field) or found.get(field)):found[field]=url;used=True
        if used:
            prov=found.get('artwork_provider')
            found['artwork_provider']=prov+' + Fanart.tv' if prov and 'Fanart.tv' not in prov else (prov or 'Fanart.tv')
        return result
    return None

def save_image(url,stem):
    if not valid(url):return False
    stem=Path(stem)
    # Names like 'Mr. Robot - (2015) - …-poster' contain dots: append, never replace a "suffix".
    named=lambda ext:stem.with_name(stem.name+ext)
    if any(named(ext).exists() for ext in ('.jpg','.png')):return True
    try:
        with core.open_url(url) as response:data=response.read(12*1024*1024+1)
        if len(data)>12*1024*1024:return False
        suffix='.jpg' if data.startswith(b'\xff\xd8\xff') else '.png' if data.startswith(b'\x89PNG\r\n\x1a\n') else None
        if not suffix:return False
        temp=named(suffix+'.part');dest=named(suffix)
        try:
            with temp.open('xb') as f:f.write(data)
            try:core.publish_exclusive(temp,dest)
            except FileExistsError:pass
        finally:temp.unlink(missing_ok=True)
        return True
    except (OSError,ValueError,TimeoutError):return False

def apply(m,found):
    for field in ('poster','fanart','logo'):
        # 0.6.398: das TVDB-Platzhalterbild (…/images/missing/…) ist kein Bild und wird nicht mehr gespeichert
        if found.get(field) and not m.get(field) and '/images/missing/' not in str(found[field]):m[field]=found[field]
    if m.get('rating') is None and found.get('rating') is not None:
        for field in ('rating','votes','rating_source'):m[field]=found.get(field)
    for field in ('networks','studios','ratings','imdb_id','discovery_enriched','fanart_checked'):
        if found.get(field):m[field]=found[field]
    if found.get('show_description') and not m.get('show_description'):m['show_description']=found['show_description']
    m['artwork_provider']=found.get('artwork_provider',m.get('artwork_provider',''))

def share_series(c,row,m,found):
    """Apply one series lookup to all episodes of the same series instead of repeating it per episode."""
    if m.get('kind')!='series' or not row['show_key'] or not m.get('reference_id'):return 0
    count=0;until=time.time()+(NOT_FOUND_RETRY if found.get('not_found') else 86400)
    for peer in c.execute("SELECT id,meta FROM works WHERE show_key=? AND id!=? AND state IN ('manual','matched','identified')",(row['show_key'],row['id'])).fetchall():
        own=json.loads(peer['meta'])
        if own.get('kind')!='series' or own.get('provider')!=m.get('provider') or own.get('reference_id')!=m.get('reference_id'):continue
        before=json.dumps(own,sort_keys=True);apply(own,found)
        if json.dumps(own,sort_keys=True)!=before:c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(own),peer['id']))
        c.execute('INSERT OR REPLACE INTO artwork_checks VALUES(?,?)',(peer['id'],until));count+=1
    return count

def run_once(service):
    config=service.settings()
    if not config.get('auto_metadata',True) or not (config.get('tvdb') or config.get('tmdb') or config.get('omdb') or fanart_keys(config)):return False
    with service.db() as c:
        row=c.execute("SELECT w.* FROM works w LEFT JOIN artwork_checks a ON a.work_id=w.id WHERE w.state IN ('manual','matched','identified') AND (a.next_try IS NULL OR a.next_try<?) AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1) ORDER BY COALESCE(a.next_try,0),w.updated DESC LIMIT 1",(time.time(),)).fetchone()
        if not row:return False
        original=row['meta'];m=json.loads(original)
        # Reserve briefly while lookup runs. A database lock must not make this
        # artwork disappear from the queue for 24 hours.
        c.execute('INSERT OR REPLACE INTO artwork_checks VALUES(?,?)',(row['id'],time.time()+300))
    if m.get('discovery_enriched') and m.get('poster') and m.get('fanart') and m.get('rating') is not None and (not config.get('omdb') or m.get('ratings')) and (m['kind']!='series' or m.get('show_description')) and (not fanart_keys(config) or m.get('fanart_checked') or m.get('logo')):
        with service.db() as c:c.execute('UPDATE artwork_checks SET next_try=? WHERE work_id=?',(time.time()+86400,row['id']))
        return True
    key=core.hashlib.sha256(json.dumps([m.get('provider'),m.get('reference_id'),m['kind'],m['title'],m.get('year'),bool(config.get('tmdb')),bool(config.get('tvdb')),bool(config.get('omdb')),fanart_keys(config),'v0556'],sort_keys=True).encode()).hexdigest()
    with service.db() as c:cache=c.execute('SELECT payload,checked FROM artwork_cache WHERE id=? AND checked>?',(key,time.time()-NOT_FOUND_RETRY)).fetchone()
    if cache and not json.loads(cache[0]).get('not_found') and cache[1]<=time.time()-86400:cache=None
    missing=[]
    if cache:found,errors=json.loads(cache[0]),[]
    else:
        found,errors=lookup(m,config)
        # 0.6.117 (Langzeitdiagnose Air 23.11.2026: „The True Story of…“ 1.002× in 22 h bei TVDB mit HTTP 404, 7 Krimi-
        # Reihen je 22×): „gibt es dort nicht“ is an answer, not a failure. It is cached for NOT_FOUND_RETRY and shared
        # by every work with the same lookup key, instead of a new request for each of them every hour.
        missing=[e for e in errors if NOT_FOUND.search(str(e))];errors=[e for e in errors if not NOT_FOUND.search(str(e))]
        if missing and not errors:found['not_found']=missing[:3]
        if not errors and found:found['discovery_enriched']=True
        if not errors:
            with service.db() as c:c.execute('INSERT OR REPLACE INTO artwork_cache VALUES(?,?,?)',(key,json.dumps(found),time.time()))
    shared=0
    with service.db() as c:
        current=c.execute('SELECT meta FROM works WHERE id=?',(row['id'],)).fetchone()
        if current and current[0]==original:
            apply(m,found)
            c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),row['id']))
            if not errors:shared=share_series(c,row,m,found)
    with service.db() as c:
        c.execute('UPDATE artwork_checks SET next_try=? WHERE work_id=?',
                  (time.time()+(3600 if errors else NOT_FOUND_RETRY if found.get('not_found') else 86400),row['id']))
    service.artwork_checked+=1+shared
    # Cache hits repeat a known result; logging each of them crowded real events out of the rotating log.
    if (not cache or errors) and (shared or log_due(m['title'],errors)):
        diagnostics.event('artwork_checked',title=m['title'],poster=bool(m.get('poster')),fanart=bool(m.get('fanart')),errors=errors,shared=shared,not_found=missing)
    return True

# 0.6.213 (Björn 1.12.2026: „im Bereich der öffentlich-rechtlichen Mediathek sind immer noch viele Filme ohne Titel[bild]“;
# Probe M4: 1.609 von 5.633 Filmen ohne Cover, 938 davon erkannt – TMDB/fanart.tv haben für viele Fernsehfilme kein
# Poster, die Filmliste liefert keine Bilder): dann das Bild der eigenen Sendung von der ARD- bzw. ZDF-Mediathek, über
# dieselbe gedrosselte Abfrage wie die Kinderecke-Bilder (broadcaster.lookup_limited, purpose 'pictures'). 3sat, arte,
# ORF, SRF und KiKA haben keine freigegebene Schnittstelle und bleiben ohne Abfrage.
SENDER_PICTURE_OFFERS=3
def sender_picture(service,wid):
    """(Bildadresse oder '', angehalten, gefragt, Weg) für einen Film aus seinen ARD-/ZDF-Angeboten; angehalten = Sender
    pausiert oder Stundenlimit erreicht (später erneut); gefragt=False, wenn kein Angebot abgefragt werden konnte."""
    import broadcaster
    try:
        with service.db() as c:
            rows=[json.loads(p) for (p,) in c.execute(
                'SELECT payload FROM offers WHERE work_id=? AND active=1 ORDER BY special IS NOT NULL AND special<>\'\',rank DESC LIMIT 12',(wid,))]
    except Exception:return '',False,False,''
    rows=[r for r in rows if isinstance(r,dict) and (broadcaster.reference(r) or broadcaster.zdf_page(r))][:SENDER_PICTURE_OFFERS]
    asked=False
    for r in rows:
        try:url,tried,how=broadcaster.picture_limited(r)
        except broadcaster.Unavailable:return '',True,asked,''
        except Exception:
            asked=True;continue
        asked=asked or tried
        if url and valid(url):return url,False,True,how
    return '',False,asked,''

# 0.6.215 (BEFUND-06211-06213: nach 25 min 0 Senderbilder – die Bildprüfung nimmt Werke nach Fälligkeit und Änderungszeit,
# zehntausende Serienfolgen kamen zuerst, kein Film): eigener kleiner Durchgang nur für Filme ohne Bild mit ARD-/ZDF-Angebot,
# alle 10 min höchstens SENDER_BATCH Filme. Das Senderbild ist das Bild des eigenen Angebots und passt daher auch zu Filmen,
# die noch „prüfen“ sind. Ergebnis (auch „kein Bild“) in meta.sender_picture_at; nach SENDER_RETRY erneut.
# 0.6.216 (BEFUND-06215): 30 je Durchgang (Stundenlimit je Sender bremst ohnehin); ein Film, bei dem kein Angebot abgefragt
# werden konnte (Adresse unbekannter Form), wird nicht als „gefragt“ markiert, sondern nur für diesen Erkennungsstand
# (SENDER_REF_LEVEL) zurückgestellt – nach einem Update, das mehr Adressen kennt, kommt er wieder dran. Markierungen von
# 0.6.215 (ohne sender_picture_v) zählen nicht: diese Filme werden einmal neu gefragt.
SENDER_BATCH=30
SENDER_EVERY=600
SENDER_RETRY=7*86400
SENDER_REF_LEVEL=2
SENDER_STATES=('matched','manual','identified','review','retry','pending')
LAST_SENDER={'at':0.0,'stopped':False}

def sender_candidates(c,now,limit):
    marks=','.join('?'*len(SENDER_STATES))
    return [r[0] for r in c.execute(
        "SELECT w.id FROM works w WHERE w.kind='movie' AND w.state IN ("+marks+") "
        "AND COALESCE(json_extract(w.meta,'$.poster'),'')='' "
        "AND (COALESCE(json_extract(w.meta,'$.sender_picture_at'),0)<? OR COALESCE(json_extract(w.meta,'$.sender_picture_v'),0)<?) "
        "AND COALESCE(json_extract(w.meta,'$.sender_picture_unasked'),0)<? "
        "AND EXISTS(SELECT 1 FROM offers o WHERE o.work_id=w.id AND o.active=1 "
        "AND (o.payload LIKE '%ardmediathek.de/%' OR o.payload LIKE '%://www.zdf.de/%' OR o.payload LIKE '%://zdf.de/%')) "
        "ORDER BY w.updated DESC LIMIT ?",(*SENDER_STATES,now-SENDER_RETRY,SENDER_REF_LEVEL,SENDER_REF_LEVEL,limit))]

def sender_pictures(service,now=None,limit=SENDER_BATCH):
    """Ein Durchgang; gibt (gefunden, gefragt, angehalten) zurück."""
    now=time.time() if now is None else now
    if not service.settings().get('auto_metadata',True):
        LAST_SENDER.update(at=now,stopped=False);return 0,0,False
    with service.db() as c:
        shrink_zdf_pictures(c)
        ids=sender_candidates(c,now,limit)
    found=asked=unasked=page=0;stopped=False
    for wid in ids:
        url,stopped,tried,how=sender_picture(service,wid)
        if stopped:break
        asked+=1 if tried else 0;unasked+=0 if tried else 1;page+=1 if how=='page' else 0
        with service.db() as c:
            row=c.execute('SELECT meta FROM works WHERE id=?',(wid,)).fetchone()
            if not row:continue
            m=json.loads(row[0] or '{}')
            if m.get('poster'):continue
            if tried:
                m['sender_picture_at']=now;m['sender_picture_v']=SENDER_REF_LEVEL;m.pop('sender_picture_unasked',None)
            else:
                m['sender_picture_unasked']=SENDER_REF_LEVEL
            if url:m.update(poster=url,poster_source='Sender');found+=1
            c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),wid))
    LAST_SENDER.update(at=now,stopped=stopped)
    # 0.6.242: Senderbilder lokal zwischenspeichern (sender_images) – neue zuerst, dann ältere ohne Datei
    try:
        import sender_images
        with service.db() as c:urls=sender_images.missing_posters(c,service.root)
        cached,_=sender_images.prefetch(service.root,urls)
        if cached:diagnostics.event('film_sender_pictures_cached',files=cached)
    except Exception:
        pass
    if ids:
        diagnostics.event('film_sender_pictures',found=found,asked=asked,unasked=unasked,from_page=page,
                          candidates=len(ids),stopped=stopped)
        if found:
            try:
                import catalog
                catalog.invalidate_listings()
            except Exception:
                pass
    return found,asked,stopped

# 0.6.397 (Björn 11.12.2026: „es gibt immer noch viele Serien, die kein Bild anzeigen“; PROBE-06397-KACHELBILDER: 3.801 von
# 7.549 Serienkacheln ganz ohne Bild – 2.591 Sendungsablagen und 394 „prüfen“ haben keinen Bildweg, bei 808 erkannten liefern
# die Anbieter kein Poster, die Filmliste liefert keine Bilder; 1.330 haben ein ARD-/ZDF-Angebot): eine Serienkachel, in der
# kein Werk ein Bild trägt, bekommt das Bild der Sendung (ARD: Sendungsbild vor Folgenbild, ZDF: Programmdaten bzw.
# Vorschaubild der Seite) über dieselbe gedrosselte Abfrage wie Filme und Kinderecke. Gespeichert am Werk des befragten
# Angebots (poster_source 'Sender', tile_picture); die Kachel zeigt es über catalog.tile_poster. Je Kachel ein Versuch,
# Ergebnis (auch „kein Bild“, „kein ARD-/ZDF-Angebot“) in tile_picture_checks, nach TILE_RETRY erneut.
TILE_BATCH=12            # Abfragen je Durchgang (alle SENDER_EVERY); Filme und Kinderecke teilen sich das Stundenlimit
TILE_LOOK=200            # Kacheln je Durchgang höchstens ansehen (ohne ARD-/ZDF-Angebot kostet eine nur eine Datenbankfrage)
TILE_OFFERS=2
TILE_RETRY=7*86400
TILE_SCAN_EVERY=6*3600
TILE_QUEUE={'at':None,'keys':[]}
TILE_CHECKS_MARK='tile_checks_v06399'
TILE_OFFER_SQL="(o.payload LIKE '%ardmediathek.de/%' OR o.payload LIKE '%://www.zdf.de/%' OR o.payload LIKE '%://zdf.de/%')"

def tile_candidates(c,now):
    """show_key aller Serienkacheln, in denen kein Werk ein Bild trägt und deren letzter Versuch abgelaufen ist (große zuerst)."""
    c.execute('CREATE TABLE IF NOT EXISTS tile_picture_checks(show_key TEXT PRIMARY KEY,next_try REAL)')
    import catalog
    if not catalog.get_state(c,TILE_CHECKS_MARK,None):
        # 0.6.399: Vermerke aus 0.6.397/0.6.398 („kein ARD-/ZDF-Angebot“, 7 Tage) einmal verwerfen – die Kacheln von SRF, ORF,
        # ARTE, 3sat und KiKA haben jetzt einen Bildweg
        c.execute('DELETE FROM tile_picture_checks');catalog.set_state(c,TILE_CHECKS_MARK,True)
    return [r[0] for r in c.execute("""SELECT w.show_key FROM works w LEFT JOIN tile_picture_checks t ON t.show_key=w.show_key
        WHERE w.kind='series' AND w.show_key<>'' AND (t.next_try IS NULL OR t.next_try<?) GROUP BY w.show_key
        HAVING SUM(CASE WHEN json_valid(w.meta) AND COALESCE(json_extract(w.meta,'$.poster'),'')<>''
            AND json_extract(w.meta,'$.poster') NOT LIKE '%/images/missing/%' THEN 1 ELSE 0 END)=0
        ORDER BY COUNT(*) DESC,w.show_key""",(now,))]

def tile_offers(c,show):
    """[(Werk, Angebot)] – aktive ARD-/ZDF-Angebote der Kachel, die sich abfragen lassen; 0.6.399: gibt es keines, die
    Angebote mit einer Seite bei SRF, ORF, ARTE, 3sat oder KiKA (site_pictures)."""
    import broadcaster,site_pictures
    out=[]
    for wid,payload in c.execute('SELECT o.work_id,o.payload FROM offers o JOIN works w ON w.id=o.work_id WHERE w.show_key=? AND o.active=1 AND '
                                 +TILE_OFFER_SQL+' ORDER BY o.rank DESC,o.id LIMIT 12',(show,)):
        try:row=json.loads(payload)
        except ValueError:continue
        if isinstance(row,dict) and (broadcaster.reference(row) or broadcaster.zdf_page(row)):out.append((wid,row))
        if len(out)>=TILE_OFFERS:break
    if out:return out
    for wid,payload in c.execute('SELECT o.work_id,o.payload FROM offers o JOIN works w ON w.id=o.work_id WHERE w.show_key=? AND o.active=1 AND '
                                 +site_pictures.OFFER_SQL+' ORDER BY o.seen DESC,o.id LIMIT 12',(show,)):
        try:row=json.loads(payload)
        except ValueError:continue
        if isinstance(row,dict) and site_pictures.site(row):out.append((wid,row))
        if len(out)>=TILE_OFFERS:break
    return out

def tile_pictures(service,now=None,batch=None):
    """Ein Durchgang; gibt (gefunden, gefragt, angehalten) zurück."""
    import broadcaster,site_pictures
    now=time.time() if now is None else now;batch=TILE_BATCH if batch is None else batch
    if not service.settings().get('auto_metadata',True):return 0,0,False
    if not TILE_QUEUE['keys'] and (TILE_QUEUE['at'] is None or now-TILE_QUEUE['at']>=TILE_SCAN_EVERY):
        with service.db() as c:TILE_QUEUE.update(at=now,keys=tile_candidates(c,now))
    found=asked=unasked=looked=0;stopped=False
    while TILE_QUEUE['keys'] and asked<batch and looked<TILE_LOOK and not stopped:
        show=TILE_QUEUE['keys'][0];looked+=1
        with service.db() as c:
            c.execute('CREATE TABLE IF NOT EXISTS tile_picture_checks(show_key TEXT PRIMARY KEY,next_try REAL)')
            offers=tile_offers(c,show)
        url='';tried=False;owner=None
        for wid,row in offers:
            try:
                if site_pictures.site(row):url,did=site_pictures.picture_limited(row)
                else:url,did,_=broadcaster.picture_limited(row,series=True)
            except broadcaster.Unavailable:
                stopped=True;break
            except Exception:
                tried=True;continue
            tried=tried or did
            if url and valid(url):
                owner=wid;break
            url=''
        if stopped:break
        TILE_QUEUE['keys'].pop(0)
        asked+=1 if tried else 0;unasked+=0 if tried else 1
        with service.db() as c:
            if owner:
                row=c.execute('SELECT meta FROM works WHERE id=?',(owner,)).fetchone()
                m=json.loads(row[0] or '{}') if row else None
                if m is not None and (not m.get('poster') or '/images/missing/' in str(m.get('poster'))):
                    m.update(poster=url,poster_source='Sender',tile_picture=1)
                    c.execute('UPDATE works SET meta=? WHERE id=?',(json.dumps(m),owner));found+=1
            c.execute('INSERT OR REPLACE INTO tile_picture_checks VALUES(?,?)',(show,now+TILE_RETRY))
    if looked:
        diagnostics.event('tile_sender_pictures',found=found,asked=asked,unasked=unasked,left=len(TILE_QUEUE['keys']),stopped=stopped)
        if found:
            try:
                import catalog
                catalog.invalidate_listings()
            except Exception:
                pass
    return found,asked,stopped

def shrink_zdf_pictures(c):
    """0.6.218, einmal: schon gespeicherte ZDF-Senderbilder in der kleinen Fassung (broadcaster.zdf_small)."""
    import broadcaster
    import catalog
    if catalog.get_state(c,'zdf_small_v06219',False):return 0   # 0.6.219: noch einmal für „~original“
    done=0
    for wid,url in c.execute("SELECT id,json_extract(meta,'$.poster') FROM works WHERE kind='movie' AND json_valid(meta) "
                             "AND json_extract(meta,'$.poster_source')='Sender' AND json_extract(meta,'$.poster') LIKE '%zdf.de/%~%'").fetchall():
        small=broadcaster.zdf_small(url)
        if small!=url:
            done+=c.execute("UPDATE works SET meta=json_set(meta,'$.poster',?) WHERE id=?",(small,wid)).rowcount
    catalog.set_state(c,'zdf_small_v06219',{'works':done,'at':time.time()})
    if done:diagnostics.event('film_sender_pictures_resized',works=done)
    return done

def sender_pictures_due(now=None):
    now=time.time() if now is None else now
    return now-LAST_SENDER['at']>=(SENDER_EVERY if not LAST_SENDER['stopped'] else 3*SENDER_EVERY)

# 0.6.121 (Langzeitdiagnose Air 23.11.2026, N-F): artwork_checked filled 73 % of the protocol, so 8 × 4 MB covered only
# 44 hours. A failing title is logged once a day, a success that shared images always, other successes as every
# LOG_EVERY-th sample; counts stay in status.json.
LOG_EVERY=25
_LOGGED={};_SUCCESSES=[0]
def log_due(title,errors):
    if errors:
        mark=(str(title),time.strftime('%Y-%m-%d'))
        if mark in _LOGGED:return False
        if len(_LOGGED)>20000:_LOGGED.clear()
        _LOGGED[mark]=1;return True
    _SUCCESSES[0]+=1
    return _SUCCESSES[0]%LOG_EVERY==1
