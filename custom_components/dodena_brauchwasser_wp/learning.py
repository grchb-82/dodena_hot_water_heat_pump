"""Deterministic candidate selection on chronological, complete held-out heating cycles."""
from statistics import mean
from .model import valid, parse_time, predict
from .curve_fit import fit_curve, fit_shape, early_details, measurement_weight
from .coverage import balanced_weights,fit_points,room_data_ok,temperature_coverage,band_errors,balanced_error
from .reference_weights import weighted_references, fit_metadata


def solve(a,b):
    n=len(b); mat=[list(row)+[v] for row,v in zip(a,b)]
    for i in range(n):
        pivot=max(range(i,n),key=lambda j:abs(mat[j][i]))
        if abs(mat[pivot][i])<1e-8:return None
        mat[i],mat[pivot]=mat[pivot],mat[i]; v=mat[i][i]; mat[i]=[x/v for x in mat[i]]
        for j in range(n):
            if j!=i:
                v=mat[j][i]; mat[j]=[x-v*y for x,y in zip(mat[j],mat[i])]
    return [r[-1] for r in mat]


def regression(rows,quad=False,multiple=False):
    x=mean(r['power'] for r in rows); z=mean(r['room'] for r in rows)
    if multiple and not room_data_ok(rows):return None
    features=[]
    for r in rows:
        p=(r['power']-x)/50
        f=[1,p]+([p*p] if quad else [])+([(r['room']-z)/5] if multiple else [])
        features.append(f)
    weights=balanced_weights(rows,measurement_weight)
    n=len(features[0]); coef=solve([[sum(w*f[i]*f[j] for w,f in zip(weights,features)) for j in range(n)] for i in range(n)],[sum(w*f[i]*r['water'] for w,f,r in zip(weights,features,rows)) for i in range(n)])
    if coef is None:return None
    b=coef[1]/50; q=coef[2]/2500 if quad else 0; c=coef[-1]/5 if multiple else 0
    lo=min(r['power'] for r in rows); hi=max(r['power'] for r in rows)
    if min(b+2*q*(lo-x),b+2*q*(hi-x))<=0 or max(b+2*q*(lo-x),b+2*q*(hi-x))>2 or abs(c)>10:return None
    return dict(a=coef[0]-b*x,b=b,q=q,p_ref=x,c=c,room_ref=z,fit_point_weights=fit_points(rows,[measurement_weight(r) for r in rows],weights))


def spline(rows):
    """Monotone cubic Hermite interpolation with harmonic interior slopes."""
    ordered=sorted(rows,key=lambda r:r['power']); n=len(ordered)
    knots=[]; metadata=[]
    for i in range(5):
        group=ordered[i*n//5:(i+1)*n//5]
        if not group:return None
        ws=balanced_weights(group,measurement_weight); total=sum(ws)
        knots.append([sum(w*r['power'] for w,r in zip(ws,group))/total,sum(w*r['water'] for w,r in zip(ws,group))/total])
        metadata.extend(dict(r,knot=i+1) for r in fit_points(group,[measurement_weight(r) for r in group],ws,[w/total for w in ws]))
    if any(b[0]-a[0]<5 or b[1]<=a[1] for a,b in zip(knots,knots[1:])):return None
    slopes=[(b[1]-a[1])/(b[0]-a[0]) for a,b in zip(knots,knots[1:])]
    if max(slopes)>2:return None
    deriv=[slopes[0]]+[2*a*b/(a+b) for a,b in zip(slopes,slopes[1:])]+[slopes[-1]]
    return dict(knots=knots,derivatives=deriv,fit_point_weights=metadata,fit_weight_unit='within_knot_fraction')


def train_report(rows,previous=None,references=(),target=None):
    rows=sorted((r for r in rows if valid(r)),key=lambda r:parse_time(r['time'])); groups=[]
    for r in rows:
        start=parse_time(r['time'])-r['runtime']
        if not groups or abs(start-groups[-1][0])>120:groups.append((start,[]))
        groups[-1][1].append(r)
    if len(rows)<20 or len(groups)<5:return previous,[]
    cut=max(3,int(len(groups)*.7)); tr=[r for _,g in groups[:cut] for r in g]; te=[r for _,g in groups[cut:] for r in g]
    if len(tr)<12 or len(te)<5:return previous,[]
    if target is not None and (not temperature_coverage(tr,target)['complete'] or not temperature_coverage(te,target,1)['complete']):return previous,[]
    pmin=min(r['power'] for r in tr);pmax=max(r['power'] for r in tr)
    if target is not None and not temperature_coverage([r for r in te if pmin<=r['power']<=pmax],target,1)['complete']:return previous,[]
    if pmax-pmin<35 or max(r['water'] for r in tr)-min(r['water'] for r in tr)<12:return previous,[]
    baseline=mean(abs(mean(r['water'] for r in tr)-r['water']) for r in te)
    mean_test=mean(r['water'] for r in te); total=sum((r['water']-mean_test)**2 for r in te)
    common=dict(pmin=pmin,pmax=pmax,rmin=min(r['room'] for r in tr),rmax=max(r['room'] for r in tr),n=len(rows),test=len(te),trained_until=max(parse_time(r['time']) for r in tr),validated_until=max(parse_time(r['time']) for r in te))
    cutoff=min(parse_time(r['time'])-r['runtime'] for r in te)
    automatic=weighted_references([r for r in references if isinstance(r.get('confirmed_at',r.get('ts')),(int,float)) and r.get('confirmed_at',r.get('ts'))<cutoff],len(tr))
    training=tr+[dict(r,reference_weight=r['weight']) for r in automatic if r.get('room') is not None]
    candidates=[('Linear',regression(training),0)]
    if len(tr)>=5:
        candidates.append(('Quadratisch',regression(training,True),1))
        candidates.append(('Quadratisch abflachend',fit_curve(training),1))
        candidates.append(('Abschnittsweise linear',fit_curve(training,'piecewise'),2))
        candidates.append(('Asymptotisch',fit_shape(training,'exponential'),2))
        candidates.append(('Logarithmisch',fit_shape(training,'logarithmic'),2))
    if len(rows)>=20:candidates.append(('Linear mit Raumtemperatur',regression(training,multiple=True),1))
    if len(rows)>=40 and len(tr)>=25:
        candidates.append(('Quadratisch mit Raumtemperatur',regression(training,True,True),2))
        candidates.append(('Quadratisch abflachend mit Raumtemperatur',fit_curve(training,'quadratic',True),2))
    if len(rows)>=50 and len(tr)>=30:candidates.append(('Monotoner Spline',spline(tr),3))
    reports=[]; accepted=[]
    for name,m,complexity in candidates:
        if m is None:continue
        fit_data=tr if name=='Monotoner Spline' else training
        m.update(common,type=name,fit_pmin=min(r['power'] for r in fit_data),fit_pmax=max(r['power'] for r in fit_data))
        m.update(fit_metadata(len(tr),[] if name=='Monotoner Spline' else [r for r in automatic if r.get('room') is not None]))
        if 'knots' in m:m.update(pmin=m['knots'][0][0],pmax=m['knots'][-1][0],fit_pmin=m['knots'][0][0],fit_pmax=m['knots'][-1][0])
        errs=[abs(predict(m,r)-r['water']) for r in te]; mae=mean(errs)
        # Never validate on an assumed automatic endpoint.
        by_band=band_errors(te,errs)
        ok=mae<=4 and mae<baseline and max(errs)<=8 and all(v['mae']<=4 for v in by_band.values()) and (target is None or temperature_coverage([r for r in te if m['pmin']<=r['power']<=m['pmax']],target,1)['complete'])
        m.update(validation_band_errors=by_band,validation_coverage=temperature_coverage([r for r in te if m['pmin']<=r['power']<=m['pmax']],target,1) if target is not None else None,mae=mae,maximum_error=max(errs),r2=1-sum(e*e for e in errs)/total if total else None)
        score=balanced_error(te,errs)+.08*complexity
        reports.append(dict(type=name,mae=round(mae,3),maximum_error=round(max(errs),3),r2=m['r2'],accepted=ok,band_errors=by_band,selection_score=round(score,3),complexity_penalty=.08*complexity,model=m))
        if ok:accepted.append((score,m))
    best=min(accepted,key=lambda v:v[0],default=(0,None))[1]
    for candidate in reports:candidate['best_candidate']=best is not None and candidate['type']==best['type']
    if previous:
        # Keep the existing model unless a genuinely later holdout supports replacing it.
        cutoff=previous.get('validated_until',previous.get('trained_until',float('inf')))
        fresh=[r for r in te if parse_time(r['time'])>cutoff]
        if best and len(fresh)>=5 and len({round((parse_time(r['time'])-r['runtime'])/120) for r in fresh})>=2:
            new=mean(abs(predict(best,r)-r['water']) for r in fresh); old=mean(abs(predict(previous,r)-r['water']) for r in fresh)
            if (new+.05<old or not previous.get('validation_band_errors') and new<=old+.05) and new<=4 and max(abs(predict(best,r)-r['water']) for r in fresh)<=8:return best,reports
        return previous,reports
    return best,reports


def train(rows,previous=None):return train_report(rows,previous)[0]


def early_valid(r):
    """Early stable readings can guide provisional fits, but not validated models."""
    return bool(valid(r) or (r.get('usable') and r.get('mode')=='Waermepumpe' and isinstance(r.get('runtime'),(int,float)) and r['runtime']>=60 and r.get('stable_runtime',r['runtime'])>=60 and isinstance(r.get('power'),(int,float)) and 100<=r['power']<=400 and isinstance(r.get('room'),(int,float)) and -10<=r['room']<=50 and 5<=r['water']<=75))

def provisional_details(rows,refs,target,reference_scale=1.):
    """Fit a provisional line to stable manual points and weak plausible heat-end references."""
    eligible=[r for r in rows if early_valid(r)]
    from .coverage import band
    stable=[]; keys=sorted({band(r['water']) for r in eligible}); per_band=max(3,24//max(1,len(keys)))
    for key in keys:
        stable.extend([r for r in eligible if band(r['water'])==key][-per_band:])
    stable.sort(key=lambda r:r.get('time',''))
    ws=balanced_weights(stable,measurement_weight)
    pts=[(r['power'],r['water'],w) for r,w in zip(stable,ws)]
    automatic=weighted_references(refs,sum(w for _,_,w in pts))
    if reference_scale!=1.:automatic=[dict(r,weight=r['weight']*reference_scale) for r in automatic if reference_scale>0]
    pts.extend((r['power'],r['water'],r['weight']) for r in automatic)
    if not pts:return dict(a=target-.25*280,b=.25,type='Annahme ohne Kalibrierung',pmin=280,pmax=280),[]
    sw=sum(w for _,_,w in pts); x=sum(p*w for p,t,w in pts)/sw; y=sum(t*w for p,t,w in pts)/sw
    den=sum(w*(p-x)**2 for p,t,w in pts); spread=max(p for p,t,w in pts)-min(p for p,t,w in pts)
    b=sum(w*(p-x)*(t-y) for p,t,w in pts)/den if den and spread>=10 else 0
    if not 0<b<=2:b=.25
    linear=dict(a=y-b*x,b=b,type='Vorläufige Kennlinie' if stable else 'Annahme aus Schaltreferenzen',pmin=min(p for p,t,w in pts),pmax=max(p for p,t,w in pts))
    linear['extrapolation_guard']=True
    linear.update(fit_metadata(sum(measurement_weight(r) for r in stable),automatic))
    extra=[dict(r,reference_weight=r['weight']) for r in automatic]
    linear['fit_point_weights']=fit_points(stable+extra,[measurement_weight(r) for r in stable+extra],ws+[r['weight'] for r in automatic])
    return early_details(stable,linear,automatic)

def provisional(rows,refs,target):return provisional_details(rows,refs,target)[0]
