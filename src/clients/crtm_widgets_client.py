"""Cliente API widget CRTM: tiempos reales + detección de buses fantasma."""
import re
from datetime import datetime, timedelta

from .http import get_json_with_retry

BASE_URL = "https://www.crtm.es/widgets/api/"
HEADERS = {
    "User-Agent": "MadridTransportTracker/4.0",
    "Accept": "application/json, text/html, */*",
    "Referer": "https://www.crtm.es/widgets/"
}
LINE_WEB_BASE = "https://www.crtm.es/"

MODES = {
    "Metro": "4", "Cercanías": "5", "EMT": "6",
    "Interurbano": "8", "Urbano otros": "9", "Metro Ligero": "10"
}

_FLAG_PATTERN = re.compile(r'_\d{2}:\d{2}:\d{2}_\d_([a-zA-Z\.\-]+)__')
_ISSUE_PATTERN = re.compile(r'_\d{2}:\d{2}:\d{2}_\d_([a-zA-Z\.\-]+)__(\d+)_')

REAL_FLAGS = {'r.', 'rnl', 'R.'}
ESTIMATED_FLAGS = {'e.', 'u.', 'E.', 'U.'}
THEORETICAL_FLAG = '-'

# Historial para Rule B (congelación)
_previous_arrivals = {}
_MAX_HISTORY_AGE = timedelta(minutes=5)
_MIN_POLL_INTERVAL_SECONDS = 30


def parse_cod_issue(cod_issue):
    """Devuelve (flag, expedition_id)."""
    if not cod_issue or not isinstance(cod_issue, str):
        return (THEORETICAL_FLAG, "")
    m = _ISSUE_PATTERN.search(cod_issue)
    if m:
        return (m.group(1), m.group(2))
    m2 = _FLAG_PATTERN.search(cod_issue)
    return (m2.group(1) if m2 else THEORETICAL_FLAG, "")


def is_real_time(flag):
    return flag in REAL_FLAGS


def is_estimated(flag):
    return flag in ESTIMATED_FLAGS


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value] if value else []
    return [value]


def mark_ghost_buses(stop_code, arrivals, actual_date_str):
    """Rule A (fantasma), B (congelado), C (stale). No borra nada."""
    if not actual_date_str:
        return arrivals
    try:
        actual_date = datetime.fromisoformat(actual_date_str)
    except (ValueError, TypeError):
        return arrivals

    # Rule B con umbral anti-falso-positivo
    frozen_issues = set()
    previous = _previous_arrivals.get(stop_code, {})
    skip_frozen_check = False
    if previous:
        last_poll = max(e['timestamp'] for e in previous.values())
        if (datetime.now() - last_poll).total_seconds() < _MIN_POLL_INTERVAL_SECONDS:
            skip_frozen_check = True
    if not skip_frozen_check:
        for arr in arrivals:
            ci = arr.get('codIssue', '')
            if ci and ci in previous and arr.get('time', '') == previous[ci]['time']:
                frozen_issues.add(ci)
    now = datetime.now()
    _previous_arrivals[stop_code] = {
        arr.get('codIssue', ''): {'time': arr.get('time', ''), 'timestamp': now}
        for arr in arrivals if arr.get('codIssue')
    }

    for arr in arrivals:
        try:
            arrival_time = datetime.fromisoformat(arr.get('time', ''))
            minutes_remaining = (arrival_time - actual_date).total_seconds() / 60
        except (ValueError, TypeError):
            minutes_remaining = 999999
        flag, expedition = parse_cod_issue(arr.get('codIssue', ''))
        arr['_minutes_remaining'] = minutes_remaining
        arr['_flag'] = flag
        arr['_expedition'] = expedition
        arr['_is_frozen'] = arr.get('codIssue', '') in frozen_issues
        arr['_is_stale'] = minutes_remaining < -2
        arr['_is_ghost'] = False

    groups = {}
    for arr in arrivals:
        key = (arr.get('codLine', ''), arr.get('direction', 0))
        groups.setdefault(key, []).append(arr)
    for key, group in groups.items():
        has_real = any(is_real_time(a['_flag']) for a in group)
        if has_real:
            for arr in group:
                if arr['_flag'] == THEORETICAL_FLAG:
                    arr['_is_ghost'] = True

    def sort_key(a):
        if is_real_time(a['_flag']):
            return (0, a.get('_minutes_remaining', 999999))
        if is_estimated(a['_flag']):
            return (1, a.get('_minutes_remaining', 999999))
        if a.get('_is_ghost'):
            return (3, a.get('_minutes_remaining', 999999))
        return (2, a.get('_minutes_remaining', 999999))

    arrivals.sort(key=sort_key)
    return arrivals


def normalize_response(stop_times, stop_code):
    stop_info = stop_times.get("stop", {})
    times_raw = _as_list(stop_times.get("times", {}).get("Time"))
    lines_status_raw = _as_list(stop_times.get("linesStatus", {}).get("LineStatus"))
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
            "realtime": sae_status.get(cod_line, False),
        })

    arrive_list = mark_ghost_buses(stop_code, arrive_list, actual_date_str)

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
        elif is_real_time(flag):
            icon, label = "🛰️", "REAL"
        elif is_estimated(flag):
            icon, label = "📡", "EST"
        else:
            icon, label = "🕒", "HOR"
        if expedition:
            label = f"{label} #{expedition}"

        ui_arrivals.append({
            "line": arr["line"],
            "destination": arr["destination"],
            "codLine": arr["codLine"],
            "direction": arr["direction"],
            "flag": flag,
            "expedition": expedition,
            "icon": icon,
            "label": label,
            "minutes": minutes,
            "is_frozen": is_frozen,
            "is_stale": is_stale,
            "is_ghost": is_ghost,
        })

    return {
        "code": "00",
        "data": [{
            "StopInfo": [{"stopName": stop_info.get("name", "Desconocida"),
                          "codStop": stop_code}],
            "Arrive": ui_arrivals,
            "actualDate": actual_date_str,
            "sae_global": any(sae_status.values()) if sae_status else False
        }]
    }


class CRTMWidgetsClient:
    MODES = MODES

    def fetch_arrivals(self, mode_name, stop_number):
        mode_code = MODES.get(mode_name)
        if not mode_code:
            return None, f"⚠️ Modo '{mode_name}' no reconocido."
        stop_code = f"{mode_code}_{stop_number}"
        cache_key = f"crtm_times:{stop_code}"
        url = f"{BASE_URL}GetStopsTimes.php"
        params = {"codStop": stop_code, "type": 1, "orderBy": 2, "stopTimesByIti": 3}
        data, error, from_cache = get_json_with_retry(
            url, params=params, headers=HEADERS,
            cache_key=cache_key, accept_html_json=True)
        if error == "404":
            return None, f"ℹ️ Sin datos de llegadas para {stop_code}"
        if error == "html" or error == "no-json":
            return None, "❌ La API devolvió no-JSON"
        if error:
            return None, f"❌ Error CRTM: {error}"
        if not isinstance(data, dict):
            return None, "❌ La API devolvió una respuesta inesperada"
        if "error" in data:
            return None, f"❌ Error CRTM: {data.get('message', data.get('error'))}"
        stop_times = data.get("stopTimes", {})
        if not stop_times:
            return None, f"ℹ️ Sin datos de llegadas para {stop_code}"
        result = normalize_response(stop_times, stop_code)
        result["from_cache"] = from_cache
        return result, None

    def search_stops(self, query):
        url = f"{BASE_URL}GetStops.php"
        params = {"customSearch": query}
        data, error, _ = get_json_with_retry(
            url, params=params, headers=HEADERS, accept_html_json=True)
        if error:
            return None, f"❌ Error búsqueda: {error}"
        if not isinstance(data, dict):
            return None, "❌ La API de búsqueda devolvió una respuesta inesperada"
        if "error" in data:
            return None, f"❌ Error búsqueda: {data.get('message', data.get('error'))}"
        stops_raw = _as_list(data.get("stops", {}).get("Stop"))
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

    @staticmethod
    def line_schedule_url(cod_line):
        if not cod_line:
            return None
        return f"{LINE_WEB_BASE}{cod_line}/"
