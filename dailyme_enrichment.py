"""IMDb/TVDB/TMDB/OMDb/Wikidata reference checks for dailyme titles (0.6.62).

Same shared implementation as the other platforms (portal_enrichment): no provider-specific matching
code, reports in dailyme.sqlite3 (table dailyme_reference_checks), titles already checked on another
platform are reused (reference_share).
"""
from __future__ import annotations

import portal_enrichment as engine
import dailyme

SPEC = engine.Spec(name='dailyme TV', key='dailyme', items='dailyme_items', checks='dailyme_reference_checks',
                   connect=dailyme._connect, valid_id=lambda v: bool(dailyme.VALID_ID.fullmatch(v)),
                   last_success=lambda db: dailyme._get(db, 'last_success', '0'))
engine.bind(SPEC, globals())   # cached, all_cached, enrich, pending, metrics, loop, UNCHECKED (0.6.279, Code-Review D2)
