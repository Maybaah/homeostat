# Device simulators

Emulate every hardware kind against the engine's ingest API, so the setup flow (device appears, assign to a room,
calibration walk, live readings) and the fridge camera work without boards. Readings are synthetic and the devices
register with `simulated: true`, so the engine labels them `synthetic` everywhere.

```
uv run --project tools/sim-devices sim-devices                     # all devices, engine at http://localhost:8000
uv run --project tools/sim-devices sim-devices ble camera --assign # some kinds, and assign rooms automatically
uv run --project tools/sim-devices sim-devices --engine http://localhost:8017 --duration 30
uv run --project engine python tools/sim-devices/e2e.py           # end-to-end check on port 8017
```

Options: `--key` (or env `HOMEOSTAT_KEY`), `--duration`, `--assign`, `--csi-rate` (frames per post, default 20),
`--camera-interval` (s), `--walk ava=hall:4,kitchen:8,...` (override a person's loop), `--seed`.

## The fleet

| Id | Kind | Room | Model |
| --- | --- | --- | --- |
| `sim-ble-{hall,kitchen,living,bedroom,study}` | `ble-scanner` | as named | log-distance path loss (-59 dBm at 1 m, n = 2.2) + 4 dB per wall (graph hops) + 9 dB per floor + 2.5 dB noise, 3 to 9 adverts per second per phone (`ava-phone`, `ben-phone`, `cleo-phone`) |
| `sim-csi-living` | `csi-node` | living | 64 LLTF subcarriers with a frequency-selective base profile and zero null/guard subcarriers; AR(1) fluctuation that grows with motion in the room, a 0.25 Hz breathing ripple when someone sits still, a little extra when someone is next door |
| `sim-thermal-kitchen` | `thermal` | kitchen | 8 x 8 AMG8833-like frame, ~20.5 °C background, a ~30 °C Gaussian blob per person |
| `sim-pir-{hall,bathroom}` | `motion` | as named | PIR true while someone in the room is moving |
| `sim-power-mains` | `power-meter` | kitchen | 115 W base + fridge compressor cycle + 2.85 kW kettle for 14 s after someone enters the kitchen + TV/PC when the living room/study is occupied |
| `sim-cam-fridge` | `esp32-cam` | kitchen | cycles the real CC-licensed fridge photos in `assets/fridge/` (`door` trigger when someone just entered the kitchen) |

People loop through scripted walks (`sim_devices/world.py`); Ava's walk visits every room, which is what a BLE
calibration walk needs: start it with `POST /engine/hardware/calibration {person: "ava", room}` and move the room along.
Room ids match the twin's `uk-terrace` preset.

Photo credits and licences: `assets/LICENSES.md`.
