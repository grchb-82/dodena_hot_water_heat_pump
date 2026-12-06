"""Manage compatibility entities without deleting user configuration or measurements."""
from .const import DOMAIN

def retire(hass,entry,domain,keys):
    from homeassistant.helpers import entity_registry as er
    registry=er.async_get(hass)
    for key in keys:
        entity=registry.async_get_entity_id(domain,DOMAIN,f'{entry.entry_id}_{key}')
        if entity:registry.async_remove(entity)

def compatibility_visibility(hass,entry,domain,key,hide):
    from homeassistant.helpers import entity_registry as er
    registry=er.async_get(hass)
    entity=registry.async_get_entity_id(domain,DOMAIN,f'{entry.entry_id}_{key}')
    if not entity or not hasattr(registry,'async_get'):return
    current=registry.async_get(entity)
    if current is None:return
    # Do not undo a user's own visibility setting.
    integration=er.RegistryEntryHider.INTEGRATION
    if hide and current.hidden_by is None:registry.async_update_entity(entity,hidden_by=integration)
    elif not hide and current.hidden_by==integration:registry.async_update_entity(entity,hidden_by=None)


def retire_legacy_calibration(hass,entry):
    """Remove only obsolete text draft IDs for this config entry, on every setup.

    This is independent of the selected profile, so switching to Generic also
    cleans up old drafts. Numeric fields and other text entities are untouched.
    """
    retire(hass,entry,'text',tuple('extended_'+key for key in ('display','L1','L2','L3','L4','L5')))


def configuration_category(hass, entry, domain, keys, category):
    """Correct only existing registry entries owned by this config entry."""
    from homeassistant.helpers import entity_registry as er
    registry=er.async_get(hass)
    if not hasattr(registry,'async_get'):
        return
    for key in keys:
        entity=registry.async_get_entity_id(domain,DOMAIN,f'{entry.entry_id}_{key}')
        current=registry.async_get(entity) if entity else None
        if current is not None and getattr(current,'config_entry_id',None)==entry.entry_id and getattr(current,'entity_category',None)!=category:
            registry.async_update_entity(entity,entity_category=category)
