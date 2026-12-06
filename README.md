# DODENA Hot Water Heat Pump – 0.1.16

![DODENA Hot Water Heat Pump](custom_components/dodena_brauchwasser_wp/brand/icon.png)

Lokale Home-Assistant-Integration für virtuelle Sensoren, Betriebsüberwachung und Wartung von Brauchwasser-Wärmepumpen. Unterstützt Generic sowie Ariston NUOS PRIMO 80 und 100. Keine Cloud und keine physische Gerätesteuerung.

## Installation über Marketplace / HACS

1. Vollständiges Home-Assistant-Backup erstellen.
2. `https://github.com/grchb-82/dodena_hot_water_heat_pump` als benutzerdefiniertes Repository der Kategorie Integration hinzufügen.
3. Integration herunterladen und Home Assistant neu starten.
4. Bei einer Erstinstallation unter Einstellungen → Geräte & Dienste → Integration hinzufügen nach **DODENA Hot Water Heat Pump** suchen. Leistungs-, Energie- und Raumtemperatursensoren sowie Geräteprofil konfigurieren.

Für bestehende Installationen: vorhandenen Eintrag behalten. Die Integration verwendet die interne Domain `dodena_brauchwasser_wp`. Keine zweite Instanz für ein Update anlegen. Die Veröffentlichung verwendet konservativ Home Assistant 2026.11.0 als Mindestversion, entsprechend der Zyxel-Repository-Struktur; ältere Versionen wurden nicht geprüft.

## Manuelle Installation

Den vollständigen Ordner `custom_components/dodena_brauchwasser_wp` nach `/config/custom_components/` kopieren. `ha core check` ausführen und Home Assistant neu starten.

## Funktionen

- Virtuelle Wassertemperatur, Leistungskennlinie, thermisches Modell, Abkühlung und Restheizdauer.
- Empirische Temperaturunsicherheit bei hinreichender Validierung.
- Manuelle und automatische Kalibrierung, L1–L5-Auswertung mit eigenen Erfassungszeitpunkten und Leistungswerten, optionale Push-Messanfragen und NFC-Moduswahl.
- Getrennte Kalibrierungsintervalle, direkte Gerätenavigation bei Push und nachvollziehbare Lernentscheidungen.
- Energie- und Betriebsstatistik, Wartungshinweise, getrennte Daten pro Geräteinstanz.
- Neun native Dashboard-Karten zum Export, ohne zusätzliche Custom Cards.

Unter Konfiguration „Dashboard-Karten exportieren“ drücken und den Inhalt der gewünschten `/config/dodena_dashboard_<entry_id>_<karte>.yaml` als manuelle Dashboard-Karte einfügen.

## Kalibrierungsintervalle und Diagnose

Unter Konfiguration lassen sich die Intervalle für Aufheizen und Abkühlen unabhängig einstellen (5–120 Minuten, 5-Minuten-Schritte; Standard 30 Minuten). Die Mindestzeit läuft je Phase ab der letzten erfolgreichen Eingabe oder Aufforderung. Eine offene Anfrage läuft höchstens zehn Minuten und verhindert Doppelanfragen. Anwesenheit, Nachtruhe, Bedarf und stabile Betriebsbedingungen bestimmen den tatsächlichen Auslösezeitpunkt.

Ein Tipp auf eine Kalibrierungs-Pushnachricht öffnet die zugehörige Geräteansicht in der Companion App. Die bestehenden Antwortaktionen können ebenfalls verwendet werden. Die Geräteansicht setzt die nötigen Home-Assistant-Berechtigungen voraus.

Der Diagnosesensor „Letzte Kalibrierung · Lernstatus“ zeigt den konkreten Lernstatus. Weitere Gründe stehen in seinen Attributen, der herunterladbaren Integrationsdiagnose und im CSV-Export (`eligibility_reason`, `cooling_eligibility_reason`, `internal_eligibility`). `field_captures` enthält die Leistung, Raumtemperatur, Betriebsart, Laufzeit und Erfassungszeit je eingegebenem Feld. Historische Datensätze ohne solche Metadaten werden nicht nachträglich als zeitgleich erfasst ausgegeben. Ein geeignetes Lernintervall ist noch keine Modellvalidierung.

Bei Ariston sind die internen Abkühlkurven auch relativ zum Sitzungsbeginn verfügbar. Neue Diagramme und Einstellungen werden beim erneuten Dashboard-Kartenexport eingebunden.

## Zykluskontinuität und Modellvergleich

Ein Neustart beendet einen physisch plausibel fortgesetzten Heiz- oder Abkühlzyklus nicht automatisch. Die Integration speichert Zyklus-ID, Beginn, beobachtete Betriebsdauer und Beobachtungslücken. Die Fortsetzung wird anhand des Betriebszustands, der Energiezählerdaten und der Zeitlücke bewertet (maximal sechs Stunden). Bei widersprüchlichen Daten wird kein durchgängiger physischer Zyklus unterstellt. Nicht überprüfbare Lernabschnitte werden getrennt; die bestehende kurzzeitige Abkühlfortsetzung ist nur mit plausiblen Beobachtungs- und Energiedaten möglich. Beobachtete Laufzeit ist nicht gleich der seit Zyklusbeginn vergangenen Zeit. Bei der erstmaligen Übernahme älterer Daten kann der bekannte Zyklusbeginn lediglich eine Untergrenze der Dauer darstellen.

Die Diagnoseentitäten für Betriebszyklus, Modellvergleich und Temperaturschichtung liefern zusätzliche Attribute. Fehlerstatistiken sind nach Betriebszustand, Temperaturbereich, stabiler Laufzeit und Modellversion aufgeschlüsselt. Automatische Heizendereferenzen mit überlappenden Leistungswerten werden zur Prüfung markiert, nicht automatisch als falsch verworfen.

Experimentelle Energie-, Leistungs-, Hybrid-, Laufzeit- und L3-Vorhersagen werden ausschließlich diagnostisch ausgewertet. Sie werden vor der Kalibrierung erfasst und mit dem tatsächlichen Messwert verglichen. Datengetriebene Kandidaten benötigen mehrere unabhängige Zyklen und ausreichende Messwertabdeckung. Energiegestützte Vergleiche erfordern eine gültige Beobachtung und bestätigte Entnahmefreiheit. Fehlende historische Vorhersagen werden nicht nachträglich als unabhängige Validierung ausgegeben.

## Grenzen

Die Betriebsart ist virtuell; sie steuert die Wärmepumpe nicht. Die geschätzte Temperatur ist kein Sicherheits- oder Hygienesensor. Nicht jede Wasserentnahme ist erkennbar. Modellfehler und Heizdauer sind keine garantierten Werte. Die lokale Testsuite ersetzt keinen Live-Test in Home Assistant oder Marketplace.

[Release Notes (English)](docs/RELEASE_NOTES_v0.1.16.md) · [Änderungsprotokoll](CHANGELOG.md) · [Ausführliche deutsche Dokumentation und Versionshistorie](docs/README.de.history.md) · [English](docs/README.en.md)

## Lizenz

MIT – siehe [LICENSE](LICENSE).
