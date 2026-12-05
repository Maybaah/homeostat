# Audio blockers and skipped items

- Run was interrupted for about 3 hours by a usage limit; the remaining work was finished in a short budget.
- Skipped: DESED and SINS downloads (FSD50K + ESC-50 covered every class; see decisions).
- Skipped: a real "failing fridge" evaluation; no such recording exists, the anomaly score is experimental with a proxy AUROC only.
- Not verified: live microphone capture in a browser (AudioWorklet path) end to end on stage hardware; the WAV/analyze and playSample paths share the same per-window code and are tested.
- Embedding extraction on a CPU shared with other agents took 67 minutes; GPU was not used for it.
- Second pass: false alarms on held-out non-target audio remain high (CRNN 61/h clean, 93/h stage-simulated); the val-based raise did not transfer. Stage recall: running water fires on 78% of clean / 55% of stage-simulated held-out water clips, impact on 31% / 6%. Impact on a far-field laptop mic is not reliable.
- Still weak: fridge hum (no more FSD50K fridge clips exist), appliance beep (4 held-out clips added), door slam. DESED/SINS not downloaded. Not verified: the new CRNN live in a browser with a microphone (Node parity test passes on the demo clips).
