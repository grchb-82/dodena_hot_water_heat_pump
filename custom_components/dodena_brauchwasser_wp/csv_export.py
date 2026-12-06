"""Atomic complete CSV snapshot; internal storage remains authoritative."""
import csv
import json
import os
import tempfile
from .model import parse_time, valid
from .learning import early_valid
from .calibration_diagnostics import measurement_reason, measurement_report

FIELDS=('time','water','estimate_before','error_before','power','room','runtime','stable_runtime','mode','model_type','source','weight','usable','model_eligible','provisional_eligible','request','device','cooling_session','cooling_room_integral','no_draw','start_no_draw','start_cycle','target_at_measurement','hysteresis_at_measurement','profile','operation_mode','operation_origin','effective_target','anti_enabled','room_upper','wp_power','heater_power','energy','display','L1','L2','L3','L4','L5','heat_no_draw','heat_interval_valid','interval_wp_wh','interval_heater_wh','interval_loss_wh','heat_runtime','combo_eligible','extended_delay_s','display_power','display_capture_time','field_capture_times','extended_conditions_stable','reference_confidence','fan_seconds','estimate_at_end','reference_confirmed_at','humidity','air_proxy','outside_air_range','estimate_version','estimate_quality','estimate_uncertainty','learning_deferred','profile_original','profile_migration','no_draw_original','heat_no_draw_original','no_draw_corrected_at','field_captures','eligibility_reason','cooling_eligibility_reason','internal_eligibility','physical_cycle','cycle_gap_seconds','cycle_gap_count','comparison_predictions')

def export(path,rows,references,config=None):
    report=measurement_report(rows,config) if config is not None else {}
    directory=os.path.dirname(path) or '.'
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8-sig',newline='',dir=directory,delete=False) as f:
            temp=f.name; writer=csv.DictWriter(f,fieldnames=FIELDS,delimiter=';',extrasaction='ignore'); writer.writeheader()
            all_rows=[dict(r,source=r.get('source') or ('manual' if r.get('device')=='manuell in HA' else 'legacy/push'),weight=1.0,model_eligible=valid(r),provisional_eligible=early_valid(r)) for r in rows]
            from datetime import datetime, timezone
            for r in references:
                all_rows.append(dict(time=datetime.fromtimestamp(r['ts'],timezone.utc).isoformat(),water=r['water'],power=r['power'],room=r.get('room'),room_upper=r.get('room_upper'),humidity=r.get('humidity'),air_proxy=r.get('air_proxy'),outside_air_range=r.get('outside_air_range'),source='automatic_'+r['kind'],weight=r['weight'],usable=False,model_eligible=False,provisional_eligible=False,mode='Inferred reference',target_at_measurement=r.get('target_at_measurement'),hysteresis_at_measurement=r.get('hysteresis_at_measurement'),profile=r.get('profile'),profile_original=r.get('profile_original'),profile_migration=r.get('profile_migration'),operation_mode=r.get('operation_mode'),reference_confidence=r.get('confidence'),fan_seconds=r.get('fan_seconds'),estimate_at_end=r.get('estimate_at_end'),reference_confirmed_at=datetime.fromtimestamp(r['confirmed_at'],timezone.utc).isoformat() if r.get('confirmed_at') is not None else None))
            for r in all_rows:
                for key in ('field_capture_times','field_captures','comparison_predictions'):
                    if isinstance(r.get(key),dict):r[key]=json.dumps(r[key],sort_keys=True)
                r['eligibility_reason']=measurement_reason(r) if r.get('mode')!='Inferred reference' else 'automatic_reference'
                details=report.get(r['time'],{})
                r['cooling_eligibility_reason']=details.get('cooling_reason')
                if details.get('internal'):r['internal_eligibility']=json.dumps(details['internal'],sort_keys=True)
                device=r.get('device')
                if isinstance(device,str) and device[:1] in ('=','+','-','@'):r['device']="'"+device
            all_rows.sort(key=lambda r:parse_time(r['time']))
            writer.writerows(all_rows); f.flush(); os.fsync(f.fileno())
        os.replace(temp,path); temp=None
    finally:
        if temp and os.path.exists(temp): os.unlink(temp)
