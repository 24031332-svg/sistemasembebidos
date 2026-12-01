// Control térmico ESP32: LM35, PID, teclado 4x4, Peltier y servo dimmer.
// Requiere las bibliotecas PID_v1, Keypad y ESP32Servo.
// Usa un driver adecuado para el Peltier; no lo conectes directamente al GPIO.

#include <PID_v1.h>
#include <Keypad.h>
#include <ESP32Servo.h>
#include <WiFi.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

const char *WIFI_SSID = "TuRed";
const char *WIFI_PASSWORD = "TuPassword";
WiFiServer server(8888);
WiFiClient client;

class SalidaDual : public Print {
 public:
  size_t write(uint8_t valor) override {
    return write(&valor, 1);
  }

  size_t write(const uint8_t *datos, size_t cantidad) override {
    const size_t enviadosSerial = Serial.write(datos, cantidad);
    if (client.connected()) {
      client.write(datos, cantidad);
    }
    return enviadosSerial;
  }
};

SalidaDual salidaDual;

const uint8_t PIN_LM35 = 34;  // GPIO34 es ADC y solo entrada.
const uint8_t PIN_PELTIER = 19;
const uint8_t PIN_SERVO_DIMER = 21;
uint8_t PIN_TECLADO_FILAS[4] = {13, 14, 26, 27};
uint8_t PIN_TECLADO_COLUMNAS[4] = {25, 33, 32, 4};

const uint8_t NUM_LECTURAS_FILTRO = 15;
const unsigned long INTERVALO_CONTROL_MS = 250;
const unsigned long INTERVALO_DATOS_MS = 250;
const double SETPOINT_INICIAL = 30.0;
const double PASO_SETPOINT = 0.5;
const double HISTERESIS_C = 2.0;
const int ANGULO_DIMER_MINIMO = 0;
const int ANGULO_DIMER_MAXIMO = 100;
const bool PELTIER_ACTIVO_ALTO = true;

char teclas[4][4] = {
  {'1', '2', '3', 'A'},
  {'4', '5', '6', 'B'},
  {'7', '8', '9', 'C'},
  {'*', '0', '#', 'D'}
};

Keypad teclado = Keypad(
  makeKeymap(teclas),
  PIN_TECLADO_FILAS,
  PIN_TECLADO_COLUMNAS,
  4,
  4
);
Servo servoDimer;

double temperatura = 0.0;
double salidaPID = 0.0;
double setpoint = SETPOINT_INICIAL;
double kp = 10.0;
double ki = 0.0;
double kd = 0.0;
PID controladorPID(&temperatura, &salidaPID, &setpoint, kp, ki, kd, DIRECT);

uint16_t lecturasADC[NUM_LECTURAS_FILTRO] = {};
uint8_t indiceFiltro = 0;
bool sensorOK = false;
bool controlActivo = false;
int anguloServo = ANGULO_DIMER_MINIMO;
unsigned long ultimaLectura = 0;
unsigned long ultimoDato = 0;

char bufferComando[96];
size_t longitudComando = 0;
bool descartarComando = false;
char bufferComandoWifi[96];
size_t longitudComandoWifi = 0;
bool descartarComandoWifi = false;
bool servidorIniciado = false;
unsigned long ultimoIntentoWifi = 0;
const unsigned long INTERVALO_RECONEXION_WIFI_MS = 10000;

float leerTemperaturaLM35() {
  lecturasADC[indiceFiltro] = analogRead(PIN_LM35);
  indiceFiltro = (indiceFiltro + 1) % NUM_LECTURAS_FILTRO;

  uint32_t suma_lecturas = 0;
  for (uint8_t i = 0; i < NUM_LECTURAS_FILTRO; ++i) {
    suma_lecturas += lecturasADC[i];
  }

  float voltaje = (suma_lecturas / 15.0) * (3.3 / 4095.0);
  float temperatura = voltaje * 100.0;
  return temperatura;
}

bool configurarTunings(double nuevoKp, double nuevoKi, double nuevoKd) {
  if (!isfinite(nuevoKp) || !isfinite(nuevoKi) || !isfinite(nuevoKd) ||
      nuevoKp < 0.0 || nuevoKp > 10.0 ||
      nuevoKi < 0.0 || nuevoKi > 10.0 ||
      nuevoKd < 0.0 || nuevoKd > 10.0) {
    return false;
  }

  kp = nuevoKp;
  ki = nuevoKi;
  kd = nuevoKd;
  controladorPID.SetTunings(kp, ki, kd);
  return true;
}

void aplicarActuadores(bool enfriar, double porcentajePID) {
  if (enfriar) {
    // Apaga primero el dimmer para impedir que ambos actuadores conduzcan.
    anguloServo = ANGULO_DIMER_MINIMO;
    servoDimer.write(anguloServo);
    digitalWrite(PIN_PELTIER, PELTIER_ACTIVO_ALTO ? HIGH : LOW);
    salidaPID = 0.0;
    return;
  }

  // Apaga primero el Peltier antes de habilitar el dimmer.
  digitalWrite(PIN_PELTIER, PELTIER_ACTIVO_ALTO ? LOW : HIGH);
  porcentajePID = constrain(porcentajePID, 0.0, 100.0);
  anguloServo = map(
    (long)lround(porcentajePID),
    0,
    100,
    ANGULO_DIMER_MINIMO,
    ANGULO_DIMER_MAXIMO
  );
  servoDimer.write(anguloServo);
}

bool leerNumero(const char *texto, double &valor, char **fin) {
  valor = strtod(texto, fin);
  return *fin != texto && isfinite(valor);
}

void procesarComando(const char *linea) {
  if (strcmp(linea, "START") == 0) {
    controlActivo = true;
    controladorPID.SetMode(AUTOMATIC);
    return;
  }

  if (strcmp(linea, "STOP") == 0) {
    controlActivo = false;
    controladorPID.SetMode(MANUAL);
    salidaPID = 0.0;
    aplicarActuadores(false, 0.0);
    return;
  }

  if (strncmp(linea, "SET_REF,", 8) == 0) {
    char *fin = nullptr;
    double nuevoSetpoint;
    if (leerNumero(linea + 8, nuevoSetpoint, &fin) &&
        *fin == '\0' && nuevoSetpoint >= 20.0 && nuevoSetpoint <= 50.0) {
      setpoint = nuevoSetpoint;
    }
    return;
  }

  if (strncmp(linea, "PID_TUNE,", 9) == 0) {
    char *finKp = nullptr;
    char *finKi = nullptr;
    char *finKd = nullptr;
    const double nuevoKp = strtod(linea + 9, &finKp);
    if (finKp == linea + 9 || *finKp != ',') {
      return;
    }
    const double nuevoKi = strtod(finKp + 1, &finKi);
    if (finKi == finKp + 1 || *finKi != ',') {
      return;
    }
    const double nuevoKd = strtod(finKi + 1, &finKd);
    if (finKd == finKi + 1 || *finKd != '\0') {
      return;
    }
    if (configurarTunings(nuevoKp, nuevoKi, nuevoKd)) {
      salidaDual.print("PID_TUNED,");
      salidaDual.print(kp, 2);
      salidaDual.print(',');
      salidaDual.print(ki, 2);
      salidaDual.print(',');
      salidaDual.println(kd, 2);
    }
  }
}

void leerComandosDesde(
  Stream &canal,
  char *buffer,
  size_t capacidad,
  size_t &longitud,
  bool &descartar
) {
  while (canal.available() > 0) {
    const char caracter = (char)canal.read();
    if (caracter == '\r') {
      continue;
    }

    if (caracter == '\n') {
      if (!descartar) {
        buffer[longitud] = '\0';
        procesarComando(buffer);
      }
      longitud = 0;
      descartar = false;
    } else if (!descartar) {
      if (longitud < capacidad - 1) {
        buffer[longitud++] = caracter;
      } else {
        longitud = 0;
        descartar = true;
      }
    }
  }
}

void leerComandosSerial() {
  leerComandosDesde(
    Serial,
    bufferComando,
    sizeof(bufferComando),
    longitudComando,
    descartarComando
  );
}

void actualizarServidorWifi() {
  if (WiFi.status() != WL_CONNECTED) {
    if (client.connected()) {
      client.stop();
    }
    longitudComandoWifi = 0;
    descartarComandoWifi = false;
    servidorIniciado = false;

    const unsigned long ahora = millis();
    if (ahora - ultimoIntentoWifi >= INTERVALO_RECONEXION_WIFI_MS) {
      ultimoIntentoWifi = ahora;
      WiFi.reconnect();
    }
    return;
  }

  if (!servidorIniciado) {
    server.begin();
    servidorIniciado = true;
    Serial.println(String("INFO,WIFI,READY,") + WiFi.localIP().toString());
  }

  if (!client.connected()) {
    client.stop();
    WiFiClient nuevoCliente = server.available();
    if (nuevoCliente) {
      client = nuevoCliente;
      client.setNoDelay(true);
      longitudComandoWifi = 0;
      descartarComandoWifi = false;
    }
  }
}

void leerComandosWiFi() {
  if (WiFi.status() == WL_CONNECTED && client.connected()) {
    leerComandosDesde(
      client,
      bufferComandoWifi,
      sizeof(bufferComandoWifi),
      longitudComandoWifi,
      descartarComandoWifi
    );
  }
}

void procesarTecla(char tecla) {
  if (tecla == 'A') {
    setpoint = max(20.0, setpoint - PASO_SETPOINT);
  } else if (tecla == 'B') {
    setpoint = min(50.0, setpoint + PASO_SETPOINT);
  } else if (tecla == 'C') {
    controlActivo = true;
    controladorPID.SetMode(AUTOMATIC);
  } else if (tecla == 'D') {
    controlActivo = false;
    controladorPID.SetMode(MANUAL);
    salidaPID = 0.0;
    aplicarActuadores(false, 0.0);
  }
}

void actualizarControl() {
  const unsigned long ahora = millis();
  if (ahora - ultimaLectura < INTERVALO_CONTROL_MS) {
    return;
  }
  ultimaLectura = ahora;

  temperatura = leerTemperaturaLM35();
  sensorOK = isfinite(temperatura) && temperatura >= 0.0 && temperatura <= 100.0;

  if (!sensorOK || !controlActivo) {
    salidaPID = 0.0;
    aplicarActuadores(false, 0.0);
    return;
  }

  if (temperatura > setpoint + HISTERESIS_C) {
    aplicarActuadores(true, 0.0);
    return;
  }

  digitalWrite(PIN_PELTIER, PELTIER_ACTIVO_ALTO ? LOW : HIGH);
  if (temperatura < setpoint) {
    controladorPID.Compute();
    aplicarActuadores(false, salidaPID);
  } else {
    salidaPID = 0.0;
    aplicarActuadores(false, 0.0);
  }
}

void enviarDatos() {
  const unsigned long ahora = millis();
  if (ahora - ultimoDato < INTERVALO_DATOS_MS) {
    return;
  }
  ultimoDato = ahora;

  const double error = sensorOK ? setpoint - temperatura : 0.0;
  salidaDual.print("DATA,");
  if (sensorOK) {
    salidaDual.print(temperatura, 2);
  } else {
    salidaDual.print("nan");
  }
  salidaDual.print(',');
  salidaDual.print(setpoint, 2);
  salidaDual.print(',');
  salidaDual.print(kp, 2);
  salidaDual.print(',');
  salidaDual.print(error, 2);
  salidaDual.print(',');
  salidaDual.print(salidaPID, 2);
  salidaDual.print(',');
  salidaDual.print(anguloServo);
  salidaDual.print(',');
  salidaDual.print(controlActivo ? 1 : 0);
  salidaDual.print(',');
  salidaDual.print(sensorOK ? 1 : 0);
  salidaDual.write('\n');
}

void setup() {
  Serial.begin(115200);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  analogReadResolution(12);
  pinMode(PIN_LM35, INPUT);
  pinMode(PIN_PELTIER, OUTPUT);
  digitalWrite(PIN_PELTIER, PELTIER_ACTIVO_ALTO ? LOW : HIGH);

  servoDimer.setPeriodHertz(50);
  servoDimer.attach(PIN_SERVO_DIMER, 500, 2400);
  servoDimer.write(ANGULO_DIMER_MINIMO);

  controladorPID.SetOutputLimits(0.0, 100.0);
  controladorPID.SetSampleTime(INTERVALO_CONTROL_MS);
  controladorPID.SetMode(MANUAL);

  for (uint8_t i = 0; i < NUM_LECTURAS_FILTRO; ++i) {
    lecturasADC[i] = analogRead(PIN_LM35);
    delay(10);
  }
  temperatura = leerTemperaturaLM35();
  sensorOK = isfinite(temperatura) && temperatura >= 0.0 && temperatura <= 100.0;
}

void loop() {
  actualizarServidorWifi();
  leerComandosSerial();
  leerComandosWiFi();

  const char tecla = teclado.getKey();
  if (tecla != NO_KEY) {
    procesarTecla(tecla);
  }

  actualizarControl();
  enviarDatos();
}
