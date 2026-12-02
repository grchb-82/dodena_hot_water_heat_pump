"""Persist only verifiable standby observation context. No long gap reconstruction."""
from .model import numeric

MAX_GAP=90


def identity(config):
    return {k:config.get(k) for k in ('profile','power','energy','room','supply','volume')}


def checkpoint(cooling, snapshot, config):
    if not cooling.session or snapshot.get('mode')!='Standby':return None
    if any(numeric(snapshot.get(k)) is None for k in ('ts','room','energy','power')):return None
    if snapshot.get('supply') not in (None,'on'):return None
    return {'identity':identity(config),'snapshot':{k:snapshot.get(k) for k in ('ts','room','energy','power','mode','supply')},'session':cooling.session,'start':cooling.start,'integral':cooling.integral,'last_measurement':cooling.last_measurement,'sent_slot':cooling.sent_slot,'observed_end':cooling.observed_end}


def restore(cooling, saved, current, config, rows):
    if not isinstance(saved,dict) or saved.get('identity')!=identity(config):return False
    old=saved.get('snapshot',{})
    if not isinstance(old,dict):return False
    if old.get('mode')!='Standby' or current.get('mode')!='Standby':return False
    if any(not isinstance(x.get(k),(float,int)) or numeric(x.get(k)) is None for x in (old,current) for k in ('ts','room','energy','power')):return False
    if current.get('supply')!=old.get('supply') or current.get('supply') not in (None,'on'):return False
    gap=current['ts']-old['ts']; delta=current['energy']-old['energy']
    # Do not silently bridge a reset, recorded heating energy or missing time.
    if not 0<=gap<=MAX_GAP or not 0<=delta<=.001000001 or abs(current['room']-old['room'])>2:return False
    if not isinstance(saved.get('session'),str) or not saved['session'] or not isinstance(saved.get('start'),(int,float)) or not isinstance(saved.get('integral'),(int,float)) or numeric(saved.get('start')) is None or numeric(saved.get('integral')) is None or not 0<=saved['start']<=old['ts']:return False
    if not isinstance(saved.get('sent_slot'),int) or not -1<=saved['sent_slot']<=3:return False
    last=saved.get('last_measurement')
    session_rows=[r for r in rows if r.get('cooling_session')==saved['session'] and r.get('mode')=='Standby']
    if session_rows and (not last or session_rows[-1].get('time')!=last):return False
    if last and not session_rows:return False
    cooling.session=saved['session']; cooling.start=saved['start']; cooling.integral=saved['integral']
    cooling.last_measurement=last; cooling.sent_slot=saved.get('sent_slot',-1); cooling.observed_end=bool(saved.get('observed_end'))
    cooling.sample(old,current,None,config['target'],config['hysteresis'])
    return cooling.session==saved['session']
