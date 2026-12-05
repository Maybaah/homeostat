# CSI blockers

- Resolved 07:28: MM-Fi pose data. Drive quota had reset; `ml/csi/mmfi_fetch.py` fetched E04 S31-S34 (wifi-csi + ground_truth.npy) by range requests. History: the 01:51-02:14 attempts all got "Quota exceeded" (`data/raw/mm-fi/fetch.log`).

- Pose model does not beat a fixed pose on an unseen person: held-out subject S34 MPJPE 134.6 mm vs 124.2 mm for the mean training pose (`engine/artifacts/csi/pose.card.json`). Only one room (E04) and 4 subjects were fetched in the 20-minute box; MM-Fi's own WiFi baseline is also weak cross-subject. Next steps if time appears: more subjects (E01-E03, 40 in total), short temporal windows instead of single frames, phase sanitisation as a second input. Shown as is, with the comparison in the source note and `csi.pose_mmfi` marked degraded.

- Breathing estimator is weak on real CSI with a reference rate: first estimator MAE 7.7 bpm, 15.8% within 2 bpm on the 73 held-out NIST BreatheSmart recordings (deduplicated, seed-418 split). An antenna phase-difference estimator reached MAE 2.8 bpm / 80.7% within 2 bpm on dev but 9.6 bpm / 24.4% on held-out with an uninformative confidence, so it was not shipped. Next step: find why dev and held-out disagree (per-table/attenuation breakdown, frame-rate 3-8 Hz recordings, whether `bpm` in config matches the motor for pattern recordings), then retry with a confidence that predicts error. Module status `degraded`.

- Breathing reference data is a manikin, not a person: NIST BreatheSmart v2 is the only CSI set with a reference rate found that downloads without registration. The Edinburgh ESP32 + respiration-belt set (IEEE DataPort 9552) needs an IEEE account; the PhaseBeat/ComplexBeat overnight patient data has no public download. Human breathing error on real CSI therefore remains unmeasured.

- Skipped for time: live hardware-mode CSI inference from `/hardware/ingest/csi`; cross-dataset presence figure (Wallhack model on Intel recordings). NIST recordings are now in the sample library with `referenceBpm`.
