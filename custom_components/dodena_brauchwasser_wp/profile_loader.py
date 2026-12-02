"""Read-only bundled profiles; user parameters override profile recommendations."""
import json
import logging
from pathlib import Path
from .profile_validator import validate_profile
_LOG=logging.getLogger(__name__)
def load_profiles(directory=None):
    out={}
    for path in sorted(Path(directory or Path(__file__).parent/'profiles').glob('*.json')):
        try:
            data=json.loads(path.read_text(encoding='utf-8')); validate_profile(data)
            if data['id'] in out: raise ValueError('duplicate profile')
            out[data['id']]=data
        except (ValueError,TypeError,KeyError,OSError): _LOG.warning('Invalid profile %s',path.name)
    return out
PROFILES=load_profiles()
PROFILES.setdefault("generic",dict(schema_version=1,id="generic",label="Generic",parameters={},modes=["unknown","green","auto","boost","off"],boost_next="unknown",calibration_fields=[]))
def profile_for(key):return PROFILES.get(key,PROFILES['generic'])
def single_room_settings(settings):
    return {k:v for k,v in settings.items() if k!='room_upper'}

def resolve(defaults,entry_data,options):
    key=options.get('profile',entry_data.get('profile','generic'))
    profile=profile_for(key)
    return single_room_settings({**defaults,**profile['parameters'],**entry_data,**options,'profile':profile['id']})


def scoped(rows,key):
    return [r for r in rows if r.get('profile') in (None,key)]
