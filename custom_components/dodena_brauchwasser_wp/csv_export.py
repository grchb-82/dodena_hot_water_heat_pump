"""Atomic complete CSV snapshot; internal storage remains authoritative."""
import csv
import json
import os
import tempfile
from .model import parse_time, valid, numeric
from .learning import early_valid
from .calibration_diagnostics import measurement_reason, measurement_report
from .water_meter import FIELDS as WATER_FIELDS
from .reference_quality import review, reference_key

FIELDS=('time','water','estimate_before','error_before','power','room','runtime','stable_runtime','mode','model_type','source','weight','usable','model_eligible','provisional_eligible','request','device','cooling_session','cooling_room_integral','no_draw','start_no_draw','start_cycle','target_at_measurement','hysteresis_at_measurement','profile','operation_mode','operation_origin','effective_target','anti_enabled','room_upper','wp_power','heater_power','energy','display','L1','L2','L3','L4','L5','heat_no_draw','heat_interval_valid','interval_wp_wh','interval_heater_wh','interval_loss_wh','heat_runtime','combo_eligible','extended_delay_s','display_power','display_capture_time','field_capture_times','extended_conditions_stable','reference_confidence','fan_seconds','estimate_at_end','reference_confirmed_at','humidity','air_proxy','outside_air_range','estimate_version','estimate_quality','estimate_uncertainty','learning_deferred','profile_original','profile_migration','no_draw_original','heat_no_draw_original','no_draw_corrected_at','field_captures','eligibility_reason','cooling_eligibility_reason','internal_eligibility','physical_cycle','cycle_gap_seconds','cycle_gap_count','comparison_predictions','reference_comparison','prediction_full_ref','prediction_reduced_ref','prediction_no_ref','reference_effective_weight','reference_conflict_status','model_coefficients','model_training_count','model_training_cycles','model_validated','thermal_snapshot','cop_estimated','cop_validated','ua_effective','thermal_energy_estimated_wh','thermal_model_weight','power_model_weight','last_real_measurement_age_s','heating_start_temperature','cycle_energy_wh','remaining_heating_minutes','delta_l1_l2','delta_l3_display','delta_l4_l5','delta_l4_room','cooling_rate_l1','cooling_rate_l2','cooling_rate_l3','cooling_rate_display','internal_model_status','reserve_snapshot') + WATER_FIELDS + ('water_meter_confirmation','raw_end_power','power_basis','stable_power_count','reference_power_review')

def export(path,rows,references,config=None):
    report=measurement_report(rows,config) if config is not None else {}
    directory=os.path.dirname(path) or '.'
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8-sig',newline='',dir=directory,delete=False) as f:
            temp=f.name; writer=csv.DictWriter(f,fieldnames=FIELDS,delimiter=';',extrasaction='ignore'); writer.writeheader()
            all_rows=[dict(r,source=r.get('source') or ('manual' if r.get('device')=='manuell in HA' else 'legacy/push'),weight=1.0,model_eligible=valid(r),provisional_eligible=early_valid(r)) for r in rows]
            from datetime import datetime, timezone
            flagged={reference_key(r) for r in review(references)}
            for r in references:
                all_rows.append(dict(time=datetime.fromtimestamp(r['ts'],timezone.utc).isoformat(),water=r['water'],power=r['power'],room=r.get('room'),room_upper=r.get('room_upper'),humidity=r.get('humidity'),air_proxy=r.get('air_proxy'),outside_air_range=r.get('outside_air_range'),reference_power_review='isolated_endpoint_power' if reference_key(r) in flagged else None,raw_end_power=r.get('raw_end_power'),power_basis=r.get('power_basis'),stable_power_count=r.get('stable_power_count'),source='automatic_'+r['kind'],weight=r['weight'],usable=False,model_eligible=False,provisional_eligible=False,mode='Inferred reference',target_at_measurement=r.get('target_at_measurement'),hysteresis_at_measurement=r.get('hysteresis_at_measurement'),profile=r.get('profile'),profile_original=r.get('profile_original'),profile_migration=r.get('profile_migration'),operation_mode=r.get('operation_mode'),reference_confidence=r.get('confidence'),fan_seconds=r.get('fan_seconds'),estimate_at_end=r.get('estimate_at_end'),reference_confirmed_at=datetime.fromtimestamp(r['confirmed_at'],timezone.utc).isoformat() if r.get('confirmed_at') is not None else None))
            for r in all_rows:
                comparison=r.get('reference_comparison') or {}; thermal=r.get('thermal_snapshot') or {}
                predictions=comparison.get('predictions',{})
                for key in ('full_ref','reduced_ref','no_ref'):r['prediction_'+key]=predictions.get(key)
                for key in ('reference_effective_weight','reference_conflict_status','model_coefficients','model_training_count','model_training_cycles','model_validated','cop_estimated','cop_validated','ua_effective','thermal_energy_estimated_wh','thermal_model_weight','power_model_weight','last_real_measurement_age_s','heating_start_temperature','cycle_energy_wh','remaining_heating_minutes'):
                    r[key]=thermal.get(key)
                # Differences are derived only from actual stored readings; the
                # existing extended_conditions_stable flag states pair quality.
                for key,a,b in (('delta_l1_l2','L1','L2'),('delta_l3_display','L3','display'),('delta_l4_l5','L4','L5'),('delta_l4_room','L4','room')):
                    x,y=numeric(r.get(a)),numeric(r.get(b))
                    if x is not None and y is not None:r[key]=round(x-y,3)
                internal=thermal.get('internal_cooling',{})
                for field in ('L1','L2','L3','display'):
                    r['cooling_rate_'+field.lower()]=internal.get(field,{}).get('rate_k_h')
                r['internal_model_status']=internal or None
                for key in ('field_capture_times','field_captures','comparison_predictions','reference_comparison','thermal_snapshot','reserve_snapshot','model_coefficients','internal_model_status','water_meter_confirmation'):

                    if isinstance(r.get(key),dict):r[key]=json.dumps(r[key],sort_keys=True)
                r['eligibility_reason']=measurement_reason(r) if r.get('mode')!='Inferred reference' else 'automatic_reference'
                details=report.get(r['time'],{})
                r['cooling_eligibility_reason']=details.get('cooling_reason')
                if details.get('internal'):r['internal_eligibility']=json.dumps(details['internal'],sort_keys=True)
                for key,val in list(r.items()):
                    if isinstance(val,str) and val[:1] in ('=','+','-','@','\t','\r','\n'):r[key]="'"+val
            all_rows.sort(key=lambda r:parse_time(r['time']))
            writer.writerows(all_rows); f.flush(); os.fsync(f.fileno())
        os.replace(temp,path); temp=None
    finally:
        if temp and os.path.exists(temp): os.unlink(temp)
