"""Independent observed prediction errors and request eligibility."""
from statistics import median,mean
from .model import numeric,parse_time,predict,valid

def errors(rows):
    values=[abs(v) for r in rows if (v:=numeric(r.get('error_before'))) is not None]
    return dict(vorhersage_anzahl=len(values),vorhersage_mae=round(mean(values),2) if values else None,vorhersage_median=round(median(values),2) if values else None,vorhersage_max=round(max(values),2) if values else None)

def valid_fit(model,rows,target=None):
    if not model:return False
    if target is not None:
        from .coverage import temperature_coverage
        trained=model.get('trained_until'); validated=model.get('validated_until')
        if trained is None or validated is None:return False
        usable=[r for r in rows if valid(r)]
        if not temperature_coverage([r for r in usable if parse_time(r['time'])<=trained],target)['complete']:return False
        if not temperature_coverage([r for r in usable if trained<parse_time(r['time'])<=validated and model['pmin']<=r['power']<=model['pmax']],target,1)['complete']:return False
        if not model.get('validation_band_errors'):return False
    cutoff=model.get('validated_until',model.get('trained_until',float('inf')))
    fresh=sorted((r for r in rows if valid(r) and parse_time(r['time'])>cutoff and model['pmin']<=r['power']<=model['pmax'] and model.get('rmin',-100)-.5<=r['room']<=model.get('rmax',100)+.5),key=lambda r:parse_time(r['time']))
    if len(fresh)<5 or len({round((parse_time(r['time'])-r['runtime'])/120) for r in fresh})<2:return True
    e=[abs(predict(model,r)-r['water']) for r in fresh[-20:]]
    from .coverage import band_errors
    return mean(e)<=4 and max(e)<=8 and all(v['mae']<=4 for v in band_errors(fresh[-20:],e).values())

def needs_measurement(core,mode):
    d=core.db.data
    if not d.get('enabled',True):return False
    if mode=='Standby':return d.get('push_cooling',False) and not d.get('loss_model',{}).get('validated',False)
    if mode=='Waermepumpe':return d.get('push_heating',False) and not d.get('wp_validated',bool(core.model))
    if mode=='Kombibetrieb':return d.get('push_heating',False) and not d.get('combo_validated',False)
    if mode=='Heizstab':return d.get('push_heating',False) and not d.get('cop_model',{}).get('heater_validated',False)
    return False

def quiet(config,now):
    start=config.get('quiet_start','01:00')[:5]; end=config.get('quiet_end','06:00')[:5]; t=now.strftime('%H:%M')
    return (start<=t<end if start<end else t>=start or t<end) if start!=end else False


def training_rows(data,rows):
    """Keep raw observations during a learning pause without changing a fit."""
    generation=data.get('learning_generation')
    if data.get('enabled',True) or generation is None:return rows
    return [r for r in rows if r.get('learning_deferred')!=generation]


def confidence(quality,mode):
    if quality.startswith('Manuelle Messung'):return 'Realer Messwert zum Erfassungszeitpunkt'
    if mode=='Standby':return 'Eingeschränkt / Entnahmen unbekannt'
    if quality.startswith('Validierte Kennlinie'):return 'Modellgestützt / validierter Arbeitsbereich'
    if mode in ('Heizstab','Kombibetrieb'):return 'Thermische Näherung'
    return 'Eingeschränkt / noch nicht abgesichert'
