"""0.6.225 – BEFUND-06224: Serienvorlage. Senderkennungen (ARD/ZDF Mediathek) nur für Sender ihrer Familie (Panorama, Reporter, Klartext,
Prisma, Tagesgespräch, Aufgeklärt); Datenbank-Kennungen für eine Familie, die die Kennung nicht führt, nur wenn sie darunter schon in der
Kachel steht – mit eigener gleichnamiger Sendung nur bei ≥ 3 bestätigten Werken."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import test_v06223 as base  # noqa: E402


class SenderTemplates(base.Base):
    CASES = [  # (Titel, Anbieter, Sender der Kachel, fremder Sender) – BEFUND-06224 „wieder_erlaubt“, sollen abgewiesen sein
        ('Panorama', 'ARD Mediathek', 'NDR', 'ZDF'),
        ('Reporter', 'ARD Mediathek', 'funk', 'SRF'),
        ('Klartext', 'ZDF Mediathek', 'ZDF', 'ARD'),
        ('Klartext', 'ZDF Mediathek', 'ZDF', 'rbb'),
        ('Prisma', 'ARD Mediathek', 'hr', 'ORF'),
        ('Tagesgespräch', 'ARD Mediathek', 'BR', 'SRF'),
        ('Aufgeklärt', 'ZDF Mediathek', 'ZDF', 'SRF'),
    ]

    def test_sender_identity_only_own_family(self):
        for i, (title, prov, home, other) in enumerate(self.CASES):
            ident = {'title': title, 'provider': prov, 'reference_id': 'ref%d' % i}
            self.put('h%d' % i, ident, 20, title, channel=home)
            self.assertTrue(catalog.foreign_to_identity(self.c, other, ident), title + ' ← ' + other)
            self.put('x%d' % i, ident, 30, title, channel=other)                 # 0.6.226: als Mehrheit darunter zählt nicht
            self.assertTrue(catalog.foreign_to_identity(self.c, other, ident), title + ' ← ' + other)
            self.assertFalse(catalog.foreign_to_identity(self.c, home, ident), title + ' ← ' + home)
            self.c.execute('DELETE FROM series_templates')
            self.c.execute('INSERT INTO series_templates VALUES(?,?,?,?)', (catalog.key(title), prov, ident['reference_id'], json.dumps(dict(ident, kind='series'))))
            row = {'kind': 'unknown', 'meta': json.dumps({'title': 'Folge', 'kind': 'unknown'})}
            src = {'channel': other, 'title': 'Folge %d' % i, 'topic': title, 'duration': 1500, 'description': 'x'}
            self.assertIsNone(catalog.series_template_candidate(self.c, row, src), title)

    def test_shared_channels_and_schulfernsehen(self):
        ident = {'title': 'Schulfernsehen', 'provider': 'ARD Mediathek', 'reference_id': 'sf'}
        self.put('s', ident, 20, 'Schulfernsehen', channel='SRF')       # Kachel von SRF-Werken getragen
        for ch in ('ARD-alpha', 'BR', 'KiKA', '3sat', 'arte'):
            self.assertFalse(catalog.foreign_to_identity(self.c, ch, ident), ch)
        self.assertTrue(catalog.foreign_to_identity(self.c, 'SRF', ident))
        self.assertFalse(catalog.foreign_to_identity(self.c, 'Sat.1', ident))       # unbekannter Sender: keine Sperre
        self.assertFalse(catalog.foreign_to_identity(self.c, 'ORF', dict(ident, reference_id=None)))


class DatabaseTemplates(base.Base):
    def test_absent_family_rejected_present_allowed(self):
        tatort = {'title': 'Tatort', 'provider': 'IMDb Offline', 'reference_id': 'tt0806910', 'year': 1970}
        self.put('a', tatort, 40, 'Tatort', channel='ARD')
        self.put('o', tatort, 2, 'Tatort', channel='ORF')
        self.assertFalse(catalog.foreign_to_identity(self.c, 'ORF', tatort))
        self.assertTrue(catalog.foreign_to_identity(self.c, 'SRF', tatort))           # SRF noch nie darunter
        self.put('f', tatort, 1, 'Tatort', channel='SRF')
        self.assertFalse(catalog.foreign_to_identity(self.c, 'SRF', tatort))

    def test_own_sendung_needs_confirmed(self):
        nano = {'title': 'nano', 'provider': 'IMDb Offline', 'reference_id': 'tt0220251', 'year': 1994}
        self.put('s', nano, 15, 'nano', channel='SRF')
        self.put('z', nano, 2, 'nano', channel='ZDF')
        self.put('n', self.sendung('NANO'), 30, 'NANO', 'format', channel='3sat')
        self.assertTrue(catalog.foreign_to_identity(self.c, 'ZDF', nano))             # eigene „NANO“-Sendung, nichts bestätigt
        self.put('v', nano, 3, 'nano', 'matched', channel='ZDF', verified=True)
        self.assertFalse(catalog.foreign_to_identity(self.c, 'ZDF', nano))

    def test_one_template_per_topic_only(self):
        """nano hat fünf Vorlagen: dann gilt keine (origin_meta/series_template_candidate nehmen nur eine eindeutige)."""
        for ref in ('tt0220251', '205001'):
            self.c.execute('INSERT INTO series_templates VALUES(?,?,?,?)', ('nano', 'TMDB', ref, json.dumps({'title': 'nano', 'kind': 'series', 'provider': 'TMDB', 'reference_id': ref})))
        row = {'kind': 'unknown', 'meta': json.dumps({'title': 'Folge', 'kind': 'unknown'})}
        src = {'channel': 'ZDF', 'title': 'Folge', 'topic': 'nano', 'duration': 1500, 'description': 'x'}
        self.assertIsNone(catalog.series_template_candidate(self.c, row, src))
        m, template = catalog.origin_meta(self.c, dict(src, url_video='https://x/1.mp4'))
        self.assertIsNone(template)


if __name__ == '__main__':
    unittest.main()
