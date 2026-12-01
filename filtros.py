"""Filtro previo barato (sin IA): descarta lo obvio para no gastar en evaluaciones."""
import re

# Títulos que claramente no son para un perfil junior de desarrollo/DevOps
TITULO_EXCLUIR = re.compile(
    r"\b(senior|sr\.?|lead|l[íi]der|principal|staff|head|manager|gerente|jefe|director|architect|arquitect[oa]"
    r"|qa|tester|testing|quality|soporte|support|help ?desk|analista funcional|business analyst"
    r"|data analyst|ventas|sales|comercial|account|recruiter|reclutador|dise[ñn]ador|designer|ux|ui"
    r"|ios|android|sap|abap|cobol|salesforce"
    # Prácticas profesionales (ya titulado: no aplica)
    r"|pr[aá]cticas?|practicantes?|pasant[ií]as?|pasantes?|interns?|internships?|alumn[oa]s?)\b",
    re.I,
)

# Al menos una de estas debe aparecer en título o descripción
RELEVANTE = re.compile(
    r"(rails|ruby|backend|back-end|full ?stack|frontend|front-end|react|node|typescript|javascript|python"
    r"|devops|sre|platform|plataforma|docker|kubernetes|ci/cd|cloud|aws|infraestructura|desarroll|developer"
    r"|software|programador|ingenier[oa] de software|llm|inteligencia artificial|\bia\b|\bai\b|machine learning)",
    re.I,
)


def motivo_descarte(o) -> str | None:
    """Devuelve el motivo si la oferta se descarta sin IA, o None si pasa."""
    if TITULO_EXCLUIR.search(o.titulo):
        return "título fuera de perfil"
    if o.seniority in ("Senior", "Expert"):
        return f"seniority {o.seniority}"
    if not RELEVANTE.search(f"{o.titulo}\n{o.descripcion}"):
        return "no relacionada con desarrollo/DevOps"
    return None
