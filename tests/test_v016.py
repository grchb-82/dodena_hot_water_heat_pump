"""Compressor interruption regression tests; not a hardware defrost diagnosis."""
import test_core
import unittest
from datetime import datetime, timedelta, timezone
from dodena_brauchwasser_wp.const import DEFAULTS
from dodena_brauchwasser_wp.pauses import CompressorPauses
from dodena_brauchwasser_wp.model import classify,valid
from dodena_brauchwasser_wp.learning import early_valid
from dodena_brauchwasser_wp.energy import advance,keys
from dodena_brauchwasser_wp.thermal import observe
from dodena_brauchwasser_wp.reference import References

BASE=datetime(2026,12,1,7,tzinfo=timezone.utc)

def snap(t,p,supply='on',base=BASE):
    now=base+timedelta(seconds=t)
    return dict(ts=now.timestamp(),keys=keys(now),power=p,energy=2200,room=10.5,supply=supply,mode=classify(p,supply,DEFAULTS)),now

class PausesTest(unittest.TestCase):
    def run_trace(self, trace, base=BASE):
        d={}; tracker=CompressorPauses(); old=None; events=[]
        for item in trace:
            new,now=snap(*item,base=base)
            resumed=tracker.sample(d,old,new,now)
            new['compressor_resumed']=resumed; new['compressor_pause']=tracker.active
            advance(d,old,new,now)
            events.append((resumed,tracker.active,tracker.stable_runtime(new['ts'])))
            old=new
        return tracker,d,old,now,events
    def test_observed_power_trace(self):
        tracker,d,s,now,ev=self.run_trace([(0,0),(30,210),(60,210),(90,30),(120,30),(150,30),(180,410),(210,213),(240,213)])
        self.assertTrue(ev[3][1]);self.assertTrue(ev[6][1]);self.assertTrue(ev[7][0]);self.assertFalse(ev[7][1]);self.assertEqual(ev[7][2],0)
        self.assertEqual(d['periods']['tag']['cycles'],1)
        self.assertEqual(d['periods']['tag']['wp_seconds'],90)
        self.assertEqual(d['compressor_pauses']['count'],1);self.assertEqual(d['compressor_pauses']['seconds'],90)
        self.assertEqual(tracker.values(d,now,90)['kompressor_laufzeitanteil'],50)
    def test_pause_then_brief_zero_then_resume(self):
        _,d,_,_,ev=self.run_trace([(0,0),(30,210),(60,30),(90,0),(120,0),(150,213)])
        self.assertTrue(ev[-1][0]);self.assertEqual(d['periods']['tag']['cycles'],1)
    def test_pause_then_confirmed_standby(self):
        trace=[(0,0),(30,210),(60,30)]+[(t,0) for t in range(90,421,30)]+[(450,213)]
        _,d,_,_,ev=self.run_trace(trace)
        self.assertFalse(ev[-1][0]);self.assertEqual(d['periods']['tag']['cycles'],2);self.assertFalse(ev[-2][1])
    def test_no_bridge_over_gap_or_power_loss(self):
        for middle in ((90,0,'off'),(90,None),(300,30)):
            _,d,_,_,ev=self.run_trace([(0,0),(30,210),(60,30),middle,(middle[0]+30,213)])
            self.assertFalse(ev[-1][0]);self.assertFalse(ev[-1][1])
    def test_fan_without_prior_pump_not_pause(self):
        _,d,_,_,ev=self.run_trace([(0,30),(30,30),(60,210)])
        self.assertFalse(ev[0][1]);self.assertEqual(d['compressor_pauses']['count'],0);self.assertFalse(ev[-1][0])
    def test_long_unknown_power_not_bridged(self):
        _,d,_,_,ev=self.run_trace([(0,0),(30,210),(60,30)]+[(t,450) for t in range(90,241,30)]+[(270,213)])
        self.assertFalse(ev[-1][0]);self.assertFalse(ev[-2][1])
    def test_midnight_and_restart(self):
        base=BASE.replace(hour=23,minute=59,second=0)
        tracker,d,s,now,ev=self.run_trace([(0,210),(30,30),(60,30),(90,30)],base)
        self.assertEqual(d['compressor_pauses']['seconds'],30);self.assertEqual(d['compressor_pauses']['total_seconds'],60)
        self.assertEqual(d['compressor_pauses']['count'],0)
        new,now=snap(120,30,base=base); fresh=CompressorPauses();fresh.sample(d,None,new,now)
        self.assertFalse(fresh.active);self.assertEqual(d['compressor_pauses']['total_seconds'],60)
    def test_temperature_does_not_snap_during_pause(self):
        d={'thermal':dict(temperature=24.,ts=BASE.timestamp(),mode='Waermepumpe',power=210,runtime=600)}
        s,_=snap(30,30);s['compressor_pause']=True
        t,q,_,_=observe(d,[],None,s,-1,DEFAULTS);self.assertLess(t,25);self.assertIn('Kompressorpause',q)
        for i in range(60,960,30):
            s,_=snap(i,30);s['compressor_pause']=True
            t,q,_,_=observe(d,[],None,s,-1,DEFAULTS)
        self.assertLess(t,24.1);self.assertGreater(t,23)
        s,_=snap(960,213);t,q,_,_=observe(d,[],None,s,0,DEFAULTS);self.assertLess(t,25);self.assertIn('Anlauf',q)
    def test_stable_runtime_is_independent_of_cycle_age(self):
        r=dict(time=BASE.isoformat(),water=24,power=213,room=10.5,mode='Waermepumpe',runtime=1200,stable_runtime=30,usable=True)
        self.assertFalse(valid(r));self.assertFalse(early_valid(r));r['stable_runtime']=60;self.assertTrue(early_valid(r));self.assertFalse(valid(r));r['stable_runtime']=300;self.assertTrue(valid(r))
        del r['stable_runtime'];self.assertTrue(valid(r))
    def test_recent_low_manual_reading_blocks_inferred_end(self):
        ref=References();d={'rows':[dict(time=(BASE+timedelta(seconds=30)).isoformat(),water=24)]}
        a,_=snap(0,210);b,_=snap(30,213);ref.sample(d,a,b,1200,54,DEFAULTS,None)
        a,b=b,snap(60,0)[0];ref.sample(d,a,b,1230,54,DEFAULTS,None)
        for t in range(90,421,30):a,b=b,snap(t,0)[0];ref.sample(d,a,b,-1,54,DEFAULTS,None)
        self.assertEqual(d['references'],[]);self.assertNotIn('confirmed_end_ts',d)
    def test_long_pause_warning_and_recovery(self):
        trace=[(0,210),(30,30)]+[(t,30) for t in range(60,931,30)]
        tracker,d,s,now,_=self.run_trace(trace)
        self.assertTrue(tracker.warning(s['ts'],24,55));self.assertFalse(tracker.warning(s['ts'],54,55))
        self.assertFalse(tracker.warning(s['ts']-30,24,55))
        new,now=snap(960,213);self.assertTrue(tracker.sample(d,s,new,now));self.assertFalse(tracker.warning(new['ts'],24,55))
    def test_resumed_curve_blends_instead_of_jumping(self):
        d={'thermal':dict(temperature=24.,ts=BASE.timestamp(),mode='Waermepumpe',power=213,runtime=30)}
        s,_=snap(30,213);s['compressor_resume_segment']=True
        t,_,_,_=observe(d,[],None,s,60,DEFAULTS)
        self.assertGreater(t,24);self.assertLess(t,35)
