"""Expose actual curve support separately from manual coverage and raw refs."""
from .learning import early_valid
from .reference_weights import grouped_references

def fmt(powers):
    return f'{min(powers):.0f}–{max(powers):.0f} W' if powers else None

def range_values(active,rows,refs):
    manual=[r['power'] for r in rows if early_valid(r)]
    automatic=[r['power'] for r in grouped_references(refs)]
    # Raw reference coverage is not a claim that every reference trained the active model.
    support=active.get('fit_pmin',active['pmin']),active.get('fit_pmax',active['pmax'])
    if active.get('validated_until') and 'fit_pmin' not in active:support=None
    has_data=bool(manual or automatic or active.get('validated_until') or active.get('trained_until'))
    return dict(modell_messbereich_manuell=fmt(manual),
                modell_referenzbereich=fmt(manual+automatic),
                modell_fitbereich=fmt(support) if has_data and support else None,
                modell_referenzpunkte_aktiv=len(refs),
                modell_fit_referenzgewicht=active.get('fit_reference_weight'))
