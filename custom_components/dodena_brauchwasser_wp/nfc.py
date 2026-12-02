"""Local tag routing; never sends commands to the physical heater."""
import logging
from time import monotonic

_LOG = logging.getLogger(__name__)
LABELS = {
    'green': 'GREEN', 'auto': 'AUTO', 'boost': 'BOOST',
    'p1': 'P1', 'p2': 'P2', 'p1_p2': 'P1 + P2', 'off': 'AUS',
}


def tag_mapping(values, modes):
    """Normalize optional tag IDs and reject ambiguous assignments."""
    result = {}
    for mode in modes:
        if mode not in LABELS:
            continue
        tag = values.get(mode, '')
        if not isinstance(tag, str):
            raise ValueError('invalid tag')
        tag = tag.strip()
        if not tag:
            continue
        if len(tag) > 255 or tag in result.values():
            raise ValueError('duplicate or invalid tag')
        result[mode] = tag
    return result


class TagRouter:
    """Debounce accepted scans by tag, independently of other tags."""

    def __init__(self, mapping, modes):
        try:
            self.mapping = {
                tag: mode for mode, tag in tag_mapping(mapping, modes).items()
            }
        except (ValueError, TypeError, AttributeError):
            _LOG.warning('Invalid NFC mappings; disabled until corrected')
            self.mapping = {}
        self.last = {}

    def accept(self, event, now=None):
        tag = event.get('tag_id')
        mode = self.mapping.get(tag) if isinstance(tag, str) else None
        if mode is None:
            return None
        now = monotonic() if now is None else now
        if now - self.last.get(tag, float('-inf')) < 5:
            return None
        self.last[tag] = now
        return mode


def history(data, previous, mode, origin, now, device=None):
    """Store actual virtual mode changes, not repeated scans of one mode."""
    if previous == mode:
        return
    entries = data.setdefault('operation_history', [])
    entries.append(dict(time=now.isoformat(), previous=previous, mode=mode,
                        origin=origin, device=device))
    del entries[:-1000]


async def confirm_scan(core, device, mode):
    """Use HA's exact scanner-to-mobile-app mapping, never a guessed name."""
    if not isinstance(device, str) or not device:
        return
    try:
        from homeassistant.components.mobile_app.util import (
            webhook_id_from_device_id, get_notify_service,
        )
        webhook = webhook_id_from_device_id(core.hass, device)
        service = get_notify_service(core.hass, webhook) if webhook else None
        if isinstance(service, str):
            service = service.removeprefix('notify.')
            if service.startswith('mobile_app_') and core.hass.services.has_service('notify', service):
                await core.notifications.send(
                    f'Virtuelle Betriebsart: {LABELS[mode]}. Gerät selbst bleibt unverändert.',
                    phones=['notify.' + service], title='Warmwasser · NFC',
                )
    except Exception:
        # A missing or changed mobile_app API must not roll back a saved mode.
        _LOG.warning('NFC confirmation unavailable for scanner', exc_info=True)
