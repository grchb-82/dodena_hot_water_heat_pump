"""Experimental parallel internal-sensor models. Never used by the primary estimator."""
import math
from datetime import datetime, timezone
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


def cooling_point(row, field):
    if not eligible_capture(row,field):return None
    if isinstance(row.get('field_captures'),dict):
        snap=row['field_captures'].get(field,{})
        if not isinstance(snap,dict) or snap.get('continuous') is not True or snap.get('mode')!='Standby' or snap.get('cooling_session')!=row.get('cooling_session'):return None
        ts=numeric(snap.get('ts')); integral=numeric(snap.get('cooling_room_integral'))
    else:
        ts=parse_time(row['time']); integral=numeric(row.get('cooling_room_integral'))
    temp=value(row,field)
    if None in (ts,integral,temp) or not 0<=parse_time(row['time'])-ts<=120:return None
    return ts,integral,temp


def heating_capture(row, field, config):
    captures=row.get('field_captures')
    if not isinstance(captures,dict):
        return row if valid(row) and eligible_capture(row,field) else None
    snap=captures.get(field)
    if not isinstance(snap,dict) or snap.get('continuous') is not True or snap.get('mode')!='Waermepumpe':return None
    ts=numeric(snap.get('ts'))
    if ts is None or not 0<=parse_time(row['time'])-ts<=120:return None
    candidate={**row,**{k:snap.get(k) for k in ('power','room','runtime','stable_runtime')},'time':datetime.fromtimestamp(ts,timezone.utc).isoformat(),'usable':True}
    return candidate if valid(candidate) else None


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
        t=value(r,field); sample=heating_capture(r,field,config)
        if sample is None:continue
        p=numeric(sample.get('power')); runtime=numeric(sample.get('runtime')); stable=numeric(sample.get('stable_runtime',runtime)); room=numeric(sample.get('room'))
        if t is None or p is None or runtime is None or stable is None or stable<300 or runtime<300 or room is None or not config.get('pump_min',100)<=p<=config.get('pump_max',400):continue
        # A probe can be fitted independently, but display-band validation
        # still requires a coherent display/probe pair.
        if eligible_capture(r,field):eligible.append(sample)
        points.append({'time':r['time'],'power':p,'temperature':t,'room':room,'cycle':round(((capture(r,field) or parse_time(r['time']))-runtime)/120)})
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


def cooling_intervals(rows, field, reasons=None):
    """Select non-overlapping, explicitly draw-free probe intervals."""
    groups={}
    def note(row,reason):
        if reasons is not None:reasons[row['time']]=reason
    for r in rows:
        if r.get('mode')!='Standby':continue
        if r.get('cooling_session'):
            groups.setdefault(r['cooling_session'],[]).append(r)
        else:note(r,'no_cooling_session')
    samples=[]
    for session, group in groups.items():
        a=None
        for b in sorted(group,key=lambda r:parse_time(r['time'])):
            t2=value(b,field); ib=numeric(b.get('cooling_room_integral'))
            if t2 is None:
                bridge=b.get('no_draw') is True and ib is not None and b.get('extended_conditions_stable') is not False
                note(b,'field_missing_draw_free_bridge' if bridge else 'field_missing_chain_broken')
                if not bridge:a=None
                continue
            point=cooling_point(b,field)
            if point is None:
                note(b,'capture_not_eligible');a=None;continue
            if a is None:
                note(b,'first_eligible_measurement_in_session');a=b;continue
            if a.get('physical_cycle') and b.get('physical_cycle') and a['physical_cycle']!=b['physical_cycle']:
                note(b,'physical_cycle_changed');a=b;continue
            if b.get('no_draw') is not True:
                note(b,'no_draw_not_confirmed');a=b;continue
            ta,ia,t1=cooling_point(a,field)
            tb,ib,t2=point
            hours=(tb-ta)/3600
            if not 0<hours<=24:
                note(b,'interval_outside_time_range');a=b;continue
            if hours<1:
                note(b,'interval_too_short');continue
            room=(ib-ia)/(hours*3600)
            if not -10<=room<=50 or min(t1,t2)-room<5 or t2>t1+.3:
                note(b,'ambient_or_temperature_inconsistent');a=b;continue
            if t1-t2<.3:
                note(b,'temperature_drop_too_small');continue
            decay=math.log((t1-room)/(t2-room))/hours
            if math.isfinite(decay) and 0<decay<=1:
                samples.append({'session':session,'physical_cycle':b.get('physical_cycle') or a.get('physical_cycle') or 'cooling:'+session,'start':a['time'],'end':b['time'],'hours':hours,'room':room,'t1':t1,'t2':t2,'decay_per_hour':decay,'rate_k_h':(t1-t2)/hours,'start_capture_ts':ta,'end_capture_ts':tb})
                note(b,'cooling_interval_eligible')
            else:note(b,'decay_outside_model_range')
            a=b
    return samples


def cooling(rows, field, volume):
    """Learn apparent probe decay, not a tank-wide UA. Stratification may dominate."""
    samples=cooling_intervals(rows,field)
    cycles={r['physical_cycle'] for r in samples}; errors=[]
    for s in samples:
        other=[x['decay_per_hour'] for x in samples if x['physical_cycle']!=s['physical_cycle']]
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
            l4,l5,room=value(r,'L4'),value(r,'L5'),numeric((r.get('field_captures') or {}).get('L4',{}).get('room',r.get('room')))
            l1,l2=value(r,'L1'),value(r,'L2')
            for k,a,b,fields in (('l4_room',l4,room,('display','L4')),('l4_l5',l4,l5,('L4','L5')),('l1_l2',l1,l2,('L1','L2'))):
                if a is None or b is None:continue
                raw[k].append(a-b)
                if coherent(r,fields):stats[k].append(a-b)
        result['air'][mode]={k:{'raw_count':len(raw[k]),'raw_median':median(raw[k]) if raw[k] else None,'coherent_count':len(stats[k]),'coherent_median':median(stats[k]) if stats[k] else None} for k in stats}
    for r in rows[-500:]:
        result['observations'].append({'time':r['time'],'mode':r.get('mode'),'power':numeric(r.get('power')),'room':numeric(r.get('room')),'session':r.get('cooling_session'),'field_powers':{f:s.get('power') for f,s in (r.get('field_captures') or {}).items()},'field_times':{f:s.get('ts') for f,s in (r.get('field_captures') or {}).items()},'no_draw':r.get('no_draw'),'stable':eligible_capture(r,'display'),'stable_fields':[f for f in FIELDS if eligible_capture(r,f) and value(r,f) is not None],**{f:value(r,f) for f in FIELDS+AIR}})
    return result
