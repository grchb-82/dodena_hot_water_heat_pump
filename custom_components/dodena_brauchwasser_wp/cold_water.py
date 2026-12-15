"""Learn optional cold-water attribution from bounded, observed meter episodes."""

from collections import deque
from dataclasses import dataclass
from statistics import median

from .model import numeric
from .water_meter import converted, report_time

SOURCE_DOMAINS = {
    'dishwasher_state': ('sensor', 'binary_sensor'),
    'washer_state': ('binary_sensor',),
    'washer_power': ('sensor',),
}
POWER_UNITS = {'w': 1., 'kw': 1000.}
COLD_FLAGS = ('cold_water_learning', 'dishwasher_cold_only', 'washer_cold_only')
DEFAULT_WASHER_WATTS = 10.
WASHER_IDLE_SECONDS = 900
MAX_EPISODE_SECONDS = 180
MAX_EPISODE_LITERS = {'wc': 15., 'dishwasher': 15., 'washer': 40.}
LABEL_SECONDS = 90
PHASE_TOLERANCE_SECONDS = 90
MIN_EXAMPLES = 3
MAX_EXAMPLES = 48
MIN_LITERS = 1.
MAX_PROGRAM_SECONDS = 6 * 3600


def dishwasher_phase(state):
    """Use Home Connect's operation state or a program-running binary sensor."""
    key = str(state).rsplit('.', 1)[-1].lower().replace('_', '').replace(' ', '')
    if key in {'run', 'running', 'on'}:
        return 'running'
    if key in {'pause', 'paused', 'actionrequired', 'aborting'}:
        return 'paused'
    if key in {'off', 'inactive', 'ready', 'delayedstart', 'finished'}:
        return 'idle'
    return 'unknown'


@dataclass(frozen=True)
class ProgramPoint:
    phase: str = 'unknown'
    started: float | None = None

    @property
    def busy(self):
        return self.phase not in {'unknown', 'idle'}


class Program:
    """Track phase changes only, and learn only cycles whose start was observed."""

    def __init__(self):
        self.current = ProgramPoint()
        self.transitions = deque(maxlen=4096)
        self.washer_activity = None
        self.washer_switch = None

    def observe(self, now, phase, *, new_start=False):
        start = self.current.started if self.current.busy else None
        if phase in ('idle', 'unknown'):
            start = None
        elif new_start or (phase not in ('paused', 'quiet') and self.current.phase == 'idle'):
            start = now
        point = ProgramPoint(phase, start)
        if not self.transitions or point != self.current:
            self.transitions.append((now, point))
            self.current = point

    def observe_washer(self, now, state, watts, threshold):
        turned_on = state == 'on' and self.washer_switch == 'off'
        self.washer_switch = state
        if state == 'off':
            self.washer_activity = None
            self.observe(now, 'idle')
        elif state != 'on' or watts is None or watts < 0:
            self.washer_activity = None
            self.observe(now, 'unknown')
        elif watts >= threshold:
            self.washer_activity = now
            self.observe(now, 'high_power' if watts >= max(400., threshold) else 'motor', new_start=turned_on)
        elif turned_on:
            self.washer_activity = now
            self.observe(now, 'quiet', new_start=True)
        elif self.washer_activity is not None and now - self.washer_activity < WASHER_IDLE_SECONDS:
            self.observe(now, 'quiet')
        elif self.current.phase != 'unknown':
            self.observe(now, 'idle')

    def during(self, start, end, onset=None):
        """Require one phase, allowing an observed idle-to-active start before flow."""
        changes = []
        for stamp, point in reversed(self.transitions):
            if stamp <= start:
                if not changes:
                    return point
                if len(changes) == 1 and point.phase == 'idle' and onset is not None:
                    began, active = changes[0]
                    if began <= onset and active.busy and active.started == began:
                        return active
                return ProgramPoint()
            if stamp <= end:
                changes.append((stamp, point))
                if len(changes) > 1:
                    return ProgramPoint()
        return ProgramPoint()


@dataclass(frozen=True)
class WaterEpisode:
    start: float
    end: float
    liters: float


@dataclass(frozen=True)
class ColdEstimate:
    episode: WaterEpisode
    consumer: str
    liters: float


class EpisodeDetector:
    """Group consecutive increases bounded by unchanged meter reports."""

    def __init__(self):
        self.coverage = None
        self.last = None
        self.quiet = False
        self.pending = None
        self.flow_levels = deque(maxlen=4096)
        self.last_flow_stamp = None

    def observe(self, meter):
        if self.coverage != meter.coverage_start or not meter.valid:
            self.coverage = meter.coverage_start
            self.last = None
            self.quiet = False
            self.pending = None
            self.flow_levels.clear()
            self.last_flow_stamp = None
        if meter.flow_stamp is not None and meter.flow_stamp != self.last_flow_stamp:
            level = meter.flow > 0
            if not self.flow_levels or self.flow_levels[-1][1] != level:
                self.flow_levels.append((meter.flow_stamp, level))
            self.last_flow_stamp = meter.flow_stamp
        if not meter.valid or meter.last == self.last:
            return None
        previous, current = meter.history[-2], meter.last
        # If reports were skipped by the coordinator, begin again at a quiet boundary.
        if self.last is not None and previous != self.last:
            self.quiet = False
            self.pending = None
        self.last = current
        delta = current[1] - previous[1]
        if delta > 0:
            if self.quiet:
                start = previous[0] - meter.settings['water_meter_delay']
                self.pending = WaterEpisode(start, current[0], delta)
                self.quiet = False
            elif self.pending:
                self.pending = WaterEpisode(self.pending.start, current[0], self.pending.liters + delta)
            return None
        episode, self.pending = self.pending, None
        self.quiet = delta == 0
        if not self.quiet or episode is None or episode.start < self.coverage:
            return None
        if episode.end - episode.start > MAX_EPISODE_SECONDS:
            return None
        return episode

    def flow_context(self, episode):
        """Look for one observed flow onset, or evidence of several bursts."""
        level = False
        previous = None
        burst_count = 0
        onset = None
        ended = None
        for stamp, positive in self.flow_levels:
            if stamp > episode.end:
                break
            if stamp < episode.start:
                level, previous = positive, stamp
                continue
            if level and burst_count == 0:
                burst_count = 1
            if positive and not level:
                burst_count += 1
                if burst_count == 1 and previous is not None and stamp - previous <= MAX_EPISODE_SECONDS:
                    onset = stamp
            if level and not positive and onset is not None and ended is None:
                ended = stamp
            level, previous = positive, stamp
        duration = ended - onset if ended is not None else None
        return onset, duration, burst_count > 1


def examples_in_band(samples, liters, resolution, *, phase=None, elapsed=None, duration=None):
    """Compare like phases and count each independently observed run once."""
    matches = {}
    for sample in samples:
        amount = numeric(sample.get('liters'))
        started = numeric(sample.get('run'))
        if amount is None or started is None or amount < MIN_LITERS:
            continue
        if phase is not None:
            offset = numeric(sample.get('elapsed'))
            if sample.get('phase') != phase or offset is None or abs(offset - elapsed) > PHASE_TOLERANCE_SECONDS:
                continue
        recorded_duration = numeric(sample.get('flow_seconds'))
        if (duration is not None and recorded_duration is not None
                and abs(duration - recorded_duration) > max(5., recorded_duration * .3)):
            continue
        tolerance = max(resolution, min(1.5, amount * .15))
        if abs(amount - liters) <= tolerance:
            matches[started] = amount
    return list(matches.values())


class ColdWaterLearning:
    def __init__(self, config):
        self.config = config
        self.enabled = bool(config.get('water_meter') and config.get('cold_water_learning') is True)
        self.programs = {name: Program() for name in ('dishwasher', 'washer')}
        self.sources = {
            'dishwasher': bool(config.get('dishwasher_state')),
            'washer': bool(config.get('washer_state') or config.get('washer_power')),
        }
        self.opt_in = {
            name: self.sources[name] and config.get(f'{name}_cold_only') is True
            for name in self.programs
        }
        self.detector = EpisodeDetector()
        self.label = None
        self.status = 'waiting_for_meter' if self.enabled else 'disabled'
        self.recent = deque(maxlen=512)
        self.last_event = None
        self.profiles = {}
        self.blocked_through = None
        self.dirty = False

    def load(self, data):
        if not self.enabled:
            return
        meter_keys = ('water_meter', 'water_flow', 'water_meter_delay', 'water_meter_resolution', 'water_meter_interval')
        meter_identity = [self.config.get(key) for key in meter_keys]
        root = data.get('cold_water_profiles')
        if not isinstance(root, dict):
            root = data['cold_water_profiles'] = {}
        identities = {
            'wc': meter_identity,
            'dishwasher': [*meter_identity, self.config.get('dishwasher_state')],
            'washer': [*meter_identity, self.config.get('washer_state'), self.config.get('washer_power'),
                       self.config.get('washer_start_watts', DEFAULT_WASHER_WATTS)],
        }
        for consumer, identity in identities.items():
            previous = root.get(consumer)
            saved = previous.get('samples') if isinstance(previous, dict) and previous.get('source') == identity else None
            if not isinstance(saved, list):
                saved = []
            samples = [item for item in saved[-MAX_EXAMPLES:] if isinstance(item, dict)]
            root[consumer] = {'source': identity, 'samples': samples}
            self.profiles[consumer] = samples

    def arm(self, meter, now):
        """Mark the next isolated episode. The label is deliberately volatile."""
        if (not self.enabled or not meter.valid or not self.detector.quiet or self.label is not None
                or meter.settings['water_meter_resolution'] > 1.
                or meter.now - meter.last[0] + meter.settings['water_meter_delay'] >= MAX_EPISODE_SECONDS
                or any(self.sources[name] and program.current.phase != 'idle'
                       for name, program in self.programs.items())):
            return False
        self.label = now
        self.status = 'flush_now'
        return True

    def sample(self, hass, meter, now, blocked):
        if not self.enabled:
            return
        if blocked:
            self.blocked_through = now
        self.observe_programs(hass, now)
        previous_coverage = self.detector.coverage
        episode = self.detector.observe(meter)
        if previous_coverage != meter.coverage_start or not meter.valid:
            self.recent.clear()
            if self.label is not None:
                self.status = 'meter_interrupted'
                self.label = None
        delay = meter.settings['water_meter_delay']
        if self.label is not None and now - self.label > LABEL_SECONDS + MAX_EPISODE_SECONDS + delay:
            self.label = None
            self.status = 'flush_expired'
        if episode is not None:
            self.classify(episode, meter)
        elif self.status in {'waiting_for_meter', 'ready'}:
            self.status = 'ready' if meter.valid and self.detector.quiet else 'waiting_for_meter'

    def observe_programs(self, hass, now):
        def read(key):
            entity_id = self.config.get(key)
            return hass.states.get(entity_id) if entity_id else None

        dishwasher = read('dishwasher_state')
        self.programs['dishwasher'].observe(now, dishwasher_phase(dishwasher.state) if dishwasher else 'unknown')
        washer = read('washer_state')
        power = read('washer_power')
        stamp = report_time(power)
        watts = converted(power, POWER_UNITS) if stamp is not None and 0 <= now - stamp <= MAX_EPISODE_SECONDS else None
        threshold = numeric(self.config.get('washer_start_watts', DEFAULT_WASHER_WATTS))
        if threshold is None or not 1 <= threshold <= 100:
            threshold = DEFAULT_WASHER_WATTS
        self.programs['washer'].observe_washer(now, washer.state if washer else None, watts, threshold)

    def classify(self, episode, meter):
        resolution = meter.settings['water_meter_resolution']
        label = self.label
        if label is not None and episode.end >= label:
            self.label = None
            self.status = 'flush_rejected'
        else:
            label = None
        self.last_event = {'status': 'unassigned', 'liters': round(episode.liters, 3)}
        onset, duration, multiple_bursts = self.detector.flow_context(episode)
        if (resolution > 1. or episode.liters < max(MIN_LITERS, 2 * resolution)
                or multiple_bursts
                or self.blocked_through is not None and episode.start <= self.blocked_through):
            return
        # A nearby flow onset can locate a fill after the program starts.
        # Keep the full cumulative meter interval for scenario accounting.
        start = onset if onset is not None else episode.start
        points = {name: program.during(episode.start, episode.end, onset)
                  for name, program in self.programs.items() if self.sources[name]}
        if any(point.phase == 'unknown' for point in points.values()):
            return
        active = [name for name, point in points.items() if point.busy]
        wc_matches = examples_in_band(self.profiles['wc'], episode.liters, resolution, duration=duration)
        if label is not None:
            if (not active and (onset is None or onset >= label) and start <= label + LABEL_SECONDS
                    and episode.end <= label + LABEL_SECONDS + meter.settings['water_meter_delay']
                    and episode.liters <= MAX_EPISODE_LITERS['wc']):
                self.record('wc', episode, label, duration=duration)
                self.status = 'flush_saved'
                self.last_event['status'] = 'labelled_wc'
            return
        if not active and len(wc_matches) >= MIN_EXAMPLES:
            self.estimate(episode, 'wc', wc_matches, resolution)
        elif len(active) == 1 and not wc_matches:
            consumer = active[0]
            point = points[consumer]
            if (not self.opt_in[consumer] or point.phase == 'paused' or point.started is None
                    or episode.liters > MAX_EPISODE_LITERS[consumer]):
                return
            elapsed = (start + episode.end) / 2 - point.started
            if not 0 <= elapsed <= MAX_PROGRAM_SECONDS:
                return
            match_fields = {'phase': point.phase, 'elapsed': elapsed, 'duration': duration}
            current, earlier = [], []
            for sample in self.profiles[consumer]:
                if sample.get('run') == point.started:
                    current.append(sample)
                else:
                    earlier.append(sample)
            # Count one similar fill per window in this run.
            if examples_in_band(current, episode.liters, resolution, **match_fields):
                return
            matches = examples_in_band(earlier, episode.liters, resolution, **match_fields)
            if len(matches) >= MIN_EXAMPLES:
                self.estimate(episode, consumer, matches, resolution)
            self.record(consumer, episode, point.started, **match_fields)

    def record(self, consumer, episode, run, *, phase=None, elapsed=None, duration=None):
        samples = self.profiles[consumer]
        samples.append({'liters': round(episode.liters, 3), 'run': run, 'phase': phase,
                        'elapsed': elapsed, 'flow_seconds': duration})
        del samples[:-MAX_EXAMPLES]
        self.dirty = True

    def estimate(self, episode, consumer, matches, resolution):
        liters = max(0., min(episode.liters, median(matches)) - resolution)
        if liters:
            self.recent.append(ColdEstimate(episode, consumer, liters))
            self.last_event.update(status='matched', consumer=consumer, estimated_cold_l=round(liters, 3),
                                   matching_examples=len(matches))

    def deductions(self, start, end):
        """Use only finalized, non-overlapping episodes wholly inside the scenario."""
        totals = {}
        for match in self.recent:
            if start <= match.episode.start and match.episode.end <= end:
                totals[match.consumer] = totals.get(match.consumer, 0.) + match.liters
        return totals

    def metadata(self):
        return {
            'status': self.status,
            'examples': {key: len(rows) for key, rows in self.profiles.items()},
            'programs': {key: program.current.phase for key, program in self.programs.items() if self.sources[key]},
            'last_event': self.last_event,
        }
