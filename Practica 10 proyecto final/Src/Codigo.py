import sys
import time
import math
import serial
import serial.tools.list_ports

from collections import deque

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel,
    QPushButton, QVBoxLayout, QHBoxLayout,
    QGridLayout, QGroupBox, QComboBox, QDoubleSpinBox, QMessageBox
)

from PyQt5.QtCore import QTimer

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure


class Interfaz(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Control proporcional de temperatura")
        self.setMinimumSize(950, 700)

        self.serial = None
        self.controlSolicitado = False
        self.ultimoDato = 0
        self.referencia = 30.0
        self.kp = 10.0
        self.ki = 0.0
        self.kd = 0.0
        self.tiempoInicio = time.time()

        self.tiempos = deque(maxlen=300)
        self.temperaturas = deque(maxlen=300)
        self.referencias = deque(maxlen=300)

        self.crearInterfaz()

        self.timerDatos = QTimer()
        self.timerDatos.timeout.connect(self.leerSerial)
        self.timerDatos.start(50)

        self.timerGrafica = QTimer()
        self.timerGrafica.timeout.connect(self.actualizarGrafica)
        self.timerGrafica.start(500)

        self.timerEstado = QTimer()
        self.timerEstado.timeout.connect(self.verificarConexionDatos)
        self.timerEstado.start(500)

    # -----------------------------------------

    def crearInterfaz(self):

        central = QWidget()
        self.setCentralWidget(central)

        layoutPrincipal = QVBoxLayout(central)

        # CONEXION

        grupoConexion = QGroupBox("Conexion con ESP32")
        layoutConexion = QHBoxLayout()

        self.comboPuerto = QComboBox()
        self.actualizarPuertos()

        self.btnActualizar = QPushButton("Actualizar puertos")
        self.btnActualizar.clicked.connect(self.actualizarPuertos)

        self.btnConectar = QPushButton("Conectar")
        self.btnConectar.clicked.connect(self.conectarESP32)

        self.btnDesconectar = QPushButton("Desconectar")
        self.btnDesconectar.clicked.connect(self.desconectarESP32)
        self.btnDesconectar.setEnabled(False)

        self.estadoConexion = QLabel("Desconectado")

        layoutConexion.addWidget(QLabel("Puerto:"))
        layoutConexion.addWidget(self.comboPuerto)
        layoutConexion.addWidget(self.btnActualizar)
        layoutConexion.addWidget(self.btnConectar)
        layoutConexion.addWidget(self.btnDesconectar)
        layoutConexion.addWidget(self.estadoConexion)

        grupoConexion.setLayout(layoutConexion)
        layoutPrincipal.addWidget(grupoConexion)

        # CONTROL

        grupoConfig = QGroupBox("Control del sistema")
        layoutConfig = QGridLayout()
        layoutConfig.setHorizontalSpacing(12)
        layoutConfig.setVerticalSpacing(8)

        self.btnIniciar = QPushButton("Iniciar control")
        self.btnIniciar.clicked.connect(self.iniciarControl)

        self.btnDetener = QPushButton("Detener control")
        self.btnDetener.clicked.connect(self.detenerControl)

        self.btnIniciar.setEnabled(False)
        self.btnDetener.setEnabled(False)

        self.spinReferencia = QDoubleSpinBox()
        self.spinReferencia.setRange(20.0, 50.0)
        self.spinReferencia.setDecimals(1)
        self.spinReferencia.setSingleStep(0.5)
        self.spinReferencia.setSuffix(" °C")
        self.spinReferencia.setValue(self.referencia)
        self.spinReferencia.valueChanged.connect(self.actualizarReferencia)

        self.btnEstablecerReferencia = QPushButton("Fijar Objetivo")
        self.btnEstablecerReferencia.clicked.connect(
            self.establecerReferencia
        )
        self.btnEstablecerReferencia.setEnabled(False)

        self.spinKp = QDoubleSpinBox()
        self.spinKp.setRange(0.0, 10.0)
        self.spinKp.setDecimals(1)
        self.spinKp.setSingleStep(0.1)
        self.spinKp.setValue(self.kp)

        self.spinKi = QDoubleSpinBox()
        self.spinKi.setRange(0.0, 10.0)
        self.spinKi.setDecimals(2)
        self.spinKi.setSingleStep(0.1)
        self.spinKi.setValue(self.ki)

        self.spinKd = QDoubleSpinBox()
        self.spinKd.setRange(0.0, 10.0)
        self.spinKd.setDecimals(2)
        self.spinKd.setSingleStep(0.1)
        self.spinKd.setValue(self.kd)

        for control in (self.spinKp, self.spinKi, self.spinKd):
            control.setMaximumWidth(100)

        self.btnAplicarPID = QPushButton("Aplicar PID")
        self.btnAplicarPID.clicked.connect(self.aplicarPID)
        self.btnAplicarPID.setEnabled(False)

        layoutConfig.addWidget(self.btnIniciar, 0, 0, 1, 2)
        layoutConfig.addWidget(self.btnDetener, 0, 2, 1, 2)
        layoutConfig.addWidget(
            QLabel("Temperatura Objetivo (°C):"), 1, 0
        )
        layoutConfig.addWidget(self.spinReferencia, 1, 1, 1, 2)
        layoutConfig.addWidget(self.btnEstablecerReferencia, 1, 3, 1, 2)
        layoutConfig.addWidget(QLabel("Kp:"), 2, 0)
        layoutConfig.addWidget(self.spinKp, 2, 1)
        layoutConfig.addWidget(QLabel("Ki:"), 2, 2)
        layoutConfig.addWidget(self.spinKi, 2, 3)
        layoutConfig.addWidget(QLabel("Kd:"), 2, 4)
        layoutConfig.addWidget(self.spinKd, 2, 5)
        layoutConfig.addWidget(self.btnAplicarPID, 3, 0, 1, 6)

        grupoConfig.setLayout(layoutConfig)
        layoutPrincipal.addWidget(grupoConfig)

        # MONITOREO

        grupoMonitor = QGroupBox("Monitoreo del sistema")
        layoutMonitor = QGridLayout()

        self.lblTemperatura = QLabel("-- °C")
        self.lblReferencia = QLabel("-- °C")
        self.lblKp = QLabel("--")
        self.lblError = QLabel("-- °C")
        self.lblSalida = QLabel("-- %")
        self.lblAngulo = QLabel("-- °")
        self.lblControl = QLabel("Detenido")
        self.lblSensor = QLabel("Sin datos")

        datos = [
            ("Temperatura actual:", self.lblTemperatura),
            ("Temperatura de referencia:", self.lblReferencia),
            ("Ganancia proporcional Kp:", self.lblKp),
            ("Error:", self.lblError),
            ("Salida del controlador:", self.lblSalida),
            ("Angulo del servo:", self.lblAngulo),
            ("Estado del control:", self.lblControl),
            ("Estado del sensor:", self.lblSensor)
        ]

        for fila, (texto, etiqueta) in enumerate(datos):
            layoutMonitor.addWidget(QLabel(texto), fila, 0)
            layoutMonitor.addWidget(etiqueta, fila, 1)

        grupoMonitor.setLayout(layoutMonitor)
        layoutPrincipal.addWidget(grupoMonitor)

        # OBSERVACIONES

        grupoObservaciones = QGroupBox("Observaciones del sistema")
        layoutObservaciones = QVBoxLayout()

        self.lblObservacion = QLabel(
            "Esperando conexion con la ESP32..."
        )

        self.lblObservacion.setWordWrap(True)

        layoutObservaciones.addWidget(self.lblObservacion)

        grupoObservaciones.setLayout(layoutObservaciones)
        layoutPrincipal.addWidget(grupoObservaciones)

        # GRAFICA

        grupoGrafica = QGroupBox("Temperatura en tiempo real")
        layoutGrafica = QVBoxLayout()

        self.figura = Figure()
        self.canvas = FigureCanvasQTAgg(self.figura)

        self.ax = self.figura.add_subplot(111)
        self.ax.set_xlabel("Tiempo (s)")
        self.ax.set_ylabel("Temperatura (°C)")
        self.ax.grid(True)

        layoutGrafica.addWidget(self.canvas)
        grupoGrafica.setLayout(layoutGrafica)

        layoutPrincipal.addWidget(grupoGrafica)

    # -----------------------------------------

    def actualizarPuertos(self):

        puertoActual = self.comboPuerto.currentText()
        self.comboPuerto.clear()

        puertos = serial.tools.list_ports.comports()

        for puerto in puertos:
            self.comboPuerto.addItem(puerto.device)

        indice = self.comboPuerto.findText(puertoActual)

        if indice >= 0:
            self.comboPuerto.setCurrentIndex(indice)

    # -----------------------------------------

    def conectarESP32(self):

        puerto = self.comboPuerto.currentText()

        if not puerto:
            QMessageBox.warning(
                self,
                "Puerto no encontrado",
                "Selecciona un puerto serial."
            )
            return

        try:
            self.serial = serial.Serial(
                puerto,
                115200,
                timeout=0.05
            )

            time.sleep(2)
            self.serial.reset_input_buffer()

            self.ultimoDato = time.time()

            self.estadoConexion.setText("Conectado")
            self.lblObservacion.setText(
                "Conexion establecida. Esperando datos del sensor..."
            )

            self.btnConectar.setEnabled(False)
            self.btnDesconectar.setEnabled(True)
            self.btnIniciar.setEnabled(True)
            self.btnEstablecerReferencia.setEnabled(True)
            self.btnAplicarPID.setEnabled(True)

        except serial.SerialException as e:

            QMessageBox.critical(
                self,
                "Error de conexion",
                str(e)
            )

    # -----------------------------------------

    def enviarComando(self, comando):

        if not self.serial or not self.serial.is_open:
            return False

        try:
            self.serial.write((comando + "\n").encode())
            return True
        except (serial.SerialException, OSError) as error:
            QMessageBox.warning(
                self,
                "Error de comunicación",
                f"No se pudo enviar el comando al ESP32: {error}"
            )
            self.desconectarESP32(enviarStop=False)
            return False

    # -----------------------------------------

    def actualizarReferencia(self, valor):

        self.referencia = float(valor)

    # -----------------------------------------

    def establecerReferencia(self):

        if not self.serial or not self.serial.is_open:
            return

        self.referencia = self.spinReferencia.value()
        self.enviarComando(f"SET_REF,{self.referencia:.1f}")

    # -----------------------------------------

    def aplicarPID(self):

        if not self.serial or not self.serial.is_open:
            return

        self.kp = self.spinKp.value()
        self.ki = self.spinKi.value()
        self.kd = self.spinKd.value()
        self.enviarComando(
            f"PID_TUNE,{self.kp:.2f},{self.ki:.2f},{self.kd:.2f}"
        )

    # -----------------------------------------

    def iniciarControl(self):

        if not self.serial or not self.serial.is_open:
            return

        self.enviarComando("START")

        self.controlSolicitado = True

        self.btnIniciar.setEnabled(False)
        self.btnDetener.setEnabled(True)

    # -----------------------------------------

    def detenerControl(self):

        self.controlSolicitado = False
        self.enviarComando("STOP")

        conectado = (
            self.serial is not None and self.serial.is_open
        )

        self.btnIniciar.setEnabled(conectado)
        self.btnDetener.setEnabled(False)

    # -----------------------------------------

    def leerSerial(self):

        if not self.serial or not self.serial.is_open:
            return

        try:
            while self.serial.in_waiting:

                linea = self.serial.readline().decode(
                    "utf-8", errors="ignore"
                ).strip()

                if linea.startswith("DATA,"):
                    self.procesarDatos(linea)
                elif linea.startswith("PID_TUNED,"):
                    self.procesarTunings(linea)

        except (serial.SerialException, OSError):

            self.desconectarESP32()

    # -----------------------------------------

    def procesarTunings(self, linea):

        try:
            datos = linea.split(",")
            if len(datos) != 4 or datos[0] != "PID_TUNED":
                return

            kp, ki, kd = (float(valor) for valor in datos[1:])
            if not all(math.isfinite(valor) for valor in (kp, ki, kd)):
                return
            if not all(0.0 <= valor <= 10.0 for valor in (kp, ki, kd)):
                return

            self.kp, self.ki, self.kd = kp, ki, kd
            if not self.spinKp.hasFocus():
                self.spinKp.setValue(kp)
            if not self.spinKi.hasFocus():
                self.spinKi.setValue(ki)
            if not self.spinKd.hasFocus():
                self.spinKd.setValue(kd)
            self.lblKp.setText(f"{kp:.2f}")
        except (ValueError, TypeError, IndexError):
            return

    # -----------------------------------------

    def procesarDatos(self, linea):

        try:
            datos = linea.split(",")

            # ESP32 envia 9 campos
            if len(datos) != 9 or datos[0] != "DATA":
                return

            temperatura = float(datos[1])
            referencia = float(datos[2])
            kp = float(datos[3])
            error = float(datos[4])
            salida = float(datos[5])
            angulo = int(datos[6])
            activo = int(datos[7])
            sensorOK = int(datos[8])

            if (
                not math.isfinite(referencia)
                or not math.isfinite(kp)
                or not 0.0 <= kp <= 10.0
                or not math.isfinite(error)
                or not math.isfinite(salida)
                or activo not in (0, 1)
                or sensorOK not in (0, 1)
                or not 0 <= angulo <= 100
            ):
                return

            self.referencia = referencia
            if 20.0 <= referencia <= 50.0 and not self.spinReferencia.hasFocus():
                self.spinReferencia.setValue(referencia)
            self.kp = kp
            if not self.spinKp.hasFocus():
                self.spinKp.setValue(kp)

            self.ultimoDato = time.time()

            # PARAMETROS

            self.lblReferencia.setText(
                f"{referencia:.2f} °C"
            )

            self.lblKp.setText(f"{kp:.2f}")

            # CONTROL

            self.lblError.setText(f"{error:.2f} °C")
            self.lblSalida.setText(f"{salida:.2f} %")
            self.lblAngulo.setText(f"{angulo} °")

            self.lblControl.setText(
                "Activo" if activo else "Detenido"
            )

            self.lblSensor.setText(
                "Correcto" if sensorOK else "Error"
            )

            # TEMPERATURA Y OBSERVACIONES

            if not sensorOK or not math.isfinite(temperatura):

                self.lblTemperatura.setText("-- °C")

                self.lblObservacion.setText(
                    "ERROR: No se recibe una lectura valida "
                    "del LM35 en GPIO 34. Revisa el sensor "
                    "y sus conexiones."
                )

            else:

                self.lblTemperatura.setText(
                    f"{temperatura:.2f} °C"
                )

                tiempo = time.time() - self.tiempoInicio

                self.tiempos.append(tiempo)
                self.temperaturas.append(temperatura)
                self.referencias.append(referencia)

                if not activo:

                    self.lblObservacion.setText(
                        "Control detenido. La ESP32 continua "
                        "monitoreando la temperatura."
                    )

                elif temperatura > referencia + 2.0:

                    self.lblObservacion.setText(
                        "Temperatura por encima del setpoint + 2 °C. "
                        "El control activa el enfriamiento Peltier."
                    )

                elif temperatura < referencia:

                    self.lblObservacion.setText(
                        "Temperatura por debajo del setpoint. "
                        "El PID regula el dimmer."
                    )

                else:

                    self.lblObservacion.setText(
                        "Temperatura dentro de la banda de histéresis."
                    )

        except (ValueError, TypeError, IndexError):
            return

    # -----------------------------------------

    def verificarConexionDatos(self):

        if not self.serial or not self.serial.is_open:
            return

        if time.time() - self.ultimoDato > 3:

            self.lblObservacion.setText(
                "ADVERTENCIA: No se reciben datos de la ESP32. "
                "Revisa la comunicacion serial."
            )

            self.lblSensor.setText("Sin comunicacion")
            self.lblTemperatura.setText("-- °C")

    # -----------------------------------------

    def actualizarGrafica(self):

        if not self.tiempos:
            return

        self.ax.clear()

        self.ax.plot(
            list(self.tiempos),
            list(self.temperaturas),
            label="Temperatura medida"
        )

        self.ax.plot(
            list(self.tiempos),
            list(self.referencias),
            label="Temperatura de referencia",
            linestyle="--"
        )

        self.ax.set_xlabel("Tiempo (s)")
        self.ax.set_ylabel("Temperatura (°C)")
        self.ax.set_title("Respuesta del sistema")
        self.ax.grid(True)
        self.ax.legend()

        self.canvas.draw()

    # -----------------------------------------

    def desconectarESP32(self, enviarStop=True):

        self.controlSolicitado = False
        errorDesconexion = None

        if self.serial and self.serial.is_open:
            if enviarStop:
                try:
                    self.serial.write(b"STOP\n")
                except (serial.SerialException, OSError) as error:
                    errorDesconexion = (
                        f"No se pudo enviar STOP antes de desconectar: {error}"
                    )
            try:
                self.serial.close()
            except (serial.SerialException, OSError) as error:
                errorDesconexion = (
                    f"No se pudo cerrar el puerto serial: {error}"
                )

        self.serial = None

        self.estadoConexion.setText("Desconectado")
        self.lblObservacion.setText(
            "ESP32 desconectada."
        )

        self.lblSensor.setText("Sin datos")
        self.lblTemperatura.setText("-- °C")

        self.btnConectar.setEnabled(True)
        self.btnDesconectar.setEnabled(False)
        self.btnIniciar.setEnabled(False)
        self.btnDetener.setEnabled(False)
        self.btnEstablecerReferencia.setEnabled(False)
        self.btnAplicarPID.setEnabled(False)

        if errorDesconexion:
            QMessageBox.warning(
                self,
                "Desconexión incompleta",
                errorDesconexion
            )

    # -----------------------------------------

    def closeEvent(self, event):

        self.desconectarESP32()
        event.accept()


if __name__ == "__main__":

    app = QApplication(sys.argv)

    ventana = Interfaz()
    ventana.show()

    sys.exit(app.exec_())