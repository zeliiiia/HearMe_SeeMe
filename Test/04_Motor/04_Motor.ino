
const int MOTOR_PIN = 45;

bool motorRunning = false;

void setup() {
  Serial.begin(9600);

  pinMode(MOTOR_PIN, OUTPUT);
  digitalWrite(MOTOR_PIN, LOW);

  Serial.println("==============================");
  Serial.println("KEYESTUDIO KS0450 MOTOR TEST");
  Serial.println("==============================");
  Serial.println("Type START for maximum vibration.");
  Serial.println("Type STOP to stop the motor.");
  Serial.println("Motor initially OFF.");
}

void loop() {

  if (Serial.available()) {

    String command = Serial.readStringUntil('\n');
    command.trim();
    command.toUpperCase();

    if (command == "START") {

      motorRunning = true;
      digitalWrite(MOTOR_PIN, HIGH);

      Serial.println("MOTOR ON - MAXIMUM POWER");

    }

    else if (command == "STOP") {

      motorRunning = false;
      digitalWrite(MOTOR_PIN, LOW);

      Serial.println("MOTOR OFF - STOPPED");

    }

    else {
      Serial.println("Unknown command. Type START or STOP.");
    }
  }

  // Maintain maximum output while running
  digitalWrite(MOTOR_PIN, motorRunning ? HIGH : LOW);
}
