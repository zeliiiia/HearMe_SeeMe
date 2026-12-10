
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

// true = screen turned 180 degrees (image and touch). false = original.
const bool SCREEN_FLIPPED = true;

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
  TEXT_MODE,        // a message from the Pi is on screen, with a BACK button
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

// Text from the Pi that arrives during an emergency or while the patient is
// signing is kept here and shown when that mode ends.
char pendingText[101];
bool hasPendingText = false;

// After a touch ends the emergency or presses BACK, ignore the screen until the
// finger lifts, so the same touch does not also press YES/NO/LISTEN/REPEAT.
bool touchNeedsRelease = false;

// Serial line from the Pi, collected without blocking the loop
// ("TEXT:" + up to 100 characters fits).
char rxLine[110];
uint8_t rxLen = 0;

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

  // Check button input: it must be released (HIGH) at startup. A button stuck
  // LOW would start the emergency alarm by itself 1.5 s after power-on.
  Serial.println("Button input:");

  bool buttonOK = false;

  for (int attempt = 1; attempt <= 3; attempt++) {

    Serial.print("Attempt ");
    Serial.print(attempt);
    Serial.print("... ");

    pinMode(BUTTON_PIN, INPUT_PULLUP);

    if (digitalRead(BUTTON_PIN) == HIGH) {

      buttonOK = true;
      Serial.println("RELEASED");
      break;
    }

    Serial.println("PRESSED");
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
      tft.setRotation(SCREEN_FLIPPED ? 3 : 1);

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
    Serial.println("Button: WARNING (pressed or stuck)");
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
      // The sign screen has no touch buttons: only the button leaves it.
      break;

    case TEXT_MODE:
      readTouchscreen();   // only BACK is active here
      break;

    case EMERGENCY_MODE:
      runEmergencyAlarm();
      if (screenTouched()) {
        endEmergency();
      }
      break;

    case ERROR_MODE:
      break;
  }
}

// ==================================================
// 11. BUTTON LOGIC
// SHORT PRESS = START/STOP SIGN LANGUAGE (ASL) MODE
// LONG PRESS  = START EMERGENCY, or STOP it if it is running
// (the alarm keeps going after the button is released)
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
    }
  }

  // LONG PRESS DETECTION: toggles the emergency alarm
  if (stableButtonState == LOW &&
      !buttonWasHandled &&
      millis() - buttonPressStart >= LONG_PRESS_TIME) {

    buttonWasHandled = true;

    if (currentState == EMERGENCY_MODE) {
      endEmergency();
    } else {
      activateEmergencyMode();
    }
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

    showPendingOrMain();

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

// Ends the emergency (second long press or a touch on the screen).
void endEmergency() {

  stopEmergencyAlarm();
  currentState = IDLE;
  touchNeedsRelease = true;
  showPendingOrMain();
}

// Show text that arrived while busy, otherwise the main screen.
void showPendingOrMain() {

  if (hasPendingText) {
    hasPendingText = false;
    showText(String(pendingText));
  } else {
    currentState = IDLE;
    drawMainScreen();
  }
}

// Text screen with a BACK button (doctor speech, a phrase or a notice).
void showText(const String &message) {

  if (!screenReady) {
    currentState = IDLE;
    Serial.println("TEXT_OK");
    return;
  }

  currentState = TEXT_MODE;
  drawTextScreen(message);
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

  bool pressed = p.z >= 10 && p.z <= 1000;

  if (touchNeedsRelease) {
    if (!pressed) touchNeedsRelease = false;
    return;
  }

  if (!pressed) {
    return;
  }

  previousTouchMillis = millis();

  // PROVISIONAL TOUCH MAPPING
  int x = map(p.y, TS_MINY, TS_MAXY, 0, tft.width());
  int y = map(p.x, TS_MINX, TS_MAXX, 0, tft.height());

  if (SCREEN_FLIPPED) {             // screen turned 180 degrees: mirror the touch too
    x = tft.width() - 1 - x;
    y = tft.height() - 1 - y;
  }

  x = constrain(x, 0, tft.width() - 1);
  y = constrain(y, 0, tft.height() - 1);

  Serial.print("TOUCH: ");
  Serial.print(x);
  Serial.print(", ");
  Serial.println(y);

  // Text screen: only the BACK button (x 110-210, y 185-230) is active.
  if (currentState == TEXT_MODE) {

    if (x >= 110 && x <= 210 && y >= 185 && y <= 230) {
      currentState = IDLE;
      touchNeedsRelease = true;   // the main buttons appear under the finger
      drawMainScreen();
    }
    return;
  }

  if (y < 175 || y > 230) {
    return;
  }

  // YES BUTTON
  if (x >= 7 && x <= 79) {

    Serial.println("EVENT,YES");
    showMessage("YES SELECTED");
  }

  // NO BUTTON
  else if (x >= 85 && x <= 157) {

    Serial.println("EVENT,NO");
    showMessage("NO SELECTED");
  }

  // LISTEN BUTTON: the Pi records the doctor and shows the text
  else if (x >= 163 && x <= 235) {

    Serial.println("EVENT,LISTEN");
    showMessage("LISTENING...");
  }

  // REPEAT BUTTON: the Pi repeats the last phrase or doctor text
  else if (x >= 241 && x <= 313) {

    Serial.println("EVENT,REPEAT");
  }
}

// Any touch on the screen (used to end the emergency alarm).
bool screenTouched() {

  if (!screenReady) return false;

  if (millis() - previousTouchMillis < 150) {
    return false;
  }

  TSPoint p = ts.getPoint();

  // Restore touchscreen shared pins
  pinMode(XM, OUTPUT);
  pinMode(YP, OUTPUT);

  if (p.z < 10 || p.z > 1000) {
    return false;
  }

  previousTouchMillis = millis();
  return true;
}

// ==================================================
// 15. SERIAL COMMUNICATION WITH THE RASPBERRY PI
// ==================================================

// Collects characters as they arrive and handles each complete line, so a
// half-received line never blocks the loop (or the alarm rhythm).
void readSerialCommands() {

  while (Serial.available()) {

    char c = Serial.read();

    if (c == '\n') {
      rxLine[rxLen] = '\0';
      rxLen = 0;
      handleCommand(String(rxLine));
    } else if (c != '\r' && rxLen < sizeof(rxLine) - 1) {
      rxLine[rxLen++] = c;
    }
  }
}

void handleCommand(String command) {

  command.trim();

  // A recognised sign: shown on the sign screen without leaving it.
  // Outside sign mode it is handled like TEXT: below.
  if (command.startsWith("SIGN:")) {

    if (currentState == CAMERA_MODE) {
      drawSignResult(command.substring(5));
      return;
    }

    command = String("TEXT:") + command.substring(5);
  }

  if (command.startsWith("TEXT:")) {

    // Never interrupt the alarm or the patient's signing: keep the text
    // and show it when that mode ends.
    if (currentState == EMERGENCY_MODE || currentState == CAMERA_MODE) {

      command.substring(5).toCharArray(pendingText, sizeof(pendingText));
      hasPendingText = true;
      Serial.println("TEXT_QUEUED");

      if (currentState == CAMERA_MODE) {
        drawMessageWaiting();
      }
      return;
    }

    showText(command.substring(5));
    return;
  }

  command.toUpperCase();

  if (command == "CAMERA_START") {
    activateCameraMode();
  }

  else if (command == "CAMERA_STOP") {

    // Only leaves sign language mode; ignored during an emergency.
    if (currentState == CAMERA_MODE) {
      showPendingOrMain();
    }
  }

  else if (command == "YES") {
    showMessage("YES SELECTED");
  }

  else if (command == "NO") {
    showMessage("NO SELECTED");
  }

  else if (command == "LISTEN") {
    showMessage("LISTENING...");
  }

  else if (command == "STATUS") {

    Serial.print("CURRENT STATE: ");
    Serial.println(currentState);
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

  // How to use the device (the camera is not shown on screen)
  tft.drawRoundRect(15, 65, 290, 95, 8, WHITE);

  tft.setCursor(67, 95);
  tft.print("Short press: sign to the camera");

  tft.setCursor(94, 115);
  tft.print("Hold button: emergency");

  tft.setCursor(55, 135);
  tft.print("Touch LISTEN when the doctor speaks");

  // Four 72 px buttons: YES, NO, LISTEN, REPEAT
  // (touch areas in readTouchscreen use the same x ranges)

  // YES
  tft.fillRoundRect(7, 180, 72, 50, 8, GREEN);
  tft.setTextColor(BLACK);
  tft.setTextSize(2);
  tft.setCursor(25, 197);
  tft.print("YES");

  // NO
  tft.fillRoundRect(85, 180, 72, 50, 8, RED);
  tft.setTextColor(WHITE);
  tft.setCursor(109, 197);
  tft.print("NO");

  // LISTEN
  tft.fillRoundRect(163, 180, 72, 50, 8, CYAN);
  tft.setTextColor(BLACK);
  tft.setTextSize(1);
  tft.setCursor(181, 200);
  tft.print("LISTEN");

  // REPEAT
  tft.fillRoundRect(241, 180, 72, 50, 8, LIGHT_BLUE);
  tft.setCursor(259, 200);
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

  tft.setCursor(82, 15);
  tft.print("SIGN LANGUAGE");

  // The camera is only used by the Pi to read signs; no video here.
  tft.setTextSize(4);
  tft.setCursor(64, 85);
  tft.print("SIGN NOW");

  tft.setTextSize(2);
  tft.setCursor(70, 135);
  tft.print("YES, NO or HELP");

  tft.setTextSize(1);
  tft.setCursor(64, 180);
  tft.print("Closes after 1 min without hands");

  tft.setCursor(76, 200);
  tft.print("Press button again to return");
}

// A recognised sign, drawn in the middle of the sign screen. Sign mode stays
// on, so the patient can sign the next phrase.
void drawSignResult(const String &phrase) {

  if (!screenReady) return;

  tft.fillRect(0, 60, 320, 115, DARK_BLUE);   // y 60-175: between title and notice

  tft.setTextColor(CYAN);
  tft.setTextSize(2);
  tft.setCursor(20, 70);
  tft.print("You said:");

  tft.setTextColor(WHITE);
  drawWrapped(phrase, 20, 100, 306, 158, 3);

  tft.setTextSize(1);
  tft.setCursor(73, 163);
  tft.print("Sign again for another phrase");

  Serial.println("SIGN_OK");
}

// Footer on the sign screen: text from the Pi is waiting.
void drawMessageWaiting() {

  if (!screenReady) return;

  tft.fillRect(0, 195, 320, 20, DARK_BLUE);
  tft.setTextColor(WHITE);
  tft.setTextSize(1);
  tft.setCursor(61, 200);
  tft.print("New message: press button to read");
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
  tft.print("Touch screen or hold button to stop");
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

// Text from the Raspberry Pi: doctor speech, a phrase or a notice.
// Size 2 text (5 lines of 24 characters) above a BACK button.
void drawTextScreen(const String &message) {

  if (!screenReady) return;

  tft.fillScreen(DARK_BLUE);
  tft.setTextColor(WHITE);
  tft.setTextSize(2);
  tft.setCursor(12, 12);
  tft.print("Hear Me, See Me");
  tft.drawFastHLine(12, 42, 296, LIGHT_BLUE);

  drawWrapped(message, 14, 56, 306, 180, 2);

  // BACK (touch area in readTouchscreen: x 110-210, y 185-230)
  tft.fillRoundRect(110, 185, 100, 45, 8, LIGHT_BLUE);
  tft.setTextColor(BLACK);
  tft.setTextSize(2);
  tft.setCursor(136, 200);
  tft.print("BACK");

  Serial.println("TEXT_OK");
}

// Prints `message` word by word between x0 and xMax, starting at y0, for as
// many lines as fit above yMax. Words longer than a line are split.
void drawWrapped(const String &message, int x0, int y0, int xMax, int yMax,
                 uint8_t size) {

  const int charW = 6 * size;
  const int charH = 8 * size;
  const int lineH = charH + 6;
  const int cols = (xMax - x0) / charW;

  int col = 0;
  int y = y0;
  unsigned int i = 0;

  tft.setTextSize(size);

  while (i < message.length()) {

    while (i < message.length() && message[i] == ' ') i++;

    unsigned int end = i;
    while (end < message.length() && message[end] != ' ') end++;

    int len = end - i;
    if (len == 0) break;

    if (col > 0 && col + 1 + len > cols) {
      col = 0;                       // word does not fit: next line
      y += lineH;
    } else if (col > 0) {
      col++;                         // space between words
    }

    for (; i < end; i++) {
      if (col >= cols) {
        col = 0;
        y += lineH;
      }
      if (y + charH > yMax) return;  // no more room
      tft.setCursor(x0 + col * charW, y);
      tft.print(message[i]);
      col++;
    }
  }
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
