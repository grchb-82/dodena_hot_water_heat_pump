# DODENA Hot Water Heat Pump – 0.1.20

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
- 14 direkt auswählbare DODENA-Dashboard-Karten (profilabhängig) mit visuellem Editor und optionalem YAML-Export.

## Dashboard-Karten hinzufügen

Nach dem Neustart die HA-App bzw. den Browser vollständig neu laden. Im Dashboard auf **Bearbeiten → Karte hinzufügen** gehen, nach **DODENA** suchen und die gewünschte Karte auswählen. Bei mehreren Geräten im visuellen Karteneditor die passende Instanz wählen. Titel, Logo und je nach Karte kompakte Darstellung und Zusatzdetails sind einstellbar. Für den direkten Sprung zur Entnahmekalibrierung kann in der Vorratskarte ein lokaler Dashboard-Pfad eingetragen werden.

Die Integration registriert die mitgelieferte JavaScript-Ressource bei speicherverwalteten Dashboard-Ressourcen automatisch. Wenn die automatische Registrierung nicht möglich ist, unter Einstellungen → Dashboards → Ressourcen die URL `/dodena_hot_water_heat_pump/dodena-cards.js?v=0.1.20` als JavaScript-Modul hinzufügen. Bei YAML-verwalteten Ressourcen die URL mit `type: module` in der bestehenden Lovelace-Ressourcenliste ergänzen; keine bestehende Ressourcenliste ersetzen. Danach das Frontend neu laden. Keine zusätzliche HACS-Frontend-Installation nötig.

Alternativ unter Konfiguration „Dashboard-Karten exportieren“ drücken und die gewünschte `/config/dodena_dashboard_<entry_id>_<karte>.yaml` als manuelle Karte einfügen.

## Kalibrierungsintervalle und Diagnose

Unter Konfiguration lassen sich die Intervalle für Aufheizen und Abkühlen unabhängig einstellen (5–120 Minuten, 5-Minuten-Schritte; Standard 30 Minuten). Die Mindestzeit läuft je Phase ab der letzten erfolgreichen Eingabe oder Aufforderung. Eine offene Anfrage läuft höchstens zehn Minuten und verhindert Doppelanfragen. Anwesenheit, Nachtruhe, Bedarf und stabile Betriebsbedingungen bestimmen den tatsächlichen Auslösezeitpunkt.

Ein Tipp auf eine Kalibrierungs-Pushnachricht öffnet die zugehörige Geräteansicht in der Companion App. Die bestehenden Antwortaktionen können ebenfalls verwendet werden. Die Geräteansicht setzt die nötigen Home-Assistant-Berechtigungen voraus.

Der Diagnosesensor „Letzte Kalibrierung · Lernstatus“ zeigt den konkreten Lernstatus. Weitere Gründe stehen in seinen Attributen, der herunterladbaren Integrationsdiagnose und im CSV-Export (`eligibility_reason`, `cooling_eligibility_reason`, `internal_eligibility`). `field_captures` enthält die Leistung, Raumtemperatur, Betriebsart, Laufzeit und Erfassungszeit je eingegebenem Feld. Historische Datensätze ohne solche Metadaten werden nicht nachträglich als zeitgleich erfasst ausgegeben. Ein geeignetes Lernintervall ist noch keine Modellvalidierung.

Bei Ariston sind die internen Abkühlkurven auch relativ zum Sitzungsbeginn verfügbar. Neue Diagramme und Einstellungen werden beim erneuten Dashboard-Kartenexport eingebunden.

## Zykluskontinuität und Modellvergleich

Ein Neustart beendet einen physisch plausibel fortgesetzten Heiz- oder Abkühlzyklus nicht automatisch. Die Integration speichert Zyklus-ID, Beginn, beobachtete Betriebsdauer und Beobachtungslücken. Die Fortsetzung wird anhand des Betriebszustands, der Energiezählerdaten und der Zeitlücke bewertet (maximal sechs Stunden). Bei widersprüchlichen Daten wird kein durchgängiger physischer Zyklus unterstellt. Nicht überprüfbare Lernabschnitte werden getrennt; die bestehende kurzzeitige Abkühlfortsetzung ist nur mit plausiblen Beobachtungs- und Energiedaten möglich. Beobachtete Laufzeit ist nicht gleich der seit Zyklusbeginn vergangenen Zeit. Bei der erstmaligen Übernahme älterer Daten kann der bekannte Zyklusbeginn lediglich eine Untergrenze der Dauer darstellen.

Die Diagnoseentitäten für Betriebszyklus, Modellvergleich und Temperaturschichtung liefern zusätzliche Attribute. Fehlerstatistiken sind nach Betriebszustand, Temperaturbereich, stabiler Laufzeit und Modellversion aufgeschlüsselt. Automatische Heizendereferenzen mit überlappenden Leistungswerten werden zur Prüfung markiert, nicht automatisch als falsch verworfen.

Experimentelle Energie-, Leistungs-, Hybrid-, Laufzeit- und L3-Vorhersagen werden ausschließlich diagnostisch ausgewertet. Sie werden vor der Kalibrierung erfasst und mit dem tatsächlichen Messwert verglichen. Datengetriebene Kandidaten benötigen mehrere unabhängige Zyklen und ausreichende Messwertabdeckung. Energiegestützte Vergleiche erfordern eine gültige Beobachtung und bestätigte Entnahmefreiheit. Fehlende historische Vorhersagen werden nicht nachträglich als unabhängige Validierung ausgegeben.

## Warmwasservorrat und Entnahmekalibrierung

Wähle die Karten **DODENA Warmwasservorrat**, **DODENA Entnahmekalibrierung** und **DODENA Vorratsmodell-Einstellungen**. Die Entnahmekarte führt durch die Messphasen, zeigt fehlende Pflichtwerte und die verbleibende Qualitätszeit und bietet nur phasengerechte Aktionen an. Bereits abgeschlossene Messreihen werden mit Entnahmekennlinie und Modellparametern angezeigt. Unter Vorratsmodell-Einstellungen kann ein plausibler gemessener Durchfluss ausdrücklich übernommen werden; unplausible Füllzeiten fließen nicht in die Durchflussempfehlung ein.

Ein Leistungsabfall wird erst nach anhaltender Beobachtung im stabilen Wärmepumpenbetrieb als mögliche Entnahme bewertet. Eine vollständige aktuelle, kohärente Temperaturmessung kann die Vorratsreferenz auch nach einer Entnahme wiederherstellen. Eine historische Fehlmarkierung wird nur bei passender gespeicherter Ereignisfolge korrigiert. Unbekannte Entnahmen und fehlende Beobachtungen bleiben Unsicherheitsgründe.

1. Kaltwasserzulauftemperatur messen und einstellen; Standardwerte: 10 °C, 38 °C Duschtemperatur, 10 l je Eimer, 8 l/min Duschdurchfluss.
2. Vor dem ersten Wasserbezug Display und L1–L3 (optional L4/L5) innerhalb von drei Minuten eingeben. Messreihe starten.
3. Dusche auf die Zieltemperatur stellen. Vor dem Öffnen „Eimerfüllung beginnen“, bei erreichtem Volumen „Eimerfüllung beendet“ drücken. Den ersten kalten Vorlauf mit auffangen, nicht vorher ablaufen lassen.
4. Eimerinhalt durchmischen und seine tatsächliche Durchschnittstemperatur messen. Tatsächliche Liter, Display und möglichst L1–L5 zügig eingeben. Messschritt speichern. Schritte und Pausen möglichst kurz halten; die Wärmepumpe darf normal weiterlaufen.
5. Bis zum Temperaturabfall nach einer ausreichend warmen Phase fortfahren; Messreihe abschließen. Alternativ abbrechen. Die gespeicherten Werte bleiben erhalten, aber unvollständige Reihen trainieren das Modell nicht.

Erste vollständige geeignete Messreihen können wirksame Lieferkapazität und Kaltvorlauf kalibrieren. Die angenommene Fühlerreihenfolge L3/L1/L2 und normierten 30/40/30-Zonengewichte sind keine bestätigte Speichergeometrie. Eine gleichmäßig aufgeheizte Messreihe identifiziert die einzelnen Volumenanteile nicht eindeutig. Das Modell bewertet voneinander unabhängige spätere Reihen, bevor es eine Validierung im gemessenen Testbereich meldet. Bei Beobachtungslücken, unbekannten Entnahmen oder unzureichenden Eingängen können die Literwerte vorübergehend fehlen. Nach einem Neustart bleibt die Messreihe erhalten; eine nicht beobachtete Entnahme ist nicht für das Lernen geeignet. Während einer laufenden Entnahmereihe pausieren normale Kalibrierungsaufforderungen. Prognosen gelten für theoretische nutzbare Mischwassermenge ohne künftige Aufheizung; der kalte Vorlauf zählt nicht als Wasser mit Zieltemperatur. Die Duschdauer basiert auf dem konfigurierten Durchfluss.

## Referenzvergleich und Langzeitaufzeichnung

Die drei Vergleichskennlinien verwenden dieselben realen Lernmessungen und die bisherige, auf 20 % reduzierte oder keine automatische Referenzgewichtung. Vorhersagen werden vor der Kalibrierung mit Daten vor Beginn des aktuellen physischen Zyklus gebildet. Eine Empfehlung ist diagnostisch, keine automatische Modellumschaltung. Die Langzeitansicht verwendet die tatsächliche Zeitachse und zeigt nur vorhandene Beobachtungen. Zeiträume: 24 Stunden, 7, 30 oder 90 Tage.

CSV-Dateien im Konfigurationsverzeichnis (weitere Instanzen erhalten ihren eigenen Namenssuffix):

- `warmwasser_kalibrierung_dodena.csv`: Temperaturkalibrierungen, Referenzen, Modell- und Vorratssnapshots.
- `warmwasser_ereignisse_dodena.csv`: beobachtete Betriebswechsel, Lücken, Modelländerungen und Entnahmeaktionen.
- `warmwasser_betriebsdaten_dodena.csv`: optionale Betriebsaufzeichnung (standardmäßig aus; bei Aktivierung alle 5 Minuten, einstellbar 1–60 Minuten).
- `warmwasser_entnahmekalibrierung_dodena.csv`: Ausgangsmessungen, einzelne Eimer und Modellanpassungen.

Ereignis- und Betriebsdatenaufbewahrung: standardmäßig 30 Tage, einstellbar 1–90 Tage, zusätzlich maximal 10.000 Ereignisse und 30.000 Stichproben. Aufzeichnung und CSV-Ausgabe erfolgen lokal; die zusätzlichen Ereignis- und Betriebsdaten werden periodisch spätestens beim regulären Stoppen oder manuellen Export gesichert. Bei einem abrupten Ausfall können die jüngsten, noch nicht gespeicherten Einträge fehlen. Entnahmereihen und Kalibrierungen werden separat persistent gespeichert. Fehlende historische Modellzustände werden nicht rekonstruiert.

## Grenzen

Die Betriebsart ist virtuell; sie steuert die Wärmepumpe nicht. Die geschätzte Temperatur ist kein Sicherheits- oder Hygienesensor. Nicht jede Wasserentnahme ist erkennbar. Modellfehler und Heizdauer sind keine garantierten Werte. Die lokale Testsuite ersetzt keinen Live-Test in Home Assistant oder Marketplace.

[Release Notes (English)](docs/RELEASE_NOTES_v0.1.20.md) · [Änderungsprotokoll](CHANGELOG.md) · [Ausführliche deutsche Dokumentation und Versionshistorie](docs/README.de.history.md) · [English](docs/README.en.md)

## Lizenz

MIT – siehe [LICENSE](LICENSE).


## Optionaler Gesamtwasserzähler

Unter **Einstellungen → Geräte & Dienste → DODENA → Konfigurieren** den kumulativen Gesamtwasserzähler und optional den Volumenstromsensor auswählen. Unterstützte Volumen- und Durchflusseinheiten werden in Liter bzw. Liter/min umgerechnet.

- Maximaler Abstand echter Zählerberichte: 30–1800 s (Standard 300 s).
- Maximale Mess- und Meldeverzögerung: 0–900 s (Standard 60 s).
- Zählerauflösung: 0,01–100 l (Standard 1 l).
- Automatische Bestätigung der Entnahmefreiheit: standardmäßig aus. Nur aktivieren, wenn der Zähler den gesamten Zulauf erfasst und auch bei unverändertem Stand frische, tatsächliche Messberichte liefert. Bei einer Auflösung über 1 l wird keine automatische Entnahmefreiheit abgeleitet.

Bei AI-on-the-Edge den maximalen Berichtsabstand etwas größer als das tatsächliche Messintervall wählen. `last_reported` in Home Assistant belegt nur eine Zustandsmeldung, nicht zwingend eine neue physische Ablesung. Rücksetzungen, Sprünge, veraltete Berichte und HA-Neustarts unterbrechen die Zählerbeobachtung.

Ein gemessener Gesamtverbrauch beweist keine Warmwasserentnahme. Die Vorratskarte kann bei hinreichender Beobachtung zwei bedingte Szenarien (gesamter beobachteter Verbrauch kalt bzw. warm) zeigen. Sie sind keine garantierten physikalischen Grenzen; nicht gemeldeter Verbrauch kann fehlen. Manuelle Entnahmebestätigungen bleiben möglich. Der Referenzvergleich zeigt außerdem auffällige automatische Abschaltleistungen und Prognosefehler nach Temperaturbereich.


## Kaltwasserverbrauch lernen

Aktiviere unter **Einstellungen → Geräte & Dienste → DODENA → Konfigurieren** das Kaltwasserlernen für den Gesamtwasserzähler. Die Erkennung braucht tatsächliche Messberichte, auch bei unverändertem Zählerstand. Der Zähler muss mindestens auf 1 l auflösen. Das mögliche Zeitfenster eines Verbrauchs einschließlich Meldeverzögerung darf höchstens 180 Sekunden betragen. Ein verzögert meldender Zähler mit Ablesungen alle fünf Minuten ist dafür in der Regel zu langsam. Häufigere Ablesungen und ein optionaler Volumenstromsensor verbessern die zeitliche Zuordnung.

| Verbraucher | Einrichtung |
|---|---|
| WC-Spülung | In **DODENA Warmwasservorrat** bei ruhigem Zähler **Lernen starten** und innerhalb von 90 Sekunden einmal spülen. Während des Versuchs andere Wasserentnahmen vermeiden. Für eine automatische Zuordnung braucht jede Spülmenge mindestens drei vergleichbare Beispiele. |
| Geschirrspüler | Den Home-Connect-Sensor **Betriebszustand** oder einen Programm-Binärsensor auswählen. Die Zuordnung nur bei bestätigtem Kaltwasseranschluss freigeben. |
| Waschmaschine | Den Ein/Aus-Binärsensor und den Leistungssensor in W oder kW auswählen. Die Zuordnung nur bei bestätigtem Kaltwasseranschluss freigeben. Die Leistungsschwelle startet bei 10 W. Unter der Schwelle kann der laufende Zyklus bis zu 15 Minuten in einer Ruhephase bleiben. |

Die Geräteprofile vergleichen Wassermenge, Zeitpunkt im Programm und Betriebs- beziehungsweise Leistungsphase. Bei verfügbaren Volumenstromdaten zählen auch beobachtete Durchflusswechsel und die Dauer eines erkennbaren Einzelverbrauchs. Eine automatische Zuordnung benötigt drei passende frühere Programme. Mehrere gleichzeitig aktive Geräte, Beobachtungslücken und mehrdeutige Verbräuche können die Zuordnung verhindern. Lernbeispiele werden pro Instanz und Eingangsquelle gespeichert.

Die Vorratskarte zeigt bei ausreichender Zählerabdeckung das zusätzliche **Modellszenario mit geschätztem Kaltwasser**. Es zieht nur den zugeordneten Teil des gemeldeten Gesamtverbrauchs ab. Die Schätzung kann bei gleichzeitiger Nutzung anderer Zapfstellen irren. Der Lernstatussensor zeigt Beispiele pro Verbraucher, die Gerätezustände und das Ergebnis der letzten ausgewerteten Entnahme.

Beim Profil Generic genügt für den Szenariostart eine aktuelle, tatsächlich abgelesene Displaytemperatur.
