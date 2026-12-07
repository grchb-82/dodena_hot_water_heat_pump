"""One unique push session, shared by both phones; no boiler control."""
import uuid
import logging
from .model import numeric
from .settings import recipients
from .quality import needs_measurement, quiet
from .instances import name
from .calibration_schedule import phase, minutes, last, mark, navigation
_LOG=logging.getLogger(__name__)

class Notifications:
    def __init__(self,core):
        self.core=core; self.token=None; self.expires=0; self.request_power=None; self.request_cycle=None; self.request_mode=None; self.request_session=None; self.request_no_draw=False; self.sent_phones=None; self.manual=False
    @property
    def tag(self):return 'dodena_ww_calibration_'+self.core.entry.entry_id
    async def send(self,message,phones=None,**kwargs):
        if 'title' in kwargs:kwargs['title']=name(self.core.entry)+' · '+kwargs['title']
        if phones is None:phones=recipients(self.core.config['phones'])
        for phone in phones:
            if not phone: continue
            try:
                await self.core.hass.services.async_call('notify',phone.split('.',1)[1],{'message':message,**kwargs},blocking=True)
            except Exception: _LOG.warning('Push failed for %s',phone,exc_info=True)
    async def clear(self):
        if self.token:
            self.token=None
            await self.send('clear_notification',phones=self.sent_phones,data={'tag':self.tag}); self.sent_phones=None
    async def tick(self,now,force=False,manual=False):
        c=self.core; ts=now.timestamp(); eligible=c.home and not quiet(c.config,now)
        if isinstance(c.db.data.get('reserve_profiles',{}).get(c.config.get('profile'),{}).get('active'),dict):
            await self.clear(); return
        cooling=getattr(c,'cooling',None); mode=c.current['mode']
        if self.token and (not eligible or ts>=self.expires or (not self.manual and not needs_measurement(c,mode)) or mode!=self.request_mode or (mode!='Standby' and c.cycle_start!=self.request_cycle) or (mode=='Standby' and (cooling.session if cooling else None)!=self.request_session) or c.current.get('compressor_pause')):await self.clear()
        if not eligible or self.token:return
        if not manual and c.current.get('supply','on')!='on':return
        if not manual:
            if c.current.get('compressor_pause') or not needs_measurement(c,mode):return
            if mode=='Standby' and (not cooling or not cooling.session):return
            if mode=='Waermepumpe' and hasattr(c,'pauses') and c.pauses.stable_runtime(ts)<300:return
            if ts-last(c.db.data,phase(mode))<minutes(c.db.data,phase(mode))*60:return
        self.manual=manual
        self.sent_phones=c.present_phones() if hasattr(c,'present_phones') else None
        self.token='DODENA_WW_'+uuid.uuid4().hex; self.expires=ts+600
        mark(c.db.data,mode,ts); c.db.data['last_request']=now.isoformat(); self.request_power=c.current['power']; self.request_cycle=c.cycle_start
        self.request_mode=mode; self.request_session=cooling.session if cooling else None
        self.request_no_draw=bool(getattr(c,'no_draw_available',lambda n:False)(now))
        await self.prompt()
    async def prompt(self):
        c=self.core; s=c.current
        title='Warmwasser · Temperatur ablesen'
        mode='Abkühlphase' if self.request_mode=='Standby' else 'Wärmepumpenbetrieb' if self.request_mode=='Waermepumpe' else self.request_mode
        msg=f'{mode}. Bitte die tatsächliche Wassertemperatur am Boiler ablesen und eingeben.'
        if s.get('power') is not None:msg+=f' Leistung: {s["power"]:.0f} W.'
        if s.get('room') is not None:msg+=f' Raum: {s["room"]:.1f} °C.'
        if not self.manual and self.request_mode=='Waermepumpe' and hasattr(c,'values'):
            from .coverage import request_hint
            from .profile_loader import scoped
            from .quality import training_rows
            hint=request_hint(training_rows(c.db.data,scoped(c.db.data.get('rows',[]),c.config['profile'])),min(c.config['target'],c.config['wp_limit']),c.values.get('temperatur_geschaetzt'))
            if hint:msg+=' '+hint
        actions=[{'action':self.token,'title':'Temperatur eingeben','behavior':'textInput','textInputPlaceholder':'z. B. 42,5','textInputButtonTitle':'Speichern'}]
        if self.request_no_draw:
            msg+=' Nur wenn seit der letzten Messung kein Warmwasser entnommen wurde, bitte „Ohne Entnahme“ wählen.'
            actions.append({'action':self.token+'_NO_DRAW','title':'Ohne Entnahme','behavior':'textInput','textInputPlaceholder':'Temperatur in °C','textInputButtonTitle':'Speichern'})
        actions.append({'action':self.token+'_SKIP','title':'Überspringen'})
        await self.send(msg,phones=[p for p in self.sent_phones if p in c.present_phones()] if self.sent_phones is not None and hasattr(c,'present_phones') else self.sent_phones,title=title,data={'tag':self.tag,'actions':actions,**navigation(c)})
    async def reply(self,event,now):
        if not self.token or event.get('action') not in (self.token,self.token+'_SKIP',self.token+'_NO_DRAW'): return
        if now.timestamp()>=self.expires or not self.core.home or quiet(self.core.config,now) or self.core.current['mode']!=self.request_mode or self.core.cycle_start!=self.request_cycle or self.core.current.get('compressor_pause') or (self.request_mode=='Standby' and getattr(getattr(self.core,'cooling',None),'session',None)!=self.request_session):
            await self.clear(); return
        if event['action'].endswith('_SKIP'): await self.clear(); return
        t=numeric(str(event.get('reply_text','')).strip().replace(',','.'))
        if t is None or not 5<=t<=75:
            await self.prompt(); return
        c=self.core; cooling=getattr(c,'cooling',None)
        no_draw=bool(event['action'].endswith('_NO_DRAW') and self.request_no_draw and c.current['mode']==self.request_mode and c.cycle_start==self.request_cycle and (cooling.session if cooling else None)==self.request_session)
        try:
            await c.record(t,now,self.request_power,str(event.get('device_id') or event.get('sourceDeviceID') or 'unbekannt'),self.request_cycle,no_draw)
        except Exception:
            _LOG.exception('Calibration save failed')
            await self.send('Messung konnte nicht gespeichert werden. Bitte erneut versuchen.',phones=self.sent_phones,title='Warmwasser · Messfehler')
            return
        phones=self.sent_phones; await self.clear(); await self.send(f'Kalibrierungsmessung gespeichert: {t:g} °C.',phones=phones,title='Warmwasser · Messung gespeichert')
