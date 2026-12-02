"""Observed cycle statistics, never extrapolate across gaps. Maintenance comparisons are indicative."""
from statistics import median
from .heat_sources import HEAT
from .model import parse_time
PUMP=('Waermepumpe','Kombibetrieb')
class Performance:
    def __init__(self):self.cycle=None
    def sample(self,data,old,new,now,config):
        stats=data.setdefault('compressor_starts',{'total':0,'day':None,'count':0})
        day=now.date().isoformat()
        if stats['day']!=day:stats.update(day=day,count=0)
        if not old or not 0<=new['ts']-old['ts']<=90 or old.get('supply')!=new.get('supply') or new.get('supply')!='on':self.cycle=None;return
        dt=new['ts']-old['ts']; mode=new['mode']; prev=old['mode']
        if dt>0 and mode in PUMP and prev not in PUMP and (prev not in ('Unklar','Unbekannt','Ausgeschaltet') or new.get('compressor_resumed')):
            stats['total']+=1;stats['count']+=1
        active=mode in HEAT or new.get('compressor_pause'); was=prev in HEAT or old.get('compressor_pause')
        if mode in ('Unklar','Unbekannt','Ausgeschaltet') and not new.get('compressor_pause'):self.cycle=None;return
        if self.cycle is not None and was:
            c=self.cycle; c['seconds']+=dt;c['energy_wh']+=(old.get('power') or 0.)*dt/3600
            c['wp_wh']+=(old.get('wp_power') or 0.)*dt/3600;c['heater_wh']+=(old.get('heater_power') or 0.)*dt/3600
            if old.get('room') is not None:c['room_sum']+=old['room']*dt;c['room_seconds']+=dt
        if active and not was:
            if self.cycle is not None and self.cycle.get('end') is not None:self.cycle.pop('end',None)
            elif prev in ('Standby','Nebenaggregate'):
                self.cycle=dict(start=new['ts'],profile=config.get('profile'),operation=data.get('operation_mode','unknown'),seconds=0.,energy_wh=0.,wp_wh=0.,heater_wh=0.,room_sum=0.,room_seconds=0.)
        if self.cycle is not None and not active and mode=='Standby':
            c=self.cycle;c.setdefault('end',new['ts'])
            if new['ts']-c['end']>=300:
                if c['seconds']>=60:
                    c['room']=c['room_sum']/c['room_seconds'] if c['room_seconds'] else None
                    del c['room_sum'];del c['room_seconds']
                    history=data.setdefault('observed_cycles',[]);history.append(c);del history[:-1000]
                self.cycle=None
    def values(self,data,now):
        stats=data.get('compressor_starts',{}); cycles=data.get('observed_cycles',[]); last=cycles[-1] if cycles else None
        return dict(kompressorstarts_tag=stats.get('count',0) if stats.get('day')==now.date().isoformat() else 0,kompressorstarts_gesamt=stats.get('total',0),heizzyklus_letzte_energie=round(last['energy_wh']/1000,3) if last else None,heizzyklus_letzte_dauer=round(last['seconds']/3600,2) if last else None,heizzyklus_letzter_heizstabanteil=round(last['heater_wh']/last['energy_wh']*100,1) if last and last['energy_wh'] else None)

def maintenance_snapshot(data,key,now,profile):
    row=dict(time=now.isoformat(),task=key,profile=profile,cop=data.get('cop_model',{}).get('cop'),cop_count=data.get('cop_model',{}).get('cop_count',0))
    data.setdefault('maintenance_history',[]).append(row)

def compare(data,profile):
    events=[e for e in data.get('maintenance_history',[]) if e.get('profile')==profile and e['task'] in ('verdampfer','entkalkung','luftwege','anode','speicherspuelung')]
    if not events:return None,'Noch keine Wartung seit V0.1.7'
    cutoff=parse_time(events[-1]['time']);samples=data.get('cop_model',{}).get('samples',[])
    before=[r for r in samples if r.get('ts',0)<cutoff];after=[r for r in samples if r.get('ts',0)>=cutoff];pairs=[];used=set()
    for r in after:
        candidates=[(i,x) for i,x in enumerate(before) if i not in used and x.get('mode')==r.get('mode') and abs(x['air']-r['air'])<=2 and abs(x['water']-r['water'])<=3]
        if not candidates:continue
        i,x=min(candidates,key=lambda v:abs(v[1]['air']-r['air'])+abs(v[1]['water']-r['water']));used.add(i);pairs.append(100*(r['cop']/x['cop']-1))
    if len(pairs)<3:return None,'Noch zu wenige vergleichbare entnahmefreie Messintervalle'
    return round(median(pairs),1),f'Vorläufig / {len(pairs)} vergleichbare Intervalle, kein Wirkungsnachweis'
