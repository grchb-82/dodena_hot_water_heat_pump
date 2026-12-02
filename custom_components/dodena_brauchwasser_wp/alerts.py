"""Human-readable persistent notifications; internal warning keys stay stable."""
from .const import MAINTENANCE
from .presentation import MAINT_LABEL

def warning_message(key,v,c,d,device_id=None):
    room=v.get('luftindikator',v.get('raumtemperatur')); power=v.get('leistung')
    temp=f'{room:.1f}'.replace('.',',')+' °C' if room is not None else 'unbekannt'
    p=f'{power:.0f} W' if power is not None else 'unbekannt'
    templates={
        'kuehl':('Warnung · Raumtemperatur niedrig',f'Lufttemperaturindikator: **{temp}** (Vorwarnung {c.get("air_warning",12):g} °C; Raumgrenze {c["cool"]:g} °C).  Die Effizienz kann bei kühler Ansaugluft sinken.'),
        'kalt':('Kritisch · Raumtemperatur niedrig',f'Lufttemperaturindikator: **{temp}**. Mindestens eine Temperaturgrenze ist verletzt (WP-Luftbereich {c.get("air_min",10):g}–{c.get("air_max",40):g} °C; kritische Raumgrenze {c["cold"]:g} °C). Bitte Ansaugluft und Betriebsbedingungen prüfen.'),
        'datenfehler':('Warnung · Messdaten fehlen','Mindestens ein benötigter Messwert fehlt oder ist ungültig. Bitte Leistung, Energie, Stromversorgung und Raumtemperatur prüfen.'),
        'strom_aus':('Kritisch · Stromversorgung unterbrochen','Die überwachte Steckdose ist ausgeschaltet. Die Wärmepumpe kann kein Warmwasser bereiten. Bitte Stromversorgung prüfen.'),
        'heizstab_warnung':('Hinweis · Heizstab aktiv',f'Der Heizstab läuft laut Leistungserkennung seit mindestens fünf Minuten. Aktuelle Leistung: **{p}**.'),
        'verbrauch_warnung':('Warnung · Tagesverbrauch erhöht',f'Der gemessene Tagesverbrauch liegt bei **{v.get("verbrauch_tag",0):.2f} kWh**. Grenzwert: {c["high_energy"]:g} kWh.'),
        'kompressorpause_warnung':('Warnung · Längere Kompressorpause',f'Der Kompressor ist seit rund {v.get("kompressorpause_aktuell",0):.0f} Minuten in einer möglichen Betriebspause. Die geschätzte Wassertemperatur liegt unter dem Sollwert. Leistung: **{p}**, Raum: **{temp}**. Abtauung oder Schutzpause sind möglich; bitte Display und Luftwege prüfen.'),
        'laufzeit_warnung':('Warnung · Lange Heizphase',f'Die Heizphase dauert bereits **{v.get("heizphase_min",0)/60:.1f} h**. Grenzwert: {c["long_run"]:g} h.'),
    }
    if key=='wartung_faellig':
        title='Wartung fällig'; lines=[]
        for k in dict.fromkeys([*MAINTENANCE,*[x.removeprefix('wartung_').removesuffix('_faellig') for x in v if x.startswith('wartung_') and x.endswith('_faellig') and x!='wartung_faellig']]):
            if v.get(f'wartung_{k}_faellig'):
                last=v.get(f'wartung_{k}_datum') or 'unbekannt'; remaining=v.get(f'wartung_{k}_resttage')
                detail=f'{abs(remaining)} Tage überfällig' if remaining is not None and remaining<0 else 'heute fällig' if remaining==0 else 'Datum unbekannt'
                lines.append(f'- **{MAINT_LABEL.get(k,k)}** — zuletzt {last}, {detail}')
        text='Folgende Arbeiten sind fällig:\n\n'+'\n'.join(lines)+'\n\nBitte nur tatsächlich erledigte Arbeiten bestätigen. Die Erinnerung kann über die Geräteansicht für 24 Stunden zurückgestellt werden.'
    else:title,text=templates[key]
    if device_id:text+=f'\n\n[Geräteansicht öffnen](/config/devices/device/{device_id})'
    return 'Warmwasser · '+title,text
