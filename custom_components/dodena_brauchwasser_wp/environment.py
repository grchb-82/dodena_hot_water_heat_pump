"""Room measurements are proxies, never actual inlet measurements."""

def proxy(s):
    return s.get('room')

def sample(data,old,new,config,paused):
    stats=data.setdefault('environment_stats',{'cold_seconds':0.,'outside_seconds':0.,'pauses':[]})
    stats.setdefault('primary_room_only_since',new['ts'])
    air=proxy(new)
    new['air_proxy']=air
    bands=stats.setdefault('compressor_air_bands',{})
    def band(value):
        if value is None:return 'unknown'
        if value<config['air_min']:return 'below_min'
        if value>config['air_max']:return 'above_max'
        if value<config.get('air_warning',12):return 'cool'
        return 'normal'
    def bucket(value):return bands.setdefault(band(value),{'seconds':0.,'pauses':0})
    if old:
        dt=new['ts']-old['ts']; a=old.get('air_proxy',old.get('room'))
        if 0<dt<=90 and a is not None and old['mode'] in ('Waermepumpe','Kombibetrieb','Heizstab','Nebenaggregate'):
            if a<config.get('air_warning',12):stats['cold_seconds']+=dt
            if not config['air_min']<=a<=config['air_max']:stats['outside_seconds']+=dt
        if 0<dt<=90 and old['mode'] in ('Waermepumpe','Kombibetrieb'):
            bucket(a)['seconds']+=dt
        if paused and not old.get('compressor_pause'):
            bucket(a)['pauses']+=1
            stats['pauses'].append({k:new.get(k) for k in ('ts','room','humidity','power')});del stats['pauses'][:-500]
    return air

def values(data,s,c):
    air=s.get('air_proxy',s.get('room')); stats=data.get('environment_stats',{})
    return dict(luftfeuchtigkeit=s.get('humidity'),luftindikator=air,umgebung_status='Unbekannt' if air is None else 'Außerhalb WP-Bereich (Näherung)' if not c['air_min']<=air<=c['air_max'] else 'Vorwarnung (Näherung)' if air<c.get('air_warning',12) else 'Im Bereich (Näherung)',umgebung_kalt_h=round(stats.get('cold_seconds',0)/3600,2),umgebung_ausserhalb_h=round(stats.get('outside_seconds',0)/3600,2))


def warning_flags(s,c):
    air=s.get('air_proxy',proxy(s)); room=s.get('room')
    if air is None and room is None:return None,None
    critical=bool((air is not None and not c['air_min']<=air<=c['air_max']) or (room is not None and room<c['cold']))
    cool=not critical and bool((air is not None and air<c.get('air_warning',12)) or (room is not None and room<c['cool']))
    return critical,cool


def comparison(data):
    stats=data.get('environment_stats',{}); pauses=stats.get('pauses',[])
    result={'sampled_pauses':len(pauses),'note':'Descriptive association, room temperature is a proxy; historical totals may include the retired upper sensor.', 'primary_room_only_since':stats.get('primary_room_only_since')}
    for key in ('room','humidity'):
        readings=[p[key] for p in pauses if p.get(key) is not None]
        result['mean_'+key+'_at_pause']=round(sum(readings)/len(readings),2) if readings else None
    result['bands']={key:{'compressor_hours':round(v['seconds']/3600,3),'pauses':v['pauses'],'pauses_per_hour':round(v['pauses']*3600/v['seconds'],3) if v['seconds']>=3600 else None} for key,v in stats.get('compressor_air_bands',{}).items()}
    return result
