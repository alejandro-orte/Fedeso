import base64
import logging
import os
import secrets as cripto
import time
from datetime import date

import pandas as pd
import streamlit as st

import db
import logica as L
from correo import correo_valido, enviar_correo, smtp_configurado
from libro import hoja_a_tabla, hojas_disponibles
from seguridad import LimitadorIntentos, clave_es_valida, hash_password, verificar_password

log = logging.getLogger("fedeso")
MINUTOS_INACTIVIDAD = 20  # la sesión se cierra tras este tiempo sin actividad

# =========================================================
# CONFIGURACIÓN DE PÁGINA
# =========================================================
st.set_page_config(
    page_title="FEDESO - Fondo Empresarial de Solidaridad",
    page_icon="💰",
    layout="wide",
    initial_sidebar_state="expanded",
)

LINEAS_CREDITO = ["Crédito Express", "Crédito Ordinario", "Retanqueo Express", "Ordinario + Retanqueo"]
ESTADOS_SOLICITUD = ["Pendiente", "Aprobado", "Rechazado"]

# =========================================================
# ESTILOS CSS
# =========================================================
st.markdown("""
<style>
    header[data-testid="stHeader"],
    [data-testid="stHeaderToolbar"],
    [data-testid="stToolbar"],
    [data-testid="stDecoration"] {
        display: none !important;
        visibility: hidden !important;
    }
    #MainMenu { display: none !important; visibility: hidden !important; }
    footer { display: none !important; visibility: hidden !important; }
    [data-testid="stElementToolbar"] { display: none !important; }
    [data-testid="stSidebar"] {
        width: 340px !important;
        background-color: #f8fafc !important;
        border-right: 3px solid #cbd5e1 !important;
    }
    [data-testid="stSidebar"] .stButton > button {
        width: 100% !important;
        height: 56px !important;
        font-size: 1.10rem !important;
        font-weight: 700 !important;
        border-radius: 12px !important;
        margin-bottom: 8px !important;
        border: 2px solid #2563eb !important;
        background-color: #ffffff !important;
        color: #1e3a8a !important;
        box-shadow: 0 2px 6px rgba(0,0,0,0.06) !important;
        transition: all 0.2s ease !important;
    }
    [data-testid="stSidebar"] .stButton > button:hover {
        background-color: #2563eb !important;
        color: #ffffff !important;
        border-color: #1d4ed8 !important;
        transform: translateY(-2px);
    }
    [data-testid="stSidebar"] .stButton > button[kind="primary"] {
        border-color: #dc2626 !important;
        background-color: #fef2f2 !important;
        color: #991b1b !important;
    }
    [data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {
        background-color: #dc2626 !important;
        color: #ffffff !important;
    }
    .card {
        background-color: #ffffff;
        border-radius: 12px;
        padding: 22px;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.05);
        margin-bottom: 22px;
        border: 1px solid #e5e7eb;
    }
    .metric-container { display: flex; flex-direction: column; }
    .metric-label {
        font-size: 0.85rem;
        color: #6b7280;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        margin-bottom: 4px;
    }
    .metric-value { font-size: 1.35rem; font-weight: 800; color: #111827; }
    .status-tag-green {
        display: inline-block; background-color: #dcfce7; color: #15803d;
        padding: 6px 14px; border-radius: 20px; font-size: 0.90rem; font-weight: 800;
    }
    .status-tag-yellow {
        display: inline-block; background-color: #fef3c7; color: #b45309;
        padding: 6px 14px; border-radius: 20px; font-size: 0.90rem; font-weight: 800;
    }
    .status-tag-red {
        display: inline-block; background-color: #fee2e2; color: #b91c1c;
        padding: 6px 14px; border-radius: 20px; font-size: 0.90rem; font-weight: 800;
    }
    .status-tag-gray {
        display: inline-block; background-color: #e5e7eb; color: #374151;
        padding: 6px 14px; border-radius: 20px; font-size: 0.90rem; font-weight: 800;
    }
    .header-box {
        background: linear-gradient(135deg, #1e3a8a 0%, #2563eb 100%);
        color: white;
        padding: 20px 24px;
        border-radius: 12px;
        margin-bottom: 24px;
        box-shadow: 0 4px 10px rgba(30, 58, 138, 0.15);
    }
</style>
""", unsafe_allow_html=True)


# =========================================================
# UTILIDADES DE PRESENTACIÓN
# =========================================================
def get_image_base64(file_path):
    if os.path.exists(file_path):
        with open(file_path, "rb") as image_file:
            return f"data:image/png;base64,{base64.b64encode(image_file.read()).decode()}"
    return "https://raw.githubusercontent.com/alejandro-orte/Fedeso/main/fedeso%20imagen%20web.png"


LOGO_URL = get_image_base64("fedeso imagen web.png")


SILUETA_FOTO = "data:image/svg+xml;base64," + base64.b64encode(
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
    b'<rect width="120" height="120" fill="#e2e8f0"/>'
    b'<circle cx="60" cy="46" r="22" fill="#94a3b8"/>'
    b'<path d="M20 120c0-26 18-42 40-42s40 16 40 42z" fill="#94a3b8"/></svg>'
).decode()
TAMANO_MAX_FOTO = 2 * 1024 * 1024  # 2 MB


def html_foto(foto: str) -> str:
    """Círculo con la foto del usuario, o la silueta si no tiene foto."""
    src = foto or SILUETA_FOTO
    return (
        '<div style="text-align:center; margin-bottom:10px;">'
        f'<img src="{src}" alt="Foto de perfil" style="width:110px; height:110px; border-radius:50%; '
        'object-fit:cover; border:3px solid #2563eb;"></div>'
    )


def dinero(valor) -> str:
    return f"${valor:,.0f}"


def badge_cuota(estado) -> str:
    texto = str(estado).lower()
    if "pagad" in texto or "al dia" in texto or "al día" in texto:
        return "🟢 Pagado"
    if "mora" in texto or "atras" in texto:
        return "🔴 En Mora"
    if "pendiente" in texto or "curso" in texto:
        return "🟡 Pendiente"
    return str(estado)


BADGES_CREDITO = {
    "finalizado": '<span class="status-tag-green">🟢 Finalizado</span>',
    "mora": '<span class="status-tag-red">🔴 En Mora</span>',
    "pendiente": '<span class="status-tag-yellow">🟡 Pendiente</span>',
    "al_dia": '<span class="status-tag-green">🟢 Al día</span>',
    "sin_plan": '<span class="status-tag-gray">Sin plan de pagos</span>',
}


@st.cache_resource(show_spinner=False)
def get_limitador():
    # cache_resource: el contador de intentos sobrevive a los reruns de Streamlit.
    return LimitadorIntentos()


@st.cache_resource(show_spinner=False)
def get_limitador_recuperacion():
    # Máximo 3 solicitudes de código por cédula cada 30 minutos.
    return LimitadorIntentos(max_intentos=3, ventana=30 * 60)


MINUTOS_CODIGO = 10
MAX_INTENTOS_CODIGO = 5


def bloque_recuperacion():
    """'¿Olvidó su contraseña?': código por correo, o aviso para pedirlo al administrador."""
    with st.expander("¿Olvidó su contraseña?"):
        if not smtp_configurado():
            st.info("La recuperación por correo aún no está activa. Comuníquese con el administrador del fondo; "
                    "él le asignará una contraseña temporal y al ingresar deberá crear una nueva.")
            return
        st.caption("Escriba su cédula. Si tiene un correo registrado, le enviaremos un código de 6 dígitos. "
                   "Si no tiene correo, comuníquese con el administrador del fondo.")
        paso = st.session_state.get("rec_paso", 1)

        if paso == 1:
            cedula = st.text_input("Usuario (Cédula)", key="rec_cedula").strip().lower()
            if st.button("📧 Enviar código", key="btn_rec_enviar", use_container_width=True):
                if not cedula:
                    st.warning("Escriba su cédula.")
                else:
                    limitador = get_limitador_recuperacion()
                    espera = limitador.segundos_bloqueado("rec:" + cedula)
                    if espera:
                        st.error(f"Demasiadas solicitudes. Intente de nuevo en {espera // 60 + 1} minuto(s).")
                    else:
                        limitador.registrar_fallo("rec:" + cedula)
                        try:
                            datos = db.datos_recuperacion(cedula)
                            if datos and datos["correo"]:
                                codigo = f"{cripto.randbelow(10**6):06d}"
                                db.iniciar_recuperacion(cedula, hash_password(codigo), MINUTOS_CODIGO)
                                enviar_correo(
                                    datos["correo"],
                                    "Código para recuperar su contraseña - FEDESO",
                                    f"Su código de recuperación es {codigo}. Vence en {MINUTOS_CODIGO} minutos.\n"
                                    "Si usted no lo pidió, ignore este mensaje.",
                                )
                        except Exception as e:
                            # No se le dice al usuario si la cédula existe o si el correo falló.
                            log.error("No se pudo enviar el código de recuperación: %r", e)
                        st.session_state["rec_paso"] = 2
                        st.session_state["rec_usuario"] = cedula
                        st.rerun()

        else:
            cedula = st.session_state.get("rec_usuario", "")
            st.write(f"Código enviado para el usuario **{cedula}**, si tiene correo registrado.")
            codigo_in = st.text_input("Código recibido (6 dígitos)", key="rec_codigo").strip()
            nueva = st.text_input("Nueva contraseña (mínimo 8 caracteres)", type="password", key="rec_nueva").strip()
            repetir = st.text_input("Repita la nueva contraseña", type="password", key="rec_repetir").strip()
            recuperado = False
            col_a, col_b = st.columns(2)
            if col_a.button("✅ Cambiar contraseña", key="btn_rec_cambiar", use_container_width=True):
                if not codigo_in or not nueva:
                    st.warning("Complete todos los campos.")
                elif not clave_es_valida(nueva):
                    st.warning("La nueva contraseña debe tener al menos 8 caracteres.")
                elif nueva != repetir:
                    st.error("Las contraseñas no coinciden.")
                else:
                    try:
                        datos = db.datos_recuperacion(cedula)
                        if not datos or not datos["vigente"] or not datos["recup_hash"]:
                            st.error("El código no es válido o ya venció. Pida uno nuevo.")
                        elif datos["recup_intentos"] >= MAX_INTENTOS_CODIGO:
                            st.error("Demasiados intentos con este código. Pida uno nuevo.")
                        elif not verificar_password(codigo_in, datos["recup_hash"]):
                            db.sumar_intento_recuperacion(cedula)
                            st.error("El código es incorrecto.")
                        else:
                            db.terminar_recuperacion(cedula, hash_password(nueva))
                            recuperado = True
                    except Exception as e:
                        mensaje_db_error(e)
            if col_b.button("↩️ Pedir otro código", key="btn_rec_otro", use_container_width=True):
                st.session_state["rec_paso"] = 1
                st.rerun()
            if recuperado:
                st.session_state["rec_paso"] = 1
                st.session_state["msg_login"] = "Contraseña cambiada. Ya puede ingresar con su nueva contraseña."
                st.rerun()
        if "msg_login" in st.session_state:
            st.success(st.session_state.pop("msg_login"))


def mensaje_db_error(e: Exception):
    # El detalle técnico se registra en el servidor; al usuario solo se le muestra un aviso genérico.
    # El administrador sí ve el detalle para poder diagnosticar.
    log.error("Error de base de datos: %r", e)
    st.error("No se pudo completar la operación. Intente de nuevo; si sigue fallando, avise al administrador.")
    if st.session_state.get("rol") == "admin":
        st.caption(f"Detalle técnico (solo administrador): {e}")


# =========================================================
# CONTROL DE SESIÓN
# =========================================================
if "autenticado" not in st.session_state:
    st.session_state["autenticado"] = False
    st.session_state["usuario"] = ""
    st.session_state["nombre"] = ""
    st.session_state["rol"] = "asociado"
if "pantalla" not in st.session_state:
    st.session_state["pantalla"] = "dashboard"

# Cierre automático por inactividad
if st.session_state["autenticado"]:
    ahora = time.time()
    ultima = st.session_state.get("ultima_actividad", ahora)
    if ahora - ultima > MINUTOS_INACTIVIDAD * 60:
        st.session_state["autenticado"] = False
        st.session_state["usuario"] = ""
        st.session_state["nombre"] = ""
        st.session_state["rol"] = "asociado"
        st.session_state["pantalla"] = "dashboard"
        st.session_state["aviso_sesion"] = f"Su sesión se cerró por {MINUTOS_INACTIVIDAD} minutos de inactividad. Ingrese de nuevo."
    else:
        st.session_state["ultima_actividad"] = ahora
if "aviso_sesion" in st.session_state:
    st.info(st.session_state.pop("aviso_sesion"))

# =========================================================
# LOGIN
# =========================================================
if not st.session_state["autenticado"]:
    col_a, col_b, col_c = st.columns([1, 2, 1])
    with col_b:
        st.write("")
        st.write("")
        st.markdown(
            f"""<div style="text-align: center;"><img src="{LOGO_URL}" width="200"></div>""",
            unsafe_allow_html=True,
        )
        with st.form("login_form"):
            st.subheader("🔑 Iniciar Sesión")
            user_input = st.text_input("Usuario (Cédula)").strip().lower()
            pass_input = st.text_input("Contraseña", type="password").strip()
            submit = st.form_submit_button("Ingresar a mi Fondo", use_container_width=True)

            if submit:
                if not user_input or not pass_input:
                    st.warning("Por favor ingrese usuario y contraseña.")
                else:
                    limitador = get_limitador()
                    espera = limitador.segundos_bloqueado(user_input)
                    entrar = None
                    if espera:
                        st.error(f"Demasiados intentos fallidos. Espere {espera // 60 + 1} minuto(s) e intente de nuevo.")
                    else:
                        try:
                            with st.spinner("Verificando credenciales..."):
                                u = db.get_usuario(user_input)
                            if u and verificar_password(pass_input, u["contrasena"]):
                                entrar = u
                                limitador.limpiar(user_input)
                            else:
                                limitador.registrar_fallo(user_input)
                                st.error("Usuario o contraseña incorrectos.")
                        except Exception as e:
                            mensaje_db_error(e)
                    if entrar:
                        st.session_state["autenticado"] = True
                        st.session_state["usuario"] = entrar["usuario"]
                        st.session_state["nombre"] = entrar["nombre"] or entrar["usuario"]
                        st.session_state["rol"] = entrar["rol"]
                        st.session_state["ultima_actividad"] = time.time()
                        st.session_state["forzar_cambio"] = bool(entrar["debe_cambiar"])
                        st.rerun()
        bloque_recuperacion()

# =========================================================
# APLICACIÓN (usuario autenticado)
# =========================================================
else:
    if st.session_state.get("forzar_cambio"):
        st.markdown("<h3 style='color:#1e3a8a;'>🔐 Cree su nueva contraseña</h3>", unsafe_allow_html=True)
        st.warning("Por seguridad, debe cambiar la contraseña temporal antes de continuar.")
        with st.form("form_cambio_obligatorio"):
            nueva_obl = st.text_input("Nueva contraseña (mínimo 8 caracteres)", type="password").strip()
            repetir_obl = st.text_input("Repita la nueva contraseña", type="password").strip()
            guardar_obl = st.form_submit_button("Guardar nueva contraseña", use_container_width=True)
        cambiado_obl = False
        if guardar_obl:
            if not clave_es_valida(nueva_obl):
                st.error("La contraseña debe tener al menos 8 caracteres.")
            elif nueva_obl != repetir_obl:
                st.error("Las contraseñas no coinciden.")
            else:
                try:
                    actual_obl = db.get_usuario(st.session_state["usuario"])
                    if actual_obl and verificar_password(nueva_obl, actual_obl["contrasena"]):
                        st.error("La nueva contraseña no puede ser igual a la temporal.")
                    else:
                        db.cambiar_contrasena(st.session_state["usuario"], hash_password(nueva_obl))
                        cambiado_obl = True
                except Exception as e:
                    mensaje_db_error(e)
        if st.button("Cerrar sesión", key="btn_logout_obl"):
            for clave in ["autenticado", "usuario", "nombre", "rol", "pantalla", "forzar_cambio"]:
                st.session_state.pop(clave, None)
            st.rerun()
        if cambiado_obl:
            st.session_state["forzar_cambio"] = False
            st.session_state["msg_pwd"] = "Contraseña cambiada correctamente."
            st.rerun()
        st.stop()

    if "msg_pwd" in st.session_state:
        st.success(st.session_state.pop("msg_pwd"))

    with st.sidebar:
        st.markdown(
            f"""
            <div style="text-align: center; padding: 10px 0;">
                <img src="{LOGO_URL}" width="160"><br><br>
                <div style="background-color: #ffffff; padding: 14px; border-radius: 10px; border: 1px solid #cbd5e1; margin-bottom: 15px;">
                    <span style="font-size: 0.85rem; color: #6b7280; font-weight: 600;">Bienvenido(a)</span><br>
                    <strong style="color: #111827; font-size: 1.1rem;">👤 {st.session_state['nombre']}</strong><br>
                    <small style="color: #2563eb; font-weight: 700;">Rol: {st.session_state['rol'].capitalize()}</small>
                </div>
            </div>
            <div style="background-color: #e0f2fe; border-left: 5px solid #0284c7; padding: 10px 12px; border-radius: 8px; margin-bottom: 16px;">
                <strong style="color: #0369a1; font-size: 0.95rem;">📌 MENÚ DE NAVEGACIÓN</strong><br>
                <span style="color: #0c4a6e; font-size: 0.85rem;">Toque cualquier botón para cambiar de sección:</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # ---- Foto de perfil ----
        try:
            foto_actual = db.get_foto(st.session_state["usuario"])
        except Exception:
            foto_actual = ""
        st.markdown(html_foto(foto_actual), unsafe_allow_html=True)
        with st.expander("📷 Cambiar mi foto"):
            archivo = st.file_uploader("Foto (JPG o PNG, máximo 2 MB)", type=["jpg", "jpeg", "png"],
                                       key="uploader_foto")
            col_g, col_q = st.columns(2)
            foto_guardada = False
            if col_g.button("💾 Guardar", key="btn_guardar_foto", use_container_width=True,
                            disabled=archivo is None):
                if archivo.size > TAMANO_MAX_FOTO:
                    st.error("La foto supera 2 MB. Elija una imagen más pequeña.")
                else:
                    contenido = archivo.getvalue()
                    # Se revisa el contenido real del archivo, no solo la extensión que dice el navegador.
                    if contenido.startswith(b"\x89PNG\r\n\x1a\n"):
                        mime = "image/png"
                    elif contenido.startswith(b"\xff\xd8\xff"):
                        mime = "image/jpeg"
                    else:
                        mime = None
                    if mime is None:
                        st.error("El archivo no es una imagen JPG o PNG válida.")
                    else:
                        try:
                            datos = base64.b64encode(contenido).decode()
                            db.guardar_foto(st.session_state["usuario"], f"data:{mime};base64,{datos}")
                            foto_guardada = True
                        except Exception as e:
                            mensaje_db_error(e)
            foto_quitada = False
            if col_q.button("🗑️ Quitar", key="btn_quitar_foto", use_container_width=True,
                            disabled=not foto_actual):
                try:
                    db.guardar_foto(st.session_state["usuario"], "")
                    foto_quitada = True
                except Exception as e:
                    mensaje_db_error(e)
            if foto_guardada or foto_quitada:
                st.session_state["msg_foto"] = "Foto actualizada." if foto_guardada else "Foto quitada."
                st.rerun()
            if "msg_foto" in st.session_state:
                st.success(st.session_state.pop("msg_foto"))

        # ---- Cambiar mi contraseña ----
        with st.expander("🔐 Cambiar mi contraseña"):
            vol_actual = st.text_input("Contraseña actual", type="password", key="vol_actual").strip()
            vol_nueva = st.text_input("Nueva contraseña (mínimo 8 caracteres)", type="password", key="vol_nueva").strip()
            vol_repetir = st.text_input("Repita la nueva contraseña", type="password", key="vol_repetir").strip()
            cambio_voluntario = False
            if st.button("💾 Cambiar contraseña", key="btn_cambiar_pwd", use_container_width=True):
                if not vol_actual or not vol_nueva:
                    st.warning("Complete todos los campos.")
                elif not clave_es_valida(vol_nueva):
                    st.warning("La nueva contraseña debe tener al menos 8 caracteres.")
                elif vol_nueva != vol_repetir:
                    st.error("Las contraseñas nuevas no coinciden.")
                else:
                    try:
                        actual_vol = db.get_usuario(st.session_state["usuario"])
                        if not (actual_vol and verificar_password(vol_actual, actual_vol["contrasena"])):
                            st.error("La contraseña actual no es correcta.")
                        elif verificar_password(vol_nueva, actual_vol["contrasena"]):
                            st.error("La nueva contraseña debe ser distinta a la actual.")
                        else:
                            db.cambiar_contrasena(st.session_state["usuario"], hash_password(vol_nueva))
                            cambio_voluntario = True
                    except Exception as e:
                        mensaje_db_error(e)
            if cambio_voluntario:
                st.session_state["msg_pwd"] = "Contraseña cambiada correctamente."
                st.rerun()

        # ---- Mi correo de recuperación ----
        with st.expander("📧 Mi correo de recuperación"):
            correo_actual = db.datos_recuperacion(st.session_state["usuario"])
            correo_actual = correo_actual.get("correo") if correo_actual else ""
            mi_correo = st.text_input("Correo", value=correo_actual, key="mi_correo").strip()
            if st.button("💾 Guardar correo", key="btn_guardar_correo", use_container_width=True):
                if mi_correo and not correo_valido(mi_correo):
                    st.warning("El correo no es válido.")
                else:
                    try:
                        db.guardar_correo(st.session_state["usuario"], mi_correo)
                        st.success("Correo guardado.")
                    except Exception as e:
                        mensaje_db_error(e)

        pantalla = st.session_state["pantalla"]
        opciones_menu = [
            ("dashboard", "📊 Mi Estado de Cuenta", "btn_dashboard"),
            ("subir_comprobante", "📩 Notificar Pago", "btn_subir_side"),
            ("simulador", "🧮 Simulador de Crédito", "btn_simulador"),
            ("solicitud", "📝 Solicitud de Crédito", "btn_solicitud"),
        ]
        for clave, texto, key in opciones_menu:
            etiqueta = f"▶️ {texto}" if pantalla == clave else texto
            if st.button(etiqueta, use_container_width=True, key=key):
                st.session_state["pantalla"] = clave
                st.rerun()

        if st.session_state["rol"] == "admin":
            st.divider()
            etiqueta = "▶️ 🛠️ Panel de Administración" if pantalla == "admin" else "🛠️ Panel de Administración"
            if st.button(etiqueta, use_container_width=True, key="btn_admin"):
                st.session_state["pantalla"] = "admin"
                st.rerun()

        st.divider()
        st.write("")
        if st.button("🚪 Cerrar Sesión", type="primary", use_container_width=True, key="btn_logout"):
            for clave in ["autenticado", "usuario", "nombre", "rol", "pantalla"]:
                st.session_state.pop(clave, None)
            st.rerun()

    st.markdown(
        """
        <div class="header-box" style="display: flex; justify-content: space-between; align-items: center;">
            <div>
                <h2 style="margin:0; color:white; font-size: 1.7rem; font-weight:800;">FEDESO</h2>
                <span style="font-size: 1rem; opacity: 0.95;">Fondo Empresarial de Solidaridad</span>
            </div>
            <div style="text-align: right;">
                <span style="font-size: 0.95rem; font-weight: 600; opacity: 0.9;">Portal de Asociados</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    usuario = st.session_state["usuario"]

    # -----------------------------------------------------
    # 1. ESTADO DE CUENTA
    # -----------------------------------------------------
    if st.session_state["pantalla"] == "dashboard":
        st.markdown('<h3 style="color:#1e3a8a; margin-bottom: 20px;">Mi Estado de Cuenta FEDESO</h3>', unsafe_allow_html=True)

        col_btn_dash, _ = st.columns([1.5, 1])
        with col_btn_dash:
            if st.button("📩 Notificar Pago de Cuota Realizado", type="primary", use_container_width=True, key="btn_subir_main"):
                st.session_state["pantalla"] = "subir_comprobante"
                st.rerun()
        st.write("")

        try:
            estado_f = db.get_estado_fondo()
        except Exception as e:
            mensaje_db_error(e)
            estado_f = None

        if estado_f:
            corte_txt = estado_f["fecha_corte"] or "sin fecha"
            vence_txt = estado_f["cdt_vence"] or "sin fecha"
            st.markdown(f"""
            <div class="card">
                <h4 style="margin-top:0; color:#1e3a8a; font-weight:700; border-bottom: 1px solid #e5e7eb; padding-bottom: 12px; margin-bottom: 16px;">
                    🏦 ESTADO DE CUENTA DEL FONDO (corte {corte_txt})
                </h4>
                <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px;">
                    <div class="metric-container">
                        <span class="metric-label">Saldo en cuenta</span>
                        <span class="metric-value">{dinero(estado_f['saldo_cuenta'])}</span>
                    </div>
                    <div class="metric-container">
                        <span class="metric-label">Pagos recibidos para el mes siguiente</span>
                        <span class="metric-value">{dinero(estado_f['abonos_siguiente_mes'])}
                            <span style="font-size:0.95rem; font-weight:normal; color:#6b7280;">de {estado_f['abonos_num']} asociados</span></span>
                    </div>
                    <div class="metric-container">
                        <span class="metric-label">Préstamos de asociados</span>
                        <span class="metric-value">{dinero(estado_f['prestamos_total'])}
                            <span style="font-size:0.95rem; font-weight:normal; color:#6b7280;">({estado_f['prestamos_num']} préstamos)</span></span>
                    </div>
                    <div class="metric-container">
                        <span class="metric-label">CDT vigente</span>
                        <span class="metric-value">{dinero(estado_f['cdt_monto'])}
                            <span style="font-size:0.95rem; font-weight:normal; color:#6b7280;">hasta {vence_txt}</span></span>
                    </div>
                </div>
            </div>
            """, unsafe_allow_html=True)

        try:
            ahorro_pagina = db.ahorro_total(usuario)
        except Exception as e:
            mensaje_db_error(e)
            ahorro_pagina = 0.0
        st.markdown(f"""
        <div class="card">
            <div class="metric-container">
                <span class="metric-label">Mi ahorro acumulado</span>
                <span class="metric-value" style="color:#15803d;">{dinero(ahorro_pagina)}</span>
            </div>
        </div>
        """, unsafe_allow_html=True)

        try:
            avales = db.creditos_como_codeudor(usuario)
        except Exception as e:
            mensaje_db_error(e)
            avales = []
        for av in avales:
            st.markdown(f"""
            <div class="card" style="border-left: 6px solid #b45309;">
                <h4 style="margin-top:0; color:#92400e; font-weight:700;">🤝 USTED ES CODEUDOR</h4>
                <p style="margin:0 0 6px 0;">Es codeudor de <strong>{av['nombre']}</strong> (cédula {av['usuario']}),
                   crédito {av['linea']}. Saldo pendiente del titular: <strong>{dinero(av['saldo'])}</strong>.</p>
                <p style="margin:0; color:#6b7280;">Mientras ese crédito esté vigente, usted no puede solicitar un nuevo crédito.</p>
            </div>
            """, unsafe_allow_html=True)

        try:
            solicitudes_mias = db.solicitudes_de_usuario(usuario)
        except Exception as e:
            mensaje_db_error(e)
            solicitudes_mias = []
        if "msg_recibi" in st.session_state:
            st.success(st.session_state.pop("msg_recibi"))
        if solicitudes_mias:
            def _estado_txt(s_):
                if s_["estado"] == "Aprobado" and not s_["recibido"]:
                    return "Aprobado · falta confirmar que recibió el dinero"
                if s_["estado"] == "Aprobado":
                    return "Aprobado y recibido"
                return s_["estado"]
            filas_sol = "".join(
                f"<tr><td style='padding:8px;'>{s_['fecha']}</td>"
                f"<td style='padding:8px;'>{s_['linea_credito']}</td>"
                f"<td style='padding:8px; text-align:right;'>{dinero(s_['valor_solicitado'])}</td>"
                f"<td style='padding:8px; text-align:center;'>{s_['numero_cuotas']}</td>"
                f"<td style='padding:8px;'><strong>{_estado_txt(s_)}</strong></td></tr>"
                for s_ in solicitudes_mias)
            st.markdown(f"""
            <div class="card">
                <h4 style="margin-top:0; color:#1e3a8a; font-weight:700; border-bottom: 1px solid #e5e7eb; padding-bottom: 12px; margin-bottom: 16px;">
                    📝 MIS SOLICITUDES DE CRÉDITO
                </h4>
                <table style="width:100%; border-collapse:collapse; font-size:0.95rem;">
                    <thead><tr style="color:#6b7280; text-align:left; border-bottom:1px solid #e5e7eb;">
                        <th style="padding:8px;">Fecha</th><th style="padding:8px;">Línea</th>
                        <th style="padding:8px; text-align:right;">Valor</th><th style="padding:8px; text-align:center;">Cuotas</th>
                        <th style="padding:8px;">Estado</th></tr></thead>
                    <tbody>{filas_sol}</tbody>
                </table>
            </div>
            """, unsafe_allow_html=True)

        por_confirmar = [s_ for s_ in solicitudes_mias if s_["estado"] == "Aprobado" and not s_["recibido"]]
        confirmo_ok = False
        for s_ in por_confirmar:
            st.warning(f"Su solicitud de {s_['linea_credito']} por {dinero(s_['valor_solicitado'])} fue aprobada. "
                       "Cuando reciba el dinero, confirme aquí.")
            if st.button("✅ Ya recibí el dinero", key=f"btn_recibi_{s_['id']}", type="primary"):
                try:
                    db.confirmar_recepcion(int(s_["id"]), usuario)
                    st.session_state["msg_recibi"] = "Recepción confirmada. Su crédito ya quedó actualizado."
                    confirmo_ok = True
                except ValueError as e:
                    st.error(str(e))
                except Exception as e:
                    mensaje_db_error(e)
                break
        if confirmo_ok:
            st.rerun()

        try:
            with st.spinner("Cargando tu información..."):
                prestamo = db.get_prestamo(usuario)
                plan = db.get_plan(usuario)

            if not prestamo:
                st.info("Aún no tienes un préstamo registrado en el fondo.")
            else:
                estado = L.estado_credito(plan, date.today())
                badge = BADGES_CREDITO.get(estado, BADGES_CREDITO["al_dia"])
                tasa_pct = prestamo["tasa_mv"] * 100
                st.markdown(f"""
                <div class="card">
                    <div style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #e5e7eb; padding-bottom: 12px; margin-bottom: 16px;">
                        <h4 style="margin:0; color:#1e3a8a; font-weight:700;">📊 RESUMEN DE PRÉSTAMO</h4>
                        <span style="font-size: 0.95rem; color:#4b5563;">Asociado: <strong>{st.session_state['nombre']}</strong></span>
                    </div>
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 16px;">
                        <div class="metric-container">
                            <span class="metric-label">Monto del Préstamo</span>
                            <span class="metric-value">{dinero(prestamo['monto'])}</span>
                        </div>
                        <div class="metric-container">
                            <span class="metric-label">Plazo (Meses)</span>
                            <span class="metric-value">{prestamo['plazo']} meses</span>
                        </div>
                        <div class="metric-container">
                            <span class="metric-label">Tasa M.V.</span>
                            <span class="metric-value">{tasa_pct:.2f}%</span>
                        </div>
                        <div class="metric-container">
                            <span class="metric-label">Cuota Mensual</span>
                            <span class="metric-value" style="color:#1e3a8a;">{dinero(prestamo['cuota'])}</span>
                        </div>
                        <div class="metric-container">
                            <span class="metric-label">Tasa Efectiva Anual</span>
                            <span class="metric-value">{((1 + prestamo["tasa_mv"]) ** 12 - 1) * 100:.2f}%</span>
                        </div>
                        <div class="metric-container">
                            <span class="metric-label">Estado del Crédito</span>
                            <div style="margin-top: 4px;">{badge}</div>
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)

                linea_txt = prestamo.get("linea_credito") or "Sin registrar"
                codeudor_txt = "No tiene codeudor"
                if prestamo.get("codeudor"):
                    datos_cod = db.get_usuario(prestamo["codeudor"])
                    nombre_cod = (datos_cod["nombre"] if datos_cod and datos_cod.get("nombre") else prestamo["codeudor"])
                    codeudor_txt = f"{nombre_cod} (cédula {prestamo['codeudor']})"
                st.markdown(f"""
                <div class="card">
                    <h4 style="margin-top:0; color:#1e3a8a; font-weight:700; border-bottom: 1px solid #e5e7eb; padding-bottom: 12px; margin-bottom: 16px;">
                        🏷️ TIPO DE CRÉDITO Y CODEUDOR
                    </h4>
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px;">
                        <div class="metric-container">
                            <span class="metric-label">Línea de crédito</span>
                            <span class="metric-value">{linea_txt}</span>
                        </div>
                        <div class="metric-container">
                            <span class="metric-label">Codeudor</span>
                            <span class="metric-value" style="font-size: 1.05rem;">{codeudor_txt}</span>
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)

                cuotas = [r for r in plan if r["cuota_num"] > 0]
                total_cuotas = len(cuotas)
                pagadas = [r for r in cuotas if str(r["estado"]).lower() in L.ESTADOS_PAGADO]
                num_pagadas = len(pagadas)
                prox = L.cuota_actual(plan)
                prox_txt = f"Cuota #{prox['cuota_num']} ({prox['mes_anio']})" if prox else "🎉 Completado"
                if pagadas:
                    saldo_est = max(pagadas, key=lambda r: r["cuota_num"])["saldo"]
                else:
                    saldo_est = next((r["saldo"] for r in plan if r["cuota_num"] == 0), prestamo["monto"])
                pct = (num_pagadas / total_cuotas * 100) if total_cuotas else 0.0

                st.markdown(f"""
                <div class="card">
                    <h4 style="margin-top:0; color:#1e3a8a; font-weight:700; border-bottom: 1px solid #e5e7eb; padding-bottom: 12px; margin-bottom: 16px;">
                        📊 ESTADO DE PAGOS Y PROGRESO
                    </h4>
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin-bottom: 16px;">
                        <div class="metric-container">
                            <span class="metric-label">Progreso de Pago</span>
                            <span class="metric-value">{num_pagadas} <span style="font-size:0.95rem; font-weight:normal; color:#6b7280;">de {total_cuotas} cuotas</span></span>
                        </div>
                        <div class="metric-container">
                            <span class="metric-label">Próximo Mes a Pagar</span>
                            <span class="metric-value" style="font-size: 1.2rem; color: #b45309;">{prox_txt}</span>
                        </div>
                        <div class="metric-container">
                            <span class="metric-label">Saldo Pendiente Estimado</span>
                            <span class="metric-value">{dinero(saldo_est)}</span>
                        </div>
                    </div>
                    <div>
                        <div style="display: flex; justify-content: space-between; font-size: 0.90rem; color: #4b5563; font-weight: 700; margin-bottom: 6px;">
                            <span>Progreso Actual de Amortización</span>
                            <span>{pct:.1f}% Pagado</span>
                        </div>
                        <div style="background-color: #e5e7eb; border-radius: 10px; height: 12px; width: 100%; overflow: hidden;">
                            <div style="background-color: #2563eb; width: {pct}%; height: 100%; border-radius: 10px;"></div>
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)

                st.markdown('<h4 style="color:#1e3a8a; margin-top:25px; margin-bottom:10px;">📅 PLAN DE PAGOS (AMORTIZACIONES)</h4>', unsafe_allow_html=True)
                tabla = pd.DataFrame(plan)[["cuota_num", "mes_anio", "intereses", "capital", "saldo", "estado"]]
                tabla["estado"] = tabla["estado"].apply(badge_cuota)
                tabla = tabla.rename(columns={
                    "cuota_num": "Nº", "mes_anio": "Mes/Año", "intereses": "Intereses",
                    "capital": "Capital", "saldo": "Saldo", "estado": "Estado de Pago",
                })
                st.dataframe(
                    tabla.style.format({"Intereses": "${:,.0f}", "Capital": "${:,.0f}", "Saldo": "${:,.0f}"}),
                    use_container_width=True,
                    hide_index=True,
                )

        except Exception as e:
            mensaje_db_error(e)

    # -----------------------------------------------------
    # 2. NOTIFICAR PAGO
    # -----------------------------------------------------
    elif st.session_state["pantalla"] == "subir_comprobante":
        st.markdown('<h3 style="color:#1e3a8a; margin-bottom: 20px;">📩 Notificar Pago Realizado</h3>', unsafe_allow_html=True)
        try:
            plan = db.get_plan(usuario)
        except Exception as e:
            mensaje_db_error(e)
            plan = []

        opciones = [
            f"Cuota #{r['cuota_num']} ({r['mes_anio']}) - Estado actual: {r['estado']}"
            for r in plan if r["cuota_num"] > 0
        ] or ["General / Cuota Mes Actual"]

        st.markdown("""
        <div class="card" style="background-color: #f0fdf4; border-color: #bbf7d0;">
            <p style="color: #166534; font-size: 1.05rem; font-weight: 700; margin:0;">
                📌 Seleccione la cuota realizada y presione el botón para notificar directamente al administrador con un solo clic.
            </p>
        </div>
        """, unsafe_allow_html=True)

        with st.form("form_notificar_pago"):
            cuota_seleccionada = st.selectbox("1. Seleccione la cuota que notifica:", opciones)
            comentarios = st.text_input("2. Observaciones adicionales o N° de transferencia (Opcional):").strip()
            submit_comp = st.form_submit_button("📩 Confirmar y Notificar Pago al Administrador", use_container_width=True)

            if submit_comp:
                resultado = None
                try:
                    with st.spinner("Enviando notificación al administrador..."):
                        resultado = db.insertar_comprobante(
                            usuario, st.session_state["nombre"], cuota_seleccionada,
                            comentarios if comentarios else "Notificación rápida",
                        )
                except Exception as e:
                    mensaje_db_error(e)
                if resultado == "creado":
                    st.success("✅ ¡Notificación de pago enviada correctamente! El administrador la verificará y actualizará la cuota.")
                elif resultado == "pendiente_existente":
                    st.warning("Ya tiene una notificación pendiente para esta cuota. Espere a que el administrador la verifique; no es necesario enviarla de nuevo.")
                elif resultado == "cuota_pagada":
                    st.warning("Esta cuota ya aparece como pagada. Si cree que es un error, comuníquese con el administrador.")

    # -----------------------------------------------------
    # 3. SIMULADOR
    # -----------------------------------------------------
    elif st.session_state["pantalla"] == "simulador":
        st.markdown('<h3 style="color:#1e3a8a; margin-bottom: 20px;">🧮 Simulador de Crédito FEDESO</h3>', unsafe_allow_html=True)
        st.markdown(f"""
        <div class="card" style="background-color: #eff6ff; border-color: #bfdbfe;">
            <span style="color: #1e40af; font-size: 1rem;">💡 <strong>CALCULADORA DE CUOTAS:</strong> Diseña tu plan de crédito ideal. Tasa de interés aplicada: <strong>{L.TASA_EA_FONDO * 100:.2f}% E.A.</strong> ({L.TASA_MENSUAL_DEFAULT * 100:.4f}% mensual vencido)</span>
        </div>
        """, unsafe_allow_html=True)

        col_monto, col_plazo = st.columns(2)
        with col_monto:
            monto_sim = st.number_input("Monto del préstamo ($)", min_value=100000, max_value=100000000,
                                        value=5000000, step=500000, format="%d")
        with col_plazo:
            plazo_sim = st.number_input("Plazo deseado (Meses)", min_value=1, max_value=120, value=24, step=1)

        n = int(plazo_sim)
        primera = L.sumar_meses(date.today().replace(day=1), 1)
        cuota_sim, plan_sim = L.generar_plan(float(monto_sim), n, L.TASA_MENSUAL_DEFAULT, primera)
        fin = L.sumar_meses(primera, n - 1)
        fecha_fin_str = f"{L.MESES_LARGOS[fin.month - 1]} de {fin.year}"

        st.markdown(f"""
        <div class="card" style="background-color: #f8fafc; border-left: 5px solid #2563eb;">
            <h4 style="margin-top:0; color:#1e3a8a; font-weight:700; border-bottom: 1px solid #e2e8f0; padding-bottom: 8px;">📊 RESULTADO DE LA SIMULACIÓN</h4>
            <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin-top: 12px;">
                <div class="metric-container">
                    <span class="metric-label">Cuota Mensual Estimada</span>
                    <span class="metric-value" style="color:#2563eb; font-size: 1.5rem;">{dinero(cuota_sim)}</span>
                </div>
                <div class="metric-container">
                    <span class="metric-label">Fecha de Finalización</span>
                    <span class="metric-value" style="font-size: 1.15rem;">{fecha_fin_str}</span>
                </div>
                <div class="metric-container">
                    <span class="metric-label">Total a Pagar Estimado</span>
                    <span class="metric-value">{dinero(cuota_sim * n)}</span>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown('<h4 style="color:#1e3a8a; margin-top:20px; margin-bottom:10px;">📅 PROYECCIÓN PASO A PASO</h4>', unsafe_allow_html=True)
        cronograma = pd.DataFrame([
            {"Nº": r["cuota_num"], "Mes/Año": r["mes_anio"],
             "Cuota Fija": r["intereses"] + r["capital"], "Intereses": r["intereses"],
             "Capital": r["capital"], "Saldo Restante": r["saldo"]}
            for r in plan_sim if r["cuota_num"] > 0
        ])
        st.dataframe(
            cronograma.style.format({"Cuota Fija": "${:,.0f}", "Intereses": "${:,.0f}",
                                     "Capital": "${:,.0f}", "Saldo Restante": "${:,.0f}"}),
            use_container_width=True,
            hide_index=True,
        )
        st.write("")
        if st.button("📝 Solicitar este Crédito", type="primary", use_container_width=True):
            st.session_state["pantalla"] = "solicitud"
            st.rerun()

    # -----------------------------------------------------
    # 4. SOLICITUD DE CRÉDITO
    # -----------------------------------------------------
    elif st.session_state["pantalla"] == "solicitud":
        st.markdown('<h3 style="color:#1e3a8a; margin-bottom: 20px;">📝 Solicitud de Crédito</h3>', unsafe_allow_html=True)

        st.markdown(f"""
        <div class="card" style="background-color: #f8fafc; border-left: 5px solid #2563eb; margin-bottom: 20px;">
            <div style="margin-bottom: 15px;">
                <strong style="color: #1e3a8a; font-size: 1.05rem;">LÍNEAS DE CRÉDITO</strong><br>
                <hr style="margin: 5px 0; border: none; border-top: 1px solid #cbd5e1; width: 30%;">
                <ul style="margin-top: 5px; color: #334155; font-size: 0.95rem;">
                    <li><strong>Crédito Express:</strong> Hasta el 100% de su ahorro acumulado. Es un crédito nuevo y no requiere codeudor.</li>
                    <li><strong>Crédito Ordinario:</strong> Hasta su ahorro más el ahorro de su codeudor. Es un crédito nuevo y el codeudor debe ser un asociado.</li>
                    <li><strong>Retanqueo Express:</strong> Para quien ya tiene un crédito vigente. Hasta el 100% de su ahorro. Se cancela el saldo que debe y se le entrega la diferencia. No requiere codeudor.</li>
                    <li><strong>Ordinario + Retanqueo:</strong> Para quien ya tiene un crédito vigente. Hasta su ahorro más el ahorro de su codeudor. Se cancela el saldo que debe y se le entrega la diferencia. Requiere codeudor asociado.</li>
                </ul>
            </div>
            <div>
                <strong style="color: #1e3a8a; font-size: 1.05rem;">CONDICIONES</strong><br>
                <hr style="margin: 5px 0; border: none; border-top: 1px solid #cbd5e1; width: 30%;">
                <ul style="margin-top: 5px; color: #334155; font-size: 0.95rem;">
                    <li>Plazo entre 6 a 24 meses.</li>
                    <li>Registrar mínimo tres (3) meses de afiliación o reafiliación.</li>
                    <li>Firma personal del Asociado.</li>
                    <li>Tasa Efectiva Anual del 8,7%.</li>
                    <li>Tasa Mes Vencido 0,7%.</li>
                </ul>
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown(f"""
        <div class="card" style="background-color: #f0fdf4; border-color: #bbf7d0;">
            <p style="color: #166534; font-size: 1.05rem; font-weight: 700; margin:0;">
                📌 Complete el siguiente formulario para solicitar su crédito. Sus datos como asociado ({st.session_state['nombre']}) se adjuntarán automáticamente.
            </p>
        </div>
        """, unsafe_allow_html=True)

        try:
            ahorro_actual = db.ahorro_total(usuario)
            saldo_actual, prestamo_existe = db.saldo_pendiente(usuario)
            tiene_prestamo = prestamo_existe and saldo_actual > 0
        except Exception as e:
            mensaje_db_error(e)
            ahorro_actual, saldo_actual, tiene_prestamo = 0.0, 0.0, False

        st.markdown(f"""
        <div class="card" style="background-color: #eff6ff; border-color: #bfdbfe;">
            <p style="color: #1e3a8a; margin:0 0 6px 0;"><strong>Su ahorro acumulado:</strong> {dinero(ahorro_actual)}</p>
            <p style="color: #1e3a8a; margin:0;"><strong>Máximo Express:</strong> {dinero(ahorro_actual)} &nbsp;|&nbsp;
               <strong>Máximo Ordinario:</strong> su ahorro más el de su codeudor</p>
        </div>
        """, unsafe_allow_html=True)
        try:
            contacto = db.get_contacto(usuario) or {}
        except Exception as e:
            mensaje_db_error(e)
            contacto = {}
        faltan_datos = not (contacto.get("correo") and contacto.get("telefono"))
        st.markdown(f"""
        <div class="card" style="background-color: #f9fafb;">
            <p style="margin:0 0 6px 0; color:#1e3a8a; font-weight:700;">📇 Sus datos (tomados de su registro)</p>
            <p style="margin:0;">Documento: <strong>{usuario}</strong> &nbsp;|&nbsp; Nombre: <strong>{st.session_state['nombre']}</strong></p>
            <p style="margin:0;">Email: <strong>{contacto.get('correo') or '—'}</strong> &nbsp;|&nbsp;
               Teléfono: <strong>{contacto.get('telefono') or '—'}</strong></p>
            <p style="margin:0;">Dirección: <strong>{contacto.get('direccion') or '—'}</strong></p>
        </div>
        """, unsafe_allow_html=True)
        if faltan_datos:
            st.warning("Falta su correo o su teléfono en el registro. Pida al administrador que los registre antes de enviar la solicitud.")

        if tiene_prestamo:
            st.info(f"Saldo pendiente de su crédito vigente: {dinero(saldo_actual)}. "
                    "Para un Retanqueo, el valor solicitado debe ser mayor a este saldo: el saldo se cancela y "
                    "la diferencia se le entrega.")
        else:
            st.caption("No tiene un crédito vigente, por lo tanto no aplica Retanqueo.")

        st.markdown("#### Línea de Crédito *")
        linea_credito = st.radio("Seleccione la línea de crédito", LINEAS_CREDITO,
                                 label_visibility="collapsed", key="sol_linea")
        codeudor = st.text_input("Cédula del codeudor (solo para líneas con Ordinario)",
                                 key="sol_codeudor").strip().lower()

        codeudor_vigente = None
        if "Ordinario" in linea_credito and tiene_prestamo:
            try:
                codeudor_vigente = db.codeudor_del_credito_vigente(usuario)
            except Exception as e:
                mensaje_db_error(e)
        if codeudor_vigente and codeudor and codeudor != codeudor_vigente:
            st.warning(f"Su crédito Ordinario vigente tiene como codeudor a {codeudor_vigente}. "
                       "Para retanquear con Ordinario debe usar el mismo codeudor.")
        elif codeudor_vigente and not codeudor:
            st.info(f"Su crédito Ordinario vigente tiene como codeudor a {codeudor_vigente}. "
                    "Para retanquear con Ordinario debe usar ese mismo codeudor.")

        ahorro_cod_vista = 0.0
        if "Ordinario" in linea_credito and not codeudor:
            st.info("Ingrese la cédula del codeudor para ver el monto máximo de esta línea.")
        elif "Ordinario" in linea_credito and codeudor:
            try:
                if db.get_usuario(codeudor) is None:
                    st.warning("La cédula del codeudor no está registrada como asociado.")
                else:
                    ahorro_cod_vista = db.ahorro_total(codeudor)
            except Exception as e:
                mensaje_db_error(e)
        tope_vista = L.cupo_maximo(linea_credito, ahorro_actual, ahorro_cod_vista)
        if tope_vista is not None and not ("Ordinario" in linea_credito and not codeudor):
            st.success(f"Con esta línea puede pedir hasta **{dinero(tope_vista)}**.")
            if "Retanqueo" in linea_credito and tiene_prestamo:
                desembolso_max = max(0.0, tope_vista - saldo_actual)
                st.info(f"Usted debe **{dinero(saldo_actual)}**. Si pide el máximo, se cancela ese saldo y se le "
                        f"desembolsan **{dinero(desembolso_max)}**.")
            elif "Retanqueo" in linea_credito and not tiene_prestamo:
                st.warning("Esta línea requiere un crédito vigente. Usted no tiene uno registrado.")

        with st.form("form_solicitar_credito"):
            st.write("")
            st.markdown("#### Valor solicitado *")
            valor_solicitado = st.number_input("Ingrese el valor a solicitar ($)", min_value=0, step=100000,
                                               format="%d", label_visibility="collapsed")

            st.write("")
            st.markdown("#### Número de cuotas")
            opciones_plazo = [str(i) for i in range(6, 25)]  # 6 a 24 meses, según condiciones
            numero_cuotas = st.selectbox("Elegir", options=opciones_plazo,
                                         index=opciones_plazo.index("12"), label_visibility="collapsed")

            st.write("")
            submit_solicitud = st.form_submit_button("📩 Enviar Solicitud de Crédito", use_container_width=True)

            if submit_solicitud:
                error_sol = None
                codeudor_ok = ""
                saldo_sol = 0.0
                if faltan_datos:
                    error_sol = "Falta su correo o su teléfono en el registro. Pida al administrador que los registre."
                elif valor_solicitado <= 0:
                    error_sol = "El valor solicitado debe ser mayor a 0."
                elif "Retanqueo" in linea_credito and not tiene_prestamo:
                    error_sol = "Usted no tiene un crédito vigente para retanquear."
                elif "Ordinario" in linea_credito and not codeudor:
                    error_sol = "Esta línea con Ordinario requiere un codeudor asociado."
                elif "Ordinario" in linea_credito and codeudor == usuario:
                    error_sol = "El codeudor no puede ser usted mismo."
                elif "Ordinario" in linea_credito and tiene_prestamo and codeudor_vigente and codeudor != codeudor_vigente:
                    error_sol = (f"Para retanquear con Ordinario debe usar el mismo codeudor de su crédito vigente "
                                 f"({codeudor_vigente}).")
                else:
                    ahorro_codeudor = 0.0
                    if "Ordinario" in linea_credito:
                        try:
                            if db.get_usuario(codeudor) is None:
                                error_sol = "La cédula del codeudor no está registrada como asociado."
                            else:
                                codeudor_ok = codeudor
                                ahorro_codeudor = db.ahorro_total(codeudor)
                        except Exception as e:
                            mensaje_db_error(e)
                            error_sol = "No se pudo verificar el codeudor. Intente de nuevo."
                    if not error_sol:
                        tope = L.cupo_maximo(linea_credito, ahorro_actual, ahorro_codeudor)
                        if valor_solicitado > tope:
                            error_sol = (f"El valor máximo para esta línea es {dinero(tope)}. "
                                         "Revise su ahorro y el de su codeudor.")
                        elif "Retanqueo" in linea_credito:
                            if valor_solicitado <= saldo_actual:
                                error_sol = (f"Para el Retanqueo el valor debe ser mayor a su saldo pendiente "
                                             f"({dinero(saldo_actual)}).")
                            else:
                                saldo_sol = saldo_actual

                if not error_sol:
                    try:
                        error_sol = db.motivo_bloqueo_solicitud(usuario, codeudor_ok)
                    except Exception as e:
                        mensaje_db_error(e)
                        error_sol = "No se pudo verificar la solicitud. Intente de nuevo."

                if error_sol:
                    st.error(error_sol)
                else:
                    try:
                        with st.spinner("Enviando su solicitud al administrador..."):
                            db.insertar_solicitud(usuario, st.session_state["nombre"], linea_credito,
                                                  float(valor_solicitado), int(numero_cuotas),
                                                  codeudor=codeudor_ok, ahorro=float(ahorro_actual),
                                                  saldo_cancelar=float(saldo_sol),
                                                  correo=contacto.get("correo") or "",
                                                  telefono=contacto.get("telefono") or "",
                                                  direccion=contacto.get("direccion") or "")
                        mensaje_calc = "✅ ¡Su solicitud de crédito ha sido enviada exitosamente! El administrador la revisará pronto."
                        if saldo_sol > 0:
                            cuota_sol = L.calcular_cuota(float(valor_solicitado), L.TASA_MENSUAL_DEFAULT, int(numero_cuotas))
                            mensaje_calc += (f" Cálculo: nuevo crédito {dinero(valor_solicitado)}; se cancela su saldo de "
                                             f"{dinero(saldo_sol)}; se le entregarán {dinero(valor_solicitado - saldo_sol)}; "
                                             f"cuota estimada {dinero(cuota_sol)} a {numero_cuotas} meses.")
                        st.success(mensaje_calc)
                    except Exception as e:
                        mensaje_db_error(e)

    # -----------------------------------------------------
    # 5. PANEL DE ADMINISTRACIÓN
    # -----------------------------------------------------
    elif st.session_state["pantalla"] == "admin" and st.session_state["rol"] == "admin":
        st.markdown('<h3 style="color:#1e3a8a; margin-bottom: 20px;">🛠️ Panel de Administración FEDESO</h3>', unsafe_allow_html=True)

        tab_user, tab_prestamo, tab_cuota, tab_verif, tab_solic, tab_resumen = st.tabs([
            "👤 Usuarios",
            "💵 Préstamo",
            "📅 Pago / Cuota",
            "📩 Notificaciones",
            "📝 Solicitudes",
            "📈 Fondo",
        ])

        # ---- Usuarios: crear o editar/eliminar ----
        with tab_user:
            modo_usuarios = st.radio("¿Qué desea hacer?", ["Crear usuario", "Editar o eliminar usuario"],
                                     horizontal=True, key="modo_usuarios")
            if modo_usuarios == "Crear usuario":
                st.subheader("Registrar Nuevo Usuario")
                with st.form("form_crear_usuario"):
                    col1, col2 = st.columns(2)
                    with col1:
                        new_user = st.text_input("Usuario (Cédula o ID)").strip().lower()
                        new_nombre = st.text_input("Nombre Completo").strip()
                        new_correo = st.text_input("Correo (para recuperar la contraseña)").strip()
                        new_telefono = st.text_input("Teléfono / Celular").strip()
                        new_direccion = st.text_input("Dirección de residencia").strip()
                    with col2:
                        new_pass = st.text_input("Contraseña").strip()
                        new_rol = st.selectbox("Rol", ["asociado", "admin"])
                    btn_crear_u = st.form_submit_button("Guardar Usuario", use_container_width=True)

                    if btn_crear_u:
                        if not (new_user and new_pass and new_nombre):
                            st.warning("Por favor complete todos los campos.")
                        elif not clave_es_valida(new_pass):
                            st.warning("La contraseña debe tener al menos 8 caracteres.")
                        elif new_correo and not correo_valido(new_correo):
                            st.warning("El correo no es válido.")
                        else:
                            try:
                                db.crear_usuario(new_user, hash_password(new_pass), new_nombre, new_rol, new_correo)
                                db.guardar_contacto(new_user, new_correo, new_telefono, new_direccion)
                                st.success(f"✅ Usuario **{new_user}** registrado con éxito.")
                            except ValueError as e:
                                st.error(str(e))
                            except Exception as e:
                                mensaje_db_error(e)
            else:
                st.subheader("✏️ Editar Usuario (nombre, rol o contraseña)")
                if "msg_admin" in st.session_state:
                    st.success(st.session_state.pop("msg_admin"))
                try:
                    todos = db.listar_usuarios()
                except Exception as e:
                    mensaje_db_error(e)
                    todos = []

                if todos:
                    etiquetas = {u["usuario"]: f"{u['nombre'] or u['usuario']} ({u['usuario']})" for u in todos}
                    sel = st.selectbox("Seleccione el usuario:", list(etiquetas.keys()),
                                       format_func=lambda k: etiquetas[k], key="edit_user_sel")
                    actual = next(u for u in todos if u["usuario"] == sel)
                    roles = ["asociado", "admin"]

                    with st.form(f"form_editar_usuario_{sel}"):
                        nuevo_nombre = st.text_input("Nombre", value=actual["nombre"] or "").strip()
                        nuevo_correo = st.text_input("Correo (para recuperar la contraseña)",
                                                     value=actual.get("correo") or "").strip()
                        nuevo_telefono = st.text_input("Teléfono / Celular", value=actual.get("telefono") or "").strip()
                        nuevo_direccion = st.text_input("Dirección de residencia", value=actual.get("direccion") or "").strip()
                        nuevo_rol = st.selectbox("Rol", roles,
                                                 index=roles.index(actual["rol"]) if actual["rol"] in roles else 0)
                        nueva_clave = st.text_input("Asignar contraseña temporal (déjela vacía para no cambiarla). El usuario deberá cambiarla al ingresar",
                                                    type="password").strip()
                        guardar = st.form_submit_button("💾 Guardar cambios", use_container_width=True)

                    if guardar:
                        error = None
                        if not nuevo_nombre:
                            error = "El nombre no puede quedar vacío."
                        elif nueva_clave and not clave_es_valida(nueva_clave):
                            error = "La contraseña debe tener al menos 8 caracteres."
                        elif sel == st.session_state["usuario"] and nuevo_rol != "admin":
                            error = "No puedes quitarte a ti mismo el rol de administrador."
                        elif nuevo_correo and not correo_valido(nuevo_correo):
                            error = "El correo no es válido."

                        guardado = False
                        if error:
                            st.error(error)
                        else:
                            try:
                                db.actualizar_usuario(sel, nuevo_nombre, nuevo_rol,
                                                      hash_password(nueva_clave) if nueva_clave else None)
                                db.guardar_contacto(sel, nuevo_correo, nuevo_telefono, nuevo_direccion)
                                guardado = True
                            except ValueError as e:
                                st.error(str(e))
                            except Exception as e:
                                mensaje_db_error(e)

                        if guardado:
                            if sel == st.session_state["usuario"]:
                                st.session_state["nombre"] = nuevo_nombre
                            mensaje_cambio = f"Cambios guardados para {nuevo_nombre} ({sel})."
                            if nueva_clave:
                                mensaje_cambio += " Se asignó la contraseña temporal; el usuario deberá cambiarla al ingresar."
                            st.session_state["msg_admin"] = mensaje_cambio
                            st.rerun()

                    st.divider()
                    st.markdown("#### 🗑️ Eliminar usuario")
                    if sel == st.session_state["usuario"]:
                        st.info("No puedes eliminar tu propio usuario mientras estás conectado.")
                    else:
                        st.warning(
                            f"Se borrarán **{etiquetas[sel]}** y todos sus datos: préstamo, cuotas, "
                            "comprobantes y solicitudes. Esta acción no se puede deshacer."
                        )
                        confirmar_borrado = st.checkbox(
                            "Entiendo que se borrarán todos los datos de este usuario",
                            key=f"confirmar_borrar_{sel}")
                        if st.button("🗑️ Eliminar usuario", type="primary", disabled=not confirmar_borrado,
                                     key=f"btn_borrar_{sel}"):
                            eliminado = False
                            try:
                                eliminado = db.eliminar_usuario(sel)
                                if not eliminado:
                                    st.error("El usuario ya no existe.")
                            except ValueError as e:
                                st.error(str(e))
                            except Exception as e:
                                mensaje_db_error(e)
                            if eliminado:
                                st.session_state["msg_admin"] = f"Usuario {sel} eliminado."
                                st.rerun()


        # ---- Registrar préstamo ----
        with tab_prestamo:
            st.subheader("Asignar Préstamo a Asociado")
            with st.form("form_crear_prestamo"):
                user_p = st.text_input("Usuario del Asociado").strip().lower()
                col_p1, col_p2, col_p3 = st.columns(3)
                with col_p1:
                    monto_p = st.number_input("Monto del Préstamo ($)", value=5000000, step=500000, min_value=100000)
                with col_p2:
                    plazo_p = st.number_input("Plazo en Meses", value=24, step=1, min_value=1, max_value=120)
                with col_p3:
                    fecha_inicio_p = st.date_input("Mes de la Primera Cuota", value=date.today())
                col_p4, col_p5 = st.columns(2)
                with col_p4:
                    linea_p = st.selectbox("Línea de crédito", LINEAS_CREDITO, key="linea_nuevo_p")
                with col_p5:
                    codeudor_p = st.text_input("Cédula del codeudor (si tiene)", key="codeudor_nuevo_p").strip().lower()

                cuota_calc, _ = L.generar_plan(float(monto_p), int(plazo_p), L.TASA_MENSUAL_DEFAULT,
                                               date(fecha_inicio_p.year, fecha_inicio_p.month, 1))
                st.info(f"Cuota mensual calculada: **{dinero(cuota_calc)}** | Se generarán **{int(plazo_p) + 1} filas** (Cuota 0 de desembolso + {int(plazo_p)} cuotas).")
                btn_crear_p = st.form_submit_button("Guardar Préstamo y Generar Amortización", use_container_width=True)

                if btn_crear_p:
                    if not user_p:
                        st.warning("Por favor ingrese el usuario del asociado.")
                    else:
                        try:
                            if not db.get_usuario(user_p):
                                st.error(f"No existe el usuario **{user_p}**. Créelo primero en la pestaña Crear Usuario.")
                            elif db.get_prestamo(user_p):
                                st.error(f"**{user_p}** ya tiene un préstamo registrado. Use la pestaña de pagos para abonos.")
                            else:
                                with st.spinner("Guardando préstamo y generando plan de pagos..."):
                                    cuota, plan = L.generar_plan(float(monto_p), int(plazo_p), L.TASA_MENSUAL_DEFAULT,
                                                                 date(fecha_inicio_p.year, fecha_inicio_p.month, 1))
                                    db.crear_prestamo(user_p, float(monto_p), int(plazo_p),
                                                      L.TASA_MENSUAL_DEFAULT, float(cuota), plan,
                                                      linea=linea_p, codeudor=codeudor_p)
                                st.success(f"🎉 ¡Préstamo registrado! Se guardaron las {len(plan)} filas de **{user_p}**.")
                        except Exception as e:
                            mensaje_db_error(e)

        # ---- Registrar pago / recálculo ----
            with st.expander("🏷️ Línea y codeudor de un crédito vigente"):
                try:
                    usuarios_lc = [u for u in db.listar_usuarios() if db.get_prestamo(u["usuario"])]
                except Exception as e:
                    mensaje_db_error(e)
                    usuarios_lc = []
                if not usuarios_lc:
                    st.info("No hay créditos vigentes.")
                else:
                    etiq_lc = {u["usuario"]: f"{u['usuario']} · {u['nombre'] or ''}" for u in usuarios_lc}
                    usr_lc = st.selectbox("Asociado", list(etiq_lc.keys()), format_func=lambda k: etiq_lc[k], key="lc_usuario")
                    pr_lc = db.get_prestamo(usr_lc)
                    with st.form("form_linea_codeudor"):
                        opciones_lc = [""] + LINEAS_CREDITO
                        linea_lc = st.selectbox("Línea de crédito", opciones_lc,
                                                index=opciones_lc.index(pr_lc["linea_credito"]) if pr_lc["linea_credito"] in opciones_lc else 0,
                                                format_func=lambda x: x or "Sin registrar")
                        codeudor_lc = st.text_input("Cédula del codeudor (vacío si no tiene)",
                                                    value=pr_lc["codeudor"]).strip().lower()
                        if st.form_submit_button("💾 Guardar línea y codeudor", use_container_width=True):
                            try:
                                if codeudor_lc and db.get_usuario(codeudor_lc) is None:
                                    st.error("La cédula del codeudor no está registrada como asociado.")
                                else:
                                    db.actualizar_linea_codeudor(usr_lc, linea_lc, codeudor_lc)
                                    st.success("Línea y codeudor guardados.")
                            except Exception as e:
                                mensaje_db_error(e)

            with st.expander("🔁 Ajustar un crédito vigente a la tasa fija del fondo (8,7 % E.A.)"):
                st.caption("Recalcula el plan completo desde el monto original y el plazo. Las cuotas ya pagadas se conservan. "
                           "Úselo solo si no hubo abonos extra a capital en ese crédito.")
                try:
                    usuarios_aj = [u for u in db.listar_usuarios() if db.get_prestamo(u["usuario"])]
                except Exception as e:
                    mensaje_db_error(e)
                    usuarios_aj = []
                if not usuarios_aj:
                    st.info("No hay créditos vigentes.")
                else:
                    textos_aj = {u["usuario"]: f"{u['usuario']} · {u['nombre'] or ''}" for u in usuarios_aj}
                    usuario_aj = st.selectbox("Asociado", list(textos_aj.keys()),
                                              format_func=lambda k: textos_aj[k], key="aj_usuario")
                    try:
                        pr_aj = db.get_prestamo(usuario_aj)
                        cuota_aj, _ = L.generar_plan(float(pr_aj["monto"]), int(pr_aj["plazo"]),
                                                     L.TASA_MENSUAL_DEFAULT, date.today().replace(day=1))
                        st.write(f"Cuota actual: **{dinero(pr_aj['cuota'])}** · Cuota a 8,7 % E.A. (sin pagos): "
                                 f"**{dinero(cuota_aj)}** · Plazo: {pr_aj['plazo']} meses")
                    except Exception as e:
                        mensaje_db_error(e)
                    confirmo_aj = st.checkbox("Confirmo que quiero recalcular este crédito", key="aj_ok")
                    if st.button("Recalcular con la tasa del fondo", key="btn_aj", disabled=not confirmo_aj):
                        ajustado = None
                        try:
                            ajustado = db.regenerar_plan_tasa_fondo(usuario_aj)
                        except ValueError as e:
                            st.error(str(e))
                        except Exception as e:
                            mensaje_db_error(e)
                        if ajustado:
                            st.session_state["msg_aj"] = (
                                f"Crédito de {usuario_aj} recalculado. Cuota anterior {dinero(ajustado['cuota_anterior'])}, "
                                f"nueva {dinero(ajustado['cuota_nueva'])}. Cuotas pagadas conservadas: {ajustado['pagadas']}.")
                            st.rerun()
                if "msg_aj" in st.session_state:
                    st.success(st.session_state.pop("msg_aj"))

        with tab_cuota:
            st.subheader("Registrar Pago / Abono Extraordinario con Recálculo Automático")
            try:
                prestamistas = db.listar_prestamistas()
            except Exception as e:
                mensaje_db_error(e)
                prestamistas = []

            if not prestamistas:
                st.info("Todavía no hay préstamos registrados.")
            else:
                etiquetas = {p["usuario"]: f"{p['nombre'] or p['usuario']} ({p['usuario']})" for p in prestamistas}
                user_c = st.selectbox("Seleccione el Asociado:", list(etiquetas.keys()),
                                      format_func=lambda k: etiquetas[k])
                plan_c = db.get_plan(user_c)
                cuotas_c = [r for r in plan_c if r["cuota_num"] > 0]
                nums = [r["cuota_num"] for r in cuotas_c]

                # Fuera del formulario: al cambiar la cuota, los montos se actualizan al instante.
                num_cuota_sel = st.selectbox("Número de Cuota a Pagar:", nums, key=f"cuota_sel_{user_c}")
                fila_sel = next((r for r in cuotas_c if r["cuota_num"] == num_cuota_sel), None)
                val_int_def = fila_sel["intereses"] if fila_sel else 0.0
                val_cap_def = fila_sel["capital"] if fila_sel else 0.0

                with st.form(f"form_abono_recalculo_{user_c}_{num_cuota_sel}"):
                    col_c1, col_c2 = st.columns(2)
                    with col_c1:
                        interes_pagado_input = st.number_input("Intereses a Pagar ($)", value=float(val_int_def), step=1000.0)
                        capital_pagado_input = st.number_input("Abono a Capital Pagado ($)", value=float(val_cap_def), step=10000.0)
                    with col_c2:
                        st.write("**Efecto del Pago / Abono en Cuotas Futuras:**")
                        tipo_efecto = st.radio(
                            "Seleccione el tipo de recálculo:",
                            [
                                "🟢 Cuota Regular / Normal (Sin abono extra)",
                                "📉 Abono Extra -> Reducir Cuota Mensual (Mantener plazo restante)",
                                "⏳ Abono Extra -> Reducir Plazo (Mantener valor de cuota)",
                            ],
                        )
                    btn_guardar_abono = st.form_submit_button("💾 Guardar Pago y Recalcular Crédito", use_container_width=True)

                    if btn_guardar_abono:
                        if num_cuota_sel is None:
                            st.error("⚠️ No hay cuotas para registrar a este usuario.")
                        else:
                            modo = ("reducir_cuota" if "Reducir Cuota" in tipo_efecto
                                    else "reducir_plazo" if "Reducir Plazo" in tipo_efecto
                                    else "normal")
                            try:
                                with st.spinner("Recalculando plan de amortización..."):
                                    db.registrar_pago(user_c, int(num_cuota_sel), float(interes_pagado_input),
                                                      float(capital_pagado_input), modo)
                                st.success(f"🎉 ¡Pago de Cuota #{num_cuota_sel} registrado y amortización recalculada para **{user_c}**!")
                            except Exception as e:
                                mensaje_db_error(e)

        # ---- Verificar notificaciones ----
        with tab_verif:
            st.subheader("📩 Notificaciones de Pago Pendientes por Verificar")
            try:
                pendientes = db.listar_comprobantes("Pendiente")
            except Exception as e:
                mensaje_db_error(e)
                pendientes = []

            if not pendientes:
                st.success("🎉 ¡No hay pagos pendientes por verificar!")
            for c in pendientes:
                col_card, col_action = st.columns([2.5, 1])
                with col_card:
                    st.markdown(f"""
                    <div class="card" style="border-left: 5px solid #2563eb; background-color: #f8fafc; padding: 16px; margin-bottom: 10px;">
                        <h4 style="margin:0; color:#1e3a8a;">👤 Asociado: {c['nombre']} <small>(Cédula: {c['usuario']})</small></h4>
                        <p style="margin: 6px 0 2px 0;"><strong>Cuota/Mes Notificado:</strong> <span style="color:#2563eb; font-weight:700;">{c['mes_cuota']}</span></p>
                        <p style="margin: 2px 0;"><strong>Fecha de Notificación:</strong> {c['fecha']}</p>
                        <p style="margin: 2px 0; color: #4b5563;"><strong>Notas / Referencia:</strong> {c['observaciones'] or 'Sin notas adicionales'}</p>
                    </div>
                    """, unsafe_allow_html=True)
                with col_action:
                    st.write("")
                    if st.button("✅ Aprobar Pago con 1 Clic", key=f"ok_{c['id']}", type="primary", use_container_width=True):
                        aprobado = False
                        try:
                            aprobado = db.aprobar_comprobante(c["id"])
                            if not aprobado:
                                st.warning("Esta notificación ya no está pendiente.")
                        except Exception as e:
                            mensaje_db_error(e)
                        if aprobado:
                            st.rerun()
                    if st.button("🗑️ Eliminar notificación", key=f"del_{c['id']}", use_container_width=True):
                        borrado = False
                        try:
                            borrado = db.eliminar_comprobante(c["id"])
                        except Exception as e:
                            mensaje_db_error(e)
                        if borrado:
                            st.rerun()

            st.markdown("<br><hr>", unsafe_allow_html=True)
            st.markdown("<h3 style='color: #1e3a8a;'>📁 Historial de Pagos Confirmados</h3>", unsafe_allow_html=True)
            try:
                confirmados = pd.DataFrame(db.listar_comprobantes("Aprobado"))
            except Exception as e:
                mensaje_db_error(e)
                confirmados = pd.DataFrame()

            if confirmados.empty:
                st.info("Aún no hay pagos confirmados en el historial.")
            else:
                col1, col2 = st.columns([2, 1])
                with col1:
                    buscar_texto = st.text_input("🔍 Buscar asociado o ID", placeholder="Ej. Luis Alejandro...")
                with col2:
                    fecha_notificacion = st.date_input("📅 Fecha de notificación", value=None)

                if buscar_texto:
                    mascara = (confirmados["nombre"].str.contains(buscar_texto, case=False, na=False)
                               | confirmados["usuario"].str.contains(buscar_texto, case=False, na=False))
                    confirmados = confirmados[mascara]
                if fecha_notificacion:
                    confirmados = confirmados[confirmados["fecha"].str.startswith(fecha_notificacion.strftime("%Y-%m-%d"))]

                if confirmados.empty:
                    st.warning("No se encontraron resultados para su búsqueda.")
                else:
                    st.dataframe(
                        confirmados[["usuario", "nombre", "mes_cuota", "fecha", "estado"]].rename(columns={
                            "usuario": "ID / Cédula", "nombre": "Asociado", "mes_cuota": "Cuota Notificada",
                            "fecha": "Fecha Notificación", "estado": "Estado"}),
                        use_container_width=True, hide_index=True, height=250,
                    )

                    st.markdown("#### ⚠️ Corregir un pago confirmado")
                    ids_hist = [int(x) for x in confirmados["id"].tolist()]
                    etiqueta_hist = {
                        int(r["id"]): f"#{int(r['id'])} — {r['nombre']} — {r['mes_cuota']} — {r['fecha']}"
                        for _, r in confirmados.iterrows()
                    }
                    corr_id = st.selectbox("Seleccione el pago a corregir:", ids_hist,
                                           format_func=lambda k: etiqueta_hist[k], key="corr_sel")
                    confirmar = st.checkbox("Confirmo que quiero corregir este registro", key="corr_conf")
                    col_rev, col_del = st.columns(2)
                    with col_rev:
                        btn_rev = st.button("↩️ Revertir a pendiente", disabled=not confirmar, use_container_width=True)
                    with col_del:
                        btn_del = st.button("🗑️ Eliminar registro", disabled=not confirmar, use_container_width=True)
                    if btn_rev or btn_del:
                        hecho = False
                        try:
                            hecho = db.revertir_comprobante(int(corr_id)) if btn_rev else db.eliminar_comprobante(int(corr_id))
                        except Exception as e:
                            mensaje_db_error(e)
                        if hecho:
                            st.rerun()

        # ---- Solicitudes ----
        with tab_solic:
            st.subheader("📝 Solicitudes de Crédito Recibidas")
            if "msg_sol" in st.session_state:
                st.success(st.session_state.pop("msg_sol"))
            try:
                solicitudes = pd.DataFrame(db.listar_solicitudes())
            except Exception as e:
                mensaje_db_error(e)
                solicitudes = pd.DataFrame()

            if solicitudes.empty:
                st.info("Aún no hay solicitudes de crédito.")
            else:
                solicitudes["excedente"] = solicitudes.apply(
                    lambda f: f["valor_solicitado"] - f["saldo_cancelar"] if f["saldo_cancelar"] > 0 else 0.0,
                    axis=1)
                solicitudes["codeudor_mostrar"] = solicitudes.apply(
                    lambda f: (f"{f['codeudor']} · {f['codeudor_nombre']}"
                               if f["codeudor"] and isinstance(f.get("codeudor_nombre"), str) and f["codeudor_nombre"]
                               else (f["codeudor"] or "")), axis=1)
                st.dataframe(
                    solicitudes.drop(columns=["codeudor", "codeudor_nombre"]).rename(columns={
                        "id": "ID", "usuario": "Cédula", "nombre": "Asociado", "linea_credito": "Línea",
                        "telefono": "Teléfono", "direccion": "Dirección", "correo": "Email",
                        "valor_solicitado": "Valor", "numero_cuotas": "Cuotas", "codeudor_mostrar": "Codeudor",
                        "ahorro": "Ahorro", "saldo_cancelar": "Saldo a cancelar", "excedente": "Excedente a entregar",
                        "fecha": "Fecha", "estado": "Estado", "recibido": "Recibido por el asociado"}).style.format(
                        {"Valor": "${:,.0f}", "Ahorro": "${:,.0f}", "Saldo a cancelar": "${:,.0f}",
                         "Excedente a entregar": "${:,.0f}"}),
                    use_container_width=True, hide_index=True,
                )
                with st.form("form_estado_solicitud"):
                    sol_id = st.selectbox("Solicitud (ID)", solicitudes["id"].tolist())
                    nuevo_estado = st.selectbox("Nuevo estado", ESTADOS_SOLICITUD)
                    if st.form_submit_button("Actualizar estado", use_container_width=True):
                        actualizado = False
                        mensaje_sol = None
                        linea_sel = solicitudes.loc[solicitudes["id"] == int(sol_id), "linea_credito"].iloc[0]
                        fila_sel = solicitudes.loc[solicitudes["id"] == int(sol_id)].iloc[0]
                        try:
                            motivo_sel = None
                            if nuevo_estado == "Aprobado":
                                motivo_sel = db.motivo_bloqueo_solicitud(
                                    fila_sel["usuario"], fila_sel["codeudor"] or "")
                            if motivo_sel:
                                raise ValueError(motivo_sel)
                            db.actualizar_solicitud(int(sol_id), nuevo_estado)
                            if nuevo_estado == "Aprobado" and fila_sel["saldo_cancelar"] > 0:
                                mensaje_sol = (
                                    f"Retanqueo aprobado. Excedente a entregar al asociado: "
                                    f"{dinero(fila_sel['valor_solicitado'] - fila_sel['saldo_cancelar'])}. "
                                    "El crédito nuevo se activará cuando el asociado confirme que recibió el dinero."
                                )
                            elif nuevo_estado == "Aprobado":
                                mensaje_sol = (f"Solicitud {sol_id} aprobada. Cuando el asociado confirme que recibió "
                                               "el dinero, registre el préstamo en 💵 Préstamo.")
                            else:
                                mensaje_sol = f"Solicitud {sol_id} marcada como {nuevo_estado}."
                            actualizado = True
                        except ValueError as e:
                            st.error(str(e))
                        except Exception as e:
                            mensaje_db_error(e)
                        if actualizado:
                            st.session_state["msg_sol"] = mensaje_sol
                            st.rerun()

                with st.expander("🗑️ Borrar una solicitud"):
                    st.caption("Use esta opción para borrar una solicitud registrada por error. Una solicitud aprobada no se puede borrar.")
                    textos_sol = {
                        int(r["id"]): f"{int(r['id'])} · {r['nombre']} · {r['linea_credito']} · "
                                      f"{dinero(r['valor_solicitado'])} · {r['estado']}"
                        for _, r in solicitudes.iterrows()}
                    sol_borrar = st.selectbox("Solicitud a borrar", list(textos_sol.keys()),
                                              format_func=lambda i: textos_sol[i], key="sol_borrar_id")
                    confirmar_sol = st.checkbox("Confirmo que quiero borrar esta solicitud", key="sol_borrar_ok")
                    if st.button("Borrar solicitud", key="btn_borrar_sol", disabled=not confirmar_sol):
                        borrado_sol = False
                        try:
                            db.eliminar_solicitud(int(sol_borrar))
                            borrado_sol = True
                        except ValueError as e:
                            st.error(str(e))
                        except Exception as e:
                            mensaje_db_error(e)
                        if borrado_sol:
                            st.session_state["msg_sol"] = f"Solicitud {sol_borrar} borrada."
                            st.rerun()

        # ---- Resumen del fondo ----
        with tab_resumen:
            vista_fondo = st.radio("Vista", ["Resumen general", "Estado de cuenta del fondo", "Libro del fondo"], horizontal=True, key="vista_fondo")
            if vista_fondo == "Resumen general":
                st.subheader("📈 Resumen General y Balance del Fondo FEDESO")

                with st.expander("📚 Carga histórica del ahorro (una sola vez por asociado)"):
                    st.caption("Digite el ahorro acumulado de cada asociado hasta el mes de corte. "
                               "Los aportes mensuales que registre después de ese mes se suman encima.")
                    try:
                        montos_h, corte_h = db.get_ahorro_historico()
                        usuarios_h = db.listar_usuarios()
                    except Exception as e:
                        mensaje_db_error(e)
                        montos_h, corte_h, usuarios_h = {}, None, []
                    col_h1, col_h2 = st.columns(2)
                    anio_h = int(col_h1.number_input("Año de corte", min_value=2019, max_value=2100,
                                                     value=corte_h[0] if corte_h else 2026, step=1, key="h_anio"))
                    mes_h = col_h2.selectbox("Mes de corte", list(range(1, 13)),
                                             index=(corte_h[1] - 1) if corte_h else 10,
                                             format_func=lambda m: L.MESES_LARGOS[m - 1], key="h_mes")
                    if usuarios_h:
                        with st.form("form_ahorro_historico"):
                            valores_h = {}
                            for u in usuarios_h:
                                valores_h[u["usuario"]] = st.number_input(
                                    f"{u['nombre'] or u['usuario']} ({u['usuario']})", min_value=0.0, step=10000.0,
                                    value=float(montos_h.get(u["usuario"], 0)), format="%.0f",
                                    key=f"h_{u['usuario']}")
                            if st.form_submit_button("💾 Guardar carga histórica", use_container_width=True):
                                try:
                                    db.guardar_ahorro_historico(anio_h, mes_h,
                                                                {k: float(v) for k, v in valores_h.items()})
                                    st.success(f"Carga histórica guardada hasta {L.MESES_LARGOS[mes_h - 1]} {anio_h}. "
                                               f"Total: {dinero(sum(valores_h.values()))}.")
                                except Exception as e:
                                    mensaje_db_error(e)

                with st.expander(f"✅ Verificar pago del aporte mensual (+{dinero(L.APORTE_MENSUAL)})"):
                    st.caption("Marque a los asociados cuyo pago del aporte del mes ya verificó. "
                               "Si alguien ya tiene aporte registrado para ese mes, no se cambia.")
                    try:
                        usuarios_v = db.listar_usuarios()
                    except Exception as e:
                        mensaje_db_error(e)
                        usuarios_v = []
                    col_v1, col_v2 = st.columns(2)
                    anio_v = int(col_v1.number_input("Año", min_value=2019, max_value=2100,
                                                     value=date.today().year, step=1, key="v_anio"))
                    mes_v = col_v2.selectbox("Mes", list(range(1, 13)), index=date.today().month - 1,
                                             format_func=lambda m: L.MESES_LARGOS[m - 1], key="v_mes")
                    etiquetas_v = {u["usuario"]: f"{u['nombre'] or u['usuario']} ({u['usuario']})" for u in usuarios_v}
                    pagaron = st.multiselect("Asociados cuyo pago verificó", list(etiquetas_v.keys()),
                                             format_func=lambda k: etiquetas_v[k], key="v_pagaron")
                    if st.button(f"Confirmar pago de {len(pagaron)} aporte(s) de {dinero(L.APORTE_MENSUAL)}",
                                 key="btn_verificar_aportes", disabled=not pagaron):
                        verificado = None
                        try:
                            verificado = db.verificar_aportes_mes(anio_v, mes_v, pagaron, float(L.APORTE_MENSUAL))
                        except Exception as e:
                            mensaje_db_error(e)
                        if verificado:
                            registrados_v, ya_v = verificado
                            st.session_state["msg_verif_aporte"] = (
                                f"Registrados: {len(registrados_v)} aporte(s) de {dinero(L.APORTE_MENSUAL)} "
                                f"para {L.MESES_LARGOS[mes_v - 1]} {anio_v}. "
                                f"Ya tenían aporte ese mes: {len(ya_v)}.")
                            st.rerun()
                    if "msg_verif_aporte" in st.session_state:
                        st.success(st.session_state.pop("msg_verif_aporte"))

                with st.expander("📥 Registrar aportes del mes"):
                    col_ap1, col_ap2 = st.columns(2)
                    anio_ap = int(col_ap1.number_input("Año", min_value=2022, max_value=2100,
                                                       value=date.today().year, step=1, key="ap_anio"))
                    mes_ap = col_ap2.selectbox("Mes", list(range(1, 13)), index=date.today().month - 1,
                                               format_func=lambda m: L.MESES_LARGOS[m - 1], key="ap_mes")
                    try:
                        usuarios_ap = db.listar_usuarios()
                        actuales_ap = db.aportes_del_mes(anio_ap, mes_ap)
                    except Exception as e:
                        mensaje_db_error(e)
                        usuarios_ap, actuales_ap = [], {}
                    if usuarios_ap:
                        with st.form(f"form_aportes_{anio_ap}_{mes_ap}"):
                            valores_ap = {}
                            for u in usuarios_ap:
                                valores_ap[u["usuario"]] = st.number_input(
                                    f"{u['nombre'] or u['usuario']} ({u['usuario']})", min_value=0, step=10000,
                                    value=int(actuales_ap.get(u["usuario"], 0)), format="%d",
                                    key=f"ap_{u['usuario']}_{anio_ap}_{mes_ap}")
                            if st.form_submit_button("💾 Guardar aportes del mes", use_container_width=True):
                                try:
                                    db.guardar_aportes_del_mes(anio_ap, mes_ap,
                                                               {k: float(v) for k, v in valores_ap.items()})
                                    st.success(f"Aportes de {L.MESES_LARGOS[mes_ap - 1]} {anio_ap} guardados.")
                                except Exception as e:
                                    mensaje_db_error(e)
                try:
                    r = db.resumen_fondo()
                    c1, c2, c3 = st.columns(3)
                    c1.metric("Préstamos activos", r["prestamos"])
                    c2.metric("Total prestado", dinero(r["total_prestado"]))
                    c3.metric("Saldo por cobrar (aprox.)", dinero(r["saldo_por_cobrar"]))
                    c4, c5, c6 = st.columns(3)
                    c4.metric("Capital cobrado", dinero(r["capital_cobrado"]))
                    c5.metric("Intereses cobrados", dinero(r["intereses_cobrados"]))
                    c6.metric("Cuotas pagadas", r["cuotas_pagadas"])
                    st.caption(f"Comprobantes pendientes de verificar: {r['comprobantes_pendientes']}")
                    st.markdown("#### 💰 Aportes")
                    st.write(f"Total de aportes registrados en la app: **{dinero(db.total_aportes_app())}**")
                except Exception as e:
                    mensaje_db_error(e)
            elif vista_fondo == "Estado de cuenta del fondo":
                st.subheader("🏦 Estado de cuenta del fondo")
                st.caption("Estos datos los ven todos los asociados en su página principal.")
                try:
                    actual_ef = db.get_estado_fondo() or {}
                except Exception as e:
                    mensaje_db_error(e)
                    actual_ef = {}
                try:
                    fecha_def = date.fromisoformat(actual_ef["fecha_corte"]) if actual_ef.get("fecha_corte") else date.today()
                    vence_def = date.fromisoformat(actual_ef["cdt_vence"]) if actual_ef.get("cdt_vence") else date.today()
                except ValueError:
                    fecha_def, vence_def = date.today(), date.today()
                with st.form("form_estado_fondo"):
                    col_ef1, col_ef2 = st.columns(2)
                    fecha_ef = col_ef1.date_input("Fecha de corte", value=fecha_def, key="ef_fecha")
                    saldo_ef = col_ef2.number_input("Saldo en cuenta ($)", min_value=0.0, step=10000.0,
                                                    value=float(actual_ef.get("saldo_cuenta", 0)), format="%.0f", key="ef_saldo")
                    col_ef3, col_ef4 = st.columns(2)
                    abonos_ef = col_ef3.number_input("Pagos recibidos para el mes siguiente ($)", min_value=0.0, step=10000.0,
                                                     value=float(actual_ef.get("abonos_siguiente_mes", 0)), format="%.0f", key="ef_abonos")
                    abonos_num_ef = col_ef4.number_input("Número de asociados que pagaron", min_value=0, step=1,
                                                         value=int(actual_ef.get("abonos_num", 0)), key="ef_abonos_num")
                    col_ef5, col_ef6 = st.columns(2)
                    prest_num_ef = col_ef5.number_input("Número de préstamos de asociados", min_value=0, step=1,
                                                        value=int(actual_ef.get("prestamos_num", 0)), key="ef_prest_num")
                    prest_total_ef = col_ef6.number_input("Total de préstamos de asociados ($)", min_value=0.0, step=10000.0,
                                                          value=float(actual_ef.get("prestamos_total", 0)), format="%.0f", key="ef_prest_total")
                    col_ef7, col_ef8 = st.columns(2)
                    cdt_monto_ef = col_ef7.number_input("CDT vigente ($)", min_value=0.0, step=10000.0,
                                                        value=float(actual_ef.get("cdt_monto", 0)), format="%.0f", key="ef_cdt")
                    cdt_vence_ef = col_ef8.date_input("CDT vence el", value=vence_def, key="ef_vence")
                    if st.form_submit_button("💾 Guardar estado de cuenta", use_container_width=True):
                        try:
                            db.guardar_estado_fondo({
                                "fecha_corte": fecha_ef.isoformat(), "saldo_cuenta": saldo_ef,
                                "abonos_siguiente_mes": abonos_ef, "abonos_num": int(abonos_num_ef),
                                "prestamos_num": int(prest_num_ef), "prestamos_total": prest_total_ef,
                                "cdt_monto": cdt_monto_ef, "cdt_vence": cdt_vence_ef.isoformat(),
                            }, st.session_state["usuario"])
                            st.success("Estado de cuenta guardado. Ya lo ven los asociados.")
                        except Exception as e:
                            mensaje_db_error(e)
            else:
                st.subheader("📚 Libro del fondo")
                st.caption("Solo para el administrador. Las hojas de cada asociado no se muestran aquí.")
                archivo_libro = st.file_uploader("Subir el Excel del fondo (.xlsx)", type=["xlsx"], key="uploader_libro")
                guardado_libro = False
                if archivo_libro is not None:
                    if archivo_libro.size > 15 * 1024 * 1024:
                        st.error("El archivo supera 15 MB.")
                    elif st.button("💾 Guardar este Excel en la app", key="btn_guardar_libro"):
                        try:
                            db.guardar_libro(archivo_libro.name, base64.b64encode(archivo_libro.getvalue()).decode(),
                                             st.session_state["usuario"])
                            guardado_libro = True
                        except Exception as e:
                            mensaje_db_error(e)
                if guardado_libro:
                    st.session_state["msg_libro"] = "Excel guardado en la app."
                    st.rerun()
                if "msg_libro" in st.session_state:
                    st.success(st.session_state.pop("msg_libro"))

                try:
                    libro = db.get_libro()
                except Exception as e:
                    mensaje_db_error(e)
                    libro = None
                if not libro:
                    st.info("Todavía no hay un Excel guardado. Súbalo arriba y pulse Guardar.")
                else:
                    st.caption(f"Excel guardado: {libro['nombre']} · subido el {libro['subido_en']} por {libro['subido_por']}")
                    opciones_libro = ["Resumen de créditos (desde la app)"]
                    try:
                        opciones_libro += hojas_disponibles(libro["contenido"])
                    except Exception as e:
                        mensaje_db_error(e)
                    vista_libro = st.radio("Ver", opciones_libro, horizontal=True, key="vista_libro")

                    if vista_libro == "Resumen de créditos (desde la app)":
                        try:
                            creditos = db.resumen_creditos()
                        except Exception as e:
                            mensaje_db_error(e)
                            creditos = []
                        if not creditos:
                            st.info("Todavía no hay créditos registrados en la app.")
                        else:
                            df_cred = pd.DataFrame(creditos).rename(columns={
                                "usuario": "Cédula", "nombre": "Asociado", "monto": "Monto", "plazo": "Plazo",
                                "cuota": "Cuota mensual", "cuota_actual": "Cuota actual",
                                "mes_cuota": "Mes de la cuota", "saldo": "Saldo capital", "estado": "Estado"})
                            st.dataframe(
                                df_cred.style.format({"Monto": "${:,.0f}", "Cuota mensual": "${:,.0f}",
                                                      "Saldo capital": "${:,.0f}"}),
                                use_container_width=True, hide_index=True)
                            st.caption(f"Créditos registrados: {len(creditos)}")
                    else:
                        try:
                            st.dataframe(hoja_a_tabla(libro["contenido"], vista_libro),
                                         use_container_width=True, hide_index=True)
                        except Exception as e:
                            mensaje_db_error(e)
