# Homeostat design language

The home is a living organism and this page is the instrument that reads it: anatomy (the room graph), senses (Wi-Fi, power, sound), metabolism (flows), mind (preferences and decisions). It is shown on a projector to a jury sitting about 5 metres away. Everything below follows from those two facts.

Tokens live in `frontend/src/styles/tokens.css` (CSS variables, dark and light), the Tailwind mapping in `frontend/src/styles/index.css`, and the TypeScript side (labels, person and domain lookups, canvas colours) in `frontend/src/design/tokens.ts`. Primitives are in `frontend/src/primitives/` and are all shown on the `/kit` route.

## 1. Principles

1. **Colour means data.** The chrome (navigation, buttons, borders, selection) has no hue at all. A hue on screen is always a domain, a person or a status. If you want to colour a control, you are about to break this rule.
2. **One focal point per view.** Each view has one dominant element (the plan, the three lanes, the Sankey). Everything else is a supporting column at a quieter size.
3. **Every number says where it came from.** A figure without a `SourceBadge` in the same panel is a bug (SPEC section 2).
4. **Belief is filled, truth is hollow.** What the home believes is drawn as a filled mark; twin ground truth is drawn as a hollow ring or an outlined tick in ink. The two never share a mark.
5. **Round is pressable, square is a label.** Buttons, toggles and sliders are pills. Source badges, stage marks and status tags have a 3px radius. Panels have 6px.
6. **Legible from 5 metres.** Nothing under `text-meta` (13px at a 16px root). Body text is 17px. The root font size scales with the viewport, so use `rem` and the Tailwind scale, never `px`, for type and spacing.
7. **No decoration.** No gradients, glows, glass, shadows on resting surfaces, gradient text, emoji or blobs. The only shadow is `shadow-float` on things that float (menus, tooltips, dialogs). The only texture is the `hatch` utility (an SVG pattern, `--hatch`), and it always means "synthetic".

## 2. Colour

Dark is the default. Both themes are selected step by step, not inverted.

### Neutrals

| Token | Tailwind | Dark | Light | Use |
| --- | --- | --- | --- | --- |
| `--ground` | `bg-ground` | `#17181b` | `#eceeeb` | The instrument body: page, rail, bars |
| `--well` | `bg-well` | `#0c0d0f` | `#ffffff` | Panels and plots. In dark they are darker than the ground, like screens set into a case |
| `--raised` | `bg-raised` | `#222327` | `#f6f7f5` | Controls, popovers, the selected segment |
| `--hover` | `bg-hover` | `#2a2b30` | `#e6e8e4` | Hover on rows and quiet buttons |
| `--line` | `border-line` | `#393a40` | `#d3d6d1` | Panel edges |
| `--line-soft` | `border-line-soft` | `#232428` | `#e6e8e4` | Row rules inside a panel |
| `--line-strong` | `border-line-strong` | `#4b4d54` | `#a9ada6` | Control outlines, unfilled tracks |
| `--ink` | `text-ink` | `#f7f8f8` | `#101211` | Primary text, selection line, primary button fill |
| `--ink-2` | `text-ink-2` | `#bdbfc5` | `#454a47` | Secondary text and labels |
| `--ink-3` | `text-ink-3` | `#979aa1` | `#626763` | Meta, axis ticks, units. Lowest tier, still above 4.5:1 |

Selection is an ink line on the nearest edge of the selected item (the screen edge for the rail, the bottom edge for a tab or a speed) plus ink-coloured text. No tinted pills, no coloured tabs.

### Domains (signal hues)

| Domain | Token | Tailwind | Dark | Light | Covers |
| --- | --- | --- | --- | --- | --- |
| Electricity | `--electricity` | `electricity` | `#c39700` | `#b78b01` | Mains, appliances, NILM, prices |
| Heat | `--heat` | `heat` | `#e03e35` | `#c92516` | Heating, gas, thermal sensing |
| Water | `--water` | `water` | `#3e96ea` | `#0069c6` | Taps, hot water, leaks as a flow |
| Radio | `--radio` | `radio` | `#37b696` | `#019d7e` | Wi-Fi CSI, Bluetooth |
| Sound | `--sound` | `sound` | `#c236a4` | `#910c79` | Microphone, spectrograms, audio events |

Validated with the dataviz skill's `validate_palette.js` on all pairs in both themes (dark surface `#0c0d0f`): lightness band, chroma floor, CVD separation at or above 8, normal-vision separation at or above 15, contrast at or above 3:1. `METHOD_DOMAIN` and `CARRIER_DOMAIN` in `design/tokens.ts` map sensing methods and energy carriers to a domain.

### People

| Person | Token | Dark | Light | Line dash |
| --- | --- | --- | --- | --- |
| Ava | `--ava` | `#7ab22c` | `#598c00` | solid |
| Ben | `--ben` | `#35afc9` | `#0083a3` | dashed `8 5` |
| Cleo | `--cleo` | `#9674e1` | `#6f44bc` | dotted `2 4` |

The three hues sit on the colour wheel between the domain hues and pass the validator on all pairs. A person is never identified by hue alone: the `PersonChip` always carries the initial, a person's line in a chart carries their dash pattern and a direct label. Use `personColor(person)` and `personDash(id)`; unknown people fall back to the colour the engine sends. Do not put person series and domain series in one chart: where a person appears in a domain chart (the Sankey's last column), draw the chip, not a coloured mark.

### Status

`--good`, `--warn`, `--crit` with `--good-wash`, `--warn-wash`, `--crit-wash` as pale grounds. Status always ships with an icon and a word and is never used as a series colour. Audio severity maps `info` to neutral, `warning` to warn, `alert` to crit. Module status maps `ready` to good, `degraded` to warn, `stub` to the synthetic hatch.

## 3. Type

Two related families, self-hosted through `@fontsource-variable`:

- **Atkinson Hyperlegible Next** (`font-sans`) for every word. It was drawn for low-vision legibility, so letterforms stay distinct at distance (I, l, 1; O, 0).
- **Atkinson Hyperlegible Mono** (`font-mono`, or the `readout` utility) for every figure that updates: clock, watts, probabilities, IDs. Digits stack and do not jitter at 2 Hz. `readout` also turns on tabular figures and the slashed zero.

| Token | Size at 16px root | Weight | Use |
| --- | --- | --- | --- |
| `text-meta` | 13 | 400 | Units, axis ticks, timestamps, badges. The floor |
| `text-label` | 15 | 500 | Labels above values, nav, table cells |
| `text-body` | 17 | 400 | Sentences, explanations |
| `text-title` | 20 | 600 | Panel titles |
| `text-view` | 30 | 650 | The view title, one per view |
| `text-readout-sm` | 22 | 500 | Inline figures, stat tiles in a strip |
| `text-readout` | 32 | 500 | The clock, primary stat tiles |
| `text-readout-lg` | 44 | 500 | One headline figure per view at most |

Sentence case everywhere. No tracked capitals. No text below `text-meta`. The root font size is `clamp(15px, 0.52vw + 8.3px, 19px)`: 15px at 1280, 15.8px at 1440, 18.3px at 1920.

## 4. Space, radius, layout

- Spacing on the Tailwind 4px-based scale in `rem`. Panel padding `p-4` (dense) or `p-5`; gap between panels `gap-3`; the view's outer padding is `p-4`.
- Radius: `rounded-tag` 3px (labels), `rounded-panel` 6px (panels, plots), `rounded-control` pill (anything pressable).
- A panel has a 1px `border-line` edge and no shadow. Rows inside are separated by `border-line-soft`.
- The shell is fixed to the viewport: rail (left), vitals bar (top), view (scrolls inside itself if it must), trace ticker (bottom). A view should fit 1280x720 without scrolling its focal element; use CSS grid with `minmax(0, 1fr)` tracks and let plots fill their cell.

## 5. Motion

The rule stays: motion shows a change in the data or answers an action. Nothing loops for decoration (no pulsing dots, no shimmer); a live stream shows that it is live by moving data. The craft is in how each kind of change moves.

Tokens (`frontend/src/motion/index.tsx`, mirrored as CSS utilities in `styles/index.css`): one curve, `ease-instrument` (`cubic-bezier(0.2, 0, 0, 1)`), and three durations.

| Duration | Use |
| --- | --- |
| 120 ms | Feedback: hover, focus, selection, press. Every link, button, tab and option transitions colour, background and border at this speed; every pill (`pressable`) scales to 0.97 while held |
| 240 ms | Layout: a view entering, a panel entering, a list item entering or leaving, a popover, a toast, the selection line sliding between rail items or speeds |
| 480 ms | Data: a figure rolling to a new value, bars growing, a what-if marker settling, a row flashing once when a reading arrives |

- **Route change.** The shell never moves. The view header fades in and rises 8 px over 240 ms (`view-enter`); nothing fades out, so there is no blank frame and no layout jump.
- **Panels enter in sequence**, once per visit: reading order (top to bottom, then left to right), 60 ms apart, 8 px rise (`useEnterSequence`, called by `ViewFrame`). `Panel` opts in with `data-enter`; a view without panels staggers its top-level blocks. Anything mounted later appears without the sequence.
- **Figures that matter roll, streams step.** `Roll` tweens a figure to its new value in 480 ms and settles: module counts, and mains power only when its order of magnitude changes (`onMagnitude`). A figure fed at 2 Hz steps; it never chases the stream.
- **Lists** (toasts, notification history) use layout animation: an item enters with a 240 ms fade and slide, the rest glide to their new places. The trace ticker only fades its newest item, because bursts of events would make moving rows cross each other.
- **Charts draw in once**: lines stroke in (`stroke-enter`, 900 ms, the one long move), bars grow from the baseline (`grow-enter`). Between states they morph (the planner bars, the compromise target, the what-if marker) and never snap.
- **Skeletons and waiting** use the static hatch or one fade (`skeleton`, `Connecting`). No shimmer.
- **Reduced motion.** `prefers-reduced-motion` drops transitions, the sequence and the rolls; streaming plots still update. Settings has an override (`System`, `Full`, `Reduced`) stored in `homeostat.motion` and applied as `data-motion` on the root, which wins over the system setting in both directions.

## 6. Data-source badges

`SourceBadge` renders a `DataSource` and is required wherever a signal, a model output or a number is shown. It is neutral in colour and coded by icon, word and border:

| Kind | Icon | Border | Meaning |
| --- | --- | --- | --- |
| `dataset` | database | solid | Recorded in a public dataset and replayed |
| `live-hardware` | cpu | solid, ink | Measured by a device right now |
| `browser` | app window | solid | Computed in this tab (microphone, camera) |
| `api` | cloud | solid | Fetched from a public API |
| `cache` | archive | solid | A saved copy of an earlier response |
| `synthetic` | flask | dashed + hatch | Generated by a simulator or fallback, not measured |

The synthetic badge is the only one with a dashed edge and the hatch texture, so a fallback can never pass for a measurement. Three sizes: `dot` (icon only, with a tooltip, for dense rows), `tag` (icon and kind) and `full` (icon, kind and the source's name). When a whole panel has one source, put one `full` badge in the panel header instead of one per number.

## 7. Charts

Follows the dataviz skill. In short:

- Pick the form by the job: a single value is a `StatTile`, a distribution over rooms is `ProbabilityBars`, a trend is a `TimeSeries`, a matrix is a `Heatmap`.
- One y-axis per chart. Two measures get two charts stacked on a shared x-axis.
- Series colour follows the entity (a domain, a person), never its rank. Past four series, fold the rest into "other" in `--chart-neutral`.
- Sequential ramps are one hue from the well colour up to the domain hue (CSI in radio, spectrograms in sound). Never a rainbow.
- Lines are 2px, no markers, no smoothing of measured data. Bars have a 2px surface gap. Grid is 3 to 5 lines in `--chart-grid`, axis text in `--chart-axis` at `text-meta`. No axis line on y.
- Text in a chart is ink, never the series colour. A coloured mark next to the text carries identity.
- Estimate against truth: the estimate is the filled or solid mark in the domain hue, the truth is a hollow or dashed ink mark (`--chart-truth`).
- A legend appears for two or more series; up to four are also labelled directly at the line end.
- Canvas plots read their colours through `useChartTokens()` so they follow the theme.

## 7a. 3D scenes

The Home view's 3D mode follows the same rules as a chart.

- **Materials** are matte and neutral: floors, walls, furniture and the base plate are mixes of `--raised`, `--well`, `--ground` and `--ink`, re-read on theme change. Wall tops are a lighter cut line so the plan reads from above. No textures, no gloss, no post-processing.
- **Light is data.** The sun's direction and colour follow the twin clock: night 00-05 and evening 20-23 are deep blue with a moon fill, dawn 06-08 runs cool to warm and is clearly brighter than night, day 09-16 is bright and neutral, dusk 17-19 has a warm low sun. The canvas background follows with a quiet vertical tone shift (one tone at the top, one at the bottom, per keyframe). This is the one permitted gradient in the product, because it encodes the hour; it is never used as decoration. A warm-white wash, bulb and point light mean a light output is on, scaled by its level; it is the one non-token colour.
- **Hue is data.** Person hues on figures and chips, heat on radiators and the temperature bar, radio on Wi-Fi links, sound on event rings, water on droplets, electricity on appliance markers, `--crit` on an alert frame (always with an icon and a word). Selection, hover and drop targets are ink lines.
- **Belief is solid, truth is hollow**: a filled figure with a probability ring against an ink wireframe figure.
- **Text is HTML** over the canvas at `text-meta` or larger, in square tags, never drawn in WebGL.
- **Motion** shows change (a walk, a lamp fading up, a sound ring) or answers the camera. The scene idles only while the twin clock is playing and renders on demand otherwise; `prefers-reduced-motion` makes every transition instant.

## 8. Shell

- **Rail** (left): the product mark and the seven views, icon over label. The selected view has ink text and a 3px ink line on the screen edge that slides between items. Each item has a tooltip with the view's purpose and its number key.
- **Vitals bar** (top): twin clock (the largest figure in the chrome), transport (play or pause, speed, a 24-hour day scrubber), mode (`twin`, `hardware`, `replay`), connection state, tour, then four icon buttons: command palette, notifications, help, settings.
- **Trace ticker** (bottom): the newest `TraceEvent` with its stage mark, module, title and source; older ones recede to the right. Clicking one opens it on the Processes view.
- **Tour dock**: appears above the ticker when the guided tour is running.

### Welcome

Full screen, once (`homeostat.welcome`), reopened from Help or the palette (`app/Welcome.tsx`). Left: the mark drawing itself, the headline, one sentence, two actions (`Take the 3-minute tour`, primary and focused, and `Explore on my own`) and the honesty line as two real badge specimens (solid for recordings, hatched for simulated). Right: three "screens set into the case", one per verb (Senses, Learns, Balances), each with a diagram drawn in the chart language: a radio-hue signal map turning into belief bars with a hollow truth ring, three people's curves with their dash patterns and the ink target, plan bars under a price step line. `Enter` starts the tour, `Esc` goes in. Automated browsers skip it unless the URL has `?welcome=1`; `?welcome=0` always skips.

### Command palette

`Ctrl/Cmd+K` or the search button (`app/CommandPalette.tsx`, commands in `app/commands.ts`). One input, results grouped when the query is empty (Go to, Run a scenario, Clock, Tour, People, Rooms, Appearance, Help), ranked when typing. The active row carries the same ink edge line as the rail. Keys are drawn as keycaps (`kbd` utility). Scenarios need the engine; in replay the palette says so in a notification instead of failing silently.

### Notifications

Events that matter raise a toast at the top right from any view (`app/notices.ts`, `app/Notifications.tsx`): a water leak, an impact or possible fall, a smoke alarm, glass breaking (from `audio.*` inferences and `*-alert` outputs), a new device's first contact, a load started at its planned slot, a skill unlocked. Severity uses the status tokens and always ships with an icon and a word: `crit` (stays until dismissed or acknowledged), `warn` (14 s), `good` and `info` (8 s). At most three toasts show; the same alert in the same room is not raised twice within 45 s. `See why` opens the causal chain on Processes (`openTrace`). The bell shows the unread count and a short history; alerts can be acknowledged one by one or all at once. To raise one from a view: `notify({ key, severity, title, body, traceId })`.

### Settings and help

The settings popover holds theme, clock speed, motion, currency and the data source line. Other features add a row with `registerSettingsRow({ id, label, hint, render })` from `app/settings.ts`. Help opens the welcome, the shortcut sheet (`?`) and the palette.

### Keyboard

`1` to `7` views, `Space` play or pause, `[` and `]` speed, `T` tour, `?` shortcut sheet, `Ctrl/Cmd+K` palette, arrows for tour steps, `Esc` closes the top layer. Shortcuts are ignored while typing and while a dialog or menu is open.

### When things go wrong or are not there yet

- **Connecting**: until the first message (4 s at most) a view shows the pulse line drawing once and "Connecting to the home" instead of empty panels.
- **Error boundary**: each view is wrapped; a crash shows what happened and a `Reload this view` action while the shell keeps running.
- **404**: a designed page with the way back. Document titles follow the view: "Homeostat · Senses".

## 9. Words

Plain, specific, sentence case. Name things the way a housemate would: "Who is where", "Kettle on", "Waiting for the engine". Errors say what happened and what to do. Empty states keep the frame and say what will appear and how to make it appear.

## 10. Building a view

Everything a view needs is already in place. The files:

| What | Where |
| --- | --- |
| View registry (id, path, label, purpose, icon) | `frontend/src/app/views.ts` |
| Routes | `frontend/src/app/router.tsx` |
| The seven placeholder views to replace | `frontend/src/views/index.tsx` |
| View header and body frame | `frontend/src/app/ViewFrame.tsx` |
| Primitives | `frontend/src/primitives/` (import from `@/primitives`), shown on `/kit` |
| shadcn-style controls | `frontend/src/components/ui/` (button, slider, switch, tabs, toggle-group, select, dialog, popover, tooltip) |
| Data hooks, client, store | `frontend/src/data/` (import from `@/data`) |
| Tokens for code and canvas | `frontend/src/design/tokens.ts` |
| Formatting | `frontend/src/lib/format.ts` |
| Tour beats and state | `frontend/src/tour/beats.ts`, `frontend/src/tour/store.ts` |

To build a view, create `frontend/src/views/<Name>View.tsx`, export the component, and point the re-export in `views/index.tsx` (or the route in `router.tsx`) at it. Wrap the content in `<ViewFrame view="senses">`: it draws the title and the one-line purpose and gives the body the remaining height. Lay the body out with CSS grid and `min-h-0` so it fits 1280x720 without scrolling; scroll inside a panel, never the page.

Reading data:

- State arrives over the WebSocket and is reduced into one zustand store. Read it with the hooks in `@/data`: `useClock`, `useMode`, `useRooms`, `useEdges`, `usePeople`, `useBelief(person)`, `useTruth`, `useRoomDynamics(room)`, `useRoomInputs(room)`, `useRoomOutputs(room)`, `useRoomIntelligence(room)`, `useComfort(room, dimension)`, `useMethods`, `useModules`, `useTrace`, `useLatestTrace(n)`, `useTraceChain(id)`, `useCsiWindow(room)`, `useLatestCsi`, `usePowerFrames`, `usePowerSeries`, `useApplianceSeries(id)`, `useRoomSeries(room, key)`, `useFlows`, `useAudioEvents`, `usePlan`, `useHardware`, `useTicks`.
- For anything else select from the store directly: `useEngine((s) => s.power)`. Never return a new array or object from a selector; select the stored value and derive with `useMemo`.
- History buffers are bounded (`LIMITS` in `data/store.ts`): 400 trace events, 360 ticks, 900 power frames, 120 audio events, 24 CSI windows per room. They are cleared when twin time jumps backwards.

Calling the engine:

- `engine.get`, `engine.post`, `engine.patch`, `engine.del` take a path under `/engine` (for example `engine.post<FeedbackResponse>("/feedback", body)`) and reject with `EngineRequestError`.
- `engine.play()`, `engine.pause()`, `engine.setSpeed(n)`, `engine.seek(iso)`, `engine.focusRoom(id)`.
- In replay most writes are impossible. Ask `engine.supports("POST", "/twin/move")` and disable the control with a tooltip that says it needs the engine. `useMode()` returns `"replay"` in that case.
- `?source=replay` or `?source=live` in the URL forces a client, which is useful while the engine is being restarted.

Replay format: `frontend/src/data/replay-format.ts` (a manifest, a snapshot, timeline files of `{ at, msg }` frames and canned REST responses). The bundled recording is a labelled synthetic fixture written by `npm run fixture -w frontend`; `tools/export-replay` should write the same format into `frontend/public/replay/`.

Tour: add a `run` function to a beat in `tour/beats.ts` to perform the beat's interaction; the dock navigates to the beat's view before calling it.

Checklist before a view is done:

1. Every number and plot has a `SourceBadge` in its panel, taken from the message's own `source`.
2. Belief is filled and truth is hollow wherever both appear.
3. No hue on chrome. No text below `text-meta`.
4. Use `cn()` from `@/lib/utils` to merge classes; it knows the custom type scale.
5. The view holds at 1280x720, 1440x900 and 1920x1080 in both themes.
6. CSI amplitude and similar matrices are not normalised by the contract: let `Heatmap` find the range unless the engine documents one.
