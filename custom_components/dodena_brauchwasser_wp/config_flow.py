import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector
from .const import DOMAIN, DEFAULTS
from .settings import recipients, valid_parameters, mobile_actions
from .profile_loader import PROFILES,profile_for
from .profile_validator import BOUNDS
from .nfc import LABELS, tag_mapping
from .instances import conflict, entries
from .water_meter import DEFAULTS as METER_DEFAULTS, TOTAL_UNITS, FLOW_UNITS
from .cold_water import COLD_FLAGS, DEFAULT_WASHER_WATTS, POWER_UNITS, SOURCE_DOMAINS

def schema(defaults,hass,fresh=False,options=False):
    fields={}
    fields[vol.Required("device_name",default=defaults.get("device_name","DODENA Brauchwasser WP"))]=selector.TextSelector()
    for k,v in (("quiet_start","01:00"),("quiet_end","06:00")):
        fields[vol.Required(k,default=defaults.get(k,v))]=selector.TimeSelector()
    fields[vol.Required("air_warning",default=defaults.get("air_warning",12))]=vol.All(vol.Coerce(float),vol.Range(min=-20,max=50))
    fields[vol.Optional("humidity",description={"suggested_value":defaults["humidity"]} if defaults.get("humidity") else {})]=selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor"))
    for k in ('water_meter','water_flow'):
        fields[vol.Optional(k,description={'suggested_value':defaults[k]} if defaults.get(k) else {})]=selector.EntitySelector(selector.EntitySelectorConfig(domain='sensor'))
    for k,lo,hi in [('water_meter_interval',30,1800),('water_meter_delay',0,900),('water_meter_resolution',.01,100)]:
        fields[vol.Required(k,default=defaults.get(k,METER_DEFAULTS[k]))]=vol.All(vol.Coerce(float),vol.Range(min=lo,max=hi))
    fields[vol.Required('water_auto_no_draw',default=defaults.get('water_auto_no_draw',False))]=selector.BooleanSelector()
    for key, domains in SOURCE_DOMAINS.items():
        suggestion = {'suggested_value': defaults[key]} if defaults.get(key) else {}
        fields[vol.Optional(key, description=suggestion)] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=list(domains))
        )
    for key in COLD_FLAGS:
        fields[vol.Required(key, default=defaults.get(key, False))] = selector.BooleanSelector()
    fields[vol.Required('washer_start_watts', default=defaults.get('washer_start_watts', DEFAULT_WASHER_WATTS))] = (
        vol.All(vol.Coerce(float), vol.Range(min=1, max=100))
    )
    for k in ('power','energy','room','supply'):
        domain={'supply':'switch','person':'person'}.get(k,'sensor')
        fields[vol.Required(k) if fresh else vol.Required(k,default=defaults[k])]=selector.EntitySelector(selector.EntitySelectorConfig(domain=domain))
    fields[vol.Optional('person',description={'suggested_value':defaults['person']} if defaults.get('person') else {})]=selector.EntitySelector(selector.EntitySelectorConfig(domain='person'))
    if options and defaults.get('profile')!='generic':
        fields[vol.Required('legacy_green',default=False)]=selector.BooleanSelector()
    for k,(lo,hi) in BOUNDS.items():
        if k=='volume':continue
        fields[vol.Required(k) if fresh and defaults.get('profile')=='generic' and k in ('wp_limit','heater_limit','heater_power','cop_initial') else vol.Required(k,default=defaults[k])]=vol.All(vol.Coerce(float),vol.Range(min=lo,max=hi))
    fields[vol.Required('nominal_wp_power',default=defaults['nominal_wp_power'])]=vol.All(vol.Coerce(float),vol.Range(min=20,max=10000))
    if defaults.get('profile')=='generic':fields[vol.Required('boost_next',default=defaults.get('boost_next','unknown'))]=selector.SelectSelector(selector.SelectSelectorConfig(options=['unknown','auto','green','off']))
    fields[vol.Required('learn_heater',default=defaults.get('learn_heater',False))]=selector.BooleanSelector()
    for k in ('p1','p2'):
        fields[vol.Required(k+'_time',default=defaults[k+'_time'])]=selector.TimeSelector()
        fields[vol.Required(k+'_target',default=defaults[k+'_target'])]=vol.All(vol.Coerce(float),vol.Range(min=5,max=75))
    available=mobile_actions(hass.services.async_services())
    selected=recipients(defaults.get('phones')) if not fresh else []
    fields[vol.Required('phones',default=selected)]=selector.SelectSelector(selector.SelectSelectorConfig(options=sorted(set(available+selected)),multiple=True,mode=selector.SelectSelectorMode.DROPDOWN))
    fields[vol.Required('individual_presence',default=defaults.get('individual_presence',False))]=selector.BooleanSelector()
    for key in ('push_warnings','push_maintenance'):
        fields[vol.Required(key,default=defaults.get(key,False))]=selector.BooleanSelector()
    for k,lo,hi in [('volume',10,1000),('standby',0,100),('pump_min',10,5000),('pump_max',50,10000),('heater',100,10000),('combo',100,20000),('cold',0,20),('cool',1,25),('high_energy',.1,100),('long_run',1,24)]:
        fields[vol.Required(k) if fresh and defaults.get('profile')=='generic' and k=='volume' else vol.Required(k,default=defaults[k])]=vol.All(vol.Coerce(float),vol.Range(min=lo,max=hi))
    for k,lo,hi in ([] if options else [('target',5,75),('hysteresis',1,60)]):
        field=vol.Required(k) if fresh else vol.Required(k,default=defaults[k])
        fields[field]=vol.All(vol.Coerce(float),vol.Range(min=lo,max=hi))
    return vol.Schema(fields)

def check(hass,data,check_model=True):
    if not str(data.get('device_name','')).strip() or len(data.get('device_name',''))>100:return 'device_name_invalid'
    if not (data['cold']<data['cool'] and data['standby']<data['pump_min']<data['pump_max']<data['heater']<=data['heater_power']<data['combo']): return 'thresholds'
    if data['wp_limit']>data['heater_limit'] or data['air_min']>=data['air_max'] or data['frost_start']>=data['frost_stop'] or any(data[k]!=int(data[k]) for k in ('wp_limit','heater_limit','time_w')):return 'thresholds'
    if data.get("humidity"):
        state=hass.states.get(data["humidity"])
        if state is None or state.attributes.get("unit_of_measurement")!="%":return "units"
    if check_model and not valid_parameters(data['target'],data['hysteresis']):return 'hysteresis_target'
    for key,unit in [('power','W'),('energy','kWh'),('room','°C')]:
        s=hass.states.get(data[key])
        if s is None or s.attributes.get('unit_of_measurement')!=unit: return 'units'
    for key, units in [('water_meter',TOTAL_UNITS),('water_flow',FLOW_UNITS)]:
        if data.get(key):
            state=hass.states.get(data[key])
            if state is None or str(state.attributes.get('unit_of_measurement','')).strip().lower() not in units:return 'water_units'
    issue = check_cold_water(hass, data)
    if issue:
        return issue
    phones=recipients(data['phones'])
    if any(not p.startswith('notify.mobile_app_') or not hass.services.has_service('notify',p.split('.',1)[1]) for p in phones): return 'phones'
    if phones and not data.get('person') and not data.get('individual_presence'):return 'presence_required'
    return None

def check_cold_water(hass, data):
    if data.get('cold_water_learning') and not data.get('water_meter'):
        return 'cold_meter_required'
    if bool(data.get('washer_state')) != bool(data.get('washer_power')):
        return 'washer_inputs_required'
    sources = []
    for key, domains in SOURCE_DOMAINS.items():
        entity_id = data.get(key)
        if not entity_id:
            continue
        if not isinstance(entity_id, str) or entity_id.partition('.')[0] not in domains:
            return 'cold_source_invalid'
        state = hass.states.get(entity_id)
        if state is None:
            return 'cold_source_invalid'
        if key == 'washer_power' and str(state.attributes.get('unit_of_measurement', '')).strip().lower() not in POWER_UNITS:
            return 'washer_power_units'
        sources.append(entity_id)
    reserved = {data.get(key) for key in ('water_meter', 'water_flow', 'power', 'energy', 'room', 'supply', 'humidity')}
    if len(set(sources)) != len(sources) or reserved.intersection(sources):
        return 'cold_source_invalid'
    return None


def profile_schema(default):
    return vol.Schema({vol.Required('profile',default=default):selector.SelectSelector(selector.SelectSelectorConfig(options=[{'value':k,'label':v['label']} for k,v in PROFILES.items()],mode=selector.SelectSelectorMode.DROPDOWN))})

def nfc_schema(modes,previous):
    return vol.Schema({vol.Optional(k,description={'suggested_value':previous[k]} if previous.get(k) else {}):selector.TextSelector() for k in modes if k in LABELS})

def presence_schema(data,previous):
    return vol.Schema({(vol.Required(p,default=previous.get(p,data.get('person'))) if previous.get(p,data.get('person')) else vol.Required(p)):selector.EntitySelector(selector.EntitySelectorConfig(domain='person')) for p in recipients(data['phones'])})

class Flow(config_entries.ConfigFlow,domain=DOMAIN):
    VERSION=1
    async def async_step_user(self,user_input=None):
        if user_input is not None and user_input.get('profile') in PROFILES:
            self.selected_profile=user_input['profile']; return await self.async_step_parameters()
        return self.async_show_form(step_id='user',data_schema=profile_schema('generic'))
    async def async_step_parameters(self,user_input=None):
        errors={}; defaults={**DEFAULTS,**profile_for(self.selected_profile)['parameters'],'profile':self.selected_profile}
        if user_input is not None:
            user_input={**user_input,'profile':self.selected_profile,'person':user_input.get('person'),'humidity':user_input.get('humidity'),'water_meter':user_input.get('water_meter'),'water_flow':user_input.get('water_flow')}
            user_input.update({key: user_input.get(key) for key in SOURCE_DOMAINS})
            err=check(self.hass,user_input) or conflict(entries(self.hass),user_input,check_tags=False)
            if not err:
                self.pending={**user_input,'device_name':user_input['device_name'].strip(),'person':user_input.get('person')}
                if user_input.get('individual_presence') and recipients(user_input.get('phones')):return await self.async_step_presence()
                return await self.async_step_nfc()
            errors['base']=err
        return self.async_show_form(step_id='parameters',data_schema=schema(user_input or defaults,self.hass,fresh=user_input is None),errors=errors)
    async def async_step_presence(self,user_input=None):
        if user_input is not None:
            self.pending['recipient_presence']=user_input
            return await self.async_step_nfc()
        return self.async_show_form(step_id='presence',data_schema=presence_schema(self.pending,{}))
    async def async_step_nfc(self,user_input=None):
        modes=profile_for(self.selected_profile)['modes'];errors={}
        if user_input is not None:
            try:
                self.pending['nfc_tags']=tag_mapping(user_input,modes)
                err=conflict(entries(self.hass),self.pending)
                if err: return self.async_show_form(step_id='nfc',data_schema=nfc_schema(modes,user_input),errors={'base':err})
                self.pending['isolated_csv']=True
                return self.async_create_entry(title=self.pending.get('device_name','DODENA Brauchwasser WP'),data=self.pending)
            except ValueError:errors['base']='nfc_duplicate'
        return self.async_show_form(step_id='nfc',data_schema=nfc_schema(modes,user_input or {}),errors=errors)
    @staticmethod
    def async_get_options_flow(config_entry): return Options()

class Options(config_entries.OptionsFlow):
    async def async_step_init(self,user_input=None):
        previous={**self.config_entry.data,**self.config_entry.options}
        if user_input is not None and user_input.get('profile') in PROFILES:
            self.selected_profile=user_input['profile']; return await self.async_step_parameters()
        return self.async_show_form(step_id='init',data_schema=profile_schema(previous.get('profile','generic') if previous.get('profile','generic') in PROFILES else 'generic'))
    async def async_step_parameters(self,user_input=None):
        previous={**self.config_entry.data,**self.config_entry.options}
        defaults={**DEFAULTS,**profile_for(self.selected_profile)['parameters'],**previous,'profile':self.selected_profile}
        # Never silently change saved technical parameters, including volume.
        errors={}
        if user_input is not None:
            user_input={**user_input,'profile':self.selected_profile,'person':user_input.get('person'),'humidity':user_input.get('humidity'),'water_meter':user_input.get('water_meter'),'water_flow':user_input.get('water_flow')}
            user_input.update({key: user_input.get(key) for key in SOURCE_DOMAINS})
            err=check(self.hass,{**DEFAULTS,**self.config_entry.data,**self.config_entry.options,**user_input,'person':user_input.get('person')},check_model=False) or conflict(entries(self.hass),user_input,getattr(self.config_entry,'entry_id',None),check_tags=False)
            if user_input.get('legacy_green') and any(previous.get(k)!=user_input.get(k) for k in ('power','energy')):
                err='migration_source_changed'
            if not err:
                # Parameters are authoritative in the device controls after setup.
                self.pending={**{k:v for k,v in self.config_entry.options.items() if k in ('target','hysteresis')},**user_input,'humidity':user_input.get('humidity'),'person':user_input.get('person'),'water_meter':user_input.get('water_meter'),'water_flow':user_input.get('water_flow')}
                if user_input.get('individual_presence') and recipients(user_input.get('phones')):return await self.async_step_presence()
                return await self.async_step_nfc()
            errors['base']=err
        return self.async_show_form(step_id='parameters',data_schema=schema(user_input or defaults,self.hass,options=True),errors=errors)

    async def async_step_presence(self,user_input=None):
        if user_input is not None:
            self.pending['recipient_presence']=user_input
            return await self.async_step_nfc()
        previous={**self.config_entry.data,**self.config_entry.options}.get('recipient_presence',{})
        return self.async_show_form(step_id='presence',data_schema=presence_schema(self.pending,previous))

    async def async_step_nfc(self,user_input=None):
        modes=profile_for(self.selected_profile)['modes'];errors={}
        previous={**self.config_entry.data,**self.config_entry.options}.get('nfc_tags',{})
        if user_input is not None:
            try:
                self.pending['nfc_tags']=tag_mapping(user_input,modes)
                err=conflict(entries(getattr(self,'hass',None)),{**self.config_entry.data,**self.pending},getattr(self.config_entry,'entry_id',None))
                if err:return self.async_show_form(step_id='nfc',data_schema=nfc_schema(modes,user_input),errors={'base':err})
                return self.async_create_entry(title='',data=self.pending)
            except ValueError:errors['base']='nfc_duplicate'
        return self.async_show_form(step_id='nfc',data_schema=nfc_schema(modes,user_input if user_input is not None else previous),errors=errors)
