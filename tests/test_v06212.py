"""0.6.212 – Björn 1.12.2026: „Age of Ultron“ zweimal im Dashboard (MacBook Pro M4, 0.6.207). Mac-Befund: die NFO-Datei von
„Marvel's The Avengers (2012).mp4“ beschreibt Age of Ultron (2015); ebenso „Ostwind (2017).mp4“ → Ostwind 2013 und
„Rico, Oskar und die Tieferschatten - (2014)“ → Predator: Badlands (2025). Widerspricht das Jahr im Dateinamen der NFO um mehr als
ein Jahr, gelten Name und Jahr der Datei; Kennungen, Inhalt, Cover und Freigabe der NFO entfallen; der alte Abgleich wird vergessen."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import local_titles  # noqa: E402
import lokal  # noqa: E402

ULTRON = ('<movie><title>Avengers: Age of Ultron</title><year>2015</year><plot>Ultron</plot><genre>Action</genre>'
          '<uniqueid type="imdb">tt2395427</uniqueid><uniqueid type="tmdb">99861</uniqueid><mpaa>FSK 12</mpaa>'
          '<fileinfo><streamdetails><video><durationinseconds>8572</durationinseconds></video></streamdetails></fileinfo></movie>')


class ForeignNfo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data'; self.root.mkdir()
        self.share = Path(tmp.name) / 'Movie'; self.share.mkdir()
        patch = mock.patch.object(lokal, 'MIN_SIZE', 4); patch.start(); self.addCleanup(patch.stop)
        self.addCleanup(local_titles.invalidate)

    def film(self, name, nfo):
        path = self.share / name; path.write_bytes(b'video')
        if nfo:
            path.with_suffix('.nfo').write_text(nfo, encoding='utf-8')
        return path

    def rows(self):
        db = lokal._connect(str(self.root))
        try:
            return {Path(r['path']).name: dict(r) for r in db.execute("SELECT * FROM lokal_items WHERE kind='movie'")}
        finally:
            db.close()

    def test_describe_drops_foreign_nfo(self):
        info = lokal.describe(str(self.film("Marvel's The Avengers (2012).mp4", ULTRON)), False)
        self.assertEqual((info['title'], info['year'], info['imdb_id'], info['tmdb_id']), ("Marvel's The Avengers", 2012, '', ''))
        self.assertEqual((info['summary'], info['genres'], info['age'], info['nfo']), ('', [], None, False))
        self.assertEqual(info['duration'], 8572)                          # gemessene Dauer der Datei bleibt
        self.assertIn('Avengers: Age of Ultron (2015)', info['nfo_note'])

    def test_matching_nfo_unchanged(self):
        info = lokal.describe(str(self.film('Avengers  Age of Ultron - (2015) - 1080p - H264 E-AC-3.mp4', ULTRON)), False)
        self.assertEqual((info['title'], info['imdb_id'], info['nfo']), ('Avengers: Age of Ultron', 'tt2395427', True))
        self.assertNotIn('nfo_note', info)
        # ein Jahr Abstand ist Toleranz (Kinostart/Erstausstrahlung)
        near = lokal.describe(str(self.film('Ultron (2014).mp4', ULTRON)), False)
        self.assertEqual(near['imdb_id'], 'tt2395427')

    def test_mac_cases(self):
        ost = '<movie><title>Ostwind</title><year>2013</year><uniqueid type="imdb">tt2356464</uniqueid></movie>'
        pred = '<movie><title>Predator: Badlands</title><year>2025</year><uniqueid type="imdb">tt31227572</uniqueid></movie>'
        a = lokal.describe(str(self.film('Ostwind (2017).mp4', ost)), False)
        b = lokal.describe(str(self.film('Rico, Oskar und die Tieferschatten - (2014) - 1080p.mp4', pred)), False)
        self.assertEqual((a['title'], a['year'], a['imdb_id']), ('Ostwind', 2017, ''))
        self.assertEqual((b['title'], b['year'], b['imdb_id']), ('Rico, Oskar und die Tieferschatten', 2014, ''))

    def test_rescan_forgets_old_reference_and_tiles_split_by_name(self):
        wrong = self.film("Marvel's The Avengers (2012).mp4", ULTRON)
        self.film('Avengers  Age of Ultron - (2015) - 1080p - H264 E-AC-3.mp4', ULTRON)
        lokal.set_dirs(str(self.root), str(self.share))
        lokal.scan(str(self.root))
        wid = lokal._hash('f', str(wrong))
        db = lokal._connect(str(self.root))
        try:
            with db:
                db.execute("UPDATE lokal_items SET title='Avengers: Age of Ultron', year=2015, imdb_id='tt2395427', tmdb_id='99861', "
                           "nfo_note='', online_poster='https://image.tmdb.org/t/p/w500/ultron.jpg', online_checked=? WHERE id=?",
                           (time.time(), wid))
                db.execute('CREATE TABLE IF NOT EXISTS lokal_reference_checks(item_id TEXT PRIMARY KEY, checked REAL, identity TEXT, payload TEXT)')
                db.execute("INSERT OR REPLACE INTO lokal_reference_checks VALUES(?,?,?,?)", (wid, time.time(), '[]', json.dumps({'status': 'candidate'})))
                # Stand vor 0.6.212: NFO-Dateien mit altem Lesestand
                db.execute("UPDATE lokal_state SET value='6193' WHERE name LIKE 'describe_version%'")
        finally:
            db.close()
        lokal.scan(str(self.root))
        rows = self.rows()
        wrong_row = rows["Marvel's The Avengers (2012).mp4"]
        self.assertEqual((wrong_row['title'], wrong_row['year'], wrong_row['imdb_id']), ("Marvel's The Avengers", 2012, ''))
        self.assertEqual(wrong_row['online_poster'], '')
        self.assertIn('Age of Ultron', wrong_row['nfo_note'])
        db = lokal._connect(str(self.root))
        try:
            self.assertIsNone(db.execute('SELECT 1 FROM lokal_reference_checks WHERE item_id=?', (wid,)).fetchone())
        finally:
            db.close()
        titles = sorted(r['title'] for r in lokal.listing(str(self.root), 'movies', limit='all')['items'])
        self.assertEqual(titles, ['Avengers: Age of Ultron', "Marvel's The Avengers"])


if __name__ == '__main__':
    unittest.main()


import shutil  # noqa: E402
import subprocess  # noqa: E402
import lokal_details  # noqa: E402
import portal_title  # noqa: E402

CAST_NFO = ('<movie><title>Avengers: Age of Ultron</title><year>2015</year><uniqueid type="imdb">tt2395427</uniqueid>'
            '<director>Joss Whedon</director><credits>Joss Whedon</credits><credits>Stan Lee</credits>'
            '<actor><name>Robert Downey Jr.</name><role>Tony Stark / Iron Man</role><thumb>https://image.tmdb.org/t/p/a.jpg</thumb></actor>'
            '<actor><name>Chris Evans</name><role>Steve Rogers</role></actor><studio>Marvel Studios</studio>'
            '<set><name>Avengers Collection</name></set><tagline>A New Age Has Come.</tagline></movie>')


class FilmPage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data'; self.root.mkdir()
        self.share = Path(tmp.name) / 'Movie'; self.share.mkdir()
        patch = mock.patch.object(lokal, 'MIN_SIZE', 4); patch.start(); self.addCleanup(patch.stop)
        self.addCleanup(local_titles.invalidate)
        self.ultron = self.share / 'Avengers  Age of Ultron - (2015) - 1080p - H264 E-AC-3.mp4'
        self.ultron.write_bytes(b'video')
        self.ultron.with_suffix('.nfo').write_text(CAST_NFO, encoding='utf-8')
        self.wrong = self.share / "Marvel's The Avengers (2012).mp4"; self.wrong.write_bytes(b'video')
        self.wrong.with_suffix('.nfo').write_text(ULTRON, encoding='utf-8')
        lokal.set_dirs(str(self.root), str(self.share))
        lokal.scan(str(self.root))
        self.uid, self.wid = lokal._hash('f', str(self.ultron)), lokal._hash('f', str(self.wrong))

    def test_nfo_people_on_page(self):
        m = portal_title.model(str(self.root), 'lokal', self.uid)
        self.assertEqual(m['cast'][:2], ['Robert Downey Jr.', 'Chris Evans'])
        self.assertEqual(m['cast_roles']['Robert Downey Jr.'], 'Tony Stark / Iron Man')
        self.assertEqual(m['directors'], ['Joss Whedon'])
        self.assertEqual(m['writers'], ['Joss Whedon', 'Stan Lee'])
        self.assertIn(['Studio', 'Marvel Studios'], m['extra_facts'])
        self.assertEqual(m['collection']['name'], 'Avengers Collection')      # 0.6.250: eigener Abschnitt statt Zeile

    def test_file_facts_in_head_and_live_reachability(self):
        m = portal_title.model(str(self.root), 'lokal', self.uid)
        self.assertEqual(m['file']['name'], self.ultron.name)
        self.assertEqual(m['file']['folder'], str(self.share))
        self.assertTrue(m['file']['reachable']); self.assertTrue(m['playable'])
        self.assertIn('H.264', m['file']['label'])
        # Freigabe ausgehängt (Ordner leer/weg): Grund statt „Nur beim Anbieter“
        moved = self.share.with_name('weg'); self.share.rename(moved)
        try:
            m = portal_title.model(str(self.root), 'lokal', self.uid)
            self.assertFalse(m['playable'])
            self.assertEqual(m['file']['problem'], 'Freigabe nicht eingehängt: %s' % self.share)
        finally:
            moved.rename(self.share)
        # Stand „offline“ aus dem letzten Einlesen, Freigabe jetzt wieder da: abspielbar
        db = lokal._connect(str(self.root))
        with db:
            db.execute("UPDATE lokal_items SET state='offline'")
        db.close()
        self.assertTrue(portal_title.model(str(self.root), 'lokal', self.uid)['playable'])

    def test_nfo_note_and_collection(self):
        m = portal_title.model(str(self.root), 'lokal', self.wid)
        self.assertIn('Avengers: Age of Ultron (2015)', m['nfo_note'])
        rows = lokal.listing(str(self.root), 'movies', limit='all', collection=lokal.NFO_COLLECTION)['items']
        self.assertEqual([r['title'] for r in rows], ["Marvel's The Avengers"])
        self.assertEqual(rows[0]['file_name'], self.wrong.name)

    def test_summarize_tracks(self):
        doc = {'format': {'format_long_name': 'Matroska / WebM', 'duration': '8475.2', 'bit_rate': '6000000'},
               'streams': [{'codec_type': 'video', 'codec_name': 'h264', 'width': 1920, 'height': 1080, 'avg_frame_rate': '24000/1001'},
                           {'codec_type': 'audio', 'codec_name': 'eac3', 'channels': 6, 'tags': {'language': 'ger'}, 'disposition': {'default': 1}},
                           {'codec_type': 'audio', 'codec_name': 'ac3', 'channels': 2, 'tags': {'language': 'eng', 'title': 'Kommentar Regie'},
                            'disposition': {'comment': 1}},
                           {'codec_type': 'subtitle', 'codec_name': 'subrip', 'tags': {'language': 'ger'}, 'disposition': {'forced': 1}},
                           {'codec_type': 'subtitle', 'codec_name': 'hdmv_pgs_subtitle', 'tags': {'language': 'eng'}, 'disposition': {'hearing_impaired': 1}},
                           {'codec_type': 'video', 'codec_name': 'mjpeg', 'disposition': {'attached_pic': 1}}]}
        rows = dict(lokal_details.rows(lokal_details.summarize(doc)))
        self.assertEqual(rows['Bild'], '1920×1080 · H.264 · 23,976 fps')
        self.assertEqual(rows['Tonspuren'], 'Deutsch · E-AC-3 5.1 · Standard; Englisch · AC-3 Stereo · Kommentar Regie · Kommentar')
        self.assertEqual(rows['Untertitel'], 'Deutsch · SRT · erzwungen; Englisch · PGS (Bild) · für Hörgeschädigte')

    def test_media_is_cached_per_file(self):
        calls = []

        def runner(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, json.dumps({'streams': [{'codec_type': 'audio', 'codec_name': 'aac', 'channels': 2,
                                                                               'tags': {'language': 'deu'}}], 'format': {}}).encode(), b'')
        first = lokal_details.media(str(self.root), self.uid, ffprobe='ffprobe', runner=runner)
        second = lokal_details.media(str(self.root), self.uid, ffprobe='ffprobe', runner=runner)
        self.assertEqual((first['cached'], second['cached'], len(calls)), (False, True, 1))
        self.assertEqual(first['audio'][0]['label'], 'Deutsch')
        self.assertEqual(portal_title.model(str(self.root), 'lokal', self.uid)['media']['audio'][0]['codec'], 'AAC')
        # Datei geändert → neu lesen
        self.ultron.write_bytes(b'video-neu')
        lokal.scan(str(self.root))
        lokal_details.media(str(self.root), self.uid, ffprobe='ffprobe', runner=runner)
        self.assertEqual(len(calls), 2)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'ffmpeg fehlt')
    def test_real_ffprobe(self):
        out = self.share / 'Spuren (2001).mkv'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=320x240:rate=25:duration=1', '-f', 'lavfi', '-i',
                        'sine=duration=1', '-f', 'lavfi', '-i', 'sine=duration=1:frequency=600', '-map', '0', '-map', '1', '-map', '2',
                        '-c:v', 'mpeg4', '-c:a', 'aac', '-ac:a:1', '6', '-metadata:s:a:0', 'language=ger', '-metadata:s:a:1', 'language=eng',
                        '-disposition:a:0', 'default', str(out)], check=True, timeout=60)
        lokal.scan(str(self.root))
        result = lokal_details.media(str(self.root), lokal._hash('f', str(out)))
        rows = dict(lokal_details.rows(result))
        self.assertEqual(rows['Tonspuren'], 'Deutsch · AAC Mono · Standard; Englisch · AAC 5.1')
        self.assertTrue(rows['Bild'].startswith('320×240'))

    def test_write_nfo_needs_reference_and_keeps_backup(self):
        with self.assertRaisesRegex(ValueError, 'eindeutige Zuordnung'):
            lokal_details.write_nfo(str(self.root), self.wid)
        report = {'status': 'candidate', 'from_reference': True,
                  'references': [{'provider': 'IMDb Offline', 'reference_id': 'tt0848228', 'title': 'The Avengers', 'year': 2012, 'eligible': True},
                                 {'provider': 'TMDB', 'reference_id': '24428', 'title': 'The Avengers', 'year': 2012, 'eligible': True}],
                  'metadata': {'title': 'The Avengers', 'year': 2012, 'description': 'Loki', 'genres': ['Action'], 'rating': 8.0,
                               'directors': ['Joss Whedon'], 'cast': [{'name': 'Robert Downey Jr.', 'role': 'Tony Stark'}]}}
        import lokal_enrichment
        with mock.patch.object(lokal_enrichment, 'cached', lambda root, item: report):
            result = lokal_details.write_nfo(str(self.root), self.wid, now=time.mktime((2026, 12, 1, 8, 0, 0, 0, 0, -1)))
        self.assertEqual(result['backup'], self.wrong.with_suffix('.nfo').name + '.bak-20261201-080000')
        self.assertIn('tt2395427', (self.share / result['backup']).read_text(encoding='utf-8'))   # alte NFO unverändert gesichert
        new = lokal.read_nfo(str(self.wrong.with_suffix('.nfo')))
        self.assertEqual((new['title'], new['year'], new['imdb_id'], new['tmdb_id']), ('The Avengers', 2012, 'tt0848228', '24428'))
        self.assertEqual(new['cast'][0]['role'], 'Tony Stark')
        row = self.rows_by_id()[self.wid]
        self.assertEqual((row['title'], row['year'], row['imdb_id'], row['nfo_note']), ('The Avengers', 2012, 'tt0848228', ''))
        # danach zwei richtige Kacheln, keine im „NFO prüfen“
        self.assertEqual(lokal.listing(str(self.root), 'movies', limit='all', collection=lokal.NFO_COLLECTION)['total'], 0)

    def test_write_nfo_only_inside_archive(self):
        with mock.patch.object(lokal, 'dirs', lambda root: [str(self.root)]), \
                self.assertRaisesRegex(ValueError, 'eingetragenen Archivordner'):
            lokal_details.write_nfo(str(self.root), self.wid)
        self.assertEqual(list(self.share.glob('*.bak-*')), [])

    def rows_by_id(self):
        db = lokal._connect(str(self.root))
        try:
            return {r['id']: dict(r) for r in db.execute('SELECT * FROM lokal_items')}
        finally:
            db.close()


class ZeroRating(unittest.TestCase):
    """Björn 1.12.: „★ 0,0 TMDB“ auf vielen Mediathek-Filmen (Probe M4: 963) – 0 heißt bei TMDB „ohne Stimmen“."""
    def test_zero_is_no_rating(self):
        import portal_reference
        self.assertIsNone(portal_reference.rating({'metadata': {'rating': 0.0}, 'field_sources': {'rating': 'TMDB'}}))
        self.assertEqual(portal_reference.rating({'metadata': {'rating': 6.5}, 'field_sources': {'rating': 'TMDB'}})['value'], 6.5)
        js = (ROOT / 'web' / 'unified_catalog.js').read_text(encoding='utf-8')
        self.assertIn('value<=0 || value>10) return null;', js)
        self.assertIn('||r<=0)return null;', (ROOT / 'web' / 'titleview.js').read_text(encoding='utf-8'))
