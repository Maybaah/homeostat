# CSI blockers

- Resolved 07:28: MM-Fi pose data. Drive quota had reset; `ml/csi/mmfi_fetch.py` fetched E04 S31-S34 (wifi-csi + ground_truth.npy) by range requests. History: the 01:51-02:14 attempts all got "Quota exceeded" (`data/raw/mm-fi/fetch.log`).

- Pose model does not beat a fixed pose on an unseen person: held-out subject S34 MPJPE 134.6 mm vs 124.2 mm for the mean training pose (`engine/artifacts/csi/pose.card.json`). Only one room (E04) and 4 subjects were fetched in the 20-minute box; MM-Fi's own WiFi baseline is also weak cross-subject. Next steps if time appears: more subjects (E01-E03, 40 in total), short temporal windows instead of single frames, phase sanitisation as a second input. Shown as is, with the comparison in the source note and `csi.pose_mmfi` marked degraded.

- Breathing estimator is weak on real CSI with a reference rate: MAE 8.09 bpm, 15.5% within 2 bpm on held-out NIST BreatheSmart recordings (6-30 bpm), against 1.6 bpm on the modelled signal. Only the band was tunable on a disjoint split and the default band was already best; fixing it needs a different method (e.g. subcarrier selection or the paper's classifier), not more tuning.

- Breathing reference data is a manikin, not a person: NIST BreatheSmart v2 is the only CSI set with a reference rate found that downloads without registration. The Edinburgh ESP32 + respiration-belt set (IEEE DataPort 9552) needs an IEEE account; the PhaseBeat/ComplexBeat overnight patient data has no public download. Human breathing error on real CSI therefore remains unmeasured.

- Skipped for time: NIST recordings in the sample library (a `nist` family in the breathing branch); live hardware-mode CSI inference from `/hardware/ingest/csi`; cross-dataset presence figure (Wallhack model on Intel recordings, all windows p_occupied ~0.03) is observed but not written into a card by a script.
