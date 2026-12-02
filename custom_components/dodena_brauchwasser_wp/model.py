"""Pure functions: no HA dependencies. Conservative cycle-held-out linear model."""
import math
from datetime import datetime
from statistics import mean

def numeric(value):
    try:
        x=float(value)
        return x if math.isfinite(x) else None
    except (ValueError, TypeError):
        return None

def classify(p, supply, c):
    if supply == 'off': return 'Ausgeschaltet'
    if supply != 'on' or p is None or p < 0: return 'Unbekannt'
    if p <= c['standby']: return 'Standby'
    if p < c['pump_min']: return 'Nebenaggregate'
    if p <= c['pump_max']: return 'Waermepumpe'
    if p < c['heater']: return 'Unklar'
    if p < c['combo']: return 'Heizstab'
    return 'Kombibetrieb'

def bucket(mode):
    return {'Waermepumpe':'waermepumpe','Heizstab':'heizstab','Kombibetrieb':'kombiniert'}.get(mode,'sonstige')

def parse_time(s):
    d=datetime.fromisoformat(s)
    if d.tzinfo is None: raise ValueError('Timezone required')
    return d.timestamp()

def valid(row):
    try:
        return (row['usable'] and row['mode']=='Waermepumpe' and 5 <= row['water'] <= 75 and 0 < row['power'] < 1000 and -10 <= row['room'] <= 50 and row['runtime'] >= 300 and row.get('stable_runtime',row['runtime']) >= 300 and math.isfinite(row['runtime']) and math.isfinite(parse_time(row['time'])))
    except (TypeError, ValueError, KeyError): return False

def fit(rows):
    # Power-only baseline; room limits prevent extrapolation across climates.
    rows=sorted((r for r in rows if valid(r)),key=lambda r:parse_time(r['time']))
    groups=[]
    for r in rows:
        start=parse_time(r['time'])-r['runtime']
        if not groups or abs(start-groups[-1][0])>120: groups.append((start,[]))
        groups[-1][1].append(r)
    if len(rows)<20 or len(groups)<5: return None
    cut=max(3,int(len(groups)*0.7)); train=[r for _,g in groups[:cut] for r in g]; test=[r for _,g in groups[cut:] for r in g]
    if len(train)<12 or len(test)<5: return None
    def regress(data):
        xs=[r['power'] for r in data]; ys=[r['water'] for r in data]; x=mean(xs); y=mean(ys)
        den=sum((v-x)**2 for v in xs)
        if max(xs)-min(xs)<35 or max(ys)-min(ys)<12 or den==0: return None
        b=sum((u-x)*(v-y) for u,v in zip(xs,ys))/den
        return (y-b*x,b) if b>0 else None
    coeff=regress(train)
    if not coeff: return None
    a,b=coeff; errors=[abs(a+b*r['power']-r['water']) for r in test]
    baseline=mean(abs(mean([r['water'] for r in train])-r['water']) for r in test)
    mae=mean(errors)
    if mae>4 or mae>=baseline or max(errors)>8: return None
    # Keep the actual validated training coefficients (no unvalidated refit).
    return dict(a=a,b=b,mae=mae,maximum_error=max(errors),n=len(rows),test=len(test),pmin=min(r['power'] for r in train),pmax=max(r['power'] for r in train),rmin=min(r['room'] for r in train),rmax=max(r['room'] for r in train))

def predict(m,r):
    p=r['power']; room=r.get('room')
    if m.get('extrapolation_guard') and (p<m['pmin'] or p>m['pmax']):
        edge=max(m['pmin'],min(m['pmax'],p)); delta=p-edge
        slope=m.get('slope_after',m.get('b',0)) if 'kink' in m and edge>=m['kink'] else m.get('b',0)+2*m.get('q',0)*(edge-m.get('p_ref',0))
        if m.get('shape'):
            x=(edge-m['p_ref'])/m['shape_span']; k=m['shape_k']
            slope=m['amplitude']*k/m['shape_span']*(math.exp(-k*x) if m['shape']=='exponential' else 1/(1+k*x))
        slope=max(0,min(.5,slope)); tail=15*(-math.expm1(-abs(delta)*slope/15))
        return predict(m,dict(r,power=edge))+math.copysign(tail,delta)
    if m.get('shape'):
        x=max(0.,(p-m['p_ref'])/m['shape_span']); k=m['shape_k']
        return m['a']+m['amplitude']*(-math.expm1(-k*x) if m['shape']=='exponential' else math.log1p(k*x))
    if 'knots' in m:
        ks=m['knots']; ds=m['derivatives']
        if p<=ks[0][0]:return ks[0][1]+ds[0]*(p-ks[0][0])
        if p>=ks[-1][0]:return ks[-1][1]+ds[-1]*(p-ks[-1][0])
        for i,((x,y),(xx,yy)) in enumerate(zip(ks,ks[1:])):
            if x<=p<=xx:
                h=xx-x; t=(p-x)/h
                return (2*t**3-3*t*t+1)*y+(t**3-2*t*t+t)*h*ds[i]+(-2*t**3+3*t*t)*yy+(t**3-t*t)*h*ds[i+1]
    if 'kink' in m:
        ref=m.get('room_ref',0); return m['a']+m['b']*p+(m['slope_after']-m['b'])*max(0,p-m['kink'])+m.get('c',0)*((room if room is not None else ref)-ref)
    ref=m.get('room_ref',0)
    q=m.get('q',0); pref=m.get('p_ref',0)
    # Outside the learned power range continue with the boundary tangent, not an unconstrained parabola.
    x=max(m.get('pmin',p),min(m.get('pmax',p),p)) if q else p
    return m['a']+m['b']*x+q*(x-pref)**2+(m['b']+2*q*(x-pref))*(p-x)+m.get('c',0)*((room if room is not None else ref)-ref)

def estimate(m,p,room,mode,runtime):
    if not m or mode!='Waermepumpe' or p is None or room is None or runtime<300: return None
    if not (m['pmin']<=p<=m['pmax'] and m['rmin']-.5<=room<=m['rmax']+.5): return None
    t=predict(m,dict(power=p,room=room))
    return round(t,1) if 5<=t<=75 else None


def display_estimate(m, rows, p, room, mode, runtime, target, previous=None):
    """Always return a display value and its provenance, never train on estimates."""
    def bounded(t):
        return round(max(5, min(75, t)), 1)
    measured = [r for r in rows if numeric(r.get('water')) is not None and 5 <= float(r['water']) <= 75]
    latest = max(measured, key=lambda r: parse_time(r['time']), default=None)
    strict = estimate(m, p, room, mode, runtime)
    if strict is not None:
        return strict, 'Validiert / im Gültigkeitsbereich'
    if mode == 'Waermepumpe' and p is not None and p >= 0:
        if m and runtime >= 300:
            return bounded(predict(m,dict(power=p,room=room))), 'Unsicher / außerhalb Gültigkeitsbereich'
        candidates = [r for r in measured if valid(r)]
        if len(candidates) >= 2 and runtime >= 300:
            xs = [r['power'] for r in candidates]; ys = [r['water'] for r in candidates]
            x, y = mean(xs), mean(ys)
            den = sum((u-x)**2 for u in xs)
            if max(xs)-min(xs) >= 10 and den > 0:
                b = sum((u-x)*(v-y) for u,v in zip(xs,ys))/den
                if b > 0:
                    return bounded(y+b*(p-x)), 'Vorläufig / nicht validiert'
    if previous is not None and numeric(previous) is not None:
        return bounded(float(previous)), 'Letzte Schätzung / nicht aktuell'
    if latest is not None:
        return bounded(float(latest['water'])), 'Letzte Messung / keine aktuelle Schätzung'
    return bounded(float(target)), 'Sollwert / keine Messdaten'
