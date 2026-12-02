from homeassistant.components.number import NumberEntity, NumberMode
from .entity import Base
from .const import DOMAIN
from .model import numeric
from .extended_calibration import LABELS,LIMITS
from .entity_visibility import retire
from homeassistant.exceptions import HomeAssistantError

class ManualTemperature(Base,NumberEntity):
    _attr_native_min_value=5
    _attr_native_max_value=75
    _attr_native_step=.1
    _attr_native_unit_of_measurement='°C'
    _attr_mode=NumberMode.BOX
    @property
    def native_value(self):return self.core.db.data.get('manual_temperature',self.core.config['target'])
    async def async_set_native_value(self,value):
        v=numeric(value)
        if v is None or not 5<=v<=75:raise HomeAssistantError('Temperatur außerhalb 5–75 °C')
        await self.core.change('manual_temperature',v)
class CalibrationTemperature(Base,NumberEntity):
    _attr_native_step=.1
    _attr_native_unit_of_measurement='°C'
    _attr_mode=NumberMode.BOX
    def __init__(self,core,field):
        super().__init__(core,'calibration_number_'+field,'Kal. '+str(['display','L1','L2','L3','L4','L5'].index(field)+1)+' · '+('Display' if field=='display' else LABELS[field]),'mdi:thermometer')
        self.field=field
        self._attr_native_min_value,self._attr_native_max_value=LIMITS[field]
    @property
    def native_value(self):return self.core.extended_draft.get(self.field)
    @property
    def extra_state_attributes(self):
        return {'erfasst_um':self.core.extended_context.get(self.field,{}).get('ts'),'eingabefehler':self.core.extended_errors.get(self.field)}
    async def async_set_native_value(self,value):
        await self.core.set_extended(self.field,value)

class ModelSetting(Base,NumberEntity):
    _attr_native_step=1
    _attr_mode=NumberMode.BOX
    def __init__(self,core,key,name,icon,unit,low,high):
        super().__init__(core,key,name,icon)
        self.setting=key.removeprefix('setting_')
        self._attr_native_unit_of_measurement=unit
        self._attr_native_min_value=low
        self._attr_native_max_value=high
    @property
    def native_value(self):return self.core.config[self.setting]
    async def async_set_native_value(self,value):
        await self.core.set_model_setting(self.setting,value)

async def async_setup_entry(hass,entry,async_add_entities):
    c=hass.data[DOMAIN][entry.entry_id]
    extended=bool(c.profile['calibration_fields'])
    if extended:retire(hass,entry,'number',('manual_temperature',))
    manual=[] if extended else [ManualTemperature(c,'manual_temperature','Manuelle Wassertemperatur','mdi:thermometer')]
    async_add_entities(manual+[ModelSetting(c,'setting_target','Solltemperatur · einstellen','mdi:thermometer','°C',5,75),ModelSetting(c,'setting_hysteresis','Schalthysterese · einstellen','mdi:thermometer-lines','K',1,60)]+[CalibrationTemperature(c,k) for k in c.profile['calibration_fields']])
