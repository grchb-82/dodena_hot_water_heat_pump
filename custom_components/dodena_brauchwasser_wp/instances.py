"""Per-entry identity and collision checks; legacy CSV stays with its original entry."""
import logging

from .const import DOMAIN

_LOG = logging.getLogger(__name__)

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


def device_id_for_entry(hass, entry_id):
    """Resolve the owning entry's device for use in a notification link."""
    if hass is None:
        return None
    try:
        from homeassistant.helpers import device_registry

        registry = device_registry.async_get(hass)
        device = registry.async_get_device_by_identifier((DOMAIN, entry_id), entry_id)
    except Exception:
        _LOG.debug("Device registry lookup unavailable", exc_info=True)
        return None

    device_id = device.id if device is not None else None
    if (isinstance(device_id, str) and device_id.isascii()
            and device_id.replace('-', '').replace('_', '').isalnum()):
        return device_id
    return None
