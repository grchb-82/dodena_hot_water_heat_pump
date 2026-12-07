import logging
from homeassistant.const import Platform
from .const import DOMAIN
from .coordinator import Core
from .instances import conflict, entries
from .profile_loader import single_room_settings
PLATFORMS=[Platform.SENSOR,Platform.BINARY_SENSOR,Platform.SWITCH,Platform.BUTTON,Platform.NUMBER,Platform.IMAGE,Platform.SELECT,Platform.TEXT]
async def async_setup(hass, config):
    try:
        from .frontend_registration import async_register_frontend
        await async_register_frontend(hass)
    except Exception:
        logging.getLogger(__name__).exception('DODENA dashboard frontend setup failed; native entities remain available')
    return True

async def async_setup_entry(hass,entry):
    # Guard also entries restored or edited outside the normal config flow.
    from homeassistant.exceptions import ConfigEntryError
    issue=conflict(entries(hass),{**entry.data,**entry.options},entry.entry_id)
    if issue:raise ConfigEntryError('DODENA: conflicting instance configuration ('+issue+')')
    if 'room_upper' in entry.data or 'room_upper' in entry.options:
        hass.config_entries.async_update_entry(entry,data=single_room_settings(entry.data),options=single_room_settings(entry.options))
    core=Core(hass,entry); await core.start(); hass.data.setdefault(DOMAIN,{})[entry.entry_id]=core
    try: await hass.config_entries.async_forward_entry_setups(entry,PLATFORMS)
    except Exception:
        await core.stop(); hass.data[DOMAIN].pop(entry.entry_id,None); raise
    entry.async_on_unload(entry.add_update_listener(reload_entry)); return True
async def reload_entry(hass,entry): await hass.config_entries.async_reload(entry.entry_id)
async def async_unload_entry(hass,entry):
    if not await hass.config_entries.async_unload_platforms(entry,PLATFORMS):return False
    await hass.data[DOMAIN].pop(entry.entry_id).stop(); return True
