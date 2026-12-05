#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include "esp_wifi.h"
#include "ping/ping_sock.h"
#include "lwip/ip_addr.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#warning "secrets.h not found, building with secrets.example.h"
#include "secrets.example.h"
#endif

#define FIRMWARE_VERSION "csi-node/0.1.0"
#define STATUS_LED_PIN 2
#define POST_EVERY_MS 1000
#define MAX_FRAMES (CSI_RATE_HZ * 2)
#define REGISTER_EVERY_MS 600000UL

static uint8_t frames[MAX_FRAMES][CSI_SUBCARRIERS];
static int frameCount = 0;
static int32_t rssiSum = 0;
static uint32_t dropped = 0;
static uint8_t apMac[6];
static uint8_t channel = 0;
static portMUX_TYPE frameLock = portMUX_INITIALIZER_UNLOCKED;
static esp_ping_handle_t pingHandle = nullptr;

String deviceId;
bool csiOk = false;
bool lastPostOk = true;
unsigned long lastPost = 0;
unsigned long lastRegister = 0;

void statusLed(bool on) { digitalWrite(STATUS_LED_PIN, on ? HIGH : LOW); }

void blinkStatus() {
  static unsigned long cycleStart = 0;
  unsigned long now = millis();
  if (WiFi.status() != WL_CONNECTED) {
    statusLed((now / 100) % 2);
    return;
  }
  int pulses = !csiOk ? 3 : (!lastPostOk ? 2 : 1);
  unsigned long t = now - cycleStart;
  if (t >= 3000) {
    cycleStart = now;
    t = 0;
  }
  int slot = t / 200;
  statusLed(slot < pulses * 2 && slot % 2 == 0);
}

void onCsi(void *ctx, wifi_csi_info_t *info) {
  if (!info || !info->buf || memcmp(info->mac, apMac, 6) != 0) return;
  int n = info->len / 2;
  if (n > CSI_SUBCARRIERS) n = CSI_SUBCARRIERS;
  portENTER_CRITICAL(&frameLock);
  if (frameCount < MAX_FRAMES) {
    uint8_t *row = frames[frameCount];
    for (int k = 0; k < CSI_SUBCARRIERS; k++) {
      if (k < n) {
        float im = info->buf[2 * k];
        float re = info->buf[2 * k + 1];
        float a = sqrtf(re * re + im * im);
        row[k] = a > 255 ? 255 : (uint8_t)a;
      } else {
        row[k] = 0;
      }
    }
    rssiSum += info->rx_ctrl.rssi;
    frameCount++;
  } else {
    dropped++;
  }
  portEXIT_CRITICAL(&frameLock);
}

bool startCsi() {
  memcpy(apMac, WiFi.BSSID(), 6);
  channel = WiFi.channel();
  wifi_csi_config_t cfg = {};
  cfg.lltf_en = true;
  cfg.htltf_en = false;
  cfg.stbc_htltf2_en = false;
  cfg.ltf_merge_en = true;
  cfg.channel_filter_en = false;
  cfg.manu_scale = false;
  cfg.shift = 0;
  esp_err_t e1 = esp_wifi_set_csi_config(&cfg);
  esp_err_t e2 = esp_wifi_set_csi_rx_cb(&onCsi, nullptr);
  esp_err_t e3 = esp_wifi_set_csi(true);
  Serial.printf("csi config=%s cb=%s enable=%s\n", esp_err_to_name(e1), esp_err_to_name(e2), esp_err_to_name(e3));
  return e1 == ESP_OK && e2 == ESP_OK && e3 == ESP_OK;
}

void startPing() {
  if (pingHandle) {
    esp_ping_stop(pingHandle);
    esp_ping_delete_session(pingHandle);
    pingHandle = nullptr;
  }
  esp_ping_config_t cfg = ESP_PING_DEFAULT_CONFIG();
  ipaddr_aton(WiFi.gatewayIP().toString().c_str(), &cfg.target_addr);
  cfg.count = ESP_PING_COUNT_INFINITE;
  cfg.interval_ms = 1000 / CSI_RATE_HZ;
  cfg.timeout_ms = 1000;
  cfg.data_size = 1;
  cfg.task_stack_size = 3072;
  esp_ping_callbacks_t cbs = {};
  if (esp_ping_new_session(&cfg, &cbs, &pingHandle) == ESP_OK) esp_ping_start(pingHandle);
}

void connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 20000) {
    blinkStatus();
    delay(50);
  }
  Serial.printf("wifi %s ip=%s ch=%d\n", WiFi.status() == WL_CONNECTED ? "up" : "down",
                WiFi.localIP().toString().c_str(), WiFi.channel());
  if (WiFi.status() == WL_CONNECTED) {
    csiOk = startCsi();
    startPing();
  }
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
  String body = String("{\"id\":\"") + deviceId + "\",\"kind\":\"csi-node\",\"label\":\"" + DEVICE_LABEL +
                "\",\"firmware\":\"" + FIRMWARE_VERSION + "\",\"ip\":\"" + WiFi.localIP().toString() +
                "\",\"capabilities\":[\"csi-amplitude\",\"lltf\"]}";
  Serial.printf("register -> %d\n", postJson("/engine/hardware/register", body));
  lastRegister = millis();
}

void flush() {
  static uint8_t copy[MAX_FRAMES][CSI_SUBCARRIERS];
  int n;
  int32_t rssi;
  uint32_t lost;
  portENTER_CRITICAL(&frameLock);
  n = frameCount;
  rssi = rssiSum;
  lost = dropped;
  memcpy(copy, frames, (size_t)n * CSI_SUBCARRIERS);
  frameCount = 0;
  rssiSum = 0;
  dropped = 0;
  portEXIT_CRITICAL(&frameLock);
  if (n == 0) return;
  char mac[18];
  snprintf(mac, sizeof(mac), "%02x:%02x:%02x:%02x:%02x:%02x", apMac[0], apMac[1], apMac[2], apMac[3], apMac[4],
           apMac[5]);
  String body;
  body.reserve(64 + n * CSI_SUBCARRIERS * 4);
  body = String("{\"device\":\"") + deviceId + "\",\"rateHz\":" + n * 1000 / POST_EVERY_MS + ",\"channel\":" + channel +
         ",\"mac\":\"" + mac + "\",\"rssi\":" + String((float)rssi / n, 1) + ",\"dropped\":" + lost +
         ",\"subcarriers\":" + CSI_SUBCARRIERS + ",\"amplitude\":[";
  for (int i = 0; i < n; i++) {
    body += i ? ",[" : "[";
    for (int k = 0; k < CSI_SUBCARRIERS; k++) {
      if (k) body += ",";
      body += copy[i][k];
    }
    body += "]";
  }
  body += "]}";
  int code = postJson("/engine/hardware/ingest/csi", body);
  lastPostOk = code >= 200 && code < 300;
  if (code == 404 || code == 409) registerDevice();
}

void setup() {
  Serial.begin(921600);
  pinMode(STATUS_LED_PIN, OUTPUT);
  uint8_t mac[6];
  WiFi.macAddress(mac);
  char id[20];
  snprintf(id, sizeof(id), "csi-%02x%02x%02x", mac[3], mac[4], mac[5]);
  deviceId = id;
  Serial.printf("\n%s %s\n", FIRMWARE_VERSION, id);
  connectWifi();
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
  if (now - lastRegister > REGISTER_EVERY_MS) registerDevice();
  if (now - lastPost >= POST_EVERY_MS) {
    lastPost = now;
    flush();
  }
  delay(5);
}
