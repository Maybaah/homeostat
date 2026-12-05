# Presence blockers and skipped items

- All-six-method hybrid (0.903) is below the best 2-3 method hybrids (ble+motion+csi 0.958, ble+motion 0.945) on the 24 h twin day: the jointly fitted weights over-trust thermal/nilm (2.25) with the anonymous evidence double counting in the shared bedroom. Not fixed (time); the UI should present the best 2-3 method hybrid as the headline and the all-six number honestly. Likely fix: fit the hybrid weights by coordinate descent over several rounds, or cap anonymous weights.
- Heading-to ETA is weak (median abs error 170 s): departure times in the twin jitter by minutes; no better model tried.
- Heading-to beats chance by a wide margin but the learned habits do almost all the work (habit-only = hybrid); the filter look-ahead adds nothing measurable on this twin.
- Raw CSI amplitudes from `hardware.reading` are not turned into presence by this package; it relies on the CSI plugin's `csi.window` / `csi.hint`.
- BLE fingerprint calibration is implemented and unit-tested but not evaluated end to end on the twin day (no "ble (fingerprint)" row in the card).
- The full 24 h evaluation takes ~40 min on the shared machine; the fixture test uses a 24 min window.
