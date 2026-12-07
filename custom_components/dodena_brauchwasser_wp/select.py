from homeassistant.components.select import SelectEntity
from .entity import Base
from .const import DOMAIN
LABELS={'unknown':'Unbekannt','green':'GREEN','auto':'AUTO','boost':'BOOST','p1':'P1','p2':'P2','p1_p2':'P1 + P2','off':'AUS'}
class Operation(Base,SelectEntity):
    def __init__(self,c):
        super().__init__(c,'operation_mode','Betriebsart · virtuell','mdi:cog'); self._attr_options=[LABELS[k] for k in dict.fromkeys(['unknown']+c.profile['modes'])]
    @property
    def current_option(self):return LABELS[self.core.db.data.get('operation_mode','unknown')]
    @property
    def extra_state_attributes(self):
        d=self.core.db.data; entries=d.get('operation_history',[])
        return {'operation_origin':d.get('operation_origin'),'last_mode_change':entries[-1]['time'] if entries else None}
    async def async_select_option(self,option):await self.core.set_operation(next(k for k,v in LABELS.items() if v==option))
class LongtermRange(Base,SelectEntity):
    _attr_options=['24 h','7 Tage','30 Tage','90 Tage']
    def __init__(self,core):
        super().__init__(core,'longterm_range','Langzeitdiagramme · Zeitraum','mdi:calendar-range')
        from homeassistant.helpers.entity import EntityCategory
        self._attr_entity_category=EntityCategory.CONFIG
    @property
    def current_option(self):return self.core.db.data.get('longterm_range','7 Tage')
    async def async_select_option(self,option):await self.core.reserve_command('range',value=option)

async def async_setup_entry(hass,entry,async_add_entities):
    c=hass.data[DOMAIN][entry.entry_id];async_add_entities([Operation(c),LongtermRange(c)])
