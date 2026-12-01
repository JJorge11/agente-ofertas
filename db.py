"""Base de datos SQLite: ofertas vistas, puntajes y tus decisiones."""
import json
import sqlite3
import time
from pathlib import Path

RUTA = Path(__file__).parent / "ofertas.db"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS ofertas (
    id TEXT PRIMARY KEY,
    fuente TEXT, titulo TEXT, empresa TEXT, url TEXT,
    ubicacion TEXT, modalidad TEXT, renta TEXT,
    estado TEXT,            -- descartada_filtro | evaluada | notificada | error
    puntaje INTEGER,
    evaluacion TEXT,        -- JSON con el resultado de la IA
    decision TEXT,          -- me_interesa | descartada | postule (desde Telegram)
    vista_en REAL, decidida_en REAL
);
CREATE TABLE IF NOT EXISTS kv (clave TEXT PRIMARY KEY, valor TEXT);
"""


def conectar(ruta: Path = RUTA) -> sqlite3.Connection:
    con = sqlite3.connect(ruta)
    con.row_factory = sqlite3.Row
    con.executescript(ESQUEMA)
    return con


def clave(titulo: str, empresa: str) -> str:
    """Clave normalizada para detectar la misma oferta publicada en varios portales."""
    import re
    import unicodedata
    t = unicodedata.normalize("NFKD", f"{titulo}|{empresa}".lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9|]+", "", t)


def claves_vistas(con) -> set[str]:
    return {clave(r["titulo"] or "", r["empresa"] or "") for r in con.execute("SELECT titulo, empresa FROM ofertas")}


def ya_vista(con, oferta_id: str) -> bool:
    return con.execute("SELECT 1 FROM ofertas WHERE id=?", (oferta_id,)).fetchone() is not None


def guardar(con, o, estado: str, puntaje: int | None = None, evaluacion: dict | None = None):
    con.execute(
        """INSERT OR REPLACE INTO ofertas
           (id, fuente, titulo, empresa, url, ubicacion, modalidad, renta, estado, puntaje, evaluacion, vista_en)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (o.id, o.fuente, o.titulo, o.empresa, o.url, o.ubicacion, o.modalidad, o.renta, estado,
         puntaje, json.dumps(evaluacion, ensure_ascii=False) if evaluacion else None, time.time()),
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
