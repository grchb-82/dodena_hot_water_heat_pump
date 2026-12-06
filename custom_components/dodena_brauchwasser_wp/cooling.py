"""Continuous standby observation and learning from explicitly draw-free pairs."""
import math
from statistics import median
from .model import numeric, parse_time

DEFAULT_LOSS = 1.0
SLOTS = (0, 7200, 14400, 21600)

class Cooling:
    def __init__(self):
        self.session = None
        self.start = None
        self.integral = 0.0
        self.last_measurement = None
        self.sent_slot = -1
        self.observed_end = False
        self.start_reference = None
        self.recent_heating_end = None

    def sample(self, old, new, estimate, target, hysteresis):
        self.start_reference = None
        ts = new['ts']
        dt = ts - old['ts'] if old else 0
        continuous = old is not None and 0 <= dt <= 90
        standby = new['mode'] == 'Standby' and new.get('room') is not None
        if not continuous: self.recent_heating_end=None
        if continuous and old['mode'] in ('Waermepumpe','Heizstab','Kombibetrieb') and new['mode'] in ('Standby','Nebenaggregate'):
            self.recent_heating_end=ts
        elif new['mode'] not in ('Standby','Nebenaggregate'):
            self.recent_heating_end=None
        if not standby:
            if (continuous and self.session is not None and new['mode'] == 'Waermepumpe'
                and old['mode'] == 'Standby' and ts - self.start >= 3600
                and estimate is not None and abs(estimate-(target-hysteresis)) <= 2):
                self.start_reference = dict(time=ts, standby_seconds=ts-self.start, previous_measurement=self.last_measurement)
            self.session = None
            self.last_measurement = None
            return
        if not continuous or old['mode'] != 'Standby' or old.get('room') is None or self.session is None:
            self.session = str(ts)
            self.start = ts
            self.integral = 0.0
            self.last_measurement = None
            self.sent_slot = -1
            self.observed_end = bool(continuous and self.recent_heating_end is not None and 0<=ts-self.recent_heating_end<=180)
        else:
            self.integral += (old['room'] + new['room'])*0.5*dt

    def due(self, ts):
        if self.session is None or not self.observed_end:
            return None
        elapsed = ts-self.start
        slot = max((i for i,s in enumerate(SLOTS) if elapsed>=s), default=-1)
        # Do not send an old scheduled request hours after its planned time.
        if slot>self.sent_slot and slot>=0 and elapsed-SLOTS[slot]<=1800:
            return slot
        return None

    def metadata(self, no_draw=False):
        return dict(cooling_session=self.session, cooling_room_integral=self.integral if self.session else None,
                    no_draw=bool(no_draw and self.session and self.last_measurement))

    def measured(self, row):
        if self.session and row.get('mode')=='Standby':
            self.last_measurement=row['time']
            slot=self.due(parse_time(row['time']))
            if slot is not None:self.sent_slot=slot


def intervals(rows, volume, reasons=None):
    groups={}
    for r in rows:
        if r.get('mode')!='Standby':continue
        if r.get('cooling_session'):
            groups.setdefault(r['cooling_session'], []).append(r)
        elif reasons is not None:reasons[r['time']]='no_cooling_session'
    results=[]
    def note(row,reason):
        if reasons is not None:reasons[row['time']]=reason
    for session, group in groups.items():
        group.sort(key=lambda r:parse_time(r['time']))
        a=None
        # Consecutive confirmed draw-free observations can be combined.
        for b in group:
            ib=numeric(b.get('cooling_room_integral'));t2=numeric(b.get('water'))
            if b.get('extended_conditions_stable') is False:
                note(b,'extended_capture_unstable');a=None;continue
            if ib is None or t2 is None:
                note(b,'input_missing');a=None;continue
            if a is None:
                note(b,'first_eligible_measurement_in_session');a=b;continue
            if a.get('physical_cycle') and b.get('physical_cycle') and a['physical_cycle']!=b['physical_cycle']:
                note(b,'physical_cycle_changed');a=b;continue
            if b.get('no_draw') is not True:
                note(b,'no_draw_not_confirmed');a=b;continue
            hours=(parse_time(b['time'])-parse_time(a['time']))/3600
            if not 0<hours<=24:
                note(b,'interval_outside_time_range');a=b;continue
            if hours<1:
                note(b,'interval_too_short');continue
            ia=numeric(a.get('cooling_room_integral')); t1=numeric(a.get('water'))
            room=(ib-ia)/(hours*3600)
            if not -10<=room<=50 or t2-room<5 or t2>t1+.3:
                note(b,'ambient_or_temperature_inconsistent');a=b;continue
            if t1-t2<.3:
                note(b,'temperature_drop_too_small');continue
            u=volume*1.163*math.log((t1-room)/(t2-room))/hours
            if .1<=u<=5:
                results.append(dict(session=session,physical_cycle=b.get('physical_cycle') or a.get('physical_cycle') or 'cooling:'+session,start=a['time'],end=b['time'],hours=hours,u=u,room=room))
                note(b,'cooling_interval_eligible')
            else:note(b,'heat_loss_outside_model_range')
            a=b
    return results


def learn_loss(rows,volume):
    data=intervals(rows,volume)
    if not data: return dict(validated=False,u=DEFAULT_LOSS,count=0,cycles=0,status='Annahme / nicht kalibriert',intervals=[])
    center=median(r['u'] for r in data)
    mad=median(abs(r['u']-center) for r in data)
    kept=[r for r in data if abs(r['u']-center)<=max(.25,3*mad)]
    cycles=len({r['physical_cycle'] for r in kept})
    # Median limits the influence of unreported draws and rounding noise.
    # Leave-one-session-out prediction of heat loss coefficient.
    checks=[]
    for r in data:
        others=[x['u'] for x in data if x['physical_cycle']!=r['physical_cycle']]
        if others:checks.append(abs(r['u']-median(others))/max(.1,median(others)))
    validated=len(kept)>=5 and cycles>=3 and bool(checks) and median(checks)<=.25 and max(checks)<=.6
    return dict(validated=validated,u=median(r['u'] for r in kept), count=len(kept), cycles=cycles,
                status='Empirisch kalibriert' if len(kept)>=3 and cycles>=2 else 'Vorläufig / wenige Abkühlintervalle',intervals=kept)


def loss_values(t,room,volume,u,target,hysteresis,standby):
    if room is None or t is None: return None,None,None
    delta=max(0,t-room); loss=u*delta
    rate=loss/(volume*1.163)
    threshold=target-hysteresis
    eta=None
    if standby and t>threshold>room and u>0:
        eta=volume*1.163/u*math.log((t-room)/(threshold-room))
    elif standby and t<=threshold: eta=0.0
    return loss,rate,eta
