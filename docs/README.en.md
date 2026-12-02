# DODENA Hot Water Heat Pump

Local Home Assistant integration for virtual temperature estimation, energy monitoring, operating statistics and maintenance reminders for domestic hot water heat pumps. Supports Generic and Ariston NUOS PRIMO 80/100 profiles. No cloud or physical device control.

Add `https://github.com/grchb-82/dodena_hot_water_heat_pump` as a custom integration repository in Marketplace/HACS, download and restart Home Assistant. For manual installation copy `custom_components/dodena_brauchwasser_wp` into `/config/custom_components/`. Back up first. Existing users must retain their config entry; the internal domain and storage identifiers are unchanged. Configure power, energy and ambient temperature sources on first setup.

Export native dashboard cards using the configuration button. Estimated temperatures, uncertainty and heating time are not guaranteed and must not be used for safety or hygiene decisions. Live Home Assistant and Marketplace installation remain unverified. See the [German documentation](README.de.history.md) for detailed operating instructions.
