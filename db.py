"""Base de datos SQLite: ofertas vistas, puntajes y tus decisiones."""
import difflib
import json
import os
import re
import sqlite3
import time
import unicodedata
from pathlib import Path

RUTA = Path(__file__).parent / "ofertas.db"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS ofertas (
    id TEXT PRIMARY KEY,
    fuente TEXT, titulo TEXT, empresa TEXT, url TEXT,
    ubicacion TEXT, modalidad TEXT, renta TEXT,
    estado TEXT,            -- descartada_filtro | duplicada | evaluada | notificada | error
    puntaje INTEGER,
    evaluacion TEXT,        -- JSON con el resultado de la IA
    decision TEXT,          -- me_interesa | descartada | postule (desde Telegram)
    vista_en REAL, decidida_en REAL
);
CREATE TABLE IF NOT EXISTS kv (clave TEXT PRIMARY KEY, valor TEXT);
"""


def conectar(ruta: Path | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(ruta or os.getenv("DB_RUTA") or RUTA)
    con.row_factory = sqlite3.Row
    con.executescript(ESQUEMA)
    columnas = {r["name"] for r in con.execute("PRAGMA table_info(ofertas)")}
    if "huella" not in columnas:   # migración de memorias antiguas
        con.execute("ALTER TABLE ofertas ADD COLUMN huella TEXT")
        con.commit()
    return con


# ---------- Detección de duplicados ----------
# La misma oferta llega repetida por varios caminos: otro portal, otra consultora que la republica,
# o la empresa que la vuelve a publicar con el título un poco cambiado.

def _plano(s: str) -> str:
    """Minúsculas, sin tildes y solo letras/números separados por un espacio."""
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", s))


_SUFIJOS_EMPRESA = re.compile(r"\b(spa|s ?a|s ?p ?a|ltda|limitada|eirl|inc|llc|chile|cl)\b")


def normalizar_empresa(s: str) -> str:
    """'BC Tecnología SpA' y 'BCTecnologia' -> 'bctecnologia'."""
    return _SUFIJOS_EMPRESA.sub(" ", _plano(s)).replace(" ", "")


# Palabras que no cambian el puesto: conectores, modalidad, ciudad, "o sin experiencia"...
_RUIDO_TITULO = {
    "de", "del", "la", "el", "los", "las", "en", "y", "e", "a", "o", "al", "para", "con", "the", "of", "and",
    "for", "sin", "experiencia", "hibrido", "hibrida", "remoto", "remota", "remote", "work", "presencial",
    "100", "santiago", "concepcion", "chile", "rm", "urgente", "nuevo", "nueva",
}
_SINONIMOS = {"app": "aplicaciones", "apps": "aplicaciones", "developer": "desarrollador",
              "dev": "desarrollador", "engineer": "ingeniero", "ing": "ingeniero"}
# Si solo difieren en estas palabras, siguen siendo el mismo puesto ("Backend" = "Backend Jr")
_DIFERENCIA_INOCUA = {"jr", "junior", "trainee"}


def normalizar_titulo(s: str) -> frozenset[str]:
    """Conjunto de palabras que definen el puesto. 'Full-Stack', 'Full Stack' y 'Fullstack' se unen."""
    t = re.sub(r"\b(back|front|full) (end|stack)\b", r"\1\2", _plano(s))
    return frozenset(_SINONIMOS.get(w, w) for w in t.split() if w not in _RUIDO_TITULO)


def _mismo_titulo(a: frozenset, b: frozenset) -> bool:
    return bool(a and b) and (a ^ b) <= _DIFERENCIA_INOCUA and bool(a & b)


def huella(descripcion: str) -> str:
    """Inicio de la descripción normalizado: sirve para reconocer una oferta republicada por otro."""
    return _plano(descripcion)[:600]


def _similitud(a: str, b: str) -> float:
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return m.ratio() if m.quick_ratio() >= 0.8 else 0.0


def previas(con) -> list[tuple]:
    """(empresa normalizada, título normalizado, huella) de todo lo ya visto."""
    return [(normalizar_empresa(r["empresa"]), normalizar_titulo(r["titulo"]), r["huella"] or "")
            for r in con.execute("SELECT empresa, titulo, huella FROM ofertas")]


def firma(o) -> tuple:
    return normalizar_empresa(o.empresa), normalizar_titulo(o.titulo), huella(o.descripcion)


def es_duplicada(o, vistas: list[tuple]) -> str | None:
    """Devuelve el motivo si `o` es la misma oferta que alguna de `vistas`, o None."""
    emp, tit, hue = firma(o)
    for emp2, tit2, hue2 in vistas:
        # 1) Misma descripción (aunque la publique otra empresa o consultora)
        if len(hue) >= 200 and len(hue2) >= 200 and _similitud(hue, hue2) >= 0.9:
            return "misma descripción"
        # 2) Misma empresa y mismo puesto (mismas palabras clave en el título)
        if emp and emp == emp2 and _mismo_titulo(tit, tit2):
            # Si ambas tienen descripción, deben parecerse: una consultora publica muchos puestos
            # con el mismo título (ej. "Desarrollador Full Stack" Senior en Santiago y otro en Quilicura)
            if len(hue) >= 200 and len(hue2) >= 200 and _similitud(hue, hue2) < 0.6:
                continue
            return "misma empresa y título"
    return None


def ya_vista(con, oferta_id: str) -> bool:
    return con.execute("SELECT 1 FROM ofertas WHERE id=?", (oferta_id,)).fetchone() is not None


def guardar(con, o, estado: str, puntaje: int | None = None, evaluacion: dict | None = None):
    con.execute(
        """INSERT OR REPLACE INTO ofertas
           (id, fuente, titulo, empresa, url, ubicacion, modalidad, renta, estado, puntaje, evaluacion, vista_en,
            huella)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (o.id, o.fuente, o.titulo, o.empresa, o.url, o.ubicacion, o.modalidad, o.renta, estado,
         puntaje, json.dumps(evaluacion, ensure_ascii=False) if evaluacion else None, time.time(),
         huella(o.descripcion)),
    )
    con.commit()


def marcar(con, oferta_id: str, estado: str):
    con.execute("UPDATE ofertas SET estado=? WHERE id=?", (estado, oferta_id))
    con.commit()


def decidir(con, oferta_id: str, decision: str):
    con.execute("UPDATE ofertas SET decision=?, decidida_en=? WHERE id=?", (decision, time.time(), oferta_id))
    con.commit()


def ejemplos_decisiones(con, n: int = 10) -> list[sqlite3.Row]:
    """Últimas decisiones tuyas, para que la IA aprenda tus preferencias."""
    return con.execute(
        "SELECT titulo, empresa, decision FROM ofertas WHERE decision IS NOT NULL "
        "ORDER BY decidida_en DESC LIMIT ?", (n,)).fetchall()


def obtener_kv(con, clave: str, defecto: str | None = None) -> str | None:
    fila = con.execute("SELECT valor FROM kv WHERE clave=?", (clave,)).fetchone()
    return fila["valor"] if fila else defecto


def poner_kv(con, clave: str, valor: str):
    con.execute("INSERT OR REPLACE INTO kv (clave, valor) VALUES (?,?)", (clave, valor))
    con.commit()
