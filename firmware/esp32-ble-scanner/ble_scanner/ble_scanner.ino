#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <NimBLEDevice.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#warning "secrets.h not found, building with secrets.example.h"
#include "secrets.example.h"
#endif

#define FIRMWARE_VERSION "ble-scanner/0.1.0"
#define STATUS_LED_PIN 2
#define POST_EVERY_MS 1000
#define MAX_SLOTS 32
#define REGISTER_EVERY_MS 600000UL

struct Slot {
  char name[48];
  int32_t sum;
  int16_t max;
  uint16_t n;
};

static Slot slots[MAX_SLOTS];
static int slotCount = 0;
static portMUX_TYPE slotLock = portMUX_INITIALIZER_UNLOCKED;
static const int knownCount = sizeof(KNOWN_BEACONS) / sizeof(KNOWN_BEACONS[0]);

String deviceId;
bool lastPostOk = true;
unsigned long lastPost = 0;
unsigned long lastRegister = 0;
uint32_t advertsSeen = 0;

void statusLed(bool on) { digitalWrite(STATUS_LED_PIN, on ? HIGH : LOW); }

void blinkStatus() {
  static unsigned long cycleStart = 0;
  unsigned long now = millis();
  if (WiFi.status() != WL_CONNECTED) {
    statusLed((now / 100) % 2);
    return;
  }
  int pulses = lastPostOk ? 1 : 2;
  unsigned long t = now - cycleStart;
  if (t >= 3000) {
    cycleStart = now;
    t = 0;
  }
  int slot = t / 200;
  statusLed(slot < pulses * 2 && slot % 2 == 0);
}

void record(const char *name, int rssi) {
  portENTER_CRITICAL(&slotLock);
  advertsSeen++;
  int i = 0;
  for (; i < slotCount; i++)
    if (strcmp(slots[i].name, name) == 0) break;
  if (i == slotCount && slotCount < MAX_SLOTS) {
    strncpy(slots[i].name, name, sizeof(slots[i].name) - 1);
    slots[i].name[sizeof(slots[i].name) - 1] = 0;
    slots[i].sum = 0;
    slots[i].max = -127;
    slots[i].n = 0;
    slotCount++;
  }
  if (i < slotCount) {
    slots[i].sum += rssi;
    slots[i].n++;
    if (rssi > slots[i].max) slots[i].max = rssi;
  }
  portEXIT_CRITICAL(&slotLock);
}

String hex(const uint8_t *p, size_t n) {
  static const char *digits = "0123456789abcdef";
  String s;
  s.reserve(n * 2);
  for (size_t i = 0; i < n; i++) {
    s += digits[p[i] >> 4];
    s += digits[p[i] & 15];
  }
  return s;
}

String uuidString(const uint8_t *p) {
  String h = hex(p, 16);
  return h.substring(0, 8) + "-" + h.substring(8, 12) + "-" + h.substring(12, 16) + "-" + h.substring(16, 20) + "-" +
         h.substring(20);
}

const char *matchKnown(const String &key) {
  for (int i = 0; i < knownCount; i++) {
    const char *m = KNOWN_BEACONS[i].match;
    if (key.equalsIgnoreCase(m)) return KNOWN_BEACONS[i].name;
    size_t ml = strlen(m);
    if (key.length() > ml && key.startsWith(m) && key[ml] == ':' && String(m).startsWith("ibeacon:") &&
        String(m).length() == 44)
      return KNOWN_BEACONS[i].name;
  }
  return nullptr;
}

class ScanCallbacks : public NimBLEAdvertisedDeviceCallbacks {
  void onResult(NimBLEAdvertisedDevice *d) override {
    int rssi = d->getRSSI();
    const char *name = nullptr;
    String mac = String(d->getAddress().toString().c_str());
    name = matchKnown(mac);
    if (!name && d->haveManufacturerData()) {
      std::string m = d->getManufacturerData();
      const uint8_t *b = (const uint8_t *)m.data();
      if (m.size() >= 25 && b[0] == 0x4c && b[1] == 0x00 && b[2] == 0x02 && b[3] == 0x15) {
        uint16_t major = (b[20] << 8) | b[21];
        uint16_t minor = (b[22] << 8) | b[23];
        String key = "ibeacon:" + uuidString(b + 4) + ":" + major + ":" + minor;
        name = matchKnown(key);
      }
    }
    if (!name && d->haveServiceData()) {
      for (int i = 0; i < (int)d->getServiceDataCount() && !name; i++) {
        if (!d->getServiceDataUUID(i).equals(NimBLEUUID((uint16_t)0xfeaa))) continue;
        std::string s = d->getServiceData(i);
        const uint8_t *b = (const uint8_t *)s.data();
        if (s.size() >= 18 && b[0] == 0x00) {
          String key = "eddystone:" + hex(b + 2, 10) + ":" + hex(b + 12, 6);
          name = matchKnown(key);
        }
      }
    }
    if (!name && d->haveName()) {
      String key = "name:" + String(d->getName().c_str());
      name = matchKnown(key);
    }
    if (name) {
      record(name, rssi);
    } else if (REPORT_UNKNOWN && rssi >= UNKNOWN_MIN_RSSI) {
      String key = "mac:" + mac;
      record(key.c_str(), rssi);
    }
  }
};

static ScanCallbacks scanCallbacks;

void connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 20000) {
    blinkStatus();
    delay(50);
  }
  Serial.printf("wifi %s ip=%s\n", WiFi.status() == WL_CONNECTED ? "up" : "down", WiFi.localIP().toString().c_str());
}

int postJson(const char *path, const String &body) {
  HTTPClient http;
  http.begin(String(ENGINE_URL) + path);
  http.addHeader("Content-Type", "application/json");
  if (strlen(HOMEOSTAT_KEY) > 0) http.addHeader("X-Homeostat-Key", HOMEOSTAT_KEY);
  int code = http.POST(body);
  http.end();
  return code;
}

void registerDevice() {
  String body = String("{\"id\":\"") + deviceId + "\",\"kind\":\"ble-scanner\",\"label\":\"" + DEVICE_LABEL +
                "\",\"firmware\":\"" + FIRMWARE_VERSION + "\",\"ip\":\"" + WiFi.localIP().toString() +
                "\",\"capabilities\":[\"ble-rssi\",\"ibeacon\",\"eddystone-uid\"]}";
  Serial.printf("register -> %d\n", postJson("/engine/hardware/register", body));
  lastRegister = millis();
}

void flush() {
  Slot copy[MAX_SLOTS];
  int n;
  portENTER_CRITICAL(&slotLock);
  n = slotCount;
  memcpy(copy, slots, sizeof(Slot) * n);
  slotCount = 0;
  portEXIT_CRITICAL(&slotLock);
  String body = String("{\"device\":\"") + deviceId + "\",\"windowMs\":" + POST_EVERY_MS + ",\"readings\":[";
  for (int i = 0; i < n; i++) {
    if (i) body += ",";
    body += String("{\"beacon\":\"") + copy[i].name + "\",\"rssi\":" + String((float)copy[i].sum / copy[i].n, 1) +
            ",\"max\":" + copy[i].max + ",\"n\":" + copy[i].n + "}";
  }
  body += "]}";
  int code = postJson("/engine/hardware/ingest/ble", body);
  lastPostOk = code >= 200 && code < 300;
  if (code == 404 || code == 409) registerDevice();
}

void setup() {
  Serial.begin(115200);
  pinMode(STATUS_LED_PIN, OUTPUT);
  uint8_t mac[6];
  WiFi.macAddress(mac);
  char id[20];
  snprintf(id, sizeof(id), "ble-%02x%02x%02x", mac[3], mac[4], mac[5]);
  deviceId = id;
  Serial.printf("\n%s %s known=%d\n", FIRMWARE_VERSION, id, knownCount);
  connectWifi();
  NimBLEDevice::init("");
  NimBLEScan *scan = NimBLEDevice::getScan();
  scan->setAdvertisedDeviceCallbacks(&scanCallbacks, true);
  scan->setActiveScan(false);
  scan->setInterval(100);
  scan->setWindow(60);
  scan->setDuplicateFilter(false);
  scan->setMaxResults(0);
  scan->start(0, nullptr, false);
  if (WiFi.status() == WL_CONNECTED) registerDevice();
}

void loop() {
  blinkStatus();
  unsigned long now = millis();
  if (WiFi.status() != WL_CONNECTED) {
    connectWifi();
    if (WiFi.status() == WL_CONNECTED) registerDevice();
    return;
  }
  if (!NimBLEDevice::getScan()->isScanning()) NimBLEDevice::getScan()->start(0, nullptr, false);
  if (now - lastRegister > REGISTER_EVERY_MS) registerDevice();
  if (now - lastPost >= POST_EVERY_MS) {
    lastPost = now;
    flush();
  }
  delay(10);
}
