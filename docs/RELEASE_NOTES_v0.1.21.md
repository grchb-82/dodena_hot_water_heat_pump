# DODENA Hot Water Heat Pump v0.1.21

## Home Assistant compatibility

- Use Home Assistant's configuration-entry-scoped device registry API for warning and calibration notification links ahead of the removal of `async_get_device()` in Home Assistant Core 2027.8.
- Route device links to the correct DODENA instance when multiple instances are configured.
- Deliver warning notifications without a device link and send calibration notifications to the integrations page when the device is unavailable.

Install v0.1.21 over the existing integration and restart Home Assistant.
