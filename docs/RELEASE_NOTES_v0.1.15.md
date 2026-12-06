# DODENA Hot Water Heat Pump v0.1.15

## Calibration fixes

- Preserve a probe's cooling interval across an incomplete intermediate reading only when the interval is explicitly confirmed as draw-free, the room-temperature integral is present, and observation continuity is established.
- Reject unstable extended display readings from heat-loss calibration.
- Reject delayed notification replies after a cooling-session change or during a compressor interruption.
- Roll back both the measurement and its calibration clock if the initial storage write fails.

## Measurement capture and diagnostics

- Capture electrical power, ambient temperature, operating state, runtime, stable runtime and observation timestamp for every entered display/L1–L5 field.
- Use field-specific power and timing in parallel heating models. Require verified continuity and stable compressor runtime for each eligible point.
- Use field-specific timestamps and ambient integrals for internal cooling intervals when recorded.
- Add a native latest-calibration eligibility sensor with detailed attributes, per-measurement CSV reason codes, and integration diagnostics.
- Record up to 100 cooling-session termination events, including observation gaps, input loss, operating-state changes and unsuccessful restart continuity checks.

## Features

- Independent heating and cooling calibration intervals: 5–120 minutes in five-minute increments, both defaulting to 30 minutes.
- Persist settings and per-phase request/measurement clocks per device instance. Apply changes on the next scheduling check.
- Open the associated Home Assistant device page when a calibration notification is tapped on iOS or Android. Fall back to the integration overview if the device cannot be resolved.
- Add a session-relative internal cooling chart and active-curve error annotation. Distinguish provisional fit error from validation error.
- Include the new entities in exported calibration and dashboard cards.

## Installation and verification

Back up Home Assistant, install the release through the custom repository or copy the component directory, run the configuration check and restart. Keep the existing configuration entry. Re-export dashboard cards to include the new controls and chart.

The local regression suite contains 192 tests, including simulated Home Assistant entity/platform tests. Live Companion App navigation, actual Home Assistant installation, and physical calibration validation require an on-device check.

Field capture time is the time the value is submitted in Home Assistant, not an independently measured physical sampling instant. Missing historical observations are not reconstructed. The learning status identifies eligibility, not a guarantee of prediction accuracy. An open push request, quiet hours, presence and operating-state checks may extend the configured interval.
