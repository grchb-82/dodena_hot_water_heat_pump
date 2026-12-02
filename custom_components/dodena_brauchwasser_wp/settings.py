"""User-selected model parameters and actionable notification destinations."""
def recipients(value):
    if isinstance(value,str): value=value.split(',')
    return list(dict.fromkeys(x.strip() for x in (value or []) if isinstance(x,str) and x.strip()))

def valid_parameters(target,hysteresis):
    return (5<=target<=75 and 1<=hysteresis<=60 and target-hysteresis>=5
            and target==int(target) and hysteresis==int(hysteresis))

def apply_saved(config,data):
    for key in ('target','hysteresis'):
        if key in data.get('model_settings',{}):config[key]=data['model_settings'][key]
    return config


def present_recipients(config, lookup):
    mapping=config.get('recipient_presence',{}) if config.get('individual_presence',False) else {}
    return [p for p in recipients(config.get('phones')) if lookup(mapping.get(p,config.get('person')))=='home']


def mobile_actions(services):
    """List registered companion app actions, not generic notify entities."""
    return sorted('notify.'+name for name in services.get('notify',{}) if name.startswith('mobile_app_'))
