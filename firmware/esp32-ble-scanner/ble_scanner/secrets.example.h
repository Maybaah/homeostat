#pragma once

// Copy this file to secrets.h (git-ignored) and fill in your values.

#define WIFI_SSID "your-wifi"
#define WIFI_PASSWORD "your-password"
#define ENGINE_URL "http://192.168.1.50:8000"
#define HOMEOSTAT_KEY ""
#define DEVICE_LABEL "BLE scanner"

// 1 = also report unknown devices (as "mac:<addr>") stronger than UNKNOWN_MIN_RSSI.
// Useful during setup to find a watch's address; keep 0 otherwise for privacy.
#define REPORT_UNKNOWN 0
#define UNKNOWN_MIN_RSSI -70

// Known beacons. match is one of:
//   "aa:bb:cc:dd:ee:ff"                                   a fixed MAC (watch, tag, beacon)
//   "ibeacon:<uuid>:<major>:<minor>"                      iBeacon (uuid lower case with dashes)
//   "ibeacon:<uuid>"                                      any major/minor of that uuid
//   "eddystone:<namespace hex 20>:<instance hex 12>"      Eddystone-UID
//   "name:<advertised name>"                              local name (e.g. "Ava's Watch")
// name is what the engine sees as `beacon`; use the person id plus the carried item.
struct KnownBeacon {
  const char *match;
  const char *name;
};

static const KnownBeacon KNOWN_BEACONS[] = {
    {"ibeacon:e2c56db5-dffb-48d2-b060-d0f5a71096e0:1:1", "ava-phone"},
    {"ibeacon:e2c56db5-dffb-48d2-b060-d0f5a71096e0:1:2", "ben-phone"},
    {"ibeacon:e2c56db5-dffb-48d2-b060-d0f5a71096e0:1:3", "cleo-phone"},
    {"aa:bb:cc:dd:ee:01", "ava-watch"},
};
