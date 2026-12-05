# Frontend final pass: blockers and workarounds

## Kettle scenario does not reach the mains (engine, not fixed here)

`POST /twin/control {action:"scenario", scenario:"kettle"}` marks the kettle on in `/twin/state`, but the power frames
that follow show no kettle (`truthW` 0, aggregate about 260 W). A second `on` trigger while it is already on changes
nothing. Switching it off and on again does splice a real activation (about 3.2 kW for about 80 s of twin time,
whatever `durationS` says).

Workaround in the tour (`boilKettle` in `frontend/src/tour/beats.ts`): off, then on, at 4x. Outside the tour the
`Kettle` button on Senses works once the scenario's own kettle has been switched off, or in any other scenario.
Likely cause: the scenario's appliance event is emitted before the NILM runtime resets for the time jump.

## NILM misattributes the first seconds of a boil

For the first few samples of a kettle activation the washing-machine and dishwasher models also fire (Senses says
`Washer on`, the Sankey shows three branches), then the estimate settles on the kettle. This is the models' real
behaviour, so the tour narration and `docs/DEMO.md` say it instead of hiding it.

## Console errors in replay

With no engine the page probes `/engine/health` every ten seconds and the browser logs each failed request as a 502.
The page cannot suppress these. Live mode is clean on all seven views.

## Tour dock at 1280x720

The dock takes about 120px, so at 1280x720 the view scrolls inside itself by roughly that much while the tour is open
(the spotlight scrolls its target into sight). At 1440x900 and 1920x1080 nothing scrolls.
