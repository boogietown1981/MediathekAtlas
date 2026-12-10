"""0.6.369 (PROBE-06369-OFFENE-GRUENDE Gruppe 4, Roh-Zeilen des Mac in tests/data/reihe_gruppe4_v06369.jsonl): strenger
Reihen-Beleg auch für Serienwerke (Angebotstitel), jede Schlussklammer, dreiteilige Titel. Gegenproben: die falsch passenden
Folgetitel aus Gruppe 5/6 bleiben offen. Dazu BEFUND-06368 H2: „Wölfe“ (KiKA) über TMDB 521163 gesperrt."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import test_v06340  # noqa: E402

CASES = [json.loads(line) for line in (Path(__file__).resolve().parent / 'data' / 'reihe_gruppe4_v06369.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
# bewusst weiter offen: Laufzeit weicht ab (Schulfassung 15 statt 44 min, 43 statt 52 min, 45 statt 89 min) oder die
# IMDb-Folge hat keine Staffel-/Folgennummer (kein Beleg)
STILL_OPEN = ('Oben ohne', 'Berlin Live', 'Städte am Meer', 'Hannes und der Bürgermeister', 'Welt der Gewürze', 'Jardins d')


def null(v):
    return '\\N' if v in (None, '') else str(v)


def rows():
    basics, akas, eps = {}, [], {}
    for d in CASES:
        r, f = d['reihe'], d['folge']
        basics[r['tconst']] = '\t'.join([r['tconst'], r['titleType'], r['primaryTitle'], r['originalTitle'] or r['primaryTitle'], '0', null(r['startYear']), '\\N', null(r['runtimeMinutes']), 'Documentary'])
        for i, a in enumerate(r.get('akas') or []):
            akas.append('\t'.join([r['tconst'], str(i + 1), a['title'], null(a['region']), '\\N', '\\N', '\\N', '0']))
        basics[f['tconst']] = '\t'.join([f['tconst'], 'tvEpisode', f['primaryTitle'], f['originalTitle'] or f['primaryTitle'], '0', null(f['startYear']), '\\N', null(f['runtimeMinutes']), 'Documentary'])
        eps[f['tconst']] = '\t'.join([f['tconst'], r['tconst'], null(f['seasonNumber']), null(f['episodeNumber'])])
        for g in d.get('gleichnamige_reihen') or []:
            if g.get('tconst') and g['tconst'] not in basics:
                name = g.get('primaryTitle') or r['primaryTitle']
                basics[g['tconst']] = '\t'.join([g['tconst'], g.get('titleType') or 'tvSeries', name, g.get('originalTitle') or name, '0', null(g.get('startYear')), '\\N', '\\N', 'Documentary'])
    basics['tt9999990'] = 'tt9999990\tmovie\tEin Film\tEin Film\t0\t2001\t\\N\t90\tDrama'
    return {'basics': list(basics.values()), 'ratings': [next(iter(basics)) + '\t6.0\t10'], 'episode': list(eps.values()), 'akas': akas,
            'crew': ['tt9999990\tnm1\t\\N'], 'principals': [next(iter(eps)) + '\t1\tnm1\tactor\t\\N\t["X"]'],
            'people': ['nm1\tErika Mustermann\t\\N\t\\N\tdirector\ttt9999990']}


class Gruppe4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        with mock.patch.object(test_v06340, 'ROWS', rows()):
            cls.archive = test_v06340.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        opened = getattr(cls.archive._reader_local, 'opened', None)
        if opened:opened[1].close()
        cls.tmp.cleanup()

    def hit(self, d):
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            got = catalog.reihe_episode(dict(d['meta'], kind=d['kind']), d['angebot'], strict=d['kind'] != 'movie')
        return got if got and got[1].get('episode_verified') else None

    def test_proven_episodes_are_found_and_traps_stay_open(self):
        found = 0
        for d in CASES:
            got = self.hit(d);title = d['angebot']['title']
            if d['erwartet'] == 'offen':
                self.assertIsNone(got, title)                      # Sagrada Familia, Hysteria, Talkabout …
            elif any(d['reihe']['primaryTitle'].startswith(s) for s in STILL_OPEN):
                self.assertIsNone(got, title)
            else:
                self.assertIsNotNone(got, title)
                self.assertEqual((got[1]['reference_id'], got[1]['season'], got[1]['episode']),
                                 (d['reihe']['tconst'], d['folge']['seasonNumber'], d['folge']['episodeNumber']), title)
                self.assertEqual(got[0]['kind'], 'series')
                self.assertNotIn('series_film', got[1])
                found += 1
        self.assertEqual(found, 24)

    def test_series_work_reads_the_offer_title_and_ignores_the_sender_numbering(self):
        d = next(x for x in CASES if x['angebot']['title'].startswith('Europas starke Frauen: Wegbereiterinnen'))
        got = self.hit(d)
        self.assertEqual(d['meta']['title'], 'SRF school')
        self.assertEqual((got[0]['title'], got[1]['season'], got[1]['episode']), ('Europas starke Frauen', 1, 3))   # Sender: „Folge 1“

    def test_series_kind_only_with_strict(self):
        d = next(x for x in CASES if x['angebot']['title'].startswith('Geheimnisse des BND'))
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            self.assertIsNone(catalog.reihe_episode(dict(d['meta'], kind='series'), d['angebot']))


class Wiring(unittest.TestCase):
    def test_woelfe_tmdb_is_locked_for_kika(self):
        self.assertEqual(catalog.foreign_identity({'kind': 'series', 'provider': 'TMDB', 'reference_id': '521163'}, 'kika')['name'], 'Wölfe')
        self.assertIsNone(catalog.foreign_identity({'kind': 'series', 'provider': 'TMDB', 'reference_id': '521163'}, 'zdf'))

    def test_service_and_requeue(self):
        root = Path(__file__).resolve().parents[1]
        text = (root / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("if (not chosen and m.get('kind')=='unknown') or (not recognized and m.get('kind')=='series'):", text)
        self.assertIn('reihe_title_v06370', text)
        self.assertIn("kind IN ('movie','unknown','series') AND state IN ('review','retry')", (root / 'catalog.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
