"""V0.1.15: targeted regression and security tests for data collection and scheduling."""
import test_core
import test_v019 as fixtures
import test_v0113 as internal
import copy
import csv
import json
import sys
import tempfile
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
from dodena_brauchwasser_wp.calibration_schedule import last, mark, minutes, navigation
from dodena_brauchwasser_wp.calibration_diagnostics import measurement_report, restore_failure, session_end
from dodena_brauchwasser_wp.cooling import intervals
from dodena_brauchwasser_wp.cooling_resume import identity
from dodena_brauchwasser_wp.internal_models import heating, cooling_intervals, train
from dodena_brauchwasser_wp.internal_charts import cooling_chart, heating_chart
from dodena_brauchwasser_wp.csv_export import export
from dodena_brauchwasser_wp.notifications import Notifications
from dodena_brauchwasser_wp.model import parse_time

CONFIG=internal.CONFIG
BASE=fixtures.BASE

class Schedule(unittest.TestCase):
    def test_defaults_and_legacy_migration(self):
        d={'last_request_or_measurement':100}
        self.assertEqual(minutes(d,'heating'),30)
        self.assertEqual(minutes(d,'cooling'),30)
        mark(d,'Waermepumpe',200)
        self.assertEqual(last(d,'heating'),200)
        self.assertEqual(last(d,'cooling'),100)
        mark(d,'Standby',300)
        self.assertEqual(last(d,'heating'),200)
        self.assertEqual(last(d,'cooling'),300)
        self.assertEqual(last(json.loads(json.dumps(d)),'cooling'),300)
    def test_bad_values_use_default(self):
        for v in (0,-5,121,7,True,'NaN',None,{},float('inf')):
            with self.subTest(v=v):self.assertEqual(minutes({'calibration_intervals':{'heating':v}},'heating'),30)
    def test_independent_settings(self):
        a={'calibration_intervals':{'heating':15,'cooling':60}};b={}
        self.assertEqual((minutes(a,'heating'),minutes(a,'cooling')),(15,60))
        self.assertEqual(minutes(b,'heating'),30)
    def test_unknown_mode_does_not_move_phase_clock(self):
        d={'calibration_phase_times':{'heating':100,'cooling':50}}
        mark(d,'Unbekannt',300)
        self.assertEqual(last(d,'heating'),100)
        self.assertEqual(last(d,'cooling'),50)
    def test_device_path_bound_to_instance(self):
        registry=types.SimpleNamespace(async_get=lambda hass:types.SimpleNamespace(async_get_device=lambda identifiers:types.SimpleNamespace(id=next(iter(identifiers))[1])))
        helper=types.ModuleType('homeassistant.helpers');helper.device_registry=registry
        with patch.dict(sys.modules,{'homeassistant.helpers':helper}):
            for id in ('first','second'):
                c=types.SimpleNamespace(hass=None,entry=types.SimpleNamespace(entry_id=id))
                self.assertEqual(navigation(c),{'url':'/config/devices/device/'+id,'clickAction':'/config/devices/device/'+id})
    def test_navigation_rejects_bad_ids_and_registry_failures(self):
        for id in ('https://evil.example/','../../config','a?x=1',None):
            registry=types.SimpleNamespace(async_get=lambda hass:types.SimpleNamespace(async_get_device=lambda **kw:types.SimpleNamespace(id=id)))
            helper=types.ModuleType('homeassistant.helpers');helper.device_registry=registry
            c=types.SimpleNamespace(hass=None,entry=types.SimpleNamespace(entry_id='safe'))
            with patch.dict(sys.modules,{'homeassistant.helpers':helper}):
                self.assertEqual(navigation(c)['url'],'/config/integrations')
        helper.device_registry=types.SimpleNamespace(async_get=lambda hass:(_ for _ in ()).throw(RuntimeError('unavailable')))
        with patch.dict(sys.modules,{'homeassistant.helpers':helper}):self.assertEqual(navigation(c)['clickAction'],'/config/integrations')

class Push(unittest.IsolatedAsyncioTestCase):
    def make(self,mode='Standby'):
        return fixtures.Notify019().make(mode=mode)
    async def test_cooling_interval_and_restart(self):
        c,n=self.make();c.db.data['calibration_intervals']={'cooling':60,'heating':15}
        await n.tick(BASE);self.assertIsNotNone(n.token)
        n=Notifications(c)
        await n.tick(BASE+timedelta(minutes=59));self.assertIsNone(n.token)
        await n.tick(BASE+timedelta(minutes=60));self.assertIsNotNone(n.token)
    async def test_heating_interval_reset_by_measurement(self):
        c,n=self.make('Waermepumpe');c.db.data['calibration_intervals']={'cooling':60,'heating':15}
        mark(c.db.data,'Waermepumpe',BASE.timestamp())
        await n.tick(BASE+timedelta(minutes=14));self.assertIsNone(n.token)
        await n.tick(BASE+timedelta(minutes=15));self.assertIsNotNone(n.token)
        await n.clear();mark(c.db.data,'Waermepumpe',(BASE+timedelta(minutes=18)).timestamp())
        await n.tick(BASE+timedelta(minutes=32));self.assertIsNone(n.token)
        await n.tick(BASE+timedelta(minutes=33));self.assertIsNotNone(n.token)
    async def test_phase_change_has_own_clock(self):
        c,n=self.make('Waermepumpe');c.db.data['calibration_intervals']={'cooling':60,'heating':15}
        mark(c.db.data,'Standby',BASE.timestamp())
        await n.tick(BASE+timedelta(minutes=1));self.assertIsNotNone(n.token)
    async def test_no_overlapping_tokens_even_at_short_interval(self):
        c,n=self.make();c.db.data['calibration_intervals']={'cooling':5}
        await n.tick(BASE);token=n.token
        await n.tick(BASE+timedelta(minutes=5));self.assertEqual(n.token,token)
    async def test_manual_bypasses_interval_and_includes_navigation(self):
        c,n=self.make();mark(c.db.data,'Standby',BASE.timestamp())
        with patch('dodena_brauchwasser_wp.notifications.navigation',return_value={'url':'/config/devices/device/abc','clickAction':'/config/devices/device/abc'}):
            await n.tick(BASE,manual=True)
        payload=c.hass.services.async_call.call_args.args[2]['data']
        self.assertEqual(payload['url'],payload['clickAction']);self.assertEqual(len(payload['actions']),2)
    async def test_late_answer_after_session_change_is_rejected(self):
        c,n=self.make();await n.tick(BASE);token=n.token
        c.cooling.session='new'
        await n.reply({'action':token,'reply_text':'50'},BASE+timedelta(seconds=30))
        c.record.assert_not_awaited();self.assertIsNone(n.token)
    async def test_answer_during_pause_is_rejected(self):
        c,n=self.make('Waermepumpe');await n.tick(BASE);token=n.token
        c.current['compressor_pause']=True
        await n.reply({'action':token,'reply_text':'50'},BASE+timedelta(seconds=30))
        c.record.assert_not_awaited();self.assertIsNone(n.token)

class Capture(unittest.TestCase):
    def heating_row(self):
        r=internal.extended(0,mode='Waermepumpe',power=245,usable=False,runtime=600,stable_runtime=600,extended_conditions_stable=False)
        ts=parse_time(r['time']);r['field_captures']={}
        for f,p,delay in [('display',220,60),('L1',230,40),('L2',240,20),('L3',245,10),('L4',246,5),('L5',245,2)]:
            r['field_captures'][f]=dict(ts=ts-delay,power=p,room=11,mode='Waermepumpe',runtime=600-delay,stable_runtime=600-delay,continuous=True)
            r['field_capture_times'][f]=ts-delay
        return r
    def test_each_field_uses_own_power_even_if_global_capture_unstable(self):
        r=self.heating_row(); before=copy.deepcopy(r)
        self.assertEqual(heating([r],'L1',CONFIG)['points'][0]['power'],230)
        self.assertEqual(heating([r],'L2',CONFIG)['points'][0]['power'],240)
        self.assertEqual(heating([r],'display',CONFIG)['points'][0]['power'],220)
        self.assertFalse(r['usable']);self.assertEqual(r,before)
    def test_capture_quality_guards(self):
        for key,value in [('continuous',False),('mode','Standby'),('power',999),('room',None),('stable_runtime',299),('ts',0)]:
            r=self.heating_row();r['field_captures']['L1'][key]=value
            self.assertEqual(heating([r],'L1',CONFIG)['count'],0,key)
            self.assertEqual(heating([r],'L2',CONFIG)['count'],1,key)
    def test_legacy_unstable_row_not_retroactively_admitted(self):
        r=self.heating_row();r.pop('field_captures')
        self.assertEqual(heating([r],'L1',CONFIG)['count'],0)
    def test_missing_field_only_bridges_when_confirmed(self):
        a=internal.extended(0);b=internal.extended(.5,L2=None,no_draw=True);c=internal.extended(2,no_draw=True)
        reasons={};self.assertEqual(len(cooling_intervals([a,b,c],'L2',reasons)),1)
        self.assertEqual(reasons[b['time']],'field_missing_draw_free_bridge')
        b['no_draw']=False;self.assertEqual(len(cooling_intervals([a,b,c],'L2')),0)
    def test_unstable_missing_field_does_not_bridge(self):
        a=internal.extended(0);b=internal.extended(.5,L2=None,no_draw=True,extended_conditions_stable=False);c=internal.extended(2,no_draw=True)
        self.assertEqual(len(cooling_intervals([a,b,c],'L2')),0)
        self.assertEqual(len(intervals([a,b,c],100)),0)
    def test_cross_session_never_learns(self):
        a=internal.extended(0);b=internal.extended(2,no_draw=True,cooling_session='other')
        self.assertEqual(len(cooling_intervals([a,b],'L1')),0)
    def test_per_probe_cooling_integral_and_time(self):
        a=internal.extended(0);b=internal.extended(2,no_draw=True)
        for row,delay in [(a,60),(b,0)]:
            ts=parse_time(row['time'])-delay
            row['field_captures']={'L1':dict(ts=ts,continuous=True,mode='Standby',cooling_session='a',cooling_room_integral=row['cooling_room_integral']-10*delay)}
            row['field_capture_times']['L1']=ts
        s=cooling_intervals([a,b],'L1')[0]
        self.assertAlmostEqual(s['hours'],2+1/60);self.assertAlmostEqual(s['room'],10)
        b['field_captures']['L1']['cooling_session']='changed'
        self.assertEqual(cooling_intervals([a,b],'L1'),[])
    def test_relative_chart_and_power_chart_parse(self):
        rows=[internal.extended(0),internal.extended(2,no_draw=True),self.heating_row()]
        m=train(rows,CONFIG)
        for chart in (cooling_chart(m,True),heating_chart(m,CONFIG)):
            ET.fromstring(chart)
        self.assertIn(b'Sitzungsbeginn',cooling_chart(m,True))

class Diagnostics(unittest.TestCase):
    def test_actual_cooling_reason_and_csv(self):
        a=internal.extended(0);b=internal.extended(.5,no_draw=True,L2=None);c=internal.extended(2,no_draw=True)
        report=measurement_report([a,b,c],CONFIG)
        self.assertEqual(report[b['time']]['cooling_reason'],'interval_too_short')
        self.assertEqual(report[b['time']]['internal']['L2'],'field_missing_draw_free_bridge')
        self.assertEqual(report[c['time']]['cooling_reason'],'cooling_interval_eligible')
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'export.csv';export(path,[a,b,c],[],CONFIG)
            with path.open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f,delimiter=';'))
            self.assertEqual(rows[1]['cooling_eligibility_reason'],'interval_too_short')
            self.assertEqual(json.loads(rows[1]['internal_eligibility'])['L2'],'field_missing_draw_free_bridge')
    def test_session_reasons_and_bounded_history(self):
        d={};a=internal.snap(0);b=internal.snap(91)
        session_end(d,'a',a,b);self.assertEqual(d['cooling_session_ends'][-1]['reason'],'observation_gap')
        b=internal.snap(30,room=None);session_end(d,'a',a,b);self.assertEqual(d['cooling_session_ends'][-1]['reason'],'room_missing')
        for i in range(110):session_end(d,str(i),a,b)
        self.assertEqual(len(d['cooling_session_ends']),100)
    def test_restart_reasons(self):
        a=internal.snap(0);saved={'identity':identity(CONFIG),'snapshot':a}
        self.assertEqual(restore_failure(saved,internal.snap(100),CONFIG),'restart_observation_gap')
        self.assertEqual(restore_failure(saved,internal.snap(30),dict(CONFIG,room='different')),'restart_source_changed')
        self.assertEqual(restore_failure(dict(saved,snapshot='invalid'),internal.snap(30),CONFIG),'restart_checkpoint_invalid')
    def test_report_does_not_mix_profiles(self):
        a=internal.extended(0);b=internal.extended(2,no_draw=True,profile='other')
        self.assertNotIn(b['time'],measurement_report([a,b],CONFIG))
