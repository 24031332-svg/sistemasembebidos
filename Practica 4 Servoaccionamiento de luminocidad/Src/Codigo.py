# ==============================================================================
# 1. IMPORTACIÓN DE LIBRERÍAS
# ==============================================================================
import tkinter as tk                     # Librería estándar de Python para crear interfaces gráficas (GUI)
from tkinter import ttk, messagebox      # ttk: widgets con estilo moderno; messagebox: ventanas emergentes de alerta/error
import serial                            # Librería (pyserial) para la comunicación por puerto serie con el ESP32
import serial.tools.list_ports           # Herramienta para detectar automáticamente qué puertos COM están disponibles en la PC
import threading                         # Permite ejecutar procesos en segundo plano (hilos) sin congelar la ventana
import time                              # Para manejar pausas y retardos de tiempo

# ==============================================================================
# 2. CLASE PRINCIPAL DE LA APLICACIÓN
# ==============================================================================
class ServoApp:
    def __init__(self, root):
        # 'root' es la ventana principal creada por Tkinter
        self.root = root
        self.root.title("Control de Servomotor - ESP32")
        self.root.geometry("450x550")    # Dimensiones fijas de la ventana (Ancho x Alto en píxeles)
        self.root.resizable(False, False)# Impide que el usuario redimensione la ventana

        # --- Variables de comunicación serial ---
        self.arduino = None                         # Objeto que almacenará la conexión serial activa
        self.puerto_seleccionado = tk.StringVar()   # Variable especial de Tkinter vinculada al menú desplegable (Combobox)
        self.conectado = False                      # Bandera booleana que indica si hay conexión abierta
        self.hilo_lectura = None                    # Variable que almacenará el hilo de lectura en segundo plano

        # --- Variables de estado vinculadas a la interfaz ---
        # Usar IntVar/StringVar permite que al cambiar la variable, los widgets vinculados se actualicen solos
        self.angulo_actual = tk.IntVar(value=90)            # Posición inicial del servo (90° es el punto medio)
        self.estado_conexion = tk.StringVar(value="Desconectado")

        # Llama al método encargado de dibujar todos los botones, textos y paneles
        self.crear_interfaz()

    # ==========================================================================
    # 3. CONSTRUCCIÓN DE LA INTERFAZ GRÁFICA (GUI)
    # ==========================================================================
    def crear_interfaz(self):
        # Configuración de estilo visual ('clam' ofrece un aspecto más limpio que el tema por defecto)
        style = ttk.Style()
        style.theme_use('clam')

        # --- SECCIÓN 1: Conexión Serial ---
        # LabelFrame crea un contenedor con un borde y un título en la parte superior
        frame_conexion = ttk.LabelFrame(self.root, text=" Conexión ESP32 ", padding=10)
        frame_conexion.pack(fill="x", padx=15, pady=10) # fill="x" hace que ocupe todo el ancho disponible

        # Etiqueta y menú desplegable (Combobox) para elegir el puerto COM
        ttk.Label(frame_conexion, text="Puerto COM:").grid(row=0, column=0, padx=5, pady=5)
        
        # state="readonly" evita que el usuario escriba texto inválido; solo puede elegir de la lista
        self.combo_puertos = ttk.Combobox(frame_conexion, textvariable=self.puerto_seleccionado, state="readonly", width=12)
        self.combo_puertos.grid(row=0, column=1, padx=5, pady=5)
        
        # Botón para refrescar la lista de puertos si conectaste el ESP32 después de abrir el programa
        btn_actualizar = ttk.Button(frame_conexion, text="🔄", width=3, command=self.actualizar_puertos)
        btn_actualizar.grid(row=0, column=2, padx=2)

        # Botón principal para iniciar o cerrar la conexión
        self.btn_conectar = ttk.Button(frame_conexion, text="Conectar", command=self.toggle_conexion)
        self.btn_conectar.grid(row=0, column=3, padx=5, pady=5)

        # Barra indicadora de estado (Roja = Desconectado, Verde = Conectado)
        # Se usa tk.Label (clásico) en lugar de ttk.Label porque permite cambiar fácilmente el color de fondo (bg)
        self.lbl_conexion = tk.Label(frame_conexion, textvariable=self.estado_conexion, 
                                     bg="#ff4d4d", fg="white", font=("Helvetica", 9, "bold"), padx=10, pady=2)
        self.lbl_conexion.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(5, 0))

        # --- SECCIÓN 2: Visualización de Grados ---
        frame_visor = ttk.LabelFrame(self.root, text=" Estado del Servo ", padding=10)
        frame_visor.pack(fill="x", padx=15, pady=10)

        # Número grande en el centro que muestra el ángulo exacto en tiempo real
        self.lbl_grados = ttk.Label(frame_visor, text="90°", font=("Helvetica", 36, "bold"))
        self.lbl_grados.pack(pady=5)

        # --- SECCIÓN 3: Barra Deslizante (Slider) ---
        frame_control = ttk.LabelFrame(self.root, text=" Control de Ángulo ", padding=10)
        frame_control.pack(fill="x", padx=15, pady=10)

        # Control deslizante de 0° a 180°. Cada vez que se mueve, ejecuta 'al_mover_slider'
        self.slider = ttk.Scale(frame_control, from_=0, to=180, orient="horizontal", 
                                variable=self.angulo_actual, command=self.al_mover_slider)
        self.slider.pack(fill="x", padx=10, pady=10)

        # Etiquetas visuales de los extremos (0° a la izquierda, 180° a la derecha)
        frame_limites = ttk.Frame(frame_control)
        frame_limites.pack(fill="x", padx=10)
        ttk.Label(frame_limites, text="0°").pack(side="left")
        ttk.Label(frame_limites, text="180°").pack(side="right")

        # --- SECCIÓN 4: Botones Rápidos ---
        frame_botones = ttk.LabelFrame(self.root, text=" Accesos Rápidos ", padding=10)
        frame_botones.pack(fill="x", padx=15, pady=10)

        # Botones preconfigurados para mover el servo directamente a posiciones clave
        # Se usa 'lambda' para poder pasar argumentos ("0", "90", "180") a la función enviar_comando
        btn_0 = ttk.Button(frame_botones, text="0°", command=lambda: self.enviar_comando("0"))
        btn_0.pack(side="left", expand=True, padx=5)

        btn_90 = ttk.Button(frame_botones, text="90°", command=lambda: self.enviar_comando("90"))
        btn_90.pack(side="left", expand=True, padx=5)

        btn_180 = ttk.Button(frame_botones, text="180°", command=lambda: self.enviar_comando("180"))
        btn_180.pack(side="left", expand=True, padx=5)

        # Escanea los puertos disponibles automáticamente al iniciar la aplicación
        self.actualizar_puertos()

    # ==========================================================================
    # 4. GESTIÓN DE PUERTOS Y CONEXIÓN SERIAL
    # ==========================================================================
    def actualizar_puertos(self):
        # Obtiene una lista con los nombres de todos los puertos serie activos (ej. ['COM3', 'COM7'])
        puertos = [port.device for port in serial.tools.list_ports.comports()]
        self.combo_puertos['values'] = puertos
        if puertos:
            self.combo_puertos.current(0) # Selecciona automáticamente el primer puerto encontrado

    def toggle_conexion(self):
        # Alterna entre conectar y desconectar según el estado actual
        if not self.conectado:
            puerto = self.puerto_seleccionado.get()
            if not puerto:
                messagebox.showwarning("Atención", "Selecciona un puerto COM válido.")
                return
            try:
                # Abre la comunicación serial a 115200 baudios
                self.arduino = serial.Serial(puerto, 115200, timeout=1)
                time.sleep(1) # Pausa necesaria: al abrir el puerto, muchos ESP32/Arduino se reinician
                
                # Actualiza estados y apariencia de los controles
                self.conectado = True
                self.btn_conectar.config(text="Desconectar")
                self.estado_conexion.set("Conectado a " + puerto)
                self.lbl_conexion.config(bg="#2ecc71") # Cambia la etiqueta a color verde

                # Arranca el hilo secundario para escuchar respuestas del ESP32 sin bloquear la interfaz
                self.hilo_lectura = threading.Thread(target=self.leer_puerto_serial, daemon=True)
                self.hilo_lectura.start()

            except Exception as e:
                # Muestra una ventana emergente si el puerto está ocupado por otro programa o falló
                messagebox.showerror("Error de Conexión", f"No se pudo abrir el puerto:\n{e}")
        else:
            self.desconectar()

    def desconectar(self):
        self.conectado = False # Detiene el bucle del hilo de lectura
        if self.arduino and self.arduino.is_open:
            self.arduino.close() # Libera el puerto COM
        self.btn_conectar.config(text="Conectar")
        self.estado_conexion.set("Desconectado")
        self.lbl_conexion.config(bg="#ff4d4d") # Regresa la etiqueta a color rojo

    # ==========================================================================
    # 5. ENVÍO DE COMANDOS HACIA EL ESP32
    # ==========================================================================
    def al_mover_slider(self, val):
        # ttk.Scale entrega valores decimales (float); se convierten a entero (int)
        grados = int(float(val))
        self.lbl_grados.config(text=f"{grados}°")
        self.enviar_comando(str(grados))

    def enviar_comando(self, comando):
        # Solo transmite si hay una conexión activa y abierta
        if self.conectado and self.arduino and self.arduino.is_open:
            try:
                # Agrega un salto de línea (\n) para que el ESP32 sepa dónde termina el número (ej. "90\n")
                mensaje = f"{comando}\n"
                self.arduino.write(mensaje.encode()) # Convierte el texto a bytes y lo envía por USB
            except Exception as e:
                print(f"Error al enviar datos: {e}")

    # ==========================================================================
    # 6. RECEPCIÓN DE DATOS DESDE EL ESP32 (Segundo plano)
    # ==========================================================================
    def leer_puerto_serial(self):
        """Escucha continuamente los mensajes enviados por el ESP32."""
        while self.conectado:
            try:
                # in_waiting > 0 verifica si hay bytes esperando en el búfer antes de intentar leer
                if self.arduino and self.arduino.in_waiting > 0:
                    linea = self.arduino.readline().decode('utf-8', errors='ignore').strip()
                    
                    # Protocolo de recepción: espera mensajes como "ANGULO:90" o "SERVO_READY:90"
                    if linea.startswith("ANGULO:"):
                        grados = int(linea.split(":")[1]) # Extrae el número después de los dos puntos
                        # IMPORTANTE: Tkinter no es seguro para hilos (thread-safe).
                        # Se usa root.after(0, ...) para pedirle al hilo principal que actualice la pantalla.
                        self.root.after(0, self.actualizar_gui_desde_serial, grados)
                        
                    elif linea.startswith("SERVO_READY:"):
                        grados = int(linea.split(":")[1])
                        self.root.after(0, self.actualizar_gui_desde_serial, grados)

            except Exception as e:
                print(f"Error leyendo serial: {e}")
                break
            time.sleep(0.05) # Pausa de 50 ms para reducir el consumo de CPU

    def actualizar_gui_desde_serial(self, grados):
        # Modifica el valor de la variable vinculada al slider y la etiqueta grande
        # Nota: cambiar IntVar mueve visualmente la barra sin disparar el evento 'command' del slider,
        # evitando así un bucle infinito de envíos.
        self.angulo_actual.set(grados)
        self.lbl_grados.config(text=f"{grados}°")

# ==============================================================================
# 7. PUNTO DE ENTRADA Y CIERRE SEGURO
# ==============================================================================
if __name__ == "__main__":
    root = tk.Tk()           # Crea la ventana raíz
    app = ServoApp(root)     # Inicializa la aplicación dentro de esa ventana
    
    # Función de limpieza al presionar la 'X' de la ventana
    def al_cerrar():
        app.desconectar()    # Cierra el puerto serial para evitar que quede bloqueado en Windows
        root.destroy()       # Cierra la ventana y finaliza el programa
        
    root.protocol("WM_DELETE_WINDOW", al_cerrar) # Intercepta el evento de cierre de ventana
    root.mainloop()          # Mantiene la ventana abierta escuchando clics y eventos