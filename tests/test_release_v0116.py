"""Cycle continuity, scoped category repair and independent model forecasts."""
import test_core
import csv
import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import sys

import pytest
from dodena_brauchwasser_wp.const import DEFAULTS, DOMAIN
from dodena_brauchwasser_wp import cycle_continuity as cycles
from dodena_brauchwasser_wp import model_comparison as compare
from dodena_brauchwasser_wp.cooling import intervals, learn_loss
from dodena_brauchwasser_wp.internal_models import cooling as internal_cooling
from dodena_brauchwasser_wp.entity_visibility import configuration_category
from dodena_brauchwasser_wp.csv_export import export

CONFIG = {**DEFAULTS, 'profile':'ariston_nuos_primo_100', 'power':'sensor.power', 'energy':'sensor.energy', 'room':'sensor.room', 'supply':'switch.supply'}
BASE = datetime(2026,1,1,tzinfo=timezone.utc)


def snap(t, mode='Standby', power=0, energy=10, supply='on', **extra):
    return dict(ts=float(t),mode=mode,power=power,energy=energy,supply=supply,room=12,**extra)


def saved(mode='Standby',power=0,energy=10,**extra):
    old=snap(1000,mode,power,energy,**extra)
    cycle=cycles.new_cycle(old,'cooling' if mode=='Standby' else 'heating',900 if mode!='Standby' else None,start=800)
    cycle['observed_seconds']=200; cycle['observed_pump_seconds']=100 if mode!='Standby' else 0
    data={};cycles.save_checkpoint(data,cycle,old,CONFIG)
    return data['cycle_checkpoint']


def test_long_standby_restart_keeps_id_without_observed_time():
    before=saved();original=deepcopy(before)
    reason,after=cycles.check_resume(before,snap(2800,energy=10.001),CONFIG)
    assert reason=='plausible_restart'
    assert after['id']==before['cycle']['id'] and after['start']==800
    assert after['gap_seconds']==1800 and after['observed_seconds']==200
    assert before==original


@pytest.mark.parametrize('mode,power,delta',[('Waermepumpe',240,.02),('Heizstab',1200,.1),('Kombibetrieb',1500,.125)])
def test_heating_resume(mode,power,delta):
    before=saved(mode,power)
    reason,after=cycles.check_resume(before,snap(1300,mode,power,10+delta),CONFIG)
    assert reason=='plausible_restart'
    assert after['start']==800 and after['pump_start']==900
    assert after['observed_pump_seconds']==100


@pytest.mark.parametrize('current,reason',[
    (snap(1100,energy=9),'counter_unavailable_or_reset'),
    (snap(2800,energy=10.2),'energy_inconsistent'),
    (snap(1100,'Waermepumpe',200),'mode_changed'),
    (snap(1100,supply='off',energy=None),'supply_changed'),
    (snap(1100,'Unbekannt',None,None),'awaiting_inputs'),
    (snap(999),'gap_outside_range'),
    (snap(1000+cycles.MAX_RESTART_GAP+1),'gap_outside_range'),
])
def test_contradictory_or_missing_inputs(current,reason):
    assert cycles.check_resume(saved(),current,CONFIG)==(reason,None)


def test_source_change_does_not_restore():
    assert cycles.check_resume(saved(),snap(1100),dict(CONFIG,power='sensor.other'))[1] is None


def test_heat_counter_cannot_stay_unchanged_during_long_gap():
    assert cycles.check_resume(saved('Waermepumpe',240),snap(4600,'Waermepumpe',240),CONFIG)[0]=='energy_inconsistent'


def test_resume_fan_pause_does_not_claim_unobserved_pause_time():
    before=saved('Nebenaggregate',30,compressor_pause=True)
    reason,after=cycles.check_resume(before,snap(1120,'Nebenaggregate',30,10.001),CONFIG)
    assert reason=='plausible_restart' and after['resumed_pause']
    assert after['observed_pump_seconds']==100


def test_legacy_cooling_identity_and_bounded_events():
    old={'identity':saved()['identity'],'snapshot':snap(1000),'session':'800.0','start':800.0}
    restored=cycles.legacy_cooling_checkpoint(old)
    assert restored['cycle']['id']=='cooling:800.0'
    data={}
    for i in range(120):cycles.note(data,'example',snap(i),saved=restored)
    assert len(data['cycle_observation_events'])==100
    assert data['cycle_observation_events'][0]['time']==20


def test_checkpoint_rejects_bad_runtime_and_normalizes_persisted_numbers():
    checkpoint=saved('Waermepumpe',240);checkpoint['cycle']['start']='800';checkpoint['cycle']['pump_start']='900'
    _,restored=cycles.check_resume(checkpoint,snap(1100,'Waermepumpe',240,10.007),CONFIG)
    assert restored['start']==800 and isinstance(restored['pump_start'],float)
    checkpoint['cycle']['pump_start']=float('nan')
    assert cycles.check_resume(checkpoint,snap(1100,'Waermepumpe',240,10.007),CONFIG)[1] is None
    assert cycles.performance_checkpoint({'performance':{'profile':CONFIG['profile']}},CONFIG['profile']) is None


def test_observed_time_never_adds_gap():
    cycle=saved('Waermepumpe',240)['cycle']
    cycles.observed_time(cycle,snap(1000,'Waermepumpe',240),snap(1030,'Waermepumpe',240))
    assert cycle['observed_seconds']==230 and cycle['observed_pump_seconds']==130
    cycles.observed_time(cycle,snap(1030,'Waermepumpe',240),snap(1400,'Waermepumpe',240))
    assert cycle['observed_seconds']==230


def test_registry_repairs_only_owned_calibration_intervals():
    entry=SimpleNamespace(entry_id='mine')
    records={'number.custom_heat':SimpleNamespace(config_entry_id='mine',entity_category='diagnostic'),
             'number.other':SimpleNamespace(config_entry_id='other',entity_category='diagnostic')}
    ids={'mine_calibration_interval_heating':'number.custom_heat','mine_calibration_interval_cooling':'number.other'}
    registry=SimpleNamespace(async_get_entity_id=lambda domain,platform,uid:ids.get(uid),async_get=records.get,async_update_entity=Mock())
    helpers=SimpleNamespace(entity_registry=SimpleNamespace(async_get=lambda hass:registry))
    with patch.dict(sys.modules,{'homeassistant.helpers':helpers}):
        configuration_category(None,entry,'number',('calibration_interval_heating','calibration_interval_cooling'),'config')
    registry.async_update_entity.assert_called_once_with('number.custom_heat',entity_category='config')


def cooling_row(hour,t,session,physical=None):
    r=dict(time=(BASE+timedelta(hours=hour)).isoformat(),water=t,mode='Standby',source='manual',cooling_session=session,cooling_room_integral=12*3600*hour,no_draw=True)
    if physical:r['physical_cycle']=physical
    return r


def test_multiple_learning_segments_do_not_inflate_independent_cycles():
    rows=[]
    for i in range(3):rows.extend([cooling_row(2*i,55,str(i),'cooling:one'),cooling_row(2*i+1,54.6,str(i),'cooling:one')])
    assert len(intervals(rows,100))==3
    assert learn_loss(rows,100)['cycles']==1
    assert internal_cooling(rows,'display',100)['cycles']==1
    assert not learn_loss(rows,100)['validated']


def test_legacy_and_new_rows_in_same_cooling_session_are_one_cycle():
    rows=[cooling_row(0,55,'a'),cooling_row(1,54.6,'a'),cooling_row(2,54.2,'a','cooling:a')]
    assert learn_loss(rows,100)['cycles']==1


def test_mismatching_physical_cycle_cannot_bridge_learning_interval():
    rows=[cooling_row(0,55,'a','cooling:a'),cooling_row(1,54.6,'a','cooling:b')]
    reasons={}
    assert not intervals(rows,100,reasons)
    assert reasons[rows[-1]['time']]=='physical_cycle_changed'


def heat_row(cycle,index,power=None,water=None,extended=False):
    run=600+index*900;ts=BASE+timedelta(days=cycle,seconds=run)
    p=power if power is not None else 200+index*20+cycle%2*4
    t=water if water is not None else 27+index*7+cycle%2
    r=dict(time=ts.isoformat(),water=t,power=p,room=12,mode='Waermepumpe',runtime=run,stable_runtime=run,usable=True,source='manual',profile=CONFIG['profile'],physical_cycle=f'heat:{cycle}',estimate_before=t+2,error_before=2.)
    if extended:r.update(source='extended',display=t,L1=t+4,L2=t+2,L3=t-1,extended_conditions_stable=True,field_capture_times={f:ts.timestamp() for f in ('display','L1','L2','L3')})
    return r


def training():return [heat_row(c,i,extended=True) for c in range(1,5) for i in range(3)]


def test_runtime_fit_needs_independent_cycles_and_no_extrapolation():
    assert compare.runtime_fit([heat_row(1,i) for i in range(8)]) is None
    model=compare.runtime_fit(training(),CONFIG)
    assert model and model['cycles']==4
    assert compare.runtime_predict(model,220,1500,12) is not None
    assert compare.runtime_predict(model,450,1500,12) is None
    assert compare.runtime_predict(model,220,20000,12) is None


def test_runtime_points_use_display_capture_and_reject_gapped_cycles():
    r=heat_row(1,1,extended=True)
    ts=compare.timestamp(r)
    r['field_captures']={'display':dict(ts=ts-5,power=213,room=12,mode='Waermepumpe',runtime=1495,stable_runtime=1495,continuous=True)}
    assert compare.runtime_point(r,CONFIG)['power']==213
    r['cycle_gap_count']=1
    assert compare.runtime_point(r,CONFIG) is None


def test_excluded_current_cycle_cannot_influence_fits():
    rows=training()
    model=compare.fit_candidates(rows,CONFIG,'heat:4')
    assert model['power_runtime']['cycles']==3 and model['l3_proxy']['cycles']==3
    altered=deepcopy(rows)
    for r in altered:
        if r['physical_cycle']=='heat:4':r.update(water=75,display=75,L3=75)
    assert compare.fit_candidates(altered,CONFIG,'heat:4')==model


def test_error_breakdown_ignores_automatic_references():
    rows=[heat_row(1,0),heat_row(1,1),dict(heat_row(2,0),source='automatic_end',error_before=99)]
    report=compare.error_breakdown(rows)
    assert report['mode']['Waermepumpe']=={'count':2,'mae':2.,'max':2.,'bias':2.}
    assert 'Waermepumpe / 20–30 °C' in report['temperature_band']


def test_reference_ambiguity_is_not_endpoint_proof():
    r=heat_row(1,1,257,46)
    ref=dict(kind='end',ts=compare.timestamp(r)-86400,power=257,water=55,room=12,profile=CONFIG['profile'])
    review=compare.reference_review([r],[ref]);assert review['ambiguous']==1
    assert review['details'][0]['status']=='power_ambiguous'
    assert review['endpoint_conflicts']==0
    assert ref['water']==55


def test_reference_direct_conflict_recorded_without_modifying_raw_reference():
    r=cooling_row(1,49,'a');ref=dict(kind='end',ts=compare.timestamp(r)-60,confirmed_at=compare.timestamp(r)+60,power=250,water=55,room=12)
    assert compare.reference_review([r],[ref])['endpoint_conflicts']==1
    assert ref['water']==55


def test_stratification_separates_raw_and_coherent_pairs():
    a=heat_row(1,1,extended=True);b=dict(a,extended_conditions_stable=False,L1=60)
    s=compare.stratification([a,b])['Waermepumpe']['L1_L2']
    assert s['raw']['count']==2 and s['coherent']['count']==1
    assert s['coherent']['median']==2


def test_energy_forecast_and_scoring_require_observed_draw_free_interval():
    a=heat_row(1,0);current=snap(compare.timestamp(a)+1800,'Waermepumpe',230)
    data={'heat_interval':dict(valid=True,wp=115,heater=0,loss=15),'cop_model':{}}
    v=compare.energy_prediction(data,[a],current,CONFIG)
    assert v is not None and v>a['water']
    data['heat_interval']['valid']=False
    assert compare.energy_prediction(data,[a],current,CONFIG) is None
    b=heat_row(1,1);b['comparison_predictions']={'energy_only':b['water']+1,'power_only':b['water']+4,'energy_weighted_hybrid':b['water']+2}
    b.update(heat_interval_valid=True,heat_no_draw=False)
    assert compare.score([b])['energy_only']['candidate']['count']==0
    b['heat_no_draw']=True
    assert compare.score([b])['energy_only']['candidate']['mae']==1
    assert compare.score([b])['energy_only']['active_same_measurements']['mae']==2
    assert compare.paired_energy_power([b])['power']['mae']==4


def test_forecasts_do_not_use_current_or_future_measurements():
    rows=training();t=compare.timestamp(heat_row(5,1))
    s=snap(t,'Waermepumpe',220)
    active={'a':-40,'b':.4,'pmin':200,'pmax':250}
    data={'enabled':True,'heat_interval':{'valid':False}}
    before=deepcopy(data)
    result=compare.forecasts(data,rows,active,s,1500,1500,{'id':'heat:5'},CONFIG)
    assert compare.forecasts(dict(data,enabled=False),rows,active,s,1500,1500,{'id':'heat:5'},CONFIG)=={}
    assert 'power_runtime' in result and 'l3_display_proxy' in result
    assert compare.forecasts(data,rows+[heat_row(5,1,water=75),heat_row(6,1,water=75)],active,s,1500,1500,{'id':'heat:5'},CONFIG)==result
    assert data==before
    assert 'power_runtime' not in compare.forecasts(data,rows,active,s,1500,1500,{'id':'heat:5','gap_count':1},CONFIG)


def test_dynamic_weight_bounds_and_unvalidated_reference_ambiguity():
    weak=compare.hybrid_weight({},40,3600)
    strong=compare.hybrid_weight({'wp_validated':True},40,3600)
    assert .1<=weak<strong<=.65
    assert compare.hybrid_weight({'wp_validated':True,'comparison_report':{'references':{'ambiguous':1}}},40,3600)<=.2


def test_switch_history_is_bounded_and_only_records_changes():
    d={};compare.model_switch(d,'p','A',False,1);compare.model_switch(d,'p','A',False,2)
    assert len(d['model_switches'])==1
    compare.model_switch(d,'p','B',False,3)
    assert d['model_switches'][-1]['previous']['type']=='A'
    for i in range(120):compare.model_switch(d,'p',str(i),False,10+i)
    assert len(d['model_switches'])==100


def test_csv_exports_cycle_and_persistent_prediction_fields(tmp_path):
    r=heat_row(1,1);r.update(cycle_gap_seconds=120,cycle_gap_count=1,comparison_predictions={'power_only':35.2})
    f=tmp_path/'data.csv';export(str(f),[r],[],CONFIG)
    with f.open(encoding='utf-8-sig') as source:out=next(csv.DictReader(source,delimiter=';'))
    assert out['physical_cycle']==r['physical_cycle'] and out['cycle_gap_seconds']=='120'
    assert json.loads(out['comparison_predictions'])==r['comparison_predictions']


def test_legacy_heating_recovery_uses_matching_segment_not_future_or_unrelated_rows():
    row=heat_row(1,1);ts=compare.timestamp(row)
    row['heat_runtime']=1800
    data={'model_profile':CONFIG['profile'],'reference_profile_sources':{k:CONFIG[k] for k in ('power','energy')},
          'thermal':{'ts':ts+30,'runtime':1530,'power':220,'mode':'Waermepumpe'},'energy_baseline':{'energy':10},'rows':[row]}
    checkpoint=cycles.legacy_heating_checkpoint(data,CONFIG)
    assert checkpoint['cycle']['start']==ts-1800
    assert checkpoint['cycle']['pump_start']==ts-1500
    assert checkpoint['cycle']['legacy_start_basis']=='recorded_measurement_runtime'
    assert cycles.check_resume(checkpoint,snap(ts+150,'Waermepumpe',220,10.007),CONFIG)[0]=='plausible_restart'
    data['rows']=[heat_row(0,1)]
    checkpoint=cycles.legacy_heating_checkpoint(data,CONFIG)
    assert checkpoint['cycle']['start']==ts-1500
    assert checkpoint['cycle']['legacy_start_basis']=='stable_segment_lower_bound'
    assert cycles.legacy_heating_checkpoint(data,dict(CONFIG,power='sensor.other')) is None


def test_fit_readiness_and_historical_model_labels():
    rows=[dict(heat_row(1,0),model_type='A'),dict(heat_row(1,1),model_type='B')]
    models=compare.fit_candidates(rows,CONFIG)
    assert models['readiness']['power_runtime']['reason']=='insufficient_points'
    assert models['power_runtime'] is None
    history=compare.historical_model_types(rows)
    assert history['change_count']==1
    assert history['observed_changes'][0]['measurement_time']==rows[1]['time']
