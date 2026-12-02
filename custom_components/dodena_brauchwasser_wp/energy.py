"""Local calendar buckets, measured counter deltas and estimated mode energy."""
from datetime import timedelta
from .const import PERIODS, MODES
from .model import bucket

def keys(now):
    iso=now.isocalendar()
    return (now.date().isoformat(),f'{iso.year}-W{iso.week:02}',now.strftime('%Y-%m'),now.strftime('%Y'))

def init_stats(data,now):
    periods=data.setdefault('periods',{})
    for period,key in zip(PERIODS,keys(now)):
        if periods.get(period,{}).get('key')!=key:
            periods[period]={'key':key,'total':0.,**dict.fromkeys(MODES,0.),'wp_seconds':0.,'heater_seconds':0.,'heat_seconds':0.,'cycles':0}
    data.setdefault('lifetime',dict.fromkeys(MODES,0.))

def advance(data,previous,current,now):
    init_stats(data,now)
    if previous is None: return
    dt=current['ts']-previous['ts']
    if dt<=0: return
    # Counter can recover elapsed consumption, but do not assign across calendar boundaries.
    old,new=previous['energy'],current['energy']
    delta=new-old if old is not None and new is not None and new>=old else 0.
    for period,key in zip(PERIODS,keys(now)):
        if previous['keys'][PERIODS.index(period)]==key or dt<=90:
            data['periods'][period]['total']+=delta
    # No extrapolation across gaps, restart or invalid states.
    mode=previous['mode']; p=previous['power']
    if dt<=90 and mode not in ('Unbekannt','Ausgeschaltet') and p is not None:
        amount=p*dt/3600000; b=bucket(mode); data['lifetime'][b]+=amount
        from .heat_sources import split
        wp,he=previous.get('wp_power'),previous.get('heater_power')
        if wp is None or he is None:wp,he=split(p,mode)
        parts=data.setdefault('source_energy',{'wp':0.,'heater':0.})
        wp=wp or 0.; he=he or 0.
        parts['wp']+=wp*dt/3600000; parts['heater']+=he*dt/3600000
        for i,period in enumerate(PERIODS):
            # Boundary sample is assigned to the new period (<=90 s approximation).
            s=data['periods'][period]; s[b]+=amount
            s['source_wp']=s.get('source_wp',0.)+wp*dt/3600000; s['source_heater']=s.get('source_heater',0.)+he*dt/3600000
            if mode in ('Waermepumpe','Kombibetrieb'): s['wp_seconds']+=dt
            if mode in ('Heizstab','Kombibetrieb'): s['heater_seconds']+=dt
            if mode in ('Waermepumpe','Heizstab','Kombibetrieb'): s['heat_seconds']+=dt
    heat=('Waermepumpe','Heizstab','Kombibetrieb')
    if not current.get('compressor_resumed') and current['mode'] in heat and previous['mode'] in ('Standby','Nebenaggregate','Ausgeschaltet'):
        for s in data['periods'].values(): s['cycles']+=1
