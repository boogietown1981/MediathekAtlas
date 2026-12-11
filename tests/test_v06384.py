"""0.6.384 (BEFUND-06383 H1, H2, H4). H1: der gleichnamige Dokumentarfilm tt40931792 ist für „Ça reste entre nous“ bei ARTE
ebenso fremd – Sperre und Nachtrag zur Runde 4 (Rücknahme gemeinsam über part='round4'). H2: ein zurückgenommenes Werk, das
die Neu-Suche in ein anderes überführt hat, kommt mit der Rücknahme wieder. H4: ein Beitrag der Art „other“ bleibt nach der
Rücknahme nicht dauerhaft „wartend“."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402
from test_v06383 import fill, offer, dump, CASES  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        with self.db() as c:
            catalog.initialize(c)
            self.ids = fill(c)


class Nachtrag(Base):
    def test_lock_and_round(self):
        doc = {'kind': 'movie', 'provider': 'IMDb Offline', 'reference_id': 'tt40931792'}
        self.assertTrue(catalog.foreign_identity(doc, 'ARTE.FR'));self.assertIsNone(catalog.foreign_identity(doc, 'ZDF'))
        with self.db() as c:
            _, wid = offer(c, 'doc', 'Ça reste entre nous', 'ARTE.FR', 40, minutes=89)
            _, zdf = offer(c, 'doczdf', 'Ça reste entre nous', 'ZDF', 41, minutes=89)
            for w in (wid, zdf):
                c.execute("UPDATE works SET kind='movie',meta=?,state='matched',attempts=2,next_try=9e9 WHERE id=?",
                          (json.dumps(dict(doc, title='Ça reste entre nous', imdb_id='tt40931792', genres=[])), w))
            before = dump(c)
            self.assertEqual(catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4), 6)
            self.assertEqual(catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4B), 1)
            self.assertEqual(catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4B), 0)
            self.assertEqual(c.execute('SELECT state FROM works WHERE id=?', (wid,)).fetchone()[0], 'pending')
            self.assertEqual(c.execute('SELECT state FROM works WHERE id=?', (zdf,)).fetchone()[0], 'matched')
            catalog.set_state(c, 'foreign_identities_v06338', {'retracted': 0})
            o = catalog.foreign_identities_overview(c)['round4']
            self.assertEqual((o['retracted'], o['restorable']), (7, 7))
            self.assertIn('Ça reste entre nous (2026)', o['by_name'])
            # eine Schaltfläche, beide Läufe
            self.assertEqual(catalog.undo_foreign_identities(c, part='round4'), 7)
            after = dump(c)
            for t in ('offers', 'work_genres', 'work_aliases'):self.assertEqual(after[t], before[t], t)
            self.assertEqual([r[:9] for r in after['works']], [r[:9] for r in before['works']])

    def test_wired(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog.py').read_text(encoding='utf-8')
        self.assertIn('bool(merge_film_pairs(c,event)) | bool(retract_foreign_round(c,event,round=FOREIGN_ROUND4B)) | bool(heal_stranded_clips(c)):', src)


class Ueberfuehrt(Base):
    """H2: die Neu-Suche hat das zurückgenommene Werk in ein anderes überführt."""
    def moved(self, c, name, existing):
        wid = self.ids[name]
        if existing:_, target = offer(c, 'ziel', 'Rivière rouge', 'ARTE.FR', 50, minutes=95)
        else:
            target = 'f' * 40
            c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,state,updated,attempts,next_try,topic) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (target, 'Rivière rouge', 'movie', 2023, '', '{}', 'matched', 1, 1, 9e9, ''))
        c.execute('UPDATE offers SET work_id=? WHERE work_id=?', (target, wid))
        for t in ('work_genres', 'film_hints'):c.execute('DELETE FROM ' + t + ' WHERE work_id=?', (wid,))
        c.execute('DELETE FROM works WHERE id=?', (wid,));c.execute('INSERT OR REPLACE INTO work_aliases VALUES(?,?)', (wid, target))
        return wid, target

    def test_into_existing_work(self):
        with self.db() as c:
            before = dump(c)
            catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4)
            wid, target = self.moved(c, 'river', True)
            self.assertEqual(catalog.undo_foreign_identities(c, part='round4'), 6)
            row = c.execute('SELECT kind,state,meta FROM works WHERE id=?', (wid,)).fetchone()
            self.assertEqual((row[0], row[1], json.loads(row[2])['reference_id']), ('movie', 'matched', 'tt1498568'))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM offers WHERE work_id=?', (wid,)).fetchone()[0], 1)
            # das Zielwerk bestand schon mit eigenem Angebot: es bleibt, nur das überführte Angebot geht zurück
            self.assertEqual(c.execute('SELECT COUNT(*) FROM offers WHERE work_id=?', (target,)).fetchone()[0], 1)
            self.assertIsNone(c.execute('SELECT 1 FROM work_aliases WHERE old_id=?', (wid,)).fetchone())
            after = dump(c)
            self.assertEqual([r for r in after['work_genres'] if r[0] != target], before['work_genres'])
            self.assertEqual(sorted(r[0] for r in after['works'] if r[0] != target), sorted(r[0] for r in before['works']))

    def test_into_new_work(self):
        with self.db() as c:
            before = dump(c)
            catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4)
            wid, target = self.moved(c, 'river', False)
            self.assertEqual(catalog.undo_foreign_identities(c, part='round4'), 6)
            self.assertIsNone(c.execute('SELECT 1 FROM works WHERE id=?', (target,)).fetchone())   # geleert: entfällt
            after = dump(c)
            for t in ('offers', 'work_genres', 'work_aliases'):self.assertEqual(after[t], before[t], t)
            self.assertEqual(sorted(r[:7] for r in after['works']), sorted(r[:7] for r in before['works']))

    def test_incoming_alias_returns(self):
        """0.6.386 (BEFUND-06384 K1): ein Verweis einer früheren Werk-Kennung auf das Werk zeigt nach der Rücknahme wieder dorthin."""
        with self.db() as c:
            c.execute('INSERT OR REPLACE INTO work_aliases VALUES(?,?)', ('a' * 40, self.ids['river']))
            before = dump(c)
            catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4)
            wid, target = self.moved(c, 'river', True)
            c.execute('UPDATE work_aliases SET new_id=? WHERE old_id=?', (target, 'a' * 40))   # wie save_metadata beim Zusammenlegen
            catalog.undo_foreign_identities(c, part='round4')
            self.assertEqual(dump(c)['work_aliases'], before['work_aliases'])

    def test_manual_target_keeps_offer(self):
        with self.db() as c:
            catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4)
            wid, target = self.moved(c, 'river', True)
            c.execute("UPDATE works SET state='manual' WHERE id=?", (target,))
            self.assertEqual(catalog.undo_foreign_identities(c, part='round4'), 5)
            self.assertIsNone(c.execute('SELECT 1 FROM works WHERE id=?', (wid,)).fetchone())
            self.assertEqual(c.execute('SELECT COUNT(*) FROM offers WHERE work_id=?', (target,)).fetchone()[0], 2)

    def test_old_entry_without_offers_is_left(self):
        """Ein Eintrag aus 0.6.383 kennt seine Angebote nicht – dort bleibt es beim überführten Stand."""
        with self.db() as c:
            catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4)
            wid, target = self.moved(c, 'river', True)
            b = json.loads(c.execute('SELECT before FROM identity_retractions WHERE work_id=?', (wid,)).fetchone()[0]);b.pop('offers')
            c.execute('UPDATE identity_retractions SET before=? WHERE work_id=?', (json.dumps(b), wid))
            self.assertEqual(catalog.undo_foreign_identities(c, part='round4'), 5)
            self.assertIsNone(c.execute('SELECT 1 FROM works WHERE id=?', (wid,)).fetchone())


class Nachgetragen(Ueberfuehrt):
    """0.6.387 (BEFUND-06386 H1): Einträge aus einem 0.6.383-Lauf bekommen Angebote und Verweise nachgetragen."""
    def test_completed_then_moved_work_returns(self):
        with self.db() as c:
            before = dump(c)
            catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4)
            for wid, raw in c.execute('SELECT work_id,before FROM identity_retractions').fetchall():   # Stand wie 0.6.383
                b = json.loads(raw)
                for k in ('offers', 'aliases_in', 'topic', 'updated'):b.pop(k, None)
                c.execute('UPDATE identity_retractions SET before=? WHERE work_id=?', (json.dumps(b), wid))
            state = dump(c)
            self.assertEqual(catalog.complete_round_before(c), 6)
            self.assertEqual(dump(c), state)                      # am Bestand ändert sich nichts
            self.assertEqual(catalog.complete_round_before(c), 0)   # einmal
            self.moved(c, 'river', False)
            self.assertEqual(catalog.undo_foreign_identities(c, part='round4'), 6)
            after = dump(c)
            for t in ('offers', 'work_genres', 'work_aliases'):self.assertEqual(after[t], before[t], t)

    def test_already_moved_work_is_left(self):
        with self.db() as c:
            catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4)
            wid, target = self.moved(c, 'river', True)
            b = json.loads(c.execute('SELECT before FROM identity_retractions WHERE work_id=?', (wid,)).fetchone()[0]);b.pop('offers')
            c.execute('UPDATE identity_retractions SET before=? WHERE work_id=?', (json.dumps(b), wid))
            self.assertEqual(catalog.complete_round_before(c), 0)
            self.assertNotIn('offers', json.loads(c.execute('SELECT before FROM identity_retractions WHERE work_id=?', (wid,)).fetchone()[0]))

    def test_wired_before_chain(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog.py').read_text(encoding='utf-8')
        self.assertIn('complete_round_before(c)   # 0.6.387', src)


class Kurzbeitrag(Base):
    """H4."""
    def test_other_goes_to_format_pass(self):
        with self.db() as c:
            _, wid = offer(c, 'kurz', 'Kurzschluss - Das Magazin', 'ARTE.DE', 60, minutes=50)
            c.execute("UPDATE works SET kind='series',meta=?,state='identified' WHERE id=?",
                      (json.dumps({'title': 'Kino+', 'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt14622282', 'genres': []}), wid))
            c.execute('DELETE FROM format_dirty')
            catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4)
            kind, state = c.execute('SELECT kind,state FROM works WHERE id=?', (wid,)).fetchone()
            self.assertEqual((kind, state), ('other', 'pending'))
            self.assertEqual([r[0] for r in c.execute('SELECT work_id FROM format_dirty')], [wid])

    def test_heal_once(self):
        with self.db() as c:
            _, wid = offer(c, 'kurz', 'Kurzschluss - Das Magazin', 'ARTE.DE', 60, minutes=50)
            c.execute("UPDATE works SET kind='other',state='pending',next_try=-999982 WHERE id=?", (wid,))
            c.execute("UPDATE works SET kind='other',state='pending',next_try=0 WHERE id=?", (self.ids['andere'],))
            c.execute('DELETE FROM format_dirty')
            before = dump(c)
            self.assertEqual(catalog.heal_stranded_clips(c), 1)
            self.assertEqual([r[0] for r in c.execute('SELECT work_id FROM format_dirty')], [wid])
            self.assertEqual(dump(c), before)
            c.execute('DELETE FROM format_dirty')
            self.assertEqual(catalog.heal_stranded_clips(c), 0)


if __name__ == '__main__':
    unittest.main()
