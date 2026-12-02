
const int BUZZER_PIN = 47;

bool buzzerRunning = true;

void setup() {
  Serial.begin(9600);
  pinMode(BUZZER_PIN, OUTPUT);

  Serial.println("========================");
  Serial.println("KEYESTUDIO BUZZER TEST");
  Serial.println("Type STOP to stop.");
  Serial.println("Type START to restart.");
  Serial.println("========================");
}

void checkSerial() {
  if (Serial.available()) {
    String command = Serial.readStringUntil('\n');
    command.trim();
    command.toUpperCase();

    if (command == "STOP") {
      buzzerRunning = false;
      noTone(BUZZER_PIN);
      digitalWrite(BUZZER_PIN, LOW);
      Serial.println("BUZZER STOPPED.");
    }

    else if (command == "START") {
      buzzerRunning = true;
      Serial.println("BUZZER STARTED.");
    }
  }
}

void playTone(int frequency, int duration) {
  unsigned long startTime = millis();

  tone(BUZZER_PIN, frequency);

  while (millis() - startTime < duration) {
    checkSerial();

    if (!buzzerRunning) {
      noTone(BUZZER_PIN);
      return;
    }
  }

  noTone(BUZZER_PIN);
}

void waitWithControl(int duration) {
  unsigned long startTime = millis();

  while (millis() - startTime < duration) {
    checkSerial();
    if (!buzzerRunning) return;
  }
}

void loop() {

  checkSerial();

  if (!buzzerRunning) {
    noTone(BUZZER_PIN);
    return;
  }

  Serial.println("Test 1: 1000 Hz");
  playTone(1000, 1000);
  waitWithControl(500);

  if (!buzzerRunning) return;

  Serial.println("Test 2: 1500 Hz");
  playTone(1500, 1000);
  waitWithControl(500);

  if (!buzzerRunning) return;

  Serial.println("Test 3: 2000 Hz");
  playTone(2000, 1000);
  waitWithControl(500);

  if (!buzzerRunning) return;

  Serial.println("Test 4: Three short beeps");

  for (int i = 0; i < 3; i++) {
    if (!buzzerRunning) return;

    playTone(1200, 200);
    waitWithControl(200);
  }

  Serial.println("Test completed.");
  waitWithControl(2000);
}
