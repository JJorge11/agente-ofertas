"""Notificaciones: Telegram (con botones) y correo (resumen)."""
import html
import logging
import os
import smtplib
from email.mime.text import MIMEText

import requests

log = logging.getLogger(__name__)
ICONO = {"postular": "🟢", "revisar": "🟡", "descartar": "🔴"}


# ---------------------------------------------------------------- Telegram
def _tg(metodo: str, **datos):
    token = os.environ["TELEGRAM_TOKEN"]
    r = requests.post(f"https://api.telegram.org/bot{token}/{metodo}", json=datos, timeout=30)
    r.raise_for_status()
    return r.json()


def telegram_activo() -> bool:
    return bool(os.getenv("TELEGRAM_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"))


def formatear(o, ev) -> str:
    e = html.escape
    lineas = [
        f"{ICONO.get(ev.veredicto, '⚪')} <b>{e(o.titulo)}</b> — {ev.puntaje}/100",
        f"🏢 {e(o.empresa)} · 📍 {e(o.ubicacion or '?')} · {e(ev.modalidad)}",
        f"💰 {e(ev.renta_estimada)}",
        "",
        e(ev.resumen),
    ]
    if ev.razones_a_favor:
        lineas += ["", "✅ " + "\n✅ ".join(e(r) for r in ev.razones_a_favor[:3])]
    if ev.alertas:
        lineas += ["⚠️ " + "\n⚠️ ".join(e(a) for a in ev.alertas[:3])]
    lineas += ["", f'🔗 <a href="{e(o.url)}">Ver oferta</a> · {e(o.fuente)}']
    return "\n".join(lineas)


def enviar_telegram(o, ev):
    # callback_data tiene límite de 64 bytes: usamos un id corto
    corto = o.id[:56]
    _tg("sendMessage", chat_id=os.environ["TELEGRAM_CHAT_ID"], text=formatear(o, ev),
        parse_mode="HTML", disable_web_page_preview=True, reply_markup=botones_decision(corto))


MAPA_DECISION = {"si": "me_interesa", "no": "descartada", "ok": "postule"}
ETIQUETA_DECISION = {"me_interesa": "👍 Te interesa", "descartada": "👎 Descartada", "postule": "✅ Postulaste"}


def leer_respuestas_telegram(offset: int) -> tuple[list[tuple[str, str]], int]:
    """Lee los botones que presionaste desde la última ejecución (el agente no está encendido todo
    el tiempo: corre 2 veces al día). Telegram guarda los clics sin leer por 24 horas.
    Devuelve ([(oferta_id_corto, decision)], nuevo_offset)."""
    datos = _tg("getUpdates", offset=offset, timeout=0, allowed_updates=["callback_query"])
    decisiones, nuevo = [], offset
    for u in datos.get("result", []):
        nuevo = max(nuevo, u["update_id"] + 1)
        cb = u.get("callback_query")
        if not cb or "|" not in (cb.get("data") or ""):
            continue
        accion, oid = cb["data"].split("|", 1)
        msg = cb.get("message") or {}
        if accion == "cambiar" and msg.get("message_id"):   # vuelve a mostrar los 3 botones
            try:
                _tg("editMessageReplyMarkup", chat_id=msg["chat"]["id"], message_id=msg["message_id"],
                    reply_markup=botones_decision(oid))
            except requests.RequestException:
                pass
            continue
        if accion not in MAPA_DECISION:
            continue
        decision = MAPA_DECISION[accion]
        decisiones.append((oid, decision))
        try:
            _tg("answerCallbackQuery", callback_query_id=cb["id"], text="Anotado ✍️")
        except requests.RequestException:
            pass  # los clics de hace más de unos segundos ya no se pueden responder; no es grave
        _confirmar_en_mensaje(cb, oid, decision)
    return decisiones, nuevo


def _confirmar_en_mensaje(cb: dict, oid: str, decision: str):
    """Cambia los botones del mensaje original por la decisión registrada, para que veas que quedó
    anotada (se puede cambiar de opinión con el botón 'Cambiar')."""
    msg = cb.get("message") or {}
    if not msg.get("message_id"):
        return
    try:
        _tg("editMessageReplyMarkup", chat_id=msg["chat"]["id"], message_id=msg["message_id"],
            reply_markup={"inline_keyboard": [[
                {"text": f"{ETIQUETA_DECISION[decision]} · registrado", "callback_data": "x|"},
                {"text": "↩️ Cambiar", "callback_data": f"cambiar|{oid}"},
            ]]})
    except requests.RequestException:
        pass


def botones_decision(oid: str) -> dict:
    return {"inline_keyboard": [[
        {"text": "👍 Me interesa", "callback_data": f"si|{oid}"},
        {"text": "👎 Descartar", "callback_data": f"no|{oid}"},
        {"text": "✅ Postulé", "callback_data": f"ok|{oid}"},
    ]]}


def mostrar_chat_ids():
    """Ayuda para configurar: escribe algo a tu bot y ejecuta `python main.py --chat-id`."""
    for u in _tg("getUpdates").get("result", []):
        chat = (u.get("message") or {}).get("chat")
        if chat:
            print(f"chat_id={chat['id']}  ({chat.get('first_name', '')} {chat.get('username', '')})")


def mensaje_simple(texto: str):
    _tg("sendMessage", chat_id=os.environ["TELEGRAM_CHAT_ID"], text=texto)


# ---------------------------------------------------------------- Correo
def correo_activo() -> bool:
    return bool(os.getenv("EMAIL_USUARIO") and os.getenv("EMAIL_PASSWORD"))


def enviar_resumen_correo(items: list):
    """items: lista de (oferta, evaluacion). Usa Gmail con contraseña de aplicación."""
    if not items:
        return
    usuario = os.environ["EMAIL_USUARIO"]
    destino = os.getenv("EMAIL_DESTINO", usuario)
    bloques = []
    for o, ev in sorted(items, key=lambda x: -x[1].puntaje):
        txt = formatear(o, ev).replace("\n", "<br>")
        bloques.append(f"<div style='margin-bottom:18px;padding:10px;border-left:4px solid #888'>{txt}</div>")
    msg = MIMEText("<h2>Nuevas ofertas para ti</h2>" + "".join(bloques), "html", "utf-8")
    msg["Subject"] = f"🔎 {len(items)} ofertas nuevas que calzan con tu perfil"
    msg["From"] = usuario
    msg["To"] = destino
    with smtplib.SMTP_SSL(os.getenv("EMAIL_SMTP", "smtp.gmail.com"), 465, timeout=30) as s:
        s.login(usuario, os.environ["EMAIL_PASSWORD"])
        s.send_message(msg)
    log.info("Resumen enviado por correo")
