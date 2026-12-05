# Frontend polish: skipped or partial

- **Cost on heat and water links (Metabolism).** Heat links show a share of the gas bill, not a metered cost, and water links show no cost: the engine prices electricity and gas only. A per-link cost from the engine would replace the derivation in `Sankey.tsx` (`linkFacts`).
- **Planner readout decimals.** kW figures in the planner and its readout keep a dot while prices use the display currency's separator. Only the headline block was unified; doing it everywhere means a locale-aware number formatter in `lib/format.ts` used by every view.
- **Shared crosshair reach (Senses).** The Wi-Fi heatmap holds a few windows, the power traces ten minutes, so most instants hovered on the power traces are older than the heatmap can show and it says so. A CSI history endpoint would let it answer.
- **Sound lane is not on the shared crosshair.** The mel spectrogram is browser-side and has no twin-time axis.
- **Hears scrub strip is ordinal**, not proportional to time (see decision 23).
- **Home view untouched** on purpose: the 3D mode was being built there in parallel.
- **Light theme and reduced motion** were not re-screenshotted for these interactions; they use the existing tokens and the existing motion helpers, and reduced motion was checked in code paths only.
