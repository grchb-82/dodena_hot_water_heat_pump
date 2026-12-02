"""Heat source learning from confirmed draw-free, uninterrupted intervals.
Raw measurements are retained; combined rows are projected into a separate fit.
"""
from statistics import median,mean
from .model import parse_time,numeric
from .learning import train_report,provisional_details,early_valid

def project_combined(rows,config):
    result=[]
    for r in rows:
        if r.get('mode')!='Kombibetrieb' or not r.get('combo_eligible'):continue
        wp=numeric(r.get('wp_power'))
        if wp is None or not config.get('pump_min',100)<=wp<=config.get('pump_max',400) or r['water']>config.get('wp_limit',55):continue
        result.append(dict(r,mode='Waermepumpe',power=wp,usable=True))
    return result

def train_sources(rows,volume):
    cop=[]; heater=[]; heater_groups={}; samples=[]
    for a,b in zip(rows,rows[1:]):
        if not b.get('heat_no_draw') or not b.get('heat_interval_valid') or a.get('mode')!=b.get('mode') or a.get('profile')!=b.get('profile'):continue
        dt=(parse_time(b['time'])-parse_time(a['time']))/3600
        if not .25<=dt<=3:continue
        wp=b.get('interval_wp_wh'); he=b.get('interval_heater_wh'); loss=b.get('interval_loss_wh')
        if None in (wp,he,loss):continue
        q=(b['water']-a['water'])*volume*1.163+loss
        if b['mode']=='Heizstab' and he>100 and .3<=q/he<=1.5:
            factor=q/he;heater.append(factor)
            runtime=numeric(b.get('heat_runtime'))
            if runtime is not None and runtime>=0:
                cycle=round((parse_time(b['time'])-runtime)/120)
                heater_groups.setdefault(cycle,[]).append(factor)
        elif b['mode'] in ('Waermepumpe','Kombibetrieb') and wp>50 and 1<=((q-he)/wp)<=6:
            v=(q-he)/wp; cop.append(v)
            if a.get('room') is not None and b.get('room') is not None:
                samples.append({'air':(a['room']+b['room'])/2,'water':(a['water']+b['water'])/2,'cop':v,'ts':parse_time(b['time']),'mode':b['mode']})
    # Validation on a later, separate heater cycle, not on the fitted intervals.
    groups=list(heater_groups.values()); verified=False
    if len(groups)>=3 and sum(map(len,groups[:-1]))>=3 and len(groups[-1])>=2:
        baseline=median(x for group in groups[:-1] for x in group)
        verified=max(abs(x-baseline) for x in groups[-1])<=.2
    # Local condition-dependent estimate only when enough independent observations exist.
    return {'cop':median(cop) if len(cop)>=3 else None,'cop_count':len(cop),'samples':samples[-100:], 'heater_factor':median(heater) if len(heater)>=3 else None,'heater_count':len(heater),'heater_validated':verified,'heater_cycles':len(groups)}

def cop_at(model,room,water,initial):
    baseline=model.get('cop') or initial
    points=model.get('samples',[])
    if room is None or water is None or len(points)<8:return baseline
    # Do not extrapolate outside the observed conditions. Require three nearby readings.
    if not min(r['air'] for r in points)<=room<=max(r['air'] for r in points) or not min(r['water'] for r in points)<=water<=max(r['water'] for r in points):return baseline
    near=[r['cop'] for r in points if abs(r['air']-room)<=3 and abs(r['water']-water)<=7]
    return median(near) if len(near)>=3 else baseline

def advance_interval(data,old,new,loss):
    i=data.setdefault('heat_interval',{'valid':True,'wp':0.,'heater':0.,'loss':0.})
    if not old:return
    dt=new['ts']-old['ts']
    if not 0<=dt<=90 or old['mode']!=new['mode'] or old['mode'] not in ('Waermepumpe','Heizstab','Kombibetrieb') or old.get('wp_power') is None or old.get('heater_power') is None or loss is None:i['valid']=False;return
    i['wp']+=old['wp_power']*dt/3600; i['heater']+=old['heater_power']*dt/3600;i['loss']+=loss*dt/3600
