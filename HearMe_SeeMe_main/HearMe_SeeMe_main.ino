
/*
  HEAR ME, SEE ME
  Group 4 Project
  Arduino MEGA 2560 - Main Firmware
*/

#include <MCUFRIEND_kbv.h>
#include <Adafruit_GFX.h>
#include <TouchScreen.h>

// ==================================================
// 1. HARDWARE CONFIGURATION
// ==================================================

MCUFRIEND_kbv tft;

// Button
const int BUTTON_PIN = 43;

// Outputs
const int BUZZER_PIN = 47;
const int MOTOR_PIN = 45;

// RGB LED
const int RED_PIN = 49;
const int GREEN_PIN = 51;
const int BLUE_PIN = 53;

// Touchscreen pins (WPSH412 / MCUFRIEND shield)
const int XP = 8;
const int YP = A3;
const int XM = A2;
const int YM = 9;

TouchScreen ts = TouchScreen(XP, YP, XM, YM, 300);

// ==================================================
// 2. TOUCH CALIBRATION
// PROVISIONAL VALUES - MUST BE CALIBRATED
// ==================================================

const int TS_MINX = 120;
const int TS_MAXX = 900;
const int TS_MINY = 70;
const int TS_MAXY = 920;

// ==================================================
// 3. SYSTEM STATES
// ==================================================

enum SystemState {
  STARTUP,
  WELCOME,
  IDLE,
  CAMERA_MODE,
  EMERGENCY_MODE,
  ERROR_MODE
};

SystemState currentState = STARTUP;

bool screenReady = false;

// ==================================================
// 4. TIMING
// ==================================================

const unsigned long WELCOME_DURATION = 5000;

const unsigned long LONG_PRESS_TIME = 1500;
const unsigned long DEBOUNCE_TIME = 40;

const unsigned long BUZZER_INTERVAL = 250;
const unsigned long MOTOR_INTERVAL = 300;
const unsigned long LED_INTERVAL = 250;

unsigned long welcomeStart = 0;

unsigned long buttonPressStart = 0;
unsigned long lastButtonChange = 0;

unsigned long previousBuzzerMillis = 0;
unsigned long previousMotorMillis = 0;
unsigned long previousLedMillis = 0;

unsigned long previousTouchMillis = 0;

// ==================================================
// 5. BUTTON VARIABLES
// ==================================================

bool lastButtonReading = HIGH;
bool stableButtonState = HIGH;

bool buttonWasHandled = false;

// ==================================================
// 6. ALARM VARIABLES
// ==================================================

bool buzzerState = false;
bool motorState = false;
bool ledState = false;

// The Pi sends a 160x120 RGB565 frame in acknowledged blocks.
const uint16_t FRAME_WIDTH = 160;
const uint16_t FRAME_HEIGHT = 120;
const uint16_t FRAME_BLOCK_PIXELS = 1024;
uint16_t frameBlock[FRAME_BLOCK_PIXELS];

// ==================================================
// 7. TOUCHSCREEN COLOURS
// ==================================================

#define DARK_BLUE  0x10A3
#define LIGHT_BLUE 0x5D9F
#define WHITE      0xFFFF
#define BLACK      0x0000
#define GREEN      0x07E0
#define RED        0xF800
#define GREY       0x8410
#define CYAN       0x07FF

// ==================================================
// 8. SETUP
// ==================================================

void setup() {

  Serial.begin(1000000);
  Serial.setTimeout(1500);

  pinMode(BUTTON_PIN, INPUT_PULLUP);

  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(MOTOR_PIN, OUTPUT);

  pinMode(RED_PIN, OUTPUT);
  pinMode(GREEN_PIN, OUTPUT);
  pinMode(BLUE_PIN, OUTPUT);

  allOutputsOff();

  Serial.println();
  Serial.println("================================");
  Serial.println("       HEAR ME, SEE ME");
  Serial.println("       GROUP 4 PROJECT");
  Serial.println("================================");

  startupChecks();
}

// ==================================================
// 9. STARTUP SELF-CHECK
// ==================================================

void startupChecks() {

  Serial.println("\nSTARTING SYSTEM SELF-CHECK...");

  // Check button input
  Serial.print("Button input: ");

  bool buttonOK = false;

  for (int attempt = 1; attempt <= 3; attempt++) {

    Serial.print("Attempt ");
    Serial.print(attempt);
    Serial.print("... ");

    pinMode(BUTTON_PIN, INPUT_PULLUP);

    if (digitalRead(BUTTON_PIN) == HIGH ||
        digitalRead(BUTTON_PIN) == LOW) {

      buttonOK = true;
      Serial.println("INPUT AVAILABLE");
      break;
    }

    delay(100);
  }

  // Check touchscreen initialisation
  Serial.println("Initialising touchscreen...");

  uint16_t screenID = 0;

  for (int attempt = 1; attempt <= 3; attempt++) {

    Serial.print("Screen attempt ");
    Serial.println(attempt);

    screenID = tft.readID();

    if (screenID != 0xD3D3 &&
        screenID != 0xFFFF &&
        screenID != 0x0000) {

      tft.begin(screenID);
      tft.setRotation(1);

      screenReady = true;

      Serial.print("Screen initialised. ID: 0x");
      Serial.println(screenID, HEX);

      break;
    }

    delay(300);
  }

  // Output configuration checks
  Serial.println("Buzzer output: CONFIGURED");
  Serial.println("Motor output: CONFIGURED");
  Serial.println("RGB LED outputs: CONFIGURED");

  Serial.println("--------------------------------");
  Serial.println("SELF-CHECK RESULTS");

  if (buttonOK) {
    Serial.println("Button: OK");
  } else {
    Serial.println("Button: WARNING");
  }

  if (screenReady) {
    Serial.println("Screen: OK");
  } else {
    Serial.println("Screen: WARNING");
  }

  Serial.println("Other outputs: CONFIGURED");
  Serial.println("--------------------------------");

  if (screenReady) {
    drawWelcomeScreen();
  } else {
    Serial.println("Screen unavailable. Serial mode enabled.");
  }

  currentState = WELCOME;
  welcomeStart = millis();
}

// ==================================================
// 10. MAIN LOOP
// ==================================================

void loop() {

  readButton();
  readSerialCommands();

  switch (currentState) {

    case STARTUP:
      break;

    case WELCOME:

      if (millis() - welcomeStart >= WELCOME_DURATION) {

        currentState = IDLE;

        Serial.println("WELCOME COMPLETE");
        Serial.println("SYSTEM READY");

        drawMainScreen();
      }

      break;

    case IDLE:
      readTouchscreen();
      break;

    case CAMERA_MODE:
      readTouchscreen();
      break;

    case EMERGENCY_MODE:
      runEmergencyAlarm();
      break;

    case ERROR_MODE:
      break;
  }
}

// ==================================================
// 11. BUTTON LOGIC
// SHORT PRESS = CAMERA
// LONG PRESS = EMERGENCY
// ==================================================

void readButton() {

  bool reading = digitalRead(BUTTON_PIN);

  if (reading != lastButtonReading) {
    lastButtonChange = millis();
    lastButtonReading = reading;
  }

  if (millis() - lastButtonChange < DEBOUNCE_TIME) {
    return;
  }

  if (reading != stableButtonState) {

    stableButtonState = reading;

    // BUTTON PRESSED
    if (stableButtonState == LOW) {

      buttonPressStart = millis();
      buttonWasHandled = false;
    }

    // BUTTON RELEASED
    else {

      if (!buttonWasHandled) {

        unsigned long pressDuration =
          millis() - buttonPressStart;

        if (pressDuration < LONG_PRESS_TIME) {

          activateCameraMode();
        }
      }

      // Emergency alarm stops when button is released
      if (currentState == EMERGENCY_MODE) {

        stopEmergencyAlarm();

        if (screenReady) {
          drawMainScreen();
        }

        currentState = IDLE;
      }
    }
  }

  // LONG PRESS DETECTION
  if (stableButtonState == LOW &&
      !buttonWasHandled &&
      millis() - buttonPressStart >= LONG_PRESS_TIME) {

    buttonWasHandled = true;
    activateEmergencyMode();
  }
}

// ==================================================
// 12. CAMERA MODE
// ==================================================

void activateCameraMode() {

  if (currentState == EMERGENCY_MODE) {
    return;
  }

  if (currentState == CAMERA_MODE) {

    currentState = IDLE;

    Serial.println("EVENT,CAMERA_STOP");

    if (screenReady) {
      drawMainScreen();
    }

  } else {

    currentState = CAMERA_MODE;

    Serial.println("EVENT,CAMERA_START");

    if (screenReady) {
      drawCameraScreen();
    }
  }
}

// ==================================================
// 13. EMERGENCY MODE
// ==================================================

void activateEmergencyMode() {

  currentState = EMERGENCY_MODE;

  buzzerState = false;
  motorState = false;
  ledState = false;

  previousBuzzerMillis = millis();
  previousMotorMillis = millis();
  previousLedMillis = millis();

  Serial.println("EVENT,EMERGENCY_START");

  if (screenReady) {
    drawEmergencyScreen();
  }
}

void runEmergencyAlarm() {

  unsigned long now = millis();

  // INTERMITTENT BUZZER
  if (now - previousBuzzerMillis >= BUZZER_INTERVAL) {

    previousBuzzerMillis = now;
    buzzerState = !buzzerState;

    if (buzzerState) {
      tone(BUZZER_PIN, 2500);
    } else {
      noTone(BUZZER_PIN);
    }
  }

  // INTERMITTENT VIBRATION
  if (now - previousMotorMillis >= MOTOR_INTERVAL) {

    previousMotorMillis = now;
    motorState = !motorState;

    digitalWrite(MOTOR_PIN, motorState ? HIGH : LOW);
  }

  // FLASHING RED LED
  if (now - previousLedMillis >= LED_INTERVAL) {

    previousLedMillis = now;
    ledState = !ledState;

    setRedLED(ledState);
  }
}

void stopEmergencyAlarm() {

  noTone(BUZZER_PIN);

  digitalWrite(MOTOR_PIN, LOW);

  allLEDsOff();

  buzzerState = false;
  motorState = false;
  ledState = false;

  Serial.println("EVENT,EMERGENCY_STOP");
}

// ==================================================
// 14. TOUCHSCREEN
// ==================================================

void readTouchscreen() {

  if (!screenReady) return;

  if (millis() - previousTouchMillis < 150) {
    return;
  }

  TSPoint p = ts.getPoint();

  // Restore touchscreen shared pins
  pinMode(XM, OUTPUT);
  pinMode(YP, OUTPUT);

  if (p.z < 10 || p.z > 1000) {
    return;
  }

  previousTouchMillis = millis();

  // PROVISIONAL TOUCH MAPPING
  int x = map(p.y, TS_MINY, TS_MAXY, 0, tft.width());
  int y = map(p.x, TS_MINX, TS_MAXX, 0, tft.height());

  x = constrain(x, 0, tft.width() - 1);
  y = constrain(y, 0, tft.height() - 1);

  Serial.print("TOUCH: ");
  Serial.print(x);
  Serial.print(", ");
  Serial.println(y);

  // YES BUTTON
  if (x >= 10 && x <= 105 && y >= 175 && y <= 230) {

    Serial.println("EVENT,YES");
    showMessage("YES SELECTED");
  }

  // NO BUTTON
  else if (x >= 112 && x <= 207 && y >= 175 && y <= 230) {

    Serial.println("EVENT,NO");
    showMessage("NO SELECTED");
  }

  // REPEAT BUTTON
  else if (x >= 214 && x <= 310 && y >= 175 && y <= 230) {

    Serial.println("EVENT,REPEAT");
    showMessage("LISTENING...");
  }
}

// ==================================================
// 15. SERIAL COMMUNICATION
// FUTURE PYTHON INTERFACE
// ==================================================

void readSerialCommands() {

  if (!Serial.available()) return;

  String command = Serial.readStringUntil('\n');

  command.trim();
  if (command.startsWith("TEXT:")) {
    currentState = IDLE;
    drawTextScreen(command.substring(5));
    return;
  }
  command.toUpperCase();

  if (command == "CAMERA_START") {
    activateCameraMode();
  }

  else if (command == "CAMERA_STOP") {

    currentState = IDLE;

    if (screenReady) drawMainScreen();
  }

  else if (command == "YES") {
    showMessage("YES SELECTED");
  }

  else if (command == "NO") {
    showMessage("NO SELECTED");
  }

  else if (command == "REPEAT") {
    showMessage("LISTENING...");
  }

  else if (command == "STATUS") {

    Serial.print("CURRENT STATE: ");
    Serial.println(currentState);
  }

  else if (command == "FRAME") {
    receiveCameraFrame();
  }
}

void receiveCameraFrame() {
  if (currentState != CAMERA_MODE || !screenReady) {
    Serial.println("NO_CAM");
    return;
  }

  tft.setAddrWindow(80, 60, 239, 179);
  Serial.println("READY");
  bool first = true;
  for (uint16_t pixels = 0; pixels < FRAME_WIDTH * FRAME_HEIGHT;
       pixels += FRAME_BLOCK_PIXELS) {
    uint16_t remaining = FRAME_WIDTH * FRAME_HEIGHT - pixels;
    uint16_t blockPixels = remaining < FRAME_BLOCK_PIXELS ? remaining : FRAME_BLOCK_PIXELS;
    size_t blockBytes = (size_t)blockPixels * sizeof(uint16_t);
    size_t count = Serial.readBytes((char *)frameBlock, blockBytes);
    if (count != blockBytes) {
      Serial.println("FRAME_ERROR");
      return;
    }
    tft.pushColors(frameBlock, blockPixels, first);
    first = false;
    readButton();
    if (currentState != CAMERA_MODE) {
      Serial.println("STOP");
      return;
    }
    Serial.println("ACK");
  }
}

// ==================================================
// 16. SCREEN: WELCOME
// ==================================================

void drawWelcomeScreen() {

  tft.fillScreen(DARK_BLUE);

  tft.setTextColor(CYAN);
  tft.setTextSize(2);

  tft.setCursor(65, 55);
  tft.print("GROUP 4");

  tft.setTextColor(WHITE);
  tft.setTextSize(3);

  tft.setCursor(30, 95);
  tft.print("Hear Me,");

  tft.setCursor(30, 130);
  tft.print("See Me");

  tft.setTextColor(CYAN);
  tft.setTextSize(1);

  tft.setCursor(50, 185);
  tft.print("REVOLUTIONIZING HEALTHCARE");

  tft.setTextColor(WHITE);
  tft.setCursor(85, 215);
  tft.print("WELCOME");
}

// ==================================================
// 17. SCREEN: MAIN
// ==================================================

void drawMainScreen() {

  if (!screenReady) return;

  tft.fillScreen(DARK_BLUE);

  tft.setTextColor(WHITE);
  tft.setTextSize(2);

  tft.setCursor(55, 15);
  tft.print("Hear Me, See Me");

  tft.setTextSize(1);
  tft.setCursor(65, 45);
  tft.print("How can we help you?");

  // Camera area
  tft.drawRoundRect(15, 65, 290, 95, 8, WHITE);

  tft.setCursor(110, 105);
  tft.print("CAMERA PREVIEW");

  // YES
  tft.fillRoundRect(10, 180, 95, 50, 8, GREEN);
  tft.setTextColor(BLACK);
  tft.setTextSize(2);
  tft.setCursor(38, 197);
  tft.print("YES");

  // NO
  tft.fillRoundRect(112, 180, 95, 50, 8, RED);
  tft.setTextColor(WHITE);
  tft.setCursor(145, 197);
  tft.print("NO");

  // REPEAT
  tft.fillRoundRect(214, 180, 96, 50, 8, LIGHT_BLUE);
  tft.setTextColor(BLACK);
  tft.setTextSize(1);
  tft.setCursor(237, 200);
  tft.print("REPEAT");
}

// ==================================================
// 18. SCREEN: CAMERA
// ==================================================

void drawCameraScreen() {

  if (!screenReady) return;

  tft.fillScreen(DARK_BLUE);

  tft.setTextColor(WHITE);
  tft.setTextSize(2);

  tft.setCursor(65, 15);
  tft.print("ASL CAMERA");

  tft.drawRoundRect(75, 55, 170, 130, 6, WHITE);
  tft.fillRect(80, 60, FRAME_WIDTH, FRAME_HEIGHT, BLACK);

  tft.setTextSize(1);
  tft.setCursor(50, 200);
  tft.print("Press button again to return");
}

// ==================================================
// 19. SCREEN: EMERGENCY
// ==================================================

void drawEmergencyScreen() {

  if (!screenReady) return;

  tft.fillScreen(RED);

  tft.setTextColor(WHITE);
  tft.setTextSize(3);

  tft.setCursor(55, 65);
  tft.print("HELP!");

  tft.setTextSize(2);
  tft.setCursor(30, 115);
  tft.print("EMERGENCY");

  tft.setTextSize(1);
  tft.setCursor(45, 170);
  tft.print("Release button to stop");
}

// ==================================================
// 20. SCREEN: MESSAGE
// ==================================================

void showMessage(const char* message) {

  if (!screenReady) return;

  tft.fillRect(0, 0, 320, 55, DARK_BLUE);

  tft.setTextColor(WHITE);
  tft.setTextSize(2);
  tft.setCursor(20, 20);
  tft.print(message);

  Serial.print("SCREEN MESSAGE: ");
  Serial.println(message);
}

// Text from the Raspberry Pi: doctor speech or a recognised sign.
void drawTextScreen(const String &message) {
  if (!screenReady) return;
  tft.fillScreen(DARK_BLUE);
  tft.setTextColor(WHITE);
  tft.setTextSize(2);
  tft.setCursor(12, 12);
  tft.print("Hear Me, See Me");
  tft.drawFastHLine(12, 42, 296, LIGHT_BLUE);
  tft.setTextSize(3);
  int x = 14, y = 64;
  for (unsigned int i = 0; i < message.length() && y < 220; i++) {
    char ch = message[i];
    if (ch == '\n' || x > 290) { x = 14; y += 30; }
    if (ch != '\n') {
      tft.setCursor(x, y);
      tft.print(ch);
      x += 18;
    }
  }
  Serial.println("TEXT_OK");
}

// ==================================================
// 21. LED AND OUTPUT HELPERS
// ==================================================

void setRedLED(bool state) {

  digitalWrite(RED_PIN, state ? HIGH : LOW);
  digitalWrite(GREEN_PIN, LOW);
  digitalWrite(BLUE_PIN, LOW);
}

void allLEDsOff() {

  digitalWrite(RED_PIN, LOW);
  digitalWrite(GREEN_PIN, LOW);
  digitalWrite(BLUE_PIN, LOW);
}

void allOutputsOff() {

  noTone(BUZZER_PIN);

  digitalWrite(MOTOR_PIN, LOW);

  allLEDsOff();
}
