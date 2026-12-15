# DODENA Hot Water Heat Pump v0.1.20

## Water-meter correction

An unchanged reading from a coarse meter leaves a possible draw inconclusive. Positive consumption remains usable as evidence of household water use.

## Cold-water learning

- Mark a WC flush for learning on the hot-water availability card. Three comparable examples of a flush size allow the integration to recognize later events of that size.
- Select the dishwasher's Home Connect operation-state sensor or a program-running binary sensor. Select the washing machine's on/off binary sensor and its power sensor in W or kW. Enable the cold-water option for each appliance with a confirmed cold-only supply.
- Learn typical fill volumes and timing within an operating or power phase from repeated programs. Use optional flow readings to help locate individual fills and reject observed multiple bursts.
- View the number of learned examples, appliance states and last attribution in the cold-water status sensor. The availability card can show an additional mixed-water scenario that accounts for estimated cold-water use.

## Upgrade and setup

Install v0.1.20 over the existing integration, restart Home Assistant and reload the frontend. For resources managed manually, use `/dodena_hot_water_heat_pump/dodena-cards.js?v=0.1.20` as a JavaScript module.

Enable cold-water learning in the integration options. Use a whole-house cumulative meter that provides frequent physical readings, including unchanged readings, at a resolution of 1 L or finer. The possible draw window, including reporting delay, must fit within 180 seconds. For WC training, start learning on the card, flush once within 90 seconds and keep other fixtures idle. Appliance attribution uses at least three comparable earlier runs. With a whole-house meter, every attribution is an estimate and overlapping consumption can remain unresolved.

For the Generic profile, a recent real display temperature can serve as the starting point for the meter scenarios when learning is enabled.
