"""IMDb/TVDB/TMDB/OMDb/Wikidata reference checks for JustWatch TV titles (0.5.40).

Same shared implementation as Pluto TV (portal_enrichment). Reports live in
justwatch.sqlite3 (table justwatch_reference_checks). JustWatch's own IMDb id and rating are
kept from the catalogue (justwatch.own_score, justwatch_downloads); the check adds the
canonical genres, cast, directors and artwork like for every other source.
"""
from __future__ import annotations

import portal_enrichment as engine
import justwatch

SPEC = engine.Spec(name='JustWatch TV', key='justwatch', items='justwatch_items', checks='justwatch_reference_checks',
                   connect=justwatch._connect, valid_id=lambda v: bool(justwatch.VALID_ID.fullmatch(v)),
                   last_success=lambda db: justwatch._get(db, 'last_success', '0'))
engine.bind(SPEC, globals())   # cached, all_cached, enrich, pending, metrics, loop, UNCHECKED (0.6.279, Code-Review D2)
