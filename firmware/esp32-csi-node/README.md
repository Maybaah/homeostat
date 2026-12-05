# ESP32 Wi-Fi CSI node

Any ESP32 (original ESP32; ESP32-S3/C3/C6 have different CSI layouts). It joins the home Wi-Fi, pings the router about
50 times a second and records the channel state information (CSI) of every reply: the amplitude of each OFDM subcarrier,
which changes when people move between the router and the node. It posts one batch per second.

## Arduino, not ESP-IDF

The Arduino-ESP32 2.0.17 core ships ESP-IDF 4.4 libraries built with `CONFIG_ESP32_WIFI_CSI_ENABLED=y` (checked in
`framework-arduinoespressif32/tools/sdk/esp32/sdkconfig`), so the IDF CSI API (`esp_wifi_set_csi_config`,
`esp_wifi_set_csi_rx_cb`, `esp_wifi_set_csi`) and the lwIP ping session (`ping/ping_sock.h`) are available from an
Arduino sketch. That keeps one toolchain for all three sketches. The approach follows Espressif's esp-csi
`csi_recv_router` example (station + ping to the router), re-implemented here. If CSI cannot be enabled at runtime the
serial log prints the three `esp_err` names and the LED shows 3 pulses.

Compiles with PlatformIO (`espressif32@6.13.0`, board `esp32dev`): 70 % of the default 1.3 MB app partition, 18 % RAM.
Not yet run on a board, so the CSI rate and amplitudes are unverified.

## What it does

- Station mode, modem sleep off, CSI config: LLTF only, `ltf_merge_en`, no channel filter. Only frames whose source MAC
  is the access point's BSSID are kept.
- Amplitude per subcarrier = `sqrt(re^2 + im^2)` from the int8 pairs (imaginary first, as in esp-csi), first 64
  subcarriers (LLTF on a 20 MHz channel; null/guard subcarriers come out as 0), clipped to 0..255.
- Up to 100 frames are buffered; every second they are posted to `/engine/hardware/ingest/csi` as
  `{device, rateHz, channel, mac, rssi (mean), dropped, subcarriers, amplitude: [[...64], ...]}` (about 10 KB).

## Wiring and placement

USB power only. Put the node 3 to 6 m from the router, roughly across the room you want to sense, at 1 m height. The
path between the router and the node is the sensitive zone. The router must be on 2.4 GHz.

## Flashing

`pio run -t upload --upload-port COMx` from this folder, or Arduino IDE 2 with board **ESP32 Dev Module** (default
partition) and `csi_node/csi_node.ino`. Monitor at **921600** baud (the IDE monitor needs that speed selected).

## Config (`csi_node/secrets.h`)

Wi-Fi, `ENGINE_URL`, `HOMEOSTAT_KEY`, `DEVICE_LABEL`, `CSI_RATE_HZ` (pings per second, default 50), `CSI_SUBCARRIERS`.

## LED status

Blue LED (GPIO 2), every 3 s: fast blink = connecting; 1 pulse = OK; 2 pulses = last post failed; 3 pulses = CSI could
not be enabled.

## Troubleshooting

- `rateHz` far below `CSI_RATE_HZ`: the router rate-limits or ignores ICMP. Lower `CSI_RATE_HZ` or point the ping target
  at another always-on LAN device (edit `startPing()`).
- `dropped > 0`: the HTTP post took longer than the buffer (2 s); the engine or network is slow.
- All-zero rows: the router uses 802.11b rates for pings; most routers use OFDM rates for data, which is what carries
  CSI.
- The engine's CSI models were trained on other hardware (NTU-Fi / UT-HAR); expect to recalibrate before live CSI
  inference is meaningful.
