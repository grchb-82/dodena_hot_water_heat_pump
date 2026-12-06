"""Simulated HA API contract smoke test; not a real HA runtime test."""
import test_core
import asyncio
import copy
import csv
import importlib
import sys
import tempfile
import types
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import AsyncMock,patch
from dodena_brauchwasser_wp.const import DEFAULTS,DOMAIN,MAINTENANCE

class Entity:
    async def async_added_to_hass(self):pass
    def async_on_remove(self,fn):pass
    def async_write_ha_state(self):pass

class Native(Entity):pass
class NativeImage(Entity):
    def __init__(self,hass):self.hass=hass
class Store:
    def __init__(self,*args):self.data={}
    async def async_load(self):return copy.deepcopy(self.data)
    async def async_save(self,data):self.data=copy.deepcopy(data)

def module(name,**kwargs):
    m=types.ModuleType(name);m.__dict__.update(kwargs);return m

class Smoke(unittest.IsolatedAsyncioTestCase):
    async def test_core_and_all_entity_platforms(self):
        clock=types.SimpleNamespace(value=datetime(2026,12,1,7,tzinfo=timezone.utc));dt=types.SimpleNamespace(now=lambda:clock.value,utcnow=lambda:clock.value)
        HAError=type('HomeAssistantError',(Exception,),{})
        cat=types.SimpleNamespace(CONFIG='config',DIAGNOSTIC='diagnostic')
        device=types.SimpleNamespace(DeviceInfo=lambda **kw:kw,async_get=lambda hass:types.SimpleNamespace(async_get_device=lambda **kw:types.SimpleNamespace(id='device')))
        stubs={
            'homeassistant':module('homeassistant'), 'homeassistant.helpers':module('homeassistant.helpers',device_registry=device,entity_registry=types.SimpleNamespace(async_get=lambda hass:types.SimpleNamespace(async_get_entity_id=lambda *a:None))),
            'homeassistant.helpers.storage':module('homeassistant.helpers.storage',Store=Store),
            'homeassistant.helpers.event':module('homeassistant.helpers.event',async_track_state_change_event=lambda *a:lambda:None,async_track_time_interval=lambda *a:lambda:None),
            'homeassistant.helpers.dispatcher':module('homeassistant.helpers.dispatcher',async_dispatcher_send=lambda *a:None,async_dispatcher_connect=lambda *a:lambda:None),
            'homeassistant.helpers.entity':module('homeassistant.helpers.entity',Entity=Entity,EntityCategory=cat),
            'homeassistant.helpers.device_registry':device,
            'homeassistant.util':module('homeassistant.util',dt=dt), 'homeassistant.exceptions':module('homeassistant.exceptions',HomeAssistantError=HAError),
            'homeassistant.core':module('homeassistant.core',callback=lambda f:f),
            'homeassistant.components':module('homeassistant.components'),
            'homeassistant.components.sensor':module('homeassistant.components.sensor',SensorEntity=Native,SensorDeviceClass=types.SimpleNamespace(POWER='power',TEMPERATURE='temperature',ENERGY='energy'),SensorStateClass=types.SimpleNamespace(MEASUREMENT='measurement',TOTAL_INCREASING='total_increasing')),
            'homeassistant.components.binary_sensor':module('homeassistant.components.binary_sensor',BinarySensorEntity=Native,BinarySensorDeviceClass=types.SimpleNamespace(PROBLEM='problem',RUNNING='running')),
            'homeassistant.components.button':module('homeassistant.components.button',ButtonEntity=Native),
            'homeassistant.components.number':module('homeassistant.components.number',NumberEntity=Native,NumberMode=types.SimpleNamespace(BOX='box')),
            'homeassistant.components.switch':module('homeassistant.components.switch',SwitchEntity=Native),
            'homeassistant.components.select':module('homeassistant.components.select',SelectEntity=Native),
            'homeassistant.components.text':module('homeassistant.components.text',TextEntity=Native,TextMode=types.SimpleNamespace(TEXT='text')),
            'homeassistant.components.image':module('homeassistant.components.image',ImageEntity=NativeImage),
        }
        with patch.dict(sys.modules,stubs), tempfile.TemporaryDirectory() as tmp:
            # Prior tests may have loaded a different storage stub; reload against this test's Store.
            storage=importlib.import_module(DOMAIN+'.storage');old_store=storage.Store;storage.Store=Store
            try:
                coordinator=importlib.import_module(DOMAIN+'.coordinator');config={**DEFAULTS,'power':'sensor.test_power','energy':'sensor.test_energy','room':'sensor.test_room','supply':'switch.test','person':'person.test','phones':'notify.mobile_app_a,notify.mobile_app_b'};entry=types.SimpleNamespace(entry_id='existing',data={k:v for k,v in config.items() if k!='profile'},options={})
                def state(value,unit=None):return types.SimpleNamespace(state=str(value),attributes={'unit_of_measurement':unit})
                states={config['power']:state(0,'W'),config['energy']:state(2197.72,'kWh'),config['room']:state(11,'°C'),config['supply']:state('on'),config['person']:state('home')}
                async def executor(fn,*args):return fn(*args)
                hass=types.SimpleNamespace(states=states,config=types.SimpleNamespace(path=lambda f:str(Path(tmp)/f)),async_add_executor_job=executor,services=types.SimpleNamespace(async_call=AsyncMock()),bus=types.SimpleNamespace(async_listen=lambda *a:lambda:None),data={})
                c=coordinator.Core(hass,entry);await c.start();hass.data[DOMAIN]={entry.entry_id:c}
                self.assertEqual(c.values['temperatur_geschaetzt'],55);self.assertEqual(c.values['waermeverlust_koeffizient'],1);self.assertEqual(c.values['waermeverlust_leistung'],44)
                self.assertEqual(c.values['wartung_anode_datum'],'2020-08')
                entities=[]
                for name in ('sensor','binary_sensor','switch','button','number','image'):
                    mod=importlib.import_module(DOMAIN+'.'+name);await mod.async_setup_entry(hass,entry,entities.extend)
                by_key={e.key:e for e in entities};self.assertEqual(len(by_key),len(entities));self.assertTrue(all(e._attr_unique_id.startswith('existing_') for e in entities))
                for e in entities:
                    if hasattr(type(e),'native_value') and e.key not in ('manual_temperature','setting_target','setting_hysteresis'):self.assertIn(e.key,c.values)
                    if hasattr(type(e),'is_on') and e.key not in ('enabled','monitor','manual_no_draw'):self.assertIn(e.key,c.values)
                self.assertNotIn('messanfrage_wiederholen',by_key);self.assertEqual(by_key['setting_target']._attr_native_step,1);self.assertEqual(by_key['setting_hysteresis']._attr_native_step,1);self.assertIsNone(by_key['messung_speichern']._attr_entity_category);self.assertEqual(by_key['anode']._attr_entity_category,'config')
                await c.change('push_heating',True);states[config['power']]=state(249,'W');clock.value+=timedelta(seconds=30);await c.update()
                self.assertEqual(c.values['betriebszustand'],'Wärmepumpe');self.assertFalse(c.values['messanfrage_offen'])
                # New config entities: persist individually, reject bad values and roll back failed saves.
                heating_interval=by_key['calibration_interval_heating']; cooling_interval=by_key['calibration_interval_cooling']
                self.assertEqual(heating_interval._attr_entity_category,'config')
                self.assertEqual((heating_interval.native_value,cooling_interval.native_value),(30,30))
                await heating_interval.async_set_native_value(15);await cooling_interval.async_set_native_value(60)
                self.assertEqual(c.db.store.data['calibration_intervals'],{'heating':15,'cooling':60})
                with self.assertRaises(HAError):await cooling_interval.async_set_native_value(61)
                with patch.object(c.db,'save',new_callable=AsyncMock,side_effect=OSError('disk error')):
                    with self.assertRaises(OSError):await heating_interval.async_set_native_value(20)
                self.assertEqual(heating_interval.native_value,15)
                for _ in range(10):clock.value+=timedelta(seconds=30);await c.update()
                self.assertTrue(c.values['messanfrage_offen']);token=c.notifications.token
                for _ in range(2):clock.value+=timedelta(seconds=30);await c.update()
                old_event=types.SimpleNamespace(data={'action':token,'reply_text':'53,0','device_id':'test'})
                await c.request_measurement();self.assertNotEqual(token,c.notifications.token)
                await c.on_reply(old_event);self.assertEqual(c.values['messungen'],0)
                event=types.SimpleNamespace(data={'action':c.notifications.token,'reply_text':'53,0','device_id':'test'})
                await asyncio.gather(c.on_reply(event),c.on_reply(event));self.assertEqual(c.values['messungen'],1);self.assertEqual(c.values['temperatur_geschaetzt'],53);self.assertFalse(c.values['messanfrage_offen'])
                await c.on_reply(event);self.assertEqual(c.values['messungen'],1)
                # Observed fan-only interruption: no new heating cycle, no end reference,
                # no automatic calibration during the pause, no false jump to target.
                cycle=c.cycle_start; cycles=c.values['heizung_zyklen_tag']; refs=copy.deepcopy(c.db.data['references'])
                states[config['power']]=state(30,'W');clock.value+=timedelta(seconds=30);await c.update()
                self.assertTrue(c.values['kompressorpause_aktiv']);self.assertEqual(c.cycle_start,cycle)
                self.assertFalse(c.values['waermepumpe_aktiv']);self.assertIn('Kompressorpause',c.values['modell_status'])
                for _ in range(10):clock.value+=timedelta(seconds=30);await c.update()
                self.assertEqual(c.values['kompressorpause_dauer_tag'],5);self.assertEqual(c.db.data['references'],refs)
                self.assertFalse(c.values['messanfrage_offen']);self.assertEqual(c.values['kompressorunterbrechungen_tag'],1)
                states[config['power']]=state(410,'W');clock.value+=timedelta(seconds=30);await c.update()
                self.assertTrue(c.values['kompressorpause_aktiv'])
                states[config['power']]=state(213,'W');clock.value+=timedelta(seconds=30);await c.update()
                self.assertFalse(c.values['kompressorpause_aktiv']);self.assertEqual(c.cycle_start,cycle)
                self.assertEqual(c.values['heizung_zyklen_tag'],cycles);self.assertEqual(c.values['kompressor_stabil_min'],0)
                self.assertEqual(c.db.data['references'],refs);self.assertIn('Anlauf',c.values['modell_status'])
                states[config['power']]=state(249,'W')
                # Simulate a normal end after more than 15 min, then measure in standby.
                for _ in range(25):clock.value+=timedelta(seconds=30);await c.update()
                states[config['power']]=state(0,'W');clock.value+=timedelta(seconds=30);await c.update();self.assertTrue(c.cooling.session)
                await c.manual_measurement(55);self.assertEqual(c.values['messungen_abkuehlung'],1)
                for _ in range(240):clock.value+=timedelta(seconds=30);await c.update()
                self.assertTrue(c.no_draw_available(clock.value));await c.change('manual_no_draw',True);await c.manual_measurement(54.3)
                self.assertEqual(c.values['abkuehlintervalle'],1);self.assertFalse(c.db.data['manual_no_draw']);self.assertLess(c.values['waermeverlust_koeffizient'],1.1)
                with open(Path(tmp)/'warmwasser_kalibrierung_dodena.csv',encoding='utf-8-sig',newline='') as f: exported=list(csv.DictReader(f,delimiter=';'))
                self.assertEqual(sum(r['source'] in ('manual','push') for r in exported),3)
                for key in ('kennlinie','abkuehlkennlinie'):
                    image=by_key[key];self.assertTrue((await image.async_image()).startswith(b'<svg'))
                saved_rows=copy.deepcopy(c.db.data['rows']);saved_refs=copy.deepcopy(c.db.data['references'])
                await by_key['setting_target'].async_set_native_value(65)
                await by_key['setting_hysteresis'].async_set_native_value(7)
                self.assertEqual(c.values['solltemperatur'],65);self.assertEqual(c.values['einschalttemperatur'],58)
                with self.assertRaises(HAError):await by_key['setting_hysteresis'].async_set_native_value(7.5)
                self.assertEqual(c.config['hysteresis'],7)
                self.assertEqual(c.db.data['rows'],saved_rows);self.assertEqual(c.db.data['references'],saved_refs)
                await c.snooze_maintenance();self.assertGreater(c.db.data['maintenance_snoozed_until'],clock.value.timestamp());await c.stop()
                c2=coordinator.Core(hass,entry);c2.db.store.data=copy.deepcopy(c.db.store.data);await c2.start()
                self.assertEqual(c2.config['target'],65);self.assertEqual(c2.config['hysteresis'],7)
                self.assertEqual(c2.values['calibration_interval_heating'],15);self.assertEqual(c2.values['calibration_interval_cooling'],60)
                self.assertEqual(c2.db.data['rows'],saved_rows);self.assertEqual(c2.values['wartung_anode_datum'],'2020-08');await c2.stop()
                # Upgrade of an existing storage entry, then all new entity platforms.
                entry.options={'profile':'ariston_nuos_primo_100','legacy_green':True,'room_upper':'sensor.test_upper','wp_limit':55,'heater_limit':65,'cop_initial':2.17}
                states['sensor.test_upper']=state(10.8,'°C')
                c3=coordinator.Core(hass,entry);c3.db.store.data=copy.deepcopy(c2.db.store.data)
                # Simulate V0.1.6 rows: these fields were not present in the old storage.
                for r in c3.db.store.data['rows']:
                    for k in ('profile','operation_mode','operation_origin'):r.pop(k,None)
                await c3.start();hass.data[DOMAIN][entry.entry_id]=c3
                self.assertEqual(c3.db.data['operation_mode'],'green');self.assertEqual(c3.values['zieltemperatur_effektiv'],55)
                self.assertEqual([r['water'] for r in c3.db.data['rows']],[r['water'] for r in saved_rows]);self.assertEqual(c3.values['wartung_anode_datum'],'2020-08')
                self.assertNotIn('raumtemperatur_oben',c3.values);self.assertNotIn('room_upper',c3.config);self.assertEqual(c3.values['luftindikator'],c3.values['raumtemperatur'])
                entities=[]
                for name in ('sensor','binary_sensor','switch','button','number','image','select','text'):
                    mod=importlib.import_module(DOMAIN+'.'+name);await mod.async_setup_entry(hass,entry,entities.extend)
                by_key={e.key:e for e in entities};self.assertEqual(len(by_key),len(entities));self.assertEqual(by_key['operation_mode'].current_option,'GREEN')
                for e in entities:
                    if hasattr(type(e),'native_value') and not e.key.startswith(('extended_','counter_input_','calibration_number_')) and e.key not in ('manual_temperature','setting_target','setting_hysteresis','fault_input'):self.assertIn(e.key,c3.values)
                # Retired text fields must not be registered; exercise the same save/error
                # workflow through their native numeric replacements.
                self.assertFalse(any('extended_'+k in by_key for k in ('display','L1','L2','L3','L4','L5')))
                # Simulate the actual registry left by V0.1.11, with custom entity IDs.
                from homeassistant.helpers import entity_registry as er
                fields=('display','L1','L2','L3','L4','L5')
                registered={('text',DOMAIN,f'existing_extended_{k}'):f'text.custom_old_{k}' for k in fields}
                registered.update({('number',DOMAIN,f'existing_calibration_number_{k}'):f'number.custom_{k}' for k in fields})
                registered.update({('text',DOMAIN,'other_extended_display'):'text.other_display',('text',DOMAIN,'existing_fault_input'):'text.fault',('text',DOMAIN,'existing_counter_input_L6'):'text.counter'})
                def remove(entity_id):
                    for key,value in list(registered.items()):
                        if value==entity_id:del registered[key];return
                    raise AssertionError('Unknown entity: '+entity_id)
                registry=types.SimpleNamespace(async_get_entity_id=lambda *key:registered.get(key),async_remove=remove)
                text_platform=importlib.import_module(DOMAIN+'.text')
                rows_before=copy.deepcopy(c3.db.data['rows']);refs_before=copy.deepcopy(c3.db.data['references'])
                with patch.object(er,'async_get',return_value=registry):
                    for _ in range(2):
                        added=[];await text_platform.async_setup_entry(hass,entry,added.extend)
                        self.assertEqual({e.key for e in added},{'fault_input','counter_input_L6','counter_input_L7'})
                    self.assertFalse(any(('text',DOMAIN,f'existing_extended_{k}') in registered for k in fields))
                    self.assertTrue(all(('number',DOMAIN,f'existing_calibration_number_{k}') in registered for k in fields))
                    for domain,key in [('number','manual_temperature'),('button','messung_speichern')]:
                        registered[(domain,DOMAIN,'existing_'+key)]=domain+'.old_manual'
                        registered[(domain,DOMAIN,'other_'+key)]=domain+'.other_manual'
                        platform=importlib.import_module(DOMAIN+'.'+domain)
                        added=[];await platform.async_setup_entry(hass,entry,added.extend)
                        self.assertNotIn(key,[e.key for e in added]);self.assertNotIn((domain,DOMAIN,'existing_'+key),registered)
                        self.assertIn((domain,DOMAIN,'other_'+key),registered)
                    self.assertIn(('text',DOMAIN,'other_extended_display'),registered)
                    self.assertIn(('text',DOMAIN,'existing_fault_input'),registered)
                    self.assertIn(('text',DOMAIN,'existing_counter_input_L6'),registered)
                    # Generic also cleans up old fields, without registering new ones.
                    registered[('text',DOMAIN,'existing_extended_L5')]='text.stale_l5'
                    hass.data[DOMAIN][entry.entry_id]=c
                    try:
                        added=[];await text_platform.async_setup_entry(hass,entry,added.extend)
                        self.assertEqual(added,[]);self.assertNotIn(('text',DOMAIN,'existing_extended_L5'),registered)
                    finally:hass.data[DOMAIN][entry.entry_id]=c3
                self.assertEqual(c3.db.data['rows'],rows_before);self.assertEqual(c3.db.data['references'],refs_before)
                for i,k in enumerate(fields,1):
                    e=by_key['calibration_number_'+k];self.assertEqual(e._attr_unique_id,'existing_calibration_number_'+k)
                    self.assertTrue(e._attr_name.startswith(f'Kal. {i} · '));self.assertLessEqual(len(e._attr_name),22)
                self.assertEqual(by_key['extended_save']._attr_name,'Kal. 7 · Speichern')
                self.assertEqual(by_key['extended_clear']._attr_name,'Kal. 8 · Eingaben verwerfen')
                for k,v in [('display',47.1),('L1',45.2),('L5',-1.4)]:
                    e=by_key['calibration_number_'+k];self.assertIsNone(e.native_value);await e.async_set_native_value(v)
                calls=len(hass.services.async_call.call_args_list);await by_key['extended_save'].async_press();self.assertEqual(len(hass.services.async_call.call_args_list),calls)
                row=c3.db.data['rows'][-1];self.assertEqual(row['water'],47.1);self.assertEqual(row['L5'],-1.4);self.assertNotIn('room_upper',row);self.assertIsNone(row['L2']);self.assertEqual(row['source'],'extended');self.assertTrue(row['extended_conditions_stable']);self.assertIsNone(by_key['calibration_number_display'].native_value)
                self.assertEqual(set(row['field_captures']),{'display','L1','L5'})
                self.assertEqual(row['field_captures']['L1']['power'],0)
                self.assertTrue(row['field_captures']['L5']['continuous'])
                self.assertEqual(by_key['kalibrierung_lernstatus'].extra_state_attributes['letzte_messung']['time'],row['time'])
                with self.assertRaises(HAError):await by_key['extended_save'].async_press()
                display=by_key['calibration_number_display']; l1=by_key['calibration_number_L1']; l5=by_key['calibration_number_L5']
                await display.async_set_native_value(54);self.assertEqual(display.native_value,54.)
                await l1.async_set_native_value(57.0);await l5.async_set_native_value(-3.2);n_rows=len(c3.db.data['rows'])
                with self.assertRaises(HAError):await display.async_set_native_value(999)
                self.assertIn('display',display.extra_state_attributes['eingabefehler']);self.assertEqual(l1.native_value,57.)
                with self.assertRaises(HAError):await by_key['extended_save'].async_press()
                self.assertEqual(len(c3.db.data['rows']),n_rows)
                await display.async_set_native_value(54);await by_key['extended_save'].async_press()
                self.assertEqual(len(c3.db.data['rows']),n_rows+1);self.assertEqual(c3.db.data['rows'][-1]['water'],54.);self.assertEqual(c3.db.data['rows'][-1]['L5'],-3.2);self.assertIsNone(display.native_value)
                self.assertNotIn('manual_temperature',by_key)
                self.assertNotIn('messung_speichern',by_key)
                self.assertEqual(by_key['fault_input']._attr_entity_category,'diagnostic')
                self.assertEqual(by_key['counter_input_L6']._attr_entity_category,'config')
                values={'display':54,'L1':57,'L2':55.0,'L3':'54','L4':'14,5','L5':-2}
                for key,value in values.items():
                    e=by_key['calibration_number_'+key];self.assertIsNone(e.native_value)
                    self.assertEqual(e._attr_native_step,.1);await e.async_set_native_value(value)
                n=len(c3.db.data['rows']);await by_key['extended_save'].async_press()
                r=c3.db.data['rows'][-1];self.assertEqual(len(c3.db.data['rows']),n+1)
                self.assertEqual([r[k] for k in values],[54,57,55,54,14.5,-2]);self.assertEqual(r['water'],54)
                for key in values:self.assertIsNone(by_key['calibration_number_'+key].native_value)
                with self.assertRaises(HAError):await by_key['extended_save'].async_press()
                await by_key['calibration_number_display'].async_set_native_value(53)
                await by_key['calibration_number_L5'].async_set_native_value(0)
                self.assertEqual(by_key['calibration_number_L5'].native_value,0)
                await by_key['extended_clear'].async_press()
                self.assertIsNone(by_key['calibration_number_L5'].native_value)
                self.assertEqual(len(c3.db.data['rows']),n+1)
                await by_key['calibration_number_display'].async_set_native_value(54)
                await by_key['extended_save'].async_press()
                self.assertIsNone(c3.db.data['rows'][-1]['L5']);self.assertEqual(c3.db.data['rows'][-1]['water'],54)
                # Grouped dashboard card uses actual IDs from the current entry registry.
                registry=types.SimpleNamespace(async_get_entity_id=lambda domain, integration, uid:domain+'.'+uid)
                from homeassistant.helpers import entity_registry as er
                with patch.object(er,'async_get',return_value=registry):await by_key['calibration_card_export'].async_press()
                with patch.object(er,'async_get',return_value=registry):await by_key['dashboard_cards_export'].async_press()
                self.assertEqual(len(list(Path(tmp).glob('dodena_dashboard_'+entry.entry_id+'_*.yaml'))),9)
                import json
                card=json.loads((Path(tmp)/('dodena_kalibrierungskarte_'+entry.entry_id+'.yaml')).read_text())
                self.assertEqual(card['type'],'entities');self.assertIn('number.'+entry.entry_id+'_calibration_number_display',[r.get('entity') for r in card['entities']])
                await by_key['operation_mode'].async_select_option('BOOST');self.assertEqual(c3.db.data['operation_mode'],'boost')
                states[config['power']]=state(1450,'W');clock.value+=timedelta(seconds=30);await c3.update()
                self.assertEqual(c3.values['leistung_wp'],250);self.assertEqual(c3.values['leistung_heizstab'],1200)
                for _ in range(12):clock.value+=timedelta(seconds=30);await c3.update()
                await c3.manual_measurement(52);self.assertTrue(c3.db.data['rows'][-1]['combo_eligible']);self.assertFalse(c3.db.data['rows'][-1]['usable'])
                states[config['power']]=state(1200,'W');clock.value+=timedelta(seconds=30);await c3.update();self.assertTrue(c3.pauses.active)
                await by_key['fault_input'].async_set_value('H4');self.assertIn('blockiert',c3.values['fehlerbeschreibung']);await by_key['counter_input_L6'].async_set_value('123');self.assertEqual(c3.values['intern_L6'],123)
                await by_key['entkalkung'].async_press();self.assertIn('entkalkung',c3.db.data['maintenance'])
                for key in ('kennlinie','abkuehlkennlinie','heizstabkennlinie','interne_aufheizung','interne_abkuehlung','interne_abkuehlung_relativ'):
                    self.assertTrue((await by_key[key].async_image()).startswith(b'<svg'))
                await c3.stop();c4=coordinator.Core(hass,entry);c4.db.store.data=copy.deepcopy(c3.db.store.data);await c4.start()
                self.assertEqual(c4.db.data['operation_mode'],'boost');self.assertEqual(c4.db.data['rows'],c3.db.data['rows']);self.assertEqual(c4.db.data['maintenance'],c3.db.data['maintenance']);await c4.stop()
                # V0.1.8: reload with NFC mapping, route actual event handler, then test fan end via Core.sample.
                entry.options['nfc_tags']={'green':'tag-green','auto':'tag-auto'}
                c5=coordinator.Core(hass,entry);c5.db.store.data=copy.deepcopy(c4.db.store.data);await c5.start()
                event=types.SimpleNamespace(data={'tag_id':'tag-green','device_id':'scanner'})
                with patch.object(coordinator,'confirm_scan',new_callable=AsyncMock) as confirmation:
                    await c5.on_tag(event);await c5.on_tag(event)
                    self.assertEqual(c5.db.data['operation_mode'],'green');self.assertEqual(c5.db.data['operation_origin'],'nfc');confirmation.assert_awaited_once_with(c5,'scanner','green')
                    self.assertEqual(c5.db.data['operation_history'][-1]['origin'],'nfc')
                states[config['power']]=state(270,'W');clock.value+=timedelta(seconds=30);await c5.update()
                for _ in range(32):clock.value+=timedelta(seconds=30);await c5.update()
                await c5.manual_measurement(55)
                n=len(c5.db.data['references'])
                states[config['power']]=state(30,'W');clock.value+=timedelta(seconds=30);await c5.update()
                self.assertTrue(c5.pauses.active);self.assertEqual(len(c5.db.data['references']),n)
                for _ in range(2):clock.value+=timedelta(seconds=30);await c5.update()
                states[config['power']]=state(0,'W');clock.value+=timedelta(seconds=30);await c5.update()
                for _ in range(10):clock.value+=timedelta(seconds=30);await c5.update()
                self.assertFalse(c5.pauses.active);self.assertEqual(len(c5.db.data['references']),n+1)
                ref=c5.db.data['references'][-1];self.assertEqual(ref['weight'],1);self.assertEqual(ref['water'],55);self.assertEqual(ref['power'],270);self.assertEqual(ref['fan_seconds'],90)
                await c5.change('enabled',False)
                states[config['power']]=state(270,'W');clock.value+=timedelta(seconds=30);await c5.update()
                for _ in range(32):clock.value+=timedelta(seconds=30);await c5.update()
                states[config['power']]=state(0,'W');clock.value+=timedelta(seconds=30);await c5.update()
                for _ in range(11):clock.value+=timedelta(seconds=30);await c5.update()
                self.assertEqual(len(c5.db.data['references']),n+1)
                await c5.stop()
                c6=coordinator.Core(hass,entry);c6.db.store.data=copy.deepcopy(c5.db.store.data);await c6.start()
                self.assertEqual(c6.db.data['operation_mode'],'green');self.assertEqual(c6.db.data['references'],c5.db.data['references']);await c6.stop()
                # Two concurrently loaded coordinators, common phone, different sources and NFC tags.
                c7=coordinator.Core(hass,entry);c7.db.store.data=copy.deepcopy(c6.db.store.data);await c7.start()
                other_config={**config,'device_name':'Zweiter Speicher','isolated_csv':True,'power':'sensor.second_power','energy':'sensor.second_energy','profile':'generic','nfc_tags':{'auto':'tag-second'}}
                second=types.SimpleNamespace(entry_id='second',data=other_config,options={})
                states[other_config['power']]=state(0,'W');states[other_config['energy']]=state(4,'kWh')
                c8=coordinator.Core(hass,second);await c8.start();hass.data[DOMAIN]={entry.entry_id:c7,second.entry_id:c8}
                self.assertTrue(c8.db.data['enabled']);self.assertFalse(c8.db.data['push_heating']);self.assertEqual(c8.db.data['rows'],[])
                self.assertEqual(c8.values['calibration_interval_heating'],30);self.assertEqual(c8.values['calibration_interval_cooling'],30)
                self.assertNotEqual(c7.signal,c8.signal);self.assertNotEqual(c7.notifications.tag,c8.notifications.tag)
                old_rows=copy.deepcopy(c7.db.data['rows']);old_csv=(Path(tmp)/'warmwasser_kalibrierung_dodena.csv').read_bytes()
                self.assertTrue((Path(tmp)/'warmwasser_kalibrierung_dodena_second.csv').is_file())
                await c7.request_measurement();await c8.request_measurement()
                first_token,second_token=c7.notifications.token,c8.notifications.token
                self.assertNotEqual(first_token,second_token)
                ev=types.SimpleNamespace(data={'action':second_token,'reply_text':'42,5','device_id':'test'})
                await asyncio.gather(c7.on_reply(ev),c8.on_reply(ev));self.assertEqual(c8.db.data['rows'][-1]['water'],42.5)
                self.assertEqual(c8.values['temperatur_geschaetzt'],42.5);self.assertEqual(c7.notifications.token,first_token)
                self.assertEqual(c7.db.data['rows'],old_rows);self.assertEqual((Path(tmp)/'warmwasser_kalibrierung_dodena.csv').read_bytes(),old_csv)
                tag=types.SimpleNamespace(data={'tag_id':'tag-second','device_id':'scanner'})
                with patch.object(coordinator,'confirm_scan',new_callable=AsyncMock) as confirmation:
                    await asyncio.gather(c7.on_tag(tag),c8.on_tag(tag));confirmation.assert_awaited_once_with(c8,'scanner','auto')
                self.assertEqual(c7.db.data['operation_mode'],'green');self.assertEqual(c8.db.data['operation_mode'],'auto')
                self.assertEqual(c8.db.data['rows'][-1]['estimate_version'],'0.1.16');self.assertEqual(c8.values['vorhersage_anzahl'],1)
                # V0.1.13: actual per-instance correction button, CSV, persistence and short restart.
                buttons=[];await importlib.import_module(DOMAIN+'.button').async_setup_entry(hass,second,buttons.extend)
                correction=next(e for e in buttons if e.key=='confirm_last_no_draw')
                self.assertEqual(correction._attr_unique_id,'second_confirm_last_no_draw')
                correction_before=copy.deepcopy(c8.db.data)
                with patch.object(c8.db,'save',new_callable=AsyncMock,side_effect=OSError('disk error')):
                    with self.assertRaises(OSError):await correction.async_press()
                self.assertEqual(c8.db.data,correction_before)
                await correction.async_press();self.assertTrue(c8.db.data['rows'][-1]['no_draw']);self.assertEqual(c8.values['messung_korrekturen'],1)
                await correction.async_press();self.assertEqual(c8.values['messung_korrekturen'],1)
                self.assertEqual(c7.db.data['rows'],old_rows);self.assertEqual((Path(tmp)/'warmwasser_kalibrierung_dodena.csv').read_bytes(),old_csv)
                with (Path(tmp)/'warmwasser_kalibrierung_dodena_second.csv').open(encoding='utf-8-sig') as f:
                    corrected=list(csv.DictReader(f,delimiter=';'))[-1]
                self.assertEqual(corrected['no_draw'],'True');self.assertTrue(corrected['no_draw_corrected_at'])
                checkpoint_session=c8.cooling.session;anchor=c8.cooling.last_measurement
                await c8.stop();clock.value+=timedelta(seconds=30)
                resumed=coordinator.Core(hass,second);resumed.db.store.data=copy.deepcopy(c8.db.store.data);await resumed.start()
                self.assertEqual(resumed.cooling.session,checkpoint_session);self.assertEqual(resumed.cooling.last_measurement,anchor)
                self.assertTrue(resumed.db.data['rows'][-1]['no_draw']);self.assertEqual(resumed.values['messung_korrekturen'],1)
                c8=resumed;hass.data[DOMAIN][second.entry_id]=c8
                # Learning pause records real values without changing the model; persistence on restart.
                await c8.change('enabled',False);clock.value+=timedelta(seconds=30);await c8.manual_measurement(42)
                self.assertFalse(c8.db.data['enabled']);self.assertEqual(c8.db.data['rows'][-1]['learning_deferred'],1)
                await c8.stop();restored=coordinator.Core(hass,second);restored.db.store.data=copy.deepcopy(c8.db.store.data);await restored.start()
                self.assertFalse(restored.db.data['enabled']);self.assertEqual(restored.db.data['rows'],c8.db.data['rows'])
                await restored.change('enabled',True);self.assertTrue(restored.db.data['enabled']);await restored.stop();await c7.stop()
                # V0.1.10: repair a previously confirmed Generic-to-Ariston profile migration
                # through the real coordinator startup/export/restart path, not only pure helpers.
                from test_v0110 import fixture,PROFILE
                repair_config={**config,'device_name':'Migrationsprüfung','isolated_csv':True,'power':'sensor.repair_power','energy':'sensor.repair_energy','profile':PROFILE,'legacy_green':False}
                repair_entry=types.SimpleNamespace(entry_id='repair',data=repair_config,options={})
                states[repair_config['power']]=state(0,'W');states[repair_config['energy']]=state(10,'kWh')
                repair=coordinator.Core(hass,repair_entry);repair.db.store.data=fixture();await repair.start()
                self.assertEqual(repair.db.data['references'][0]['profile'],PROFILE);self.assertEqual(repair.db.data['references'][0]['profile_original'],'generic')
                self.assertEqual(repair.values['modell_messbereich_manuell'],'201–249 W');self.assertEqual(repair.values['modell_referenzbereich'],'201–281 W');self.assertEqual(repair.values['modell_fitbereich'],'201–281 W');self.assertEqual(repair.values['modell_fit_referenzgewicht'],1.)
                self.assertEqual(len(repair.db.data['rows']),8);self.assertEqual(len(repair.db.data['references']),1)
                with (Path(tmp)/'warmwasser_kalibrierung_dodena_repair.csv').open(encoding='utf-8-sig',newline='') as f: exported=list(csv.DictReader(f,delimiter=';'))
                self.assertEqual(len(exported),9);ref=next(r for r in exported if r['source']=='automatic_end');self.assertEqual(ref['profile_original'],'generic');self.assertEqual(ref['weight'],'1.0')
                await repair.stop();r2=coordinator.Core(hass,repair_entry);r2.db.store.data=copy.deepcopy(repair.db.store.data);await r2.start()
                self.assertEqual(r2.db.data['references'],repair.db.data['references']);self.assertEqual(r2.values['modell_fitbereich'],'201–281 W');self.assertEqual(len(r2.db.data['rows']),8);await r2.stop()
                # V0.1.16: real coordinator paths for long standby/heat restarts,
                # startup sensor availability, observed runtime, and physical changes.
                cycle_entry=types.SimpleNamespace(entry_id='cycle-check',data={**config,'isolated_csv':True},options={})
                states[config['power']]=state(0,'W');states[config['energy']]=state(300,'kWh');states[config['room']]=state(12,'°C');states[config['supply']]=state('on')
                cc=coordinator.Core(hass,cycle_entry);await cc.start();await cc.manual_measurement(54)
                cid=cc.physical_cycle['id'];segment=cc.cooling.session
                await cc.stop();clock.value+=timedelta(minutes=30)
                cc2=coordinator.Core(hass,cycle_entry);cc2.db.store.data=copy.deepcopy(cc.db.store.data);await cc2.start()
                self.assertEqual(cc2.physical_cycle['id'],cid);self.assertNotEqual(cc2.cooling.session,segment)
                self.assertIsNone(cc2.cooling.last_measurement);self.assertFalse(cc2.no_draw_available(clock.value));self.assertEqual(cc2.physical_cycle['gap_seconds'],1800)
                self.assertEqual(cc2.db.data.get('cooling_session_ends',[]),cc.db.data.get('cooling_session_ends',[]))
                self.assertEqual(cc2.values['betriebszyklus_status'],'Plausibel fortgesetzt')
                clock.value+=timedelta(seconds=30);states[config['power']]=state(240,'W');await cc2.update()
                heat_id=cc2.physical_cycle['id'];heat_start=cc2.heat_start;pump_start=cc2.cycle_start
                for i in range(10):
                    clock.value+=timedelta(seconds=30);states[config['energy']]=state(300+(i+1)*.002,'kWh');await cc2.update()
                await cc2.manual_measurement(40)
                observed=cc2.physical_cycle['observed_pump_seconds'];stats=cc2.db.data['periods']['tag']['cycles'];raw_rows=copy.deepcopy(cc2.db.data['rows']);await cc2.stop()
                clock.value+=timedelta(seconds=120);states[config['energy']]=state(300.028,'kWh')
                cc3=coordinator.Core(hass,cycle_entry);cc3.db.store.data=copy.deepcopy(cc2.db.store.data);await cc3.start()
                self.assertEqual(cc3.physical_cycle['id'],heat_id);self.assertEqual(cc3.heat_start,heat_start);self.assertEqual(cc3.cycle_start,pump_start)
                self.assertEqual(cc3.physical_cycle['observed_pump_seconds'],observed);self.assertEqual(cc3.pauses.stable_runtime(clock.value.timestamp()),0)
                self.assertFalse(cc3.db.data['heat_interval']['valid']);self.assertEqual(cc3.db.data['periods']['tag']['cycles'],stats);self.assertEqual(cc3.db.data['rows'],raw_rows)
                self.assertTrue(cc3.performance.cycle['observation_gap']);await cc3.stop()
                clock.value+=timedelta(seconds=120);states[config['power']]=state('unavailable','W');states[config['energy']]=state(300.036,'kWh')
                cc4=coordinator.Core(hass,cycle_entry);cc4.db.store.data=copy.deepcopy(cc3.db.store.data);await cc4.start()
                self.assertIsNotNone(cc4.pending_cycle);self.assertEqual(cc4.values['betriebszyklus_status'],'Warte auf Eingangsdaten')
                clock.value+=timedelta(seconds=30);states[config['power']]=state(240,'W');states[config['energy']]=state(300.038,'kWh');await cc4.update()
                self.assertIsNone(cc4.pending_cycle);self.assertEqual(cc4.physical_cycle['id'],heat_id);self.assertEqual(cc4.cycle_start,pump_start);self.assertEqual(cc4.heat_start,heat_start)
                self.assertEqual(cc4.physical_cycle['observed_pump_seconds'],observed);self.assertEqual(cc4.db.data['periods']['tag']['cycles'],stats)
                await cc4.stop();clock.value+=timedelta(seconds=30);states[config['power']]=state(0,'W')
                cc5=coordinator.Core(hass,cycle_entry);cc5.db.store.data=copy.deepcopy(cc4.db.store.data);await cc5.start()
                self.assertNotEqual(cc5.physical_cycle['id'],heat_id);self.assertEqual(cc5.physical_cycle['phase'],'cooling');await cc5.stop()

                self.assertTrue(all(call.args[0] in ('persistent_notification','notify') for call in hass.services.async_call.call_args_list))
            finally:storage.Store=old_store
