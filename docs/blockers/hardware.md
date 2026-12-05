# Hardware and fridge blockers

- No board was flashed or run: all three firmware projects only compile (PlatformIO, `espressif32@6.13.0`). Wi-Fi join, camera init, door trigger thresholds, BLE scan rates, CSI frame rate/amplitude scale and HTTP posting from the boards are unverified.
- Gemini fridge path not exercised against the real API: no `GEMINI_API_KEY` in the environment or `backend/.dev.vars`. It is covered by tests with a mocked Worker client only.
- Wikimedia Commons API answered 403 (robot policy) to 3 requests; used Openverse (Flickr CC images) instead.
- Local fridge recognition is slow on this shared CPU: 3.4 s per photo measured when the machine was quiet, 20 s average (and 57 s once in the e2e) while other agents were training. No GPU execution provider is installed in the engine (kept dependency-light).
- Local fridge recognition quality is modest: leave-one-out precision 0.52, recall 0.40 on 10 cluttered real fridge photos; bottles and jars of condiments are often confused.
- The engine's CSI models are trained on NTU-Fi/UT-HAR hardware; live ESP32 CSI from `esp32-csi-node` will need recalibration before its inference means anything.
