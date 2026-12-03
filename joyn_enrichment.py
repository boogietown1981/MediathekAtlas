"""IMDb/TVDB/TMDB/OMDb/Wikidata reference checks for Joyn titles (0.5.65).

Same shared implementation as Pluto TV, JustWatch TV and Rakuten TV (portal_enrichment): no Joyn-specific
matching code. Reports live in joyn.sqlite3 (table joyn_reference_checks). Björn
(12.11.2026): a film already checked on another platform must not be looked up again; that reuse
belongs into the shared engine, so Joyn gets it automatically through this Spec.
"""
from __future__ import annotations

import portal_enrichment as engine
import joyn

SPEC = engine.Spec(name='Joyn', key='joyn', items='joyn_items', checks='joyn_reference_checks',
                   connect=joyn._connect, valid_id=lambda v: bool(joyn.VALID_ID.fullmatch(v)),
                   last_success=lambda db: joyn._get(db, 'last_success', '0'))
engine.bind(SPEC, globals())   # cached, all_cached, enrich, pending, metrics, loop, UNCHECKED (0.6.279, Code-Review D2)
