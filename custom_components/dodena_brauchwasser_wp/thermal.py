"""Experimental thermal observer. No synthetic observations enter training."""
import math
from .model import numeric, parse_time, estimate, predict
from .learning import provisional
from .heat_sources import split,heat_power
from .operation import target_for
from .profile_loader import scoped
from .source_calibration import cop_at,project_combined
from .quality import training_rows
from .draw_detection import assess_drop


def clamp(t):
    return max(5., min(75., t))


def observe(data, rows, model, s, runtime, config):
    now=s['ts']; mode=s['mode']; p=s['power']; room=s['room']; target=target_for(data,config)
    old=data.get('thermal') or {}; latest=max(rows,key=lambda r:parse_time(r['time']),default=None)
    t=numeric(old.get('temperature')); t=t if t is not None else (latest['water'] if latest else target)
    dt=max(0,min(90,now-old.get('ts',now)))
    stamp=latest['time'] if latest else None
    measurement_changed=bool(latest and stamp!=old.get('measurement'))
    known_draw=isinstance(data.get('reserve_profiles',{}).get(config.get('profile','generic'),{}).get('active'),dict)
    if now==old.get('ts') and (latest['time'] if latest else None)==old.get('measurement') and mode==old.get('mode') and p==old.get('power') and bool(s.get('compressor_pause'))==bool(old.get('compressor_pause')) and not known_draw:
        return round(t,1),old.get('quality','Thermisches Modell / unvalidiert'),old.get('uncertainty','Hoch'),mode=='Waermepumpe' and now<old.get('draw_until',0)
    capacity=config['volume']*1.163 # Wh/K
    ambient=room if room is not None else 13.
    # Assumed heat loss coefficient, not the electrical standby consumption.
    loss=max(0,t-ambient)*data.get("loss_model",{}).get("u",1.0)
    prev=old.get('mode'); prev_p=numeric(old.get('power'))
    heat=0.
    wp,he=split(prev_p,prev,old.get('heater_nominal',config.get('heater_power',1200)))
    he=(he or 0)*(data.get('cop_model',{}).get('heater_factor') or 1.)
    cop=cop_at(data.get('cop_model',{}),room,t,config.get('cop_initial',2.5))
    wp_heat=(wp or 0.)*cop
    if dt>0 and 'wp_limit' in config:wp_heat=min(wp_heat,max(0.,(config['wp_limit']-t)*capacity*3600/dt))
    heat=wp_heat+he
    if (prev not in (None,'Unbekannt','Unklar') or old.get('compressor_pause')) and now-old.get('ts',now)<=90:
        t+=(heat-loss)*dt/3600/capacity
    quality='Thermisches Modell / unvalidiert'; uncertainty='Hoch'
    pending,event_ts,draw_until=assess_drop(old,s,runtime,measurement_changed=measurement_changed,known_draw=known_draw)
    draw=event_ts is not None and event_ts!=old.get('draw_event_ts')
    power_gain=0.; power_prediction=None; thermal_before_power=t
    if mode=='Waermepumpe' and p is not None and t<=config.get('wp_limit',75):
        strict=estimate(model,p,room,mode,runtime)
        if strict is not None:
            predicted=strict
            if data.get('wp_validated',True):quality='Validierte Kennlinie / thermisch kombiniert'; uncertainty='Validierungsfehler siehe Diagnose'
            else:quality='Kennlinie / erneute Validierung nötig'; uncertainty='Hoch / Validierung verloren'
        elif model and runtime>=60:
            predicted=predict(model,dict(power=p,room=room)); quality='Kennlinie / außerhalb Validierung'
        else:
            candidate=provisional(training_rows(data,rows),scoped(data.get('references',[]),config.get('profile','generic')),target)
            predicted=predict(candidate,dict(power=p,room=room)); quality=candidate['type']+' / unvalidiert'
            if not candidate['pmin']<=p<=candidate['pmax']:quality+=' / Extrapolation'
        if runtime>=60:
            # Time based blending; a new heating phase gets a fresh estimate.
            alpha=1-math.exp(-dt/300)
            correction=(min(config.get('wp_limit',75),clamp(predicted))-t)*alpha
            # Bound model corrections, not actual observed water draws.
            applied=max(-dt/120,min(dt/120,correction))
            difference=min(config.get('wp_limit',75),clamp(predicted))-t
            power_prediction=min(config.get('wp_limit',75),clamp(predicted))
            power_gain=applied/difference if difference else 0.
            t+=applied
            if abs(correction)>dt/120 and dt>0:quality+=" / Korrektur begrenzt"
            if draw: t=min(t,clamp(predicted)); quality+=' / mögliche Entnahme'; power_gain=None
        else: quality='Anlauf / thermische Näherung'
    elif s.get('compressor_pause') and mode!='Heizstab':
        quality='Kompressorpause / thermische Abkühlung'; uncertainty='Hoch / mögliche Abtauung'
    elif mode=='Standby':
        end=data.get('confirmed_end_ts')
        if end is not None and end!=old.get('end_applied') and now-end<=90 and data.get('confirmed_end_confidence','plausible_end')=='plausible_end':
            t=target
            power_gain=None
            old['end_applied']=end
            uncertainty='Angenommenes reguläres Heizende'
        quality='Standby / Abkühlmodell, Entnahmen unbekannt'
        if uncertainty!='Angenommenes reguläres Heizende':uncertainty='Entnahmen unbekannt / Abkühlmodell '+('validiert' if data.get('loss_model',{}).get('validated') else 'nicht validiert')
    elif mode in ('Heizstab','Kombibetrieb'):
        quality='Heizstab / thermische Näherung' if mode=='Heizstab' else 'Kombibetrieb / thermische Näherung'
        if mode=='Kombibetrieb' and runtime>=60 and t<=config.get('wp_limit',75) and s.get('wp_power') is not None and room is not None:
            combo=data.get('combined_model'); points=project_combined(training_rows(data,rows),config)
            if combo is None and len(points)>=5:
                combo=provisional(points,[],min(target,config.get('wp_limit',55)))
            if combo and combo['pmin']<=s['wp_power']<=combo['pmax']:
                predicted=min(config.get('wp_limit',75),clamp(predict(combo,dict(power=s['wp_power'],room=room))))
                # Conservative, gradual contribution of independent combined fit; thermal energy still counts both sources.
                power_gain=(1-math.exp(-dt/300))*.35; power_prediction=predicted
                t+=(predicted-t)*(1-math.exp(-dt/300))*.35
                quality+=' / separate Kombikennlinie'
    elif mode in ('Unbekannt','Unklar'): quality='Messdaten unsicher / letzter Modellwert'
    # Apply each real observation once, including standby measurements.
    seen=old.get('measurement'); stamp=latest['time'] if latest else None
    if latest and stamp!=seen:
        t=latest['water']; quality='Manuelle Messung / Referenz'; uncertainty='Messwert zum Erfassungszeitpunkt'; power_gain=None
    draw=mode=='Waermepumpe' and not s.get('compressor_pause') and not known_draw and now<draw_until
    t=clamp(t)
    data['thermal']=dict(temperature=t,ts=now,mode=mode,power=p,runtime=runtime,compressor_pause=bool(s.get('compressor_pause')),heater_nominal=s.get('heater_nominal',config.get('heater_power',1200)),measurement=stamp,draw_until=draw_until,draw_event_ts=event_ts,draw_candidate=pending,quality=quality,uncertainty=uncertainty,end_applied=old.get('end_applied'),power_model_weight=power_gain,thermal_model_weight=1-power_gain if power_gain is not None else None,thermal_before_power=thermal_before_power,power_prediction=power_prediction)
    return round(t,1),quality,uncertainty,draw
