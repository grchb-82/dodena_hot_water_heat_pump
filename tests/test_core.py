import sys, types, pathlib, unittest, tempfile
from datetime import datetime, timedelta, timezone
# Load pure modules without invoking the HA entrypoint.
p=pathlib.Path(__file__).resolve().parents[1]/'custom_components'/'dodena_brauchwasser_wp'
pkg=types.ModuleType('dodena_brauchwasser_wp'); pkg.__path__=[str(p)];sys.modules[pkg.__name__]=pkg
from dodena_brauchwasser_wp.const import DEFAULTS
from dodena_brauchwasser_wp.model import classify,fit,estimate,valid,display_estimate
from dodena_brauchwasser_wp.calibration import import_csv,merge
from dodena_brauchwasser_wp.energy import advance,keys,init_stats
from dodena_brauchwasser_wp.notifications import Notifications
from unittest.mock import AsyncMock
class TestCore(unittest.TestCase):
    def test_modes(self):
        for p,m in [(None,'Unbekannt'),(-1,'Unbekannt'),(0,'Standby'),(5,'Standby'),(6,'Nebenaggregate'),(99,'Nebenaggregate'),(100,'Waermepumpe'),(400,'Waermepumpe'),(401,'Unklar'),(999,'Unklar'),(1000,'Heizstab'),(1349,'Heizstab'),(1350,'Kombibetrieb')]:self.assertEqual(classify(p,'on',DEFAULTS),m)
        self.assertEqual(classify(200,'off',DEFAULTS),'Ausgeschaltet')
        self.assertEqual(classify(200,'unavailable',DEFAULTS),'Unbekannt')
    def test_csv(self):
        with tempfile.TemporaryDirectory() as d:
            f=pathlib.Path(d)/'file'; f.write_text('Home Assistant notifications (Log started: x)\n---\n2026-11-30T06:37:20.657013+01:00;53.0;249;11.5;Waermepumpe;765;249;unbekannt;1\n')
            r,s=import_csv(f); self.assertEqual(len(r),1);self.assertTrue(valid(r[0])); self.assertIsNone(fit(r)); dst=[];self.assertEqual(merge(dst,r),1);self.assertEqual(merge(dst,r),0)
    def test_model(self):
        base=datetime(2026,1,1,tzinfo=timezone.utc);rows=[]
        for i in range(10):
            for j in range(5):
                p=180+j*20;run=600+j*300
                rows.append(dict(time=(base+timedelta(days=i,seconds=run)).isoformat(),water=20+(p-180)*.4,power=p,room=12,mode='Waermepumpe',runtime=run,usable=True))
        m=fit(rows);self.assertIsNotNone(m);self.assertAlmostEqual(estimate(m,220,12,'Waermepumpe',600),36);self.assertIsNone(estimate(m,300,12,'Waermepumpe',600));self.assertIsNone(estimate(m,220,20,'Waermepumpe',600));self.assertIsNone(estimate(m,220,12,'Standby',600));self.assertIsNone(estimate(m,220,12,'Waermepumpe',20))
        for r in rows[-15:]:r['water']=70
        self.assertIsNone(fit(rows))
    def test_display_fallback(self):
        row=dict(time='2026-11-30T06:37:20+01:00',water=53,power=249,room=11.5,mode='Waermepumpe',runtime=765,usable=True)
        for mode in ('Standby','Waermepumpe','Heizstab','Kombibetrieb','Unbekannt','Ausgeschaltet','Nebenaggregate','Unklar'):
            self.assertEqual(display_estimate(None,[row],None,None,mode,0,55)[0],53)
            self.assertEqual(display_estimate(None,[],None,None,mode,0,55)[0],55)
            self.assertEqual(display_estimate(None,[row],None,None,mode,0,55,48)[0],48)
        second=dict(row,time='2026-11-30T07:37:20+01:00',water=33,power=199)
        t,q=display_estimate(None,[row,second],224,11.5,'Waermepumpe',600,55)
        self.assertEqual(t,43); self.assertIn('Vorläufig',q)
        m=dict(a=-46.6,b=.4,pmin=199,pmax=249,rmin=11,rmax=12)
        self.assertEqual(display_estimate(m,[row],249,11.5,'Waermepumpe',600,55)[0],53)
        t,q=display_estimate(m,[row],400,20,'Waermepumpe',600,55)
        self.assertEqual(t,75);self.assertIn('Unsicher',q)
        self.assertEqual(display_estimate(m,[row],400,20,'Waermepumpe',20,55,48)[0],48)
    def test_stats(self):
        now=datetime(2026,11,30,12,tzinfo=timezone.utc); data={};init_stats(data,now)
        def s(t,p,e,mode):return dict(ts=t.timestamp(),keys=keys(t),power=p,energy=e,mode=mode)
        a=s(now,0,10,'Standby');b=s(now+timedelta(seconds=30),240,10,'Waermepumpe');advance(data,a,b,now+timedelta(seconds=30)); self.assertEqual(data['periods']['tag']['cycles'],1)
        c=s(now+timedelta(seconds=60),240,10.002,'Waermepumpe');advance(data,b,c,now+timedelta(seconds=60));self.assertAlmostEqual(data['periods']['tag']['total'],.002);self.assertAlmostEqual(data['lifetime']['waermepumpe'],.002);self.assertEqual(data['periods']['tag']['wp_seconds'],30)
        d=s(now+timedelta(seconds=3600),240,0,'Waermepumpe');advance(data,c,d,now+timedelta(seconds=3600)); self.assertAlmostEqual(data['periods']['tag']['total'],.002);self.assertAlmostEqual(data['lifetime']['waermepumpe'],.002)
class TestPush(unittest.IsolatedAsyncioTestCase):
    async def test_push(self):
        core=types.SimpleNamespace(config={},entry=types.SimpleNamespace(entry_id='test'),model=None,db=types.SimpleNamespace(data={'enabled':True,'push_heating':True,'push_cooling':True}),home=True,current={'mode':'Waermepumpe','power':249},cycle_start=42,record=AsyncMock()); n=Notifications(core);n.send=AsyncMock(); now=datetime(2026,11,30,6,tzinfo=timezone.utc)
        await n.tick(now);token=n.token;self.assertIsNotNone(token);await n.tick(now+timedelta(seconds=30));self.assertEqual(n.token,token)
        await n.reply({'action':token,'reply_text':'bad'},now);self.assertEqual(n.token,token);core.record.assert_not_awaited()
        await n.reply({'action':token,'reply_text':'53,0'},now);core.record.assert_awaited_once();self.assertIsNone(n.token)
        await n.reply({'action':token,'reply_text':'54'},now);self.assertEqual(core.record.await_count,1)
        await n.tick(now+timedelta(minutes=29));self.assertIsNone(n.token)
        await n.tick(now+timedelta(minutes=30));self.assertIsNotNone(n.token)
        await n.reply({'action':n.token,'reply_text':'50'},now+timedelta(minutes=41));self.assertEqual(core.record.await_count,1)
        await n.tick(now.replace(hour=2),force=True);self.assertIsNone(n.token)
if __name__=='__main__':unittest.main()
