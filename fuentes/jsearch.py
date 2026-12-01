"""JSearch (Google for Jobs: LinkedIn, Laborum, Computrabajo, Indeed, etc.). OPCIONAL.
Requiere RAPIDAPI_KEY (plan gratis en https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch).
Si no hay clave, esta fuente se omite.

El plan gratis tiene un cupo mensual (200 consultas al escribir esto): cada consulta de `buscar`
gasta 1. Por eso main.py la ejecuta solo una vez al día.
"""
import logging
import os
import time

import requests

from . import Oferta

log = logging.getLogger(__name__)
URL = "https://jsearch.p.rapidapi.com/search-v2"   # /search fue retirado (responde 404)
CUPO_MINIMO = 10   # deja de consultar si quedan menos de estas consultas en el mes


def disponible() -> bool:
    return bool(os.getenv("RAPIDAPI_KEY"))


def buscar(consultas: list[str], max_dias: int = 30) -> list[Oferta]:
    if not disponible():
        return []
    fecha = "3days" if max_dias <= 3 else "week" if max_dias <= 7 else "month"
    headers = {"X-RapidAPI-Key": os.environ["RAPIDAPI_KEY"], "X-RapidAPI-Host": "jsearch.p.rapidapi.com"}
    vistas: dict[str, Oferta] = {}
    restantes = None
    for q in consultas:
        if restantes is not None and restantes < CUPO_MINIMO:
            log.warning("JSearch: quedan %d consultas este mes; se pausa hasta que se renueve", restantes)
            break
        try:
            r = requests.get(URL, headers=headers, timeout=60,
                             params={"query": f"{q} en Chile", "country": "cl", "language": "es",
                                     "date_posted": fecha})
            r.raise_for_status()
            datos = r.json()
        except (requests.RequestException, ValueError) as e:
            # No registrar la URL ni los headers (contienen la clave)
            log.warning("JSearch falló (%s)", type(e).__name__)
            continue
        try:
            restantes = int(r.headers.get("X-RateLimit-Requests-Remaining", ""))
        except ValueError:
            pass
        trabajos = (datos.get("data") or {}).get("jobs") or []
        for j in trabajos:
            if (j.get("job_country") or "").upper() not in ("CL", ""):
                continue
            if (j.get("job_publisher") or "").lower().replace(" ", "") == "getonboard":
                continue  # ya viene directo desde la fuente Get on Board, con más detalle
            uid = j.get("job_uid") or j.get("job_id")
            if not uid:
                continue
            renta = j.get("job_salary_string") or ""
            if not renta and (j.get("job_min_salary") or j.get("job_max_salary")):
                renta = f"{j.get('job_min_salary') or '?'}-{j.get('job_max_salary') or '?'} /{j.get('job_salary_period') or ''}"
            o = Oferta(
                id=f"js:{uid}",
                fuente=j.get("job_publisher") or "JSearch",
                titulo=(j.get("job_title") or "").strip(),
                empresa=j.get("employer_name") or "?",
                url=j.get("job_apply_link") or j.get("job_google_link") or "",
                descripcion=(j.get("job_description") or "")[:6000],
                ubicacion=j.get("job_location") or ", ".join(x for x in [j.get("job_city"), "Chile"] if x),
                modalidad="remoto" if j.get("job_is_remote") else "no indica",
                renta=renta,
                pais_empresa="",   # JSearch no informa el país de la empresa
            )
            vistas.setdefault(o.id, o)
        time.sleep(1)
    log.info("JSearch: %d ofertas (consultas restantes del mes: %s)", len(vistas),
             restantes if restantes is not None else "?")
    return list(vistas.values())
