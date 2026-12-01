"""0.6.255 – Björn 1.12.2026: YouTube-Dateinamen „sonderzeichen, bilder bzw das in den eckigen klammern muss ja nicht sein“
(Beispiel „2026-11-19 - 🔴 LIVE Kinder lernen Schwimmen & Spielen im Pool – Wasserspaß, … [Pl130Xci2Ng] - 1080p - H264 AAC.mp4“)."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import core  # noqa: E402
import download_nfo  # noqa: E402
import film_collections  # noqa: E402
import lokal  # noqa: E402
import people  # noqa: E402
import test_v06248 as v248  # noqa: E402
import test_v06250 as v250  # noqa: E402
import youtube_abos as ab  # noqa: E402

TITLE = '🔴 LIVE Kinder lernen Schwimmen & Spielen im Pool – Wasserspaß, Lernvideo, Familie Vania'
ABO = {'id': 1, 'title': 'Familie Vania', 'kids': 1, 'quality': '1080'}


def video(vid, title=TITLE):
    return {'video': vid, 'title': title, 'published': '2026-11-19T08:00:00Z'}


class Names(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.c = sqlite3.connect(':memory:')
        self.c.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY,payload TEXT,state TEXT)')

    def job(self, vid, title=TITLE):
        return ab.free_target(self.c, ab.build_job(self.dir, self.dir, ABO, video(vid, title), now=1))

    def add(self, job, state='queued'):
        self.c.execute('INSERT INTO jobs VALUES(?,?,?)', (job['id'], json.dumps(job), state))

    def test_bjoerns_example_without_id_and_emoji(self):
        name = Path(self.job('Pl130Xci2Ng')['target']).name
        self.assertEqual(name, '2026-11-19 - LIVE Kinder lernen Schwimmen & Spielen im Pool - Wasserspaß, Lernvideo, Familie Vania.mp4')
        self.assertNotIn('[', name)
        self.assertNotRegex(name, r'[<>:"/\\|?*–\U0001F300-\U0001FAFF]')        # Windows/exFAT/SMB-tauglich

    def test_same_name_other_video_gets_number(self):
        first = self.job('aaaaaaaaaaa');self.add(first)
        second = self.job('bbbbbbbbbbb')
        self.assertTrue(second['target'].endswith('Familie Vania (2).mp4'))
        self.assertEqual(second['source']['_target'], second['target'])
        self.add(second)
        self.assertTrue(self.job('ccccccccccc')['target'].endswith('(3).mp4'))
        # dasselbe Video: Name bleibt, portal_duplicate meldet den laufenden Auftrag
        self.assertEqual(self.job('aaaaaaaaaaa')['target'], first['target'])

    def test_file_on_disk(self):
        planned = Path(self.job('aaaaaaaaaaa')['target'])
        planned.parent.mkdir(parents=True, exist_ok=True)
        done = planned.with_name(planned.stem + ' - 1080p - H264 AAC.mp4');done.write_bytes(b'x')
        done.with_suffix('.metadata.json').write_text(json.dumps({'source': {'_video_id': 'aaaaaaaaaaa'}}))
        with self.assertRaises(FileExistsError):                  # dasselbe Video liegt schon da
            self.job('aaaaaaaaaaa')
        self.assertTrue(self.job('bbbbbbbbbbb')['target'].endswith('(2).mp4'))     # anderes Video, gleicher Name

    def test_old_name_with_id_counts_as_present(self):
        # 0.6.257 (Mac-Prüfung 0.6.256): Video nur unter altem Namen „… [Kennung] - 720p …“ und noch „gewünscht“
        planned = Path(self.job('aaaaaaaaaaa')['target'])
        planned.parent.mkdir(parents=True, exist_ok=True)
        (planned.parent / (planned.stem + ' [aaaaaaaaaaa] - 720p - H264 AAC.mp4')).write_bytes(b'x')
        with self.assertRaises(FileExistsError):
            self.job('aaaaaaaaaaa')
        self.assertTrue(self.job('bbbbbbbbbbb')['target'].endswith('Familie Vania.mp4'))     # anderes Video: Name frei

    def test_nfo_keeps_id(self):
        meta = core.validate_meta({'kind': 'movie', 'title': 'X', 'provider': 'YouTube', 'state': 'manual'})
        root = ET.fromstring(core.nfo(meta, [], 60, 'Pl130Xci2Ng'))
        self.assertEqual([(u.get('type'), u.get('default'), u.text) for u in root.iter('uniqueid')], [('youtube', 'true', 'Pl130Xci2Ng')])
        self.assertEqual(list(ET.fromstring(core.nfo(meta, [], 60, '<bad>')).iter('uniqueid')), [])
        self.assertEqual(list(ET.fromstring(core.nfo(meta, [], 60)).iter('uniqueid')), [])


class Existing(unittest.TestCase):
    def test_only_quality_may_follow(self):
        with tempfile.TemporaryDirectory() as tmp:
            planned = Path(tmp) / 'Titel.mp4'
            other = Path(tmp) / 'Titel - Teil 2 - 1080p - H264 AAC.mp4';other.write_bytes(b'x')
            self.assertIsNone(core.existing_download(planned))      # vorher fälschlich „schon geladen“
            mine = Path(tmp) / 'Titel - 720p - VP9 Opus.mp4';mine.write_bytes(b'x')
            self.assertEqual(core.existing_download(planned), mine)
            for label in ('64p - MPEG4', '2160p - HEVC E-AC-3', 'H264 AAC', '480p - MPEG2 TrueHD'):
                self.assertTrue(core.QUALITY_SUFFIX.fullmatch(label), label)
            self.assertEqual(core.existing_download(Path(tmp) / 'Titel - Teil 2.mp4'), other)


class DownloadSubtitles(v248.Downloads):
    """Mac-Prüfung 0.6.253: Download-NFO mit Tonspur bekam keine Untertitel (Archiv schon)."""
    test_existing_nfo_gets_tracks_once = test_new_nfo_probes_when_sidecar_has_no_tracks = None
    test_probe_limit_and_failure = test_archive_untouched = None

    def test_subtitle_added_next_to_audio_without_probe(self):
        nfo = (b'<?xml version="1.0"?><movie><title>T</title><fileinfo><streamdetails><audio><codec>aac</codec>'
               b'<language>ger</language></audio></streamdetails></fileinfo></movie>')
        video = self.add('MitTon', nfo, {'streams': [{'type': 'audio', 'codec': 'aac', 'language': 'deu'},
                                                     {'type': 'subtitle', 'language': 'deu'}]})
        plain = self.add('OhneUT', nfo, {'streams': [{'type': 'audio', 'codec': 'aac', 'language': 'deu'}]})
        calls = []
        r = download_nfo.check(self.c, [self.dir], probe=lambda p: calls.append(p) or v248.PROBE)
        self.assertEqual((r['tracks_added'], calls), (1, []))               # kein ffprobe, wenn Ton schon da
        out = video.with_suffix('.nfo').read_bytes()
        self.assertEqual(out.replace(b'<subtitle><language>ger</language></subtitle>', b''), nfo)
        self.assertEqual(plain.with_suffix('.nfo').read_bytes(), nfo)
        self.assertEqual(download_nfo.check(self.c, [self.dir])['tracks_added'], 0)


class PeopleOffline(unittest.TestCase):
    def test_offline_share_still_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = lokal._connect(tmp)
            cols = [r[1] for r in db.execute('PRAGMA table_info(lokal_items)')]
            base = {c: '' for c in cols}
            for i, state in (('a', 'ok'), ('b', 'offline'), ('c', 'gone')):
                row = dict(base, id=i, kind='movie', title='Film ' + i, year=2001, imdb_id='tt000000' + str('abc'.index(i) + 1), state=state)
                row = {k: v for k, v in row.items() if v != '' or k in ('imdb_id', 'tmdb_id')}
                try:
                    db.execute('INSERT INTO lokal_items(%s) VALUES(%s)' % (','.join(row), ','.join('?' * len(row))), list(row.values()))
                except sqlite3.IntegrityError as exc:
                    self.skipTest(str(exc))
            db.commit();db.close()
            self.assertEqual(sorted(people.local_titles(tmp)), ['tt0000001', 'tt0000002'])


class CollectionByImdb(v250.Collections):
    test_local_parts_by_set = test_tmdb_parts_merged = test_without_key_or_offline = test_search_only_unique_same_name = None

    def test_part_without_set_found_by_imdb(self):
        d = self.share / 'Age of Ultron (2015)';d.mkdir()
        (d / (d.name + '.mkv')).write_bytes(b'video')
        (d / (d.name + '.nfo')).write_text('<movie><title>Age of Ultron</title><year>2015</year>'
                                           '<uniqueid type="imdb">tt2395427</uniqueid></movie>', encoding='utf-8')
        lokal.scan(str(self.root))
        asked = []

        def fetch(path, key, params=None):
            asked.append(path)
            if path == 'collection/86311':
                return {'name': 'Avengers Filmreihe', 'parts': [
                    {'id': 24428, 'title': 'The Avengers', 'release_date': '2012-04-25'},
                    {'id': 99861, 'title': 'Avengers: Age of Ultron', 'release_date': '2015-04-22'},
                    {'id': 299536, 'title': 'Avengers: Infinity War', 'release_date': '2018-04-25'},
                    {'id': 299534, 'title': 'Avengers: Endgame', 'release_date': '2019-04-24'}]}
            return {'imdb_id': {'movie/99861/external_ids': 'tt2395427', 'movie/299536/external_ids': 'tt4154756'}[path]}
        out = film_collections.collection(str(self.root), "Marvel's The Avengers Filmreihe", '', 'k' * 32, fetch)
        self.assertEqual([(p['year'], bool(p.get('local_id'))) for p in out['parts']], [(2012, True), (2015, True), (2018, False), (2019, True)])
        self.assertIn('movie/99861/external_ids', asked)
        # 2018: Archivfilm aus 2019 liegt nah, ist aber schon vergeben – kein Abruf, keine falsche Verbindung
        self.assertNotIn('movie/299536/external_ids', asked)


class Wiring(unittest.TestCase):
    def test_download_passes_video_id_and_abo_uses_free_target(self):
        src = (ROOT / 'downloads.py').read_text(encoding='utf-8')
        self.assertIn("video_id=row.get('_video_id') if row.get('_resolver')=='youtube' else ''", src)   # 0.6.260
        self.assertIn('core.nfo(meta,streams,duration,video_id)', src)
        self.assertIn('free_target(c, build_job(', (ROOT / 'youtube_abos.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
