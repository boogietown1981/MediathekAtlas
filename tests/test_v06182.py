"""0.6.182 – Lokale Medien (Björn 29.11.2026).

* Doppelte Filme in verschiedenen Auflösungen/Codierungen als EINE Kachel mit Fassungswahl; Regeln nach der Probe an
  Björns Archiv (probe_lokal_doppel: 604 Dateien, 67 Gruppen, 8 Fehlfälle).
* Dateien „Serie - S01E01 …“ mit <movie>-NFO sind Folgen (19 „Die Schurken von nebenan“ lagen als Filme).
* Kinderecke: lokale Titel mit Kategorie „Kinder“ von selbst, Familie/Animation einzeln über die Elternansicht.
* Ansehen-Modus/Weiterschauen: lokale Titel behalten ihre Abspiel-Kennung.
* Einlesen als Aufgabe mit Rhythmus; Hinweis bei nicht erreichbarer Freigabe.
* Eine NFO ohne Videodatei (oder mit Vorschau-Datei unter 20 MB) legt keinen Titel an."""
import json
import os
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import kids_catalog  # noqa: E402
import lokal  # noqa: E402
import task_control  # noqa: E402
import watch_state  # noqa: E402


def row(i, file, ref='tt1', ref_title='Film', ref_year=2013, minutes=100, gb=5.0, title=None, state='ok'):
    return {'id': 'f%020d' % i, 'title': title or ref_title, 'year': ref_year, 'duration': minutes * 60, 'size': int(gb * 1e9),
            'state': state, 'playable': 1 if state == 'ok' else 0, 'offline_share': state == 'offline',
            'reference': {'provider': 'IMDb Offline', 'id': ref, 'title': ref_title, 'year': ref_year},
            '_facts': lokal._file_facts('/share/' + file)}


def tiles(rows):
    return [(r['_facts']['file'], len(r.get('versions') or [])) for r in lokal.group_versions(rows)]


class VersionRules(unittest.TestCase):
    def test_resolutions_and_codecs_become_one_tile_best_first(self):
        rows = [row(1, 'Minions - (2015) - 1080p.mp4', ref_title='Minions', ref_year=2015, gb=6.2, minutes=91),
                row(2, 'Minions - (2015) - 2160p - H265 AAC.mkv', ref_title='Minions', ref_year=2015, gb=16.3, minutes=91),
                row(3, 'Minions (2015).mp4', ref_title='Minions', ref_year=2015, gb=3.0, minutes=90)]
        out = lokal.group_versions(rows)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['_facts']['res'], '2160p')
        self.assertEqual([v['label'] for v in out[0]['versions']][0], '2160p · H.265 · AAC · MKV · 16,3 GB')
        self.assertEqual(len(out[0]['versions']), 3)

    def test_year_in_file_name_against_reference(self):
        # Mac-Probe: „Marvel's The Avengers (2012)“ unter Age of Ultron, „Ostwind (2017)“ unter Ostwind 2013
        self.assertEqual(len(tiles([row(1, "Marvel's The Avengers (2012).mp4", ref_title='Avengers: Age of Ultron', ref_year=2015, minutes=143),
                                    row(2, 'Avengers  Age of Ultron - (2015) - 1080p - H264 E-AC-3.mp4', ref_title='Avengers: Age of Ultron', ref_year=2015, minutes=141)])), 2)
        self.assertEqual(len(tiles([row(1, 'Ostwind (2013).mp4', ref_title='Ostwind', minutes=97),
                                    row(2, 'Ostwind (2017).mp4', ref_title='Ostwind', minutes=101)])), 2)

    def test_foreign_file_title_stays_apart(self):
        out = tiles([row(1, 'Rico, Oskar und die Tieferschatten - (2014) - 1080p - H264 AAC.mp4', ref_title='Predator: Badlands', ref_year=2025, minutes=107),
                     row(2, 'Predator  Badlands - (2025) - 1080p - H264 E-AC-3.mp4', ref_title='Predator: Badlands', ref_year=2025, minutes=107)])
        self.assertEqual(len(out), 2)

    def test_translated_title_with_shared_word_merges(self):
        out = tiles([row(1, 'Transformers Revenge of the Fallen (2009).mp4', ref_title='Transformers - Die Rache', ref_year=2009, minutes=151),
                     row(2, 'Transformers - Die Rache - (2009) - 1080p - H264 AC-3.mp4', ref_title='Transformers - Die Rache', ref_year=2009, minutes=150)])
        self.assertEqual(len(out), 1)

    def test_parts_editions_runtime(self):
        # gleiche Teilnummer = Dublette (Breaking Dawn Teil 2), verschiedene Endnummern = Teile (Four Seasons Spring 1–4)
        self.assertEqual(len(tiles([row(1, 'Breaking Dawn - Teil 2 - (2012) - 1080p - H264 E-AC-3.mp4', ref_title='Breaking Dawn - Teil 2', ref_year=2012, minutes=116),
                                    row(2, 'Breaking Dawn - Teil 2 - (2012) - 1080p - H264 AAC.mp4', ref_title='Breaking Dawn - Teil 2', ref_year=2012, minutes=116)])), 1)
        # 0.6.261 (Björn 1.12.: Blu-ray-Rip mit vier Teilen): eine Kachel mit Teil 1–4 statt vier Kacheln (test_v06261)
        self.assertEqual(len(tiles([row(i, 'The Four Seasons - Splendid Spring %d - (2002) - 1080p.mp4' % i, ref_title='The Four Seasons', ref_year=2002, minutes=58)
                                    for i in (1, 2, 3, 4)])), 1)
        self.assertEqual(len(tiles([row(1, 'Teil.CD1.mkv', ref_title='Teil'), row(2, 'Teil.CD2.mkv', ref_title='Teil')])), 1)
        self.assertEqual(len(tiles([row(1, 'Snow White and the Huntsman - (2012) - 1080p.mp4', ref_title='Snow White and the Huntsman', ref_year=2012, minutes=132),
                                    row(2, 'SNOW_WHITE_AND_THE_HUNTSMAN.theatrical.mp4', ref_title='Snow White and the Huntsman', ref_year=2012, minutes=127)])), 1)
        # 0.6.195 (Björn 30.11.: Fassungen innerhalb eines Films): Kinofassung = wählbare Fassung derselben Kachel (vorher eigene Kachel)
        # Hobbit 161/81/81: die zwei Kurzfassungen gehören zusammen, die lange bleibt eigen
        out = tiles([row(1, 'Der Hobbit - (2013) - 1080p - H264 AAC.mp4', ref_title='Der Hobbit', minutes=161, gb=14.7),
                     row(2, 'Der Hobbit - (2013) - 1080p - H264 AC-3.mp4', ref_title='Der Hobbit', minutes=81),
                     row(3, 'Der Hobbit - (2013) - 1080p - H264 DTS.mp4', ref_title='Der Hobbit', minutes=81)])
        self.assertEqual(sorted(n for _, n in out), [0, 2])

    def test_episodes_with_series_id_never_merge(self):
        rows = [row(i, 'Die Schurken von nebenan - S01E%02d - %s (1080p) H264.mp4' % (i, t), ref='tmdb:153715', ref_title=None,
                    ref_year=None, minutes=24, title=t) for i, t in enumerate(('Die andere Dimension', 'Vertraue niemandem'), 1)]
        self.assertEqual(len(lokal.group_versions(rows)), 2)

    def test_mac_file_names_in_nfd(self):
        name = unicodedata.normalize('NFD', 'Der Wüstenplanet - (1984) - 540p.mp4')
        self.assertEqual(len(tiles([row(1, name, ref_title='Der Wüstenplanet', ref_year=1984, minutes=137),
                                    row(2, 'Der Wüstenplanet - (1984) - 1080p - H264 AAC.mp4', ref_title='Der Wüstenplanet', ref_year=1984, minutes=136)])), 1)

    def test_playable_copy_wins_over_offline_share(self):
        out = lokal.group_versions([row(1, 'Film - (2013) - 2160p.mkv', state='offline', gb=20), row(2, 'Film - (2013) - 720p.mp4', gb=2)])
        self.assertEqual(out[0]['_facts']['res'], '720p')


MOVIE_NFO = '<movie><title>{t}</title><year>2013</year><uniqueid type="imdb">tt2294629</uniqueid><runtime>102</runtime></movie>'


class ArchiveScan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data';self.root.mkdir()
        self.share = Path(tmp.name) / 'share';self.share.mkdir()
        patch = mock.patch.object(lokal, 'MIN_SIZE', 4);patch.start();self.addCleanup(patch.stop)
        lokal.set_dirs(str(self.root), str(self.share))

    def put(self, rel, data=b'video'):
        p = self.share / rel;p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data, encoding='utf-8') if isinstance(data, str) else p.write_bytes(data)
        return p

    def test_duplicates_listed_once_with_versions(self):
        self.put('Die Eiskönigin - (2013) - 1080p - H264 DTS.mp4', b'v' * 30)
        self.put('Die Eiskönigin - (2013) - 1080p - H264 DTS.nfo', MOVIE_NFO.format(t='Die Eiskönigin'))
        self.put('Die Eiskönigin - (2013) - 720p - H264 E-AC-3.mp4', b'v' * 10)
        self.put('Die Eiskönigin - (2013) - 720p - H264 E-AC-3.nfo', MOVIE_NFO.format(t='Die Eiskönigin'))
        lokal.scan(str(self.root), now=100.0)
        with mock.patch('ui_prefs.load', return_value={'merge_duplicates': True}):
            items = lokal.listing(str(self.root), 'movies')['items']
            self.assertEqual(len(items), 1)
            self.assertEqual([v['label'].split(' · ')[0] for v in items[0]['versions']], ['1080p', '720p'])
            other = items[0]['versions'][1]['id']
            self.assertEqual(len(lokal.item(str(self.root), other)['item']['versions']), 2)   # Titelseite kennt beide
        with mock.patch('ui_prefs.load', return_value={'merge_duplicates': False}):
            self.assertEqual(len(lokal.listing(str(self.root), 'movies')['items']), 2)       # Schalter „zusammenfassen“ aus

    def test_episode_name_beats_movie_nfo_and_old_rows_move(self):
        path = self.put('Schurken/Die Schurken von nebenan - S01E01 - Die andere Dimension (1080p).mp4')
        nfo = '<movie><title>Die andere Dimension</title><year>2022</year><uniqueid type="tmdb">153715</uniqueid></movie>'
        self.put('Schurken/Die Schurken von nebenan - S01E01 - Die andere Dimension (1080p).nfo', nfo)
        self.assertEqual(lokal.describe(str(path))['kind'], 'episode')
        # Bestand aus 0.6.181: die Datei lag als Film vor – beim nächsten Einlesen (Datei unverändert) wird sie Folge
        old = dict(lokal.describe(str(path)), kind='movie', title='Die andere Dimension', year=2022, genres=[])
        db = lokal._connect(str(self.root))
        with db:
            lokal._store(db, str(self.share), str(path), path.stat().st_size, path.stat().st_mtime, old, 1.0)
        db.close()
        self.assertEqual(len(lokal.listing(str(self.root), 'movies')['items']), 1)
        lokal.scan(str(self.root), now=100.0)
        self.assertEqual(lokal.listing(str(self.root), 'movies')['items'], [])
        series = lokal.listing(str(self.root), 'series')['items']
        self.assertEqual([(s['title'], s['episode_count']) for s in series], [('Die Schurken von nebenan', 1)])

    def test_nfo_without_video_or_with_tiny_file_creates_nothing(self):
        self.put('Nur NFO (2010)/movie.nfo', MOVIE_NFO.format(t='Nur NFO'))
        self.put('Nur NFO (2010)/Nur NFO (2010).nfo', MOVIE_NFO.format(t='Nur NFO'))
        self.put('Vorschau (2011)/Vorschau (2011).nfo', MOVIE_NFO.format(t='Vorschau'))
        self.put('Vorschau (2011)/Vorschau (2011).mkv', b'x')                 # unter MIN_SIZE
        self.put('Bild (2012)/poster.jpg', b'jpegjpegjpeg')
        summary = lokal.scan(str(self.root), now=100.0)
        self.assertEqual(summary[0]['files'], 0)
        self.assertEqual(lokal.listing(str(self.root), 'movies')['items'], [])

    def test_rhythm_and_manual_mode(self):
        self.put('Film (2010).mkv')
        lokal.scan(str(self.root), now=1000.0)
        self.assertEqual(lokal.state(str(self.root))['next_attempt'], 1000.0 + 6 * 3600)
        lokal.set_rhythm(str(self.root), 24)
        self.assertEqual((lokal.state(str(self.root))['next_attempt'], lokal.rhythm(str(self.root))), (1000.0 + 24 * 3600, 24))
        lokal.set_rhythm(str(self.root), 0)
        st = lokal.state(str(self.root))
        self.assertEqual((st['auto'], st['rhythm_label']), (False, 'nur von Hand'))
        self.assertFalse(lokal.should_sync(str(self.root), now=10 ** 10))
        with self.assertRaises(ValueError):
            lokal.set_rhythm(str(self.root), 5)

    def test_unreachable_share_is_reported_and_cleared(self):
        self.put('Film (2010).mkv')
        lokal.scan(str(self.root), now=100.0)
        with mock.patch.object(lokal, '_reachable', return_value=False):
            lokal.scan(str(self.root), now=200.0)
        self.assertIn('Nicht erreichbar', lokal.state(str(self.root))['last_error'])
        self.assertEqual(len(lokal.listing(str(self.root), 'movies')['items']), 1)       # Titel bleiben
        lokal.scan(str(self.root), now=300.0)
        self.assertEqual(lokal.state(str(self.root))['last_error'], '')


class KidsAndWatch(unittest.TestCase):
    def item(self, kind='movie', cats=('Familie', 'Animation'), **kw):
        base = {'id': 'f' + '1' * 20, 'kind': kind, 'title': 'Vaiana', 'year': 2016, 'playable': 1 if kind == 'movie' else 0,
                'offline_share': False, 'categories': list(cats), 'genre': 'Animation, Familie', 'local': True}
        return dict(base, **kw)

    def test_local_offers_make_tiles(self):
        tile = kids_catalog._from_offer({'source': 'lokal', 'item': self.item()}, 'movies', 12)
        self.assertEqual((tile['id'], tile['ref'], tile['key']), ('lokal:' + 'f' + '1' * 20, {'lokal': 'f' + '1' * 20}, 'lokal:f' + '1' * 20))
        series = kids_catalog._from_offer({'source': 'lokal', 'item': self.item('series', ('Kinder', 'Animation'), id='s' + '2' * 20)}, 'series', 12)
        self.assertEqual(series['series'], {'id': 's' + '2' * 20})          # Serie selbst trägt nie „abspielbar“
        self.assertIsNone(kids_catalog._from_offer({'source': 'lokal', 'item': self.item(playable=0, offline_share=True)}, 'movies', 12))
        self.assertIn('lokal', kids_catalog.REF_KEYS)

    def fake(self, items):
        class Mod:
            @staticmethod
            def listing(root, view, limit=None):
                return {'items': [i for i in items if (i['kind'] == 'series') == (view == 'series')]}

            @staticmethod
            def state(root):
                return {'last_attempt': 1.0}
        return Mod

    def db(self):
        import sqlite3
        import contextlib
        path = Path(self.tmp.name) / 'c.sqlite3'

        @contextlib.contextmanager
        def factory():
            c = sqlite3.connect(path)
            try:
                yield c
                c.commit()
            finally:
                c.close()
        return factory

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)

    def test_family_titles_wait_and_come_in_after_release(self):
        import kids_rules
        db = self.db()
        items = [self.item(), self.item(id='f' + '3' * 20, title='Lilo & Stitch', categories=['Kinder']),
                 self.item(id='f' + '4' * 20, title='Alien', categories=['Horror', 'Animation']),
                 self.item(id='f' + '5' * 20, title='Gladiator', categories=['Action'], genre='Action')]
        mods = {'lokal': self.fake(items)}
        with db() as c:
            waiting = kids_catalog.local_waiting('/r', c, mods)
        self.assertEqual([(w['kind'], w['title']) for w in waiting], [('tile', 'Vaiana')])     # Kinder: von selbst; Horror/Action nie
        self.assertEqual(kids_catalog._allowed_local('/r', db, 'movies', set(), mods), [])
        with db() as c:
            kids_rules.choose(c, waiting[0]['kind'], waiting[0]['id'], 'allow', 'Vaiana')
        added = kids_catalog._allowed_local('/r', db, 'movies', set(), mods)
        self.assertEqual([(t['title'], t['local'], t['freigabe']) for t in added], [('Vaiana', True, True)])
        with db() as c:
            self.assertEqual(kids_catalog.local_waiting('/r', c, mods), [])
            kids_rules.choose(c, 'tile', waiting[0]['id'], 'block', 'Vaiana')
        self.assertEqual(kids_catalog._allowed_local('/r', db, 'movies', set(), mods), [])

    def test_continue_watching_keeps_the_local_reference(self):
        self.assertEqual(watch_state.clean_ref({'lokal': 'f' + '1' * 20}), {'lokal': 'f' + '1' * 20})
        with tempfile.TemporaryDirectory() as root:
            watch_state.progress(root, 'lokal:f' + '1' * 20, pos=300, duration=6000,
                                 info={'title': 'Vaiana', 'source': 'lokal', 'ref': {'lokal': 'f' + '1' * 20}})
            cont = watch_state.overview(root)['continue']
        self.assertEqual((cont[0]['source'], cont[0]['ref']), ('lokal', {'lokal': 'f' + '1' * 20}))

    def test_archive_is_a_task(self):
        self.assertEqual(task_control.TASKS['catalog:lokal']['can'], ('pause', 'start', 'rhythm'))
        self.assertIn('enrich:lokal', task_control.TASKS)
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("out['catalog:lokal']=", src)
        self.assertIn("lokal.set_rhythm(ROOT,value)", src)
        self.assertIn('kids_catalog.local_waiting(ROOT,c,_UNIFIED_SOURCES)', src)


if __name__ == '__main__':
    unittest.main()
