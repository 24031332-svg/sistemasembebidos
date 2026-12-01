# ==============================================================================
# 1. IMPORTACIÓN DE LIBRERÍAS
# ==============================================================================
import tkinter as tk                     # Librería estándar de Python para interfaces gráficas (GUI)
from tkinter import ttk, messagebox      # ttk: widgets estilizados (Combobox); messagebox: ventanas emergentes de aviso/error
import serial                            # Librería (pyserial) para la comunicación serie por USB/UART con el ESP32
import serial.tools.list_ports           # Herramienta para detectar los puertos COM disponibles en la computadora
import threading                         # Permite ejecutar la lectura serial en segundo plano (hilo) sin congelar la pantalla
import time                              # Para controlar pausas y tiempos de espera

# ==============================================================================
# 2. CLASE PRINCIPAL DE LA APLICACIÓN
# ==============================================================================
class VisualizadorTermometroTeclado:
    def __init__(self, root):
        # Configuración inicial de la ventana principal ('root')
        self.root = root
        self.root.title("Comprobación de Datos - LM35, Relés & Teclado ESP32")
        self.root.geometry("450x640")        # Dimensiones fijas de la ventana (Ancho x Alto en píxeles)
        self.root.resizable(False, False)    # Impide redimensionar la ventana para mantener intacto el diseño del termómetro
        self.root.configure(bg="#1e1e2e")    # Color de fondo oscuro principal (paleta Catppuccin Mocha)

        # --- Variables de comunicación serial ---
        self.puerto_serie = None             # Almacenará el objeto de conexión serial activa
        self.leyendo = False                 # Bandera booleana que controla el estado de conexión y el bucle de lectura

        # --- Variables de estado del sistema térmico y actuadores ---
        self.temp_actual = 25.0              # Temperatura actual leída desde el sensor LM35 (°C)
        self.temp_high = 60.0                # Umbral superior (HIGH Level) recibido desde el ESP32 / teclado matricial
        self.temp_low = 20.0                 # Umbral inferior (LOW Level) recibido desde el ESP32 / teclado matricial
        self.estado_sistema = "DETENIDO"     # Estado general del proceso enviado por el microcontrolador
        self.foco_activo = False             # Estado del relé conectado al canal IN2 (Calefacción / Foco)
        self.vent_activo = False             # Estado del relé conectado al canal IN1 (Enfriamiento / Ventiladores)

        # --- Inicialización de la interfaz y dibujo base ---
        self._crear_interfaz()               # Construye todos los paneles, botones y etiquetas
        self.actualizar_puertos()            # Escanea los puertos COM disponibles al arrancar
        self.dibujar_termometro()            # Dibuja el termómetro inicial con los valores por defecto

    # ==========================================================================
    # 3. CONSTRUCCIÓN DE LA INTERFAZ GRÁFICA (GUI)
    # ==========================================================================
    def _crear_interfaz(self):
        # --- SECCIÓN 1: Panel Superior de Conexión ---
        frame_top = tk.Frame(self.root, bg="#1e1e2e")
        frame_top.pack(fill=tk.X, padx=20, pady=10)

        # Lista desplegable (Combobox) de solo lectura para elegir el puerto COM
        self.combo_puertos = ttk.Combobox(frame_top, state="readonly", width=15)
        self.combo_puertos.pack(side=tk.LEFT, padx=(0, 5))

        # Botón para volver a escanear puertos USB conectados
        btn_refresh = tk.Button(frame_top, text="🔄", command=self.actualizar_puertos, bg="#313244", fg="white", bd=0, width=3)
        btn_refresh.pack(side=tk.LEFT, padx=2)

        # Botón principal para abrir o cerrar la comunicación serial
        self.btn_conectar = tk.Button(frame_top, text="Conectar", command=self.toggle_conexion, bg="#89b4fa", fg="#11111b", font=("Segoe UI", 9, "bold"))
        self.btn_conectar.pack(side=tk.LEFT, padx=5)

        # --- SECCIÓN 2: Lienzo (Canvas) del Termómetro Animado ---
        self.canvas_term = tk.Canvas(self.root, width=410, height=430, bg="#11111b", highlightthickness=1, highlightbackground="#313244")
        self.canvas_term.pack(padx=20, pady=5)

        # --- SECCIÓN 3: Indicadores de Estado de Actuadores (Relés IN2 e IN1) ---
        frame_actuadores = tk.Frame(self.root, bg="#1e1e2e")
        frame_actuadores.pack(fill=tk.X, padx=20, pady=5)

        # Etiqueta izquierda: muestra si el foco (relé IN2) está encendido o apagado
        self.lbl_foco = tk.Label(frame_actuadores, text="🔴 FOCO (IN2): OFF", fg="#6c7086", bg="#1e1e2e", font=("Segoe UI", 9, "bold"))
        self.lbl_foco.pack(side=tk.LEFT, expand=True)

        # Etiqueta derecha: muestra si los ventiladores (relé IN1) están encendidos o apagados
        self.lbl_vent = tk.Label(frame_actuadores, text="❄ VENTILADORES (IN1): OFF", fg="#6c7086", bg="#1e1e2e", font=("Segoe UI", 9, "bold"))
        self.lbl_vent.pack(side=tk.RIGHT, expand=True)

        # --- SECCIÓN 4: Barra Inferior de Estado / Mensajes del Teclado ---
        # Muestra mensajes de conexión o las acciones realizadas desde el teclado matricial del ESP32
        self.lbl_estado = tk.Label(self.root, text="Estado: Selecciona el puerto COM y conecta", fg="#f9e2af", bg="#1e1e2e", font=("Segoe UI", 10, "bold"))
        self.lbl_estado.pack(pady=(5, 10))

    # ==========================================================================
    # 4. DIBUJO DINÁMICO DEL TERMÓMETRO EN EL CANVAS
    # ==========================================================================
    def dibujar_termometro(self):
        canvas = self.canvas_term
        canvas.delete("all")                 # Borra el fotograma anterior para redibujar limpio

        # Coordenadas base en píxeles dentro del Canvas (410x430)
        cx = 110                             # Posición horizontal (X) del centro del termómetro
        top_y = 50                           # Coordenada Y superior del tubo (representa 100 °C)
        bot_y = 350                          # Coordenada Y inferior del tubo (representa 0 °C)
        bulb_cy = 380                        # Coordenada Y del centro del bulbo inferior
        bulb_r = 25                          # Radio del bulbo en píxeles
        tube_w = 20                          # Ancho del tubo en píxeles

        t_min, t_max = 0.0, 100.0            # Rango visual de la escala del termómetro (0°C a 100°C)

        # --- Dibujo del contorno exterior del termómetro ---
        canvas.create_oval(cx - bulb_r - 2, bulb_cy - bulb_r - 2, cx + bulb_r + 2, bulb_cy + bulb_r + 2, fill="#181825", outline="#45475a", width=2)
        canvas.create_rectangle(cx - (tube_w / 2) - 2, top_y - 2, cx + (tube_w / 2) + 2, bot_y + 2, fill="#181825", outline="#45475a", width=2)

        # --- Cálculo de altura y color dinámico del líquido (Mercurio) ---
        # Asegura que el valor visual no desborde el tubo si la lectura sale de 0-100°C
        temp_clamped = max(t_min, min(t_max, self.temp_actual))
        
        # Interpolación de color: 0.0 = Azul frío (#0000ff) -> 1.0 = Rojo caliente (#ff0000)
        factor = (temp_clamped - t_min) / (t_max - t_min)
        r = int(255 * factor)
        b = int(255 * (1 - factor))
        g = int(50 * (1 - abs(factor - 0.5) * 2))
        color_mercurio = f"#{r:02x}{g:02x}{b:02x}"

        # Calcula el punto Y hasta donde sube la columna de líquido y la dibuja
        y_fluido = bot_y - (factor * (bot_y - top_y))
        canvas.create_oval(cx - bulb_r + 4, bulb_cy - bulb_r + 4, cx + bulb_r - 4, bulb_cy + bulb_r - 4, fill=color_mercurio, outline="")
        canvas.create_rectangle(cx - (tube_w / 2) + 4, y_fluido, cx + (tube_w / 2) - 4, bot_y + 10, fill=color_mercurio, outline="")

        # --- Marcas de graduación numérica (lado izquierdo) ---
        for t in range(0, 101, 20):
            y_pos = bot_y - ((t - t_min) / (t_max - t_min)) * (bot_y - top_y)
            canvas.create_line(cx - (tube_w / 2) - 2, y_pos, cx - (tube_w / 2) - 8, y_pos, fill="#a6adc8", width=1)
            canvas.create_text(cx - 22, y_pos, text=f"{t}°", fill="#bac2de", font=("Segoe UI", 8))

        # --- Línea punteada roja: Umbral Superior (HIGH Level) ---
        high_clamped = max(t_min, min(t_max, self.temp_high))
        y_high = bot_y - ((high_clamped - t_min) / (t_max - t_min)) * (bot_y - top_y)
        canvas.create_line(cx - 35, y_high, cx + 120, y_high, fill="#f38ba8", width=2, dash=(4, 2))
        canvas.create_text(cx + 130, y_high, text=f"HIGH Level\n{self.temp_high:.1f} °C", fill="#f38ba8", font=("Segoe UI", 10, "bold"), anchor="w")

        # --- Línea punteada celeste: Umbral Inferior (LOW Level) ---
        low_clamped = max(t_min, min(t_max, self.temp_low))
        y_low = bot_y - ((low_clamped - t_min) / (t_max - t_min)) * (bot_y - top_y)
        canvas.create_line(cx - 35, y_low, cx + 120, y_low, fill="#89dceb", width=2, dash=(4, 2))
        canvas.create_text(cx + 130, y_low, text=f"LOW Level\n{self.temp_low:.1f} °C", fill="#89dceb", font=("Segoe UI", 10, "bold"), anchor="w")

        # --- Valor numérico exacto centrado dentro del bulbo ---
        canvas.create_text(cx, bulb_cy, text=f"{self.temp_actual:.1f}°", fill="white", font=("Segoe UI", 9, "bold"))

    # ==========================================================================
    # 5. GESTIÓN DE PUERTOS Y CONEXIÓN SERIAL
    # ==========================================================================
    def actualizar_puertos(self):
        puertos = serial.tools.list_ports.comports()
        self.combo_puertos["values"] = [p.device for p in puertos]
        if puertos:
            self.combo_puertos.current(0)

    def toggle_conexion(self):
        # Si no está conectado, intenta abrir el puerto seleccionado
        if not self.leyendo:
            puerto = self.combo_puertos.get()
            if not puerto:
                messagebox.showwarning("Aviso", "Selecciona un puerto COM.")
                return
            try:
                # Abre la comunicación a 115200 baudios
                self.puerto_serie = serial.Serial(puerto, 115200, timeout=1)
                time.sleep(1)                # Espera 1 segundo para estabilizar el reinicio del ESP32
                self.leyendo = True
                self.btn_conectar.config(text="Desconectar", bg="#f38ba8")
                self.lbl_estado.config(text="● Sistema Conectado y Operativo")
                
                # Inicia el hilo secundario para escuchar datos continuamente sin trabar la ventana
                threading.Thread(target=self._leer_puerto, daemon=True).start()
            except Exception as e:
                messagebox.showerror("Error", f"No se pudo conectar: {e}")
        
        # Si ya estaba conectado, cierra el puerto y reinicia las etiquetas visuales
        else:
            self.leyendo = False
            if self.puerto_serie and self.puerto_serie.is_open:
                self.puerto_serie.close()
            self.btn_conectar.config(text="Conectar", bg="#89b4fa")
            self.lbl_estado.config(text="Estado: Desconectado")
            self.lbl_foco.config(text="🔴 FOCO (IN2): OFF", fg="#6c7086")
            self.lbl_vent.config(text="❄ VENTILADORES (IN1): OFF", fg="#6c7086")

    # ==========================================================================
    # 6. RECEPCIÓN Y PROCESAMIENTO DE TELEMETRÍA (Segundo plano)
    # ==========================================================================
    def _leer_puerto(self):
        # Nota: Este código es únicamente un monitor/visualizador (solo recibe datos, no envía comandos)
        while self.leyendo and self.puerto_serie and self.puerto_serie.is_open:
            try:
                linea = self.puerto_serie.readline().decode('utf-8', errors='ignore').strip()
                
                # Protocolo 1: Datos continuos de sensores, umbrales y relés
                # Formato esperado: "DATA:temp,estado,high,low,foco,vent" -> ej. "DATA:32.5,CALENTANDO,60.0,20.0,1