"""Small-data monotone models with robust loss and guarded extrapolation."""
from statistics import mean, median
from functools import lru_cache
import copy
import json
import math
from .coverage import balanced_weights,sparse_floors,fit_points,balanced_error,band_errors,room_data_ok

def _solve(a,b):
    n=len(b); m=[list(x)+[y] for x,y in zip(a,b)]
    for i in range(n):
        k=max(range(i,n),key=lambda j:abs(m[j][i]))
        if abs(m[k][i])<1e-10:return None
        m[i],m[k]=m[k],m[i]; d=m[i][i];m[i]=[v/d for v in m[i]]
        for j in range(n):
            if i!=j:
                d=m[j][i];m[j]=[x-d*y for x,y in zip(m[j],m[i])]
    return [r[-1] for r in m]

def robust_fit(features,ys,base_weights=None,floors=None,return_weights=False):
    base_weights=base_weights or [1.]*len(ys)
    weights=list(base_weights); floors=floors or [0.]*len(ys); n=len(features[0]); coef=None
    for _ in range(5):
        used=list(weights)
        coef=_solve([[sum(w*f[i]*f[j] for w,f in zip(weights,features)) for j in range(n)] for i in range(n)], [sum(w*f[i]*y for w,f,y in zip(weights,features,ys)) for i in range(n)])
        if coef is None:return None
        errors=[abs(y-sum(c*v for c,v in zip(coef,f))) for f,y in zip(features,ys)]
        scale=max(2.,1.5*median(errors)); weights=[w*max(f,min(1.,scale/max(e,1e-9))) for w,e,f in zip(base_weights,errors,floors)]
    return (coef,used) if return_weights else coef

def measurement_weight(r):
    if 'reference_weight' in r:return r['reference_weight']
    return .5 if 60<=r.get('stable_runtime',r.get('runtime',300))<300 else 1.

def fit_curve(rows,kind='quadratic',room=False):
    if len(rows)<4:return None
    lo=min(r['power'] for r in rows); hi=max(r['power'] for r in rows); span=hi-lo
    if span<20 or len({round(r['power']/3) for r in rows})<4:return None
    rr=mean(r['room'] for r in rows)
    if room and not room_data_ok(rows):return None
    ys=[r['water'] for r in rows]; xs=[(r['power']-lo)/span for r in rows]
    best=None
    base=[measurement_weight(r) for r in rows]; ws=balanced_weights(rows,measurement_weight); floors=sparse_floors(rows)
    # Concave quadratic parameterized by endpoint slopes. Include constrained boundary fits.
    candidates=[None] if kind=='quadratic' else [k for k in sorted(set(xs)) if .18<=k<=.82 and sum(x<k for x in xs)>=2 and sum(x>=k for x in xs)>=2]
    if len(candidates)>12:candidates=[candidates[round(i*(len(candidates)-1)/11)] for i in range(12)]
    for k in candidates:
        bases=[[1,x,x*x] if k is None else [1,x,max(0,x-k)] for x in xs]
        if room:bases=[f+[(r['room']-rr)/5] for f,r in zip(bases,rows)]
        alternatives=[(bases,False)]
        if k is None:alternatives.append(([[1,x-.5*x*x]+(f[3:] if room else []) for x,f in zip(xs,bases)],True))
        for features,boundary in alternatives:
            result=robust_fit(features,ys,ws,floors,True)
            if result is None:continue
            co,actual=result
            a=co[0]; b=co[1]/span; c=co[-1]/5 if room else 0
            q=(-.5*co[1] if boundary else co[2])/span**2 if k is None else 0
            after=b+co[2]/span if k is not None else b+2*q*span
            if not (0<=after<=b<=3 and b>0 and abs(c)<=5):continue
            m=dict(a=a-b*lo,b=b,q=q,p_ref=lo,c=c,room_ref=rr,pmin=lo,pmax=hi,rmin=min(r['room'] for r in rows),rmax=max(r['room'] for r in rows))
            if k is not None:m.update(kink=lo+k*span,slope_after=after)
            from .model import predict
            errs=[abs(predict(m,r)-r['water']) for r in rows]
            score=balanced_error([r for r in rows if 'reference_weight' not in r],[e for r,e in zip(rows,errs) if 'reference_weight' not in r])
            m['fit_point_weights']=fit_points(rows,base,ws,actual)
            if best is None or score<best[0]:best=(score,m)
    return best[1] if best else None

def fit_shape(rows,kind):
    if len(rows)<5:return None
    lo=min(r['power'] for r in rows); hi=max(r['power'] for r in rows); span=hi-lo
    if span<20 or len({round(r['power']/3) for r in rows})<4:return None
    base=[measurement_weight(r) for r in rows]; ws=balanced_weights(rows,measurement_weight); floors=sparse_floors(rows)
    xs=[(r['power']-lo)/span for r in rows]; ys=[r['water'] for r in rows]
    best=None
    for k in (0.5,1.,2.,4.,6.,8.,12.,16.):
        features=[[1.,-math.expm1(-k*x) if kind=='exponential' else math.log1p(k*x)] for x in xs]
        result=robust_fit(features,ys,ws,floors,True)
        if result is None:continue
        co,actual=result; slope=co[1]*k/span
        if not 0<slope<=3 or not 5<=co[0]<=75:continue
        m=dict(shape=kind,a=co[0],amplitude=co[1],shape_k=k,shape_span=span,p_ref=lo,b=slope,pmin=lo,pmax=hi,rmin=min(r['room'] for r in rows),rmax=max(r['room'] for r in rows),extrapolation_guard=True)
        from .model import predict
        if not 5<=predict(m,dict(power=hi,room=None))<=75:continue
        real=[r for r in rows if 'reference_weight' not in r]
        score=balanced_error(real,[abs(predict(m,r)-r['water']) for r in real])
        m['fit_point_weights']=fit_points(rows,base,ws,actual)
        if best is None or score<best[0]:best=score,m
    return best[1] if best else None

def early_details(rows,linear,automatic=()):
    return copy.deepcopy(_cached_choice(json.dumps([dict(time=r.get('time'),power=r['power'],water=r['water'],room=r['room'],runtime=r.get('runtime',300),stable_runtime=r.get('stable_runtime',r.get('runtime',300))) for r in rows],sort_keys=True),json.dumps(linear,sort_keys=True),json.dumps(list(automatic),sort_keys=True)))

def choose_early(rows,linear):
    return early_details(rows,linear)[0]

@lru_cache(maxsize=32)
def _cached_choice(rows_json,linear_json,automatic_json):
    return _choose_early(json.loads(rows_json),json.loads(linear_json),json.loads(automatic_json))

def _choose_early(rows,linear,automatic=()):
    """Leave-one-out comparison, not independent validation; penalize complexity."""
    if len(rows)<5:return linear,[]
    from .model import predict
    from .learning import regression
    from .reference_weights import fit_metadata
    extra=[dict(r,reference_weight=r['weight']) for r in automatic if r.get('room') is not None]
    def baseline(data):
        m=regression(data+extra)
        if m is None:return None
        fitted=data+extra
        m.update(pmin=min(r['power'] for r in fitted),pmax=max(r['power'] for r in fitted),extrapolation_guard=True)
        return m
    def score(fn):
        errors=[]
        for i,r in enumerate(rows):
            m=fn(rows[:i]+rows[i+1:])
            if m is None:continue
            m['extrapolation_guard']=True
            errors.append(abs(predict(m,r)-r['water']))
        return balanced_error(rows,errors) if len(errors)==len(rows) else math.inf
    # Small samples can have only one observation at the cold end. An
    # independent holdout is not meaningful there: use penalized robust
    # fitting error and leave the model explicitly unvalidated.
    small=len(rows)<8
    def fit_error(m):return balanced_error(rows,[abs(predict(m,r)-r['water']) for r in rows])
    base=fit_error(linear) if small else score(baseline)
    best=(base,linear)
    reports=[]
    def report(m,error):
        return dict(type=m['type'],mae=round(mean(abs(predict(m,r)-r['water']) for r in rows),3),comparison_error=round(error,3) if math.isfinite(error) else None,comparison='Temperaturbereichsgewichtete Anpassung' if small else 'Temperaturbereichsgewichtetes Leave-one-out',band_errors=band_errors(rows,[abs(predict(m,r)-r['water']) for r in rows]),provisional=True,model=m)
    reports.append({**report(linear,base),'complexity_penalty':0.,'selection_score':round(base,3) if math.isfinite(base) else None})
    for kind,room,name in [('quadratic',False,'Vorläufig quadratisch'),('piecewise',False,'Vorläufig mit Knickpunkt'),('quadratic',True,'Vorläufig quadratisch mit Raumtemperatur'),('exponential',False,'Vorläufig asymptotisch'),('logarithmic',False,'Vorläufig logarithmisch')]:
        # Inferred points aid the final fit, but never count as held-out observations.
        fn=lambda data:fit_shape(data+extra,kind) if kind in ('exponential','logarithmic') else fit_curve(data+extra,kind,room)
        m=fn(rows)
        if m is None:continue
        error=fit_error(m) if small else score(fn)
        penalty=1.0 if small else .6
        if kind in ('piecewise','exponential','logarithmic'):penalty+=.3
        m['type']=name; m['extrapolation_guard']=True
        m.update(fit_metadata(sum(measurement_weight(r) for r in rows),[r for r in automatic if r.get('room') is not None]))
        reports.append({**report(m,error),'complexity_penalty':penalty,'selection_score':round(error+penalty,3) if math.isfinite(error) else None})
        if math.isfinite(base) and math.isfinite(error) and error+penalty<best[0]:best=(error+penalty,m)
    for candidate in reports:candidate['selected']=candidate['type']==best[1]['type']
    return best[1],reports
