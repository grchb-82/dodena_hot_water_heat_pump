import asyncio
import logging
from datetime import date, datetime
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util
from datetime import timedelta
from .const import DEFAULTS, DOMAIN, MAINTENANCE
from .storage import Database
from .instances import paths, name
from .quality import errors, valid_fit, quiet, training_rows, confidence
from .environment import sample as environment_sample, values as environment_values, warning_flags
from .settings import apply_saved, valid_parameters, present_recipients
from .model import numeric, classify, fit, display_estimate, valid
from .energy import advance, keys, init_stats
from .calibration import import_csv, merge
from .notifications import Notifications
from .calibration_schedule import mark, minutes
from .calibration_diagnostics import session_end, measurement_reason, measurement_report, restore_failure, label as calibration_label
from .thermal import observe
from .learning import train_report, provisional, early_valid
from .cooling import Cooling, learn_loss, loss_values
from .cooling_resume import checkpoint, restore
from . import cycle_continuity as cycles
from . import model_comparison as comparison
from . import reserve_runtime, draw_calibration, reference_comparison
from .telemetry import Telemetry
from .measurement_correction import confirm
from .internal_models import train as train_internal
from .reference import References, learn_hysteresis
from .water_meter import WaterMeter
from .cold_water import ColdWaterLearning, SOURCE_DOMAINS
from .reference_quality import review as review_endpoint_power
from .nfc import TagRouter, history, confirm_scan
from .csv_export import export
from .alerts import warning_message
from .pauses import CompressorPauses
from .profile_loader import scoped,resolve,profile_for
from .heat_sources import split,effective_heater,learn_heater,forecast,HEAT
from .profile_migration import migrate_references
from .model_ranges import range_values
from .operation import target_for,observe_supply,migrate,update_operation,next_program
from .extended_calibration import parse_draft,parse_field
from .source_calibration import train_sources,advance_interval,project_combined,cop_at
from .performance import Performance,maintenance_snapshot,compare
from homeassistant.helpers import device_registry as dr
from homeassistant.exceptions import HomeAssistantError
_LOG=logging.getLogger(__name__)

class Core:
    def __init__(self,hass,entry):
        self.hass=hass; self.entry=entry; self.config=resolve(DEFAULTS,entry.data,entry.options); self.profile=profile_for(self.config["profile"]); self.extended_draft={}; self.extended_text={}; self.extended_errors={}; self.extended_context={}; self.capture_generation=0; self.calibration_report={}; self.heater_since=None
        self.db=Database(hass,entry); self.lock=asyncio.Lock(); self.unsubs=[]; self.closed=False
        self.physical_cycle=None; self.pending_cycle=None
        self.telemetry=Telemetry(hass,entry); self._telemetry_restart=True; self.reserve_values={}; self.reference_live={}
        self.water_meter=WaterMeter()
        self.cold_water = ColdWaterLearning(self.config)
        self.current=None; self.cycle_start=None; self.heat_start=None; self.home=False; self.model=None; self.values={}; self.warnings={}; self.since={}; self.last_save=0
        self.signal=f'{DOMAIN}_{entry.entry_id}'; self.notifications=Notifications(self); self.tags=TagRouter(self.config.get("nfc_tags",{}),self.profile["modes"])
        self.performance=Performance(); self.maintenance_intervals={**MAINTENANCE,**self.profile.get("maintenance",{})}; self.maintenance_events=self.profile.get("maintenance_events",[]); self.pauses=CompressorPauses(); self.cooling=Cooling(); self.references=References(); self.start_context=None; self.csv_dirty=True; self.csv_error=None; self.last_export_attempt=0
    def read(self,key,unit=None):
        entity_id=self.config.get(key); s=self.hass.states.get(entity_id) if entity_id else None; return s.state if s and (unit is None or s.attributes.get('unit_of_measurement')==unit) else None
    def present_phones(self):
        def lookup(entity_id):
            state=self.hass.states.get(entity_id) if entity_id else None
            return state.state if state else None
        return present_recipients(self.config,lookup)
    def snapshot(self,now):
        p=numeric(self.read('power','W')); e=numeric(self.read('energy','kWh')); room=numeric(self.read('room','°C')); supply=self.read('supply')
        if p is not None and p<0: p=None
        if e is not None and e<0: e=None
        if room is not None and not -40<=room<=80: room=None
        mode=classify(p,supply,self.config); heater=effective_heater(self.db.data,self.config); wp,he=split(p,mode,heater)
        recent=scoped(self.db.data.get('rows',[]),self.config['profile'])[-1:]; t=recent[0]['water'] if recent and 0<=now.timestamp()-datetime.fromisoformat(recent[0]['time']).timestamp()<=900 else None
        expected=t is None or t<self.config['wp_limit']-1 or target_for(self.db.data,self.config)<=self.config['wp_limit']
        humidity=numeric(self.read('humidity','%')); humidity=humidity if humidity is not None and 0<=humidity<=100 else None
        meter=self.water_meter.sample(self.hass,self.config,now.timestamp())
        if self.cold_water.enabled:
            calibration = self.db.data.get('reserve_profiles', {}).get(self.config['profile'], {})
            self.cold_water.sample(self.hass, self.water_meter, now.timestamp(), bool(calibration.get('active')))
        verdict=self.water_meter.drop_verdict(self.db.data.get('thermal',{}).get('draw_candidate'))
        return dict(**meter,water_drop_verdict=verdict,humidity=humidity,ts=now.timestamp(),keys=keys(now),power=p,energy=e,room=room,supply=supply,mode=mode,wp_power=wp,heater_power=he,heater_nominal=heater,wp_expected=expected)
    async def start(self):
        await self.db.load(); apply_saved(self.config,self.db.data)
        self.cold_water.load(self.db.data)
        try:await self.telemetry.load()
        except Exception as exc:
            self.telemetry.error=type(exc).__name__
            _LOG.exception("Auxiliary telemetry load failed; existing store not overwritten")
        reserve_runtime.review_legacy_drop(self)
        # Before updating the energy baseline, recover known pre-release phase metadata.
        if not self.db.data.get('cycle_checkpoint_initialized'):
            if 'cycle_checkpoint' not in self.db.data:
                legacy=cycles.legacy_heating_checkpoint(self.db.data,self.config)
                if legacy:self.db.data['cycle_checkpoint']=legacy
            self.db.data['cycle_checkpoint_initialized']=True
        self.db.data.pop('confirmed_end_ts',None); self.db.data.pop('boost_pending',None); self.db.data.pop('boost_seen_heating',None); self.db.data["heat_interval"]={"valid":False,"wp":0.,"heater":0.,"loss":0.}; self.model=self.db.data.get("validated_model"); await self.import_data(); now=dt_util.now(); self.current=self.snapshot(now); environment_sample(self.db.data,None,self.current,self.config,False); self.home=bool(self.present_phones()); init_stats(self.db.data,now)
        baseline=self.db.data.get('energy_baseline')
        if baseline and self.current['energy'] is not None and self.current['energy']>=baseline['energy']:
            for i,period in enumerate(('tag','woche','monat','jahr')):
                if baseline['keys'][i]==self.current['keys'][i]: self.db.data['periods'][period]['total']+=self.current['energy']-baseline['energy']
        self.remember_energy()
        await self.db.save()
        if self.current['mode'] in ('Waermepumpe','Kombibetrieb'): self.cycle_start=now.timestamp()
        if self.current['mode'] in ('Waermepumpe','Heizstab','Kombibetrieb'): self.heat_start=now.timestamp()
        self.pauses.sample(self.db.data,None,self.current,now); self.restore_physical_cycle(); self.restore_cooling(); draw_calibration.restart(reserve_runtime.profile_state(self),draw_calibration.snapshot(self)); self.refresh(now); await self.db.save()
        await self.telemetry.flush(now.timestamp())
        watched = ('power', 'energy', 'room', 'humidity', 'supply', 'person', 'water_meter', 'water_flow')
        if self.cold_water.enabled:
            watched += tuple(SOURCE_DOMAINS)
        entities = [self.config.get(key) for key in watched]
        entities.extend(self.config.get('recipient_presence', {}).values())
        self.unsubs.append(async_track_state_change_event(self.hass, list(dict.fromkeys(filter(None, entities))), self.on_state))
        if self.cold_water.enabled:
            # The unchanged reports delimit isolated consumption episodes.
            from homeassistant.helpers.event import async_track_state_report_event

            self.unsubs.append(async_track_state_report_event(self.hass, [self.config['water_meter']], self.on_state))
        self.unsubs.append(async_track_time_interval(self.hass,self.on_tick,timedelta(seconds=30)))
        self.unsubs.append(self.hass.bus.async_listen('mobile_app_notification_action',self.on_reply))
        self.unsubs.append(self.hass.bus.async_listen('tag_scanned',self.on_tag))
    def restore_physical_cycle(self):
        d=self.db.data
        saved=d.get('cycle_checkpoint') or cycles.legacy_cooling_checkpoint(d.get('cooling_checkpoint'))
        self.pending_cycle=saved
        self.resume_physical_cycle()
        if self.pending_cycle is not None:
            d['cycle_checkpoint']=self.pending_cycle
        else:
            self.update_physical_cycle()

    def resume_physical_cycle(self):
        saved=self.pending_cycle
        if saved is None:return False
        reason,cycle=cycles.check_resume(saved,self.current,self.config)
        if reason=='awaiting_inputs':return False
        self.pending_cycle=None
        cycles.note(self.db.data,reason,self.current,cycle,saved)
        if cycle is None:return False
        self.physical_cycle=cycle
        if cycle['phase']=='heating':
            self.heat_start=cycle['start']; self.cycle_start=cycle.get('pump_start')
            self.performance.cycle=cycles.performance_checkpoint(saved,self.config['profile'])
            if cycle.pop('resumed_pause',False):
                self.pauses.active=True; self.pauses.started=self.current['ts']
                self.pauses.standby_since=self.current['ts'] if self.current['mode']=='Standby' else None
                self.current['compressor_pause']=True
        return True

    def update_physical_cycle(self,old=None):
        # Preserve a known checkpoint while sensor startup/availability is unresolved.
        if self.pending_cycle is None and self.physical_cycle is not None and old is not None:
            gap=self.current['ts']-old['ts']
            missing=self.current['mode'] in ('Unbekannt','Unklar') and not self.pauses.active
            if missing or not 0<=gap<=90:
                self.pending_cycle=self.db.data.get('cycle_checkpoint'); self.physical_cycle=None
        if self.pending_cycle is not None:
            if self.resume_physical_cycle():
                cycles.save_checkpoint(self.db.data,self.physical_cycle,self.current,self.config,self.performance.cycle)
                return
            if self.pending_cycle is not None:return
        kind=cycles.phase(self.current,self.pauses.active)
        if kind is None:
            self.physical_cycle=None
        elif self.physical_cycle is None or self.physical_cycle['phase']!=kind:
            self.physical_cycle=cycles.new_cycle(self.current,kind,self.cycle_start)
        else:
            cycles.observed_time(self.physical_cycle,old,self.current,self.pauses.active)
            if kind=='heating':self.physical_cycle['pump_start']=self.cycle_start
        cycles.save_checkpoint(self.db.data,self.physical_cycle,self.current,self.config,self.performance.cycle)

    def restore_cooling(self):
        d=self.db.data
        saved=d.get('cooling_checkpoint')
        if not restore(self.cooling,saved,self.current,self.config,d['rows']):
            if isinstance(saved,dict) and saved.get('session') and not (self.physical_cycle and self.physical_cycle.get('status')=='plausible_after_gap') and self.pending_cycle is None:
                session_end(d,saved['session'],saved.get('snapshot'),self.current,restore_failure(saved,self.current,self.config))
            self.cooling.sample(None,self.current,None,self.config['target'],self.config['hysteresis'])
        self.checkpoint_cooling()
    def checkpoint_cooling(self):
        self.db.data['cooling_checkpoint']=checkpoint(self.cooling,self.current,self.config)
    async def import_data(self):
        path=self.hass.config.path(paths(self.entry)[0])
        try: rows,skipped=await self.hass.async_add_executor_job(import_csv,path)
        except OSError:
            _LOG.warning('CSV import failed',exc_info=True); rows,skipped=[],0
        before=len(self.db.data['rows'])
        if merge(self.db.data['rows'],rows):
            self.db.data.pop('last_temperature_estimate',None)
            if not self.db.data.get('enabled',True):
                for r in self.db.data['rows'][before:]:r['learning_deferred']=self.db.data.get('learning_generation')
        self.db.data['rows'].sort(key=lambda r: datetime.fromisoformat(r['time']).timestamp()); self.db.data['import_skipped']=skipped
        # Repair before migrate() overwrites last_profile.
        migrated_references=migrate_references(self.db.data,self.config)
        migrate(self.db.data,self.config)
        self.db.data.setdefault('reference_profile_sources',{k:self.config.get(k) for k in ('power','energy')})
        if migrated_references:
            _LOG.info("Reassigned %s confirmed same-device reference(s) to %s",migrated_references,self.config["profile"])
        scope=self.config['profile']; d=self.db.data; prior=d.get('model_profile')
        if prior is not None and prior!=scope:
            if prior=='generic' and scope.startswith('ariston_') and self.config.get('legacy_green'):
                pass # confirmed same physical device, existing fit remains usable
            else:
                archive=d.setdefault('profile_models',{}); archive[prior]={'validated':self.model,'combined':d.get('combined_model')}
                saved=archive.get(scope,{}); self.model=saved.get('validated'); d['validated_model']=self.model; d['combined_model']=saved.get('combined');d.pop('thermal',None);d.pop('last_temperature_estimate',None);d.pop('confirmed_end_ts',None)
                for key in ('wp_validated','combo_validated','loss_model','cop_model','model_report','combined_report','internal_models','internal_models_error','comparison_models','comparison_report','comparison_error'):d.pop(key,None)
        d['model_profile']=scope
        await self.retrain(); await self.db.save(); self.csv_dirty=True; await self.export_data()
    async def retrain(self):
        try:
            self.calibration_report=await self.hass.async_add_executor_job(measurement_report,list(self.db.data['rows']),dict(self.config))
        except Exception:
            self.calibration_report={}
            _LOG.exception('Calibration diagnostics failed')
        try:
            self.db.data['comparison_report']=await self.hass.async_add_executor_job(comparison.report,scoped(self.db.data['rows'],self.config['profile']),scoped(self.db.data.get('references',[]),self.config['profile']))
            self.db.data.pop('comparison_error',None)
        except Exception as exc:
            self.db.data['comparison_error']=type(exc).__name__
            _LOG.exception('Model comparison diagnostics failed')
        if not self.db.data.get('enabled',True):
            rows=training_rows(self.db.data,scoped(self.db.data['rows'],self.config['profile']))
            target=min(self.config['target'],self.config['wp_limit'])
            self.db.data['wp_validated']=valid_fit(self.model,rows,target)
            self.db.data['combo_validated']=valid_fit(self.db.data.get('combined_model'),project_combined(rows,self.config),target)
            return
        rows=list(self.db.data['rows'])
        # Explicitly different device profiles must not train the current model. Legacy rows remain eligible.
        rows=scoped(rows,self.config['profile'])
        if self.model and 'type' not in self.model:self.model={**self.model,'type':'Linear mit Raumtemperatur' if self.model.get('c',0) else 'Linear'}
        if self.model and not any(k in self.model for k in ('validated_until','trained_until')) and rows:
            self.model={**self.model,'validated_until':max(datetime.fromisoformat(r['time']).timestamp() for r in rows)}
        self.model, report=await self.hass.async_add_executor_job(train_report,rows,self.model,scoped(self.db.data.get("references",[]),self.config["profile"]),min(self.config["target"],self.config["wp_limit"]))
        self.db.data['validated_model']=self.model
        self.db.data['model_report']=report
        self.db.data['loss_model']=await self.hass.async_add_executor_job(learn_loss,rows,self.config['volume'])
        learned,n=learn_hysteresis(rows,self.config['target'],self.config['hysteresis'])
        self.db.data['hysteresis_learned']=learned; self.db.data['hysteresis_count']=n
        self.db.data['cop_model']=await self.hass.async_add_executor_job(train_sources,rows,self.config['volume'])
        combined=project_combined(rows,self.config); self.db.data['combined_model'],self.db.data['combined_report']=await self.hass.async_add_executor_job(train_report,combined,self.db.data.get('combined_model'),(),min(self.config['target'],self.config['wp_limit']))
        self.db.data['wp_validated']=valid_fit(self.model,rows,min(self.config['target'],self.config['wp_limit']))
        self.db.data['combo_validated']=valid_fit(self.db.data.get('combined_model'),combined,min(self.config['target'],self.config['wp_limit']))
        # Experimental training must not prevent the primary model from updating.
        if self.profile['calibration_fields']:
            try:
                self.db.data['internal_models']=await self.hass.async_add_executor_job(train_internal,rows,self.config)
                self.db.data.pop('internal_models_error',None)
            except Exception as exc:
                self.db.data['internal_models_error']=type(exc).__name__
                _LOG.exception('Internal parallel model training failed; primary model retained')
        else:
            self.db.data.pop('internal_models',None);self.db.data.pop('internal_models_error',None)
        try:
            await reserve_runtime.refit(self)
        except Exception:
            _LOG.exception('Reserve fit failed; stored draw measurements retained')
        try:
            self.db.data['reference_comparison_report']=await self.hass.async_add_executor_job(reference_comparison.report,rows,scoped(self.db.data.get('references',[]),self.config['profile']),min(self.config['target'],self.config['wp_limit']))
            self.db.data.pop('reference_comparison_error',None)
        except Exception as exc:
            self.db.data['reference_comparison_error']=type(exc).__name__
            _LOG.exception('Reference comparison fit failed; active model retained')
        try:
            self.db.data['comparison_models']=await self.hass.async_add_executor_job(comparison.fit_candidates,rows,dict(self.config))
        except Exception as exc:
            self.db.data['comparison_error']=type(exc).__name__
            _LOG.exception('Parallel candidate fit failed')
    async def export_data(self):
        self.last_export_attempt=dt_util.now().timestamp()
        try:
            self.db.data.setdefault('comparison_report',{})['references']=await self.hass.async_add_executor_job(comparison.reference_review,scoped(self.db.data['rows'],self.config['profile']),scoped(self.db.data.get('references',[]),self.config['profile']))
        except Exception:
            _LOG.exception('Automatic reference review failed')
        if self.db.data.get('enabled',True):
            try:
                self.db.data['reference_comparison_report']=await self.hass.async_add_executor_job(reference_comparison.report,scoped(self.db.data['rows'],self.config['profile']),scoped(self.db.data.get('references',[]),self.config['profile']),min(self.config['target'],self.config['wp_limit']))
                self.db.data.pop('reference_comparison_error',None)
            except Exception as exc:self.db.data['reference_comparison_error']=type(exc).__name__
        path=self.hass.config.path(paths(self.entry)[1])
        try:
            await self.hass.async_add_executor_job(export,path,list(self.db.data['rows']),list(self.db.data.get('references',[])),dict(self.config))
        except Exception as exc:
            self.csv_error=type(exc).__name__; self.csv_dirty=True
            _LOG.exception('CSV export failed; internal data preserved')
            return False
        self.csv_error=None; self.csv_dirty=False
        try:
            await reserve_runtime.export_draw(self)
            self.db.data.pop('draw_export_error',None)
        except Exception as exc:
            self.db.data['draw_export_error']=type(exc).__name__
            _LOG.exception('Draw CSV export failed; stored measurements retained')
        return True
    async def export_now(self):
        async with self.lock:
            ok=await self.export_data(); now=dt_util.now(); self.sample(now); self.refresh(now); await self.telemetry.flush(now.timestamp(),True)
            if not ok:raise HomeAssistantError('CSV-Export fehlgeschlagen; interne Messungen bleiben erhalten')
    async def export_calibration_card(self):
        from homeassistant.helpers import entity_registry as er
        from .calibration_card import build_card,write_card
        registry=er.async_get(self.hass)
        def lookup(domain,key):return registry.async_get_entity_id(domain,DOMAIN,f'{self.entry.entry_id}_{key}')
        card=build_card(name(self.entry),self.profile['calibration_fields'],lookup)
        if not lookup('button','extended_save' if self.profile['calibration_fields'] else 'messung_speichern'):raise HomeAssistantError('Kalibrierungsentitäten fehlen im Entitätsregister')
        path='dodena_kalibrierungskarte_'+self.entry.entry_id+'.yaml'
        try:await self.hass.async_add_executor_job(write_card,self.hass.config.path(path),card)
        except OSError as exc:raise HomeAssistantError('Kalibrierungskarte konnte nicht geschrieben werden') from exc
        await self.hass.services.async_call('persistent_notification','create',{'title':name(self.entry)+' · Kalibrierungskarte','message':'Datei: /config/'+path+' – Inhalt im Dashboard als manuelle Karte einfügen.','notification_id':self.signal+'_calibration_card'},blocking=True)
    async def export_dashboard_cards(self):
        from homeassistant.helpers import entity_registry as er
        from .dashboard_cards import cards
        from .calibration_card import write_card
        registry=er.async_get(self.hass)
        def lookup(domain,key):return registry.async_get_entity_id(domain,DOMAIN,f'{self.entry.entry_id}_{key}')
        result=cards(name(self.entry),self.profile['calibration_fields'],lookup,self.maintenance_intervals,self.maintenance_events)
        if not result:raise HomeAssistantError('Keine Dashboard-Entitäten gefunden')
        paths_written=[]
        try:
            for key,card in result.items():
                path=f'dodena_dashboard_{self.entry.entry_id}_{key}.yaml'
                await self.hass.async_add_executor_job(write_card,self.hass.config.path(path),card)
                paths_written.append('/config/'+path)
        except OSError as exc:raise HomeAssistantError('Dashboard-Export fehlgeschlagen; vorhandene Dateien können bereits aktualisiert sein') from exc
        await self.hass.services.async_call('persistent_notification','create',{'title':name(self.entry)+' · Dashboard-Karten','message':'\n'.join(paths_written),'notification_id':self.signal+'_dashboard_cards'},blocking=True)
    async def recalculate_model(self):
        async with self.lock:
            await self.retrain(); now=dt_util.now(); self.sample(now); self.refresh(now); await self.db.save()
    async def snooze_maintenance(self):
        async with self.lock:
            now=dt_util.now(); self.db.data['maintenance_snoozed_until']=now.timestamp()+86400
            await self.db.save(); self.refresh(now); await self.alerts(now)

    async def learn_wc_flush(self):
        async with self.lock:
            if self.closed or reserve_runtime.running(self):
                raise HomeAssistantError('WC-Lernen ist während einer Entnahmemessung nicht verfügbar.')
            now = dt_util.now()
            self.sample(now)
            armed = self.cold_water.arm(self.water_meter, now.timestamp())
            self.refresh(now)
            if not armed:
                raise HomeAssistantError('WC-Lernen benötigt einen ruhigen, aktuellen Gesamtwasserzähler und freie Geräte.')

    async def on_state(self,event): await self.update()
    async def on_tick(self,now): await self.update()
    async def on_reply(self,event):
        async with self.lock:
            if self.closed or not self.notifications.token or event.data.get('action') not in (self.notifications.token,self.notifications.token+'_SKIP',self.notifications.token+'_NO_DRAW'):return
            now=dt_util.now(); self.sample(now); await self.notifications.reply(event.data,now); self.refresh(now); await self.db.save()
    def remember_energy(self):
        if self.current['energy'] is not None:
            self.db.data['energy_baseline']={'energy':self.current['energy'],'keys':self.current['keys']}
    def sample(self,now):
        old=self.current; self.current=self.snapshot(now); self.home=bool(self.present_phones())
        observe_supply(self.db.data,old,self.current)
        advance_interval(self.db.data,old,self.current,self.values.get('waermeverlust_leistung'))
        if self.current['mode']=='Heizstab':
            if not old or old['mode']!='Heizstab' or self.current['ts']-old['ts']>90 or self.heater_since is None:self.heater_since=self.current['ts']
            if self.db.data.get('enabled',True) and old and self.current['ts']>old['ts']:learn_heater(self.db.data,self.current,self.config,self.current['ts']-self.heater_since)
        else:self.heater_since=None
        was_paused=self.pauses.active
        previous_segment_runtime=self.pauses.stable_runtime(now.timestamp())
        resumed=self.pauses.sample(self.db.data,old,self.current,now)
        self.current['compressor_resumed']=resumed
        self.current['compressor_pause']=self.pauses.active
        self.current['compressor_resume_segment']=self.pauses.segment_resumed
        environment_sample(self.db.data,old,self.current,self.config,self.pauses.active)
        advance(self.db.data,old,self.current,now); self.performance.sample(self.db.data,old,self.current,now,self.config); self.remember_energy()
        mode=self.current['mode']; prev=old['mode'] if old else None
        estimate=self.db.data.get('last_temperature_estimate')
        prev_session=self.cooling.session
        if not old or mode!=prev or not 0<=now.timestamp()-old['ts']<=90 or any(self.current.get(k) is None for k in ('power','room')) or self.current.get('supply')!=old.get('supply') or self.pauses.active or resumed:
            self.capture_generation+=1
        self.cooling.sample(old,self.current,estimate,target_for(self.db.data,self.config,now),self.config['hysteresis'])
        if prev_session and prev_session!=self.cooling.session:
            session_end(self.db.data,prev_session,old,self.current)
        self.checkpoint_cooling()
        if self.cooling.start_reference and not resumed:self.start_context=self.cooling.start_reference
        elif mode!='Waermepumpe' or prev!='Waermepumpe': self.start_context=None
        if mode!=prev or self.cooling.session!=prev_session:self.db.data['manual_no_draw']=False
        if mode in ('Waermepumpe','Kombibetrieb'):
            if (prev not in ('Waermepumpe','Kombibetrieb') and not resumed) or self.cycle_start is None or (old and now.timestamp()-old['ts']>90):self.cycle_start=now.timestamp()
        elif not self.pauses.active:self.cycle_start=None
        old_refs=self.db.data.get('references',[]); last_ref=old_refs[-1].get('ts') if old_refs else None
        selected=self.db.data.get('operation_mode','unknown')
        target=target_for(self.db.data,self.config,now)
        if reserve_runtime.running(self) or not self.db.data['enabled'] or resumed or (mode=='Waermepumpe' and was_paused) or target>self.config['wp_limit'] or self.db.data.get('protection_state') or selected in ('off','p1','p2','p1_p2','boost'):
            self.references=References()
            self.db.data.pop('confirmed_end_ts',None)
        else:
            ref_config={**self.config,'target':target}
            self.references.sample(self.db.data,old,self.current,self.pauses.stable_runtime(now.timestamp()) if mode=='Waermepumpe' else previous_segment_runtime,estimate,ref_config,self.cooling.start_reference if not self.pauses.active else None)
        refs=self.db.data.get('references',[])
        if refs and refs[-1].get('ts')!=last_ref:
            air=refs[-1].get('air_proxy')
            refs[-1].update(profile=self.config['profile'],operation_mode=self.db.data.get('operation_mode','unknown'),outside_air_range=air is not None and not self.config['air_min']<=air<=self.config['air_max']);self.csv_dirty=True
        if mode in ('Waermepumpe','Heizstab','Kombibetrieb') or self.pauses.active:
            if self.heat_start is None:self.heat_start=now.timestamp()
        else:self.heat_start=None
        self.update_physical_cycle(old)
        draw_calibration.observe(reserve_runtime.profile_state(self),draw_calibration.snapshot(self))
        previous_operation=self.db.data.get("operation_mode","unknown")
        update_operation(self.db.data,self.config,old,self.current,now,estimate,self.pauses.active)
        history(self.db.data,previous_operation,self.db.data.get("operation_mode","unknown"),self.db.data.get("operation_origin"),now)
        return prev!=mode and mode in HEAT and not resumed
    async def update(self):
        async with self.lock:
            if self.closed:return
            now=dt_util.now(); old_home=self.home; start=self.sample(now)
            if start and self.notifications.token and self.notifications.request_mode!=self.current['mode']: await self.notifications.clear()
            await self.confirm_meter_intervals()
            await self.review_draw_meter()
            previous_request=self.db.data.get('last_request_or_measurement')
            await self.notifications.tick(now,start or (self.home and not old_home))
            if self.cold_water.dirty or self.db.data.get('last_request_or_measurement') != previous_request:
                await self.db.save()
                self.cold_water.dirty = False
                self.last_save = now.timestamp()
            self.refresh(now)
            if self.csv_dirty and now.timestamp()-self.last_export_attempt>=60:
                await self.db.save(); await self.export_data(); self.refresh(now)
            await self.alerts(now)
            await self.telemetry.flush(now.timestamp())
            if now.timestamp()-self.last_save>=60:
                await self.db.save(); self.last_save=now.timestamp()
    async def confirm_meter_intervals(self):
        rows=self.water_meter.resolve_rows(scoped(self.db.data['rows'],self.config['profile']))
        if not rows:return
        previous=[dict(row) for row in rows]
        for row in rows:
            row['no_draw']=True
            row['no_draw_origin']='whole_house_meter_zero_reported'
            pending=row['water_no_draw_pending']
            row['water_meter_confirmation']=self.water_meter.interval_evidence(pending['start'],pending['end'])
            row.pop('water_no_draw_pending',None)
        try:await self.db.save()
        except Exception:
            for row,old in zip(rows,previous):row.clear();row.update(old)
            _LOG.exception('Meter interval confirmation not saved')
            return
        self.csv_dirty=True
        try:await self.retrain()
        except Exception:_LOG.exception('Meter interval confirmed; retraining failed')

    async def review_draw_meter(self):
        if not self.water_meter.valid:return
        state=reserve_runtime.profile_state(self)
        series=(state.get('series') or [None])[-1]
        if not series or series.get('water_meter_review'):return
        result=self.water_meter.series_review(series)
        if result is None:return
        series['water_meter_review']=result
        try:await self.db.save()
        except Exception:
            series.pop('water_meter_review',None)
            _LOG.exception('Meter draw-series review not saved')
            return
        self.telemetry.event(self,'draw_meter_review',result)
        try:await reserve_runtime.export_draw(self)
        except Exception:_LOG.exception('Meter draw-series review export failed')

    def runtime(self,now):return max(0,now.timestamp()-self.cycle_start) if self.cycle_start is not None else -1
    def no_draw_available(self,now):
        if self.pauses.active or self.pending_cycle is not None:return False
        return bool((self.db.data.get('rows') and self.db.data.get('heat_interval',{}).get('valid') and self.current['mode'] in HEAT) or (self.cooling.session and self.cooling.last_measurement) or (self.start_context and self.start_context.get('previous_measurement') and 0<=self.runtime(now)<=120))
    async def record(self,t,now,request,device,request_cycle,no_draw=False,extended=None):
        if reserve_runtime.running(self):raise HomeAssistantError('Entnahmekalibrierung läuft; bitte die Entnahmekarte verwenden')
        s=self.current; d=self.db.data
        before,before_quality,before_uncertainty,_=observe(d,scoped(d['rows'],self.config['profile']),self.model,s,self.pauses.stable_runtime(now.timestamp()),self.config)
        active=self.model or provisional(training_rows(d,scoped(d['rows'],self.config['profile'])),scoped(d.get('references',[]),self.config['profile']),self.config['target'])
        row=dict(time=now.isoformat(),water=t,power=s['power'],room=s['room'],mode=s['mode'],runtime=self.runtime(now),request=request,device=device,usable=s['mode']=='Waermepumpe' and request_cycle==self.cycle_start and s['power'] is not None and s['room'] is not None,estimate_before=before,error_before=round(before-t,2),model_type=active.get('type','Linear'),source='manual' if device=='manuell in HA' else 'push')
        row.update(physical_cycle=(self.physical_cycle or {}).get('id'),cycle_gap_seconds=(self.physical_cycle or {}).get('gap_seconds',0),cycle_gap_count=(self.physical_cycle or {}).get('gap_count',0),estimate_version='0.1.20',estimate_quality=before_quality,estimate_uncertainty=before_uncertainty)
        if not d.get('enabled',True):row['learning_deferred']=d.get('learning_generation')
        row['stable_runtime']=self.pauses.stable_runtime(now.timestamp())
        row['heat_runtime']=max(0.,now.timestamp()-self.heat_start) if self.heat_start is not None else -1
        row['combo_eligible']=bool(s['mode']=='Kombibetrieb' and self.cycle_start is not None and request_cycle==self.cycle_start and row['stable_runtime']>=60 and s.get('wp_power') is not None and s.get('room') is not None and s['heater_nominal']>0 and t<=self.config['wp_limit'])
        row.update(profile=self.config['profile'],operation_mode=d.get('operation_mode','unknown'),operation_origin=d.get('operation_origin','not_confirmed'),wp_power=s.get('wp_power'),heater_power=s.get('heater_power'),energy=s.get('energy'),effective_target=target_for(d,self.config),anti_enabled=d.get('anti_enabled',False))
        interval=d.get('heat_interval',{})
        row.update(heat_no_draw=bool(no_draw and d['rows']),heat_interval_valid=bool(interval.get('valid')),interval_wp_wh=interval.get('wp'),interval_heater_wh=interval.get('heater'),interval_loss_wh=interval.get('loss'))
        row['comparison_predictions']=self.comparison_forecasts(s,now,active) if extended is None else {}
        if extended is None:
            row.update(await self.measurement_metadata(s,before,now,active))
        if extended is not None:
            row.update(extended,source='extended')
            capture=self.extended_context.get('display',{}); captured_power=capture.get('power'); age=now.timestamp()-capture.get('ts',now.timestamp())
            if capture.get('estimate_before') is not None:
                row.update(estimate_before=capture['estimate_before'],error_before=round(capture['estimate_before']-t,2),estimate_quality=capture.get('estimate_quality'),estimate_uncertainty=capture.get('estimate_uncertainty'))
            from .extended_calibration import stable_capture
            stable=stable_capture(self.extended_context,s,now.timestamp()) and all(x.get('generation')==self.capture_generation for x in self.extended_context.values())
            row.update(extended_delay_s=round(age,1),display_power=captured_power,display_capture_time=capture.get('ts'),field_capture_times={k:x.get('ts') for k,x in self.extended_context.items()},extended_conditions_stable=stable)
            row['field_captures']={k:{**{key:x.get(key) for key in ('ts','power','room','mode','runtime','stable_runtime','cooling_session','cooling_room_integral')},'continuous':x.get('generation')==self.capture_generation and 0<=now.timestamp()-x['ts']<=120 and x.get('mode')==s['mode']} for k,x in self.extended_context.items()}
            if stable:row['comparison_predictions']=capture.get('comparison_predictions',{})
            # Keep metadata at the display submission instant; do not generate
            # a hindsight forecast when the extended measurement is saved.
            row.update(capture.get('v017_metadata',{}))
            if not stable:row.pop('reference_comparison',None)
            if not stable:row.update(usable=False,combo_eligible=False,heat_no_draw=False)
            if not all(x['continuous'] for x in row['field_captures'].values()):no_draw=False
        row.update(self.cooling.metadata(no_draw))
        row.update(self.water_meter.metadata())
        if row.get('no_draw'):row['no_draw_origin']='manual'
        elif self.config.get('water_auto_no_draw') and self.config.get('water_meter') and self.water_meter.valid and s['mode']=='Standby' and self.cooling.session and self.cooling.last_measurement and row.get('extended_conditions_stable') is not False:
            previous=next((r for r in reversed(d['rows']) if r.get('time')==self.cooling.last_measurement and r.get('cooling_session')==self.cooling.session and r.get('profile') in (None,self.config['profile'])),None)
            if previous and previous.get('extended_conditions_stable') is not False and all(x.get('continuous') for x in row.get('field_captures',{}).values()):
                start=datetime.fromisoformat(previous['time']).timestamp()
                captures=previous.get('field_captures') or {}
                capture_times=[numeric(x.get('ts')) for x in captures.values() if isinstance(x,dict)]
                start=min([start]+[x for x in capture_times if x is not None])
                row['water_no_draw_pending']={'source':self.config['water_meter'],'start':start,'end':now.timestamp()}
        row['start_no_draw']=bool(no_draw and self.start_context and self.start_context.get('previous_measurement') and s['mode']=='Waermepumpe' and 0<=self.runtime(now)<=120)
        row['start_cycle']=str(self.cycle_start) if row['start_no_draw'] else None
        row['target_at_measurement']=self.config['target']; row['hysteresis_at_measurement']=self.config['hysteresis']
        row.update(humidity=s.get('humidity'),air_proxy=s.get('air_proxy'),outside_air_range=s.get('air_proxy') is not None and not self.config['air_min']<=s['air_proxy']<=self.config['air_max'])
        row['weight']=1.0
        row['model_eligible']=valid(row); row['provisional_eligible']=early_valid(row)
        d['rows'].append(row)
        clock_keys=('calibration_phase_times','last_request_or_measurement')
        previous={k:(dict(d[k]) if isinstance(d[k],dict) else d[k]) for k in clock_keys if k in d}
        mark(d,s['mode'],now.timestamp())
        try: await self.db.save()
        except Exception:
            d['rows'].pop()
            for k in clock_keys:
                if k in previous:d[k]=previous[k]
                else:d.pop(k,None)
            raise
        self.cooling.measured(row); self.checkpoint_cooling(); d['manual_no_draw']=False; d['heat_interval']={'valid':True,'wp':0.,'heater':0.,'loss':0.}
        d.pop('last_temperature_estimate',None)
        try: await self.retrain()
        except Exception: _LOG.exception('Model training failed; measurement saved')
        self.csv_dirty=True; await self.export_data()
    def comparison_forecasts(self,snapshot,now,active=None):
        d=self.db.data; rows=scoped(d['rows'],self.config['profile'])
        try:
            if active is None:active=self.model or provisional(training_rows(d,rows),scoped(d.get('references',[]),self.config['profile']),self.config['target'])
            return comparison.forecasts(d,rows,active,snapshot,self.runtime(now),self.pauses.stable_runtime(now.timestamp()),self.physical_cycle,self.config)
        except Exception:
            _LOG.exception('Experimental prediction failed; calibration retained')
            return {}
    async def measurement_metadata(self,snapshot,estimate,now,active=None,observer=None):
        try:
            if active is None:
                rows=scoped(self.db.data['rows'],self.config['profile'])
                active=self.model or provisional(training_rows(self.db.data,rows),scoped(self.db.data.get('references',[]),self.config['profile']),self.config['target'])
            return await self.hass.async_add_executor_job(reserve_runtime.measurement_metadata,self,snapshot,estimate,now,active,observer)
        except Exception:
            _LOG.exception('Extended CSV snapshot failed; primary calibration retained')
            return {}
    def refresh(self,now):
        s=self.current; d=self.db.data; c=self.config; mode=s['mode']; day=d['periods']['tag']; rows=d['rows']; m=self.model
        temperature, quality, uncertainty, draw = observe(d,scoped(rows,c['profile']),m,s,self.pauses.stable_runtime(now.timestamp()),c)
        d['last_temperature_estimate']=temperature
        v=dict(betriebszustand="Wärmepumpe" if mode=="Waermepumpe" else mode,leistung=s['power'],raumtemperatur=s['room'],energie_quelle=s['energy'],stromversorgung=s['supply'],solltemperatur=c['target'],temperatur_geschaetzt=temperature,temperatur_letzte=rows[-1]['water'] if rows else None,modell_status=quality,modell_mae=round(m['mae'],2) if m else None,messungen=len(rows),messungen_gueltig=sum(valid(r) for r in rows),heizphase_min=round((now.timestamp()-self.heat_start)/60,1) if self.heat_start is not None else 0,kalibrierung_aktiv=d['enabled'],ueberwachung=d['monitor'])
        cop=cop_at(d.get('cop_model',{}),s['room'],temperature,c['cop_initial']); target=target_for(d,c,now)
        program,program_h=next_program(now,c,d.get('operation_mode','unknown'))
        selected=d.get('operation_mode','unknown'); budget=max(0,c['time_w']-v['heizphase_min']/60) if selected=='auto' else program_h
        fc=forecast(temperature,target,{**c,'heater_power':s['heater_nominal']},cop,selected,wp_power=c['nominal_wp_power'],heater_only=mode=='Heizstab' and (temperature>=c['wp_limit'] or d.get('protection_state')=='frost' or (s.get('air_proxy') is not None and not c['air_min']<=s['air_proxy']<=c['air_max'])),budget=budget)
        eta_h,eta_kwh=fc['hours'],fc['energy']; v.update(restheizdauer_wp=fc['wp_hours'],restheizdauer_heizstab=fc['heater_hours'],restenergie_wp=fc['wp_kwh'],restenergie_heizstab=fc['heater_kwh'],prognose_status=fc['status'])
        v.update(temperaturgrenze_status='Sollwert oberhalb WP-Grenze' if selected=='green' and c['target']>c['wp_limit'] else 'Sollwert oberhalb Heizstabgrenze' if c['target']>c['heater_limit'] else 'Plausibel',ansaugluftbereich_status='Raumtemperatur als Näherung außerhalb Bereich' if s['room'] is not None and not c['air_min']<=s['room']<=c['air_max'] else 'Raumtemperatur im Bereich' if s['room'] is not None else 'Unbekannt',programm_naechstes=program,programm_restzeit=program_h,schutzmodus=d.get('protection_state'),boost_status='Bestätigung nötig' if d.get('boost_confirmation_needed') else d.get('operation_origin','not_confirmed'),time_w_rest=round(max(0,c['time_w']-v['heizphase_min']/60),2) if d.get('operation_mode')=='auto' else None,anti_enabled=d.get('anti_enabled',False),modell_kombi_status=d.get('combined_model',{}).get('type') if d.get('combined_model') else 'Nicht validiert',messungen_kombi_geeignet=len(project_combined(scoped(rows,c['profile']),c)),heizstab_kalibrierfaktor=d.get('cop_model',{}).get('heater_factor'))
        v.update(errors(scoped(rows,c['profile'])))
        v.update(environment_values(d,s,c))
        v['ansaugluftbereich_status']=v['umgebung_status']
        v.update(temperatur_vertrauen=confidence(quality,mode),validierung_wp='Validiert' if d.get('wp_validated') else 'Nicht validiert',validierung_abkuehlung='Validiert' if d.get('loss_model',{}).get('validated') else 'Nicht validiert',validierung_heizstab='Validiert' if d.get('cop_model',{}).get('heater_validated') else 'Nicht validiert',validierung_kombi='Validiert' if d.get('combo_validated') else 'Nicht validiert')
        v['heizstab_ersatzbetrieb']='Möglich / Luftgrenze' if selected=='green' and mode in ('Heizstab','Kombibetrieb') and s.get('air_proxy') is not None and not c['air_min']<=s['air_proxy']<=c['air_max'] else 'Nicht erkannt'
        v.update(push_heating=d.get('push_heating',False),push_cooling=d.get('push_cooling',False))
        v.update(geraeteprofil=self.profile['label'],betriebsart_virtuell=d.get('operation_mode','unknown'),zieltemperatur_effektiv=target,leistung_wp=s.get('wp_power'),leistung_heizstab=s.get('heater_power'),heizstab_leistung_gelernt=d.get('heater_learned'),cop_geschaetzt=round(cop,2),cop_status='Vorläufig gelernt' if d.get('cop_model',{}).get('cop') else 'Annahme / Referenzwert',restheizdauer=eta_h,restenergie=eta_kwh,lernphase_geraet='Möglich' if now.timestamp()<d.get('learning_until',0) else 'Nicht beobachtet',energie_wp_anteil=round(d.get('source_energy',{}).get('wp',0.),4),energie_heizstab_anteil=round(d.get('source_energy',{}).get('heater',0.),4),messungen_heizstab=sum(r.get('mode')=='Heizstab' for r in rows),messungen_kombi=sum(r.get('mode')=='Kombibetrieb' for r in rows),messungen_erweitert=sum(r.get('source')=='extended' for r in rows))
        fault=self.profile.get('fault_codes',{}).get(d.get('fault_code'),{})
        v.update(fehlercode=d.get('fault_code') or None,fehlerbeschreibung=fault.get('meaning'),fehler_empfehlung=fault.get('action'))
        profile_rows=scoped(rows,c['profile'])
        for field in ('display','L1','L2','L3','L4','L5'):
            v['letzte_'+field]=next((r[field] for r in reversed(profile_rows) if r.get(field) is not None),None)
        for period,bucket in d['periods'].items():
            v['energie_wp_anteil_'+period]=round(bucket.get('source_wp',0.),4); v['energie_heizstab_anteil_'+period]=round(bucket.get('source_heater',0.),4)
        v.update(self.pauses.values(d,now,day['wp_seconds'],mode not in ('Unbekannt','Unklar') or self.pauses.active))
        v['kompressor_stabil_min']=round(max(0,self.pauses.stable_runtime(now.timestamp()))/60,1)
        if self.pauses.active:v['betriebszustand']='Kompressorpause – Heizstab aktiv' if mode=='Heizstab' else 'Kompressorpause – mögliche Abtauung'
        v.update(modell_unsicherheit=uncertainty, entnahme_moeglich=draw, messanfrage_offen=bool(self.notifications.token), messanfrage_letzte=d.get("last_request"), messung_letzte=rows[-1]["time"] if rows else None)
        loss=d.get('loss_model',{'u':1.0,'count':0,'cycles':0,'status':'Annahme / nicht kalibriert'})
        hysteresis=c['hysteresis']
        watts,rate,eta=loss_values(temperature,s['room'],c['volume'],loss['u'],target,hysteresis,mode=='Standby' and d.get('operation_mode') not in ('off','p1','p2','p1_p2'))
        active=m or provisional(training_rows(d,scoped(rows,c['profile'])),scoped(d.get('references',[]),c['profile']),c['target'])
        comparison.model_switch(d,c['profile'],active.get('type','Linear'),d.get('wp_validated',False),now.timestamp())
        v.update(waermeverlust_koeffizient=round(loss['u'],3),waermeverlust_leistung=round(watts,1) if watts is not None else None,abkuehlrate=round(rate,3) if rate is not None else None,abkuehlmodell_status=loss['status'],abkuehlintervalle=loss['count'],messungen_abkuehlung=sum(r.get('mode')=='Standby' for r in rows),messungen_heizung=sum(r.get('mode')=='Waermepumpe' for r in rows),schalthysterese=round(hysteresis,2),schalthysterese_status='Manuell eingestellt',schalthysterese_gelernt=round(d['hysteresis_learned'],1) if d.get('hysteresis_count',0)>=3 else None,einschalttemperatur=round(target-hysteresis,2) if d.get('operation_mode') not in ('off','p1','p2','p1_p2') else None,naechster_heizbeginn=round(eta,2) if eta is not None else None,modell_typ=active.get('type','Linear'),modell_max_fehler=round(m['maximum_error'],2) if m and m.get('maximum_error') is not None else None,modell_r2=round(m['r2'],3) if m and m.get('r2') is not None else None,modell_kalibrierbereich=f"{active['pmin']:.0f}–{active['pmax']:.0f} W",modell_referenzpunkte=len(d.get('references',[])),modell_referenzpunkte_manuell=sum(r.get('source')=='manual' or r.get('source')=='push' or 'source' not in r for r in rows),csv_status='Fehler: '+self.csv_error if self.csv_error else 'Ausstehend' if self.csv_dirty else 'Aktuell')
        v.update(range_values(active,training_rows(d,profile_rows),scoped(d.get('references',[]),c['profile'])))
        from .coverage import temperature_coverage
        coverage=temperature_coverage(training_rows(d,profile_rows),min(c['target'],c['wp_limit']))
        v['modell_temperaturabdeckung']='Ausreichend' if coverage['complete'] else 'Lückenhaft'
        for period,p in d['periods'].items():
            v[f'verbrauch_{period}']=round(p['total'],4)
            for b in ('waermepumpe','heizstab','kombiniert','sonstige'):v[f'verbrauch_{b}_{period}']=round(p[b],4)
            for b,k in [('waermepumpe','wp_seconds'),('heizstab','heater_seconds'),('heizung','heat_seconds')]:v[f'{b}_laufzeit_{period}']=round(p[k]/3600,3)
            v[f'heizung_zyklen_{period}']=p['cycles']
        for b,x in d['lifetime'].items():v[f'energie_{b}']=round(x,4)
        known=mode not in ('Unbekannt','Unklar'); v.update(waermepumpe_aktiv=mode in ('Waermepumpe','Kombibetrieb') if known else None,heizstab_aktiv=mode in ('Heizstab','Kombibetrieb') if known else None,heizung_aktiv=mode in ('Waermepumpe','Heizstab','Kombibetrieb') if known else None)
        for k,days in self.maintenance_intervals.items():
            last=d['maintenance'].get(k); remaining=(date.fromisoformat(last)-now.date()).days+days if last else None
            v[f'wartung_{k}_datum']=d.get('maintenance_month_only',{}).get(k,last); v[f'wartung_{k}_resttage']=remaining; v[f'wartung_{k}_faellig']=remaining is None or remaining<=0
        critical,cool=warning_flags(s,c)
        conditions={'kalt':(critical,300),'kuehl':(cool,900),'datenfehler':(mode=='Unbekannt' or s['room'] is None or s['energy'] is None,600),'strom_aus':(None if s['supply'] not in ('on','off') else s['supply']=='off',120),'heizstab_warnung':(v['heizstab_aktiv'] if d.get('operation_mode') in ('green','unknown') and (s.get('air_proxy',s['room']) is None or c['air_min']<=s.get('air_proxy',s['room'])<=c['air_max']) else False,300),'verbrauch_warnung':(None if s['energy'] is None else day['total']>c['high_energy'],300),'laufzeit_warnung':(None if not known else v['heizphase_min']>=c['long_run']*60,0),'kompressorpause_warnung':(self.pauses.warning(now.timestamp(),temperature,target),0),'wartung_faellig':(any(v[f'wartung_{k}_faellig'] for k in self.maintenance_intervals),0)}
        for k in self.maintenance_events:v[f'wartung_{k}_datum']=d['maintenance'].get(k)
        v.update(self.performance.values(d,now)); v['effizienzvergleich'],v['effizienzvergleich_status']=compare(d,c['profile'])
        for k in ('L6','L7'):v['intern_'+k]=d.get('internal_counters',{}).get(k,{}).get('value')
        if v['letzte_L4'] is not None and v['letzte_L5'] is not None:
            pair=next((r for r in reversed(profile_rows) if r.get('L4') is not None and r.get('L5') is not None),None);v['verdampfer_differenz']=round(pair['L4']-pair['L5'],1) if pair else None
        else:v['verdampfer_differenz']=None
        for k in ('L1','L2','L3','L4'):
            pair=next((r for r in reversed(profile_rows) if r.get('display') is not None and r.get(k) is not None and (k!='L4' or r.get('room') is not None)),None)
            v['diff_'+k]=round(pair[k]-(pair['room'] if k=='L4' else pair['display']),1) if pair else None
        for k,(flag,delay) in conditions.items():
            if flag:
                self.since.setdefault(k,now.timestamp()); v[k]=now.timestamp()-self.since[k]>=delay
            else:self.since.pop(k,None); v[k]=flag
        v['interne_luftanalyse']='Berechnung fehlgeschlagen' if d.get('internal_models_error') else 'Messwerte vorhanden' if any(x['raw_count'] for mode_data in d.get('internal_models',{}).get('air',{}).values() for x in mode_data.values()) else 'Keine Messwerte'
        v['messung_korrekturen']=len(d.get('measurement_corrections',[]))
        for field in ('display','L1','L2','L3'):
            models=d.get('internal_models',{}).get('fields',{}).get(field,{})
            for kind,label in (('heating','aufheizung'),('cooling','abkuehlung')):
                v[f'intern_{field}_{label}']='Berechnung fehlgeschlagen' if d.get('internal_models_error') else 'Validiert im Messbereich' if models.get(kind,{}).get('validated') else 'Nicht validiert'
        from .uncertainty import assess
        v.update(assess(d,profile_rows,m,s,self.pauses.stable_runtime(now.timestamp()),temperature,quality,draw))
        for key in ('heating','cooling'):v['calibration_interval_'+key]=minutes(d,key)
        latest_report=self.calibration_report.get(profile_rows[-1]['time'],{}) if profile_rows else {}
        v['kalibrierung_lernstatus']=calibration_label(latest_report.get('cooling_reason',latest_report.get('reason',measurement_reason(profile_rows[-1])))) if profile_rows else 'Keine Messung'
        v['betriebszyklus_status']='Warte auf Eingangsdaten' if self.pending_cycle else 'Plausibel fortgesetzt' if (self.physical_cycle or {}).get('status')=='plausible_after_gap' else 'Beobachtet' if self.physical_cycle else 'Kein aktiver Zyklus'
        v['modellvergleich_status']='Berechnung fehlgeschlagen' if d.get('comparison_error') else 'Parallelmodelle · experimentell'
        v.update(self.water_meter.metadata())
        v['cold_water_status'] = self.cold_water.status
        v['water_meter_status']={'not_configured':'Nicht eingerichtet','missing_or_stale':'Fehlend oder veraltet','baseline':'Warte auf weiteren Zählerbericht','reset_gap_or_jump':'Zählersprung, Rücksetzung oder Berichtslücke','observed':'Gesamtverbrauch beobachtet','flow_only':'Nur Volumenstrom; kein Gesamtzähler'}.get(self.water_meter.status,self.water_meter.status)
        v['referenz_ausreisser']=len(review_endpoint_power(scoped(d.get('references',[]),c['profile'])))
        v['temperaturschichtung_status']='Messwerte vorhanden' if d.get('comparison_report',{}).get('stratification') else 'Keine Messwerte'
        try:
            v.update(reserve_runtime.update(self,now,temperature,draw))
        except Exception:
            self.reserve_values={};self.reference_live={}
            v.update(warmwasservorrat_status='Berechnung fehlgeschlagen',referenzvergleich_status='Berechnung fehlgeschlagen')
            _LOG.exception('Reserve forecast failed; primary temperature retained')
        self.values=v
        try:
            self.telemetry.observe(self,self._telemetry_restart)
            self._telemetry_restart=False
        except Exception:
            _LOG.exception('Telemetry observation failed; main coordinator retained')
        async_dispatcher_send(self.hass,self.signal)
    async def alerts(self,now):
        for k in ('kalt','kuehl','datenfehler','strom_aus','heizstab_warnung','verbrauch_warnung','laufzeit_warnung','kompressorpause_warnung','wartung_faellig'):
            status=bool(self.values[k] and self.db.data['monitor']); old=self.warnings.get(k)
            if k=='wartung_faellig' and now.timestamp()<self.db.data.get('maintenance_snoozed_until',0):status=False
            marker=tuple(k for k in self.maintenance_intervals if self.values.get(f'wartung_{k}_faellig')) if k=='wartung_faellig' and status else status
            if old==marker:continue
            nid=f'{DOMAIN}_{self.entry.entry_id}_{k}'
            if status:
                device=dr.async_get(self.hass).async_get_device(identifiers={(DOMAIN,self.entry.entry_id)})
                title,message=warning_message(k,self.values,self.config,self.db.data,device.id if device else None)
                await self.hass.services.async_call('persistent_notification','create',{'title':name(self.entry)+' · '+title,'message':message,'notification_id':nid},blocking=True)
                if self.config.get('push_maintenance' if k=='wartung_faellig' else 'push_warnings',False) and not quiet(self.config,now):
                    await self.notifications.send(message,title=title)
            else: await self.hass.services.async_call('persistent_notification','dismiss',{'notification_id':nid},blocking=True)
            self.warnings[k]=marker
    async def set_model_setting(self,key,value):
        async with self.lock:
            v=numeric(value)
            if key not in ('target','hysteresis') or v is None or not valid_parameters(v if key=='target' else self.config['target'],v if key=='hysteresis' else self.config['hysteresis']):
                raise HomeAssistantError('Ganzzahlige Werte erforderlich; Solltemperatur minus Hysterese mindestens 5 °C.')
            if self.config[key]==int(v):return
            now=dt_util.now(); self.sample(now)
            old=self.config[key]; settings=self.db.data.setdefault('model_settings',{}); previous=dict(settings)
            self.config[key]=int(v); settings[key]=int(v)
            try: await self.db.save()
            except Exception:
                self.config[key]=old; self.db.data['model_settings']=previous
                raise
            # In-flight inferred endpoints must not use a changed target.
            self.references.pending=None; self.references.start_candidate=None; self.references.last_stable=None; self.start_context=None
            self.db.data.pop('confirmed_end_ts',None)
            try: await self.retrain()
            except Exception: _LOG.exception('Model retraining after settings change failed; new setting saved')
            self.refresh(now); await self.db.save()
    async def change(self,key,value):
        async with self.lock:
            now=dt_util.now()
            if key=='manual_no_draw' and value and reserve_runtime.running(self):raise HomeAssistantError('Entnahme läuft; Entnahmefreiheit nicht bestätigen')
            if key=='enabled' and not value:
                if self.db.data.get('enabled',True):self.db.data['learning_generation']=self.db.data.get('learning_generation',0)+1
                self.db.data[key]=False;self.references=References()
            self.sample(now); self.db.data[key]=value
            if key=='enabled':
                self.references=References()
                if value:
                    try:await self.retrain()
                    except Exception:_LOG.exception('Model retraining on resume failed; raw data preserved')
            await self.db.save(); await self.notifications.tick(now,force=key=='enabled' and value); self.refresh(now); await self.alerts(now)
    async def maintenance(self,key):
        async with self.lock:
            now=dt_util.now(); self.db.data['maintenance'][key]=now.date().isoformat(); maintenance_snapshot(self.db.data,key,now,self.config['profile']); self.db.data.get('maintenance_month_only',{}).pop(key,None); await self.db.save(); self.refresh(now); await self.alerts(now)
    async def request_measurement(self):
        async with self.lock:
            now=dt_util.now(); self.sample(now)
            if reserve_runtime.running(self):raise HomeAssistantError('Entnahmekalibrierung läuft')
            if not self.home or quiet(self.config,now):
                raise HomeAssistantError("Keine anwesenden Empfänger oder Nachtruhe aktiv")
            await self.notifications.clear(); await self.notifications.tick(now,force=True,manual=True); self.refresh(now); await self.db.save()
    async def manual_measurement(self,t):
        async with self.lock:
            now=dt_util.now(); self.sample(now)
            t=numeric(t)
            if t is None or not 5<=t<=75: raise HomeAssistantError('Ungültige Temperatur')
            await self.record(t,now,self.current["power"],"manuell in HA",self.cycle_start,self.db.data.get("manual_no_draw",False) and self.no_draw_available(now))
            await self.notifications.clear(); self.refresh(now); await self.db.save()
    async def set_internal_counter(self,key,value):
        n=numeric(str(value).replace(',','.'))
        if n is None or n<0 or n>1e12:raise HomeAssistantError('Ungültiger interner Zählerwert')
        async with self.lock:
            now=dt_util.now(); self.db.data.setdefault('internal_counters',{})[key]={'value':n,'time':now.isoformat()}; self.db.data.setdefault('internal_counter_history',[]).append({'field':key,'value':n,'time':now.isoformat()});await self.db.save();self.refresh(now)
    async def set_fault(self,value):
        code=value.strip().upper()
        if code and code not in self.profile.get('fault_codes',{}):raise HomeAssistantError('Unbekannter Fehlercode für dieses Profil')
        async with self.lock:
            now=dt_util.now(); self.db.data['fault_code']=code
            self.db.data.setdefault('fault_history',[]).append({'time':now.isoformat(),'code':code})
            await self.db.save(); self.refresh(now)
    async def on_tag(self,event):
        async with self.lock:
            if self.closed:return
            mode=self.tags.accept(event.data)
            if mode is None:return
            device=event.data.get('device_id')
            await self._set_operation(mode,'nfc',device)
        await confirm_scan(self,device,mode)
    async def set_operation(self,mode):
        async with self.lock:
            if not self.closed:await self._set_operation(mode,'manual')
    async def _set_operation(self,mode,origin,device=None):
        if mode not in self.profile['modes']+['unknown']:raise HomeAssistantError('Unzulässige Betriebsart')
        now=dt_util.now(); previous=self.db.data.get('operation_mode','unknown')
        if previous==mode and origin=='nfc':
            self.db.data['operation_origin']=origin;await self.db.save();self.refresh(now);return
        self.sample(now);previous=self.db.data.get('operation_mode','unknown');
        if previous!=mode:self.capture_generation+=1
        self.db.data['operation_mode']=mode; self.db.data['operation_origin']=origin; self.db.data.pop('confirmed_end_ts',None)
        history(self.db.data,previous,mode,origin,now,device)
        for k in ('boost_pending','boost_seen_heating','boost_confirmation_needed','protection_state'):self.db.data.pop(k,None)
        self.references=References(); await self.notifications.clear(); await self.db.save(); self.refresh(now)
    async def set_extended(self,key,value):
        async with self.lock:
            if key not in self.profile['calibration_fields']:raise HomeAssistantError('Feld nicht für dieses Profil verfügbar')
            try:v=parse_field(key,value)
            except ValueError as exc:
                # Preserve other accepted fields; never save an earlier value for
                # a field whose last submitted input was invalid.
                self.extended_errors[key]=str(exc)
                self.extended_text[key]=str(value).strip()[:12]
                async_dispatcher_send(self.hass,self.signal)
                raise HomeAssistantError(str(exc)) from exc
            self.extended_errors.pop(key,None)
            self.extended_draft[key]=v
            self.extended_text[key]=str(value).strip() if v is not None else ""
            if v is None:self.extended_context.pop(key,None)
            else:
                now=dt_util.now(); self.sample(now); snap=dict(self.current)
                snap.update(generation=self.capture_generation,runtime=self.runtime(now),stable_runtime=self.pauses.stable_runtime(snap['ts']),cooling_session=self.cooling.session,cooling_room_integral=self.cooling.integral if self.cooling.session else None)
                if key=='display':
                    d={**self.db.data,'thermal':dict(self.db.data.get('thermal') or {})}
                    snap['comparison_predictions']=self.comparison_forecasts(snap,now)
                    snap['estimate_before'],snap['estimate_quality'],snap['estimate_uncertainty'],_=observe(d,scoped(d['rows'],self.config['profile']),self.model,snap,self.pauses.stable_runtime(snap['ts']),self.config)
                    snap['v017_metadata']=await self.measurement_metadata(snap,snap['estimate_before'],now,observer=d.get('thermal'))
                self.extended_context[key]=snap
            async_dispatcher_send(self.hass,self.signal)
    async def clear_extended(self):
        async with self.lock:
            self.extended_draft.clear(); self.extended_text.clear(); self.extended_errors.clear(); self.extended_context.clear()
            async_dispatcher_send(self.hass,self.signal)
    async def save_extended(self):
        async with self.lock:
            if self.extended_errors:raise HomeAssistantError('; '.join(self.extended_errors.values()))
            try: values=parse_draft(self.extended_draft,self.profile['calibration_fields'])
            except ValueError as exc:raise HomeAssistantError(str(exc)) from exc
            now=dt_util.now(); self.sample(now)
            await self.record(values['display'],now,self.current['power'],'manuell in HA',self.cycle_start,self.db.data.get('manual_no_draw',False) and self.no_draw_available(now),values)
            self.extended_draft.clear(); self.extended_text.clear(); self.extended_errors.clear(); self.extended_context.clear(); await self.notifications.clear(); self.refresh(now); await self.db.save()
    async def confirm_last_no_draw(self):
        async with self.lock:
            if self.closed:raise HomeAssistantError('Integration nicht aktiv')
            now=dt_util.now()
            # Persist the raw correction before training; restore it on save failure.
            from copy import deepcopy
            from .measurement_correction import latest_real
            try:
                row,_=latest_real(self.db.data['rows']); original=deepcopy(row)
                had_history='measurement_corrections' in self.db.data
                prior_history=list(self.db.data.get('measurement_corrections',[]))
                changed=confirm(self.db.data,self.config['profile'],now)
            except (ValueError,TypeError,KeyError) as exc:raise HomeAssistantError(str(exc)) from exc
            if not changed:return
            try:await self.db.save()
            except Exception:
                row.clear();row.update(original)
                if had_history:self.db.data['measurement_corrections']=prior_history
                else:self.db.data.pop('measurement_corrections',None)
                raise
            self.csv_dirty=True
            try:await self.retrain()
            except Exception:
                _LOG.exception('Retraining after correction failed; correction saved')
                await self.export_data();self.refresh(now)
                raise HomeAssistantError('Korrektur gespeichert; Modellberechnung fehlgeschlagen')
            await self.db.save(); await self.export_data(); self.refresh(now)
            if self.csv_error:raise HomeAssistantError('Korrektur gespeichert; CSV-Export fehlgeschlagen')
    async def reimport(self):
        async with self.lock:
            await self.import_data(); self.refresh(dt_util.now()); await self.db.save()
    async def reserve_command(self,action,key=None,value=None):
        await reserve_runtime.command(self,action,key,value)
    async def stop(self):
        self.closed=True
        for unsub in self.unsubs:unsub()
        async with self.lock:
            await self.notifications.clear(); await self.db.save()
            await self.telemetry.flush(dt_util.now().timestamp(),True)
