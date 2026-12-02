"""IMDb/TVDB/TMDB/OMDb/Wikidata reference checks for DMAX, TLC and HGTV titles (0.6.48).

Same shared implementation as the other platforms (portal_enrichment): no channel-specific matching
code, reports in dmax.sqlite3 (table dmax_reference_checks), titles already checked on another
platform are reused (reference_share).
"""
from __future__ import annotations

import portal_enrichment as engine
import dmax

SPEC = engine.Spec(name='DMAX & TLC', key='dmax', items='dmax_items', checks='dmax_reference_checks',
                   connect=dmax._connect, valid_id=lambda v: bool(dmax.VALID_ID.fullmatch(v)),
                   last_success=lambda db: dmax._get(db, 'last_success', '0'))
engine.bind(SPEC, globals())   # cached, all_cached, enrich, pending, metrics, loop, UNCHECKED (0.6.279, Code-Review D2)
