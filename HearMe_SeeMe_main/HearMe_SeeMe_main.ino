/*
  HEAR ME, SEE ME
  Group 4 Project
  Arduino MEGA 2560 - Screen, touch, button and alarm

  The Mega draws every screen and reads the touch panel and the button.
  The Raspberry Pi does the heavy work (speech, sign reading, sound) and
  talks to the Mega with text lines over USB serial (1 000 000 baud).

  Mega -> Pi  (one line each)
    EVENT,YES / EVENT,NO / EVENT,REPEAT          touch on the home screen
    EVENT,LISTEN / EVENT,LISTEN_STOP             live transcription on / off
    EVENT,CAMERA_START / EVENT,CAMERA_STOP       sign mode on / off
    EVENT,EMERGENCY_START / EVENT,EMERGENCY_STOP
    SYSTEM READY                                 after the welcome screen

  Pi -> Mega
    SAY:<KEY>|<text>        a phrase (YES, NO, HELP, PAIN, WATER, TOILET): result on the sign
                            screen, otherwise the phrase screen
    LIVE:<final>|<partial>  live transcript (final text white, partial grey)
    LISTEN_END:<note>       transcription finished (note may be empty)
    STATUS:<text>           small status line on the sign or listen screen
    TEXT:<message>          a notice with a BACK button
    CAMERA_STOP             leave sign mode
    EMERGENCY_START         start the alarm (open hand held for 3 s)
*/

#include <MCUFRIEND_kbv.h>
#include <Adafruit_GFX.h>
#include <TouchScreen.h>
#include <Fonts/FreeSans9pt7b.h>
#include <Fonts/FreeSans12pt7b.h>
#include <Fonts/FreeSansBold9pt7b.h>
#include <Fonts/FreeSansBold18pt7b.h>

// ==================================================
// 1. HARDWARE
// ==================================================

MCUFRIEND_kbv tft;

const int BUTTON_PIN = 43;
const int BUZZER_PIN = 47;
const int MOTOR_PIN = 45;
const int RED_PIN = 49;
const int GREEN_PIN = 51;
const int BLUE_PIN = 53;

// Touchscreen pins (WPSH412 / MCUFRIEND shield)
const int XP = 8;
const int YP = A3;
const int XM = A2;
const int YM = 9;

TouchScreen ts = TouchScreen(XP, YP, XM, YM, 300);

// true = screen turned 180 degrees (image and touch). false = original.
const bool SCREEN_FLIPPED = true;

// RGB LED wiring. Common anode (long leg to 5 V): a colour lights when its pin
// is LOW. If the start-up test is not red -> green -> blue, set this to false.
const bool LED_COMMON_ANODE = true;

// Touch calibration (provisional)
const int TS_MINX = 120;
const int TS_MAXX = 900;
const int TS_MINY = 70;
const int TS_MAXY = 920;

// ==================================================
// 2. COLOURS (RGB565)
// ==================================================

#define RGB(r, g, b) (uint16_t)((((r) & 0xF8) << 8) | (((g) & 0xFC) << 3) | ((b) >> 3))

const uint16_t C_BG     = RGB(15, 23, 42);     // page background (navy)
const uint16_t C_CARD   = RGB(30, 41, 59);     // cards
const uint16_t C_CARD2  = RGB(51, 65, 85);     // neutral buttons
const uint16_t C_TEXT   = 0xFFFF;
const uint16_t C_MUTED  = RGB(148, 163, 184);
const uint16_t C_GREEN  = RGB(22, 163, 74);
const uint16_t C_RED    = RGB(220, 38, 38);
const uint16_t C_AMBER  = RGB(217, 119, 6);
const uint16_t C_BLUE   = RGB(37, 99, 235);
const uint16_t C_TEAL   = RGB(13, 148, 136);
const uint16_t C_VIOLET = RGB(124, 58, 237);
const uint16_t C_CYAN   = RGB(8, 145, 178);
const uint16_t C_PINK   = RGB(219, 39, 119);
const uint16_t C_LIGHT  = RGB(203, 213, 225);  // text still being written

// ==================================================
// 3. LAYOUT (320 x 240, landscape)
// ==================================================

struct Box { int x, y, w, h; };

// RGB LED colours (declared here so the Arduino tools see it before any function).
enum LedColour { LED_OFF, LED_RED, LED_GREEN, LED_BLUE, LED_YELLOW, LED_CYAN,
                 LED_MAGENTA, LED_WHITE };


const Box TILE_YES    = {10, 44, 147, 92};
const Box TILE_NO     = {163, 44, 147, 92};
const Box TILE_LISTEN = {10, 144, 96, 66};
const Box TILE_SIGNS  = {112, 144, 96, 66};
const Box TILE_REPEAT = {214, 144, 96, 66};

const Box CARD_FULL   = {10, 42, 300, 156};    // listen, phrase and text screens
const Box CARD_GUIDE  = {10, 42, 122, 156};    // sign screen, left
const Box CARD_RESULT = {138, 42, 172, 156};   // sign screen, right
const Box BTN_BOTTOM  = {100, 204, 120, 32};   // STOP / BACK

// Two strings laid out as one text: `a` in white, then `b` in grey
// (declared here so the Arduino tools can see it before any function uses it).
struct Flow {
  const char *a;
  const char *b;
  int lenA, lenB;
  int len() const { return lenB ? lenA + 1 + lenB : lenA; }
  char at(int i) const {
    if (i < lenA) return a[i];
    if (i == lenA) return ' ';
    return b[i - lenA - 1];
  }
};

bool inBox(const Box &b, int x, int y) {
  return x >= b.x && x < b.x + b.w && y >= b.y && y < b.y + b.h;
}

// ==================================================
// 4. STATES
// ==================================================

enum SystemState {
  STARTUP,
  WELCOME,
  IDLE,             // home screen
  CAMERA_MODE,      // sign language: the Pi reads signs from the camera
  LISTEN_MODE,      // live transcript of the doctor
  PHRASE_MODE,      // big YES / NO / HELP card
  TEXT_MODE,        // a notice from the Pi, with BACK
  EMERGENCY_MODE
};

SystemState currentState = STARTUP;
bool screenReady = false;

bool listenActive = false;        // the Pi is still transcribing
uint16_t resultColour = 0;        // background behind the sign status line

// ==================================================
// 5. TIMING
// ==================================================

const unsigned long WELCOME_DURATION = 4000;
const unsigned long PHRASE_DURATION = 5000;   // phrase screen returns home after this
const unsigned long LONG_PRESS_TIME = 1500;
const unsigned long VERY_LONG_PRESS_TIME = 4000;   // emergency while listening
const unsigned long DEBOUNCE_TIME = 40;
const unsigned long BUZZER_INTERVAL = 250;
const unsigned long MOTOR_INTERVAL = 300;
const unsigned long LED_INTERVAL = 250;

unsigned long welcomeStart = 0;
unsigned long phraseStart = 0;
unsigned long buttonPressStart = 0;
unsigned long lastButtonChange = 0;
unsigned long previousBuzzerMillis = 0;
unsigned long previousMotorMillis = 0;
unsigned long previousLedMillis = 0;
unsigned long previousTouchMillis = 0;
int welcomeDrawn = 0;

// ==================================================
// 6. BUTTON, ALARM AND TEXT BUFFERS
// ==================================================

bool lastButtonReading = HIGH;
bool stableButtonState = HIGH;
bool buttonWasHandled = false;

bool buzzerState = false;
bool motorState = false;
bool ledState = false;

// Notice from the Pi that arrives during an emergency or sign mode: shown later.
char pendingText[121];
bool hasPendingText = false;

// After a touch changes the screen, wait until the finger lifts.
bool touchNeedsRelease = false;

// Serial line from the Pi, collected without blocking the loop.
char rxLine[320];
uint16_t rxLen = 0;

// RGB LED (only on/off per colour: these pins have no PWM, so 7 colours).
//   start-up: red, green, blue test     home: short green blink every 3 s
//   sign mode: cyan (camera on)          listening: blue
//   a phrase is said: its colour for 2 s
//   HELP / PAIN / WATER / TOILET: keeps blinking in that colour until
//   someone touches the screen (a silent call light for the nurse)
//   emergency: fast red blink
LedColour ledNow = LED_WHITE;       // what the LED shows (forces the first write)
LedColour flashColour = LED_OFF;
unsigned long flashUntil = 0;
LedColour requestColour = LED_OFF;  // pending request, until a touch
char requestKey[8] = "";

// Live transcript shown on the listen screen.
char liveFinal[241];
char livePartial[141];

// ==================================================
// 7. SETUP AND LOOP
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
  Serial.println("HEAR ME, SEE ME - GROUP 4");

  startupChecks();
}

void startupChecks() {

  // The button must be released at power-on (a stuck button would start the
  // alarm by itself).
  bool buttonOK = false;
  for (int attempt = 1; attempt <= 3; attempt++) {
    if (digitalRead(BUTTON_PIN) == HIGH) {
      buttonOK = true;
      break;
    }
    delay(100);
  }

  uint16_t screenID = 0;
  for (int attempt = 1; attempt <= 3; attempt++) {
    screenID = tft.readID();
    if (screenID != 0xD3D3 && screenID != 0xFFFF && screenID != 0x0000) {
      tft.begin(screenID);
      tft.setRotation(SCREEN_FLIPPED ? 3 : 1);
      screenReady = true;
      break;
    }
    delay(300);
  }

  Serial.println(buttonOK ? "Button: OK" : "Button: WARNING (pressed or stuck)");
  Serial.print("Screen: ");
  if (screenReady) {
    Serial.print("OK, ID 0x");
    Serial.println(screenID, HEX);
    drawWelcomeScreen();
  } else {
    Serial.println("WARNING (serial only)");
  }

  currentState = WELCOME;
  welcomeStart = millis();
}

void loop() {

  readButton();
  readSerialCommands();
  if (currentState != EMERGENCY_MODE) updateLed();

  switch (currentState) {

    case WELCOME:
      updateWelcomeBar();
      if (millis() - welcomeStart >= WELCOME_DURATION) {
        Serial.println("SYSTEM READY");
        goHome();
      }
      break;

    case PHRASE_MODE:
      if (millis() - phraseStart >= PHRASE_DURATION) {
        goHome();
        break;
      }
      readTouchscreen();
      break;

    case IDLE:
    case CAMERA_MODE:
    case LISTEN_MODE:
    case TEXT_MODE:
      readTouchscreen();
      break;

    case EMERGENCY_MODE:
      runEmergencyAlarm();
      if (screenTouched()) endEmergency();
      break;

    default:
      break;
  }
}

// ==================================================
// 8. BUTTON
// SHORT PRESS: home/other screens -> LISTEN, LISTEN <-> SIGNS
//              (back to home only with the screen's BACK / STOP)
// LONG PRESS (1.5 s): emergency on / off
//   in LISTEN: released between 1.5 and 4 s -> "Can you repeat, please?"
//              and the transcript starts again; held 4 s -> emergency
// ==================================================

void readButton() {

  bool reading = digitalRead(BUTTON_PIN);

  if (reading != lastButtonReading) {
    lastButtonChange = millis();
    lastButtonReading = reading;
  }

  if (millis() - lastButtonChange < DEBOUNCE_TIME) return;

  bool listening = currentState == LISTEN_MODE;

  if (reading != stableButtonState) {
    stableButtonState = reading;
    if (stableButtonState == LOW) {
      buttonPressStart = millis();     // a new press starts now
      buttonWasHandled = false;
    } else if (!buttonWasHandled) {
      unsigned long held = millis() - buttonPressStart;
      buttonWasHandled = true;
      if (held < LONG_PRESS_TIME) shortPress();
      else if (listening) askToRepeat();          // released before 4 s
    }
  }

  if (stableButtonState == LOW && !buttonWasHandled) {
    unsigned long held = millis() - buttonPressStart;   // measured after the press began
    unsigned long limit = listening ? VERY_LONG_PRESS_TIME : LONG_PRESS_TIME;
    if (held >= limit) {
      buttonWasHandled = true;
      if (currentState == EMERGENCY_MODE) endEmergency();
      else activateEmergencyMode();
    }
  }
}

void shortPress() {
  if (currentState == EMERGENCY_MODE || currentState == WELCOME) return;
  if (currentState == LISTEN_MODE) {
    toggleCameraMode();                    // LISTEN -> SIGNS (stops listening)
  } else if (currentState == CAMERA_MODE) {
    Serial.println("EVENT,CAMERA_STOP");   // SIGNS -> LISTEN
    startListening();
  } else {
    startListening();                      // home or any other screen -> LISTEN
  }
}

// Long press while listening: the patient asks the doctor to say it again.
// The Pi plays the phrase and starts a fresh transcript.
void askToRepeat() {
  liveFinal[0] = '\0';
  livePartial[0] = '\0';
  listenActive = true;
  flashColour = LED_CYAN;
  flashUntil = millis() + 2000;
  Serial.println("EVENT,REPEAT_LISTEN");
  drawListenScreen();
  drawListenStatus("Asked to repeat");
}

// ==================================================
// 9. MODES
// ==================================================

void goHome() {
  currentState = IDLE;
  drawHomeScreen();
}

void stopListening() {
  if (listenActive) {
    listenActive = false;
    Serial.println("EVENT,LISTEN_STOP");
  }
}

void toggleCameraMode() {

  if (currentState == EMERGENCY_MODE || currentState == WELCOME) return;

  if (currentState == CAMERA_MODE) {
    Serial.println("EVENT,CAMERA_STOP");
    showPendingOrHome();
    return;
  }

  stopListening();
  currentState = CAMERA_MODE;
  Serial.println("EVENT,CAMERA_START");
  drawSignScreen();
}

void startListening() {
  liveFinal[0] = '\0';
  livePartial[0] = '\0';
  listenActive = true;
  currentState = LISTEN_MODE;
  Serial.println("EVENT,LISTEN");
  drawListenScreen();
}

// A phrase was said: flash its colour; a request keeps blinking until a touch.
void noteSaid(const char *key) {
  LedColour c = ledColourFor(key);
  flashColour = c;
  flashUntil = millis() + 2000;
  if (strcmp(key, "HELP") == 0 || strcmp(key, "PAIN") == 0 ||
      strcmp(key, "WATER") == 0 || strcmp(key, "TOILET") == 0) {
    requestColour = c;
    strncpy(requestKey, key, sizeof(requestKey) - 1);
    requestKey[sizeof(requestKey) - 1] = '\0';
  }
}

void showPhrase(const char *key, const char *text) {
  noteSaid(key);
  currentState = PHRASE_MODE;
  phraseStart = millis();
  drawPhraseScreen(key, text);
}

void activateEmergencyMode() {

  listenActive = false;            // the Pi stops listening on EMERGENCY_START
  currentState = EMERGENCY_MODE;
  buzzerState = motorState = ledState = false;
  previousBuzzerMillis = previousMotorMillis = previousLedMillis = millis();

  Serial.println("EVENT,EMERGENCY_START");
  drawEmergencyScreen();
}

void runEmergencyAlarm() {

  unsigned long now = millis();

  if (now - previousBuzzerMillis >= BUZZER_INTERVAL) {
    previousBuzzerMillis = now;
    buzzerState = !buzzerState;
    if (buzzerState) tone(BUZZER_PIN, 2500);
    else noTone(BUZZER_PIN);
  }

  if (now - previousMotorMillis >= MOTOR_INTERVAL) {
    previousMotorMillis = now;
    motorState = !motorState;
    digitalWrite(MOTOR_PIN, motorState ? HIGH : LOW);
  }

  if (now - previousLedMillis >= LED_INTERVAL) {
    previousLedMillis = now;
    ledState = !ledState;
    ledWrite(ledState ? LED_RED : LED_OFF);
  }
}

void endEmergency() {
  allOutputsOff();
  buzzerState = motorState = ledState = false;
  Serial.println("EVENT,EMERGENCY_STOP");
  touchNeedsRelease = true;
  showPendingOrHome();
}

void showPendingOrHome() {
  if (hasPendingText) {
    hasPendingText = false;
    showText(pendingText);
  } else {
    goHome();
  }
}

void showText(const char *message) {
  if (!screenReady) {
    currentState = IDLE;
    return;
  }
  currentState = TEXT_MODE;
  drawTextScreen(message);
}

// ==================================================
// 10. TOUCH
// ==================================================

// Returns true and the screen position when the panel is pressed.
bool readTouchPoint(int &x, int &y) {

  TSPoint p = ts.getPoint();
  pinMode(XM, OUTPUT);              // restore the pins shared with the screen
  pinMode(YP, OUTPUT);

  if (p.z < 10 || p.z > 1000) return false;

  x = map(p.y, TS_MINY, TS_MAXY, 0, tft.width());
  y = map(p.x, TS_MINX, TS_MAXX, 0, tft.height());
  if (SCREEN_FLIPPED) {
    x = tft.width() - 1 - x;
    y = tft.height() - 1 - y;
  }
  x = constrain(x, 0, tft.width() - 1);
  y = constrain(y, 0, tft.height() - 1);
  return true;
}

void readTouchscreen() {

  if (!screenReady) return;
  if (millis() - previousTouchMillis < 150) return;

  int x, y;
  bool pressed = readTouchPoint(x, y);

  if (touchNeedsRelease) {
    if (!pressed) touchNeedsRelease = false;
    return;
  }
  if (!pressed) return;

  previousTouchMillis = millis();
  touchNeedsRelease = true;         // one action per touch

  if (requestColour != LED_OFF) {   // someone came: the request is seen
    requestColour = LED_OFF;
    requestKey[0] = '\0';
    if (currentState == IDLE) drawHeader("READY", C_GREEN);
  }

  switch (currentState) {

    case IDLE:
      if (inBox(TILE_YES, x, y)) {
        Serial.println("EVENT,YES");
        flashBox(TILE_YES, C_GREEN);
        showPhrase("YES", "Yes");
      } else if (inBox(TILE_NO, x, y)) {
        Serial.println("EVENT,NO");
        flashBox(TILE_NO, C_RED);
        showPhrase("NO", "No");
      } else if (inBox(TILE_LISTEN, x, y)) {
        startListening();
      } else if (inBox(TILE_SIGNS, x, y)) {
        toggleCameraMode();
      } else if (inBox(TILE_REPEAT, x, y)) {
        // The patient asks the doctor to say it again.
        Serial.println("EVENT,REPEAT");
        flashBox(TILE_REPEAT, C_CARD2);
        showPhrase("REPEAT", "Can you repeat, please?");
      }
      break;

    case CAMERA_MODE:
      if (inBox(BTN_BOTTOM, x, y)) toggleCameraMode();
      break;

    case LISTEN_MODE:
      if (inBox(BTN_BOTTOM, x, y)) {
        if (listenActive) {
          stopListening();
          finishListen("");
        } else {
          goHome();
        }
      }
      break;

    case PHRASE_MODE:
    case TEXT_MODE:
      if (inBox(BTN_BOTTOM, x, y)) goHome();
      break;

    default:
      break;
  }
}

// Any touch (used to end the emergency alarm).
bool screenTouched() {
  if (!screenReady) return false;
  if (millis() - previousTouchMillis < 150) return false;
  int x, y;
  if (!readTouchPoint(x, y)) return false;
  previousTouchMillis = millis();
  return true;
}

// ==================================================
// 11. SERIAL FROM THE PI
// ==================================================

void readSerialCommands() {

  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      rxLine[rxLen] = '\0';
      rxLen = 0;
      handleCommand(rxLine);
    } else if (c != '\r' && rxLen < sizeof(rxLine) - 1) {
      rxLine[rxLen++] = c;
    }
  }
}

// Copies `src` into `dst` (size n) up to the first `stop` character.
const char *copyUntil(char *dst, size_t n, const char *src, char stop) {
  size_t i = 0;
  while (*src && *src != stop) {
    if (i < n - 1) dst[i++] = *src;
    src++;
  }
  dst[i] = '\0';
  return *src == stop ? src + 1 : src;
}

bool startsWith(const char *s, const char *prefix) {
  return strncmp(s, prefix, strlen(prefix)) == 0;
}

void handleCommand(char *cmd) {

  // trim
  while (*cmd == ' ') cmd++;
  int n = strlen(cmd);
  while (n > 0 && cmd[n - 1] == ' ') cmd[--n] = '\0';
  if (n == 0) return;

  if (startsWith(cmd, "SAY:")) {
    char key[8], text[60];
    copyUntil(text, sizeof(text), copyUntil(key, sizeof(key), cmd + 4, '|'), '\n');
    if (currentState == CAMERA_MODE) {
      noteSaid(key);
      drawSignResult(key, text);
    }
    else if (currentState != EMERGENCY_MODE && currentState != WELCOME) showPhrase(key, text);
    return;
  }

  if (startsWith(cmd, "LIVE:")) {
    if (currentState == EMERGENCY_MODE || currentState == CAMERA_MODE ||
        currentState == WELCOME) return;
    copyUntil(livePartial, sizeof(livePartial),
              copyUntil(liveFinal, sizeof(liveFinal), cmd + 5, '|'), '\n');
    if (currentState != LISTEN_MODE) {      // e.g. REPEAT of the doctor's text
      currentState = LISTEN_MODE;
      drawListenScreen();
    }
    drawTranscript();
    return;
  }

  if (startsWith(cmd, "LISTEN_END:")) {
    if (currentState == LISTEN_MODE) finishListen(cmd + 11);
    listenActive = false;
    return;
  }

  if (startsWith(cmd, "STATUS:")) {
    if (currentState == CAMERA_MODE) drawSignStatus(cmd + 7);
    else if (currentState == LISTEN_MODE) drawListenStatus(cmd + 7);
    return;
  }

  if (startsWith(cmd, "TEXT:")) {
    // Never interrupt the alarm or the patient's signing.
    if (currentState == EMERGENCY_MODE || currentState == CAMERA_MODE) {
      strncpy(pendingText, cmd + 5, sizeof(pendingText) - 1);
      pendingText[sizeof(pendingText) - 1] = '\0';
      hasPendingText = true;
      if (currentState == CAMERA_MODE) drawSignStatus("New message: press STOP to read");
      return;
    }
    if (currentState != WELCOME) showText(cmd + 5);
    return;
  }

  if (strcmp(cmd, "EMERGENCY_START") == 0) {
    if (currentState != EMERGENCY_MODE && currentState != WELCOME) activateEmergencyMode();
    return;
  }

  if (strcmp(cmd, "CAMERA_STOP") == 0) {
    if (currentState == CAMERA_MODE) showPendingOrHome();
    return;
  }

  if (strcmp(cmd, "STATUS") == 0) {
    Serial.print("CURRENT STATE: ");
    Serial.println(currentState);
  }
}

// ==================================================
// 12. TEXT HELPERS (free fonts)
// ==================================================

// Width in pixels of the first `len` characters of `s` in `font`.
int textWidth(const GFXfont *font, const char *s, int len = -1) {
  if (font == NULL) return (len < 0 ? strlen(s) : len) * 6;
  uint8_t first = pgm_read_byte(&font->first);
  uint8_t last = pgm_read_byte(&font->last);
  GFXglyph *glyphs = (GFXglyph *)pgm_read_ptr(&font->glyph);
  int w = 0;
  for (int i = 0; s[i] && (len < 0 || i < len); i++) {
    uint8_t c = s[i];
    if (c < first || c > last) c = '?';
    w += pgm_read_byte(&glyphs[c - first].xAdvance);
  }
  return w;
}

// Prints `s` in `font` with its baseline at y. Built-in font (NULL): y is the top.
void drawText(const GFXfont *font, const char *s, int x, int y, uint16_t colour,
              uint8_t size = 1) {
  tft.setFont(font);
  tft.setTextSize(size);
  tft.setTextColor(colour);
  tft.setCursor(x, y);
  tft.print(s);
  tft.setFont(NULL);
  tft.setTextSize(1);
}

void drawCentered(const GFXfont *font, const char *s, int cx, int y, uint16_t colour,
                  uint8_t size = 1) {
  drawText(font, s, cx - textWidth(font, s) * size / 2, y, colour, size);
}

// ---- word flow for the transcript and notices ---------------------------
// Two strings are laid out as one text: `a` in white, then `b` in grey.
// The text starts at character `start` of the joined text.


const GFXfont *FLOW_FONT = &FreeSans12pt7b;
const int FLOW_LINE = 26;

// Lays the words out from `start`; draws them when `draw` is set.
// Returns the number of lines used.
int flowText(const Flow &f, int start, int x0, int x1, int yBase, int maxLines,
             bool draw) {

  int spaceW = textWidth(FLOW_FONT, " ");
  int total = f.len();
  int i = start, line = 0, x = x0;
  char word[40];

  if (draw) tft.setFont(FLOW_FONT);

  while (i < total) {
    while (i < total && f.at(i) == ' ') i++;
    if (i >= total) break;

    int startWord = i, n = 0;
    while (i < total && f.at(i) != ' ') {
      if (n < (int)sizeof(word) - 1) word[n++] = f.at(i);
      i++;
    }
    word[n] = '\0';

    int w = textWidth(FLOW_FONT, word);
    if (x > x0 && x + w > x1) {        // next line
      line++;
      x = x0;
    }
    if (line >= maxLines) return maxLines + 1;

    if (draw) {
      tft.setTextColor(startWord < f.lenA ? C_TEXT : C_LIGHT);
      tft.setCursor(x, yBase + line * FLOW_LINE);
      tft.print(word);
    }
    x += w + spaceW;
  }
  if (draw) tft.setFont(NULL);
  return x > x0 ? line + 1 : line;
}

// Draws the text so its END is visible: older words are dropped if needed.
void drawFlowTail(const Flow &f, int x0, int x1, int yBase, int maxLines) {
  int total = f.len();
  int start = 0;
  while (start < total && flowText(f, start, x0, x1, yBase, maxLines, false) > maxLines) {
    while (start < total && f.at(start) != ' ') start++;   // skip one word
    while (start < total && f.at(start) == ' ') start++;
  }
  flowText(f, start, x0, x1, yBase, maxLines, true);
}

// ==================================================
// 13. DRAWING PIECES
// ==================================================

void drawHeader(const char *pill, uint16_t pillColour) {
  tft.fillRect(0, 0, 320, 36, C_BG);
  drawText(&FreeSansBold9pt7b, "Hear Me, See Me", 12, 24, C_TEXT);
  tft.drawFastHLine(0, 35, 320, C_CARD);
  if (pill) {
    int w = strlen(pill) * 6 + 22;
    int x = 310 - w;
    tft.fillRoundRect(x, 9, w, 18, 9, pillColour);
    tft.fillCircle(x + 9, 18, 3, C_TEXT);
    drawText(NULL, pill, x + 16, 14, C_TEXT);
  }
}

void drawButton(const Box &b, const char *label, uint16_t fill) {
  tft.fillRoundRect(b.x, b.y, b.w, b.h, 10, fill);
  drawCentered(&FreeSansBold9pt7b, label, b.x + b.w / 2, b.y + b.h / 2 + 6, C_TEXT);
}

// Short highlight so the patient sees the touch was taken.
void flashBox(const Box &b, uint16_t colour) {
  tft.drawRoundRect(b.x, b.y, b.w, b.h, 12, C_TEXT);
  tft.drawRoundRect(b.x + 1, b.y + 1, b.w - 2, b.h - 2, 11, C_TEXT);
  delay(90);
  tft.drawRoundRect(b.x, b.y, b.w, b.h, 12, colour);
  tft.drawRoundRect(b.x + 1, b.y + 1, b.w - 2, b.h - 2, 11, colour);
}

void iconMic(int cx, int cy, uint16_t c) {
  tft.fillRoundRect(cx - 5, cy - 13, 11, 18, 5, c);
  tft.drawCircleHelper(cx, cy - 2, 10, 0x4 | 0x8, c);
  tft.drawCircleHelper(cx, cy - 2, 9, 0x4 | 0x8, c);
  tft.drawFastVLine(cx, cy + 8, 4, c);
  tft.drawFastHLine(cx - 6, cy + 12, 13, c);
}

void iconHand(int cx, int cy, uint16_t c) {
  tft.fillRoundRect(cx - 9, cy - 2, 18, 15, 5, c);           // palm
  for (int i = 0; i < 4; i++) {                              // fingers
    tft.fillRoundRect(cx - 9 + i * 5, cy - 13 + (i == 0 || i == 3 ? 3 : 0), 4, 14, 2, c);
  }
  tft.fillRoundRect(cx - 15, cy, 8, 5, 2, c);                // thumb
}

void iconRepeat(int cx, int cy, uint16_t c, uint16_t bg) {
  tft.drawCircle(cx, cy, 11, c);
  tft.drawCircle(cx, cy, 10, c);
  tft.drawCircle(cx, cy, 9, c);
  tft.fillRect(cx + 1, cy - 13, 13, 9, bg);                  // gap at the top right
  tft.fillTriangle(cx, cy - 16, cx, cy - 4, cx + 8, cy - 10, c);
}

void drawTile(const Box &b, uint16_t fill, const char *label, int icon) {
  int cx = b.x + b.w / 2;
  tft.fillRoundRect(b.x, b.y, b.w, b.h, 12, fill);
  if (icon == 0) iconMic(cx, b.y + 24, C_TEXT);
  else if (icon == 1) iconHand(cx + 2, b.y + 24, C_TEXT);
  else iconRepeat(cx, b.y + 24, C_TEXT, fill);
  drawCentered(&FreeSansBold9pt7b, label, cx, b.y + b.h - 10, C_TEXT);
}

uint16_t colourFor(const char *key) {
  if (strcmp(key, "YES") == 0) return C_GREEN;
  if (strcmp(key, "NO") == 0) return C_RED;
  if (strcmp(key, "HELP") == 0) return C_AMBER;
  if (strcmp(key, "PAIN") == 0) return C_VIOLET;
  if (strcmp(key, "WATER") == 0) return C_CYAN;
  if (strcmp(key, "TOILET") == 0) return C_PINK;
  if (strcmp(key, "REPEAT") == 0) return C_CARD2;
  return C_BLUE;
}

// ==================================================
// 14. SCREENS
// ==================================================

void drawWelcomeScreen() {
  welcomeDrawn = 0;
  tft.fillScreen(C_BG);
  tft.fillCircle(160, 70, 32, C_TEAL);
  iconMic(160, 72, C_TEXT);
  drawCentered(&FreeSansBold18pt7b, "Hear Me, See Me", 160, 140, C_TEXT);
  drawCentered(&FreeSans9pt7b, "Group 4  |  DPE 2026/27", 160, 166, C_MUTED);
  tft.drawRoundRect(80, 196, 160, 10, 5, C_CARD2);
}

// Loading bar on the welcome screen.
void updateWelcomeBar() {
  if (!screenReady) return;
  int w = (long)(millis() - welcomeStart) * 156 / WELCOME_DURATION;
  if (w > 156) w = 156;
  if (w > welcomeDrawn) {
    tft.fillRoundRect(82, 198, w, 6, 3, C_TEAL);
    welcomeDrawn = w;
  }
}

void drawHomeScreen() {
  if (!screenReady) return;
  tft.fillScreen(C_BG);
  if (requestColour != LED_OFF) drawHeader(requestKey, colourFor(requestKey));
  else drawHeader("READY", C_GREEN);

  tft.fillRoundRect(TILE_YES.x, TILE_YES.y, TILE_YES.w, TILE_YES.h, 12, C_GREEN);
  drawCentered(&FreeSansBold18pt7b, "YES", TILE_YES.x + TILE_YES.w / 2, 100, C_TEXT);
  drawCentered(NULL, "Tap to answer", TILE_YES.x + TILE_YES.w / 2, 114, C_TEXT);

  tft.fillRoundRect(TILE_NO.x, TILE_NO.y, TILE_NO.w, TILE_NO.h, 12, C_RED);
  drawCentered(&FreeSansBold18pt7b, "NO", TILE_NO.x + TILE_NO.w / 2, 100, C_TEXT);
  drawCentered(NULL, "Tap to answer", TILE_NO.x + TILE_NO.w / 2, 114, C_TEXT);

  drawTile(TILE_LISTEN, C_BLUE, "LISTEN", 0);
  drawTile(TILE_SIGNS, C_TEAL, "SIGNS", 1);
  drawTile(TILE_REPEAT, C_CARD2, "REPEAT", 2);

  tft.fillCircle(16, 225, 3, C_RED);
  drawText(NULL, "Hold the button for an emergency", 26, 222, C_MUTED);
}

// ---- sign language ------------------------------------------------------

// One line of the sign guide: colour dot, phrase key and the hand shape.
void drawGuideRow(int y, const char *key, const char *hint) {
  tft.fillCircle(CARD_GUIDE.x + 14, y + 7, 6, colourFor(key));
  drawText(NULL, key, CARD_GUIDE.x + 26, y, C_TEXT);
  drawText(NULL, hint, CARD_GUIDE.x + 26, y + 9, C_MUTED);
}

void drawResultIdle() {
  const Box &c = CARD_RESULT;
  resultColour = C_CARD;
  tft.fillRoundRect(c.x, c.y, c.w, c.h, 12, C_CARD);
  int cx = c.x + c.w / 2;
  iconHand(cx + 2, c.y + 50, C_MUTED);
  drawCentered(&FreeSans9pt7b, "Show a sign", cx, c.y + 92, C_TEXT);
  drawCentered(NULL, "to the camera", cx, c.y + 102, C_MUTED);
}

void drawSignScreen() {
  if (!screenReady) return;
  tft.fillScreen(C_BG);
  drawHeader("CAMERA ON", C_TEAL);

  const Box &g = CARD_GUIDE;
  tft.fillRoundRect(g.x, g.y, g.w, g.h, 12, C_CARD);
  drawText(NULL, "SIGNS", g.x + 12, g.y + 8, C_MUTED);
  drawGuideRow(g.y + 22, "YES", "thumb up");
  drawGuideRow(g.y + 44, "NO", "thumb down");
  drawGuideRow(g.y + 66, "HELP", "open (3s alarm)");
  drawGuideRow(g.y + 88, "PAIN", "fist");
  drawGuideRow(g.y + 110, "WATER", "point up");
  drawGuideRow(g.y + 132, "TOILET", "victory (V)");

  drawResultIdle();
  drawSignStatus("Looking for hands...");
  drawButton(BTN_BOTTOM, "STOP", C_CARD2);
}

// Status line at the bottom of the result card.
void drawSignStatus(const char *text) {
  if (!screenReady) return;
  const Box &c = CARD_RESULT;
  tft.fillRect(c.x + 8, c.y + c.h - 24, c.w - 16, 14, resultColour);
  char line[28];
  strncpy(line, text, sizeof(line) - 1);
  line[sizeof(line) - 1] = '\0';
  drawCentered(NULL, line, c.x + c.w / 2, c.y + c.h - 20,
               resultColour == C_CARD ? C_MUTED : C_TEXT);
}

// A recognised sign: the result card takes the sign's colour.
void drawSignResult(const char *key, const char *text) {
  if (!screenReady) return;
  const Box &c = CARD_RESULT;
  int cx = c.x + c.w / 2;
  resultColour = colourFor(key);
  tft.fillRoundRect(c.x, c.y, c.w, c.h, 12, resultColour);
  drawCentered(NULL, "YOU SAID", cx, c.y + 14, C_TEXT);
  drawCentered(&FreeSansBold18pt7b, key, cx, c.y + 70, C_TEXT);
  if (strcmp(key, text) != 0 && strcasecmp(key, text) != 0) {
    drawCentered(&FreeSans9pt7b, text, cx, c.y + 98, C_TEXT);
  }
  drawSignStatus("Sign again for another");
}

// ---- live transcript -----------------------------------------------------

// Listen screen: a status row (coloured dot + words), then the doctor's words.
// While nobody has spoken yet the card says what to do.
const int LISTEN_TEXT_TOP = 36;      // below the status row, inside the card

void drawListenScreen() {
  if (!screenReady) return;
  tft.fillScreen(C_BG);
  drawHeader(listenActive ? "LISTENING" : "DONE", listenActive ? C_RED : C_CARD2);
  const Box &c = CARD_FULL;
  tft.fillRoundRect(c.x, c.y, c.w, c.h, 12, C_CARD);
  tft.drawFastHLine(c.x + 10, c.y + 30, c.w - 20, C_CARD2);
  drawListenStatus(listenActive ? "Speak now" : "Finished");
  drawTranscript();
  drawButton(BTN_BOTTOM, listenActive ? "FINISH" : "BACK", listenActive ? C_RED : C_CARD2);
}

// Status row: red dot while listening, green when finished.
void drawListenStatus(const char *text) {
  if (!screenReady || currentState != LISTEN_MODE) return;
  const Box &c = CARD_FULL;
  tft.fillRect(c.x + 8, c.y + 6, c.w - 16, 22, C_CARD);
  tft.fillCircle(c.x + 18, c.y + 16, 5, listenActive ? C_RED : C_GREEN);
  char line[32];
  strncpy(line, text, sizeof(line) - 1);
  line[sizeof(line) - 1] = '\0';
  drawText(&FreeSansBold9pt7b, line, c.x + 30, c.y + 22, C_TEXT);
}

void drawTranscript() {
  if (!screenReady) return;
  const Box &c = CARD_FULL;
  tft.fillRect(c.x + 6, c.y + LISTEN_TEXT_TOP - 4, c.w - 12, c.h - LISTEN_TEXT_TOP, C_CARD);
  if (liveFinal[0] == '\0' && livePartial[0] == '\0') {      // nothing yet: say what to do
    iconMic(160, c.y + 70, C_MUTED);
    drawCentered(&FreeSans9pt7b, listenActive ? "Doctor: speak towards the device"
                                              : "Nothing was heard",
                 160, c.y + 106, C_TEXT);
    if (listenActive) drawCentered(NULL, "Your words will appear here", 160, c.y + 116, C_MUTED);
    return;
  }
  Flow f = {liveFinal, livePartial, (int)strlen(liveFinal), (int)strlen(livePartial)};
  drawFlowTail(f, c.x + 12, c.x + c.w - 12, c.y + LISTEN_TEXT_TOP + 20, 4);
}

// The Pi stopped transcribing: keep the text, show DONE and BACK.
void finishListen(const char *note) {
  listenActive = false;
  if (!screenReady) return;
  drawHeader("DONE", C_CARD2);
  drawButton(BTN_BOTTOM, "BACK", C_CARD2);
  drawListenStatus(note && note[0] ? note : "Finished - tap BACK");
  if (liveFinal[0] == '\0' && livePartial[0] == '\0') drawTranscript();
}

// ---- phrase, notice and emergency ------------------------------------------

void drawPhraseScreen(const char *key, const char *text) {
  if (!screenReady) return;
  tft.fillScreen(C_BG);
  drawHeader("SPEAKING", C_BLUE);
  const Box &c = CARD_FULL;
  uint16_t colour = colourFor(key);
  tft.fillRoundRect(c.x, c.y, c.w, c.h, 12, colour);
  drawCentered(NULL, "YOU SAID", 160, c.y + 16, C_TEXT);
  drawCentered(&FreeSansBold18pt7b, key, 160, c.y + 84, C_TEXT, 1);
  if (strcasecmp(key, text) != 0) drawCentered(&FreeSans12pt7b, text, 160, c.y + 120, C_TEXT);
  drawCentered(NULL, "Playing on the speaker", 160, c.y + 138, C_TEXT);
  drawButton(BTN_BOTTOM, "BACK", C_CARD2);
}

void drawTextScreen(const char *message) {
  if (!screenReady) return;
  tft.fillScreen(C_BG);
  drawHeader("MESSAGE", C_CARD2);
  const Box &c = CARD_FULL;
  tft.fillRoundRect(c.x, c.y, c.w, c.h, 12, C_CARD);
  Flow f = {message, "", (int)strlen(message), 0};
  drawFlowTail(f, c.x + 14, c.x + c.w - 14, c.y + 34, 5);
  drawButton(BTN_BOTTOM, "BACK", C_CARD2);
}

void drawEmergencyScreen() {
  if (!screenReady) return;
  tft.fillScreen(C_RED);
  tft.fillCircle(160, 62, 26, C_TEXT);
  tft.fillRect(157, 46, 7, 20, C_RED);
  tft.fillRect(157, 70, 7, 7, C_RED);
  drawCentered(&FreeSansBold18pt7b, "EMERGENCY", 160, 130, C_TEXT);
  drawCentered(&FreeSans12pt7b, "The alarm is on", 160, 162, C_TEXT);
  drawCentered(NULL, "Touch the screen or hold the button to stop", 160, 205, C_TEXT);
}

// ==================================================
// 15. OUTPUT HELPERS
// ==================================================

LedColour ledColourFor(const char *key) {
  if (strcmp(key, "YES") == 0) return LED_GREEN;
  if (strcmp(key, "NO") == 0) return LED_RED;
  if (strcmp(key, "HELP") == 0) return LED_YELLOW;
  if (strcmp(key, "PAIN") == 0) return LED_MAGENTA;
  if (strcmp(key, "WATER") == 0) return LED_BLUE;
  if (strcmp(key, "TOILET") == 0) return LED_WHITE;
  return LED_CYAN;                                   // REPEAT and others
}

void ledWrite(LedColour c) {
  if (c == ledNow) return;
  ledNow = c;
  bool r = c == LED_RED || c == LED_YELLOW || c == LED_MAGENTA || c == LED_WHITE;
  bool g = c == LED_GREEN || c == LED_YELLOW || c == LED_CYAN || c == LED_WHITE;
  bool b = c == LED_BLUE || c == LED_CYAN || c == LED_MAGENTA || c == LED_WHITE;
  digitalWrite(RED_PIN, (r != LED_COMMON_ANODE) ? HIGH : LOW);
  digitalWrite(GREEN_PIN, (g != LED_COMMON_ANODE) ? HIGH : LOW);
  digitalWrite(BLUE_PIN, (b != LED_COMMON_ANODE) ? HIGH : LOW);
}

// Called every loop (not during the emergency, which blinks red itself).
void updateLed() {
  unsigned long now = millis();
  if (currentState == WELCOME) {                     // start-up test
    unsigned long t = now - welcomeStart;
    ledWrite(t < 700 ? LED_RED : t < 1400 ? LED_GREEN : t < 2100 ? LED_BLUE : LED_OFF);
    return;
  }
  if ((long)(flashUntil - now) > 0) {
    ledWrite(flashColour);
    return;
  }
  if (requestColour != LED_OFF) {                    // call light: slow blink
    ledWrite(now % 1500 < 700 ? requestColour : LED_OFF);
    return;
  }
  if (currentState == CAMERA_MODE) ledWrite(LED_CYAN);
  else if (currentState == LISTEN_MODE && listenActive) ledWrite(LED_BLUE);
  else ledWrite(now % 3000 < 120 ? LED_GREEN : LED_OFF);  // alive
}

void allLEDsOff() {
  ledWrite(LED_OFF);
}

void allOutputsOff() {
  noTone(BUZZER_PIN);
  digitalWrite(MOTOR_PIN, LOW);
  allLEDsOff();
}
