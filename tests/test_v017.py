"""Profile and hybrid-model regression tests. No physical device or HA runtime."""
import test_core
import unittest, tempfile, json, copy, csv
from pathlib import Path
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree as ET
from dodena_brauchwasser_wp.const import DEFAULTS
from dodena_brauchwasser_wp.profile_loader import PROFILES,load_profiles,resolve,scoped
from dodena_brauchwasser_wp.profile_validator import validate_profile
from dodena_brauchwasser_wp.operation import migrate,target_for,update_operation,next_program,observe_supply
from dodena_brauchwasser_wp.heat_sources import split,learn_heater,effective_heater,forecast
from dodena_brauchwasser_wp.source_calibration import project_combined,train_sources,cop_at,advance_interval
from dodena_brauchwasser_wp.extended_calibration import parse_draft,parse_field
from dodena_brauchwasser_wp.thermal import observe
from dodena_brauchwasser_wp.energy import advance,keys
from dodena_brauchwasser_wp.pauses import CompressorPauses
from dodena_brauchwasser_wp.csv_export import export
from dodena_brauchwasser_wp.charts import heating_chart,cooling_chart,heater_chart
from dodena_brauchwasser_wp.performance import Performance,compare
from dodena_brauchwasser_wp.model import classify,valid
from test_v016 import BASE,snap
PROFILE='ariston_nuos_primo_100'
C={**DEFAULTS,**PROFILES[PROFILE]['parameters'],'profile':PROFILE,'target':65}
FIELDS=PROFILES[PROFILE]['calibration_fields']
def sample(sec,p,expected=True):
    s,n=snap(sec,p); s.update(wp_expected=expected);s['wp_power'],s['heater_power']=split(p,s['mode']);return s,n
class ProfileTests(unittest.TestCase):
    def test_profiles(self):
        self.assertEqual(set(PROFILES),{'generic','ariston_nuos_primo_80',PROFILE});self.assertEqual(PROFILES['ariston_nuos_primo_80']['parameters']['volume'],80);self.assertEqual(FIELDS,['display','L1','L2','L3','L4','L5'])
        self.assertEqual(resolve(DEFAULTS,{'profile':PROFILE,'volume':110},{'wp_limit':54})['volume'],110);self.assertEqual(resolve(DEFAULTS,{}, {'profile':PROFILE})['cop_initial'],2.17)
    def test_invalid_profiles(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);original=PROFILES[PROFILE];(p/'a.json').write_text(json.dumps(original));(p/'b.json').write_text(json.dumps(original));(p/'c.json').write_text('{');(p/'d.json').write_text(json.dumps({**original,'parameters':[]}));(p/'e.json').write_text(json.dumps({**original,'parameters':{'wp_limit':65,'heater_limit':55}}));(p/'f.json').write_text(json.dumps({**original,'maintenance_events':['anode']}))
            with self.assertLogs(level='WARNING') as logs:r=load_profiles(d)
            self.assertEqual(list(r),[PROFILE]);self.assertEqual(len(logs.records),5)
    def test_legacy_confirmation(self):
        d={'rows':[{'water':24},{'water':30,'profile':'generic','operation_mode':'unknown'}]};migrate(d,C);self.assertNotIn('operation_mode',d['rows'][0]);migrate(d,{**C,'legacy_green':True});self.assertEqual(d['rows'][0]['water'],24);self.assertEqual(d['rows'][0]['operation_mode'],'green');self.assertEqual(d['operation_mode'],'green');self.assertEqual(len(scoped(d['rows'],PROFILE)),1);d['rows'].append({'water':34});migrate(d,{**C,'legacy_green':True});self.assertNotIn('profile',d['rows'][-1])
    def test_draft(self):
        v=parse_draft({'display':'42,36','L5':'-3,2'},FIELDS);self.assertEqual(v['display'],42.4);self.assertEqual(v['L5'],-3.2);self.assertIsNone(v['L1'])
        for value in ('nan','inf','text','1000'):
            with self.assertRaises(ValueError):parse_field('display',value)
        with self.assertRaises(ValueError):parse_draft({'L1':55},FIELDS)
class HybridTests(unittest.TestCase):
    def test_split_and_energy(self):
        self.assertEqual(split(1450,'Kombibetrieb'),(250,1200));self.assertEqual(split(450,'Unklar'),(None,None));self.assertEqual(split(1200,'Heizstab'),(0,1200));d={};a,n=sample(0,1450);b,n=sample(60,1450);advance(d,a,b,n);self.assertAlmostEqual(d['source_energy']['wp']+d['source_energy']['heater'],d['lifetime']['kombiniert'])
    def test_heater_learning(self):
        d={};s,_=sample(0,1180)
        for _ in range(10):learn_heater(d,s,C,60)
        self.assertEqual(effective_heater(d,{**C,'learn_heater':True}),1180);self.assertEqual(effective_heater(d,C),1200);self.assertEqual(effective_heater(d,{**C,'learn_heater':True,'heater_power':1250}),1250)
        before=copy.deepcopy(d);s,_=sample(0,1450);learn_heater(d,s,C,100);self.assertEqual(d,before)
    def test_wp_limit_and_heater_above_limit(self):
        for mode,p in [('Waermepumpe',250),('Heizstab',1200),('Kombibetrieb',1450)]:
            d={'thermal':dict(temperature=55.,ts=BASE.timestamp(),mode=mode,power=p,runtime=600)};s,_=sample(60,p);t,*_=observe(d,[],None,s,600,C)
            if mode=='Waermepumpe':self.assertLessEqual(t,55)
            else:self.assertGreater(t,55)
        d={'thermal':dict(temperature=62.,ts=BASE.timestamp(),mode='Waermepumpe',power=250,runtime=600)};s,_=sample(60,250);t,*_=observe(d,[],None,s,600,C);self.assertGreater(t,61)
    def test_pause_with_heater(self):
        tracker=CompressorPauses();d={};old=None
        for sec,p,expected in [(0,0,True),(30,1450,True),(60,1200,True),(90,1200,True),(120,1450,True)]:
            s,n=sample(sec,p,expected);resumed=tracker.sample(d,old,s,n);s['compressor_resumed']=resumed;advance(d,old,s,n);old=s
            if sec in (60,90):self.assertTrue(tracker.active)
        self.assertTrue(resumed);self.assertEqual(d['periods']['tag']['cycles'],1);self.assertEqual(d['compressor_pauses']['seconds'],60);self.assertEqual(d['periods']['tag']['wp_seconds'],30);self.assertEqual(d['periods']['tag']['heater_seconds'],90)
        s,n=sample(150,1200,False);tracker.sample(d,old,s,n);self.assertFalse(tracker.active)
    def test_combo_projection_separate(self):
        row=dict(time=BASE.isoformat(),mode='Kombibetrieb',power=1450,wp_power=250,water=52,room=11,runtime=400,stable_runtime=400,usable=False,combo_eligible=True);r=[row,dict(row,water=60),dict(row,wp_power=450),dict(row,combo_eligible=False)];copy_r=copy.deepcopy(r);p=project_combined(r,C);self.assertEqual(len(p),1);self.assertEqual(p[0]['power'],250);self.assertTrue(valid(p[0]));self.assertFalse(valid(row));self.assertEqual(r,copy_r)
    def test_learn_thermal(self):
        rows=[]
        for i in range(5):rows.append(dict(time=(BASE+timedelta(minutes=30*i)).isoformat(),profile=PROFILE,mode='Waermepumpe',water=25+i*2,room=11,heat_no_draw=True,heat_interval_valid=True,interval_wp_wh=100,interval_heater_wh=0,interval_loss_wh=10))
        m=train_sources(rows,100);self.assertAlmostEqual(m['cop'],2.426);self.assertEqual(m['cop_count'],4);self.assertEqual(cop_at(m,11,30,2.17),m['cop']);rows[-1]['heat_no_draw']=False;self.assertEqual(train_sources(rows,100)['cop_count'],3)
        for i,r in enumerate(rows):r.update(mode='Heizstab',interval_wp_wh=0,interval_heater_wh=250,heat_no_draw=True)
        m=train_sources(rows,100);self.assertAlmostEqual(m['heater_factor'],.9704);self.assertIsNone(m['cop'])
    def test_interval_invalid_gap_or_mode_change(self):
        d={};a,n=sample(0,1450);b,n=sample(60,1450);advance_interval(d,a,b,40);self.assertTrue(d['heat_interval']['valid']);self.assertAlmostEqual(d['heat_interval']['wp'],250/60);c,n=sample(90,1200);advance_interval(d,b,c,40);self.assertFalse(d['heat_interval']['valid']);d={};c,n=sample(240,1450);advance_interval(d,a,c,40);self.assertFalse(d['heat_interval']['valid'])
    def test_forecast(self):
        g=forecast(45,55,C,2,'green');self.assertEqual(g['heater_hours'],0);self.assertGreater(g['wp_hours'],0);a=forecast(45,65,C,2,'auto');self.assertGreater(a['heater_hours'],0);b=forecast(45,65,C,2,'boost');self.assertLess(b['hours'],a['hours']);self.assertEqual(forecast(60,65,C,2,'auto')['wp_hours'],0);self.assertLess(forecast(45,65,C,2,'auto',budget=2)['hours'],a['hours'])
class OperationTests(unittest.TestCase):
    def test_target(self):
        self.assertEqual(target_for({'operation_mode':'green'},C),55);self.assertEqual(target_for({'operation_mode':'auto'},C),65);self.assertEqual(target_for({'operation_mode':'off'},C),16);self.assertEqual(target_for({'operation_mode':'green','protection_state':'anti_possible','anti_enabled':True},C),65)
        c={**C,'p1_time':'08:00','p2_time':'18:00','p1_target':48,'p2_target':60};self.assertEqual(next_program(BASE,c,'p1_p2'),('p1',1));self.assertEqual(target_for({'operation_mode':'p1_p2'},c,BASE),48)
    def boost(self,measurement):
        d={'operation_mode':'boost','rows':[]};a,n=sample(0,1450);b,n=sample(30,1450);update_operation(d,C,a,b,n,64,False)
        if measurement:d['rows'].append(dict(time=n.isoformat(),water=65))
        for sec in range(60,391,30):
            c,n=sample(sec,0);update_operation(d,C,b,c,n,65,False);b=c
        return d
    def test_boost_confirmed(self):
        d=self.boost(True);self.assertEqual(d['operation_mode'],'auto');self.assertEqual(d['operation_origin'],'inferred_boost_end')
    def test_boost_unconfirmed(self):
        d=self.boost(False);self.assertEqual(d['operation_mode'],'boost');self.assertTrue(d['boost_confirmation_needed'])
    def test_protection_and_supply(self):
        d={'operation_mode':'off'};a,n=sample(0,0);b,n=sample(30,1200);update_operation(d,C,a,b,n,5,False);self.assertEqual(d['protection_state'],'frost');self.assertFalse(d['protection_history'][0]['confirmed']);d={};b['supply']='off';observe_supply(d,a,b);c,n=sample(60,0);observe_supply(d,b,c);self.assertEqual(d['learning_until'],c['ts']+8*86400)
    def test_observed_cycles(self):
        perf=Performance();d={};old=None
        for sec in range(0,421,30):
            p=1450 if 30<=sec<120 else 0;s,n=sample(sec,p);perf.sample(d,old,s,n,C);old=s
        self.assertEqual(d['compressor_starts']['total'],1);self.assertEqual(len(d['observed_cycles']),1);self.assertAlmostEqual(d['observed_cycles'][0]['energy_wh'],1450*90/3600)
class ExportTests(unittest.TestCase):
    def test_csv_and_images(self):
        r=dict(time=BASE.isoformat(),water=45.2,display=45.2,L1=42,L2=41,L3=45,L4=10.4,L5=-2.2,mode='Kombibetrieb',power=1450,wp_power=250,heater_power=1200,room=11,room_upper=10.8,usable=False,runtime=600,stable_runtime=600,combo_eligible=True,source='extended',profile=PROFILE,operation_mode='green',field_capture_times={'display':BASE.timestamp()});rows=[r]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'data.csv';export(p,rows,[])
            with p.open(encoding='utf-8-sig') as f:v=next(csv.DictReader(f,delimiter=';'))
            self.assertEqual(v['L5'],'-2.2');self.assertEqual(v['room_upper'],'10.8');self.assertEqual(json.loads(v['field_capture_times'])['display'],BASE.timestamp());self.assertEqual(v['operation_mode'],'green')
        for x in (heating_chart(rows,[],None,[],{'raumtemperatur':11},C),cooling_chart(rows,{}, {'einschalttemperatur':None},C),heater_chart(rows,{},C)):ET.fromstring(x)
