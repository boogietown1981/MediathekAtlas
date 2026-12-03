"""IMDb/TVDB/TMDB/OMDb/Wikidata reference checks for Pluto TV titles (0.5.38).

Since 0.5.40 the implementation is the shared portal_enrichment (also used by JustWatch TV);
this module keeps Pluto's public functions. Reports live in pluto.sqlite3 (table
pluto_reference_checks) and feed categories, ratings, the detail view and download metadata
(portal_reference). Films and series are checked; an episode uses its series' report.
"""
from __future__ import annotations

import portal_enrichment as engine
import pluto

SPEC = engine.Spec(name='Pluto TV', key='pluto', items='pluto_items', checks='pluto_reference_checks',
                   connect=pluto._connect, valid_id=lambda v: bool(pluto.VALID_ID.fullmatch(v)),
                   last_success=lambda db: pluto._get(db, 'last_success', '0'))
SCHEMA = SPEC.schema()
GOOD_TTL = engine.GOOD_TTL
RETRY_TTL = engine.RETRY_TTL
engine.bind(SPEC, globals())   # cached, all_cached, enrich, pending, metrics, loop, UNCHECKED (0.6.279, Code-Review D2)


def _conn(root):
    return engine._conn(SPEC, root)


def subject(db, item_id):
    return engine.subject(SPEC, db, item_id)
