
const int BUTTON_PIN = 43;
const int BUZZER_PIN = 47;
const int MOTOR_PIN = 45;

// RGB LED
const int RED_PIN = 49;
const int GREEN_PIN = 51;
const int BLUE_PIN = 53;

bool helpActive = false;
bool buzzerState = false;
bool motorState = false;
bool lightState = false;

unsigned long previousBuzzerMillis = 0;
unsigned long previousMotorMillis = 0;
unsigned long previousLightMillis = 0;

// Timing
const unsigned long buzzerInterval = 250;
const unsigned long motorInterval = 300;
const unsigned long lightInterval = 250;

void setup() {
  Serial.begin(9600);

  pinMode(BUTTON_PIN, INPUT_PULLUP);
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(MOTOR_PIN, OUTPUT);

  pinMode(RED_PIN, OUTPUT);
  pinMode(GREEN_PIN, OUTPUT);
  pinMode(BLUE_PIN, OUTPUT);

  // Everything OFF initially
  noTone(BUZZER_PIN);
  digitalWrite(MOTOR_PIN, LOW);

  digitalWrite(RED_PIN, LOW);
  digitalWrite(GREEN_PIN, LOW);
  digitalWrite(BLUE_PIN, LOW);

  Serial.println("========================");
  Serial.println("HELP SYSTEM READY");
  Serial.println("Press the HELP button!");
  Serial.println("========================");
}

void loop() {

  bool buttonPressed = (digitalRead(BUTTON_PIN) == LOW);

  // BUTTON PRESSED
  if (buttonPressed && !helpActive) {
    helpActive = true;

    buzzerState = false;
    motorState = false;
    lightState = false;

    previousBuzzerMillis = millis();
    previousMotorMillis = millis();
    previousLightMillis = millis();

    Serial.println("HELP ACTIVATED!");
  }

  // BUTTON RELEASED
  if (!buttonPressed && helpActive) {
    helpActive = false;

    noTone(BUZZER_PIN);
    digitalWrite(MOTOR_PIN, LOW);

    digitalWrite(RED_PIN, LOW);
    digitalWrite(GREEN_PIN, LOW);
    digitalWrite(BLUE_PIN, LOW);

    buzzerState = false;
    motorState = false;
    lightState = false;

    Serial.println("HELP STOPPED - ALL OFF");
  }

  // HELP SYSTEM ACTIVE
  if (helpActive) {

    unsigned long currentMillis = millis();

    // INTERMITTENT LOUD BUZZER
    if (currentMillis - previousBuzzerMillis >= buzzerInterval) {
      previousBuzzerMillis = currentMillis;
      buzzerState = !buzzerState;

      if (buzzerState) {
        tone(BUZZER_PIN, 2500);
      } else {
        noTone(BUZZER_PIN);
      }
    }

    // INTERMITTENT VIBRATION
    if (currentMillis - previousMotorMillis >= motorInterval) {
      previousMotorMillis = currentMillis;
      motorState = !motorState;

      digitalWrite(MOTOR_PIN, motorState ? HIGH : LOW);
    }

    // BLINKING RED LIGHT
    if (currentMillis - previousLightMillis >= lightInterval) {
      previousLightMillis = currentMillis;
      lightState = !lightState;

      digitalWrite(RED_PIN, lightState ? HIGH : LOW);
      digitalWrite(GREEN_PIN, LOW);
      digitalWrite(BLUE_PIN, LOW);
    }
  }
}
