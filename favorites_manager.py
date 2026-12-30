# src/favorites_manager.py
import json
import os

FAVORITES_FILE = "favorites.json"


class FavoritesManager:
    """Gestiona el almacenamiento y recuperación de paradas favoritas."""

    def __init__(self):
        self.favorites = self._load()

    def _load(self):
        """Carga favoritos desde disco o devuelve lista vacía."""
        if not os.path.exists(FAVORITES_FILE):
            return []
        try:
            with open(FAVORITES_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return []

    def save(self):
        """Persiste la lista actual en favorites.json."""
        try:
            with open(FAVORITES_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.favorites, f, indent=2, ensure_ascii=False)
            return True
        except Exception:
            return False

    def add_favorite(self, stop_id, stop_name, coords=None):
        """Añade una parada evitando duplicados. Devuelve (exito, mensaje)."""
        existing_ids = [f.get("id") for f in self.favorites]
        if stop_id in existing_ids:
            return False, f"ℹ️ La parada {stop_id} ya es favorita"

        new_fav = {"id": stop_id, "name": stop_name}
        if coords:
            new_fav["coords"] = coords  # Listo para futuro mapa

        self.favorites.append(new_fav)
        if self.save():
            return True, f"✅ Parada {stop_id} guardada"
        return False, "❌ Error al guardar favorito"

    def get_all(self):
        """Devuelve la lista completa de favoritos."""
        return self.favorites
    def remove_favorite(self, stop_id):
        """Elimina una parada favorita por su ID. Devuelve True si se eliminó."""
        initial_len = len(self.favorites)
        self.favorites = [f for f in self.favorites if f.get("id") != stop_id]
        if len(self.favorites) < initial_len:
            return self.save()
        return False