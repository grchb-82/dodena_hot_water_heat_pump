from homeassistant.helpers.entity import EntityCategory
from .presentation import MAINT_LABEL
from homeassistant.components.button import ButtonEntity
from .entity import Base
from .const import DOMAIN,MAINTENANCE
class Button(Base,ButtonEntity):
    _attr_entity_category=EntityCategory.CONFIG
    def __init__(self,core,key,name,icon):
        super().__init__(core,key,name,icon)
        if key in ('messanfrage','messung_speichern','extended_save','extended_clear','confirm_last_no_draw'): self._attr_entity_category=None
    async def async_press(self):
        if self.key=='extended_save':await self.core.save_extended()
        elif self.key=='confirm_last_no_draw':await self.core.confirm_last_no_draw()
        elif self.key=='extended_clear':await self.core.clear_extended()
        elif self.key=='messanfrage':await self.core.request_measurement()
        elif self.key=='messung_speichern':await self.core.manual_measurement(self.core.db.data.get('manual_temperature',self.core.config['target']))
        elif self.key=='csv_import':await self.core.reimport()
        elif self.key=='csv_export':await self.core.export_now()
        elif self.key=='dashboard_cards_export':await self.core.export_dashboard_cards()
        elif self.key=='calibration_card_export':await self.core.export_calibration_card()
        elif self.key=='modell_berechnen':await self.core.recalculate_model()
        elif self.key=='wartung_snooze':await self.core.snooze_maintenance()
        else:await self.core.maintenance(self.key)
class DrawButton(Base,ButtonEntity):
    def __init__(self,core,action,name,icon):
        super().__init__(core,'draw_'+action,name,'mdi:'+icon);self.action=action
    async def async_press(self):await self.core.reserve_command(self.action)

class WCFlushButton(Base, ButtonEntity):
    def __init__(self, core):
        super().__init__(core, 'learn_wc_flush', 'WC-Spülung lernen', 'mdi:toilet')

    @property
    def available(self):
        return self.core.cold_water.enabled and not self.core.closed

    async def async_press(self):
        await self.core.learn_wc_flush()


async def async_setup_entry(hass,entry,async_add_entities):
    from homeassistant.helpers import entity_registry as er
    registry=er.async_get(hass)
    retired=registry.async_get_entity_id('button',DOMAIN,f'{entry.entry_id}_messanfrage_wiederholen')
    if retired:registry.async_remove(retired)
    from .entity_visibility import retire
    c=hass.data[DOMAIN][entry.entry_id]; hide=bool(c.profile['calibration_fields'])
    if hide:retire(hass,entry,'button',('messung_speichern',))
    if c.cold_water.enabled:
        async_add_entities([WCFlushButton(c)])
    manual=[] if hide else [Button(c,'messung_speichern','Manuelle Wassertemperatur · speichern','mdi:content-save')]
    async_add_entities([Button(c,'messanfrage','Temperaturmessung anfordern','mdi:message-question')]+manual+[Button(c,'confirm_last_no_draw','Letzte Messung · keine WW-Entnahme bestätigen','mdi:check-circle-outline'),Button(c,'csv_import','CSV erneut importieren','mdi:database-import'),Button(c,'csv_export','Kalibrierungsdaten exportieren','mdi:database-export'),Button(c,'dashboard_cards_export','Dashboard-Karten exportieren','mdi:view-dashboard-outline'),Button(c,'calibration_card_export','Kalibrierungskarte exportieren','mdi:card-text-outline'),Button(c,'modell_berechnen','Temperaturmodell neu berechnen','mdi:chart-line'),Button(c,'wartung_snooze','Wartungserinnerung 24 h zurückstellen','mdi:clock-outline')]+[Button(c,k,f'{MAINT_LABEL.get(k,k)} bestätigen','mdi:check-decagram') for k in dict.fromkeys(list(c.maintenance_intervals)+list(c.maintenance_events))]+([Button(c,'extended_save','Kal. 7 · Speichern','mdi:content-save'),Button(c,'extended_clear','Kal. 8 · Eingaben verwerfen','mdi:close-circle-outline')] if c.profile['calibration_fields'] else []))

    if hide:
        async_add_entities([DrawButton(c,k,n,i) for k,n,i in (
            ('start','Entnahme · Messreihe starten','play-circle-outline'),('begin','Entnahme · Eimerfüllung beginnen','water-pump'),('end','Entnahme · Eimerfüllung beendet','water-check'),('save','Entnahme · Messschritt speichern','content-save'),('correct','Entnahme · letzten Schritt korrigieren','undo'),('clear','Entnahme · Eingaben verwerfen','close-circle-outline'),('finish','Entnahme · Messreihe abschließen','check-circle-outline'),('abort','Entnahme · Messreihe abbrechen','close-circle-outline'),('use_flow','Entnahme · gemessenen Durchfluss übernehmen','water-pump'))])
