"""Conservative power-drop inference; never claim measured water consumption."""
from .model import numeric

DROP_WATTS = 25.0
CONFIRM_SECONDS = 30.0
MAX_GAP_SECONDS = 90.0
LATCH_SECONDS = 120.0


def assess_drop(old, snapshot, runtime, *, measurement_changed=False, known_draw=False):
    """Return pending evidence, confirmed event time and UI latch deadline.

    A falling compressor power sample can be the beginning of a stop or
    defrost. Wait for continued low power in the same observed WP segment.
    A real measurement supersedes the latch; later drops are checked normally.
    """
    now = snapshot['ts']
    event = numeric(old.get('draw_event_ts'))
    until = numeric(old.get('draw_until')) or 0.
    pending = old.get('draw_candidate')
    if measurement_changed or known_draw:
        return None, event, 0.
    previous_ts = numeric(old.get('ts'))
    power, previous = numeric(snapshot.get('power')), numeric(old.get('power'))
    continuous = (previous_ts is not None and 0 <= now-previous_ts <= MAX_GAP_SECONDS
                  and old.get('mode') == snapshot.get('mode') == 'Waermepumpe'
                  and not old.get('compressor_pause') and not snapshot.get('compressor_pause')
                  and not snapshot.get('compressor_resumed') and runtime >= 300
                  and power is not None and previous is not None)
    if not continuous:
        return None, event, 0.
    if pending:
        since, baseline = numeric(pending.get('since')), numeric(pending.get('baseline'))
        if since is None or baseline is None or now < since or power > baseline-DROP_WATTS:
            pending = None
        elif now-since >= CONFIRM_SECONDS and now > previous_ts:
            # Wait for the delayed whole-house meter only while power remains low.
            verdict = snapshot.get('water_drop_verdict')
            if verdict == 'waiting':
                return pending, event, until
            if verdict == 'no_reported_consumption':
                return None, event, 0.
            # Timestamp the onset, not each subsequent coordinator refresh.
            return None, since, now+LATCH_SECONDS
    if pending is None and now > previous_ts and previous-power >= DROP_WATTS:
        pending = {'since': now, 'baseline': previous}
    return pending, event, until
