"""Separate temperature reference quality from draw-free learning eligibility."""
from .internal_models import real, value, coherent
from .model import numeric, parse_time

PROBES = ('L3', 'L1', 'L2')
FIELDS = ('display', *PROBES)
MAX_ANCHOR_AGE = 21600


def _time(row):
    try:
        return parse_time(row['time'])
    except (ValueError, KeyError, TypeError):
        return None


def _values(fields):
    values = [value(fields, k) for k in FIELDS]
    if any(v is None for v in values) or any(not 0 <= v <= 90 for v in values[1:]):
        return None
    return values


def row_anchor(row):
    """A complete, temporally coherent real observation, even after a draw.

    Power-fit stability is not required if the individual captures have
    verified continuity in the same operating mode. Legacy rows still need
    their original stability evidence. Never infer capture times.
    """
    ts, values = _time(row), _values(row)
    if ts is None or values is None or not real(row):
        return None
    captures = row.get('field_captures')
    if isinstance(captures, dict) and captures:
        if any(not isinstance(captures.get(k), dict) for k in FIELDS):
            return None
        times = [numeric(captures[k].get('ts')) for k in FIELDS]
        if any(t is None or not 0 <= ts-t <= 120 for t in times):
            return None
        if any(captures[k].get('continuous') is not True or captures[k].get('mode') != row.get('mode') for k in FIELDS):
            return None
    elif coherent(row, FIELDS):
        times = [numeric(row['field_capture_times'].get(k)) if k!='display' else numeric(row.get('field_capture_times',{}).get(k,row.get('display_capture_time'))) for k in FIELDS]
        if any(t is None for t in times):
            return None
    else:
        return None
    return {'at':ts,'observed_from':min(times),'temperatures':values[1:],'display':values[0],
            'mode':row.get('mode'),'cycle':row.get('physical_cycle'),'source':'calibration','base':values[0]}


def series_anchor(series):
    """Use only the last actual draw observation, never an older bucket or correction."""
    if series.get('aborted') or series.get('gap') or series.get('phase') in ('drawing','interrupted_draw','awaiting_values','correction') and series.get('status')=='active':
        return None
    steps = series.get('steps', [])
    if steps:
        step = steps[-1]
        if not step.get('coherent') or step.get('corrected') or step.get('corrected_at') or step.get('gap'):
            return None
        fields, captures, snapshot = step.get('fields',{}), step.get('captures',{}), step.get('saved_snapshot',{})
        ts, earliest = numeric(step.get('saved_at')), numeric(step.get('ended_at'))
        reference=step
    else:
        initial = series.get('initial',{})
        if not initial.get('coherent'):
            return None
        fields,captures,snapshot = initial.get('fields',{}),initial.get('captures',{}),initial.get('snapshot',{})
        ts, earliest = numeric(series.get('started_at')), None
        reference=initial
    values = _values(fields)
    if values is None or ts is None or not isinstance(captures,dict):
        return None
    times=[]
    for key in FIELDS:
        capture=captures.get(key,{})
        t=numeric(capture.get('ts'))
        if t is None or not 0<=ts-t<=180 or (earliest is not None and t<earliest):
            return None
        observation=capture.get('snapshot')
        # Legacy test records may lack per-field snapshots. Live records must
        # not bridge a mode/physical-cycle change within the readings.
        if observation and (observation.get('mode')!=snapshot.get('mode') or observation.get('cycle')!=snapshot.get('cycle')):
            return None
        times.append(t)
    return {'at':ts,'observed_from':min(times),'temperatures':values[1:],'display':values[0],
            'mode':snapshot.get('mode'),'cycle':snapshot.get('cycle'),'source':'draw',
            'base':values[0] if reference.get('observer_rebased') else numeric(reference.get('estimate_at_save',reference.get('estimate')))}


def latest_anchor(rows, series, now):
    anchors=[]
    # Compare timestamps rather than assuming imported rows are sorted.
    for row in rows:
        ts=_time(row)
        if ts is not None and 0<=now-ts<=MAX_ANCHOR_AGE:
            anchor=row_anchor(row)
            if anchor:anchors.append(anchor)
    for item in series[-1:]:
        anchor=series_anchor(item)
        if anchor and 0<=now-anchor['at']<=MAX_ANCHOR_AGE:
            anchors.append(anchor)
    return max(anchors,key=lambda a:a['at'],default=None)


def latest_display_reference(rows, now):
    """Return the time of a recent real display measurement without probe data."""
    return max(
        (ts for row in rows if real(row) and value(row, 'display') is not None
         and (ts := _time(row)) is not None and 0 <= now - ts <= MAX_ANCHOR_AGE),
        default=None,
    )


def restore_reference(thermal, anchor, snapshot):
    """Rebase the observer at an actual draw measurement, without adding a fit row."""
    result=dict(thermal)
    result.update(temperature=anchor['display'],ts=snapshot['ts'],mode=snapshot['mode'],power=snapshot.get('power'),
                  compressor_pause=bool(snapshot.get('compressor_pause')),draw_until=0.,draw_candidate=None,
                  quality='Entnahmemessung / reale Temperaturreferenz',uncertainty='Messwert zum Erfassungszeitpunkt',
                  power_model_weight=None,thermal_model_weight=None,thermal_before_power=None,power_prediction=None)
    return result


def legacy_pause_evidence(state, rows, events, profile):
    """Repair the v0.1.17 transient-drop latch only with matching observed evidence.

    Preserve the historic event and a diagnostic reason; do not infer missing
    events, suppress newer suspicions or clear an interrupted measured draw.
    """
    marker=numeric(state.get('last_suspected_draw'))
    if marker is None or state.get('active') or state.get('suspected_draw_version') or state.get('legacy_draw_review'):
        return None
    anchors=[a for r in rows if (a:=row_anchor(r)) and 0<=marker-a['at']<=120]
    if not anchors:return None
    anchor=max(anchors,key=lambda a:a['at'])
    observed=[e for e in events if e.get('profile')==profile and numeric(e.get('ts')) is not None]
    suspects=[e for e in observed if e.get('event')=='suspected_draw' and (e.get('detail') or {}).get('reason')=='power_model_drop' and e.get('ts')>=anchor['at']]
    if not suspects:return None
    event=max(suspects,key=lambda e:e['ts']); ts=event['ts']
    if not 0<=marker-ts<=120 or event.get('cycle')!=anchor['cycle']:return None
    pause=next((e for e in observed if 0<=e['ts']-ts<30 and e.get('cycle')==event.get('cycle') and (e.get('event')=='compressor_pause' and (e.get('detail') or {}).get('to') is True or e.get('event')=='mode_change' and (e.get('detail') or {}).get('contiguous') is True and (e.get('detail') or {}).get('to') in ('Nebenaggregate','Standby'))),None)
    if not pause:return None
    if any(anchor['at']<=e['ts']<=pause['ts'] and e.get('event') in ('observation_gap','ha_restart') for e in observed):return None
    # No later suspected event or other draw in the historic event stream.
    if any(e['ts']>ts and e.get('event') in ('suspected_draw','draw_begin','draw_abort') for e in observed):return None
    return {'event_ts':ts,'marker_ts':marker,'reference_ts':anchor['at'],'pause_ts':pause['ts'],'reason':'legacy_power_drop_followed_by_pause'}


def forecast_gate(state, rows, series, thermal, snapshot, now, stable_runtime, internal, *, extended=True, suspected=False):
    """Return blocking reason, anchor cutoff, and recovery basis.

    Confirmed power-drop inferences remain uncertain until a newer coherent
    reference, a plausible observed heating end, or independently validated
    internal fits provide a *provisional* recovery. No draw-free declaration
    is necessary for a new state reference, and no unknown draw is relabelled
    as a known measurement.
    """
    if (state.get('active') or {}).get('phase') in ('drawing','interrupted_draw','awaiting_values','correction'):
        return 'Laufende Entnahme · Messwerte ausstehend',None,None
    pending=thermal.get('draw_candidate')
    if pending and not state.get('active'):
        return 'Leistungsabfall wird geprüft',None,None
    if suspected and not state.get('active'):
        return 'Mögliche ungemessene Entnahme',None,None
    unknown=numeric(state.get('last_suspected_draw')) or 0.
    known=numeric(state.get('last_known_draw_ts')) or 0.
    cutoff=max(unknown,known)
    if not cutoff:return None,None,None
    anchor=latest_anchor(rows,series,now)
    if anchor and anchor['observed_from']>=cutoff:
        return None,cutoff,'real_reference'
    resolved=numeric(state.get('resolved_draw_through')) or 0.
    if resolved>=cutoff:
        return None,cutoff,state.get('resolved_draw_basis','real_reference')
    if not extended:
        if any(real(r) and (ts:=_time(r)) is not None and cutoff<=ts<=now and value(r,'display') is not None for r in rows):
            return None,cutoff,'display_reference'
    end=numeric(thermal.get('end_applied'))
    if end is not None and cutoff<=end<=now:
        return None,cutoff,'assumed_heating_end'
    if snapshot.get('mode')=='Waermepumpe' and not snapshot.get('compressor_pause') and stable_runtime>=300:
        fields=(internal or {}).get('fields',{});p=numeric(snapshot.get('power'));room=numeric(snapshot.get('room'))
        models=[fields.get(k,{}).get('heating',{}) for k in PROBES]
        if extended and p is not None and room is not None and all(m.get('validated') and m.get('model') and m['model']['pmin']<=p<=m['model']['pmax'] and m['model']['room_min']-1<=room<=m['model']['room_max']+1 for m in models):
            return None,cutoff,'validated_local_heating'
    return ('Mögliche ungemessene Entnahme' if unknown>=known else 'Bekannte Entnahme · vollständige Temperaturreferenz fehlt'),cutoff,None
