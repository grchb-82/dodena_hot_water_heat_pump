# DODENA Hot Water Heat Pump v0.1.17

## Hot water reserve and draw calibration

- Add an experimental three-zone thermal storage model with estimated mixed-water volume at 35, 38, 40, 45, 50 and 55 °C, adjustable shower temperature, remaining shower duration, mean storage temperature, stored thermal energy and thermal fill level.
- Initialize predictions from the available temperature estimate and usable historical internal probe readings. Identify the assumed effective probe order and zone weights, and display uncertainty when observations are insufficient.
- Add configurable inlet temperature, shower flow, cold-start allowance, zone weights and bucket volume.
- Add a persistent draw-calibration workflow with a measured initial probe snapshot, timed bucket draws, actual mixed-water temperature, measured volume, individual probe inputs, correction, completion and abort actions.
- Include cold first water without pre-flushing and record observed heating energy during and between draws. Pause ordinary calibration requests during the measurement series.
- Fit effective delivery capacity and cold-start allowance from suitable completed series. Adapt zone weights only when informative measurements support their identification. Recalculate the reserve after learning and expose the model quality.
- Provide native reserve, model settings and draw-calibration dashboard cards.

## Reference comparison

- Compare provisional power curves with the existing reference-weighting policy, 20% of that reference contribution, and measured data only.
- Record prospective predictions using training data preceding the current physical cycle. Compare errors on matched readings by temperature band and expose a candidate recommendation when sufficient coverage supports it.
- Add live comparison sensors and a comparison chart. The experimental candidates do not automatically replace the active estimator.

## Long-term analysis and exports

- Add selectable 24-hour, 7-day, 30-day and 90-day chronological calibration views with recorded heating phases, observation gaps, restart markers and draw-free measurement indicators.
- Plot observed local cooling-rate history and probe temperature differences, including ambient-temperature groups for coherent measurements.
- Extend calibration exports with candidate predictions, fit provenance, thermal model snapshots, internal cooling statistics and hot-water reserve estimates.
- Add separate event, optional operating-data and draw-calibration CSV exports per instance.
- Add configurable operating-data sampling and retention, with bounded local storage.

## Upgrade and use

Install the release, restart Home Assistant and export the dashboard cards again. Enable operating-data recording if desired. Set the actual cold-water inlet temperature before a draw series. For the Ariston draw workflow, enter fresh display/L1–L3 readings, start the series, then begin and end each measured bucket draw, enter the stirred bucket temperature and actual volume, and save the step. Include the cold first bucket and continue until delivery has fallen below the requested temperature. Finish the series to update the model.

Reserve values are experimental estimates, not measured water volumes or guarantees of delivery temperature. The nominal zone distribution and effective probe order are assumptions. Unknown withdrawals and missing observations can make estimates unavailable. Only suitable complete series contribute to model fitting. The initial reserve estimate excludes future heating; the draw fit accounts approximately for observed recovery. Other target temperatures remain model-based. No physical boiler switching is performed.
