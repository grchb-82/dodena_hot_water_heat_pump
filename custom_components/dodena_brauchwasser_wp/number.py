from homeassistant.components.number import NumberEntity, NumberMode
from .entity import Base
from .const import DOMAIN
from .model import numeric
from .extended_calibration import LABELS,LIMITS
from .entity_visibility import retire, configuration_category
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from homeassistant.helpers.entity import EntityCategory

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

class CalibrationInterval(Base,NumberEntity):
    _attr_entity_category=EntityCategory.CONFIG
    _attr_native_min_value=5
    _attr_native_max_value=120
    _attr_native_step=5
    _attr_native_unit_of_measurement='min'
    _attr_mode=NumberMode.BOX
    def __init__(self,core,phase,label):
        super().__init__(core,'calibration_interval_'+phase,label,'mdi:timer-outline')
        self.phase=phase
    @property
    def native_value(self):
        from .calibration_schedule import minutes
        return minutes(self.core.db.data,self.phase)
    async def async_set_native_value(self,value):
        from .calibration_schedule import PHASES
        v=numeric(value)
        if self.phase not in PHASES or v is None or not 5<=v<=120 or v%5:
            raise HomeAssistantError('Intervall: 5–120 Minuten in 5-Minuten-Schritten')
        async with self.core.lock:
            d=self.core.db.data
            old=dict(d.get('calibration_intervals',{}))
            d.setdefault('calibration_intervals',{})[self.phase]=int(v)
            try: await self.core.db.save()
            except Exception:
                d['calibration_intervals']=old
                raise
            self.core.refresh(dt_util.now())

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

class ReserveNumber(Base,NumberEntity):
    _attr_mode=NumberMode.BOX
    def __init__(self,core,key,name,action,spec,config=True):
        super().__init__(core,key,name,'mdi:thermometer' if spec[4]=='°C' else 'mdi:tune-variant')
        self.action=action;self.parameter=key.removeprefix('reserve_setting_').removeprefix('draw_input_').removeprefix('telemetry_')
        _,self._attr_native_min_value,self._attr_native_max_value,self._attr_native_step,self._attr_native_unit_of_measurement,_=spec
        if config:self._attr_entity_category=EntityCategory.CONFIG
    @property
    def native_value(self):return self.core.values.get(self.key)
    @property
    def extra_state_attributes(self):
        if self.action!='field':return None
        state=self.core.db.data.get('reserve_profiles',{}).get(self.core.config['profile'],{})
        return {'eingabefehler':state.get('draft_errors',{}).get(self.parameter),'erfasst_um':state.get('draft',{}).get(self.parameter,{}).get('ts')}
    async def async_set_native_value(self,value):await self.core.reserve_command(self.action,self.parameter,value)

async def async_setup_entry(hass,entry,async_add_entities):
    c=hass.data[DOMAIN][entry.entry_id]
    configuration_category(hass,entry,'number',('calibration_interval_heating','calibration_interval_cooling'),EntityCategory.CONFIG)
    extended=bool(c.profile['calibration_fields'])
    if extended:retire(hass,entry,'number',('manual_temperature',))
    manual=[] if extended else [ManualTemperature(c,'manual_temperature','Manuelle Wassertemperatur','mdi:thermometer')]
    async_add_entities(manual+[CalibrationInterval(c,"heating","Kalibrierungsintervall Aufheizen"),CalibrationInterval(c,"cooling","Kalibrierungsintervall Abkühlen")]+[ModelSetting(c,'setting_target','Solltemperatur · einstellen','mdi:thermometer','°C',5,75),ModelSetting(c,'setting_hysteresis','Schalthysterese · einstellen','mdi:thermometer-lines','K',1,60)]+[CalibrationTemperature(c,k) for k in c.profile['calibration_fields']])

    from .reserve_model import SETTINGS
    from .telemetry import LOG_SETTINGS
    from .draw_calibration import FIELDS
    extras=[ReserveNumber(c,'reserve_setting_'+k,spec[-1],'setting',spec) for k,spec in SETTINGS.items() if extended or not k.startswith('zone_')]
    extras.extend(ReserveNumber(c,'telemetry_'+k,spec[-1],'telemetry',spec) for k,spec in LOG_SETTINGS.items())
    if extended:
        for k in FIELDS:
            low,high=LIMITS.get(k,(0,75) if k=='bucket_temp' else (.1,50))
            label='Entnahme · '+('Eimertemperatur' if k=='bucket_temp' else 'Tatsächliche Liter' if k=='liters' else LABELS[k])
            extras.append(ReserveNumber(c,'draw_input_'+k,label,'field',(None,low,high,.1,'L' if k=='liters' else '°C',label),False))
    async_add_entities(extras)
