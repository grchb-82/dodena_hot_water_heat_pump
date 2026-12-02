DOMAIN = 'dodena_brauchwasser_wp'
# Numeric legacy fallbacks only; initial setup requires explicit target and hysteresis.
DEFAULTS = dict(power=None, energy=None, room=None, supply=None, person=None, phones=(), volume=100, target=55, hysteresis=5, standby=5, pump_min=100, pump_max=400, heater=1000, combo=1350, cold=10, cool=11, high_energy=3, long_run=8, profile="generic", humidity=None, air_warning=12, quiet_start="01:00", quiet_end="06:00", wp_limit=55, heater_limit=75, heater_power=1200, cop_initial=2.5, air_min=10, air_max=40, time_w=8, frost_start=5, frost_stop=16, anti_target=65, learn_heater=False, boost_next="unknown", nominal_wp_power=250, p1_target=55, p2_target=55, p1_time="06:00", p2_time="18:00")
PERIODS = ('tag','woche','monat','jahr')
MODES = ('waermepumpe','heizstab','kombiniert','sonstige')
MAINTENANCE = {'verdampfer':365,'anode':730,'luftwege':90,'kondensat':90,'sicherheitsventil':90,'legionellenkontrolle':30,'sichtkontrolle':30}
