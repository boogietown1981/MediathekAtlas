"""IMDb/TVDB/TMDB/OMDb/Wikidata reference checks for Red Bull TV titles (0.6.47).

Same shared implementation as every platform (portal_enrichment); reports in redbulltv.sqlite3
(table redbulltv_reference_checks), titles already checked on another platform are reused.
"""
from __future__ import annotations

import portal_enrichment as engine
import redbulltv

SPEC = engine.Spec(name='Red Bull TV', key='redbulltv', items='redbulltv_items', checks='redbulltv_reference_checks',
                   connect=redbulltv._connect, valid_id=lambda v: bool(redbulltv.VALID_ID.fullmatch(v)),
                   last_success=lambda db: redbulltv._get(db, 'last_success', '0'))
engine.bind(SPEC, globals())   # cached, all_cached, enrich, pending, metrics, loop, UNCHECKED (0.6.279, Code-Review D2)
