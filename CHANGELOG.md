# Changelog

## 0.1.21

- Resolve notification device links within the owning Home Assistant configuration entry.
- Keep delivering notifications if the device registry cannot supply a valid device link.
- See [English release notes](docs/RELEASE_NOTES_v0.1.21.md).

## 0.1.20

- Treat unchanged coarse-meter readings as inconclusive when assessing a possible draw.
- Add WC flush learning to the hot-water availability card.
- Learn dishwasher fills from Home Connect and washing-machine fills from on/off and power readings.
- Show a conditional mixed-water estimate that accounts for likely cold-water consumption.
- See [English release notes](docs/RELEASE_NOTES_v0.1.20.md).

## 0.1.19

- Use a robust median of stable compressor power before inferred heating endpoints and retain the original endpoint reading.
- Flag isolated automatic endpoint power references and exclude them from performance-curve fitting while retaining the recorded reference data.
- Expose performance-curve selection scores and reference-policy prediction errors by temperature range.
- Add optional whole-house water meter and flow sensor configuration, unit conversion and report-quality diagnostics.
- Detect stale reports, counter resets, implausible consumption and observation gaps.
- Support opt-in meter-assisted draw-free cooling calibration and power-drop plausibility checks.
- Add conditional all-cold and all-hot consumption scenarios for available hot water.
- Compare eligible bucket-calibration sessions with observed whole-house consumption.
- Extend CSV exports, diagnostic entities and dashboard cards with water-meter and endpoint evidence.
- See [English release notes](docs/RELEASE_NOTES_v0.1.19.md).

## 0.1.18

- Confirm sustained power drops before inferring an unknown draw; cancel pending evidence on compressor interruptions or new temperature references.
- Recover reserve estimates using coherent real readings and reconcile matching legacy transient-drop events.
- Update regular calibration scheduling after eligible draw sessions.
- Add selectable DODENA dashboard cards, visual device selection and guided draw calibration.
- Add measured draw curves, session summaries, flow recommendations and outlet-zone diagnostics.
- See [English release notes](docs/RELEASE_NOTES_v0.1.18.md).

## 0.1.17

- Add experimental hot-water reserve prediction, configurable storage zones and persistent draw calibration.
- Learn effective delivery capacity and cold-start allowance from suitable draw series.
- Add full, reduced and measured-only reference comparison curves and prospective error scoring.
- Add chronological calibration, cooling-rate and stratification charts.
- Extend calibration CSV snapshots and add event, optional operating-data and draw-series exports.
- Add reserve and draw-calibration dashboard cards.
- See [English release notes](docs/RELEASE_NOTES_v0.1.17.md).

## 0.1.16

- Preserve plausible physical cycle continuity across restarts and separate observation gaps from learning intervals.
- Repair calibration interval entity categories.
- Add cycle diagnostics, segmented error statistics, reference ambiguity analysis, model transitions and thermal stratification summaries.
- Add diagnostic-only energy, adaptive hybrid, runtime and L3 model comparisons with prospective scoring.
- Extend calibration CSV and dashboard exports.
- See [English release notes](docs/RELEASE_NOTES_v0.1.16.md).

## 0.1.15

- Fix probe cooling interval selection across explicitly draw-free incomplete readings.
- Reject stale push replies after a cooling-session change or compressor interruption.
- Reject unstable extended readings from display cooling calibration.
- Record per-field capture context and expose detailed calibration eligibility and session-end diagnostics.
- Add separate persistent heating and cooling calibration intervals and device-page notification links.
- Add session-relative internal cooling chart and active-curve error annotation.
- See [English release notes](docs/RELEASE_NOTES_v0.1.15.md).

## 0.1.14 – GitHub packaging

- Public display name DODENA Hot Water Heat Pump; internal domain unchanged.
- Repository layout aligned with DODENA Zyxel, HACS metadata, documentation and new local boiler branding.
- No changes to the runtime Python modules or existing model logic.
- Original 0.1.14 features: remove duplicate Ariston calibration entities, reorder calibration card, rename discard button, export nine dashboard cards, empirical uncertainty sensors.

Earlier releases: [detailed history](docs/README.de.history.md).
