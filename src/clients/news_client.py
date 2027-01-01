"""Cliente de noticias (mock por ahora)."""

OFFICIAL_LINKS = {
    "General": "https://www.crtm.es/tu-transporte-publico.aspx",
    "EMT": "https://www.emtmadrid.es/Home/El-autobus/Estado-de-la-red.aspx",
    "Metro": "https://www.metromadrid.es/es/viaja_en_metro/estado_de_la_red/index.html",
    "Cercanías": "https://www.renfe.com/es/es/cercanias/cercanias-madrid/estado-servicio.html",
}

_MOCK = [
    {"title": "Estado de la red de Metro", "date": "Hoy",
     "summary": "Consulta incidencias y estado.", "category": "Metro",
     "url": OFFICIAL_LINKS["Metro"]},
    {"title": "Información EMT Madrid", "date": "Hoy",
     "summary": "Desvíos y estado del tráfico.", "category": "EMT",
     "url": OFFICIAL_LINKS["EMT"]},
    {"title": "Abono Transporte 2026", "date": "2026-01-01",
     "summary": "Info sobre precios y descuentos.", "category": "General",
     "url": OFFICIAL_LINKS["General"]},
    {"title": "Avisos Cercanías Renfe", "date": "Hoy",
     "summary": "Retrasos y mantenimiento.", "category": "Cercanías",
     "url": OFFICIAL_LINKS["Cercanías"]},
]


class CRTMNewsClient:
    def fetch_news(self, category="Todas"):
        if category != "Todas":
            return [n for n in _MOCK if n["category"] == category], None
        return _MOCK, None
