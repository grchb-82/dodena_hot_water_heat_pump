"""Read-only plots for experimental sensor models and historical observations."""
from .charts import Chart
from .model import parse_time
from .internal_models import FIELDS
import math

LABELS={'display':'Display','L1':'L1','L2':'L2','L3':'L3'}
COLORS={'display':'#286ba9','L1':'#c15a34','L2':'#31835e','L3':'#8154a5'}


def limits(obs):
    values=[o[f] for o in obs for f in FIELDS if o.get(f) is not None]
    if not values:return -10,90
    lo,hi=min(values),max(values); margin=max(2,(hi-lo)*.15)
    return math.floor(lo-margin),math.ceil(hi+margin)

def heating_chart(models,config):
    fields=models.get('fields',{}); obs=models.get('observations',[])
    obs=[o for o in obs if o.get('mode')=='Waermepumpe' and o.get('power') is not None]
    powers=[p for o in obs for p in (o['power'],*o.get('field_powers',{}).values()) if p is not None and config['pump_min']<=p<=config['pump_max']]
    lo,hi=config['pump_min'],config['pump_max']
    if powers and max(powers)-min(powers)>=10:
        margin=max(10,(max(powers)-min(powers))*.15);lo=max(lo,math.floor(min(powers)-margin));hi=min(hi,math.ceil(max(powers)+margin))
    ylo,yhi=limits(obs)
    c=Chart('DODENA · Interne Aufheizkennlinien','Elektrische Leistung (W)','Temperatur (°C)',lo,hi,ylo,yhi,height=570,y_digits=1 if yhi-ylo<20 else 0)
    c.text(24,52,'Berechnung fehlgeschlagen' if models.get('error') else 'Parallelmodell · nur stabil erfasste WP-Messungen im Fit',14)
    for i,f in enumerate(FIELDS):
        r=fields.get(f,{}).get('heating',{}); m=r.get('model'); color=COLORS[f]
        if m:c.curve(lambda p: m['intercept']+m['slope']*p if m['pmin']<=p<=m['pmax'] else math.nan,color,2)
        fitted={p['time'] for p in r.get('points',[])}
        for o in obs:
            power=o.get('field_powers',{}).get(f,o.get('power'))
            if power is not None and o.get(f) is not None:c.point(power,o[f],color,4,hollow=o['time'] not in fitted)
        c.text(24,480+i*20,f"{LABELS[f]} · {r.get('count',0)} Fitpunkte · {'validiert' if r.get('validated') else 'nicht validiert'}",14,color=color)
    return c.finish()


def cooling_chart(models, relative=False):
    fields=models.get('fields',{}); obs=[o for o in models.get('observations',[]) if o.get('mode')=='Standby']
    first=min((min([parse_time(o['time'])]+[t for t in o.get('field_times',{}).values() if isinstance(t,(int,float)) and math.isfinite(t)]) for o in obs),default=0)
    def offset(o, field=None):
        ts=o.get('field_times',{}).get(field,parse_time(o['time'])) if field else parse_time(o['time'])
        if not isinstance(ts,(int,float)) or not math.isfinite(ts):ts=parse_time(o['time'])
        origin=first
        if relative:
            try:origin=float(o.get('session'))
            except (TypeError,ValueError):origin=min(parse_time(x['time']) for x in obs if x.get('session')==o.get('session')) if o.get('session') else ts
            if not math.isfinite(origin) or origin>parse_time(o['time']):origin=parse_time(o['time'])
        return max(0,(ts-origin)/3600)
    duration=max((offset(o,f) for o in obs for f in FIELDS),default=0)
    ylo,yhi=limits(obs)
    c=Chart('DODENA · Interne Abkühlung','Stunden seit Sitzungsbeginn (sonst erste Messung)' if relative else 'Stunden seit erster dargestellter Messung','Temperatur (°C)',0,max(1,duration),ylo,yhi,height=590,x_digits=1 if duration<10 else 0,y_digits=1 if yhi-ylo<20 else 0)
    c.text(24,52,'Berechnung fehlgeschlagen' if models.get('error') else 'Rohpunkte · durchgezogen: Lernintervall · gestrichelt: Modell',14)
    by_time={o['time']:o for o in obs}
    for i,f in enumerate(FIELDS):
        r=fields.get(f,{}).get('cooling',{}); color=COLORS[f]
        for interval in r.get('intervals',[]):
            a,b=by_time.get(interval['start']),by_time.get(interval['end'])
            if a and b and a.get(f) is not None and b.get(f) is not None:
                begin=offset(a,f); end=offset(b,f)
                c.line(c.x(begin),c.y(a[f]),c.x(end),c.y(b[f]),color,2)
                decay=r.get('decay_per_hour')
                if decay is not None:
                    room=interval['room']; prev=(begin,a[f])
                    for j in range(1,21):
                        h=(end-begin)*j/20; predicted=room+(a[f]-room)*math.exp(-decay*h)
                        c.line(c.x(prev[0]),c.y(prev[1]),c.x(begin+h),c.y(predicted),color,1.5,True);prev=(begin+h,predicted)
        for o in obs:
            if o.get(f) is not None:c.point(offset(o,f),o[f],color,4,hollow=f not in o.get('stable_fields',[]))
        rate=r.get('rate_k_h'); desc=f'{rate:.2f} K/h' if rate is not None else 'keine Lernrate'
        c.text(24,480+i*20,f"{LABELS[f]} · {r.get('count',0)} Intervalle · {desc} · {'validiert' if r.get('validated') else 'nicht validiert'}",14,color=color)
    return c.finish()
