"""Cliente GTFS CRTM: descarga, indexación SQLite y cartel de horarios."""
import csv
import io
import json
import os
import re
import sqlite3
import zipfile
from datetime import datetime, timedelta

GTFS_CACHE_DIR = "cache/gtfs"
GTFS_CACHE_META = os.path.join(GTFS_CACHE_DIR, "meta.json")
GTFS_CACHE_ZIP = os.path.join(GTFS_CACHE_DIR, "gtfs.zip")
GTFS_CACHE_DB = os.path.join(GTFS_CACHE_DIR, "gtfs.db")
GTFS_CACHE_TTL_DAYS = 7

CRTM_GTFS_ITEM_ID = "885399f83408473c8d815e40c5e702b7"
CRTM_GTFS_URL = f"https://www.arcgis.com/sharing/rest/content/items/{CRTM_GTFS_ITEM_ID}/data"


def clean_headsign(headsign):
    """Limpia trip_headsign: quita prefijos de operador (sdf, lv...) y nº línea."""
    if not headsign:
        return ""
    h = headsign.strip()
    h = re.sub(r'^(?:[a-z]{2,}\s+)?(?:\d+[A-Za-z]?\s+)?', '', h)
    return h.strip()


class CRTMGTFSClient:
    def _load_meta(self):
        if not os.path.exists(GTFS_CACHE_META):
            return None
        try:
            with open(GTFS_CACHE_META, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return None

    def _save_meta(self, meta):
        os.makedirs(GTFS_CACHE_DIR, exist_ok=True)
        with open(GTFS_CACHE_META, 'w', encoding='utf-8') as f:
            json.dump(meta, f, indent=2)

    def is_cache_valid(self):
        meta = self._load_meta()
        if not meta or not os.path.exists(GTFS_CACHE_DB):
            return False
        try:
            dt = datetime.fromisoformat(meta.get('downloaded_at', ''))
        except (ValueError, TypeError):
            return False
        return (datetime.now() - dt).days < GTFS_CACHE_TTL_DAYS

    @staticmethod
    def _zip_member_text(z, name):
        if name not in z.namelist():
            return None
        return io.TextIOWrapper(z.open(name), encoding='utf-8-sig', newline='')

    def _build_db(self, zip_path, progress=None):
        if progress:
            progress("🗂️ Indexando GTFS en SQLite...")
        if os.path.exists(GTFS_CACHE_DB):
            os.remove(GTFS_CACHE_DB)
        conn = sqlite3.connect(GTFS_CACHE_DB)
        cur = conn.cursor()
        cur.execute("CREATE TABLE stops (stop_id TEXT PRIMARY KEY, stop_name TEXT)")
        cur.execute("CREATE TABLE stop_times (stop_id TEXT, route_id TEXT, "
                    "arrival_time TEXT, direction_id TEXT, headsign TEXT)")
        cur.execute("CREATE INDEX idx_st ON stop_times (stop_id, route_id)")
        with zipfile.ZipFile(zip_path, 'r') as z:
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
            trip_route = {}
            f = self._zip_member_text(z, 'trips.txt')
            if f is not None:
                for row in csv.DictReader(f):
                    trip_route[(row.get('trip_id') or '').strip()] = (
                        (row.get('route_id') or '').strip(),
                        (row.get('direction_id') or '').strip(),
                        (row.get('trip_headsign') or '').strip())
                f.close()
            f = self._zip_member_text(z, 'stop_times.txt')
            if f is not None:
                batch = []
                for row in csv.DictReader(f):
                    info = trip_route.get((row.get('trip_id') or '').strip())
                    if not info:
                        continue
                    route_id, direction_id, headsign = info
                    sid = (row.get('stop_id') or '').strip()
                    at = (row.get('arrival_time') or row.get('departure_time') or '').strip()
                    if sid and at:
                        batch.append((sid, route_id, at, direction_id, headsign))
                        if len(batch) >= 50000:
                            cur.executemany(
                                "INSERT INTO stop_times VALUES (?,?,?,?,?)", batch)
                            batch = []
                if batch:
                    cur.executemany("INSERT INTO stop_times VALUES (?,?,?,?,?)", batch)
                f.close()
        conn.commit()
        conn.close()
        if progress:
            progress("✅ GTFS indexado")

    def ensure_cache(self, progress=None):
        if self.is_cache_valid():
            if progress:
                progress("✅ Caché GTFS válida")
            return True, None
        os.makedirs(GTFS_CACHE_DIR, exist_ok=True)
        if os.path.exists(GTFS_CACHE_ZIP) and zipfile.is_zipfile(GTFS_CACHE_ZIP):
            try:
                self._build_db(GTFS_CACHE_ZIP, progress)
                self._save_meta({'downloaded_at': datetime.now().isoformat(),
                                 'source': 'local_zip'})
                return True, None
            except Exception as e:
                return False, f"❌ Error indexando zip manual: {str(e)[:80]}"
        if progress:
            progress("⬇️ Descargando GTFS (~74 MB)...")
        try:
            import requests
            resp = requests.get(CRTM_GTFS_URL, timeout=120, stream=True)
            if resp.status_code != 200:
                return False, f"❌ Error HTTP {resp.status_code} descargando GTFS"
            total = int(resp.headers.get('content-length', 0))
            tmp = GTFS_CACHE_ZIP + ".tmp"
            done = 0
            with open(tmp, 'wb') as fh:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        fh.write(chunk)
                        done += len(chunk)
                        if progress and total:
                            pct = int(100 * done / total)
                            if pct % 10 == 0:
                                progress(f"⬇️ GTFS... {pct}%")
            if not zipfile.is_zipfile(tmp):
                os.remove(tmp)
                return False, "❌ El archivo no es un ZIP válido"
            os.replace(tmp, GTFS_CACHE_ZIP)
            self._build_db(GTFS_CACHE_ZIP, progress)
            self._save_meta({'downloaded_at': datetime.now().isoformat()})
            return True, None
        except Exception as e:
            return False, f"❌ Error descargando GTFS: {str(e)[:80]}"

    def get_stop_schedule(self, cod_line, stop_id, stop_name=None,
                          progress=None, progress_callback=None):
        progress_cb = progress_callback or progress
        ok, error = self.ensure_cache(progress_cb)
        if not ok:
            return None, error
        candidates = []
        if stop_id:
            s = str(stop_id).strip()
            candidates.append(s)
            num = s.split('_')[-1] if '_' in s else s
            if '_' in s:
                candidates.append(s.split('_', 1)[1])
            # En el GTFS de CRTM stop_id suele ser 'par_8_09568' y stop_code '09568'
            mode_num = str(cod_line or '').split('__', 1)[0]
            if num:
                if mode_num.isdigit():
                    candidates.append(f"par_{mode_num}_{num}")
                candidates.append(num)
        # Deduplicar conservando el orden
        seen = set()
        candidates = [c for c in candidates if c and not (c in seen or seen.add(c))]

        conn = sqlite3.connect(GTFS_CACHE_DB)
        cur = conn.cursor()

        def rows_for(sid):
            cur.execute("SELECT arrival_time, direction_id, headsign FROM stop_times "
                        "WHERE stop_id=? AND route_id=? ORDER BY arrival_time",
                        (sid, cod_line))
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
            return None, f"ℹ️ Sin horarios GTFS para {cod_line} en {stop_id}"
        return [{'time': at,
                 'direction': 'Ida' if str(d) == '0' else 'Vuelta',
                 'headsign': clean_headsign(h)} for at, d, h in data], None
