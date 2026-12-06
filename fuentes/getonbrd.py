"""Get on Board: API pública, gratis y sin clave.
Docs: https://www.getonbrd.com/user-manual/get-on-board-s-api
"""
import logging
import time

import requests

from . import Oferta
from .texto import limpiar_html

log = logging.getLogger(__name__)
BASE = "https://www.getonbrd.com/api/v0/search/jobs"
MODALIDAD = {"hybrid": "híbrido", "remote_local": "remoto (Chile)", "fully_remote": "remoto",
             "no_remote": "presencial", "temporarily_remote": "remoto temporal"}
SENIORITY = {1: "Sin experiencia", 2: "Junior", 3: "Semi Senior", 4: "Senior", 5: "Expert"}


def _nombres(relacion: dict | None) -> list[str]:
    """Nombres de ciudades/regiones (vienen expandidos con expand=["location_cities", ...])."""
    return [d["attributes"]["name"] for d in (relacion or {}).get("data", [])
            if (d.get("attributes") or {}).get("name")]


def _ubicacion(a: dict) -> str:
    """Ej. 'Santiago, Chile' o 'Concepción, Biobío, Chile'. Sin ciudad: solo los países."""
    lugares = _nombres(a.get("location_cities")) + _nombres(a.get("location_regions"))
    paises = [p for p in (a.get("countries") or []) if p != "Remote"]
    return ", ".join(dict.fromkeys(lugares + paises)) or ", ".join(a.get("countries") or [])


def _a_oferta(item: dict) -> Oferta:
    a = item["attributes"]
    emp = (a.get("company") or {}).get("data", {}).get("attributes", {}) or {}
    partes = [a.get("description"), a.get("functions"), a.get("desirable"), a.get("benefits")]
    descripcion = "\n".join(limpiar_html(p) for p in partes if p)
    renta = ""
    if a.get("min_salary") or a.get("max_salary"):
        renta = f"{a.get('min_salary') or '?'}-{a.get('max_salary') or '?'} USD brutos/mes"
    if a.get("remote_modality"):
        modalidad = MODALIDAD.get(a["remote_modality"], a["remote_modality"])
    else:
        modalidad = "remoto" if a.get("remote") else "presencial"
    sen = (a.get("seniority") or {}).get("data", {}).get("id")
    return Oferta(
        id=f"gob:{item['id']}",
        fuente="Get on Board",
        titulo=a.get("title", "").strip(),
        empresa=emp.get("name", "?"),
        url=(item.get("links") or {}).get("public_url", f"https://www.getonbrd.com/jobs/{item['id']}"),
        descripcion=descripcion[:6000],
        ubicacion=_ubicacion(a),
        modalidad=modalidad,
        renta=renta,
        pais_empresa=emp.get("country", ""),
        seniority=SENIORITY.get(sen, ""),
        extra={"publicada": a.get("published_at"), "postulantes": a.get("applications_count")},
    )


def buscar(consultas: list[str], max_dias: int = 30, por_pagina: int = 100,
           max_paginas: int = 5) -> list[Oferta]:
    limite = time.time() - max_dias * 86400
    vistas: dict[str, Oferta] = {}
    for q in consultas:
        pagina, total = 1, 1
        while pagina <= min(total, max_paginas):
            try:
                r = requests.get(BASE, params={"query": q, "per_page": por_pagina, "page": pagina,
                                               "expand": '["company","location_cities","location_regions"]'},
                                 timeout=30)
                r.raise_for_status()
                datos = r.json()
            except (requests.RequestException, ValueError) as e:
                log.warning("Get on Board falló para %r (página %d): %s", q, pagina, e)
                break
            total = (datos.get("meta") or {}).get("total_pages", 1)
            for item in datos.get("data", []):
                a = item.get("attributes", {})
                if (a.get("published_at") or 0) < limite:
                    continue
                # Solo ofertas abiertas a Chile
                if "Chile" not in (a.get("countries") or []):
                    continue
                o = _a_oferta(item)
                vistas.setdefault(o.id, o)
            pagina += 1
            time.sleep(1)  # respetar el rate limit de la API pública
    log.info("Get on Board: %d ofertas nuevas en los últimos %d días", len(vistas), max_dias)
    return list(vistas.values())
