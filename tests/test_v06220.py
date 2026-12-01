"""0.6.220 – Nachbesserung BEFUND-06219 (Mac-Prüfung 1.12.2026): NFO-Lauf schreibt nur im Download-Ordner (D1), Vorschau
wird nicht protokolliert (D2), Konflikt nicht täglich neu (D3), Kennung aus dem Auftrag (D4), Werk über downloaded_items;
Personenseite: Serien-Regie „(einzelne Folgen)“ (P1), unbekannte Kennung mit Hinweis (P2)."""
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import download_nfo  # noqa: E402
import imdb_archive  # noqa: E402
import people  # noqa: E402
import test_v06219 as base  # noqa: E402

PLAIN = b'<?xml version="1.0"?><movie><title>alt</title></movie>'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.dir = Path(self.tmp.name)
        self.dl = self.dir / 'Downloads';self.archive = self.dir / 'Archiv';self.old = self.dir / 'AlterOrdner'
        for d in (self.dl, self.archive, self.old, self.dl / 'Archiv-im-Download'):
            d.mkdir(parents=True)
        self.c = sqlite3.connect(':memory:');self.c.row_factory = sqlite3.Row;catalog.initialize(self.c)
        self.c.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,payload TEXT,state TEXT)')

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def add(self, folder, name, *, nfo=PLAIN, meta=None, source=None, work=None, link='offer', job_extra=None):
        video = folder / (name + '.mkv');video.write_bytes(b'x')
        if nfo is not None:
            video.with_suffix('.nfo').write_bytes(nfo)
        m = {'kind': 'movie', 'title': name, 'year': 2001, 'provider': 'Pluto TV', 'reference_id': None, 'genres': []}
        m.update(meta or {})
        job = {'id': name, 'source': {'_id': 'o-' + name, **(source or {})}, 'metadata': m, 'path': str(video), 'state': 'done', **(job_extra or {})}
        self.c.execute("INSERT INTO jobs VALUES(?,?,'done')", (name, json.dumps(job)))
        if work:
            wm = {'title': name, 'year': 2001, 'provider': 'IMDb Offline', 'reference_id': 'tt0000010'}
            self.c.execute("INSERT INTO works(id,title,kind,meta,state,updated) VALUES(?,?,'movie',?,'matched',0)", (work, name, json.dumps(wm)))
            if link == 'offer':
                self.c.execute("INSERT INTO offers(id,work_id,payload,rank,seen) VALUES(?,?,'{}',0,0)", ('o-' + name, work))
            elif link == 'downloaded':
                self.c.execute('INSERT INTO downloaded_items VALUES(?,?,0)', (work, str(video)))
        return video

    @staticmethod
    def ids(video):
        return {u.get('type'): u.text for u in ET.parse(video.with_suffix('.nfo')).getroot().iter('uniqueid')}


class OnlyInDownloadFolder(Base):
    def test_outside_never_written(self):
        inside = self.add(self.dl, 'Drinnen', work='w1')
        linked = self.add(self.archive, 'Verknuepft', work='w2')                    # per „Download wiederfinden“
        old = self.add(self.old, 'Alt', work='w3', nfo=None)                          # alter Download-Ordner
        lib = self.add(self.dl / 'Archiv-im-Download', 'Archivfilm', work='w4')       # Archivordner im Download-Ordner
        r = download_nfo.check(self.c, [str(self.dl)], exclude=[str(self.dl / 'Archiv-im-Download')])
        self.assertEqual((r['updated'], r['created'], r['outside'], r['checked']), (1, 0, 3, 1))
        self.assertEqual(self.ids(inside), {'imdb': 'tt0000010'})
        self.assertEqual(linked.with_suffix('.nfo').read_bytes(), PLAIN)
        self.assertFalse(old.with_suffix('.nfo').exists())
        self.assertEqual(lib.with_suffix('.nfo').read_bytes(), PLAIN)
        self.assertFalse(list(self.archive.iterdir())[0].name.endswith('.bak'))
        self.assertEqual(sorted(p.name for p in self.archive.iterdir()), ['Verknuepft.mkv', 'Verknuepft.nfo'])

    def test_symlink_out_is_outside(self):
        target = self.add(self.archive, 'Ziel', work='w1')
        link = self.dl / 'Link';link.symlink_to(self.archive, target_is_directory=True)
        self.c.execute('UPDATE jobs SET payload=json_set(payload,"$.path",?)', (str(link / 'Ziel.mkv'),))
        r = download_nfo.check(self.c, [str(self.dl)])
        self.assertEqual(r['outside'], 1)
        self.assertEqual(target.with_suffix('.nfo').read_bytes(), PLAIN)

    def test_no_roots_no_write(self):
        v = self.add(self.dl, 'X', work='w1')
        self.assertEqual(download_nfo.check(self.c, [])['outside'], 1)
        self.assertEqual(v.with_suffix('.nfo').read_bytes(), PLAIN)


class IdentitySources(Base):
    def test_job_identity(self):
        tmdb = self.add(self.dl, 'Otaku no Video', meta={'provider': 'Plex'}, source={'tmdb_id': '35253'})
        tt = self.add(self.dl, 'MitTT', meta={'provider': 'Plex', 'imdb_id': 'tt0000012'})
        guid = self.add(self.dl, 'MitGuid', meta={'provider': 'Plex'}, source={'guids': ['imdb://x', 'tmdb://777']})
        r = download_nfo.check(self.c, [str(self.dl)])
        self.assertEqual(r['updated'], 3)
        self.assertEqual(self.ids(tmdb), {'tmdb': '35253'})
        self.assertEqual(self.ids(tt), {'imdb': 'tt0000012'})
        self.assertEqual(self.ids(guid), {'tmdb': '777'})

    def test_work_without_offer(self):
        via_items = self.add(self.dl, 'OhneAngebot', work='w1', link='downloaded')
        via_job = self.add(self.dl, 'MitWerk', work='w2', link='none', job_extra={'work_id': 'w2'})
        r = download_nfo.check(self.c, [str(self.dl)])
        self.assertEqual(r['updated'], 2)
        self.assertEqual(self.ids(via_items), {'imdb': 'tt0000010'})
        self.assertEqual(self.ids(via_job), {'imdb': 'tt0000010'})


class Logging(Base):
    def test_loop_logs_conflict_once(self):
        self.add(self.dl, 'Konflikt', work='w1', nfo=b'<movie><uniqueid type="imdb">tt0000099</uniqueid></movie>')
        events, stop = [], threading.Event()

        class Stop:
            n = 0

            def wait(self, s):
                Stop.n += 1
                return Stop.n > 3                # erster Wartepunkt + zwei Läufe

            def is_set(self):
                return Stop.n > 3

        db = self.c

        class Ctx:
            def __enter__(self):
                return db

            def __exit__(self, *a):
                return False
        download_nfo.loop(lambda: Ctx(), Stop(), lambda: ([str(self.dl)], []), lambda name, **f: events.append(f), first_wait=0)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['conflicts'], 1)
        del stop

    def test_preview_not_logged(self):
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("if result['applied'] and (result['created'] or result['updated'])", src)
        self.assertIn("if o:j['work_id']=o[0]", src)
        r = download_nfo.check(self.c, [str(self.dl)], apply=False)
        self.assertFalse(r['applied'])


class PersonFixes(base.PersonPage):
    def test_series_crew_marked(self):
        a = sqlite3.connect(self.root / 'imdb' / 'imdb_archive.db')
        a.execute("INSERT INTO title_principals VALUES('tt0000011',5,'nm0000002','director',NULL,NULL)");a.commit();a.close()
        people.build_index(self.root, self.db, pause=0)
        d = people.person(self.root, self.db, 'nm0000002')
        show = [t for t in d['titles'] if t['source'] == 'show'][0]
        self.assertEqual(show['roles'], ['Regie (einzelne Folgen)'])
        film = [t for t in d['titles'] if t['source'] == 'work'][0]
        self.assertIn('Regie', film['roles'])
        actress = people.person(self.root, self.db, 'nm0000001')
        self.assertIn('Rolle: Kommissarin Lenz', [t for t in actress['titles'] if t['source'] == 'show'][0]['roles'])

    def test_unknown_id_note(self):
        d = people.person(self.root, self.db, 'nm9999999', 'Unbekannt')
        self.assertIn('keine Angaben', d['note'])
        self.assertNotIn('note', people.person(self.root, self.db, 'nm0000001'))


if __name__ == '__main__':
    unittest.main()
