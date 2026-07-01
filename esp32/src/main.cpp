#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <Adafruit_MPU6050.h>
#include "EmonLib.h"

// Wi-Fi
const char* wifiSsid = "Frog";
const char* wifiPassword = "jakeisbad";

// MQTT broker used by the FastAPI backend subscriber.
const char* mqttHost = "172.20.10.9";
const uint16_t mqttPort = 1883;
const char* mqttUsername = "";
const char* mqttPassword = "";
const char* mqttTopicTemplate = "iot/esp32/%s/data";

// Device metadata
const char* deviceUid = "ESP32-DEMO-001";
const char* deviceName = "ESP32 Sensor Node";
const char* machineName = "Compressor Rig";
const char* firmwareVersion = "platformio-mqtt-1.0.0";

const unsigned long publishIntervalMs = 3000;
const unsigned long wifiConnectTimeoutMs = 20000;
const unsigned long mqttConnectTimeoutMs = 10000;
const unsigned long mpuRetryIntervalMs = 15000;
const float metersPerSecondSquaredPerG = 9.80665f;
const float degreesPerRadian = 57.2957795f;
const bool currentSensorEnabled = false;
const float currentCalibration = 111.1f;
const int motionSampleCount = 96;
const unsigned long motionSampleDelayMs = 5;
const uint8_t mpuAddressPrimary = 0x68;
const uint8_t mpuAddressAlternate = 0x69;

// Pin definitions
#define ONE_WIRE_BUS 4
#define SCT_PIN 34
#define I2C_SDA 21
#define I2C_SCL 22

OneWire oneWire(ONE_WIRE_BUS);
DallasTemperature tempSensor(&oneWire);
Adafruit_MPU6050 mpu;
EnergyMonitor emon1;
WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

bool mpuReady = false;
bool rawMpuMode = false;
uint8_t activeMpuAddress = mpuAddressPrimary;
unsigned long lastPublishTime = 0;
unsigned long lastWifiAttemptTime = 0;
unsigned long lastMqttAttemptTime = 0;
unsigned long lastMpuAttemptTime = 0;

struct MotionStats {
  float accelXg = 0.0f;
  float accelYg = 0.0f;
  float accelZg = 0.0f;
  float gyroXdps = 0.0f;
  float gyroYdps = 0.0f;
  float gyroZdps = 0.0f;
  float vibrationRmsG = 0.0f;
  float vibrationPeakG = 0.0f;
  float gyroRmsDps = 0.0f;
};

struct RawMotionSample {
  float accelXg = 0.0f;
  float accelYg = 0.0f;
  float accelZg = 0.0f;
  float gyroXdps = 0.0f;
  float gyroYdps = 0.0f;
  float gyroZdps = 0.0f;
};

bool writeI2cRegister(uint8_t address, uint8_t reg, uint8_t value) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

bool readI2cRegister(uint8_t address, uint8_t reg, uint8_t& value) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) {
    return false;
  }
  if (Wire.requestFrom(address, static_cast<uint8_t>(1)) != 1) {
    return false;
  }
  value = Wire.read();
  return true;
}

bool readI2cBytes(uint8_t address, uint8_t reg, uint8_t* buffer, size_t length) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) {
    return false;
  }
  const size_t received = Wire.requestFrom(address, static_cast<uint8_t>(length));
  if (received != length) {
    return false;
  }
  for (size_t index = 0; index < length; index += 1) {
    buffer[index] = Wire.read();
  }
  return true;
}

int16_t readInt16Be(const uint8_t* buffer, size_t offset) {
  return static_cast<int16_t>((buffer[offset] << 8) | buffer[offset + 1]);
}

bool beginRawMpu(uint8_t address) {
  uint8_t whoAmI = 0;
  if (!readI2cRegister(address, 0x75, whoAmI)) {
    return false;
  }

  Serial.print("WHO_AM_I at 0x");
  if (address < 16) {
    Serial.print("0");
  }
  Serial.print(address, HEX);
  Serial.print(" = 0x");
  if (whoAmI < 16) {
    Serial.print("0");
  }
  Serial.println(whoAmI, HEX);

  const bool knownMotionChip = whoAmI == 0x68 || whoAmI == 0x70 || whoAmI == 0x71 || whoAmI == 0x73;
  if (!knownMotionChip) {
    return false;
  }

  writeI2cRegister(address, 0x6B, 0x00);
  delay(100);
  writeI2cRegister(address, 0x1A, 0x04);
  writeI2cRegister(address, 0x1B, 0x08);
  writeI2cRegister(address, 0x1C, 0x10);

  activeMpuAddress = address;
  rawMpuMode = true;
  Serial.print("[OK] Raw MPU-compatible reader enabled at 0x");
  if (address < 16) {
    Serial.print("0");
  }
  Serial.println(address, HEX);
  return true;
}

bool readRawMotionSample(RawMotionSample& sample) {
  uint8_t buffer[14];
  if (!readI2cBytes(activeMpuAddress, 0x3B, buffer, sizeof(buffer))) {
    return false;
  }

  const int16_t accelX = readInt16Be(buffer, 0);
  const int16_t accelY = readInt16Be(buffer, 2);
  const int16_t accelZ = readInt16Be(buffer, 4);
  const int16_t gyroX = readInt16Be(buffer, 8);
  const int16_t gyroY = readInt16Be(buffer, 10);
  const int16_t gyroZ = readInt16Be(buffer, 12);

  sample.accelXg = accelX / 4096.0f;
  sample.accelYg = accelY / 4096.0f;
  sample.accelZg = accelZ / 4096.0f;
  sample.gyroXdps = gyroX / 65.5f;
  sample.gyroYdps = gyroY / 65.5f;
  sample.gyroZdps = gyroZ / 65.5f;
  return true;
}

int scanI2cBus() {
  Serial.print("Scanning I2C bus on SDA=");
  Serial.print(I2C_SDA);
  Serial.print(" SCL=");
  Serial.println(I2C_SCL);

  int found = 0;
  for (uint8_t address = 1; address < 127; address += 1) {
    Wire.beginTransmission(address);
    const uint8_t error = Wire.endTransmission();
    if (error == 0) {
      Serial.print("  I2C device found at 0x");
      if (address < 16) {
        Serial.print("0");
      }
      Serial.println(address, HEX);
      found += 1;
    }
  }

  if (found == 0) {
    Serial.println("  No I2C devices found.");
  }
  return found;
}

bool beginMpu() {
  Serial.println("Initializing MPU6050...");
  scanI2cBus();

  if (mpu.begin(mpuAddressPrimary, &Wire)) {
    Serial.println("[OK] MPU6050 detected at 0x68.");
    rawMpuMode = false;
  } else if (mpu.begin(mpuAddressAlternate, &Wire)) {
    Serial.println("[OK] MPU6050 detected at 0x69.");
    rawMpuMode = false;
  } else if (beginRawMpu(mpuAddressPrimary) || beginRawMpu(mpuAddressAlternate)) {
    return true;
  } else {
    Serial.println("[WARN] MPU6050 not detected at 0x68 or 0x69. Publishing zero motion values.");
    Serial.println("Check VCC=3.3V, GND, SDA=GPIO21, SCL=GPIO22, and AD0/address wiring.");
    return false;
  }

  mpu.setAccelerometerRange(MPU6050_RANGE_8_G);
  mpu.setGyroRange(MPU6050_RANGE_500_DEG);
  mpu.setFilterBandwidth(MPU6050_BAND_21_HZ);

  sensors_event_t accel;
  sensors_event_t gyro;
  sensors_event_t mpuTemp;
  if (rawMpuMode) {
    RawMotionSample sample;
    if (readRawMotionSample(sample)) {
      Serial.print("Initial accel g: X=");
      Serial.print(sample.accelXg, 3);
      Serial.print(" Y=");
      Serial.print(sample.accelYg, 3);
      Serial.print(" Z=");
      Serial.println(sample.accelZg, 3);
    }
  } else {
    mpu.getEvent(&accel, &gyro, &mpuTemp);
    Serial.print("Initial accel m/s^2: X=");
    Serial.print(accel.acceleration.x, 3);
    Serial.print(" Y=");
    Serial.print(accel.acceleration.y, 3);
    Serial.print(" Z=");
    Serial.println(accel.acceleration.z, 3);
  }
  return true;
}

void scanWifiNetworks() {
  Serial.println("Scanning nearby Wi-Fi networks...");
  const int count = WiFi.scanNetworks();
  if (count <= 0) {
    Serial.println("No Wi-Fi networks found.");
    return;
  }

  for (int index = 0; index < count; index += 1) {
    Serial.print("  ");
    Serial.print(index + 1);
    Serial.print(". ");
    Serial.print(WiFi.SSID(index));
    Serial.print(" RSSI=");
    Serial.print(WiFi.RSSI(index));
    Serial.print(" dBm channel=");
    Serial.print(WiFi.channel(index));
    Serial.print(" encryption=");
    Serial.println(WiFi.encryptionType(index) == WIFI_AUTH_OPEN ? "open" : "secured");
  }
}

bool connectWifi() {
  if (WiFi.status() == WL_CONNECTED) {
    return true;
  }

  Serial.print("Connecting to Wi-Fi");
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(wifiSsid, wifiPassword);

  const unsigned long startedAt = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - startedAt < wifiConnectTimeoutMs) {
    delay(500);
    Serial.print(".");
  }

  Serial.println();
  if (WiFi.status() != WL_CONNECTED) {
    Serial.print("[WARN] Wi-Fi connect failed. Status: ");
    Serial.println(WiFi.status());
    scanWifiNetworks();
    return false;
  }

  Serial.print("[OK] Wi-Fi connected. IP: ");
  Serial.println(WiFi.localIP());
  Serial.print("Gateway: ");
  Serial.println(WiFi.gatewayIP());
  Serial.print("RSSI: ");
  Serial.print(WiFi.RSSI());
  Serial.println(" dBm");
  return true;
}

bool connectMqtt() {
  if (mqtt.connected()) {
    return true;
  }

  if (WiFi.status() != WL_CONNECTED) {
    return false;
  }

  char clientId[64];
  snprintf(clientId, sizeof(clientId), "%.24s-%.17s", deviceUid, WiFi.macAddress().c_str());

  Serial.print("Connecting to MQTT");
  const unsigned long startedAt = millis();
  while (!mqtt.connected() && millis() - startedAt < mqttConnectTimeoutMs) {
    bool ok;
    if (strlen(mqttUsername) > 0) {
      ok = mqtt.connect(clientId, mqttUsername, mqttPassword);
    } else {
      ok = mqtt.connect(clientId);
    }

    if (!ok) {
      Serial.print(".");
      Serial.print(mqtt.state());
      delay(1000);
    }
  }

  Serial.println();
  if (!mqtt.connected()) {
    Serial.print("[WARN] MQTT connect failed. Host: ");
    Serial.print(mqttHost);
    Serial.print(":");
    Serial.print(mqttPort);
    Serial.print(" state: ");
    Serial.println(mqtt.state());
    return false;
  }

  Serial.println("[OK] MQTT connected.");
  return true;
}

void printReading(
  float dsTemp,
  const MotionStats& motion,
  double currentIrms
) {
  Serial.println("==================================================");
  Serial.print("Timestamp: ");
  Serial.print(millis() / 1000);
  Serial.println("s");
  Serial.println("--------------------------------------------------");

  Serial.print("Probe Temp (DS18B20) : ");
  if (dsTemp == DEVICE_DISCONNECTED_C) {
    Serial.println("ERROR");
  } else {
    Serial.print(dsTemp, 2);
    Serial.println(" C");
  }

  Serial.print("Accel (g)            : X: ");
  Serial.print(motion.accelXg, 3);
  Serial.print(" | Y: ");
  Serial.print(motion.accelYg, 3);
  Serial.print(" | Z: ");
  Serial.println(motion.accelZg, 3);

  Serial.print("Gyro (deg/s)         : X: ");
  Serial.print(motion.gyroXdps, 2);
  Serial.print(" | Y: ");
  Serial.print(motion.gyroYdps, 2);
  Serial.print(" | Z: ");
  Serial.println(motion.gyroZdps, 2);

  Serial.print("Vibration RMS / Peak : ");
  Serial.print(motion.vibrationRmsG, 4);
  Serial.print(" / ");
  Serial.print(motion.vibrationPeakG, 4);
  Serial.println(" g");

  if (!currentSensorEnabled) {
    Serial.println("Current (SCT-013)    : disabled -> 0.000 A");
    Serial.println("==================================================");
    return;
  }

  Serial.print("Current (SCT-013)    : ");
  Serial.print(currentIrms, 3);
  Serial.println(" A");
  Serial.println("==================================================");
}

bool publishReading(
  float dsTemp,
  const MotionStats& motion,
  double currentIrms
) {
  StaticJsonDocument<640> doc;
  doc["device_uid"] = deviceUid;
  doc["device_name"] = deviceName;
  doc["machine_name"] = machineName;
  doc["firmware_version"] = firmwareVersion;
  doc["mac"] = WiFi.macAddress();
  doc["ip"] = WiFi.localIP().toString();
  doc["uptime_ms"] = millis();

  if (dsTemp == DEVICE_DISCONNECTED_C) {
    doc["temperature"] = nullptr;
  } else {
    doc["temperature"] = dsTemp;
  }

  doc["current"] = currentIrms;
  doc["current_sensor_enabled"] = currentSensorEnabled;
  doc["vibration_rms_g"] = motion.vibrationRmsG;
  doc["vibration_peak_g"] = motion.vibrationPeakG;
  doc["gyro_rms_dps"] = motion.gyroRmsDps;

  JsonObject accelJson = doc.createNestedObject("accel");
  accelJson["x"] = motion.accelXg;
  accelJson["y"] = motion.accelYg;
  accelJson["z"] = motion.accelZg;

  JsonObject gyroJson = doc.createNestedObject("gyro");
  gyroJson["x"] = motion.gyroXdps;
  gyroJson["y"] = motion.gyroYdps;
  gyroJson["z"] = motion.gyroZdps;

  char topic[128];
  snprintf(topic, sizeof(topic), mqttTopicTemplate, deviceUid);

  char payload[640];
  size_t payloadLength = serializeJson(doc, payload, sizeof(payload));
  if (payloadLength == 0 || payloadLength >= sizeof(payload)) {
    Serial.println("MQTT payload serialization failed.");
    return false;
  }

  bool ok = mqtt.publish(topic, payload, payloadLength);
  Serial.print("MQTT publish ");
  Serial.print(ok ? "OK" : "FAILED");
  Serial.print(" -> ");
  Serial.println(topic);
  return ok;
}

MotionStats sampleMotion() {
  MotionStats motion;
  if (!mpuReady) {
    return motion;
  }

  float meanX = 0.0f;
  float meanY = 0.0f;
  float meanZ = 0.0f;
  float accelM2 = 0.0f;
  float gyroSumSquares = 0.0f;

  for (int index = 1; index <= motionSampleCount; index += 1) {
    float ax = 0.0f;
    float ay = 0.0f;
    float az = 0.0f;
    float gx = 0.0f;
    float gy = 0.0f;
    float gz = 0.0f;

    if (rawMpuMode) {
      RawMotionSample sample;
      if (!readRawMotionSample(sample)) {
        mpuReady = false;
        rawMpuMode = false;
        return motion;
      }
      ax = sample.accelXg;
      ay = sample.accelYg;
      az = sample.accelZg;
      gx = sample.gyroXdps;
      gy = sample.gyroYdps;
      gz = sample.gyroZdps;
    } else {
      sensors_event_t accel;
      sensors_event_t gyro;
      sensors_event_t mpuTemp;
      mpu.getEvent(&accel, &gyro, &mpuTemp);
      ax = accel.acceleration.x / metersPerSecondSquaredPerG;
      ay = accel.acceleration.y / metersPerSecondSquaredPerG;
      az = accel.acceleration.z / metersPerSecondSquaredPerG;
      gx = gyro.gyro.x * degreesPerRadian;
      gy = gyro.gyro.y * degreesPerRadian;
      gz = gyro.gyro.z * degreesPerRadian;
    }

    motion.accelXg = ax;
    motion.accelYg = ay;
    motion.accelZg = az;
    motion.gyroXdps = gx;
    motion.gyroYdps = gy;
    motion.gyroZdps = gz;

    const float dx = ax - meanX;
    const float dy = ay - meanY;
    const float dz = az - meanZ;
    meanX += dx / index;
    meanY += dy / index;
    meanZ += dz / index;
    const float dx2 = ax - meanX;
    const float dy2 = ay - meanY;
    const float dz2 = az - meanZ;
    accelM2 += dx * dx2 + dy * dy2 + dz * dz2;

    gyroSumSquares += gx * gx + gy * gy + gz * gz;
    delay(motionSampleDelayMs);
  }

  motion.vibrationRmsG = sqrt(accelM2 / motionSampleCount);
  motion.vibrationPeakG = motion.vibrationRmsG * 1.4142f;
  motion.gyroRmsDps = sqrt(gyroSumSquares / motionSampleCount);
  return motion;
}

double readCurrentIrms() {
  if (!currentSensorEnabled) {
    return 0.0;
  }
  return emon1.calcIrms(1480);
}

void setup() {
  Serial.begin(115200);
  delay(250);

  Wire.begin(I2C_SDA, I2C_SCL);
  Wire.setClock(100000);
  tempSensor.begin();

  mpuReady = beginMpu();

  if (currentSensorEnabled) {
    emon1.current(SCT_PIN, currentCalibration);
  }

  connectWifi();
  mqtt.setServer(mqttHost, mqttPort);
  mqtt.setBufferSize(768);
  connectMqtt();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED && millis() - lastWifiAttemptTime >= 5000) {
    lastWifiAttemptTime = millis();
    connectWifi();
  }

  if (WiFi.status() == WL_CONNECTED && !mqtt.connected() && millis() - lastMqttAttemptTime >= 5000) {
    lastMqttAttemptTime = millis();
    connectMqtt();
  }

  if (!mpuReady && millis() - lastMpuAttemptTime >= mpuRetryIntervalMs) {
    lastMpuAttemptTime = millis();
    mpuReady = beginMpu();
  }

  mqtt.loop();

  if (millis() - lastPublishTime < publishIntervalMs) {
    return;
  }
  lastPublishTime = millis();

  tempSensor.requestTemperatures();
  float dsTemp = tempSensor.getTempCByIndex(0);

  MotionStats motion = sampleMotion();
  double currentIrms = readCurrentIrms();

  printReading(dsTemp, motion, currentIrms);
  if (mqtt.connected()) {
    publishReading(dsTemp, motion, currentIrms);
  } else {
    Serial.println("MQTT publish skipped because broker is not connected.");
  }
  Serial.println();
}
