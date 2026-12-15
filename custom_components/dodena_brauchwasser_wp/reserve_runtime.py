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
from . import reserve_evidence as evidence
from .draw_analysis import summary as draw_summary, measured_flow, latest_finished
from .calibration_schedule import mark, last, phase
from .water_meter import scenario_bounds


def profile_state(core):
    return draw.state(core.db.data,core.config['profile'])


def running(core):
    return draw.active(profile_state(core))


def update(core,now,temperature,suspected):
    d=core.db.data; state=profile_state(core); snapshot=core.current; profile=core.config['profile']
    series=draw.series_for_export(state); active=state.get('active'); mode=(active or {}).get('phase')
    thermal=d.get('thermal',{})
    rows=scoped(d['rows'],profile);stable=core.pauses.stable_runtime(now.timestamp())
    # Record the observed onset once. Known bucket draws have separate markers.
    event=numeric(thermal.get('draw_event_ts'))
    if suspected and not active and event is not None and event>(numeric(state.get('last_suspected_draw')) or 0.):
        state['last_suspected_draw']=event;state['suspected_draw_version']=19
    reason,cutoff,recovery=evidence.forecast_gate(state,rows,series,thermal,snapshot,now.timestamp(),stable,d.get('internal_models',{}),extended=bool(core.profile['calibration_fields']),suspected=suspected)
    result=reserve.forecast(state,rows,series,core.config['volume'],target_for(d,core.config,now),temperature,snapshot,core.physical_cycle,now.timestamp(),reason is not None,d.get('internal_models',{}),stable,anchor_cutoff=cutoff,recovery=recovery)
    if reason is not None:
        result['status']='Unsicher · '+reason[0].lower()+reason[1:]
    elif cutoff is not None and recovery in ('real_reference','display_reference','assumed_heating_end'):
        # A recovered reference is not forgotten simply because the 6 h
        # detailed probe anchor ages out. Future draws have newer cutoffs.
        state['resolved_draw_through']=cutoff;state['resolved_draw_basis']=recovery
    result.update(block_reason=reason,recovery=recovery,last_suspected_draw=state.get('last_suspected_draw'),last_known_draw=state.get('last_known_draw_ts'),legacy_draw_review=state.get('legacy_draw_review'))
    meter=getattr(core,'water_meter',None)
    scenarios={}; scenario_info=None
    learned_scenarios = {}
    learning = getattr(core, 'cold_water', None)
    learning_enabled = learning is not None and learning.enabled
    if meter and not active:
        anchor=evidence.latest_anchor(rows,series,now.timestamp())
        origin = anchor['observed_from'] if anchor else None
        if origin is None and learning_enabled and not core.profile['calibration_fields']:
            origin = evidence.latest_display_reference(rows, now.timestamp())
        if origin is not None:
            total = meter.scenario_consumption(origin)
            # Keep the existing forecast gate intact. Scenarios explicitly
            # condition on the no-draw thermal model and covered meter volume.
            conditional=result if result.get('liters') else reserve.forecast(state,rows,series,core.config['volume'],target_for(d,core.config,now),temperature,snapshot,core.physical_cycle,now.timestamp(),False,d.get('internal_models',{}),stable)
            scenarios=scenario_bounds(conditional,total,core.config['volume'])
            if scenarios:
                covered_until = meter.last[0] - meter.settings['water_meter_delay']
                scenario_info = {'reported_total_upper_l': round(total, 3), 'covered_until': covered_until,
                                 'anchor': origin, 'conditional': True}
                if learning_enabled:
                    estimates = learning.deductions(origin, covered_until)
                    cold_liters = sum(estimates.values())
                    if 0 < cold_liters <= total:
                        learned_scenarios = scenario_bounds(conditional, total - cold_liters, core.config['volume'])
                        scenario_info['estimated_cold_l'] = {key: round(value, 3) for key, value in estimates.items()}
    result['water_meter_scenarios']=scenarios
    result['water_meter_scenario_info']=scenario_info
    if learned_scenarios:
        result['water_meter_cold_learning'] = learned_scenarios
    core.reserve_values=result
    v=draw.display_values(state)
    if core.profile['calibration_fields']:
        report=draw_summary(state)
        v.update(entnahme_letzte_menge=report['liters'],
                 entnahme_letzte_warmmenge=report['qualified_liters'],
                 entnahme_durchfluss_gemessen=report['flow']['flow'],
                 entnahme_durchfluss_vorschlag=report['flow']['setting'],
                 entnahme_kaltvorlauf_gelernt=report['lead'],
                 entnahme_lieferfaktor=report['delivery_factor'],
                 entnahme_oberzone_status=report['outlet']['status'] if report['steps'] else 'Noch keine Messreihe')
    for key,value in reserve.settings(state).items():v['reserve_setting_'+key]=value
    for key in draw.FIELDS:v['draw_input_'+key]=state.get('draft',{}).get(key,{}).get('value')
    for key,spec in LOG_SETTINGS.items():v['telemetry_'+key]=d.get('telemetry_settings',{}).get(key,spec[0])
    v['telemetry_enabled']=bool(d.get('telemetry_settings',{}).get('enabled',False))
    v.update(warmwasservorrat_status=result['status'],warmwasservorrat_energie=result['energy'],warmwasservorrat_fuellstand=result['fill'],warmwasservorrat_mitteltemperatur=result['average'],warmwasservorrat_duschdauer=result['duschdauer'],warmwasservorrat_zielmenge=result['liters'].get(str(reserve.settings(state)['target'])),warmwasservorrat_zieltemperatur=result['target'],datenaufzeichnung_status=getattr(core.telemetry,'error',None) or ('Aktiv' if d.get('telemetry_settings',{}).get('enabled') else 'Betriebsdaten deaktiviert'))
    # Python renders 38.0 vs 38 differently: normalize numerical target keys.
    target=result['target'];v['warmwasservorrat_zielmenge']=result['liters'].get(str(int(target)) if float(target).is_integer() else str(target))
    for t in reserve.TARGETS:v[f'warmwasservorrat_{t}']=result['liters'].get(str(t))
    target_key = str(int(target)) if float(target).is_integer() else str(target)
    scenario = scenarios.get(target_key, {})
    v['warmwasservorrat_szenario_cold_learning'] = learned_scenarios.get(target_key, {}).get('min')
    v.update(warmwasservorrat_szenario_min=scenario.get('min'),warmwasservorrat_szenario_max=scenario.get('max'))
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
    series=draw.series_for_export(state);stable=core.pauses.stable_runtime(now.timestamp())
    suspect=bool(snapshot.get('mode')=='Waermepumpe' and now.timestamp()<observed.get('draw_until',0))
    reason,cutoff,recovery=evidence.forecast_gate(state,rows,series,observed,snapshot,now.timestamp(),stable,d.get('internal_models',{}),extended=bool(core.profile['calibration_fields']),suspected=suspect)
    reserve_at_capture=reserve.forecast(state,rows,series,cfg['volume'],target_for(d,cfg,now),estimate,snapshot,core.physical_cycle,now.timestamp(),reason is not None,d.get('internal_models',{}),stable,anchor_cutoff=cutoff,recovery=recovery)
    if reason:reserve_at_capture.update(block_reason=reason,status='Unsicher · '+reason[0].lower()+reason[1:])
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
        old_context={k:deepcopy(d[k]) for k in ('thermal','calibration_phase_times','last_request_or_measurement') if k in d}
        field_error=None
        try:
            if action=='setting':draw.set_setting(state,key,value)
            elif action=='use_flow':
                flow=measured_flow(latest_finished(state,suitable=True))['setting']
                if flow is None:raise ValueError('Keine geeignete Durchflussmessung vorhanden')
                draw.set_setting(state,'flow',flow)
            elif action=='field':field_error=draw.set_field(state,key,value,snap['ts'],snap)
            elif action=='start':
                if not core.profile['calibration_fields']:raise ValueError('Geräteprofil ohne interne Fühler')
                model=d.get('cop_model',{});cop=cop_at(model,snap.get('room'),estimate,core.config['cop_initial'])
                draw.start(state,snap,core.config['volume'],estimate,cop,model.get('heater_factor') or 1.)
                state['active']['initial']['forecast_before']=deepcopy(core.reserve_values)
                d['manual_no_draw']=False;d.setdefault('heat_interval',{})['valid']=False
                anchor=evidence.series_anchor(state['active'])
                if anchor:
                    state['active']['initial']['observer_rebased']=True
                    d['thermal']=evidence.restore_reference(d.get('thermal',{}),anchor,core.current)
            elif action=='begin':
                draw.begin(state,snap);state['last_known_draw_ts']=snap['ts'];state['active']['pending']['forecast_before']=deepcopy(core.reserve_values)
            elif action=='end':
                draw.end(state,snap);state['last_known_draw_ts']=snap['ts']
            elif action=='save':
                correction=state.get('active',{}).get('phase')=='correction'
                draw.save(state,snap,estimate)
                if not correction:
                    step=state['active']['steps'][-1]
                    anchor=evidence.series_anchor(state['active'])
                    if anchor:
                        step['observer_rebased']=True
                        d['thermal']=evidence.restore_reference(d.get('thermal',{}),anchor,core.current)
                        estimate=anchor['display']
                    step['forecast_after']=reserve.forecast(state,scoped(d['rows'],core.config['profile']),draw.series_for_export(state),core.config['volume'],target_for(d,core.config,now),estimate,snap,core.physical_cycle,snap['ts'],anchor is None,d.get('internal_models',{}),core.pauses.stable_runtime(snap['ts']))
            elif action=='clear':draw.clear(state,snap['ts'])
            elif action=='correct':draw.correct(state,snap['ts'])
            elif action in ('finish','abort'):
                # Run candidate fitting outside the event loop on a detached
                # state. The coordinator lock prevents simultaneous edits.
                detached=deepcopy(state)
                await core.hass.async_add_executor_job(lambda:draw.finish(detached,snap,action=='abort',d.get('enabled',True)))
                state.clear();state.update(detached)
                if action=='abort':
                    state['last_known_draw_ts']=snap['ts']+0.001
                else:
                    anchor=evidence.series_anchor(state['series'][-1])
                    if anchor and 0<=snap['ts']-anchor['at']<=180 and anchor['mode']==snap['mode'] and anchor['cycle']==snap['cycle']:
                        # Final readings already anchor the observer at their save time.
                        # Mark the actual observation, not the later fit/completion time.
                        mark(d,snap['mode'],max(anchor['at'],last(d,phase(snap['mode']))))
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
            for k in ('thermal','calibration_phase_times','last_request_or_measurement'):
                if k in old_context:d[k]=old_context[k]
                else:d.pop(k,None)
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
        core.refresh(now)
        if action=='telemetry':
            core.telemetry.prune(snap['ts'],d.get('telemetry_settings',{}).get('log_days',30));await core.telemetry.flush(snap['ts'],True)
        if field_error:raise HomeAssistantError(field_error)


async def refit(core):
    state=profile_state(core);options=reserve.settings(state)
    series=[s for s in state.get('series',[]) if s.get('config',{}).get('volume')==core.config['volume'] and abs(s['config']['cold']-options['cold'])<=2 and abs(s['config']['target']-options['target'])<=.5]
    if not series:return
    fingerprint=(len(series),series[-1]['id'],tuple(options[k] for k in ('cold','lead','zone_top','zone_middle','zone_bottom','target')))
    if state.get('fit_fingerprint')==repr(fingerprint):return
    state['model']=await core.hass.async_add_executor_job(reserve.fit_series,deepcopy(series),options)
    state['fit_fingerprint']=repr(fingerprint)


def review_legacy_drop(core):
    state=profile_state(core);d=core.db.data;profile=core.config['profile']
    review=evidence.legacy_pause_evidence(state,scoped(d['rows'],profile),core.telemetry.data.get('events',[]),profile)
    if review:
        state['legacy_draw_review']=review
        state.pop('last_suspected_draw',None)
        thermal=d.get('thermal',{})
        thermal.update(draw_until=0.,draw_candidate=None)
    return review
