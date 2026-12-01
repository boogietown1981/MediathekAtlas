"""0.6.176 – Kinderecke-Laufzeit (Diagnose Pro 29.11.2026, K1: Neuaufbau alle 3 min in 10–19 s, „4 1/2 Freunde“ 1–2 s).

* Eine abgelaufene Liste wird nur neu gebaut, wenn sich ihre Eingaben geändert haben (Index-Inhalt, Katalog, Grenze).
* Ergebnis je Reihe gemerkt, solange sich die Reihe nicht ändert; Kinder-Themen einmal je Merkzeit."""
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kids_catalog as kc  # noqa: E402
import unified_index  # noqa: E402
from test_v06109_kinder_senderweg import Mixed  # noqa: E402
import catalog  # noqa: E402
from test_v06175 import Sweep, ARENA  # noqa: E402
from test_v0649_unknown_rest import offer, series  # noqa: E402


class ContentStampTests(unittest.TestCase):
    def test_same_entries_same_stamp(self):
        a = [{'title': 'Bluey', 'year': 2018, 'offers': [{'source': 'mediatheken', 'id': 'w1', 'episodes': 3}]}]
        b = [dict(a[0])]
        self.assertEqual(unified_index.content_stamp(a), unified_index.content_stamp(b))
        self.assertNotEqual(unified_index.content_stamp(a), unified_index.content_stamp([dict(a[0], local=True)]))
        c = [{'title': 'Bluey', 'year': 2018, 'offers': [{'source': 'pluto', 'item': {'id': 'p1'}}]}]
        self.assertNotEqual(unified_index.content_stamp(a), unified_index.content_stamp(c))


class KeepTests(unittest.TestCase):
    def setUp(self):
        kc.invalidate()
        self.addCleanup(kc.invalidate)
        self.addCleanup(kc._BUILDING.clear)
        self.stamp = ['s1']
        self.page = lambda root, db, **kw: {'content': self.stamp[0] + kw['kind'], 'pending': []}

    def run_refresh(self, value):
        with mock.patch.object(kc, 'build', return_value=value) as build, mock.patch('diagnostics.event'):
            kc._refresh('/r', None, None, True, self.page)
        return build.call_count

    def test_unchanged_inputs_keep_the_list(self):
        first = {'movies': [], 'series': [], 'pending': False, 'stamp': 'a'}
        self.assertEqual(self.run_refresh(first), 1)
        kc._CACHE['/r'] = (time.monotonic() - 500, kc._CACHE['/r'][1])     # abgelaufen
        self.assertEqual(self.run_refresh(dict(first)), 0)                   # gleiche Eingaben: nicht neu gebaut
        self.assertLess(time.monotonic() - kc._CACHE['/r'][0], 5)            # gilt wieder als frisch
        self.assertEqual(kc.KEPT['/r'], 1)
        self.stamp[0] = 's2'                                                 # Index hat neuen Inhalt
        stamp, at = kc._INPUTS['/r']                                         # 0.6.187: Hintergrund-Änderungen gebündelt
        kc._INPUTS['/r'] = (stamp, at - kc.REBUILD_MIN)
        self.assertEqual(self.run_refresh(dict(first)), 1)
        self.assertNotIn('/r', kc.KEPT)                                      # im Ereignis des Aufbaus gemeldet

    def test_keep_has_an_upper_age(self):
        first = {'movies': [], 'series': [], 'pending': False}
        self.run_refresh(first)
        stamp, _ = kc._INPUTS['/r']
        kc._INPUTS['/r'] = (stamp, time.monotonic() - kc.KEEP_MAX - 1)
        self.assertEqual(self.run_refresh(dict(first)), 1)

    def test_pending_or_unknown_inputs_always_build(self):
        pend = {'movies': [], 'series': [], 'pending': True}
        with mock.patch.object(kc, '_follow_up'):
            self.run_refresh(pend)
        self.assertNotIn('/r', kc._INPUTS)
        self.page = lambda root, db, **kw: {'content': None, 'pending': []}
        first = {'movies': [], 'series': [], 'pending': False}
        self.assertEqual(self.run_refresh(first), 1)
        self.assertEqual(self.run_refresh(dict(first)), 1)

    def test_invalidate_forgets_inputs(self):
        self.run_refresh({'movies': [], 'series': [], 'pending': False})
        kc.invalidate()
        self.assertFalse(kc._INPUTS)


class ShowMemoTests(Mixed):
    SHOWS = ('show:maus', 'show:kika', 'show:news')

    def fill(self):
        self.series('show:maus', 'Die Sendung mit der Maus', [(3, 'Das Erste', ['Kinder'], 'Maus %d')])
        self.series('show:kika', 'Bluey', [(2, 'KiKA', [], 'Bluey %d')])
        self.series('show:news', 'Tagesschau', [(2, 'ARD', ['Nachrichten'], 'Nachrichten %d')])

    def tiles(self):
        return [{'id': 'mediatheken:' + s, 'source': 'mediatheken', 'title': s, 'series': {'show': s}} for s in self.SHOWS]

    def test_unchanged_shows_are_reused(self):
        kc.invalidate(); self.addCleanup(kc.invalidate)
        self.fill()
        first, t1 = kc._kids_shows(self.db, self.tiles(), {}), {}
        second = kc._kids_shows(self.db, self.tiles(), t1)
        self.assertEqual([t['id'] for t in first], [t['id'] for t in second])
        self.assertEqual([t.get('basis') for t in first], [t.get('basis') for t in second])
        self.assertEqual(t1['kids_shows_reused'], 3)
        self.assertNotIn('show:news', [t['series']['show'] for t in second])
        # neue Folge der Tagesschau-Reihe vom Kindersender: nur diese Reihe wird neu bewertet
        self.add('show:news-9', 'Kindernachrichten', ['Kinder'], kind='series', show='show:news', state='format', channel='KiKA',
                 topic='Tagesschau', episode=9)
        t2 = {}
        kc._kids_shows(self.db, self.tiles(), t2)
        self.assertEqual(t2['kids_shows_reused'], 2)
        kc.invalidate()                                     # Sperre/Freigabe/Altersgrenze: alles neu
        t3 = {}
        kc._kids_shows(self.db, self.tiles(), t3)
        self.assertEqual(t3['kids_shows_reused'], 0)

    def test_memo_expires(self):
        kc.invalidate(); self.addCleanup(kc.invalidate)
        self.fill()
        kc._kids_shows(self.db, self.tiles(), {})
        kc._SHOW_MEMO[self.db]['at'] -= kc.SHOW_MEMO_TTL + 1
        t = {}
        kc._kids_shows(self.db, self.tiles(), t)
        self.assertEqual(t['kids_shows_reused'], 0)

    def test_full_build_same_with_and_without_memo(self):
        self.fill()
        a = self.data()                      # data() ruft invalidate: ohne Gedächtnis
        b = kc.build(self.root, self.db, modules={})
        self.assertEqual(a['stamp'], b['stamp'])
        self.assertEqual(b['timings']['kids_shows_reused'], b['timings']['kids_shows_count'])


class MacFindings06175(Sweep):
    """Mac-Prüfung 0.6.175 (BEFUND-06175.txt): Rubrik statt Sendung, Zählfeld, Knopfname."""
    def test_rubric_with_mixed_lengths_stays_open(self):
        rows = [offer('Kurzbeitrag %02d' % i, 'Panorama', channel='ZDF', n=i, duration=33 + i) for i in range(12)]
        rows += [offer('Kathi hätte nicht sterben müssen', 'Panorama', channel='ZDF', n=50, duration=5700)]
        rows += [offer('Arena-Thema %02d' % i, 'Arena', channel='SRF', n=60 + i, duration=4200 + 60 * i) for i in range(12)]
        pano = [series('Panorama', ref='tt%d' % i, year=2000 + i) for i in range(1, 4)]
        self.load(rows, {'Kurzbeitrag': pano, 'Kathi': pano, 'Arena-Thema': ARENA})
        info = self.sweep()
        w = self.works()
        self.assertEqual(w['Kathi hätte nicht sterben müssen']['kind'], 'unknown')      # 95 min neben 33-s-Clips
        self.assertEqual(w['Kurzbeitrag 03']['kind'], 'series')                          # die Clips sind die Sendung
        self.assertEqual(w['Arena-Thema 07']['meta']['provider'], 'Sendung')
        self.assertEqual(info['namesake'], 24)                                          # Zählfeld im Ereignis
        reason = w['Arena-Thema 07']['meta']['reason']
        self.assertIn('Metadaten suchen', reason); self.assertNotIn('Erneut prüfen', reason)

    def test_unit_spread(self):
        src = {'duration': 5700, 'timestamp': 1795100000, 'title': 'x', 'topic': 'Arena'}
        self.assertFalse(catalog.namesake_sendung({'suggestions': ARENA}, src, 'Arena', 12, median=40))
        self.assertTrue(catalog.namesake_sendung({'suggestions': ARENA}, src, 'Arena', 12, median=4200))
        self.assertTrue(catalog.namesake_sendung({'suggestions': ARENA}, src, 'Arena', 12))


class PreviewTests(unittest.TestCase):
    def test_auto_preview_reports_missing_episode_as_hint(self):
        src = (Path(__file__).resolve().parents[1] / 'server.py').read_text(encoding='utf-8')
        self.assertIn("if d.get('auto') is True:", src)
        app = (Path(__file__).resolve().parents[1] / 'web' / 'app.js').read_text(encoding='utf-8')
        self.assertIn("api('preview',{id:item.id,metadata:meta,auto:true})", app)


if __name__ == '__main__':
    unittest.main()
