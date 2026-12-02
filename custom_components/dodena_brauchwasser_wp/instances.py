"""Per-entry identity and collision checks; legacy CSV stays with its original entry."""
from .const import DOMAIN

def name(entry):
    return str(getattr(entry,'options',{}).get('device_name') or getattr(entry,'data',{}).get('device_name') or 'DODENA Brauchwasser WP')

def paths(entry):
    if not getattr(entry,'data',{}).get('isolated_csv'):
        return 'warmwasser_kalibrierung.csv','warmwasser_kalibrierung_dodena.csv'
    suffix=entry.entry_id
    return f'warmwasser_kalibrierung_{suffix}.csv',f'warmwasser_kalibrierung_dodena_{suffix}.csv'

def conflict(entries, candidate, exclude=None, check_tags=True):
    tags=set(candidate.get('nfc_tags',{}).values())
    for entry in entries:
        if entry.entry_id==exclude:continue
        other={**entry.data,**entry.options}
        if any(candidate.get(k) and candidate[k]==other.get(k) for k in ('power','energy')):return 'duplicate_source'
        if candidate.get('device_name') and candidate['device_name'].strip().casefold()==name(entry).strip().casefold():return 'duplicate_name'
        if check_tags and tags.intersection(other.get('nfc_tags',{}).values()):return 'nfc_duplicate'
    return None

def entries(hass):
    manager=getattr(hass,'config_entries',None)
    return manager.async_entries(DOMAIN) if manager else []
