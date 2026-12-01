"""Evaluación de ofertas con Claude: puntaje 0-100 + explicación, con salida estructurada."""
import logging
import os
from pathlib import Path
from typing import Literal

import anthropic
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)
RAIZ = Path(__file__).parent

# Por defecto Claude Haiku 5.5 (barato). Para más criterio, define MODELO=claude-opus-5-5.
MODELO = os.getenv("MODELO") or "claude-haiku-5-5"
ESFUERZO = os.getenv("ESFUERZO") or "low"  # low | medium | high


class Evaluacion(BaseModel):
    puntaje: int = Field(description="0 a 100: qué tan bien calza la oferta con el perfil")
    veredicto: Literal["postular", "revisar", "descartar"]
    resumen: str = Field(description="Una frase: qué es el puesto y la empresa")
    razones_a_favor: list[str] = Field(description="Hasta 3 razones concretas")
    alertas: list[str] = Field(description="Hasta 3 riesgos o requisitos que no cumple (vacío si no hay)")
    modalidad: str = Field(description="presencial / híbrido / remoto / no indica")
    renta_estimada: str = Field(description="Renta indicada en la oferta convertida aprox. a CLP líquidos, o 'no indica'")
    empresa_chilena: bool
    pide_ingles_avanzado: bool


def _leer(nombre: str) -> str:
    ruta = RAIZ / nombre
    if not ruta.exists():
        ejemplo = nombre.replace(".md", ".ejemplo.md")
        raise SystemExit(f"Falta {nombre}. Copia {ejemplo} como {nombre} y complétalo con tus datos.")
    return ruta.read_text(encoding="utf-8")


def _sistema() -> str:
    perfil = _leer("perfil.md")
    cv = _leer("cv.md")
    return (
        "Eres un asistente de búsqueda de empleo. Evalúas ofertas de trabajo para un candidato concreto "
        "y decides si vale la pena que postule. Sé estricto y honesto: es mejor descartar una oferta dudosa "
        "que llenarle el teléfono de ruido. Aplica los criterios de puntaje del perfil. "
        "Si la renta está en USD brutos, conviértela aprox. a CLP líquidos (1 USD ≈ 950 CLP; líquido ≈ 80% del bruto). "
        "Responde en español.\n\n"
        f"<perfil_de_busqueda>\n{perfil}\n</perfil_de_busqueda>\n\n<cv>\n{cv}\n</cv>"
    )


class Evaluador:
    def __init__(self):
        self.client = anthropic.Anthropic()
        self.sistema = _sistema()

    def evaluar(self, o, ejemplos_previos: list | None = None) -> Evaluacion | None:
        oferta_txt = (
            f"Título: {o.titulo}\nEmpresa: {o.empresa} (país empresa: {o.pais_empresa or '?'})\n"
            f"Ubicación: {o.ubicacion}\nModalidad: {o.modalidad}\nSeniority: {o.seniority or '?'}\n"
            f"Renta: {o.renta or 'no indica'}\nFuente: {o.fuente}\n\nDescripción:\n{o.descripcion}"
        )
        historial = ""
        if ejemplos_previos:
            lineas = "\n".join(f"- {e['titulo']} @ {e['empresa']}: {e['decision']}" for e in ejemplos_previos)
            historial = f"Decisiones recientes del candidato (úsalas para calibrar):\n{lineas}\n\n"
        params = dict(
            model=MODELO,
            max_tokens=4000,
            output_config={"effort": ESFUERZO},
            # El perfil + CV va en el system y se cachea entre ofertas
            system=[{"type": "text", "text": self.sistema, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": f"{historial}Evalúa esta oferta:\n\n{oferta_txt}"}],
            output_format=Evaluacion,
        )
        try:
            if MODELO.startswith(("claude-opus-5", "claude-sonnet-5-5", "claude-fable")):
                # Si un filtro de seguridad rechaza por error, la API reintenta con otro modelo
                resp = self.client.beta.messages.parse(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params)
            else:
                resp = self.client.messages.parse(**params)
        except anthropic.RateLimitError as e:
            log.warning("Rate limit de la API de Claude: %s", e)
            return None
        except anthropic.APIStatusError as e:
            log.error("Error de la API de Claude (%s): %s", e.status_code, e.message)
            return None
        except anthropic.APIConnectionError as e:
            log.error("Sin conexión con la API de Claude: %s", e)
            return None

        if resp.stop_reason == "refusal":
            log.warning("Claude rechazó evaluar una oferta")
            return None
        ev = resp.parsed_output
        if ev is not None:
            ev.puntaje = max(0, min(100, ev.puntaje))
        return ev
