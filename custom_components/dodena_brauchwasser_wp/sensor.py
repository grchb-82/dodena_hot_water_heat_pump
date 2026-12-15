from homeassistant.helpers.entity import EntityCategory
from .presentation import PERIOD_LABEL,MODE_LABEL,MAINT_LABEL
from homeassistant.components.sensor import SensorEntity,SensorDeviceClass,SensorStateClass
from .entity import Base
from .const import DOMAIN,PERIODS,MODES,MAINTENANCE
class Sensor(Base,SensorEntity):
    def __init__(self,core,key,name,icon,unit=None,device=None,state=None):
        super().__init__(core,key,name,icon); self._attr_native_unit_of_measurement=unit; self._attr_device_class=device; self._attr_state_class=state
        if key in ('temperatur_geschaetzt','temperatur_unsicherheit'):self._attr_suggested_display_precision=1
        if '_laufzeit_' in key: self._attr_suggested_display_precision=1
        if key.startswith('warmwasservorrat_') and unit=='L':self._attr_suggested_display_precision=0
        if key not in ('temperatur_geschaetzt','betriebszustand','solltemperatur','leistung','raumtemperatur','restheizdauer','restenergie','temperatur_unsicherheit','temperatur_unsicherheit_status','zieltemperatur_effektiv','stromversorgung'):
            self._attr_entity_category=EntityCategory.DIAGNOSTIC
    @property
    def native_value(self):return self.core.values.get(self.key)
    @property
    def extra_state_attributes(self):
        if self.key=='warmwasservorrat_status':
            state=self.core.db.data.get('reserve_profiles',{}).get(self.core.config['profile'],{})
            return {'prognose':self.core.reserve_values,'kalibrierung':state.get('model',{}),'hinweis':'Effektive Zonen L3/L1/L2, geometrische Zuordnung unbestätigt; ideale Entnahme ohne weitere Heizenergie. Keine garantierte Wassermenge.'}
        if self.key=='entnahme_status':
            state=self.core.db.data.get('reserve_profiles',{}).get(self.core.config['profile'],{});active=state.get('active') or {}
            from .draw_guidance import guide
            from .draw_analysis import summary
            return {'messreihe':active.get('id'),'phase':active.get('phase'),'neustarts':active.get('restarts',0),'luecke':active.get('gap'),'csv_fehler':state.get('export_error') or self.core.db.data.get('draw_export_error'),
                    'ablauf':guide(state,self.core.current['ts']), 'letzte_messreihe':summary(state)}
        if self.key in ('entnahme_modell_status','entnahme_oberzone_status'):
            from .draw_analysis import summary
            state=self.core.db.data.get('reserve_profiles',{}).get(self.core.config['profile'],{})
            return summary(state)
        if self.key=='referenzvergleich_status':
            report=self.core.db.data.get('reference_comparison_report',{})
            return {'validierung':report.get('validation',{}),'varianten':{k:{j:v for j,v in m.items() if j!='model'} for k,m in report.get('variants',{}).items()},'hinweis':'Parallelvergleich, keine automatische Aktivierung.'}
        if self.key=='betriebszyklus_status':
            return {'zyklus':self.core.physical_cycle,'beobachtungsluecken':self.core.db.data.get('cycle_observation_events',[])[-10:],'lernsegment':self.core.cooling.session,'hinweis':'Physischer Zyklus plausibel, Lernsegment separat.'}
        if self.key=='modellvergleich_status':
            d=self.core.db.data; report=d.get('comparison_report',{})
            return {'vergleich':report.get('prospective_comparison',{}),'energie_gegen_leistung':report.get('paired_energy_power',{}),'automatische_referenzen':report.get('references',{}),'kandidaten':d.get('comparison_models',{}),'modellwechsel':d.get('model_switches',[])[-20:],'historische_modelltypen':report.get('historical_model_types',{}),'hinweis':'Experimentell, nicht für die aktive Temperaturschätzung verwendet.'}
        if self.key=='temperaturschichtung_status':
            fields=self.core.db.data.get('internal_models',{}).get('fields',{})
            rates={k:fields.get(k,{}).get('cooling',{}).get('rate_k_h') for k in ('L1','L2','L3')}
            ratios={f'{a}/{b}':round(rates[a]/rates[b],3) for a,b in (('L2','L1'),('L2','L3'),('L1','L3')) if rates[a] is not None and rates[b] is not None and rates[b]>0}
            return {'nach_betriebszustand':self.core.db.data.get('comparison_report',{}).get('stratification',{}),'abkuehlraten_k_h':rates,'raten_verhaeltnisse':ratios,'hinweis':'Lokale Temperaturdifferenzen, kein tankweiter Energieinhalt.'}
        if self.key=='heizphase_min':
            return {'zyklus':self.core.physical_cycle,'hinweis':'Verstrichene Zeit des plausiblen Heizzyklus; beobachtete Sekunden separat.'}
        if self.key in ('heizzyklus_letzte_energie','heizzyklus_letzte_dauer','heizzyklus_letzter_heizstabanteil'):
            history=self.core.db.data.get('observed_cycles',[]); last=history[-1] if history else {}
            return {'beobachtungsluecke':bool(last.get('observation_gap')),'hinweis':'Nur beobachtete Abschnitte, bei Lücke unvollständiger Zyklus.'}
        if self.key=='temperatur_geschaetzt':
            return {'unsicherheit_k':self.core.values.get('temperatur_unsicherheit'),'unsicherheit_status':self.core.values.get('temperatur_unsicherheit_status')}
        if self.key=='interne_luftanalyse':
            return {'nach_betriebszustand':self.core.db.data.get('internal_models',{}).get('air',{}),'hinweis':'Rohwerte und zeitlich stabile Paare getrennt; keine automatische Vereisungsdiagnose.'}
        if self.key=='kalibrierung_lernstatus':
            from .profile_loader import scoped
            rows=scoped(self.core.db.data['rows'],self.core.config['profile'])
            return {'letzte_messung':self.core.calibration_report.get(rows[-1]['time']) if rows else None,'letzte_sitzungsabbrueche':self.core.db.data.get('cooling_session_ends',[])[-10:],'hinweis':'Ende eines beobachteten Lernsegments, nicht zwingend Ende des physischen Zyklus.'}
        if self.key=='messung_korrekturen':
            return {'letzte':self.core.db.data.get('measurement_corrections',[])[-1:]}
        if self.key.startswith('intern_') and self.key.endswith(('_aufheizung','_abkuehlung')):
            _,field,kind=self.key.split('_'); model=self.core.db.data.get('internal_models',{}).get('fields',{}).get(field,{}).get('heating' if kind=='aufheizung' else 'cooling',{})
            return {k:v for k,v in model.items() if k not in ('points','intervals')}
        if self.key=='csv_status':
            from .instances import paths
            source,destination=paths(self.core.entry)
            return {'import_file':source,'export_file':destination}
        if self.key=='umgebung_status':
            from .environment import comparison
            return comparison(self.core.db.data)
        if self.key=='temperatur_vertrauen':return {'unsicherheit':self.core.values.get('modell_unsicherheit'),'hinweis':'Qualitative Schätzung, kein statistisches Konfidenzintervall.'}
        if self.key=='vorhersage_mae':
            from .quality import errors
            from .profile_loader import scoped
            rows=scoped(self.core.db.data['rows'],self.core.config['profile'])
            return {'differenzierte_fehler':self.core.db.data.get('comparison_report',{}).get('errors',{}),'nach_betriebszustand':{mode:errors([r for r in rows if r.get('mode')==mode]) for mode in ('Waermepumpe','Heizstab','Kombibetrieb','Standby')},'seit_0_1_9':errors([r for r in rows if r.get('estimate_version') in ('0.1.9','0.1.10','0.1.11','0.1.12','0.1.13','0.1.14','0.1.15','0.1.16','0.1.17','0.1.18','0.1.19','0.1.20')]),'v0_1_10':errors([r for r in rows if r.get('estimate_version')=='0.1.10']),'v0_1_11':errors([r for r in rows if r.get('estimate_version')=='0.1.11']),'v0_1_12':errors([r for r in rows if r.get('estimate_version')=='0.1.12']),'v0_1_13':errors([r for r in rows if r.get('estimate_version')=='0.1.13'])}
        if self.key == 'cold_water_status':
            return self.core.cold_water.metadata()
        if self.key in ('warmwasservorrat_szenario_min', 'warmwasservorrat_szenario_max', 'warmwasservorrat_szenario_cold_learning'):
            return {'abdeckung':self.core.reserve_values.get('water_meter_scenario_info'),'hinweis':'Bedingtes Modellszenario, kein gemessener Warmwasseranteil und keine garantierte Grenze.'}
        if self.key=='water_meter_status':
            return {**self.core.water_meter.metadata(),'hinweis':'Gesamtverbrauch, kein gemessener Warmwasseranteil; frische Berichte sind Voraussetzung.'}
        if self.key=='referenz_ausreisser':
            from .reference_quality import review
            from .profile_loader import scoped
            return {'auffaellig':review(scoped(self.core.db.data.get('references',[]),self.core.config['profile']))}
        if self.key=='modell_temperaturabdeckung':
            from .coverage import temperature_coverage
            from .profile_loader import scoped
            from .quality import training_rows
            c=self.core; return temperature_coverage(training_rows(c.db.data,scoped(c.db.data['rows'],c.config['profile'])),min(c.config['target'],c.config['wp_limit']))
        if self.key in ('modell_typ','modell_fit_referenzgewicht'):
            from .learning import provisional_details
            from .profile_loader import scoped
            from .quality import training_rows
            active,early=provisional_details(training_rows(self.core.db.data,scoped(self.core.db.data['rows'],self.core.config['profile'])),scoped(self.core.db.data.get('references',[]),self.core.config['profile']),self.core.config['target']) if not self.core.model else (self.core.model,[])
            fit_info={k:active.get(k) for k in ('fit_reference_groups','fit_reference_weight','fit_manual_weight','fit_reference_inputs','fit_point_weights')}
            points=fit_info.get('fit_point_weights')
            if points is not None:
                fit_info['fit_point_weights_count']=len(points);fit_info['fit_point_weights']=points[-50:]
                fit_info['fit_point_weights_truncated']=len(points)>50
                fit_info['fit_weight_unit']=active.get('fit_weight_unit','regression_weight')
            if self.key=='modell_fit_referenzgewicht':return {**fit_info,'hinweis':'Eingangsgewicht und tatsächlich verwendete Einzelgewichte im Fit; ältere Modelle ggf. ohne Metadaten.'}
            return {'fit':fit_info,'auswahlregel':'Validierung nach Zyklus-Holdout und Temperaturbereichen' if self.core.model else 'Temperaturbereichsgewichteter Vergleich mit Komplexitätsaufschlag; nicht allein Fit-MAE','koeffizienten':{k:v for k,v in active.items() if k in ('a','b','q','c','p_ref','room_ref','knots','derivatives','kink','slope_after','shape','shape_k','shape_span','amplitude')}, 'validierungsfehler_nach_temperatur':active.get('validation_band_errors'),'vergleich':[{k:v for k,v in x.items() if k!='model'} for x in (self.core.db.data.get('model_report',[]) if self.core.model else early)], 'manuelle_referenzpunkte':self.core.values.get('modell_referenzpunkte_manuell'), 'modellgeeignete_messungen':self.core.values.get('messungen_gueltig'), 'automatische_referenzpunkte':self.core.values.get('modell_referenzpunkte')}
        if self.key=='waermeverlust_koeffizient':
            m=self.core.db.data.get('loss_model',{})
            return {'status':m.get('status','Annahme'), 'intervalle':m.get('count',0),'abkuehlphasen':m.get('cycles',0),'hinweis':'Thermischer Wärmeverlust, nicht Stromaufnahme'}
        if self.key=='naechster_heizbeginn':return {'annahme':'Keine Warmwasserentnahme; angenommene Schalthysterese'}
        if self.key.startswith('wartung_'):
            task=self.key.removeprefix('wartung_').rsplit('_',1)[0]
            if task in self.core.maintenance_intervals:
                return {'datumsgenauigkeit': 'Monat' if task in self.core.db.data.get('maintenance_month_only',{}) else 'Tag', 'wartungsintervall_tage':self.core.maintenance_intervals[task], 'wartungsdatum_bekannt':self.core.values.get(f'wartung_{task}_datum') is not None}
        return None
    @property
    def available(self):return self.native_value is not None
async def async_setup_entry(hass,entry,async_add_entities):
    from .entity_visibility import retire
    retire(hass,entry,'sensor',('raumtemperatur_oben','raumtemperatur_differenz','diff_L4_upper'))
    c=hass.data[DOMAIN][entry.entry_id]; result=[]
    def add(k,n,i,u=None,d=None,s=None):result.append(Sensor(c,k,n,'mdi:'+i,u,d,s))
    add('temperatur_geschaetzt','Aktuelle Wassertemperatur (geschätzt)','thermometer','°C',SensorDeviceClass.TEMPERATURE,SensorStateClass.MEASUREMENT)
    add('modell_temperaturabdeckung','Kalibrierung · Temperaturabdeckung','chart-box-outline')
    for k,n in [('betriebszustand','Betriebszustand'),('stromversorgung','Stromversorgung'),('modell_status','Modellstatus')]:add(k,n,'information-outline')
    add('leistung','Leistung','flash','W',SensorDeviceClass.POWER,SensorStateClass.MEASUREMENT)
    for k,n in [('raumtemperatur','Raumtemperatur'),('solltemperatur','Solltemperatur'),('temperatur_letzte','Letzte gemessene Wassertemperatur')]:add(k,n,'thermometer','°C',SensorDeviceClass.TEMPERATURE,SensorStateClass.MEASUREMENT)
    add('modell_mae','Mittlerer absoluter Validierungsfehler','chart-line','°C')
    for k,n in [('messungen','Messungen gesamt'),('messungen_gueltig','Modellgeeignete Messungen')]:add(k,n,'counter')
    add('temperatur_unsicherheit','Temperatur · geschätzte Modellabweichung','plus-minus','K')
    add('temperatur_unsicherheit_status','Temperatur · Genauigkeitsstatus','information-outline')
    add('modell_unsicherheit','Schätzunsicherheit','information-outline')
    add('betriebszyklus_status','Betriebszyklus · Kontinuität','timer-sync-outline')
    add('modellvergleich_status','Modellvergleich · experimentell','chart-line')
    add('temperaturschichtung_status','Temperaturschichtung · Analyse','thermometer-lines')
    add('kalibrierung_lernstatus','Letzte Kalibrierung · Lernstatus','clipboard-check-outline')
    add('messanfrage_letzte','Letzte Messanfrage','clock-outline'); add('messung_letzte','Letzte Temperatureingabe','clock-outline')
    add('waermeverlust_koeffizient','Geschätzter Wärmeverlustkoeffizient','thermometer-minus','W/K',None,SensorStateClass.MEASUREMENT)
    add('waermeverlust_leistung','Geschätzter Wärmeverlust','heat-wave','W',SensorDeviceClass.POWER,SensorStateClass.MEASUREMENT)
    add('abkuehlrate','Geschätzte Abkühlrate','thermometer-chevron-down','°C/h',None,SensorStateClass.MEASUREMENT)
    add('naechster_heizbeginn','Zeit bis nächstem Heizbeginn (geschätzt)','timer-outline','h')
    add('schalthysterese_gelernt','Erlernte Schalthysterese','thermometer-lines','K')
    add('schalthysterese','Schalthysterese','thermometer-lines','K')
    add('einschalttemperatur','Vermutete Einschalttemperatur','thermometer','°C',SensorDeviceClass.TEMPERATURE)
    add('schalthysterese_status','Schalthysterese · Status','information-outline')
    add('abkuehlmodell_status','Abkühlmodell · Status','information-outline')
    add('abkuehlintervalle','Geeignete Abkühlintervalle','counter')
    add('messungen_abkuehlung','Messungen · Abkühlphase','counter')
    add('messungen_heizung','Messungen · Heizphase','counter')
    add('modell_typ','Aktiver Modelltyp','chart-line')
    add('modell_max_fehler','Maximaler Validierungsfehler','chart-line','°C')
    add('modell_r2','Bestimmtheitsmaß R²','chart-line')
    add('modell_kalibrierbereich','Kalibrierungsbereich · Modellgrenzen','chart-line')
    add('modell_messbereich_manuell','Kalibrierungsbereich · reale Messungen','chart-line')
    add('modell_referenzbereich','Kalibrierungsbereich · inklusive Referenzen','chart-line')
    add('modell_fitbereich','Kalibrierungsbereich · Fit-Stützbereich','chart-line')
    add('modell_referenzpunkte_aktiv','Automatische Referenzen · aktuelles Profil','counter')
    add('modell_fit_referenzgewicht','Automatische Referenzen · wirksames Eingangsgewicht','scale-balance')
    add('modell_referenzpunkte','Automatische Referenzpunkte','counter')
    add('modell_referenzpunkte_manuell','Tatsächliche Referenzmessungen','counter')
    add('csv_status','Kalibrierungs-CSV · Status','database-check')
    add('kompressorunterbrechungen_tag','Kompressorunterbrechungen · heute','counter')
    add('kompressorunterbrechungen_gesamt','Kompressorunterbrechungen · gesamt','counter')
    add('kompressorpause_dauer_tag','Kompressorpausen · Dauer heute','timer-outline','min')
    add('kompressorpause_dauer_gesamt','Kompressorpausen · Dauer gesamt','timer-outline','min')
    add('kompressorpause_aktuell','Aktuelle Kompressorpause','timer-pause-outline','min')
    add('kompressorpause_letzte','Letzte Kompressorpause','clock-outline')
    add('kompressor_laufzeitanteil','Kompressorlaufzeitanteil · heute','percent','%')
    add('kompressor_stabil_min','Kompressor · aktuelle zusammenhängende Laufzeit','timer','min')
    add('heizphase_min','Aktuelle Heizphase','timer','min')
    for b in MODES:add(f'energie_{b}',f'{MODE_LABEL[b]} · Energie gesamt (geschätzt)','lightning-bolt','kWh',SensorDeviceClass.ENERGY,SensorStateClass.TOTAL_INCREASING)
    for p in PERIODS:
        add(f'verbrauch_{p}',f'Gesamtverbrauch · {PERIOD_LABEL[p]}','lightning-bolt','kWh',SensorDeviceClass.ENERGY,SensorStateClass.TOTAL_INCREASING)
        for b in MODES:add(f'verbrauch_{b}_{p}',f'{MODE_LABEL[b]} · Verbrauch {PERIOD_LABEL[p]} (geschätzt)','lightning-bolt','kWh',SensorDeviceClass.ENERGY,SensorStateClass.TOTAL_INCREASING)
        for b in ('waermepumpe','heizstab','heizung'):add(f'{b}_laufzeit_{p}',f'{MODE_LABEL[b]} · Laufzeit {PERIOD_LABEL[p]}','timer','h')
        add(f'heizung_zyklen_{p}',f'Heizzyklen · {PERIOD_LABEL[p]}','counter')
    for k in c.maintenance_intervals:
        add(f'wartung_{k}_datum',f'{MAINT_LABEL.get(k,k)} · zuletzt','calendar-check');add(f'wartung_{k}_resttage',f'{MAINT_LABEL.get(k,k)} · Resttage','calendar-clock','d')
    for k in c.maintenance_events:add(f'wartung_{k}_datum',f'{MAINT_LABEL.get(k,k)} · zuletzt','calendar-check')
    for k,n,u in [('zieltemperatur_effektiv','Effektive Zieltemperatur','°C'),('leistung_wp','Wärmepumpe · Leistungsanteil','W'),('leistung_heizstab','Heizstab · Leistungsanteil','W'),('heizstab_leistung_gelernt','Heizstableistung gelernt','W'),('cop_geschaetzt','COP geschätzt',None),('cop_status','COP · Status',None),('restheizdauer','Restheizdauer geschätzt','h'),('restenergie','Restenergie geschätzt','kWh'),('lernphase_geraet','Gerät · mögliche Lernphase',None),('geraeteprofil','Geräteprofil',None),('messungen_heizstab','Messungen · Heizstab',None),('messungen_kombi','Messungen · Kombibetrieb',None),('messungen_erweitert','Messungen · erweitert',None)]:add(k,n,'information-outline',u)
    for source,label in [('wp','Wärmepumpe'),('heizstab','Heizstab')]:
        add('energie_'+source+'_anteil',label+' · Energieanteil seit 0.1.7','lightning-bolt','kWh',SensorDeviceClass.ENERGY,SensorStateClass.TOTAL_INCREASING)
        for period in PERIODS:add('energie_'+source+'_anteil_'+period,label+' · Energieanteil '+PERIOD_LABEL[period],'lightning-bolt','kWh',SensorDeviceClass.ENERGY,SensorStateClass.TOTAL_INCREASING)
    for k,n,u in [('programm_naechstes','Nächstes Zeitprogramm',None),('programm_restzeit','Zeit bis Bereitstellung','h'),('schutzmodus','Möglicher Schutzbetrieb',None),('boost_status','Betriebsart · Herkunft',None),('time_w_rest','TIME_W · rechnerische Restzeit','h'),('modell_kombi_status','Kombikennlinie · Status',None),('messungen_kombi_geeignet','Messungen · Kombi geeignet',None),('heizstab_kalibrierfaktor','Heizstab · thermischer Modellfaktor',None),('restheizdauer_wp','Restlaufzeit Wärmepumpe geschätzt','h'),('restheizdauer_heizstab','Restlaufzeit Heizstab geschätzt','h'),('restenergie_wp','Restenergie Wärmepumpe geschätzt','kWh'),('restenergie_heizstab','Restenergie Heizstab geschätzt','kWh'),('prognose_status','Prognose · Szenario',None),('temperaturgrenze_status','Temperaturgrenze · Plausibilität',None),('ansaugluftbereich_status','Ansaugluftbereich · Raumtemperaturindikator',None)]:add(k,n,'information-outline',u)
    for k,n,u in [('kompressorstarts_tag','Kompressorstarts · heute',None),('kompressorstarts_gesamt','Kompressorstarts · gesamt',None),('heizzyklus_letzte_energie','Letzter vollständiger Heizzyklus · Energie','kWh'),('heizzyklus_letzte_dauer','Letzter vollständiger Heizzyklus · Dauer','h'),('heizzyklus_letzter_heizstabanteil','Letzter Heizzyklus · Heizstabanteil','%'),('effizienzvergleich','COP-Änderung seit Wartung (geschätzt)','%'),('effizienzvergleich_status','Effizienzvergleich · Status',None)]:add(k,n,'chart-line',u)
    if c.profile.get('fault_codes'):
        for k,n in [('fehlercode','Fehlercode gemeldet'),('fehlerbeschreibung','Fehlerbeschreibung'),('fehler_empfehlung','Fehler · Empfehlung')]:add(k,n,'alert-circle-outline')
    add('messung_korrekturen','Kalibrierung · nachträgliche Bestätigungen','check-circle-outline')
    if c.profile['calibration_fields']:
        add('interne_luftanalyse','Interne Luft- und Fühlerdifferenzen','thermometer-lines')
        for field in ('display','L1','L2','L3'):
            for kind,label in (('aufheizung','Aufheizung'),('abkuehlung','Abkühlung')):
                add(f'intern_{field}_{kind}',f'{field} · {label} (parallel)','chart-line')
        from .extended_calibration import LABELS
        for field in c.profile['calibration_fields']:add('letzte_'+field,'Letzte Kalibrierung · '+LABELS[field],'thermometer','°C',SensorDeviceClass.TEMPERATURE)
        for k,n in [('diff_L1','L1 minus Display'),('diff_L2','L2 minus Display'),('diff_L3','L3 minus Display'),('diff_L4','L4 minus Raumtemperatur'),('verdampfer_differenz','L4 minus L5')]:add(k,n,'thermometer-lines','K')
        for k in ('L6','L7'):add('intern_'+k,'Interner Geräteparameter '+k+' (manuell)', 'counter')
    for k,n,u in [("vorhersage_anzahl","Vorhersagefehler · Messungen",None),("vorhersage_mae","Vorhersagefehler · Mittel","°C"),("vorhersage_median","Vorhersagefehler · Median","°C"),("vorhersage_max","Vorhersagefehler · Maximum","°C"),("temperatur_vertrauen","Temperatur · Vertrauenswürdigkeit",None),("luftfeuchtigkeit","Luftfeuchtigkeit","%"),("luftindikator","Ansaugluft · Raumindikator","°C"),("umgebung_status","Umgebungsbedingungen",None),("umgebung_kalt_h","Betrieb bei niedriger Lufttemperatur","h"),("umgebung_ausserhalb_h","Betrieb außerhalb Luftbereich","h")]:add(k,n,"information-outline",u)
    for k,n in [("validierung_wp","Validierung Wärmepumpe"),("validierung_abkuehlung","Validierung Abkühlung"),("validierung_heizstab","Validierung Heizstab"),("validierung_kombi","Validierung Kombibetrieb")]:add(k,n,"check-decagram-outline")
    add("heizstab_ersatzbetrieb","Heizstab · möglicher temperaturbedingter Ersatzbetrieb","information-outline")
    from .reserve_model import TARGETS
    for t in TARGETS:add(f'warmwasservorrat_{t}',f'Mischwasser bei {t} °C · geschätzt','water','L')
    for key,label,icon,unit in (
        ('warmwasservorrat_status','Warmwasservorrat · Qualität','information-outline',None),
        ('warmwasservorrat_energie','Thermischer Speicherinhalt · geschätzt','lightning-bolt','kWh'),
        ('warmwasservorrat_fuellstand','Thermischer Speicherfüllstand · geschätzt','water-percent','%'),
        ('warmwasservorrat_mitteltemperatur','Mittlere Speichertemperatur · geschätzt','thermometer','°C'),
        ('warmwasservorrat_duschdauer','Duschdauer · geschätzt','shower-head','min'),
        ('warmwasservorrat_zielmenge','Mischwasser bei eingestellter Temperatur · geschätzt','water','L'),
        ('warmwasservorrat_zieltemperatur','Eingestellte Mischwassertemperatur','thermometer','°C'),
        ('warmwasservorrat_oben','Effektive Zone L3 · geschätzt','thermometer','°C'),
        ('warmwasservorrat_mitte','Effektive Zone L1 · geschätzt','thermometer','°C'),
        ('warmwasservorrat_unten','Effektive Zone L2 · geschätzt','thermometer','°C'),
        ('datenaufzeichnung_status','Datenaufzeichnung · Status','database-check',None),
        ('referenzvergleich_status','Referenzvergleich · Status','chart-line',None),
        ('referenz_full_ref','Kennlinie A · volle Referenzen','chart-line','°C'),
        ('referenz_reduced_ref','Kennlinie B · reduzierte Referenzen','chart-line','°C'),
        ('referenz_no_ref','Kennlinie C · nur reale Messungen','chart-line','°C')):add(key,label,icon,unit)
    if c.profile['calibration_fields']:
        for key,label,unit in (('entnahme_status','Entnahme · Messreihe',None),('entnahme_liter','Entnahme · Gesamtmenge','L'),('entnahme_schritte','Entnahme · Messschritte',None),('entnahme_messreihen','Entnahme · gespeicherte Messreihen',None),('entnahme_letzte_temperatur','Entnahme · letzte Eimertemperatur','°C'),('entnahme_modell_status','Entnahme · Modellstatus',None),
            ('entnahme_letzte_menge','Entnahme · letzte abgeschlossene Gesamtmenge','L'),
            ('entnahme_letzte_warmmenge','Entnahme · letzte Menge bei mindestens Soll minus 1 K','L'),
            ('entnahme_durchfluss_gemessen','Entnahme · gemessener Durchfluss','l/min'),
            ('entnahme_durchfluss_vorschlag','Entnahme · empfohlene Durchflusseinstellung','l/min'),
            ('entnahme_kaltvorlauf_gelernt','Entnahme · gelernter Kaltvorlauf','L'),
            ('entnahme_lieferfaktor','Entnahme · effektiver Lieferfaktor',None),
            ('entnahme_oberzone_status','Entnahme · virtuelle Auslaufzone (Untersuchung)',None)):add(key,label,'water-check',unit)
    add('referenz_ausreisser','Automatische Heizendereferenzen · auffällige Leistung','chart-line')
    if c.config.get('water_meter') or c.config.get('water_flow'):
        for key,label,unit in [('water_meter_status','Wasserzähler · Datenqualität',None),('water_meter_total_l','Gesamtwasser · Zählerstand','L'),('water_consumption_delta_l','Gesamtwasser · letzter Bericht','L'),('water_flow_l_min','Gesamtwasser · Volumenstrom','L/min'),('water_meter_age_s','Wasserzähler · Berichts-Alter','s'),('hot_water_draw_max_l','Mögliche Warmwasserentnahme · letzter Bericht','L'),('warmwasservorrat_szenario_min','Mischwasser · Szenario alles Warmwasser','L'),('warmwasservorrat_szenario_max','Mischwasser · Szenario alles Kaltwasser','L')]:add(key,label,'water',unit)
    if c.cold_water.enabled:
        add('cold_water_status', 'Kaltwasser · Lernstatus', 'toilet')
        add('warmwasservorrat_szenario_cold_learning', 'Mischwasser · mit geschätztem Kaltwasser', 'water', 'L')
    async_add_entities(result)
