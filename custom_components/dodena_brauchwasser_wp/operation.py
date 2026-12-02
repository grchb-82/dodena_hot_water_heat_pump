"""Virtual settings only; observations are not device telemetry."""
from datetime import datetime
from .profile_loader import profile_for
from .heat_sources import HEAT

def selected(data,config):return data.get('operation_mode','unknown')

def next_program(now,config,mode):
    if mode not in ('p1','p2','p1_p2'):return None,None
    choices=('p1','p2') if mode=='p1_p2' else (mode,)
    t=now.hour*3600+now.minute*60+now.second
    def until(k):
        try:
            parts=str(config.get(k+'_time','06:00')).split(':'); seconds=int(parts[0])*3600+int(parts[1])*60+(int(parts[2]) if len(parts)>2 else 0)
        except (ValueError,IndexError):return float('inf')
        return (seconds-t)%86400
    key=min(choices,key=until); return key,until(key)/3600

def target_for(data,config,now=None):
    mode=selected(data,config); target=config['target']
    protection=data.get('protection_state')
    if protection=='frost':return config.get('frost_stop',16)
    if protection=='anti_possible' and data.get('anti_enabled'):return min(config.get('anti_target',65),config.get('heater_limit',75))
    if mode=='green':return min(target,config.get('wp_limit',55))
    if mode in ('p1','p2','p1_p2'):
        key,_=next_program(now,config,mode) if now else (data.get('program_active',mode if mode!='p1_p2' else 'p1'),None)
        return min(config.get(key+'_target',target),config.get('heater_limit',75))
    if mode=='off':return config.get('frost_stop',16)
    return min(target,config.get('heater_limit',75))

def observe_supply(data,old,new):
    if not old or new['ts']-old['ts']>90:return
    if old.get('supply')=='on' and new.get('supply')=='off':data['supply_interrupted']=new['ts']
    if old.get('supply')=='off' and new.get('supply')=='on':data['learning_until']=new['ts']+8*86400

def migrate(data,config):
    data.setdefault('operation_mode','unknown'); data.setdefault('operation_origin','not_confirmed')
    profile=profile_for(config.get('profile'))
    if data['operation_mode'] not in profile['modes']+['unknown']:data['operation_mode']='unknown';data['operation_origin']='not_confirmed'
    # Explicit, one-time confirmation of legacy GREEN readings; never modify temperatures.
    if config.get('legacy_green') and profile['id'].startswith('ariston_') and not data.get('legacy_green_migrated'):
        for r in data['rows']:
            if 'operation_mode' not in r and r.get('profile') in (None,'generic',profile['id']):
                if r.get('profile')=='generic':r.setdefault('profile_original','generic')
                r.update(operation_mode='green',operation_origin='legacy_user_confirmed',profile=profile['id'])
        data['legacy_green_migrated']=True
        if data['operation_mode']=='unknown':data.update(operation_mode='green',operation_origin='legacy_user_confirmed')
    # A profile change invalidates pending mode assumptions, not the measurements.
    if data.get('last_profile') not in (None,profile['id']):data.pop('protection_state',None);data.pop('boost_pending',None)
    data['last_profile']=profile['id']
    if data.get('last_time_w') not in (None,config.get('time_w')):data['learning_until']=datetime.now().timestamp()+8*86400
    data['last_time_w']=config.get('time_w')

def update_operation(data,config,old,new,now,estimate,paused):
    mode=selected(data,config); ts=new['ts']; observed=new['mode']; continuous=bool(old and 0<=ts-old['ts']<=90 and new.get('supply')==old.get('supply')=='on')
    if mode in ('p1','p2','p1_p2'):
        data['program_active'],_=next_program(now,config,mode)
    else:data.pop('program_active',None)
    previous_protection=data.get('protection_state')
    if not continuous or not data.get('anti_enabled') and previous_protection=='anti_possible':data.pop('protection_state',None)
    if observed in ('Heizstab','Kombibetrieb'):
        if mode=='off' and (estimate is not None and estimate<=config.get('frost_start',5)+2 or data.get('protection_state')=='frost'):data['protection_state']='frost'
        elif data.get('anti_enabled') and mode!='off' and estimate is not None and target_for(data,config,now)<config.get('anti_target',65) and estimate>=target_for(data,config,now)-1:data['protection_state']='anti_possible'
        if data.get('anti_enabled') and mode=='green' and data.get('protection_state')=='anti_possible':data.setdefault('anti_possible_start',now.isoformat())
    elif observed=='Standby' and not paused:
        if data.get('protection_state')=='anti_possible':data['anti_possible_end']=now.isoformat()
        data.pop('protection_state',None)
    if data.get('protection_state')!=previous_protection:
        events=data.setdefault('protection_history',[]);events.append(dict(time=now.isoformat(),previous=previous_protection,state=data.get('protection_state'),observed=observed,confirmed=False));del events[:-500]
    if mode!='boost' or not continuous or paused:
        data.pop('boost_pending',None);return
    # Require observed heating and a recent real measurement near the target; otherwise ask for manual confirmation.
    if observed in HEAT:data['boost_seen_heating']=True;data.pop('boost_pending',None);data.pop('boost_confirmation_needed',None);return
    if observed=='Standby' and data.get('boost_seen_heating'):
        if 'boost_pending' not in data and not data.get('boost_confirmation_needed'):data['boost_pending']=ts
        pending=data.get('boost_pending')
        if pending is None or ts-pending<300:return
        from .model import parse_time
        target=target_for(data,config,now)
        recent=[r for r in data.get('rows',[]) if 0<=ts-parse_time(r['time'])<=900]
        if recent and abs(recent[-1]['water']-target)<=2:
            next_mode=config.get('boost_next','unknown') if config.get('profile')=='generic' else profile_for(config.get('profile')).get('boost_next','unknown')
            if next_mode!='unknown':data.update(operation_mode=next_mode,operation_origin='inferred_boost_end',boost_return_at=now.isoformat());data.pop('boost_seen_heating',None)
            else:data['boost_confirmation_needed']=True
        else:data['boost_confirmation_needed']=True
        data.pop('boost_pending',None)
    elif observed not in ('Standby','Nebenaggregate'):data.pop('boost_pending',None)
