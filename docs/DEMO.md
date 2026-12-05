# Homeostat: the three-minute demo

The guided tour is the script. Press **Tour** in the top bar: each step opens the right view, sets the twin to the right
moment, frames the thing to look at and shows the line to say. **Next** / **Back** or the arrow keys move through it,
the numbered dots jump to a step, **Esc** ends it. Progress survives a reload, and **Tour** resumes where you stopped.

Before you start:

- `npm run dev`, open the page, wait for `Engine live` in the top bar. If it says `Replay`, the engine is not running:
  the tour still narrates every step, but nothing can be dragged or triggered (say so, and show the recording).
- Use a 1920x1080 window. At 1280x720 the view scrolls a little while the tour dock is open.
- Open Hears once beforehand and press `Enable microphone`, so the browser permission prompt is out of the way.
- Arrow keys drive the tour unless the focus is in a slider, a text field or a toggle group; click an empty area first.

Eight steps, about twenty seconds each. Steps 1, 2, 3, 5, 7 and 8 have more than one part; `Next` walks through them.

## 1. Home as a graph (Home, bare house)

- **Set up by the tour:** resets the home to the `bare` preset.
- **Do:** press `Graph`, then `Plan`. `Next`. Press `Sensing` and pick `Motion sensor (PIR)`, then `Output` and pick
  `Ceiling light`.
- **Say:** "This is a bare house: seven rooms, no sensors, lights off. The floor plan is also a graph: a room is a
  node, a door is an edge. Everything a room gains unlocks a skill: with a motion sensor and a light, 'Lights follow
  people' unlocks and the room's IQ climbs. The devices here are simulated by the twin and badged synthetic."
- **If it does not react:** press `Bare` at the top right yourself; if the menu does not open, click the living room
  first so its anatomy is shown.

## 2. Who is where (Home equipped, then Senses)

- **Set up by the tour:** resets to the equipped terrace and starts the `morning-rush` scenario (06:55, 4x).
- **Do:** drag Ava's marker into the kitchen. `Next` (Senses opens on the fusion panel). Switch `Bluetooth` off.
- **Say:** "Fully equipped, the home keeps one belief per housemate. Filled marker: what the home believes. Hollow ring:
  the twin's ground truth. Dashed arrow: where someone is heading, with probability and ETA. Six methods each vote for a
  room and a filter over the room graph fuses them. The accuracy table is measured on the simulated twin day: all six
  together beat any one alone."
- **If it does not react:** the belief needs a few seconds to catch up after a drag; if a marker will not drag, press
  `1x` and try again. The tour switches every method back on when you move on.

## 3. Preferences, context, conflict (People)

- **Set up by the tour:** presses `Hoodie day` (19:15, living room, temperature), then `Light conflict` (20:30, light).
- **Do:** on Ava's card switch `hoodie` to `T-shirt` and back. `Next`.
- **Say:** "Ava likes it cool in a T-shirt, but tonight she wears a hoodie: same person, different context, so her ideal
  shifts and the room's target moves with it. Ben loves bright light, Cleo gets migraines. Each curve is one person's
  dissatisfaction; the line is the target that keeps the worst-off person least unhappy, and the ledger gives more
  weight next time to whoever gave way."
- **If it does not react:** press `Hoodie day` or `Light conflict` in the panel header yourself and wait two seconds.

## 4. Chat calibration (People)

- **Set up by the tour:** the `hoodie-day` scene again, temperature in the living room.
- **Do:** pick `Ava`, press `I'm too cold`.
- **Say:** "Nobody fills in a settings page. 'I'm too cold' is parsed into who, which dimension, which way and how much,
  and nudges Ava's preference vector for this room, clothing and hour. You see the vector before and after, her ideal
  moving and the room target following. The badge says whether Claude, Gemini or the local parser read the sentence."
- **If it does not react:** Claude or Gemini take 2-4 s; with neither available the engine's own parser answers at once.
  Type the sentence and press Enter if the quick button is greyed out.

## 5. No new sensors (Senses, then Metabolism)

- **Set up by the tour:** the `kettle` scenario (16:00, Ben in the kitchen); on the second part it switches to 4x and
  boils the kettle; on the third it boils it again and opens Metabolism on the Sankey.
- **Do:** drag Ava into the living room on the small plan. `Next`, wait about ten seconds for the kettle. `Next`.
- **Say:** "Wi-Fi already fills the house. The model reads raw channel state and reports presence, activity and
  breathing. The CSI is public recorded data spliced to match the twin, and the skeleton is a pose prior for the
  detected activity, not regressed from the signal. One meter on the mains: a seq2point network per appliance pulls the
  kettle out of the total, with the twin's truth as the dashed line. In the first seconds it may blame the washing
  machine; then it settles on the kettle. The same estimate is the new branch on the live Sankey."
- **If it does not react:** press `Kettle` at the top of Senses. The model needs 30 s of twin time on either side of a
  sample, so at 1x the kettle takes half a minute to show: press `10x`.

## 6. Metabolism

- **Set up by the tour:** nothing; the plan for the day is already solved.
- **Do:** drag the eco slider from `Cheapest` to `Greenest`, then point at the headline.
- **Say:** "The day is a MILP over 48 half-hours against real UK Octopus Agile prices and grid carbon intensity.
  Money is in złoty at the National Bank of Poland rate for that day, the source line says which. Slide towards
  greenest: the dishwasher, the washing machine and the heating move, and the headline is the saving against the usual
  routine: about −3,33 zł with the gas boiler. Prices and carbon are a saved copy of the public APIs, demand is a
  forecast shown with its band."
- **If asked why złoty for UK prices:** the tariff is real and British; only the display is converted (1 GBP = 5,3218 zł,
  NBP table A, 2026-12-04). The `zł / £` switch next to `Gas boiler / Heat pump` shows the same plan in pounds.
- **If it does not react:** the solver line under the slider shows the last solve; wait for it to say `optimal`. In
  replay the slider reads eleven pre-solved plans.

## 7. A home that hears (Hears)

- **Set up by the tour:** nothing; the sound model runs in this tab.
- **Do:** press `Enable microphone` and pour water next to the laptop, or press `Or play running water`. `Next`, then
  name a sound and record five examples if there is time. Optional: open the node page on a phone for a second
  microphone (`npm run dev:lan`, scan the code in Hardware > Phone as mic); both then hear the tap and the home keeps
  one event in the louder room.
- **Say:** "Sound is classified in this tab by YAMNet with a small head trained on household clips. Audio never leaves
  the browser and speech frames are dropped. Water leak, kitchen. One microphone stands in for ten single-purpose
  sensors, and it learns a new sound from five examples. It is not perfect: its measured accuracy is on the page."
- **If it does not react:** play a sample from `Play a sample`; they are held-out clips the model gets right. If the
  microphone is blocked, the panel says how to allow it.

## 8. Real hardware, and every process (Hardware, then Processes)

- **Set up by the tour:** nothing.
- **Do:** point at the setup flow, press `Run the simulators` to show the command. `Next`, press `Upload a photo` and
  pick a fridge photo. `Next` (Processes opens), open `Trace explorer` and click an `Act` event.
- **Say:** "The same pipeline runs on real devices: this flow takes an ESP32 from wiring to live readings, and the
  simulators post to the same routes, badged synthetic. A fridge photo becomes ingredients and dish ideas, through
  Claude, Gemini or a local CLIP model; the badge says which. And this is every backend process with its causes: each module
  with its status, data source and a model card of measured metrics, and any action traced back to the raw signal."
- **If it does not react:** without Claude or Gemini the local CLIP path answers, more slowly and more roughly: say so. If
  a trace event has no chain, pick a newer `Act` event; old causes leave the 400-event buffer.

## Keyboard, for the presenter

| Key | Does |
| --- | --- |
| `Ctrl/Cmd+K` | Command palette: views, tour steps, scenarios (morning-rush, hoodie-day, light-conflict, kettle, leak, fall, empty-house), clock, theme, people, rooms |
| `1` to `7` | Home, Senses, People, Metabolism, Hears, Hardware, Processes |
| `Space` | Run or pause the clock |
| `[` and `]` | Slower and faster (1x, 10x, 60x, 600x) |
| `T` | Start or end the tour; arrows step through it |
| `?` | Shortcut sheet |
| `Esc` | Close the top layer |

A fresh browser opens on the welcome: `Enter` starts the tour, `Esc` goes straight in. To show an alert from any view, open the palette and run `Leak` or `Fall`: a toast appears at the top right, `See why` opens its causal chain.

## If the engine dies mid-demo

The top bar says `Reconnecting` and the page keeps its last state. Restart the engine with `npm run dev:engine`; the
page reconnects by itself. If it will not come back, reload the page: with no engine it plays the bundled recording of
the same day and the badge says `Replay`. The tour still narrates every step, the day scrubber and the speed buttons
work, and controls that need the engine are greyed out with the reason in their tooltip. While in replay the page looks
for the engine every ten seconds and switches back to it on its own.
