
// ======================================
// PRACTICA 1: CONTROL DE DISPOSITIVOS
// ESP32 - Sistemas Embebidos
// ======================================

// Definicion de pines
const int LED = 2;
const int RELE = 4;

const int BOTON_ON = 18;
const int BOTON_OFF = 19;

void setup() {

  // Configuracion de salidas
  pinMode(LED, OUTPUT);
  pinMode(RELE, OUTPUT);

  // Configuracion de botones
  pinMode(BOTON_ON, INPUT_PULLUP);
  pinMode(BOTON_OFF, INPUT_PULLUP);

  // Estado inicial: todo apagado
  digitalWrite(LED, LOW);
  digitalWrite(RELE, LOW);
}

void loop() {

  // Boton de encendido
  if (digitalRead(BOTON_ON) == LOW) {

    digitalWrite(LED, HIGH);
    digitalWrite(RELE, HIGH);

    delay(200); // Antirrebote
  }

  // Boton de apagado
  if (digitalRead(BOTON_OFF) == LOW) {

    digitalWrite(LED, LOW);
    digitalWrite(RELE, LOW);

    delay(200); // Antirrebote
  }

}
