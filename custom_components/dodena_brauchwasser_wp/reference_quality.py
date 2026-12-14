"""Review inferred endpoint power without altering recorded temperatures."""
from statistics import median
from functools import lru_cache
from .model import numeric


def stable_endpoint(samples, last):
    if not last:
        return None
    recent = [r for r in samples if 0 <= last['ts']-r['ts'] <= 180]
    result = dict(last, raw_end_power=last['power'], stable_power_count=len(recent), power_basis='last_sample')
    if len(recent) >= 3 and recent[-1]['ts']-recent[0]['ts'] >= 60:
        center = median(r['power'] for r in recent)
        mad = median(abs(r['power']-center) for r in recent)
        kept = [r for r in recent if abs(r['power']-center) <= max(15., 3*mad)]
        if len(kept) >= 2 and kept[-1]['ts']-kept[0]['ts'] >= 30:
            selected = min(kept, key=lambda r: abs(r['power']-median(x['power'] for x in kept)))
            result.update(power=median(r['power'] for r in kept),room=selected['room'],humidity=selected.get('humidity'),air_proxy=selected.get('air_proxy'),power_basis='stable_median' if len(kept)>=3 else 'stable_median_low_support',stable_power_count=len(kept))
    return result



def reference_key(row):
    return (row.get('ts'), row.get('kind'), numeric(row.get('power')), numeric(row.get('room')),
            numeric(row.get('water')), row.get('profile'), row.get('operation_mode'))


def review(refs):
    return [dict(item) for item in _review(tuple(reference_key(row) for row in refs))]


@lru_cache(maxsize=16)
def _review(refs):
    """Leave one endpoint out; compare like profile, mode, ambient and target."""
    result = []
    for i, (ts, kind, p, room, water, profile, operation) in enumerate(refs):
        if kind != 'end' or p is None or room is None or water is None:
            continue
        peers_by_time = {other_ts:power for j, (other_ts, k, power, ambient, temp, prof, op) in enumerate(refs)
                 if j != i and k == 'end' and power is not None and prof == profile and op == operation
                 and other_ts is not None and other_ts!=ts and ambient is not None and abs(ambient-room)<=3 and temp is not None and abs(temp-water)<=1}
        peers=list(peers_by_time.values())
        if len(peers) >= 5:
            center=median(peers); mad=median(abs(v-center) for v in peers)
            if abs(p-center)>max(60., 4*mad):
                result.append({'ts':ts,'power':p,'room':room,'water':water,'profile':profile,'operation_mode':operation,'kind':kind,
                               'peer_median':center,'peer_count':len(peers),'reason':'isolated_endpoint_power'})
    return tuple(result)
