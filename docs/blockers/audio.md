# Audio blockers and skipped items

- Run was interrupted for about 3 hours by a usage limit; the remaining work was finished in a short budget.
- Skipped: DESED and SINS downloads (FSD50K + ESC-50 covered every class; see decisions).
- Skipped: a real "failing fridge" evaluation; no such recording exists, the anomaly score is experimental with a proxy AUROC only.
- Not verified: live microphone capture in a browser (AudioWorklet path) end to end on stage hardware; the WAV/analyze and playSample paths share the same per-window code and are tested.
- Embedding extraction on a CPU shared with other agents took 67 minutes; GPU was not used for it.
