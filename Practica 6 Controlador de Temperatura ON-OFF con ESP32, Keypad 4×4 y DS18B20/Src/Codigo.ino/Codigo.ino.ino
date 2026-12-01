
#include <ESP32Servo.h>

// ---------------- CONFIGURACION DE PINES ----------------
#define PIN_LM35   34
#define PIN_SERVO  12

// ---------------- CONFIGURACION DEL SERVO ----------------
Servo servoDimmer;

const int SERVO_MIN = 0;
const int SERVO_MAX = 80;

// ---------------- CONTROL PROPORCIONAL ----------------
float Kp = 3.0;

float temperaturaActual = 25.0;
float temperaturaRef = 40.0;

float tempHigh = 60.0;
float tempLow = 20.0;

float error = 0.0;
float salida = 0.0;

int anguloServo = 0;

// ---------------- ESTADOS ----------------
bool sistemaActivo = false;

String estadoSistema = "DETENIDO";

// ---------------- TIEMPOS ----------------
unsigned long tiempoAnterior = 0;
const unsigned long intervalo = 500;

// ---------------- LECTURA LM35 ----------------
float leerTemperatura() {

  int lecturaADC = analogRead(PIN_LM35);

  float voltaje = lecturaADC * (3.3 / 4095.0);

  // LM35: 10 mV por grado Celsius
  float temperatura = voltaje * 100.0;

  return temperatura;
}

// ---------------- CONTROL PROPORCIONAL ----------------
void controlarTemperatura() {

  temperaturaActual = leerTemperatura();

  if (!sistemaActivo) {
    anguloServo = SERVO_MIN;
    estadoSistema = "DETENIDO";
    servoDimmer.write(anguloServo);
    return;
  }

  // Referencia: punto medio de HIGH y LOW
  temperaturaRef = (tempHigh + tempLow) / 2.0;

  error = temperaturaRef - temperaturaActual;

  // Control proporcional
  salida = Kp * error;

  // Limitar salida entre 0 y 80 grados
  salida = constrain(salida, SERVO_MIN, SERVO_MAX);

  anguloServo = (int)salida;

  servoDimmer.write(anguloServo);

  // Determinar estado
  if (temperaturaActual < tempLow) {
    estadoSistema = "CALENTANDO";
  }
  else if (temperaturaActual > tempHigh) {
    estadoSistema = "ENFRIANDO";
  }
  else {
    estadoSistema = "REGULANDO";
  }
}

// ---------------- COMUNICACION SERIAL ----------------
void recibirComandos() {

  if (Serial.available()) {

    String comando = Serial.readStringUntil('\n');
    comando.trim();

    // Configuracion de limites
    if (comando.startsWith("SET:")) {

      int separador = comando.indexOf(',');

      if (separador > 0) {

        float high = comando.substring(4, separador).toFloat();
        float low = comando.substring(separador + 1).toFloat();

        if (high > low) {

          tempHigh = high;
          tempLow = low;

          Serial.println("PARAMETROS_ACTUALIZADOS");
        }
      }
    }

    // Iniciar sistema
    else if (comando == "START") {

      sistemaActivo = true;
    }

    // Detener sistema
    else if (comando == "STOP") {

      sistemaActivo = false;

      servoDimmer.write(SERVO_MIN);
      estadoSistema = "DETENIDO";
    }
  }
}

// ---------------- ENVIO DE DATOS A PYTHON ----------------
void enviarDatos() {

  Serial.print("DATA:");

  Serial.print(temperaturaActual, 2);
  Serial.print(",");

  Serial.print(estadoSistema);
  Serial.print(",");

  Serial.print(tempHigh, 1);
  Serial.print(",");

  Serial.print(tempLow, 1);
  Serial.print(",");

  Serial.println(sistemaActivo ? "1" : "0");
}

// ---------------- CONFIGURACION INICIAL ----------------
void setup() {

  Serial.begin(115200);

  analogReadResolution(12);
  analogSetPinAttenuation(PIN_LM35, ADC_11db);

  servoDimmer.setPeriodHertz(50);
  servoDimmer.attach(PIN_SERVO, 500, 2400);

  servoDimmer.write(SERVO_MIN);

  delay(1000);
}

// ---------------- CICLO PRINCIPAL ----------------
void loop() {

  recibirComandos();

  if (millis() - tiempoAnterior >= intervalo) {

    tiempoAnterior = millis();

    controlarTemperatura();

    enviarDatos();
  }
}
