"""0.6.224 – BEFUND-06223: V1 Serienvorlage weist ein Angebot einer anderen Senderfamilie nur ab, wenn diese Familie eine eigene
gleichnamige Sendung ohne Datenbank-Kennung hat (Koproduktionen/Übernahmen wie Tatort, nano, Sturm der Liebe, Bergdoktor behalten
sie); H1 beendete IMDb-Gäste nach den Kachel-Läufen; L1 Ereignisnamen ohne geschwärzte Zahlen."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import diagnostics  # noqa: E402
import test_v06223 as base  # noqa: E402


class Coproductions(base.Base):
    """Fälle aus der 56er-Vorschau (probe_06223_fremdkennung.json, Teil „vorlage“)."""
    CASES = [  # (Titel, Anbieter, Kennung, Sender der Kennung, fremder Sender des neuen Angebots)
        ('Tatort', 'IMDb Offline', 'tt0806910', 'ARD', 'SRF'),
        ('Tatort', 'IMDb Offline', 'tt0806910', 'ARD', 'ORF'),
        ('nano', 'IMDb Offline', 'tt0220251', 'SRF', 'ZDF'),
        ('Sturm der Liebe', 'TVDB', '81', 'ARD', 'ORF'),
        ('Der Bergdoktor', 'TVDB', '82', 'ZDF', 'SRF'),
        ('Das Traumschiff', 'TVDB', '83', 'ZDF', 'ORF'),
        ('Kommissar Dupin', 'TVDB', '84', 'ARD', 'SRF'),
        ('Eurovision Song Contest', 'TVDB', '85', 'ARD', 'SRF'),
        ('Literaturclub', 'TMDB', '86', 'SRF', 'ZDF'),
        ('1000 Tricks', 'TVDB', '87', 'ORF', 'ZDF'),
    ]

    def test_templates_kept_for_coproductions(self):
        for i, (title, prov, ref, home, other) in enumerate(self.CASES):
            ident = {'title': title, 'provider': prov, 'reference_id': ref, 'year': 2000}
            self.put('c%02d' % i, ident, 20, title, channel=home)
            self.put('d%02d' % i, ident, 1, title, channel=other)            # Minderheitspartner
            self.assertFalse(catalog.foreign_to_identity(self.c, other, ident), title + ' ← ' + other)
            row = {'kind': 'unknown', 'meta': json.dumps({'title': 'Folge', 'kind': 'unknown'})}
            self.c.execute('DELETE FROM series_templates')
            self.c.execute('INSERT INTO series_templates VALUES(?,?,?,?)', (catalog.key(title), prov, ref, json.dumps(dict(ident, kind='series'))))
            src = {'channel': other, 'title': 'Folge %d' % i, 'topic': title, 'duration': 1500, 'description': 'x'}
            self.assertEqual((catalog.series_template_candidate(self.c, row, src) or {}).get('reference_id'), ref, title)

    def test_rejected_with_own_sendung(self):
        """reporter/klartext/rundschau/puls: die andere Familie hat ihre eigene gleichnamige Sendung."""
        puls = {'title': 'Puls', 'provider': 'TMDB', 'reference_id': '206710', 'year': 2013}
        self.put('s', puls, 30, 'Puls', channel='SRF')
        self.put('m', puls, 1, 'Puls', 'matched', channel='BR', verified=True)       # ein bestätigtes BR-Werk bleibt (BEFUND-06223)
        self.assertFalse(catalog.foreign_to_identity(self.c, 'BR', puls))           # BR steht unter der Kennung, keine eigene Sendung
        self.put('p', self.sendung('PULS'), 2, 'PULS', 'format', channel='BR')
        self.put('q', self.sendung('PULS'), 2, 'PULS', 'format', channel='ARD')
        self.assertTrue(catalog.foreign_to_identity(self.c, 'BR', puls))            # BR+ARD = 4 Werke eigene Sendung, 1 bestätigt
        self.assertFalse(catalog.foreign_to_identity(self.c, 'SRF', puls))
        self.assertTrue(catalog.foreign_to_identity(self.c, 'ZDF', puls))            # 0.6.225: ZDF kommt in der Kachel gar nicht vor


class Order(unittest.TestCase):
    def test_stale_after_tiles_and_names(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        start = src.index('def _topic_majority_pass')
        body = src[start:src.index('def requeue_sender_majority')]
        self.assertLess(body.index('catalog.small_db_tile_moves(c)'), body.index('catalog.stale_guest_identity_moves(c)'))
        self.assertLess(body.index('catalog.foreign_identity_moves(c)'), body.index('catalog.orphan_guests(c)'))
        self.assertIn('names=[[f,i,n]', src)
        cleaned = diagnostics.clean({'names': [['PULS', 'TMDB:206710', 31], ['Rundschau', 'TVDB:323197', 8]]})
        self.assertEqual(cleaned['names'][0], ['PULS', 'TMDB:206710', 31])


if __name__ == '__main__':
    unittest.main()
