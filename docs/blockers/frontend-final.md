# Frontend final pass: blockers and workarounds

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
