// StellAI arm firmware: a hobby servo arm that Stella can drive (docs/devices.md).
//
// Boards: ESP32 (USB and Wi-Fi) or an Arduino Uno/Nano/Mega (USB only).
// Servos: straight on the board's pins, or on a PCA9685 16-channel servo board (set USE_PCA9685 below).
// Libraries (Arduino IDE → Library Manager): ArduinoJson (v7), and ESP32Servo on an ESP32, or
// "Adafruit PWM Servo Driver Library" with a PCA9685.
//
// Plug it into the StellAI server by USB and it's found on its own (Settings → Hardware shows it). Over Wi-Fi, fill
// in WIFI_SSID / WIFI_PASSWORD, and add the address it prints (port 7777) in Settings → Hardware → Add by address.
//
// Safety: every joint stays within MIN/MAX below (StellAI can narrow them further, never widen them). Moves are
// smooth at a capped speed. It stops on its own if StellAI goes quiet for 3 seconds while moving, and when the
// optional STOP button is pressed; after a stop it holds still until a person releases it in StellAI.

#include <ArduinoJson.h>

// ------------------------------------------------------------------------------------------------ your arm
#define ARM_NAME "Desk arm"

// 0 = servos on the board's pins, 1 = servos on a PCA9685 board (I2C: SDA/SCL)
#define USE_PCA9685 0

struct Joint {
  const char* name;
  int pin;            // board pin, or PCA9685 channel (0-15)
  float minDeg;       // the joint's limits, in degrees as StellAI sees them
  float maxDeg;
  float homeDeg;      // where it rests
  float maxSpeed;     // degrees per second at 100 %
  float servoAtZero;  // the servo's angle when the joint is at 0°
  bool inverted;      // the servo turns the other way
};

// Edit these for your arm. Start with small limits, check each joint, then widen them.
Joint JOINTS[] = {
  // name        pin  min   max   home  speed  servo@0  inverted
  {"base",       13,  -90,  90,   0,    90,    90,      false},
  {"shoulder",   12,   0,   150,  90,   60,    0,       false},
  {"elbow",      14,   0,   150,  90,   60,    0,       true},
  {"wrist",      27,  -90,  90,   0,    120,   90,      false},
};
const int JOINT_COUNT = sizeof(JOINTS) / sizeof(JOINTS[0]);

// The gripper (set GRIPPER_PIN to -1 if there's none). 0 % = closed, 100 % = open.
#define GRIPPER_PIN 26
#define GRIPPER_OPEN_DEG 90     // the servo's angle when fully open
#define GRIPPER_CLOSED_DEG 20   // ... and closed. Don't go further than closes on nothing: it would strain the servo.

#define SERVO_RANGE_DEG 180     // 180 for most hobby servos, 270 for some
#define SERVO_MIN_US 500        // pulse widths of your servos
#define SERVO_MAX_US 2500

// An optional STOP button between this pin and GND (-1 for none). Pressing it stops the arm.
#define STOP_BUTTON_PIN -1

// Wi-Fi (ESP32 only). Leave the SSID empty for USB only.
#define WIFI_SSID ""
#define WIFI_PASSWORD ""
#define TCP_PORT 7777

#define WATCHDOG_MS 3000        // stop when StellAI has been quiet this long while moving
// ------------------------------------------------------------------------------------------------ the rest

#if defined(ESP32)
  #include <WiFi.h>
  #if !USE_PCA9685
    #include <ESP32Servo.h>
  #endif
#elif !USE_PCA9685
  #include <Servo.h>
#endif
#if USE_PCA9685
  #include <Wire.h>
  #include <Adafruit_PWMServoDriver.h>
  Adafruit_PWMServoDriver pca = Adafruit_PWMServoDriver();
#else
  Servo servos[8];
  Servo gripperServo;
#endif

float pos[8], target[8], speedNow[8];
float gripPos = 100, gripTarget = 100;
bool stopped = false;
unsigned long lastHeard = 0, lastStep = 0;
long waitingId[8];
int waitingCount = 0;
String lineSerial, lineNet;

#if defined(ESP32)
WiFiServer server(TCP_PORT);
WiFiClient client;
#endif

float clampf(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }

void writeServo(int index, int pin, float servoDeg) {
  servoDeg = clampf(servoDeg, 0, SERVO_RANGE_DEG);
  int us = SERVO_MIN_US + (int)((SERVO_MAX_US - SERVO_MIN_US) * servoDeg / SERVO_RANGE_DEG);
#if USE_PCA9685
  pca.writeMicroseconds(pin, us);
#else
  if (index >= 0) servos[index].writeMicroseconds(us); else gripperServo.writeMicroseconds(us);
#endif
}

void applyJoint(int i) {
  const Joint& j = JOINTS[i];
  writeServo(i, j.pin, j.servoAtZero + (j.inverted ? -pos[i] : pos[i]));
}

void applyGripper() {
  if (GRIPPER_PIN < 0) return;
  writeServo(-1, GRIPPER_PIN, GRIPPER_CLOSED_DEG + (GRIPPER_OPEN_DEG - GRIPPER_CLOSED_DEG) * gripPos / 100.0);
}

String deviceId() {
#if defined(ESP32)
  uint64_t mac = ESP.getEfuseMac();
  char buf[24];
  snprintf(buf, sizeof(buf), "arm-%04x%08x", (uint16_t)(mac >> 32), (uint32_t)mac);
  return String(buf);
#else
  return String("arm-") + ARM_NAME;
#endif
}

// ---- sending
void sendTo(Stream* out, JsonDocument& doc) {
  if (!out) return;
  serializeJson(doc, *out);
  out->print('\n');
}

void sendAll(JsonDocument& doc) {
  sendTo(&Serial, doc);
#if defined(ESP32)
  if (client && client.connected()) sendTo(&client, doc);
#endif
}

void fillHello(JsonObject h) {
  h["protocol"] = 1;
  h["id"] = deviceId();
  h["name"] = ARM_NAME;
  h["kind"] = "arm";
  h["firmware"] = "stellai-arm 1.0";
  JsonArray js = h["joints"].to<JsonArray>();
  for (int i = 0; i < JOINT_COUNT; i++) {
    JsonObject j = js.add<JsonObject>();
    j["name"] = JOINTS[i].name;
    j["min"] = JOINTS[i].minDeg;
    j["max"] = JOINTS[i].maxDeg;
    j["home"] = JOINTS[i].homeDeg;
    j["max_speed"] = JOINTS[i].maxSpeed;
    j["unit"] = "deg";
  }
  if (GRIPPER_PIN >= 0) {
    JsonObject g = h["gripper"].to<JsonObject>();
    g["min"] = 0; g["max"] = 100; g["unit"] = "%"; g["open"] = 100; g["closed"] = 0;
  }
  JsonArray acts = h["actions"].to<JsonArray>();
  JsonObject led = acts.add<JsonObject>();
  led["name"] = "led";
  led["description"] = "the board's light";
  led["params"]["on"] = "boolean";
}

void fillState(JsonObject s) {
  JsonObject js = s["joints"].to<JsonObject>();
  bool moving = false;
  for (int i = 0; i < JOINT_COUNT; i++) {
    js[JOINTS[i].name] = round(pos[i] * 10) / 10.0;
    if (fabs(target[i] - pos[i]) > 0.05) moving = true;
  }
  if (GRIPPER_PIN >= 0) s["gripper"] = round(gripPos);
  if (fabs(gripTarget - gripPos) > 0.05) moving = true;
  s["moving"] = moving;
  s["stopped"] = stopped;
}

void reply(Stream* out, long id, bool ok, const char* error = nullptr) {
  JsonDocument d;
  d["id"] = id;
  d["ok"] = ok;
  if (error) d["error"] = error;
  sendTo(out, d);
}

void stopNow(const char* why) {
  for (int i = 0; i < JOINT_COUNT; i++) target[i] = pos[i];
  gripTarget = gripPos;
  stopped = true;
  waitingCount = 0;
  JsonDocument d;
  d["event"] = "stopped";
  d["why"] = why;
  sendAll(d);
}

bool isMoving() {
  for (int i = 0; i < JOINT_COUNT; i++) if (fabs(target[i] - pos[i]) > 0.05) return true;
  return fabs(gripTarget - gripPos) > 0.05;
}

// ---- commands
void handle(Stream* out, const String& line) {
  JsonDocument doc;
  if (deserializeJson(doc, line)) return;
  lastHeard = millis();
  const char* cmd = doc["cmd"] | "";
  long id = doc["id"] | 0L;
  if (!strcmp(cmd, "ping")) return;
  if (!strcmp(cmd, "hello")) {
    JsonDocument d;
    d["id"] = id; d["ok"] = true;
    fillHello(d["hello"].to<JsonObject>());
    sendTo(out, d);
  } else if (!strcmp(cmd, "state")) {
    JsonDocument d;
    d["id"] = id; d["ok"] = true;
    fillState(d["state"].to<JsonObject>());
    sendTo(out, d);
  } else if (!strcmp(cmd, "move") || !strcmp(cmd, "home")) {
    if (stopped) { reply(out, id, false, "stopped"); return; }
    float pct = clampf(doc["speed"] | 50.0f, 1, 100);
    for (int i = 0; i < JOINT_COUNT; i++) {
      bool set = false;
      float v = 0;
      if (!strcmp(cmd, "home")) { v = JOINTS[i].homeDeg; set = true; }
      else if (doc["joints"][JOINTS[i].name].is<float>()) { v = doc["joints"][JOINTS[i].name].as<float>(); set = true; }
      if (set) {
        target[i] = clampf(v, JOINTS[i].minDeg, JOINTS[i].maxDeg);
        speedNow[i] = JOINTS[i].maxSpeed * pct / 100.0;
      }
    }
    reply(out, id, true);
    if (waitingCount < 8) waitingId[waitingCount++] = id;
  } else if (!strcmp(cmd, "grip")) {
    if (stopped) { reply(out, id, false, "stopped"); return; }
    if (GRIPPER_PIN < 0) { reply(out, id, false, "no gripper"); return; }
    gripTarget = clampf(doc["value"] | 100.0f, 0, 100);
    reply(out, id, true);
    if (waitingCount < 8) waitingId[waitingCount++] = id;
  } else if (!strcmp(cmd, "stop")) {
    stopNow("asked");
    if (id) reply(out, id, true);
  } else if (!strcmp(cmd, "release")) {
    stopped = false;
    if (id) reply(out, id, true);
  } else if (!strcmp(cmd, "action")) {
    const char* name = doc["name"] | "";
    if (!strcmp(name, "led")) {
#ifdef LED_BUILTIN
      pinMode(LED_BUILTIN, OUTPUT);
      digitalWrite(LED_BUILTIN, (doc["params"]["on"] | false) ? HIGH : LOW);
#endif
      reply(out, id, true);
    } else {
      reply(out, id, false, "unknown action");
    }
  } else {
    reply(out, id, false, "unknown command");
  }
}

void readLines(Stream& in, String& buf, Stream* out) {
  while (in.available()) {
    char c = in.read();
    if (c == '\n') { if (buf.length()) handle(out, buf); buf = ""; }
    else if (c != '\r' && buf.length() < 1024) buf += c;
  }
}

// ---- setup and the motion loop
void setup() {
  Serial.begin(115200);
#if USE_PCA9685
  Wire.begin();
  pca.begin();
  pca.setPWMFreq(50);
#endif
  for (int i = 0; i < JOINT_COUNT && i < 8; i++) {
    pos[i] = target[i] = JOINTS[i].homeDeg;
    speedNow[i] = JOINTS[i].maxSpeed * 0.3;
#if !USE_PCA9685
    servos[i].attach(JOINTS[i].pin, SERVO_MIN_US, SERVO_MAX_US);
#endif
    applyJoint(i);
  }
#if !USE_PCA9685
  if (GRIPPER_PIN >= 0) gripperServo.attach(GRIPPER_PIN, SERVO_MIN_US, SERVO_MAX_US);
#endif
  applyGripper();
  if (STOP_BUTTON_PIN >= 0) pinMode(STOP_BUTTON_PIN, INPUT_PULLUP);
#if defined(ESP32)
  if (strlen(WIFI_SSID)) {
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(250);
    if (WiFi.status() == WL_CONNECTED) {
      server.begin();
      JsonDocument d;
      d["event"] = "log";
      d["text"] = String("Wi-Fi: ") + WiFi.localIP().toString() + ":" + TCP_PORT;
      sendTo(&Serial, d);
    }
  }
#endif
  JsonDocument d;
  fillHello(d["hello"].to<JsonObject>());
  sendTo(&Serial, d);
  lastStep = millis();
}

void loop() {
  readLines(Serial, lineSerial, &Serial);
#if defined(ESP32)
  if (strlen(WIFI_SSID)) {
    if (!client || !client.connected()) {
      WiFiClient c = server.available();
      if (c) { client = c; lineNet = ""; JsonDocument d; fillHello(d["hello"].to<JsonObject>()); sendTo(&client, d); }
    }
    if (client && client.connected()) readLines(client, lineNet, &client);
  }
#endif
  if (STOP_BUTTON_PIN >= 0 && digitalRead(STOP_BUTTON_PIN) == LOW && !stopped) stopNow("button");
  unsigned long now = millis();
  if (isMoving() && now - lastHeard > WATCHDOG_MS) stopNow("watchdog");
  if (now - lastStep >= 20) {                  // 50 steps a second
    float dt = (now - lastStep) / 1000.0;
    lastStep = now;
    for (int i = 0; i < JOINT_COUNT; i++) {
      float d = target[i] - pos[i];
      if (fabs(d) > 0.01) {
        float step = speedNow[i] * dt;
        pos[i] += clampf(d, -step, step);
        applyJoint(i);
      }
    }
    float gd = gripTarget - gripPos;
    if (fabs(gd) > 0.01) { gripPos += clampf(gd, -150 * dt, 150 * dt); applyGripper(); }
    if (waitingCount && !isMoving()) {
      for (int k = 0; k < waitingCount; k++) {
        JsonDocument d;
        d["event"] = "done";
        d["id"] = waitingId[k];
        sendAll(d);
      }
      waitingCount = 0;
    }
  }
}
