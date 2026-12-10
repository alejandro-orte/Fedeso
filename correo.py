"""Envío de correos (código de recuperación) por SMTP.

Configuración en Streamlit Cloud (Settings → Secrets) o en .streamlit/secrets.toml:

    [smtp]
    host = "smtp.proveedor.com"
    port = 587
    usuario = "usuario-smtp"
    clave = "clave-smtp"
    remitente = "FEDESO <no-responder@tu-dominio.com>"
"""
import re
import smtplib
import ssl
from email.message import EmailMessage

import streamlit as st

PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def correo_valido(texto: str) -> bool:
    return bool(PATRON_CORREO.match(texto or ""))


def smtp_configurado() -> bool:
    try:
        cfg = st.secrets["smtp"]
        return all(cfg[k] for k in ("host", "port", "usuario", "clave", "remitente"))
    except Exception:
        return False


def enviar_correo(destino: str, asunto: str, texto: str):
    cfg = st.secrets["smtp"]
    mensaje = EmailMessage()
    mensaje["From"] = cfg["remitente"]
    mensaje["To"] = destino
    mensaje["Subject"] = asunto
    mensaje.set_content(texto)
    with smtplib.SMTP(cfg["host"], int(cfg["port"]), timeout=15) as servidor:
        servidor.starttls(context=ssl.create_default_context())
        servidor.login(cfg["usuario"], cfg["clave"])
        servidor.send_message(mensaje)
