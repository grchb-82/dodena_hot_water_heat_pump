"""Per-phase persistent calibration scheduling and native deep links."""
from .model import numeric
from .instances import device_id_for_entry

DEFAULT_MINUTES = 30
PHASES = ('heating', 'cooling')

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
    device_id = device_id_for_entry(getattr(core, 'hass', None), core.entry.entry_id)
    path = f'/config/devices/device/{device_id}' if device_id else '/config/integrations'
    return {'url': path, 'clickAction': path}
