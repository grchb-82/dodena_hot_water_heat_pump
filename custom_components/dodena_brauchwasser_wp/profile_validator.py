"""Strict schema for data-only profiles, version 1."""
import math
BOUNDS={'volume':(10,1000),'wp_limit':(5,75),'heater_limit':(5,75),'heater_power':(100,10000),'cop_initial':(1,6),'air_min':(-30,40),'air_max':(0,70),'time_w':(5,24),'frost_start':(0,15),'frost_stop':(5,30),'anti_target':(50,75)}
MODES={'unknown','green','auto','boost','p1','p2','p1_p2','off'}
FIELDS={'display','L1','L2','L3','L4','L5'}
def validate_profile(d):
    if not isinstance(d,dict) or d.get('schema_version')!=1:raise ValueError('schema version')
    if not isinstance(d['id'],str) or not d['id'].replace('_','').isalnum() or not isinstance(d['label'],str):raise ValueError('identity')
    if not isinstance(d['modes'],list) or not d['modes'] or not set(d['modes'])<=MODES or d['boost_next'] not in MODES:raise ValueError('modes')
    if not isinstance(d['calibration_fields'],list) or not set(d['calibration_fields'])<=FIELDS or len(set(d['calibration_fields']))!=len(d['calibration_fields']) or (d['calibration_fields'] and d['calibration_fields'][0]!='display'):raise ValueError('fields')
    if not isinstance(d['parameters'],dict):raise ValueError('parameters')
    for k,v in d['parameters'].items():
        lo,hi=BOUNDS[k]
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError(k)
    p=d['parameters']
    if p.get('wp_limit',55)>p.get('heater_limit',75):raise ValueError('temperature limits')
    if p.get('air_min',-30)>=p.get('air_max',70) or p.get('frost_start',5)>=p.get('frost_stop',16):raise ValueError('limits')
    if 'hardware_max_c' in d and (not isinstance(d['hardware_max_c'],(int,float)) or not 5<=d['hardware_max_c']<=75):raise ValueError('hardware max')
    if 'maintenance' in d:
        if not isinstance(d['maintenance'],dict) or any(not isinstance(n,int) or not 1<=n<=3650 for n in d['maintenance'].values()):raise ValueError('maintenance')
    events=d.get('maintenance_events',[])
    if not isinstance(events,list) or any(not isinstance(x,str) or not x.replace('_','').isalnum() for x in events) or len(set(events))!=len(events) or set(events)&set(d.get('maintenance',{})):raise ValueError('maintenance events')
    if 'fault_codes' in d:
        if not isinstance(d['fault_codes'],dict) or any(not isinstance(x,dict) or not isinstance(x.get('meaning'),str) or not isinstance(x.get('action'),str) for x in d['fault_codes'].values()):raise ValueError('fault codes')
    return d
