import requests
import json
import os
import re
from datetime import datetime, timedelta

CONFIG_FILE = "config.json"

# === EMT OFFICIAL ENDPOINTS ===
LOGIN_URL = "https://openapi.emtmadrid.es/v1/mobilitylabs/user/login/"
ARRIVES_URL_TEMPLATE = "https://openapi.emtmadrid.es/v2/transport/busemtmad/stops/{stop_id}/arrives/"
VEHICLES_URL_TEMPLATE = "https://openapi.emtmadrid.es/v2/transport/busemtmad/lines/{line_id}/vehicles/"

# === CRTM WIDGETS API ===
CRTM_WIDGETS_BASE = "https://www.crtm.es/widgets/api/"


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
    Cliente para la API pública del widget CRTM con marcado de buses fantasma.
    Fuente: https://www.crtm.es/widgets/api/
    Estrategia: NO borra entradas teóricas, las marca claramente.
    """

    BASE_URL = CRTM_WIDGETS_BASE
    HEADERS = {
        "User-Agent": "MadridTransportTracker/4.0",
        "Accept": "application/json, text/html, */*",
        "Referer": "https://www.crtm.es/widgets/"
    }

    MODES = {
        "Metro": "4",
        "Cercanías": "5",
        "EMT": "6",
        "Interurbano": "8",
        "Urbano otros": "9",
        "Metro Ligero": "10"
    }

    # Regex para extraer flag de codIssue (soporta mayúsculas y variantes)
    _FLAG_PATTERN = re.compile(r'_\d{2}:\d{2}:\d{2}_\d_([a-zA-Z\.]+)__')

    _REAL_FLAGS = {'r.', 'rnl', 'R.'}
    _ESTIMATED_FLAGS = {'e.', 'u.', 'E.', 'U.'}
    _THEORETICAL_FLAG = '-'

    # Historial para Rule B (detección de congelación) - limitado a 5 min
    _previous_arrivals = {}
    _MAX_HISTORY_AGE = timedelta(minutes=5)

    def __init__(self):
        self._cleanup_old_history()

    def _cleanup_old_history(self):
        """Limpia entradas antiguas del historial para no acumular memoria."""
        now = datetime.now()
        to_delete = []
        for stop_code, arrivals in self._previous_arrivals.items():
            old_entries = {
                cod_issue: data for cod_issue, data in arrivals.items()
                if now - data['timestamp'] > self._MAX_HISTORY_AGE
            }
            for cod_issue in old_entries:
                del arrivals[cod_issue]
            if not arrivals:
                to_delete.append(stop_code)
        for stop_code in to_delete:
            del self._previous_arrivals[stop_code]

    def build_stop_code(self, mode_name, stop_number):
        mode_code = self.MODES.get(mode_name)
        if not mode_code:
            return None, f"⚠️ Modo '{mode_name}' no reconocido."
        return f"{mode_code}_{stop_number}", None

    @classmethod
    def _extract_flag(cls, cod_issue: str) -> str:
        """Extrae el flag de origen del codIssue."""
        if not cod_issue or not isinstance(cod_issue, str):
            return cls._THEORETICAL_FLAG
        match = cls._FLAG_PATTERN.search(cod_issue)
        if match:
            return match.group(1)
        return cls._THEORETICAL_FLAG

    @classmethod
    def _is_real_time(cls, flag: str) -> bool:
        return flag in cls._REAL_FLAGS

    @classmethod
    def _is_estimated(cls, flag: str) -> bool:
        return flag in cls._ESTIMATED_FLAGS

    def _detect_frozen(self, stop_code: str, current_arrivals: list) -> set:
        """
        Rule B: Detecta entradas congeladas comparando con el poll anterior.
        Devuelve set de codIssue congelados.
        """
        frozen_issues = set()
        previous = self._previous_arrivals.get(stop_code, {})

        for arr in current_arrivals:
            cod_issue = arr.get('codIssue', '')
            if not cod_issue:
                continue
            current_time = arr.get('time', '')
            if cod_issue in previous:
                prev_time = previous[cod_issue]['time']
                if current_time == prev_time:
                    frozen_issues.add(cod_issue)

        # Actualizar historial
        now = datetime.now()
        self._previous_arrivals[stop_code] = {
            arr.get('codIssue', ''): {
                'time': arr.get('time', ''),
                'timestamp': now
            }
            for arr in current_arrivals if arr.get('codIssue')
        }

        return frozen_issues

    def _mark_ghost_buses(self, stop_code: str, arrivals: list, actual_date_str: str) -> list:
        """
        Marca entradas fantasma SIN borrarlas.
        Rule A: si coexisten real y teórica en misma línea+dirección, marca la teórica.
        Rule B: marca congeladas. Rule C: marca stale (tiempo negativo).
        """
        if not actual_date_str:
            return arrivals

        try:
            actual_date = datetime.fromisoformat(actual_date_str)
        except (ValueError, TypeError):
            return arrivals

        # Rule B: detectar congelados
        frozen_issues = self._detect_frozen(stop_code, arrivals)

        # Paso 1: calcular minutos y flags básicos
        for arr in arrivals:
            time_str = arr.get('time', '')
            try:
                arrival_time = datetime.fromisoformat(time_str)
                minutes_remaining = (arrival_time - actual_date).total_seconds() / 60
            except (ValueError, TypeError):
                minutes_remaining = 999999

            cod_issue = arr.get('codIssue', '')
            flag = self._extract_flag(cod_issue)
            is_frozen = cod_issue in frozen_issues
            is_stale = minutes_remaining < -2

            arr['_minutes_remaining'] = minutes_remaining
            arr['_flag'] = flag
            arr['_is_frozen'] = is_frozen
            arr['_is_stale'] = is_stale
            arr['_is_ghost'] = False  # se determina en el paso 2

        # Paso 2: agrupar por línea+dirección (Rule A)
        # FIX: 'codLine' es un campo aplanado del dict, no está dentro de 'line'
        groups = {}
        for arr in arrivals:
            key = (arr.get('codLine', ''), arr.get('direction', 0))
            groups.setdefault(key, []).append(arr)

        for key, group in groups.items():
            has_real = any(self._is_real_time(a['_flag']) for a in group)
            if has_real:
                for arr in group:
                    if arr['_flag'] == self._THEORETICAL_FLAG:
                        arr['_is_ghost'] = True

        # Ordenar: reales -> estimados -> teóricas puras -> fantasmas
        def sort_key(a):
            if self._is_real_time(a['_flag']):
                return (0, a.get('_minutes_remaining', 999999))
            elif self._is_estimated(a['_flag']):
                return (1, a.get('_minutes_remaining', 999999))
            elif a.get('_is_ghost'):
                return (3, a.get('_minutes_remaining', 999999))
            else:
                return (2, a.get('_minutes_remaining', 999999))

        arrivals.sort(key=sort_key)
        return arrivals

    def fetch_arrivals(self, mode_name, stop_number):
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

            try:
                data = response.json()
            except ValueError:
                return None, f"❌ La API devolvió no-JSON. Código: {response.status_code}"

            if "error" in data:
                return None, f"❌ Error CRTM: {data.get('message', data.get('error'))}"

            stop_times = data.get("stopTimes", {})
            if not stop_times:
                return None, f"ℹ️ Sin datos de llegadas para {stop_code}"

            return self._normalize_response(stop_times, stop_code), None

        except requests.exceptions.ConnectionError:
            return None, "❌ Sin conexión a www.crtm.es"
        except Exception as e:
            return None, f"❌ Error CRTM: {str(e)}"

    def search_stops(self, query):
        try:
            url = f"{self.BASE_URL}GetStops.php"
            params = {"customSearch": query}
            response = requests.get(url, params=params, headers=self.HEADERS, timeout=15)

            try:
                data = response.json()
            except ValueError:
                return None, "❌ Respuesta no-JSON del CRTM"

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
        """Convierte la respuesta CRTM al formato de la UI EMT, marcando fantasmas."""
        stop_info = stop_times.get("stop", {})
        times_raw = self._as_list(stop_times.get("times", {}).get("Time"))
        lines_status_raw = self._as_list(stop_times.get("linesStatus", {}).get("LineStatus"))
        actual_date_str = stop_times.get("actualDate", "")

        # Mapear SAE status por línea
        sae_status = {}
        for ls in lines_status_raw:
            if isinstance(ls, dict):
                line_code = ls.get("line", {}).get("codLine", "")
                sae_status[line_code] = ls.get("SAEStatus", False)

        # Construir lista de llegadas con campos aplanados
        arrive_list = []
        for t in times_raw:
            if not isinstance(t, dict):
                continue
            line_info = t.get("line", {})
            if not isinstance(line_info, dict):
                line_info = {}
            cod_line = line_info.get("codLine", "")

            arrive_list.append({
                "line": line_info.get("shortDescription", "?"),
                "destination": t.get("destination", "Desconocido"),
                "time": t.get("time", ""),
                "codLine": cod_line,
                "codMode": line_info.get("codMode", ""),
                "direction": t.get("direction", 0),
                "codIssue": t.get("codIssue", ""),
                "codVehicle": t.get("codVehicle", ""),
                "realtime": sae_status.get(cod_line, False),
                "sae_active": sae_status.get(cod_line, False)
            })

        # Aplicar marcado de buses fantasma (Rules A + B + C) - SIN BORRAR
        arrive_list = self._mark_ghost_buses(stop_code, arrive_list, actual_date_str)

        # Formatear para UI
        ui_arrivals = []
        for arr in arrive_list:
            minutes = arr.get('_minutes_remaining', 999999)
            flag = arr.get('_flag', '-')
            is_frozen = arr.get('_is_frozen', False)
            is_stale = arr.get('_is_stale', False)
            is_ghost = arr.get('_is_ghost', False)

            if is_stale:
                icon = "⚠️"
                label = "STALE"
            elif is_frozen:
                icon = "❄️"
                label = "CONG"
            elif is_ghost:
                icon = "👻"
                label = "TEÓRICO"
            elif self._is_real_time(flag):
                icon = "🛰️"
                label = "REAL"
            elif self._is_estimated(flag):
                icon = "📡"
                label = "EST"
            else:
                icon = "🕒"
                label = "HOR"

            ui_arrivals.append({
                "line": arr["line"],
                "destination": arr["destination"],
                "estimateArrive": str(int(minutes * 60)) if minutes >= 0 else "0",
                "codLine": arr["codLine"],
                "codMode": arr["codMode"],
                "realtime": arr["realtime"],
                "flag": flag,
                "icon": icon,
                "label": label,
                "minutes": minutes,
                "is_frozen": is_frozen,
                "is_stale": is_stale,
                "is_ghost": is_ghost
            })

        return {
            "code": "00",
            "data": [{
                "StopInfo": [{
                    "stopName": stop_info.get("name", "Desconocida"),
                    "codStop": stop_code,
                    "geometry": {"coordinates": None}
                }],
                "Arrive": ui_arrivals,
                "actualDate": actual_date_str,
                "sae_global": any(sae_status.values()) if sae_status else False
            }]
        }

    @staticmethod
    def _as_list(value):
        if value is None:
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return [value] if value else []
        return [value]


class CRTMNewsClient:
    """Gestiona extracción y clasificación de noticias e incidencias del CRTM."""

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
        try:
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