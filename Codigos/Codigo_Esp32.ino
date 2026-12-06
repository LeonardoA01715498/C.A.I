#include <jsnsr04t.h>
#include <WiFi.h>

const char* ssid = "Red";
const char* password = "Contraseña";

const char* host = "IPv4"; 
const uint16_t port = 5000;

WiFiClient client;
// --- Sensor ultrasónico JSN-SR04T ---
#define ECHO_PIN 2
#define TRIGGER_PIN 26
JsnSr04T ultrasonicSensor(ECHO_PIN, TRIGGER_PIN, LOG_LEVEL_SILENT);

// --- Sensor de Flujo YF-S201 ---
const int PIN_YFS201 = 5; // Pin de señal
volatile unsigned long contadorPulsosFlujo = 0;
const float FACTOR_CALIBRACION = 7.5; // Frecuencia (Hz) / 7.5 = Caudal (L/min)

// --- Pluviómetro de balancín con sensor Hall NJK-5002C ---
// Cantidad de lluvia que representa cada caída del balancín.
const float MM_POR_PULSO = 0.2; // mm de lluvia por pulso

const int pinHall = 4;
int estadoActual = HIGH;
int estadoAnterior = HIGH; 
unsigned long contadorHall = 0; 

// --- VARIABLES DE TIEMPO ---
unsigned long lastRead = 0;
const unsigned long INTERVAL = 5000; // 5 segundo entre lecturas

// Función de interrupción para contar impulsos del YF-S201
void IRAM_ATTR contarPulsoFlujo() {
  contadorPulsosFlujo++;
}

void setup() {
  Serial.begin(115200);
  WiFi.begin(ssid, password);

  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nWi-Fi conectado");
  // Sensor ultrasónico
  Serial2.begin(9600, SERIAL_8N1, ECHO_PIN, TRIGGER_PIN);
  ultrasonicSensor.begin(Serial2);

  // Sensor de flujo YF-S201
  pinMode(PIN_YFS201, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_YFS201), contarPulsoFlujo, RISING);

  // Sensor Hall
  pinMode(pinHall, INPUT_PULLUP);
  estadoAnterior = digitalRead(pinHall);

  Serial.println("Listo. Esperando detección...");
}

void loop() {

  if (!client.connected()) {
    Serial.println("Conectando al servidor Python...");
    if (!client.connect(host, port)) {
      Serial.println("Fallo la conexión. Reintentando en 2 segundos...");
      delay(2000);
      return;
    }
    Serial.println("Conectado a la PC");
  }
  // --- Sensor Hall  ---
  estadoActual = digitalRead(pinHall);


  if (estadoActual == LOW && estadoAnterior == HIGH) {
    contadorHall++;
    float lluviaTotal = contadorHall * MM_POR_PULSO;
    Serial.printf("¡Balancín! Pulso #%lu -> Lluvia acumulada: %.2f mm\n", contadorHall, lluviaTotal);
    delay(50);
  }

  estadoAnterior = estadoActual;

  // --- Distancia, caudal y lluvia cada segundo ---
  if (millis() - lastRead >= INTERVAL) {
    float d = ultrasonicSensor.readDistance();

    noInterrupts();
    unsigned long pulsosEnIntervalo = contadorPulsosFlujo;
    contadorPulsosFlujo = 0;
    interrupts();

    float frecuenciaHz = (float)pulsosEnIntervalo / (INTERVAL / 1000.0);
    float caudalLmin = frecuenciaHz / FACTOR_CALIBRACION;

    Serial.println("----------------------------------");
    Serial.printf("Distancia: %.2f cm\n", d);
    Serial.printf("Caudal:    %.2f L/min (Pulsos flujo: %lu)\n", caudalLmin, pulsosEnIntervalo);
    Serial.printf("Lluvia:    %.2f mm (Pulsos balancín: %lu)\n", contadorHall * MM_POR_PULSO, contadorHall);
    client.printf("%.2f,%.2f,%lu,%.2f,%lu\n", d, caudalLmin, pulsosEnIntervalo, contadorHall * MM_POR_PULSO, contadorHall);
    lastRead = millis();
  }
}
