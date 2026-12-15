"""Optional whole-house meter evidence. Report freshness is not draw identity."""
from collections import deque
from math import isfinite
from .model import numeric

TOTAL_UNITS = {'l': 1., 'm³': 1000., 'm3': 1000., 'ml': .001}
FLOW_UNITS = {'l/min': 1., 'l/h': 1/60, 'l/s': 60., 'm³/h': 1000/60, 'm3/h': 1000/60,
              'm³/min': 1000., 'm3/min': 1000., 'm³/s': 60000., 'm3/s':60000., 'ml/s': .06}
DEFAULTS = {'water_meter': None, 'water_flow': None, 'water_meter_interval': 300.,
            'water_meter_delay': 60., 'water_meter_resolution': 1., 'water_auto_no_draw': False}
FIELDS = ('water_meter_total_l', 'water_consumption_delta_l', 'water_flow_l_min', 'water_meter_age_s',
          'water_meter_valid', 'water_meter_status', 'no_draw_origin', 'hot_water_draw_min_l',
          'hot_water_draw_max_l', 'draw_confidence', 'water_meter_report_ts')


def converted(state, units):
    if state is None:
        return None
    factor = units.get(str(state.attributes.get('unit_of_measurement', '')).strip().lower())
    value = numeric(state.state)
    if factor is None or value is None or value < 0 or not isfinite(value*factor):
        return None
    return value*factor


def report_time(state):
    stamp = getattr(state, 'last_reported', None)
    try:
        return numeric(stamp.timestamp()) if stamp is not None else None
    except (AttributeError, ValueError, OverflowError, OSError):
        return None


class WaterMeter:
    """Keep bounded, in-memory observations; no evidence bridges a restart/reset."""
    def __init__(self):
        self.history = deque(maxlen=4096)
        self.last = None
        self.delta = None
        self.status = 'not_configured'
        self.valid = False
        self.flow = None
        self.flow_stamp = None
        self.positive_flow = deque(maxlen=4096)
        self.now = 0.
        self.settings = DEFAULTS.copy()
        self.identity = None
        self.coverage_start = None

    def sample(self, hass, config, now):
        self.now = now
        self.settings = {**DEFAULTS, **{k: config[k] for k in DEFAULTS if k in config}}
        cfg = self.settings
        for key, low, high in [('water_meter_interval',30,1800),('water_meter_delay',0,900),('water_meter_resolution',.01,100)]:
            value = numeric(cfg[key])
            if value is None or not low <= value <= high:
                cfg['water_auto_no_draw'] = False
                cfg[key] = DEFAULTS[key]
            else:
                cfg[key] = value
        cfg['water_auto_no_draw'] = cfg['water_auto_no_draw'] is True
        identity = tuple(cfg[k] for k in DEFAULTS if k != 'water_auto_no_draw')
        if identity != self.identity:
            self.history.clear(); self.positive_flow.clear(); self.last = None; self.delta = None; self.coverage_start = None; self.identity = identity
        source = cfg['water_meter']; flow_id = cfg['water_flow']
        flow_state = hass.states.get(flow_id) if flow_id else None
        ft = report_time(flow_state)
        self.flow = converted(flow_state, FLOW_UNITS) if ft is not None and 0 <= now-ft <= cfg['water_meter_interval'] else None
        self.flow_stamp = ft if self.flow is not None else None
        if self.flow is not None and self.flow > 0 and (not self.positive_flow or ft > self.positive_flow[-1]):
            self.positive_flow.append(ft)
        self.valid = False
        state = hass.states.get(source) if source else None
        total, stamp = converted(state, TOTAL_UNITS), report_time(state)
        if not source or total is None or stamp is None or not 0 <= now-stamp <= cfg['water_meter_interval']:
            self.history.clear(); self.positive_flow.clear(); self.last = None; self.delta = None
            self.coverage_start = None
            self.status = ('flow_only' if flow_id else 'not_configured') if not source else 'missing_or_stale'
            return self.metadata()
        point = (stamp, total)
        if self.last is None:
            self.history.append(point); self.last = point; self.status = 'baseline'; self.delta = None
            self.coverage_start = now
        elif stamp == self.last[0] and total == self.last[1]:
            pass
        else:
            dt, delta = stamp-self.last[0], total-self.last[1]
            # Never repair or interpolate an implausible meter update.
            if not 0 < dt <= cfg['water_meter_interval'] or delta < -1e-7 or delta > 200*dt/60 + cfg['water_meter_resolution']:
                self.history.clear(); self.positive_flow.clear(); self.history.append(point); self.last = point
                self.delta = None; self.status = 'reset_gap_or_jump'; self.coverage_start = now
            else:
                self.delta = max(0., delta); self.history.append(point); self.last = point; self.status = 'observed'
        self.valid = self.status == 'observed' and len(self.history) >= 2
        return self.metadata()

    def interval_evidence(self, start, end):
        """Bracket the entire period, including the configured publication delay.

        Use the last report at/before start and the first report after end+delay.
        The resulting delta is an upper bound on reported total consumption,
        not an exact interval volume. Never assume a zero-flow snapshot proves it.
        """
        if not self.valid or self.coverage_start is None or start < self.coverage_start or not 0 <= end-start <= 86400:
            return None
        delay = self.settings['water_meter_delay']
        before = next((p for p in reversed(self.history) if p[0] <= start), None)
        after = next((p for p in self.history if p[0] >= end+delay), None)
        if before is None or after is None or start-before[0] > self.settings['water_meter_interval']:
            return None
        if any(before[0] <= t <= after[0] for t in self.positive_flow) and after[1] == before[1]:
            return None  # conflicting flow and counter evidence
        return {'start':start,'end':end,'before_report_ts':before[0],'before_total_l':before[1],
                'after_report_ts':after[0],'after_total_l':after[1],'reported_delta_l':max(0.,after[1]-before[1]),
                'delay_s':delay,'resolution_l':self.settings['water_meter_resolution']}

    def consumption(self, start, end):
        evidence=self.interval_evidence(start,end)
        return evidence['reported_delta_l'] if evidence is not None else None

    def no_draw(self, start, end):
        return (self.settings['water_auto_no_draw'] and self.settings['water_meter_resolution'] <= 1.
                and self.consumption(start, end) == 0.)

    def metadata(self):
        return dict(water_meter_total_l=self.last[1] if self.last else None,
                    water_meter_report_ts=self.last[0] if self.last else None,
                    water_meter_age_s=self.now-self.last[0] if self.last else None,
                    water_consumption_delta_l=self.delta, water_flow_l_min=self.flow,
                    water_meter_valid=self.valid, water_meter_status=self.status,
                    hot_water_draw_min_l=0. if self.valid else None,
                    hot_water_draw_max_l=self.delta+self.settings['water_meter_resolution'] if self.valid and self.delta is not None else None,
                    draw_confidence='total_only' if self.valid else 'unknown')

    def series_review(self, series):
        if series.get('status')!='finished' or not series.get('steps') or series.get('gap'):
            return None
        start=numeric(series.get('started_at')); end=numeric(series.get('finished_at'))
        if start is None or end is None:
            return None
        amount=self.consumption(start,end)
        liters=[numeric(step.get('liters')) for step in series['steps']]
        if amount is None or any(v is None or v<0 for v in liters):
            return None
        upper=amount+self.settings['water_meter_resolution']
        return {'reported_total_upper_l':round(upper,3),'bucket_total_l':round(sum(liters),3),
                'bucket_exceeds_meter_bound':sum(liters)>upper+1e-6,
                'coverage':'bracketed_total_including_possible_other_draws','start':start,'end':end,
                'resolution_l':self.settings['water_meter_resolution']}

    def resolve_rows(self, rows):
        """Confirm only explicit opt-in, bracketed, same-session standby pairs.

        No historical reconstruction; pending measurements expire if coverage is lost.
        Returns changed rows for the caller's transactional save.
        """
        changed = []
        if not self.settings['water_auto_no_draw']:
            return changed
        for row in rows:
            pending = row.get('water_no_draw_pending')
            if not isinstance(pending, dict) or row.get('no_draw') is True or row.get('mode')!='Standby' or not row.get('cooling_session') or row.get('extended_conditions_stable') is False:
                continue
            start, end = pending.get('start'), pending.get('end')
            if not isinstance(start, (int,float)) or not isinstance(end,(int,float)):
                continue
            if pending.get('source') != self.settings['water_meter'] or self.now-end > 2*self.settings['water_meter_interval']+self.settings['water_meter_delay']:
                continue
            if self.no_draw(start,end):
                changed.append(row)
        return changed


    def drop_verdict(self, pending):
        if not self.settings['water_meter'] or not self.settings['water_auto_no_draw'] or not pending:
            return None
        since = numeric(pending.get('since'))
        if since is None:
            return None
        amount = self.consumption(since-30, since+30)
        if amount is not None:
            if amount > 0:
                return 'consumption_possible'
            if self.settings['water_meter_resolution'] <= 1:
                return 'no_reported_consumption'
            # A coarse meter cannot resolve the suspected draw either way.
            return None
        if self.valid and self.now-since < self.settings['water_meter_interval']+self.settings['water_meter_delay']+30:
            return 'waiting'
        return None

    def scenario_consumption(self, start):
        """Covered consumption since an anchor; recent unpublished water is unknown."""
        if not self.valid or not self.last or self.coverage_start is None or start < self.coverage_start:
            return None
        before = next((p for p in reversed(self.history) if p[0] <= start), None)
        if before is None or start-before[0] > self.settings['water_meter_interval']:
            return None
        if self.last[0]-self.settings['water_meter_delay'] < start:
            return None
        if any(before[0] <= t <= self.last[0] for t in self.positive_flow) and self.last[1] == before[1]:
            return None
        return max(0., self.last[1]-before[1]) + self.settings['water_meter_resolution']


def scenario_bounds(result, total, volume):
    """Model scenarios: all reported water cold vs all drawn from tank.

    Reuse the model's stratified plug-flow layers; no actual hot-water fraction
    is inferred. These are conditional scenarios, not guaranteed bounds.
    """
    from .reserve_model import layers, available
    if total is None or not result.get('liters') or not result.get('temperatures') or not result.get('weights'):
        return {}
    cold = result['cold']; lead = result['lead']; factor = result.get('delivery_factor',1.)
    zones = layers(volume, result['temperatures'], result['weights'], cold)
    remaining = min(volume, total); worst = []
    for liters, temp in zones:
        removed = min(liters, remaining); remaining -= removed
        if liters > removed:
            worst.append(((liters-removed)*factor,temp))
    worst.append((min(volume,total)*factor,cold))
    return {k: {'min': round(min(v,available(worst,float(k),cold,lead)),1), 'max': v}
            for k,v in result['liters'].items()}
