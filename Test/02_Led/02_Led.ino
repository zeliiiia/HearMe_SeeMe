
const int RED_PIN = 49;
const int GREEN_PIN = 51;
const int BLUE_PIN = 53;

void setup() {
  Serial.begin(9600);

  pinMode(RED_PIN, OUTPUT);
  pinMode(GREEN_PIN, OUTPUT);
  pinMode(BLUE_PIN, OUTPUT);

  Serial.println("KEYESTUDIO RGB LED TEST");
  Serial.println("=======================");
}

void setColor(bool red, bool green, bool blue) {
  digitalWrite(RED_PIN, red);
  digitalWrite(GREEN_PIN, green);
  digitalWrite(BLUE_PIN, blue);
}

void loop() {

  Serial.println("RED");
  setColor(HIGH, LOW, LOW);
  delay(1500);

  Serial.println("GREEN");
  setColor(LOW, HIGH, LOW);
  delay(1500);

  Serial.println("BLUE");
  setColor(LOW, LOW, HIGH);
  delay(1500);

  Serial.println("YELLOW");
  setColor(HIGH, HIGH, LOW);
  delay(1500);

  Serial.println("CYAN");
  setColor(LOW, HIGH, HIGH);
  delay(1500);

  Serial.println("MAGENTA");
  setColor(HIGH, LOW, HIGH);
  delay(1500);

  Serial.println("WHITE");
  setColor(HIGH, HIGH, HIGH);
  delay(1500);

  Serial.println("OFF");
  setColor(LOW, LOW, LOW);
  delay(1500);
}
