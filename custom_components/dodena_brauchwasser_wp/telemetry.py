"""Bounded per-instance event/optional operating logs and atomic CSV exports."""
import csv
import json
import os
import tempfile
from copy import deepcopy
from datetime import datetime, timezone
from homeassistant.helpers.storage import Store
from .const import DOMAIN
from .instances import paths
from .model import numeric
from .water_meter import FIELDS as WATER_FIELDS

MAX_SAMPLES=30000
MAX_EVENTS=10000
LOG_SETTINGS={
    'log_minutes':(5.,1.,60.,1.,'min','Betriebsdaten · Intervall'),
    'log_days':(30.,1.,90.,1.,'d','Betriebsdaten · Aufbewahrung'),
}


def iso(ts):
    return datetime.fromtimestamp(ts,timezone.utc).isoformat() if ts is not None else None


def extra_paths(entry):
    base=paths(entry)[1]
    return {k:base.replace('kalibrierung',k,1) for k in ('ereignisse','betriebsdaten','entnahmekalibrierung')}


def atomic_csv(path, rows, fields):
    """All strings from free-form sources are spreadsheet-escaped."""
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8-sig',newline='',dir=os.path.dirname(path) or '.',delete=False) as handle:
            temp=handle.name; writer=csv.DictWriter(handle,fields,delimiter=';',extrasaction='ignore'); writer.writeheader()
            for row in rows:
                clean={}
                for key in fields:
                    val=row.get(key)
                    if isinstance(val,(dict,list)):val=json.dumps(val,ensure_ascii=False,sort_keys=True,allow_nan=False)
                    if isinstance(val,str) and val[:1] in ('=','+','-','@','\t','\r','\n'):val="'"+val
                    clean[key]=val
                writer.writerow(clean)
            handle.flush();os.fsync(handle.fileno())
        os.replace(temp,path);temp=None
    finally:
        if temp and os.path.exists(temp):os.unlink(temp)


EVENT_FIELDS=('time','profile','event','cycle','mode','power','energy','detail')
SAMPLE_FIELDS=('time','profile','mode','operation','cycle','power','energy','room','humidity','estimate','uncertainty','stable_runtime','reserve_status','reserve_liters','zones','cop','ua','reference_predictions','compressor_pause') + WATER_FIELDS
DRAW_FIELDS=('series_id','profile','series_status','step','time','started_at','ended_at','saved_at','cumulative_liters','liters','target','cold','volume','bucket_temp','display','L1','L2','L3','L4','L5','draw_seconds','flow_l_min','electrical_wh','draw_electrical_wh','pre_heat_wh','draw_heat_wh','post_heat_wh','thermal_wh','energy_valid','coherent','draw_valid','pause_seconds','gap','restarts','corrected_at','captures','correction_captures','forecast_before','forecast_after','start_snapshot','end_snapshot','saved_snapshot','series_config','model_before','fit_after','series_finished_at','initial','pending','water_meter_review')


def draw_rows(profiles):
    from .draw_calibration import series_for_export
    for profile,data in profiles.items():
        for s in series_for_export(data):
            cfg=s['config'];common={'series_id':s['id'],'profile':profile,'series_status':s['status'],'target':cfg['target'],'cold':cfg['cold'],'volume':cfg['volume'],'restarts':s.get('restarts',0),'series_config':cfg,'model_before':s.get('model_before'),'fit_after':s.get('fit_after'),'series_finished_at':iso(s.get('finished_at')),'initial':s['initial'],'water_meter_review':s.get('water_meter_review')}
            yield {**common,'step':0,'time':iso(s['started_at']),'started_at':iso(s['started_at']),'cumulative_liters':0,'gap':s.get('gap'),**s['initial']['fields'],'captures':s['initial']['captures'],'forecast_before':s['initial'].get('forecast_before'),'start_snapshot':s['initial']['snapshot'],'pending':s.get('pending')}
            for step in s['steps']:
                yield {**common,**step,**step['fields'],'step':step['index'],'time':iso(step['saved_at']),'started_at':iso(step['started_at']),'ended_at':iso(step['ended_at']),'saved_at':iso(step['saved_at']),'corrected_at':iso(step.get('corrected_at'))}


class Telemetry:
    def __init__(self,hass,entry):
        self.store=Store(hass,1,f'{DOMAIN}.telemetry.{entry.entry_id}')
        self.hass=hass;self.entry=entry;self.data={'events':[],'samples':[]};self.previous=None;self.dirty=False;self.last_flush=0;self.error=None;self.loaded=False
    async def load(self):
        loaded=await self.store.async_load()
        if isinstance(loaded,dict):self.data={'events':loaded.get('events',[])[-MAX_EVENTS:],'samples':loaded.get('samples',[])[-MAX_SAMPLES:],'last_observed_ts':loaded.get('last_observed_ts')}
        self.loaded=True
    def prune(self,now,days):
        cutoff=now-days*86400
        for key,cap in (('events',MAX_EVENTS),('samples',MAX_SAMPLES)):
            rows=self.data[key]; kept=[r for r in rows if (numeric(r.get('ts')) or 0)>=cutoff][-cap:]
            if len(kept)!=len(rows):self.data[key]=kept;self.dirty=True
    def event(self,core,event,detail=None):
        if not self.loaded:return
        s=core.current
        self.data['events'].append({'ts':s['ts'],'time':iso(s['ts']),'profile':core.config['profile'],'event':event,'cycle':(core.physical_cycle or {}).get('id'),'mode':s['mode'],'power':s.get('power'),'energy':s.get('energy'),'detail':detail})
        del self.data['events'][:-MAX_EVENTS];self.dirty=True
    def observe(self,core,restart=False):
        if not self.loaded:return
        s=core.current;d=core.db.data;v=core.values;now=s['ts'];options=d.get('telemetry_settings',{});days=options.get('log_days',30);minutes=options.get('log_minutes',5)
        fingerprint={'profile':core.config['profile'],'mode':s['mode'],'cycle':(core.physical_cycle or {}).get('id'),'pause':bool(s.get('compressor_pause')),'model':v.get('modell_typ'),'validation':tuple(v.get(k) for k in ('validierung_wp','validierung_abkuehlung','validierung_heizstab','validierung_kombi')),'fault':s.get('power') is None or s.get('room') is None or s.get('energy') is None,'draw':bool(v.get('entnahme_moeglich')),'operation':d.get('operation_mode'),'gap_count':(core.physical_cycle or {}).get('gap_count',0),'ts':now}
        old=self.previous; changed=len(self.data['events'])
        fingerprint['meter_report']=s.get('water_meter_report_ts')
        if fingerprint['meter_report'] is not None and (not old or old.get('meter_report')!=fingerprint['meter_report']):
            self.event(core,'water_meter_report',{k:s.get(k) for k in WATER_FIELDS})
        rates={field:{k:info.get('cooling',{}).get(k) for k in ('rate_k_h','decay_per_hour','count','validated')} for field,info in d.get('internal_models',{}).get('fields',{}).items()}
        fingerprint['rates']=rates
        if rates and (not old or old.get('rates')!=rates):self.event(core,'cooling_model_rates',rates)
        if restart and self.data.get('last_observed_ts') is not None:
            self.event(core,'ha_restart',{'cycle':fingerprint['cycle'],'cycle_status':(core.physical_cycle or {}).get('status'),'gap_seconds':(core.physical_cycle or {}).get('gap_seconds'),'last_observed_ts':self.data.get('last_observed_ts')})
        if old is None:
            self.event(core,'observation_start',{'mode':s['mode'],'compressor_pause':fingerprint['pause']})
        else:
            dt=now-old['ts']
            if dt>90 or dt<0:
                self.event(core,'observation_gap',{'from':iso(old['ts']),'seconds':dt})
                self.event(core,'observation_start',{'mode':s['mode'],'compressor_pause':fingerprint['pause']})
            if old['mode']!=fingerprint['mode']:
                self.event(core,'mode_change',{'from':old['mode'],'to':fingerprint['mode'],'contiguous':0<=dt<=90})
            for kind,flag in (('cooling',lambda f:f['mode']=='Standby' and not f['pause']),('compressor',lambda f:f['mode'] in ('Waermepumpe','Kombibetrieb') or f['pause']),('heater',lambda f:f['mode'] in ('Heizstab','Kombibetrieb'))):
                was,is_now=flag(old),flag(fingerprint)
                if was!=is_now:self.event(core,kind+('_start' if is_now else '_stop'),{'contiguous':0<=dt<=90,'physical_cycle':fingerprint['cycle'] if is_now else old['cycle']})
            for key,kind in (('cycle','cycle_change'),('pause','compressor_pause'),('model','model_change'),('validation','validation_change'),('fault','sensor_fault'),('operation','operation_change'),('gap_count','cycle_gap_change')):
                if old[key]!=fingerprint[key]:self.event(core,kind,{'from':old[key],'to':fingerprint[key]})
            if fingerprint['draw'] and not old['draw']:self.event(core,'suspected_draw',{'reason':'power_model_drop','confidence':'unconfirmed'})
        self.previous=fingerprint;self.data['last_observed_ts']=now
        samples=self.data['samples']
        sampled=False
        if options.get('enabled',False) and (not samples or now-samples[-1]['ts']>=minutes*60):
            reserve=getattr(core,'reserve_values',{})
            samples.append({**{k:s.get(k) for k in WATER_FIELDS},'ts':now,'time':iso(now),'profile':core.config['profile'],'mode':s['mode'],'operation':d.get('operation_mode'),'cycle':fingerprint['cycle'],'power':s.get('power'),'energy':s.get('energy'),'room':s.get('room'),'humidity':s.get('humidity'),'estimate':v.get('temperatur_geschaetzt'),'uncertainty':v.get('temperatur_unsicherheit'),'stable_runtime':core.pauses.stable_runtime(now),'reserve_status':reserve.get('status'),'reserve_liters':reserve.get('liters'),'zones':reserve.get('temperatures'),'cop':v.get('cop_geschaetzt'),'ua':v.get('waermeverlust_koeffizient'),'reference_predictions':getattr(core,'reference_live',{}),'compressor_pause':fingerprint['pause']})
            del samples[:-MAX_SAMPLES];self.dirty=True;sampled=True
        # Prune only when a record changed or configuration is edited.
        if sampled or len(self.data['events'])!=changed or now-self.last_flush>=300:self.prune(now,days)
    async def flush(self,now,force=False):
        if not self.loaded or not (force or now-self.last_flush>=300):return
        self.last_flush=now
        try:
            await self.store.async_save(self.data)
            if not (self.dirty or force):return
            p=extra_paths(self.entry)
            for key,field,name in (('events',EVENT_FIELDS,'ereignisse'),('samples',SAMPLE_FIELDS,'betriebsdaten')):
                await self.hass.async_add_executor_job(atomic_csv,self.hass.config.path(p[name]),list(self.data[key]),field)
        except Exception as exc:
            self.error=type(exc).__name__;self.dirty=True;return
        self.error=None;self.dirty=False
