"""Regression tests for the requested 0.1.5 changes; no real HA runtime."""
import test_core
import unittest
import types
from datetime import datetime, timezone
from unittest.mock import AsyncMock
from xml.etree import ElementTree
from dodena_brauchwasser_wp.const import DEFAULTS
from dodena_brauchwasser_wp.settings import recipients, present_recipients, valid_parameters, apply_saved, mobile_actions
from dodena_brauchwasser_wp.learning import provisional_details
from dodena_brauchwasser_wp.curve_fit import fit_curve, measurement_weight
from dodena_brauchwasser_wp.model import predict
from dodena_brauchwasser_wp.charts import heating_chart
from dodena_brauchwasser_wp.notifications import Notifications

def rows(pairs):
    return [dict(power=p,water=t,room=11,mode='Waermepumpe',usable=True,runtime=600,time=datetime(2026,12,1,7,tzinfo=timezone.utc).isoformat()) for p,t in pairs]

class SettingsTests(unittest.TestCase):
    def test_integer_settings(self):
        self.assertTrue(valid_parameters(65,7));self.assertTrue(valid_parameters(55,1));self.assertFalse(valid_parameters(55.1,5));self.assertFalse(valid_parameters(55,4.5));self.assertFalse(valid_parameters(55,51));self.assertFalse(valid_parameters(55,0));self.assertFalse(valid_parameters(55,float('nan')))
        self.assertEqual(apply_saved(dict(target=55,hysteresis=5),dict(model_settings=dict(target=65,hysteresis=8))),dict(target=65,hysteresis=8))
    def test_legacy_recipients_and_discovery(self):
        legacy='notify.mobile_app_a, notify.mobile_app_b, notify.mobile_app_a'
        self.assertEqual(recipients(legacy),['notify.mobile_app_a','notify.mobile_app_b']);self.assertEqual(recipients(['notify.mobile_app_a','notify.mobile_app_a']),['notify.mobile_app_a'])
        self.assertEqual(mobile_actions({'notify':{'mobile_app_b':{},'mobile_app_a':{},'send_message':{},'file':{}}}),['notify.mobile_app_a','notify.mobile_app_b'])
        self.assertEqual(recipients(DEFAULTS['phones']),[])
    def test_presence_mapping(self):
        c=dict(phones=['notify.mobile_app_a','notify.mobile_app_b'],person='person.a',individual_presence=True,recipient_presence={'notify.mobile_app_b':'person.b'})
        lookup={'person.a':'home','person.b':'not_home'}.get
        self.assertEqual(present_recipients(c,lookup),['notify.mobile_app_a'])
        c['individual_presence']=False;self.assertEqual(present_recipients(c,lookup),c['phones'])
        self.assertEqual(present_recipients(c,lambda _: 'unavailable'),[])

class EarlyCurves(unittest.TestCase):
    def test_quadratic_with_five_points(self):
        r=rows([(p,20+.8*(p-180)-.004*(p-180)**2) for p in (180,200,220,240,260)])
        m,report=provisional_details(r,[],55)
        self.assertEqual(m['type'],'Vorläufig quadratisch');self.assertAlmostEqual(m['q'],-.004,places=6)
        self.assertTrue(all(x['provisional'] for x in report))
        self.assertLess(next(x['mae'] for x in report if x['type']==m['type']),.01)
    def test_screen_like_data_and_kink(self):
        r=rows([(201,24),(214,51),(225,51),(225,50),(236,49),(249,53)])
        m,report=provisional_details(r,[],55)
        self.assertIn(m['type'],('Vorläufig quadratisch','Vorläufig mit Knickpunkt','Vorläufig asymptotisch','Vorläufig logarithmisch'))
        self.assertTrue(any(x['type']=='Vorläufig quadratisch' for x in report))
        vals=[predict(m,dict(power=p,room=11)) for p in range(100,401)]
        self.assertTrue(all(a<=b+1e-8 for a,b in zip(vals,vals[1:])))
        self.assertLessEqual(predict(m,dict(power=1000,room=11))-predict(m,dict(power=m['pmax'],room=11)),15.0001)
        image=heating_chart(r,[],None,[],{'raumtemperatur':11},DEFAULTS)
        ElementTree.fromstring(image);self.assertIn(b'Fit',image)
    def test_sparse_and_linear_data(self):
        r=rows([(200,30),(204,32),(207,34),(209,35),(210,36)])
        self.assertNotIn('q',provisional_details(r,[],55)[0])
        r=rows([(p,20+.3*(p-180)) for p in range(180,281,20)])
        self.assertEqual(provisional_details(r,[],55)[0]['type'],'Vorläufige Kennlinie')
    def test_room_and_early_weight(self):
        r=rows([(p,20+.8*(p-180)-.004*(p-180)**2+1.5*(ambient-10)) for ambient in (10,13,16) for p in (180,200,220,240,260)])
        for i,x in enumerate(r):
            x['room']=(10,13,16)[i//5];x['time']=datetime(2026,12,1+i//5,7,tzinfo=timezone.utc).isoformat()
        m=fit_curve(r,'quadratic',True);self.assertIsNotNone(m);self.assertAlmostEqual(m['c'],1.5,places=5)
        self.assertEqual(measurement_weight(dict(runtime=90)),.5);self.assertEqual(measurement_weight(dict(runtime=300)),1)

class PushRecipients(unittest.IsolatedAsyncioTestCase):
    async def test_only_present_and_clear_original(self):
        c=types.SimpleNamespace(entry=types.SimpleNamespace(entry_id='test'),config=dict(phones=['notify.mobile_app_a','notify.mobile_app_b']),present_phones=lambda:['notify.mobile_app_a'],db=types.SimpleNamespace(data={'enabled':True}),home=True,current={'mode':'Standby','power':0,'room':11},cycle_start=None,record=AsyncMock(),hass=types.SimpleNamespace(services=types.SimpleNamespace(async_call=AsyncMock())))
        n=Notifications(c);now=datetime(2026,12,1,7,tzinfo=timezone.utc)
        await n.tick(now,manual=True,force=True);old=n.token
        self.assertEqual(c.hass.services.async_call.call_args.args[1],'mobile_app_a')
        c.present_phones=lambda:['notify.mobile_app_b']
        await n.clear();self.assertEqual(c.hass.services.async_call.call_args.args[1],'mobile_app_a')
        await n.tick(now,manual=True,force=True);self.assertNotEqual(old,n.token)
        self.assertEqual(c.hass.services.async_call.call_args.args[1],'mobile_app_b')
        await n.reply({'action':old,'reply_text':'45'},now);c.record.assert_not_awaited()
        token=n.token
        await n.reply({'action':token,'reply_text':'46'},now)
        await n.reply({'action':token,'reply_text':'46'},now);c.record.assert_awaited_once()
