"""Cliente de la API oficial de EMT Madrid."""
import json
import os
import requests

CONFIG_FILE = "config.json"
LOGIN_URL = "https://openapi.emtmadrid.es/v1/mobilitylabs/user/login/"
ARRIVES_URL_TEMPLATE = "https://openapi.emtmadrid.es/v2/transport/busemtmad/stops/{stop_id}/arrives/"
VEHICLES_URL_TEMPLATE = "https://openapi.emtmadrid.es/v2/transport/busemtmad/lines/{line_id}/vehicles/"


class EMTClient:
    def __init__(self):
        self.token = None

    def load_credentials(self):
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
                        if code == "01":
                            msg = "✅ Sesión Extendida"
                        if code == "02":
                            msg = "✅ Token Cacheado"
                        return self.token, msg, True
            desc = data.get('description', 'Error desconocido')
            return None, f"❌ Login fallido: {desc}", False
        except requests.exceptions.ConnectionError:
            return None, "❌ Sin conexión a internet", False
        except Exception as e:
            return None, f"❌ Error de red: {str(e)[:80]}", False

    def _ensure_token(self):
        """Reautenticación silenciosa si el token caducó."""
        if self.token:
            return True
        _, msg, ok = self.authenticate()
        return ok

    def fetch_arrivals(self, stop_id):
        if not self._ensure_token():
            return None, "⚠️ Sin token EMT (revisa credenciales)"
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
            if 'application/json' not in response.headers.get('Content-Type', ''):
                # Token probablemente caducado: reintenta una vez
                self.token = None
                if self._ensure_token():
                    headers = {"accessToken": self.token, "Content-Type": "application/json"}
                    response = requests.post(url, headers=headers, json=payload, timeout=10)
                    if 'application/json' in response.headers.get('Content-Type', ''):
                        return response.json(), None
                return None, "❌ Token EMT caducado (reautenticando falló)"
            return response.json(), None
        except requests.exceptions.ConnectionError:
            return None, "❌ Sin conexión a internet"
        except requests.exceptions.Timeout:
            return None, "❌ Timeout consultando EMT"
        except Exception as e:
            return None, f"❌ Error consultando llegadas: {str(e)[:80]}"

    def fetch_vehicles(self, line_id):
        if not self._ensure_token():
            return None, "⚠️ Sin token EMT"
        try:
            if len(str(line_id)) > 4 or not str(line_id).isdigit():
                return None, "⚠️ 'Ver Vehículos' requiere ID de LÍNEA (ej: 27)"
            url = VEHICLES_URL_TEMPLATE.format(line_id=line_id)
            headers = {"accessToken": self.token, "Content-Type": "application/json"}
            response = requests.get(url, headers=headers, timeout=10)
            if 'application/json' not in response.headers.get('Content-Type', ''):
                return None, "❌ La API devolvió HTML (línea inválida o token caducado)"
            data = response.json()
            if data.get("code") != "00":
                return None, f"❌ Error EMT Vehicles: {data.get('description', 'Unknown')}"
            return data.get("data", []), None
        except requests.exceptions.ConnectionError:
            return None, "❌ Sin conexión a internet"
        except Exception as e:
            return None, f"❌ Error consultando vehículos: {str(e)[:80]}"
