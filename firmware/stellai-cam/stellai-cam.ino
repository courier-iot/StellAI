// StellAI camera firmware (0.52): an ESP32 camera Stella can look through, aim, and hear motion from.
//
// Boards: the AI-Thinker ESP32-CAM, or the Seeed XIAO ESP32-S3 Sense. Pick one below.
// Libraries (Library Manager): ArduinoJson (v7), ESP32Servo (only for pan/tilt).
// Board in arduino-cli / Stella's firmware tool: esp32-cam, or xiao-s3.
//
// It speaks the StellAI device protocol (docs/devices.md), the same as the arm: JSON lines over Wi-Fi (TCP port 7777)
// or USB serial (115200). Stella's server finds it in Settings → Hardware → Add by address (the board prints its
// address on the serial monitor when it joins Wi-Fi).
//   hello      -> what it is: a camera, its picture size, pan/tilt joints if fitted, its light, its motion sensor
//   snapshot   -> one JPEG picture, as base64 in the answer (the privacy LED lights while it's taken)
//   move       -> pan/tilt to angles, within the limits below, at a capped speed
//   action     -> light (on/off), flash (on/off, ESP32-CAM's bright LED)
//   stop/release/ping/state -> as for the arm; with no ping for 3 s the servos stop where they are
// It tells the server by itself: {"event":"motion"} when the motion sensor (a PIR module) sees movement.
//
// Privacy: there is no web page or video stream. A picture is only taken when the StellAI server asks for one, and
// the LED (PRIVACY_LED) is on while it does.

#include <Arduino.h>
#include <WiFi.h>
#include <ArduinoJson.h>
#include "esp_camera.h"

// ---------------------------------------------------------------- your settings
#define BOARD_ESP32_CAM            // or: #define BOARD_XIAO_S3_SENSE
const char* WIFI_NAME = "your-wifi";
const char* WIFI_PASSWORD = "your-password";
const char* CAMERA_NAME = "Workshop camera";
const char* CAMERA_ID = "workshop-cam";   // unique per camera

#define PAN_PIN -1        // a servo for turning left/right, or -1 for none (ESP32-CAM: 12 or 13; XIAO: 1 or 2)
#define TILT_PIN -1       // a servo for up/down, or -1
#define PIR_PIN -1        // a PIR motion sensor's output, or -1 (ESP32-CAM: 13 or 14 or 15; XIAO: 3 or 4)
#define IR_LED_PIN -1     // an IR light for the dark, or -1
const int PAN_MIN = -80, PAN_MAX = 80;    // degrees from straight ahead
const int TILT_MIN = -40, TILT_MAX = 50;
const int MAX_SPEED = 90;                 // degrees per second

// ---------------------------------------------------------------- board pins
#if defined(BOARD_ESP32_CAM)
#define PWDN 32
#define RESET -1
#define XCLK 0
#define SIOD 26
#define SIOC 27
#define Y9 35
#define Y8 34
#define Y7 39
#define Y6 36
#define Y5 21
#define Y4 19
#define Y3 18
#define Y2 5
#define VSYNC 25
#define HREF 23
#define PCLK 22
#define PRIVACY_LED 33     // the small red LED (on when LOW)
#define LED_ON LOW
#define FLASH_LED 4
#elif defined(BOARD_XIAO_S3_SENSE)
#define PWDN -1
#define RESET -1
#define XCLK 10
#define SIOD 40
#define SIOC 39
#define Y9 48
#define Y8 11
#define Y7 12
#define Y6 14
#define Y5 16
#define Y4 18
#define Y3 17
#define Y2 15
#define VSYNC 38
#define HREF 47
#define PCLK 13
#define PRIVACY_LED 21     // the orange user LED (on when LOW)
#define LED_ON LOW
#define FLASH_LED -1
#else
#error "Pick a board at the top: BOARD_ESP32_CAM or BOARD_XIAO_S3_SENSE"
#endif

#if PAN_PIN >= 0 || TILT_PIN >= 0
#include <ESP32Servo.h>
Servo panServo, tiltServo;
#endif

WiFiServer server(7777);
WiFiClient client;
String serialLine, netLine;
float panAt = 0, tiltAt = 0, panGoal = 0, tiltGoal = 0;
float speedNow = MAX_SPEED / 2.0;
bool stopped = false, moving = false, lightOn = false, flashOn = false;
unsigned long lastPing = 0, lastStep = 0, lastMotion = 0;
volatile bool motionSeen = false;

void IRAM_ATTR onMotion() { motionSeen = true; }

// ---------------------------------------------------------------- sending
void sendLine(Print& out, JsonDocument& doc) {
  serializeJson(doc, out);
  out.print('\n');
}

void sendBoth(JsonDocument& doc) {
  sendLine(Serial, doc);
  if (client && client.connected()) sendLine(client, doc);
}

static const char B64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

void writeBase64(Print& out, const uint8_t* data, size_t len) {
  char chunk[512];
  size_t n = 0;
  for (size_t i = 0; i < len; i += 3) {
    uint32_t v = data[i] << 16;
    if (i + 1 < len) v |= data[i + 1] << 8;
    if (i + 2 < len) v |= data[i + 2];
    chunk[n++] = B64[(v >> 18) & 63];
    chunk[n++] = B64[(v >> 12) & 63];
    chunk[n++] = i + 1 < len ? B64[(v >> 6) & 63] : '=';
    chunk[n++] = i + 2 < len ? B64[v & 63] : '=';
    if (n >= sizeof(chunk) - 4) { out.write((const uint8_t*)chunk, n); n = 0; }
  }
  if (n) out.write((const uint8_t*)chunk, n);
}

// ---------------------------------------------------------------- what it is
void hello(Print& out, int id) {
  JsonDocument doc;
  if (id >= 0) { doc["id"] = id; doc["ok"] = true; }
  JsonObject h = doc["hello"].to<JsonObject>();
  h["protocol"] = 1;
  h["id"] = CAMERA_ID;
  h["name"] = CAMERA_NAME;
  h["kind"] = "camera";
  h["firmware"] = "stellai-cam 1.0";
  JsonObject cam = h["camera"].to<JsonObject>();
  sensor_t* s = esp_camera_sensor_get();
  cam["width"] = s ? resolution[s->status.framesize].width : 0;
  cam["height"] = s ? resolution[s->status.framesize].height : 0;
  cam["night"] = IR_LED_PIN >= 0;
  cam["motion"] = PIR_PIN >= 0;
  JsonArray joints = h["joints"].to<JsonArray>();
  if (PAN_PIN >= 0) {
    JsonObject j = joints.add<JsonObject>();
    j["name"] = "pan"; j["min"] = PAN_MIN; j["max"] = PAN_MAX; j["home"] = 0; j["max_speed"] = MAX_SPEED;
    j["description"] = "turns left (negative) and right";
  }
  if (TILT_PIN >= 0) {
    JsonObject j = joints.add<JsonObject>();
    j["name"] = "tilt"; j["min"] = TILT_MIN; j["max"] = TILT_MAX; j["home"] = 0; j["max_speed"] = MAX_SPEED;
    j["description"] = "looks down (negative) and up";
  }
  JsonArray actions = h["actions"].to<JsonArray>();
  JsonObject a = actions.add<JsonObject>();
  a["name"] = "light"; a["description"] = "the status light"; a["params"]["on"] = "boolean";
  if (FLASH_LED >= 0 || IR_LED_PIN >= 0) {
    JsonObject f = actions.add<JsonObject>();
    f["name"] = "flash"; f["description"] = IR_LED_PIN >= 0 ? "the IR light, for the dark" : "the bright white LED";
    f["params"]["on"] = "boolean";
  }
  JsonArray sensors = h["sensors"].to<JsonArray>();
  if (PIR_PIN >= 0) { JsonObject m = sensors.add<JsonObject>(); m["name"] = "motion"; m["unit"] = ""; }
  sendLine(out, doc);
}

void state(Print& out, int id) {
  JsonDocument doc;
  doc["id"] = id; doc["ok"] = true;
  JsonObject st = doc["state"].to<JsonObject>();
  JsonObject j = st["joints"].to<JsonObject>();
  if (PAN_PIN >= 0) j["pan"] = panAt;
  if (TILT_PIN >= 0) j["tilt"] = tiltAt;
  st["moving"] = moving; st["stopped"] = stopped;
  JsonObject sen = st["sensors"].to<JsonObject>();
  if (PIR_PIN >= 0) sen["motion"] = (bool)digitalRead(PIR_PIN);
  sendLine(out, doc);
}

// ---------------------------------------------------------------- a picture
void snapshot(Print& out, int id) {
  digitalWrite(PRIVACY_LED, LED_ON);
  camera_fb_t* fb = esp_camera_fb_get();          // the newest frame (CAMERA_GRAB_LATEST)
  if (fb) { esp_camera_fb_return(fb); fb = esp_camera_fb_get(); }   // drop a stale one
  if (!fb) {
    digitalWrite(PRIVACY_LED, !LED_ON);
    JsonDocument doc;
    doc["id"] = id; doc["ok"] = false; doc["error"] = "the camera didn't give a picture";
    sendLine(out, doc);
    return;
  }
  out.print("{\"id\":"); out.print(id); out.print(",\"ok\":true,\"width\":"); out.print(fb->width);
  out.print(",\"height\":"); out.print(fb->height); out.print(",\"jpeg\":\"");
  writeBase64(out, fb->buf, fb->len);
  out.print("\"}\n");
  esp_camera_fb_return(fb);
  digitalWrite(PRIVACY_LED, !LED_ON);
}

// ---------------------------------------------------------------- pan and tilt
int toServo(float deg) { return constrain(90 + (int)deg, 0, 180); }

void stepServos() {
  unsigned long now = millis();
  float dt = (now - lastStep) / 1000.0;
  lastStep = now;
  if (stopped || !moving) return;
  float stepMax = speedNow * dt;
  panAt += constrain(panGoal - panAt, -stepMax, stepMax);
  tiltAt += constrain(tiltGoal - tiltAt, -stepMax, stepMax);
#if PAN_PIN >= 0
  panServo.write(toServo(panAt));
#endif
#if TILT_PIN >= 0
  tiltServo.write(toServo(tiltAt));
#endif
  if (fabs(panGoal - panAt) < 0.5 && fabs(tiltGoal - tiltAt) < 0.5) {
    moving = false;
    JsonDocument doc;
    doc["event"] = "done"; doc["id"] = -1;
    sendBoth(doc);
  }
}

// ---------------------------------------------------------------- commands
void answer(Print& out, int id, bool ok, const char* error = nullptr) {
  JsonDocument doc;
  doc["id"] = id; doc["ok"] = ok;
  if (error) doc["error"] = error;
  sendLine(out, doc);
}

void handle(Print& out, const String& line) {
  JsonDocument msg;
  if (deserializeJson(msg, line)) return;
  int id = msg["id"] | 0;
  String cmd = msg["cmd"] | "";
  lastPing = millis();
  if (cmd == "hello") hello(out, id);
  else if (cmd == "ping") answer(out, id, true);
  else if (cmd == "state") state(out, id);
  else if (cmd == "snapshot") snapshot(out, id);
  else if (cmd == "stop") { stopped = true; moving = false; answer(out, id, true); }
  else if (cmd == "release") { stopped = false; answer(out, id, true); }
  else if (cmd == "home" || cmd == "move") {
    if (stopped) { answer(out, id, false, "stopped: a person has to release it"); return; }
    if (PAN_PIN < 0 && TILT_PIN < 0) { answer(out, id, false, "this camera has no pan/tilt"); return; }
    float pan = cmd == "home" ? 0 : (msg["joints"]["pan"] | panGoal);
    float tilt = cmd == "home" ? 0 : (msg["joints"]["tilt"] | tiltGoal);
    panGoal = constrain(pan, PAN_MIN, PAN_MAX);
    tiltGoal = constrain(tilt, TILT_MIN, TILT_MAX);
    float pct = msg["speed"] | 50.0;
    speedNow = MAX_SPEED * constrain(pct, 1.0f, 100.0f) / 100.0;
    moving = true;
    answer(out, id, true);
  } else if (cmd == "action") {
    String name = msg["name"] | "";
    bool on = msg["params"]["on"] | true;
    if (name == "light") { lightOn = on; digitalWrite(PRIVACY_LED, on ? LED_ON : !LED_ON); answer(out, id, true); }
    else if (name == "flash") {
      flashOn = on;
      if (FLASH_LED >= 0) digitalWrite(FLASH_LED, on ? HIGH : LOW);
      if (IR_LED_PIN >= 0) digitalWrite(IR_LED_PIN, on ? HIGH : LOW);
      answer(out, id, true);
    } else answer(out, id, false, "unknown action");
  } else answer(out, id, false, "unknown command");
}

// ---------------------------------------------------------------- start
bool startCamera() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = Y2; c.pin_d1 = Y3; c.pin_d2 = Y4; c.pin_d3 = Y5; c.pin_d4 = Y6; c.pin_d5 = Y7; c.pin_d6 = Y8; c.pin_d7 = Y9;
  c.pin_xclk = XCLK; c.pin_pclk = PCLK; c.pin_vsync = VSYNC; c.pin_href = HREF;
  c.pin_sccb_sda = SIOD; c.pin_sccb_scl = SIOC; c.pin_pwdn = PWDN; c.pin_reset = RESET;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.grab_mode = CAMERA_GRAB_LATEST;
  if (psramFound()) {
    c.frame_size = FRAMESIZE_SVGA;      // 800x600: plenty for Stella to see, small to send
    c.jpeg_quality = 12;
    c.fb_count = 2;
    c.fb_location = CAMERA_FB_IN_PSRAM;
  } else {
    c.frame_size = FRAMESIZE_VGA;
    c.jpeg_quality = 14;
    c.fb_count = 1;
    c.fb_location = CAMERA_FB_IN_DRAM;
  }
  return esp_camera_init(&c) == ESP_OK;
}

void setup() {
  Serial.begin(115200);
  pinMode(PRIVACY_LED, OUTPUT);
  digitalWrite(PRIVACY_LED, !LED_ON);
  if (FLASH_LED >= 0) { pinMode(FLASH_LED, OUTPUT); digitalWrite(FLASH_LED, LOW); }
  if (IR_LED_PIN >= 0) { pinMode(IR_LED_PIN, OUTPUT); digitalWrite(IR_LED_PIN, LOW); }
  if (!startCamera()) Serial.println("{\"event\":\"log\",\"text\":\"camera didn't start: check the board setting and the ribbon cable\"}");
#if PAN_PIN >= 0 || TILT_PIN >= 0
  ESP32PWM::allocateTimer(1);           // timer 0 is the camera's clock
  ESP32PWM::allocateTimer(2);
#endif
#if PAN_PIN >= 0
  panServo.setPeriodHertz(50); panServo.attach(PAN_PIN, 500, 2400); panServo.write(toServo(0));
#endif
#if TILT_PIN >= 0
  tiltServo.setPeriodHertz(50); tiltServo.attach(TILT_PIN, 500, 2400); tiltServo.write(toServo(0));
#endif
  if (PIR_PIN >= 0) { pinMode(PIR_PIN, INPUT); attachInterrupt(digitalPinToInterrupt(PIR_PIN), onMotion, RISING); }
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(WIFI_NAME, WIFI_PASSWORD);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(250);
  if (WiFi.status() == WL_CONNECTED) {
    server.begin();
    server.setNoDelay(true);
    Serial.print("{\"event\":\"log\",\"text\":\"on Wi-Fi: add ");
    Serial.print(WiFi.localIP());
    Serial.println(":7777 in Settings → Hardware\"}");
  }
  hello(Serial, -1);
  lastStep = millis();
}

// ---------------------------------------------------------------- loop
void readFrom(Stream& in, String& buf, Print& out) {
  while (in.available()) {
    char ch = in.read();
    if (ch == '\n') { handle(out, buf); buf = ""; }
    else if (buf.length() < 2000) buf += ch;
  }
}

void loop() {
  if (server.hasClient()) {
    WiFiClient c = server.available();
    if (client && client.connected()) client.stop();   // one StellAI server at a time
    client = c;
    client.setNoDelay(true);
    netLine = "";
    hello(client, -1);
  }
  readFrom(Serial, serialLine, Serial);
  if (client && client.connected()) readFrom(client, netLine, client);
  // watchdog: a moving camera stops when the server goes quiet
  if (moving && millis() - lastPing > 3000) {
    moving = false;
    JsonDocument doc;
    doc["event"] = "stopped"; doc["why"] = "no ping for 3 s";
    sendBoth(doc);
  }
  if (motionSeen) {
    motionSeen = false;
    if (millis() - lastMotion > 5000) {             // at most one motion message every 5 seconds
      lastMotion = millis();
      JsonDocument doc;
      doc["event"] = "motion";
      sendBoth(doc);
    }
  }
  stepServos();
  delay(10);
}
