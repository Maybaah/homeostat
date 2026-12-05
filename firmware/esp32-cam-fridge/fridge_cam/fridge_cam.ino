#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <HTTPClient.h>
#include "esp_camera.h"
#include "soc/soc.h"
#include "soc/rtc_cntl_reg.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#warning "secrets.h not found, building with secrets.example.h"
#include "secrets.example.h"
#endif

#define FIRMWARE_VERSION "fridge-cam/0.1.0"

#define PWDN_GPIO_NUM 32
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM 0
#define SIOD_GPIO_NUM 26
#define SIOC_GPIO_NUM 27
#define Y9_GPIO_NUM 35
#define Y8_GPIO_NUM 34
#define Y7_GPIO_NUM 39
#define Y6_GPIO_NUM 36
#define Y5_GPIO_NUM 21
#define Y4_GPIO_NUM 19
#define Y3_GPIO_NUM 18
#define Y2_GPIO_NUM 5
#define VSYNC_GPIO_NUM 25
#define HREF_GPIO_NUM 23
#define PCLK_GPIO_NUM 22

#define FLASH_LED_PIN 4
#define STATUS_LED_PIN 33
#define BUTTON_PIN 13

#define PROBE_EVERY_MS 400
#define OPEN_MIN_BYTES 9000
#define OPEN_RATIO 2.5f
#define DOOR_SETTLE_MS 1200
#define DOOR_MIN_GAP_MS 20000
#define REGISTER_EVERY_MS 600000UL

WebServer server(80);
String deviceId;
bool cameraOk = false;
bool lastPostOk = true;
bool doorOpen = false;
float closedBaseline = 0;
unsigned long lastProbe = 0;
unsigned long lastPush = 0;
unsigned long lastDoorPush = 0;
unsigned long lastRegister = 0;
unsigned long doorOpenedAt = 0;
bool doorPushPending = false;
uint32_t framesPushed = 0;

void statusLed(bool on) { digitalWrite(STATUS_LED_PIN, on ? LOW : HIGH); }

void blinkStatus() {
  static unsigned long cycleStart = 0;
  unsigned long now = millis();
  if (WiFi.status() != WL_CONNECTED) {
    statusLed((now / 100) % 2);
    return;
  }
  int pulses = !cameraOk ? 3 : (!lastPostOk ? 2 : 1);
  unsigned long t = now - cycleStart;
  if (t >= 3000) {
    cycleStart = now;
    t = 0;
  }
  int slot = t / 200;
  statusLed(slot < pulses * 2 && slot % 2 == 0);
}

bool initCamera() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = Y2_GPIO_NUM;
  c.pin_d1 = Y3_GPIO_NUM;
  c.pin_d2 = Y4_GPIO_NUM;
  c.pin_d3 = Y5_GPIO_NUM;
  c.pin_d4 = Y6_GPIO_NUM;
  c.pin_d5 = Y7_GPIO_NUM;
  c.pin_d6 = Y8_GPIO_NUM;
  c.pin_d7 = Y9_GPIO_NUM;
  c.pin_xclk = XCLK_GPIO_NUM;
  c.pin_pclk = PCLK_GPIO_NUM;
  c.pin_vsync = VSYNC_GPIO_NUM;
  c.pin_href = HREF_GPIO_NUM;
  c.pin_sccb_sda = SIOD_GPIO_NUM;
  c.pin_sccb_scl = SIOC_GPIO_NUM;
  c.pin_pwdn = PWDN_GPIO_NUM;
  c.pin_reset = RESET_GPIO_NUM;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  if (psramFound()) {
    c.frame_size = FRAMESIZE_UXGA;
    c.jpeg_quality = 12;
    c.fb_count = 2;
    c.fb_location = CAMERA_FB_IN_PSRAM;
    c.grab_mode = CAMERA_GRAB_LATEST;
  } else {
    c.frame_size = FRAMESIZE_SVGA;
    c.jpeg_quality = 14;
    c.fb_count = 1;
    c.fb_location = CAMERA_FB_IN_DRAM;
    c.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  }
  if (esp_camera_init(&c) != ESP_OK) return false;
  sensor_t *s = esp_camera_sensor_get();
  s->set_framesize(s, FRAMESIZE_SVGA);
  s->set_whitebal(s, 1);
  s->set_exposure_ctrl(s, 1);
  s->set_gain_ctrl(s, 1);
  return true;
}

camera_fb_t *grab(bool fresh) {
  camera_fb_t *fb = esp_camera_fb_get();
  if (fresh && fb) {
    esp_camera_fb_return(fb);
    fb = esp_camera_fb_get();
  }
  return fb;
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
  Serial.printf("wifi %s ip=%s rssi=%d\n", WiFi.status() == WL_CONNECTED ? "up" : "down",
                WiFi.localIP().toString().c_str(), WiFi.RSSI());
}

void addAuth(HTTPClient &http) {
  if (strlen(HOMEOSTAT_KEY) > 0) http.addHeader("X-Homeostat-Key", HOMEOSTAT_KEY);
}

bool registerDevice() {
  HTTPClient http;
  http.begin(String(ENGINE_URL) + "/engine/hardware/register");
  http.addHeader("Content-Type", "application/json");
  addAuth(http);
  String body = String("{\"id\":\"") + deviceId + "\",\"kind\":\"esp32-cam\",\"label\":\"" + DEVICE_LABEL +
                "\",\"firmware\":\"" + FIRMWARE_VERSION + "\",\"ip\":\"" + WiFi.localIP().toString() +
                "\",\"capabilities\":[\"capture\",\"flash\",\"door-trigger\",\"button\"]}";
  int code = http.POST(body);
  http.end();
  Serial.printf("register -> %d\n", code);
  lastRegister = millis();
  return code >= 200 && code < 300;
}

bool pushFrame(const char *trigger) {
  if (!cameraOk || WiFi.status() != WL_CONNECTED) return false;
  bool flash = FLASH_ON_CAPTURE && strcmp(trigger, "interval") != 0;
  if (flash) {
    digitalWrite(FLASH_LED_PIN, HIGH);
    delay(150);
  }
  camera_fb_t *fb = grab(true);
  if (flash) digitalWrite(FLASH_LED_PIN, LOW);
  if (!fb) return false;
  HTTPClient http;
  http.begin(String(ENGINE_URL) + "/engine/hardware/camera/frame");
  http.addHeader("Content-Type", "image/jpeg");
  http.addHeader("X-Device-Id", deviceId);
  http.addHeader("X-Trigger", trigger);
  addAuth(http);
  int code = http.POST(fb->buf, fb->len);
  Serial.printf("push %s %u bytes -> %d\n", trigger, (unsigned)fb->len, code);
  esp_camera_fb_return(fb);
  http.end();
  lastPostOk = code >= 200 && code < 300;
  if (code == 404 || code == 409) registerDevice();
  if (lastPostOk) framesPushed++;
  lastPush = millis();
  return lastPostOk;
}

void handleCapture() {
  camera_fb_t *fb = grab(true);
  if (!fb) {
    server.send(503, "text/plain", "capture failed");
    return;
  }
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.setContentLength(fb->len);
  server.send(200, "image/jpeg", "");
  server.client().write(fb->buf, fb->len);
  esp_camera_fb_return(fb);
}

void handleFlash() {
  bool on = server.arg("on") == "1";
  digitalWrite(FLASH_LED_PIN, on ? HIGH : LOW);
  server.send(200, "application/json", on ? "{\"flash\":true}" : "{\"flash\":false}");
}

void handlePush() {
  bool ok = pushFrame("manual");
  server.send(ok ? 200 : 502, "application/json", ok ? "{\"ok\":true}" : "{\"ok\":false}");
}

void handleStatus() {
  String s = String("{\"id\":\"") + deviceId + "\",\"firmware\":\"" + FIRMWARE_VERSION +
             "\",\"camera\":" + (cameraOk ? "true" : "false") + ",\"doorOpen\":" + (doorOpen ? "true" : "false") +
             ",\"baseline\":" + String(closedBaseline, 0) + ",\"pushed\":" + framesPushed +
             ",\"rssi\":" + WiFi.RSSI() + ",\"uptimeS\":" + (millis() / 1000) + "}";
  server.send(200, "application/json", s);
}

void probeDoor() {
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) return;
  float size = fb->len;
  esp_camera_fb_return(fb);
  if (closedBaseline <= 0) closedBaseline = size;
  float threshold = max((float)OPEN_MIN_BYTES, closedBaseline * OPEN_RATIO);
  if (!doorOpen && size > threshold) {
    doorOpen = true;
    doorOpenedAt = millis();
    doorPushPending = millis() - lastDoorPush > DOOR_MIN_GAP_MS;
    Serial.printf("door open (%.0f > %.0f)\n", size, threshold);
  } else if (doorOpen && size < threshold * 0.7f) {
    doorOpen = false;
    Serial.println("door closed");
  }
  if (!doorOpen) closedBaseline = closedBaseline * 0.95f + size * 0.05f;
}

void setup() {
  WRITE_PERI_REG(RTC_CNTL_BROWN_OUT_REG, 0);
  Serial.begin(115200);
  pinMode(FLASH_LED_PIN, OUTPUT);
  digitalWrite(FLASH_LED_PIN, LOW);
  pinMode(STATUS_LED_PIN, OUTPUT);
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  uint8_t mac[6];
  WiFi.macAddress(mac);
  char id[20];
  snprintf(id, sizeof(id), "cam-%02x%02x%02x", mac[3], mac[4], mac[5]);
  deviceId = id;
  Serial.printf("\n%s %s psram=%d\n", FIRMWARE_VERSION, id, psramFound());
  cameraOk = initCamera();
  if (!cameraOk) Serial.println("camera init failed");
  connectWifi();
  server.on("/", handleStatus);
  server.on("/status", handleStatus);
  server.on("/capture", handleCapture);
  server.on("/flash", handleFlash);
  server.on("/push", handlePush);
  server.begin();
  if (WiFi.status() == WL_CONNECTED) {
    lastPostOk = registerDevice();
    pushFrame("boot");
  }
}

void loop() {
  server.handleClient();
  blinkStatus();
  unsigned long now = millis();
  if (WiFi.status() != WL_CONNECTED) {
    connectWifi();
    if (WiFi.status() == WL_CONNECTED) registerDevice();
    return;
  }
  if (!cameraOk) {
    if (now > 30000) ESP.restart();
    return;
  }
  if (now - lastRegister > REGISTER_EVERY_MS) registerDevice();
  if (digitalRead(BUTTON_PIN) == LOW) {
    delay(30);
    if (digitalRead(BUTTON_PIN) == LOW) {
      pushFrame("button");
      while (digitalRead(BUTTON_PIN) == LOW) delay(10);
    }
  }
  if (now - lastProbe > PROBE_EVERY_MS) {
    lastProbe = now;
    probeDoor();
  }
  if (doorPushPending && now - doorOpenedAt > DOOR_SETTLE_MS) {
    doorPushPending = false;
    lastDoorPush = now;
    pushFrame("door");
  }
  if (PUSH_INTERVAL_S > 0 && now - lastPush > (unsigned long)PUSH_INTERVAL_S * 1000UL) pushFrame("interval");
}
