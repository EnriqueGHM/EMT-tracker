import customtkinter as ctk
import requests
import json
import threading
import os
from datetime import datetime

# --- CONFIGURACIÓN GLOBAL ---
CONFIG_FILE = "config.json"
LOGIN_URL = "https://openapi.emtmadrid.es/v1/mobilitylabs/user/login/"
ARRIVES_URL_TEMPLATE = "https://openapi.emtmadrid.es/v2/transport/busemtmad/stops/{stop_id}/arrives/"


def load_credentials():
    """Carga email y contraseña desde config.json de forma segura."""
    if not os.path.exists(CONFIG_FILE):
        return None, None, "⚠️ No se encontró config.json"
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            config = json.load(f)
            # .strip() elimina espacios accidentales al copiar/pegar
            return config.get("email", "").strip(), config.get("password", "").strip(), None
    except Exception as e:
        return None, None, f"❌ Error leyendo config: {e}"


class EMTApp(ctk.CTk):
    """Aplicación principal para consultar llegadas de EMT Madrid en tiempo real."""

    def __init__(self):
        super().__init__()
        self.title("EMT Madrid Live Tracker")
        self.geometry("600x500")
        self.token = None  # Almacena el token de sesión tras autenticarse

        # Configuración visual del tema
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        # --- Construcción de la Interfaz Gráfica ---
        self.frame_top = ctk.CTkFrame(self)
        self.frame_top.pack(pady=10, padx=10, fill="x")

        ctk.CTkLabel(self.frame_top, text="🚌 EMT Madrid Live Tracker", font=("Arial", 16, "bold")).pack(pady=5)

        self.entry_stop = ctk.CTkEntry(self.frame_top, placeholder_text="ID Parada (ej. 72, 1000)")
        self.entry_stop.pack(pady=5, padx=10, fill="x")

        self.btn_check = ctk.CTkButton(self.frame_top, text="Consultar Llegadas", command=self.start_fetch)
        self.btn_check.pack(pady=5, padx=10)

        self.label_status = ctk.CTkLabel(self.frame_top, text="Estado: Iniciando...", text_color="gray")
        self.label_status.pack(pady=2)

        self.text_results = ctk.CTkTextbox(self, height=350)
        self.text_results.pack(pady=10, padx=10, fill="both", expand=True)

        # Iniciar autenticación automáticamente al abrir la app
        self.after(100, self.authenticate)

    def authenticate(self):
        """Obtiene un token válido de la API usando las credenciales del config."""
        email, password, error_msg = load_credentials()
        if error_msg:
            self.label_status.configure(text=error_msg, text_color="red")
            return

        if not email or not password:
            self.label_status.configure(text="⚠️ Credenciales vacías", text_color="red")
            return

        self.label_status.configure(text="🔑 Autenticando...", text_color="orange")

        try:
            headers = {"email": email, "password": password}
            response = requests.get(LOGIN_URL, headers=headers, timeout=10)
            data = response.json()

            code = data.get("code")
            # La API devuelve 00 (nuevo), 01 (extendido) o 02 (cacheado) como éxito
            if code in ["00", "01", "02"]:
                if data.get("data") and len(data["data"]) > 0:
                    new_token = data["data"][0].get("accessToken")
                    if new_token:
                        self.token = new_token
                        msg = "✅ Conectado a EMT API"
                        if code == "01": msg = "✅ Sesión Extendida"
                        if code == "02": msg = "✅ Token Cacheado"
                        self.label_status.configure(text=msg, text_color="green")
                        return

            desc = data.get('description', 'Error desconocido')
            self.label_status.configure(text=f"❌ Login fallido: {desc}", text_color="red")

        except Exception as e:
            self.label_status.configure(text=f"❌ Error de red: {e}", text_color="red")

    def start_fetch(self):
        """Valida entrada y lanza la consulta en segundo plano para no congelar la UI."""
        stop_id = self.entry_stop.get().strip()
        if not stop_id:
            self.text_results.insert("end", "⚠️ Introduce un ID válido.\n")
            return

        if not self.token:
            self.text_results.insert("end", "⚠️ No hay token válido. Revisa tus credenciales.\n")
            return

        self.btn_check.configure(state="disabled")
        self.label_status.configure(text="🔄 Buscando...", text_color="orange")
        self.text_results.delete("1.0", "end")

        # Usamos threading para mantener la interfaz responsive durante la petición HTTP
        thread = threading.Thread(target=self.fetch_arrivals, args=(stop_id,))
        thread.daemon = True
        thread.start()

    def fetch_arrivals(self, stop_id):
        """Realiza la petición POST a la API de EMT para obtener llegadas en tiempo real."""
        try:
            url = ARRIVES_URL_TEMPLATE.format(stop_id=stop_id)
            headers = {"accessToken": self.token, "Content-Type": "application/json"}

            payload = {
                "cultureInfo": "EN",
                "Text_StopRequired_YN": "Y",
                "Text_EstimationsRequired_YN": "Y",
                "Text_IncidencesRequired_YN": "N",
                "DateTime_Referenced_Incidencies_YYYYMMDD": ""
            }

            response = requests.post(url, headers=headers, json=payload, timeout=10)
            data = response.json()

            # Actualizamos la UI desde el hilo principal usando after()
            self.after(0, self.update_ui, data, stop_id)

        except Exception as e:
            self.after(0, lambda: self.label_status.configure(text=f"❌ Error: {e}", text_color="red"))
        finally:
            self.after(0, lambda: self.btn_check.configure(state="normal"))

    def update_ui(self, data, stop_id):
        """Procesa la respuesta JSON y actualiza el cuadro de texto con los resultados."""
        self.text_results.delete("1.0", "end")

        # Manejo de errores técnicos devueltos por la API
        if data.get("code") != "00":
            error_desc = data.get('description', 'Error desconocido')
            error_code = data.get('code', '?')
            self.text_results.insert("end", f"❌ Error Técnico (Code {error_code}):\n{error_desc}\n\n")
            self.text_results.insert("end", "💡 Posibles causas:\n")
            self.text_results.insert("end", "   - El ID de la parada no existe.\n")
            self.text_results.insert("end", "   - No hay buses en tiempo real ahora.\n")
            self.label_status.configure(text="❌ Error en datos", text_color="red")
            return

        # Extracción segura de datos anidados
        data_array = data.get("data", [])
        if not data_array:
            self.text_results.insert("end", "ℹ️ La API no devolvió estructura de datos.\n")
            return

        first_item = data_array[0]
        arrivals = first_item.get("Arrive", [])
        stop_info = first_item.get("StopInfo", [])

        if stop_info:
            name = stop_info[0].get("stopName", "Desconocida")
            self.text_results.insert("end", f"📍 Parada: {name} (ID: {stop_id})\n")
            self.text_results.insert("end", "-" * 40 + "\n")

        if not arrivals:
            self.text_results.insert("end", "ℹ️ No hay estimaciones en tiempo real ahora mismo.\n")
            self.text_results.insert("end", "💡 Puede ser hora valle, fin de semana o parada sin panel.\n")
            self.label_status.configure(text="✅ Sin buses próximos", text_color="green")
            return

        # Formato legible de cada autobús llegando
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