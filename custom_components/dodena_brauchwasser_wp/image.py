"""Authenticated native HA image entities for the two local charts."""
from homeassistant.components.image import ImageEntity
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util
from .const import DOMAIN
from .profile_loader import scoped
from .quality import training_rows
from .entity import Base
from .charts import heating_chart,cooling_chart,heater_chart
from . import internal_charts, longterm_charts, draw_charts

class CurveImage(Base,ImageEntity):
    _attr_content_type='image/svg+xml'
    def __init__(self,core,key,name):
        ImageEntity.__init__(self,core.hass)
        Base.__init__(self,core,key,name,'mdi:chart-line')
        self._attr_image_last_updated=dt_util.utcnow()
        self._last_fingerprint=None
        self._rendered=None
    async def async_added_to_hass(self):
        await ImageEntity.async_added_to_hass(self)
        self.async_on_remove(async_dispatcher_connect(self.hass,self.core.signal,self._handle_update))
    @callback
    def _handle_update(self):
        # Only invalidate the frontend image when relevant inputs change.
        v=self.core.values; d=self.core.db.data
        fingerprint=(self.core.config['profile'],v.get('modell_referenzbereich'),v.get('modell_fitbereich'),repr(d.get('reference_profile_repairs')),len(d['rows']),len(d.get('references',[])),d['rows'][-1]['time'] if d['rows'] else None,d.get('references',[])[-1]['ts'] if d.get('references') else None,v.get('raumtemperatur'),v.get('leistung') if self.key=='kennlinie' else None,v.get('temperatur_geschaetzt') if self.key=='kennlinie' else None,v.get('modell_typ'),v.get('waermeverlust_koeffizient'),v.get('einschalttemperatur'),self.core.config['target'],self.core.config['hysteresis'],repr(self.core.model),repr(d.get('model_report',[])),repr(d.get('combined_model')),repr(d.get('cop_model')),v.get('zieltemperatur_effektiv'),v.get('validierung_wp'),v.get('validierung_abkuehlung'),d.get('enabled'))
        if self.key=='entnahmekennlinie':
            state=d.get('reserve_profiles',{}).get(self.core.config['profile'],{})
            series=state.get('active') or draw_charts.latest_finished(state) or {}
            fingerprint=(self.core.config['profile'],series.get('id'),series.get('status'),len(series.get('steps',[])),repr(series.get('steps',[])[-1:]))
        if self.key=='referenzvergleich':fingerprint=(repr(d.get('reference_comparison_report',{})),v.get('raumtemperatur'),len(d['rows']))
        if self.key.startswith('langzeit_'):fingerprint=(d.get('longterm_range','7 Tage'),len(d['rows']),len(self.core.telemetry.data['events']),len(self.core.telemetry.data['samples']),self.core.current['ts']//300,repr(d.get('internal_models',{})))
        if self.key.startswith('interne_'):fingerprint=(self.core.config['profile'],repr(d.get('internal_models',{})),d.get('internal_models_error'))
        if fingerprint!=self._last_fingerprint:
            self._last_fingerprint=fingerprint; self._attr_image_last_updated=dt_util.utcnow(); self._rendered=None
        self.async_write_ha_state()
    async def async_image(self):
        if self._rendered is None:
            c=self.core;d=c.db.data
            if self.key=='entnahmekennlinie':self._rendered=draw_charts.chart(d.get('reserve_profiles',{}).get(c.config['profile'],{}))
            elif self.key=='referenzvergleich':self._rendered=longterm_charts.reference_chart(d.get('reference_comparison_report',{}),scoped(d['rows'],c.config['profile']),c.config,c.values.get('raumtemperatur'))
            elif self.key.startswith('langzeit_'):
                rows=scoped(d['rows'],c.config['profile']);period=d.get('longterm_range','7 Tage');now=c.current['ts'];tz=dt_util.now().tzinfo
                if self.key=='langzeit_kalibrierung':self._rendered=longterm_charts.timeline(rows,c.telemetry.data,now,period,c.config['profile'],tz)
                elif self.key=='langzeit_schichtung':self._rendered=longterm_charts.stratification_chart(rows,now,period,tz)
                else:self._rendered=longterm_charts.rates_chart(d.get('internal_models',{}),rows,c.telemetry.data,now,period,c.config['profile'],tz)
            elif self.key=='kennlinie': self._rendered=heating_chart(scoped(d['rows'],c.config['profile']),scoped(d.get('references',[]),c.config['profile']),c.model,d.get('model_report',[]),c.values,c.config,d.get('combined_model'),training_rows(d,scoped(d['rows'],c.config['profile'])))
            elif self.key=='heizstabkennlinie':self._rendered=heater_chart(scoped(d['rows'],c.config['profile']),d.get('cop_model',{}),c.config)
            elif self.key=='interne_aufheizung':self._rendered=internal_charts.heating_chart({'error':True} if d.get('internal_models_error') else d.get('internal_models',{}),c.config)
            elif self.key in ('interne_abkuehlung','interne_abkuehlung_relativ'):self._rendered=internal_charts.cooling_chart({'error':True} if d.get('internal_models_error') else d.get('internal_models',{}),relative=self.key.endswith('_relativ'))
            else:self._rendered=cooling_chart(scoped(d['rows'],c.config['profile']),d.get('loss_model',{}),c.values,c.config)
        return self._rendered

async def async_setup_entry(hass,entry,async_add_entities):
    c=hass.data[DOMAIN][entry.entry_id];async_add_entities([CurveImage(c,'kennlinie','Leistungskennlinie'),CurveImage(c,'abkuehlkennlinie','Abkühlkennlinie'),CurveImage(c,'heizstabkennlinie','Heizstabkalibrierung'),CurveImage(c,'referenzvergleich','Leistungskennlinie · Referenzvergleich'),CurveImage(c,'langzeit_kalibrierung','Langzeit-Kalibrierungsübersicht')]+([CurveImage(c,'interne_aufheizung','Interne Aufheizkennlinien'),CurveImage(c,'interne_abkuehlung','Interne Abkühlkennlinien'),CurveImage(c,'interne_abkuehlung_relativ','Interne Abkühlung je Sitzung'),CurveImage(c,'langzeit_abkuehlraten','Langzeit-Abkühlraten'),CurveImage(c,'langzeit_schichtung','Langzeit-Temperaturschichtung'),CurveImage(c,'entnahmekennlinie','Entnahmekennlinie · Messreihe')] if c.profile['calibration_fields'] else []))
