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
    # All rows resolve through this device's entity registry.
    reserve=[('sensor','warmwasservorrat_status','Prognosequalität'),('sensor','warmwasservorrat_mitteltemperatur','Mittlere Speichertemperatur · geschätzt'),('sensor','warmwasservorrat_energie','Thermischer Inhalt · geschätzt')]+[('sensor',f'warmwasservorrat_{t}',f'Mischwasser bei {t} °C · geschätzt') for t in (35,38,40,45,50,55)]+[('sensor','warmwasservorrat_zieltemperatur','Duschtemperatur'),('sensor','warmwasservorrat_zielmenge','Mischwasser bei Duschtemperatur · geschätzt'),('sensor','warmwasservorrat_duschdauer','Duschdauer · geschätzt'),('sensor','warmwasservorrat_oben','Effektive Zone L3'),('sensor','warmwasservorrat_mitte','Effektive Zone L1'),('sensor','warmwasservorrat_unten','Effektive Zone L2')]
    reserve.extend([('sensor','water_meter_status','Wasserzähler · Datenqualität'),('sensor','warmwasservorrat_szenario_min','Modellszenario · alles Warmwasser'),('sensor','warmwasservorrat_szenario_max','Modellszenario · alles Kaltwasser')])
    reserve.extend([
        ('sensor', 'warmwasservorrat_szenario_cold_learning', 'Modellszenario · mit geschätztem Kaltwasser'),
        ('sensor', 'cold_water_status', 'Kaltwasser · Lernstatus'),
        ('button', 'learn_wc_flush', 'WC-Spülung lernen'),
    ])
    reserve_card=entities('Warmwasservorrat',reserve)
    fill=lookup('sensor','warmwasservorrat_fuellstand')
    if fill:
        gauge={'type':'gauge','entity':fill,'name':'Thermischer Speicherfüllstand · geschätzt','min':0,'max':100}
        conditional={'type':'conditional','conditions':[{'condition':'state','entity':fill,'state_not':['unknown','unavailable']}],'card':gauge}
        result['warmwasservorrat']={'type':'vertical-stack','cards':[conditional,reserve_card]}
    else:result['warmwasservorrat']=reserve_card
    config=[('number','reserve_setting_'+k,n) for k,n in [('cold','Kaltwasserzulauf'),('flow','Duschdurchfluss'),('target','Duschtemperatur'),('lead','Kaltvorlauf · Annahme'),('bucket','Entnahme je Schritt')]]
    if fields:
        config.extend(('number','reserve_setting_'+k,n) for k,n in [('zone_top','Gewicht L3'),('zone_middle','Gewicht L1'),('zone_bottom','Gewicht L2')])
        config.extend([('sensor','entnahme_durchfluss_gemessen','Gemessener Durchfluss'),('sensor','entnahme_durchfluss_vorschlag','Vorgeschlagene Einstellung'),('button','draw_use_flow','Gemessenen Durchfluss übernehmen'),('sensor','entnahme_kaltvorlauf_gelernt','Gelernter Kaltvorlauf'),('sensor','entnahme_lieferfaktor','Effektiver Lieferfaktor')])
    result['vorrat_einstellungen']=entities('Vorratsmodell · Einstellungen',config)
    if fields:
        from .extended_calibration import LABELS
        draw_rows=[('sensor','entnahme_status','Messreihe · Status'),('sensor','entnahme_liter','Entnommen'),('sensor','entnahme_schritte','Messschritte'),('sensor','entnahme_modell_status','Modellstatus'),('number','reserve_setting_target','Duschtemperatur'),('number','reserve_setting_bucket','Standardmenge'),('number','reserve_setting_cold','Kaltwasserzulauf')]
        draw_rows.extend(('number','draw_input_'+k,LABELS[k]) for k in fields)
        draw_rows.extend([('button','draw_start','1 · Ausgangsmessung speichern / Messreihe starten'),('button','draw_begin','2 · Eimerfüllung beginnen'),('button','draw_end','3 · Eimerfüllung beendet'),('number','draw_input_liters','Tatsächliche Liter'),('number','draw_input_bucket_temp','Durchmischte Eimertemperatur'),('button','draw_save','4 · Messschritt speichern'),('button','draw_correct','Letzten Messschritt korrigieren'),('button','draw_clear','Eingaben verwerfen'),('button','draw_finish','Messreihe abschließen'),('button','draw_abort','Messreihe abbrechen')])
        draw_rows.extend([('sensor','entnahme_letzte_menge','Letzte Messreihe · Gesamtmenge'),('sensor','entnahme_letzte_warmmenge','Letzte Reihe · Eimer mindestens Soll minus 1 K'),('sensor','entnahme_oberzone_status','Untersuchung Auslaufzone')])
        measurement_card=entities('Entnahmekalibrierung',draw_rows)
        draw_image=lookup('image','entnahmekennlinie')
        result['entnahmekalibrierung']={'type':'vertical-stack','cards':[measurement_card,{'type':'picture-entity','entity':draw_image,'show_state':False,'show_name':True}]} if draw_image else measurement_card
    telemetry=entities('Langzeit-Aufzeichnung',[('select','longterm_range','Zeitraum'),('switch','telemetry_enabled','Betriebsdaten aufzeichnen'),('number','telemetry_log_minutes','Intervall'),('number','telemetry_log_days','Aufbewahrung'),('sensor','datenaufzeichnung_status','Status'),('button','csv_export','CSV exportieren')])
    long_images=[]
    for key in ('langzeit_kalibrierung','langzeit_abkuehlraten','langzeit_schichtung') if fields else ('langzeit_kalibrierung',):
        e=lookup('image',key)
        if e:long_images.append({'type':'picture-entity','entity':e,'show_name':True,'show_state':False})
    if telemetry['entities'] or long_images:result['langzeit']={'type':'vertical-stack','cards':([telemetry] if telemetry['entities'] else [])+long_images}
    comparison=entities('Leistungskennlinie · Referenzvergleich',[('sensor','referenzvergleich_status','Modellvergleich'),('sensor','referenz_full_ref','A · bisherige Referenzen'),('sensor','referenz_reduced_ref','B · reduzierte Referenzen'),('sensor','referenz_no_ref','C · nur reale Messungen'),('sensor','referenz_ausreisser','Auffällige Heizendereferenzen')])
    comparison_image=lookup('image','referenzvergleich')
    if comparison_image:result['referenzvergleich']={'type':'vertical-stack','cards':([comparison] if comparison['entities'] else [])+[{'type':'picture-entity','entity':comparison_image,'show_name':True,'show_state':False}]}
    else:result['referenzvergleich']=comparison
    images=[]
    for key in ['kennlinie','abkuehlkennlinie','heizstabkennlinie']+(['interne_aufheizung','interne_abkuehlung','interne_abkuehlung_relativ'] if fields else []):
        entity=lookup('image',key)
        if entity:images.append({'type':'picture-entity','entity':entity,'show_state':False,'show_name':True})
    if images:result['kennlinien']={'type':'vertical-stack','cards':images}
    def populated(card):
        return bool(card.get('entity') or any(r.get('entity') for r in card.get('entities',[])) or
                    any(populated(child) for child in card.get('cards',[])) or
                    (card.get('card') and populated(card['card'])))
    return {k:v for k,v in result.items() if populated(v)}
