import test_core
import math
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from dodena_brauchwasser_wp.const import DEFAULTS
from dodena_brauchwasser_wp.instances import conflict, name, paths
from dodena_brauchwasser_wp.quality import errors, valid_fit, needs_measurement, quiet, training_rows, confidence
from dodena_brauchwasser_wp.environment import sample, values, warning_flags, comparison
from dodena_brauchwasser_wp.cooling import Cooling, intervals, learn_loss
from dodena_brauchwasser_wp.notifications import Notifications
from dodena_brauchwasser_wp.source_calibration import train_sources
from dodena_brauchwasser_wp.thermal import observe
from dodena_brauchwasser_wp.reference import References
import test_v018

BASE=datetime(2026,12,1,7,tzinfo=timezone.utc)
def entry(id,**data):return types.SimpleNamespace(entry_id=id,data=data,options={})
def snap(sec,mode='Standby',power=0,room=11,upper=None,humidity=None):return dict(ts=(BASE+timedelta(seconds=sec)).timestamp(),mode=mode,power=power,room=room,room_upper=upper,humidity=humidity,supply='on')

class Instances019(unittest.TestCase):
    def test_paths_stable(self):
        a=entry('legacy'); b=entry('new1',isolated_csv=True); c=entry('new2',isolated_csv=True)
        self.assertEqual(paths(a),('warmwasser_kalibrierung.csv','warmwasser_kalibrierung_dodena.csv'))
        self.assertEqual(len(set(paths(a)+paths(b)+paths(c))),6)
        before=paths(b); b.options['device_name']='Anderer Name'; self.assertEqual(paths(b),before)
        self.assertEqual(name(b),'Anderer Name')
    def test_conflicts(self):
        a=entry('a',power='sensor.p',energy='sensor.e',device_name='Boiler 1',nfc_tags={'green':'a'},phones=['notify.mobile_app_x'])
        self.assertEqual(conflict([a],{'power':'sensor.p'}),'duplicate_source')
        self.assertEqual(conflict([a],{'energy':'sensor.e'}),'duplicate_source')
        self.assertEqual(conflict([a],{'nfc_tags':{'auto':'a'}}),'nfc_duplicate')
        self.assertEqual(conflict([a],{'device_name':' boiler 1 '}),'duplicate_name')
        self.assertIsNone(conflict([a],{'power':'sensor.other','nfc_tags':{'auto':'b'},'phones':['notify.mobile_app_x']}))
        self.assertIsNone(conflict([a],a.data,'a'))
        a.options['power']='sensor.changed'; self.assertEqual(conflict([a],{'power':'sensor.changed'}),'duplicate_source')

class Validation019(unittest.TestCase):
    def test_error_statistics(self):
        v=errors([{}, {'error_before':-2.0},{'error_before':'4.0'},{'error_before':0}]);self.assertEqual(v,{'vorhersage_anzahl':3,'vorhersage_mae':2,'vorhersage_median':2,'vorhersage_max':4})
        self.assertIsNone(errors([{}])['vorhersage_mae'])
    def test_validation_loss_and_recovery(self):
        model=dict(a=-30,b=.3,pmin=180,pmax=280,rmin=10,rmax=13,validated_until=BASE.timestamp())
        rows=[]
        for day in (1,2):
            for i in range(3):
                run=600+600*i;rows.append(dict(time=(BASE+timedelta(days=day,seconds=run)).isoformat(),water=55,power=200,room=11,runtime=run,mode='Waermepumpe',usable=True))
        self.assertFalse(valid_fit(model,rows));self.assertTrue(valid_fit(model,rows[:3]))
        for r in rows:r['water']=30
        self.assertTrue(valid_fit(model,rows));self.assertFalse(valid_fit(None,rows))
    def test_independent_models(self):
        c=types.SimpleNamespace(db=types.SimpleNamespace(data={'enabled':True,'push_heating':True,'push_cooling':True,'wp_validated':True}),model={})
        self.assertFalse(needs_measurement(c,'Waermepumpe'));self.assertTrue(needs_measurement(c,'Standby'))
        self.assertTrue(needs_measurement(c,'Heizstab'));self.assertTrue(needs_measurement(c,'Kombibetrieb'))
        c.db.data.update(loss_model={'validated':True},cop_model={'heater_validated':True},combo_validated=True)
        for mode in ('Standby','Waermepumpe','Heizstab','Kombibetrieb'):self.assertFalse(needs_measurement(c,mode))
        c.db.data['wp_validated']=False; self.assertTrue(needs_measurement(c,'Waermepumpe'))
        c.db.data['enabled']=False; self.assertFalse(needs_measurement(c,'Waermepumpe'))
    def test_pause_defers_not_deletes(self):
        rows=[{'water':50},{'water':51,'learning_deferred':1},{'water':52,'learning_deferred':2}]
        d={'enabled':False,'learning_generation':2};self.assertEqual(training_rows(d,rows),rows[:2]);self.assertEqual(len(rows),3)
        d['enabled']=True;self.assertEqual(training_rows(d,rows),rows)
    def test_confidence(self):
        self.assertIn('Entnahmen unbekannt',confidence('anything','Standby'));self.assertIn('validierter Arbeitsbereich',confidence('Validierte Kennlinie','Waermepumpe'))
    def test_smooth_unobserved_restart(self):
        d={'thermal':dict(temperature=53,ts=1000,mode='Standby',power=0)}
        s=dict(ts=1030,mode='Waermepumpe',power=190,room=11)
        value,*_=observe(d,[],None,s,60,DEFAULTS);self.assertGreater(value,52);self.assertLess(value,53)
        # A real reading must still override a bad estimate immediately.
        r=dict(time=BASE.isoformat(),water=24,power=190,room=11,mode='Waermepumpe',runtime=60,usable=True)
        self.assertEqual(observe(d,[r],None,dict(s,ts=1060),90,DEFAULTS)[0],24)
    def test_cooling_chain_and_validation(self):
        rows=[]
        for day in range(3):
            for i in range(9):
                h=i/2;t=11+44*math.exp(-h/116.3)
                rows.append(dict(time=(BASE+timedelta(days=day,hours=h)).isoformat(),mode='Standby',water=t,cooling_session=str(day),cooling_room_integral=11*h*3600,no_draw=i>0))
        m=learn_loss(rows,100);self.assertTrue(m['validated']);self.assertAlmostEqual(m['u'],1)
        self.assertTrue(all(x['hours']>=1 for x in m['intervals']))
        for r in rows:
            if r['cooling_session']=='2':r['no_draw']=False
        self.assertFalse(learn_loss(rows,100)['validated'])
    def test_no_draw_chain_break(self):
        rows=[dict(time=(BASE+timedelta(minutes=30*i)).isoformat(),mode='Standby',water=t,cooling_session='a',cooling_room_integral=11*i*1800,no_draw=no) for i,(t,no) in enumerate([(55,False),(54.9,True),(40,False),(39.9,True)])]
        self.assertEqual(intervals(rows,100),[])
    def test_heater_held_out_cycle(self):
        rows=[]
        for day in range(3):
            for i in range(3):
                rows.append(dict(time=(BASE+timedelta(days=day,minutes=i*30)).isoformat(),profile='generic',mode='Heizstab',water=25+i*2,heat_runtime=i*1800,heat_no_draw=i>0,heat_interval_valid=True,interval_wp_wh=0,interval_heater_wh=250,interval_loss_wh=10))
        self.assertTrue(train_sources(rows,100)['heater_validated']);self.assertFalse(train_sources(rows[:3],100)['heater_validated'])
        rows[-1]['water']=rows[-2]['water']+1.1;self.assertFalse(train_sources(rows,100)['heater_validated'])

class Environment019(unittest.TestCase):
    def test_proxies_limits_and_runtime(self):
        d={};a=snap(0,'Waermepumpe',230,11,9,65);sample(d,None,a,DEFAULTS,False)
        b=snap(30,'Nebenaggregate',30,11,9.5,65);sample(d,a,b,DEFAULTS,True)
        self.assertEqual(values(d,b,DEFAULTS)['luftindikator'],11)
        self.assertEqual(warning_flags(b,DEFAULTS),(False,True));self.assertEqual(d['environment_stats']['outside_seconds'],0)
        c=snap(300,'Waermepumpe',240,11,11);sample(d,b,c,DEFAULTS,False)
        self.assertEqual(d['environment_stats']['outside_seconds'],0);self.assertEqual(warning_flags(c,DEFAULTS),(False,True))
        self.assertEqual(comparison(d)['mean_room_at_pause'],11);self.assertNotIn('mean_room_upper_at_pause',comparison(d))
        self.assertEqual(comparison(d)['bands']['cool']['pauses'],1)
    def test_sensor_missing_and_above_max(self):
        d={};s=snap(0,room=None);sample(d,None,s,DEFAULTS,False);self.assertEqual(warning_flags(s,DEFAULTS),(None,None));self.assertIsNone(values(d,s,DEFAULTS)['luftindikator'])
        s=snap(30,room=13,upper=41);sample(d,None,s,DEFAULTS,False);self.assertEqual(warning_flags(s,DEFAULTS),(False,False));s=snap(60,room=41,upper=13);sample(d,None,s,DEFAULTS,False);self.assertEqual(warning_flags(s,DEFAULTS),(True,False))
    def test_reference_upper_air_guard(self):
        r=References();d={'enabled':True,'operation_mode':'green','rows':[]};old=None
        for i in range(15):
            sec=i*30;s=snap(sec,'Waermepumpe' if i<2 else 'Standby',270 if i<2 else 0,11,9)
            s['air_proxy']=9
            r.sample(d,old,s,1200,54,DEFAULTS,None);old=s
        self.assertEqual(d['references'][0]['weight'],.5);self.assertEqual(d['references'][0]['air_proxy'],9)

class Notify019(unittest.IsolatedAsyncioTestCase):
    def make(self,id='a',mode='Standby',home=True):
        c=types.SimpleNamespace(entry=entry(id,device_name=id),config={'phones':['notify.mobile_app_a']},db=types.SimpleNamespace(data={'enabled':True,'push_heating':True,'push_cooling':True}),model=None,home=home,current=snap(0,mode,230 if mode!='Standby' else 0),cycle_start=None,cooling=Cooling(),record=AsyncMock(),present_phones=lambda:['notify.mobile_app_a'],hass=types.SimpleNamespace(services=types.SimpleNamespace(async_call=AsyncMock())))
        c.cooling.sample(None,c.current,None,55,5)
        return c,Notifications(c)
    async def test_standby_without_prior_heating(self):
        c,n=self.make();self.assertFalse(c.cooling.observed_end);await n.tick(BASE);self.assertIsNotNone(n.token)
        first=n.token;await n.tick(BASE+timedelta(minutes=10));self.assertIsNone(n.token)
        await n.tick(BASE+timedelta(minutes=29));self.assertIsNone(n.token)
        await n.tick(BASE+timedelta(minutes=30));self.assertNotEqual(first,n.token);self.assertIsNotNone(n.token)
    async def test_validated_cooling_and_home(self):
        c,n=self.make(home=False);await n.tick(BASE);self.assertIsNone(n.token)
        c.home=True;c.db.data['loss_model']={'validated':True};await n.tick(BASE);self.assertIsNone(n.token)
        c.db.data['loss_model']['validated']=False;await n.tick(BASE);self.assertIsNotNone(n.token)
        c.db.data['push_cooling']=False;await n.tick(BASE+timedelta(seconds=30));self.assertIsNone(n.token)
    async def test_instance_tags_and_tokens(self):
        a,n=self.make('boiler_a');b,m=self.make('boiler_b');await n.tick(BASE);await m.tick(BASE)
        self.assertNotEqual(n.tag,m.tag);self.assertNotEqual(n.token,m.token)
        token=n.token;await m.reply({'action':token,'reply_text':'50'},BASE);b.record.assert_not_awaited()
        await n.reply({'action':token,'reply_text':'50'},BASE);a.record.assert_awaited_once();self.assertIsNotNone(m.token)
        self.assertEqual(a.hass.services.async_call.call_args.kwargs['blocking'],True)
    async def test_manual_when_learning_paused(self):
        c,n=self.make();c.db.data.update(enabled=False,push_cooling=False);await n.tick(BASE);self.assertIsNone(n.token)
        await n.tick(BASE,manual=True);self.assertIsNotNone(n.token)
        await n.reply({'action':n.token,'reply_text':'50'},BASE);c.record.assert_awaited_once()
    async def test_quiet_and_restart_throttle(self):
        c,n=self.make();c.config.update(quiet_start='22:00:00',quiet_end='08:00:00');await n.tick(BASE);self.assertIsNone(n.token)
        self.assertTrue(quiet(c.config,BASE));self.assertFalse(quiet({'quiet_start':'00:00','quiet_end':'00:00'},BASE))
        c.config['quiet_end']='06:00';c.db.data['last_request_or_measurement']=BASE.timestamp()-1200;await n.tick(BASE);self.assertIsNone(n.token)
        await n.tick(BASE+timedelta(minutes=10));self.assertIsNotNone(n.token)

class Config019(unittest.IsolatedAsyncioTestCase):
    async def test_multi_flow_tags(self):
        mod=test_v018.ConfigFlowTests().load_flow();flow=mod.Flow();flow.selected_profile='generic';flow.pending={'device_name':'Boiler 2','power':'sensor.other','energy':'sensor.other_e'}
        existing=entry('old',device_name='Boiler 1',power='sensor.old',energy='sensor.old_e',nfc_tags={'green':'a'})
        flow.hass=types.SimpleNamespace(config_entries=types.SimpleNamespace(async_entries=lambda _: [existing]))
        bad=await flow.async_step_nfc({'auto':'a'});self.assertEqual(bad['errors'],{'base':'nfc_duplicate'})
        good=await flow.async_step_nfc({'green':'b'});self.assertTrue(good['data']['isolated_csv']);self.assertEqual(good['title'],'Boiler 2')
    async def test_without_recipients(self):
        mod=test_v018.ConfigFlowTests().load_flow();d={**DEFAULTS,'device_name':'Boiler 2','power':'p','energy':'e','room':'r','phones':[],'person':None}
        states={k:types.SimpleNamespace(attributes={'unit_of_measurement':u}) for k,u in [('p','W'),('e','kWh'),('r','°C')]}
        hass=types.SimpleNamespace(states=states,services=types.SimpleNamespace(has_service=lambda *a:True))
        self.assertIsNone(mod.check(hass,d));d['phones']=['notify.mobile_app_a'];self.assertEqual(mod.check(hass,d),'presence_required')
