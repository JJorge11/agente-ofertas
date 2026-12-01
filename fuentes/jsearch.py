"""JSearch (Google for Jobs: LinkedIn, Indeed, Laborum, etc.). OPCIONAL.
Requiere RAPIDAPI_KEY (plan gratis limitado en https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch).
Si no hay clave, esta fuente se omite.
"""
import logging
import os
import time

import requests

from . import Oferta

log = logging.getLogger(__name__)
URL = "https://jsearch.p.rapidapi.com/search"


def disponible() -> bool:
    return bool(os.getenv("RAPIDAPI_KEY"))


def buscar(consultas: list[str], max_dias: int = 3) -> list[Oferta]:
    if not disponible():
        return []
    fecha = "3days" if max_dias <= 3 else "week" if max_dias <= 7 else "month"
    headers = {"X-RapidAPI-Key": os.environ["RAPIDAPI_KEY"], "X-RapidAPI-Host": "jsearch.p.rapidapi.com"}
    vistas: dict[str, Oferta] = {}
    for q in consultas:
        try:
            r = requests.get(URL, headers=headers, timeout=40,
                             params={"query": f"{q} en Chile", "country": "cl", "language": "es",
                                     "date_posted": fecha, "num_pages": 1})
            r.raise_for_status()
        except requests.RequestException as e:
            log.warning("JSearch falló para %r: %s", q, e)
            continue
        for j in r.json().get("data", []) or []:
            renta = ""
            if j.get("job_min_salary") or j.get("job_max_salary"):
                renta = (f"{j.get('job_min_salary') or '?'}-{j.get('job_max_salary') or '?'} "
                         f"{j.get('job_salary_currency') or ''}/{j.get('job_salary_period') or ''}")
            o = Oferta(
                id=f"js:{j.get('job_id')}",
                fuente=f"JSearch ({j.get('job_publisher') or '?'})",
                titulo=(j.get("job_title") or "").strip(),
                empresa=j.get("employer_name") or "?",
                url=j.get("job_apply_link") or j.get("job_google_link") or "",
                descripcion=(j.get("job_description") or "")[:6000],
                ubicacion=", ".join(x for x in [j.get("job_city"), j.get("job_country")] if x),
                modalidad="remoto" if j.get("job_is_remote") else "desconocida",
                renta=renta,
                pais_empresa=j.get("job_country") or "",
            )
            vistas.setdefault(o.id, o)
        time.sleep(1)
    log.info("JSearch: %d ofertas", len(vistas))
    return list(vistas.values())
