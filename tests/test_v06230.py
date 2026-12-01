"""0.6.230 – probe_06229_rest „sender_db“: Senderkennungs-Kachel und reine Datenbank-Kachel derselben Sendung werden eine
(sender_db_tile_moves); BEFUND-06229 B1: Fassungswörter belegen kein Paar."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import test_v06223 as base  # noqa: E402
import test_v06229 as ev  # noqa: E402

RULES = ('small_db_tile_moves', 'edition_tile_moves', 'identity_tile_moves', 'sibling_tile_moves', 'wikidata_tile_moves',
         'generic_topic_tile_moves', 'ended_db_tile_moves', 'sender_db_tile_moves')


def ard(title, ref='Y3JpZDovL3dkci5kZS9ha3M'):
    return {'title': title, 'provider': 'ARD Mediathek', 'reference_id': ref}


def db(title, provider='IMDb Offline', ref='tt0498952', year=1983):
    return {'title': title, 'provider': provider, 'reference_id': ref, 'year': year}


class SenderDb(base.Base):
    def test_aktuelle_stunde(self):
        s = self.put('s', ard('Aktuelle Stunde'), 8, 'Aktuelle Stunde', 'format', channel='WDR')
        d = self.put('d', db('Aktuelle Stunde'), 6, 'Aktuelle Stunde', channel='ARD')
        host = self.row(s[0])['show_key']
        moves = catalog.sender_db_tile_moves(self.c)
        self.assertEqual(sorted(moves), sorted((w, host) for w in d))
        catalog.apply_topic_tiles(self.c, moves)
        self.assertEqual(catalog.ui_double_tiles(self.c), {})
        for name in RULES:
            self.assertEqual(getattr(catalog, name)(self.c), [], name)
        self.assertEqual(catalog.orphan_guests(self.c), [])
        self.assertEqual(self.meta(d[0])['reference_id'], 'tt0498952')

    def test_bigger_db_hosts_and_splinter(self):
        """Rudis Rabenteuer: ZDF-Kennung 6 + TVDB-Splitter 2 (zdf-tivi) neben IMDb 12 (KiKA)."""
        s = self.put('s', {'title': 'Rudis Rabenteuer', 'provider': 'ZDF Mediathek', 'reference_id': 'rudis-104'}, 6, 'Rudis Rabenteuer', channel='ZDF-tivi')
        t = self.put('t', db('Rudis Rabenteuer', 'TVDB', '444766', 2022), 2, 'Rudis Rabenteuer', channel='ZDF-tivi')
        for w in t:
            self.c.execute('UPDATE works SET show_key=? WHERE id=?', (self.row(s[0])['show_key'], w))
        d = self.put('d', db('Rudis Rabenteuer', ref='tt23458154', year=2021), 12, 'Rudis Rabenteuer', channel='KiKA')
        host = self.row(d[0])['show_key']
        moved = {w for w, h in catalog.sender_db_tile_moves(self.c) if h == host}
        self.assertIn(s[0], moved)
        self.assertEqual(len(moved), 8)

    def test_left_alone(self):
        # Reporter: funk-Kennung neben SRF/DW-Datenbank-Kachel
        self.put('a', ard('Reporter', 'funk'), 6, 'Reporter', 'format', channel='funk.net')
        self.put('b', db('Reporter', 'TMDB', '319412', 2001), 8, 'Reporter', channel='SRF')
        # Extra 3: großer TMDB-Anteil neben der Senderkennung
        self.put('c', ard('Extra Drei', 'x3'), 10, 'Extra Drei', 'format', channel='NDR')
        self.put('e', db('Extra Drei', 'TMDB', '62102', 2004), 5, 'Extra Drei', channel='NDR')
        self.put('f', db('Extra Drei', 'TVDB', '255986', 2006), 6, 'Extra Drei', channel='NDR')
        # Hungry: anderes Thema
        self.put('g', {'title': 'Hungry', 'provider': 'ZDF Mediathek', 'reference_id': 'hungry-100'}, 6, 'Hungry', channel='ZDFneo')
        self.put('h', db('Hungry', 'TVDB', '457253', 2024), 7, 'Fernsehfilme und Serien - Serien', channel='ARTE.DE')
        # ZDF-Kennung, Datenbank-Kachel bei SRF
        self.put('k', {'title': 'Die Toten am See', 'provider': 'ZDF Mediathek', 'reference_id': 'see'}, 6, 'Die Toten am See', channel='ZDF')
        self.put('m', db('Die Toten am See', 'TMDB', '81238', 2014), 7, 'Die Toten am See', channel='SRF')
        # manuell
        self.put('n', ard('Druckfrisch', 'df'), 6, 'Druckfrisch', channel='ARD')
        self.put('p', db('Druckfrisch', ref='tt0783647', year=2003), 7, 'Druckfrisch', 'manual', channel='ARD')
        # Kachel ohne Senderkennung (nur Sendung) → andere Regeln
        self.put('q', self.sendung('WDR extra'), 6, 'WDR extra', 'format', channel='WDR')
        self.put('r', db('WDR extra', ref='tt5500988', year=2015), 7, 'WDR extra', channel='WDR')
        self.assertEqual(catalog.sender_db_tile_moves(self.c), [])


class B1(ev.Evidence):
    def test_version_words_are_no_episode_title(self):
        a = self.put('i', self.tvdb('Der Club der singenden Metzger', '11', 2019), 2, 'Dokumentationen', channel='ARD')
        self.offers(a, [('Der Club der singenden Metzger (1/2) - Audiodeskription', 5224), ('Der Club der singenden Metzger (2/2) (Audiodeskription)', 5466)])
        b = self.put('s', self.sendung('Der Club der singenden Metzger'), 3, 'Film', 'format', channel='ARD')
        self.offers(b, [('Der Club der singenden Metzger – Audiodeskription', 32), ('Der Club der singenden Metzger: Originalversion', 126),
                        ('Der Club der singenden Metzger in Gebärdensprache', 90)])
        self.assertEqual(catalog.generic_topic_tile_moves(self.c), [])


class Pass(unittest.TestCase):
    def test_wired(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('catalog.generic_topic_tile_moves,catalog.sender_db_tile_moves', src)


if __name__ == '__main__':
    unittest.main()
