"""Coordinator boundary for draw calibration, forecast and auxiliary exports."""
from copy import deepcopy
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from . import draw_calibration as draw
from . import reserve_model as reserve
from .telemetry import atomic_csv, draw_rows, DRAW_FIELDS, extra_paths, LOG_SETTINGS
from .model import numeric
from .source_calibration import cop_at
from .operation import target_for, next_program
from .heat_sources import forecast as heating_forecast
from .internal_models import real
from .profile_loader import scoped
from .quality import training_rows
from . import reference_comparison as refs


def profile_state(core):
    return draw.state(core.db.data,core.config['profile'])


def running(core):
    return draw.active(profile_state(core))


def update(core,now,temperature,suspected):
    d=core.db.data; state=profile_state(core); snapshot=core.current; profile=core.config['profile']
    series=draw.series_for_export(state); active=state.get('active'); mode=(active or {}).get('phase')
    # While an actual bucket is being filled or readings are pending, the
    # unobserved volume invalidates the live reserve number.
    if suspected:state['last_suspected_draw']=now.timestamp()
    rows=scoped(d['rows'],profile);stable=core.pauses.stable_runtime(now.timestamp())
    unresolved=False
    if state.get('last_suspected_draw') and not suspected:
        from .model_comparison import timestamp
        recent=max([timestamp(r) or 0 for r in rows[-1:]]+[s.get('steps',[])[-1]['saved_at'] for s in series[-1:] if s.get('steps') and s['steps'][-1].get('coherent') and not s['steps'][-1].get('corrected') and not s.get('aborted') and not s.get('gap')]+[d.get('thermal',{}).get('end_applied') or 0,0])
        unresolved=recent<state['last_suspected_draw'] and not (snapshot.get('mode')=='Waermepumpe' and stable>=300 and not snapshot.get('compressor_pause'))
    result=reserve.forecast(state,rows,series,core.config['volume'],target_for(d,core.config,now),temperature,snapshot,core.physical_cycle,now.timestamp(),suspected or unresolved or mode in ('drawing','interrupted_draw','awaiting_values'),d.get('internal_models',{}),stable)
    core.reserve_values=result
    v=draw.display_values(state)
    for key,value in reserve.settings(state).items():v['reserve_setting_'+key]=value
    for key in draw.FIELDS:v['draw_input_'+key]=state.get('draft',{}).get(key,{}).get('value')
    for key,spec in LOG_SETTINGS.items():v['telemetry_'+key]=d.get('telemetry_settings',{}).get(key,spec[0])
    v['telemetry_enabled']=bool(d.get('telemetry_settings',{}).get('enabled',False))
    v.update(warmwasservorrat_status=result['status'],warmwasservorrat_energie=result['energy'],warmwasservorrat_fuellstand=result['fill'],warmwasservorrat_mitteltemperatur=result['average'],warmwasservorrat_duschdauer=result['duschdauer'],warmwasservorrat_zielmenge=result['liters'].get(str(reserve.settings(state)['target'])),warmwasservorrat_zieltemperatur=result['target'],datenaufzeichnung_status=getattr(core.telemetry,'error',None) or ('Aktiv' if d.get('telemetry_settings',{}).get('enabled') else 'Betriebsdaten deaktiviert'))
    # Python renders 38.0 vs 38 differently: normalize numerical target keys.
    target=result['target'];v['warmwasservorrat_zielmenge']=result['liters'].get(str(int(target)) if float(target).is_integer() else str(target))
    for t in reserve.TARGETS:v[f'warmwasservorrat_{t}']=result['liters'].get(str(t))
    for i,k in enumerate(('oben','mitte','unten')):v['warmwasservorrat_'+k]=result['temperatures'][i] if result['temperatures'] else None
    report=d.get('reference_comparison_report',{});models=report.get('variants',{});p=numeric(snapshot.get('power'));room=numeric(snapshot.get('room'))
    from .model import predict
    core.reference_live={}
    if snapshot.get('mode')=='Waermepumpe' and not snapshot.get('compressor_pause') and p is not None and room is not None and core.pauses.stable_runtime(now.timestamp())>=300:
        for key,info in models.items():
            m=info['model']
            if m['pmin']<=p<=m['pmax']:core.reference_live[key]=round(max(5.,min(core.config['wp_limit'],predict(m,snapshot))),2)
    v['referenzvergleich_status']='Fehler' if d.get('reference_comparison_error') else 'Parallelmodelle · experimentell' if models else 'Zu wenige reale Messwerte'
    for k in refs.VARIANTS:v['referenz_'+k]=core.reference_live.get(k)
    return v


def measurement_metadata(core,snapshot,estimate,now,active=None,observer=None):
    d=core.db.data;cfg=core.config;rows=scoped(d['rows'],cfg['profile']); refs_rows=scoped(d.get('references',[]),cfg['profile'])
    result=refs.before_measurement(training_rows(d,rows),refs_rows,snapshot,core.physical_cycle,core.pauses.stable_runtime(now.timestamp()),min(cfg['target'],cfg['wp_limit'])) if d.get('enabled',True) else {}
    values=core.values; model=d.get('cop_model',{}); internal=d.get('internal_models',{}).get('fields',{})
    anchor=next((r for r in reversed(rows) if real(r) and r.get('water') is not None),None)
    from .model_comparison import timestamp, cycle_key
    anchor_ts=timestamp(anchor) if anchor else None
    cop=cop_at(model,snapshot.get('room'),estimate,cfg['cop_initial'])
    observed=observer if observer is not None else d.get('thermal',{})
    gain=observed.get('power_model_weight')
    state=d.get('reserve_profiles',{}).get(cfg['profile'],{})
    reserve_at_capture=reserve.forecast(state,rows,draw.series_for_export(state),cfg['volume'],target_for(d,cfg,now),estimate,snapshot,core.physical_cycle,now.timestamp(),now.timestamp()<observed.get('draw_until',0),d.get('internal_models',{}),core.pauses.stable_runtime(now.timestamp()))
    target=target_for(d,cfg,now); selected=d.get('operation_mode','unknown'); _,program_h=next_program(now,cfg,selected)
    budget=max(0,cfg['time_w']-max(0.,now.timestamp()-core.heat_start)/3600) if selected=='auto' and core.heat_start is not None else (cfg['time_w'] if selected=='auto' else program_h)
    heater_only=snapshot.get('mode')=='Heizstab' and (estimate>=cfg['wp_limit'] or d.get('protection_state')=='frost' or (snapshot.get('air_proxy') is not None and not cfg['air_min']<=snapshot['air_proxy']<=cfg['air_max'])) if estimate is not None else False
    hours=heating_forecast(estimate,target,{**cfg,'heater_power':snapshot.get('heater_nominal') or cfg['heater_power']},cop,selected,wp_power=cfg['nominal_wp_power'],heater_only=heater_only,budget=budget)['hours']
    thermal={'cop_estimated':cop,'cop_validated':model.get('validated'), 'ua_effective':d.get('loss_model',{}).get('u',1.),'last_real_measurement_age_s':now.timestamp()-anchor_ts if anchor_ts is not None and now.timestamp()>=anchor_ts else None,'remaining_heating_minutes':round(hours*60,2) if hours is not None else None,
             'heating_start_temperature':(core.start_context or {}).get('water'),'cycle_energy_wh':None,'thermal_model_weight':observed.get('thermal_model_weight'),'power_model_weight':gain,'thermal_before_power':observed.get('thermal_before_power'),'power_prediction':observed.get('power_prediction'),'thermal_energy_estimated_wh':reserve_at_capture['energy']*1000 if reserve_at_capture.get('energy') is not None else None,
             'internal_cooling':{k:{j:m.get('cooling',{}).get(j) for j in ('rate_k_h','decay_per_hour','count','validated')} for k,m in internal.items()},'reference_effective_weight':sum(p['effective_weight'] for p in active.get('fit_point_weights',[]) if p.get('kind')=='automatic') if active and active.get('fit_point_weights') and active.get('fit_weight_unit')!='within_knot_fraction' else None,'model_coefficients':{k:v for k,v in (active or {}).items() if k not in ('fit_point_weights','fit_reference_inputs')},'model_validated':bool(d.get('wp_validated'))}
    thermal['reference_conflict_status']=(d.get('comparison_report',{}).get('references',{}).get('ambiguous',0)>0 or d.get('comparison_report',{}).get('references',{}).get('endpoint_conflicts',0)>0)
    fit_points=(active or {}).get('fit_point_weights',[])
    actual_times={p.get('time') for p in fit_points if p.get('kind')=='manual'}
    if actual_times:
        thermal['model_training_count']=len(actual_times)
        thermal['model_training_cycles']=len({k for r in rows if r.get('time') in actual_times and (k:=cycle_key(r)) is not None})
    cycle=getattr(core.performance,'cycle',None)
    if isinstance(cycle,dict):thermal['cycle_energy_wh']=cycle.get('energy_wh')
    return {'reference_comparison':result,'thermal_snapshot':thermal,'reserve_snapshot':reserve_at_capture}


async def export_draw(core):
    path=core.hass.config.path(extra_paths(core.entry)['entnahmekalibrierung'])
    data=deepcopy(core.db.data.get('reserve_profiles',{}))
    await core.hass.async_add_executor_job(lambda:atomic_csv(path,draw_rows(data),DRAW_FIELDS))


async def command(core,action,key=None,value=None):
    async with core.lock:
        if core.closed:raise HomeAssistantError('Integration nicht verfügbar')
        now=dt_util.now();core.sample(now);core.refresh(now)
        d=core.db.data;state=profile_state(core);old=deepcopy(state);snap=draw.snapshot(core);estimate=core.values.get('temperatur_geschaetzt')
        old_telemetry=deepcopy(d.get('telemetry_settings',{}));old_range=d.get('longterm_range');old_no_draw=d.get('manual_no_draw',False);old_interval=deepcopy(d.get('heat_interval',{}))
        field_error=None
        try:
            if action=='setting':draw.set_setting(state,key,value)
            elif action=='field':field_error=draw.set_field(state,key,value,snap['ts'],snap)
            elif action=='start':
                if not core.profile['calibration_fields']:raise ValueError('Geräteprofil ohne interne Fühler')
                model=d.get('cop_model',{});cop=cop_at(model,snap.get('room'),estimate,core.config['cop_initial'])
                draw.start(state,snap,core.config['volume'],estimate,cop,model.get('heater_factor') or 1.)
                state['active']['initial']['forecast_before']=deepcopy(core.reserve_values)
                d['manual_no_draw']=False;d.setdefault('heat_interval',{})['valid']=False
            elif action=='begin':
                state['last_suspected_draw']=snap['ts'];draw.begin(state,snap);state['active']['pending']['forecast_before']=deepcopy(core.reserve_values)
            elif action=='end':draw.end(state,snap)
            elif action=='save':
                correction=state.get('active',{}).get('phase')=='correction'
                draw.save(state,snap,estimate)
                if not correction:
                    step=state['active']['steps'][-1]
                    step['forecast_after']=reserve.forecast(state,scoped(d['rows'],core.config['profile']),draw.series_for_export(state),core.config['volume'],target_for(d,core.config,now),estimate,snap,core.physical_cycle,snap['ts'],False,d.get('internal_models',{}),core.pauses.stable_runtime(snap['ts']))
            elif action=='clear':draw.clear(state,snap['ts'])
            elif action=='correct':draw.correct(state,snap['ts'])
            elif action in ('finish','abort'):
                # Run candidate fitting outside the event loop on a detached
                # state. The coordinator lock prevents simultaneous edits.
                detached=deepcopy(state)
                await core.hass.async_add_executor_job(lambda:draw.finish(detached,snap,action=='abort',d.get('enabled',True)))
                state.clear();state.update(detached)
                if action=='abort':state['last_suspected_draw']=snap['ts']+0.001
                d['manual_no_draw']=False;d.setdefault('heat_interval',{})['valid']=False
            elif action=='range':
                if value not in ('24 h','7 Tage','30 Tage','90 Tage'):raise ValueError('Ungültiger Zeitraum')
                d['longterm_range']=value
            elif action=='telemetry':
                options=d.setdefault('telemetry_settings',{})
                if key=='enabled':options[key]=bool(value)
                else:
                    n=numeric(value);_,lo,hi,_,_,_=LOG_SETTINGS[key]
                    if n is None or not lo<=n<=hi or n!=int(n):raise ValueError('Ungültige Aufzeichnungseinstellung')
                    options[key]=int(n)
            else:raise ValueError('Unbekannte Aktion')
            await core.db.save()
        except Exception as exc:
            state.clear();state.update(old);d['telemetry_settings']=old_telemetry;d['manual_no_draw']=old_no_draw;d['heat_interval']=old_interval
            if old_range is None:d.pop('longterm_range',None)
            else:d['longterm_range']=old_range
            if isinstance(exc,ValueError):raise HomeAssistantError(str(exc)) from exc
            raise
        if action=='start':
            core.references=type(core.references)();d.pop('confirmed_end_ts',None)
            await core.notifications.clear()
        if action in ('start','begin','end','save','correct','finish','abort'):
            core.telemetry.event(core,'draw_'+action,{'series':(state.get('active') or (state.get('series') or [{}])[-1]).get('id')})
            try:await export_draw(core);state.pop('export_error',None)
            except Exception as exc:state['export_error']=type(exc).__name__
        if action=='telemetry':
            core.telemetry.prune(snap['ts'],d.get('telemetry_settings',{}).get('log_days',30));await core.telemetry.flush(snap['ts'],True)
        core.refresh(now)
        if field_error:raise HomeAssistantError(field_error)


async def refit(core):
    state=profile_state(core);options=reserve.settings(state)
    series=[s for s in state.get('series',[]) if s.get('config',{}).get('volume')==core.config['volume'] and abs(s['config']['cold']-options['cold'])<=2 and abs(s['config']['target']-options['target'])<=.5]
    if not series:return
    fingerprint=(len(series),series[-1]['id'],tuple(options[k] for k in ('cold','lead','zone_top','zone_middle','zone_bottom','target')))
    if state.get('fit_fingerprint')==repr(fingerprint):return
    state['model']=await core.hass.async_add_executor_job(reserve.fit_series,deepcopy(series),options)
    state['fit_fingerprint']=repr(fingerprint)
