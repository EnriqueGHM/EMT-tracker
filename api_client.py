import requests
import json
import os
import csv
from io import StringIO

CONFIG_FILE = "config.json"

# === EMT OFFICIAL ENDPOINTS ===
LOGIN_URL = "https://openapi.emtmadrid.es/v1/mobilitylabs/user/login/"
ARRIVES_URL_TEMPLATE = "https://openapi.emtmadrid.es/v2/transport/busemtmad/stops/{stop_id}/arrives/"
VEHICLES_URL_TEMPLATE = "https://openapi.emtmadrid.es/v2/transport/busemtmad/lines/{line_id}/vehicles/"

# === CRTM OPEN DATA PORTAL (CKAN) ===
CRTM_CKAN_API = "https://datos.crtm.es/api/3/action"


class EMTClient:
    """Gestiona toda la comunicación con la API oficial de EMT Madrid."""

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
                        if code == "01": msg = "✅ Sesión Extendida"
                        if code == "02": msg = "✅ Token Cacheado"
                        return self.token, msg, True
            desc = data.get('description', 'Error desconocido')
            return None, f"❌ Login fallido: {desc}", False
        except Exception as e:
            return None, f"❌ Error de red: {e}", False

    def fetch_arrivals(self, stop_id):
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
            # Validar que sea JSON antes de parsear
            if 'application/json' not in response.headers.get('Content-Type', ''):
                return None, f"❌ La API devolvió HTML (posible token caducado). Código: {response.status_code}"

            data = response.json()
            return data, None
        except Exception as e:
            return None, f"❌ Error al consultar llegadas: {e}"

    def fetch_vehicles(self, line_id):
        """Obtiene posición GPS en tiempo real de vehículos de una línea EMT."""
        if not self.token:
            return None, "⚠️ No hay token válido"
        try:
            url = VEHICLES_URL_TEMPLATE.format(line_id=line_id)
            headers = {"accessToken": self.token, "Content-Type": "application/json"}
            response = requests.get(url, headers=headers, timeout=10)

            # Validar contenido JSON
            if 'application/json' not in response.headers.get('Content-Type', ''):
                return None, f"❌ La API devolvió HTML (posible token caducado o línea inválida). Código: {response.status_code}"

            data = response.json()

            if data.get("code") != "00":
                return None, f"❌ Error EMT Vehicles: {data.get('description', 'Unknown')}"

            vehicles = data.get("data", [])
            return vehicles, None

        except Exception as e:
            return None, f"❌ Error consultando vehículos: {e}"


class CRTMOpenDataClient:
    """Cliente directo para datos.crtm.es (CKAN)."""

    HEADERS = {
        "User-Agent": "MadridTransportTracker/3.0",
        "Accept": "application/json"
    }

    def search_datasets(self, query, limit=5):
        """Busca datasets en tiempo real en el portal CRTM."""
        try:
            # Usamos package_search con q= para buscar en título y notas
            url = f"{CRTM_CKAN_API}/package_search?q={query}&rows={limit}"
            response = requests.get(url, headers=self.HEADERS, timeout=15)

            if response.status_code == 404:
                return None, "❌ Endpoint CKAN no encontrado (404). Posible cambio en la API oficial."
            if response.status_code != 200:
                return None, f"❌ Error HTTP {response.status_code} en búsqueda CRTM"

            data = response.json()
            results = data.get("result", {}).get("results", [])

            if not results:
                return [], f"ℹ️ No se encontraron datasets para '{query}'"

            clean_results = []
            for r in results:
                clean_results.append({
                    "title": r.get("title", "Sin título"),
                    "id": r.get("id", ""),
                    "notes": (r.get("notes", "")[:150] + "...") if r.get("notes") else "",
                    "modified": r.get("metadata_modified", "")[:10]
                })

            return clean_results, None

        except requests.exceptions.ConnectionError:
            return None, "❌ Sin conexión a datos.crtm.es"
        except Exception as e:
            return None, f"❌ Error buscando en CRTM: {str(e)}"


class CRTMNewsClient:
    """Gestiona extracción y clasificación de noticias e incidencias del CRTM."""

    KEYWORDS = {
        "EMT": ["emtmadrid", "autobús", "búho", "línea ", "parada"],
        "Metro": ["metro", "andén", "vagón", "línea 1", "línea 2", "línea 3", "línea 4",
                  "línea 5", "línea 6", "línea 7", "línea 8", "línea 9", "línea 10",
                  "línea 11", "línea 12", "metrosur", "metro ligero"],
        "Cercanías": ["cercanías", "renfe", "c-1", "c-2", "c-3", "c-4", "c-5", "c-7",
                      "c-8", "c-9", "c-10", "atocha", "chamartín"],
        "General": ["crtm", "abono", "tarifa", "transporte público", "consorcio"]
    }

    def fetch_news(self, category="Todas"):
        """Extrae noticias recientes y las clasifica por categoría."""
        try:
            # DATOS SIMULADOS - Reemplazar con scraping real/RSS cuando disponible
            mock_news = [
                {
                    "title": "Corte temporal en Línea 10 por obras",
                    "date": "2024-01-15",
                    "summary": "La Línea 10 de Metro permanecerá cortada entre Nuevos Ministerios y Cuzco...",
                    "category": "Metro",
                    "url": "https://www.crtm.es/noticia1"
                },
                {
                    "title": "Nuevo horario de autobuses nocturnos Búho",
                    "date": "2024-01-14",
                    "summary": "EMT amplía el servicio de líneas nocturnas los fines de semana...",
                    "category": "EMT",
                    "url": "https://www.crtm.es/noticia2"
                },
                {
                    "title": "Abono Transporte gratuito para menores de 26 años",
                    "date": "2024-01-13",
                    "summary": "El CRTM confirma la extensión de la gratuidad del abono joven...",
                    "category": "General",
                    "url": "https://www.crtm.es/noticia3"
                },
                {
                    "title": "Retrasos en Cercanías C-5 por incidencia técnica",
                    "date": "2024-01-12",
                    "summary": "Renfe informa de retrasos de hasta 20 minutos en la línea C-5...",
                    "category": "Cercanías",
                    "url": "https://www.crtm.es/noticia4"
                }
            ]

            if category != "Todas":
                filtered = [n for n in mock_news if n["category"] == category]
            else:
                filtered = mock_news

            return filtered, None

        except Exception as e:
            return None, f"❌ Error extrayendo noticias: {str(e)}"