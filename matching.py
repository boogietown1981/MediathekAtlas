"""Shared conservative evidence gates for provider fallback and catalogue writes."""
import re
ORDER=('IMDb Offline','TVDB','TMDB','OMDb','Wikidata')

def _norm(s):
    import title_norm
    return title_norm.strict(s or '')

def short_name_blocked(meta,c):
    """0.6.253 (BEFUND-06251-06252 D1): ein Werk, dem der Kurzname-Lauf die IMDb-Reihe abgesprochen hat (catalog.
    reseed_short_name_series, meta.short_name_block), bekommt dieselbe Reihe auch nicht über einen anderen Anbieter: gleiche
    Kennung, oder gleicher Name und gleiches Startjahr. Eine bestätigte Folge hebt das auf."""
    blk=(meta or {}).get('short_name_block')
    if not isinstance(blk,dict) or c.get('kind')!='series' or c.get('episode_verified'):return False
    if blk.get('ref') and str(c.get('reference_id') or '')==str(blk['ref']):return True
    try:year=int(c.get('year') or 0)
    except (TypeError,ValueError):year=0
    return bool(blk.get('year')) and year==blk['year'] and _norm(c.get('title')) in set(blk.get('names') or [])
# 0.6.331 (Björns Nachtauftrag 8.12.; Stichprobe PROBE-06320-OFFENE-TITEL: 49 von 400 offenen Filmen hatten als einzigen Vorschlag
# die Sendereihe von der Seite des Senders – „Zweieinhalb Tote – Die Bestatterin“, „Junge Liebe · Der Ranger (5)“, „Gäste zum
# Kaffee | MDR um 4“ – und blieben „prüfen“, weil das Werk aus einem Wort der Beschreibung („Fernsehfilm“, „Komödie“) als Film
# vorbelegt war). Die Angabe des Senders zu GENAU diesem Angebot wiegt schwerer als das Wort: die Sendereihe widerspricht dann
# nicht. Dasselbe Angebot ohne das Wort wird seit jeher so eingeordnet; Reihenfilme bleiben über mark_series_films unter Filme.
# Nicht für Filmplätze („FilmMittwoch im Ersten“, „DoX – Der Dokumentarfilm im BR“, „ARD Debüt“, „Max Ophüls Preis“), Rubriken,
# Werke mit eigener Kennung, mit Jahr des Senders im Titel oder mit Filmrubrik des Senders.
DIRECTOR_ISSUE='Regie widerspricht der Senderangabe'
# 0.6.341 (BEFUND-06340 H1: PHOENIX „Sydney“, 43 min, „Film von Cameron Bennett“ → US-Sitcom „Sydney“ 1990; „St. Tropez“ →
# „Sous le soleil“; „Der Strafverteidiger“ → „Judd for the Defense“): der Sender nennt das Video einen Film mit Regie –
# eine gleichnamige Serie ohne bestätigte Folge ist dann kein Treffer (catalog.film_named_series setzt das Merkmal).
# 0.6.361 (PROBE-06361-HALTEGRUND: SRF „nachtwach“ – Ausgabe „Bald“ → Spielfilm „Bald“ 2024)
SENDUNG_FILM_ISSUE='Beitrag einer Sendung – gleichnamiger Film ohne Laufzeitbeleg'
SENDUNG_SERIES_ISSUE='Beitrag einer Sendung – gleichnamige Serie ohne bestätigte Folge'
COUNTED_PARTS_ISSUE='Sender zählt Teil n von N (ab drei Teilen) – eine Serie, kein gleichnamiger Film'
FILM_UNPROVEN_ISSUE='Sender nennt einen Film mit Regie – gleichnamiger Film ohne Beleg (Regie, Jahr oder Laufzeit)'
FILM_NOT_SERIES_ISSUE='Sender nennt einen Film mit Regie – gleichnamige Serie nur mit bestätigter Folge'
# 0.6.346 (BEFUND-06345 H1: SRF nachtwach „Bald“, 52 min Publikumsgespräch → IMDb-Serie „Bald“, 8-Minuten-Comedy; H3: zwei
# Dokumentarfilme → IMDb-Reihe „phoenix history“, der Sendeplatz): catalog.series_guards setzt die Merkmale.
SERIES_RUNTIME_FAR_ISSUE='Langes Video, die gleichnamige Serie hat nur kurze Folgen – nur mit bestätigter Folge'
SENDER_SLOT_ISSUE='Sendeplatz des Senders, keine Sendung – nur mit bestätigter Folge'
SENDER_REIHE_FILM_SLOT=re.compile(r'(?i)film|kino|cinema|deb[üu]t|preis|festival|dokumentar|\bdoku\b|\bdox\b|premiere|highlights|klassiker')
# 0.6.332 (BEFUND-06331 H1): programmes of their own whose name only sounds like a film slot. Confirmed by hand on
# the Mac copy; a further name needs the same check, never a looser pattern.
SENDER_REIHE_OWN_SHOWS=frozenset({'cinema strikes back'})
def sender_reihe_for_film(meta,c):
    if meta.get('kind')!='movie' or c.get('kind')!='series':return False
    if c.get('evidence_type')!='broadcaster_page' or c.get('confidence')!='high':return False
    if not str(c.get('reason') or '').startswith('Sendereihe laut'):return False
    if meta.get('reference_id') or meta.get('provider') not in (None,'','MediathekViewWeb'):return False
    if str(meta.get('reason') or '').startswith('Film laut Sender'):return False
    import metadata
    title=str(c.get('title') or '')
    if not title or metadata.generic_topic(title):return False
    if SENDER_REIHE_FILM_SLOT.search(title) and ' '.join(title.casefold().split()) not in SENDER_REIHE_OWN_SHOWS:return False
    if metadata.film_suffix_year(meta.get('title')):return False
    return True
def issues(meta,c,work_only=False):
    errors=[]
    if meta.get('kind') in ('movie','series') and c.get('kind')!=meta['kind'] and not sender_reihe_for_film(meta,c):
        errors.append('Medienart widerspricht der Quelle')
    # 0.6.353: catalog.spelling_explained – derselbe Film, nur anders geschrieben (Artikel, Satzzeichen, Fortsetzungszahl)
    if c.get('similarity',0)<.985 and not c.get('title_spelling'):errors.append('Titel nicht eindeutig genug')
    if (c.get('year_mismatch') or (meta.get('year') and c.get('year') and meta['year']!=c['year'])) and not year_close(meta,c) and not c.get('year_explained'):
        errors.append('Erscheinungsjahr widersprüchlich')
    # 0.6.263 (Mac-Befund 0.6.262: „The Four Seasons (2002)“ stand auf tt4009722 – IMDb-Eintrag ohne Jahr, ohne Laufzeit, ohne
    # Bewertung): ein Film mit bekanntem Jahr wird keinem IMDb-Archiv-Film zugeordnet, der weder Jahr noch Laufzeit kennt –
    # gleicher Name allein ist kein Beleg. Mit Kennung aus der NFO (reason) bleibt er erlaubt.
    if (meta.get('kind')=='movie' and meta.get('year') and c.get('kind')=='movie' and c.get('provider')=='IMDb Offline'
            and not c.get('year') and not reference_runtime(c) and 'NFO' not in str(c.get('reason') or '')):
        errors.append('IMDb-Eintrag ohne Jahr und Laufzeit – Name allein ist kein Beleg')
    # Short clips may share a valid *show* title. They can receive the series
    # identity, but never a verified full-episode identity.
    suspicious=bool(c.get('video_role_needs_review'))
    if suspicious and not work_only:errors.append('Video ist vermutlich Trailer/Ausschnitt, nicht vollständige Folge')
    if c.get('identity_contradicted'):errors.append('Gleichnamige alte Miniserie, keine bestätigte Folge')
    if c.get('magazine_contradicted') and not c.get('episode_verified'):
        errors.append('Bekanntes Magazin des Senders – gleichnamige Datenbank-Serie nur mit bestätigter Folge')
    if short_name_blocked(meta,c):errors.append('Dieselbe Reihe wie die widerlegte IMDb-Kennung (nur Kurzname, Laufzeit passt nicht)')
    if c.get('runtime_mismatch') and not (work_only and suspicious and c.get('kind')=='series'):
        errors.append('Laufzeit widersprüchlich')
    # 0.6.340 (PROBE-06340-FILM-VON): der Sender nennt die Regie, IMDb führt für diesen Film eine andere – 28 von 30 offenen
    # Fällen waren ein anderer Film (Alhambra, Che Guevara, Pearl Harbor). Bleibt „prüfen“, wird nicht verworfen.
    if c.get('kind')=='movie' and c.get('director_agrees') is False:errors.append(DIRECTOR_ISSUE)
    if c.get('kind')=='movie' and c.get('film_unproven'):errors.append(FILM_UNPROVEN_ISSUE)
    if c.get('kind')=='movie' and c.get('sendung_film_unproven'):errors.append(SENDUNG_FILM_ISSUE)
    if c.get('kind')=='movie' and c.get('counted_parts_film'):errors.append(COUNTED_PARTS_ISSUE)
    if c.get('kind')=='series' and c.get('sendung_series_unproven') and not c.get('episode_verified'):errors.append(SENDUNG_SERIES_ISSUE)
    if c.get('kind')=='series' and not c.get('episode_verified'):
        if c.get('series_runtime_far'):errors.append(SERIES_RUNTIME_FAR_ISSUE)
        if c.get('sender_slot'):errors.append(SENDER_SLOT_ISSUE)
    if c.get('kind')=='series' and c.get('film_director_named') and not c.get('episode_verified') and meta.get('kind')!='series':
        errors.append(FILM_NOT_SERIES_ISSUE)
    if not (c.get('kind')=='movie' and c.get('director_agrees') is False) and clip_as_film(c):errors.append('Kurzer Ausschnitt, kein vollständiger Film')
    if c.get('kind')=='series':
        for field in ('season','episode'):
            if meta.get(field) is not None and c.get(field) is not None and meta[field]!=c[field]:errors.append('Staffel/Folge widersprüchlich')
        if c.get('episode_scan_complete') is False and c.get('episode_verified'):errors.append('Episodenprüfung unvollständig')
    return errors

# 0.6.218 (BEFUND-06217: ZDF „Jurassic Park“ – ein Ausschnitt von 168 s – stand als Film „Jurassic Park“ (identified); ein
# Kandidat ohne bekannte Laufzeit (TMDB-Suche) prüft keine Laufzeit): ein Video unter CLIP_MAX_SECONDS wird nur dann ein
# Film-Werk, wenn die Quelle selbst einen kurzen Film nennt (Laufzeit ≤ SHORT_FILM_MAX_SECONDS). Echte Kurzfilme mit
# bekannter Laufzeit bleiben; ohne Laufzeit bleibt das Video offen („prüfen“), statt einem Spielfilm zugeordnet zu werden.
CLIP_MAX_SECONDS=600
SHORT_FILM_MAX_SECONDS=40*60

def reference_runtime(c):
    for key in ('imdb_runtime_seconds','reference_runtime_seconds','expected_runtime_seconds'):
        try:value=float(c.get(key) or 0)
        except (TypeError,ValueError):value=0
        if value>0:return value
    return 0

def clip_as_film(c):
    if c.get('kind')!='movie':return False
    try:duration=float(c.get('source_duration_seconds') or 0)
    except (TypeError,ValueError):return False
    if not 0<duration<CLIP_MAX_SECONDS:return False
    ref=reference_runtime(c)
    return not (ref and ref<=SHORT_FILM_MAX_SECONDS)

def year_close(meta,c):
    """0.6.97 (Mac-Abfrage Runde 6: 113+20 IMDb- und 145 TMDB-Filme „prüfen“ nur wegen des Jahres): the broadcaster
    names the production year („Spielfilm Deutschland 2015“), IMDb the release year (2016, „Im Zweifel“). One year
    apart with an exact title and an agreeing running time is the same film."""
    try:a=int(meta.get('year'));b=int(c.get('year'))
    except (TypeError,ValueError):return False
    # 0.6.108 (Mac-Prüfung 0.6.97 B5: „Sport“ 9 min und „Moda“ 10 min aus SRF „Dai, domanda!“ wurden TMDB-Filme von
    # 1999/1996): only a feature-length video, with its running time known, is a film one year apart.
    try:duration=float(c.get('source_duration_seconds') or 0)
    except (TypeError,ValueError):duration=0
    # 0.6.135 (Prüfvermerk 0.6.134: „More than Honey – Dokumentarfilm …, Schweiz 2010“, IMDb 2012, Titel exakt,
    # Laufzeit passt): two years apart only with the exact title and a feature-length video.
    # 0.6.136 (Mac-Prüfung 0.6.135: „Black Box - Spielfilm, Deutschland 2022“, 115 min, wurde TMDB „Black Box“ USA
    # 2020, 100 min – TMDB's own runtime tolerance of 15 % let it agree): two years apart also need the local IMDb
    # archive and a running time within YEAR_TWO_RUNTIME of the IMDb runtime (More than Honey 95/88 min).
    gap=abs(a-b);similarity=float(c.get('similarity') or 0)
    near=gap==1 and similarity>=.985 and duration>=YEAR_CLOSE_MIN_SECONDS or gap==2 and similarity>=.999 and duration>=YEAR_TWO_MIN_SECONDS and year_two_runtime(c,duration)
    return bool(c.get('kind')=='movie' and near and c.get('runtime_agrees') and not c.get('runtime_mismatch'))

YEAR_CLOSE_MIN_SECONDS=40*60
YEAR_TWO_MIN_SECONDS=60*60
YEAR_TWO_RUNTIME=.08

def year_two_runtime(c,duration):
    if c.get('provider')!='IMDb Offline':return False
    # 0.6.138 (Mac-Prüfung 0.6.136): IMDb Offline film candidates carry imdb_runtime_seconds, not reference_runtime_seconds
    try:ref=float(c.get('imdb_runtime_seconds') or c.get('reference_runtime_seconds') or 0)
    except (TypeError,ValueError):return False
    return bool(ref and abs(ref-duration)<=max(300,ref*YEAR_TWO_RUNTIME))

def verified(meta,c):
    if issues(meta,c):return False
    if c.get('kind')=='series':return bool(c.get('episode_verified') and isinstance(c.get('season'),int) and c['season']>=0 and isinstance(c.get('episode'),int) and c['episode']>0)
    return bool(c.get('kind')=='movie' and (c.get('runtime_agrees') or meta.get('year') and c.get('year')==meta['year']))

def conflict(a,b):
    if a.get('kind')!=b.get('kind'):return True
    if a.get('year') and b.get('year') and a['year']!=b['year']:return True
    if a.get('provider')==b.get('provider') and a.get('reference_id')!=b.get('reference_id'):return True
    if {a.get('provider'),b.get('provider')}<= {'OMDb','IMDb Offline'} and a.get('reference_id')!=b.get('reference_id'):return True
    if a.get('kind')=='series' and a.get('episode_verified') and b.get('episode_verified'):
        return (a.get('season'),a.get('episode'))!=(b.get('season'),b.get('episode'))
    return False

def duplicate_provider_choice(good,meta=None):
    """0.6.326 (Mac-Stichprobe PROBE-06320: „Küchen der Welt“ bei ARTE – TVDB führt die Sendung doppelt, 460720 und 467633, beide
    bestätigen die Folge; TMDB 287363 bestätigt sie ebenfalls; das Werk blieb „prüfen“): Widersprechen sich nur die doppelten
    Einträge EINES Anbieters, entscheidet der Anbieter, der die Sendung genau einmal führt. Nur wenn alle Kandidaten Serien
    mit bestätigter Folge und demselben Sendungsnamen sind; ohne einen solchen eindeutigen Anbieter bleibt es offen."""
    import core
    if len(good)<3 or not all(c.get('kind')=='series' and c.get('episode_verified') for c in good):return None
    first=good[0].get('title','')
    if any(core.title_similarity(first,c.get('title',''))<.985 for c in good[1:]):return None
    refs={}
    for c in good:refs.setdefault(c.get('provider'),set()).add(str(c.get('reference_id')))
    if not any(len(v)>1 for v in refs.values()):return None
    unique=[c for c in good if len(refs[c.get('provider')])==1]
    if not unique or any(conflict(x,y) for i,x in enumerate(unique) for y in unique[i+1:]):return None
    # 0.6.327 (BEFUND-06326 H1: „Doctor Who“ – TMDB 2005 und 2024, „The Deal“ – IMDb 2023 und 2025 sind je ZWEI Sendungen, kein
    # Doppel): echte Doppel tragen dasselbe Jahr; der eindeutige Anbieter muss dieses Jahr (±1) nennen. Nennt der Sender selbst
    # Staffel und Folge, muss die Zählung des eindeutigen Anbieters dazu passen. Sonst bleibt es offen.
    years=set()
    for c in good:
        if len(refs[c.get('provider')])>1:
            if not c.get('year'):return None
            years.add(int(c['year']))
    if len(years)!=1:return None
    year=next(iter(years))
    for c in unique:
        if not c.get('year') or abs(int(c['year'])-year)>1:return None
        own=(meta or {}).get('season'),(meta or {}).get('episode')
        if isinstance(own[0],int) and isinstance(own[1],int) and own[1]>0 and (c.get('season'),c.get('episode'))!=own:return None
    return [dict(c,duplicate_provider_resolved=True) for c in unique]

def choose(meta,rows,work_only=False):
    good=[c for c in rows if not issues(meta,c,work_only=work_only) and ((work_only and (c.get('provider') in ORDER[:-1] or c.get('confidence')=='high')) or verified(meta,c))]
    if good and any(conflict(a,b) for i,a in enumerate(good) for b in good[i+1:]):
        resolved=duplicate_provider_choice(good,meta)
        if resolved:good=resolved
    if good and any(conflict(a,b) for i,a in enumerate(good) for b in good[i+1:]):
        # 0.6.128 (Diagnose Pro 0.6.127: „Terrified – Spielfilm, Argentinien 2017“ mit 8 Kandidaten „prüfen“): among
        # films that disagree, those with the title year and an agreeing running time decide – if they agree.
        good=[c for c in good if c.get('kind')=='movie' and meta.get('year') and str(c.get('year'))==str(meta['year'])
              and c.get('runtime_agrees') and not c.get('runtime_mismatch')]
        if any(conflict(a,b) for i,a in enumerate(good) for b in good[i+1:]):return None
    if not good:return None
    good.sort(key=lambda c:ORDER.index(c.get('provider')) if c.get('provider') in ORDER else 99)
    chosen=dict(good[0]);sources=dict(chosen.get('field_sources') or {})
    # Never mix provider IDs or episode evidence. Supplement only compatible titles.
    import core
    for c in good[1:]:
        if core.title_similarity(chosen.get('title',''),c.get('title',''))<.985:continue
        for key in ('genres','description','poster','cast','directors','writers'):
            if not chosen.get(key) and c.get(key):chosen[key]=c[key];sources[key]=c.get('provider')
    if sources:chosen['field_sources']=sources
    return chosen

def sufficient(meta,rows):
    """Stop expensive fallback requests after a safely verified local result.

    Genre enrichment can run later; never skip corroboration for a title-only match.
    """
    c=choose(meta,rows)
    if not c or not c.get('year'):return False
    # 0.6.97: a year-close film (±1) may be chosen, but still gets online corroboration.
    if meta.get('year') and str(meta['year'])!=str(c['year']):return False
    if c.get('genres'):return True
    return bool(c.get('provider')=='IMDb Offline' and (
        c.get('kind')=='movie' and c.get('runtime_agrees') or
        c.get('kind')=='series' and c.get('episode_verified')))
