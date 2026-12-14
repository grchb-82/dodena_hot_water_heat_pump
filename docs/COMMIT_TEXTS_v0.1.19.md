# Commit title

release: DODENA Hot Water Heat Pump v0.1.19

# Commit body

- Use a robust median of stable compressor power before inferred heating endpoints and retain the original endpoint reading.
- Flag isolated automatic endpoint power references and exclude them from performance-curve fitting while retaining the recorded reference data.
- Expose performance-curve selection scores and reference-policy prediction errors by temperature range.
- Add optional whole-house water meter and flow sensor configuration, unit conversion and report-quality diagnostics.
- Detect stale reports, counter resets, implausible consumption and observation gaps.
- Support opt-in meter-assisted draw-free cooling calibration and power-drop plausibility checks.
- Add conditional all-cold and all-hot consumption scenarios for available hot water.
- Compare eligible bucket-calibration sessions with observed whole-house consumption.
- Extend CSV exports, diagnostic entities and dashboard cards with water-meter and endpoint evidence.
