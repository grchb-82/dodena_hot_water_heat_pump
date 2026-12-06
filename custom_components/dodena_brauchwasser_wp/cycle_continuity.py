"""Persist plausible physical phases independently of observed learning segments.

A counter and matching endpoints can support continuity, never prove it.
No elapsed gap is added to observed energy, stable runtime or cooling integrals.
"""
from .cooling_resume import identity
from .heat_sources import HEAT
from .model import numeric

PUMP = ('Waermepumpe', 'Kombibetrieb')
MAX_RESTART_GAP = 6 * 3600
COUNTER_TOLERANCE_KWH = .005


def phase(snapshot, paused=False):
    if snapshot.get('mode') in HEAT or paused:
        return 'heating'
    if snapshot.get('mode') == 'Standby':
        return 'cooling'
    return None


def check_resume(saved, current, config):
    """Return a reason and a copy of the physical cycle, if defensible."""
    if not isinstance(saved, dict) or saved.get('identity') != identity(config):
        return 'source_changed_or_missing', None
    old, cycle = saved.get('snapshot'), saved.get('cycle')
    if not isinstance(old, dict) or not isinstance(cycle, dict):
        return 'checkpoint_invalid', None
    ts, now, start = (numeric(x) for x in (old.get('ts'), current.get('ts'), cycle.get('start')))
    if None in (ts, now, start) or not 0 <= start <= ts <= now or now-ts > MAX_RESTART_GAP:
        return 'gap_outside_range', None
    if current.get('supply')=='off':
        return 'supply_changed', None
    if current.get('mode') in ('Unbekannt', 'Unklar') or any(numeric(current.get(k)) is None for k in ('power','energy')):
        return 'awaiting_inputs', None
    if old.get('supply') != 'on' or current.get('supply') != 'on':
        return 'supply_changed', None
    paused = old.get('compressor_pause') is True and current.get('mode')==old.get('mode') and now-ts<=300
    kind = phase(current,paused)
    if kind is None or cycle.get('phase') != kind or old.get('mode') != current.get('mode'):
        return 'mode_changed', None
    if not isinstance(cycle.get('id'), str) or not cycle['id']:
        return 'checkpoint_invalid', None
    p0, p1, e0, e1 = (numeric(x) for x in (old.get('power'),current.get('power'),old.get('energy'),current.get('energy')))
    if None in (p0,p1,e0,e1) or min(p0,p1,e0,e1)<0 or e1 < e0:
        return 'counter_unavailable_or_reset', None
    gap = now-ts
    if paused and current['mode'] in ('Nebenaggregate','Standby','Unklar'):
        low, high = 0, max(config['pump_min'],p0,p1)
    elif kind == 'cooling':
        low, high = 0, config['standby']
    elif current['mode'] == 'Waermepumpe':
        low, high = config['pump_min'], config['pump_max']
    elif current['mode'] == 'Heizstab':
        low, high = config['heater'], config['combo']
    else:
        low, high = config['combo'], max(p0,p1)*1.25
    delta = e1-e0
    if not max(0,low*gap/3600000-COUNTER_TOLERANCE_KWH) <= delta <= high*gap/3600000+COUNTER_TOLERANCE_KWH:
        return 'energy_inconsistent', None
    pump_start = numeric(cycle.get('pump_start'))
    if (current['mode'] in PUMP or paused) and (pump_start is None or not start<=pump_start<=ts):
        return 'checkpoint_invalid', None
    return 'plausible_restart', {**cycle, 'start':start,'pump_start':pump_start,
        'gap_count':max(0,int(numeric(cycle.get('gap_count')) or 0))+1,
        'gap_seconds':max(0.,numeric(cycle.get('gap_seconds')) or 0)+gap,
        'observed_seconds':max(0.,numeric(cycle.get('observed_seconds')) or 0),
        'observed_pump_seconds':max(0.,numeric(cycle.get('observed_pump_seconds')) or 0),
        'status':'plausible_after_gap','resumed_pause':paused}


def new_cycle(snapshot, kind, pump_start=None, start=None):
    start = snapshot['ts'] if start is None else start
    return {'id':f'{kind}:{start}', 'phase':kind, 'start':start,
            'pump_start':pump_start, 'gap_count':0, 'gap_seconds':0., 'observed_seconds':0., 'observed_pump_seconds':0., 'status':'observed'}


def save_checkpoint(data, cycle, snapshot, config, performance=None):
    if cycle is None:
        data.pop('cycle_checkpoint', None)
        return
    data['cycle_checkpoint'] = {'identity':identity(config), 'cycle':dict(cycle),
        'snapshot':{k:snapshot.get(k) for k in ('ts','power','energy','mode','supply','compressor_pause')},
        'performance':dict(performance) if performance is not None else None}


def note(data, reason, snapshot, cycle=None, saved=None):
    events=data.setdefault('cycle_observation_events',[])
    previous=saved.get('cycle') if isinstance(saved,dict) else None
    events.append({'time':snapshot['ts'], 'reason':reason,
                   'cycle':(cycle or {}).get('id'), 'previous_cycle':previous.get('id') if isinstance(previous,dict) else None})
    del events[:-100]


def legacy_cooling_checkpoint(saved):
    """Recover the only physical cycle metadata available before V0.1.16."""
    if not isinstance(saved,dict) or not isinstance(saved.get('snapshot'),dict):
        return None
    start=numeric(saved.get('start'))
    if start is None or not isinstance(saved.get('session'),str):
        return None
    return {'identity':saved.get('identity'), 'snapshot':saved['snapshot'],
            'cycle':{**new_cycle(saved['snapshot'],'cooling',start=start),'id':'cooling:'+saved['session']}, 'performance':None}


def observed_time(cycle, old, current, paused=False):
    """Accumulate only observed seconds, separate from elapsed phase age."""
    if cycle is None or old is None:return
    dt=current['ts']-old['ts']
    if not 0<=dt<=90 or old.get('supply')!='on' or current.get('supply')!='on':return
    if phase(old,old.get('compressor_pause',False))!=cycle['phase'] or phase(current,paused)!=cycle['phase']:return
    cycle['observed_seconds']=(numeric(cycle.get('observed_seconds')) or 0)+dt
    if old.get('mode') in PUMP and current.get('mode') in PUMP:
        cycle['observed_pump_seconds']=(numeric(cycle.get('observed_pump_seconds')) or 0)+dt


def performance_checkpoint(saved, profile):
    """Reject corrupt partial statistics rather than crash the coordinator."""
    p=saved.get('performance')
    if not isinstance(p,dict) or p.get('profile')!=profile:return None
    keys=('start','seconds','energy_wh','wp_wh','heater_wh','room_sum','room_seconds')
    if any(numeric(p.get(k)) is None for k in keys):return None
    values={k:numeric(p[k]) for k in keys}
    if any(values[k]<0 for k in keys if k!='room_sum'):return None
    if 'end' in p:
        end=numeric(p['end'])
        if end is None:return None
        values['end']=end
    return {**p,**values,'observation_gap':True}


def legacy_heating_checkpoint(data, config):
    """One-time recovery from the pre-V0.1.16 persisted stable WP segment.

    If a real measurement belongs to that segment, use its recorded phase age;
    otherwise preserve only the known stable segment as a lower bound. Never
    infer a start from a temperature value or an unrelated calibration cycle.
    """
    from .model import parse_time
    if data.get('model_profile')!=config['profile']:
        return None
    if data.get('reference_profile_sources')!={k:config.get(k) for k in ('power','energy')}:
        return None
    thermal=data.get('thermal'); baseline=data.get('energy_baseline')
    if not isinstance(thermal,dict) or not isinstance(baseline,dict) or thermal.get('mode') not in PUMP or thermal.get('compressor_pause'):
        return None
    ts,stable,power,energy=(numeric(x) for x in (thermal.get('ts'),thermal.get('runtime'),thermal.get('power'),baseline.get('energy')))
    if None in (ts,stable,power,energy) or not 0<=stable<=ts or power<=0 or energy<0:
        return None
    pump_start=heat_start=ts-stable
    basis='stable_segment_lower_bound'
    for r in reversed(data.get('rows',[])):
        if r.get('mode')!=thermal['mode'] or r.get('profile') not in (None,config['profile']) or str(r.get('source','')).startswith('automatic_'):
            continue
        try: measured=parse_time(r['time'])
        except (KeyError,ValueError,TypeError):continue
        run=numeric(r.get('runtime')); segment=numeric(r.get('stable_runtime')); heat=numeric(r.get('heat_runtime'))
        if None in (run,segment) or not ts-stable<=measured<=ts or not 0<=segment<=run<=measured or abs((measured-segment)-(ts-stable))>120:
            continue
        pump_start=measured-run
        heat_start=measured-heat if heat is not None and run<=heat<=measured else pump_start
        basis='recorded_measurement_runtime' if heat is not None and run<=heat<=measured else 'recorded_pump_runtime_lower_bound'
        break
    old={'ts':ts,'power':power,'energy':energy,'mode':thermal['mode'],'supply':'on','compressor_pause':False}
    cycle=new_cycle(old,'heating',pump_start,start=heat_start)
    cycle.update(observed_seconds=stable,observed_pump_seconds=stable,legacy_start_basis=basis)
    return {'identity':identity(config),'snapshot':old,'cycle':cycle,'performance':None}
