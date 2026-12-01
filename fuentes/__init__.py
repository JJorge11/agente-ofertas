"""Fuentes de ofertas. Cada fuente devuelve una lista de `Oferta`."""
from dataclasses import dataclass, field


@dataclass
class Oferta:
    id: str                 # único y estable, con prefijo de la fuente (ej. "gob:xxx")
    fuente: str
    titulo: str
    empresa: str
    url: str
    descripcion: str = ""   # texto plano, ya sin HTML
    ubicacion: str = ""
    modalidad: str = ""     # presencial / híbrido / remoto / desconocida
    renta: str = ""         # texto libre, ej. "1500-2000 USD/mes" o ""
    pais_empresa: str = ""
    seniority: str = ""
    extra: dict = field(default_factory=dict)
