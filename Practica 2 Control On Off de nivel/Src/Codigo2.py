# ==============================================================================
# 1. IMPORTACIÓN DE LIBRERÍAS
# ==============================================================================
import customtkinter as ctk  # Librería moderna basada en Tkinter para interfaces gráficas atractivas
import serial                # Librería (pyserial) para la comunicación por puerto serie (USB/UART) con el ESP32
import json                  # Para codificar y decodificar datos en formato JSON (clave-valor)
import threading             # Permite ejecutar tareas en segundo plano (hilos) sin congelar la interfaz
import time                  # Para manejar pausas y retardos de tiempo

# ==============================================================================
# 2. CONFIGURACIÓN INICIAL Y GLOBAL
# ==============================================================================
PUERTO_SERIAL = 'COM7'       # Puerto donde está conectado el ESP32 (ej. 'COM3' en Windows, '/dev/ttyUSB0' en Linux)
BAUDRATE = 115200            # Velocidad de comunicación (debe coincidir exactamente con Serial.begin(115200) del ESP32)

ctk.set_appearance_mode("Dark")      # Establece el tema visual oscuro para toda la ventana
ctk.set_default_color_theme("blue")  # Establece el color de acento (botones, sliders) en azul

# ==============================================================================
# 3. CLASE PRINCIPAL DE LA APLICACIÓN (Hereda de ctk.CTk, la ventana principal)
# ==============================================================================
class WaterControlApp(ctk.CTk):
    def __init__(self):
        super().__init__()   # Inicializa la clase padre (ctk.CTk) para crear la ventana base

        # Configuración básica de la ventana
        self.title("Control de Nivel de Agua - ESP32")
        self.geometry("920x620") # Ancho x Alto en píxeles

        # --- Variables de estado del sistema ---
        self.nivel = 0               # Porcentaje actual de agua en el tanque principal (0 a 100%)
        self.ml = 0                  # Volumen actual en mililitros
        self.high = 80               # Umbral máximo (H): cuando llega aquí, debe detener el llenado
        self.low = 30                # Umbral mínimo (L): cuando baja de aquí, debe iniciar el llenado
        self.param_sel = 0           # Indica qué parámetro está seleccionado en los botones físicos del ESP32 (0=H, 1=L)
        self.bomba_llenado = False   # Estado de la bomba que llena el depósito principal (True = encendida)
        self.bomba_vaciado = False   # Estado de la bomba que vacía hacia el tanque de reserva (True = encendida)
        self.anim_offset = 0         # Variable auxiliar para mover las líneas punteadas y simular agua cayendo

        # Bandera de control: evita que los datos entrantes del ESP32 muevan el slider
        # mientras el usuario lo está arrastrando manualmente con el ratón.
        self.user_editing = False  

        # --- Inicialización de Hardware y GUI ---
        self.ser = None              # Variable que guardará el objeto de conexión serial
        self.conectar_serial()       # Intenta abrir el puerto COM al arrancar

        self.crear_interfaz()        # Construye todos los elementos visuales (tanques, textos, sliders)

        # --- Hilo secundario para lectura serial ---
        # Si leyéramos el puerto serial en el hilo principal, la ventana se congelaría esperando datos.
        self.running = True          # Bandera para mantener vivo el bucle del hilo
        # daemon=True asegura que el hilo se cierre automáticamente si se cierra la ventana principal
        self.thread = threading.Thread(target=self.leer_serial, daemon=True)
        self.thread.start()          # Arranca la ejecución en segundo plano

        # --- Inicio del ciclo de animación ---
        self.actualizar_animacion()  # Llama por primera vez a la función que redibuja los tanques

    # ==========================================================================
    # 4. GESTIÓN DE CONEXIÓN SERIAL
    # ==========================================================================
    def conectar_serial(self):
        try:
            # Abre el puerto con timeout=1 (espera máximo 1 segundo al intentar leer una línea)
            self.ser = serial.Serial(PUERTO_SERIAL, BAUDRATE, timeout=1)
        except Exception as e:
            # Si el puerto está ocupado o desconectado, captura el error para que el programa no colapse
            print(f"No se pudo conectar al puerto {PUERTO_SERIAL}: {e}")

    # ==========================================================================
    # 5. CONSTRUCCIÓN DE LA INTERFAZ GRÁFICA (GUI)
    # ==========================================================================
    def crear_interfaz(self):
        # Configuración de cuadrícula (Grid):
        # Columna 0 (Lienzo) tiene peso 3 (ocupa 75% del ancho)
        # Columna 1 (Panel de control) tiene peso 1 (ocupa 25% del ancho)
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # --- PANEL IZQUIERDO: Lienzo (Canvas) para dibujar los tanques ---
        self.frame_canvas = ctk.CTkFrame(self)
        self.frame_canvas.grid(row=0, column=0, padx=15, pady=15, sticky="nsew")

        # Canvas es un área de dibujo libre donde trazaremos rectángulos y líneas
        self.canvas = ctk.CTkCanvas(self.frame_canvas, bg="#121212", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=10, pady=10)

        # --- PANEL DERECHO: Controles y telemetría ---
        self.frame_control = ctk.CTkFrame(self, corner_radius=10)
        self.frame_control.grid(row=0, column=1, padx=15, pady=15, sticky="nsew")

        # Etiquetas informativas (Labels)
        ctk.CTkLabel(self.frame_control, text="Panel de Estado", font=("Arial", 18, "bold")).pack(pady=10)

        self.lbl_nivel = ctk.CTkLabel(self.frame_control, text="Nivel: 0 %", font=("Arial", 14))
        self.lbl_nivel.pack(pady=5)

        self.lbl_volumen = ctk.CTkLabel(self.frame_control, text="Mililitros: 0 ml", font=("Arial", 14))
        self.lbl_volumen.pack(pady=5)

        self.lbl_estado = ctk.CTkLabel(self.frame_control, text="Estado: IDLE", font=("Arial", 14, "bold"))
        self.lbl_estado.pack(pady=10)

        self.lbl_seleccion = ctk.CTkLabel(self.frame_control, text="Sel. Físico: High (H)", font=("Arial", 11, "italic"), text_color="#aaaaaa")
        self.lbl_seleccion.pack(pady=2)

        # --- Controles deslizantes (Sliders) para Umbral Alto (H) ---
        ctk.CTkLabel(self.frame_control, text="Umbral Alto (H %):", font=("Arial", 12)).pack(pady=(15, 2))
        # number_of_steps=19 divide el rango (5 a 100, diferencia de 95) en saltos de 5 en 5 (95 / 19 = 5)
        self.slider_high = ctk.CTkSlider(self.frame_control, from_=5, to=100, number_of_steps=19, command=self.on_high_change)
        # Eventos del ratón: activan y desactivan 'user_editing' al hacer clic y soltar el slider
        self.slider_high.bind("<Button-1>", lambda e: setattr(self, 'user_editing', True))
        self.slider_high.bind("<ButtonRelease-1>", lambda e: setattr(self, 'user_editing', False))
        self.slider_high.set(self.high)
        self.slider_high.pack(pady=5)

        self.lbl_high_val = ctk.CTkLabel(self.frame_control, text=f"H: {self.high}%", font=("Arial", 12, "bold"))
        self.lbl_high_val.pack()

        # --- Controles deslizantes (Sliders) para Umbral Bajo (L) ---
        ctk.CTkLabel(self.frame_control, text="Umbral Bajo (L %):", font=("Arial", 12)).pack(pady=(15, 2))
        self.slider_low = ctk.CTkSlider(self.frame_control, from_=0, to=95, number_of_steps=19, command=self.on_low_change)
        self.slider_low.bind("<Button-1>", lambda e: setattr(self, 'user_editing', True))
        self.slider_low.bind("<ButtonRelease-1>", lambda e: setattr(self, 'user_editing', False))
        self.slider_low.set(self.low)
        self.slider_low.pack(pady=5)

        self.lbl_low_val = ctk.CTkLabel(self.frame_control, text=f"L: {self.low}%", font=("Arial", 12, "bold"))
        self.lbl_low_val.pack()

    # ==========================================================================
    # 6. LÓGICA DE VALIDACIÓN Y ENVÍO DE COMANDOS AL ESP32
    # ==========================================================================
    def on_high_change(self, val):
        val = int(val)
        # Regla de seguridad (histéresis): H nunca puede ser menor o igual que L.
        # Si el usuario intenta bajarlo más que L, se fuerza a ser al menos L + 5%.
        if val <= self.low:
            val = self.low + 5
            self.slider_high.set(val)
        self.high = val
        self.lbl_high_val.configure(text=f"H: {self.high}%")
        self.enviar_comandos() # Envía el nuevo valor al microcontrolador

    def on_low_change(self, val):
        val = int(val)
        # Regla de seguridad: L nunca puede ser mayor o igual que H.
        if val >= self.high:
            val = self.high - 5
            self.slider_low.set(val)
        self.low = val
        self.lbl_low_val.configure(text=f"L: {self.low}%")
        self.enviar_comandos() # Envía el nuevo valor al microcontrolador

    def enviar_comandos(self):
        # Verifica que el puerto esté abierto antes de intentar escribir
        if self.ser and self.ser.is_open:
            # Empaqueta los umbrales en un string JSON terminado en salto de línea (\n)
            # Ejemplo enviado: '{"highLevel": 80, "lowLevel": 30}\n'
            data = json.dumps({"highLevel": self.high, "lowLevel": self.low}) + "\n"
            self.ser.write(data.encode('utf-8')) # Convierte el texto a bytes y lo transmite

    # ==========================================================================
    # 7. RECEPCIÓN DE DATOS DESDE EL ESP32 (Se ejecuta en segundo plano)
    # ==========================================================================
    def leer_serial(self):
        while self.running:
            if self.ser and self.ser.is_open:
                try:
                    # Lee hasta encontrar un salto de línea, decodifica de bytes a texto y quita espacios extra
                    line = self.ser.readline().decode('utf-8').strip()
                    if line:
                        # Convierte el texto JSON recibido en un diccionario de Python
                        payload = json.loads(line)
                        
                        # Actualiza las variables locales usando .get() (si falta alguna clave, conserva el valor anterior)
                        self.nivel = payload.get("nivel", self.nivel)
                        self.ml = payload.get("ml", self.ml)
                        self.param_sel = payload.get("param_sel", self.param_sel)
                        self.bomba_llenado = payload.get("bomba_llenado", False)
                        self.bomba_vaciado = payload.get("bomba_vaciado", False)

                        # Sincronización bidireccional: si se cambiaron H o L mediante botones físicos en el ESP32,
                        # actualiza la interfaz en pantalla (solo si el usuario no está moviendo los sliders con el ratón).
                        if not self.user_editing:
                            self.high = payload.get("high", self.high)
                            self.low = payload.get("low", self.low)
                            self.slider_high.set(self.high)
                            self.slider_low.set(self.low)
                            self.lbl_high_val.configure(text=f"H: {self.high}%")
                            self.lbl_low_val.configure(text=f"L: {self.low}%")

                except Exception:
                    # Ignora líneas corruptas o JSON incompletos (común al iniciar la conexión serial)
                    pass
            time.sleep(0.05) # Pequeña pausa de 50ms para no saturar el procesador (CPU)

    # ==========================================================================
    # 8. MOTOR DE ANIMACIÓN Y RENDERIZADO VISUAL
    # ==========================================================================
    def actualizar_animacion(self):
        # Borra todo lo dibujado en el fotograma anterior para redibujar desde cero
        self.canvas.delete("all")

        # --- DIBUJO DEL TANQUE 1 (Depósito Principal) ---
        # Coordenadas: (x1, y1) esquina superior izquierda, (x2, y2) esquina inferior derecha
        t1_x1, t1_y1, t1_x2, t1_y2 = 100, 100, 280, 440
        self.canvas.create_rectangle(t1_x1, t1_y1, t1_x2, t1_y2, outline="white", width=4)
        self.canvas.create_text((t1_x1 + t1_x2) / 2, t1_y1 - 25, text="Depósito Principal", fill="white", font=("Arial", 14, "bold"))

        # Cálculo de la altura del agua en píxeles (Nota: en pantallas, Y=0 está arriba y crece hacia abajo)
        h_max = t1_y2 - t1_y1                         # Altura total del tanque en píxeles (340 px)
        h_agua_1 = (self.nivel / 100.0) * h_max       # Altura proporcional al porcentaje actual
        y_agua_1 = t1_y2 - h_agua_1                   # Coordenada Y donde empieza la superficie del agua
        
        if h_agua_1 > 0:
            # Dibuja el rectángulo azul del agua desde la superficie (y_agua_1) hasta el fondo (t1_y2)
            self.canvas.create_rectangle(t1_x1 + 4, y_agua_1, t1_x2 - 4, t1_y2 - 2, fill="#00aaff", outline="")

        # --- DIBUJO DE LÍNEAS DE UMBRAL (H y L) ---
        y_h = t1_y2 - (self.high / 100.0) * h_max     # Posición Y de la línea roja (High)
        y_l = t1_y2 - (self.low / 100.0) * h_max      # Posición Y de la línea amarilla (Low)

        # Línea punteada y texto para umbral Alto (H)
        self.canvas.create_line(t1_x1 - 15, y_h, t1_x2 + 15, y_h, fill="#ff4444", dash=(4, 4), width=2)
        self.canvas.create_text(t1_x1 - 35, y_h, text=f"H:{self.high}%", fill="#ff4444", font=("Arial", 10, "bold"))

        # Línea punteada y texto para umbral Bajo (L)
        self.canvas.create_line(t1_x1 - 15, y_l, t1_x2 + 15, y_l, fill="#ffbb00", dash=(4, 4), width=2)
        self.canvas.create_text(t1_x1 - 35, y_l, text=f"L:{self.low}%", fill="#ffbb00", font=("Arial", 10, "bold"))

        # --- DIBUJO DEL TANQUE 2 (Tanque Reserva) ---
        t2_x1, t2_y1, t2_x2, t2_y2 = 380, 100, 560, 440
        self.canvas.create_rectangle(t2_x1, t2_y1, t2_x2, t2_y2, outline="white", width=4)
        self.canvas.create_text((t2_x1 + t2_x2) / 2, t2_y1 - 25, text="Tanque Reserva", fill="white", font=("Arial", 14, "bold"))

        # El nivel de la reserva se calcula de forma inversa (100 - nivel), asumiendo un sistema cerrado entre ambos tanques
        h_agua_2 = ((100 - self.nivel) / 100.0) * h_max
        y_agua_2 = t2_y2 - h_agua_2
        if h_agua_2 > 0:
            self.canvas.create_rectangle(t2_x1 + 4, y_agua_2, t2_x2 - 4, t2_y2 - 2, fill="#0077cc", outline="")

        # --- ANIMACIÓN DE FLUJO (Chorros de agua) ---
        # Incrementa el desplazamiento de los guiones de 0 a 18 para crear la ilusión óptica de caída
        self.anim_offset = (self.anim_offset + 2) % 20

        if self.bomba_llenado:
            # Dibuja un chorro animado cayendo en el centro del Depósito Principal
            x_stream = (t1_x1 + t1_x2) / 2
            self.canvas.create_line(x_stream, t1_y1, x_stream, y_agua_1 if y_agua_1 > t1_y1 else t1_y2 - 5,
                                    fill="#00e5ff", width=6, dash=(8, 8), dashoffset=-self.anim_offset)
            self.lbl_estado.configure(text="Estado: LLENANDO", text_color="#00ff77")

        elif self.bomba_vaciado:
            # Dibuja un chorro animado cayendo en el centro del Tanque Reserva
            x_stream = (t2_x1 + t2_x2) / 2
            self.canvas.create_line(x_stream, t2_y1, x_stream, y_agua_2 if y_agua_2 > t2_y1 else t2_y2 - 5,
                                    fill="#00e5ff", width=6, dash=(8, 8), dashoffset=-self.anim_offset)
            self.lbl_estado.configure(text="Estado: VACIANDO", text_color="#ff5555")
        # (Nota: Si ninguna bomba está activa, el texto de estado permanece como estaba; se podría añadir un 'else' para volver a "IDLE")

        # --- ACTUALIZACIÓN DE ETIQUETAS DE TEXTO ---
        txt_sel = "Sel. Físico: High (H)" if self.param_sel == 0 else "Sel. Físico: Low (L)"
        self.lbl_seleccion.configure(text=txt_sel)

        self.lbl_nivel.configure(text=f"Nivel: {self.nivel} %")
        self.lbl_volumen.configure(text=f"Mililitros: {self.ml} ml")

        # Programa la próxima ejecución de esta misma función dentro de 50 milisegundos (~20 FPS)
        self.after(50, self.actualizar_animacion)

    # ==========================================================================
    # 9. CIERRE SEGURO DE LA APLICACIÓN
    # ==========================================================================
    def on_closing(self):
        self.running = False         # Detiene el bucle infinito del hilo de lectura serial
        if self.ser and self.ser.is_open:
            self.ser.close()         # Libera el puerto COM para que otros programas (como Arduino IDE) puedan usarlo
        self.destroy()               # Destruye la ventana y cierra el programa

# ==============================================================================
# 10. PUNTO DE ENTRADA DEL PROGRAMA
# ==============================================================================
if __name__ == "__main__":
    app = WaterControlApp()                                # Crea una instancia de la aplicación
    app.protocol("WM_DELETE_WINDOW", app.on_closing)       # Vincula la 'X' de cerrar ventana con la limpieza segura
    app.mainloop()                                         # Inicia el bucle principal de eventos de la interfaz gráfica