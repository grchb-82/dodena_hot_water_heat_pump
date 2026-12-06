"""Native Lovelace cards, resolved using this instance's registry only."""
from .calibration_card import build_card
from .const import PERIODS
from .presentation import MAINT_LABEL, PERIOD_LABEL


def cards(title,fields,lookup,maintenance_intervals,maintenance_events):
    def entities(label, specs):
        rows=[]
        for domain,key,name in specs:
            entity=lookup(domain,key)
            if entity:rows.append({'entity':entity,'name':name})
        return {'type':'entities','title':title+' · '+label,'show_header_toggle':False,'entities':rows}
    def sensors(label, specs):return entities(label,[('sensor',k,n) for k,n in specs])
    temp=[('temperatur_geschaetzt','Temperatur geschätzt'),('temperatur_unsicherheit','Modellabweichung ± K'),('temperatur_unsicherheit_status','Genauigkeit'),('zieltemperatur_effektiv','Zieltemperatur'),('restheizdauer','Restheizdauer geschätzt'),('prognose_status','Prognose')]
    result={
        'uebersicht':entities('Warmwasser',[('select','operation_mode','Betriebsart · virtuell')]+[('sensor',k,n) for k,n in temp+[('betriebszustand','Betriebszustand'),('leistung','Leistung'),('raumtemperatur','Raumtemperatur')]]),
        'modus':entities('Betriebsmodus',[('select','operation_mode','Betriebsart · virtuell'),('number','setting_target','Solltemperatur · Modell'),('sensor','betriebszustand','Betriebszustand')]),
        'temperatur':sensors('Temperatur',temp),
        'energie':sensors('Energie',[(f'verbrauch_{p}',PERIOD_LABEL[p]) for p in PERIODS]),
        'betriebsstatistik':sensors('Betriebsstatistik',[(f'{k}_laufzeit_tag',n) for k,n in [('waermepumpe','Wärmepumpe heute'),('heizstab','Heizstab heute'),('heizung','Heizung heute')]]+[('kompressorstarts_tag','Kompressorstarts heute'),('kompressorpause_dauer_tag','Kompressorpausen heute'),('betriebszyklus_status','Zyklus-Kontinuität')]),
        'kalibrierung':build_card(title,fields,lookup),
        'modellqualitaet':sensors('Modellqualität',[(k,n) for k,n in [('modell_status','Modellstatus'),('modell_temperaturabdeckung','Temperaturabdeckung'),('modell_mae','Validierungsfehler'),('vorhersage_mae','Beobachteter Fehler'),('temperatur_unsicherheit_status','Genauigkeit'),('modellvergleich_status','Experimenteller Modellvergleich'),('temperaturschichtung_status','Temperaturschichtung')]]+[(f'validierung_{k}',n) for k,n in [('wp','Wärmepumpe'),('abkuehlung','Abkühlung'),('heizstab','Heizstab'),('kombi','Kombibetrieb')]]),
        'wartung':sensors('Wartung',[(f'wartung_{k}_resttage',MAINT_LABEL.get(k,k)+' · Resttage') for k in maintenance_intervals]+[(f'wartung_{k}_datum',MAINT_LABEL.get(k,k)+' · zuletzt') for k in dict.fromkeys(list(maintenance_intervals)+list(maintenance_events))])}
    images=[]
    for key in ['kennlinie','abkuehlkennlinie','heizstabkennlinie']+(['interne_aufheizung','interne_abkuehlung','interne_abkuehlung_relativ'] if fields else []):
        entity=lookup('image',key)
        if entity:images.append({'type':'picture-entity','entity':entity,'show_state':False,'show_name':True})
    if images:result['kennlinien']={'type':'vertical-stack','cards':images}
    return {k:v for k,v in result.items() if any('entity' in r for r in v.get('entities',[])) or v.get('cards')}
