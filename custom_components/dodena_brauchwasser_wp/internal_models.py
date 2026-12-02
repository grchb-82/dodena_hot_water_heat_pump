"""Experimental parallel internal-sensor models. Never used by the primary estimator."""
import math
from statistics import median, mean
from .model import numeric, parse_time, valid
from .coverage import temperature_coverage
from .extended_calibration import LIMITS

FIELDS=('display','L1','L2','L3')
AIR=('L4','L5')


def real(row):
    return row.get('mode')!='Inferred reference' and not str(row.get('source','')).startswith('automatic_')


def value(row, field):
    v=numeric(row.get(field, row.get('water') if field=='display' else None))
    lo,hi=LIMITS[field]
    return v if v is not None and lo<=v<=hi else None


def capture(row, field):
    times=row.get('field_capture_times') or {}
    ts=numeric(times.get(field)) if isinstance(times,dict) else None
    if ts is None and field=='display':ts=numeric(row.get('display_capture_time'))
    return ts


def coherent(row, fields):
    # Legacy data remain visible, but unobserved timing is not proof of stability.
    if row.get('extended_conditions_stable') is not True:return False
    times=[capture(row,f) for f in fields]
    end=parse_time(row['time'])
    return all(t is not None and 0<=end-t<=120 for t in times)


def eligible_capture(row, field):
    if field=='display' and row.get('source')!='extended' and row.get('display') is None:return True
    return coherent(row,('display',field))


def fit(points):
    if len(points)<3:return None
    x=[p['power'] for p in points]; y=[p['temperature'] for p in points]
    if max(x)-min(x)<15:return None
    mx,my=mean(x),mean(y);den=sum((v-mx)**2 for v in x)
    if not den:return None
    slope=sum((a-mx)*(b-my) for a,b in zip(x,y))/den
    if slope<0:return None
    return {'intercept':my-slope*mx,'slope':slope,'pmin':min(x),'pmax':max(x),'room_min':min(p['room'] for p in points),'room_max':max(p['room'] for p in points)}


def heating(rows, field, config):
    points=[]; eligible=[]
    for r in rows:
        t=value(r,field); p=numeric(r.get('power')); runtime=numeric(r.get('runtime')); stable=numeric(r.get('stable_runtime',runtime)); room=numeric(r.get('room'))
        if not valid(r) or t is None or p is None or runtime is None or stable is None or stable<300 or runtime<300 or room is None or not r.get('usable') or not eligible_capture(r,field) or not config.get('pump_min',100)<=p<=config.get('pump_max',400):continue
        eligible.append(r)
        points.append({'time':r['time'],'power':p,'temperature':t,'room':room,'cycle':round((parse_time(r['time'])-runtime)/120)})
    model=fit(points); cycles={p['cycle'] for p in points}; errors=[]; covered=0
    for cycle in cycles:
        other=fit([p for p in points if p['cycle']!=cycle])
        for p in points:
            if p['cycle']!=cycle:continue
            if other and other['pmin']<=p['power']<=other['pmax'] and other['room_min']-1<=p['room']<=other['room_max']+1:
                covered+=1;errors.append(abs(other['intercept']+other['slope']*p['power']-p['temperature']))
    coverage=temperature_coverage(eligible,min(config.get('target',55),config.get('wp_limit',55)))
    validated=bool(coverage['complete'] and model and len(points)>=12 and len(cycles)>=3 and model['pmax']-model['pmin']>=30 and covered==len(points) and errors and mean(errors)<=2 and max(errors)<=4)
    return {'model':model,'count':len(points),'cycles':len(cycles),'validation_count':covered,'display_coverage':coverage,'mae':mean(errors) if errors else None,'validated':validated,'points':points[-500:]}


def cooling(rows, field, volume):
    """Learn apparent probe decay, not a tank-wide UA. Stratification may dominate."""
    groups={}
    for r in rows:
        if r.get('mode')=='Standby' and r.get('cooling_session'):
            groups.setdefault(r['cooling_session'],[]).append(r)
    samples=[]
    for session, group in groups.items():
        a=None
        for b in sorted(group,key=lambda r:parse_time(r['time'])):
            t2=value(b,field); ib=numeric(b.get('cooling_room_integral'))
            if t2 is None or ib is None or not eligible_capture(b,field):a=None;continue
            if a is None or b.get('no_draw') is not True:a=b;continue
            hours=(parse_time(b['time'])-parse_time(a['time']))/3600
            if not 0<hours<=24:a=b;continue
            if hours<1:continue
            t1=value(a,field);ia=numeric(a.get('cooling_room_integral'))
            room=(ib-ia)/(hours*3600)
            if not -10<=room<=50 or min(t1,t2)-room<5 or t2>t1+.3:a=b;continue
            if t1-t2<.3:continue
            decay=math.log((t1-room)/(t2-room))/hours
            if math.isfinite(decay) and 0<decay<=1:
                samples.append({'session':session,'start':a['time'],'end':b['time'],'hours':hours,'room':room,'t1':t1,'t2':t2,'decay_per_hour':decay,'rate_k_h':(t1-t2)/hours})
            a=b
    cycles={r['session'] for r in samples}; errors=[]
    for s in samples:
        other=[x['decay_per_hour'] for x in samples if x['session']!=s['session']]
        if other:
            predicted=s['room']+(s['t1']-s['room'])*math.exp(-median(other)*s['hours'])
            errors.append(abs(predicted-s['t2']))
    return {'count':len(samples),'cycles':len(cycles),'decay_per_hour':median(x['decay_per_hour'] for x in samples) if samples else None,'rate_k_h':median(x['rate_k_h'] for x in samples) if samples else None,'mae':mean(errors) if errors else None,'validated':bool(len(samples)>=5 and len(cycles)>=3 and len(errors)==len(samples) and mean(errors)<=1 and max(errors)<=2),'intervals':samples[-100:]}


def train(rows,config):
    rows=sorted((r for r in rows if real(r)),key=lambda r:parse_time(r['time']))
    result={'fields':{},'air':{},'observations':[]}
    for f in FIELDS:
        result['fields'][f]={'heating':heating(rows,f,config),'cooling':cooling(rows,f,config['volume'])}
    for mode in ('Standby','Waermepumpe','Heizstab','Kombibetrieb','Nebenaggregate'):
        stats={k:[] for k in ('l4_room','l4_l5','l1_l2')};raw={k:[] for k in stats}
        for r in rows:
            if r.get('mode')!=mode:continue
            l4,l5,room=value(r,'L4'),value(r,'L5'),numeric(r.get('room'))
            l1,l2=value(r,'L1'),value(r,'L2')
            for k,a,b,fields in (('l4_room',l4,room,('display','L4')),('l4_l5',l4,l5,('L4','L5')),('l1_l2',l1,l2,('L1','L2'))):
                if a is None or b is None:continue
                raw[k].append(a-b)
                if coherent(r,fields):stats[k].append(a-b)
        result['air'][mode]={k:{'raw_count':len(raw[k]),'raw_median':median(raw[k]) if raw[k] else None,'coherent_count':len(stats[k]),'coherent_median':median(stats[k]) if stats[k] else None} for k in stats}
    for r in rows[-500:]:
        result['observations'].append({'time':r['time'],'mode':r.get('mode'),'power':numeric(r.get('power')),'room':numeric(r.get('room')),'session':r.get('cooling_session'),'no_draw':r.get('no_draw'),'stable':eligible_capture(r,'display'),'stable_fields':[f for f in FIELDS if eligible_capture(r,f) and value(r,f) is not None],**{f:value(r,f) for f in FIELDS+AIR}})
    return result
