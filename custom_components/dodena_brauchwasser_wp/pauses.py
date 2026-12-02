"""Observed compressor interruptions, separate from actual electrical operation.

A fan-only interval after compressor operation is not evidence of a defrost.
No duration is invented across missing observations or a restart.
"""

PUMP = ('Waermepumpe', 'Kombibetrieb')
PAUSE_WARNING_SECONDS = 900
STANDBY_CONFIRM_SECONDS = 300

class CompressorPauses:
    def __init__(self):
        self.active = False
        self.started = None
        self.segment_start = None
        self.spike_since = None
        self.standby_since = None
        self.segment_resumed = False

    def sample(self, data, old, new, now):
        """Return whether this is a resumed compressor rather than a new cycle."""
        stats = data.setdefault('compressor_pauses', {})
        day = now.date().isoformat()
        if stats.get('day') != day:
            stats.update(day=day, count=0, seconds=0.)
        stats.setdefault('last', None)
        stats.setdefault('total_count', 0)
        stats.setdefault('total_seconds', 0.)
        ts = new['ts']; mode = new['mode']
        continuous = old is not None and 0 <= ts-old['ts'] <= 90 and old.get('supply') == new.get('supply') == 'on'
        if not continuous:
            self.active = False; self.started = None; self.segment_start = None
            self.spike_since = self.standby_since = None
        elif self.active and old['mode'] in ('Nebenaggregate','Heizstab'):
            dt = ts-old['ts']
            stats['total_seconds'] += dt
            if old['keys'][0] == new['keys'][0]: stats['seconds'] += dt
            else:
                midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
                stats['seconds'] += max(0., min(dt, ts-midnight))
        if self.active and self.standby_since is not None and ts-self.standby_since>=STANDBY_CONFIRM_SECONDS:
            self.active=False; self.started=None
        if self.active and self.spike_since is not None and ts-self.spike_since>90:
            self.active=False; self.started=None
        if self.active and mode=='Heizstab' and not new.get('wp_expected',True):self.active=False;self.started=None
        resumed = bool(continuous and self.active and mode in PUMP)
        if continuous and not self.active and mode in ('Nebenaggregate','Heizstab') and old['mode'] in PUMP and (mode!='Heizstab' or new.get('wp_expected',True)):
            self.active = True; self.started = ts
            stats['count'] += 1; stats['total_count'] += 1; stats['last'] = now.isoformat()
        if mode == 'Unklar':
            if self.spike_since is None:self.spike_since=ts
        else:self.spike_since=None
        if self.active and mode=='Standby':
            if self.standby_since is None:self.standby_since=ts
        else:self.standby_since=None
        # A short unclassified power spike can be a compressor restart transient.
        if self.active and (mode not in ('Nebenaggregate','Unklar','Standby','Heizstab')):
            self.active = False; self.started = None
        if mode in PUMP:
            if not continuous or old['mode'] != mode or self.segment_start is None:
                self.segment_start = ts
                self.segment_resumed = resumed
        else:
            self.segment_start = None
            self.segment_resumed = False
        return resumed

    def stable_runtime(self, ts):
        return max(0., ts-self.segment_start) if self.segment_start is not None else -1.

    def warning(self, ts, temperature, target):
        """A low estimate is only an indication of demand, never a diagnosis."""
        return bool(self.active and self.started is not None and ts-self.started>=PAUSE_WARNING_SECONDS
                    and temperature is not None and temperature<target-3)

    def values(self, data, now, wp_seconds, known=True):
        stats=data.get('compressor_pauses', {})
        today=stats.get('day') == now.date().isoformat()
        seconds=stats.get('seconds',0.) if today else 0.
        total=wp_seconds+seconds
        return dict(kompressorpause_aktiv=self.active if known else None,
                    kompressorunterbrechungen_tag=stats.get('count',0) if today else 0,
                    kompressorunterbrechungen_gesamt=stats.get('total_count',0),
                    kompressorpause_dauer_tag=round(seconds/60,1),
                    kompressorpause_dauer_gesamt=round(stats.get('total_seconds',0.)/60,1),
                    kompressorpause_aktuell=round(max(0,now.timestamp()-self.started)/60,1) if self.active and self.started is not None else 0.,
                    kompressorpause_letzte=stats.get('last'),
                    kompressor_laufzeitanteil=round(100*wp_seconds/total,1) if total else None)
