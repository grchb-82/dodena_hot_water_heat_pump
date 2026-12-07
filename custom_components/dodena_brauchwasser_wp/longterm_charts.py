"""Local SVG overview; never invent observations between samples."""
from datetime import datetime, timezone
from .charts import Chart, T, B
from .model import numeric, predict
from .internal_models import value, real
from .model_comparison import timestamp
from .reserve_model import PROBES
from .reference_comparison import VARIANTS

RANGES={'24 h':1,'7 Tage':7,'30 Tage':30,'90 Tage':90}
COLORS={'display':'#286ba9','L1':'#c15a34','L2':'#31835e','L3':'#8154a5'}
REF_COLORS=('#286ba9','#d08c35','#31835e')
HEAT=('Waermepumpe','Heizstab','Kombibetrieb')


def reference_chart(report,rows,config,room):
    report=report or {}; variants=report.get('variants',{});room=room if room is not None else 13.
    powers=[r['power'] for r in rows if r.get('mode')=='Waermepumpe' and numeric(r.get('power')) is not None]
    lo,hi=config['pump_min'],config['pump_max']
    if len(powers)>1 and max(powers)-min(powers)>=15:
        lo=max(lo,min(powers)-10);hi=min(hi,max(powers)+10)
    if hi<=lo:lo,hi=config['pump_min'],config['pump_max']
    c=Chart('DODENA · Referenzvergleich','Elektrische Leistung (W)','Temperatur (°C)',lo,hi,0,75,height=580)
    c.text(24,52,f'Experimentelle Fits · Raum {room:.1f} °C · unabhängige Zyklusvorhersagen separat',13)
    score=report.get('validation',{}).get('errors',{})
    for i,(k,color,label) in enumerate(zip(VARIANTS,REF_COLORS,('A · volle Referenzen','B · reduzierte Referenzen','C · nur reale Messungen'))):
        info=variants.get(k,{})
        m=info.get('model')
        if m:c.curve(lambda p: max(5,min(config['wp_limit'],predict(m,{'power':p,'room':room}))),color,2,inside=(m['pmin'],m['pmax']))
        val=score.get(k,{});mae=val.get('mae');fit=info.get('fit_mae');weight=(m or {}).get('fit_reference_weight')
        c.text(24,478+i*24,label+' · '+(f'Fit-MAE {fit:.2f} K · Ref.-Gewicht {weight:.2f}' if fit is not None and weight is not None else 'kein Fit')+(f' · Prognose-MAE {mae:.2f} K (n={val["count"]})' if mae is not None else ' · keine unabhängige Prognose'),13,color=color)
    for r in rows:
        if r.get('mode')=='Waermepumpe' and real(r):
            p,t=numeric(r.get('power')),numeric(r.get('water'))
            if p is not None and t is not None:c.point(p,t,'#626b74',3,hollow=not r.get('usable'))
    return c.finish()


def time_chart(title,label,now,period,ylo,yhi,height=550,local_tz=None):
    lo=now-RANGES.get(period,7)*86400
    # UTC timestamps are stored; display in HA's configured local timezone.
    def fmt(x):return datetime.fromtimestamp(x,local_tz or timezone.utc).strftime('%d.%m. %H:%M' if period=='24 h' else '%d.%m.')
    return Chart(title,'Zeit (lokal)' if local_tz else 'Zeit (UTC)',label,lo,now,ylo,yhi,height=height,x_formatter=fmt)


def timeline(rows,telemetry,now,period,profile,local_tz=None):
    c=time_chart('DODENA · Langzeit-Kalibrierung','Temperatur (°C)',now,period,0,80,560,local_tz)
    lo=c.xlo; events=[r for r in telemetry.get('events',[]) if r.get('profile')==profile and r.get('ts',0)<=now]
    events.sort(key=lambda x:x['ts']); begin=None; mode=None
    # Use only event intervals after observation start, close on a known gap.
    # Never shade across an HA restart or an unobserved interruption.
    def shade(start,end,kind):
        if kind not in HEAT or end<=lo or start>=now:return
        x1=c.x(max(lo,start));x2=c.x(min(now,end))
        if x2>x1:c.parts.append(f'<rect x="{x1:.2f}" y="{T}" width="{x2-x1:.2f}" height="{B-T}" fill="#f2a64a" opacity=".14"/>')
    for event in events:
        ts=event['ts'];key=event.get('event');detail=event.get('detail') or {}
        if key in ('ha_restart','observation_gap'):
            if begin is not None:
                end=numeric(detail.get('last_observed_ts'))
                if key=='observation_gap':end=ts-(numeric(detail.get('seconds')) or 0.)
                if end is not None and begin<=end<=ts:shade(begin,end,mode)
            begin=None;mode=None
            if lo<=ts<=now:c.line(c.x(ts),T,c.x(ts),B,'#9b4eac',1.8,True)
        elif key in ('observation_start','mode_change'):
            if begin is not None:shade(begin,ts,mode)
            begin=ts;mode=event.get('mode')
    if begin is not None:
        # The current observation is the boundary, not a future prediction.
        last=numeric(telemetry.get('last_observed_ts'))
        if last is not None and last>=begin:shade(begin,min(now,last),mode)
    for sample in telemetry.get('samples',[]):
        ts=numeric(sample.get('ts')); temp=numeric(sample.get('estimate'))
        if sample.get('profile')==profile and ts is not None and temp is not None:c.point(ts,temp,'#9ba6b3',1.8)
    for r in rows:
        ts=timestamp(r)
        if ts is None or not lo<=ts<=now or not real(r):continue
        for k,color in COLORS.items():
            v=value(r,k)
            if v is not None:c.point(ts,v,color,4,hollow=r.get('no_draw') is not True)
    c.text(24,52,'Rohmessungen · orange: beobachtete Heizphase · violett: Neustart/Lücke · grau: Modellschätzung',12)
    for i,(field,color) in enumerate(COLORS.items()):c.text(24+i*175,485,field,14,color=color)
    c.text(24,514,'Gefüllter Punkt: Entnahmefreiheit bestätigt; offener Punkt: nicht bestätigt.',13)
    c.text(24,538,'Keine Verbindung über unbeobachtete Zeitabschnitte; keine erfundenen Verlaufsdaten.',13)
    return c.finish()


def rates_chart(models,rows,telemetry,now,period,profile,local_tz=None):
    records=[]
    for field in COLORS:
        for interval in models.get('fields',{}).get(field,{}).get('cooling',{}).get('intervals',[]):
            ts=timestamp({'time':interval.get('end')});rate=numeric(interval.get('rate_k_h'))
            if ts is not None and rate is not None:records.append((ts,field,rate,False))
    for e in telemetry.get('events',[]):
        if e.get('event')=='cooling_model_rates' and e.get('profile')==profile:
            for k,v in (e.get('detail') or {}).items():
                rate=numeric(v.get('rate_k_h'))
                if k in COLORS and rate is not None:records.append((e['ts'],k,rate,True))
    lo=now-RANGES.get(period,7)*86400;visible=[r for r in records if lo<=r[0]<=now]
    ymax=max(1.,max((r[2] for r in visible),default=1.)*1.12)
    c=time_chart('DODENA · Abkühlraten im Zeitverlauf','Lokale Rate (K/h)',now,period,0,ymax,550,local_tz)
    c.text(24,52,'Einzelintervalle (offen) und tatsächlich aufgezeichnete Modellstände (gefüllt)',13)
    for ts,field,rate,learned in visible:c.point(ts,rate,COLORS[field],4,hollow=not learned)
    for i,(k,color) in enumerate(COLORS.items()):c.text(24+i*175,486,k,14,color=color)
    c.text(24,518,'Lokale Fühlerabkühlung ist nicht gleich Wärmeverlust des gesamten Speichers.',13)
    return c.finish()


def stratification_chart(rows,now,period,local_tz=None):
    """Show actual probe pairs, distinguishing verified co-observation."""
    from .internal_models import coherent
    from statistics import median
    lo=now-RANGES.get(period,7)*86400;points=[];groups={}
    for r in rows:
        ts=timestamp(r)
        if ts is None or not lo<=ts<=now or not real(r):continue
        for label,a,b,color in (('L1−L2','L1','L2','#31835e'),('L3−Display','L3','display','#8154a5')):
            x,y=value(r,a),value(r,b)
            if x is None or y is None:continue
            stable=coherent(r,(a,b));points.append((ts,x-y,color,stable))
            room=numeric(r.get('room'))
            if stable and room is not None:
                key=(label,r.get('mode'),int(room//2)*2)
                groups.setdefault(key,[]).append(x-y)
    limit=max(5.,max((abs(p[1]) for p in points),default=5.)*1.1)
    c=time_chart('DODENA · Temperaturschichtung','Temperaturdifferenz (K)',now,period,-limit,limit,580,local_tz)
    for ts,delta,color,stable in points:c.point(ts,delta,color,4,hollow=not stable)
    c.text(24,52,'Gefüllt: zeitlich stabile Paare · offen: Rohwerte mit ungesicherter Gleichzeitigkeit',13)
    c.text(24,477,'L1−L2',14,color='#31835e');c.text(190,477,'L3−Display',14,color='#8154a5')
    c.text(24,503,'Raumtemperaturgruppen (2 K), nur stabile Paare; kein kausaler Nachweis:',12)
    ranked=sorted(groups.items(),key=lambda g:(-len(g[1]),str(g[0])))[:3]
    for i,((label,mode,room),vals) in enumerate(ranked):c.text(24,525+i*18,f'{label} · {mode} · {room}–{room+2} °C: Median {median(vals):.1f} K (n={len(vals)})',12)
    if not ranked:c.text(24,525,'Noch keine geeigneten Paare.',12)
    return c.finish()
