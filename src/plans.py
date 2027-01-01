"""Gestor de planos oficiales: web + descarga local."""
import os
import re
import subprocess
import sys
import platform

import requests

PLANS_DIR = "cache/plans"

NETWORKS = {
    "Metro Madrid": {
        "web": "https://www.metromadrid.es/es/viaja_en_metro/mapas_del_metro",
    },
    "Cercanías Renfe": {
        "web": "https://www.renfe.com/es/es/cercanias/cercanias-madrid/mapas",
    },
    "Interurbanos CRTM": {
        "web": "https://www.crtm.es/tu-transporte-publico/autobuses-interurbanos/planos/",
    },
    "EMT Madrid": {
        "web": "https://www.emtmadrid.es/Home/El-autobus/Mapas-y-lineas.aspx",
    },
    "Metro Ligero": {
        "web": "https://www.crtm.es/tu-transporte-publico/metro-ligero/",
    },
}

_LINK_RE = re.compile(r'href="([^"]+\.(?:pdf|png|jpg|jpeg))"', re.I)


class PlanManager:
    def __init__(self):
        os.makedirs(PLANS_DIR, exist_ok=True)

    def safe_name(self, network):
        return re.sub(r'[^A-Za-z0-9]+', '_', network).strip('_')

    def local_files(self, network):
        prefix = self.safe_name(network)
        if not os.path.isdir(PLANS_DIR):
            return []
        return sorted(
            os.path.join(PLANS_DIR, f) for f in os.listdir(PLANS_DIR)
            if f.startswith(prefix)
        )

    def has_local(self, network):
        return bool(self.local_files(network))

    def download(self, network, progress=None):
        """Descarga enlaces PDF/PNG encontrados en la página oficial."""
        url = NETWORKS[network]["web"]
        prefix = self.safe_name(network)
        try:
            resp = requests.get(url, timeout=30, headers={
                "User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            links = _LINK_RE.findall(resp.text)
            # Normalizar a absolutos y deduplicar
            seen, urls = set(), []
            for l in links:
                if l.startswith("/"):
                    base = "/".join(url.split("/")[:3])
                    l = base + l
                if l not in seen:
                    seen.add(l)
                    urls.append(l)
            if not urls:
                return False, "ℹ️ No se encontraron planos descargables en la web"
            saved = 0
            for i, u in enumerate(urls[:6]):
                ext = u.rsplit(".", 1)[-1].lower()
                fname = os.path.join(PLANS_DIR, f"{prefix}_{i}.{ext}")
                if progress:
                    progress(f"⬇️ Descargando {i + 1}/{min(6, len(urls))}...")
                r = requests.get(u, timeout=60, stream=True, headers={
                    "User-Agent": "Mozilla/5.0"})
                if r.status_code == 200:
                    with open(fname, "wb") as f:
                        for chunk in r.iter_content(65536):
                            f.write(chunk)
                    saved += 1
            if saved:
                return True, f"✅ {saved} plano(s) descargados"
            return False, "❌ No se pudo descargar ningún plano"
        except Exception as e:
            return False, f"❌ Error descargando: {str(e)[:80]}"

    def open_local(self, path):
        """Abre el archivo local con el visor del SO."""
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)  # type: ignore[attr-defined]
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
            return True, None
        except Exception as e:
            return False, str(e)[:80]
