"""Mapa interactivo de paradas con clustering por rejilla."""
import csv
import io
import math
import os
import threading
import zipfile

try:
    from tkintermapview import TkinterMapView
    _HAS_MAP = True
except ImportError:
    _HAS_MAP = False

# Carga de paradas desde el GTFS cache (stops.txt)
GTFS_CACHE_ZIP = os.path.join("cache", "gtfs", "gtfs.zip")


def load_stops_from_gtfs():
    """Devuelve [(lat, lon, stop_code, name), ...] desde el zip GTFS."""
    stops = []
    if not os.path.exists(GTFS_CACHE_ZIP):
        return stops
    try:
        with zipfile.ZipFile(GTFS_CACHE_ZIP, 'r') as z:
            if 'stops.txt' not in z.namelist():
                return stops
            with z.open('stops.txt') as f:
                reader = csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig'))
                for row in reader:
                    try:
                        lat = float(row.get('stop_lat', ''))
                        lon = float(row.get('stop_lon', ''))
                    except (ValueError, TypeError):
                        continue
                    sid = ((row.get('stop_code') or '').strip()
                           or (row.get('stop_id') or '').strip())
                    name = (row.get('stop_name') or '').strip()
                    if sid:
                        stops.append((lat, lon, sid, name))
    except Exception:
        return []
    return stops


def cluster_stops(stops, zoom, view_lat, view_lon, view_span_deg):
    """
    Clustering por rejilla. zoom>=14 -> sin clustering.
    view_span_deg: ancho aproximado del viewport en grados.
    Devuelve lista de dicts: {lat, lon, count, ids, names}
    """
    if zoom >= 14 or len(stops) < 2:
        return [{'lat': s[0], 'lon': s[1], 'count': 1,
                 'ids': [s[2]], 'names': [s[3]]} for s in stops]

    half = view_span_deg / 2.0
    visible = [s for s in stops
               if abs(s[0] - view_lat) <= half and abs(s[1] - view_lon) <= half]
    if not visible:
        visible = stops

    cell = view_span_deg / 12.0  # ~12x12 celdas visibles
    grid = {}
    for lat, lon, sid, name in visible:
        key = (int(lat / cell), int(lon / cell))
        grid.setdefault(key, []).append((lat, lon, sid, name))

    clusters = []
    for members in grid.values():
        clat = sum(m[0] for m in members) / len(members)
        clon = sum(m[1] for m in members) / len(members)
        clusters.append({
            'lat': clat, 'lon': clon, 'count': len(members),
            'ids': [m[2] for m in members],
            'names': [m[3] for m in members],
        })
    return clusters


class StopMapView:
    """Widget de mapa + lógica de clustering. Uso desde customtkinter."""

    def __init__(self, parent, on_stop_selected):
        self.on_stop_selected = on_stop_selected
        self.stops = load_stops_from_gtfs()
        self._markers = []
        self._debounce = None
        self._zoom = 10
        self._lock = threading.Lock()

        if not _HAS_MAP:
            raise RuntimeError("tkintermapview no está instalado")

        self.map_view = TkinterMapView(parent, corner_radius=8)
        self.map_view.set_position(40.4168, -3.7038)
        self.map_view.set_zoom(self._zoom)
        self.map_view.pack(fill="both", expand=True)

        # Redibuja al hacer zoom/pan con debounce, sin pisar los binds nativos del mapa
        canvas = self.map_view.canvas
        canvas.bind("<MouseWheel>", self._schedule_redraw, add="+")
        canvas.bind("<Button-4>", self._schedule_redraw, add="+")
        canvas.bind("<Button-5>", self._schedule_redraw, add="+")
        canvas.bind("<ButtonRelease-1>", self._schedule_redraw, add="+")
        canvas.bind("<Configure>", self._schedule_redraw, add="+")
        self.map_view.after(500, self.redraw)

    def _current_zoom(self):
        try:
            return int(round(self.map_view.zoom))
        except Exception:
            return self._zoom

    def _view_center(self):
        try:
            lat, lon = self.map_view.get_position()
            return float(lat), float(lon)
        except Exception:
            return 40.4168, -3.7038

    def _schedule_redraw(self, event=None):
        if self._debounce:
            try:
                self.map_view.after_cancel(self._debounce)
            except Exception:
                pass
        self._debounce = self.map_view.after(350, self.redraw)

    def redraw(self):
        if not self.stops:
            return
        zoom = self._current_zoom()
        self._zoom = zoom
        lat, lon = self._view_center()
        span = 360.0 / (2 ** zoom) * 4  # aprox viewport
        clusters = cluster_stops(self.stops, zoom, lat, lon, span)
        self._render(clusters, zoom)

    def _render(self, clusters, zoom):
        with self._lock:
            for m in self._markers:
                try:
                    m.delete()
                except Exception:
                    pass
            self._markers = []
            for c in clusters:
                if c['count'] == 1:
                    # Compatibilidad con API real (set_marker) y API hipotética del snippet
                    if hasattr(self.map_view, "set_marker"):
                        mk = self.map_view.set_marker(
                            c['lat'], c['lon'],
                            text=f"{c['names'][0][:24]}",
                            marker_color_circle="#2e7d32",
                            marker_color_outside="#1b5e20",
                            command=lambda _m, c=c: self._on_single(c))
                    else:
                        mk = self.map_view.add_marker(
                            c['lat'], c['lon'], marker_color='green',
                            text=f"{c['names'][0][:20]}",
                            command=lambda c=c: self._on_single(c))
                else:
                    if hasattr(self.map_view, "set_marker"):
                        mk = self.map_view.set_marker(
                            c['lat'], c['lon'],
                            text=f"{c['count']} paradas",
                            marker_color_circle="#2b8cbe",
                            marker_color_outside="#1f6a94",
                            command=lambda _m, c=c: self._on_cluster(c))
                    else:
                        mk = self.map_view.add_circle(
                            c['lat'], c['lon'], radius=8000,
                            color='#2b8cbe', text=str(c['count']),
                            command=lambda c=c: self._on_cluster(c))
                self._markers.append(mk)

    def _on_cluster(self, cluster):
        new_zoom = min(self._zoom + 2, 19)
        if hasattr(self.map_view, "set_position"):
            self.map_view.set_position(cluster['lat'], cluster['lon'])
            self.map_view.set_zoom(new_zoom)
        else:
            self.map_view.set_center(cluster['lat'], cluster['lon'], new_zoom)
        self._schedule_redraw()

    def _on_single(self, cluster):
        if hasattr(self.map_view, "set_position"):
            self.map_view.set_position(cluster['lat'], cluster['lon'])
            self.map_view.set_zoom(16)
        else:
            self.map_view.set_center(cluster['lat'], cluster['lon'], 16)
        self.on_stop_selected(cluster['ids'][0], cluster['names'][0])
