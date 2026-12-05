# Presence blockers and skipped items

- Resolved by integration: the all-six default hybrid is now 0.954 vs best subset ble+motion+csi 0.944 (non-degrading weight fit, see docs/decisions/integration.md).
- Heading-to ETA is weak (median abs error 208 s): departure times in the twin jitter by minutes; no better model tried.
- Heading-to beats chance by a wide margin but the learned habits do almost all the work (habit-only = hybrid); the filter look-ahead adds nothing measurable on this twin.
- Raw CSI amplitudes from `hardware.reading` are not turned into presence by this package; it relies on the CSI plugin's `csi.window` / `csi.hint`.
- BLE fingerprint calibration is implemented and unit-tested but not evaluated end to end on the twin day (no "ble (fingerprint)" row in the card).
- The full 24 h evaluation takes ~40 min on the shared machine; the fixture test uses a 24 min window.
