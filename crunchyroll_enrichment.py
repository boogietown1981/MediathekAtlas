"""IMDb/TVDB/TMDB/OMDb/Wikidata reference checks for Crunchyroll titles (0.5.96).

Same shared implementation as Pluto TV, JustWatch TV and Rakuten TV (portal_enrichment): no Crunchyroll-specific
matching code. Reports live in crunchyroll.sqlite3 (table crunchyroll_reference_checks). Björn
(12.11.2026): a film already checked on another platform must not be looked up again; that reuse
belongs into the shared engine, so Crunchyroll gets it automatically through this Spec.
"""
from __future__ import annotations

import portal_enrichment as engine
import crunchyroll

SPEC = engine.Spec(name='Crunchyroll', key='crunchyroll', items='crunchyroll_titles', checks='crunchyroll_reference_checks',
                   connect=crunchyroll._connect, valid_id=lambda v: bool(crunchyroll.VALID_ID.fullmatch(v)),
                   last_success=lambda db: crunchyroll._get(db, 'last_success', '0'))
engine.bind(SPEC, globals())   # cached, all_cached, enrich, pending, metrics, loop, UNCHECKED (0.6.279, Code-Review D2)
