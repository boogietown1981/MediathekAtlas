"""0.6.246 – probe_06245_erkennung: DW-Beiträge „Deutschland“ (7–17 min) standen als IMDb tt4445154 „Deutschland 83“ (Folgen
42 min), weil das Archiv „Deutschland“ als Kurznamen führt. Ein Sendername, der nur der Anfang des IMDb-Titels ist, gilt nur bei
passender Laufzeit; vorhandene Fehlzuordnungen werden einmal neu erkannt."""
import json
import sqlite3
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import imdb_archive  # noqa: E402
import matching  # noqa: E402
import test_v0675 as base  # noqa: E402

STAMP = 1782086400
D83 = {'primaryTitle': 'Deutschland 83', 'originalTitle': 'Deutschland 83', 'runtimeMinutes': 42}


class Rule(unittest.TestCase):
    def test_short_name_needs_fitting_runtime(self):
        f = imdb_archive.short_name_contradiction
        self.assertTrue(f('Deutschland', D83, 994))                 # DW-Beitrag 16 min
        self.assertTrue(f('Deutschland', D83, 7164))                # SRF-Reise 2 h
        self.assertFalse(f('Deutschland', D83, 2600))               # Laufzeit passt – bleibt
        self.assertFalse(f('Deutschland 83', D83, 994))             # voller Titel – andere Regeln
        self.assertFalse(f('Deutsch', D83, 994))                    # kein Wortanfang
        self.assertFalse(f('Deutschland', dict(D83, runtimeMinutes=None), 994))   # ohne Laufzeit nichts
        self.assertFalse(f('Deutschland', D83, 0))
        self.assertFalse(f('Die Dasslers', {'primaryTitle': 'Rivals Forever - The Sneaker Battle', 'originalTitle': 'Die Dasslers',
                                            'runtimeMinutes': 174}, 5326))          # Originaltitel gleich


class Archive(base.Base):
    def setUp(self):
        extra = ['tt4445154\ttvMiniSeries\tDeutschland 83\tDeutschland 83\t0\t2015\t2015\t42\tDrama',
                 'tt4445155\ttvEpisode\tQuantum Jump\tQuantum Jump\t0\t2015\t\\N\t42\tDrama']
        original = base.rows

        def rows():
            data = original()
            data['basics'] = data['basics'] + extra
            data['episode'] = data['episode'] + ['tt4445155\ttt4445154\t1\t1']
            data['akas'] = data['akas'] + ['tt4445154\t2\tDeutschland\tXWW\ten\t\\N\t\\N\t0']
            return data
        with mock.patch.object(base, 'rows', rows):
            super().setUp()

    def cands(self, duration):
        src = {'title': 'Nazi-Kartei mit dunklen Familiengeheimnissen', 'topic': 'Deutschland', 'duration': duration,
               'timestamp': STAMP, 'channel': 'DW'}
        meta = {**catalog.seed(src), 'kind': 'series', 'title': 'Deutschland'}
        return meta, [x for x in self.archive.candidates(src, meta) if x['reference_id'] == 'tt4445154']

    def test_dw_clip_not_deutschland_83(self):
        meta, cands = self.cands(1023)
        self.assertEqual(len(cands), 1)                               # Kurzname gefunden …
        self.assertTrue(cands[0]['identity_contradicted'])            # … aber nicht genommen
        self.assertIsNone(matching.choose(meta, cands, work_only=True))

    def test_fitting_runtime_unchanged(self):
        meta, cands = self.cands(2540)
        self.assertFalse(cands[0].get('identity_contradicted'))

    def test_existing_reseeded_once(self):
        c = sqlite3.connect(':memory:', check_same_thread=False);c.row_factory = sqlite3.Row;catalog.initialize(c)
        catalog.ingest(c, [{'title': 'Beitrag %d' % i, 'topic': 'Deutschland', 'duration': d, 'channel': 'DW',
                            'description': 'x' * 60 + str(i), 'url_video': 'https://example.org/dw%d.mp4' % i, 'timestamp': STAMP}
                           for i, d in enumerate((994, 843, 2600))])
        ids = [r[0] for r in c.execute('SELECT id FROM works ORDER BY id')]
        for wid in ids:
            m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
            m.update(kind='series', title='Deutschland', provider='IMDb Offline', reference_id='tt4445154', year=2015, episode_verified=False)
            c.execute("UPDATE works SET kind='series',state='identified',meta=? WHERE id=?", (json.dumps(m), wid))
        # eine bestätigte Folge bleibt immer
        m['episode_verified'] = True
        c.execute("UPDATE works SET meta=? WHERE id=?", (json.dumps(m), ids[0]))

        class Ctx:
            def __enter__(self_):return c
            def __exit__(self_, *a):c.commit()
        svc = catalog_service.Service(lambda: Ctx(), lambda: {}, threading.Event(), None)
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            self.assertEqual(svc.reseed_short_name_series(), 1)
            self.assertIsNone(svc.reseed_short_name_series())            # nur einmal
        rows = {r['id']: r for r in c.execute("SELECT id,state,json_extract(meta,'$.reference_id') ref,json_extract(meta,'$.reason') why FROM works")}
        by_dur = {json.loads(c.execute('SELECT payload FROM offers WHERE work_id=?', (w,)).fetchone()[0])['duration']: rows[w] for w in ids}
        self.assertEqual(by_dur[994]['state'], 'identified')                # bestätigt
        self.assertEqual((by_dur[843]['state'], by_dur[843]['ref']), ('pending', None))
        self.assertIn('Kurzname', by_dur[843]['why'])
        self.assertEqual(by_dur[2600]['state'], 'identified')               # Laufzeit passt
        self.assertTrue(catalog.get_state(c, 'short_name_v06246', False))
        c.close()

    def test_without_archive_nothing(self):
        c = sqlite3.connect(':memory:');catalog.initialize(c)
        with mock.patch.object(imdb_archive, 'ACTIVE', None):
            self.assertEqual(catalog.reseed_short_name_series(c), (0, [], None))
        c.close()


if __name__ == '__main__':
    unittest.main()
