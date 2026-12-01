"""0.6.248 – Björn 1.12.2026: „bestehende NFO erkennen bzw. wenn Dateien runtergeladen werden, diese Informationen [Ton- und
Untertitelspuren] neben anderen Informationen dort mit aufnehmen“. Dazu BEFUND-06247: DW „Deutschland“ kam über die
Themen-Vorlage zurück zu „Deutschland 83“; YouTube-Abos: ein Ereignis je Durchgang, Video größer als das ganze Budget = „zu groß“."""
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import core  # noqa: E402
import download_nfo  # noqa: E402
import imdb_archive  # noqa: E402
import lokal  # noqa: E402
import lokal_details  # noqa: E402
import test_v06246 as v246  # noqa: E402

PROBE = {'format': {'duration': '5400.2', 'format_name': 'matroska'},
         'streams': [{'codec_type': 'video', 'codec_name': 'hevc', 'width': 1920, 'height': 1080, 'avg_frame_rate': '25/1'},
                     {'codec_type': 'audio', 'codec_name': 'eac3', 'channels': 6, 'tags': {'language': 'ger'}, 'disposition': {'default': 1}},
                     {'codec_type': 'audio', 'codec_name': 'aac', 'channels': 2, 'tags': {'language': 'eng'}},
                     {'codec_type': 'subtitle', 'codec_name': 'subrip', 'tags': {'language': 'ger'}, 'disposition': {'forced': 1}}]}

KODI = b'''<?xml version="1.0"?><movie><title>Alt</title><year>2001</year><uniqueid type="imdb">tt0000010</uniqueid>
<fileinfo><streamdetails><video><codec>h264</codec><width>1280</width><height>720</height><durationinseconds>5400</durationinseconds></video>
<audio><codec>ac3</codec><language>ger</language><channels>6</channels></audio><audio><codec>aac</codec><language>eng</language>
<channels>2</channels></audio><subtitle><language>ger</language></subtitle></streamdetails></fileinfo></movie>'''


def tracks(root):
    sd = root.find('fileinfo/streamdetails')
    return [(e.tag, e.findtext('codec'), e.findtext('language'), e.findtext('channels')) for e in sd]


class StreamDetails(unittest.TestCase):
    def test_write_from_ffprobe(self):
        media = lokal_details.summarize(PROBE)
        root = ET.Element('movie')
        lokal_details.streamdetails(root, media)
        self.assertEqual(tracks(root), [('video', 'hevc', None, None), ('audio', 'eac3', 'ger', '6'), ('audio', 'aac', 'eng', '2'),
                                        ('subtitle', 'subrip', 'ger', None)])
        v = root.find('fileinfo/streamdetails/video')
        self.assertEqual((v.findtext('width'), v.findtext('height'), v.findtext('durationinseconds')), ('1920', '1080', '5400'))

    def test_read_existing_nfo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'a.nfo';p.write_bytes(KODI)
            m = lokal_details.nfo_media(p)
            self.assertEqual(m['source'], 'nfo')
            self.assertEqual([(t['language'], t['codec'], t['channels']) for t in m['audio']], [('de', 'AC-3', '5.1'), ('en', 'AAC', 'Stereo')])
            self.assertEqual([t['language'] for t in m['subtitles']], ['de'])
            self.assertEqual((m['video']['width'], m['duration']), (1280, 5400))
            rows = lokal_details.rows(m)
            self.assertEqual(rows[1], ['Tonspuren (laut NFO)', 'Deutsch · AC-3 5.1; Englisch · AAC Stereo'])
            # ohne Ton-/Untertitelangaben, unlesbar oder mit DOCTYPE: nichts
            p.write_bytes(b'<movie><fileinfo><streamdetails><video><codec>h264</codec></video></streamdetails></fileinfo></movie>')
            self.assertIsNone(lokal_details.nfo_media(p))
            p.write_bytes(b'<movie><title>')
            self.assertIsNone(lokal_details.nfo_media(p))
            self.assertIsNone(lokal_details.nfo_media(Path(tmp) / 'fehlt.nfo'))

    def test_core_nfo_channels_and_size(self):
        import downloads
        data = core.nfo({'kind': 'movie', 'title': 'X', 'year': 2001}, downloads.quality_summary(PROBE), 5400)
        root = ET.fromstring(data)
        self.assertEqual(tracks(root)[:2], [('video', 'hevc', None, None), ('audio', 'eac3', 'ger', '6')])
        self.assertEqual(root.findtext('fileinfo/streamdetails/video/width'), '1920')
        self.assertEqual(root.findtext('fileinfo/streamdetails/video/durationinseconds'), '5400')


class LocalArchive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data';self.root.mkdir()
        self.share = Path(tmp.name) / 'Movie';self.share.mkdir()
        p = mock.patch.object(lokal, 'MIN_SIZE', 4);p.start();self.addCleanup(p.stop)
        self.video = self.share / 'Film (2001).mkv';self.video.write_bytes(b'video')
        lokal.set_dirs(str(self.root), str(self.share))
        lokal.scan(str(self.root))
        self.id = lokal._hash('f', str(self.video))

    def test_media_falls_back_to_nfo(self):
        self.video.with_suffix('.nfo').write_bytes(KODI)
        with mock.patch.object(lokal_details, '_ffprobe', return_value=None):
            m = lokal_details.media(str(self.root), self.id)
        self.assertEqual((m['source'], len(m['audio'])), ('nfo', 2))
        self.assertIn('ffprobe fehlt', m['note'])
        self.assertIsNone(lokal_details.cached_media(str(self.root), self.id))        # nicht zwischengespeichert
        self.video.with_suffix('.nfo').unlink()
        with mock.patch.object(lokal_details, '_ffprobe', return_value=None), self.assertRaises(ValueError):
            lokal_details.media(str(self.root), self.id)

    def test_foreign_nfo_tracks_not_used(self):
        self.video.with_suffix('.nfo').write_bytes(KODI.replace(b'<year>2001</year>', b'<year>2015</year>'))
        with mock.patch.object(lokal_details, '_ffprobe', return_value=None), self.assertRaises(ValueError):
            lokal_details.media(str(self.root), self.id)

    def test_written_nfo_carries_tracks(self):
        import lokal_enrichment
        report = {'status': 'candidate', 'from_reference': True, 'metadata': {'title': 'Film', 'year': 2001},
                  'references': [{'provider': 'IMDb Offline', 'reference_id': 'tt0000010', 'title': 'Film', 'year': 2001, 'eligible': True}]}

        def run(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 0, json.dumps(PROBE).encode(), b'')
        with mock.patch.object(lokal_enrichment, 'cached', return_value=report), \
                mock.patch.object(lokal_details, '_ffprobe', return_value='/usr/bin/ffprobe'):
            lokal_details.write_nfo(str(self.root), self.id, runner=run)
        root = ET.parse(self.video.with_suffix('.nfo')).getroot()
        self.assertEqual([t[0] for t in tracks(root)], ['video', 'audio', 'audio', 'subtitle'])
        self.assertEqual(root.findtext('fileinfo/streamdetails/audio/language'), 'ger')


class Downloads(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.c = sqlite3.connect(':memory:');catalog.initialize(self.c)
        self.c.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,payload TEXT,state TEXT)')
        self.addCleanup(self.c.close)

    def add(self, name, nfo=None, side=None, meta=None):
        video = self.dir / (name + '.mkv');video.write_bytes(b'x')
        if nfo is not None:
            video.with_suffix('.nfo').write_bytes(nfo)
        if side is not None:
            video.with_suffix('.metadata.json').write_text(json.dumps(side))
        job = {'id': name, 'source': {}, 'metadata': {'kind': 'movie', 'title': name, 'year': 2001, **(meta or {})}, 'path': str(video)}
        self.c.execute("INSERT INTO jobs VALUES(?,?,'done')", (name, json.dumps(job)))
        return video

    def test_existing_nfo_gets_tracks_once(self):
        plain = (b'<?xml version="1.0"?><movie><title>Eigen</title><plot>bleibt</plot><uniqueid type="tmdb">55</uniqueid>'
                 b'<fileinfo><streamdetails><video><codec>h264</codec></video></streamdetails></fileinfo></movie>')
        side = self.add('MitJson', plain, {'streams': [{'type': 'audio', 'codec': 'aac', 'language': 'deu', 'channels': 2},
                                                       {'type': 'subtitle', 'language': 'deu'}], 'duration': 5400})
        probed = self.add('OhneJson', plain)
        full = self.add('Fertig', KODI)
        calls = []

        def probe(path):
            calls.append(Path(path).name)
            return PROBE
        r = download_nfo.check(self.c, [self.dir], probe=probe)
        self.assertEqual(r['tracks_added'], 2)
        self.assertEqual(calls, ['OhneJson.mkv'])                                 # Spuren aus metadata.json zuerst
        root = ET.parse(side.with_suffix('.nfo')).getroot()
        self.assertEqual((root.findtext('plot'), root.find('uniqueid').text), ('bleibt', '55'))     # alles andere bleibt
        self.assertEqual(tracks(root), [('video', 'h264', None, None), ('audio', 'aac', 'ger', '2'), ('subtitle', None, 'ger', None)])   # 0.6.254: Kodi-Sprache wie im Archiv
        self.assertEqual(side.with_name('MitJson.nfo.bak').read_bytes(), plain)
        self.assertEqual([t[0] for t in tracks(ET.parse(probed.with_suffix('.nfo')).getroot())], ['video', 'audio', 'audio', 'subtitle'])
        self.assertEqual(full.with_suffix('.nfo').read_bytes(), KODI)              # hat schon Tonspuren: unberührt
        again = download_nfo.check(self.c, [self.dir], probe=probe)
        self.assertEqual(again['tracks_added'], 0)

    def test_new_nfo_probes_when_sidecar_has_no_tracks(self):
        video = self.add('Neu', side={'streams': [], 'duration': 5400}, meta={'imdb_id': 'tt0000042'})   # 0.6.260: nur Erkanntes bekommt eine NFO
        download_nfo.check(self.c, [self.dir], probe=lambda p: PROBE)
        root = ET.parse(video.with_suffix('.nfo')).getroot()
        self.assertEqual(root.findtext('fileinfo/streamdetails/audio/channels'), '6')

    def test_probe_limit_and_failure(self):
        for i in range(3):
            self.add('F%d' % i, b'<movie><title>x</title></movie>')
        r = download_nfo.check(self.c, [self.dir], probe=lambda p: PROBE, probe_limit=1)
        self.assertEqual(r['tracks_added'], 1)

        def broken(p):
            raise ValueError('kaputt')
        r = download_nfo.check(self.c, [self.dir], probe=broken)
        self.assertEqual(r['tracks_added'], 0)

    def test_archive_untouched(self):
        video = self.add('ImArchiv', b'<movie><title>x</title></movie>')
        r = download_nfo.check(self.c, [self.dir], exclude=[self.dir], probe=lambda p: PROBE)
        self.assertEqual((r['tracks_added'], video.with_suffix('.nfo').read_bytes()), (0, b'<movie><title>x</title></movie>'))


class TemplateShortName(v246.Archive):
    """BEFUND-06247: series_templates „deutschland“ → tt4445154 holte die 8 DW-Werke nach dem Neu-Seed sofort zurück."""
    def run_case(self, duration):
        c = sqlite3.connect(':memory:');c.row_factory = sqlite3.Row;catalog.initialize(c)
        tpl = {'kind': 'series', 'title': 'Deutschland', 'provider': 'IMDb Offline', 'reference_id': 'tt4445154', 'year': 2015}
        c.execute('INSERT INTO series_templates VALUES(?,?,?,?)', ('deutschland', 'IMDb Offline', 'tt4445154', json.dumps(tpl)))
        src = {'title': 'Nazi-Kartei mit dunklen Familiengeheimnissen', 'topic': 'Deutschland', 'duration': duration,
               'timestamp': v246.STAMP, 'channel': 'DW'}
        row = {'kind': 'unknown', 'meta': json.dumps(catalog.seed(src))}
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            known = catalog.series_template_candidate(c, row, src)
            origin = catalog.origin_meta(c, src)[1]
        c.close()
        return known, origin

    def test_short_clip_ignores_template(self):
        self.assertEqual(self.run_case(994), (None, None))

    def test_fitting_runtime_keeps_template(self):
        known, origin = self.run_case(2540)
        self.assertEqual((known or {}).get('reference_id'), 'tt4445154')
        self.assertEqual((origin or {}).get('reference_id'), 'tt4445154')

    def test_without_archive_unchanged(self):
        self.assertFalse(catalog.short_name_conflict({'provider': 'IMDb Offline', 'reference_id': 'tt4445154', 'title': 'Deutschland'},
                                                     {'duration': 994}))


from test_v0607_youtube_abos import Fixture, NOW as YNOW  # noqa: E402
import youtube_abos as ab  # noqa: E402


class AboTooBig(Fixture):
    def test_bigger_than_budget_named_and_one_event(self):
        def est(v, q='720'):
            return (1500 if int(v.get('duration') or 0) == 457 else 300) * 1000 ** 2
        mock.patch.object(ab, 'estimate', est).start()
        events = []
        mock.patch.object(ab, '_notify', lambda name, **f: events.append((name, f))).start()
        abo = ab.add(self.root, {'url': '@Kinderkanal', 'mode': 'new', 'start_count': 5, 'budget_gb': 1}, now=YNOW)
        ab.check(self.root, abo, now=YNOW, request=self.api)
        rows = [r for r in self.videos(abo).values() if r['state'] != 'old']
        big = [r for r in rows if r['duration'] == 457]
        self.assertEqual(len([r for r in rows if r['state'] == 'queued']), 3)
        self.assertEqual((big[0]['state'], big[0]['reason']), ('wanted', ab.TOO_BIG_REASON))
        skips = [f for n, f in events if n == 'youtube_abo_budget_skip']
        self.assertLessEqual(len(skips), 1)
        self.assertEqual(skips[0]['too_big'], 1)
        info = ab.overview(self.root) if hasattr(ab, 'overview') else None
        if isinstance(info, dict):
            reasons = [r['reason'] for a in info.get('abos', []) for r in a.get('reasons') or []]
            self.assertIn(ab.TOO_BIG_REASON, reasons)


if __name__ == '__main__':
    unittest.main()
