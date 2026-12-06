"""Bounded session history and explainable measurement eligibility."""
from .model import valid, numeric
from .learning import early_valid

def session_end(data, session, old, new, reason=None):
    if reason is not None:pass
    elif not old or not 0<=new['ts']-old['ts']<=90:reason='observation_gap'
    elif new.get('power') is None:reason='power_missing'
    elif new.get('supply')!='on':reason='supply_unavailable_or_off'
    elif new.get('mode')!='Standby':reason='mode_changed'
    elif new.get('room') is None or old.get('room') is None:reason='room_missing'
    else:reason='continuity_lost'
    history=data.setdefault('cooling_session_ends',[])
    history.append({'session':session,'time':new['ts'],'reason':reason})
    del history[:-100]

def measurement_reason(row):
    if valid(row):return 'eligible_wp'
    if early_valid(row):return 'provisional_only'
    if row.get('mode')=='Standby':
        if not row.get('cooling_session'):return 'no_cooling_session'
        if not row.get('no_draw'):return 'no_draw_not_confirmed_or_first_measurement'
        if row.get('cooling_room_integral') is None:return 'room_integral_missing'
        return 'cooling_pair_required'
    if row.get('mode')!='Waermepumpe':return 'other_heat_source'
    if row.get('extended_conditions_stable') is False:return 'extended_capture_unstable'
    if numeric(row.get('power')) is None or numeric(row.get('room')) is None:return 'input_missing'
    if (numeric(row.get('stable_runtime',row.get('runtime'))) or 0)<300:return 'stable_runtime_too_short'
    return 'not_eligible_wp'


def restore_failure(saved, current, config):
    from .cooling_resume import identity, MAX_GAP
    old=saved.get('snapshot') or {}
    if not isinstance(old,dict):return 'restart_checkpoint_invalid'
    if saved.get('identity')!=identity(config):return 'restart_source_changed'
    if current.get('mode')!='Standby':return 'restart_mode_changed'
    ts=numeric(old.get('ts'))
    if ts is None or not 0<=current['ts']-ts<=MAX_GAP:return 'restart_observation_gap'
    if any(numeric(x.get(k)) is None for x in (old,current) for k in ('power','room','energy')):return 'restart_input_missing'
    return 'restart_continuity_not_verified'


def measurement_report(rows, config):
    """Per-row eligibility, not a guarantee of fit or independent validation."""
    from .internal_models import FIELDS, heating_capture, cooling_intervals, value, real
    from .cooling import intervals
    from .profile_loader import scoped
    rows=[r for r in scoped(rows,config['profile']) if real(r)]
    main={}; internal={f:{} for f in FIELDS}
    intervals(rows,config['volume'],main)
    for f in FIELDS:cooling_intervals(rows,f,internal[f])
    result={}
    for row in rows:
        key=row['time']; mode=row.get('mode')
        rec={'time':key,'reason':measurement_reason(row),'internal':{}}
        if mode=='Standby':
            rec['cooling_reason']=main.get(key,'no_cooling_session')
            rec['internal']={f:internal[f].get(key,'not_eligible') for f in FIELDS}
        elif mode=='Waermepumpe':
            for f in FIELDS:
                sample=heating_capture(row,f,config)
                rec['internal'][f]='missing' if value(row,f) is None else 'eligible' if sample and config['pump_min']<=sample['power']<=config['pump_max'] else 'capture_not_eligible'
        result[key]=rec
    return result


def measurement_details(row, rows, config):
    return measurement_report(rows,config).get(row['time'],{'time':row['time'],'reason':measurement_reason(row),'internal':{}})


LABELS = {
    'eligible_wp':'Für WP-Modell geeignet',
    'provisional_only':'Nur vorläufige Kennlinie',
    'no_cooling_session':'Keine Abkühlsitzung',
    'physical_cycle_changed':'Physischer Zyklus gewechselt',
    'first_eligible_measurement_in_session':'Erste geeignete Messung der Sitzung',
    'no_draw_not_confirmed':'Entnahmefreiheit nicht bestätigt',
    'no_draw_not_confirmed_or_first_measurement':'Keine bestätigte Entnahmefreiheit',
    'room_integral_missing':'Raumtemperaturverlauf fehlt',
    'cooling_pair_required':'Abkühl-Messpaar erforderlich',
    'cooling_interval_eligible':'Geeignetes Abkühlintervall',
    'interval_too_short':'Abkühlintervall unter einer Stunde',
    'interval_outside_time_range':'Abkühlintervall außerhalb Zeitgrenzen',
    'temperature_drop_too_small':'Temperaturabfall zu gering',
    'ambient_or_temperature_inconsistent':'Temperaturverlauf nicht plausibel',
    'heat_loss_outside_model_range':'Wärmeverlust außerhalb Modellgrenzen',
    'other_heat_source':'Andere Betriebsart · separates Modell',
    'extended_capture_unstable':'Erfassung nicht stabil',
    'input_missing':'Eingangsdaten fehlen',
    'stable_runtime_too_short':'Stabile Laufzeit zu kurz',
    'not_eligible_wp':'Nicht für WP-Kennlinie geeignet',
}

def label(reason):
    return LABELS.get(reason,reason)
