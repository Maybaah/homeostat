# Frontend decisions: Home and People views

## Home

- Graph positions are precomputed with d3-force (260 synchronous ticks, seeded from each room's plan centre with weak x/y anchors), then fitted to the panel and relaxed in pixel space so nodes and the labels under them never overlap: the layout is deterministic, stable between renders and close enough to the plan that the morph reads as the same house.
- The morph interpolates one number `t` per frame: each room is one `rect` whose position, size and corner radius go from the plan rectangle to a circle, each door is a four-point path that goes from a mark on the shared wall to the edge between nodes, stairs go from a lane above the plans to a dashed edge. No cross-fade, so it is reversible mid-way.
- The SVG is drawn 1:1 in pixels (viewBox = measured size) so text keeps the rem type scale at any viewport.
- People markers are moved by `requestAnimationFrame` with direct attribute writes, along the door points (plan) or the edge (graph) of the shortest room path: no React render per frame, and the 2 Hz store updates only re-render a small SVG.
- Belief is a filled disc, twin truth a dashed hollow ring that only appears where it differs from the belief (DESIGN principle 4). With no presence sensing every belief is `unknown` and the discs sit in a "Not located" tray while the truth rings stay in the rooms.
- Lit rooms get a stepped neutral fill (ink overlay in dark, the reverse in light), occupied rooms a stronger outline and brighter name: colour stays reserved for people. Selecting a person replaces the light fill with that person's posterior tint and shows the probability under each room name.
- Heading-to arrows are shown at probability 0.5 or more and an ETA of 15 minutes or less; several people heading through the same door share one label. Longer ETAs were noise during a 2.5 hour TV evening.
- Dragging a person calls `POST /twin/move`; a drop on "Out of the house" sends `away`. Dropping on "Not located" does nothing.
- Anatomy links come from `GET /home/skills/catalog` (`requires[].anyOf` tokens matched to the room's inputs and outputs). Rows wrap instead of truncating, so link endpoints are measured from the DOM after layout. Links are faint until an input, skill or output is hovered or focused, or a skill was just unlocked.
- Each add menu says what the candidate would unlock, computed from the catalog on the client. The next useful add button is the filled one (sensing first, then an output): this is what makes the Bare story self-guiding.
- "Just unlocked" and the IQ delta chip stay 6 s; changes within 1.5 s are treated as one burst because the snapshot and the `intelligence` message can arrive in either order.
- "Why is it like this?" takes the newest `reasonTraceId` among the room's outputs and asks `GET /trace/{id}/chain`; the last four steps are drawn left to right (cause to action) and open the trace on Processes. Falls back to the local trace buffer.
- New rooms are placed to the right of the neighbour's floor at the neighbour's height and connected with a door; they start bare.
- `Remove room` asks once in a popover; removing doors and devices is immediate because it is one click to add them back.

## People

- The compromise chart draws each person's curve from `perPerson` (`weight * |x - ideal| / tolerance`, the formula documented in `shared/src/engine/comfort.ts`) instead of the sampled `curves`: identical values, and the ideal and target can glide for 480 ms when clothing or feedback changes them. `curves.grid` is still used for the x range.
- Details (`curves`, `ledger`, `measured`) are not in the `comfort` WebSocket message, so the view polls `GET /comfort` every 2 s and falls back to the store's plain decisions (replay, stub): the chart still works, the ledger says it needs the live engine.
- The stage follows the room with the most believed occupants until a room, dimension, scenario or feedback is chosen.
- `Hoodie day` and `Light conflict` call `POST /twin/control` with the scenario and switch the stage to the living room and the matching dimension: beat 3 is one click.
- Context shift is drawn on the axis as a ring (usual ideal) joined to the person's disc (ideal today) and listed with the engine's reason.
- After feedback the old curve stays as a thin dashed ghost for 12 s and the person card's vector glyph shows the old values as lines.
- The parser tag says "the local parser" or "Gemini" from `intent.parser`; the API source badge is shown only when Gemini really answered.
- `summary.light` and `summary.volume` arrive as fractions and targets as percent: values at or below 1.5 are shown times 100.
- Clothing options are the twin's four garments with their clo values (T-shirt 0.5, shirt 0.6, jumper 0.8, hoodie 1.0).

## Gaps

- In replay every write (move, presets, add/remove, clothing, feedback, scenarios) is disabled with the reason shown; the views only display the recording.
- Light and volume feedback does not move the latent vector (the engine keeps those in per-context offsets), so the vector glyph only animates for temperature feedback; the ideal, target and history still update.
- Manual output switching from the anatomy panel is not offered: `PATCH /home/outputs` would put the output in manual mode and stop the automation the view is demonstrating.
