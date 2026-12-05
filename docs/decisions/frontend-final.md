# Frontend final pass: decisions

Scope: shell bugs, the guided tour, replay checks, the screenshot sweep. Screens are in the session scratchpad
(`shots-final/`, `shots-tour/`), not in the repo.

## Shell

- **Trace ticker.** One row, `flex-nowrap` and clipped; no `motion` layout animation any more. The list and the count are
  batched to one update per 500 ms (`useBatched` in `app/TraceTicker.tsx`), so at 600x the row changes at most twice a
  second. Only the newest item fades in (`ticker-enter`, 240 ms, once).
- **Twin time.** The engine sends naive ISO strings (`2026-12-04T06:32:52`). `Date.parse` read them as browser-local
  time while the formatters print UTC, which is the one-hour error. `parseTime` in `lib/format.ts` reads a string without
  a zone as UTC and is now used for every engine timestamp (clock, scrubber, planner cursor, series, trace order,
  replay). `toEngineTime` sends seeks back without a zone. Audio event times stay real browser time on purpose.
- **Replay scrubber** ends on the real end time (`06:30`), not a hard-coded `24:00`, when the range does not start at
  midnight.
- **React "changed size between renders" warning in Home.** Not reproduced: no hook in `frontend/src` has a spread or
  variable dependency list, and Home was driven through preset changes, adding inputs and outputs, the morph and person
  selection with the console captured. Most likely a Fast Refresh artefact from a dependency array edited while the
  page was open. Nothing changed for it.
- **People "What the home understood".** Checked at 1440x900 after a real `I'm too cold`: who / about / wants it / how
  much sit in separate columns and the before and after values on separate rows. No overlap left to fix.
- **Minimum view height.** `ViewFrame` has `min-h-[40.5rem]`. Views were tuned for 1280x720 (40.8rem of body); below
  that the view now scrolls inside `main` instead of squashing panels into each other. This matters when the tour dock
  is open on a small screen.

## Tour

- **Eight steps, sixteen parts.** A step is a SPEC beat; a step may have up to three parts because several beats need
  two views (2: Home then Senses, 5: Senses then Metabolism, 8: Hardware then Processes). `Next` walks parts, the eight
  dots jump to a step, the dock shows `2 of 3`. Script in `tour/beats.ts`.
- **Staging through the engine only**, in `tour/stage.ts`: `post`, `patch`, `scenario` (then `play`), `speed`,
  `ensureEquipped` (uk-terrace preset and every sensing method back on) and `press`, which clicks a control of the view
  by selector. `press` is used for the People scene buttons because they also set the view's own room and dimension.
- **Replay and failures.** With the replay client the stage is skipped (`Recording: the scene is not re-staged ...`),
  narration and spotlight stay. A refused call shows `The engine did not take this set-up ...`. A stage is cancelled if
  the presenter moves on before it finishes, and is deferred one tick so React strict mode never double-fires it.
- **Spotlight** (`tour/Spotlight.tsx`): four 35% black panels around the target, a 2px ink outline and an ink tab with a
  short label; pointer events pass through, so everything stays usable. No pulsing; position changes glide in 240 ms.
  A part lists anchors in order of preference and the first one that is really on screen wins (its box is cut by every
  clipping ancestor; under 35% visible counts as hidden). `a+b` frames several anchors together. Only containers the
  user could scroll are scrolled to reveal a target. It sits at `z-40`, below menus and dialogs (`z-50`).
- **Dock** stays in the layout above the ticker (DESIGN.md section 8) rather than floating over content: title and step
  dots, narration at body size, one action line with an icon. About 8rem tall.
- **Keys.** Left / right (and Page Up / Down) move, Esc ends. Arrows are ignored while focus is in a slider, text
  field, toggle group, tab, menu or select, because those use arrows themselves. Esc first closes an open menu or
  dialog.
- **Progress** is kept in `localStorage` (`homeostat-tour`: active, step, part). After a reload the tour re-opens on
  the same part and re-stages it. `Tour` resumes where it stopped; after `Finish` it starts from step 1.
- **Kettle step.** The mains splice follows switch-on events and one spliced boil is about 80 s of twin time, with a
  30 s model lag. The tour therefore switches the kettle off and on again and runs at 4x: the kettle shows after about
  ten seconds and stays for about twenty. See the blockers file for the engine side.
- **Narration** carries the caveats: synthetic devices, simulated-day accuracy, pose prior not regressed from CSI,
  spliced public CSI, NILM transient misattribution (in `docs/DEMO.md`), cached prices and forecast demand, the audio
  model's measured accuracy, Gemini or local parser and recogniser.

## Replay

- The exported bundle is read without client changes for REST (its `manifest.rest` map). Added: the replay client
  answers `GET /trace/{id}/chain` from the trace events in the bundle, and `fetchTraceChain` asks whatever client
  supports the route. The bundle keeps a sample of the trace, so a chain may stop early: the chain header then says
  `earlier causes are not in the recording`, and an unknown id says the event is not in the recording.
- All seven views were checked with `ENGINE_URL=http://localhost:9`: badge `Replay`, `No engine`, controls that need the
  engine disabled with a reason. The only console errors are the browser's own 502 lines for the ten-second engine
  probe, which cannot be silenced from the page.

## Sweep

- **Senses power lane.** `usePowerPreload` fills the store from `/engine/power/history` when it holds fewer than two
  frames (after a reload or a time jump), keeping only frames inside the ten minutes before the first live frame. The
  plot window follows the data, 2 to 10 minutes, and the caption says which (`Mains, 4 min`).
- **TimeSeries.** x labels are skipped when they would touch, and drop the seconds on whole-minute steps; y labels thin
  out when grid lines are closer than a line of text.
- **Sankey labels.** Before an ellipsis a narrow column gets a short name (`Always-on`, `Washer`, `Cylinder`, `Living`).
  The screen-reader table is wrapped in an `sr-only` div: as a bare `table` it kept its full height and made the view
  scroll by several hundred pixels of empty space.
- **Home graph mode.** The temperature label gets a well-coloured chip that fades in with the morph, so edges no longer
  strike through the digits. The legend clips instead of running under the source badge, which is a dot below 1536px.
- **People at 1280x720.** Cards tighten on screens under 800px tall (smaller glyph, no glyph caption, less padding) so
  the clothing selector is no longer cut; the compromise header fits one row (the `Set the scene` caption shows from
  1536px).
- **Hears at 1280x720.** The start overlay drops its heading and uses the full height on short screens, so it no
  longer runs over the panel title and the scale. The room `Select` is always controlled (React warning gone).
- Light theme at 1440x900: no defects found.

## Left as it is

- Processes module names that still truncate (`Presence sensor...`) at 1440px in some layouts.
- Heading-to labels on Home can sit on a neighbouring room's name for a few seconds while two people move at once.
- The spotlight tab can cover a panel title when the anchor is the panel's content rather than the panel.
