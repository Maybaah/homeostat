# Frontend polish: decisions

Scope: shell, primitives, motion, tour mechanics and the interaction layer of the views other than Home.

1. **Existing design language kept.** The three design skills were applied as a review, not a redesign: neutral chrome, hue only for data, sentence case, no gradients or glows. Direction in five lines: an instrument that reads a home; exact, calm, alive; lab instruments at night; moments are the welcome's three screens and the charts; signature is the pulse line of the mark (welcome, connecting, 404, error).
2. **Route transition is enter-only.** The header fades and rises, panels stagger in. No exit animation: two heavy canvas views would be mounted at once and the brief asks for no layout jump.
3. **Panel sequence is done from `ViewFrame`**, not per view: `Panel` carries `data-enter`, views without panels stagger their top-level blocks. Home (owned by the 3D agent) gets it without edits to its folder.
4. **Trace ticker keeps a fade, no layout animation.** Tried it; bursts of events make rows cross each other mid-flight.
5. **Welcome is skipped for automated browsers** (`navigator.webdriver`) unless `?welcome=1`, so other agents' and the coordinator's screenshot scripts are not blocked. `?welcome=0` always skips.
6. **Notifications are derived from the trace in the store**, not from `onTraceArrival`: the trace buffer treats the first 1.5 s after a twin jump as backfill, which is exactly when a scenario's alert arrives. Rules live in `noticeFromTrace` (`app/notices.ts`). "Skill unlocked" and "plan applied" match on trace titles (`unlock`, `at its planned slot`); the engine has no dedicated event for them, so they are best effort.
7. **Currency.** `registerSettingsRow` in `app/settings.ts` is the slot; after the currency agent finished, the settings popover got a built-in Currency row on `useCurrency()` and the shell calls `useCurrencySync()` so the row works from any view. Money strings and `lib/format.ts` were not touched; the kit's unit price tile now goes through `unitPriceParts`.
8. **Money figures do not roll.** `Roll` is used for mains power (order of magnitude only) and module counts. The Metabolism headline belongs to the currency work and was left alone.
9. **Compromise chart what-if**: press and drag anywhere on the plot to place a dashed, hollow marker (a preview, so it uses the hollow language); the readout shows each person's dissatisfaction and the change against the real target. It writes nothing.
10. **Not done**: CSI heatmap and power crosshair, appliance isolate, fusion method filter, Sankey pinning, Hears timeline scrub and snippet replay, Processes shared-element transition. The existing hover readouts on the Sankey, the planner (shared crosshair) and the pipeline map were kept as they are. Time went to the shell, which every view shares.
11. **Space** toggles the clock only when focus is not on a control, so it never steals a button press.
