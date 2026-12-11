import time
import json
import os
import sys
import datetime # <-- NUEVA LÍNEA

import gi
# 1. Configurar la versión de GTK ANTES de importar los componentes
try:
    gi.require_version("Gtk", "4.0")
except ValueError as e:
    print(f"Error al cargar GTK 4.0: {e}")
    print("Asegúrate de tener GTK 4 y sus bindings de Python instalados.")
    sys.exit(1)

# AHORA SÍ, importamos los módulos correctamente
from gi.repository import Gtk, GLib, Gio, Gdk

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


        self.history_mode = 7 # Empezamos en vista de 7 días
        self.bar_positions = []  # <-- NUEVO: guarda (x, ancho, horas, fecha) de cada barra dibujada

        # --- NUEVO: Control de vista de la gráfica de barras ---
        self.history_mode = 7 # Empezamos en vista de 7 días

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
        """Toma el valor, calcula la ventana hacia atrás, valida solapamientos y actualiza."""
        hours_text = self.manual_entry.get_text()
        
        try:
            hours = float(hours_text.replace(",", "."))

            if hours < 0:
                # Número negativo: quitar trabajo de las últimas |N| horas
                self._request_remove_hours(-hours * 3600.0)
                return

            if hours > 0:
                seconds_to_add = hours * 3600.0
                
                # --- NUEVA LÓGICA DE TIEMPO ---
                end_time = time.time()
                start_time = end_time - seconds_to_add
                today_str = time.strftime("%Y-%m-%d")
                
                self._ensure_daily_dict(today_str)
                
                # Validar si este tiempo choca con algo que ya trabajaste hoy
                if self._check_overlap(start_time, end_time, today_str):
                    self._show_error_in_entry()
                    return # Detener la función aquí, no guardar nada
                # ------------------------------

                # Si no hay solapamiento, proceder con normalidad
                self.total_seconds_worked += seconds_to_add
                self.daily_records[today_str]["total"] += seconds_to_add
                
                # Guardar ahora con las estampas de inicio y fin exactas
                self.daily_records[today_str]["sessions"].append({
                    "type": "manual",
                    "start": start_time,
                    "end": end_time
                })
                self.save_daily_state()
                
                self.manual_entry.set_text("") 
                self.update_display()
                self.save_state()
                
            else:
                self._show_error_in_entry()
                
        except ValueError:
            # Si introducen texto vacío o letras, mostrar el error visual
            self._show_error_in_entry()

    # --- ➖ Lógica para QUITAR horas (números negativos) ---

    def _iter_sessions(self):
        """Recorre todas las sesiones con inicio y fin de todos los días: (fecha, sesión)."""
        for date_str, data in self.daily_records.items():
            if isinstance(data, dict):
                for session in data.get("sessions", []):
                    if "start" in session and "end" in session:
                        yield date_str, session

    def _plan_removal(self, seconds, include_running=True):
        """Calcula qué trabajo se quitaría, sin modificar nada.

        La ventana son los `seconds` anteriores al FINAL del último trabajo registrado
        (no a la hora actual). Ej: sesiones 8-10 y 14-16, con -3 -> ventana 13-16,
        se quita 14-16; con -1 -> ventana 15-16, se quita 15-16.
        Devuelve (inicio_ventana, fin_ventana, tramos_a_quitar, segundos_a_quitar) o None.
        """
        intervals = [(s["start"], s["end"]) for _, s in self._iter_sessions()]
        if include_running and self.is_running:
            intervals.append((self.timer_start_time, time.time()))
        if not intervals:
            return None

        window_end = max(end for _, end in intervals)
        window_start = window_end - seconds

        cuts = []
        for start, end in intervals:
            lo, hi = max(start, window_start), min(end, window_end)
            if hi > lo:
                cuts.append((lo, hi))
        cuts.sort()
        removed = sum(hi - lo for lo, hi in cuts)
        if removed <= 0:
            return None
        return window_start, window_end, cuts, removed

    def _apply_removal(self, window_start, window_end):
        """Recorta/elimina las sesiones dentro de la ventana y ajusta los totales."""
        eps = 0.5  # medio segundo: evita dejar sesiones "fantasma" de 0 s
        removed_total = 0.0

        for date_str, data in self.daily_records.items():
            if not isinstance(data, dict) or "sessions" not in data:
                continue

            new_sessions = []
            removed_day = 0.0
            for session in data["sessions"]:
                if "start" not in session or "end" not in session:
                    new_sessions.append(session)
                    continue

                start, end = session["start"], session["end"]
                lo, hi = max(start, window_start), min(end, window_end)
                if hi <= lo:
                    new_sessions.append(session)  # No toca la ventana: se conserva
                    continue

                removed_day += hi - lo
                # Conservar la parte anterior a la ventana (ej: 13-15 de una sesión 13-16)
                if start < lo - eps:
                    new_sessions.append({**session, "end": lo})
                # Conservar la parte posterior (solo pasa si hay sesiones superpuestas)
                if end > hi + eps:
                    new_sessions.append({**session, "start": hi})

            if removed_day > 0:
                data["sessions"] = new_sessions
                data["total"] = max(0.0, data.get("total", 0.0) - removed_day)
                removed_total += removed_day

        self.total_seconds_worked = max(0.0, self.total_seconds_worked - removed_total)
        return removed_total

    @staticmethod
    def _fmt_duration(seconds):
        h = int(seconds // 3600)
        m = int(round((seconds % 3600) / 60))
        if m == 60:
            h, m = h + 1, 0
        return f"{h}h {m:02d}m"

    @staticmethod
    def _fmt_clock(timestamp):
        """HH:MM si es de hoy; si es de otro día, incluye la fecha."""
        if time.strftime("%Y-%m-%d", time.localtime(timestamp)) == time.strftime("%Y-%m-%d"):
            return time.strftime("%H:%M", time.localtime(timestamp))
        return time.strftime("%d %b %H:%M", time.localtime(timestamp))

    def _request_remove_hours(self, seconds):
        """Muestra qué se va a quitar y pide confirmación."""
        plan = self._plan_removal(seconds)
        if plan is None:
            self._show_error_in_entry()  # No hay trabajo registrado que quitar
            return

        window_start, window_end, cuts, removed = plan
        tramos = "\n".join(f"  • {self._fmt_clock(lo)} – {self._fmt_clock(hi)}" for lo, hi in cuts)
        detail = (
            f"Se eliminará este trabajo:\n{tramos}\n\n"
            f"Equivale a ${self.calculate_profit(removed):,.2f}.\n"
            f"(Ventana revisada: {self._fmt_clock(window_start)} – {self._fmt_clock(window_end)})"
        )
        if self.is_running:
            detail += "\n\nEl temporizador se detendrá antes de quitar el tiempo."

        dialog = Gtk.AlertDialog()
        dialog.set_message(f"¿Quitar {self._fmt_duration(removed)} de trabajo?")
        dialog.set_detail(detail)
        dialog.set_buttons(["Cancelar", "Sí, quitar"])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)  # Enter = Cancelar (más seguro)
        dialog.choose(self.window, None,
                      lambda d, result: self._on_remove_confirmation(d, result, seconds))

    def _on_remove_confirmation(self, dialog, result, seconds):
        try:
            button_index = dialog.choose_finish(result)
        except GLib.Error:
            return  # Cerrado con Esc o la X
        if button_index != 1:
            return

        # Si el temporizador corre, detenerlo primero para que su sesión quede guardada
        if self.is_running:
            self.on_timer_button_clicked(self.timer_button)

        plan = self._plan_removal(seconds, include_running=False)
        if plan is None:
            return
        window_start, window_end, _, _ = plan
        removed = self._apply_removal(window_start, window_end)
        print(f"Quitados {removed:.0f} s de trabajo.")

        self.save_daily_state()
        self.save_state()
        self.manual_entry.set_text("")
        self.update_display()
        self.chart_area.queue_draw()
        self.bar_chart_area.queue_draw()

    def on_manual_entry_changed(self, entry):
        """Cambia el botón a 'QUITAR HORAS' cuando el número es negativo."""
        if entry.get_text().strip().startswith("-"):
            self.add_button.set_label("➖ QUITAR HORAS")
        else:
            self.add_button.set_label("➕ AÑADIR HORAS")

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

    def load_css(self):
        """Carga y aplica la hoja de estilos CSS con tu paleta de colores."""
        css_provider = Gtk.CssProvider()
        css = """
        /* Fondo principal de la ventana (third-color) */
        window {
            background: #fcfefe; 
        }
        
        /* Cajas de texto / Entradas (second-color) */
        entry {
            background: #eaf6f6;
            color: #333333;
            border-radius: 8px;
            border: 1px solid #66bfbf;
            padding: 5px;
        }

        /* Botones principales de acción (Añadir / Temporizador) */
        button.action-btn {
            background: #eaf6f6;       /* Fondo claro para contraste */
            color: #f76b8a;            /* <-- El color que solicitaste para el texto */
            font-weight: bold;
            border-radius: 10px;
            padding: 10px;
            border: 2px solid #66bfbf; /* Borde turquesa para mantener la estética */
        }
        button.action-btn:hover {
            background: #d4ecec;
        }

        /* Botón de peligro / Reinicio */
        button.danger-btn {
            background: #eaf6f6;       /* Fondo claro */
            color: #f76b8a;            /* <-- El color que solicitaste para el texto */
            font-weight: bold;
            border-radius: 10px;
            padding: 10px;
            border: 2px solid #f76b8a; /* Borde a juego con el texto */
        }
        button.danger-btn:hover {
            background: #fcd5df;       /* Un tono rosa muy claro al pasar el mouse */
        }

        /* Botón secundario / Configuración */
        button.config-btn {
            background: #eaf6f6;
            color: #333333;            /* Este lo dejamos oscuro para diferenciarlo */
            font-weight: bold;
            border-radius: 10px;
            padding: 10px;
            border: 1px solid #66bfbf;
        }
        button.config-btn:hover {
            background: #d4ecec;
        }

        /* Botón desplegable */
        button.expander-btn {
            background: transparent;
            color: #f76b8a;
            font-size: 20px;
            border: none;
            padding: 0px 5px;
            box-shadow: none;
        }
        button.expander-btn:hover {
            color: #e05c7a;
            background: #eaf6f6;
            border-radius: 5px;
        }

        /* Clase temporal para indicar error en la entrada */
        entry.error-entry {
            color: #f76b8a;
            font-weight: bold;
            border: 2px solid #f76b8a;
        }
        """
        # Cargar el CSS
        css_provider.load_from_data(css.encode('utf-8'))
        
        # Aplicarlo a la pantalla por defecto
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def do_activate(self):
        """Se llama cuando la aplicación se inicia y se activa."""
        self.window = Gtk.ApplicationWindow(application=self, title="Profit Counter")
        self.window.set_default_size(450, 250)

        self.load_css()

        # Layout principal (Vertical)
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=15)
        main_box.set_margin_top(20)
        main_box.set_margin_bottom(20)
        main_box.set_margin_start(20)
        main_box.set_margin_end(20)
        self.window.set_child(main_box) # <-- main_box vuelve a ser el principal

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
        self.timer_button.add_css_class("action-btn") # <-- NUEVO
        
        reset_button = Gtk.Button(label="🔄 REINICIAR PROGRESO (FIN DE MES)")
        reset_button.connect("clicked", self.on_reset_button_clicked)
        reset_button.add_css_class("danger-btn") # <-- NUEVO

        # --- NUEVO: Botón para abrir la configuración ---
        config_button = Gtk.Button(label="⚙️ CONFIGURAR TARIFA Y META")
        config_button.connect("clicked", self.on_config_button_clicked)
        config_button.add_css_class("config-btn") # <-- NUEVO

        # --- NUEVO: Controles de Entrada Manual ---
        
        # Caja horizontal para la entrada manual
        manual_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        
        # Etiqueta
        manual_label = Gtk.Label(label="Horas Manuales:")
        manual_box.append(manual_label)
        
        # Campo de entrada (será una variable de instancia para acceder a su texto)
        self.manual_entry = Gtk.Entry()
        self.manual_entry.set_placeholder_text("Ej: 2.5 o -1 (horas)")
        self.manual_entry.set_hexpand(True) # Hace que el campo se expanda para llenar el espacio
        manual_box.append(self.manual_entry)

        # Botón
        self.add_button = Gtk.Button(label="➕ AÑADIR HORAS")
        self.add_button.connect("clicked", self.on_add_hours_clicked)
        self.add_button.add_css_class("action-btn") # <-- NUEVO
        manual_box.append(self.add_button)
        self.manual_entry.connect("changed", self.on_manual_entry_changed)
        
        # Empaquetar el nuevo bloque en la caja principal
        main_box.append(manual_box)
        
        # Empaquetar widgets
        main_box.append(self.rate_label)
        main_box.append(self.goal_label)
        main_box.append(Gtk.Separator())
        main_box.append(self.earned_label)
        # --- NUEVO: Caja horizontal para "Falta para la meta" y el botón desplegable ---
        remaining_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        
        # Hacemos que la etiqueta ocupe todo el espacio disponible empujando el botón a la derecha
        self.remaining_label.set_hexpand(True) 
        remaining_box.append(self.remaining_label)
        
        self.expander_button = Gtk.Button(label="▶")
        self.expander_button.add_css_class("expander-btn")
        self.expander_button.connect("clicked", self.on_expander_clicked) 
        remaining_box.append(self.expander_button)
        
        main_box.append(remaining_box)

        # --- NUEVO: Crear el Popover (Burbuja flotante) ---
        # ¡ESTAS LÍNEAS SON LAS QUE FALTABAN!
        self.analytics_popover = Gtk.Popover()
        self.analytics_popover.set_parent(self.expander_button) # Se ancla al botón ▶
        self.analytics_popover.set_position(Gtk.PositionType.RIGHT) # Aparece a la derecha
        self.analytics_popover.set_autohide(True) # Se cierra si haces clic fuera de él
        self.analytics_popover.connect("closed", self.on_popover_closed)

        # Contenedor interno del Popover
        self.analytics_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=15)
        self.analytics_box.set_margin_top(20)
        self.analytics_box.set_margin_bottom(20)
        self.analytics_box.set_margin_start(20)
        self.analytics_box.set_margin_end(20)
        self.analytics_box.set_size_request(400, 420) # <-- ¡AUMENTAMOS EL ALTO A 420!

        # El título de la primera gráfica
        chart_title = Gtk.Label(label="<b>Hábitos de trabajo (último día)</b>", use_markup=True, halign=Gtk.Align.START)
        self.analytics_box.append(chart_title)

        # 1. Área de dibujo: Mapa de Calor (24h)
        self.chart_area = Gtk.DrawingArea()
        self.chart_area.set_size_request(-1, 60)
        self.chart_area.set_draw_func(self.draw_chart)
        self.analytics_box.append(self.chart_area)

        self.analytics_box.append(Gtk.Separator()) # Separador visual

        # --- NUEVO: Cabecera de la gráfica de barras ---
        bar_header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        
        bar_title = Gtk.Label(label="<b>Horas Trabajadas</b>", use_markup=True, halign=Gtk.Align.START)
        bar_title.set_hexpand(True) # Empuja el botón a la derecha
        bar_header_box.append(bar_title)

        self.toggle_history_btn = Gtk.Button(label="Ver Mes (30 días)")
        self.toggle_history_btn.add_css_class("config-btn") # Reutilizamos este estilo claro
        self.toggle_history_btn.connect("clicked", self.on_toggle_history_clicked)
        bar_header_box.append(self.toggle_history_btn)
        
        self.analytics_box.append(bar_header_box)

        # 2. Área de dibujo: Gráfica de Barras (7 o 30 días)
        self.bar_chart_area = Gtk.DrawingArea()
        self.bar_chart_area.set_size_request(-1, 140) # 140 píxeles de alto
        self.bar_chart_area.set_draw_func(self.draw_bar_chart)
        self.bar_chart_area.set_has_tooltip(True)  # <-- NUEVO
        self.bar_chart_area.connect("query-tooltip", self.on_bar_chart_tooltip)  # <-- NUEVO
        self.analytics_box.append(self.bar_chart_area)
        # -----------------------------------------------

        # Insertar la caja dentro del Popover
        self.analytics_popover.set_child(self.analytics_box)
        # --------------------------------------------------
        # --------------------------------------------------
        # ------------------------------------------------------------------------------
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

    def _ensure_daily_dict(self, date_str):
        """Asegura que la fecha actual tenga la nueva estructura de diccionario, migrando datos viejos si es necesario."""
        if date_str not in self.daily_records:
            self.daily_records[date_str] = {"total": 0.0, "sessions": []}
        # Migración por si hay datos viejos guardados como un simple número flotante
        elif isinstance(self.daily_records[date_str], float):
            old_total = self.daily_records[date_str]
            self.daily_records[date_str] = {"total": old_total, "sessions": []}

    def _check_overlap(self, start_time, end_time, today_str):
        """Verifica si el nuevo bloque de tiempo choca con alguno ya registrado o con el temporizador activo."""
        # 1. Revisar con sesiones guardadas en el día
        if today_str in self.daily_records and "sessions" in self.daily_records[today_str]:
            for session in self.daily_records[today_str]["sessions"]:
                if "start" in session and "end" in session:
                    # Fórmula para detectar solapamiento entre dos intervalos
                    if max(start_time, session["start"]) < min(end_time, session["end"]):
                        return True
        
        # 2. Revisar si el temporizador actual está corriendo en ese lapso
        if self.is_running:
            if max(start_time, self.timer_start_time) < min(end_time, time.time()):
                return True
                
        return False

    def _show_error_in_entry(self):
        """Muestra la palabra ERROR en rojo por 1 segundo."""
        self.manual_entry.set_text("ERROR")
        self.manual_entry.add_css_class("error-entry")
        # GLib llama a la función reset después de 1000 milisegundos (1 segundo)
        GLib.timeout_add(1000, self._reset_manual_entry)

    def _reset_manual_entry(self):
        """Restaura la entrada a su estado normal."""
        # Solo lo borra si sigue diciendo ERROR (por si el usuario ya empezó a escribir otra cosa)
        if self.manual_entry.get_text() == "ERROR":
            self.manual_entry.set_text("")
        self.manual_entry.remove_css_class("error-entry")
        # Retornar False le dice a GLib que no repita el timeout
        return False

    def on_timer_button_clicked(self, button):
        """Maneja el inicio y la detención del temporizador."""
        if not self.is_running:
            # INICIAR
            self.is_running = True
            self.timer_start_time = time.time()
            button.set_label("⏸️ DETENER TEMPORIZADOR")
            self.timer_source = GLib.timeout_add_seconds(1, self.update_display)
        else:
            # DETENER
            self.is_running = False
            end_time = time.time()
            elapsed = end_time - self.timer_start_time
            self.total_seconds_worked += elapsed

            # --- NUEVO: Guardar las estampas de tiempo (timestamps) exactas ---
            today_str = time.strftime("%Y-%m-%d")
            self._ensure_daily_dict(today_str)
            self.daily_records[today_str]["total"] += elapsed
            
            # Guardamos exactamente cuándo empezaste y cuándo terminaste
            self.daily_records[today_str]["sessions"].append({
                "type": "timer",
                "start": self.timer_start_time,
                "end": end_time
            })
            self.save_daily_state()
            # ------------------------------------------------------------------

            button.set_label("▶️ REANUDAR TRABAJO")
            
            if self.timer_source:
                GLib.source_remove(self.timer_source)
                self.timer_source = None
                
            self.update_display()
            self.save_state()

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

        # Leemos usando la nueva estructura
        if today_str in self.daily_records and isinstance(self.daily_records[today_str], dict):
            today_seconds = self.daily_records[today_str].get("total", 0.0)
        else:
            # Por si acaso es un dato viejo sin migrar
            today_seconds = self.daily_records.get(today_str, 0.0) if isinstance(self.daily_records.get(today_str, 0.0), float) else 0.0

        #today_seconds = self.daily_records.get(today_str, 0.0)
        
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
        """Muestra un diálogo de confirmación antes de resetear el progreso."""
        dialog = Gtk.AlertDialog()
        dialog.set_message("¿Reiniciar progreso del mes?")
        dialog.set_detail(
            "Esta acción pondrá en $0.00 tus ganancias acumuladas. "
            "No se puede deshacer.\n\n"
            "(Tu historial diario para las gráficas no se verá afectado)."
        )
        dialog.set_buttons(["Cancelar", "Sí, reiniciar"])
        dialog.set_cancel_button(0)   # Botón "Cancelar" = índice 0
        dialog.set_default_button(0)  # Enter por defecto = Cancelar (más seguro)

        dialog.choose(self.window, None, self.on_reset_confirmation_response)

    def on_reset_confirmation_response(self, dialog, result):
        """Se ejecuta cuando el usuario responde al diálogo de confirmación."""
        try:
            button_index = dialog.choose_finish(result)
        except GLib.Error:
            # El usuario cerró el diálogo con Esc o la X, sin elegir botón
            return

        if button_index == 1:  # "Sí, reiniciar"
            # Detener si está corriendo, para asegurar que el tiempo actual se añade y no se pierde
            if self.is_running:
                self.on_timer_button_clicked(self.timer_button)

            self.total_seconds_worked = 0.0
            self.save_state()
            self.update_display()
            print("Progreso reseteado.")

    def on_popover_closed(self, popover):
        """Se llama automáticamente si el popover se cierra."""
        self.expander_button.set_label("▶")

    def on_expander_clicked(self, button):
        """Muestra u oculta la burbuja de gráficas."""
        if self.analytics_popover.get_visible():
            self.analytics_popover.popdown() # Ocultar
        else:
            self.analytics_popover.popup()   # Mostrar
            self.expander_button.set_label("◀")
            self.chart_area.queue_draw()

    def draw_chart(self, area, cr, width, height, *args):
        """Función geométrica de cairo con el argumento *args para seguridad."""
        
        # Ajustamos la posición (Y=5) y la altura para dejar 25px libres abajo para el texto
        bar_y = 5
        bar_h = height - 25 
        
        # 1. Fondo de la barra de 24 horas (Gris muy claro)
        cr.set_source_rgba(0.9, 0.9, 0.9, 1.0) 
        cr.rectangle(0, bar_y, width, bar_h)
        cr.fill()
        
        total_seconds_day = 86400.0
        
        def timestamp_to_x(timestamp):
            """Convierte un timestamp absoluto a una posición X (00:00 a 23:59)."""
            t = time.localtime(timestamp)
            secs_since_midnight = (t.tm_hour * 3600) + (t.tm_min * 60) + t.tm_sec
            return (secs_since_midnight / total_seconds_day) * width

        today_str = time.strftime("%Y-%m-%d")
        now = time.time()
        thirty_days_ago = now - (30 * 24 * 3600)

        # 2. MAPA DE CALOR: Últimos 30 días (Color #f76b8a con opacidad de 5%)
        cr.set_source_rgba(247/255, 107/255, 138/255, 0.05)
        
        for date_str, data in self.daily_records.items():
            if date_str == today_str:
                continue 
            
            if isinstance(data, dict) and "sessions" in data:
                for session in data["sessions"]:
                    if "start" in session and "end" in session:
                        if session["start"] >= thirty_days_ago:
                            x_start = timestamp_to_x(session["start"])
                            x_end = timestamp_to_x(session["end"])
                            block_width = max(1.0, x_end - x_start)
                            
                            cr.rectangle(x_start, bar_y, block_width, bar_h)
                            cr.fill()

        # 3. DÍA ACTUAL: Color #66bfbf con opacidad de 80%
        cr.set_source_rgba(102/255, 191/255, 191/255, 0.8) 
        
        if today_str in self.daily_records and isinstance(self.daily_records[today_str], dict) and "sessions" in self.daily_records[today_str]:
            for session in self.daily_records[today_str]["sessions"]:
                if "start" in session and "end" in session:
                    x_start = timestamp_to_x(session["start"])
                    x_end = timestamp_to_x(session["end"])
                    block_width = max(1.0, x_end - x_start)
                    
                    cr.rectangle(x_start, bar_y, block_width, bar_h)
                    cr.fill()
                    
        # 4. TEMPORIZADOR ACTIVO: Bloque en tiempo real
        if self.is_running:
            x_start = timestamp_to_x(self.timer_start_time)
            x_end = timestamp_to_x(now)
            block_width = max(1.0, x_end - x_start)
            
            cr.rectangle(x_start, bar_y, block_width, bar_h)
            cr.fill()

        # 5. EJES Y ETIQUETAS: Marcas de tiempo cada 3 horas
        cr.set_source_rgba(0.5, 0.5, 0.5, 1.0) # Gris oscuro para el texto
        cr.set_font_size(10)
        
        # Bucle de 0 a 23, saltando de 3 en 3
        for hour in range(0, 24, 3):
            x_pos = (hour / 24.0) * width
            label = f"{hour:02d}:00"
            
            # Dibujar la pequeña línea vertical (tick)
            cr.move_to(x_pos, bar_y + bar_h)
            cr.line_to(x_pos, bar_y + bar_h + 5)
            cr.stroke()
            
            # Ajustar la posición X para que el texto quede centrado bajo la línea
            # y asegurarnos de que el "00:00" no se corte por el borde izquierdo
            if hour == 0:
                text_x = x_pos
            else:
                extents = cr.text_extents(label)
                text_x = x_pos - (extents.width / 2)
                
            cr.move_to(text_x, bar_y + bar_h + 16)
            cr.show_text(label)

    def on_toggle_history_clicked(self, button):
        """Alterna entre la vista de 7 días y 30 días."""
        if self.history_mode == 7:
            self.history_mode = 30
            button.set_label("Ver Semana (7 días)")
        else:
            self.history_mode = 7
            button.set_label("Ver Mes (30 días)")
            
        # Forzar a que la gráfica de barras se vuelva a dibujar
        self.bar_chart_area.queue_draw()

    def draw_bar_chart(self, area, cr, width, height, *args):
        """Dibuja la gráfica de barras dinámica de 7 o 30 días."""
        margin_bottom = 25
        margin_top = 10
        chart_h = height - margin_bottom - margin_top

        now = datetime.datetime.now()
        dates = []
        hours_data = []

        # Recopilar los datos de los últimos N días, yendo desde el más antiguo hasta hoy
        for i in range(self.history_mode - 1, -1, -1):
            d = now - datetime.timedelta(days=i)
            date_str = d.strftime("%Y-%m-%d")
            # Formato "29 Jun". Fedora traducirá el mes automáticamente si tu sistema está en español.
            display_str = d.strftime("%d %b") 
            dates.append(display_str)

            # Extraer las horas de ese día
            secs = 0.0
            if date_str in self.daily_records and isinstance(self.daily_records[date_str], dict):
                secs = self.daily_records[date_str].get("total", 0.0)
            
            # Si el día en el bucle es HOY (i == 0) y el temporizador está activo, sumar el tiempo actual
            if i == 0 and self.is_running:
                secs += (time.time() - self.timer_start_time)

            hours_data.append(secs / 3600.0)

        # Encontrar el valor máximo para escalar la altura de las barras. 
        # Ponemos un mínimo de 6 horas para que días de poco trabajo no llenen toda la pantalla.
        max_h = max(hours_data) if hours_data else 0
        if max_h < 6.0: 
            max_h = 6.0

        # Dibujar línea base del Eje X
        cr.set_source_rgba(0.8, 0.8, 0.8, 1.0)
        cr.set_line_width(1.0)
        cr.move_to(0, margin_top + chart_h)
        cr.line_to(width, margin_top + chart_h)
        cr.stroke()

        num_bars = self.history_mode
        # Si son 7 días el espacio entre barras es de 8px, si son 30 días, el espacio es de 2px
        bar_spacing = 8 if num_bars == 7 else 2
        available_width_per_bar = width / num_bars
        bar_w = available_width_per_bar - bar_spacing

        num_bars = self.history_mode
        # Si son 7 días el espacio entre barras es de 8px, si son 30 días, el espacio es de 2px
        bar_spacing = 8 if num_bars == 7 else 2
        available_width_per_bar = width / num_bars
        bar_w = available_width_per_bar - bar_spacing

        self.bar_positions = []  # <-- NUEVO: limpiar antes de recalcular

        # Dibujar cada barra y su etiqueta
        for i in range(num_bars):
            h_val = hours_data[i]
            bar_h_px = (h_val / max_h) * chart_h

            x = i * available_width_per_bar + (bar_spacing / 2)
            y = margin_top + chart_h - bar_h_px

            # Si es la última barra (HOY), usar tu color #f76b8a, sino usar #66bfbf
            if i == num_bars - 1:
                cr.set_source_rgba(247/255, 107/255, 138/255, 0.9)
            else:
                cr.set_source_rgba(102/255, 191/255, 191/255, 0.8)

            cr.rectangle(x, y, bar_w, bar_h_px)
            cr.fill()

            # --- NUEVO: Guardar la posición y el valor de esta barra para el tooltip ---
            self.bar_positions.append({
                "x_start": x,
                "x_end": x + bar_w,
                "hours": h_val,
                "date": dates[i]
            })
            # ----------------------------------------------------------------------------

            # Lógica para las etiquetas del Eje X
            draw_label = False
            if num_bars == 7:
                draw_label = True # Mostrar todos los días en vista semanal
            else:
                # Mostrar el primer día, el último, y cada 5 días intermedios en vista mensual
                if i % 5 == 0 or i == num_bars - 1:
                    draw_label = True

            if draw_label:
                cr.set_source_rgba(0.5, 0.5, 0.5, 1.0)
                cr.set_font_size(10)
                label = dates[i]
                extents = cr.text_extents(label)
                # Centrar el texto debajo de la barra
                text_x = x + (bar_w / 2) - (extents.width / 2)
                cr.move_to(text_x, margin_top + chart_h + 16)
                cr.show_text(label)

    def on_bar_chart_tooltip(self, widget, x, y, keyboard_mode, tooltip):
        """Determina si el cursor está sobre alguna barra y muestra sus horas."""
        for bar in self.bar_positions:
            if bar["x_start"] <= x <= bar["x_end"]:
                h = bar["hours"]
                horas = int(h)
                minutos = int((h - horas) * 60)
                tooltip.set_text(f"{bar['date']}: {horas}h {minutos:02d}m")
                return True  # Sí, mostrar el tooltip
        return False  # El cursor no está sobre ninguna barra, no mostrar nada

if __name__ == "__main__":
    # La aplicación se ejecuta
    app = ProfitCounterApp()
    sys.exit(app.run(sys.argv))