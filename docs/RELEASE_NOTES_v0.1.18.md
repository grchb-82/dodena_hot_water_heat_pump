# DODENA Hot Water Heat Pump v0.1.18

## Bug fixes

- Confirm sustained power drops in stable heat-pump operation before reporting a possible unmeasured draw.
- Cancel pending draw evidence during compressor interruptions and when superseded by a known draw or a new real temperature reference.
- Re-establish reserve predictions using coherent current display and internal temperature measurements, independently of draw-free cooling eligibility.
- Reconcile legacy transient-drop flags when stored calibration and operating events provide matching evidence.
- Update regular calibration scheduling after eligible draw-off calibration measurements to avoid redundant requests.
- Display explicit reserve quality states and suppress the fill gauge when its value is unavailable.

## Dashboard cards

- Add 14 selectable, profile-dependent DODENA cards to the Home Assistant card picker.
- Resolve entity identifiers using the associated device instance and entity permissions.
- Add visual device selection, configurable titles, optional branding, and compact layouts and detail options on supported cards.
- Register the packaged JavaScript resource in storage-managed dashboard resources.
- Provide an optional local navigation link from the reserve card to the draw-off calibration dashboard.
- Display estimated mixed-water volumes as whole litres without substituting values for unavailable data.

## Draw-off calibration

- Add phase-specific guided controls, missing-value indications, quality deadlines and abort confirmation.
- Display measured bucket-temperature curves and time-offset internal probe readings against cumulative draw volume.
- Add previous-session summaries, learned cold lead and delivery parameters.
- Calculate measured flow using plausible recorded bucket timings and allow explicit adoption of the suggested setting.
- Add diagnostic analysis of differences between outlet water and internal temperature readings to support investigation of an additional virtual outlet zone.

## Upgrade

Install version 0.1.18 and restart Home Assistant. Reload the browser or Companion App, open the dashboard card picker and search for DODENA. Select the corresponding device in the card editor. If resource registration is unavailable or managed through YAML, add `/dodena_hot_water_heat_pump/dodena-cards.js?v=0.1.18` as a JavaScript module in the existing resource configuration.

Existing draw-off measurements are available in the new session summary and curve. A virtual outlet zone is investigated diagnostically; its temperature and volume are not inferred as validated storage geometry. Reserve predictions remain estimates, and unresolved draw uncertainty can make them unavailable.
