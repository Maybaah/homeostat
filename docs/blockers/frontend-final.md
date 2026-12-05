# Frontend final pass: blockers and workarounds

## NILM misattributes the first seconds of a boil (fixed in the NILM second pass)

Washer, dishwasher and microwave can no longer switch on while the kettle is on or for 60 s after it, and the washer model was retrained with kettle-like hard negatives. Smoke test at 19:00: only `Kettle on` during the first 30 s of a boil. The tour narration and `docs/DEMO.md` lines about three branches can be dropped; the Sankey may still show a small dishwasher estimate (up to about 300 W) during a boil, since only the on flags are suppressed.

## Tour dock at 1280x720

The dock takes about 120px, so at 1280x720 the view scrolls inside itself by roughly that much while the tour is open
(the spotlight scrolls its target into sight). At 1440x900 and 1920x1080 nothing scrolls.
