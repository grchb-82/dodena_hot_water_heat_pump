"""Per-phase persistent calibration scheduling and native deep links."""
import logging
from .model import numeric
from .const import DOMAIN

DEFAULT_MINUTES = 30
PHASES = ('heating', 'cooling')
_LOG = logging.getLogger(__name__)

def phase(mode):
    return 'cooling' if mode == 'Standby' else 'heating'

def minutes(data, key):
    value = numeric(data.get('calibration_intervals', {}).get(key))
    return int(value) if value is not None and 5 <= value <= 120 and value % 5 == 0 else DEFAULT_MINUTES

def last(data, key):
    clocks = data.get('calibration_phase_times', {})
    return numeric(clocks.get(key, data.get('last_request_or_measurement', 0))) or 0

def mark(data, mode, ts):
    clocks = data.setdefault('calibration_phase_times', {})
    for key in PHASES:
        clocks.setdefault(key, last(data, key))
    if mode=='Standby' or mode in ('Waermepumpe','Heizstab','Kombibetrieb'):
        clocks[phase(mode)] = ts
    data['last_request_or_measurement'] = ts

def navigation(core):
    path = '/config/integrations'
    try:
        from homeassistant.helpers import device_registry
        device = device_registry.async_get(core.hass).async_get_device(identifiers={(DOMAIN, core.entry.entry_id)})
        if device and isinstance(device.id, str) and device.id.isascii() and device.id.replace('-', '').replace('_', '').isalnum():
            path = '/config/devices/device/' + device.id
    except Exception:
        _LOG.debug("Device navigation unavailable", exc_info=True)
    return {'url': path, 'clickAction': path}
