
#include <Arduino.h>
#include <Keypad.h>

// ================================================
// PRACTICA: CONTROL TERMICO CON TECLADO MATRICIAL
// ESP32 + LM35 + RELES + INTERFAZ PYTHON
// ================================================

// ---------- PINES ----------

#define PIN_LM35 34

#define RELE_IN1 18  // Ventiladores
#define RELE_IN2 19  // Foco

// ---------- CONFIGURACION DE RELES ----------

// Cambiar a false si los reles son activos en HIGH
const bool RELE_ACTIVO_LOW = true;

// ---------- TECLADO MATRICIAL 4x4 ----------

const byte FILAS = 4;
const byte COLUMNAS = 4;

char teclas[FILAS][COLUMNAS] = {
  {'1', '2', '3', 'A'},
  {'4', '5', '6', 'B'},
  {'7', '8', '9', 'C'},
  {'*', '0', '#', 'D'}
};

byte pinesFilas[FILAS] = {13, 14, 27, 26};
byte pinesColumnas[COLUMNAS] = {25, 33, 32, 23};

Keypad teclado = Keypad(
  makeKeymap(teclas),
  pinesFilas,
  pinesColumnas,
  FILAS,
  COLUMNAS
);

// ---------- VARIABLES DEL SISTEMA ----------

float temp_actual = 25.0;

float temp_high = 60.0;
float temp_low = 20.0;

bool sistema_activo = false;

bool foco_activo = false;
bool vent_activo = false;

String estado_sistema = "DETENIDO";

// ---------- CONFIGURACION DEL TECLADO ----------

// A = Seleccionar HIGH
// B = Seleccionar LOW
// C = Iniciar ciclo
// D = Detener ciclo
// * = Borrar entrada
// # = Confirmar temperatura

char parametro_seleccionado = 'A';

String entrada = "";

// ---------- TEMPORIZADORES ----------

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

void actualizarReles() {

  foco_activo = false;
  vent_activo = false;

  if (sistema_activo) {

    if (estado_sistema == "CALENTANDO") {
      foco_activo = true;
    }

    else if (estado_sistema == "ENFRIANDO") {
      vent_activo = true;
    }
  }

  // IN2: foco
  controlarRele(RELE_IN2, foco_activo);

  // IN1: ventiladores
  controlarRele(RELE_IN1, vent_activo);
}

void apagarTodo() {

  sistema_activo = false;

  estado_sistema = "DETENIDO";

  actualizarReles();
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

  // LM35: 10 mV por grado Celsius
  float temperatura = voltaje_mV / 10.0;

  return temperatura;
}

// ================================================
// CONTROL AUTOMATICO DE TEMPERATURA
// ================================================

void controlTemperatura() {

  if (!sistema_activo) {

    estado_sistema = "DETENIDO";

    actualizarReles();

    return;
  }

  // Temperatura menor o igual al limite LOW
  if (temp_actual <= temp_low) {

    estado_sistema = "CALENTANDO";
  }

  // Temperatura mayor o igual al limite HIGH
  else if (temp_actual >= temp_high) {

    estado_sistema = "ENFRIANDO";
  }

  // Entre ambos limites mantiene el estado anterior

  actualizarReles();
}

// ================================================
// CONFIGURACION DE TEMPERATURAS
// ================================================

void confirmarTemperatura() {

  if (entrada.length() == 0) {
    return;
  }

  float valor = entrada.toFloat();

  if (valor < 0 || valor > 100) {

    entrada = "";
    return;
  }

  if (parametro_seleccionado == 'A') {

    if (valor > temp_low) {

      temp_high = valor;
    }
  }

  else if (parametro_seleccionado == 'B') {

    if (valor < temp_high) {

      temp_low = valor;
    }
  }

  entrada = "";

  // Mensaje informativo por monitor serial
  Serial.print("PARAMETROS ACTUALIZADOS: HIGH=");
  Serial.print(temp_high);
  Serial.print(" LOW=");
  Serial.println(temp_low);
}

// ================================================
// LECTURA DEL TECLADO
// ================================================

void leerTeclado() {

  char tecla = teclado.getKey();

  if (tecla == NO_KEY) {
    return;
  }

  // Seleccionar temperatura HIGH
  if (tecla == 'A') {

    parametro_seleccionado = 'A';
    entrada = "";

    Serial.println("CONFIGURANDO HIGH");
  }

  // Seleccionar temperatura LOW
  else if (tecla == 'B') {

    parametro_seleccionado = 'B';
    entrada = "";

    Serial.println("CONFIGURANDO LOW");
  }

  // Iniciar ciclo automatico
  else if (tecla == 'C') {

    sistema_activo = true;

    if (temp_actual <= temp_low) {
      estado_sistema = "CALENTANDO";
    }

    else if (temp_actual >= temp_high) {
      estado_sistema = "ENFRIANDO";
    }

    else {
      estado_sistema = "DETENIDO";
    }

    actualizarReles();

    Serial.println("SISTEMA INICIADO");
  }

  // Detener ciclo
  else if (tecla == 'D') {

    apagarTodo();

    Serial.println("SISTEMA DETENIDO");
  }

  // Borrar entrada
  else if (tecla == '*') {

    entrada = "";
  }

  // Confirmar temperatura
  else if (tecla == '#') {

    confirmarTemperatura();
  }

  // Introducir valores numericos
  else if (tecla >= '0' && tecla <= '9') {

    if (entrada.length() < 3) {

      entrada += tecla;
    }
  }
}

// ================================================
// ENVIO DE INFORMACION A PYTHON
// ================================================

void enviarDatosPython() {

  Serial.print("DATA:");

  Serial.print(temp_actual, 2);
  Serial.print(",");

  Serial.print(estado_sistema);
  Serial.print(",");

  Serial.print(temp_high, 1);
  Serial.print(",");

  Serial.print(temp_low, 1);
  Serial.print(",");

  Serial.print(foco_activo ? 1 : 0);
  Serial.print(",");

  Serial.println(vent_activo ? 1 : 0);
}

// ================================================
// CONFIGURACION INICIAL
// ================================================

void setup() {

  Serial.begin(115200);

  analogReadResolution(12);

  analogSetPinAttenuation(PIN_LM35, ADC_11db);

  // Sensor
  pinMode(PIN_LM35, INPUT);

  // Salidas
  pinMode(RELE_IN1, OUTPUT);
  pinMode(RELE_IN2, OUTPUT);

  // Estado inicial
  apagarTodo();

  delay(500);
}

// ================================================
// CICLO PRINCIPAL
// ================================================

void loop() {

  // Leer teclado
  leerTeclado();

  // Medir temperatura
  if (millis() - tiempoMedicion >= INTERVALO_MEDICION) {

    tiempoMedicion = millis();

    temp_actual = leerTemperatura();

    controlTemperatura();
  }

  // Enviar informacion a Python
  if (millis() - tiempoEnvio >= INTERVALO_ENVIO) {

    tiempoEnvio = millis();

    enviarDatosPython();
  }
}
