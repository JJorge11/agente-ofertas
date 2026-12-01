"""Agente buscador de ofertas.

Uso:
  python main.py              # ciclo completo: recolectar -> filtrar -> evaluar con IA -> notificar
  python main.py --dry-run    # recolecta y filtra, sin IA ni notificaciones (gratis, para probar)
  python main.py --chat-id    # muestra tu chat_id de Telegram (escríbele algo al bot antes)
  python main.py --prueba-telegram   # envía un mensaje de prueba
"""
import argparse
import logging
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).parent

# --- Configuración ----------------------------------------------------------
CONSULTAS = [
    "ruby on rails", "rails", "ruby", "backend", "full stack", "fullstack",
    "devops", "sre", "desarrollador", "software engineer", "ingeniero de software",
    "node", "react", "python", "inteligencia artificial", "llm",
]
def _num(nombre: str, defecto: int) -> int:
    v = os.getenv(nombre)
    return int(v) if v and v.strip().isdigit() else defecto


def cargar_env():
    """Carga variables desde .env (sin dependencias extra). Las del sistema tienen prioridad."""
    ruta = RAIZ / ".env"
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if linea and not linea.startswith("#") and "=" in linea:
            k, v = linea.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main():
    cargar_env()
    UMBRAL = _num("UMBRAL", 65)                       # puntaje mínimo para avisarte
    MAX_EVALUACIONES = _num("MAX_EVALUACIONES", 40)   # tope de llamadas a la IA por ejecución
    MAX_DIAS = _num("MAX_DIAS", 30)                   # antigüedad máxima de las ofertas
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    log = logging.getLogger("agente")

    # En GitHub Actions los logs de un repo público los ve cualquiera:
    # ahí solo se muestran totales, nunca títulos, empresas ni puntajes.
    discreto = os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("LOG_DETALLADO") != "1"

    def detalle(msg, *a):
        if not discreto:
            log.info(msg, *a)

    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--chat-id", action="store_true")
    ap.add_argument("--prueba-telegram", action="store_true")
    args = ap.parse_args()

    import db
    import filtros
    import notificar
    from fuentes import getonbrd, jsearch

    if args.chat_id:
        notificar.mostrar_chat_ids()
        return
    if args.prueba_telegram:
        notificar.mensaje_simple("✅ El agente de ofertas está conectado.")
        return

    con = db.conectar()

    # 1. Leer tus respuestas a los botones de Telegram desde la última ejecución
    if notificar.telegram_activo() and not args.dry_run:
        try:
            offset = int(db.obtener_kv(con, "tg_offset", "0"))
            decisiones, offset = notificar.leer_respuestas_telegram(offset)
            for oid_corto, decision in decisiones:
                con.execute("UPDATE ofertas SET decision=?, decidida_en=strftime('%s','now') WHERE id LIKE ?",
                            (decision, oid_corto + "%"))
            con.commit()
            db.poner_kv(con, "tg_offset", str(offset))
            if decisiones:
                log.info("Registradas %d decisiones tuyas desde Telegram", len(decisiones))
        except Exception as e:  # no detener la búsqueda por esto
            log.warning("No se pudieron leer respuestas de Telegram: %s", type(e).__name__)

    # 2. Recolectar
    ofertas = getonbrd.buscar(CONSULTAS, max_dias=MAX_DIAS)
    if jsearch.disponible():
        ofertas += jsearch.buscar(["desarrollador ruby on rails", "desarrollador backend junior",
                                   "desarrollador full stack", "devops junior", "ingeniero de software"],
                                  max_dias=MAX_DIAS)
    nuevas = [o for o in ofertas if not db.ya_vista(con, o.id)]
    log.info("Recolectadas %d ofertas, %d nuevas", len(ofertas), len(nuevas))

    # 3. Filtro previo sin IA
    candidatas = []
    for o in nuevas:
        motivo = filtros.motivo_descarte(o)
        if motivo:
            detalle("  ✗ %s @ %s (%s)", o.titulo, o.empresa, motivo)
            if not args.dry_run:
                db.guardar(con, o, "descartada_filtro", evaluacion={"motivo": motivo})
        else:
            candidatas.append(o)
    log.info("%d pasan el filtro previo", len(candidatas))

    if args.dry_run:
        for o in candidatas:
            detalle("  ✓ %s @ %s [%s | %s | %s] %s", o.titulo, o.empresa, o.modalidad, o.seniority, o.renta, o.url)
        log.info("Dry run: no se llamó a la IA ni se guardó nada.")
        return

    # 4. Evaluar con IA
    from evaluador import Evaluador, MODELO
    ev_ia = Evaluador()
    ejemplos = db.ejemplos_decisiones(con)
    aprobadas = []
    for o in candidatas[:MAX_EVALUACIONES]:
        ev = ev_ia.evaluar(o, ejemplos)
        if ev is None:
            continue  # se reintentará en la próxima ejecución (no se guarda)
        db.guardar(con, o, "evaluada", ev.puntaje, ev.model_dump())
        detalle("  %3d  %s @ %s → %s", ev.puntaje, o.titulo, o.empresa, ev.veredicto)
        if ev.puntaje >= UMBRAL and ev.veredicto != "descartar":
            aprobadas.append((o, ev))
    if len(candidatas) > MAX_EVALUACIONES:
        log.info("Quedan %d candidatas para la próxima ejecución", len(candidatas) - MAX_EVALUACIONES)
    log.info("Modelo %s: %d ofertas sobre el umbral %d", MODELO, len(aprobadas), UMBRAL)

    # 5. Notificar
    if not aprobadas:
        return
    aprobadas.sort(key=lambda x: -x[1].puntaje)
    if notificar.telegram_activo():
        for o, ev in aprobadas:
            try:
                notificar.enviar_telegram(o, ev)
                db.marcar(con, o.id, "notificada")
            except Exception as e:
                log.error("Telegram falló al enviar una oferta: %s", type(e).__name__)
    if notificar.correo_activo():
        try:
            notificar.enviar_resumen_correo(aprobadas)
            for o, _ in aprobadas:
                db.marcar(con, o.id, "notificada")
        except Exception as e:
            log.error("Correo falló: %s", type(e).__name__)
    if not (notificar.telegram_activo() or notificar.correo_activo()):
        log.warning("No hay canal de notificación configurado (Telegram o correo). Revisa el .env")


if __name__ == "__main__":
    main()
