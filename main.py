# src/main.py
import customtkinter as ctk
import threading
from datetime import datetime
from api_client import EMTClient
from favorites_manager import FavoritesManager


class EMTApp(ctk.CTk):
    """Interfaz gráfica principal. Solo maneja UI y eventos."""

    def __init__(self):
        super().__init__()
        self.title("EMT Madrid Live Tracker")
        self.geometry("650x550")

        # Inicializar módulos externos
        self.client = EMTClient()
        self.fav_manager = FavoritesManager()
        self.current_stop_data = None

        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        # --- UI Layout ---
        self.frame_top = ctk.CTkFrame(self)
        self.frame_top.pack(pady=10, padx=10, fill="x")

        ctk.CTkLabel(self.frame_top, text="🚌 EMT Madrid Live Tracker", font=("Arial", 16, "bold")).pack(pady=5)

        self.frame_search = ctk.CTkFrame(self.frame_top, fg_color="transparent")
        self.frame_search.pack(pady=5, padx=10, fill="x")

        self.entry_stop = ctk.CTkEntry(self.frame_search, placeholder_text="ID Parada (ej. 72, 1000)")
        self.entry_stop.pack(side="left", expand=True, fill="x", padx=(0, 5))

        self.btn_check = ctk.CTkButton(self.frame_search, text="Consultar", width=100, command=self.start_fetch)
        self.btn_check.pack(side="left")

        self.btn_favorite = ctk.CTkButton(
            self.frame_search, text="⭐ Guardar", width=90,
            fg_color="gold", hover_color="orange", text_color="black",
            command=self.save_current_as_favorite, state="disabled"
        )
        self.btn_favorite.pack(side="left", padx=(5, 0))

        self.label_status = ctk.CTkLabel(self.frame_top, text="Estado: Iniciando...", text_color="gray")
        self.label_status.pack(pady=2)

        self.text_results = ctk.CTkTextbox(self, height=300)
        self.text_results.pack(pady=10, padx=10, fill="both", expand=True)

        # Sección Favoritos
        self.frame_favs = ctk.CTkFrame(self)
        self.frame_favs.pack(pady=(0, 10), padx=10, fill="x")
        ctk.CTkLabel(self.frame_favs, text="📌 Paradas Favoritas:", font=("Arial", 12, "bold")).pack(anchor="w", padx=10,
                                                                                                    pady=(5, 0))

        self.fav_buttons_frame = ctk.CTkScrollableFrame(self.frame_favs, height=80, orientation="horizontal")
        self.fav_buttons_frame.pack(fill="x", padx=10, pady=5)

        self.refresh_favorites_ui()
        self.after(100, self.authenticate)

    def refresh_favorites_ui(self):
        """Regenera botones de favoritos desde FavoritesManager."""
        for widget in self.fav_buttons_frame.winfo_children():
            widget.destroy()

        favorites = self.fav_manager.get_all()
        if not favorites:
            ctk.CTkLabel(self.fav_buttons_frame, text="No hay favoritos.", text_color="gray").pack(pady=20)
            return

        for fav in favorites:
            btn = ctk.CTkButton(
                self.fav_buttons_frame,
                text=f"{fav['id']} - {fav['name']}",
                width=140, height=30,
                command=lambda sid=fav['id']: self.set_and_fetch(sid)
            )
            btn.pack(side="left", padx=5, pady=5)

    def set_and_fetch(self, stop_id):
        self.entry_stop.delete(0, "end")
        self.entry_stop.insert(0, stop_id)
        self.start_fetch()

    def save_current_as_favorite(self):
        if not self.current_stop_data: return
        d = self.current_stop_data
        success, msg = self.fav_manager.add_favorite(d["id"], d["name"], d.get("coords"))
        if success:
            self.refresh_favorites_ui()
        self.label_status.configure(text=msg, text_color="green" if success else "red")

    def authenticate(self):
        token, msg, success = self.client.authenticate()
        self.label_status.configure(text=msg, text_color="green" if success else "red")

    def start_fetch(self):
        stop_id = self.entry_stop.get().strip()
        if not stop_id:
            self.text_results.insert("end", "⚠️ Introduce un ID válido.\n")
            return
        if not self.client.token:
            self.text_results.insert("end", "⚠️ Esperando autenticación...\n")
            return

        self.btn_check.configure(state="disabled")
        self.btn_favorite.configure(state="disabled")
        self.label_status.configure(text="🔄 Buscando...", text_color="orange")
        self.text_results.delete("1.0", "end")

        thread = threading.Thread(target=self.fetch_arrivals, args=(stop_id,))
        thread.daemon = True
        thread.start()

    def fetch_arrivals(self, stop_id):
        data, error = self.client.fetch_arrivals(stop_id)
        if error:
            self.after(0, lambda: self.label_status.configure(text=error, text_color="red"))
        else:
            self.after(0, self.update_ui, data, stop_id)
        self.after(0, lambda: self.btn_check.configure(state="normal"))

    def update_ui(self, data, stop_id):
        self.text_results.delete("1.0", "end")
        self.current_stop_data = None

        if data.get("code") != "00":
            desc = data.get('description', 'Error desconocido')
            code = data.get('code', '?')
            self.text_results.insert("end", f"❌ Error Técnico (Code {code}):\n{desc}\n")
            self.label_status.configure(text="❌ Error en datos", text_color="red")
            return

        data_array = data.get("data", [])
        if not data_array:
            self.text_results.insert("end", "ℹ️ Sin estructura de datos.\n")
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
            self.btn_favorite.configure(state="normal")

            self.text_results.insert("end", f"📍 Parada: {name} (ID: {stop_id})\n")
            if coords:
                self.text_results.insert("end", f"🗺️ Coords: {coords[0]:.6f}, {coords[1]:.6f}\n")
            self.text_results.insert("end", "-" * 40 + "\n")

        if not arrivals:
            self.text_results.insert("end", "ℹ️ No hay estimaciones en tiempo real.\n")
            self.label_status.configure(text="✅ Sin buses próximos", text_color="green")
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

            self.text_results.insert("end", f"🚌 Línea {line:<4} | {dest:<20} | ⏱️ {time_str}\n")

        self.label_status.configure(text=f"✅ Actualizado: {datetime.now().strftime('%H:%M:%S')}", text_color="green")


if __name__ == "__main__":
    app = EMTApp()
    app.mainloop()