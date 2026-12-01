
#include <Arduino.h>

// ================================================
// PRACTICA: CONTROL TERMICO CICLICO
// ESP32 + LM35 + DOS POTENCIOMETROS
// ================================================

// ---------- ASIGNACION DE PINES ----------

#define PIN_LM35 34

#define POT_HIGH 35
#define POT_LOW 32

#define RELE_CALENTAMIENTO 26
#define RELE_ENFRIAMIENTO 27

// ---------- CONFIGURACION ----------

// Cambiar a false si los reles se activan con HIGH
const bool RELE_ACTIVO_LOW = true;

// Temperaturas iniciales
float temp_high = 60.0;
float temp_low = 20.0;

// Temperatura medida
float temp_actual = 25.0;

// Estados del sistema
bool sistema_activo = false;
bool modo_potenciometros = false;

// Estado de operacion
String estado_sistema = "DETENIDO";

// Temporizadores
unsigned long tiempoMedicion = 0;
unsigned long tiempoEnvio = 0;

const unsigned long INTERVALO_MEDICION = 500;
const unsigned long INTERVALO_ENVIO = 500;

// ================================================
// CONTROL DE RELES
// ================================================

void controlarRele(int pin, bool activar) {

  if (RELE_ACTIVO_LOW) {
    digitalWrite(pin, activar ? LOW : HIGH);
  }
  else {
    digitalWrite(pin, activar ? HIGH : LOW);
  }
}

void apagarSalidas() {

  controlarRele(RELE_CALENTAMIENTO, false);
  controlarRele(RELE_ENFRIAMIENTO, false);
}

void actualizarSalidas() {

  if (!sistema_activo) {
    apagarSalidas();
    return;
  }

  if (estado_sistema == "CALENTANDO") {

    controlarRele(RELE_CALENTAMIENTO, true);
    controlarRele(RELE_ENFRIAMIENTO, false);

  }

  else if (estado_sistema == "ENFRIANDO") {

    controlarRele(RELE_CALENTAMIENTO, false);
    controlarRele(RELE_ENFRIAMIENTO, true);

  }

  else {
    apagarSalidas();
  }
}

// ================================================
// LECTURA DEL SENSOR LM35
// ================================================

float leerTemperatura() {

  const int muestras = 10;

  long suma = 0;

  for (int i = 0; i < muestras; i++) {

    suma += analogReadMilliVolts(PIN_LM35);

    delay(5);
  }

  float voltaje_mV = suma / (float)muestras;

  // LM35: 10 mV por cada grado Celsius
  float temperatura = voltaje_mV / 10.0;

  return temperatura;
}

// ================================================
// LECTURA DE POTENCIOMETROS
// ================================================

void leerPotenciometros() {

  if (!modo_potenciometros) {
    return;
  }

  int lecturaHigh = analogRead(POT_HIGH);
  int lecturaLow = analogRead(POT_LOW);

  // Conversion a rango de temperatura de 0 a 100 °C
  float nuevoHigh = map(lecturaHigh, 0, 4095, 0, 100);
  float nuevoLow = map(lecturaLow, 0, 4095, 0, 100);

  // Validacion de los umbrales
  if (nuevoHigh >= nuevoLow + 2) {

    temp_high = nuevoHigh;
    temp_low = nuevoLow;
  }
}

// ================================================
// CONTROL AUTOMATICO DE TEMPERATURA
// ================================================

void controlTemperatura() {

  if (!sistema_activo) {

    estado_sistema = "DETENIDO";
    actualizarSalidas();

    return;
  }

  // Si alcanza o baja del limite LOW
  if (temp_actual <= temp_low) {

    estado_sistema = "CALENTANDO";
  }

  // Si alcanza o supera el limite HIGH
  else if (temp_actual >= temp_high) {

    estado_sistema = "ENFRIANDO";
  }

  // Entre ambos limites conserva el estado anterior

  actualizarSalidas();
}

// ================================================
// RECEPCION DE COMANDOS DESDE PYTHON
// ================================================

void recibirComandos() {

  if (!Serial.available()) {
    return;
  }

  String comando = Serial.readStringUntil('\n');

  comando.trim();

  // ---------- CONFIGURAR TEMPERATURAS ----------

  if (comando.startsWith("SET:")) {

    if (!modo_potenciometros) {

      int separador = comando.indexOf(',');

      if (separador > 0) {

        float nuevoHigh =
          comando.substring(4, separador).toFloat();

        float nuevoLow =
          comando.substring(separador + 1).toFloat();

        if (nuevoHigh > nuevoLow &&
            nuevoHigh <= 100 &&
            nuevoLow >= 0) {

          temp_high = nuevoHigh;
          temp_low = nuevoLow;
        }
      }
    }
  }

  // ---------- ACTIVAR POTENCIOMETROS ----------

  else if (comando == "ENABLE_POT") {

    modo_potenciometros = true;
    leerPotenciometros();
  }

  // ---------- INICIAR CICLO ----------

  else if (comando == "START") {

    sistema_activo = true;

    // Determinar estado inicial
    if (temp_actual <= temp_low) {
      estado_sistema = "CALENTANDO";
    }
    else if (temp_actual >= temp_high) {
      estado_sistema = "ENFRIANDO";
    }
    else {
      estado_sistema = "DETENIDO";
    }

    actualizarSalidas();
  }

  // ---------- DETENER SISTEMA ----------

  else if (comando == "STOP") {

    sistema_activo = false;

    estado_sistema = "DETENIDO";

    apagarSalidas();
  }
}

// ================================================
// ENVIO DE DATOS A PYTHON
// ================================================

void enviarDatos() {

  Serial.print("DATA:");

  Serial.print(temp_actual, 2);
  Serial.print(",");

  Serial.print(estado_sistema);
  Serial.print(",");

  Serial.print(temp_high, 1);
  Serial.print(",");

  Serial.print(temp_low, 1);
  Serial.print(",");

  Serial.println(sistema_activo ? 1 : 0);
}

// ================================================
// CONFIGURACION INICIAL
// ================================================

void setup() {

  Serial.begin(115200);

  Serial.setTimeout(30);

  // Configuracion del ADC
  analogReadResolution(12);

  analogSetPinAttenuation(PIN_LM35, ADC_11db);
  analogSetPinAttenuation(POT_HIGH, ADC_11db);
  analogSetPinAttenuation(POT_LOW, ADC_11db);

  // Configuracion de salidas
  pinMode(RELE_CALENTAMIENTO, OUTPUT);
  pinMode(RELE_ENFRIAMIENTO, OUTPUT);

  // Apagar ambos reles
  apagarSalidas();

  // Configuracion de entradas
  pinMode(PIN_LM35, INPUT);
  pinMode(POT_HIGH, INPUT);
  pinMode(POT_LOW, INPUT);

  // Sistema inicialmente detenido
  sistema_activo = false;

  estado_sistema = "DETENIDO";

  delay(500);
}

// ================================================
// CICLO PRINCIPAL
// ================================================

void loop() {

  // Recibir instrucciones desde Python
  recibirComandos();

  // Actualizacion periodica
  if (millis() - tiempoMedicion >= INTERVALO_MEDICION) {

    tiempoMedicion = millis();

    // Leer temperatura
    temp_actual = leerTemperatura();

    // Leer potenciometros si estan habilitados
    leerPotenciometros();

    // Ejecutar control automatico
    controlTemperatura();
  }

  // Enviar telemetria
  if (millis() - tiempoEnvio >= INTERVALO_ENVIO) {

    tiempoEnvio = millis();

    enviarDatos();
  }
}
