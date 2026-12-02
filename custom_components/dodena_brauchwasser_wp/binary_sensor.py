from homeassistant.helpers.entity import EntityCategory
from .presentation import WARN_LABEL,MAINT_LABEL
from homeassistant.components.binary_sensor import BinarySensorEntity,BinarySensorDeviceClass
from .entity import Base
from .const import DOMAIN,MAINTENANCE
class Binary(Base,BinarySensorEntity):
    def __init__(self,c,k,n,icon,problem=False):
        super().__init__(c,k,n,'mdi:'+icon); self._attr_device_class=BinarySensorDeviceClass.PROBLEM if problem else BinarySensorDeviceClass.RUNNING
        if problem: self._attr_entity_category=EntityCategory.DIAGNOSTIC
    @property
    def is_on(self):return self.core.values.get(self.key)
    @property
    def available(self):return self.is_on is not None
async def async_setup_entry(hass,entry,async_add_entities):
    c=hass.data[DOMAIN][entry.entry_id]; result=[Binary(c,k,n,i) for k,n,i in [('waermepumpe_aktiv','Wärmepumpe aktiv','heat-pump'),('heizstab_aktiv','Heizstab aktiv','heating-coil'),('heizung_aktiv','Heizung aktiv','water-boiler')]]
    for k in ('kalt','kuehl','datenfehler','strom_aus','heizstab_warnung','verbrauch_warnung','laufzeit_warnung','kompressorpause_warnung','wartung_faellig'):
        result.append(Binary(c,k,WARN_LABEL[k][0],WARN_LABEL[k][1],True))
    for k in c.maintenance_intervals:result.append(Binary(c,f'wartung_{k}_faellig',f'{MAINT_LABEL.get(k,k)} · fällig','wrench',True))
    for k,n,i in [('kompressorpause_aktiv','Kompressorpause · mögliche Abtauung','pause-circle-outline'),('messanfrage_offen','Messanfrage offen','message-question'),('entnahme_moeglich','Mögliche Warmwasserentnahme','water-minus')]:
        e=Binary(c,k,n,i); e._attr_device_class=None; e._attr_entity_category=EntityCategory.DIAGNOSTIC; result.append(e)
    async_add_entities(result)
