"""Pure presentation of the existing draw-calibration state machine.

The backend commands remain the authority for validation and permissions.
Deadlines are observation-quality limits, never a reason to block stopping a
running tap or to silently discard a measured bucket.
"""
from .draw_calibration import MAX_STEPS, values
from .draw_analysis import latest_finished, measured_flow
from .model import numeric

PROBES = ('display', 'L1', 'L2', 'L3')


def guide(data, now):
    active = data.get('active') or {}
    phase = active.get('phase') or 'idle'
    steps = active.get('steps', [])
    pending = active.get('pending') or {}
    earliest = pending.get('ended_at') if phase == 'awaiting_values' else None
    required = list(PROBES if phase == 'idle' else ('display', 'bucket_temp', 'liters') if phase in ('awaiting_values', 'correction') else ())
    errors = data.get('draft_errors') or {}
    try:
        _, _, captured = values(data, now, earliest)
    except ValueError:
        # Preserve visibility of other accepted fields while highlighting errors.
        _, _, captured = values({**data, 'draft_errors': {}}, now, earliest)
    missing = [k for k in required if k not in captured or k in errors]
    optional = [k for k in ('L1', 'L2', 'L3') if k not in captured] if phase == 'awaiting_values' else []
    deadline = None
    if phase == 'idle' and captured:
        deadline = min(v['ts'] for v in captured.values()) + 180
    elif phase == 'ready':
        deadline = (steps[-1]['ended_at'] if steps else active['started_at']) + 300
    elif phase in ('drawing', 'interrupted_draw'):
        started = numeric(pending.get('started_at'))
        deadline = started + 600 if started is not None else None
    elif phase == 'awaiting_values' and earliest is not None:
        deadline = earliest + 180
    elif phase == 'correction' and captured:
        deadline = min(v['ts'] for v in captured.values()) + 180
    actions = []
    if phase == 'idle':
        actions = ['start'] if not missing and not errors else []
        actions.append('clear')
        if measured_flow(latest_finished(data, suitable=True))['setting'] is not None:
            actions.append('use_flow')
    elif phase == 'ready':
        if len(steps) < MAX_STEPS:
            actions.append('begin')
        if steps:
            actions.extend(('correct', 'finish'))
    elif phase in ('drawing', 'interrupted_draw'):
        actions.append('end')
    elif phase in ('awaiting_values', 'correction'):
        if not missing and not errors:
            actions.append('save')
        actions.append('clear')
    if active:
        actions.append('abort')
    quality = ('observation_gap' if active.get('gap') else
               'invalid_energy' if active and active.get('energy_valid') is False else
               'invalid_step' if any(not s.get('draw_valid') or not s.get('energy_valid') for s in steps) else
               'deadline_passed' if deadline is not None and deadline < now else 'collecting')
    return {'phase': phase, 'required': required, 'missing': missing,
            'recommended_missing': optional, 'errors': errors, 'actions': actions,
            'deadline': deadline, 'server_time': now, 'quality': quality,
            'steps': len(steps), 'liters': round(sum(s['liters'] for s in steps), 1),
            'bucket': (active.get('config') or {}).get('bucket'), 'active': bool(active)}
