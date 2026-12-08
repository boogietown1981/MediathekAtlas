"""Archive.org-Kernregeln von MediathekAtlas (Werkidentität, Fassungen, Spuren, Sicherungen, Fanart.tv).

Ursprünglich aus ArchiveMedia v0.10.53 übernommen (MIT, siehe LICENSE-ArchiveMedia.txt, Herkunft und Prüfsummen
in PROVENANCE.json). Seit der Bestandsaufnahme vom 8.12.2026 gehört der Code zu MediathekAtlas selbst: es gibt keine
zweite Fassung unter vendor/ und keine Abhängigkeit von einer installierten ArchiveMedia-Anwendung.
Jedes Modul wird nur über ``archive_core.<name>`` geladen (keine sys.path-Eingriffe, keine Doppel-Ladung).
"""
