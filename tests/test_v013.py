import test_core
from dodena_brauchwasser_wp.thermal import observe
from dodena_brauchwasser_wp.learning import train
from dodena_brauchwasser_wp.const import DEFAULTS
from dodena_brauchwasser_wp.notifications import Notifications
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
import unittest, types

class Thermal(unittest.TestCase):
    def test_dynamic(self):
        row=dict(time='2026-11-30T06:37:20+01:00',water=53,power=249,room=11.5,mode='Waermepumpe',runtime=765,usable=True)
        d={}; s=dict(ts=1000,mode='Standby',power=0,room=11.5)
        self.assertEqual(observe(d,[row],None,s,-1,DEFAULTS)[0],53)
        for i in range(1,121):
            s['ts']=1000+i*30; t=observe(d,[row],None,s,-1,DEFAULTS)[0]
        self.assertLess(t,53)
        s.update(ts=4630,mode='Waermepumpe',power=190)
        observe(d,[row],None,s,0,DEFAULTS)
        s['ts']+=60; t=observe(d,[row],None,s,60,DEFAULTS)[0];self.assertGreater(t,50);self.assertLess(t,53)
        for i in range(10):
            s.update(ts=s['ts']+30,power=260);t=observe(d,[row],None,s,90+i*30,DEFAULTS)[0]
        self.assertGreater(t,50)
        s.update(ts=s['ts']+30,power=210);t,q,u,draw=observe(d,[row],None,s,420,DEFAULTS);self.assertTrue(draw)
        self.assertTrue(observe(d,[row],None,s,420,DEFAULTS)[3])
        second=dict(row,time='2026-11-30T07:37:20+01:00',water=38,mode='Standby',usable=False)
        self.assertEqual(observe(d,[row,second],None,s,420,DEFAULTS)[0],38)
    def test_heater(self):
        d={};s=dict(ts=1000,mode='Heizstab',power=1200,room=12)
        observe(d,[],None,s,0,DEFAULTS)
        s['ts']+=60;self.assertGreater(observe(d,[],None,s,0,DEFAULTS)[0],55)
    def test_learning(self):
        base=datetime(2026,1,1,tzinfo=timezone.utc);rows=[]
        for i in range(12):
            for j in range(5):
                p=180+j*20;run=600+j*300;room=10+i%4
                rows.append(dict(time=(base+timedelta(days=i,seconds=run)).isoformat(),water=20+(p-180)*.4+(room-10)*1.5,power=p,room=room,mode='Waermepumpe',runtime=run,usable=True))
        m=train(rows);self.assertIsNotNone(m);self.assertAlmostEqual(m['c'],1.5);self.assertLess(m['mae'],.001)
        self.assertEqual(train([],m),m)
class ManualPush(unittest.IsolatedAsyncioTestCase):
    async def test_repeat(self):
        c=types.SimpleNamespace(config={},entry=types.SimpleNamespace(entry_id='test'),model=None,db=types.SimpleNamespace(data={'enabled':True,'push_heating':True,'push_cooling':True}),home=True,current={'mode':'Standby','power':0},cycle_start=None,record=AsyncMock()); n=Notifications(c);n.send=AsyncMock();now=datetime(2026,11,30,18,tzinfo=timezone.utc)
        await n.tick(now);self.assertIsNone(n.token)
        await n.tick(now,force=True,manual=True);first=n.token;self.assertIsNotNone(first)
        await n.clear();await n.tick(now,force=True,manual=True);self.assertNotEqual(first,n.token)
        await n.reply({'action':first,'reply_text':'42'},now);c.record.assert_not_awaited()
        await n.reply({'action':n.token,'reply_text':'42,5'},now);c.record.assert_awaited_once();self.assertIsNone(n.token)
        await n.tick(now.replace(hour=2),force=True,manual=True);self.assertIsNone(n.token)

class Maintenance(unittest.IsolatedAsyncioTestCase):
    async def test_migration(self):
        import sys
        stub=types.ModuleType('homeassistant.helpers.storage');stub.Store=lambda *a:None
        from unittest.mock import patch
        with patch.dict(sys.modules,{'homeassistant.helpers.storage':stub}):
            from dodena_brauchwasser_wp.storage import Database
        db=Database(None,types.SimpleNamespace(entry_id='test')); db.store=types.SimpleNamespace(async_load=AsyncMock(return_value={'maintenance':{'anode':'2026-11-30'}}))
        await db.load();self.assertEqual(db.data['maintenance']['anode'],'2026-11-30');self.assertEqual(db.data['maintenance']['verdampfer'],'2020-08-01');self.assertEqual(db.data['maintenance_month_only']['verdampfer'],'2020-08');self.assertNotIn('anode',db.data['maintenance_month_only'])
        db.data['maintenance']['verdampfer']='2026-12-01';db.data['maintenance_month_only'].pop('verdampfer');db.store.async_load.return_value=db.data
        await db.load();self.assertEqual(db.data['maintenance']['verdampfer'],'2026-12-01');self.assertNotIn('verdampfer',db.data['maintenance_month_only'])
