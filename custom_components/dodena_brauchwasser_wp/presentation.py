"""Presentation labels only; internal keys remain stable."""
PERIOD_LABEL = {'tag':'heute','woche':'Woche','monat':'Monat','jahr':'Jahr'}
MODE_LABEL = {'waermepumpe':'Wärmepumpe','heizstab':'Heizstab','kombiniert':'Kombibetrieb','sonstige':'Sonstige','heizung':'Heizbetrieb'}
MAINT_LABEL = {'verdampfer':'Verdampferreinigung','anode':'Anodenwechsel','luftwege':'Luftwege','kondensat':'Kondensatablauf','sicherheitsventil':'Sicherheitsventil','legionellenkontrolle':'Legionellenschutzkontrolle','sichtkontrolle':'Sicht- und Dichtheitskontrolle'}
MAINT_LABEL.update(entkalkung='Entkalkung / Ablagerungen',flanschdichtung='Flanschdichtung erneuert',speicherspuelung='Speicherspülung')
WARN_LABEL = {'kalt':('Raumtemperatur kritisch','thermometer-alert'),'kuehl':('Raumtemperatur niedrig','thermometer-low'),'datenfehler':('Messdatenfehler','database-alert'),'strom_aus':('Stromversorgung unterbrochen','power-plug-off'),'heizstab_warnung':('Heizstab läuft länger','heating-coil'),'verbrauch_warnung':('Verbrauchsgrenze überschritten','chart-line'),'laufzeit_warnung':('Heizdauer überschritten','timer-alert'),'wartung_faellig':('Wartungsbedarf','wrench')}

WARN_LABEL['kompressorpause_warnung']=('Kompressorpause dauert länger','timer-alert-outline')
