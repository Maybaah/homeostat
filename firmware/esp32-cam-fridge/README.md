# ESP32-CAM fridge camera

AI-Thinker ESP32-CAM (OV2640, 4 MB PSRAM) that photographs the inside of the fridge and pushes JPEGs to the engine,
where `POST /engine/fridge/analyze` turns the latest frame into ingredients and dish ideas.

Compiles with PlatformIO (`espressif32@6.13.0`, Arduino-ESP32 2.0.17, board `esp32cam`): 32.8 % of the 3 MB app
partition, 15.8 % RAM. Not yet run on a board.

## What it does

- Boots, starts the camera (UXGA buffers in PSRAM, frames sent at SVGA 800x600), joins Wi-Fi, registers as
  `cam-xxxxxx` (kind `esp32-cam`) and pushes a `boot` photo.
- Pushes a photo every `PUSH_INTERVAL_S` (default 60 s, `interval`, without flash).
- **Door trigger**: every 0.4 s it grabs a frame and uses the JPEG size as a brightness proxy (a dark, closed fridge
  compresses to a few kB). When the size jumps above `max(9000 bytes, 2.5 x closed baseline)` the door is considered open;
  after 1.2 s (auto exposure settles) it pushes a `door` photo with the flash on. At most one door photo per 20 s. The
  baseline adapts slowly while the door is closed. This is a heuristic: tune `OPEN_MIN_BYTES` / `OPEN_RATIO` from the
  `baseline` value in `/status` if it triggers too often or never.
- **Button**: a push button between GPIO 13 and GND pushes a `button` photo.
- Local HTTP server on port 80: `GET /capture` (JPEG), `GET /status` (JSON: id, door state, baseline, frames pushed,
  RSSI), `GET /flash?on=1|0`, `GET /push` (push a photo now). The engine's `POST /engine/hardware/camera/capture?device=`
  calls `/capture` at the registered IP.

## Wiring

| What | ESP32-CAM pin |
| --- | --- |
| Camera OV2640 | on board (AI-Thinker pinout: PWDN 32, XCLK 0, SIOD 26, SIOC 27, D7..D0 35 34 39 36 21 19 18 5, VSYNC 25, HREF 23, PCLK 22) |
| White flash LED | GPIO 4 (on board) |
| Red status LED | GPIO 33 (on board, active low) |
| Optional button | GPIO 13 to GND (internal pull-up). Do not use the SD card slot at the same time. |
| Power | 5 V from the MB base USB, or a 5 V 1 A+ supply on 5V/GND. 3.3 V supplies brown out when Wi-Fi starts. |

Inside a fridge: the module tolerates about 0..+5 °C but condensation is the enemy. Put it in a small clear box, run the
USB cable through the door seal (flat cables work best), and point it at the shelves from the top front corner.

## Flashing with the CH340 "MB" programmer base

The MB base has a CH340 USB-serial chip plus IO0 and RST buttons, so no jumper wire is needed.

1. Plug the ESP32-CAM onto the MB base (antenna side away from the USB port) and connect USB. Note the `COMx` port.
2. PlatformIO: `pio run -t upload --upload-port COMx` from this folder. If the upload does not start ("Connecting....___"),
   hold **IO0**, tap **RST**, release IO0, and retry.
3. Arduino IDE 2: board **AI Thinker ESP32-CAM**, partition scheme **Huge APP (3MB No OTA/1MB SPIFFS)**, upload speed
   115200 or 460800, port `COMx`. Open `fridge_cam/fridge_cam.ino`.
4. After the upload tap **RST** (some MB boards keep IO0 low until reset). Monitor at **115200** baud:
   `pio device monitor -p COMx`.

## Config (`fridge_cam/secrets.h`, copied from `secrets.example.h`)

`WIFI_SSID`, `WIFI_PASSWORD` (2.4 GHz only), `ENGINE_URL` (e.g. `http://192.168.1.50:8000`), `HOMEOSTAT_KEY` (empty if
the engine runs without one), `DEVICE_LABEL`, `PUSH_INTERVAL_S` (0 = door/button only), `FLASH_ON_CAPTURE`.

## LED status

Red LED, one pattern every 3 s: fast blink = connecting to Wi-Fi; 1 pulse = OK; 2 pulses = last push failed;
3 pulses = camera init failed (the board restarts after 30 s).

## Troubleshooting

- `Brownout detector was triggered` / reboot loops: weak USB port or cable. The sketch disables the brownout detector
  (a common AI-Thinker workaround), but a powered hub or a 5 V 2 A supply is the real fix.
- `camera init failed` / 3 pulses: the ribbon cable is not fully seated (lift the black latch, reinsert, close), or the
  module is not an AI-Thinker pinout clone.
- Upload fails with "Failed to connect": hold IO0 while tapping RST, use a data USB cable, close the serial monitor.
- 2 pulses: check `ENGINE_URL` from a phone on the same Wi-Fi (`http://<laptop-ip>:8000/engine/health`), start the
  engine with `--host 0.0.0.0`, allow port 8000 in Windows Firewall, and match `HOMEOSTAT_KEY`.
- Green or purple tint in the first frames: auto white balance settles after a few frames; the push path discards one
  frame before the one it sends.
- Door trigger fires constantly: the fridge light leaks or the box is translucent to room light; raise `OPEN_RATIO`.
