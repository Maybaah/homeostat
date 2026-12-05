# Homeostat: view briefs

What each screen must show and let the jury do. Companion to `docs/SPEC.md` (4.8) and `docs/DESIGN.md` (the design language). Every panel that shows a signal or a number carries a data-source badge. Every view has exactly one focal element; the rest supports it.

## Always visible

- Product mark, view navigation.
- Twin clock (time of the twin day, large), transport (play, pause, speed, seek along the day), mode badge (twin / hardware / replay), connection state.
- Trace ticker: the latest backend step in one line (stage, module, title); opens the trace explorer.
- Demo tour control.
- Command palette (`Ctrl/Cmd+K`): jump to a view, start the tour at a step, run a twin scenario, play or pause, set the speed, switch theme, pick a person or a room.
- Notification bell with an unread count and a short history; alerts raise a toast from any view with `See why` (opens the causal chain) and can be acknowledged.
- Help (`?`): the welcome, the shortcut sheet, the palette. Settings: theme, clock speed, motion, currency, data source.
- First run: a full-screen welcome with two actions, `Take the 3-minute tour` and `Explore on my own`.
- Keyboard: `1`-`7` views, `Space` play or pause, `[` `]` speed, `T` tour, `?` shortcuts.
- A view that is still waiting for the first message shows "Connecting to the home"; a view that crashes shows `Reload this view`; an unknown address shows a designed 404.

## 1. Home (focal: the house)

- Two floors of the UK terrace as a floor plan. A `Plan | Graph` switch morphs it: room rectangles become nodes, doors and stairs become edges. The morph is the signature moment; it must be smooth and reversible.
- People are coloured markers with initials placed by **belief**; when belief differs from twin truth, a ghost marker shows the truth. Selecting a person tints rooms by that person's posterior. The heading-to prediction is a dashed arrow along the edge with its probability and ETA.
- Rooms show what is on: light level as fill brightness, temperature, lit output icons, a ring for Room IQ.
- **Drag a person into a room** (calls `/twin/move`): the belief catches up over the next seconds, outputs follow.
- Selecting a room opens its **anatomy**: inputs on the left, the skills ladder in the middle, outputs on the right, with links showing which inputs feed which skills and which skills drive which outputs. Locked skills list what is missing. `Add input`, `Add sensing method`, `Add output` buttons; adding one animates the newly unlocked skill and the IQ count. A calibration meter grows with observations.
- Presets `Bare` and `Equipped`. In `Bare` nothing reacts and lights stay off: that is the starting point of the story.
- `Add room` and connect it to a neighbour; remove rooms and edges.
- For the selected room: "why is it like this?", the latest actuation with its causal chain.
- **3D** (`Plan | Graph | 3D`, the default when WebGL is available, remembered per browser): the same store drawn as a model of both floors, built from the room rectangles and edges. The switch from Plan is the plan standing up. Drag to orbit, wheel to zoom, right-drag to pan; `Front`, `Top`, `Explode floors`, `Reset`; double-click a room to fly to it; hover for name, temperature, light and who is there; click selects the room for the anatomy panel. People are solid figures placed by belief with a probability ring, a hollow figure marks twin truth, a dashed arc with probability and ETA marks heading-to, and dragging a figure onto a room calls `/twin/move`. Lit rooms glow warm white by level, the sun follows the twin clock, radiators glow in the heat hue, Wi-Fi links, sound events, running water, appliances and leak alerts appear in their domain hues. Layer pills: People, Light, Heat, Signals, Labels. Without WebGL, or if the context is lost, the view says so and falls back to Plan.

## 2. Senses (focal: three signals becoming knowledge)

Three lanes, each drawn left to right as **raw -> model -> inference -> meaning**:

- **Wi-Fi**: scrolling CSI amplitude heatmap (subcarrier x time) -> model chip (architecture, held-out accuracy) -> activity probabilities, presence probability, a skeleton and a breathing trace with bpm -> "Ava · living room · sitting".
- **Power**: mains total (streaming) -> seq2point chip -> per-appliance estimate against twin truth -> "kettle on, so someone is in the kitchen".
- **Sound**: mel spectrogram (twin clip or live microphone) -> YAMNet + head chip -> event with confidence -> "WATER LEAK · kitchen".

Side panel, **fusion**: for the selected person, room posteriors per method next to the fused posterior; toggles to switch methods off and watch the belief degrade; the measured accuracy table (each method alone vs hybrid).

Triggers: a mini plan to drag a person, and buttons for kettle, tap, door slam, fall.

Interactions: one time crosshair is shared by the Wi-Fi heatmap, the mains trace and the appliance trace: hovering any of them marks the same instant on the others with their readouts (the heatmap answers with the nearest CSI window, or says the instant is older than its windows). Choosing an appliance redraws its estimate and truth pair from the left while the y-axis rescales smoothly. Clicking a method row in the fusion panel shows only that method's posterior on the mini plan; the row carries an eye mark, the plan note reads `Viewing <method> alone`, and a second click or the Fused row returns to the fused belief.

## 3. People (focal: the compromise)

- Three cards (Ava, Ben, Cleo): what they carry, clothing selector (T-shirt, hoodie, ...; shows clo), preferred temperature, light and volume with confidence, the latent vector as a small glyph.
- **Conflict stage**: pick a room and a dimension. One dissatisfaction curve per person over the target axis, each ideal marked, the chosen target marked, the fairness ledger (who gave way recently and the resulting weights), and the explanation sentence from the engine.
- **Context shift**: switching Ava to a hoodie moves her ideal; the delta and the reason are shown.
- **Chat calibration**: type as a chosen person ("I'm too cold", "too bright"). Show the parsed intent (who, dimension, direction, magnitude, parsed by Gemini or by the local parser), the vector before and after with the change animated, the ideal moving on the curve, the output target following, and the update history.

Interactions: a chat nudge animates before to after in 480 ms on the preference glyph (lines mark the values before) and on the compromise chart, where the person's disc glides from a dashed ring left at the ideal before the nudge and the old curve stays as a dashed ghost. Five quick phrases cover both directions of temperature and light plus volume (`Too cold`, `Roasting`, `Too bright`, `Too dim`, `Too loud`); all five parse without a language model.

## 4. Metabolism (focal: the day re-planning itself)

- Headline: "Today: −X zł · −Y kg CO2 · comfort Z%" (money in the engine's display currency, PLN by default, with a zł / £ switch next to the heat-source toggle and a source line naming the NBP rate), baseline against plan.
- **Live Sankey**: grid, gas, mains water -> appliances and heating -> rooms -> people. Carrier colours (electricity, heat, water), particles moving with speed proportional to flow, carrier toggles, live cost and CO2 rate.
- **Day planner** across 48 half-hours: price curve, carbon intensity, demand baseline vs planned with the forecast band, a Gantt of flexible loads (ghost bar = baseline, solid bar = planned, with the reason on hover), heating strips per room against occupancy.
- **Eco slider** (cheapest <-> greenest): re-plans on change, bars glide to new slots, headline counts to the new value; solver line ("MILP · N variables · 0.3 s · optimal"). `Apply plan` hands it to the twin.
- Sources shown: Octopus Agile product and region, Carbon Intensity API, forecast model.

Interactions: hovering a Sankey link traces that flow end to end (everything that feeds its source, everything its target feeds, down to the people) and dims the rest; the tooltip gives watts or L/min, the cost rate in the display currency and the share of that carrier right now. Clicking a node pins its trace until it is clicked again, `Esc` is pressed or the `Tracing ...` chip is used. One vertical crosshair runs through every planner row and its readout names the half-hour, price, grid carbon, planned against usual demand and the loads and heating that run then. Planner curves wipe in once (480 ms) and morph when the plan changes. The headline row (saving, CO2, comfort) stays on one line at 1280, 1440 and 1920 and uses the display currency's decimal separator for every figure.

## 5. Hears (focal: the live spectrogram and the event card)

- `Enable microphone` with the privacy statement (audio never leaves this tab, no speech recognition, speech frames are dropped).
- Large live spectrogram; the current detection as a big card ("WATER LEAK · kitchen · 0.94"); AudioSet top-k; a timeline of home events.
- `Play sample` buttons for bundled clips, for a room without a usable microphone.
- **Teach a sound**: name it, record 5 examples with progress, see it detected; list of taught sounds with `forget`.
- "One microphone instead of 20 sensors": a grid of the sensors it replaces (leak sensor, door contact, fall detector, appliance status, smoke alarm listener, ...) that light up as their events are heard.
- Which room this laptop is in.
- **Microphone nodes** (shown while any is live): each phone running `/node` with its name, room, loudness in dBFS and what it heard last. A home event heard by several nodes shows "heard by" with each node's room, confidence and level, loudest first.
- **`/node`** (no rail, phone-first): node name and room (or `?room=kitchen&name=Ava's phone`), one big `Start listening` button, the privacy line, a level bar and a 4 s spectrogram strip, the last detection and what the home was told, a screen wake lock, and retry with backoff when the engine is unreachable.

Interactions: a scrub strip above the home-events list has one bar per event in order (height is confidence, colour is severity); moving or dragging across it shows the event and scrolls its row into view, arrow keys step through it. Clicking a bar or a row puts that event in the detection card (label, confidence, room, the microphone nodes that heard it, the top classes at that moment) until it is dismissed with the close button or `Esc`. New rows enter with a layout animation.

## 6. Hardware (focal: a device coming alive)

- Mode switch twin / hardware.
- **Setup flow**: choose a device (ESP32-CAM, BLE scanner, CSI node, power meter, this laptop's microphone, phone as microphone) -> wiring and flashing instructions with the engine address filled in -> waiting for first contact (live) -> assign to a room -> calibration (walk the rooms for BLE fingerprints) -> live readings.
- **Phone as microphone**: open the node page on the phone (the LAN URL as text and as a QR code drawn in the page, no external service; `npm run dev:lan` first) -> allow the microphone -> the node appears live -> assign the room. Node pages are listed in the device list as `microphone` devices.
- Device list: online state, last seen, room, reading rate. A note on how to run the simulators.
- **Fridge**: latest camera frame or an uploaded photo -> ingredients with confidence -> dish cards (uses, missing, minutes); a badge for the path that produced it (Gemini or local CLIP).

Interactions: copy buttons confirm with `Copied` without changing width; the setup stepper has one progress line that fills to the current step and the step body slides in from the side it came from; first contact shows elapsed time, the last heartbeat on that route and how many such devices the engine knows, with no spinner.

## 7. Processes (focal: the whole pipeline at once)

- Every module as a node in a layered map by stage (sense -> infer -> fuse -> decide -> act, with the learn and plan loops), with live activity (calls, latency), status (ready, degraded, stub) and data source.
- Clicking a module opens its **model card**: architecture, training data, split, measured metrics, artifact.
- **Trace explorer**: filter by stage, room, person, module; selecting an event draws its causal chain back to the raw signals.

Interactions: hovering or focusing a module highlights every path that leads into it and out of it and dims the rest; arrow keys move between modules by position and the detail panel follows when it is open. In the trace explorer the selected event scrolls into view and its causal chain enters one column at a time, once per selection.

## Demo tour

Eight steps, one per beat in SPEC section 1. Each step navigates to the view, sets up the twin through a named scenario, points at the element to watch and shows one or two lines of narration. Next / previous, arrow keys, exit at any time.
