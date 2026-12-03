"""IMDb/TVDB/TMDB/OMDb/Wikidata reference checks for ServusTV titles (0.5.101).

Same shared implementation as the other platforms (portal_enrichment): no ServusTV-specific matching
code, reports in servustv.sqlite3 (table servustv_reference_checks), titles already checked on another
platform are reused (reference_share).
"""
from __future__ import annotations

import portal_enrichment as engine
import servustv

SPEC = engine.Spec(name='ServusTV', key='servustv', items='servustv_items', checks='servustv_reference_checks',
                   connect=servustv._connect, valid_id=lambda v: bool(servustv.VALID_ID.fullmatch(v)),
                   last_success=lambda db: servustv._get(db, 'last_success', '0'))
engine.bind(SPEC, globals())   # cached, all_cached, enrich, pending, metrics, loop, UNCHECKED (0.6.279, Code-Review D2)
