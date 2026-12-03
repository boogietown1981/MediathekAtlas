"""IMDb/TVDB/TMDB/OMDb/Wikidata reference checks for Plex titles (0.5.98).

Same shared implementation as the other platforms (portal_enrichment): no Plex-specific matching
code, reports in plex.sqlite3 (table plex_reference_checks), titles already checked on another
platform are reused (reference_share).
"""
from __future__ import annotations

import portal_enrichment as engine
import plex

SPEC = engine.Spec(name='Plex', key='plex', items='plex_items', checks='plex_reference_checks',
                   connect=plex._connect, valid_id=lambda v: bool(plex.VALID_ID.fullmatch(v)),
                   last_success=lambda db: plex._get(db, 'last_success', '0'))
engine.bind(SPEC, globals())   # cached, all_cached, enrich, pending, metrics, loop, UNCHECKED (0.6.279, Code-Review D2)
