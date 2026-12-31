import json
import os

FAVORITES_FILE = "favorites.json"


class FavoritesManager:
    """Gestiona favoritos para múltiples fuentes (EMT, CRTM por modo) con soporte de alias."""

    def __init__(self):
        self.data = self._load()

    def _load(self):
        if not os.path.exists(FAVORITES_FILE):
            return {"emt": []}
        try:
            with open(FAVORITES_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if "emt" not in data:
                    data["emt"] = []
                for mode in data:
                    for fav in data[mode]:
                        if "alias" not in fav:
                            fav["alias"] = ""
                return data
        except Exception:
            return {"emt": []}

    def _save(self):
        try:
            with open(FAVORITES_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            print(f"Error guardando favoritos: {e}")
            return False

    def get_all(self, mode="emt"):
        return self.data.get(mode, [])

    def add(self, mode, stop_id, stop_name, coords=None, alias=None):
        if mode not in self.data:
            self.data[mode] = []
        for fav in self.data[mode]:
            if fav.get("id") == stop_id:
                return False, "⚠️ Ya está en favoritos"
        self.data[mode].append({
            "id": stop_id,
            "name": stop_name,
            "alias": alias or "",
            "coords": coords
        })
        if self._save():
            return True, "✅ Favorito guardado"
        return False, "❌ Error al guardar"

    def remove(self, mode, stop_id):
        if mode not in self.data:
            return False
        initial_len = len(self.data[mode])
        self.data[mode] = [f for f in self.data[mode] if f.get("id") != stop_id]
        if len(self.data[mode]) < initial_len:
            return self._save()
        return False

    def update_alias(self, mode, stop_id, new_alias):
        if mode not in self.data:
            return False
        for fav in self.data[mode]:
            if fav.get("id") == stop_id:
                fav["alias"] = new_alias
                return self._save()
        return False