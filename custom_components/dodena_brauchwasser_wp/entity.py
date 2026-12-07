from homeassistant.helpers.entity import Entity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from .const import DOMAIN
from .instances import name as device_name
class Base(Entity):
    _attr_should_poll=False
    _attr_has_entity_name=True
    def __init__(self,core,key,name,icon):
        self.core=core; self.key=key; self._attr_name=name; self._attr_unique_id=f'{core.entry.entry_id}_{key}'; self._attr_icon=icon
        self._attr_device_info=DeviceInfo(identifiers={(DOMAIN,core.entry.entry_id)},name=device_name(core.entry),manufacturer='DODENA',model=core.profile['label'],sw_version='0.1.17')
    async def async_added_to_hass(self):
        await super().async_added_to_hass(); self.async_on_remove(async_dispatcher_connect(self.hass,self.core.signal,self.async_write_ha_state))
