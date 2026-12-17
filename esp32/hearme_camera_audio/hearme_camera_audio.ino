#include <Arduino.h>
#include "esp_camera.h"
#include "ESP_I2S.h"
#include "USB.h"
#include "USBAudioCard.h"
#include "USBCDC.h"

// DFRobot DFR1154 V1.1: OV3660, PDM microphone and MAX98357 speaker.
// USB carries mono 16 kHz audio in both directions. GPIO43/44 UART carries
// requested JPEG frames to the Raspberry Pi at 921600 baud; the same frames are
// also served over USB CDC (preferred: no extra wiring).
//
// Arduino IDE board settings (ESP32S3 Dev Module):
//   USB Mode: USB-OTG (TinyUSB)   USB CDC On Boot: Disabled
//   PSRAM: OPI PSRAM              Flash Size: 16MB
// To flash: hold BOOT, press RST, release BOOT, then upload.
static constexpr int RATE = 16000;
static constexpr int UART_BAUD = 921600;  // must match pi/uart_camera.py
static constexpr int MIC_GAIN = 6;
static constexpr int LED_PIN = 3;

USBAudioCard audio(RATE, UAC_BPS_16, UAC_SPK_MONO, UAC_MIC_MONO);
USBCDC USBSerial;
I2SClass mic;
I2SClass spk;
uint8_t micBuffer[512];

void onSpeaker(void *data, uint16_t len) {
  audio.applyVolume(data, len);
  spk.write((const uint8_t *)data, len);
}

bool startCamera() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = 16; c.pin_d1 = 18; c.pin_d2 = 21; c.pin_d3 = 17;
  c.pin_d4 = 14; c.pin_d5 = 7; c.pin_d6 = 6; c.pin_d7 = 4;
  c.pin_xclk = 5; c.pin_pclk = 15; c.pin_vsync = 1; c.pin_href = 2;
  c.pin_sccb_sda = 8; c.pin_sccb_scl = 9;
  c.pin_pwdn = -1; c.pin_reset = -1;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = FRAMESIZE_QVGA;
  c.jpeg_quality = 12;
  c.fb_count = 2;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;
  if (esp_camera_init(&c) != ESP_OK) return false;
  sensor_t *s = esp_camera_sensor_get();
  if (s && s->id.PID == OV3660_PID) s->set_vflip(s, 1);
  return true;
}

void cameraTask(void *) {
  // Pi sends F over GPIO UART or USB CDC; reply over the same transport.
  // Reply: 'FRM' + uint32 LE length + JPEG bytes.
  for (;;) {
    Stream *channel = nullptr;
    int command = -1;
    if (USBSerial.available()) {
      channel = &USBSerial;
      command = USBSerial.read();
    } else if (Serial1.available()) {
      channel = &Serial1;
      command = Serial1.read();
    }
    if (command == 'P' && channel) {
      channel->write((const uint8_t *)"PONG", 4);
    } else if (command == 'F' && channel) {
      camera_fb_t *frame = esp_camera_fb_get();
      if (frame && frame->format == PIXFORMAT_JPEG) {
        uint32_t length = frame->len;
        channel->write((const uint8_t *)"FRM", 3);
        channel->write((const uint8_t *)&length, 4);
        channel->write(frame->buf, frame->len);
        channel->flush();
      }
      if (frame) esp_camera_fb_return(frame);
    }
    vTaskDelay(pdMS_TO_TICKS(1));
  }
}

void setup() {
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);
  Serial1.begin(UART_BAUD, SERIAL_8N1, 44, 43);

  mic.setPinsPdmRx(38, 39);
  spk.setPins(45, 46, 42);
  bool micOK = mic.begin(I2S_MODE_PDM_RX, RATE,
                         I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO);
  bool spkOK = spk.begin(I2S_MODE_STD, RATE,
                         I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO);
  bool camOK = startCamera();
  if (!micOK || !spkOK || !camOK) {
    while (true) { digitalWrite(LED_PIN, !digitalRead(LED_PIN)); delay(250); }
  }

  audio.onData(onSpeaker);
  audio.begin();
  USBSerial.begin();
  USB.productName("HearMeSeeMe Audio");
  USB.begin();
  xTaskCreatePinnedToCore(cameraTask, "camera", 8192, nullptr, 1, nullptr, 0);
  digitalWrite(LED_PIN, HIGH);
}

void loop() {
  // Push one millisecond of microphone audio to the USB host.
  size_t n = RATE * audio.micChannels() * audio.bytesPerSample() / 1000;
  size_t got = mic.readBytes((char *)micBuffer, n);
  for (size_t i = 0; i + 1 < got; i += 2) {
    int16_t v = (int16_t)(micBuffer[i] | (micBuffer[i + 1] << 8));
    int32_t boosted = (int32_t)v * MIC_GAIN;
    if (boosted > 32767) boosted = 32767;
    if (boosted < -32768) boosted = -32768;
    micBuffer[i] = (uint8_t)boosted;
    micBuffer[i + 1] = (uint8_t)(boosted >> 8);
  }
  if (got) audio.write(micBuffer, (uint16_t)got);
}
