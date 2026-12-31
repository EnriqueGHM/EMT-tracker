import requests
import json
import os
import re
import csv
import io
import sqlite3
import zipfile
from datetime import datetime, timedelta

CONFIG_FILE = "config.json"
GTFS_CACHE_DIR = "cache/gtfs"
GTFS_CACHE_META = os.path.join(GTFS_CACHE_DIR, "meta.json")
GTFS_CACHE_ZIP = os.path.join(GTFS_CACHE_DIR, "gtfs.zip")
GTFS_CACHE_DB = os.path.join(GTFS_CACHE_DIR, "gtfs.db")
GTFS_CACHE_TTL_DAYS = 7

# === EMT OFFICIAL ENDPOINTS ===
LOGIN_URL = "https://openapi.emtmadrid.es/v1/mobilitylabs/user/login/"
ARRIVES_URL_TEMPLATE = "https://openapi.emtmadrid.es/v2/transport/busemtmad/stops/{stop_id}/arrives/"
VEHICLES_URL_TEMPLATE = "https://openapi.emtmadrid.es/v2/transport/busemtmad/lines/{line_id}/vehicles/"

# === CRTM WIDGETS API ===
CRTM_WIDGETS_BASE = "https://www.crtm.es/widgets/api/"
CRTM_LINE_WEB_BASE = "https://www.crtm.es/"

# === CRTM GTFS (ArcGIS Online, descarga directa correcta) ===
CRTM_GTFS_ITEM_ID = "885399f83408473c8d815e40c5e702b7"
CRTM_GTFS_URL = f"https://www.arcgis.com/sharing/rest/content/items/{CRTM_GTFS_ITEM_ID}/data"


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

    _FLAG_PATTERN = re.compile(r'_\d{2}:\d{2}:\d{2}_\d_([a-zA-Z\.]+)__')
    _ISSUE_PATTERN = re.compile(r'_\d{2}:\d{2}:\d{2}_\d_([a-zA-Z\.]+)__(\d+)_')

    _REAL_FLAGS = {'r.', 'rnl', 'R.'}
    _ESTIMATED_FLAGS = {'e.', 'u.', 'E.', 'U.'}
    _THEORETICAL_FLAG = '-'

    _previous_arrivals = {}
    _MAX_HISTORY_AGE = timedelta(minutes=5)
    _MIN_POLL_INTERVAL_SECONDS = 30

    def __init__(self):
        self._cleanup_old_history()

    def _cleanup_old_history(self):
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

    @staticmethod
    def line_schedule_url(cod_line):
        if not cod_line:
            return None
        return f"{CRTM_LINE_WEB_BASE}{cod_line}/"

    @classmethod
    def _parse_cod_issue(cls, cod_issue):
        if not cod_issue or not isinstance(cod_issue, str):
            return (cls._THEORETICAL_FLAG, "")
        m = cls._ISSUE_PATTERN.search(cod_issue)
        if m:
            return (m.group(1), m.group(2))
        m2 = cls._FLAG_PATTERN.search(cod_issue)
        return (m2.group(1) if m2 else cls._THEORETICAL_FLAG, "")

    @classmethod
    def _is_real_time(cls, flag):
        return flag in cls._REAL_FLAGS

    @classmethod
    def _is_estimated(cls, flag):
        return flag in cls._ESTIMATED_FLAGS

    def _detect_frozen(self, stop_code, current_arrivals):
        frozen_issues = set()
        previous = self._previous_arrivals.get(stop_code, {})

        if previous:
            last_poll_time = max(entry['timestamp'] for entry in previous.values())
            seconds_since_last = (datetime.now() - last_poll_time).total_seconds()
            if seconds_since_last < self._MIN_POLL_INTERVAL_SECONDS:
                now = datetime.now()
                self._previous_arrivals[stop_code] = {
                    arr.get('codIssue', ''): {
                        'time': arr.get('time', ''),
                        'timestamp': now
                    }
                    for arr in current_arrivals if arr.get('codIssue')
                }
                return frozen_issues

        for arr in current_arrivals:
            cod_issue = arr.get('codIssue', '')
            if not cod_issue:
                continue
            current_time = arr.get('time', '')
            if cod_issue in previous and current_time == previous[cod_issue]['time']:
                frozen_issues.add(cod_issue)

        now = datetime.now()
        self._previous_arrivals[stop_code] = {
            arr.get('codIssue', ''): {
                'time': arr.get('time', ''),
                'timestamp': now
            }
            for arr in current_arrivals if arr.get('codIssue')
        }
        return frozen_issues

    def _mark_ghost_buses(self, stop_code, arrivals, actual_date_str):
        if not actual_date_str:
            return arrivals
        try:
            actual_date = datetime.fromisoformat(actual_date_str)
        except (ValueError, TypeError):
            return arrivals

        frozen_issues = self._detect_frozen(stop_code, arrivals)

        for arr in arrivals:
            time_str = arr.get('time', '')
            try:
                arrival_time = datetime.fromisoformat(time_str)
                minutes_remaining = (arrival_time - actual_date).total_seconds() / 60
            except (ValueError, TypeError):
                minutes_remaining = 999999

            cod_issue = arr.get('codIssue', '')
            flag, expedition = self._parse_cod_issue(cod_issue)
            is_frozen = cod_issue in frozen_issues
            is_stale = minutes_remaining < -2

            arr['_minutes_remaining'] = minutes_remaining
            arr['_flag'] = flag
            arr['_expedition'] = expedition
            arr['_is_frozen'] = is_frozen
            arr['_is_stale'] = is_stale
            arr['_is_ghost'] = False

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
            params = {"codStop": stop_code, "type": 1, "orderBy": 2, "stopTimesByIti": 3}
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
        stop_info = stop_times.get("stop", {})
        times_raw = self._as_list(stop_times.get("times", {}).get("Time"))
        lines_status_raw = self._as_list(stop_times.get("linesStatus", {}).get("LineStatus"))
        actual_date_str = stop_times.get("actualDate", "")

        sae_status = {}
        for ls in lines_status_raw:
            if isinstance(ls, dict):
                line_code = ls.get("line", {}).get("codLine", "")
                sae_status[line_code] = ls.get("SAEStatus", False)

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

        arrive_list = self._mark_ghost_buses(stop_code, arrive_list, actual_date_str)

        ui_arrivals = []
        for arr in arrive_list:
            minutes = arr.get('_minutes_remaining', 999999)
            flag = arr.get('_flag', '-')
            expedition = arr.get('_expedition', '')
            is_frozen = arr.get('_is_frozen', False)
            is_stale = arr.get('_is_stale', False)
            is_ghost = arr.get('_is_ghost', False)

            if is_stale:
                icon, label = "⚠️", "STALE"
            elif is_frozen:
                icon, label = "❄️", "CONG"
            elif is_ghost:
                icon, label = "👻", "TEÓRICO"
            elif self._is_real_time(flag):
                icon, label = "🛰️", "REAL"
            elif self._is_estimated(flag):
                icon, label = "📡", "EST"
            else:
                icon, label = "🕒", "HOR"

            if expedition:
                label = f"{label} #{expedition}"

            ui_arrivals.append({
                "line": arr["line"],
                "destination": arr["destination"],
                "estimateArrive": str(int(minutes * 60)) if minutes >= 0 else "0",
                "codLine": arr["codLine"],
                "codMode": arr["codMode"],
                "realtime": arr["realtime"],
                "flag": flag,
                "expedition": expedition,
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

    # ==========================================
    # GTFS CACHE (descarga + SQLite)
    # ==========================================
    def _load_gtfs_meta(self):
        if not os.path.exists(GTFS_CACHE_META):
            return None
        try:
            with open(GTFS_CACHE_META, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return None

    def _save_gtfs_meta(self, meta):
        os.makedirs(GTFS_CACHE_DIR, exist_ok=True)
        with open(GTFS_CACHE_META, 'w', encoding='utf-8') as f:
            json.dump(meta, f, indent=2)

    def is_gtfs_cache_valid(self):
        meta = self._load_gtfs_meta()
        if not meta or not os.path.exists(GTFS_CACHE_DB):
            return False
        try:
            downloaded_at = datetime.fromisoformat(meta.get('downloaded_at', ''))
        except (ValueError, TypeError):
            return False
        return (datetime.now() - downloaded_at).days < GTFS_CACHE_TTL_DAYS

    def _zip_member_text(self, z, name):
        if name not in z.namelist():
            return None
        return io.TextIOWrapper(z.open(name), encoding='utf-8-sig', newline='')

    @staticmethod
    def _clean_headsign(headsign):
        """Limpia el trip_headsign del GTFS: quita prefijos de operador (sdf, lv,
        vsvf...) y el número de línea que van delante del destino."""
        if not headsign:
            return ""
        h = headsign.strip()
        # Ejemplos: "627 MADRID (Moncloa)", "sdf 627 VILLANUEVA...", "lv 627 ...",
        # "vsvf 628 LAS ROZAS...". Quitamos el prefijo de letras y el número.
        h = re.sub(r'^(?:[a-z]{2,}\s+)?(?:\d+[A-Za-z]?\s+)?', '', h)
        return h.strip()

    def _build_db_from_zip(self, zip_path, progress_callback=None):
        """Indexa stops/trips/stop_times del zip en SQLite para consultas rápidas."""
        if progress_callback:
            progress_callback("🗂️ Indexando GTFS en SQLite (puede tardar)...")

        if os.path.exists(GTFS_CACHE_DB):
            os.remove(GTFS_CACHE_DB)

        conn = sqlite3.connect(GTFS_CACHE_DB)
        cur = conn.cursor()
        cur.execute("CREATE TABLE stops (stop_id TEXT PRIMARY KEY, stop_name TEXT)")
        cur.execute(
            "CREATE TABLE stop_times ("
            "stop_id TEXT, route_id TEXT, arrival_time TEXT, "
            "direction_id TEXT, headsign TEXT)"
        )
        cur.execute("CREATE INDEX idx_st ON stop_times (stop_id, route_id)")

        with zipfile.ZipFile(zip_path, 'r') as z:
            # stops.txt -> id -> nombre
            f = self._zip_member_text(z, 'stops.txt')
            if f is not None:
                batch = []
                for row in csv.DictReader(f):
                    sid = (row.get('stop_id') or '').strip()
                    nm = (row.get('stop_name') or '').strip()
                    if sid:
                        batch.append((sid, nm))
                        if len(batch) >= 50000:
                            cur.executemany("INSERT OR REPLACE INTO stops VALUES (?,?)", batch)
                            batch = []
                if batch:
                    cur.executemany("INSERT OR REPLACE INTO stops VALUES (?,?)", batch)
                f.close()

            # trips.txt -> trip_id -> (route_id, direction_id, headsign)
            trip_route = {}
            f = self._zip_member_text(z, 'trips.txt')
            if f is not None:
                for row in csv.DictReader(f):
                    trip_route[(row.get('trip_id') or '').strip()] = (
                        (row.get('route_id') or '').strip(),
                        (row.get('direction_id') or '').strip(),
                        (row.get('trip_headsign') or '').strip()
                    )
                f.close()

            # stop_times.txt -> filtramos por trip_id conocido
            f = self._zip_member_text(z, 'stop_times.txt')
            if f is not None:
                batch = []
                count = 0
                for row in csv.DictReader(f):
                    tid = (row.get('trip_id') or '').strip()
                    info = trip_route.get(tid)
                    if not info:
                        continue
                    route_id, direction_id, headsign = info
                    sid = (row.get('stop_id') or '').strip()
                    at = (row.get('arrival_time') or row.get('departure_time') or '').strip()
                    if sid and at:
                        batch.append((sid, route_id, at, direction_id, headsign))
                        count += 1
                        if len(batch) >= 50000:
                            cur.executemany(
                                "INSERT INTO stop_times VALUES (?,?,?,?,?)", batch
                            )
                            batch = []
                            if progress_callback and count % 250000 == 0:
                                progress_callback(f"🗂️ Indexados {count} registros...")
                if batch:
                    cur.executemany("INSERT INTO stop_times VALUES (?,?,?,?,?)", batch)
                f.close()

        conn.commit()
        conn.close()
        if progress_callback:
            progress_callback("✅ GTFS indexado correctamente")

    def download_gtfs(self, progress_callback=None):
        """Descarga el GTFS de interurbanos CRTM (o usa zip manual) y lo indexa."""
        if self.is_gtfs_cache_valid():
            if progress_callback:
                progress_callback("✅ Caché GTFS válida")
            return True, None

        os.makedirs(GTFS_CACHE_DIR, exist_ok=True)

        # Fallback: ZIP colocado manualmente
        if os.path.exists(GTFS_CACHE_ZIP) and zipfile.is_zipfile(GTFS_CACHE_ZIP):
            try:
                self._build_db_from_zip(GTFS_CACHE_ZIP, progress_callback)
                self._save_gtfs_meta({'downloaded_at': datetime.now().isoformat(), 'source': 'manual'})
                return True, None
            except Exception as e:
                return False, f"❌ Error indexando zip manual: {str(e)}"

        # Descarga
        if progress_callback:
            progress_callback("⬇️ Descargando GTFS (~74 MB)...")
        try:
            response = requests.get(CRTM_GTFS_URL, timeout=120, stream=True)
            if response.status_code != 200:
                return False, f"❌ Error HTTP {response.status_code} al descargar GTFS. " \
                              f"Si persiste, coloca el zip en '{GTFS_CACHE_ZIP}' manualmente."

            total = int(response.headers.get('content-length', 0))
            tmp_path = GTFS_CACHE_ZIP + ".tmp"
            downloaded = 0
            with open(tmp_path, 'wb') as fh:
                for chunk in response.iter_content(chunk_size=65536):
                    if chunk:
                        fh.write(chunk)
                        downloaded += len(chunk)
                        if progress_callback and total:
                            pct = int(100 * downloaded / total)
                            if pct % 10 == 0:
                                progress_callback(f"⬇️ Descargando GTFS... {pct}%")

            if not zipfile.is_zipfile(tmp_path):
                os.remove(tmp_path)
                return False, "❌ El archivo descargado no es un ZIP válido"

            os.replace(tmp_path, GTFS_CACHE_ZIP)
            self._build_db_from_zip(GTFS_CACHE_ZIP, progress_callback)
            self._save_gtfs_meta({
                'downloaded_at': datetime.now().isoformat(),
                'size_mb': round(os.path.getsize(GTFS_CACHE_ZIP) / (1024 * 1024), 2)
            })
            return True, None
        except requests.exceptions.ConnectionError:
            return False, "❌ Sin conexión para descargar GTFS"
        except Exception as e:
            return False, f"❌ Error descargando GTFS: {str(e)}"

    def get_stop_schedule(self, cod_line, stop_id, stop_name=None, progress_callback=None):
        """
        Horarios teóricos (GTFS) para una línea y parada.
        Devuelve lista: [{'time','direction','headsign'}, ...]
        """
        ok, error = self.download_gtfs(progress_callback)
        if not ok:
            return None, error

        candidates = []
        if stop_id:
            candidates.append(stop_id)
            if '_' in stop_id:
                candidates.append(stop_id.split('_', 1)[1])
            else:
                candidates.append(stop_id)

        conn = sqlite3.connect(GTFS_CACHE_DB)
        cur = conn.cursor()

        def rows_for(sid):
            cur.execute(
                "SELECT arrival_time, direction_id, headsign FROM stop_times "
                "WHERE stop_id=? AND route_id=? ORDER BY arrival_time",
                (sid, cod_line)
            )
            return cur.fetchall()

        data = []
        for sid in candidates:
            data = rows_for(sid)
            if data:
                break

        if not data and stop_name:
            cur.execute("SELECT stop_id FROM stops WHERE stop_name=? LIMIT 1", (stop_name,))
            row = cur.fetchone()
            if row:
                data = rows_for(row[0])

        conn.close()

        if not data:
            return None, f"ℹ️ Sin horarios GTFS para línea {cod_line} en parada {stop_id}"

        result = []
        for at, direction_id, headsign in data:
            result.append({
                'time': at,
                'direction': 'Ida' if str(direction_id) == '0' else 'Vuelta',
                'headsign': self._clean_headsign(headsign)
            })
        return result, None


class CRTMNewsClient:
    """Gestiona noticias (Mock data por ahora)."""
    OFFICIAL_LINKS = {
        "General": "https://www.crtm.es/tu-transporte-publico.aspx",
        "EMT": "https://www.emtmadrid.es/Home/El-autobus/Estado-de-la-red.aspx",
        "Metro": "https://www.metromadrid.es/es/viaja_en_metro/estado_de_la_red/index.html",
        "Cercanías": "https://www.renfe.com/es/es/cercanias/cercanias-madrid/estado-servicio.html"
    }

    def fetch_news(self, category="Todas"):
        mock_news = [
            {"title": "Estado de la red de Metro", "date": "Hoy", "summary": "Consulta incidencias y estado.", "category": "Metro", "url": self.OFFICIAL_LINKS["Metro"]},
            {"title": "Información EMT Madrid", "date": "Hoy", "summary": "Desvíos y estado del tráfico.", "category": "EMT", "url": self.OFFICIAL_LINKS["EMT"]},
            {"title": "Abono Transporte 2026", "date": "2026-01-01", "summary": "Info sobre precios y descuentos.", "category": "General", "url": self.OFFICIAL_LINKS["General"]},
            {"title": "Avisos Cercanías Renfe", "date": "Hoy", "summary": "Retrasos y mantenimiento.", "category": "Cercanías", "url": self.OFFICIAL_LINKS["Cercanías"]}
        ]
        if category != "Todas":
            return [n for n in mock_news if n["category"] == category], None
        return mock_news, None