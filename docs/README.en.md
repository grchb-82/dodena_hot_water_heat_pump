# DODENA Hot Water Heat Pump

Local Home Assistant integration for virtual temperature estimation, energy monitoring, operating statistics and maintenance reminders for domestic hot water heat pumps. Supports Generic and Ariston NUOS PRIMO 80/100 profiles. No cloud or physical device control.

Add `https://github.com/grchb-82/dodena_hot_water_heat_pump` as a custom integration repository in Marketplace/HACS, download and restart Home Assistant. For manual installation copy `custom_components/dodena_brauchwasser_wp` into `/config/custom_components/`. Back up first. Existing users must retain their config entry; the integration uses the `dodena_brauchwasser_wp` domain. Configure power, energy and ambient temperature sources on first setup.

Export native dashboard cards using the configuration button. Estimated temperatures, uncertainty and heating time are not guaranteed and must not be used for safety or hygiene decisions. Live Home Assistant and Marketplace installation remain unverified. See the [German documentation](README.de.history.md) for detailed operating instructions.


## Calibration settings

Set independent heating and cooling request intervals from 5 to 120 minutes in five-minute increments. Both default to 30 minutes. The per-phase timer starts at the last successful measurement or request. Tapping a calibration notification opens the associated device page in the Companion App. The latest calibration eligibility sensor, CSV and diagnostics explain individual learning decisions. Extended measurements include per-field observation context. See [release notes](RELEASE_NOTES_v0.1.17.md).

## Cycle continuity and experimental model comparison

Physical cycle identity can survive a plausible restart gap of up to six hours. Observed runtime and elapsed time are reported separately. Unverified gaps split learning intervals; sensor and energy evidence cannot prove continuous physical operation. Legacy timing can represent a lower bound. Configuration interval categories are repaired for the associated registry entries. Cycle status, stratification, reference ambiguity and segmented error statistics are available in diagnostics. Experimental energy, hybrid, runtime and L3 predictions are diagnostic only and are captured prospectively against actual calibration readings. Data-driven candidates need independent cycles and sufficient coverage; energy-based scores require an observed draw-free interval.

## Hot water reserve and draw calibration

Export the native dashboard cards after upgrading. The reserve starts with physical assumptions and available historical readings; values are estimates. Configure the measured cold inlet temperature. For Ariston, enter fresh display/L1–L3 readings before any draw, start the series, time each bucket, include the cold first water, measure the stirred bucket temperature and actual volume, enter the current probe readings and save. Continue until the warm delivery falls below the target, then finish the series. Incomplete or unobserved draw sequences do not train the model. Effective delivery capacity and cold lead can be fitted from suitable series; zone volumes require additional informative observations. The effective L3/L1/L2 probe order and nominal 30/40/30 weights are assumptions.

The optional operating log defaults to off, with a five-minute sampling interval when enabled (1–60 minutes configurable). The event and sample logs retain 30 days by default (1–90 configurable), capped at 10,000 events and 30,000 samples. Local exports include separate event, operating-data and draw-calibration CSV files. Use the 24-hour, 7-, 30- or 90-day long-term charts to inspect observed events and measurements. Reference comparisons are prospective and diagnostic; no automatic active-model replacement occurs. See the [German README](../README.md) for workflow details and limitations.
