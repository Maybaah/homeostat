# CSI decisions

- NTU-Fi HAR and UT-HAR from the SenseFi Google Drive folder (1R0R8SlVbLI1iUFQCzh_mH90H_4CW2iwt): official benchmark distribution, fast direct download.
- Skipped NTU-Fi Human-ID (2.8 GB): not needed for any deliverable; budget kept for MM-Fi.
- NTU-Fi time axis averaged by 4 (2000 -> 500 steps) before training: keeps the model small and the sample library compact; activity motion is well below the resulting rate.
- NTU-Fi split = official SenseFi train/test by recording, 15% of train recordings for validation; the distribution has no subject IDs, so a by-subject split is impossible (stated in the card).
- UT-HAR trained as a second activity model: its classes (lie down, sit down, stand up, pick up) cover home postures that NTU-Fi lacks. Official split; may share recordings across splits (stated in the card).
- Model: per-sample normalisation inside the ONNX graph, 3x strided Conv1d + GRU + linear; runtime feeds raw amplitude.
- Presence: no NTU-Fi/UT-HAR recording is an empty room, so presence is trained on Wallhack1.8k (Zenodo 13950918, CC BY 4.0, ESP32-S3, real "no presence" recordings). Occupied split by recording, empty (one 10-min recording per setup) split by disjoint time blocks.
- Presence normalisation is relative to the mean amplitude (not the window std) so the fluctuation magnitude, which is what separates empty from occupied, survives.
- Breathing: Intel Wi-Fi CSI Respiratory Sensing Dataset (Zenodo 20122379, CC BY 4.0) gives real 60-90 s recordings of an empty room and a seated person; it has no reference respiration rate, so the bpm error figure comes from a modelled chest-motion signal added to the real empty-room recording, labelled synthetic.
- MM-Fi zips are 19-22 GB each; fetch only wifi-csi frames and ground_truth.npy by HTTP range requests into the zip (ml/csi/httpzip.py) instead of downloading a part.

- Runtime splicing: every CSI room's link gets a real held-out clip chosen from the twin truth (mapping in `engine/homeostat/csi/mapping.py`); classes without a home equivalent use the nearest available class and the splice trace says so.
- Presence for a moving person is measured on a Wallhack ESP32 clip of the same state, because no dataset has both rich activities and empty rooms on one link; the window's `sources.presence` says which clip was used.
- Still persons: presence = max(motion presence model, breathing confidence). The Wallhack model does not transfer to the Intel link (all Intel windows ~0.03), and breathing confidence is weak on real data (AUC 0.56), so a still person is often reported as empty: shown as is, fusion has other methods.
- Inference for the focused room runs live every second; other CSI rooms re-run only when their clip changes (same clip gives the same output), except breathing which slides every second.
- Pose = synthetic per-activity prior with 12 keyframes (`csi.pose_prior`, status degraded), since MM-Fi was blocked.
- UT-HAR clips are displayed at a nominal 50 Hz because the distribution does not document the time base; the source note says so.
- `csi.hint` payload reuses the field names the presence plugin already reads (`presenceProb`, `activity`, `confidence`).
- Library clips are a seeded random draw from each test split, not filtered by correctness: 34 of 39 activity clips are classified correctly, so the UI will sometimes be wrong.
- In hardware mode the plugin publishes nothing; wiring live ESP32 CSI ingest to the presence model is left out.
