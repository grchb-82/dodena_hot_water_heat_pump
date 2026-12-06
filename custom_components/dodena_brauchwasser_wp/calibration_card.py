"""Build a native Lovelace entities card for the current config entry."""
import json
import os
import tempfile
from pathlib import Path
from .extended_calibration import LABELS


def build_card(title, fields, lookup):
    rows=[]
    def add(domain,key,label):
        entity=lookup(domain,key)
        if entity:rows.append({'entity':entity,'name':label})
    def section(label):rows.append({'type':'section','label':label})
    add('select','operation_mode','Betriebsart · virtuell')
    add('switch','manual_no_draw','Seit letzter Messung keine WW-Entnahme')
    add('sensor','temperatur_geschaetzt','Geschätzte Wassertemperatur')
    section('Messanfragen')
    add('switch','push_heating','Aufheizung')
    add('number','calibration_interval_heating','Intervall Aufheizen (min)')
    add('switch','push_cooling','Abkühlung')
    add('number','calibration_interval_cooling','Intervall Abkühlen (min)')
    add('button','messanfrage','Temperaturmessung anfordern')
    section('Manuelle Messung')
    if fields:
        for field in fields:add('number','calibration_number_'+field,LABELS[field]+' (°C)')
        add('button','extended_save','Kalibrierungsmessung speichern')
        add('button','extended_clear','Eingaben verwerfen')
    else:
        add('number','manual_temperature','Wassertemperatur (°C)')
        add('button','messung_speichern','Manuelle Wassertemperatur speichern')
    add('button','confirm_last_no_draw','Letzte Messung · keine WW-Entnahme bestätigen')
    add('sensor','kalibrierung_lernstatus','Letzte Messung · Lernstatus')
    section('Validierung')
    add('sensor','modell_temperaturabdeckung','Temperaturabdeckung')
    for key,label in (('wp','Aufheizkennlinie'),('abkuehlung','Abkühlkennlinie'),('heizstab','Heizstabmodell'),('kombi','Kombimodell')):
        add('sensor','validierung_'+key,label)
    return {'type':'entities','title':title+' · Kalibrierung','show_header_toggle':False,'entities':rows}


def write_card(path,card):
    # JSON is a valid YAML 1.2 document; use quoted keys and values safely.
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=Path(path).parent,delete=False) as f:
            tmp=f.name;json.dump(card,f,ensure_ascii=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(tmp,path);tmp=None
    finally:
        if tmp is not None:os.unlink(tmp)
