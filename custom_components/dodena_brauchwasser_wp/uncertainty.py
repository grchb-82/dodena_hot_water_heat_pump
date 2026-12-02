"""Conservative display-only uncertainty; never feeds the observer or learning."""
import math
from .model import estimate, numeric, parse_time
from .coverage import band


def assess(data, rows, model, snapshot, runtime, temperature, quality, draw):
    result={'temperatur_unsicherheit':None,'temperatur_unsicherheit_status':'Noch nicht bestimmbar'}
    mode=snapshot['mode']; now=snapshot['ts']
    if draw or 'mögliche Entnahme' in quality:
        result['temperatur_unsicherheit_status']='Mögliche Entnahme – nicht begrenzbar';return result
    if quality.startswith('Manuelle Messung'):
        result['temperatur_unsicherheit_status']='Reale Referenz – Messgenauigkeit unbekannt';return result
    if mode=='Standby':
        real=[r for r in rows if r.get('mode')!='Inferred reference' and not str(r.get('source','')).startswith('automatic_')]
        age=max(0,now-max((parse_time(r['time']) for r in real),default=now))
        result['temperatur_unsicherheit_status']='Entnahmen unbekannt – '+('länger ohne Referenz' if age>=3600 else 'seit letzter Referenz nicht begrenzbar');return result
    if snapshot.get('compressor_pause') or runtime<300:
        result['temperatur_unsicherheit_status']='Anlauf/Pause – noch nicht bestimmbar';return result
    if mode!='Waermepumpe' or not data.get('wp_validated') or not quality.startswith('Validierte Kennlinie') or not model:
        return result
    ref=estimate(model,snapshot.get('power'),snapshot.get('room'),mode,runtime)
    t=numeric(temperature)
    if ref is None or t is None:return result
    # Require local held-out validation on both the observer and reference bands.
    bands=model.get('validation_band_errors') or {}; maxima=[]
    for value in (t,ref):
        k=band(value); info=bands.get(f'{k}–{k+10} °C',{})
        n=numeric(info.get('n')); error=numeric(info.get('max'))
        if n is None or n<3 or error is None or error<0:return result
        maxima.append(error)
    # Account for the thermal observer lag, round upwards, not a confidence interval.
    result['temperatur_unsicherheit']=math.ceil(max(.5,max(maxima)+abs(t-ref))*10)/10
    result['temperatur_unsicherheit_status']='Empirische Modellabweichung – keine garantierte Fehlergrenze'
    return result
