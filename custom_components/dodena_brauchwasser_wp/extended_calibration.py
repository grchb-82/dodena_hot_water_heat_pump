"""Profile-driven manual draft. No notification path and no fabricated temperatures."""
from .model import numeric
LIMITS={'display':(5,75),'L1':(-10,90),'L2':(-10,90),'L3':(-10,90),'L4':(-40,80),'L5':(-60,100)}
LABELS={'display':'Displaytemperatur','L1':'L1 · T_HIGH','L2':'L2 · T_LOW','L3':'L3 · T_DOME','L4':'L4 · T_AIR','L5':'L5 · T_EVAP'}
def parse_field(key,value):
    if value is None or str(value).strip()=='':return None
    n=numeric(str(value).strip().replace(',','.')); lo,hi=LIMITS[key]
    if n is None or not lo<=n<=hi:raise ValueError(f'{key}: {lo}–{hi} °C')
    return round(n,1)
def parse_draft(draft,fields):
    values={k:parse_field(k,draft.get(k)) for k in fields}
    if values.get('display') is None:raise ValueError('Displaytemperatur noch nicht übernommen. Wert im Zahlenfeld bestätigen; L1–L5 optional.')
    return values


def stable_capture(context,current,now):
    """All submitted sensor fields must belong to one stable 120 s window."""
    if not context.get('display') or current.get('power') is None:return False
    return all(isinstance(s.get('ts'),(float,int)) and 0<=now-s['ts']<=120
               and s.get('mode')==current.get('mode') and s.get('power') is not None
               and abs(s['power']-current['power'])<=10 for s in context.values())
