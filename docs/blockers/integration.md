# Integration blockers and open items

- NILM kettle on/off flag is unreliable on a busy evening aggregate: in `tools/demo_check.py` the kettle estimate
  reaches 1-2 kW (counted as a pass) while the detector's `on` flag often stays false at a 5-6 kW base load. This is the
  model's limit (kettle F1 0.83 at the runtime 30 s lag, measured on a quieter house), not a wiring bug; power frames
  also trail the twin clock by 30 s by design (`HOMEOSTAT_NILM_LAG`).
- Presence: the before/after numbers are from two transition models (the teleport mass needed for jump recovery lowers
  every single-method row); only the after-run is internally consistent. Heading-to ETA stays weak (median error 208 s).
- Frontend `npm run check` passes now; frontend runtime behaviour with the new replay bundle and the extra replay files
  is for the view agents to verify (they own `frontend/src/`).
