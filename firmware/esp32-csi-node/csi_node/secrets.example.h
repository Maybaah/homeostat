#pragma once

// Copy this file to secrets.h (git-ignored) and fill in your values.

#define WIFI_SSID "your-wifi"
#define WIFI_PASSWORD "your-password"
#define ENGINE_URL "http://192.168.1.50:8000"
#define HOMEOSTAT_KEY ""
#define DEVICE_LABEL "CSI node"

// Pings to the router per second. Each reply is one CSI frame.
#define CSI_RATE_HZ 50

// Number of subcarriers posted per frame (LLTF, 64 on a 20 MHz channel).
#define CSI_SUBCARRIERS 64
