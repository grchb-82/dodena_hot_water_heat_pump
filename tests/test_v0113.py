"""V0.1.13 regression: audited correction, restart continuity and parallel models."""
import test_core
import copy
import csv
import json
import math
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from xml.etree import ElementTree as ET
from dodena_brauchwasser_wp.const import DEFAULTS
from dodena_brauchwasser_wp.cooling import Cooling,learn_loss
from dodena_brauchwasser_wp.cooling_resume import checkpoint,restore
from dodena_brauchwasser_wp.measurement_correction import confirm,latest_real
from dodena_brauchwasser_wp.internal_models import train
from dodena_brauchwasser_wp.internal_charts import heating_chart,cooling_chart
from dodena_brauchwasser_wp.source_calibration import train_sources
from dodena_brauchwasser_wp.csv_export import export
from dodena_brauchwasser_wp.calibration_card import build_card

BASE=datetime(2026,12,1,7,tzinfo=timezone.utc)
PROFILE='ariston_nuos_primo_100'
CONFIG={**DEFAULTS,'profile':PROFILE,'power':'sensor.wp','energy':'sensor.energy','room':'sensor.air','supply':'switch.wp','volume':100}

def row(i,**kw):
    return dict(time=(BASE+timedelta(hours=i)).isoformat(),water=55-i*.5,profile=PROFILE,mode='Standby',source='manual',no_draw=False,cooling_session='a',cooling_room_integral=i*3600*10,room=10,**kw)

def extended(i,**kw):
    r=row(i);r.update(source='extended',display=r['water'],L1=r['water']+1,L2=r['water']-2,L3=r['water']-.5,L4=12,L5=7,extended_conditions_stable=True)
    t=(BASE+timedelta(hours=i)).timestamp();r['field_capture_times']={f:t-15 for f in ('display','L1','L2','L3','L4','L5')};r.update(kw);return r

def snap(t,**kw):
    r=dict(ts=BASE.timestamp()+t,mode='Standby',room=10.,power=0.,energy=10.,supply='on');r.update(kw);return r

class Correction(unittest.TestCase):
    def test_latest_by_timestamp_and_no_references(self):
        a,b=row(0),row(1);ref=dict(row(2),source='automatic_end',mode='Inferred reference')
        d={'rows':[b,ref,a],'references':[{'ts':1,'weight':1}]};orig=copy.deepcopy(d)
        self.assertTrue(confirm(d,PROFILE,BASE));self.assertTrue(b['no_draw']);self.assertEqual(a,orig['rows'][2]);self.assertEqual(ref,orig['rows'][1]);self.assertEqual(d['references'],orig['references'])
        self.assertFalse(confirm(d,PROFILE,BASE));self.assertEqual(len(d['measurement_corrections']),1)
        self.assertFalse(b['no_draw_original']);self.assertEqual(b['no_draw_corrected_at'],BASE.isoformat())
    def test_cooling_relearn_only_with_continuity(self):
        a,b=row(0),row(2);d={'rows':[a,b]};self.assertEqual(learn_loss(d['rows'],100)['count'],0)
        confirm(d,PROFILE,BASE);self.assertEqual(learn_loss(d['rows'],100)['count'],1)
        b['cooling_session']='different';self.assertEqual(learn_loss(d['rows'],100)['count'],0)
    def test_heat_confirmation(self):
        a=dict(row(0),mode='Heizstab',water=25);b=dict(row(1),mode='Heizstab',water=30,heat_no_draw=False,heat_interval_valid=True,interval_wp_wh=0,interval_heater_wh=600,interval_loss_wh=5)
        d={'rows':[a,b]};self.assertEqual(train_sources(d['rows'],100)['heater_count'],0);confirm(d,PROFILE,BASE);self.assertTrue(b['heat_no_draw']);self.assertEqual(train_sources(d['rows'],100)['heater_count'],1)
    def test_heat_invalid_interval_or_capture(self):
        for extra in ({'heat_interval_valid':False},{'extended_conditions_stable':False},{'interval_heater_wh':None}):
            a=dict(row(0),mode='Heizstab');b=dict(row(1),mode='Heizstab',heat_no_draw=False,heat_interval_valid=True,interval_wp_wh=0,interval_heater_wh=600,interval_loss_wh=5);b.update(extra)
            confirm({'rows':[a,b]},PROFILE,BASE);self.assertFalse(b['heat_no_draw']);self.assertTrue(b['no_draw'])
    def test_profile_and_ambiguity(self):
        for rows in ([],[row(1),row(1)],[dict(row(1),profile='generic')]):
            d={'rows':rows};before=copy.deepcopy(d)
            with self.assertRaises(ValueError):confirm(d,PROFILE,BASE)
            self.assertEqual(d,before)
    def test_csv_and_card(self):
        d={'rows':[row(0),row(1)]};confirm(d,PROFILE,BASE)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'out.csv';export(path,d['rows'],[])
            with path.open(encoding='utf-8-sig') as f: rows=list(csv.DictReader(f,delimiter=';'))
            self.assertEqual(rows[-1]['no_draw'],'True');self.assertEqual(rows[-1]['no_draw_original'],'False');self.assertEqual(rows[-1]['no_draw_corrected_at'],BASE.isoformat())
        card=build_card('WP',[],lambda domain,key:f'{domain}.{key}');self.assertIn('button.confirm_last_no_draw',[r.get('entity') for r in card['entities']])

class Restart(unittest.TestCase):
    def fixture(self):
        c=Cooling();c.sample(None,snap(0),None,55,5);c.measured({'time':BASE.isoformat(),'mode':'Standby'});c.sample(snap(0),snap(30),None,55,5)
        saved=checkpoint(c,snap(30),CONFIG);rows=[dict(row(0),cooling_session=c.session)]
        return c,saved,rows
    def test_short_gap_and_integral(self):
        c,saved,rows=self.fixture();new=Cooling();self.assertTrue(restore(new,saved,snap(60),CONFIG,rows));self.assertEqual(new.session,c.session);self.assertEqual(new.last_measurement,BASE.isoformat());self.assertAlmostEqual(new.integral,600);self.assertTrue(new.metadata(True)['no_draw'])
    def test_reject_long_gap_energy_and_missing_sensor(self):
        c,saved,rows=self.fixture()
        for current in (snap(121),snap(60,energy=10.01),snap(60,energy=9.),snap(60,room=None),snap(60,power=None),snap(60,mode='Waermepumpe'),snap(60,room=15),snap(60,supply='off')):
            new=Cooling();self.assertFalse(restore(new,saved,current,CONFIG,rows));self.assertIsNone(new.session)
    def test_reject_changed_source_and_missing_anchor(self):
        c,saved,rows=self.fixture();self.assertFalse(restore(Cooling(),saved,snap(60),dict(CONFIG,room='sensor.new'),rows));self.assertFalse(restore(Cooling(),saved,snap(60),CONFIG,[]));self.assertFalse(restore(Cooling(),saved,snap(60),CONFIG,rows+[dict(row(.01),cooling_session=c.session)]))
    def test_checkpoint_invalidated_nonstandby(self):
        c,saved,rows=self.fixture();self.assertIsNone(checkpoint(c,snap(60,mode='Heizstab'),CONFIG));self.assertIsNone(checkpoint(c,snap(60,energy=None),CONFIG))

class Internal(unittest.TestCase):
    def test_raw_no_bridge_and_coherence(self):
        a,b,c=extended(0),extended(2,cooling_session='b',no_draw=True),extended(4,cooling_session='c',no_draw=True)
        a['field_capture_times']['L4']-=500
        rows=[a,b,c];before=copy.deepcopy(rows);m=train(rows,CONFIG)
        self.assertEqual(rows,before);self.assertEqual(len(m['observations']),3);self.assertEqual(m['fields']['L2']['cooling']['count'],0)
        self.assertEqual(m['air']['Standby']['l4_room']['raw_count'],3);self.assertEqual(m['air']['Standby']['l4_room']['coherent_count'],2)
        self.assertEqual(m['air']['Standby']['l4_room']['coherent_median'],2)
    def test_cooling_decay_and_independent_sessions(self):
        rows=[]
        for j in range(3):
            for i in range(3):
                t=10+45*math.exp(-.02*i)
                r=extended(j*25+i,water=t,display=t,L1=t+1,L2=t-2,L3=t-.5,cooling_session=str(j),cooling_room_integral=i*3600*10,no_draw=i>0);rows.append(r)
        m=train(rows,CONFIG);r=m['fields']['L2']['cooling'];self.assertEqual(r['count'],6);self.assertTrue(r['validated']);self.assertAlmostEqual(m['fields']['display']['cooling']['decay_per_hour'],.02);self.assertFalse(train(rows[:3],CONFIG)['fields']['display']['cooling']['validated'])
    def test_missing_field_with_confirmed_no_draw_can_bridge(self):
        rows=[extended(0),extended(.5,L2=None,no_draw=True),extended(2,no_draw=True)]
        m=train(rows,CONFIG);self.assertEqual(m['fields']['L2']['cooling']['count'],1);self.assertEqual(m['fields']['L1']['cooling']['count'],1)
    def test_unconfirmed_interval_breaks_chain(self):
        rows=[extended(0),extended(.5,no_draw=False),extended(2,no_draw=True)]
        m=train(rows,CONFIG);r=m['fields']['L1']['cooling']['intervals'];self.assertEqual(len(r),1);self.assertEqual(r[0]['start'],rows[1]['time'])
    def test_heating_fit_and_holdout(self):
        rows=[]
        for j in range(3):
            for i,p in enumerate((200,220,240,275)):
                r=extended(j*24+(i+1)/6,water=25+(p-200)*.4,display=25+(p-200)*.4,L1=26+(p-200)*.4,L2=24+(p-200)*.4,L3=25+(p-200)*.4,mode='Waermepumpe',power=p,usable=True,runtime=(i+1)*600,stable_runtime=(i+1)*600);rows.append(r)
        m=train(rows,CONFIG);self.assertTrue(m['fields']['L1']['heating']['validated']);self.assertAlmostEqual(m['fields']['L1']['heating']['model']['slope'],.4);self.assertEqual(m['fields']['L1']['heating']['validation_count'],12)
        self.assertFalse(train(rows[:4],CONFIG)['fields']['L1']['heating']['validated'])
        rows[-1]['field_capture_times']['L1']-=400
        self.assertEqual(train(rows,CONFIG)['fields']['L1']['heating']['count'],11)
    def test_charts_valid_and_no_fabricated_line(self):
        m=train([extended(0),extended(2,cooling_session='b')],CONFIG)
        for chart in (heating_chart(m,CONFIG),cooling_chart(m)):
            root=ET.fromstring(chart);self.assertTrue(root.tag.endswith('svg'));self.assertNotIn(b'nan',chart.lower())
        self.assertIn(b'keine Lernrate',cooling_chart(m));self.assertIn(b'0 Fitpunkte',heating_chart(m,CONFIG))
