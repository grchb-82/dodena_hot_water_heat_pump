"""Estimated electrical split; never treat resistive power as a thermometer."""
from .model import numeric
from statistics import median
HEAT=('Waermepumpe','Heizstab','Kombibetrieb')
def split(power,mode,heater=1200):
    if power is None or mode in ('Unbekannt','Unklar'):return None,None
    if mode=='Waermepumpe':return power,0.
    if mode=='Heizstab':return 0.,power
    if mode=='Kombibetrieb':return max(0.,power-heater),min(power,heater)
    return 0.,0.
def learn_heater(data,s,config,dt):
    # Stable pure resistive observations only; never learn from total combo power.
    if s['mode']!='Heizstab' or dt<60:return
    p=s['power']; nominal=config.get('heater_power',1200)
    if p is None or abs(p-nominal)>nominal*.15:return
    if data.get('heater_samples_nominal')!=nominal:data['heater_samples']=[];data['heater_samples_nominal']=nominal
    samples=data.setdefault('heater_samples',[]); samples.append(p); del samples[:-120]
    if len(samples)>=10:data['heater_learned']=median(samples)
def effective_heater(data,config):
    nominal=config.get('heater_power',1200); learned=data.get('heater_learned')
    return learned if config.get('learn_heater',False) and learned is not None and abs(learned-nominal)<=nominal*.15 and data.get('heater_samples_nominal')==nominal else nominal
def heat_power(wp,heater,cop):return (wp or 0)*cop+(heater or 0)
def forecast(t,target,config,cop,mode,wp_power=250,heater_only=False,budget=None):
    blank={k:None for k in ('hours','energy','wp_hours','heater_hours','wp_kwh','heater_kwh','status')}
    if t is None or target is None or (mode=='off' and not heater_only):return blank
    capacity=config['volume']*1.163; lower=max(0,min(target,config.get('wp_limit',55))-t)*capacity; upper=max(0,target-max(t,config.get('wp_limit',55)))*capacity
    h=config.get('heater_power',1200); wp_heat=wp_power*cop
    parallel=0.; pump_only=0.; heater_only_hours=0.; status='Idealszenario / ohne Entnahme und Verluste'
    if heater_only:
        heater_only_hours=(lower+upper)/h;status='Heizstabszenario / ohne Entnahme und Verluste'
    else:
        base=lower/wp_heat+upper/h
        if mode=='boost':parallel=lower/(wp_heat+h)
        elif mode in ('auto','p1','p2','p1_p2') and budget is not None and base>budget:
            parallel=min(lower/(wp_heat+h),max(0.,(base-max(0.,budget))*wp_heat/h))
            status='Zeitbudget / angenommene Heizstabunterstützung'
        pump_only=max(0.,(lower-parallel*(wp_heat+h))/wp_heat);heater_only_hours=upper/h
    hours=pump_only+parallel+heater_only_hours; wp_hours=pump_only+parallel; heater_hours=parallel+heater_only_hours
    if budget is not None and hours>budget+.01:status+=' / Budget rechnerisch nicht erreichbar'
    return {'hours':round(hours,2),'energy':round((wp_hours*wp_power+heater_hours*h)/1000,3),'wp_hours':round(wp_hours,2),'heater_hours':round(heater_hours,2),'wp_kwh':round(wp_hours*wp_power/1000,3),'heater_kwh':round(heater_hours*h/1000,3),'status':status}

def prognosis(t,target,config,cop,mode,wp_power=250,heater_only=False):
    f=forecast(t,target,config,cop,mode,wp_power,heater_only)
    return f['hours'],f['energy']
