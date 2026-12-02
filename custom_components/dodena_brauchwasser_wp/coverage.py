"""Temperature coverage and transparent weights; never alter observations."""
from collections import Counter, defaultdict
from statistics import mean
from math import floor, sqrt, isfinite


def band(t):
    return int(floor(t/10))*10


def balanced_weights(rows, weight):
    """Give sparse real temperature bands more influence, conserving total manual weight.

    Automatic references retain their grouped input weights and are excluded from counts.
    Square-root balancing with a 3x cap avoids an exact interpolation of one isolated point.
    """
    base=[weight(r) for r in rows]
    counts=Counter(band(r['water']) for r in rows if 'reference_weight' not in r)
    factors=[1. if 'reference_weight' in r else min(3.,sqrt(max(counts.values(),default=1)/counts[band(r['water'])])) for r in rows]
    total=sum(w for r,w in zip(rows,base) if 'reference_weight' not in r)
    adjusted=sum(w*f for r,w,f in zip(rows,base,factors) if 'reference_weight' not in r)
    scale=total/adjusted if adjusted else 1.
    return [w if 'reference_weight' in r else w*f*scale for r,w,f in zip(rows,base,factors)]


def sparse_floors(rows):
    counts=Counter(band(r['water']) for r in rows if 'reference_weight' not in r)
    return [0. if 'reference_weight' in r else .65 if counts[band(r['water'])]<=2 else .25 for r in rows]


def fit_points(rows,base,weights,effective=None):
    return [dict(time=r.get('time'),kind='automatic' if 'reference_weight' in r else 'manual',power=r['power'],water=r['water'],room=r.get('room'),base_weight=round(b,6),coverage_weight=round(w,6),effective_weight=round(e,6)) for r,b,w,e in zip(rows,base,weights,weights if effective is None else effective)]


def band_errors(rows,errors):
    groups=defaultdict(list)
    for r,e in zip(rows,errors):groups[band(r['water'])].append(abs(e))
    return {f'{k}–{k+10} °C':{'n':len(v),'mae':round(mean(v),3),'max':round(max(v),3)} for k,v in sorted(groups.items())}


def balanced_error(rows,errors):
    groups=defaultdict(list)
    for r,e in zip(rows,errors):groups[band(r['water'])].append(abs(e))
    return mean(mean(v) for v in groups.values()) if groups else float('inf')


def room_data_ok(rows):
    """Require independent ambient groups with overlapping power and water ranges."""
    from .model import parse_time
    real=[r for r in rows if 'reference_weight' not in r]
    if len(real)<12:return False
    groups=defaultdict(list)
    for r in real:groups[round(r['room']/1.5)].append(r)
    groups=[g for g in groups.values() if len(g)>=3]
    if len(groups)<3 or max(r['room'] for r in real)-min(r['room'] for r in real)<3:return False
    # At least three groups must share a usable power and temperature range.
    from itertools import combinations
    overlapping=any(min(max(r['power'] for r in g) for g in triple)-max(min(r['power'] for r in g) for g in triple)>=15 and min(max(r['water'] for r in g) for g in triple)-max(min(r['water'] for r in g) for g in triple)>=8 for triple in combinations(groups,3))
    if not overlapping:return False
    cycles=set()
    for r in real:
        try:cycles.add(round((parse_time(r['time'])-r.get('runtime',0))/120))
        except (ValueError,TypeError,KeyError):continue
    return len(cycles)>=3


def temperature_coverage(rows,target,minimum=2):
    """Real stable readings in 3 equally sized bands from ~25 C to WP target.

    A target below 45 C gets a shorter, still meaningful interval. The 25 C lower
    bound is a modelling goal, not a physical minimum or an instruction to drain.
    No inferred endpoints count towards validation.
    """
    from .model import valid
    target=float(target)
    low=max(5.,min(25.,target-20.))
    if target<=low:low=max(0.,target-1.)
    width=(target-low)/3
    buckets=[]
    eligible=[r for r in rows if 'reference_weight' not in r and valid(r)]
    for i in range(3):
        lo=low+i*width; hi=low+(i+1)*width
        # Allow readings outside the goal range to support its outer bands,
        # but avoid falsely covering the middle if the data have a gap.
        values=[r['water'] for r in eligible if (r['water']>=lo or i==0) and (r['water']<hi or i==2)]
        buckets.append({'min':round(lo,1),'max':round(hi,1),'n':len(values),'enough':len(values)>=minimum})
    temps=[r['water'] for r in eligible]
    span=max(temps)-min(temps) if temps else 0.
    edge_ok=bool(temps and min(temps)<=low+width/2 and max(temps)>=target-width/2)
    return {'bands':buckets,'n':len(eligible),'min':min(temps,default=None),'max':max(temps,default=None),'span':round(span,1),'complete':bool(edge_ok and span>=max(1.,(target-low)*.65) and all(b['enough'] for b in buckets)),'goal_low':round(low,1),'goal_high':round(target,1)}


def request_hint(rows,target,estimate=None):
    info=temperature_coverage(rows,target)
    missing=[b for b in info['bands'] if not b['enough']]
    if not missing and not info['complete']:
        # A band may be populated but its edge is still not represented.
        if info['min'] is None or info['min']>info['goal_low']+(info['bands'][0]['max']-info['bands'][0]['min'])/2:missing=[info['bands'][0]]
        elif info['max'] is None or info['max']<info['goal_high']-(info['bands'][-1]['max']-info['bands'][-1]['min'])/2:missing=[info['bands'][-1]]
    if not missing:return None
    if estimate is not None:
        nearby=next((b for b in missing if b['min']<=estimate<=b['max']),None)
        if nearby:return f"Besonders wertvoll: noch wenige Messungen bei {nearby['min']:g}–{nearby['max']:g} °C."
    return 'Weitere Messungen besonders im Bereich '+', '.join(f"{b['min']:g}–{b['max']:g} °C" for b in missing)+' hilfreich.'
