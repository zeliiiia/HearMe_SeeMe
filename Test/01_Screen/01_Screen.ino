// TOUCHSCREEN MODULE 
#include <Adafruit_GFX.h>
#include <MCUFRIEND_kbv.h>
#include <TouchScreen.h>

MCUFRIEND_kbv tft;

// Velleman WPSH412 touchscreen pins
#define XP 8
#define YP A3
#define XM A2
#define YM 9


 
TouchScreen ts(XP, YP, XM, YM, 300);

#define MINPRESSURE 10
#define MAXPRESSURE 1000

// Screen colours
#define BLACK   0x0000
#define WHITE   0xFFFF
#define RED     0xF800
#define GREEN   0x07E0
#define BLUE    0x001F
#define YELLOW  0xFFE0
#define CYAN    0x07FF
#define MAGENTA 0xF81F

void setup() {

  Serial.begin(9600);
  delay(1000);

  Serial.println();
  Serial.println("==============================");
  Serial.println(" WPSH412 DIAGNOSTIC TEST");
  Serial.println("==============================");

  // Initialise display
  uint16_t ID = tft.readID();

  Serial.print("LCD Controller ID: 0x");
  Serial.println(ID, HEX);

  if (ID == 0xD3D3 || ID == 0xFFFF || ID == 0x0000) {
    Serial.println("WARNING: LCD ID not detected correctly.");
    Serial.println("Trying ILI9341 initialization.");
    ID = 0x9341;
  }

  tft.begin(ID);
  tft.setRotation(1);

  Serial.println("LCD initialization completed.");
  Serial.print("Screen width: ");
  Serial.println(tft.width());
  Serial.print("Screen height: ");
  Serial.println(tft.height());

  // Test colours
  Serial.println("Testing display colours...");

  tft.fillScreen(RED);
  delay(500);

  tft.fillScreen(GREEN);
  delay(500);

  tft.fillScreen(BLUE);
  delay(500);

  tft.fillScreen(BLACK);
  delay(500);

  // Display test screen
  tft.setTextColor(WHITE);
  tft.setTextSize(3);
  tft.setCursor(25, 20);
  tft.println("WPSH412 TEST");

  tft.setTextSize(2);
  tft.setCursor(25, 65);
  tft.println("LCD: WORKING");

  tft.setCursor(25, 105);
  tft.println("TOUCH: PRESS SCREEN");

  tft.drawRect(10, 155, 220, 70, WHITE);

  Serial.println("Colour test completed.");
  Serial.println("Touch the screen to test coordinates.");
  Serial.println("==============================");
}

void loop() {

  TSPoint p = ts.getPoint();

  // Restore shared LCD pins
  pinMode(XM, OUTPUT);
  pinMode(YP, OUTPUT);

  if (p.z > MINPRESSURE && p.z < MAXPRESSURE) {

    Serial.println("------------------------------");

    Serial.print("Touch X: ");
    Serial.println(p.x);

    Serial.print("Touch Y: ");
    Serial.println(p.y);

    Serial.print("Pressure: ");
    Serial.println(p.z);

    Serial.println("TOUCH DETECTED!");

    // Visual feedback on screen
    tft.fillRect(15, 160, 210, 60, BLACK);

    tft.setTextColor(YELLOW);
    tft.setTextSize(2);
    tft.setCursor(20, 165);
    tft.print("X: ");
    tft.println(p.x);

    tft.setCursor(20, 195);
    tft.print("Y: ");
    tft.println(p.y);

    delay(150);
  }
}
