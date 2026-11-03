/*
 * TerraTrack UNO R4 + MPU6050 + SIM7600G-H firmware
 *
 * Libraries (Arduino Library Manager):
 *   - Adafruit MPU6050
 *   - Adafruit Unified Sensor
 *   - EEPROM (bundled with UNO R4 core)
 *
 * The modem is the only network interface used by this sketch. Verify the
 * exact SIM7600 carrier board manual before wiring or powering it: carrier
 * boards differ in UART voltage levels, power keys, USB/UART selection, and
 * available GNSS/HTTP commands.
 */

#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <EEPROM.h>
#include <Wire.h>

// =========================== SINGLE CONFIGURATION ===========================
// Change only these values before uploading the sketch.
const char API_BASE_URL[] = "https://YOUR-CLOUD-DOMAIN";
const char DEVICE_ID[] = "TT_DEVICE_001";
const char DEVICE_API_KEY[] = "ttk_REPLACE_WITH_DEVICE_KEY";
const char APN[] = "YOUR_SIM_APN";
const char FIRMWARE_VERSION[] = "1.0.0";

// ============================ SENSOR SETTINGS ===============================
const uint32_t MODEM_BAUD = 115200;
const uint16_t SAMPLE_HZ = 50;
const uint16_t CALIBRATION_SAMPLES = 200;
const float VIBRATION_THRESHOLD_MPS2 = 2.5f;
const float SUDDEN_CHANGE_THRESHOLD_MPS2 = 0.75f;
const uint32_t EVENT_COOLDOWN_MS = 30000UL;
const uint32_t GPS_WAIT_MS = 180000UL;
const uint32_t NETWORK_CHECK_MS = 30000UL;
const uint32_t UPLOAD_INTERVAL_MS = 10000UL;
const uint32_t HEARTBEAT_INTERVAL_MS = 60000UL;
const uint8_t MAX_PENDING_GPS_EVENTS = 4;

// UNO R4 UART pins: D0 is RX1 (connect modem TX), D1 is TX1 (connect modem RX).
// The I2C pins are A4/SDA and A5/SCL.
HardwareSerial &MODEM = Serial1;
Adafruit_MPU6050 mpu;

struct GpsFix {
  bool valid = false;
  float latitude = 0;
  float longitude = 0;
  float accuracy = 0;
  uint8_t satellites = 0;
  char timestamp[25] = "";
};

struct TelemetryEvent {
  char eventId[64];
  float latitude;
  float longitude;
  float gpsAccuracy;
  float accelerationX;
  float accelerationY;
  float accelerationZ;
  float gyroscopeX;
  float gyroscopeY;
  float gyroscopeZ;
  float vibrationMagnitude;
  char timestamp[25];
  bool gpsValid;
};

struct PendingEvent {
  bool active;
  uint32_t createdAt;
  TelemetryEvent event;
};

struct BufferHeader {
  uint32_t magic;
  uint16_t head;
  uint16_t count;
};

const uint32_t BUFFER_MAGIC = 0x54544231UL; // TTB1
const uint16_t BUFFER_CAPACITY = 16;
const int EEPROM_HEADER_ADDRESS = 0;
const int EEPROM_EVENTS_ADDRESS = EEPROM_HEADER_ADDRESS + sizeof(BufferHeader);

BufferHeader bufferHeader;
PendingEvent pendingEvents[MAX_PENDING_GPS_EVENTS];
GpsFix currentGps;
float accelerationBaseline = 9.80665f;
float previousSignal = 0;
uint8_t aboveThresholdSamples = 0;
uint32_t sequenceNumber = 0;
uint32_t lastEventAt = 0;
uint32_t lastNetworkCheck = 0;
uint32_t lastUpload = 0;
uint32_t lastHeartbeat = 0;
uint32_t modemBackoffUntil = 0;
bool cellularReady = false;

// ------------------------------ Debug helpers -------------------------------
void debugLine(const String &message) {
  Serial.println(message);
}

bool waitForText(const char *needle, uint32_t timeoutMs, String *capture = nullptr) {
  uint32_t started = millis();
  String response;
  while (millis() - started < timeoutMs) {
    while (MODEM.available()) {
      char character = static_cast<char>(MODEM.read());
      response += character;
      if (response.length() > 1200) response.remove(0, 500);
      if (response.indexOf(needle) >= 0) {
        if (capture) *capture = response;
        return true;
      }
    }
    delay(2);
  }
  if (capture) *capture = response;
  return false;
}

bool sendAT(const String &command, const char *expected, uint32_t timeoutMs, String *capture = nullptr) {
  while (MODEM.available()) MODEM.read();
  MODEM.println(command);
  return waitForText(expected, timeoutMs, capture);
}

bool sendATIgnoreError(const String &command, uint32_t timeoutMs = 3000) {
  String response;
  sendAT(command, "OK", timeoutMs, &response);
  return response.indexOf("OK") >= 0;
}

// --------------------------- EEPROM event queue -----------------------------
int eventAddress(uint16_t index) {
  return EEPROM_EVENTS_ADDRESS + index * sizeof(TelemetryEvent);
}

void saveBufferHeader() {
  EEPROM.put(EEPROM_HEADER_ADDRESS, bufferHeader);
}

void loadBuffer() {
  EEPROM.get(EEPROM_HEADER_ADDRESS, bufferHeader);
  if (bufferHeader.magic != BUFFER_MAGIC || bufferHeader.head >= BUFFER_CAPACITY || bufferHeader.count > BUFFER_CAPACITY) {
    bufferHeader.magic = BUFFER_MAGIC;
    bufferHeader.head = 0;
    bufferHeader.count = 0;
    saveBufferHeader();
  }
}

bool bufferFull() { return bufferHeader.count >= BUFFER_CAPACITY; }
bool bufferEmpty() { return bufferHeader.count == 0; }

void enqueueEvent(const TelemetryEvent &event) {
  if (bufferFull()) {
    // Drop the oldest record only after the storage limit is reached. This
    // keeps the most recent road information and makes overflow visible.
    bufferHeader.head = (bufferHeader.head + 1) % BUFFER_CAPACITY;
    bufferHeader.count--;
    debugLine("Event buffer full; oldest record dropped");
  }
  uint16_t tail = (bufferHeader.head + bufferHeader.count) % BUFFER_CAPACITY;
  EEPROM.put(eventAddress(tail), event);
  bufferHeader.count++;
  saveBufferHeader();
}

bool peekEvent(TelemetryEvent &event) {
  if (bufferEmpty()) return false;
  EEPROM.get(eventAddress(bufferHeader.head), event);
  return true;
}

void removeOldestEvent() {
  if (bufferEmpty()) return;
  bufferHeader.head = (bufferHeader.head + 1) % BUFFER_CAPACITY;
  bufferHeader.count--;
  saveBufferHeader();
}

// ----------------------------- GNSS parsing ---------------------------------
uint8_t splitCsv(const String &input, String fields[], uint8_t maximum) {
  uint8_t count = 0;
  int start = 0;
  for (int index = 0; index <= input.length() && count < maximum; index++) {
    if (index == input.length() || input[index] == ',') {
      fields[count++] = input.substring(start, index);
      start = index + 1;
    }
  }
  return count;
}

bool parseGnssLine(const String &line, GpsFix &fix) {
  int marker = line.indexOf("+CGNSINF:");
  if (marker < 0) return false;
  String fields[20];
  uint8_t count = splitCsv(line.substring(marker + 9), fields, 20);
  if (count < 6) return false;
  int runStatus = fields[0].toInt();
  int fixStatus = fields[1].toInt();
  if (runStatus != 1 || fixStatus != 1) return false;
  float latitude = fields[3].toFloat();
  float longitude = fields[4].toFloat();
  if (latitude < -90 || latitude > 90 || longitude < -180 || longitude > 180 || (latitude == 0 && longitude == 0)) return false;
  fix.valid = true;
  fix.latitude = latitude;
  fix.longitude = longitude;
  fix.accuracy = count > 10 ? fields[10].toFloat() * 5.0f : 0;
  fix.satellites = count > 13 ? static_cast<uint8_t>(fields[13].toInt()) : 0;
  String utc = fields[2];
  if (utc.length() >= 14) {
    snprintf(fix.timestamp, sizeof(fix.timestamp), "%s-%s-%sT%s:%s:%sZ", utc.substring(0, 4).c_str(), utc.substring(4, 6).c_str(), utc.substring(6, 8).c_str(), utc.substring(8, 10).c_str(), utc.substring(10, 12).c_str(), utc.substring(12, 14).c_str());
  } else {
    fix.timestamp[0] = '\0';
  }
  return true;
}

void updateGps() {
  String response;
  if (!sendAT("AT+CGNSINF", "OK", 3000, &response)) return;
  int lineStart = 0;
  while (lineStart < response.length()) {
    int lineEnd = response.indexOf('\n', lineStart);
    if (lineEnd < 0) lineEnd = response.length();
    String line = response.substring(lineStart, lineEnd);
    line.trim();
    GpsFix parsed;
    if (parseGnssLine(line, parsed)) {
      currentGps = parsed;
      return;
    }
    lineStart = lineEnd + 1;
  }
  currentGps.valid = false;
}

// --------------------------- Cellular connection ---------------------------
bool modemNetworkRegistered() {
  String response;
  if (!sendAT("AT+CREG?", "OK", 3000, &response)) return false;
  return response.indexOf(",1") >= 0 || response.indexOf(",5") >= 0;
}

int modemSignalStrength() {
  String response;
  if (!sendAT("AT+CSQ", "OK", 3000, &response)) return 0;
  int marker = response.indexOf("+CSQ:");
  if (marker < 0) return 0;
  return response.substring(marker + 5).toInt();
}

bool ensureCellular() {
  if (millis() < modemBackoffUntil) return cellularReady;
  if (cellularReady && modemNetworkRegistered()) return true;
  cellularReady = false;
  debugLine("Initialising SIM7600 cellular data");
  if (!sendAT("AT", "OK", 3000)) return false;
  sendATIgnoreError("ATE0");
  String simResponse;
  if (!sendAT("AT+CPIN?", "OK", 5000, &simResponse) || simResponse.indexOf("READY") < 0) {
    debugLine("SIM is not ready");
    modemBackoffUntil = millis() + 15000UL;
    return false;
  }
  if (!modemNetworkRegistered()) {
    debugLine("Waiting for cellular registration");
    modemBackoffUntil = millis() + 15000UL;
    return false;
  }
  String context = String("AT+CGDCONT=1,\"IP\",\"") + APN + "\"";
  sendATIgnoreError(context, 5000);
  sendATIgnoreError("AT+CGATT=1", 10000);
  String networkResponse;
  sendAT("AT+NETOPEN", "OK", 30000, &networkResponse);
  // NETOPEN may answer +NETOPEN: 0 when already open; both are acceptable.
  if (networkResponse.indexOf("+NETOPEN: 0") < 0 && networkResponse.indexOf("OK") < 0) {
    modemBackoffUntil = millis() + 15000UL;
    return false;
  }
  cellularReady = true;
  debugLine(String("Cellular ready, CSQ=") + modemSignalStrength());
  return true;
}

bool httpPost(const String &path, const String &json) {
  if (!ensureCellular()) return false;
  String url = String(API_BASE_URL) + path;
  sendATIgnoreError("AT+HTTPTERM", 3000);
  if (!sendAT("AT+HTTPINIT", "OK", 5000)) return false;
  bool success = false;
  do {
    sendATIgnoreError("AT+HTTPSSL=1", 3000);
    String urlCommand = String("AT+HTTPPARA=\"URL\",\"") + url + "\"";
    if (!sendAT(urlCommand, "OK", 5000)) break;
    if (!sendAT("AT+HTTPPARA=\"CONTENT\",\"application/json\"", "OK", 5000)) break;
    String headerCommand = String("AT+HTTPPARA=\"USERDATA\",\"X-Device-Api-Key: ") + DEVICE_API_KEY + "\\r\\n\"";
    if (!sendAT(headerCommand, "OK", 5000)) break;
    String dataCommand = String("AT+HTTPDATA=") + json.length() + ",10000";
    if (!sendAT(dataCommand, "DOWNLOAD", 5000)) break;
    MODEM.print(json);
    if (!waitForText("OK", 12000)) break;
    String actionResponse;
    while (MODEM.available()) MODEM.read();
    MODEM.println("AT+HTTPACTION=1");
    if (!waitForText("+HTTPACTION:", 60000, &actionResponse)) break;
    int firstComma = actionResponse.indexOf(',');
    int secondComma = actionResponse.indexOf(',', firstComma + 1);
    if (firstComma < 0 || secondComma < 0) break;
    int statusCode = actionResponse.substring(firstComma + 1, secondComma).toInt();
    success = statusCode >= 200 && statusCode < 300;
    if (success) sendAT("AT+HTTPREAD", "OK", 10000);
  } while (false);
  sendATIgnoreError("AT+HTTPTERM", 3000);
  if (!success) {
    cellularReady = false;
    modemBackoffUntil = millis() + 10000UL;
  }
  return success;
}

// --------------------------- Sensor event logic -----------------------------
void calibrateSensor() {
  debugLine("Calibrating MPU6050; keep the device still");
  float total = 0;
  sensors_event_t acceleration, gyro, temperature;
  for (uint16_t index = 0; index < CALIBRATION_SAMPLES; index++) {
    mpu.getEvent(&acceleration, &gyro, &temperature);
    total += sqrtf(acceleration.acceleration.x * acceleration.acceleration.x + acceleration.acceleration.y * acceleration.acceleration.y + acceleration.acceleration.z * acceleration.acceleration.z);
    delay(1000UL / SAMPLE_HZ);
  }
  accelerationBaseline = total / CALIBRATION_SAMPLES;
  debugLine(String("Acceleration baseline=") + accelerationBaseline);
}

void makeEvent(TelemetryEvent &event, sensors_event_t &acceleration, sensors_event_t &gyro, float vibration) {
  sequenceNumber++;
  snprintf(event.eventId, sizeof(event.eventId), "%s-%lu-%lu", DEVICE_ID, millis(), sequenceNumber);
  event.accelerationX = acceleration.acceleration.x;
  event.accelerationY = acceleration.acceleration.y;
  event.accelerationZ = acceleration.acceleration.z;
  event.gyroscopeX = gyro.gyro.x;
  event.gyroscopeY = gyro.gyro.y;
  event.gyroscopeZ = gyro.gyro.z;
  event.vibrationMagnitude = vibration;
  event.gpsValid = false;
  event.latitude = 0;
  event.longitude = 0;
  event.gpsAccuracy = 0;
  event.timestamp[0] = '\0';
}

void addPendingEvent(const TelemetryEvent &event) {
  for (uint8_t index = 0; index < MAX_PENDING_GPS_EVENTS; index++) {
    if (!pendingEvents[index].active) {
      pendingEvents[index].active = true;
      pendingEvents[index].createdAt = millis();
      pendingEvents[index].event = event;
      debugLine("Event waiting for GNSS fix");
      return;
    }
  }
  debugLine("GNSS wait queue full; event discarded");
}

void enqueueWithGps(TelemetryEvent &event) {
  if (!currentGps.valid || currentGps.timestamp[0] == '\0') {
    addPendingEvent(event);
    return;
  }
  event.latitude = currentGps.latitude;
  event.longitude = currentGps.longitude;
  event.gpsAccuracy = currentGps.accuracy;
  strncpy(event.timestamp, currentGps.timestamp, sizeof(event.timestamp) - 1);
  event.timestamp[sizeof(event.timestamp) - 1] = '\0';
  event.gpsValid = true;
  enqueueEvent(event);
}

void flushPendingGpsEvents() {
  for (uint8_t index = 0; index < MAX_PENDING_GPS_EVENTS; index++) {
    if (!pendingEvents[index].active) continue;
    if (millis() - pendingEvents[index].createdAt > GPS_WAIT_MS) {
      pendingEvents[index].active = false;
      debugLine("GPS wait expired; event discarded");
      continue;
    }
    if (!currentGps.valid || currentGps.timestamp[0] == '\0') continue;
    TelemetryEvent event = pendingEvents[index].event;
    event.latitude = currentGps.latitude;
    event.longitude = currentGps.longitude;
    event.gpsAccuracy = currentGps.accuracy;
    strncpy(event.timestamp, currentGps.timestamp, sizeof(event.timestamp) - 1);
    event.timestamp[sizeof(event.timestamp) - 1] = '\0';
    event.gpsValid = true;
    enqueueEvent(event);
    pendingEvents[index].active = false;
  }
}

void sampleSensor() {
  sensors_event_t acceleration, gyro, temperature;
  mpu.getEvent(&acceleration, &gyro, &temperature);
  float magnitude = sqrtf(acceleration.acceleration.x * acceleration.acceleration.x + acceleration.acceleration.y * acceleration.acceleration.y + acceleration.acceleration.z * acceleration.acceleration.z);
  float signal = fabsf(magnitude - accelerationBaseline);
  float suddenChange = fabsf(signal - previousSignal);
  previousSignal = signal;
  if (signal >= VIBRATION_THRESHOLD_MPS2 && suddenChange >= SUDDEN_CHANGE_THRESHOLD_MPS2) {
    if (aboveThresholdSamples < 10) aboveThresholdSamples++;
  } else if (aboveThresholdSamples > 0) {
    aboveThresholdSamples--;
  }
  // Require a short burst and enforce cooldown: normal isolated vibration is
  // not uploaded as a pothole candidate.
  if (aboveThresholdSamples < 3 || millis() - lastEventAt < EVENT_COOLDOWN_MS) return;
  lastEventAt = millis();
  TelemetryEvent event;
  makeEvent(event, acceleration, gyro, signal);
  enqueueWithGps(event);
  aboveThresholdSamples = 0;
  debugLine(String("Possible pothole signal=") + signal);
}

// ------------------------------ Cloud upload --------------------------------
String eventJson(const TelemetryEvent &event) {
  String json = "{";
  json += "\"event_id\":\"" + String(event.eventId) + "\",";
  json += "\"device_id\":\"" + String(DEVICE_ID) + "\",";
  json += "\"latitude\":" + String(event.latitude, 7) + ",\"longitude\":" + String(event.longitude, 7) + ",";
  json += "\"acceleration_x\":" + String(event.accelerationX, 4) + ",\"acceleration_y\":" + String(event.accelerationY, 4) + ",\"acceleration_z\":" + String(event.accelerationZ, 4) + ",";
  json += "\"gyroscope_x\":" + String(event.gyroscopeX, 4) + ",\"gyroscope_y\":" + String(event.gyroscopeY, 4) + ",\"gyroscope_z\":" + String(event.gyroscopeZ, 4) + ",";
  json += "\"vibration_magnitude\":" + String(event.vibrationMagnitude, 4) + ",\"event_type\":\"possible_pothole\",";
  json += "\"gps_accuracy\":" + String(event.gpsAccuracy, 2) + ",\"timestamp\":\"" + String(event.timestamp) + "\",";
  json += "\"firmware_version\":\"" + String(FIRMWARE_VERSION) + "\"}";
  return json;
}

bool uploadBufferedEvent() {
  TelemetryEvent event;
  if (!peekEvent(event)) return false;
  if (!httpPost("/api/v1/events", eventJson(event))) return false;
  removeOldestEvent();
  lastUpload = millis();
  debugLine(String("Uploaded event ") + event.eventId);
  return true;
}

void sendHeartbeat() {
  if (!ensureCellular()) return;
  String json = "{\"device_id\":\"" + String(DEVICE_ID) + "\",";
  json += "\"network_registered\":" + String(modemNetworkRegistered() ? "true" : "false") + ",";
  json += "\"gps_fix\":" + String(currentGps.valid ? "true" : "false") + ",";
  json += "\"signal_strength\":" + String(modemSignalStrength()) + ",";
  json += "\"uptime_seconds\":" + String(millis() / 1000UL) + ",";
  json += "\"firmware_version\":\"" + String(FIRMWARE_VERSION) + "\"";
  if (currentGps.valid) {
    json += ",\"latitude\":" + String(currentGps.latitude, 7) + ",\"longitude\":" + String(currentGps.longitude, 7);
  }
  json += "}";
  httpPost("/api/v1/devices/heartbeat", json);
}

void setup() {
  Serial.begin(115200);
  uint32_t serialStarted = millis();
  while (!Serial && millis() - serialStarted < 3000) delay(10);
  Wire.begin();
  MODEM.begin(MODEM_BAUD);
  if (!mpu.begin()) {
    debugLine("MPU6050 not detected; check SDA/SCL and power");
    while (true) delay(1000);
  }
  mpu.setAccelerometerRange(MPU6050_RANGE_8_G);
  mpu.setGyroRange(MPU6050_RANGE_500_DEG);
  mpu.setFilterBandwidth(MPU6050_BAND_21_HZ);
  loadBuffer();
  for (uint8_t index = 0; index < MAX_PENDING_GPS_EVENTS; index++) pendingEvents[index].active = false;
  sendATIgnoreError("AT+CGNSPWR=1", 5000);
  sendATIgnoreError("AT+CGNSMODE=1", 5000);
  calibrateSensor();
  debugLine(String("TerraTrack ") + DEVICE_ID + " ready; buffered=" + bufferHeader.count);
}

void loop() {
  uint32_t now = millis();
  if (now - lastNetworkCheck >= NETWORK_CHECK_MS || !cellularReady) {
    lastNetworkCheck = now;
    ensureCellular();
  }
  static uint32_t lastGps = 0;
  if (now - lastGps >= 2000UL) {
    lastGps = now;
    updateGps();
    flushPendingGpsEvents();
  }
  static uint32_t lastSample = 0;
  if (now - lastSample >= 1000UL / SAMPLE_HZ) {
    lastSample = now;
    sampleSensor();
  }
  if (cellularReady && now - lastUpload >= UPLOAD_INTERVAL_MS) {
    lastUpload = now;
    uploadBufferedEvent();
  }
  if (cellularReady && now - lastHeartbeat >= HEARTBEAT_INTERVAL_MS) {
    lastHeartbeat = now;
    sendHeartbeat();
  }
}
