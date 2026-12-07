"""Read-only summaries and an experimental outlet-zone diagnostic.

A bucket temperature is a volume average measured before the subsequent probe
readings. A discrepancy is evidence for further investigation, not proof of a
particular probe position or the temperature/volume of an unobserved layer.
"""
from math import floor
from .model import numeric
from .reserve_model import PROBES, SETTINGS, usable_series


def latest_finished(data, *, suitable=False):
    """Last completed, non-aborted series in the stored order."""
    return next((s for s in reversed(data.get('series', []))
                 if s.get('status') == 'finished' and not s.get('aborted')
                 and (not suitable or usable_series(s))), None)


def measured_flow(series):
    """Volume-weighted flow; exclude invalid times and implausible rates.

    Use the same physical range as the configurable shower-flow setting. A
    rejected timing does not discard the corresponding measured bucket volume.
    """
    _, low, high, increment, _, _ = SETTINGS['flow']
    steps = (series or {}).get('steps', [])
    volume, seconds, count = 0., 0., 0
    for step in steps:
        liters = numeric(step.get('liters'))
        duration = numeric(step.get('draw_seconds'))
        if (not step.get('draw_valid') or step.get('gap') or liters is None or
                duration is None or liters <= 0 or duration <= 0):
            continue
        rate = 60 * liters / duration
        if not low <= rate <= high:
            continue
        volume += liters
        seconds += duration
        count += 1
    flow = 60 * volume / seconds if seconds else None
    # A single timing is not sufficient for changing a persistent setting.
    recommended = (max(low, min(high, floor(flow / increment + .5) * increment))
                   if flow is not None and count >= 3 and volume >= 20 else None)
    return {'flow': round(flow, 2) if flow is not None else None,
            'setting': recommended, 'included': count, 'excluded': len(steps) - count,
            'liters': round(volume, 2), 'seconds': round(seconds, 1)}


def outlet_evidence(series):
    """Compare observed bucket means with adjacent complete probe observations.

    The bracket is deliberately conservative; it does not fit an invented hot
    layer or turn post-draw sensor values into simultaneous outlet measurements.
    Additional independent series and a physical sensor map are required.
    """
    steps = (series or {}).get('steps', [])
    previous = (series or {}).get('initial', {}).get('fields', {})
    previous_ok = bool((series or {}).get('initial', {}).get('coherent'))
    comparable, after, bracket = 0, [], []
    for step in steps:
        fields = step.get('fields', {})
        probes = [numeric(fields.get(k)) for k in ('display', *PROBES)]
        before = [numeric(previous.get(k)) for k in ('display', *PROBES)]
        bucket = numeric(step.get('bucket_temp'))
        valid = bool(step.get('coherent') and step.get('draw_valid') and not step.get('gap')
                     and not step.get('corrected') and bucket is not None and None not in probes)
        if valid:
            comparable += 1
            point = {'step': step.get('index'), 'liters': step.get('cumulative_liters'),
                     'bucket': bucket, 'post_probe_max': max(probes),
                     'difference': round(bucket-max(probes), 2)}
            if point['difference'] > 1:
                after.append(point)
                if previous_ok and None not in before and bucket > max(before)+1:
                    bracket.append({**point, 'pre_probe_max': max(before)})
        previous, previous_ok = fields, valid
    return {'comparable': comparable, 'post_draw_discrepancies': after,
            'bracket_discrepancies': bracket, 'active_in_forecast': False,
            'status': ('Virtuelle Auslaufzone untersuchen' if bracket else
                       'Zeitversetzte Abweichungen prüfen' if after else
                       'Keine eindeutige zusätzliche Zone ableitbar'),
            'note': ('Eimermittel und Fühlerwerte sind zeitversetzt. Heizung, Mischung und '
                     'Fühlerträgheit können beitragen; keine erlernte Zonengröße.')}


def summary(data):
    """Compact, instance-local summary of the last completed series and fit."""
    series = latest_finished(data)
    source = latest_finished(data, suitable=True)
    model = data.get('model') or {}
    result = {'series_id': (series or {}).get('id'), 'liters': None, 'steps': 0,
              'target': None, 'cold': None, 'qualified_liters': None,
              'flow': measured_flow(source), 'flow_series_id': (source or {}).get('id'),
              'lead': numeric(model.get('lead')) if model.get('lead_fitted') else None,
              'delivery_factor': numeric(model.get('delivery_factor')),
              'delivery_fitted': bool(model.get('delivery_fitted')),
              'weights': model.get('weights'), 'volume_fitted': bool(model.get('volume_fitted')),
              'model_series': model.get('series', 0), 'validated': bool(model.get('validated')),
              'fit_score': model.get('fit_score'), 'outlet': outlet_evidence(series)}
    if series is None:
        return result
    steps = series.get('steps', [])
    cfg = series.get('config', {})
    target = numeric(cfg.get('target'))
    result.update(liters=round(sum(numeric(s.get('liters')) or 0. for s in steps), 1),
                  steps=len(steps), target=target, cold=cfg.get('cold'),
                  suitable=usable_series(series), finished_at=series.get('finished_at'))
    if target is not None:
        result['qualified_liters'] = round(sum(numeric(s.get('liters')) or 0. for s in steps
                                             if numeric(s.get('bucket_temp')) is not None
                                             and s['bucket_temp'] >= target-1), 1)
    return result
