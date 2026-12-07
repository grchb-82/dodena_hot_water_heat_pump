"""Register the packaged UI once; calibration continues if UI setup fails.

Only immutable, shipped frontend assets are served as static files. Device
metadata is obtained through an authenticated, read-only WebSocket command,
using Home Assistant's entity permissions for every referenced entity.
"""
import logging
from pathlib import Path
from urllib.parse import urlsplit

from .const import DOMAIN
from .dashboard_cards import cards
from .instances import name

_LOG = logging.getLogger(__name__)
VERSION = '0.1.18'
URL_ROOT = '/dodena_hot_water_heat_pump'
MODULE_PATH = URL_ROOT + '/dodena-cards.js'
RESOURCE_URL = MODULE_PATH + '?v=' + VERSION
ICON_PATH = URL_ROOT + '-icon.png'
WS_COMMAND = DOMAIN + '/dashboard_cards'


def catalog(cores, registry, can_read):
    """Use stable unique IDs, not inferred names or user-supplied paths."""
    result = []
    for entry_id, core in cores.items():
        if core.closed:
            continue
        ids = {}

        def lookup(domain, key):
            entity_id = registry.async_get_entity_id(domain, DOMAIN, f'{entry_id}_{key}')
            if not entity_id or not can_read(entity_id):
                return None
            record = registry.async_get(entity_id)
            if record is None or record.config_entry_id != entry_id or record.disabled_by is not None:
                return None
            ids[f'{domain}:{key}'] = entity_id
            return entity_id

        definitions = cards(name(core.entry), core.profile['calibration_fields'], lookup,
                            core.maintenance_intervals, core.maintenance_events)
        if definitions:
            result.append({'entry_id': entry_id, 'name': name(core.entry),
                           'cards': definitions, 'ids': ids})
    return {'version': VERSION, 'instances': result}


def owned_resource(resource):
    """Never update another integration's resource or an external URL."""
    try:
        parsed = urlsplit(resource.get('url', ''))
    except (TypeError, ValueError):
        return False
    return not parsed.scheme and not parsed.netloc and parsed.path == MODULE_PATH


async def ensure_resource(lovelace):
    """Use the collection's public API; leave YAML resource files alone."""
    if lovelace is None or lovelace.resource_mode != 'storage':
        return 'manual'
    resources = lovelace.resources
    # async_get_info ensures lazy storage is loaded, including an empty store.
    await resources.async_get_info()
    existing = [r for r in resources.async_items() if owned_resource(r)]
    payload = {'url': RESOURCE_URL, 'res_type': 'module'}
    if not existing:
        await resources.async_create_item(payload)
        return 'created'
    item = existing[0]
    if item.get('url') != RESOURCE_URL or item.get('type') != 'module':
        await resources.async_update_item(item['id'], payload)
        return 'updated'
    return 'present'


async def async_register_frontend(hass):
    """Called in integration setup, not once for every config entry."""
    from homeassistant.auth.permissions.const import POLICY_READ
    from homeassistant.components import websocket_api
    from homeassistant.components.http import StaticPathConfig
    from homeassistant.components.lovelace.const import LOVELACE_DATA
    from homeassistant.core import callback
    from homeassistant.helpers import entity_registry as er

    @websocket_api.websocket_command({'type': WS_COMMAND})
    @callback
    def dashboard_catalog(hass, connection, msg):
        user = connection.user
        if user is None:
            connection.send_error(msg['id'], 'unauthorized', 'Authentication required')
            return
        registry = er.async_get(hass)
        result = catalog(hass.data.get(DOMAIN, {}), registry,
                         lambda eid: user.is_admin or user.permissions.check_entity(eid, POLICY_READ))
        connection.send_result(msg['id'], result)

    websocket_api.async_register_command(hass, dashboard_catalog)
    root = Path(__file__).parent
    await hass.http.async_register_static_paths([
        StaticPathConfig(URL_ROOT, str(root / 'frontend'), False),
        StaticPathConfig(ICON_PATH, str(root / 'brand' / 'icon.png'), False),
    ])
    try:
        status = await ensure_resource(hass.data.get(LOVELACE_DATA))
        if status == 'manual':
            _LOG.info('Dashboard resources managed manually; add %s as a module', RESOURCE_URL)
    except Exception:
        _LOG.exception('Could not register dashboard resource; add %s manually as a module', RESOURCE_URL)
