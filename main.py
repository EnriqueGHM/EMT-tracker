import customtkinter as ctk
import threading
import webbrowser
from datetime import datetime
from api_client import EMTClient, CRTMWidgetsClient, CRTMNewsClient
from favorites_manager import FavoritesManager

CRTM_MODE_KEYS = {
    "Metro": "metro", "Cercanías": "cercanias", "EMT": "crtm_emt",
    "Interurbano": "interurbano", "Urbano otros": "urbano_otros", "Metro Ligero": "metro_ligero"
}


class TransportApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Madrid Transport Live Tracker")
        self.geometry("850x750")

        self.emt_client = EMTClient()
        self.crtm_client = CRTMWidgetsClient()
        self.news_client = CRTMNewsClient()
        self.fav_manager = FavoritesManager()

        self.current_stop_data = None
        self.current_crtm_stop_data = None
        self._last_crtm_lines = []

        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.tab_view = ctk.CTkTabview(self)
        self.tab_view.pack(pady=10, padx=10, fill="both", expand=True)

        self.tab_emt = self.tab_view.add("🚌 EMT Live")
        self.tab_crtm = self.tab_view.add("🚇 CRTM Widgets")
        self.tab_news = self.tab_view.add("📰 Noticias")

        self.setup_emt_ui()
        self.setup_crtm_ui()
        self.setup_news_ui()

        self.after(100, self.authenticate)

    # ==========================================
    # UI SETUP
    # ==========================================
    def setup_emt_ui(self):
        frame_top = ctk.CTkFrame(self.tab_emt)
        frame_top.pack(pady=10, padx=10, fill="x")

        ctk.CTkLabel(frame_top, text="ID Parada EMT:", font=("Arial", 12, "bold")).pack(anchor="w", padx=5)
        frame_search = ctk.CTkFrame(frame_top, fg_color="transparent")
        frame_search.pack(pady=5, fill="x")

        self.entry_emt = ctk.CTkEntry(frame_search, placeholder_text="ej. 72, 1000")
        self.entry_emt.pack(side="left", expand=True, fill="x", padx=(0, 5))

        self.btn_check_emt = ctk.CTkButton(frame_search, text="Consultar", width=100, command=self.start_fetch_emt)
        self.btn_check_emt.pack(side="left")
        self.btn_fav_emt = ctk.CTkButton(frame_search, text="⭐ Guardar", width=90, fg_color="gold", hover_color="orange", text_color="black", command=self.save_current_as_favorite_emt, state="disabled")
        self.btn_fav_emt.pack(side="left", padx=(5, 0))
        self.btn_vehicles_emt = ctk.CTkButton(frame_search, text="🚍 Ver Vehículos", width=110, fg_color="#2b8cbe", hover_color="#1f6a94", command=self.start_fetch_vehicles)
        self.btn_vehicles_emt.pack(side="left", padx=(5, 0))

        self.label_status_emt = ctk.CTkLabel(frame_top, text="Estado: Iniciando...", text_color="gray")
        self.label_status_emt.pack(pady=2)

        self.text_emt = ctk.CTkTextbox(self.tab_emt, height=250)
        self.text_emt.pack(pady=5, padx=10, fill="both", expand=True)

        frame_favs = ctk.CTkFrame(self.tab_emt)
        frame_favs.pack(pady=(0, 10), padx=10, fill="x")
        ctk.CTkLabel(frame_favs, text="📌 Paradas Favoritas EMT:", font=("Arial", 12, "bold")).pack(anchor="w", padx=10, pady=(5, 0))
        self.fav_buttons_frame_emt = ctk.CTkScrollableFrame(frame_favs, height=70, orientation="horizontal")
        self.fav_buttons_frame_emt.pack(fill="x", padx=10, pady=5)
        self.refresh_favorites_emt()

    def setup_crtm_ui(self):
        frame_top = ctk.CTkFrame(self.tab_crtm)
        frame_top.pack(pady=10, padx=10, fill="x")

        ctk.CTkLabel(frame_top, text="🚇 CRTM Widgets - Tiempos Reales", font=("Arial", 12, "bold")).pack(anchor="w", padx=5)
        ctk.CTkLabel(frame_top, text="Fuente: www.crtm.es/widgets", font=("Arial", 10), text_color="gray").pack(anchor="w", padx=5)

        frame_legend = ctk.CTkFrame(frame_top, fg_color="transparent")
        frame_legend.pack(anchor="w", padx=5, pady=(2, 0))
        ctk.CTkLabel(frame_legend, text="Leyenda:", font=("Arial", 10, "bold"), text_color="gray").pack(side="left")
        ctk.CTkButton(frame_legend, text="🛰️ Real · 📡 Est. · 🕒 Horario · 👻 Teórico · ❄️ Cong. · ⚠️ Stale",
                      width=420, height=22, font=("Arial", 10),
                      fg_color="transparent", border_width=1, border_color="gray",
                      hover_color=("gray85", "gray30"),
                      command=self._show_legend_help).pack(side="left", padx=(5, 0))
        ctk.CTkLabel(frame_legend, text="(click para ayuda)", font=("Arial", 9), text_color="gray50").pack(side="left", padx=(5, 0))

        ctk.CTkLabel(frame_top, text="Tipo de Transporte:", font=("Arial", 11)).pack(anchor="w", padx=5, pady=(8, 0))
        self.crtm_mode_var = ctk.StringVar(value="Interurbano")
        self.combo_crtm_mode = ctk.CTkComboBox(frame_top, values=["Metro", "Cercanías", "EMT", "Interurbano", "Urbano otros", "Metro Ligero"], variable=self.crtm_mode_var, command=lambda _: self.refresh_favorites_crtm())
        self.combo_crtm_mode.pack(pady=3, padx=5, fill="x")

        ctk.CTkLabel(frame_top, text="ID Parada o Nombre:", font=("Arial", 11)).pack(anchor="w", padx=5, pady=(8, 0))
        self.entry_crtm = ctk.CTkEntry(frame_top, placeholder_text="ej. 06002 (Interurbano) o 'Moncloa'")
        self.entry_crtm.pack(pady=3, padx=5, fill="x")

        frame_btns = ctk.CTkFrame(frame_top, fg_color="transparent")
        frame_btns.pack(pady=8, fill="x", padx=5)
        self.btn_check_crtm = ctk.CTkButton(frame_btns, text="🔍 Consultar Llegadas", width=150, command=self.start_fetch_crtm)
        self.btn_check_crtm.pack(side="left", padx=(0, 5))
        self.btn_search_crtm = ctk.CTkButton(frame_btns, text="📋 Buscar Paradas", width=130, fg_color="#6c757d", hover_color="#545b62", command=self.start_search_crtm_stops)
        self.btn_search_crtm.pack(side="left", padx=(0, 5))
        self.btn_fav_crtm = ctk.CTkButton(frame_btns, text="⭐ Guardar", width=90, fg_color="gold", hover_color="orange", text_color="black", command=self.save_current_as_favorite_crtm, state="disabled")
        self.btn_fav_crtm.pack(side="left", padx=(0, 5))
        self.btn_horarios_crtm = ctk.CTkButton(frame_btns, text="📄 Horarios", width=100, fg_color="#7b5ea7", hover_color="#5e478a", command=self._open_horarios_window, state="disabled")
        self.btn_horarios_crtm.pack(side="left")

        self.label_status_crtm = ctk.CTkLabel(frame_top, text="Listo", text_color="gray")
        self.label_status_crtm.pack(pady=2)

        self.text_crtm = ctk.CTkTextbox(self.tab_crtm, height=200)
        self.text_crtm.pack(pady=5, padx=10, fill="both", expand=True)

        frame_favs_crtm = ctk.CTkFrame(self.tab_crtm)
        frame_favs_crtm.pack(pady=(0, 10), padx=10, fill="x")
        ctk.CTkLabel(frame_favs_crtm, text="📌 Paradas Favoritas CRTM:", font=("Arial", 12, "bold")).pack(anchor="w", padx=10, pady=(5, 0))
        self.crtm_fav_tabs = ctk.CTkTabview(frame_favs_crtm, height=90)
        self.crtm_fav_tabs.pack(fill="x", padx=10, pady=5)
        self.crtm_fav_frames = {}
        for mode_name in ["Metro", "Cercanías", "EMT", "Interurbano", "Urbano otros", "Metro Ligero"]:
            tab = self.crtm_fav_tabs.add(mode_name)
            scroll_frame = ctk.CTkScrollableFrame(tab, height=60, orientation="horizontal")
            scroll_frame.pack(fill="x", padx=5, pady=5)
            self.crtm_fav_frames[mode_name] = scroll_frame
        self.refresh_favorites_crtm()

    def setup_news_ui(self):
        frame_top = ctk.CTkFrame(self.tab_news)
        frame_top.pack(pady=10, padx=10, fill="x")
        ctk.CTkLabel(frame_top, text="📰 Noticias e Incidencias CRTM", font=("Arial", 12, "bold")).pack(anchor="w", padx=5)
        self.news_filter = ctk.CTkSegmentedButton(frame_top, values=["Todas", "General", "EMT", "Metro", "Cercanías"], command=self.filter_news)
        self.news_filter.pack(pady=10, padx=10)
        self.news_filter.set("Todas")
        self.label_status_news = ctk.CTkLabel(frame_top, text="Cargando...", text_color="gray")
        self.label_status_news.pack(pady=2)
        self.news_scroll = ctk.CTkScrollableFrame(self.tab_news)
        self.news_scroll.pack(fill="both", expand=True, padx=10, pady=5)
        self.after(200, lambda: self.filter_news("Todas"))

    # ==========================================
    # LEYENDA DE AYUDA
    # ==========================================
    def _show_legend_help(self):
        help_win = ctk.CTkToplevel(self)
        help_win.title("Leyenda de estados CRTM")
        help_win.geometry("540x460")
        help_win.resizable(False, False)
        help_win.attributes("-topmost", True)
        help_win.after(200, lambda: help_win.attributes("-topmost", False))

        ctk.CTkLabel(help_win, text="📖 Significado de los iconos", font=("Arial", 14, "bold")).pack(pady=(15, 5))
        entries = [
            ("🛰️  REAL", "Tiempo real confirmado por GPS (flag 'r.'/'rnl'). Máxima fiabilidad."),
            ("📡  EST", "Estimación del SAE (flag 'e.'/'u.'). Fiabilidad media."),
            ("🕒  HOR", "Horario teórico del PDF (flag '-'). Sin confirmación GPS."),
            ("👻  TEÓRICO", "Sombra teórica: hay un bus REAL en la misma línea+sentido. El sistema no borró el horario del PDF."),
            ("❄️  CONG", "Congelado: el tiempo no cambia entre consultas separadas >30s."),
            ("⚠️  STALE", "Obsoleto: la hora de llegada pasó hace >2 min pero sigue en lista."),
        ]
        for icon_name, description in entries:
            frame = ctk.CTkFrame(help_win, fg_color=("gray90", "gray20"))
            frame.pack(fill="x", padx=15, pady=3)
            ctk.CTkLabel(frame, text=icon_name, font=("Arial", 11, "bold"), anchor="w", width=110).pack(side="left", padx=10, pady=8)
            ctk.CTkLabel(frame, text=description, font=("Arial", 10), anchor="w", wraplength=360, justify="left").pack(side="left", fill="x", expand=True, padx=(0, 10), pady=8)
        ctk.CTkLabel(help_win, text="💡 El número (#63) tras la etiqueta es el ID de expedición: identifica buses DISTINTOS.", font=("Arial", 10), text_color="gray").pack(pady=(10, 5))
        ctk.CTkLabel(help_win, text="Orden: REAL → EST → HOR → TEÓRICO", font=("Arial", 9), text_color="gray50").pack(pady=(0, 10))
        ctk.CTkButton(help_win, text="Cerrar", width=100, command=help_win.destroy).pack(pady=(0, 15))

    # ==========================================
    # VENTANA HORARIOS (DUAL: Web + Cartel local)
    # ==========================================
    def _open_horarios_window(self):
        if not self._last_crtm_lines:
            return
        win = ctk.CTkToplevel(self)
        win.title("Horarios oficiales")
        win.geometry("600x500")
        win.attributes("-topmost", True)
        win.after(200, lambda: win.attributes("-topmost", False))

        ctk.CTkLabel(win, text="📄 Líneas de esta parada", font=("Arial", 13, "bold")).pack(pady=(12, 4))
        ctk.CTkLabel(win, text="🌐 Web oficial (PDF/PNG) o 📋 Cartel local (GTFS)", font=("Arial", 10), text_color="gray").pack(pady=(0, 8))

        scroll = ctk.CTkScrollableFrame(win)
        scroll.pack(fill="both", expand=True, padx=12, pady=5)

        for cod_line, nombre in self._last_crtm_lines:
            row = ctk.CTkFrame(scroll, fg_color=("gray90", "gray20"))
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=f"Línea {nombre}", font=("Arial", 11, "bold"), anchor="w").pack(side="left", padx=10, pady=8)
            ctk.CTkButton(row, text="🌐 Web", width=80,
                          fg_color="#2b8cbe", hover_color="#1f6a94",
                          command=lambda u=self.crtm_client.line_schedule_url(cod_line): webbrowser.open(u)).pack(side="right", padx=(5, 0), pady=8)
            ctk.CTkButton(row, text="📋 Cartel", width=80,
                          fg_color="#7b5ea7", hover_color="#5e478a",
                          command=lambda cl=cod_line, nm=nombre: self._open_schedule_table(cl, nm)).pack(side="right", padx=10, pady=8)

        ctk.CTkButton(win, text="Cerrar", width=100, command=win.destroy).pack(pady=(5, 12))

    def _format_schedule_block(self, times_list, title):
        """Pinta una lista de horas en columnas tipo cartel (6 por fila)."""
        if not times_list:
            return ""
        lines = [f"{title}  ({len(times_list)} servicios)", "-" * 44]
        per_row = 6
        for i in range(0, len(times_list), per_row):
            chunk = times_list[i:i + per_row]
            cells = [h[:5] for h in chunk]
            lines.append("   ".join(cells))
        lines.append("")
        return "\n".join(lines)

    def _open_schedule_table(self, cod_line, line_name):
        """Ventana con tabla de horarios desde GTFS local (SQLite), agrupada por destino."""
        win = ctk.CTkToplevel(self)
        win.title(f"Horarios Línea {line_name}")
        win.geometry("720x600")
        win.attributes("-topmost", True)
        win.after(200, lambda: win.attributes("-topmost", False))

        ctk.CTkLabel(win, text=f"📋 Cartel de horarios - Línea {line_name}", font=("Arial", 13, "bold")).pack(pady=(12, 4))
        status_label = ctk.CTkLabel(win, text="⏳ Preparando datos GTFS (primera vez puede tardar)...", text_color="orange")
        status_label.pack(pady=(0, 8))

        text_widget = ctk.CTkTextbox(win, height=450, font=("Consolas", 11))
        text_widget.pack(fill="both", expand=True, padx=12, pady=5)
        ctk.CTkButton(win, text="Cerrar", width=100, command=win.destroy).pack(pady=(5, 12))

        def progress(msg):
            win.after(0, lambda: status_label.configure(text=msg, text_color="orange"))

        def load_schedule():
            if not self.current_crtm_stop_data:
                win.after(0, lambda: status_label.configure(text="❌ Sin parada seleccionada", text_color="red"))
                win.after(0, lambda: text_widget.insert("end", "⚠️ Consulta una parada primero para ver sus horarios.\n"))
                return

            stop_code = self.current_crtm_stop_data["id"]
            stop_name = self.current_crtm_stop_data.get("name", "")

            schedule, error = self.crtm_client.get_stop_schedule(cod_line, stop_code, stop_name, progress_callback=progress)

            if error:
                win.after(0, lambda: status_label.configure(text=f"❌ {error}", text_color="red"))
                win.after(0, lambda: text_widget.insert("end", f"{error}\n"))
                return

            # Agrupar por DESTINO (headsign limpio), conservando orden de aparición
            groups = {}
            order = []
            for s in schedule:
                dest = s.get('headsign') or s.get('direction') or 'Destino'
                if dest not in groups:
                    groups[dest] = {'times': [], 'icon': '➡️' if s.get('direction') == 'Ida' else '⬅️'}
                    order.append(dest)
                groups[dest]['times'].append(s['time'])

            display = (
                f"📍 Parada: {stop_name}\n"
                f"🆔 Código: {stop_code}\n"
                f"🚌 Línea: {line_name} ({cod_line})\n"
                f"🕒 Hora de LLEGADA a esta parada (horario teórico GTFS)\n"
                + "=" * 50 + "\n\n"
            )

            for dest in order:
                g = groups[dest]
                display += self._format_schedule_block(g['times'], f"{g['icon']}  {dest}")

            display += "ℹ️ Sin segundos: 21:09 21:09 21:09 = 3 salidas a las 21:09\n"

            win.after(0, lambda: status_label.configure(text=f"✅ {len(schedule)} horarios cargados", text_color="green"))
            win.after(0, lambda: text_widget.insert("end", display))

        threading.Thread(target=load_schedule, daemon=True).start()

    # ==========================================
    # EMT LOGIC
    # ==========================================
    def authenticate(self):
        token, msg, success = self.emt_client.authenticate()
        self.label_status_emt.configure(text=msg, text_color="green" if success else "red")

    def start_fetch_emt(self):
        stop_id = self.entry_emt.get().strip()
        if not stop_id:
            return self.text_emt.insert("end", "⚠️ Introduce un ID válido.\n")
        if not self.emt_client.token:
            return self.text_emt.insert("end", "⚠️ Esperando autenticación...\n")
        self._execute_fetch(stop_id, self.emt_client.fetch_arrivals, self.text_emt, self.label_status_emt, self.btn_check_emt, is_emt=True)

    def start_fetch_vehicles(self):
        line_id = self.entry_emt.get().strip()
        if not line_id:
            return self.text_emt.insert("end", "⚠️ Introduce un ID de línea.\n")
        if not self.emt_client.token:
            return self.text_emt.insert("end", "⚠️ Esperando autenticación...\n")
        self.btn_vehicles_emt.configure(state="disabled")
        self.label_status_emt.configure(text="🔄 Buscando vehículos...", text_color="orange")
        self.text_emt.delete("1.0", "end")
        threading.Thread(target=self.fetch_vehicles_thread, args=(line_id,), daemon=True).start()

    def fetch_vehicles_thread(self, line_id):
        try:
            vehicles, error = self.emt_client.fetch_vehicles(line_id)
            if error:
                self.after(0, lambda: (self.label_status_emt.configure(text=error[:60], text_color="red"), self.text_emt.insert("end", f"❌ {error}\n")))
            else:
                display = f"🚍 Vehículos activos en Línea {line_id}:\n" + "-" * 40 + "\n"
                if vehicles:
                    for v in vehicles:
                        display += f"📍 Lat: {v.get('latitude','?')}, Lon: {v.get('longitude','?')}\n   Vel: {v.get('speed','?')} km/h | Dir: {v.get('bearing','?')}°\n   TS: {v.get('timestamp','')}\n\n"
                    self.after(0, lambda: self.label_status_emt.configure(text=f"✅ {len(vehicles)} vehículos", text_color="green"))
                else:
                    display += "ℹ️ Sin vehículos activos.\n"
                    self.after(0, lambda: self.label_status_emt.configure(text="✅ Sin vehículos", text_color="green"))
                self.after(0, lambda: self.text_emt.insert("end", display))
        except Exception as e:
            self.after(0, lambda: (self.text_emt.insert("end", f"💥 Error: {str(e)[:100]}\n"), self.label_status_emt.configure(text="❌ Fallo", text_color="red")))
        finally:
            self.after(0, lambda: self.btn_vehicles_emt.configure(state="normal"))

    def refresh_favorites_emt(self):
        for w in self.fav_buttons_frame_emt.winfo_children():
            w.destroy()
        favorites = self.fav_manager.get_all("emt")
        if not favorites:
            ctk.CTkLabel(self.fav_buttons_frame_emt, text="Sin favoritos", text_color="gray").pack(pady=20)
            return
        for fav in favorites:
            self._create_fav_button(
                self.fav_buttons_frame_emt, fav,
                lambda sid=fav['id']: self.set_and_fetch_emt(sid),
                lambda sid=fav['id']: self.delete_favorite_emt(sid),
                lambda sid=fav['id'], al=fav.get('alias', ''), nm=fav['name']: self.edit_alias_emt(sid, al, nm)
            )

    def delete_favorite_emt(self, stop_id):
        if self.fav_manager.remove("emt", stop_id):
            self.refresh_favorites_emt()
            self.label_status_emt.configure(text="🗑️ Eliminado", text_color="orange")
        else:
            self.label_status_emt.configure(text="❌ Error al eliminar", text_color="red")

    def edit_alias_emt(self, stop_id, current_alias, current_name):
        dialog = ctk.CTkInputDialog(title="Editar Alias", text=f"Nuevo alias para {current_name} (vacío = nombre real):")
        new_alias = dialog.get_input()
        if new_alias is not None:
            self.fav_manager.update_alias("emt", stop_id, new_alias.strip())
            self.refresh_favorites_emt()

    def set_and_fetch_emt(self, stop_id):
        self.entry_emt.delete(0, "end")
        self.entry_emt.insert(0, stop_id)
        self.start_fetch_emt()

    def save_current_as_favorite_emt(self):
        if not self.current_stop_data:
            return
        d = self.current_stop_data
        success, msg = self.fav_manager.add("emt", d["id"], d["name"], d.get("coords"))
        if success:
            self.refresh_favorites_emt()
        self.label_status_emt.configure(text=msg, text_color="green" if success else "red")

    # ==========================================
    # CRTM LOGIC
    # ==========================================
    def start_fetch_crtm(self):
        query = self.entry_crtm.get().strip()
        mode = self.crtm_mode_var.get()
        if not query:
            return self.text_crtm.insert("end", "⚠️ Introduce un ID.\n")
        if query.isdigit():
            self._fetch_crtm_arrivals(mode, query)
        else:
            self.btn_check_crtm.configure(state="disabled")
            self.label_status_crtm.configure(text="🔍 Buscando...", text_color="orange")
            self.text_crtm.delete("1.0", "end")
            threading.Thread(target=self._search_and_fetch_crtm, args=(mode, query), daemon=True).start()

    def _fetch_crtm_arrivals(self, mode, stop_number):
        self.btn_check_crtm.configure(state="disabled")
        self.label_status_crtm.configure(text="🔄 Consultando...", text_color="orange")
        self.text_crtm.delete("1.0", "end")
        stop_code = f"{self.crtm_client.MODES.get(mode, '?')}_{stop_number}"
        self.text_crtm.insert("end", f"🔍 Consultando: {stop_code} ({mode})\n\n")
        threading.Thread(target=self._crtm_arrivals_thread, args=(mode, stop_number), daemon=True).start()

    def _crtm_arrivals_thread(self, mode, stop_number):
        try:
            data, error = self.crtm_client.fetch_arrivals(mode, stop_number)
            if error:
                self.after(0, lambda: (self.label_status_crtm.configure(text="❌ Error", text_color="red"), self.text_crtm.insert("end", f"❌ {error}\n")))
            else:
                self.after(0, lambda: self._update_results_crtm(data, f"{self.crtm_client.MODES.get(mode)}_{stop_number}", mode))
        except Exception as e:
            self.after(0, lambda: (self.text_crtm.insert("end", f"💥 Error: {str(e)[:100]}\n"), self.label_status_crtm.configure(text="❌ Fallo", text_color="red")))
        finally:
            self.after(0, lambda: self.btn_check_crtm.configure(state="normal"))

    def _update_results_crtm(self, data, stop_code, mode):
        self.text_crtm.delete("1.0", "end")
        self.current_crtm_stop_data = None
        self._last_crtm_lines = []
        self.btn_horarios_crtm.configure(state="disabled")

        if isinstance(data, dict) and data.get("code") != "00":
            self.text_crtm.insert("end", f"❌ Error: {data.get('description')}\n")
            self.label_status_crtm.configure(text="❌ Error en datos", text_color="red")
            return
        data_array = data.get("data", [])
        if not data_array:
            return self.text_crtm.insert("end", "ℹ️ Sin datos.\n")

        first_item = data_array[0]
        arrivals = first_item.get("Arrive", [])
        stop_info_list = first_item.get("StopInfo", [])
        sae_global = first_item.get("sae_global", False)

        if stop_info_list:
            name = stop_info_list[0].get("stopName", "Desconocida")
            self.current_crtm_stop_data = {"id": stop_code, "name": name, "mode": mode}
            self.btn_fav_crtm.configure(state="normal")
            self.text_crtm.insert("end", f"📍 Parada: {name} ({mode})\n🆔 Código: {stop_code}\n")
            if not sae_global:
                self.text_crtm.insert("end", "⚠️ Sin GPS activo\n")
            self.text_crtm.insert("end", "-" * 50 + "\n\n")

        if not arrivals:
            return self.text_crtm.insert("end", "ℹ️ Sin llegadas.\n")

        seen = set()
        for bus in arrivals:
            cl = bus.get("codLine", "")
            if cl and cl not in seen:
                seen.add(cl)
                self._last_crtm_lines.append((cl, bus.get("line", "?")))
        if self._last_crtm_lines:
            self.btn_horarios_crtm.configure(state="normal")

        ghost_count = sum(1 for bus in arrivals if bus.get("is_ghost"))
        for bus in arrivals:
            line, dest = bus.get("line", "?"), bus.get("destination", "?")
            minutes, icon, label = bus.get("minutes", 999999), bus.get("icon", "🕒"), bus.get("label", "HOR")
            is_frozen, is_stale, is_ghost = bus.get("is_frozen"), bus.get("is_stale"), bus.get("is_ghost")
            time_str = "> 45 min" if minutes >= 999999 else ("0 min" if minutes < 0 else ("En llegada" if minutes < 1 else f"{int(minutes)} min"))
            tags = []
            if is_frozen and not label.startswith("CONG"):
                tags.append("CONGELADO")
            if is_stale and not label.startswith("STALE"):
                tags.append("DATOS VIEJOS")
            if is_ghost and not label.startswith("TEÓRICO"):
                tags.append("SOMBRA TEÓRICA")
            tag_str = f" [{', '.join(tags)}]" if tags else ""
            prefix = "   ↳ " if is_ghost else ""
            self.text_crtm.insert("end", f"{prefix}{icon} Línea {line:<4} | {dest:<25} | ⏱️ {time_str} [{label}]{tag_str}\n")

        if ghost_count > 0:
            self.text_crtm.insert("end", f"\n💡 {ghost_count} sombra(s) teórica(s) visibles\n")
        self.label_status_crtm.configure(text=f"✅ Actualizado: {datetime.now().strftime('%H:%M:%S')}", text_color="green")

    def _search_and_fetch_crtm(self, mode, query):
        try:
            results, error = self.crtm_client.search_stops(query)
            if error:
                self.after(0, lambda: (self.text_crtm.insert("end", f"❌ {error}\n"), self.label_status_crtm.configure(text="❌ Error", text_color="red")))
            elif not results:
                self.after(0, lambda: (self.text_crtm.insert("end", f"ℹ️ Sin resultados para '{query}'.\n"), self.label_status_crtm.configure(text="⚠️ Sin resultados", text_color="orange")))
            else:
                mode_code = self.crtm_client.MODES.get(mode, "")
                filtered = [r for r in results if r.get("mode") == mode_code] if mode_code else results
                display = f"📋 Resultados para '{query}' ({mode}):\n" + "-" * 40 + "\n"
                if not filtered:
                    display += "ℹ️ Ninguna en este modo.\n"
                else:
                    for r in filtered[:10]:
                        display += f"  🚏 {r['name']}\n     Código: {r['codStop']} | {r['address'][:30]}\n\n"
                    display += "💡 Copia el número y pulsa 'Consultar'.\n"
                self.after(0, lambda: (self.text_crtm.insert("end", display), self.label_status_crtm.configure(text=f"✅ {len(filtered)} encontradas", text_color="green")))
        except Exception as e:
            self.after(0, lambda: self.text_crtm.insert("end", f"💥 Error: {str(e)[:100]}\n"))
        finally:
            self.after(0, lambda: self.btn_check_crtm.configure(state="normal"))

    def start_search_crtm_stops(self):
        query = self.entry_crtm.get().strip()
        if not query:
            return self.text_crtm.insert("end", "⚠️ Introduce un nombre.\n")
        self.btn_search_crtm.configure(state="disabled")
        self.label_status_crtm.configure(text="🔍 Buscando...", text_color="orange")
        self.text_crtm.delete("1.0", "end")
        threading.Thread(target=self._search_and_fetch_crtm, args=(self.crtm_mode_var.get(), query), daemon=True).start()

    def refresh_favorites_crtm(self):
        for mode_name, scroll_frame in self.crtm_fav_frames.items():
            for w in scroll_frame.winfo_children():
                w.destroy()
            fav_key = CRTM_MODE_KEYS.get(mode_name, "interurbano")
            favorites = self.fav_manager.get_all(fav_key)
            if not favorites:
                ctk.CTkLabel(scroll_frame, text="Sin favoritos", text_color="gray", font=("Arial", 10)).pack(pady=15)
                continue
            for fav in favorites:
                self._create_fav_button(
                    scroll_frame, fav,
                    lambda m=mode_name, sid=fav['id']: self.set_and_fetch_crtm(m, sid),
                    lambda m=mode_name, sid=fav['id']: self.delete_favorite_crtm(m, sid),
                    lambda m=mode_name, sid=fav['id'], al=fav.get('alias', ''), nm=fav['name']: self.edit_alias_crtm(m, sid, al, nm)
                )

    def delete_favorite_crtm(self, mode_name, stop_id):
        fav_key = CRTM_MODE_KEYS.get(mode_name, "interurbano")
        if self.fav_manager.remove(fav_key, stop_id):
            self.refresh_favorites_crtm()
            self.label_status_crtm.configure(text=f"🗑️ Eliminado de {mode_name}", text_color="orange")
        else:
            self.label_status_crtm.configure(text="❌ Error al eliminar", text_color="red")

    def edit_alias_crtm(self, mode_name, stop_id, current_alias, current_name):
        dialog = ctk.CTkInputDialog(title="Editar Alias", text=f"Nuevo alias para {current_name} (vacío = nombre real):")
        new_alias = dialog.get_input()
        if new_alias is not None:
            fav_key = CRTM_MODE_KEYS.get(mode_name, "interurbano")
            self.fav_manager.update_alias(fav_key, stop_id, new_alias.strip())
            self.refresh_favorites_crtm()

    def set_and_fetch_crtm(self, mode_name, stop_code):
        stop_number = stop_code.split("_")[1] if "_" in stop_code else stop_code
        self.crtm_mode_var.set(mode_name)
        self.entry_crtm.delete(0, "end")
        self.entry_crtm.insert(0, stop_number)
        self._fetch_crtm_arrivals(mode_name, stop_number)

    def save_current_as_favorite_crtm(self):
        if not self.current_crtm_stop_data:
            return
        mode = self.current_crtm_stop_data["mode"]
        fav_key = CRTM_MODE_KEYS.get(mode, "interurbano")
        d = self.current_crtm_stop_data
        success, msg = self.fav_manager.add(fav_key, d["id"], d["name"])
        if success:
            self.refresh_favorites_crtm()
        self.label_status_crtm.configure(text=msg, text_color="green" if success else "red")

    # ==========================================
    # NEWS LOGIC
    # ==========================================
    def filter_news(self, category):
        self.label_status_news.configure(text="🔄 Cargando...", text_color="orange")
        for w in self.news_scroll.winfo_children():
            w.destroy()
        threading.Thread(target=self.fetch_news_thread, args=(category,), daemon=True).start()

    def fetch_news_thread(self, category):
        try:
            news_list, error = self.news_client.fetch_news(category)
            if error:
                return self.after(0, lambda: self.label_status_news.configure(text="❌ Error", text_color="red"))
            if not news_list:
                self.after(0, lambda: (self.label_status_news.configure(text="ℹ️ Sin noticias", text_color="gray"), ctk.CTkLabel(self.news_scroll, text="Sin noticias.").pack(pady=20)))
                return
            for item in news_list:
                frame_item = ctk.CTkFrame(self.news_scroll, fg_color=("gray90", "gray20"))
                frame_item.pack(fill="x", pady=5, padx=5)
                cat_icon = {"EMT": "🚌", "Metro": "🚇", "Cercanías": "🚆", "General": "📢"}.get(item["category"], "📰")
                ctk.CTkLabel(frame_item, text=f"{cat_icon} {item['title']}", font=("Arial", 12, "bold"), anchor="w").pack(fill="x", padx=10, pady=(5, 0))
                ctk.CTkLabel(frame_item, text=f"📅 {item['date']} | 🏷️ {item['category']}", font=("Arial", 10), text_color="gray", anchor="w").pack(fill="x", padx=10)
                ctk.CTkLabel(frame_item, text=item['summary'], font=("Arial", 11), wraplength=600, justify="left", anchor="w").pack(fill="x", padx=10, pady=5)
                if item.get("url"):
                    ctk.CTkButton(frame_item, text="🔗 Ver fuente", width=100, height=25, fg_color="transparent", border_width=1, border_color="gray", hover_color=("gray70", "gray30"), command=lambda u=item["url"]: webbrowser.open(u)).pack(anchor="e", padx=10, pady=(0, 5))
            self.after(0, lambda: self.label_status_news.configure(text=f"✅ {len(news_list)} noticias", text_color="green"))
        except Exception as e:
            self.after(0, lambda: self.label_status_news.configure(text="❌ Fallo", text_color="red"))

    # ==========================================
    # HELPERS
    # ==========================================
    def _create_fav_button(self, parent_frame, fav, fetch_cmd, delete_cmd, edit_cmd):
        item_frame = ctk.CTkFrame(parent_frame, fg_color="transparent")
        item_frame.pack(side="left", padx=5, pady=5)
        display_name = fav.get('alias') if fav.get('alias') else fav['name']
        if len(display_name) > 15:
            display_name = display_name[:12] + "..."
        ctk.CTkButton(item_frame, text=f"{fav['id']} - {display_name}", width=120, height=30, command=fetch_cmd).pack(side="left")
        ctk.CTkButton(item_frame, text="✏️", width=30, height=30, fg_color="#4CAF50", hover_color="#388E3C", command=edit_cmd).pack(side="left", padx=(2, 0))
        ctk.CTkButton(item_frame, text="🗑️", width=30, height=30, fg_color="#d32f2f", hover_color="#b71c1c", command=delete_cmd).pack(side="left", padx=(2, 0))

    def _execute_fetch(self, stop_id, fetch_func, text_widget, status_label, btn_widget, is_emt=False, mode_name=None):
        btn_widget.configure(state="disabled")
        status_label.configure(text="🔄 Buscando...", text_color="orange")
        text_widget.delete("1.0", "end")
        threading.Thread(target=self._fetch_thread, args=(stop_id, fetch_func, text_widget, status_label, btn_widget, is_emt, mode_name), daemon=True).start()

    def _fetch_thread(self, stop_id, fetch_func, text_widget, status_label, btn_widget, is_emt, mode_name):
        try:
            data, error = fetch_func(stop_id)
            if error:
                self.after(0, lambda: (status_label.configure(text=str(error)[:80], text_color="red"), text_widget.insert("end", f"❌ {error}\n")))
            else:
                self.after(0, lambda: self._update_results_emt(data, stop_id, text_widget, status_label) if is_emt else None)
        except Exception as e:
            self.after(0, lambda: (text_widget.insert("end", f"💥 Error: {str(e)[:100]}\n"), status_label.configure(text="❌ Fallo", text_color="red")))
        finally:
            self.after(0, lambda: btn_widget.configure(state="normal"))

    def _update_results_emt(self, data, stop_id, text_widget, status_label):
        text_widget.delete("1.0", "end")
        self.current_stop_data = None
        if isinstance(data, dict) and data.get("code") != "00":
            text_widget.insert("end", f"❌ Error (Code {data.get('code')}):\n{data.get('description')}\n")
            status_label.configure(text="❌ Error", text_color="red")
            return
        data_array = data.get("data", [])
        if not data_array:
            return text_widget.insert("end", "ℹ️ Sin datos.\n")
        first_item = data_array[0]
        arrivals = first_item.get("Arrive", [])
        stop_info_list = first_item.get("StopInfo", [])
        if stop_info_list:
            info = stop_info_list[0]
            name = info.get("stopName", "Desconocida")
            coords = info.get("geometry", {}).get("coordinates")
            self.current_stop_data = {"id": stop_id, "name": name, "coords": coords}
            self.btn_fav_emt.configure(state="normal")
            text_widget.insert("end", f"📍 Parada: {name} (ID: {stop_id})\n")
            if coords:
                text_widget.insert("end", f"🗺️ Coords: {coords[0]:.6f}, {coords[1]:.6f}\n")
            text_widget.insert("end", "-" * 40 + "\n")
        if not arrivals:
            return text_widget.insert("end", "ℹ️ Sin estimaciones.\n")
        for bus in arrivals:
            line, dest = bus.get("line", "?"), bus.get("destination", "?")
            sec = int(bus.get("estimateArrive", 999999))
            time_str = "> 45 min" if sec >= 999999 else (f"{sec} seg" if sec < 60 else f"{sec // 60} min")
            text_widget.insert("end", f"🚌 Línea {line:<4}| {dest:<20}| ⏱️ {time_str}\n")
        status_label.configure(text=f"✅ Actualizado: {datetime.now().strftime('%H:%M:%S')}", text_color="green")


if __name__ == "__main__":
    app = TransportApp()
    app.mainloop()