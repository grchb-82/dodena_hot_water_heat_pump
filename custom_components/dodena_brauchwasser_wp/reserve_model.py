"""Effective stratified hot-water reserve model; no physical boiler control.

L3/L1/L2 are provisional effective outlet/middle/inlet proxies, not verified
geometric probe positions. The volume model is plug flow with ideal mixing;
real piping, draw-induced mixing and recovery need independent measurements.
"""
from math import exp
from statistics import mean
from .model import numeric, parse_time
from .internal_models import real, value, coherent

CAPACITY_WH_L_K = 1.163
TARGETS = (35,38,40,45,50,55)
PROBES = ('L3','L1','L2')
SETTINGS = {
    'cold': (10.,5.,25.,.5,'°C','Kaltwasserzulauftemperatur'),
    'flow': (8.,3.,20.,.5,'l/min','Duschdurchfluss'),
    'target': (38.,30.,50.,.5,'°C','Mischwasser · Solltemperatur'),
    'bucket': (10.,1.,20.,1.,'L','Entnahme je Messschritt'),
    'lead': (0.,0.,15.,.5,'L','Kaltvorlauf · Annahme'),
    'zone_top': (30.,10.,80.,5.,'%','Modellgewicht · L3'),
    'zone_middle': (40.,10.,80.,5.,'%','Modellgewicht · L1'),
    'zone_bottom': (30.,10.,80.,5.,'%','Modellgewicht · L2'),
}


def settings(data):
    stored = data.get('settings', {})
    return {k: v if (v := numeric(stored.get(k))) is not None and spec[1]<=v<=spec[2] else spec[0] for k,spec in SETTINGS.items()}


def fractions(options):
    weights = [options[k] for k in ('zone_top','zone_middle','zone_bottom')]
    return [v/sum(weights) for v in weights]


def temps(values):
    result = [numeric(values.get(k)) for k in PROBES]
    return result if all(v is not None and 0<=v<=90 for v in result) else None


def layers(volume, temperatures, weights, cold):
    return [(volume*w,max(cold,min(90.,t))) for w,t in zip(weights,temperatures)]


def available(zones, target, cold, lead=0.):
    """Useful contiguous target-temperature delivery, excluding cold lead.

    Stop at the first colder layer; never count a later hotter layer as
    uninterrupted delivery. No ongoing heater recovery is promised.
    """
    if target <= cold:
        return None
    result = 0.
    for liters, temp in zones:
        if temp < target:
            break
        result += liters*(temp-cold)/(target-cold)
    return max(0., result-lead)


def draw_bucket(zones, amount, target, cold, lead=0.):
    """Return updated plug-flow layers and volume-averaged mixed water temp.

    Lead is an effective volume at the mixed tap, not an inferred pipe size.
    Hot volume is withdrawn even during the initially cold outlet phase.
    """
    if amount <= 0 or target <= cold:
        raise ValueError('invalid draw volume or target')
    remaining = amount; heat = 0.; withdrawn = 0.; next_zones = list(zones)
    while remaining > 1e-8:
        if not next_zones:
            break
        liters,temp = next_zones.pop(0)
        if liters <= 1e-8:
            continue
        outlet = min(target,max(cold,temp))
        hot_fraction = min(1.,(target-cold)/(temp-cold)) if temp>cold else 1.
        mixed = min(remaining,liters/hot_fraction)
        hot = mixed*hot_fraction
        effective = max(0.,mixed-lead)
        lead = max(0.,lead-mixed)
        heat += effective*(outlet-cold)
        remaining -= mixed; withdrawn += hot
        if liters-hot > 1e-8:
            next_zones.insert(0,(liters-hot,temp))
    # When all initial water is displaced, the additional outlet is cold.
    if withdrawn:
        if next_zones and next_zones[-1][1] == cold:
            v,_ = next_zones[-1]; next_zones[-1] = (v+withdrawn,cold)
        else:
            next_zones.append((withdrawn,cold))
    return next_zones,cold+heat/amount,lead


def heat_layers(zones, thermal_wh, max_temp=75.):
    """Approximate observed heat input uniformly; no hidden heat reconstruction."""
    capacity = sum(v for v,_ in zones)*CAPACITY_WH_L_K
    if not capacity or thermal_wh <= 0:
        return zones
    delta = thermal_wh/capacity
    return [(v,max(t,min(max_temp,t+delta))) for v,t in zones]


def sensor_temperatures(zones, weights):
    """Effective representative positions (centres of the assumed volume zones)."""
    volume = sum(v for v,_ in zones); pos=0.; result=[]
    for w in weights:
        p = (pos+w/2)*volume; pos+=w; acc=0.
        for v,t in zones:
            acc+=v
            if p<=acc+1e-8:
                result.append(t); break
        else:
            result.append(zones[-1][1])
    return result


def usable_series(series):
    """Complete cold-start series with full starting probes and endpoint.

    Require a warm plateau followed by colder delivery, contiguous timing,
    actual measured bucket temperatures, and sufficiently observed energy.
    A partial/aborted/restarted draw is retained but excluded from fitting.
    """
    if series.get('status')!='finished' or series.get('gap') or series.get('aborted'):
        return False
    config=series.get('config',{}); start=series.get('initial',{}); steps=series.get('steps',[])
    t=temps(start.get('fields',{})); cold=numeric(config.get('cold')); target=numeric(config.get('target'))
    volume=numeric(config.get('volume'))
    if t is None or None in (cold,target,volume) or volume<=0 or target<=cold or len(steps)<6 or max(t)<target:
        return False
    if not start.get('coherent') or any(not s.get('draw_valid',s.get('coherent')) or s.get('gap') or s.get('energy_valid') is not True or numeric(s.get('bucket_temp')) is None or numeric(s.get('liters')) is None or s['liters']<=0 for s in steps):
        return False
    if any((numeric(s.get('pause_seconds')) or 0)>300 for s in steps):return False
    # Do not train during prolonged pauses or high energy recovery with unknown
    # thermal distribution. Compressor starts with small observed recovery are fine.
    if sum(s.get('thermal_wh',0.) for s in steps)>volume*CAPACITY_WH_L_K*8:
        return False
    return any(s['bucket_temp']>=target-1 for s in steps[1:-1]) and steps[-1]['bucket_temp']<target-2


def evaluate(series, weights, lead, delivery_factor=1.):
    cfg=series['config']; cold,target=cfg['cold'],cfg['target']
    z=layers(cfg['volume']*delivery_factor,temps(series['initial']['fields']),weights,cold)
    errors=[]; probe_errors=[]; remaining_lead=lead; measured_liters=0.; predicted_liters=0.
    for step in series['steps']:
        # Approximate energy before/during each bucket; the last half is added
        # after delivery. This is intentionally a small-recovery approximation.
        z=heat_layers(z,delivery_factor*(step.get('pre_heat_wh',0.)+.5*step.get('draw_heat_wh',0.)))
        z,pred,remaining_lead=draw_bucket(z,step['liters'],target,cold,remaining_lead)
        errors.append(pred-step['bucket_temp'])
        if step['bucket_temp']>=target-1:measured_liters+=step['liters']
        if pred>=target-1:predicted_liters+=step['liters']
        z=heat_layers(z,delivery_factor*(.5*step.get('draw_heat_wh',0.)+step.get('post_heat_wh',0.)))
        measured=temps(step.get('fields',{})) if step.get('coherent') else None
        if measured is not None:
            probe_errors.extend(a-b for a,b in zip(sensor_temperatures(z,weights),measured))
    return {'mae':mean(map(abs,errors)),'max':max(map(abs,errors)),
            'probe_mae':mean(map(abs,probe_errors)) if probe_errors else None, 'qualified_bucket_volume_error':predicted_liters-measured_liters}


def fit_series(series, options):
    """Bounded grid fit; whole later series are held out, not individual buckets.

    Never infer a unique tank geometry from a uniformly heated initial state.
    An unidentifiable volume distribution retains the prior. One complete
    series can calibrate effective cold lead even if volumes are unidentifiable.
    """
    good=[s for s in series if usable_series(s)]
    if not good:
        return {}
    # Limit training computation while preserving all raw series in storage.
    good=good[-12:]; train=good[:-2] if len(good)>=4 else good; holdout=good[-2:] if len(good)>=4 else []
    prior=fractions(options)
    # Cold lead derived from the first bucket only when initially hot enough.
    lead_samples=[]
    for s in train:
        cold,target=s['config']['cold'],s['config']['target']; first=s['steps'][0]
        if min(temps(s['initial']['fields']))>=target+1 and first['bucket_temp']<=target and first['bucket_temp']>=cold:
            lead_samples.append(min(first['liters'], first['liters']*(target-first['bucket_temp'])/(target-cold)))
    lead=mean(lead_samples) if lead_samples else options['lead']
    def loss(weights, factor, cases):
        reports=[evaluate(s,weights,lead,factor) for s in cases]
        return mean(r['mae']+.08*(r['probe_mae'] or 0.)+.04*abs(r['qualified_bucket_volume_error']) for r in reports)
    # A full, uniformly hot test identifies effective delivery capacity,
    # although it cannot identify individual zone volumes. The factor does
    # not alter the physical volume used for stored heat energy.
    candidates=[(loss(prior,f,train),f) for f in (i/20 for i in range(10,21))]
    baseline=loss(prior,1.,train)
    best,factor=min(candidates,key=lambda x:(x[0],-x[1]))
    delivery_fitted=best+.15<baseline
    factor=factor if delivery_fitted else 1.
    weights=prior; fitted=False
    contrast=sum(max(t)-min(t)>=5 for s in train if (t:=temps(s['initial']['fields'])) is not None)
    if contrast>=2:
        candidates=[]
        for a in range(10,81,10):
            for b in range(10,81,10):
                c=100-a-b
                if 10<=c<=80:
                    w=[a/100,b/100,c/100]
                    for f in (i/20 for i in range(10,21)):
                        candidates.append((loss(w,f,train),w,f))
        candidates.sort(key=lambda r:r[0])
        best,w,f=candidates[0]
        near=[v for err,v,_ in candidates if err<=best+.15]
        identifiable=all(max(v[i] for v in near)-min(v[i] for v in near)<=.3+1e-8 for i in range(3))
        if identifiable and best+.25<loss(prior,factor,train):
            weights=w;factor=f;fitted=True;delivery_fitted=delivery_fitted or f<1.
    validation=[evaluate(s,weights,lead,factor) for s in holdout]
    # Two independent later complete series, at a compatible target/cold
    # setting. This validates bucket-average prediction in that test range,
    # not exact instantaneously available litres at all target temperatures.
    validated=bool(len(holdout)>=2 and all(r['mae']<=2 and r['max']<=5 and abs(r['qualified_bucket_volume_error'])<=max(s['config']['bucket'],10) for r,s in zip(validation,holdout))
                   and all(abs(s['config']['target']-train[-1]['config']['target'])<=.5 and abs(s['config']['cold']-train[-1]['config']['cold'])<=2 for s in good))
    return {'weights':weights,'lead':round(lead,3),'volume_fitted':fitted,
            'delivery_factor':factor,'delivery_fitted':delivery_fitted,
            'lead_fitted':bool(lead_samples),'series':len(good),'training_ids':[s['id'] for s in train],
            'validation_ids':[s['id'] for s in holdout],'validation':validation,'validated':validated,
            'tested_target':train[-1]['config']['target'],'cold':train[-1]['config']['cold'],
            'fit_score':round(loss(weights,factor,train),3),'volume_identifiable':fitted}


def latest_anchor(rows, series, now):
    anchors=[]
    for row in reversed(rows):
        if not real(row) or temps(row) is None or not coherent(row,('display',*PROBES)):
            continue
        ts=parse_time(row['time']); display=value(row,'display')
        if 0<=now-ts<=21600 and display is not None:
            anchors.append((ts,temps(row),display,row.get('mode'),row.get('physical_cycle'),'calibration')); break
    for s in reversed(series):
        if s.get('aborted'):
            continue
        for step in reversed(s.get('steps',[])):
            t=temps(step.get('fields',{})); ts=numeric(step.get('saved_at')); snap=step.get('saved_snapshot',{})
            if t is not None and ts is not None and 0<=now-ts<=21600 and step.get('coherent') and not step.get('corrected'):
                anchors.append((ts,t,numeric(step.get('estimate_at_save')),snap.get('mode'),snap.get('cycle'),'draw')); break
        if anchors and anchors[-1][-1]=='draw':break
        initial=s.get('initial',{}); ts=numeric(s.get('started_at')); t=temps(initial.get('fields',{})); snap=initial.get('snapshot',{})
        if not s.get('steps') and t is not None and ts is not None and 0<=now-ts<=21600 and initial.get('coherent'):
            anchors.append((ts,t,numeric(initial.get('estimate')),snap.get('mode'),snap.get('cycle'),'draw'));break
    return max(anchors,key=lambda a:a[0],default=None)


def forecast(data, rows, series, volume, target, estimate, snapshot, cycle, now, suspected_draw=False,internal=None,stable_runtime=0.):
    """Always identify assumptions; with invalid observations return unavailable."""
    opts=settings(data); model=data.get('model') or {}
    cold=opts['cold']; t=numeric(estimate)
    result={'status':'Unsicher · Eingangsdaten fehlen','temperatures':None,'weights':None,'liters':{},'duschdauer':None,'energy':None,'fill':None,'average':None,'target':opts['target'],'cold':cold,'lead':None,'basis':None}
    if t is None or numeric(volume) is None or volume<=0 or target<=cold or snapshot.get('power') is None or snapshot.get('mode') in ('Unbekannt','Unklar','Ausgeschaltet'):
        return result
    if suspected_draw:
        result['status']='Unsicher · mögliche ungemessene Entnahme'; return result
    anchor=latest_anchor(rows,series,now)
    # Use the known manual probes only while recent and thermally plausible.
    # No continuous internal sensor is implied. An old anchor or a phase
    # change falls back to a homogeneous, explicitly provisional estimate.
    basis='homogeneous_assumption'; temperatures=[t]*3
    internal=(internal or {}).get('fields',{})
    if anchor:
        ts,probe,base,mode,anchor_cycle,source=anchor
        same_cycle=anchor_cycle is not None and anchor_cycle==(cycle or {}).get('id') and not (cycle or {}).get('gap_count')
        if base is not None and (same_cycle or now-ts<=300):
            temperatures=[v+(t-base) for v in probe]; basis=source+'_shifted'
            if same_cycle and mode=='Standby' and snapshot.get('mode')=='Standby' and not (cycle or {}).get('gap_count') and now-ts>300 and numeric(snapshot.get('room')) is not None:
                cooling=[internal.get(k,{}).get('cooling',{}) for k in PROBES]
                if all(m.get('validated') and numeric(m.get('decay_per_hour')) is not None for m in cooling):
                    room=snapshot['room'];temperatures=[room+(v-room)*exp(-m['decay_per_hour']*(now-ts)/3600) for v,m in zip(probe,cooling)];basis='local_cooling_curves'
    if basis=='homogeneous_assumption' and snapshot.get('mode')=='Waermepumpe' and stable_runtime>=300 and not snapshot.get('compressor_pause'):
        p,room=(numeric(snapshot.get(k)) for k in ('power','room'))
        fits=[internal.get(k,{}).get('heating',{}).get('model') for k in PROBES]
        if p is not None and room is not None and all(m and m['pmin']<=p<=m['pmax'] and m['room_min']-1<=room<=m['room_max']+1 for m in fits):
            temperatures=[m['intercept']+m['slope']*p for m in fits];basis='local_heating_curves'
    weights=model.get('weights') or fractions(opts)
    lead=model.get('lead',opts['lead'])
    z=layers(volume,temperatures,weights,cold)
    energy=sum(v*(temp-cold)*CAPACITY_WH_L_K for v,temp in z)/1000
    factor=model.get('delivery_factor',1.)
    delivery=[(v*factor,temp) for v,temp in z]
    liters={str(int(k)) if float(k).is_integer() else str(k):round(available(delivery,k,cold,lead),1) for k in sorted(set(TARGETS+(opts['target'],))) if k>cold}
    duration=available(delivery,opts['target'],cold,lead)/opts['flow'] if opts['target']>cold else None
    status='Initial · homogene Annahme' if basis=='homogeneous_assumption' else 'Vorläufig · interne Temperaturreferenz'
    if model.get('series'):
        status='Kalibriert · experimentell' if model.get('volume_fitted') or model.get('lead_fitted') or model.get('delivery_fitted') else 'Vorläufig · Entnahmedaten vorhanden'
        if anchor and basis.endswith('_shifted') and model.get('validated') and abs(opts['target']-model.get('tested_target',-100))<=.5 and abs(cold-model.get('cold',-100))<=2 and now-anchor[0]<=300:
            status='Validiert im Testbereich · aktuelle Schätzung'
    if basis=='homogeneous_assumption' and model.get('series'):status+=' · homogene Annahme'
    result.update(status=status,temperatures=[round(temp,1) for _,temp in z],weights=weights,liters=liters,duschdauer=round(duration,1) if duration is not None else None,
                  energy=round(energy,3),fill=round(min(100.,max(0.,energy*1000/(volume*CAPACITY_WH_L_K*(target-cold))*100)),1),
                  average=round(sum(v*temp for v,temp in z)/volume,1),lead=round(lead,2),basis=basis,delivery_factor=factor,validated_target=model.get('tested_target') if model.get('validated') else None)
    return result
