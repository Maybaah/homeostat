# Frontend: Metabolism and Hardware views, open items

- Shell clock is one hour behind the twin on a machine in CET: the engine sends twin time without a zone (`2026-12-04T16:00:35`), `Date` parses it as local time and `lib/format.ts` prints it in UTC. The vitals bar shows 15:00 while the planner's "now" cursor and device "last seen" show 16:00 (the engine's value). Fix belongs to the shell (`lib/format.ts`, `VitalsBar` scrubber): format the string's own fields or append `Z` before parsing.
- Eco slider barely changes the headline with the current engine data: eco 0 and 0.5 both give -£0.63 and -0.64 kg, eco 1 gives -£0.53 and -0.65 kg (the two flexible loads move by 1 to 3 slots). The view shows what the optimizer returns.
- The heat pump plan is dearer than the gas boiler plan on the demo day (+£3.04 at eco 0.5), so the delta next to the toggle is a plus.
- The kettle reaches the Sankey through NILM, which lags the mains by 30 s of twin time: at 1x that is half a minute after the trigger (about 10 s at 5x).
- The bundled replay is still the hand-made fixture; its flow graph has another shape (a carrier node, watts) and is drawn by depth instead of the fixed columns. Heat-source toggle, Apply plan, mode switch, device setup and the fridge are disabled in replay with the reason in the tooltip.
- Gemini fridge path was not exercised: no Worker was running, every analysis came back as `local-clip`.
- Firmware has not run on a real board (see `firmware/README.md`), so the setup flow was verified with the simulators only.
