import test_core
import copy
import sys
import types
import unittest
from unittest.mock import AsyncMock,patch
from datetime import timedelta
from dodena_brauchwasser_wp.const import DEFAULTS
from dodena_brauchwasser_wp.reference import References
from dodena_brauchwasser_wp.reference_weights import grouped_references,weighted_references
from dodena_brauchwasser_wp.nfc import TagRouter,tag_mapping,history,confirm_scan
from dodena_brauchwasser_wp.learning import provisional,train_report
from dodena_brauchwasser_wp.model import predict
from dodena_brauchwasser_wp.thermal import observe
from test_v016 import BASE,snap

C={**DEFAULTS,'profile':'ariston_nuos_primo_100','air_min':10,'air_max':40,'target':55}
class ReferenceTests(unittest.TestCase):
    def run_trace(self,trace,estimate=54,enabled=True,mode='green',rows=(),room=11):
        d={'rows':list(rows),'enabled':enabled,'operation_mode':mode};r=References();old=None
        for sec,p,*supply in trace:
            new,_=snap(sec,p,supply[0] if supply else 'on');new['room']=room
            r.sample(d,old,new,1200 if p and p>=100 else 1230 if old and old['mode']=='Waermepumpe' else -1,estimate,C,None)
            old=new
        return d
    def trace(self,fan=0):
        t=[(0,270),(30,270)]
        if fan:t.extend((i,30) for i in range(60,60+fan,30))
        t.extend((i,0) for i in range(60+fan,391+fan,30));return t
    def test_full_direct(self):
        d=self.run_trace(self.trace());r=d['references'][0];self.assertEqual(r['weight'],1);self.assertEqual(r['water'],55);self.assertEqual(r['power'],270);self.assertEqual(r['fan_seconds'],0)
    def test_full_fan(self):
        d=self.run_trace(self.trace(90));r=d['references'][0];self.assertEqual(r['fan_seconds'],90);self.assertEqual(r['weight'],1)
    def test_long_fan(self):self.assertEqual(self.run_trace(self.trace(210))['references'],[])
    def test_resume_no_end(self):self.assertEqual(self.run_trace([(0,270),(30,270),(60,30),(90,0),(120,410),(150,270),(180,270)])['references'],[])
    def test_disable(self):self.assertEqual(self.run_trace(self.trace(),enabled=False)['references'],[])
    def test_unknown_or_cold_or_distance(self):
        for kw in ({'mode':'unknown'},{'room':9},{'estimate':51}):
            with self.subTest(kw=kw):
                d=self.run_trace(self.trace(),**kw);self.assertEqual(d['references'][0]['weight'],.5);self.assertEqual(d['confirmed_end_confidence'],'uncertain_end')
    def test_gap_and_supply(self):
        for tr in ([(0,270),(30,270),(60,30)]+[(i,0) for i in range(300,660,30)],[(0,270),(30,270),(60,30),(90,0,'off')]+[(i,0) for i in range(120,480,30)]):
            self.assertEqual(self.run_trace(tr)['references'],[])
    def test_contradiction_after_stop(self):
        rows=[dict(time=(BASE+timedelta(seconds=90)).isoformat(),water=44),dict(time=(BASE+timedelta(seconds=120)).isoformat(),water=55)]
        self.assertEqual(self.run_trace(self.trace(),rows=rows)['references'],[])
    def test_uncertain_does_not_snap(self):
        d=self.run_trace(self.trace(),estimate=51);end=d['confirmed_end_ts'];d['thermal']=dict(temperature=51,ts=end-30,mode='Standby',power=0)
        s,_=snap(int(end-BASE.timestamp()),0);t,*_=observe(d,[],None,s,-1,C);self.assertLess(t,52)
    def test_grouping_and_limit(self):
        ref=dict(kind='end',power=270,water=55,weight=1.,room=11)
        refs=[ref]*100;before=copy.deepcopy(refs);r=grouped_references(refs);self.assertEqual(len(r),1);self.assertEqual(r[0]['weight'],1);self.assertEqual(refs,before)
        self.assertAlmostEqual(weighted_references(refs,1)[0]['weight'],1/3)
        self.assertEqual(weighted_references(refs,5)[0]['weight'],1)
    def test_reference_influences_provisional(self):
        rows=[dict(time=BASE.isoformat(),mode='Waermepumpe',power=200+i*10,water=25+i*5,room=11,usable=True,runtime=600) for i in range(5)]
        r=dict(kind='end',power=270,water=55,weight=1.,room=11)
        a=provisional(rows,[],55);b=provisional(rows,[r],55);self.assertNotEqual(a,b);self.assertNotEqual(predict(a,dict(power=270,room=11)),predict(b,dict(power=270,room=11)))
    def test_no_validation_without_manual_holdout(self):
        refs=[dict(kind='end',power=270,water=55,weight=1.,room=11,ts=BASE.timestamp()+i) for i in range(100)]
        self.assertEqual(train_report([],None,refs),(None,[]))
    def test_future_references_not_used_in_training(self):
        rows=[]
        for i in range(10):
            for j in range(5):
                runtime=600+j*300;power=180+j*20
                rows.append(dict(time=(BASE+timedelta(days=i,seconds=runtime)).isoformat(),mode='Waermepumpe',power=power,water=20+(power-180)*.4,room=11,runtime=runtime,usable=True))
        r=dict(kind='end',power=200,water=75,weight=1,room=11,ts=(BASE+timedelta(days=20)).timestamp())
        self.assertEqual(train_report(rows),train_report(rows,None,[r]))
class NFCTests(unittest.IsolatedAsyncioTestCase):
    def test_mapping_and_debounce(self):
        m=tag_mapping({'green':' tag1 ','auto':'tag2','boost':'','off':'unused'},['green','auto','boost']);self.assertEqual(m,{'green':'tag1','auto':'tag2'})
        t=TagRouter(m,['green','auto']);self.assertEqual(t.accept({'tag_id':'tag1'},0),'green');self.assertIsNone(t.accept({'tag_id':'tag1'},4.99));self.assertEqual(t.accept({'tag_id':'tag2'},1),'auto');self.assertEqual(t.accept({'tag_id':'tag1'},5),'green');self.assertIsNone(t.accept({'tag_id':'unmapped'},6));self.assertIsNone(t.accept({'tag_id':[]},6))
    def test_duplicate(self):
        with self.assertRaises(ValueError):tag_mapping({'green':'a','auto':'a'},['green','auto'])
        with self.assertLogs(level='WARNING'):t=TagRouter({'green':'a','auto':'a'},['green','auto'])
        self.assertIsNone(t.accept({'tag_id':'a'}))
    def test_history(self):
        d={};history(d,'green','auto','nfc',BASE,'device');history(d,'auto','auto','manual',BASE);self.assertEqual(len(d['operation_history']),1);self.assertEqual(d['operation_history'][0]['origin'],'nfc')
    async def test_confirmation_only_scanner(self):
        util=types.ModuleType('homeassistant.components.mobile_app.util');util.webhook_id_from_device_id=lambda hass,dev:'webhook' if dev=='scanner' else None;util.get_notify_service=lambda hass,webhook:'mobile_app_scanner'
        c=types.SimpleNamespace(hass=types.SimpleNamespace(services=types.SimpleNamespace(has_service=lambda *a:True)),notifications=types.SimpleNamespace(send=AsyncMock()))
        with patch.dict(sys.modules,{'homeassistant.components.mobile_app.util':util}):
            await confirm_scan(c,'scanner','green');await confirm_scan(c,'unknown','green')
        c.notifications.send.assert_awaited_once();self.assertEqual(c.notifications.send.call_args.kwargs['phones'],['notify.mobile_app_scanner'])

class ConfigFlowTests(unittest.IsolatedAsyncioTestCase):
    """Exercise the new flow steps with minimal HA/voluptuous interface stubs."""
    def load_flow(self):
        import importlib.util
        from pathlib import Path
        class FlowStub:
            def __init_subclass__(cls, **kwargs):
                super().__init_subclass__()
            def async_show_form(self, **kw):return dict(type='form', **kw)
            def async_create_entry(self, **kw):return dict(type='create_entry', **kw)
        ha=types.ModuleType('homeassistant');ha.config_entries=types.SimpleNamespace(ConfigFlow=FlowStub,OptionsFlow=FlowStub)
        helpers=types.ModuleType('homeassistant.helpers');helpers.selector=types.SimpleNamespace(TextSelector=lambda:object())
        vol=types.ModuleType('voluptuous');vol.Schema=lambda v:v;vol.Optional=lambda k,**kw:k
        path=Path(__file__).resolve().parents[1]/'custom_components'/'dodena_brauchwasser_wp'/'config_flow.py'
        spec=importlib.util.spec_from_file_location('dodena_brauchwasser_wp._test_config_flow_v018',path);module=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'homeassistant':ha,'homeassistant.helpers':helpers,'voluptuous':vol}):spec.loader.exec_module(module)
        return module
    async def test_fresh_ariston_config(self):
        flow=self.load_flow().Flow();flow.selected_profile=C['profile'];flow.pending={'target':55}
        form=await flow.async_step_nfc();self.assertEqual(set(form['data_schema']),{'green','auto','boost','p1','p2','p1_p2','off'})
        invalid=await flow.async_step_nfc({'green':'same','auto':'same'});self.assertEqual(invalid['errors'],{'base':'nfc_duplicate'})
        flow.hass=object();ok=await flow.async_step_nfc({'green':'abc','auto':''});self.assertEqual(ok['data']['nfc_tags'],{'green':'abc'});self.assertEqual(ok['data']['target'],55)
    async def test_existing_generic_options(self):
        flow=self.load_flow().Options();flow.selected_profile='generic';flow.pending={'profile':'generic'};flow.config_entry=types.SimpleNamespace(data={},options={'nfc_tags':{'green':'abc'}})
        form=await flow.async_step_nfc();self.assertEqual(set(form['data_schema']),{'green','auto','boost','off'})
        result=await flow.async_step_nfc({'green':'','auto':'new'});self.assertEqual(result['data']['nfc_tags'],{'auto':'new'})
    async def test_options_presence_transition(self):
        mod=self.load_flow();flow=mod.Options();flow.selected_profile=C['profile'];flow.hass=object();flow.config_entry=types.SimpleNamespace(data={},options={'target':65})
        with patch.object(mod,'check',return_value=None):
            result=await flow.async_step_parameters({'individual_presence':False});self.assertEqual(result['step_id'],'nfc')
        result=await flow.async_step_presence({'notify.mobile_app_a':'person.a'});self.assertEqual(result['step_id'],'nfc')
        result=await flow.async_step_nfc({'green':'g'});self.assertEqual(result['data']['target'],65);self.assertEqual(result['data']['recipient_presence'],{'notify.mobile_app_a':'person.a'})

class Export018Tests(unittest.TestCase):
    def test_reference_export(self):
        import tempfile,csv
        from pathlib import Path
        from dodena_brauchwasser_wp.csv_export import export
        from dodena_brauchwasser_wp.charts import heating_chart
        import xml.etree.ElementTree as ET
        ts=BASE.timestamp();r=dict(ts=ts,power=270,water=55,room=11,weight=1.,kind='end',confidence='plausible_end',fan_seconds=90,estimate_at_end=54,confirmed_at=ts+390)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'export.csv';export(str(path),[],[r])
            with path.open(encoding='utf-8-sig') as file:out=list(csv.DictReader(file,delimiter=';'))[0]
            self.assertEqual(out['weight'],'1.0');self.assertEqual(out['source'],'automatic_end');self.assertEqual(out['reference_confidence'],'plausible_end');self.assertEqual(out['fan_seconds'],'90');self.assertEqual(out['reference_confirmed_at'],(BASE+timedelta(seconds=390)).isoformat());self.assertEqual(out['model_eligible'],'False')
        image=heating_chart([], [r],None,[],{'raumtemperatur':11},C);ET.fromstring(image);self.assertIn(b'Gr',image)
