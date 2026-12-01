"""0.6.245 – BEFUND-06244: „foreign“ 8,5 s je Kachel-Lauf auch ohne Zug. Der Sender je Werk kommt jetzt aus einem Durchgang über
die Angebote (work_channels) und nur für Kennungen, die nach den senderunabhängigen Ausschlüssen übrig bleiben."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import test_v06223 as base  # noqa: E402

SRF_TVDB = {'title': 'Rundschau', 'provider': 'TVDB', 'reference_id': '323197', 'year': 2017}


class WorkChannels(base.Base):
    def offer(self, wid, channel, n, active=1):
        for i in range(n):
            self.c.execute("INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,?)",
                           ('x%s%s%d%d' % (wid, channel, i, active), wid, json.dumps({'channel': channel}), '', 1, 1.0, active))

    def test_same_as_subquery(self):
        ids = self.put('w', SRF_TVDB, 6, 'Rundschau')                       # je 1 Angebot SRF
        self.offer(ids[0], ' BR ', 2)                                          # BR führt
        self.offer(ids[1], 'ARD', 5, active=0)                                 # inaktiv zählt nicht
        self.c.execute("UPDATE offers SET active=0 WHERE work_id=?", (ids[2],))  # ohne aktives Angebot
        self.offer(ids[3], 'ZDF', 1)                                           # Gleichstand ZDF/SRF
        got = catalog.work_channels(self.c, ids + ['fehlt'], chunk=2)
        for wid in ids:
            sub = self.c.execute('SELECT ' + catalog.WORK_CHANNEL_SQL + ' FROM works WHERE id=?', (wid,)).fetchone()[0]
            if wid != ids[3]:
                self.assertEqual(got.get(wid), sub, wid)
        self.assertEqual((got[ids[0]], got.get(ids[2]), got[ids[3]]), ('br', None, 'srf'))
        self.assertNotIn('fehlt', got)

    def test_confirmed_identity_reads_no_channels(self):
        """Kennungen mit vielen bestätigten Folgen (Tatort, SOKO …) brauchen keinen Sender – er wird gar nicht gelesen."""
        self.put('t', {'title': 'Tatort', 'provider': 'IMDb Offline', 'reference_id': 'tt0806910'}, 20, 'Tatort', 'matched',
                 channel='ARD', verified=True)
        self.put('f', {'title': 'Tatort', 'provider': 'IMDb Offline', 'reference_id': 'tt0806910'}, 2, 'Tatort', channel='ORF')
        sql = []
        self.c.set_trace_callback(sql.append)
        self.assertEqual(catalog.foreign_identity_moves(self.c), [])
        self.c.set_trace_callback(None)
        self.assertFalse([s for s in sql if 'FROM offers' in s])

    def test_rundschau_unchanged(self):
        self.put('s', SRF_TVDB, 30, 'Rundschau')
        br = self.put('b', SRF_TVDB, 3, 'Rundschau', channel='BR')
        self.put('r', self.sendung('Rundschau'), 5, 'Rundschau', 'format', channel='BR')
        self.assertEqual(sorted(w for w, *_ in catalog.foreign_identity_moves(self.c)), br)


if __name__ == '__main__':
    unittest.main()
