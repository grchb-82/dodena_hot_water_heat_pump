# DODENA Hot Water Heat Pump v0.1.19

## Heating endpoint references and curve selection

- Estimate endpoint power using the median of recent stable compressor samples when sufficient observations are available. Retain the original reading and the sampling basis.
- Review isolated endpoint powers against comparable automatic references and exclude flagged powers from performance-curve fitting without deleting their recorded data.
- Expose candidate selection scores, endpoint review information and prospective reference-policy prediction errors by temperature range.

## Optional water meter integration

- Configure a whole-house cumulative water sensor and an optional flow sensor through integration options.
- Normalize supported volume and flow units to litres and litres per minute.
- Monitor report freshness, resolution, reporting delay, resets, implausible jumps and continuity.
- Offer opt-in confirmation of draw-free cooling intervals when fresh, sufficiently fine meter reports cover the interval and no detectable consumption is recorded.
- Use covered meter intervals to assess suspected draw-related power drops. Household consumption alone does not establish a hot water draw.
- Compare eligible bucket-calibration sessions with the observed cumulative household consumption.

## Hot water availability and diagnostics

- Display conditional all-cold and all-hot household consumption scenarios where sufficient temperature and meter evidence is available.
- Expose report quality, latest consumption, flow, possible draw volume and endpoint review information.
- Extend calibration, operating, event and draw-off export data with the corresponding evidence.
- Update dashboard cards and configuration translations.

## Upgrade and configuration

Install v0.1.19 over the existing integration and restart Home Assistant. Reload the frontend; if resources are managed manually, update the DODENA module URL to `/dodena_hot_water_heat_pump/dodena-cards.js?v=0.1.19`.

Open integration options and select the optional cumulative meter and flow sensors. Configure the maximum actual report gap, maximum measurement/reporting delay and meter resolution in litres. Defaults are 300 seconds, 60 seconds and 1 litre respectively. Adjust them to the actual sensor behaviour. Automatic meter-assisted draw-free confirmation is opt-in. Enable it only when the meter covers the entire water supply to the heat pump and publishes reliable physical readings, including unchanged readings. Home Assistant report timestamps alone do not prove that a new physical reading occurred. Resolution above 1 litre prevents automatic zero-consumption confirmation. Observation gaps and restarts are not bridged for meter evidence.

The total water meter cannot identify the hot-water fraction. The displayed consumption scenarios are conditional estimates, not measured hot-water consumption or guaranteed physical limits. Recent unreported consumption may be missing. Automatic endpoint temperatures remain inferred references.
