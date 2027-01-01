"""Utilidades HTTP compartidas: reintentos + caché offline-first."""
import time
import requests
from datetime import datetime, timedelta

# Caché en memoria: key -> (payload, timestamp)
_memory_cache = {}
CACHE_TTL = timedelta(minutes=5)


def _cache_get(key):
    entry = _memory_cache.get(key)
    if not entry:
        return None, None
    payload, ts = entry
    if datetime.now() - ts > CACHE_TTL:
        return payload, "stale"
    return payload, "fresh"


def _cache_set(key, payload):
    _memory_cache[key] = (payload, datetime.now())


def get_json_with_retry(url, params=None, headers=None, timeout=15,
                        retries=2, backoff=2.0, cache_key=None,
                        accept_html_json=False):
    """
    GET con reintentos (solo errores transitarios) y caché offline-first.
    Devuelve (data, error, from_cache).
    """
    last_err = None
    for attempt in range(retries + 1):
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=timeout)
            if resp.status_code == 404:
                return None, "404", False
            if resp.status_code >= 500:
                last_err = f"Error del servidor ({resp.status_code})"
                if attempt < retries:
                    time.sleep(backoff * (attempt + 1))
                    continue
                return None, last_err, False
            if 'application/json' not in resp.headers.get('Content-Type', ''):
                if not accept_html_json:
                    return None, "html", False
            try:
                data = resp.json()
            except ValueError:
                return None, "no-json", False
            if cache_key:
                _cache_set(cache_key, data)
            return data, None, False
        except requests.exceptions.ConnectionError:
            last_err = "sin-conexion"
        except requests.exceptions.Timeout:
            last_err = "timeout"
            if attempt < retries:
                time.sleep(backoff * (attempt + 1))
                continue
        except Exception as e:
            last_err = str(e)[:80]
            if attempt < retries:
                time.sleep(backoff * (attempt + 1))
                continue
    # Todos los intentos fallaron -> intentamos caché
    if cache_key:
        cached, status = _cache_get(cache_key)
        if cached is not None:
            return cached, None, True
    return None, last_err, False
