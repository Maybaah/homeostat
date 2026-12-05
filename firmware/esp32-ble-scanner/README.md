# ESP32 BLE scanner

Any ESP32 dev board (ESP32-WROOM DevKit, NodeMCU-32S, ...). One per room: it listens for the housemates' beacons,
phones or watches and posts the mean RSSI of each known beacon once a second. The presence plugin turns the RSSI from
several rooms into a per-person room belief; a calibration walk records per-room fingerprints.

Compiles with PlatformIO (`espressif32@6.13.0`, Arduino-ESP32 2.0.17, NimBLE-Arduino 1.4.3, board `esp32dev`, Huge APP
partition): 37 % flash, 17.7 % RAM. Not yet run on a board.

## What it does

- Passive scan (interval 100 ms, window 60 ms), duplicates allowed, nothing stored: every advert goes through the
  callback. NimBLE is used instead of the Bluedroid `BLEDevice` library because it is about half the flash and RAM and
  coexists better with Wi-Fi.
- An advert is matched against `KNOWN_BEACONS` in `secrets.h`:
  - `aa:bb:cc:dd:ee:ff`: a fixed MAC (tags, many watches and fitness bands),
  - `ibeacon:<uuid>:<major>:<minor>` or `ibeacon:<uuid>` (any major/minor),
  - `eddystone:<namespace 20 hex>:<instance 12 hex>` (Eddystone-UID),
  - `name:<local name>`.
- Each second it posts `{device, windowMs, readings: [{beacon, rssi (mean), max, n}]}` to
  `/engine/hardware/ingest/ble`. `beacon` is the configured name; use `<person>-<item>` (`ava-phone`, `ben-watch`): the
  presence plugin maps the prefix to the person.
- `REPORT_UNKNOWN 1` also reports unknown devices stronger than `UNKNOWN_MIN_RSSI` as `mac:<addr>`, which helps to find a
  watch's MAC during setup. Leave it at 0 otherwise (it reports neighbours' devices).

Phones randomise their BLE MAC every few minutes, so a phone needs an app that advertises a fixed iBeacon (for example
"Beacon Simulator" on Android; on iOS an app must stay in the foreground). Cheap nRF51/nRF52 tags and many watches use a
fixed MAC.

## Wiring

None: USB power only. Place it at chest height, away from the microwave and metal shelves, one per room you want to
resolve.

## Flashing

1. Plug in the dev board (CP2102 or CH340 USB-serial; most boards auto-reset into the bootloader). Note `COMx`.
2. `pio run -t upload --upload-port COMx` from this folder (holds BOOT if your board lacks auto-reset).
3. Arduino IDE 2: board **ESP32 Dev Module**, partition scheme **Huge APP (3MB No OTA/1MB SPIFFS)**, library
   **NimBLE-Arduino 1.4.3** (Library Manager; 2.x changed the callback API), open `ble_scanner/ble_scanner.ino`.
4. Monitor at **115200** baud.

## Config (`ble_scanner/secrets.h`)

Wi-Fi, `ENGINE_URL`, `HOMEOSTAT_KEY`, `DEVICE_LABEL`, `REPORT_UNKNOWN`, `UNKNOWN_MIN_RSSI`, `KNOWN_BEACONS[]`.

## LED status

Blue LED (GPIO 2), every 3 s: fast blink = connecting to Wi-Fi; 1 pulse = posting fine; 2 pulses = last post failed.

## Troubleshooting

- Nothing in `readings`: the beacon string does not match. Set `REPORT_UNKNOWN 1`, watch the engine's
  `GET /engine/hardware/devices` `lastReading`, and copy the MAC or check the iBeacon UUID (lower case, with dashes).
- RSSI jumps by 10 dB: normal for BLE (body shadowing, channel hopping). The engine averages over time; place scanners
  so each room has one clearly closest scanner.
- Wi-Fi drops while scanning: the radio is shared; the scan window (60 of 100 ms) leaves time for Wi-Fi. Lower
  `setWindow` if posts fail often.
- Flash too small error in Arduino IDE: select the Huge APP partition scheme.
