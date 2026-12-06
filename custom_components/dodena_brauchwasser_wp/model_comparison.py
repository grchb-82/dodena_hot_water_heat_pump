"""Independent diagnostic models. Never feed their predictions to the active observer.

Predictions are captured before a real observation is appended. Historical rows
without a captured forecast are not retroactively called validation samples.
"""
from collections import defaultdict
from math import log1p
from statistics import mean, median

from .coverage import band
from .const import DEFAULTS
from .heat_sources import HEAT
from .internal_models import coherent, real, value, heating_capture, fit as probe_fit
from .model import numeric, parse_time, predict, valid
from .quality import training_rows
from .source_calibration import cop_at
from .thermal import clamp


MIN_POINTS = 8
MIN_CYCLES = 3


def timestamp(row):
    try:
        return parse_time(row['time'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def cycle_key(row):
    ts, runtime = timestamp(row), numeric(row.get('runtime'))
    if isinstance(row.get('physical_cycle'),str) and row['physical_cycle']:
        return row['physical_cycle']
    return str(round((ts-runtime)/120)) if ts is not None and runtime is not None and runtime>=0 else None


def error_summary(values):
    return {'count':len(values), 'mae':round(mean(map(abs,values)),3) if values else None,
            'max':round(max(map(abs,values)),3) if values else None,
            'bias':round(mean(values),3) if values else None}


def error_breakdown(rows):
    by_mode=defaultdict(list); by_band=defaultdict(list); by_runtime=defaultdict(list); by_version=defaultdict(list)
    for r in rows:
        if not real(r):continue
        t,e=numeric(r.get('water')),numeric(r.get('error_before'))
        if t is None or e is None:continue
        mode=r.get('mode','unknown'); runtime=numeric(r.get('stable_runtime',r.get('runtime')))
        by_mode[mode].append(e)
        by_band[f'{mode} / {band(t)}–{band(t)+10} °C'].append(e)
        by_version[str(r.get('estimate_version') or 'legacy')].append(e)
        if mode=='Waermepumpe' and runtime is not None and runtime>=0:
            key=next((label for limit,label in ((300,'<5 min'),(900,'5–15 min'),(3600,'15–60 min'),(10800,'1–3 h')) if runtime<limit),'>=3 h')
            by_runtime[key].append(e)
    return {name:{k:error_summary(v) for k,v in sorted(group.items())}
            for name,group in (('mode',by_mode),('temperature_band',by_band),('stable_runtime',by_runtime),('version',by_version))}


def reference_review(rows, refs):
    """Similar power is ambiguity, not proof of a false heating endpoint."""
    samples=[(r,timestamp(r),numeric(r.get('water')),numeric(r.get('power')),numeric(r.get('room'))) for r in rows[-5000:] if real(r)]
    report=[]
    for ref in refs[-500:]:
        if ref.get('kind')!='end':continue
        ts,water,power,room=(numeric(ref.get(k)) for k in ('ts','water','power','room'))
        if None in (ts,water,power,room):continue
        end=numeric(ref.get('confirmed_at'))
        end=max(ts,min(ts+900,end)) if end is not None else ts
        overlap=[]; contradictory=[]
        for r,rt,t,p,air in samples:
            if rt is None or t is None or r.get('profile') not in (None,ref.get('profile')) and ref.get('profile') is not None:continue
            if r.get('extended_conditions_stable') is False:continue
            if valid(r) and p is not None and air is not None and abs(p-power)<=5 and abs(air-room)<=2 and abs(t-water)>=4:
                overlap.append({'time':r['time'],'water':t,'power':p,'room':air,'difference':round(t-water,2)})
            if ts<=rt<=end and r.get('mode')=='Standby' and abs(t-water)>2:
                contradictory.append({'time':r['time'],'water':t,'difference':round(t-water,2),'no_draw':r.get('no_draw') is True})
        if overlap or contradictory:
            report.append({'ts':ts,'power':power,'water':water,'room':room,
                'status':'endpoint_observation_conflict' if contradictory else 'power_ambiguous',
                'overlap_count':len(overlap),'overlap':overlap[-10:],
                'endpoint_conflicts':contradictory[-10:]})
    return {'reviewed':sum(r.get('kind')=='end' for r in refs[-500:]),
            'ambiguous':sum(r['status']=='power_ambiguous' for r in report),
            'endpoint_conflicts':sum(r['status']=='endpoint_observation_conflict' for r in report),
            'details':report[-100:]}


def stratification(rows):
    groups=defaultdict(lambda:defaultdict(lambda:{'raw':[],'coherent':[]}))
    for r in rows:
        if not real(r):continue
        for a,b in (('L1','L2'),('L1','L3'),('L2','L3'),('L3','display')):
            x,y=value(r,a),value(r,b)
            if x is None or y is None:continue
            pair=groups[r.get('mode','unknown')][a+'_'+b]
            pair['raw'].append(x-y)
            if coherent(r,(a,b)):pair['coherent'].append(x-y)
    return {mode:{key:{kind:{'count':len(v),'median':round(median(v),3) if v else None,
                    'min':min(v) if v else None,'max':max(v) if v else None} for kind,v in pair.items()}
                  for key,pair in pairs.items()} for mode,pairs in groups.items()}


def runtime_point(row, config=DEFAULTS):
    if not valid(row) or not real(row) or row.get('extended_conditions_stable') is False:return None
    if (numeric(row.get('cycle_gap_count')) or 0)>0 or (numeric(row.get('cycle_gap_seconds')) or 0)>0:return None
    cycle=cycle_key(row)
    if cycle is None:return None
    captured=heating_capture(row,'display',config)
    if captured is None:return None
    p,t,room,runtime=(numeric(captured.get(k)) for k in ('power','water','room','runtime'))
    if None in (p,t,room,runtime) or not config['pump_min']<=p<=config['pump_max']:return None
    return {'cycle':cycle,'power':p,'water':t,'room':room,'runtime':runtime}


def runtime_fit_details(rows, config=DEFAULTS):
    """Regularized two-feature fit, equally weighted by independent cycles.

    Power and log elapsed compressor runtime are intentionally distinct inputs.
    Starting water temperature is unknown, so this is not a physical law.
    """
    pts=[p for r in rows if (p:=runtime_point(r,config)) is not None]
    counts=defaultdict(int)
    for p in pts:counts[p['cycle']]+=1
    details={'count':len(pts),'cycles':len(counts)}
    if len(pts)<MIN_POINTS:return None,{**details,'reason':'insufficient_points'}
    if len(counts)<MIN_CYCLES:return None,{**details,'reason':'insufficient_cycles'}
    pvals=[p['power'] for p in pts]; runtimes=[p['runtime'] for p in pts]; rooms=[p['room'] for p in pts]
    if max(pvals)-min(pvals)<15 or max(runtimes)-min(runtimes)<600:return None,{**details,'reason':'insufficient_feature_spread'}
    weights=[1/counts[p['cycle']] for p in pts]; total=sum(weights)
    xs=[p['power']/30 for p in pts]; zs=[log1p(p['runtime']/600) for p in pts]; ys=[p['water'] for p in pts]
    avg=lambda values:sum(w*v for w,v in zip(weights,values))/total
    mx,mz,my=map(avg,(xs,zs,ys)); x=[v-mx for v in xs]; z=[v-mz for v in zs]; y=[v-my for v in ys]
    dot=lambda a,b:sum(w*i*j for w,i,j in zip(weights,a,b))
    # Small ridge penalty protects correlated power/runtime inputs.
    xx,zz,xz=dot(x,x)+.1,dot(z,z)+.1,dot(x,z)
    xy,zy=dot(x,y),dot(z,y); det=xx*zz-xz*xz
    if det<=0:return None,{**details,'reason':'degenerate_fit'}
    a,b=(xy*zz-zy*xz)/det,(zy*xx-xy*xz)/det
    if a<0 or b<0:return None,{**details,'reason':'non_monotonic_fit'}
    return {'intercept':my-a*mx-b*mz,'power_coef':a,'runtime_coef':b,'pmin':min(pvals),'pmax':max(pvals),
            'runtime_min':min(runtimes),'runtime_max':max(runtimes),'room_min':min(rooms),'room_max':max(rooms),
            'count':len(pts),'cycles':len(counts)},{**details,'reason':'experimental_fit'}


def runtime_fit(rows,config=DEFAULTS):
    return runtime_fit_details(rows,config)[0]


def runtime_predict(model,power,runtime,room):
    if not model or None in (power,runtime,room):return None
    if not (model['pmin']<=power<=model['pmax'] and model['runtime_min']<=runtime<=model['runtime_max'] and model['room_min']-1<=room<=model['room_max']+1):return None
    return clamp(model['intercept']+model['power_coef']*power/30+model['runtime_coef']*log1p(runtime/600))


def fit_candidates(rows, config, exclude_cycle=None):
    """Train only on earlier independent cycles when evaluating a forecast."""
    rows=[r for r in rows if exclude_cycle is None or cycle_key(r)!=exclude_cycle]
    runtime,runtime_status=runtime_fit_details(rows,config)
    points=[]; offsets=[]; groups=set()
    for r in rows:
        l3=value(r,'L3'); display=value(r,'display')
        if l3 is None or display is None or not coherent(r,('display','L3')) or not real(r):continue
        capture=heating_capture(r,'L3',config)
        cycle=cycle_key(r)
        if capture is None or cycle is None:continue
        power=numeric(capture.get('power')); room=numeric(capture.get('room'))
        if power is None or room is None or not config['pump_min']<=power<=config['pump_max']:continue
        points.append({'power':power,'temperature':l3,'room':room})
        offsets.append(display-l3);groups.add(cycle)
    proxy=None
    if len(points)>=MIN_POINTS and len(groups)>=MIN_CYCLES:
        fitted=probe_fit(points)
        if fitted:proxy={**fitted,'display_offset':median(offsets),'paired_count':len(offsets),'cycles':len(groups)}
    l3_reason='experimental_fit' if proxy else 'insufficient_points' if len(points)<MIN_POINTS else 'insufficient_cycles' if len(groups)<MIN_CYCLES else 'insufficient_or_non_monotonic_fit'
    return {'power_runtime':runtime,'l3_proxy':proxy,'readiness':{'power_runtime':runtime_status,'l3_proxy':{'count':len(points),'cycles':len(groups),'reason':l3_reason}}}


def energy_prediction(data, rows, snapshot, config):
    """Forecast from the last real measurement and fully observed energy interval.

    Future no-draw confirmation is needed before scoring; it is not an input
    to the forecast. This allows later confirmation without hindsight fitting.
    """
    interval=data.get('heat_interval',{})
    previous=next((r for r in reversed(rows) if real(r)),None)
    if not interval.get('valid') or previous is None or previous.get('mode')!=snapshot['mode'] or previous.get('extended_conditions_stable') is False:return None
    ts=timestamp(previous); now=snapshot['ts']; temp=numeric(previous.get('water'))
    wp,heater,loss=(numeric(interval.get(k)) for k in ('wp','heater','loss'))
    if None in (ts,temp,wp,heater,loss) or min(wp,heater,loss)<0 or not 0<now-ts<=10800 or wp+heater<=0:return None
    # Runtime energy integration is independent of future observed temperature.
    cop=cop_at(data.get('cop_model',{}),snapshot.get('room'),temp,config.get('cop_initial',2.5))
    factor=data.get('cop_model',{}).get('heater_factor') or 1.
    result=clamp(temp+(wp*cop+heater*factor-loss)/(config['volume']*1.163))
    if snapshot['mode']=='Waermepumpe':result=min(config['wp_limit'],result)
    return result


def hybrid_weight(data, energy, age):
    """Conservative candidate weight; use paired historical errors only if adequate."""
    review=data.get('comparison_report',{})
    validated=bool(data.get('wp_validated'))
    weight=.45 if validated else .2
    if validated:
        # The thermal anchor gets less reliable as it ages, even in an observed interval.
        weight+=min(.15,max(0.,age-900)/7200*.15)
        band_errors=(data.get('validated_model') or {}).get('validation_band_errors') or {}
        local=band_errors.get(f'{band(energy)}–{band(energy)+10} °C',{})
        mae=numeric(local.get('mae'))
        if mae is not None:weight*=max(.4,min(1.,2/max(.1,mae)))
    paired=review.get('paired_energy_power',{})
    a=numeric(paired.get('energy',{}).get('mae')); b=numeric(paired.get('power',{}).get('mae'))
    if paired.get('count',0)>=6 and paired.get('cycles',0)>=3 and None not in (a,b):
        weight=.5*weight+.5*(a+.2)/(a+b+.4)
    if not validated:weight=min(.3,weight)
    refs=review.get('references',{})
    if refs.get('ambiguous',0) or refs.get('endpoint_conflicts',0):weight=min(weight,.2)
    return round(max(.1,min(.65,weight)),3)


def forecasts(data,rows,active,snapshot,runtime,stable_runtime,cycle,config):
    """Experimental forecasts for an observation, captured before training."""
    mode=snapshot['mode']; power=numeric(snapshot.get('power')); room=numeric(snapshot.get('room'))
    rows=[r for r in rows if (ts:=timestamp(r)) is not None and ts<snapshot['ts']]
    result={}
    if not data.get('enabled',True) or mode not in HEAT or snapshot.get('compressor_pause'):return result
    energy=energy_prediction(data,rows,snapshot,config)
    if energy is not None:result['energy_only']=round(energy,3)
    if mode=='Waermepumpe' and power is not None and room is not None and stable_runtime>=300:
        power_temp=None
        if active and active['pmin']<=power<=active['pmax'] and active.get('rmin',room)-1<=room<=active.get('rmax',room)+1:
            power_temp=min(config['wp_limit'],clamp(predict(active,{'power':power,'room':room})))
            result['power_only']=round(power_temp,3)
        if energy is not None and power_temp is not None:
            # A bounded, experimental influence. An unvalidated or ambiguous
            # curve gets less weight; nothing here changes the live observer.
            last=next(r for r in reversed(rows) if real(r))
            weight=hybrid_weight(data,energy,snapshot['ts']-timestamp(last))
            result['energy_weighted_hybrid']=round(energy*(1-weight)+power_temp*weight,3)
            result['hybrid_power_weight']=weight
        # Evaluate data-driven candidates on a cycle not used in their fit.
        current_cycle=(cycle or {}).get('id')
        models=fit_candidates(training_rows(data,rows),config,current_cycle) if current_cycle else {}
        if not (cycle or {}).get('gap_count'):
            candidate=runtime_predict(models.get('power_runtime'),power,runtime,room)
            if candidate is not None:result['power_runtime']=round(min(config['wp_limit'],candidate),3)
        l3=models.get('l3_proxy')
        if l3 and l3['pmin']<=power<=l3['pmax'] and l3['room_min']-1<=room<=l3['room_max']+1:
            result['l3']=round(clamp(l3['intercept']+l3['slope']*power),3)
            result['l3_display_proxy']=round(clamp(result['l3']+l3['display_offset']),3)
    return result


CANDIDATES=('energy_only','energy_weighted_hybrid','power_only','power_runtime','l3_display_proxy','l3')


def score(rows):
    predictions=defaultdict(list); baseline=defaultdict(list); cycles=defaultdict(set)
    for r in rows:
        if not real(r) or r.get('extended_conditions_stable') is False:continue
        values=r.get('comparison_predictions')
        if not isinstance(values,dict):continue
        for k in CANDIDATES:
            if k in ('energy_only','energy_weighted_hybrid') and not (r.get('heat_no_draw') is True and r.get('heat_interval_valid') is True):continue
            if k=='l3' and not coherent(r,('display','L3')):continue
            p=numeric(values.get(k)); t=value(r,'L3') if k=='l3' else numeric(r.get('water'))
            e=numeric(r.get('error_before'))
            if p is None or t is None or (e is None and k!='l3'):continue
            predictions[k].append(p-t)
            if k!='l3':baseline[k].append(e)
            if (cycle:=cycle_key(r)) is not None:cycles[k].add(cycle)
    return {k:{'candidate':error_summary(predictions[k]),'active_same_measurements':error_summary(baseline[k]),
               'cycles':len(cycles[k]),'status':'experimental_only'} for k in CANDIDATES}


def model_switch(data,profile,kind,validated,now):
    new={'profile':profile,'type':kind,'validated':bool(validated)}
    old=data.get('last_active_model')
    if new==old:return
    events=data.setdefault('model_switches',[])
    events.append({'time':now,'previous':old,'current':new});del events[:-100]
    data['last_active_model']=new


def paired_energy_power(rows):
    energy=[]; power=[]; cycles=set()
    for r in rows:
        p=r.get('comparison_predictions')
        if not real(r) or not isinstance(p,dict) or r.get('extended_conditions_stable') is False or not (r.get('heat_no_draw') is True and r.get('heat_interval_valid') is True):continue
        a,b,t=(numeric(x) for x in (p.get('energy_only'),p.get('power_only'),r.get('water')))
        if None in (a,b,t):continue
        energy.append(a-t); power.append(b-t)
        if (cycle:=cycle_key(r)) is not None:cycles.add(cycle)
    return {'count':len(energy),'cycles':len(cycles),'energy':error_summary(energy),'power':error_summary(power)}


def historical_model_types(rows):
    """Model labels observed at real calibration times, not continuous switch times."""
    counts=defaultdict(int); changes=[]; previous=None
    ordered=sorted((r for r in rows if real(r) and timestamp(r) is not None and isinstance(r.get('model_type'),str)),key=timestamp)
    for r in ordered:
        kind=r['model_type'];counts[kind]+=1
        if previous is not None and previous!=kind:changes.append({'measurement_time':r['time'],'previous':previous,'current':kind})
        previous=kind
    return {'counts':dict(counts),'observed_changes':changes[-100:],'change_count':len(changes)}


def report(rows,refs):
    return {'errors':error_breakdown(rows),'references':reference_review(rows,refs),
            'stratification':stratification(rows),'prospective_comparison':score(rows),
            'paired_energy_power':paired_energy_power(rows),'historical_model_types':historical_model_types(rows)}
