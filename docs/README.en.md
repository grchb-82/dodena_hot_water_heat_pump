# DODENA Hot Water Heat Pump

Local Home Assistant integration for virtual temperature estimation, energy monitoring, operating statistics and maintenance reminders for domestic hot water heat pumps. Supports Generic and Ariston NUOS PRIMO 80/100 profiles. No cloud or physical device control.

Add `https://github.com/grchb-82/dodena_hot_water_heat_pump` as a custom integration repository in Marketplace/HACS, download and restart Home Assistant. For manual installation copy `custom_components/dodena_brauchwasser_wp` into `/config/custom_components/`. Back up first. Existing users must retain their config entry; the integration uses the `dodena_brauchwasser_wp` domain. Configure power, energy and ambient temperature sources on first setup.

Add DODENA cards directly using the dashboard card picker after restarting and reloading the frontend. Select the device in the visual editor. If storage-managed resource registration is unavailable, add `/dodena_hot_water_heat_pump/dodena-cards.js?v=0.1.20` as a JavaScript module in the dashboard resource settings or the existing YAML resource list. Native YAML card export is available using the configuration button. Estimated temperatures, uncertainty and heating time are not guaranteed and must not be used for safety or hygiene decisions. Live Home Assistant and Marketplace installation remain unverified. See the [German documentation](README.de.history.md) for detailed operating instructions.


## Calibration settings

Set independent heating and cooling request intervals from 5 to 120 minutes in five-minute increments. Both default to 30 minutes. The per-phase timer starts at the last successful measurement or request. Tapping a calibration notification opens the associated device page in the Companion App. The latest calibration eligibility sensor, CSV and diagnostics explain individual learning decisions. Extended measurements include per-field observation context. See [release notes](RELEASE_NOTES_v0.1.20.md).

## Cycle continuity and experimental model comparison

Physical cycle identity can survive a plausible restart gap of up to six hours. Observed runtime and elapsed time are reported separately. Unverified gaps split learning intervals; sensor and energy evidence cannot prove continuous physical operation. Legacy timing can represent a lower bound. Configuration interval categories are repaired for the associated registry entries. Cycle status, stratification, reference ambiguity and segmented error statistics are available in diagnostics. Experimental energy, hybrid, runtime and L3 predictions are diagnostic only and are captured prospectively against actual calibration readings. Data-driven candidates need independent cycles and sufficient coverage; energy-based scores require an observed draw-free interval.

## Hot water reserve and draw calibration

Select the DODENA reserve, storage settings and guided draw-off cards after upgrading. The guided card displays phase-specific actions, missing inputs, quality deadlines, previous session results and the measured draw curve. Implausible bucket timings are excluded from measured flow recommendations. A coherent complete temperature observation can re-establish reserve estimates after a draw; short power changes preceding compressor pauses are checked before being classified as suspected draws. The reserve starts with physical assumptions and available historical readings; values are estimates. Configure the measured cold inlet temperature. For Ariston, enter fresh display/L1–L3 readings before any draw, start the series, time each bucket, include the cold first water, measure the stirred bucket temperature and actual volume, enter the current probe readings and save. Continue until the warm delivery falls below the target, then finish the series. Incomplete or unobserved draw sequences do not train the model. Effective delivery capacity and cold lead can be fitted from suitable series; zone volumes require additional informative observations. The effective L3/L1/L2 probe order and nominal 30/40/30 weights are assumptions.

The optional operating log defaults to off, with a five-minute sampling interval when enabled (1–60 minutes configurable). The event and sample logs retain 30 days by default (1–90 configurable), capped at 10,000 events and 30,000 samples. Local exports include separate event, operating-data and draw-calibration CSV files. Use the 24-hour, 7-, 30- or 90-day long-term charts to inspect observed events and measurements. Reference comparisons are prospective and diagnostic; no automatic active-model replacement occurs. See the [German README](../README.md) for workflow details and limitations.


## Whole-house water meter

Configure the optional cumulative water meter and flow sensor in integration options. Set the maximum actual report gap (default 300 s), maximum measurement/report delay (60 s) and meter resolution (1 L) to match the source. Automatic draw-free confirmation is disabled by default; enable it only for reliable physical meter reports, including unchanged values, covering the entire supply to the heat pump. Home Assistant report freshness alone is not proof of a new physical reading. Resolutions above 1 L cannot establish automatic zero-consumption evidence. Restarts, gaps and counter resets break meter evidence. Total consumption does not identify the hot-water fraction. Reserve scenarios are conditional estimates and not guaranteed physical bounds. Endpoint power review and reference-policy prediction errors are also available in diagnostics.


## Optional cold-water learning

Enable cold-water learning in the integration options and select a whole-house cumulative meter with a resolution of 1 L or finer. The meter needs frequent physical readings, including unchanged readings. The possible draw window, including publication delay, must fit within 180 seconds. An optional flow sensor can help identify individual starts and multiple bursts.

Start WC learning on the **DODENA Hot water availability** card, then flush once within 90 seconds while other fixtures are idle. Repeat for at least three examples of each flush size. For the dishwasher, select the Home Connect **Operation state** sensor or a program-running binary sensor. For the washing machine, select its on/off binary sensor and its power sensor in W or kW. The default activity threshold is 10 W. The washer can stay in the same cycle for up to 15 minutes below that threshold. Enable each appliance's cold-only flag after confirming how it is connected.

Appliance attribution compares volume and time within the same operating or power phase across at least three earlier runs. When matching episodes are covered by the meter, the card can show an additional mixed-water estimate with their likely cold-water use taken into account. Simultaneous water use, limited meter resolution and publication delays can leave consumption unidentified or lead to incorrect attribution. The cold-water status sensor shows the last evaluated episode and the number of examples available for each consumer.

For the Generic profile, a recent real display reading can serve as the starting point for the meter scenarios.
