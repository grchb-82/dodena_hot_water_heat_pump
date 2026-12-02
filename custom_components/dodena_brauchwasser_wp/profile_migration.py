"""Repair the confirmed same-device Generic -> Ariston reference migration.
Never move references between different named hardware profiles."""
from .model import parse_time

def migrate_references(data, config):
    target=config.get('profile')
    if not isinstance(target,str) or not target.startswith('ariston_'):
        return 0
    sources={k:config.get(k) for k in ('power','energy')}
    if data.get('reference_profile_sources') not in (None,sources):return 0
    rows=data.get('rows',[])
    legacy_confirmed=any(r.get('profile')==target and r.get('operation_origin')=='legacy_user_confirmed' for r in rows)
    prior=data.get('last_profile')
    # Repair existing 0.1.9 installations even after the one-time checkbox was reset.
    if not (legacy_confirmed and data.get('legacy_green_migrated') and prior==target or config.get('legacy_green') and prior=='generic'):
        return 0
    # Do not silently repeat a repair after later switches to another profile.
    repairs=data.setdefault('reference_profile_repairs',{})
    if target in repairs:
        return 0
    # For an already migrated installation use the first explicitly recorded
    # measurement of the target profile as the upper bound of the old history.
    boundaries=[]
    for r in rows:
        if r.get('profile') not in (None,'generic') and r.get('operation_origin')!='legacy_user_confirmed':
            try: boundaries.append(parse_time(r['time']))
            except (KeyError,ValueError,TypeError): pass
    # Refuse ambiguous histories involving other named profiles.
    if any(r.get('profile') not in (None,'generic',target) for r in rows+data.get('references',[])):
        return 0
    if prior==target and not boundaries:
        # No proven transition boundary: require a fresh explicit confirmation.
        if not config.get('legacy_green'): return 0
    cutoff=min(boundaries) if boundaries else float('inf')
    count=0
    for r in data.get('references',[]):
        if r.get('profile')=='generic' and r.get('operation_mode')=='green' and r.get('kind') in ('start','end') and isinstance(r.get('ts'),(float,int)) and r['ts']<=cutoff:
            r.setdefault('profile_original','generic')
            r['profile']=target
            r['profile_migration']='confirmed_same_device_green_v0.1.10'
            count+=1
    if count: repairs[target]=count
    return count
