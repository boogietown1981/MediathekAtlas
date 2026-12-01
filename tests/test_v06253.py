"""0.6.253 – Björn 1.12.2026 20:20: „wenn eine Netzwerkfreigabe einmal erkannt ist und erstmal nur ein Ordner drin ist, sollten
beim erneuten Hinzufügen nicht alles nochmal von vorne losgehen … auch kann man noch einen Ordner nicht tiefer reingehen“.
Server: Einbinden ohne Eintragen (add=false), Trennen trägt auch Unterordner aus. Oberfläche: tests/browser/netshare_more.cjs."""
# 0.6.257: Einzelaufruf ohne echten Startordner
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import json  # noqa: E402
import sqlite3  # noqa: E402
import threading  # noqa: E402
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import imdb_archive  # noqa: E402
import lokal  # noqa: E402
import matching  # noqa: E402
import test_v06246 as v246  # noqa: E402
import test_v06250 as v250  # noqa: E402
import film_collections  # noqa: E402
import lokal_details  # noqa: E402
import lokal_tracks  # noqa: E402
import netshares  # noqa: E402
from test_v06248 import PROBE  # noqa: E402

MEDIA = lokal_details.summarize(PROBE)


class Inside(unittest.TestCase):
    def test_inside(self):
        self.assertTrue(netshares.inside('/m/nas-Filme', '/m/nas-Filme'))
        self.assertTrue(netshares.inside('/m/nas-Filme/Kinder', '/m/nas-Filme/'))
        self.assertFalse(netshares.inside('/m/nas-Filme2', '/m/nas-Filme'))
        self.assertTrue(netshares.inside('\\\\nas\\Filme\\Kinder', '\\\\nas\\Filme'))
        self.assertFalse(netshares.inside('/m/x', ''))


class Routes(unittest.TestCase):
    def setUp(self):
        import server
        self.server = server
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data';self.root.mkdir()
        self.point = Path(tmp.name) / 'mounts' / 'nas-Filme';(self.point / 'Kinder').mkdir(parents=True)
        self.other = Path(tmp.name) / 'Movie';self.other.mkdir()
        for p in (mock.patch.object(server, 'ROOT', str(self.root)), mock.patch.object(lokal, 'start_sync', return_value=True)):
            p.start();self.addCleanup(p.stop)
        self.entry = {'id': 'nas.local/Filme', 'host': 'nas.local', 'share': 'Filme', 'user': 'b', 'guest': False,
                      'mountpoint': str(self.point)}

    def call(self, fn, route, body):
        sent = []
        handler = mock.Mock(send=lambda body, status=200: sent.append((status, body)))
        fn(handler, route, body)
        return sent[0]

    def test_mount_without_adding(self):
        lokal.set_dirs(str(self.root), [str(self.other)])
        with mock.patch.object(netshares, 'mount', return_value=dict(self.entry, mounted=True)), \
                mock.patch.object(netshares, 'state', return_value={'shares': []}):
            status, body = self.call(self.server.post_netshares_mount, '/api/netshares-mount', {'host': 'nas.local', 'share': 'Filme', 'user': 'b', 'add': False})
            self.assertEqual(status, 200)
            self.assertEqual(body['mounted'], str(self.point))
            self.assertFalse(body['started'])
            self.assertEqual(lokal.dirs(str(self.root)), [str(self.other)])
            status, body = self.call(self.server.post_netshares_mount, '/api/netshares-mount', {'host': 'nas.local', 'share': 'Filme', 'user': 'b'})
            self.assertEqual(lokal.dirs(str(self.root)), [str(self.other), str(self.point)])     # wie bisher: ganze Freigabe

    def test_remove_takes_subfolders_out(self):
        lokal.set_dirs(str(self.root), [str(self.other), str(self.point / 'Kinder')])
        with mock.patch.object(netshares, 'remove', return_value=str(self.point)), \
                mock.patch.object(netshares, 'state', return_value={'shares': []}):
            status, _ = self.call(self.server.post_netshares_remove, '/api/netshares-remove', {'id': 'nas.local/Filme'})
        self.assertEqual(status, 200)
        self.assertEqual(lokal.dirs(str(self.root)), [str(self.other)])


class Ui(unittest.TestCase):
    def test_dialog_pieces(self):
        js = (ROOT / 'web' / 'lokal_archive.js').read_text(encoding='utf-8')
        for piece in ("id=\"ns-sub\"", 'Bekannte Server', "add:false", 'function pickInside', 'moreButton', 'ganz eingetragen'):
            self.assertIn(piece, js)


class ShortNameOtherProvider(v246.Archive):
    """BEFUND-06251-06252 D1: nach dem Kurzname-Lauf fand die Neu-Erkennung TVDB 294801 „Deutschland“ (2015) = Deutschland 83.
    Nutzt das IMDb-Testarchiv aus test_v06246 (dessen eigene Tests laufen dort)."""
    test_dw_clip_not_deutschland_83 = test_fitting_runtime_unchanged = test_existing_reseeded_once = None
    test_identity_with_confirmed_episode_untouched = test_without_archive_nothing = None

    def test_reseeded_work_rejects_same_series_elsewhere(self):
        c = sqlite3.connect(':memory:', check_same_thread=False);c.row_factory = sqlite3.Row;catalog.initialize(c)
        catalog.ingest(c, [{'title': 'Nazi-Kartei', 'topic': 'Deutschland', 'duration': 1023, 'channel': 'DW',
                            'description': 'x' * 70, 'url_video': 'https://example.org/dw.mp4', 'timestamp': v246.STAMP}])
        wid = c.execute('SELECT id FROM works').fetchone()[0]
        m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
        m.update(kind='series', title='Deutschland', provider='IMDb Offline', reference_id='tt4445154', year=2015, episode_verified=False)
        c.execute("UPDATE works SET kind='series',state='identified',meta=? WHERE id=?", (json.dumps(m), wid))
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            self.assertEqual(catalog.reseed_short_name_series(c)[0], 1)
        meta = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
        self.assertEqual(meta['short_name_block'], {'ref': 'tt4445154', 'year': 2015, 'names': ['deutschland', 'deutschland 83']})
        tvdb = {'provider': 'TVDB', 'reference_id': '294801', 'kind': 'series', 'title': 'Deutschland', 'year': 2015, 'similarity': 1.0,
                'confidence': 'high'}
        self.assertIn('widerlegte', ' '.join(matching.issues(meta, tvdb, work_only=True)))
        self.assertIsNone(matching.choose(meta, [tvdb], work_only=True))
        other = dict(tvdb, reference_id='999', year=2019, title='Deutschland')         # anderes Startjahr: andere Reihe
        self.assertFalse(matching.short_name_blocked(meta, other))
        self.assertFalse(matching.short_name_blocked(meta, dict(tvdb, episode_verified=True)))
        self.assertFalse(matching.short_name_blocked({}, tvdb))
        c.close()


class NfoByteExact(unittest.TestCase):
    """BEFUND-06251-06252 N1 (Latin-1-Umlaute zerstört) und N2 (ganze Datei neu geschrieben): nur der neue Block wird eingefügt,
    der Rest bleibt bytegleich. Fälle wie im Spurentest des Mac-Threads (nfo-spurentest-0625x)."""
    CASES = {
        'latin1': '<?xml version="1.0" encoding="ISO-8859-1"?>\n<movie>\n  <title>Latin1 Film</title>\n  <year>2007</year>\n'
                  '  <plot>Grüße aus München</plot>\n</movie>\n'.encode('latin-1'),
        'crlf_tabs': b'<?xml version="1.0" encoding="UTF-8"?>\r\n<movie>\r\n\t<title>CRLF Film</title>\r\n\t<year>2010</year>\r\n</movie>\r\n',
        'cdata': b'<?xml version="1.0" encoding="UTF-8"?>\n<movie>\n  <title>CDATA Film</title>\n  <year>2008</year>\n'
                 b'  <plot><![CDATA[Text mit <b>Tags</b> & Zeichen </movie>]]></plot>\n</movie>\n',
        'kodi_standalone': '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>\n<movie>\n    <title>Kodi Film</title>\n'
                           '    <plot>Ein Test &amp; noch einer – äöüß.</plot>\n    <unbekanntesfeld attr="x">bleibt</unbekanntesfeld>\n'
                           '    <fileinfo>\n        <streamdetails>\n            <video>\n                <codec>h264</codec>\n'
                           '            </video>\n        </streamdetails>\n    </fileinfo>\n</movie>\n'.encode('utf-8'),
        'bom_comment': b'\xef\xbb\xbf<?xml version="1.0" encoding="utf-8"?>\n<!-- Hand -->\n<movie><title>Einzeilig</title><fileinfo/></movie>',
    }

    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_case(self, raw):
        p = self.dir / 'Film.nfo';p.write_bytes(raw)
        return lokal_tracks.add_tracks(p, MEDIA)

    def assert_one_insertion(self, raw, data):
        p = 0
        while p < len(raw) and raw[p] == data[p]:
            p += 1
        s = 0
        while s < len(raw) - p and raw[-1 - s] == data[-1 - s]:
            s += 1
        self.assertEqual(p + s, len(raw), 'nicht bytegleich außerhalb des eingefügten Blocks')
        return data[p:len(data) - s]

    def test_all_cases_only_insert(self):
        for name, raw in self.CASES.items():
            with self.subTest(name):
                data = self.run_case(raw)
                self.assertIsNotNone(data)
                # ein leeres <fileinfo/> wird zu <fileinfo>…</fileinfo> geöffnet, sonst reine Einfügung
                added = self.assert_one_insertion(raw.replace(b'<fileinfo/>', b'<fileinfo></fileinfo>'), data)
                self.assertIn(b'<audio>', added)
                root = lokal_tracks._parse(data)
                self.assertEqual(len(root.findall('fileinfo/streamdetails/audio')), 2)

    def test_bom_and_comment_kept(self):
        data = self.run_case(self.CASES['bom_comment'])
        self.assertTrue(data.startswith(b'\xef\xbb\xbf<?xml version="1.0" encoding="utf-8"?>\n<!-- Hand -->\n<movie>'))

    def test_latin1_umlauts_kept(self):
        data = self.run_case(self.CASES['latin1'])
        self.assertIn('Grüße aus München'.encode('latin-1'), data)
        self.assertEqual(lokal_tracks._parse(data).find('plot').text, 'Grüße aus München')

    def test_crlf_and_tabs_continued(self):
        data = self.run_case(self.CASES['crlf_tabs'])
        self.assertNotIn(b'\n', data.replace(b'\r\n', b''))
        self.assertIn(b'\r\n\t\t<streamdetails>', data)

    def test_existing_video_kept_and_only_tracks_added(self):
        data = self.run_case(self.CASES['kodi_standalone'])
        self.assertTrue(data.startswith(b'<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>'))
        sd = lokal_tracks._parse(data).find('fileinfo/streamdetails')
        self.assertEqual([e.tag for e in sd], ['video', 'audio', 'audio', 'subtitle'])

    def test_wrong_or_unknown_encoding_untouched(self):
        self.assertIsNone(self.run_case('<?xml version="1.0" encoding="UTF-8"?><movie><plot>Grüße</plot></movie>'.encode('latin-1')))
        self.assertIsNone(self.run_case(b'<?xml version="1.0" encoding="x-unbekannt"?><movie/>'))
        self.assertIsNone(self.run_case('<movie/>'.encode('utf-16')))

    def test_ambiguous_place_untouched(self):
        raw = b'<movie><fileinfo><streamdetails/></fileinfo><extra><fileinfo><streamdetails/></fileinfo></extra></movie>'
        self.assertIsNone(self.run_case(raw))


class LockHost(unittest.TestCase):
    """Mac-Prüfung 0.6.252: die Prozessnummer gilt nur auf einem Rechner; bei einem geteilten Download-Ordner zweier Macs darf
    eine laufende Sperre des anderen Rechners nicht ersetzt werden."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.lock = Path(tmp.name) / 'Film.lock.partial'

    def test_other_host_kept_until_stale(self):
        import downloads
        import time
        self.lock.write_text('999999@anderer-mac')
        with self.assertRaisesRegex(ValueError, 'anderen Rechner'):
            downloads.take_lock(self.lock)
        downloads.take_lock(self.lock, now=time.time() + downloads.LOCK_STALE_SECONDS + 5)
        self.assertIn('@', self.lock.read_text())

    def test_own_host_dead_pid_replaced(self):
        import downloads
        import os
        import subprocess
        proc = subprocess.Popen([sys.executable, '-c', 'pass']);proc.wait()
        self.lock.write_text('%d@%s' % (proc.pid, downloads._host()))
        downloads.take_lock(self.lock)
        self.assertEqual(self.lock.read_text(), '%d@%s' % (os.getpid(), downloads._host()))


class CollectionByYear(v250.Collections):
    """Mac-Prüfung 0.6.251 F1: Archivfilm der Filmreihe mit anderem Titel als bei TMDB stand als „fehlt“."""
    test_local_parts_by_set = test_tmdb_parts_merged = test_without_key_or_offline = test_search_only_unique_same_name = None

    def test_same_year_single_open_part(self):
        def fetch(path, key, params=None):
            return {'name': 'Avengers', 'parts': [
                {'id': 24428, 'title': 'The Avengers', 'release_date': '2012-04-25'},
                {'id': 299534, 'title': 'Avengers: Endgame', 'release_date': '2019-04-24'},
                {'id': 299536, 'title': 'Avengers: Infinity War', 'release_date': '2018-04-25'}]}
        out = film_collections.collection(str(self.root), "Marvel's The Avengers Filmreihe", '86311', 'k' * 32, fetch)
        self.assertEqual([(p['year'], bool(p.get('local_id'))) for p in out['parts']], [(2012, True), (2018, False), (2019, True)])


if __name__ == '__main__':
    unittest.main()
