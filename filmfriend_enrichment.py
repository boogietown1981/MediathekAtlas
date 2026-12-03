"""IMDb/TVDB/TMDB/OMDb/Wikidata reference checks for filmfriend titles (0.6.52).

Same shared implementation as the other platforms (portal_enrichment): no provider-specific matching
code, reports in filmfriend.sqlite3 (table filmfriend_reference_checks), titles already checked on another
platform are reused (reference_share).
"""
from __future__ import annotations

import portal_enrichment as engine
import filmfriend

SPEC = engine.Spec(name='filmfriend', key='filmfriend', items='filmfriend_items', checks='filmfriend_reference_checks',
                   connect=filmfriend._connect, valid_id=lambda v: bool(filmfriend.VALID_ID.fullmatch(v)),
                   last_success=lambda db: filmfriend._get(db, 'last_success', '0'))
engine.bind(SPEC, globals())   # cached, all_cached, enrich, pending, metrics, loop, UNCHECKED (0.6.279, Code-Review D2)
