# Frontend: Metabolism and Hardware views

- Eco slider has 11 stops (0, 0.1 .. 1): they match the plans the engine precomputes and the 11 plans bundled in the replay, so every stop answers in well under the 480 ms glide.
- The view asks the engine for its own plan (`GET /energy/plan?eco=&heat=`) instead of following the pushed `plan` message: another client moving its slider must not move this one. Only the `applied` flag of the same plan id is taken from the push.
- Heat-pump delta next to the toggle: the plan for the other heat source at the same eco is fetched once per eco value, 0.9 s after the slider rests, and cached. Because every plan GET publishes a `plan` message, the current plan is requested again afterwards so other views keep the plan this view shows.
- Price and carbon plots do not start at zero: they are line charts and the point is where the cheap and clean windows are. Their range is printed at the right edge. Demand starts at zero.
- Each flexible load is drawn on the price and carbon plots as a dashed frame (usual slot) and a filled band (planned slot), so the reason for the move can be read off the curve.
- Sankey: laid out by d3-sankey with fixed columns (sources, appliances and boiler, rooms and water uses, people and sinks) and a fixed node order; drawn on one canvas with positions eased towards each new layout, so 1 Hz updates glide instead of jumping. Radiator nodes are folded into the boiler-to-room links (one radiator per room adds a column and no information).
- Water is in L/min and energy in kW, so they cannot share a scale: water bands are drawn at 0.35 kW of thickness per L/min and the panel shows both keys (1 kW, 5 L/min).
- A newly switched-on appliance is outlined and labelled "<name> on" for 8 s once it carries at least 0.25 kW; smaller NILM flickers appear without the callout.
- People end the Sankey as person chips when the engine links a room to a person; the engine's per-person `attribution` (which also covers heat and water) is shown as a "Used by" row under it. Sinks ("Nobody present", losses, drain) are drawn in the quietest ink.
- The "now" cursor and all device times are read from the hour and minute in the engine's time string, not through `Date`, because the engine sends local twin time without a zone.
- Hardware setup flow, "first contact": a device counts as new when it is online now and was not online when the waiting step opened; already known devices of the kind can be picked by hand.
- BLE calibration drives both `POST /hardware/calibration` (per-room, per-scanner means shown as the fingerprint table) and `POST /presence/calibrate` (what the fusion actually fits); the result line reports the fusion's `fitted` flag.
- Firmware instructions put `http://<page hostname>:8000` in `ENGINE_URL`; on localhost the placeholder says to use the laptop's LAN address. Simulator commands use the page origin, which works because Vite proxies `/engine`.
- This laptop's microphone is registered as a `microphone` device from the browser and kept online by a re-register every 8 s while the tab measures the level; only the level bar is drawn here, the classifier lives in the Hears view.
- Uploaded fridge photos are downscaled to 1280 px JPEG in the browser before `POST /fridge/analyze`, to keep the JSON body small.
- The simulators note moved into a popover on the Devices panel header so the device table keeps its height.
