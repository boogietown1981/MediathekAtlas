"""0.6.315 – M4-Diagnose 8.12. abends (0.6.304) und Mac-Probe PROBE-LOKAL-SERIENFILME-0812: Teil 2 ff. einer lokalen Folge stand
als Film (Hogfather CD2, Arslan Senki Part B, Cosprayer DVD 02), Gruppenkürzel „[a4e]“ im Titel (Björns Foto), NS3 Anmelde-Pause bei
gesperrtem Schlüsselbund, L4b „nicht erreichbar“ nach dem Wiedereinbinden."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import lokal  # noqa: E402
import netshares  # noqa: E402
import test_v06214  # noqa: E402
import test_v06308  # noqa: E402

EP = '<episodedetails><title>%s</title><showtitle>%s</showtitle><season>1</season><episode>%d</episode></episodedetails>'


class PartSiblings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / 'Serien-3' / 'Anime';self.dir.mkdir(parents=True)

    def video(self, name, nfo=None):
        (self.dir / name).write_bytes(b'x')
        if nfo:
            (self.dir / name).with_suffix('.nfo').write_text(nfo, encoding='utf-8')
        return str(self.dir / name)

    def test_cd2_joins_episode_of_cd1(self):
        self.video('Hogfather CD1.avi', EP % ('Hogfather', 'Terry Pratchett', 1))
        two = lokal.describe(self.video('Hogfather CD2.avi'), False)
        self.assertEqual((two['kind'], two['show'], two['season'], two['episode']), ('episode', 'Terry Pratchett', 1, 1))
        self.assertEqual(two['title'], 'Hogfather (Teil 2)')
        self.assertFalse(two['nfo'])
        self.assertIsNone(two['duration'])

    def test_part_letter_and_nfd_name(self):
        name = unicodedata.normalize('NFD', 'Verwünscht - Part A.mkv')
        self.video(name, EP % ('Verwünscht', 'Arslan Senki', 2))
        two = lokal.describe(self.video(unicodedata.normalize('NFC', 'Verwünscht - Part B.mkv')), False)
        self.assertEqual((two['kind'], two['show'], two['episode'], two['part']), ('episode', 'Arslan Senki', 2, 2))

    def test_dvd_is_same_show_but_open_episode(self):
        self.video('Cosprayer DVD 01.mkv', EP % ('Folge 1', 'Cosprayer', 1))
        three = lokal.describe(self.video('Cosprayer DVD 03.mkv'), False)
        self.assertEqual((three['kind'], three['show'], three['season'], three['episode'], three['title']),
                         ('episode', 'Cosprayer', 1, None, 'DVD 3'))

    def test_movie_parts_unchanged(self):
        self.video('Film CD1.avi', '<movie><title>Film</title><year>2001</year></movie>')
        two = lokal.describe(self.video('Film CD2.avi'), False)
        self.assertEqual(two['kind'], 'movie')
        self.assertNotIn('part_of', two)

    def test_own_nfo_and_part_one_unchanged(self):
        one = self.video('Going Postal Part 1.avi', EP % ('Going Postal', 'Terry Pratchett', 3))
        self.assertNotIn('part_of', lokal.describe(one, False))
        own = self.video('Going Postal Part 2.avi', '<movie><title>Eigener Film</title><year>2010</year></movie>')
        self.assertEqual(lokal.describe(own, False)['title'], 'Eigener Film')

    def test_other_name_is_no_sibling(self):
        self.video('Steamboy CD1.avi', EP % ('Steamboy', 'Anime', 1))
        self.assertEqual(lokal.describe(self.video('Porco Rosso CD2.avi'), False)['kind'], 'movie')

    def test_describe_version_bumped(self):
        self.assertGreaterEqual(int(lokal.DESCRIBE_VERSION), 6315)      # 0.6.317 erhöht erneut


class GroupTag(unittest.TestCase):
    def test_tag_not_in_title(self):
        self.assertEqual(lokal.parse_name('/x/Serien-3/Anime/[a4e]Chinese Ghost Story (2005).mkv'),
                         {'kind': 'movie', 'title': 'Chinese Ghost Story', 'year': 2005})
        self.assertEqual(lokal.parse_name('/x/[SubGroup] Titel S01E02.mkv')['show'], 'Titel')
        self.assertEqual(lokal.strip_group_tag('[a4e]Chinese Ghost Story'), 'Chinese Ghost Story')

    def test_kept(self):
        for name in ('[Rec]', 'Titel [1080p]', '[Ein langer Text mit Leerzeichen] Film', 'Film'):
            self.assertEqual(lokal.strip_group_tag(name), name)

    def test_nfo_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'Chinese Ghost Story.mkv';p.write_bytes(b'x')
            p.with_suffix('.nfo').write_text('<movie><title>[a4e]Chinese Ghost Story</title><year>2005</year></movie>', encoding='utf-8')
            self.assertEqual(lokal.describe(str(p), False)['title'], 'Chinese Ghost Story')


LOCKED = (36, '', 'User interaction is not allowed.')


class KeychainLocked(test_v06308.Base):
    def setUp(self):
        super().setUp()
        netshares._KEYCHAIN_WAIT.clear();self.addCleanup(netshares._KEYCHAIN_WAIT.clear)

    def test_locked_keychain_no_pause_no_more_logins(self):
        run = test_v06214.Runner({'mount_smbfs': test_v06308.AUTH, 'security': LOCKED})
        out = netshares.ensure(self.root, runner=run, now=1000)
        self.assertEqual(set(out.values()), {netshares.KEYCHAIN_LOCKED_REASON})
        self.assertEqual(self.mounts(run), 1)                    # eine Fehlanmeldung, die zweite Freigabe wartet schon
        self.assertFalse(netshares._AUTH_PAUSE)
        for t in (1600, 2200, 2800):
            netshares.ensure(self.root, runner=run, now=t)
        self.assertEqual(self.mounts(run), 1)                    # solange gesperrt: keine weitere Anmeldung am NAS
        ok = test_v06214.Runner({'mount_smbfs': self.mount_ok, 'security': (0, '', '')})
        out = netshares.ensure(self.root, runner=ok, now=3400)   # entsperrt: sofort wieder da, ohne Pause abzuwarten
        self.assertEqual(set(out.values()), {'wieder eingebunden'})

    def test_locked_rounds_not_logged_again(self):
        run = test_v06214.Runner({'mount_smbfs': test_v06308.AUTH, 'security': LOCKED})
        with mock.patch.object(netshares, '_event') as ev:
            netshares.ensure(self.root, runner=run, now=1000)
            netshares.ensure(self.root, runner=run, now=1600)
            netshares.ensure(self.root, runner=run, now=2200)
        self.assertEqual(ev.call_count, 1)

    def test_pause_never_longer_than_one_hour(self):
        run = test_v06214.Runner({'mount_smbfs': test_v06308.AUTH, 'security': (0, '', '')})
        t = 1000
        for _ in range(8):
            netshares.ensure(self.root, runner=run, now=t)
            until = max(v[0] for v in netshares._AUTH_PAUSE.values())
            self.assertLessEqual(until - t, 3600)
            t = until + 1


class ShareBack(test_v06308.Base):
    def test_folder_reachable_right_after_remount(self):
        point = str(self.root / 'mounts' / 'nas-Movie')
        lokal.set_dirs(str(self.root), point + '/Filme')
        lokal.scan(str(self.root), now=900)                                   # Freigabe fehlt: Ordner nicht erreichbar
        st = lokal.state(str(self.root))
        self.assertFalse(next(f for f in st['folders'] if f['folder'] == point + '/Filme')['reachable'])
        netshares.ensure(self.root, runner=test_v06214.Runner({'mount_smbfs': self.mount_ok}), now=__import__('time').time() + 5)
        st = lokal.state(str(self.root))
        folder = next(f for f in st['folders'] if f['folder'] == point + '/Filme')
        self.assertTrue(folder['reachable'])
        self.assertTrue(folder['share_back'])
        self.assertEqual(st['shares_down'], 0)


if __name__ == '__main__':
    unittest.main()


# ---------------------------------------------------------------- Genre über die IMDb-Nummer eines TMDB-Films (PROBE-06314-OHNE-GENRE)
import json  # noqa: E402
import catalog  # noqa: E402
import test_v06127  # noqa: E402


class TmdbFilmImdbGenres(test_v06127.GenreBackfill):
    def retag(self, **meta):
        w = self.c.execute("SELECT id,meta FROM works WHERE kind='movie'").fetchone()
        m = json.loads(w['meta']);m.update(provider='TMDB', reference_id='4711', **meta)
        self.c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), w['id']))
        return w['id']

    def film(self, wid):
        m = json.loads(self.c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
        return m.get('genres'), m.get('genre_source'), [r[0] for r in self.c.execute('SELECT genre FROM work_genres WHERE work_id=? ORDER BY 1', (wid,))]

    def test_tmdb_film_with_imdb_number_gets_archive_genres(self):
        wid = self.retag(imdb_id='tt42')
        stats = {}
        catalog.backfill_genres(self.c, lambda ref: ['Music', 'Documentary'] if ref == 'tt42' else [], stats=stats)
        genres, source, rows = self.film(wid)
        self.assertEqual(source, catalog.TMDB_IMDB_SOURCE)
        self.assertEqual(sorted(genres), rows)
        self.assertTrue(rows)
        self.assertEqual(stats.get('tmdb_film_imdb_nummer'), 1)

    def test_without_imdb_number(self):
        wid = self.retag()                       # ohne IMDb-Nummer: der neue Weg greift nicht (andere Regeln wie bisher)
        catalog.backfill_genres(self.c, lambda ref: ['Music'])
        self.assertNotEqual(self.film(wid)[1], catalog.TMDB_IMDB_SOURCE)

    def test_archive_without_genre(self):
        wid = self.retag(imdb_id='tt42')
        catalog.backfill_genres(self.c, lambda ref: [])
        self.assertNotEqual(self.film(wid)[1], catalog.TMDB_IMDB_SOURCE)
