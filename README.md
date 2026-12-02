# DODENA Hot Water Heat Pump – 0.1.14

![DODENA Hot Water Heat Pump](custom_components/dodena_brauchwasser_wp/brand/icon.png)

Lokale Home-Assistant-Integration für virtuelle Sensoren, Betriebsüberwachung und Wartung von Brauchwasser-Wärmepumpen. Unterstützt Generic sowie Ariston NUOS PRIMO 80 und 100. Keine Cloud und keine physische Gerätesteuerung.

## Installation über Marketplace / HACS

1. Vollständiges Home-Assistant-Backup erstellen.
2. `https://github.com/grchb-82/dodena_hot_water_heat_pump` als benutzerdefiniertes Repository der Kategorie Integration hinzufügen.
3. Integration herunterladen und Home Assistant neu starten.
4. Bei einer Erstinstallation unter Einstellungen → Geräte & Dienste → Integration hinzufügen nach **DODENA Hot Water Heat Pump** suchen. Leistungs-, Energie- und Raumtemperatursensoren sowie Geräteprofil konfigurieren.

Für bestehende Installationen: vorhandenen Eintrag behalten. Die interne Domain `dodena_brauchwasser_wp`, Storage-Schlüssel und Unique-IDs bleiben unverändert. Keine zweite Instanz allein wegen der Namensänderung anlegen. Die Veröffentlichung verwendet konservativ Home Assistant 2026.11.0 als Mindestversion, entsprechend der Zyxel-Repository-Struktur; ältere Versionen wurden nicht geprüft.

## Manuelle Installation

Den vollständigen Ordner `custom_components/dodena_brauchwasser_wp` nach `/config/custom_components/` kopieren. `ha core check` ausführen und Home Assistant neu starten.

## Funktionen

- Virtuelle Wassertemperatur, Leistungskennlinie, thermisches Modell, Abkühlung und Restheizdauer.
- Empirische Temperaturunsicherheit bei hinreichender Validierung.
- Manuelle und automatische Kalibrierung, L1–L5-Auswertung für Ariston, optionale Push-Messanfragen und NFC-Moduswahl.
- Energie- und Betriebsstatistik, Wartungshinweise, getrennte Daten pro Geräteinstanz.
- Neun native Dashboard-Karten zum Export, ohne zusätzliche Custom Cards.

Unter Konfiguration „Dashboard-Karten exportieren“ drücken und den Inhalt der gewünschten `/config/dodena_dashboard_<entry_id>_<karte>.yaml` als manuelle Dashboard-Karte einfügen.

## Grenzen

Die Betriebsart ist virtuell; sie steuert die Wärmepumpe nicht. Die geschätzte Temperatur ist kein Sicherheits- oder Hygienesensor. Nicht jede Wasserentnahme ist erkennbar. Modellfehler und Heizdauer sind keine garantierten Werte. Die lokale Testsuite ersetzt keinen Live-Test in Home Assistant oder Marketplace.

[Änderungsprotokoll](CHANGELOG.md) · [Ausführliche deutsche Dokumentation und Versionshistorie](docs/README.de.history.md) · [English](docs/README.en.md)

## Lizenz

MIT – siehe [LICENSE](LICENSE).
