# Homeostat firmware

Three ESP32 sketches that feed the engine's hardware ingest API (`/engine/hardware/*`, see `docs/API.md`, section
Hardware). Each folder is a PlatformIO project whose sketch folder also opens in the Arduino IDE.

| Folder | Board | What it does | Engine route |
| --- | --- | --- | --- |
| `esp32-cam-fridge/` | AI-Thinker ESP32-CAM (OV2640) on the CH340 "MB" base | Serves `GET /capture`, pushes a JPEG every N s, on fridge door open (brightness jump) and on a button | `POST /engine/hardware/camera/frame` |
| `esp32-ble-scanner/` | any ESP32 dev board | Passive BLE scan for configured beacons (MAC, iBeacon, Eddystone-UID, name), posts mean RSSI per beacon at 1 Hz | `POST /engine/hardware/ingest/ble` |
| `esp32-csi-node/` | any ESP32 dev board | Wi-Fi CSI (LLTF amplitudes) from ~50 pings/s to the router, posts 1 s batches | `POST /engine/hardware/ingest/csi` |

Build status (2026-12-05): all three compile with PlatformIO Core 6 / `espressif32@6.13.0` (Arduino-ESP32 2.0.17,
ESP-IDF 4.4, xtensa GCC 8.4). None has run on a real board yet: flashing and runtime behaviour are untested.

## One-time setup (Windows)

1. Install PlatformIO Core: `uv tool install platformio` (or the PlatformIO IDE extension for VS Code).
2. CH340 driver: Windows 10/11 usually installs it automatically. If Device Manager shows "USB2.0-Serial" with a warning
   icon, install the WCH CH341SER driver. The board appears as `COMx` under "Ports (COM & LPT)".
3. In each sketch folder copy `secrets.example.h` to `secrets.h` and fill in Wi-Fi, `ENGINE_URL` and (if the engine runs
   with `HOMEOSTAT_KEY`) the same key. `secrets.h` is git-ignored (`firmware/.gitignore`). Without it the build uses the
   example values and prints a warning.
4. `ENGINE_URL` is your laptop's LAN address as seen from the ESP32, for example `http://192.168.1.50:8000`. The engine
   must listen on all interfaces for that: `uv run --project engine python -m homeostat --host 0.0.0.0`, and Windows
   Firewall must allow inbound TCP 8000 on the private network.

## Build, flash, monitor

```
cd firmware/esp32-cam-fridge        # or esp32-ble-scanner, esp32-csi-node
pio run                             # compile
pio run -t upload --upload-port COM5
pio device monitor -p COM5          # 115200 (CSI node: 921600)
```

Arduino IDE 2: open the `.ino` inside the sketch folder (`fridge_cam/`, `ble_scanner/`, `csi_node/`), install
"esp32 by Espressif Systems" **2.0.17** in the Boards Manager (the 3.x core renamed several APIs), pick the board named
in the project README, and for the BLE scanner install the library **NimBLE-Arduino 1.4.3** (2.x changed the callback
API).

## Common behaviour

- Device id: `<cam|ble|csi>-<last 3 MAC bytes>`, for example `cam-a1b2c3`. The device registers itself on boot and every
  10 minutes (`POST /engine/hardware/register` with kind, firmware version, capabilities and IP) and re-registers when
  the engine answers 404 or 409. It then appears in the UI as a new, unassigned device; assign it to a room there
  (`PATCH /engine/hardware/devices/{id}`).
- Status LED (CAM: red LED on GPIO 33, active low; dev boards: blue LED on GPIO 2), one pattern every 3 s:

  | Pattern | Meaning |
  | --- | --- |
  | fast blink (5 Hz) | connecting to Wi-Fi |
  | 1 short pulse | running, last post accepted |
  | 2 pulses | last post to the engine failed (engine down, wrong URL, wrong key, firewall) |
  | 3 pulses | sensor failed: camera init (CAM, restarts after 30 s) or CSI could not be enabled (CSI node) |

- Serial log at the monitor speed prints Wi-Fi state, every register/post and its HTTP status.

## Payload contract

Exactly what the engine validates (`engine/homeostat/hardware/ingest.py`); `t` is optional, the engine stamps arrival.

```jsonc
// POST /engine/hardware/register
{"id": "ble-a1b2c3", "kind": "ble-scanner", "label": "BLE scanner", "firmware": "ble-scanner/0.1.0",
 "ip": "192.168.1.31", "capabilities": ["ble-rssi", "ibeacon", "eddystone-uid"]}
// POST /engine/hardware/ingest/ble        (1 Hz)
{"device": "ble-a1b2c3", "windowMs": 1000, "readings": [{"beacon": "ava-phone", "rssi": -63.5, "max": -58, "n": 7}]}
// POST /engine/hardware/ingest/csi        (1 Hz, ~50 frames x 64 subcarriers)
{"device": "csi-a1b2c3", "rateHz": 50, "channel": 6, "mac": "aa:bb:cc:dd:ee:ff", "rssi": -48.2, "dropped": 0,
 "subcarriers": 64, "amplitude": [[0, 12, 14, ...], ...]}
// POST /engine/hardware/ingest/thermal    (e.g. AMG8833 8x8, degrees C, row-major)
{"device": "thermal-1", "w": 8, "h": 8, "unit": "C", "pixels": [21.2, 21.4, ...]}
// POST /engine/hardware/ingest/motion
{"device": "pir-1", "motion": true}
// POST /engine/hardware/ingest/power
{"device": "meter-1", "watts": 412.5, "voltage": 239.8, "kwh": 1234.56}
// POST /engine/hardware/camera/frame      body = JPEG bytes
// headers: Content-Type: image/jpeg, X-Device-Id: cam-a1b2c3, X-Trigger: boot|interval|door|button|manual
```

Every ingest route also accepts a JSON array of readings or `{"device": ..., "batch": [{...}, ...]}`. Add the header
`X-Homeostat-Key: <key>` to every device request when the engine has `HOMEOSTAT_KEY` set.

Thermal, motion and power have no firmware here yet; `tools/sim-devices` emulates them with the payloads above, and any
board (or a Shelly/Tasmota plug through a small bridge) that posts these shapes works.

## Without hardware

`uv run --project tools/sim-devices sim-devices --engine http://localhost:8000 --assign` runs every device kind against
the engine; `uv run --project engine python tools/sim-devices/e2e.py` checks the whole flow on port 8017.
