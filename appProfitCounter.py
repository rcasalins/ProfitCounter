import gi
import time
import json
import os
import sys

# 1. Configurar la versión de GTK
try:
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk, GLib, Gio # <-- ¡AÑADIR Gio AQUÍ!
except ValueError as e:
    print(f"Error al cargar GTK 4.0: {e}")
    print("Asegúrate de tener GTK 4 y sus bindings de Python instalados.")
    sys.exit(1)

# Archivo donde se guardará el progreso (en el directorio personal del usuario)
STATE_FILE = os.path.expanduser("~/.profit_counter_state.json")
DAILY_FILE = os.path.expanduser("~/.profit_counter_daily.json") # <-- NUEVA LÍNEA

class ProfitCounterApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="com.rafaelcasalins.Profitcounter", 
                         flags=Gio.ApplicationFlags.FLAGS_NONE) # ¡USAR GIO AQUÍ!
        
        # --- Variables de Estado ---
        # Puedes cambiar estos valores por defecto
        self.hourly_rate = 25.0  # Valor monetario por hora
        self.monthly_goal = 4000.0 # Meta mensual
        
        self.total_seconds_worked = 0.0
        self.is_running = False
        self.timer_start_time = 0
        self.timer_source = None

        # --- NUEVO: Inicializar registros diarios ---
        self.daily_records = {}
        self.load_daily_state()
        
        self.load_state()

    # --- 💾 Manejo de Persistencia ---

# appProfitCounter.py (dentro de ProfitCounterApp)

# ...
    # --- ⚙️ Configuración de la Aplicación ---

    # --- ➕ Lógica de Entrada Manual ---

    def on_add_hours_clicked(self, button):
        """Toma el valor de las horas manuales, lo añade al total y actualiza."""
        
        hours_text = self.manual_entry.get_text()
        
        try:
            hours = float(hours_text)
            
            if hours > 0:
                # Convertir horas a segundos (1 hora = 3600 segundos)
                seconds_to_add = hours * 3600.0
                
                self.total_seconds_worked += seconds_to_add

                # --- NUEVO: Guardar el tiempo manual en el día actual ---
                today_str = time.strftime("%Y-%m-%d")
                self.daily_records[today_str] = self.daily_records.get(today_str, 0.0) + seconds_to_add
                self.save_daily_state()
                # --------------------------------------------------------
                
                # Limpiar el campo de entrada después de añadir
                self.manual_entry.set_text("") 
                
                # Actualizar la pantalla y guardar el nuevo estado
                self.update_display()
                self.save_state()
                
            else:
                # Mostrar un error si el número es negativo o cero
                print("Error: Ingrese un número positivo de horas.")
                
        except ValueError:
            # Manejar el caso donde el usuario no introduce un número válido
            print("Error: La entrada debe ser un número válido (ej: 2 o 0.5).")
    
    def on_config_button_clicked(self, button):
        """Crea y muestra el diálogo para cambiar Tarifa y Meta."""
        
        # El diálogo hereda de Gtk.Dialog para tener botones de acción (OK/Cancelar)
        dialog = Gtk.Dialog(
            title="Configurar Ganancias", 
            transient_for=self.window, 
            modal=True
        )
        dialog.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dialog.add_button("Guardar", Gtk.ResponseType.OK)

        # Contenedor principal del diálogo
        content_area = dialog.get_content_area()
        
        grid = Gtk.Grid(row_spacing=10, column_spacing=10)
        grid.set_margin_top(15)
        grid.set_margin_bottom(15)
        grid.set_margin_start(15)
        grid.set_margin_end(15)
        
        content_area.append(grid)
        
        # 1. Entrada de Tarifa por Hora
        grid.attach(Gtk.Label(label="Tarifa por Hora ($):", halign=Gtk.Align.START), 0, 0, 1, 1)
        self.entry_rate = Gtk.Entry()
        self.entry_rate.set_text(str(self.hourly_rate))
        #self.entry_rate.set_input_hints(Gtk.InputHints.DIGITS)
        grid.attach(self.entry_rate, 1, 0, 1, 1)

        # 2. Entrada de Meta Mensual
        grid.attach(Gtk.Label(label="Meta Mensual ($):", halign=Gtk.Align.START), 0, 1, 1, 1)
        self.entry_goal = Gtk.Entry()
        self.entry_goal.set_text(str(self.monthly_goal))
        #self.entry_goal.set_input_hints(Gtk.InputHints.DIGITS)
        grid.attach(self.entry_goal, 1, 1, 1, 1)

        # Conectar la respuesta del diálogo
        dialog.connect("response", self.on_config_dialog_response)
        dialog.present()


    def on_config_dialog_response(self, dialog, response_id):
        """Maneja la respuesta del diálogo de configuración (Guardar o Cancelar)."""
        if response_id == Gtk.ResponseType.OK:
            try:
                # Intentar convertir los textos a números flotantes
                new_rate = float(self.entry_rate.get_text())
                new_goal = float(self.entry_goal.get_text())
                
                # Actualizar las variables de la aplicación
                self.hourly_rate = new_rate
                self.monthly_goal = new_goal
                
                # Actualizar la pantalla y guardar el nuevo estado
                self.update_display()
                self.save_state()
                
            except ValueError:
                # Manejar el caso donde el usuario introduce texto no numérico
                print("Error: Los valores de tarifa y meta deben ser números válidos.")
                # Opcional: mostrar un Gtk.AlertDialog para informar al usuario
                pass

        dialog.destroy()
# ...

    def load_state(self):
        """Carga el progreso y la configuración guardada."""
        try:
            with open(STATE_FILE, 'r') as f:
                data = json.load(f)
                self.hourly_rate = data.get('hourly_rate', self.hourly_rate)
                self.monthly_goal = data.get('monthly_goal', self.monthly_goal)
                self.total_seconds_worked = data.get('total_seconds_worked', 0.0)
                print(f"Estado cargado: {self.total_seconds_worked} segundos trabajados.")
        except (FileNotFoundError, json.JSONDecodeError):
            # Si el archivo no existe o está corrupto, usa los valores por defecto y lo guarda
            self.save_state() 

    def save_state(self):
        """Guarda el progreso y la configuración actual."""
        data = {
            'hourly_rate': self.hourly_rate,
            'monthly_goal': self.monthly_goal,
            'total_seconds_worked': self.total_seconds_worked
        }
        with open(STATE_FILE, 'w') as f:
            json.dump(data, f)

    def load_daily_state(self):
        """Carga el registro de horas trabajadas por día."""
        try:
            with open(DAILY_FILE, 'r') as f:
                self.daily_records = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            self.daily_records = {}

    def save_daily_state(self):
        """Guarda el registro de horas trabajadas por día."""
        with open(DAILY_FILE, 'w') as f:
            json.dump(self.daily_records, f)

    # --- ⚙️ Configuración de la Interfaz ---

    def do_activate(self):
        """Se llama cuando la aplicación se inicia y se activa."""
        self.window = Gtk.ApplicationWindow(application=self, title="Profit Counter")
        self.window.set_default_size(300, 250)

        # Layout principal (vertical)
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=15)
        main_box.set_margin_top(20)
        main_box.set_margin_bottom(20)
        main_box.set_margin_start(20)
        main_box.set_margin_end(20)
        self.window.set_child(main_box)

        # Etiquetas de Configuración
        self.rate_label = Gtk.Label(label=f"<b>Tarifa por Hora:</b> ${self.hourly_rate:,.2f}", use_markup=True, halign=Gtk.Align.START)
        self.goal_label = Gtk.Label(label=f"<b>Meta Mensual:</b> ${self.monthly_goal:,.2f}", use_markup=True, halign=Gtk.Align.START)
        
        # Etiquetas de Progreso
        self.earned_label = Gtk.Label(label="", use_markup=True, halign=Gtk.Align.START)
        self.remaining_label = Gtk.Label(label="", use_markup=True, halign=Gtk.Align.START)
        self.today_time_label = Gtk.Label(label="", use_markup=True, halign=Gtk.Align.START) # <-- NUEVO

        # Botones
        self.timer_button = Gtk.Button(label="▶️ INICIAR TEMPORIZADOR")
        self.timer_button.connect("clicked", self.on_timer_button_clicked)
        
        reset_button = Gtk.Button(label="🔄 REINICIAR PROGRESO (FIN DE MES)")
        reset_button.connect("clicked", self.on_reset_button_clicked)

        # --- NUEVO: Botón para abrir la configuración ---
        config_button = Gtk.Button(label="⚙️ CONFIGURAR TARIFA Y META")
        config_button.connect("clicked", self.on_config_button_clicked)

        # --- NUEVO: Controles de Entrada Manual ---
        
        # Caja horizontal para la entrada manual
        manual_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        
        # Etiqueta
        manual_label = Gtk.Label(label="Horas Manuales:")
        manual_box.append(manual_label)
        
        # Campo de entrada (será una variable de instancia para acceder a su texto)
        self.manual_entry = Gtk.Entry()
        self.manual_entry.set_placeholder_text("Ej: 2.5 (horas)")
        self.manual_entry.set_hexpand(True) # Hace que el campo se expanda para llenar el espacio
        manual_box.append(self.manual_entry)
        
        # Botón
        add_button = Gtk.Button(label="➕ AÑADIR HORAS")
        add_button.connect("clicked", self.on_add_hours_clicked)
        manual_box.append(add_button)
        
        # Empaquetar el nuevo bloque en la caja principal
        main_box.append(manual_box)
        
        # Empaquetar widgets
        main_box.append(self.rate_label)
        main_box.append(self.goal_label)
        main_box.append(Gtk.Separator())
        main_box.append(self.earned_label)
        main_box.append(self.remaining_label)
        main_box.append(self.today_time_label) # <-- AÑADIR NUEVA ETIQUETA
        main_box.append(Gtk.Separator())
        main_box.append(self.timer_button)
        main_box.append(reset_button)
        main_box.append(config_button) # <-- AÑADIR NUEVO BOTÓN
        
        self.update_display()
        self.window.present()

    # --- ⏱️ Lógica del Contador ---

    def calculate_profit(self, seconds):
        """Calcula la ganancia en base a los segundos trabajados."""
        hours = seconds / 3600.0
        return hours * self.hourly_rate

    def on_timer_button_clicked(self, button):
        """Maneja el inicio y la detención del temporizador."""
        if not self.is_running:
            # INICIAR
            self.is_running = True
            self.timer_start_time = time.time()
            button.set_label("⏸️ DETENER TEMPORIZADOR")
            # Inicia un hilo de GTK que llama a update_display cada segundo
            self.timer_source = GLib.timeout_add_seconds(1, self.update_display)
        else:
            # DETENER
            self.is_running = False
            elapsed = time.time() - self.timer_start_time
            self.total_seconds_worked += elapsed

            # --- NUEVO: Guardar el tiempo en el día actual ---
            today_str = time.strftime("%Y-%m-%d")
            self.daily_records[today_str] = self.daily_records.get(today_str, 0.0) + elapsed
            self.save_daily_state()
            # -------------------------------------------------

            button.set_label("▶️ REANUDAR TRABAJO")
            
            # Detiene el hilo de GTK
            if self.timer_source:
                GLib.source_remove(self.timer_source)
                self.timer_source = None
                
            self.update_display()
            self.save_state() # Guardar el progreso al detener

    def update_display(self):
        """Calcula el progreso actual y actualiza las etiquetas."""

        # --- NUEVO: Actualizar la Configuración en la Vista Principal ---
        self.rate_label.set_label(f"<b>Tarifa por Hora:</b> <span size='large'>${self.hourly_rate:,.2f}</span>")
        self.goal_label.set_label(f"<b>Meta Mensual:</b> <span size='large'>${self.monthly_goal:,.2f}</span>")
        # --- FIN NUEVO ---

        current_seconds = self.total_seconds_worked
        
        # Si el temporizador está activo, añade el tiempo transcurrido en esta sesión
        if self.is_running:
            elapsed_current = time.time() - self.timer_start_time
            current_seconds += elapsed_current
        
        current_profit = self.calculate_profit(current_seconds)
        
        # 1. Actualizar Ganado
        self.earned_label.set_label(f"<b>💰 GANADO:</b> <span size='x-large'>${current_profit:,.2f}</span>")
        
        # 2. Actualizar Restante para la Meta
        remaining = self.monthly_goal - current_profit
        if remaining > 0:
            self.remaining_label.set_label(f"<b>🎯 FALTA PARA LA META:</b> <span size='large'>${remaining:,.2f}</span>")
        else:
            self.remaining_label.set_label("<span foreground='green' weight='bold'>🎉 ¡META MENSUAL ALCANZADA!</span>")
            
        # Retorna True para que GLib siga llamando a esta función (si está corriendo)


        # --- NUEVO: Calcular y formatear el tiempo de hoy ---
        today_str = time.strftime("%Y-%m-%d")
        today_seconds = self.daily_records.get(today_str, 0.0)
        
        # Si el temporizador está corriendo, le sumamos el tiempo actual de esta sesión
        if self.is_running:
            elapsed_current = time.time() - self.timer_start_time
            today_seconds += elapsed_current
            
        # Formatear a Horas:Minutos:Segundos
        h = int(today_seconds // 3600)
        m = int((today_seconds % 3600) // 60)
        s = int(today_seconds % 60)
        
        self.today_time_label.set_label(f"<b>⏱️ TIEMPO DE HOY:</b> <span size='large'>{h:02d}:{m:02d}:{s:02d}</span>")
        # ----------------------------------------------------

        # Retorna True para que GLib siga llamando a esta función (si está corriendo)
        return self.is_running

    def on_reset_button_clicked(self, button):
        """Resetea el contador de ganancias al inicio del mes."""
        # Detener si está corriendo, para asegurar que el tiempo actual se añade y no se pierde
        if self.is_running:
            self.on_timer_button_clicked(self.timer_button)
            
        self.total_seconds_worked = 0.0
        self.save_state()
        self.update_display()
        print("Progreso reseteado.")

if __name__ == "__main__":
    # La aplicación se ejecuta
    app = ProfitCounterApp()
    sys.exit(app.run(sys.argv))