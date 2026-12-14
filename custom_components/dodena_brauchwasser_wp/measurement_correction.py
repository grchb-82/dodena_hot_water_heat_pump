"""Explicit, auditable confirmation of the last real measurement's interval."""
from .model import parse_time, numeric

HEAT = ('Waermepumpe', 'Heizstab', 'Kombibetrieb')


def latest_real(rows):
    real = [r for r in rows if r.get('mode') != 'Inferred reference' and not str(r.get('source', '')).startswith('automatic_') and numeric(r.get('water')) is not None]
    real.sort(key=lambda r: parse_time(r['time']))
    if not real:
        raise ValueError('Keine reale Messung vorhanden')
    if len(real)>1 and parse_time(real[-1]['time']) == parse_time(real[-2]['time']):
        raise ValueError('Letzte Messung nicht eindeutig')
    return real[-1], real[-2] if len(real)>1 else None


def confirm(data, profile, now):
    row, previous = latest_real(data['rows'])
    if row.get('profile') not in (None, '', profile):
        raise ValueError('Letzte Messung gehört zu einem anderen Geräteprofil')
    before = {k: row.get(k) for k in ('no_draw','heat_no_draw')}
    # The user confirms the interval; never manufacture continuity, integral,
    # or the start-of-cycle reference. A thermal heat interval additionally
    # requires the recorded validity and stable extended measurement.
    row['no_draw'] = True
    if (previous and row.get('mode') in HEAT and previous.get('mode')==row.get('mode')
            and previous.get('profile')==row.get('profile') and row.get('heat_interval_valid') is True
            and row.get('extended_conditions_stable') is not False and previous.get('extended_conditions_stable') is not False
            and all(numeric(row.get(k)) is not None and numeric(row[k])>=0 for k in ('interval_wp_wh','interval_heater_wh','interval_loss_wh'))):
        row['heat_no_draw'] = True
    after = {k: row.get(k) for k in before}
    if before==after:return False
    row['no_draw_origin']='manual_correction'
    row.pop('water_no_draw_pending',None)
    row.setdefault('no_draw_original', before['no_draw'])
    row.setdefault('heat_no_draw_original', before['heat_no_draw'])
    row['no_draw_corrected_at']=now.isoformat()
    data.setdefault('measurement_corrections', []).append({'measurement':row['time'],'time':now.isoformat(),'before':before,'after':after,'profile':row.get('profile')})
    return True
