from homeassistant.components.switch import SwitchEntity
from .entity import Base
from .const import DOMAIN
from homeassistant.util import dt as dt_util
class Toggle(Base,SwitchEntity):
    def __init__(self,core,key,name,icon):
        super().__init__(core,key,name,icon)
        if key=="enabled":
            from homeassistant.helpers.entity import EntityCategory
            self._attr_entity_category=EntityCategory.CONFIG
    @property
    def is_on(self):return self.core.db.data.get(self.key,False)
    @property
    def extra_state_attributes(self):
        if self.key=='manual_no_draw':
            c=self.core
            previous=c.cooling.last_measurement or (c.start_context or {}).get('previous_measurement')
            return {'bezugszeitpunkt':previous,'geeigneter_abschnitt':c.no_draw_available(dt_util.now()),'hinweis':'Nur einschalten, wenn seit der letzten Messung kein Warmwasser entnommen wurde. Wird nach dem Speichern zurückgesetzt.'}
        return None
    async def async_turn_on(self,**kwargs):await self.core.change(self.key,True)
    async def async_turn_off(self,**kwargs):await self.core.change(self.key,False)
class TelemetryToggle(Base,SwitchEntity):
    def __init__(self,core):
        super().__init__(core,'telemetry_enabled','Betriebsdatenaufzeichnung','mdi:database-clock')
        from homeassistant.helpers.entity import EntityCategory
        self._attr_entity_category=EntityCategory.CONFIG
    @property
    def is_on(self):return bool(self.core.db.data.get('telemetry_settings',{}).get('enabled'))
    async def async_turn_on(self,**kwargs):await self.core.reserve_command('telemetry','enabled',True)
    async def async_turn_off(self,**kwargs):await self.core.reserve_command('telemetry','enabled',False)

async def async_setup_entry(hass,entry,async_add_entities):
    c=hass.data[DOMAIN][entry.entry_id]; async_add_entities([Toggle(c,'push_heating','Messanfragen Aufheizung','mdi:message-text'),Toggle(c,'push_cooling','Messanfragen Abkühlung','mdi:message-text'),Toggle(c,'enabled','Modelllernen aktiv','mdi:thermometer-check'),Toggle(c,'monitor','Überwachung aktiv','mdi:shield-check'),Toggle(c,'manual_no_draw','Betriebsdaten · seit letzter Messung keine WW-Entnahme','mdi:water-off')])
    if c.profile["calibration_fields"]:async_add_entities([Toggle(c,"anti_enabled","Legionellenschutz · am Gerät aktiviert","mdi:bacteria-outline")])

    async_add_entities([TelemetryToggle(c)])
