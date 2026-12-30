import customtkinter as ctk
import threading
import webbrowser
from datetime import datetime
from api_client import EMTClient, CRTMWidgetsClient, PANClient, CRTMNewsClient
from favorites_manager import FavoritesManager


class TransportApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Madrid Transport Live Tracker")
        self.geometry("850x750")

        # Inicializar clientes
        self.emt_client = EMTClient()
        self.crtm_widgets_client = CRTMWidgetsClient()
        self.pan_client = PANClient()
        self.news_client = CRTMNewsClient()
        self.fav_manager = FavoritesManager()

        self.current_stop_data = None

        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        # --- Interfaz de Pestañas ---
        self.tab_view = ctk.CTkTabview(self)
        self.tab_view.pack(pady=10, padx=10, fill="both", expand=True)

        self.tab_emt = self.tab_view.add("🚌 EMT Live")
        self.tab_crtm_widgets = self.tab_view.add("🚇 CRTM Widgets")
        self.tab_pan = self.tab_view.add("📊 PAN Nacional")
        self.tab_news = self.tab_view.add("📰 Noticias")

        self.setup_emt_ui()
        self.setup_crtm_widgets_ui()
        self.setup_pan_ui()
        self.setup_news_ui()

        self.after(100, self.authenticate)

    # ==========================================
    # CONFIGURACIÓN UI - PESTAÑA EMT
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

        self.btn_fav_emt = ctk.CTkButton(
            frame_search, text="⭐ Guardar", width=90,
            fg_color="gold", hover_color="orange", text_color="black",
            command=self.save_current_as_favorite, state="disabled"
        )
        self.btn_fav_emt.pack(side="left", padx=(5, 0))

        self.btn_vehicles_emt = ctk.CTkButton(
            frame_search, text="🚍 Ver Vehículos", width=110,
            fg_color="#2b8cbe", hover_color="#1f6a94",
            command=self.start_fetch_vehicles
        )
        self.btn_vehicles_emt.pack(side="left", padx=(5, 0))

        self.label_status_emt = ctk.CTkLabel(frame_top, text="Estado: Iniciando...", text_color="gray")
        self.label_status_emt.pack(pady=2)

        self.text_emt = ctk.CTkTextbox(self.tab_emt, height=250)
        self.text_emt.pack(pady=5, padx=10, fill="both", expand=True)

        # SECCIÓN FAVORITOS
        frame_favs = ctk.CTkFrame(self.tab_emt)
        frame_favs.pack(pady=(0, 10), padx=10, fill="x")

        ctk.CTkLabel(frame_favs, text="📌 Paradas Favoritas:", font=("Arial", 12, "bold")).pack(anchor="w", padx=10, pady=(5, 0))

        self.fav_buttons_frame = ctk.CTkScrollableFrame(frame_favs, height=70, orientation="horizontal")
        self.fav_buttons_frame.pack(fill="x", padx=10, pady=5)

        self.refresh_favorites_ui()

    # ==========================================
    # CONFIGURACIÓN UI - PESTAÑA CRTM WIDGETS
    # ==========================================
    def setup_crtm_widgets_ui(self):
        frame_top = ctk.CTkFrame(self.tab_crtm_widgets)
        frame_top.pack(pady=10, padx=10, fill="x")

        ctk.CTkLabel(frame_top, text="🚇 CRTM Widgets - Tiempos Reales", font=("Arial", 12, "bold")).pack(anchor="w", padx=5)
        ctk.CTkLabel(frame_top, text="Fuente: www.crtm.es/widgets (API oficial del Consorcio)",
                     font=("Arial", 10), text_color="gray").pack(anchor="w", padx=5)

        # Selector de modo
        ctk.CTkLabel(frame_top, text="Tipo de Transporte:", font=("Arial", 11)).pack(anchor="w", padx=5, pady=(8, 0))
        self.crtm_mode_var = ctk.StringVar(value="Metro")
        self.combo_crtm_mode = ctk.CTkComboBox(
            frame_top,
            values=["Metro", "Cercanías", "EMT", "Interurbano", "Urbano otros", "Metro Ligero"],
            variable=self.crtm_mode_var
        )
        self.combo_crtm_mode.pack(pady=3, padx=5, fill="x")

        # Campo de búsqueda (ID o nombre)
        ctk.CTkLabel(frame_top, text="ID Parada o Nombre:", font=("Arial", 11)).pack(anchor="w", padx=5, pady=(8, 0))
        self.entry_crtm = ctk.CTkEntry(frame_top, placeholder_text="ej. 276 (Metro) o 'Sol' para buscar")
        self.entry_crtm.pack(pady=3, padx=5, fill="x")

        # Botones
        frame_btns = ctk.CTkFrame(frame_top, fg_color="transparent")
        frame_btns.pack(pady=8, fill="x", padx=5)

        self.btn_check_crtm = ctk.CTkButton(
            frame_btns, text="🔍 Consultar Llegadas", width=150,
            command=self.start_fetch_crtm_widgets
        )
        self.btn_check_crtm.pack(side="left", padx=(0, 5))

        self.btn_search_crtm = ctk.CTkButton(
            frame_btns, text="📋 Buscar Paradas", width=130,
            fg_color="#6c757d", hover_color="#545b62",
            command=self.start_search_crtm_stops
        )
        self.btn_search_crtm.pack(side="left")

        self.label_status_crtm = ctk.CTkLabel(frame_top, text="Listo", text_color="gray")
        self.label_status_crtm.pack(pady=2)

        self.text_crtm = ctk.CTkTextbox(self.tab_crtm_widgets, height=300)
        self.text_crtm.pack(pady=10, padx=10, fill="both", expand=True)

    # ==========================================
    # CONFIGURACIÓN UI - PESTAÑA PAN
    # ==========================================
    def setup_pan_ui(self):
        frame_top = ctk.CTkFrame(self.tab_pan)
        frame_top.pack(pady=10, padx=10, fill="x")

        ctk.CTkLabel(frame_top, text="📊 PAN - Punto de Acceso Nacional", font=("Arial", 12, "bold")).pack(anchor="w", padx=5)
        ctk.CTkLabel(frame_top, text="Fuente: nap.transportes.gob.es (Ministerio de Transportes)",
                     font=("Arial", 10), text_color="gray").pack(anchor="w", padx=5)

        # Estado de API Key
        api_key_status = "✅ API Key configurada" if self.pan_client.api_key else "❌ Sin API Key"
        self.label_pan_apikey = ctk.CTkLabel(frame_top, text=api_key_status,
                                              text_color="green" if self.pan_client.api_key else "red")
        self.label_pan_apikey.pack(anchor="w", padx=5, pady=2)

        # Botones de acción
        frame_btns = ctk.CTkFrame(frame_top, fg_color="transparent")
        frame_btns.pack(pady=8, fill="x", padx=5)

        self.btn_pan_list = ctk.CTkButton(
            frame_btns, text="📋 Listar Datasets Madrid", width=150,
            command=self.start_pan_list_datasets
        )
        self.btn_pan_list.pack(side="left", padx=(0, 5))

        self.btn_pan_detail = ctk.CTkButton(
            frame_btns, text="🔍 Detalle Dataset", width=130,
            fg_color="#6c757d", hover_color="#545b62",
            command=self.start_pan_dataset_detail
        )
        self.btn_pan_detail.pack(side="left")

        # Campo para ID de dataset
        self.entry_pan_dataset = ctk.CTkEntry(frame_top, placeholder_text="ID Dataset (ej: 1134 para Metro)")
        self.entry_pan_dataset.pack(pady=5, padx=5, fill="x")

        self.label_status_pan = ctk.CTkLabel(frame_top, text="Listo", text_color="gray")
        self.label_status_pan.pack(pady=2)

        self.text_pan = ctk.CTkTextbox(self.tab_pan, height=300)
        self.text_pan.pack(pady=10, padx=10, fill="both", expand=True)

    # ==========================================
    # CONFIGURACIÓN UI - PESTAÑA NOTICIAS
    # ==========================================
    def setup_news_ui(self):
        frame_top = ctk.CTkFrame(self.tab_news)
        frame_top.pack(pady=10, padx=10, fill="x")

        ctk.CTkLabel(frame_top, text="📰 Noticias e Incidencias CRTM", font=("Arial", 12, "bold")).pack(anchor="w", padx=5)

        self.news_filter = ctk.CTkSegmentedButton(
            frame_top,
            values=["Todas", "General", "EMT", "Metro", "Cercanías"],
            command=self.filter_news
        )
        self.news_filter.pack(pady=10, padx=10)
        self.news_filter.set("Todas")

        self.label_status_news = ctk.CTkLabel(frame_top, text="Cargando noticias...", text_color="gray")
        self.label_status_news.pack(pady=2)

        self.news_scroll = ctk.CTkScrollableFrame(self.tab_news)
        self.news_scroll.pack(fill="both", expand=True, padx=10, pady=5)

        self.after(200, lambda: self.filter_news("Todas"))

    # ==========================================
    # LÓGICA EMT
    # ==========================================
    def authenticate(self):
        token, msg, success = self.emt_client.authenticate()
        self.label_status_emt.configure(text=msg, text_color="green" if success else "red")

    def start_fetch_emt(self):
        stop_id = self.entry_emt.get().strip()
        if not stop_id:
            self.text_emt.insert("end", "⚠️ Introduce un ID válido.\n")
            return
        if not self.emt_client.token:
            self.text_emt.insert("end", "⚠️ Esperando autenticación...\n")
            return

        self._execute_fetch(stop_id, self.emt_client.fetch_arrivals, self.text_emt, self.label_status_emt, self.btn_check_emt, is_emt=True)

    def start_fetch_vehicles(self):
        line_id = self.entry_emt.get().strip()
        if not line_id:
            self.text_emt.insert("end", "⚠️ Introduce un ID de línea para ver vehículos.\n")
            return
        if not self.emt_client.token:
            self.text_emt.insert("end", "⚠️ Esperando autenticación...\n")
            return

        self.btn_vehicles_emt.configure(state="disabled")
        self.label_status_emt.configure(text="🔄 Buscando vehículos...", text_color="orange")
        self.text_emt.delete("1.0", "end")

        thread = threading.Thread(target=self.fetch_vehicles_thread, args=(line_id,))
        thread.daemon = True
        thread.start()

    def fetch_vehicles_thread(self, line_id):
        try:
            vehicles, error = self.emt_client.fetch_vehicles(line_id)

            if error:
                self.after(0, lambda: self.label_status_emt.configure(text=error[:60], text_color="red"))
                self.after(0, lambda: self.text_emt.insert("end", f"❌ {error}\n"))
            else:
                display = f"🚍 Vehículos activos en Línea {line_id}:\n"
                display += "-" * 40 + "\n"

                if vehicles:
                    for v in vehicles:
                        lat = v.get("latitude", "?")
                        lon = v.get("longitude", "?")
                        speed = v.get("speed", "?")
                        bearing = v.get("bearing", "?")
                        ts = v.get("timestamp", "")
                        display += f"📍 Lat: {lat}, Lon: {lon}\n"
                        display += f"   Velocidad: {speed} km/h | Dirección: {bearing}°\n"
                        display += f"   Última actualización: {ts}\n\n"
                    self.after(0, lambda: self.label_status_emt.configure(text=f"✅ {len(vehicles)} vehículos encontrados", text_color="green"))
                else:
                    display += "ℹ️ No hay vehículos activos reportados en esta línea.\n"
                    self.after(0, lambda: self.label_status_emt.configure(text="✅ Sin vehículos activos", text_color="green"))

                self.after(0, lambda: self.text_emt.insert("end", display))

        except Exception as e:
            self.after(0, lambda: self.text_emt.insert("end", f"💥 Error inesperado: {str(e)[:100]}\n"))
            self.after(0, lambda: self.label_status_emt.configure(text="❌ Fallo crítico", text_color="red"))
        finally:
            self.after(0, lambda: self.btn_vehicles_emt.configure(state="normal"))

    def refresh_favorites_ui(self):
        """Regenera botones de favoritos con opción de BORRAR."""
        for widget in self.fav_buttons_frame.winfo_children():
            widget.destroy()
        favorites = self.fav_manager.get_all()
        if not favorites:
            ctk.CTkLabel(self.fav_buttons_frame, text="No hay favoritos guardados.", text_color="gray").pack(pady=20)
            return

        for fav in favorites:
            item_frame = ctk.CTkFrame(self.fav_buttons_frame, fg_color="transparent")
            item_frame.pack(side="left", padx=5, pady=5)

            btn = ctk.CTkButton(
                item_frame,
                text=f"{fav['id']} - {fav['name']}",
                width=140, height=30,
                command=lambda sid=fav['id']: self.set_and_fetch_emt(sid)
            )
            btn.pack(side="left")

            btn_del = ctk.CTkButton(
                item_frame,
                text="🗑️",
                width=30, height=30,
                fg_color="#d32f2f", hover_color="#b71c1c",
                command=lambda fid=fav['id']: self.delete_favorite(fid)
            )
            btn_del.pack(side="left", padx=(2, 0))

    def delete_favorite(self, stop_id):
        """Elimina un favorito y refresca la UI."""
        success = self.fav_manager.remove_favorite(stop_id)
        if success:
            self.refresh_favorites_ui()
            self.label_status_emt.configure(text=f"🗑️ Parada {stop_id} eliminada", text_color="orange")
        else:
            self.label_status_emt.configure(text="❌ Error al eliminar", text_color="red")

    def set_and_fetch_emt(self, stop_id):
        self.entry_emt.delete(0, "end")
        self.entry_emt.insert(0, stop_id)
        self.start_fetch_emt()

    def save_current_as_favorite(self):
        if not self.current_stop_data: return
        d = self.current_stop_data
        success, msg = self.fav_manager.add_favorite(d["id"], d["name"], d.get("coords"))
        if success:
            self.refresh_favorites_ui()
        self.label_status_emt.configure(text=msg, text_color="green" if success else "red")

    # ==========================================
    # LÓGICA CRTM WIDGETS
    # ==========================================
    def start_fetch_crtm_widgets(self):
        """Consulta llegadas en tiempo real de una parada CRTM."""
        query = self.entry_crtm.get().strip()
        mode = self.crtm_mode_var.get()

        if not query:
            self.text_crtm.insert("end", "⚠️ Introduce un ID de parada.\n")
            return

        # Si el input es numérico, tratar como ID directo
        if query.isdigit():
            self._fetch_crtm_widgets_arrivals(mode, query)
        else:
            # Búsqueda por nombre
            self.btn_check_crtm.configure(state="disabled")
            self.label_status_crtm.configure(text="🔍 Buscando parada...", text_color="orange")
            self.text_crtm.delete("1.0", "end")
            self.text_crtm.insert("end", f"🔍 Buscando '{query}' en modo {mode}...\n")

            thread = threading.Thread(target=self._search_and_fetch_crtm_widgets, args=(mode, query))
            thread.daemon = True
            thread.start()

    def _fetch_crtm_widgets_arrivals(self, mode, stop_number):
        """Ejecuta la consulta de llegadas en un hilo."""
        self.btn_check_crtm.configure(state="disabled")
        self.label_status_crtm.configure(text="🔄 Consultando CRTM...", text_color="orange")
        self.text_crtm.delete("1.0", "end")

        stop_code = f"{self.crtm_widgets_client.MODES.get(mode, '?')}_{stop_number}"
        self.text_crtm.insert("end", f"🔍 Consultando: {stop_code} ({mode})\n\n")

        thread = threading.Thread(target=self._crtm_widgets_arrivals_thread, args=(mode, stop_number))
        thread.daemon = True
        thread.start()

    def _crtm_widgets_arrivals_thread(self, mode, stop_number):
        """Hilo: obtiene llegadas CRTM y actualiza UI."""
        try:
            data, error = self.crtm_widgets_client.fetch_arrivals(mode, stop_number)

            if error:
                self.after(0, lambda: self.label_status_crtm.configure(text="❌ Error", text_color="red"))
                self.after(0, lambda: self.text_crtm.insert("end", f"❌ {error}\n"))
            else:
                # Reutilizar el renderizado de EMT (mismo formato)
                self.after(0, lambda: self._update_results(
                    data, f"{self.crtm_widgets_client.MODES.get(mode)}_{stop_number}",
                    self.text_crtm, self.label_status_crtm, is_emt=True, mode_name=mode
                ))

        except Exception as e:
            self.after(0, lambda: self.text_crtm.insert("end", f"💥 Error: {str(e)[:100]}\n"))
            self.after(0, lambda: self.label_status_crtm.configure(text="❌ Fallo", text_color="red"))
        finally:
            self.after(0, lambda: self.btn_check_crtm.configure(state="normal"))

    def _search_and_fetch_crtm_widgets(self, mode, query):
        """Busca paradas por nombre y muestra resultados."""
        try:
            results, error = self.crtm_widgets_client.search_stops(query)

            if error:
                self.after(0, lambda: self.text_crtm.insert("end", f"❌ {error}\n"))
                self.after(0, lambda: self.label_status_crtm.configure(text="❌ Error", text_color="red"))
            elif not results:
                self.after(0, lambda: self.text_crtm.insert("end", f"ℹ️ No se encontraron paradas para '{query}'.\n"))
                self.after(0, lambda: self.label_status_crtm.configure(text="⚠️ Sin resultados", text_color="orange"))
            else:
                # Filtrar por modo si es posible
                mode_code = self.crtm_widgets_client.MODES.get(mode, "")
                filtered = [r for r in results if r.get("mode") == mode_code] if mode_code else results

                display = f"📋 Resultados para '{query}' ({mode}):\n"
                display += "-" * 40 + "\n"

                if not filtered:
                    display += "ℹ️ Ninguna coincidencia en este modo.\n"
                    display += f"   Prueba con otro modo. Resultados totales: {len(results)}\n"
                else:
                    for r in filtered[:10]:
                        display += f"  🚏 {r['name']}\n"
                        display += f"     Código: {r['codStop']} | {r['address'][:30]}\n\n"
                    display += "💡 Copia el número de parada (sin prefijo) y pulsa 'Consultar Llegadas'.\n"

                self.after(0, lambda: self.text_crtm.insert("end", display))
                self.after(0, lambda: self.label_status_crtm.configure(text=f"✅ {len(filtered)} encontradas", text_color="green"))

        except Exception as e:
            self.after(0, lambda: self.text_crtm.insert("end", f"💥 Error: {str(e)[:100]}\n"))
        finally:
            self.after(0, lambda: self.btn_check_crtm.configure(state="normal"))

    def start_search_crtm_stops(self):
        """Botón dedicado para buscar paradas por nombre."""
        query = self.entry_crtm.get().strip()
        mode = self.crtm_mode_var.get()
        if not query:
            self.text_crtm.insert("end", "⚠️ Introduce un nombre o dirección.\n")
            return

        self.btn_search_crtm.configure(state="disabled")
        self.label_status_crtm.configure(text="🔍 Buscando...", text_color="orange")
        self.text_crtm.delete("1.0", "end")

        thread = threading.Thread(target=self._search_and_fetch_crtm_widgets, args=(mode, query))
        thread.daemon = True
        thread.start()

    # ==========================================
    # LÓGICA PAN
    # ==========================================
    def start_pan_list_datasets(self):
        """Lista datasets de Madrid en el PAN."""
        if not self.pan_client.api_key:
            self.text_pan.insert("end", "⚠️ Configura tu API Key del PAN en config.json (campo 'PAN-apikey')\n")
            return

        self.btn_pan_list.configure(state="disabled")
        self.label_status_pan.configure(text="🔄 Consultando PAN...", text_color="orange")
        self.text_pan.delete("1.0", "end")

        thread = threading.Thread(target=self._pan_list_datasets_thread)
        thread.daemon = True
        thread.start()

    def _pan_list_datasets_thread(self):
        """Hilo: lista datasets del PAN."""
        try:
            data, error = self.pan_client.list_datasets(region="Madrid", limit=20)

            if error:
                self.after(0, lambda: self.label_status_pan.configure(text="❌ Error", text_color="red"))
                self.after(0, lambda: self.text_pan.insert("end", f"❌ {error}\n"))
            else:
                display = "📊 Datasets disponibles en PAN (Madrid):\n"
                display += "-" * 40 + "\n\n"

                if isinstance(data, list):
                    for ds in data[:10]:
                        ds_id = ds.get("id", "?")
                        ds_name = ds.get("nombre", ds.get("title", "Sin nombre"))
                        ds_operator = ds.get("operador", ds.get("organization", "Desconocido"))
                        display += f"🆔 ID: {ds_id}\n"
                        display += f"   Nombre: {ds_name}\n"
                        display += f"   Operador: {ds_operator}\n\n"
                else:
                    display += "ℹ️ Respuesta del PAN:\n"
                    display += str(data)[:500] + "\n"

                display += "\n💡 Usa el ID en 'Detalle Dataset' para más información.\n"

                self.after(0, lambda: self.text_pan.insert("end", display))
                self.after(0, lambda: self.label_status_pan.configure(text="✅ Datasets cargados", text_color="green"))

        except Exception as e:
            self.after(0, lambda: self.text_pan.insert("end", f"💥 Error: {str(e)[:100]}\n"))
            self.after(0, lambda: self.label_status_pan.configure(text="❌ Fallo", text_color="red"))
        finally:
            self.after(0, lambda: self.btn_pan_list.configure(state="normal"))

    def start_pan_dataset_detail(self):
        """Obtiene detalle de un dataset específico."""
        dataset_id = self.entry_pan_dataset.get().strip()
        if not dataset_id:
            self.text_pan.insert("end", "⚠️ Introduce un ID de dataset.\n")
            return

        if not self.pan_client.api_key:
            self.text_pan.insert("end", "⚠️ Configura tu API Key del PAN en config.json\n")
            return

        self.btn_pan_detail.configure(state="disabled")
        self.label_status_pan.configure(text="🔄 Obteniendo detalle...", text_color="orange")
        self.text_pan.delete("1.0", "end")

        thread = threading.Thread(target=self._pan_dataset_detail_thread, args=(dataset_id,))
        thread.daemon = True
        thread.start()

    def _pan_dataset_detail_thread(self, dataset_id):
        """Hilo: obtiene detalle de dataset del PAN."""
        try:
            data, error = self.pan_client.get_dataset_detail(dataset_id)

            if error:
                self.after(0, lambda: self.label_status_pan.configure(text="❌ Error", text_color="red"))
                self.after(0, lambda: self.text_pan.insert("end", f"❌ {error}\n"))
            else:
                display = f"🔍 Detalle Dataset ID {dataset_id}:\n"
                display += "-" * 40 + "\n\n"

                if isinstance(data, dict):
                    for key, value in data.items():
                        display += f"📌 {key}: {value}\n"
                else:
                    display += str(data)[:1000]

                self.after(0, lambda: self.text_pan.insert("end", display))
                self.after(0, lambda: self.label_status_pan.configure(text="✅ Detalle cargado", text_color="green"))

        except Exception as e:
            self.after(0, lambda: self.text_pan.insert("end", f"💥 Error: {str(e)[:100]}\n"))
            self.after(0, lambda: self.label_status_pan.configure(text="❌ Fallo", text_color="red"))
        finally:
            self.after(0, lambda: self.btn_pan_detail.configure(state="normal"))

    # ==========================================
    # LÓGICA NOTICIAS
    # ==========================================
    def filter_news(self, category):
        self.label_status_news.configure(text="🔄 Cargando noticias...", text_color="orange")
        for widget in self.news_scroll.winfo_children():
            widget.destroy()

        thread = threading.Thread(target=self.fetch_news_thread, args=(category,))
        thread.daemon = True
        thread.start()

    def fetch_news_thread(self, category):
        try:
            news_list, error = self.news_client.fetch_news(category)

            if error:
                self.after(0, lambda: self.label_status_news.configure(text="❌ Error", text_color="red"))
                return

            if not news_list:
                self.after(0, lambda: self.label_status_news.configure(text="ℹ️ Sin noticias", text_color="gray"))
                ctk.CTkLabel(self.news_scroll, text="No hay noticias disponibles para esta categoría.").pack(pady=20)
                return

            for item in news_list:
                frame_item = ctk.CTkFrame(self.news_scroll, fg_color="gray80")
                frame_item.pack(fill="x", pady=5, padx=5)

                cat_icon = {"EMT": "🚌", "Metro": "🚇", "Cercanías": "🚆", "General": "📢"}.get(item["category"], "📰")

                ctk.CTkLabel(frame_item, text=f"{cat_icon} {item['title']}", font=("Arial", 12, "bold"), anchor="w").pack(fill="x", padx=10, pady=(5, 0))
                ctk.CTkLabel(frame_item, text=f"📅 {item['date']} | 🏷️ {item['category']}", font=("Arial", 10), text_color="gray40", anchor="w").pack(fill="x", padx=10)
                ctk.CTkLabel(frame_item, text=item['summary'], font=("Arial", 11), wraplength=600, justify="left", anchor="w").pack(fill="x", padx=10, pady=5)

                if item.get("url"):
                    link_btn = ctk.CTkButton(
                        frame_item,
                        text="🔗 Ver fuente oficial",
                        width=120, height=25,
                        fg_color="transparent",
                        border_width=1,
                        border_color="gray50",
                        hover_color="gray70",
                        text_color="black",
                        command=lambda u=item["url"]: webbrowser.open(u)
                    )
                    link_btn.pack(anchor="e", padx=10, pady=(0, 5))

            self.after(0, lambda: self.label_status_news.configure(text=f"✅ {len(news_list)} noticias cargadas", text_color="green"))

        except Exception as e:
            self.after(0, lambda: self.label_status_news.configure(text="❌ Fallo crítico", text_color="red"))

    # ==========================================
    # MOTOR UNIFICADO DE FETCH
    # ==========================================
    def _execute_fetch(self, stop_id, fetch_func, text_widget, status_label, btn_widget, is_emt=False, mode_name=None):
        btn_widget.configure(state="disabled")
        status_label.configure(text="🔄 Buscando...", text_color="orange")
        text_widget.delete("1.0", "end")

        thread = threading.Thread(target=self._fetch_thread, args=(stop_id, fetch_func, text_widget, status_label, btn_widget, is_emt, mode_name))
        thread.daemon = True
        thread.start()

    def _fetch_thread(self, stop_id, fetch_func, text_widget, status_label, btn_widget, is_emt, mode_name):
        try:
            data, error = fetch_func(stop_id)
            if error:
                clean_error = str(error).replace("NewConnectionError", "Error de conexión")[:80]
                self.after(0, lambda: status_label.configure(text=clean_error, text_color="red"))
                self.after(0, lambda: text_widget.insert("end", f"❌ {error}\n"))
            else:
                self.after(0, self._update_results, data, stop_id, text_widget, status_label, is_emt, mode_name)
        except Exception as e:
            safe_msg = str(e)[:100]
            self.after(0, lambda: text_widget.insert("end", f"💥 Error inesperado: {safe_msg}\n"))
            self.after(0, lambda: status_label.configure(text="❌ Fallo crítico", text_color="red"))
        finally:
            self.after(0, lambda: btn_widget.configure(state="normal"))

    def _update_results(self, data, stop_id, text_widget, status_label, is_emt, mode_name):
        text_widget.delete("1.0", "end")
        self.current_stop_data = None

        if is_emt:
            if isinstance(data, dict) and data.get("code") != "00":
                desc = data.get('description', 'Error desconocido')
                code = data.get('code', '?')
                text_widget.insert("end", f"❌ Error Técnico (Code {code}):\n{desc}\n")
                status_label.configure(text="❌ Error en datos", text_color="red")
                return

            data_array = data.get("data", [])
            if not data_array:
                text_widget.insert("end", "ℹ️ Sin estructura de datos.\n")
                return

            first_item = data_array[0]
            arrivals = first_item.get("Arrive", [])
            stop_info_list = first_item.get("StopInfo", [])

            if stop_info_list:
                info = stop_info_list[0]
                name = info.get("stopName", "Desconocida")
                geometry = info.get("geometry", {})
                coords = geometry.get("coordinates", None)
                self.current_stop_data = {"id": stop_id, "name": name, "coords": coords}
                self.btn_fav_emt.configure(state="normal")
                text_widget.insert("end", f"📍 Parada: {name} (ID: {stop_id})\n")
                if coords:
                    text_widget.insert("end", f"🗺️ Coords: {coords[0]:.6f}, {coords[1]:.6f}\n")
                text_widget.insert("end", "-" * 40 + "\n")

            if not arrivals:
                text_widget.insert("end", "ℹ️ No hay estimaciones en tiempo real.\n")
                status_label.configure(text="✅ Sin buses próximos", text_color="green")
                return

            for bus in arrivals:
                line = bus.get("line", "?")
                dest = bus.get("destination", "Desconocido")
                sec = int(bus.get("estimateArrive", 999999))
                if sec >= 999999:
                    time_str = "> 45 min"
                elif sec < 60:
                    time_str = f"{sec} seg"
                else:
                    time_str = f"{sec // 60} min"
                text_widget.insert("end", f"🚌 Línea {line:<4}| {dest:<20}| ⏱️ {time_str}\n")

            status_label.configure(text=f"✅ Actualizado: {datetime.now().strftime('%H:%M:%S')}", text_color="green")


if __name__ == "__main__":
    app = TransportApp()
    app.mainloop()