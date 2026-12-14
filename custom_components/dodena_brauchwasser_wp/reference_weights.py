"""Bound the influence of repeated inferred endpoints without changing raw data."""
from collections import defaultdict
from math import isfinite
from .reference_quality import review, reference_key


def grouped_references(refs):
    """Aggregate like references into 5 W / 1 K / 2 K ambient bins.

    Different endpoint kinds, profiles and operation modes stay separate.
    Each bin receives at most the highest nominal weight of its members.
    """
    groups = defaultdict(list)
    refs=list(refs)
    flagged={reference_key(r) for r in review(refs)}
    for row in refs:
        if reference_key(row) in flagged:
            continue
        power, water, weight = row.get('power'), row.get('water'), row.get('weight', .2)
        if row.get('kind') not in ('start', 'end'):
            continue
        if not all(isinstance(v, (int, float)) and isfinite(v) for v in (power, water, weight)):
            continue
        if not 0 < weight <= 1:
            continue
        room = row.get('room')
        room_bin = round(room / 2) if isinstance(room, (int, float)) and isfinite(room) else None
        key = (row['kind'], round(power / 5), round(water), room_bin,
               row.get('operation_mode'), row.get('profile'))
        groups[key].append((power, water, weight, room))

    result = []
    for points in groups.values():
        total = sum(v[2] for v in points)
        rooms = [(r, w) for _, _, w, r in points if isinstance(r, (int, float)) and isfinite(r)]
        result.append(dict(
            power=sum(p * w for p, t, w, r in points) / total,
            water=sum(t * w for p, t, w, r in points) / total,
            room=sum(r * w for r, w in rooms) / sum(w for r, w in rooms) if rooms else None,
            weight=max(v[2] for v in points),
        ))
    return result


def weighted_references(refs, manual_weight):
    """Keep the total inferred contribution below one third of the manual one."""
    rows = grouped_references(refs)
    total = sum(r['weight'] for r in rows)
    scale = min(1., manual_weight / 3 / total) if manual_weight and total else 1.
    return [dict(row, weight=row['weight'] * scale) for row in rows]


def fit_metadata(manual, automatic):
    """Record actual fit inputs; inferred groups never become real measurements."""
    return dict(fit_reference_groups=len(automatic),
                fit_reference_weight=round(sum(r['weight'] for r in automatic),6),
                fit_reference_inputs=[{k:r[k] for k in ('power','water','room','weight')} for r in automatic],
                fit_manual_weight=round(manual,6))
