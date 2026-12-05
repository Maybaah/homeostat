# Energy blockers and skipped items

- Heating actuation from the applied plan is exposed as a service only; home automation still drives heating outputs until it reads `engine.service("energy").heating_setpoint`.
- No live Chronos path in the engine (torch import ~20 s on CPU); forecasts are cached.
- Optimizer timing on this machine varies with load from other agents' jobs: 0.2-0.5 s when quiet, up to ~3 s observed at 100 % CPU. Tests retry a slow solve before asserting < 2 s.
- Battery/EV option exists in the library (`Household(battery_kwh=...)`, tested) but has no route parameter.
- Water flows in the Sankey come from twin fixture events only; appliance water fills of rescheduled loads are not re-emitted at the new time.
- Not done: TimesFM comparison, heat-demand (gas) forecasting, frontend replay export of the 11 slider plans (frontend/tools owners).
