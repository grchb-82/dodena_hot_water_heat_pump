"""Inferred endpoints are not measured temperatures and never validate a model."""
from .model import numeric, parse_time
from statistics import median
from .reference_quality import stable_endpoint

class References:
    def __init__(self):
        self.pending=None
        self.standby_since=None
        self.start_candidate=None
        self.last_stable=None
        self.stable_samples=[]

    def sample(self, data, old, new, runtime, estimate, config, cooling_start):
        ts=new['ts']; target=config['target']; power=new['power']; mode=new['mode']
        dt=ts-old['ts'] if old else -1
        if not 0<=dt<=90 or new.get('supply')!='on':
            self.pending=self.start_candidate=self.last_stable=self.standby_since=None
            self.stable_samples=[]
            return
        refs=data.setdefault('references',[])
        if data.get('enabled',True) is False:
            self.__init__();return
        if old.get('supply')!='on':
            self.__init__();return
        if mode=='Waermepumpe':
            if old['mode']!='Waermepumpe':
                self.start_candidate=cooling_start
                self.last_stable=None
                self.stable_samples=[]
            if runtime>=300 and config['pump_min']<=power<=config['pump_max'] and new.get('room') is not None:
                self.last_stable=dict(power=power,room=new['room'],ts=ts,humidity=new.get('humidity'),air_proxy=new.get('air_proxy',new['room']))
                self.stable_samples=[r for r in self.stable_samples if 0<ts-r['ts']<=180 and int(r['ts']//15)!=int(ts//15)]+[self.last_stable]
            if self.start_candidate and 60<=runtime<=180 and new.get('room') is not None and config['pump_min']<=power<=config['pump_max']:
                refs.append(dict(ts=ts,power=power,room=new['room'],humidity=new.get('humidity'),air_proxy=new.get('air_proxy',new['room']),water=target-config['hysteresis'],kind='start',weight=.2,confidence='inferred_start',target_at_measurement=target,hysteresis_at_measurement=config['hysteresis']))
                self.start_candidate=None
            elif runtime>180: self.start_candidate=None
            self.pending=None
        elif mode in ('Standby','Nebenaggregate'):
            if old['mode']=='Waermepumpe':
                self.pending=None; self.standby_since=None
                st=stable_endpoint(self.stable_samples,self.last_stable)
                if runtime>=900 and st and ts-st['ts']<=90 and estimate is not None and abs(estimate-target)<=5:
                    recent=[r for r in data.get('rows',[]) if r.get('profile') in (None,config.get('profile')) and 0<=ts-parse_time(r['time'])<=600]
                    if not recent or recent[-1]['water']>=target-5:
                        self.pending=dict(raw_end_power=st['raw_end_power'],power_basis=st['power_basis'],stable_power_count=st['stable_power_count'],ts=ts,power=st['power'],room=st['room'],humidity=st.get('humidity'),air_proxy=st.get('air_proxy',st['room']),water=target,kind='end',weight=.5,confidence='uncertain_end',fan_seconds=0,estimate_at_end=estimate,target_at_measurement=target,hysteresis_at_measurement=config['hysteresis'])
                self.last_stable=None
                self.stable_samples=[]
            if mode=='Nebenaggregate':
                self.standby_since=None
                if self.pending:
                    self.pending['fan_seconds']=ts-self.pending['ts']
                    if self.pending['fan_seconds']>180:self.pending=None
            elif self.pending:
                if self.standby_since is None:
                    self.standby_since=ts
                    if old['mode']=='Nebenaggregate':
                        self.pending['fan_seconds']=ts-self.pending['ts']
                        if self.pending['fan_seconds']>180:self.pending=None;return
                if ts-self.standby_since>=300:
                    # No inferred endpoint if a real reading since shutdown contradicts it.
                    observed=[r for r in data.get('rows',[]) if r.get('profile') in (None,config.get('profile')) and self.pending['ts']<=parse_time(r['time'])<=ts]
                    if not observed or all(abs(r['water']-target)<=2 for r in observed):
                        # An inferred endpoint remains an assumption even at full fit weight.
                        room=self.pending.get('air_proxy',self.pending['room']); air_min=config.get('air_min',10);air_max=config.get('air_max',40)
                        full=(data.get('operation_mode','unknown') in ('green','auto') and abs(self.pending['estimate_at_end']-target)<=2 and room is not None and air_min<=room<=air_max and not data.get('protection_state'))
                        if observed:full=True
                        self.pending.update(weight=1.0 if full else .5,confidence='plausible_end' if full else 'uncertain_end',confirmed_at=ts)
                        refs.append(self.pending)
                        if not observed:
                            data['confirmed_end_ts']=ts;data['confirmed_end_confidence']=self.pending['confidence']
                    self.pending=None; self.standby_since=None
        else:
            self.pending=self.start_candidate=self.last_stable=self.standby_since=None
            self.stable_samples=[]


def learn_hysteresis(rows, target, default):
    # Only early manually observed starts, with explicit no-draw confirmation
    # since a preceding observed standby measurement. Still approximate.
    by_cycle={}
    for r in rows:
        if r.get('start_no_draw') and r.get('mode')=='Waermepumpe' and r.get('runtime',9999)<=120:
            if abs(r.get('target_at_measurement',target)-target)>.1:continue
            diff=target-r['water']
            if .5<=diff<=min(60,target-5) and r.get('start_cycle'):
                by_cycle[r['start_cycle']]=diff
    return (median(by_cycle.values()),len(by_cycle)) if len(by_cycle)>=3 else (default,len(by_cycle))
