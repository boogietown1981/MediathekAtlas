"""0.6.200 – Mac-Prüfung 0.6.198/0.6.199 (BEFUND-06198-06199): Forum am Freitag / Berlin und wir! blieben doppelt, weil die
Einmal-Läufe davor deren Werke auf „pending“ gesetzt hatten; die Regel „eine Sendung – eine Kennung“ läuft jetzt auch bei
Leerlauf der Erkennung (höchstens alle 6 Stunden). Paddington: Datei mit IMDb-Nummer führt die Kachel."""
import json
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import imdb_archive  # noqa: E402
import lokal  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402
from test_v06195 import row  # noqa: E402


class TopicMajorityAtIdle(unittest.TestCase):
    def test_pending_works_join_after_idle(self):
        zdf = {'kind': 'series', 'title': 'Forum am Freitag', 'year': 2024, 'provider': 'ZDF Mediathek', 'reference_id': 'forum-154'}
        imdb = {'kind': 'series', 'title': 'Forum am Freitag', 'year': 2007, 'provider': 'IMDb Offline', 'reference_id': 'tt1402377'}
        archive = types.SimpleNamespace(updated=1, has_episodes=lambda ref: ref != 'tt1402377')
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(imdb_archive, 'ACTIVE', archive):
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for i in range(6):
                    m = dict(zdf, episode_title='Z%d' % i, episode_verified=True, season=1, episode=i + 1)
                    c.execute('INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)',
                              ('z%d' % i, m['title'], 'series', json.dumps(m), 'matched', catalog.showkey(m), 'Forum am Freitag'))
                for i in range(10):    # Einmal-Lauf davor: auf pending gesetzt
                    m = dict(imdb, episode_title='I%d' % i)
                    c.execute('INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)',
                              ('i%d' % i, m['title'], 'series', json.dumps(m), 'pending', catalog.showkey(m), 'Forum am Freitag'))
            svc = catalog_service.Service(db, lambda: {}, threading.Event(), Path(tmp))
            self.assertEqual(svc.heal_topic_majority(), 0)            # einmaliger Lauf sieht sie nicht
            with db() as c:
                c.execute("UPDATE works SET state='identified' WHERE id LIKE 'i%'")   # wieder als IMDb erkannt
            self.assertEqual(svc.topic_majority_idle(now=1e9), 10)
            self.assertEqual(svc.topic_majority_idle(now=1e9 + 60), 0)          # höchstens alle 6 Stunden
            with db() as c:
                self.assertEqual({r[0] for r in c.execute('SELECT show_key FROM works')}, {catalog.showkey(zdf)})

    def test_wired_at_idle(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('self.topic_majority_idle(now)', src)


class ImdbFileLeads(unittest.TestCase):
    def test_paddington(self):
        a = row(1, 'Paddington (2014).mkv', 'Paddington', 2014, gb=2)
        a['imdb_id'] = 'tt1109624'
        b = row(2, 'Paddington (2014) 720p.mkv', 'Paddington', 2014, gb=8)
        b['tmdb_id'] = '116149'
        out = lokal.group_versions([b, a])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['imdb_id'], 'tt1109624')


if __name__ == '__main__':
    unittest.main()
