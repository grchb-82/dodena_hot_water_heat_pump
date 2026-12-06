# DODENA Hot Water Heat Pump v0.1.16

## Fixes

- Preserve the physical heating or cooling cycle across a Home Assistant restart when the recorded operating state, energy counter and elapsed time support continuity.
- Separate physical cycles from observed learning intervals. Exclude unverified observation gaps from thermal learning and count cooling segments within the same physical cycle as a single cycle for model validation.
- Restore persisted cycle timing and observed operating statistics; record observation gaps and their reasons.
- Correct the entity registry category for heating and cooling calibration interval settings so they appear under Configuration.

## Diagnostics

- Add physical-cycle status, model-comparison status and thermal-stratification diagnostics.
- Report signed prediction bias, mean absolute error and maximum error by operating state, temperature band, stable compressor runtime and model version.
- Flag overlapping automatic heating-end references for investigation without treating ambiguous electrical power readings as proof of an incorrect endpoint.
- Record model transitions and summarize historical model labels.
- Include physical cycle identifiers, observation gaps and experimental predictions in calibration exports and extend the dashboard exports.

## Experimental model comparison

- Evaluate energy-based and power-based estimates, a bounded adaptive hybrid, a power/runtime regression and an L3-based temperature proxy.
- Capture predictions before the actual calibration value is incorporated; compare errors with the live estimate on matching observations.
- Evaluate data-driven candidates on cycles excluded from their training data and report readiness and coverage limitations.
- Analyze L1–L3 temperature differences and the relationship between L3 and the display temperature, distinguishing coherent readings from raw observations.
- Experimental estimates are diagnostic only. Energy-based comparisons require a valid observed interval with confirmed absence of hot-water draw.

## Upgrade

Back up Home Assistant, install the release and restart. Keep the existing configuration entry and re-export dashboard cards if desired. Cycle continuity is inferred from available evidence, not guaranteed: missing observations cannot establish the exact physical behavior of the heat pump. Longer or contradictory gaps start a new cycle when continuity cannot be established. Legacy cycle timing may be recovered only as a lower bound. Estimated temperatures are not suitable for safety or hygiene decisions.
