# src/api_client.py
import requests
import json
import os

CONFIG_FILE = "config.json"
LOGIN_URL = "https://openapi.emtmadrid.es/v1/mobilitylabs/user/login/"
ARRIVES_URL_TEMPLATE = "https://openapi.emtmadrid.es/v2/transport/busemtmad/stops/{stop_id}/arrives/"


class EMTClient:
    """Gestiona toda la comunicación con la API de EMT Madrid."""

    def __init__(self):
        self.token = None

    def load_credentials(self):
        """Carga credenciales desde config.json de forma segura."""
        if not os.path.exists(CONFIG_FILE):
            return None, None, "⚠️ No se encontró config.json"
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)
                email = str(config.get("email", "")).strip()
                password = str(config.get("password", "")).strip()
                if not email or not password:
                    return None, None, "⚠️ Credenciales vacías en config.json"
                return email, password, None
        except Exception as e:
            return None, None, f"❌ Error leyendo config: {e}"

    def authenticate(self):
        """Obtiene un token válido. Devuelve (token, mensaje_estado, es_exito)."""
        email, password, error_msg = self.load_credentials()
        if error_msg:
            return None, error_msg, False

        try:
            headers = {"email": email, "password": password}
            response = requests.get(LOGIN_URL, headers=headers, timeout=10)
            data = response.json()

            code = data.get("code")
            if code in ["00", "01", "02"]:
                if data.get("data") and len(data["data"]) > 0:
                    new_token = data["data"][0].get("accessToken")
                    if new_token:
                        self.token = new_token
                        msg = "✅ Conectado a EMT API"
                        if code == "01": msg = "✅ Sesión Extendida"
                        if code == "02": msg = "✅ Token Cacheado"
                        return self.token, msg, True

            desc = data.get('description', 'Error desconocido')
            return None, f"❌ Login fallido: {desc}", False

        except Exception as e:
            return None, f"❌ Error de red: {e}", False

    def fetch_arrivals(self, stop_id):
        """Consulta llegadas en tiempo real. Devuelve (datos_json, mensaje_error)."""
        if not self.token:
            return None, "⚠️ No hay token válido"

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
            return data, None

        except Exception as e:
            return None, f"❌ Error al consultar: {e}"