"""0.6.317 – Mac-Befunde 8.12.2026. BEFUND-06315: Teil 1 mit <episodedetails>-NFO ohne Staffel/Folge neben Teilen mit <movie>-NFO
(Steamboy CD1, Hogfather CD1 …) lag als Folge einer Sammelserie – ist ein Film in mehreren Dateien. BEFUND-06316 Hinweise 1–4 zur
Vorschau „Namen, Ordner und NFO“: nur Schreibweise anders = kein Vorschlag, Abgleich bleibt nach „NFO berichtigen“, Namensrest
bleibt wörtlich, NFO-Kennung gegen Dateinamen und Laufzeit prüfen; Vorschau nicht mehr quadratisch."""
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import lokal  # noqa: E402
import lokal_enrichment  # noqa: E402
import lokal_tidy  # noqa: E402
from test_v06316 import Base, report  # noqa: E402

EPISODE_NFO = '<episodedetails><title>Steamboy CD1</title><showtitle>ANIME MANGA EXPLOSION</showtitle></episodedetails>'
MOVIE_NFO = ('<movie><title>Steamboy</title><year>2004</year><uniqueid type="imdb">tt0348121</uniqueid></movie>')
NUMBERED = '<episodedetails><title>Teil eins</title><season>1</season><episode>3</episode></episodedetails>'


class PartOneIsMovie(Base):
    def test_part_one_with_bare_episode_nfo_follows_movie_sibling(self):
        a = self.film('Sammlung/Steamboy CD1.avi', EPISODE_NFO); b = self.film('Sammlung/Steamboy CD2.avi', MOVIE_NFO)
        before = a.with_suffix('.nfo').read_text(encoding='utf-8')
        info = lokal.describe(str(a), False)
        self.assertEqual((info['kind'], info['title'], info['year'], info['imdb_id']), ('movie', 'Steamboy', 2004, 'tt0348121'))
        self.assertEqual(lokal.describe(str(b), False)['kind'], 'movie')
        self.assertEqual(a.with_suffix('.nfo').read_text(encoding='utf-8'), before)       # NFO nicht angefasst
        self.scan()
        tiles = lokal.listing(str(self.root), 'movies', limit='all')
        self.assertEqual(tiles['total'], 1)                                              # eine Kachel mit zwei Teilen
        self.assertEqual(lokal.listing(str(self.root), 'series', limit='all')['total'], 0)

    def test_numbered_episode_stays_episode(self):
        a = self.film('Sammlung/Reihe Teil 1.avi', NUMBERED); self.film('Sammlung/Reihe Teil 2.avi', MOVIE_NFO)
        self.assertEqual(lokal.describe(str(a), False)['kind'], 'episode')

    def test_without_movie_sibling_stays_episode(self):
        a = self.film('Sammlung/Steamboy CD1.avi', EPISODE_NFO); self.film('Sammlung/Steamboy CD2.avi')
        self.assertEqual(lokal.describe(str(a), False)['kind'], 'episode')
        single = self.film('Anderes/Einzeln.avi', EPISODE_NFO)
        self.assertEqual(lokal.describe(str(single), False)['kind'], 'episode')

    def test_group_tag_with_underscore(self):
        self.assertEqual(lokal.strip_group_tag('[A-Flux]_Mamotte_Shugogetten_09'), 'Mamotte_Shugogetten_09')
        self.assertEqual(lokal.strip_group_tag('[Rec]'), '[Rec]')
        self.assertGreaterEqual(int(lokal.DESCRIBE_VERSION), 6317)


class TidyHints(Base):
    def test_spelling_only_is_no_proposal(self):
        """H1: „Titel - (Jahr) - 1080p - H264 DTS“ bleibt; Ordner mit denselben Wörtern auch."""
        a = self.film('Heat - (1995)/Heat - (1995) - 1080p - H264 DTS.mkv',
                      '<movie><title>Heat</title><year>1995</year><uniqueid type="imdb">tt0113277</uniqueid></movie>')
        b = self.film('heat.1995.bdrip.mkv')
        self.scan()
        self.match(a, report('Heat', 1995, 'tt0113277')); self.match(b, report('Heat', 1995, 'tt0113277'))
        plan = lokal_tidy.plan(str(self.root))
        self.assertEqual([p['file'] for p in plan['items']], ['heat.1995.bdrip.mkv'])     # Name ohne „(Jahr)“ wird weiter vorgeschlagen
        self.assertEqual((plan['ok'], plan['cosmetic']), (1, 1))

    def test_spelling_only_still_gets_missing_nfo_under_old_name(self):
        a = self.film('Heat - (1995) - 1080p.mkv')
        self.scan()
        item = self.match(a, report('Heat', 1995, 'tt0113277'))
        (p,) = lokal_tidy.plan(str(self.root))['items']
        self.assertEqual((p['new_file'], p['nfo'], p['sidecars']), ('Heat - (1995) - 1080p.mkv', 'anlegen', 0))
        lokal_tidy.apply(str(self.root), [item])
        self.assertEqual(self.tree(), ['Heat - (1995) - 1080p.mkv', 'Heat - (1995) - 1080p.nfo'])

    def test_check_survives_nfo_rewrite(self):
        """H2: nach „NFO berichtigen“ gilt der Abgleich weiter (kein „keine sichere Kennung“)."""
        a = self.film('Ghostbusters 2 (1989).avi', '<movie><title>Ghostbusters</title><year>1984</year>'
                      '<uniqueid type="imdb">tt0087332</uniqueid></movie>')
        self.scan()
        item = self.match(a, report('Ghostbusters II', 1989, 'tt0097428'))
        (p,) = lokal_tidy.plan(str(self.root))['items']
        self.assertEqual(p['nfo'], 'berichtigen')
        lokal_tidy.apply(str(self.root), [item])
        # gezeigter Titel „Ghostbusters 2“ bleibt (andere Schreibweise als die Kennung), nur die NFO wird berichtigt
        self.assertEqual(self.row(item)['imdb_id'], 'tt0097428')
        self.assertEqual(lokal_enrichment.cached(str(self.root), item).get('status'), 'candidate')
        plan = lokal_tidy.plan(str(self.root))
        self.assertEqual((plan['items'], plan['skipped'], plan['ok']), ([], {}, 1))

    def test_unknown_name_parts_stay(self):
        """H3: „MPEG Video“ fällt nicht weg."""
        self.assertEqual(lokal_tidy.target_stem('Heat', 1995, 'heat 1995 - 1080p - MPEG Video DTS-HD'), 'Heat (1995) - 1080p - MPEG Video DTS-HD')
        self.assertEqual(lokal_tidy.target_stem('Heat', 1995, 'Heat (1995)'), 'Heat (1995)')
        self.assertEqual(lokal_tidy.target_stem('1917', 2019, '1917 2019 720p'), '1917 (2019) - 720p')
        self.assertEqual(lokal_tidy.target_stem('Heat', 1995, 'heat german 720p'), 'Heat (1995) - 720p')    # ohne Jahr: erkannte Merkmale

    def test_nfo_id_contradicting_file_name_is_left(self):
        """H4: „Peter Pan und Wendy“ mit NFO-Kennung von „Peter & Wendy“ (2015)."""
        a = self.film('Peter Pan und Wendy.mp4', '<movie><title>Peter &amp; Wendy</title><year>2015</year>'
                      '<uniqueid type="imdb">tt4051850</uniqueid></movie>')
        self.scan()
        self.match(a, report('Peter & Wendy', 2015, 'tt4051850'))
        self.assertEqual(lokal_tidy.plan(str(self.root))['skipped'], {'Dateiname passt nicht sicher zur NFO-Kennung': 1})

    def test_nfo_id_with_other_runtime_is_left(self):
        a = self.film('Heat.mkv', '<movie><title>Heat</title><year>1995</year><uniqueid type="imdb">tt0113277</uniqueid>'
                      '<fileinfo><streamdetails><video><durationinseconds>5400</durationinseconds></video></streamdetails></fileinfo></movie>')
        self.scan()
        self.match(a, report('Heat', 1995, 'tt0113277'))
        with mock.patch.object(lokal, '_reference_minutes', lambda t: {'tt0113277': 170}):
            self.assertEqual(lokal_tidy.plan(str(self.root))['skipped'], {'Laufzeit passt nicht zur NFO-Kennung': 1})
        with mock.patch.object(lokal, '_reference_minutes', lambda t: {'tt0113277': 95}):
            self.assertEqual(len(lokal_tidy.plan(str(self.root))['items']), 1)

    def test_preview_scales(self):
        """Vorschau über 3.000 Zeilen ohne Kennung in unter 5 s (vorher jede Zeile gegen alle Pfade)."""
        db = lokal._connect(str(self.root))
        with db:
            for i in range(3000):
                path = str(self.share / ('o%d' % (i % 300)) / ('film %d (2001).mkv' % i))
                db.execute("INSERT INTO lokal_items(id,kind,title,year,path,folder,state) VALUES(?,'movie',?,2001,?,?,'ok')",
                           (lokal._hash('f', path), 'film %d' % i, path, str(self.share)))
        db.close()
        start = time.time()
        plan = lokal_tidy.plan(str(self.root))
        self.assertEqual(plan['checked'], 3000)
        self.assertLess(time.time() - start, 5)

    def test_others_counts_subfolders(self):
        own = self.film('heat.1995/heat.1995.mkv'); self.film('heat.1995/zwei/alien 1979.mkv')
        self.scan()
        self.match(own, report('Heat', 1995, 'tt0113277'))
        (p,) = lokal_tidy.plan(str(self.root))['items']
        self.assertEqual(p['new_dir'], '')            # im Ordner liegt noch ein anderer Eintrag: Ordner bleibt


class RetryFreshAddress(unittest.TestCase):
    def test_refresh_source(self):
        import catalog
        import job_queue
        job = {'source': {'_id': 'a', 'url_video': 'https://alt.example/f.mp4', 'url_video_hd': 'https://alt.example/f.hd.mp4',
                          '_download_url': 'https://alt.example/f.hd.mp4'}}
        now = {'url_video': 'https://neu.example/f.mp4', 'url_video_hd': 'https://neu.example/f.720p.mp4', 'url_video_low': ''}
        self.assertTrue(job_queue.refresh_source(job, now, catalog.links))
        self.assertEqual(job['source']['_download_url'], 'https://neu.example/f.720p.mp4')
        self.assertFalse(job_queue.refresh_source(job, now, catalog.links))            # gleich = keine Änderung
        tube = {'source': {'_id': 'y', '_resolver': 'youtube', 'url_video': 'x'}}
        self.assertFalse(job_queue.refresh_source(tube, now, catalog.links))
        self.assertFalse(job_queue.refresh_source({'source': {'url_video': 'x'}}, None))

    def test_manual_retry_is_logged(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("diagnostics.event('download_retry_manual',job_id=job['id']", server)
        self.assertIn('job_queue.retry_fresh(c,', server)      # 0.6.319: Auffrischen in derselben Transaktion (job_queue.retry_fresh)


if __name__ == '__main__':
    unittest.main()
