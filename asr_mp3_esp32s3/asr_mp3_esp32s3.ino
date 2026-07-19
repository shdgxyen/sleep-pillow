#include <Arduino.h>

/*
  Hardware:
  - ASRPRO UART1 baud rate: 9600
  - ASRPRO PA2/TX -> XIAO D7/RX
  - ASRPRO PA3/RX -> XIAO D6/TX, optional
  - MP3-TF-16P / DFPlayer Mini compatible module
  - MP3 DAC_L/DAC_R -> PAM8403 INL/INR

  ASRPRO command mapping:
  - Output "1" or "字符串1": play famous music, default 0001.mp3
  - Output "2" or "字符串2": play random music
*/

// ===================== Pin Config =====================
// Default pin config for Seeed Studio XIAO ESP32S3.
// Use the D numbers printed on the XIAO board.
static const int ASR_RX_PIN = D7;  // XIAO D7/RX, connect to ASRPRO PA2/TX
static const int ASR_TX_PIN = D6;  // XIAO D6/TX, connect to ASRPRO PA3/RX, optional

static const int MP3_RX_PIN = D1;  // XIAO D1, connect to MP3 module TX
static const int MP3_TX_PIN = D2;  // XIAO D2, connect to MP3 module RX through 1k resistor

// Optional: connect MP3 module BUSY pin here if you want busy-state detection.
// Leave as -1 if unused.
static const int MP3_BUSY_PIN = -1;

// ===================== Music Config =====================
static const uint16_t FAMOUS_TRACK = 1;   // 0001.mp3
static const uint16_t TRACK_COUNT = 10;   // 0001.mp3 ~ 0010.mp3, change to your file count
static const uint8_t DEFAULT_VOLUME = 22; // 0 ~ 30
static const bool BOOT_TEST_PLAY = true;  // Play 0001.mp3 after boot to test MP3 + PAM8403 wiring.

HardwareSerial ASRSerial(1);
HardwareSerial MP3Serial(2);

// ===================== DFPlayer Protocol =====================
void mp3Send(uint8_t command, uint16_t parameter) {
  uint8_t packet[10] = {
    0x7E, 0xFF, 0x06, command, 0x00,
    static_cast<uint8_t>(parameter >> 8),
    static_cast<uint8_t>(parameter & 0xFF),
    0x00, 0x00, 0xEF
  };

  uint16_t sum = 0;
  for (int i = 1; i <= 6; i++) {
    sum += packet[i];
  }

  uint16_t checksum = 0 - sum;
  packet[7] = checksum >> 8;
  packet[8] = checksum & 0xFF;

  MP3Serial.write(packet, sizeof(packet));
  MP3Serial.flush();
  delay(100);
}

void mp3SelectTFCard() {
  mp3Send(0x09, 0x0002);
}

void mp3Reset() {
  mp3Send(0x0C, 0x0000);
}

void mp3SetVolume(uint8_t volume) {
  if (volume > 30) {
    volume = 30;
  }
  mp3Send(0x06, volume);
}

void mp3PlayTrack(uint16_t track) {
  if (track < 1) {
    track = 1;
  }
  mp3Send(0x03, track);
}

void mp3Stop() {
  mp3Send(0x16, 0x0000);
}

void mp3Pause() {
  mp3Send(0x0E, 0x0000);
}

void mp3Resume() {
  mp3Send(0x0D, 0x0000);
}

void mp3Next() {
  mp3Send(0x01, 0x0000);
}

void mp3Previous() {
  mp3Send(0x02, 0x0000);
}

// ===================== App Logic =====================
void playFamousMusic() {
  Serial.print("Play famous track: ");
  Serial.println(FAMOUS_TRACK);
  mp3PlayTrack(FAMOUS_TRACK);
}

void playRandomMusic() {
  uint16_t track = random(1, TRACK_COUNT + 1);
  Serial.print("Play random track: ");
  Serial.println(track);
  mp3PlayTrack(track);
}

String readAsrCommand() {
  String cmd;
  unsigned long start = millis();

  while (millis() - start < 120) {
    while (ASRSerial.available()) {
      char c = static_cast<char>(ASRSerial.read());
      cmd += c;
      start = millis();
    }
  }

  cmd.trim();
  return cmd;
}

void handleAsrCommand(const String &cmd) {
  if (cmd.length() == 0) {
    return;
  }

  Serial.print("ASR command: [");
  Serial.print(cmd);
  Serial.println("]");

  if (cmd == "1" || cmd.indexOf("1") >= 0 || cmd.indexOf("字符串1") >= 0) {
    playFamousMusic();
    return;
  }

  if (cmd == "2" || cmd.indexOf("2") >= 0 || cmd.indexOf("字符串2") >= 0) {
    playRandomMusic();
    return;
  }

  if (cmd.indexOf("stop") >= 0 || cmd.indexOf("STOP") >= 0 || cmd.indexOf("停止") >= 0) {
    Serial.println("Stop music");
    mp3Stop();
    return;
  }

  if (cmd.indexOf("pause") >= 0 || cmd.indexOf("PAUSE") >= 0 || cmd.indexOf("暂停") >= 0) {
    Serial.println("Pause music");
    mp3Pause();
    return;
  }

  if (cmd.indexOf("resume") >= 0 || cmd.indexOf("RESUME") >= 0 || cmd.indexOf("继续") >= 0) {
    Serial.println("Resume music");
    mp3Resume();
    return;
  }

  Serial.println("Unknown ASR command");
}

void handleUsbCommand(const String &cmd) {
  if (cmd.length() == 0) {
    return;
  }

  Serial.print("USB command: [");
  Serial.print(cmd);
  Serial.println("]");

  if (cmd == "1" || cmd == "p1") {
    playFamousMusic();
    return;
  }

  if (cmd == "2" || cmd == "r") {
    playRandomMusic();
    return;
  }

  if (cmd == "n") {
    mp3Next();
    return;
  }

  if (cmd == "b") {
    mp3Previous();
    return;
  }

  if (cmd == "s") {
    mp3Stop();
    return;
  }

  if (cmd == "v") {
    mp3SetVolume(DEFAULT_VOLUME);
    return;
  }

  Serial.println("USB commands: 1/p1=play 0001, 2/r=random, n=next, b=previous, s=stop, v=set volume");
}

void setup() {
  Serial.begin(115200);
  delay(500);

  Serial.println();
  Serial.println("ESP32-S3 ASRPRO + MP3-TF-16P + PAM8403");

  ASRSerial.begin(9600, SERIAL_8N1, ASR_RX_PIN, ASR_TX_PIN);
  MP3Serial.begin(9600, SERIAL_8N1, MP3_RX_PIN, MP3_TX_PIN);

  if (MP3_BUSY_PIN >= 0) {
    pinMode(MP3_BUSY_PIN, INPUT);
  }

  randomSeed(esp_random());

  delay(1500);       // Wait for MP3 module boot.
  mp3Reset();
  delay(1500);
  mp3SelectTFCard(); // Use TF card.
  delay(500);
  mp3SetVolume(DEFAULT_VOLUME);

  Serial.print("Volume: ");
  Serial.println(DEFAULT_VOLUME);
  Serial.println("Ready. Waiting for ASRPRO commands...");
  Serial.println("USB test commands: 1/p1=play 0001, 2/r=random, n=next, b=previous, s=stop, v=set volume");

  if (BOOT_TEST_PLAY) {
    delay(500);
    Serial.println("Boot test: play 0001.mp3");
    mp3PlayTrack(FAMOUS_TRACK);
  }
}

void loop() {
  if (ASRSerial.available()) {
    String cmd = readAsrCommand();
    handleAsrCommand(cmd);
  }

  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    handleUsbCommand(cmd);
  }
}
