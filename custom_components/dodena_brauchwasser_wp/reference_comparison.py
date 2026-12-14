"""Experimental reference weighting; the production curve is never replaced here."""
from collections import defaultdict
from statistics import mean
from .coverage import band
from .internal_models import real
from .learning import early_valid, provisional_details
from .model import numeric, predict
from .model_comparison import cycle_key, timestamp, error_summary, reference_review
from .reference_quality import review

VARIANTS = ('full_ref', 'reduced_ref', 'no_ref')
REDUCED = .2


def fit_variants(rows, refs, target):
    """Use the same candidate family for all variants, with a different prior.

    Reduce effective weights after the existing grouping/cap logic. No inferred rows
    are turned into measured observations. References without real training
    points are deliberately not sufficient for this experimental comparison.
    """
    eligible = [r for r in rows if real(r) and early_valid(r)]
    if len(eligible) < 3 or len({round(r['power']/3) for r in eligible}) < 3:
        return {}
    result = {}
    for key, factor in zip(VARIANTS, (1., REDUCED, 0.)):
        model, _ = provisional_details(eligible, refs, target, reference_scale=factor)
        used_times={p.get('time') for p in model.get('fit_point_weights',[]) if p.get('kind')=='manual'}
        used=[r for r in eligible if r.get('time') in used_times]
        result[key] = {
            'model': model, 'training_count': len(used), 'eligible_count':len(eligible),
            'training_cycles': len({k for r in used if (k := cycle_key(r)) is not None}),
            'fit_mae': round(mean(abs(predict(model, r)-r['water']) for r in used), 3),
            'validated': False,
        }
    return result


def before_measurement(rows, refs, snapshot, cycle, runtime, target):
    """Train strictly before the current physical cycle, including legacy rows.

    All variants use a shared real-measurement power/ambient support. Inferred
    endpoints from the current cycle, even if confirmed, never enter the fit.
    """
    if not cycle or cycle.get('phase') != 'heating' or cycle.get('id') is None:
        return {}
    start = numeric(cycle.get('start'))
    now = numeric(snapshot.get('ts'))
    power, room = (numeric(snapshot.get(k)) for k in ('power','room'))
    if None in (start, now, power, room) or not start <= now or runtime < 300 or snapshot.get('mode') != 'Waermepumpe' or snapshot.get('compressor_pause'):
        return {}
    training = [r for r in rows if (ts := timestamp(r)) is not None and ts < start and cycle_key(r) != cycle['id'] and real(r) and early_valid(r)]
    if len(training) < 3 or len({cycle_key(r) for r in training if cycle_key(r) is not None}) < 2:
        return {}
    if not min(r['power'] for r in training) <= power <= max(r['power'] for r in training):
        return {}
    if not min(r['room'] for r in training)-1 <= room <= max(r['room'] for r in training)+1:
        return {}
    prior = [r for r in refs if (ts := numeric(r.get('confirmed_at',r.get('ts')))) is not None and ts < start]
    models = fit_variants(training, prior, target)
    if len(models) != len(VARIANTS):
        return {}
    predictions = {key: round(max(5.,min(target,predict(value['model'],snapshot))), 3) for key,value in models.items()}
    # Store coefficients and provenance as they existed before calibration.
    return {'predictions': predictions, 'models': models, 'training_before': start,
            'cycle': cycle['id'], 'power':power,'room':room,'reference_policy':'endpoint_review_v019'}


def score(rows):
    errors = defaultdict(list); cycles = set(); bands = defaultdict(lambda: defaultdict(list)); policies=defaultdict(lambda:defaultdict(list))
    for row in rows:
        if not real(row) or not early_valid(row) or row.get('extended_conditions_stable') is False:
            continue
        record = row.get('reference_comparison') or {}
        values = record.get('predictions', {})
        temp = numeric(row.get('water')); cycle = cycle_key(row)
        if temp is None or cycle is None or record.get('cycle') != cycle or numeric(record.get('training_before')) is None or timestamp(row) is None or record['training_before']>timestamp(row):
            continue
        if any(numeric(values.get(k)) is None for k in VARIANTS):
            continue
        cycles.add(cycle)
        for key in VARIANTS:
            error = values[key]-temp
            errors[key].append(error); bands[str(band(temp))][key].append(error); policies[record.get('reference_policy','legacy')][key].append(error)
    result = {key: error_summary(errors[key]) for key in VARIANTS}
    count = len(errors[VARIANTS[0]])
    adequate = count >= 12 and len(cycles) >= 3 and len(bands) >= 3 and all(len(v[VARIANTS[0]]) >= 3 for v in bands.values())
    # Recommendation only: cannot alter active reference weights.
    best = min(VARIANTS, key=lambda k: result[k]['mae']) if count else None
    recommended = best if adequate and result[best]['mae']+.25 < result['full_ref']['mae'] and all(error_summary(v[best])['mae'] <= error_summary(v['full_ref'])['mae']+.5 for v in bands.values()) else None
    return {'errors':result,'cycles':len(cycles),'count':count,
            'bands':{k:{m:error_summary(es) for m,es in v.items()} for k,v in bands.items()},
            'by_reference_policy':{p:{m:error_summary(es) for m,es in v.items()} for p,v in policies.items()},
            'recommendation':recommended,'adequate_for_review':adequate}


def report(rows, refs, target):
    return {'variants':fit_variants(rows,refs,target),'validation':score(rows),
            'reference_conflicts':reference_review(rows,refs),'endpoint_power_review':review(refs)}
