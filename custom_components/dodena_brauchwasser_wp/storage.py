from homeassistant.helpers.storage import Store
from .const import DOMAIN, MAINTENANCE

class Database:
    def __init__(self,hass,entry):
        self.store=Store(hass,1,f'{DOMAIN}.{entry.entry_id}')
        self.data={}
        self.legacy_entry='profile' not in getattr(entry,'data',{})
    async def load(self):
        self.data=await self.store.async_load() or {}
        self.data.setdefault('rows',[])
        self.data.setdefault('maintenance',{})
        # One-time migration: August 2020, day unknown; conservative due-date basis.
        if self.legacy_entry and not self.data.get('maintenance_aug2020_initialized'):
            precision=self.data.setdefault('maintenance_month_only',{})
            for key in MAINTENANCE:
                if not self.data['maintenance'].get(key):
                    self.data['maintenance'][key]='2020-08-01'; precision[key]='2020-08'
            self.data['maintenance_aug2020_initialized']=True
        if not self.data.get('continuous_learning_migrated'):
            previous=self.data.get('enabled',False)
            self.data.setdefault('push_heating',previous); self.data.setdefault('push_cooling',previous)
            self.data['enabled']=True; self.data['continuous_learning_migrated']=True
        self.data.setdefault('learning_generation',0)
        self.data.setdefault('monitor',True)
        self.data['manual_no_draw']=False
        self.data.setdefault('references',[])
    async def save(self):
        await self.store.async_save(self.data)
