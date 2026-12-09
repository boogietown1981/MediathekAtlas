"""0.6.328: erste abgebaute Einmal-Läufe (Björn 8.12.: Grenzversion 0.6.140, nur eigenständige Läufe) und der Hinweis für
Datenbanken, die diese Läufe nie gesehen haben."""
import sqlite3
import unittest
from pathlib import Path

import catalog
import catalog_service

ROOT = Path(__file__).resolve().parents[1]


def database():
    c = sqlite3.connect(':memory:');c.row_factory = sqlite3.Row
    catalog.initialize(c)
    return c


def work(c):
    catalog.ingest(c, [{'title': 'Ein Film', 'topic': 'Film', 'description': 'x', 'duration': 5400, 'channel': 'ARD',
                        'url_video': 'https://example.org/1.mp4'}])


class LegacyHint(unittest.TestCase):
    def tearDown(self):
        catalog.LEGACY_HINT['text'] = ''

    def test_fresh_install_gets_no_hint(self):
        c = database()
        self.assertFalse(catalog.note_app_version(c, '0.6.328'))
        self.assertEqual(catalog.get_state(c, 'app_version'), '0.6.328')
        work(c)                                             # Werke kommen später: weiter kein Hinweis
        self.assertFalse(catalog.note_app_version(c, '0.6.329'))
        self.assertEqual(catalog.LEGACY_HINT['text'], '')
        self.assertIsNone(catalog.get_state(c, 'legacy_start', None))

    def test_device_past_the_limit_gets_no_hint(self):
        c = database();work(c)
        for key in catalog.LEGACY_SENTINELS:
            catalog.set_state(c, key, True)
        self.assertFalse(catalog.note_app_version(c, '0.6.328'))
        self.assertEqual(catalog.LEGACY_HINT['text'], '')

    def test_old_database_gets_the_hint_until_an_intermediate_version_ran(self):
        c = database();work(c)
        catalog.set_state(c, 'episode_queue_recheck_v0641', True)          # Stand vor 0.6.121
        before = [tuple(r) for r in c.execute('SELECT id,state,meta FROM works')]
        events = []
        self.assertTrue(catalog.note_app_version(c, '0.6.328', lambda name, **kw: events.append((name, kw))))
        self.assertIn('0.6.140', catalog.LEGACY_HINT['text'])
        self.assertEqual(catalog.get_state(c, 'legacy_start')['missing'], ['truncated_notes_v06121'])
        self.assertEqual([e[0] for e in events], ['legacy_database'])
        self.assertTrue(catalog.note_app_version(c, '0.6.328'))            # nächster Start: Hinweis bleibt
        self.assertEqual(before, [tuple(r) for r in c.execute('SELECT id,state,meta FROM works')])
        catalog.set_state(c, 'truncated_notes_v06121', {'requeued': 0})    # Zwischenversion hat den Lauf nachgeholt
        self.assertFalse(catalog.note_app_version(c, '0.6.328'))
        self.assertEqual(catalog.LEGACY_HINT['text'], '')
        self.assertIsNone(catalog.get_state(c, 'legacy_start', None))


class RemovedRuns(unittest.TestCase):
    def test_runs_are_gone_and_not_called(self):
        for name in ('requeue_truncated_notes', 'restore_clip_episodes', 'reset_old_miniseries'):
            self.assertFalse(hasattr(catalog_service.Service, name), name)
        self.assertFalse(hasattr(catalog_service.Service, 'heal_topics'))   # 0.6.329
        for name in ('recheck_episode_queue_v0641', 'truncated_note_works', 'heal_missing_topics'):
            self.assertFalse(hasattr(catalog, name), name)
        source = (ROOT / 'catalog_service.py').read_text(encoding='utf-8') + (ROOT / 'catalog.py').read_text(encoding='utf-8')
        for name in ('requeue_truncated_notes', 'restore_clip_episodes', 'reset_old_miniseries', 'recheck_episode_queue_v0641'):
            self.assertNotIn(name + '(', source)

    def test_state_and_ui_carry_the_hint(self):
        self.assertIn("{'legacy_hint':catalog.LEGACY_HINT['text']} if catalog.LEGACY_HINT['text'] else {}", (ROOT / 'server.py').read_text(encoding='utf-8'))
        app = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        self.assertIn('legacy_hint', app)
        # 0.6.329 (BEFUND-06328 H1): dauerhaft in der Statuszeile, nicht nur als Meldung hinter dem Speicherhinweis
        self.assertIn("if((d.server||{}).legacy_hint)$('metadata-status').append(el('small',d.server.legacy_hint,'atlas-current-warning atlas-legacy-hint'))", app)


if __name__ == '__main__':
    unittest.main()
