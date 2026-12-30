import requests
import json
import os
import csv
import webbrowser
from io import StringIO
from datetime import datetime

CONFIG_FILE = "config.json"

# === EMT OFFICIAL ENDPOINTS ===
LOGIN_URL = "https://openapi.emtmadrid.es/v1/mobilitylabs/user/login/"
ARRIVES_URL_TEMPLATE = "https://openapi.emtmadrid.es/v2/transport/busemtmad/stops/{stop_id}/arrives/"
VEHICLES_URL_TEMPLATE = "https://openapi.emtmadrid.es/v2/transport/busemtmad/lines/{line_id}/vehicles/"

# === CRTM WIDGETS API (Tiempos reales Metro/Cercanías/Interurbano) ===
CRTM_WIDGETS_BASE = "https://www.crtm.es/widgets/api/"

# === PAN (Punto de Acceso Nacional) ===
PAN_BASE_URL = "https://nap.transportes.gob.es/api/"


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
            if len(str(line_id)) > 4 or not str(line_id).isdigit():
                return None, "⚠️ 'Ver Vehículos' requiere un ID de LÍNEA (ej: 27), no un ID de parada."
            url = VEHICLES_URL_TEMPLATE.format(line_id=line_id)
            headers = {"accessToken": self.token, "Content-Type": "application/json"}
            response = requests.get(url, headers=headers, timeout=10)
            if 'application/json' not in response.headers.get('Content-Type', ''):
                return None, f"❌ La API devolvió HTML (posible token caducado o línea inválida). Código: {response.status_code}"
            data = response.json()
            if data.get("code") != "00":
                return None, f"❌ Error EMT Vehicles: {data.get('description', 'Unknown')}"
            vehicles = data.get("data", [])
            return vehicles, None
        except Exception as e:
            return None, f"❌ Error consultando vehículos: {e}"


class CRTMWidgetsClient:
    """
    Cliente para la API pública del widget CRTM.
    Fuente: https://www.crtm.es/widgets/api/
    Devuelve tiempos reales para Metro, Cercanías, EMT, Interurbano y Metro Ligero.
    """

    BASE_URL = CRTM_WIDGETS_BASE
    HEADERS = {
        "User-Agent": "MadridTransportTracker/4.0",
        "Accept": "application/json, text/html, */*",
        "Referer": "https://www.crtm.es/widgets/"
    }

    # Mapeo de modos de transporte
    MODES = {
        "Metro": "4",
        "Cercanías": "5",
        "EMT": "6",
        "Interurbano": "8",
        "Urbano otros": "9",
        "Metro Ligero": "10"
    }

    def build_stop_code(self, mode_name, stop_number):
        """Construye el código CRTM: MODE_NUMBER (ej: '4_276')."""
        mode_code = self.MODES.get(mode_name)
        if not mode_code:
            return None, f"⚠️ Modo '{mode_name}' no reconocido."
        return f"{mode_code}_{stop_number}", None

    def fetch_arrivals(self, mode_name, stop_number):
        """
        Obtiene llegadas en tiempo real para una parada CRTM.
        Devuelve estructura compatible con la UI de EMT.
        """
        stop_code, error = self.build_stop_code(mode_name, stop_number)
        if error:
            return None, error

        try:
            url = f"{self.BASE_URL}GetStopsTimes.php"
            params = {
                "codStop": stop_code,
                "type": 1,
                "orderBy": 2,
                "stopTimesByIti": 3
            }
            response = requests.get(url, params=params, headers=self.HEADERS, timeout=15)

            # La API devuelve text/html pero el contenido es JSON
            try:
                data = response.json()
            except ValueError:
                return None, f"❌ La API devolvió no-JSON. Código: {response.status_code}"

            # Verificar error (HTTP 200 con body de error)
            if "error" in data:
                return None, f"❌ Error CRTM: {data.get('message', data.get('error'))}"

            stop_times = data.get("stopTimes", {})
            if not stop_times:
                return None, f"ℹ️ Sin datos de llegadas para {stop_code}"

            # Convertir a formato compatible con la UI EMT
            return self._normalize_response(stop_times, stop_code), None

        except requests.exceptions.ConnectionError:
            return None, "❌ Sin conexión a www.crtm.es"
        except Exception as e:
            return None, f"❌ Error CRTM: {str(e)}"

    def search_stops(self, query):
        """
        Busca paradas por nombre/dirección/código postal.
        Devuelve lista de paradas encontradas.
        """
        try:
            url = f"{self.BASE_URL}GetStops.php"
            params = {"customSearch": query}
            response = requests.get(url, params=params, headers=self.HEADERS, timeout=15)

            try:
                data = response.json()
            except ValueError:
                return None, f"❌ Respuesta no-JSON del CRTM"

            if "error" in data:
                return None, f"❌ Error búsqueda: {data.get('message', data.get('error'))}"

            stops_raw = self._as_list(data.get("stops", {}).get("Stop"))
            results = []
            for s in stops_raw:
                if not isinstance(s, dict):
                    continue
                results.append({
                    "codStop": s.get("codStop", ""),
                    "name": s.get("name", "Desconocida"),
                    "address": s.get("address", ""),
                    "mode": s.get("codMode", ""),
                    "coords": s.get("coordinates", {})
                })

            return results, None

        except Exception as e:
            return None, f"❌ Error buscando paradas: {str(e)}"

    def _normalize_response(self, stop_times, stop_code):
        """
        Convierte la respuesta CRTM al formato de la UI EMT.
        """
        stop_info = stop_times.get("stop", {})
        times_raw = self._as_list(stop_times.get("times", {}).get("Time"))
        lines_status_raw = self._as_list(stop_times.get("linesStatus", {}).get("LineStatus"))

        # Mapear SAE status por línea
        sae_status = {}
        for ls in lines_status_raw:
            if isinstance(ls, dict):
                line_code = ls.get("line", {}).get("codLine", "")
                sae_status[line_code] = ls.get("SAEStatus", False)

        # Construir lista de llegadas compatible con EMT
        arrive_list = []
        for t in times_raw:
            if not isinstance(t, dict):
                continue
            line_info = t.get("line", {})
            arrival_time = t.get("time", "")

            # Calcular segundos hasta la llegada
            try:
                arrival_dt = datetime.fromisoformat(arrival_time)
                now = datetime.now(arrival_dt.tzinfo)
                seconds = int((arrival_dt - now).total_seconds())
                if seconds < 0:
                    seconds = 0
            except (ValueError, TypeError):
                seconds = 999999

            arrive_list.append({
                "line": line_info.get("shortDescription", "?"),
                "destination": t.get("destination", "Desconocido"),
                "estimateArrive": str(seconds),
                "codLine": line_info.get("codLine", ""),
                "codMode": line_info.get("codMode", ""),
                "realtime": sae_status.get(line_info.get("codLine", ""), False)
            })

        return {
            "code": "00",
            "data": [{
                "StopInfo": [{
                    "stopName": stop_info.get("name", "Desconocida"),
                    "codStop": stop_code,
                    "geometry": {"coordinates": None}
                }],
                "Arrive": arrive_list,
                "actualDate": stop_times.get("actualDate", "")
            }]
        }

    @staticmethod
    def _as_list(value):
        """
        Normaliza colecciones CRTM: {} -> [], dict -> [dict], list -> list.
        La API serializa colecciones de 1 elemento como objeto, no como array.
        """
        if value is None:
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return [value] if value else []
        return [value]


class PANClient:
    """
    Cliente para el Punto de Acceso Nacional de Transportes (PAN).
    Fuente: https://nap.transportes.gob.es/
    Proporciona feeds GTFS estáticos y GTFS-RT (tiempo real) oficiales.
    """

    BASE_URL = PAN_BASE_URL
    HEADERS = {
        "User-Agent": "MadridTransportTracker/4.0",
        "Accept": "application/json"
    }

    # IDs de conjuntos de datos para Madrid (necesitan verificación)
    MADRID_FEEDS = {
        "Metro Madrid": 1134,
        "EMT Madrid": 1135,
        "CRTM Interurbanos": 1628  # Necesita verificación
    }

    def __init__(self):
        self.api_key = self._load_api_key()

    def _load_api_key(self):
        """Carga la API Key del PAN desde config.json."""
        if not os.path.exists(CONFIG_FILE):
            return None
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)
                return config.get("PAN-apikey", "")
        except Exception:
            return None

    def set_api_key(self, api_key):
        """Permite establecer la API Key dinámicamente."""
        self.api_key = api_key

    def _get_headers(self):
        """Devuelve headers con API Key."""
        headers = self.HEADERS.copy()
        if self.api_key:
            headers["ApiKey"] = self.api_key
        return headers

    def list_datasets(self, region="Madrid", limit=10):
        """
        Lista conjuntos de datos disponibles en el PAN.
        """
        if not self.api_key:
            return None, "⚠️ No hay API Key del PAN configurada en config.json"

        try:
            url = f"{self.BASE_URL}ConjuntoDato/List"
            params = {"region": region, "limit": limit}
            response = requests.get(url, params=params, headers=self._get_headers(), timeout=15)

            if response.status_code == 401:
                return None, "❌ API Key inválida o no autorizada"
            if response.status_code != 200:
                return None, f"❌ Error HTTP {response.status_code} en PAN"

            data = response.json()
            return data, None

        except requests.exceptions.ConnectionError:
            return None, "❌ Sin conexión a nap.transportes.gob.es"
        except Exception as e:
            return None, f"❌ Error en PAN: {str(e)}"

    def get_dataset_detail(self, dataset_id):
        """
        Obtiene detalles de un conjunto de datos específico.
        """
        if not self.api_key:
            return None, "⚠️ No hay API Key del PAN configurada"

        try:
            url = f"{self.BASE_URL}ConjuntoDato/{dataset_id}"
            response = requests.get(url, headers=self._get_headers(), timeout=15)

            if response.status_code == 401:
                return None, "❌ API Key inválida"
            if response.status_code != 200:
                return None, f"❌ Error HTTP {response.status_code}"

            data = response.json()
            return data, None

        except Exception as e:
            return None, f"❌ Error obteniendo dataset: {str(e)}"

    def download_gtfs(self, dataset_id):
        """
        Descarga el fichero GTFS estático de un conjunto de datos.
        Devuelve el contenido del archivo (normalmente un ZIP).
        """
        if not self.api_key:
            return None, "⚠️ No hay API Key del PAN configurada"

        try:
            url = f"{self.BASE_URL}Fichero/download/{dataset_id}"
            response = requests.get(url, headers=self._get_headers(), timeout=30)

            if response.status_code == 401:
                return None, "❌ API Key inválida"
            if response.status_code != 200:
                return None, f"❌ Error HTTP {response.status_code}"

            # Verificar que sea un ZIP
            content_type = response.headers.get('Content-Type', '')
            if 'application/zip' not in content_type and 'application/octet-stream' not in content_type:
                return None, f"❌ Respuesta no es un ZIP (Content-Type: {content_type})"

            return response.content, None

        except Exception as e:
            return None, f"❌ Error descargando GTFS: {str(e)}"

    def get_gtfs_rt_feeds(self, dataset_id):
        """
        Obtiene los feeds GTFS-RT disponibles para un conjunto de datos.
        Devuelve URLs de VehiclePositions, TripUpdates y ServiceAlerts.
        """
        if not self.api_key:
            return None, "⚠️ No hay API Key del PAN configurada"

        try:
            # Primero obtener detalles del dataset
            detail, error = self.get_dataset_detail(dataset_id)
            if error:
                return None, error

            # Buscar feeds GTFS-RT en la respuesta
            feeds = {}
            if isinstance(detail, dict):
                # La estructura exacta depende de la respuesta del PAN
                # Esto es un placeholder - necesita ajuste según la respuesta real
                feeds = {
                    "vehicle_positions": detail.get("gtfs_rt_vehicle_positions_url", ""),
                    "trip_updates": detail.get("gtfs_rt_trip_updates_url", ""),
                    "service_alerts": detail.get("gtfs_rt_service_alerts_url", "")
                }

            return feeds, None

        except Exception as e:
            return None, f"❌ Error obteniendo feeds RT: {str(e)}"


class CRTMNewsClient:
    """Gestiona extracción y clasificación de noticias e incidencias del CRTM."""

    # Enlaces verificados a las secciones oficiales actuales
    OFFICIAL_LINKS = {
        "General": "https://www.crtm.es/tu-transporte-publico.aspx",
        "EMT": "https://www.emtmadrid.es/Home/El-autobus/Estado-de-la-red.aspx",
        "Metro": "https://www.metromadrid.es/es/viaja_en_metro/estado_de_la_red/index.html",
        "Cercanías": "https://www.renfe.com/es/es/cercanias/cercanias-madrid/estado-servicio.html"
    }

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
            # DATOS SIMULADOS con enlaces CORREGIDOS y funcionales
            mock_news = [
                {
                    "title": "Estado de la red de Metro en tiempo real",
                    "date": "Hoy",
                    "summary": "Consulta las incidencias, cortes y estado de todas las líneas de Metro de Madrid.",
                    "category": "Metro",
                    "url": self.OFFICIAL_LINKS["Metro"]
                },
                {
                    "title": "Información de servicio EMT Madrid",
                    "date": "Hoy",
                    "summary": "Desvíos, averías y estado del tráfico para la red de autobuses municipal.",
                    "category": "EMT",
                    "url": self.OFFICIAL_LINKS["EMT"]
                },
                {
                    "title": "Abono Transporte y tarifas 2026",
                    "date": "2026-01-01",
                    "summary": "Información oficial sobre precios, descuentos y abonos jóvenes del Consorcio.",
                    "category": "General",
                    "url": self.OFFICIAL_LINKS["General"]
                },
                {
                    "title": "Avisos de servicio Cercanías Renfe",
                    "date": "Hoy",
                    "summary": "Retrasos, supresiones y mantenimiento en las líneas C-1 a C-10.",
                    "category": "Cercanías",
                    "url": self.OFFICIAL_LINKS["Cercanías"]
                }
            ]

            if category != "Todas":
                filtered = [n for n in mock_news if n["category"] == category]
            else:
                filtered = mock_news

            return filtered, None

        except Exception as e:
            return None, f"❌ Error extrayendo noticias: {str(e)}"