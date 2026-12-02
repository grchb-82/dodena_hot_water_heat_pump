from homeassistant.components.text import TextEntity,TextMode
from .entity import Base
from homeassistant.helpers.entity import EntityCategory
from .entity_visibility import retire_legacy_calibration
from .const import DOMAIN
class Fault(Base,TextEntity):
    _attr_entity_category=EntityCategory.DIAGNOSTIC
    _attr_native_min=0
    _attr_native_max=12
    _attr_mode=TextMode.TEXT
    @property
    def native_value(self):return self.core.db.data.get('fault_code','')
    async def async_set_value(self,value):await self.core.set_fault(value)
class CounterInput(Base,TextEntity):
    _attr_entity_category=EntityCategory.CONFIG
    _attr_native_min=0
    _attr_native_max=20
    _attr_mode=TextMode.TEXT
    def __init__(self,c,k):super().__init__(c,'counter_input_'+k,'Geräteinformation · '+k+' manuell','mdi:counter'); self.field=k
    @property
    def native_value(self):
        v=self.core.db.data.get('internal_counters',{}).get(self.field,{}).get('value');return '' if v is None else str(v)
    async def async_set_value(self,value):await self.core.set_internal_counter(self.field,value)
async def async_setup_entry(hass,entry,async_add_entities):
    c=hass.data[DOMAIN][entry.entry_id]
    retire_legacy_calibration(hass,entry)
    async_add_entities(([Fault(c,'fault_input','Fehlercode · am Display abgelesen','mdi:alert-circle-outline')] if c.profile.get('fault_codes') else [])+([CounterInput(c,k) for k in ('L6','L7')] if c.profile['calibration_fields'] else []))
