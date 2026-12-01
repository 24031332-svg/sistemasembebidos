# ==============================================================================
# 1. IMPORTACIÓN DE LIBRERÍAS
# ==============================================================================
import tkinter as tk                     # Librería estándar de Python para interfaces gráficas (GUI)
from tkinter import ttk, messagebox      # ttk: widgets estilizados (combobox, separadores); messagebox: alertas emergentes
import serial                            # Librería (pyserial) para comunicación serie por USB/UART con el ESP32
import serial.tools.list_ports           # Utilidad para escanear los puertos COM disponibles en el sistema operativo
import threading                         # Permite ejecutar la lectura serial en segundo plano (hilo) sin congelar la GUI
import time                              # Para controlar pausas y tiempos de espera

# ==============================================================================
# 2. CLASE PRINCIPAL DE LA APLICACIÓN
# ==============================================================================
class InterfazControlESP32LM35:
    def __init__(self, root):
        # Configuración inicial de la ventana principal ('root')
        self.root = root
        self.root.title("Control Térmico Cíclico - ESP32 & LM35")
        self.root.geometry("870x570")        # Tamaño fijo de la ventana (Ancho x Alto en píxeles)
        self.root.resizable(False, False)    # Bloquea el cambio de tamaño para no desacomodar el termómetro
        self.root.configure(bg="#212529")    # Color de fondo oscuro principal (gris carbón)

        # --- Variables de comunicación y control de hilos ---
        self.puerto_serie = None             # Almacenará el objeto de conexión serial activa
        self.hilo_lectura = None             # Almacenará el hilo secundario que escucha al ESP32
        self.leyendo = False                 # Bandera para iniciar o detener el bucle de lectura serial

        # --- Variables de estado del sistema térmico ---
        self.temp_actual = 25.0              # Temperatura actual leída del sensor LM35 (°C)
        self.temp_high = 60.0                # Umbral superior (Límite HIGH): al llegar aquí, deja de calentar / empieza a enfriar
        self.temp_low = 20.0                 # Umbral inferior (Límite LOW): al bajar aquí, empieza a calentar / deja de enfriar
        self.estado_sistema = "DETENIDO"     # Estado textual enviado por el ESP32 ("CALENTANDO", "ENFRIANDO", "DETENIDO")
        self.sistema_activo = False          # Indica si el ciclo automático está corriendo en el microcontrolador
        self.esp32_conectado = False         # Bandera booleana del estado de la conexión USB

        # --- Inicialización de estilos, interfaz y dibujo inicial ---
        self._crear_estilos()
        self._crear_layout()
        self.actualizar_lista_puertos()      # Busca puertos COM disponibles al abrir la app
        self.dibujar_termometro(self.temp_actual) # Dibuja el termómetro inicial en 25.0 °C

    # ==========================================================================
    # 3. CONFIGURACIÓN DE ESTILOS VISUALES
    # ==========================================================================
    def _crear_estilos(self):
        self.style = ttk.Style()
        self.style.theme_use("clam")         # Tema limpio que permite personalizar colores fácilmente
        self.style.configure("TLabel", background="#212529", foreground="#ffffff", font=("Segoe UI", 10))
        self.style.configure("Title.TLabel", font=("Segoe UI", 13, "bold"), foreground="#00d2d3")   # Títulos en cian
        self.style.configure("Header.TLabel", font=("Segoe UI", 11, "bold"), foreground="#f8f9fa")  # Subtítulos claros

    # ==========================================================================
    # 4. CONSTRUCCIÓN DE LA INTERFAZ GRÁFICA (LAYOUT)
    # ==========================================================================
    def _crear_layout(self):
        # Contenedor principal que abarca toda la ventana
        main_frame = tk.Frame(self.root, bg="#212529")
        main_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=15)

        # --- PANEL IZQUIERDO: Termómetro Gráfico ---
        left_frame = tk.Frame(main_frame, bg="#2b3035", bd=2, relief=tk.GROOVE)
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=False, padx=(0, 10), ipadx=10, ipady=10)

        lbl_term_title = ttk.Label(left_frame, text="Sensor LM35", style="Header.TLabel", background="#2b3035")
        lbl_term_title.pack(pady=(10, 5))

        # Lienzo (Canvas) donde se dibujará dinámicamente el tubo, bulbo y mercurio del termómetro
        self.canvas_term = tk.Canvas(left_frame, width=220, height=440, bg="#2b3035", highlightthickness=0)
        self.canvas_term.pack()

        # --- PANEL DERECHO: Controles y Telemetría ---
        right_frame = tk.Frame(main_frame, bg="#2b3035", bd=2, relief=tk.GROOVE)
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, ipadx=15, ipady=10)

        # SECCIÓN 1: Conexión Serie
        lbl_conn = ttk.Label(right_frame, text="1. Conexión Serie ESP32", style="Title.TLabel", background="#2b3035")
        lbl_conn.pack(anchor="w", pady=(5, 5))

        frame_conn = tk.Frame(right_frame, bg="#2b3035")
        frame_conn.pack(fill=tk.X, pady=5)

        self.combo_puertos = ttk.Combobox(frame_conn, state="readonly", width=18)
        self.combo_puertos.pack(side=tk.LEFT, padx=(0, 5))

        btn_refresh = tk.Button(frame_conn, text="🔄", command=self.actualizar_lista_puertos, bg="#495057", fg="white", font=("Segoe UI", 9, "bold"), width=3)
        btn_refresh.pack(side=tk.LEFT, padx=2)

        self.btn_conectar = tk.Button(frame_conn, text="Conectar", command=self.toggle_conexion, bg="#0d6efd", fg="white", font=("Segoe UI", 9, "bold"), width=10)
        self.btn_conectar.pack(side=tk.LEFT, padx=5)

        self.lbl_estado_conn = tk.Label(right_frame, text="● ESP32 Desconectado", fg="#dc3545", bg="#2b3035", font=("Segoe UI", 10, "bold"))
        self.lbl_estado_conn.pack(anchor="w", pady=(0, 5))

        ttk.Separator(right_frame, orient="horizontal").pack(fill=tk.X, pady=8)

        # SECCIÓN 2: Configuración de Umbrales de Temperatura
        lbl_param = ttk.Label(right_frame, text="2. Configuración de Umbrales (°C)", style="Title.TLabel", background="#2b3035")
        lbl_param.pack(anchor="w", pady=(5, 5))

        frame_inputs = tk.Frame(right_frame, bg="#2b3035")
        frame_inputs.pack(fill=tk.X, pady=5)

        # Campo de entrada para Límite HIGH
        tk.Label(frame_inputs, text="Límite HIGH:", fg="white", bg="#2b3035", font=("Segoe UI", 10)).grid(row=0, column=0, sticky="w", pady=4)
        self.entry_high = tk.Entry(frame_inputs, width=8, font=("Segoe UI", 10, "bold"), justify="center")
        self.entry_high.insert(0, "60.0")   # Valor inicial por defecto
        self.entry_high.grid(row=0, column=1, padx=10, pady=4)

        # Campo de entrada para Límite LOW
        tk.Label(frame_inputs, text="Límite LOW:", fg="white", bg="#2b3035", font=("Segoe UI", 10)).grid(row=1, column=0, sticky="w", pady=4)
        self.entry_low = tk.Entry(frame_inputs, width=8, font=("Segoe UI", 10, "bold"), justify="center")
        self.entry_low.insert(0, "20.0")    # Valor inicial por defecto
        self.entry_low.grid(row=1, column=1, padx=10, pady=4)

        # Botones para elegir si los umbrales se controlan desde la PC o con potenciómetros físicos en el ESP32
        # Nacen deshabilitados (state="disabled") hasta que se establezca la conexión serial
        self.btn_enviar_param = tk.Button(frame_inputs, text="Aplicar por Software", command=self.enviar_parametros, bg="#198754", fg="white", font=("Segoe UI", 9, "bold"), state="disabled")
        self.btn_enviar_param.grid(row=0, column=2, padx=10, pady=2)

        self.btn_mod_pot = tk.Button(frame_inputs, text="Modo Potenciómetros", command=self.activar_potenciometros, bg="#6c757d", fg="white", font=("Segoe UI", 9, "bold"), state="disabled")
        self.btn_mod_pot.grid(row=1, column=2, padx=10, pady=2)

        ttk.Separator(right_frame, orient="horizontal").pack(fill=tk.X, pady=8)

        # SECCIÓN 3: Control de Ciclo (Arranque y Paro)
        lbl_ctrl = ttk.Label(right_frame, text="3. Control del Sistema", style="Title.TLabel", background="#2b3035")
        lbl_ctrl.pack(anchor="w", pady=(5, 5))

        frame_botones = tk.Frame(right_frame, bg="#2b3035")
        frame_botones.pack(fill=tk.X, pady=5)

        self.btn_iniciar = tk.Button(frame_botones, text="▶ INICIAR CICLO", command=self.iniciar_ciclo, bg="#0d6efd", fg="white", font=("Segoe UI", 11, "bold"), height=2, width=15, state="disabled")
        self.btn_iniciar.pack(side=tk.LEFT, padx=(0, 10))

        self.btn_detener = tk.Button(frame_botones, text="⏹ DETENER TODO", command=self.detener_ciclo, bg="#dc3545", fg="white", font=("Segoe UI", 11, "bold"), height=2, width=15, state="disabled")
        self.btn_detener.pack(side=tk.LEFT)

        ttk.Separator(right_frame, orient="horizontal").pack(fill=tk.X, pady=10)

        # SECCIÓN 4: Monitor en Tiempo Real
        frame_status = tk.Frame(right_frame, bg="#1e2225", bd=1, relief=tk.SOLID)
        frame_status.pack(fill=tk.BOTH, expand=True, pady=5, ipadx=10, ipady=10)

        tk.Label(frame_status, text="MONITOR EN TIEMPO REAL", fg="#888", bg="#1e2225", font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=5)

        self.lbl_temp_actual = tk.Label(frame_status, text="Temperatura: -- °C", fg="#ffffff", bg="#1e2225", font=("Segoe UI", 14, "bold"))
        self.lbl_temp_actual.pack(anchor="w", padx=10, pady=2)

        self.lbl_estado_act = tk.Label(frame_status, text="Estado: DETENIDO", fg="#ffc107", bg="#1e2225", font=("Segoe UI", 12, "bold"))
        self.lbl_estado_act.pack(anchor="w", padx=10, pady=2)

        self.lbl_rangos_act = tk.Label(frame_status, text="Rangos: Low 20.0°C | High 60.0°C", fg="#00d2d3", bg="#1e2225", font=("Segoe UI", 10))
        self.lbl_rangos_act.pack(anchor="w", padx=10, pady=2)

    # ==========================================================================
    # 5. DIBUJO DINÁMICO DEL TERMÓMETRO EN EL CANVAS
    # ==========================================================================
    def dibujar_termometro(self, temp):
        canvas = self.canvas_term
        canvas.delete("all")                 # Limpia el dibujo anterior antes de trazar el nuevo

        # Geometría del termómetro (coordenadas en píxeles dentro del Canvas)
        cx = 100                             # Centro horizontal del tubo
        top_y = 40                           # Coordenada Y superior (equivale a 100 °C)
        bot_y = 330                          # Coordenada Y inferior del tubo (equivale a 0 °C)
        bulb_cy = 360                        # Centro Y del bulbo circular inferior
        bulb_r = 28                          # Radio del bulbo
        tube_w = 20                          # Ancho del tubo vertical

        # Limita el valor visual entre 0°C y 100°C para que el líquido no se salga del tubo
        t_min, t_max = 0.0, 100.0
        temp_clamped = max(t_min, min(t_max, temp))

        # --- Cálculo de color dinámico (Gradiente Térmico) ---
        # factor va de 0.0 (0°C = Azul puro) a 1.0 (100°C = Rojo puro)
        factor = (temp_clamped - t_min) / (t_max - t_min)
        r = int(255 * factor)
        b = int(255 * (1 - factor))
        g = int(50 * (1 - abs(factor - 0.5) * 2))
        color_mercurio = f"#{r:02x}{g:02x}{b:02x}" # Convierte valores RGB a formato hexadecimal (ej. #ff0000)

        # Dibuja la carcasa exterior del termómetro (bulbo y tubo vacío)
        canvas.create_oval(cx - bulb_r - 2, bulb_cy - bulb_r - 2, cx + bulb_r + 2, bulb_cy + bulb_r + 2, fill="#1e2225", outline="#495057", width=2)
        canvas.create_rectangle(cx - (tube_w / 2) - 2, top_y - 2, cx + (tube_w / 2) + 2, bot_y + 2, fill="#1e2225", outline="#495057", width=2)

        # Calcula la posición vertical (Y) de los límites HIGH y LOW
        y_high = bot_y - ((self.temp_high - t_min) / (t_max - t_min)) * (bot_y - top_y)
        y_low = bot_y - ((self.temp_low - t_min) / (t_max - t_min)) * (bot_y - top_y)

        # Dibuja las líneas punteadas de referencia para HIGH (rojo) y LOW (celeste)
        canvas.create_line(cx - 30, y_high, cx + 30, y_high, fill="#ff6b6b", width=2, dash=(4, 2))
        canvas.create_text(cx + 60, y_high, text=f"HIGH\n{self.temp_high:.1f}°C", fill="#ff6b6b", font=("Segoe UI", 8, "bold"))

        canvas.create_line(cx - 30, y_low, cx + 30, y_low, fill="#48dbfb", width=2, dash=(4, 2))
        canvas.create_text(cx + 60, y_low, text=f"LOW\n{self.temp_low:.1f}°C", fill="#48dbfb", font=("Segoe UI", 8, "bold"))

        # Dibuja el líquido interior (mercurio) según la temperatura actual
        y_fluido = bot_y - ((temp_clamped - t_min) / (t_max - t_min)) * (bot_y - top_y)
        canvas.create_oval(cx - bulb_r + 4, bulb_cy - bulb_r + 4, cx + bulb_r - 4, bulb_cy + bulb_r - 4, fill=color_mercurio, outline="")
        canvas.create_rectangle(cx - (tube_w / 2) + 4, y_fluido, cx + (tube_w / 2) - 4, bot_y + 10, fill=color_mercurio, outline="")

        # Dibuja la escala graduada a la izquierda (marcas cada 20 °C desde 0 hasta 100)
        for t in range(0, 101, 20):
            y_pos = bot_y - ((t - t_min) / (t_max - t_min)) * (bot_y - top_y)
            canvas.create_line(cx - (tube_w / 2) - 2, y_pos, cx - (tube_w / 2) - 8, y_pos, fill="#888", width=1)
            canvas.create_text(cx - 20, y_pos, text=str(t), fill="#aaa", font=("Segoe UI", 7))

        # Escribe el valor numérico exacto dentro del bulbo
        canvas.create_text(cx, bulb_cy, text=f"{temp:.1f}°", fill="white", font=("Segoe UI", 10, "bold"))

    # ==========================================================================
    # 6. GESTIÓN DE CONEXIÓN SERIAL
    # ==========================================================================
    def actualizar_lista_puertos(self):
        puertos = serial.tools.list_ports.comports()
        self.combo_puertos["values"] = [p.device for p in puertos]
        if puertos:
            self.combo_puertos.current(0)

    def toggle_conexion(self):
        if not self.esp32_conectado:
            puerto = self.combo_puertos.get()
            if not puerto:
                messagebox.showwarning("Atención", "Por favor selecciona un puerto COM.")
                return
            try:
                self.puerto_serie = serial.Serial(puerto, 115200, timeout=1)
                time.sleep(1.5)              # Espera 1.5s a que el ESP32 termine de reiniciarse tras abrir el puerto
                self.esp32_conectado = True
                self.leyendo = True

                # Habilita todos los botones de control y actualiza indicadores visuales
                self.lbl_estado_conn.config(text=f"● Conectado ({puerto})", fg="#20c997")
                self.btn_conectar.config(text="Desconectar", bg="#6c757d")
                self.btn_enviar_param.config(state="normal")
                self.btn_mod_pot.config(state="normal")
                self.btn_iniciar.config(state="normal")
                self.btn_detener.config(state="normal")

                # Arranca el hilo de lectura en segundo plano
                self.hilo_lectura = threading.Thread(target=self._leer_puerto_serie, daemon=True)
                self.hilo_lectura.start()

            except Exception as e:
                messagebox.showerror("Error de Conexión", f"No se pudo abrir el puerto: {e}")
        else:
            self.desconectar()

    def desconectar(self):
        self.leyendo = False
        if self.puerto_serie and self.puerto_serie.is_open:
            self.puerto_serie.close()

        # Restaura la interfaz al estado desconectado y bloquea los botones de acción
        self.esp32_conectado = False
        self.lbl_estado_conn.config(text="● ESP32 Desconectado", fg="#dc3545")
        self.btn_conectar.config(text="Conectar", bg="#0d6efd")
        self.btn_enviar_param.config(state="disabled")
        self.btn_mod_pot.config(state="disabled")
        self.btn_iniciar.config(state="disabled")
        self.btn_detener.config(state="disabled")

    # ==========================================================================
    # 7. RECEPCIÓN Y PARSEO DE TELEMETRÍA (Segundo plano)
    # ==========================================================================
    def _leer_puerto_serie(self):
        while self.leyendo and self.puerto_serie and self.puerto_serie.is_open:
            try:
                linea = self.puerto_serie.readline().decode('utf-8', errors='ignore').strip()
                # Protocolo esperado desde el ESP32: "DATA:temp,estado,high,low,activo"
                # Ejemplo: "DATA:28.50,CALENTANDO,60.0,20.0,1"
                if linea.startswith("DATA:"):
                    datos = linea.replace("DATA:", "").split(",")
                    if len(datos) == 5:
                        temp = float(datos[0])
                        estado = datos[1]
                        high = float(datos[2])
                        low = float(datos[3])
                        activo = datos[4] == "1"

                        # Envía los datos al hilo principal de Tkinter para actualizar la pantalla de forma segura
                        self.root.after(0, self._actualizar_interfaz, temp, estado, high, low, activo)
            except Exception:
                pass
            time.sleep(0.1)                  # Pausa de 100 ms entre lecturas

    def _actualizar_interfaz(self, temp, estado, high, low, activo):
        # Guarda los valores recibidos
        self.temp_actual = temp
        self.estado_sistema = estado
        self.temp_high = high
        self.temp_low = low
        self.sistema_activo = activo

        # Actualiza los textos del monitor en tiempo real
        self.lbl_temp_actual.config(text=f"Temperatura LM35: {temp:.2f} °C")
        self.lbl_estado_act.config(text=f"Estado: {estado}")
        self.lbl_rangos_act.config(text=f"Rangos: Low {low:.1f}°C | High {high:.1f}°C")

        # Cambia el color del texto de estado según la acción térmica actual
        if estado == "CALENTANDO":
            self.lbl_estado_act.config(fg="#ff6b6b") # Rojo claro
        elif estado == "ENFRIANDO":
            self.lbl_estado_act.config(fg="#48dbfb") # Azul claro
        else:
            self.lbl_estado_act.config(fg="#ffc107") # Amarillo (DETENIDO / IDLE)

        # Redibuja el termómetro con la nueva temperatura y umbrales
        self.dibujar_termometro(temp)

    # ==========================================================================
    # 8. ENVÍO DE COMANDOS AL ESP32
    # ==========================================================================
    def enviar_comando(self, cmd):
        if self.puerto_serie and self.puerto_serie.is_open:
            try:
                self.puerto_serie.write(f"{cmd}\n".encode('utf-8'))
            except Exception as e:
                messagebox.showerror("Error", f"Error al enviar datos: {e}")

    def enviar_parametros(self):
        try:
            # Lee y convierte a número decimal lo escrito en las cajas de texto
            h = float(self.entry_high.get())
            l = float(self.entry_low.get())

            # Validación lógica: el límite superior no puede ser menor o igual al inferior
            if h <= l:
                messagebox.showwarning("Parámetros Inválidos", "El límite HIGH debe ser mayor que el límite LOW.")
                return

            # Envía comando con formato "SET:60.0,20.0"
            self.enviar_comando(f"SET:{h:.1f},{l:.1f}")
        except ValueError:
            # Captura el error si el usuario escribió letras o dejó el campo vacío
            messagebox.showerror("Error", "Ingresa valores numéricos válidos.")

    def activar_potenciometros(self):
        # Indica al ESP32 que ignore los valores de la PC y vuelva a leer los potenciómetros físicos
        self.enviar_comando("ENABLE_POT")

    def iniciar_ciclo(self):
        # Ordena al ESP32 comenzar el control automático de temperatura
        self.enviar_comando("START")

    def detener_ciclo(self):
        # Ordena al ESP32 apagar resistencias/ventiladores y detener el ciclo
        self.enviar_comando("STOP")

# ==============================================================================
# 9. PUNTO DE ENTRADA Y CIERRE LIMPIO
# ==============================================================================
if __name__ == "__main__":
    root = tk.Tk()
    app = InterfazControlESP32LM35(root)

    def al_cerrar():
        app.desconectar()                    # Cierra el puerto serie antes de salir
        root.destroy()                       # Cierra la ventana gráfica

    root.protocol("WM_DELETE_WINDOW", al_cerrar)
    root.mainloop()