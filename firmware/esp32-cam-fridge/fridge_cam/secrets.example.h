#pragma once

// Copy this file to secrets.h (git-ignored) and fill in your values.

#define WIFI_SSID "your-wifi"
#define WIFI_PASSWORD "your-password"

// Engine base URL as seen from the ESP32 (your laptop's LAN IP, port 8000).
#define ENGINE_URL "http://192.168.1.50:8000"

// Must match HOMEOSTAT_KEY on the engine. Leave empty if the engine runs without a key.
#define HOMEOSTAT_KEY ""

#define DEVICE_LABEL "Fridge camera"

// Seconds between periodic pushes. 0 disables periodic pushes (door/button only).
#define PUSH_INTERVAL_S 60

// 1 = turn the white flash LED on while taking the pushed photo.
#define FLASH_ON_CAPTURE 1
