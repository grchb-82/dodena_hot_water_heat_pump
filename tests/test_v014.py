"""Pure-model and simulated notification regression tests for 0.1.4."""
import test_core  # establishes pure module package
import csv
import math
import tempfile
import unittest
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock
from xml.etree import ElementTree
from dodena_brauchwasser_wp.const import DEFAULTS
from dodena_brauchwasser_wp.cooling import Cooling, intervals, learn_loss, loss_values
from dodena_brauchwasser_wp.reference import References, learn_hysteresis
from dodena_brauchwasser_wp.learning import train_report, provisional
from dodena_brauchwasser_wp.model import predict, estimate
from dodena_brauchwasser_wp.thermal import observe
from dodena_brauchwasser_wp.notifications import Notifications
from dodena_brauchwasser_wp.csv_export import export
from dodena_brauchwasser_wp.charts import heating_chart,cooling_chart
from dodena_brauchwasser_wp.alerts import warning_message

BASE=datetime(2026,12,1,7,tzinfo=timezone.utc)
def snap(seconds,mode='Standby',power=0,room=11,supply='on'):
    return dict(ts=(BASE+timedelta(seconds=seconds)).timestamp(),mode=mode,power=power,room=room,supply=supply)

def row(seconds,water,**kw):
    return dict(time=(BASE+timedelta(seconds=seconds)).isoformat(),water=water,mode='Standby',room=11,power=0,**kw)

class CoolingTest(unittest.TestCase):
    def test_loss_learning_and_rejection(self):
        rows=[]; u=.82; capacity=100*1.163
        for i in range(2):
            for j in range(3):
                h=j*2
                rows.append(row(i*86400+h*3600,11+44*math.exp(-u*h/capacity),cooling_session=str(i),cooling_room_integral=11*h*3600,no_draw=j>0))
        learned=learn_loss(rows,100)
        self.assertAlmostEqual(learned['u'],u);self.assertEqual(learned['count'],4);self.assertEqual(learned['cycles'],2);self.assertEqual(learned['status'],'Empirisch kalibriert')
        for r in rows:r['no_draw']=False
        self.assertEqual(learn_loss(rows,100)['count'],0);self.assertEqual(learn_loss(rows,100)['u'],1)
        rows[1]['no_draw']=True;rows[1]['water']=20
        self.assertEqual(intervals(rows,100),[])
    def test_tracker_and_gap(self):
        c=Cooling(); old=snap(0,'Waermepumpe',240); new=snap(30)
        c.sample(old,new,55,55,5);self.assertEqual(c.due(new['ts']),0)
        c.measured(row(30,55));self.assertIsNone(c.due(new['ts']));session=c.session
        self.assertTrue(c.metadata(True)['no_draw'])
        for t in range(60,7261,30):
            old,new=new,snap(t);c.sample(old,new,53,55,5)
        self.assertEqual(c.session,session);self.assertEqual(c.due(new['ts']),1);self.assertAlmostEqual(c.integral,11*(7260-30))
        c.sample(new,snap(7500),53,55,5);self.assertNotEqual(c.session,session);self.assertFalse(c.metadata(True)['no_draw']);self.assertIsNone(c.due(snap(7500)['ts']))
    def test_fan_afterrun(self):
        c=Cooling();a=snap(0,'Waermepumpe',240);b=snap(30,'Nebenaggregate',32);c.sample(a,b,55,55,5)
        for t in (60,90):a,b=b,snap(t,'Nebenaggregate',32);c.sample(a,b,55,55,5)
        c.sample(b,snap(120),55,55,5);self.assertEqual(c.due(snap(120)['ts']),0)
    def test_loss_units_and_thermal_effect(self):
        w,rate,eta=loss_values(55,11,100,1,55,5,True)
        self.assertEqual(w,44);self.assertAlmostEqual(rate,44/116.3);self.assertTrue(13<eta<15)
        fast={'loss_model':{'u':2}};slow={'loss_model':{'u':.5}}
        for d in (fast,slow):
            observe(d,[],None,snap(0),-1,DEFAULTS)
            for t in range(30,7201,30):observe(d,[],None,snap(t),-1,DEFAULTS)
        self.assertLess(fast['thermal']['temperature'],slow['thermal']['temperature'])

class ReferenceTest(unittest.TestCase):
    def finish(self,manual=None,cut=False,fan=False):
        r=References();d={'rows':[]};a=snap(0,'Waermepumpe',270);b=snap(30,'Waermepumpe',275)
        r.sample(d,a,b,1000,54,DEFAULTS,None)
        a,b=b,snap(60,'Ausgeschaltet' if cut else 'Nebenaggregate' if fan else 'Standby',0,supply='off' if cut else 'on')
        r.sample(d,a,b,1030,54,DEFAULTS,None)
        if manual is not None:d['rows'].append(row(90,manual))
        for t in range(90,421,30):
            a,b=b,snap(t);r.sample(d,a,b,-1,54,DEFAULTS,None)
        return d
    def test_end_reference(self):
        d=self.finish();self.assertEqual(len(d['references']),1);self.assertEqual(d['references'][0]['water'],55);self.assertIn('confirmed_end_ts',d)
        self.assertEqual(len(self.finish(fan=True)['references']),1)
        self.assertEqual(self.finish(cut=True)['references'],[])
    def test_real_measurement_overrides(self):
        self.assertEqual(self.finish(manual=44)['references'],[])
        d=self.finish(manual=54);self.assertEqual(len(d['references']),1);self.assertNotIn('confirmed_end_ts',d)
    def test_hysteresis_learning(self):
        rows=[row(i*86400,49+i, start_no_draw=True,start_cycle=str(i),runtime=80,target_at_measurement=55) for i in range(3)]
        for r in rows:r['mode']='Waermepumpe'
        self.assertEqual(learn_hysteresis(rows,55,5),(5,3))
        self.assertEqual(learn_hysteresis(rows,60,4),(4,0))
    def test_reference_weight_cap(self):
        r=row(0,40,usable=True,runtime=600);r.update(mode='Waermepumpe',power=220)
        refs=[dict(kind='end',power=220,water=55,weight=.2)]*100
        m=provisional([r],refs,55)
        self.assertLess(predict(m,dict(power=220,room=11)),44)

class Models(unittest.TestCase):
    def test_quadratic_selection(self):
        rows=[]
        for i in range(12):
            for j in range(7):
                p=180+j*20; runtime=600+j*300; x=p-180
                r=row(i*86400+runtime,22+.08*x+.0028*x*x,usable=True,runtime=runtime)
                r.update(mode='Waermepumpe',power=p); rows.append(r)
        m,report=train_report(rows)
        self.assertIsNotNone(m);self.assertEqual(m['type'],'Quadratisch');self.assertLess(m['mae'],.001)
        self.assertTrue(any(x['type']=='Linear' for x in report));self.assertTrue(any(x['type']=='Monotoner Spline' for x in report))
        self.assertEqual(train_report([],m)[0],m)
        self.assertGreater(predict(m,dict(power=350,room=11)),predict(m,dict(power=300,room=11)))
    def test_exports_and_charts(self):
        r=row(0,55,cooling_session=str(BASE.timestamp()),cooling_room_integral=0,no_draw=False,device='=test')
        refs=[dict(ts=BASE.timestamp()+5,power=275,water=55,room=11,weight=.2,kind='end')]
        v={'raumtemperatur':11,'einschalttemperatur':50,'waermepumpe_aktiv':True,'leistung':250,'temperatur_geschaetzt':53}
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'data.csv'
            export(str(path),[r],refs);export(str(path),[r],refs)
            with path.open(encoding='utf-8-sig',newline='') as f:read=list(csv.DictReader(f,delimiter=';'))
            self.assertEqual(len(read),2);self.assertEqual(read[0]['device'],"'=test");self.assertEqual(read[1]['source'],'automatic_end');self.assertEqual(read[1]['usable'],'False')
        for svg in (heating_chart([r],refs,None,[],v,DEFAULTS),cooling_chart([r],{'u':1},v,DEFAULTS)):
            self.assertEqual(ElementTree.fromstring(svg).tag,'{http://www.w3.org/2000/svg}svg')
    def test_alerts(self):
        v={'raumtemperatur':10.5,'wartung_anode_faellig':True,'wartung_anode_datum':'2020-08','wartung_anode_resttage':-100}
        t,m=warning_message('kuehl',v,DEFAULTS,{},'device');self.assertIn('Warnung',t);self.assertIn('10,5',m);self.assertIn('Geräteansicht',m)
        t,m=warning_message('wartung_faellig',v,DEFAULTS,{})
        self.assertIn('Anodenwechsel',m);self.assertNotIn('Verdampferreinigung',m)

class CoolingPush(unittest.IsolatedAsyncioTestCase):
    async def test_cooling_push_and_no_draw(self):
        cooling=Cooling();cooling.sample(snap(0,'Waermepumpe',260),snap(30),55,55,5)
        c=types.SimpleNamespace(config={},entry=types.SimpleNamespace(entry_id='test'),model=None,db=types.SimpleNamespace(data={'enabled':True,'push_heating':True,'push_cooling':True}),home=True,current=snap(30),cycle_start=None,cooling=cooling,record=AsyncMock(),no_draw_available=lambda now:bool(cooling.last_measurement))
        n=Notifications(c);n.send=AsyncMock();now=BASE+timedelta(seconds=30)
        await n.tick(now); token=n.token;self.assertIsNotNone(token);self.assertFalse(n.request_no_draw)
        await n.reply({'action':token,'reply_text':'55'},now);self.assertIsNone(n.token);cooling.measured(row(30,55));self.assertFalse(c.record.call_args.args[-1])
        await n.tick(now+timedelta(minutes=29));self.assertIsNone(n.token)
        await n.tick(now+timedelta(hours=2));self.assertTrue(n.request_no_draw);token=n.token
        await n.reply({'action':token+'_NO_DRAW','reply_text':'54,3'},now+timedelta(hours=2));self.assertTrue(c.record.call_args.args[-1]);self.assertEqual(c.record.await_count,2)
        await n.reply({'action':token,'reply_text':'54'},now+timedelta(hours=2));self.assertEqual(c.record.await_count,2)
        await n.tick(now.replace(hour=2),manual=True,force=True);self.assertIsNone(n.token)
    async def test_cycle_change_rejects_old_token(self):
        cooling=Cooling();cooling.sample(snap(0,'Waermepumpe',260),snap(30),55,55,5)
        c=types.SimpleNamespace(config={},entry=types.SimpleNamespace(entry_id='test'),model=None,db=types.SimpleNamespace(data={'enabled':True,'push_heating':True,'push_cooling':True}),home=True,current=snap(30),cycle_start=None,cooling=cooling,record=AsyncMock(),no_draw_available=lambda now:False)
        n=Notifications(c);n.send=AsyncMock();now=BASE+timedelta(seconds=30)
        await n.tick(now);first=n.token
        c.current=snap(60,'Waermepumpe',230);c.cycle_start=snap(60)['ts'];await n.tick(now+timedelta(seconds=30))
        self.assertNotEqual(first,n.token)
        await n.reply({'action':first,'reply_text':'40'},now+timedelta(seconds=30));c.record.assert_not_awaited()
