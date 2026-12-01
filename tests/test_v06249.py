"""0.6.249 – Björn 1.12.2026 19:37: „bei der nfo, wenn dort keine Ton- und Untertitelspuren erfasst sind, möchte ich, dass diese
ergänzt werden, auch ohne dass ich dies extra bestätige“ und „sehe ich den Fortschritt der gescannten Dateien irgendwo?“.
Hintergrundlauf lokal_tracks: Spuren lesen, fehlende Spurangaben in vorhandene NFO, Fortschritt unter „Lokale Medien“."""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import lokal  # noqa: E402
import lokal_details  # noqa: E402
import lokal_tracks  # noqa: E402
from test_v06248 import PROBE  # noqa: E402

MEDIA = lokal_details.summarize(PROBE)
OWN = (b'<?xml version="1.0" encoding="UTF-8"?>\n<!-- von Hand gepflegt -->\n<movie><title>Film</title><year>2001</year>'
       b'<eigenesfeld wert="1">bleibt</eigenesfeld><uniqueid type="imdb">tt0000010</uniqueid>'
       b'<fileinfo><streamdetails><video><codec>h264</codec><width>1280</width></video></streamdetails></fileinfo></movie>')


class AddTracks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.nfo = Path(tmp.name) / 'Film (2001).nfo'

    def test_adds_only_missing_and_keeps_the_rest(self):
        self.nfo.write_bytes(OWN)
        data = lokal_tracks.add_tracks(self.nfo, MEDIA)
        text = data.decode('utf-8')
        self.assertIn('<!-- von Hand gepflegt -->', text)
        root = ET.fromstring(data)
        self.assertEqual(root.find('eigenesfeld').text, 'bleibt')
        self.assertEqual(root.find('eigenesfeld').get('wert'), '1')
        sd = root.find('fileinfo/streamdetails')
        self.assertEqual([e.tag for e in sd], ['video', 'audio', 'audio', 'subtitle'])
        self.assertEqual(sd.find('video/codec').text, 'h264')                 # vorhandenes Bild bleibt, kein zweites
        self.assertEqual(sd.find('audio/language').text, 'ger')

    def test_existing_tracks_never_overwritten(self):
        # 0.6.253 (Code-Review 0.6.252 F2): vorhandene Angaben bleiben, jeder fehlende Typ wird einzeln ergänzt (wie bei Downloads)
        self.nfo.write_bytes(b'<movie><fileinfo><streamdetails><audio><language>eng</language></audio></streamdetails></fileinfo></movie>')
        sd = ET.fromstring(lokal_tracks.add_tracks(self.nfo, MEDIA)).find('fileinfo/streamdetails')
        self.assertEqual([e.tag for e in sd], ['audio', 'video', 'subtitle'])
        self.assertEqual(sd.find('audio/language').text, 'eng')               # nicht überschrieben, keine zweite Tonspurliste
        self.nfo.write_bytes(b'<movie><fileinfo><streamdetails><subtitle><language>ger</language></subtitle></streamdetails></fileinfo></movie>')
        sd = ET.fromstring(lokal_tracks.add_tracks(self.nfo, MEDIA)).find('fileinfo/streamdetails')
        self.assertEqual([e.tag for e in sd], ['subtitle', 'video', 'audio', 'audio'])
        self.nfo.write_bytes(b'<movie><fileinfo><streamdetails><audio/><subtitle/></streamdetails></fileinfo></movie>')
        self.assertIsNone(lokal_tracks.add_tracks(self.nfo, MEDIA))           # beides da: nichts zu tun

    def test_odd_files_untouched(self):
        for raw in (b'https://www.imdb.com/title/tt0000010/', b'<movie><title>', b'<tvshow><title>x</title></tvshow>',
                    b'<!DOCTYPE movie [<!ENTITY x "y">]><movie/>'):
            self.nfo.write_bytes(raw)
            self.assertIsNone(lokal_tracks.add_tracks(self.nfo, MEDIA), raw)
        self.nfo.write_bytes(b'<movie/>')
        self.assertIsNone(lokal_tracks.add_tracks(self.nfo, {'audio': [], 'subtitles': []}))   # Datei ohne Spuren
        root = ET.fromstring(lokal_tracks.add_tracks(self.nfo, MEDIA))
        self.assertEqual(root.find('fileinfo/streamdetails/video/durationinseconds').text, '5400')


class Run(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data';self.root.mkdir()
        self.share = Path(tmp.name) / 'Movie';self.share.mkdir()
        p = mock.patch.object(lokal, 'MIN_SIZE', 4);p.start();self.addCleanup(p.stop)
        self.calls = []

    def film(self, name, nfo=None, folder=None):
        d = folder or self.share / name
        d.mkdir(exist_ok=True)
        path = d / (name + '.mkv');path.write_bytes(b'video')
        if nfo is not None:
            path.with_suffix('.nfo').write_bytes(nfo)
        return path

    def scan(self):
        lokal.set_dirs(str(self.root), str(self.share))
        lokal.scan(str(self.root))

    def probe(self, root, item_id):
        self.calls.append(item_id)
        return dict(MEDIA)

    def test_run_completes_nfo_and_counts(self):
        a = self.film('Film (2001)', OWN)
        b = self.film('Ohne NFO (2002)')
        c = self.film('Fertig (2003)', b'<movie><title>Fertig</title><year>2003</year><fileinfo><streamdetails><audio><codec>aac</codec>'
                                       b'</audio></streamdetails></fileinfo></movie>')
        d = self.film('Fremd (2012)', b'<movie><title>Anderer</title><year>2015</year></movie>')   # beschreibt anderen Film
        self.scan()
        stamp_before = {r['id']: r['nfo_mtime'] for r in self._rows()}
        out = lokal_tracks.run_once(str(self.root), threading.Event(), pause=0, probe=self.probe)
        self.assertEqual((out['total'], out['nfo_added'], out['errors']), (4, 2, 0))   # 0.6.253: „Fertig“ bekommt die Untertitel
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(ET.parse(a.with_suffix('.nfo')).getroot().find('fileinfo/streamdetails/audio/channels').text, '6')
        self.assertEqual(a.with_name(a.stem + '.nfo.bak').read_bytes(), OWN)
        self.assertFalse(b.with_suffix('.nfo').exists())                       # ohne NFO: im Archiv nichts anlegen
        done = c.with_suffix('.nfo').read_bytes()                                  # Ton schon da: nur Untertitel ergänzt (F2)
        self.assertIn(b'<subtitle>', done)
        self.assertEqual(done.count(b'<audio>'), 1)
        self.assertNotIn(b'streamdetails', d.with_suffix('.nfo').read_bytes())  # fremde NFO: unberührt
        # der NFO-Merker ist nachgezogen: das nächste Einlesen zählt die Datei nicht als geändert
        rows = {r['id']: r['nfo_mtime'] for r in self._rows()}
        fid = lokal._hash('f', str(a))
        self.assertGreaterEqual(rows[fid], stamp_before[fid])
        summary = lokal.scan(str(self.root))
        self.assertFalse(any(e.get('changed') for e in summary or [] if isinstance(e, dict)), summary)
        again = lokal_tracks.run_once(str(self.root), threading.Event(), pause=0, probe=self.probe)
        self.assertEqual(again['nfo_added'], 0)
        self.assertEqual(lokal.state(str(self.root))['tracks']['total'], 4)

    def _rows(self):
        db = lokal._connect(str(self.root))
        try:
            return [dict(r) for r in db.execute("SELECT id, nfo_mtime FROM lokal_items WHERE kind='movie'")]
        finally:
            db.close()

    @unittest.skipIf(os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0), 'Schreibschutz greift nicht als root')
    def test_read_only_folder_skipped(self):
        a = self.film('Film (2001)', OWN)
        self.scan()
        os.chmod(a.with_suffix('.nfo'), 0o444);os.chmod(a.parent, 0o555)
        self.addCleanup(os.chmod, a.parent, 0o755)
        out = lokal_tracks.run_once(str(self.root), threading.Event(), pause=0, probe=self.probe)
        self.assertEqual((out['nfo_added'], out['nfo_skipped']), (0, 1))

    def test_read_only_detected(self):
        a = self.film('Film (2001)', OWN)
        self.scan()
        with mock.patch.object(lokal_tracks.os, 'access', return_value=False):
            out = lokal_tracks.run_once(str(self.root), threading.Event(), pause=0, probe=self.probe)
        self.assertEqual((out['nfo_added'], out['nfo_skipped']), (0, 1))
        self.assertEqual(a.with_suffix('.nfo').read_bytes(), OWN)

    def test_unmounted_folder_waits(self):
        self.film('Film (2001)', OWN)
        self.scan()
        for p in self.share.rglob('*'):
            if p.is_file():
                p.unlink()
        for p in sorted(self.share.glob('*'), reverse=True):
            p.rmdir()
        out = lokal_tracks.run_once(str(self.root), threading.Event(), pause=0, probe=self.probe)
        self.assertEqual((self.calls, out['errors']), ([], 0))

    def test_errors_counted_and_no_ffprobe(self):
        self.film('Film (2001)', OWN)
        self.scan()

        def broken(root, item):
            raise ValueError('Die Datei ließ sich nicht lesen')
        out = lokal_tracks.run_once(str(self.root), threading.Event(), pause=0, probe=broken)
        self.assertEqual(out['errors'], 1)
        self.assertIn('nicht lesen', out['last_error'])
        with mock.patch.object(lokal_details, '_ffprobe', return_value=None):
            out = lokal_tracks.run_once(str(self.root), threading.Event(), pause=0)
        self.assertIn('ffprobe fehlt', out['last_error'])

    def test_only_one_run_at_a_time(self):
        self.film('Film (2001)', OWN)
        self.scan()
        with lokal_tracks._LOCK:
            self.assertIsNone(lokal_tracks.run_once(str(self.root), threading.Event(), pause=0, probe=self.probe))


class Ui(unittest.TestCase):
    def test_progress_and_one_row_per_share(self):
        js = (ROOT / 'web' / 'lokal_archive.js').read_text(encoding='utf-8')
        self.assertIn('Dateien gelesen', js)
        self.assertIn("'lokal-archive-tracks'", js)
        self.assertIn('window.AtlasShares={byMount', js)
        self.assertIn('if(folders.includes(s.mountpoint))continue;', js)
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('target=lokal_tracks.loop', server)


if __name__ == '__main__':
    unittest.main()
