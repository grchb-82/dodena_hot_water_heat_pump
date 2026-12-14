"""Persistent, explicit draw-test state machine, independent of calibration rows."""
from copy import deepcopy
from math import isclose
from uuid import uuid4
from .model import numeric
from .reserve_model import SETTINGS, settings, fit_series
from .extended_calibration import LIMITS
from .water_meter import FIELDS as WATER_FIELDS

FIELDS = ('display','L1','L2','L3','L4','L5','bucket_temp','liters')
MAX_STEPS = 200
MAX_SERIES = 500


def state(data, profile):
    return data.setdefault('reserve_profiles',{}).setdefault(profile,{})


def active(data):
    return isinstance(data.get('active'),dict)


def snapshot(core):
    s=core.current
    return {**{k:s.get(k) for k in ('ts','power','energy','room','humidity','mode','supply','wp_power','heater_power')+WATER_FIELDS},
            'cycle':(core.physical_cycle or {}).get('id')}


def set_setting(data, key, value):
    if active(data):
        raise ValueError('Messreihe zuerst abschließen oder abbrechen')
    default,low,high,step,_,_=SETTINGS[key]; n=numeric(value)
    if n is None or not low<=n<=high or not isclose((n-low)/step,round((n-low)/step),abs_tol=1e-6):
        raise ValueError(f'{key}: {low}–{high}, Schritt {step}')
    data.setdefault('settings',{})[key]=n
    # A changed configuration must not silently use a stale fit. Raw tests
    # are kept; compatible series can still be evaluated with the new prior.
    if key in ('cold','lead','zone_top','zone_middle','zone_bottom'):
        data.pop('model',None);data.pop('fit_fingerprint',None)


def set_field(data, key, value, now, observation=None):
    if key not in FIELDS:
        raise ValueError('Unbekanntes Messfeld')
    current=data.get('active')
    if current and current.get('phase') not in ('awaiting_values','correction'):
        raise ValueError('Messwerte erst nach Ende der Entnahme eingeben')
    if not current and key in ('bucket_temp','liters'):
        raise ValueError('Zuerst Messreihe starten')
    low,high=LIMITS.get(key,(0,75) if key=='bucket_temp' else (0.1,50))
    n=numeric(value)
    if n is None or not low<=n<=high:
        msg=f'{key}: {low}–{high}'
        data.setdefault('draft',{}).pop(key,None);data.setdefault('draft_errors',{})[key]=msg
        return msg
    data.setdefault('draft_errors',{}).pop(key,None)
    data.setdefault('draft',{})[key]={'value':round(n,1),'ts':now,'snapshot':observation}
    return None


def values(data, now, earliest=None):
    if data.get('draft_errors'):raise ValueError('; '.join(data['draft_errors'].values()))
    draft=data.get('draft',{})
    valid={k:v for k,v in draft.items() if isinstance(v,dict) and numeric(v.get('ts')) is not None
           and 0<=now-v['ts']<=180 and (earliest is None or v['ts']>=earliest)}
    fields={k:v['value'] for k,v in valid.items() if k in LIMITS}
    coherent=all(k in fields for k in ('display','L1','L2','L3'))
    return fields,coherent,valid


def start(data, snap, volume, estimate, cop, heater_factor):
    if active(data):
        raise ValueError('Eine Messreihe läuft bereits')
    if len(data.get('series',[]))>=MAX_SERIES:
        raise ValueError('Messreihenlimit erreicht; Daten zunächst sichern')
    opts=settings(data); now=snap['ts']; fields,coherent,valid=values(data,now)
    if 'display' not in fields:
        raise ValueError('Zuerst aktuelle Ausgangs-Displaytemperatur eingeben')
    if not coherent:
        raise ValueError('Für die Ausgangsmessung Display, L1, L2 und L3 innerhalb von drei Minuten eingeben')
    if opts['target']<=opts['cold'] or volume<=0 or snap.get('power') is None or snap.get('energy') is None:
        raise ValueError('Eingangsdaten, Speichervolumen oder Temperaturen ungültig')
    data['active']={'id':uuid4().hex,'status':'active','phase':'ready','started_at':now,'config':{**opts,'volume':volume,'cop':cop,'heater_factor':heater_factor},
                    'initial':{'fields':fields,'captures':valid,'coherent':coherent,'snapshot':snap,'estimate':estimate},
                    'steps':[],'last_snapshot':snap,'thermal_wh':0.,'integrated_electrical_wh':0.,'energy_valid':True,'gap':False,'restarts':0,'model_before':deepcopy(data.get('model',{}))}
    data['draft']={};data['draft_errors']={}


def observe(data, snap):
    """Integrate only adjacent observed source powers; a gap taints the test."""
    s=data.get('active')
    if not s:return
    old=s.get('last_snapshot') or snap
    dt=snap['ts']-old['ts']
    if dt<0 or dt>90 or old.get('supply')!=snap.get('supply'):
        s['gap']=True; s['energy_valid']=False
    elif dt>0:
        e0,e1=numeric(old.get('energy')),numeric(snap.get('energy'))
        wp,he=(numeric(old.get(k)) for k in ('wp_power','heater_power'))
        if e0 is None or e1 is None or e1<e0 or old.get('power') is None or snap.get('power') is None or wp is None or he is None or old.get('mode') in ('Unklar','Unbekannt'):
            s['energy_valid']=False
        else:
            cfg=s['config']; s['thermal_wh']+=dt/3600*(wp*cfg['cop']+he*cfg['heater_factor'])
            s['integrated_electrical_wh']=s.get('integrated_electrical_wh',0.)+dt/3600*old['power']
    s['last_snapshot']=snap


def restart(data, snap):
    s=data.get('active')
    if s:
        # Never reconstruct draw/heat during HA downtime. Preserve progress.
        s.update(gap=True,energy_valid=False,restarts=s.get('restarts',0)+1,last_snapshot=snap)
        if s['phase']=='drawing':
            s['phase']='interrupted_draw'
        data['draft']={}


def begin(data,snap):
    s=data.get('active')
    if not s or s['phase']!='ready':raise ValueError('Messreihe nicht für eine neue Entnahme bereit')
    if len(s['steps'])>=MAX_STEPS:raise ValueError('Maximale Messschrittzahl erreicht')
    observe(data,snap)
    s['pending']={'start_snapshot':snap,'heat_at_start':s['thermal_wh'],'started_at':snap['ts'],'gap':False}
    s['phase']='drawing'; data['draft']={};data['draft_errors']={}


def end(data,snap):
    s=data.get('active')
    if not s or s['phase'] not in ('drawing','interrupted_draw'):raise ValueError('Keine begonnene Entnahme')
    observe(data,snap)
    p=s['pending']; p.update(end_snapshot=snap,ended_at=snap['ts'],heat_at_end=s['thermal_wh'],gap=s['phase']=='interrupted_draw' or s['gap'])
    s['phase']='awaiting_values'; data['draft']={};data['draft_errors']={}
    data['draft']['liters']={'value':s['config']['bucket'],'ts':snap['ts']}


def save(data,snap,estimate):
    s=data.get('active')
    if not s or s['phase'] not in ('awaiting_values','correction'):raise ValueError('Zuerst Entnahme beenden')
    now=snap['ts']; p=s['pending']; correction=s['phase']=='correction'
    fields,coherent,valid=values(data,now,None if correction else p['ended_at'])
    if 'display' not in fields or 'bucket_temp' not in valid or 'liters' not in valid:
        raise ValueError('Eimertemperatur, Entnahmemenge und Displaytemperatur eingeben bzw. erneut bestätigen')
    amount=valid['liters']['value']; actual=valid['bucket_temp']['value']
    if correction:
        # Correct transcription only: the original physical draw timestamps,
        # energy and measured volume remain tied to the same step.
        old=s['steps'][-1]
        if abs(amount-old['liters'])>.001:raise ValueError('Entnahmemenge kann bei einer Korrektur nicht verändert werden')
        old.update(fields=fields,bucket_temp=actual,corrected_at=now,correction_captures=valid,coherent=old.get('coherent') and coherent)
        # Preserve timing, but new probe readings cannot stand in for past ones.
        # Explicit user correction means transcription of original readings;
        # corrected steps are never automatically used as fresh live anchors.
        old['corrected']=True
        s['phase']='ready';s.pop('pending',None);data['draft']={};data['draft_errors']={};return
    observe(data,snap)
    previous=s['steps'][-1] if s['steps'] else None
    before_heat=previous.get('heat_at_save',0.) if previous else 0.
    duration=p['ended_at']-p['started_at']
    e0,e1=numeric(p['start_snapshot'].get('energy')),numeric(p['end_snapshot'].get('energy'))
    prev_e=numeric((previous['saved_snapshot'] if previous else s['initial']['snapshot']).get('energy')); save_e=numeric(snap.get('energy'))
    energy_valid=bool(s['energy_valid'] and None not in (e0,e1,prev_e,save_e) and prev_e<=e0<=e1<=save_e)
    initial_energy=numeric(s['initial']['snapshot'].get('energy')); integrated=s.get('integrated_electrical_wh',0.)
    if energy_valid and (initial_energy is None or abs((save_e-initial_energy)*1000-integrated)>max(10.,.3*integrated)):
        energy_valid=False;s['energy_valid']=False
    pre=max(0.,p['heat_at_start']-before_heat); draw=max(0.,p['heat_at_end']-p['heat_at_start']); post=max(0.,s['thermal_wh']-p['heat_at_end'])
    pause=p['started_at']-(previous['ended_at'] if previous else s['started_at'])
    draw_valid=bool(0<duration<=600 and 0<=now-p['ended_at']<=180 and 0<=pause<=300 and not p['gap'])
    coherent=bool(coherent and draw_valid)
    step={**p,'index':len(s['steps'])+1,'liters':amount,'cumulative_liters':round(sum(x['liters'] for x in s['steps'])+amount,2),
          'bucket_temp':actual,'fields':fields,'captures':valid,'coherent':coherent,'saved_at':now,'saved_snapshot':snap,'estimate_at_save':estimate,
          'draw_valid':draw_valid,'pause_seconds':pause,'draw_seconds':duration if duration>0 and not p['gap'] else None,
          'flow_l_min':round(amount*60/duration,2) if duration>0 and not p['gap'] else None,
          'electrical_wh':round((save_e-prev_e)*1000,3) if energy_valid else None,
          'draw_electrical_wh':round((e1-e0)*1000,3) if energy_valid else None,
          'energy_valid':energy_valid,'pre_heat_wh':pre,'draw_heat_wh':draw,'post_heat_wh':post,'thermal_wh':pre+draw+post,'heat_at_save':s['thermal_wh']}
    s['steps'].append(step); s['phase']='ready';s.pop('pending',None);data['draft']={};data['draft_errors']={}


def correct(data, now):
    s=data.get('active')
    if not s or s['phase']!='ready' or not s['steps']:raise ValueError('Kein gespeicherter Messschritt zur Korrektur')
    old=s['steps'][-1]; s['phase']='correction';s['pending']={'ended_at':old['ended_at']}
    data['draft_errors']={};data['draft']={k:{'value':v,'ts':now} for k,v in {**old['fields'],'bucket_temp':old['bucket_temp'],'liters':old['liters']}.items()}


def clear(data,now):
    """Discard draft only, never delete an already measured bucket."""
    s=data.get('active');phase=(s or {}).get('phase')
    if phase in ('drawing','interrupted_draw'):raise ValueError('Entnahme zuerst beenden')
    data['draft']={};data['draft_errors']={}
    if phase=='correction':s['phase']='ready';s.pop('pending',None)
    elif phase=='awaiting_values':data['draft']['liters']={'value':s['config']['bucket'],'ts':now}


def finish(data,snap,abort=False,learn=True):
    s=data.get('active')
    if not s:raise ValueError('Keine aktive Messreihe')
    if not abort and (s['phase']!='ready' or not s['steps']):raise ValueError('Offenen Messschritt zuerst speichern; alternativ Messreihe abbrechen')
    observe(data,snap)
    s.update(status='aborted' if abort else 'finished',aborted=abort,finished_at=snap['ts'],final_snapshot=snap)
    data.setdefault('series',[]).append(s);data.pop('active');data['draft']={};data['draft_errors']={}
    if learn and not abort:
        # Only same volume and cold-water/source conditions can share a fit.
        opts=settings(data)
        compatible=[x for x in data['series'] if x.get('config',{}).get('volume')==s['config']['volume'] and abs(x['config']['cold']-opts['cold'])<=2 and abs(x['config']['target']-opts['target'])<=.5]
        data['model']=fit_series(compatible,opts);s['fit_after']=deepcopy(data['model'])


def series_for_export(data):
    return [*data.get('series',[]),*([data['active']] if active(data) else [])]


def display_values(data):
    s=data.get('active'); last=(s or {}).get('steps',[])
    phase=(s or {}).get('phase')
    labels={'ready':'Bereit für Entnahme','drawing':'Entnahme läuft','interrupted_draw':'Entnahme nach Neustart unklar · beenden/abbrechen','awaiting_values':'Messwerte eingeben','correction':'Letzten Messschritt korrigieren'}
    return {'entnahme_status':labels.get(phase,'Keine aktive Messreihe'),
            'entnahme_liter':round(sum(x['liters'] for x in last),1) if s else 0.,
            'entnahme_schritte':len(last),'entnahme_messreihen':len(data.get('series',[])),
            'entnahme_letzte_temperatur':last[-1]['bucket_temp'] if last else None,
            'entnahme_modell_status':f"{(data.get('model') or {}).get('series',0)} geeignete Messreihen"}
