"""IMDb/TVDB/TMDB/OMDb/Wikidata reference checks for RTL+ titles (0.5.102).

Same shared implementation as the other platforms (portal_enrichment): no RTL+-specific matching
code, reports in rtlplus.sqlite3 (table rtlplus_reference_checks), titles already checked on another
platform are reused (reference_share).
"""
from __future__ import annotations

import portal_enrichment as engine
import rtlplus

SPEC = engine.Spec(name='RTL+', key='rtlplus', items='rtlplus_items', checks='rtlplus_reference_checks',
                   connect=rtlplus._connect, valid_id=lambda v: bool(rtlplus.VALID_ID.fullmatch(v)),
                   last_success=lambda db: rtlplus._get(db, 'last_success', '0'))
engine.bind(SPEC, globals())   # cached, all_cached, enrich, pending, metrics, loop, UNCHECKED (0.6.279, Code-Review D2)
