"""Acceso a Neon (PostgreSQL). Única capa que habla con la base de datos."""
import json
import re
from datetime import date

import psycopg
import streamlit as st
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

import logica as L


@st.cache_resource(show_spinner=False)
def _pool():
    url = st.secrets["database"]["url"]
    # Prueba directa primero: si la contraseña o la dirección están mal, el error real
    # se muestra en pantalla. El pool oculta ese motivo y solo dice "couldn't get a connection".
    with psycopg.connect(url, connect_timeout=10) as prueba:
        prueba.execute("SELECT 1")
        # Columna de foto de perfil (se agrega sola si la base aún no la tiene).
        prueba.execute("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS foto text NOT NULL DEFAULT ''")
        # Indica que el usuario debe cambiar su contraseña al ingresar (contraseña genérica o restablecida).
        prueba.execute("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS debe_cambiar boolean NOT NULL DEFAULT false")
        # Recuperación de contraseña por correo.
        prueba.execute("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS correo text NOT NULL DEFAULT ''")
        prueba.execute("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS telefono text NOT NULL DEFAULT ''")
        prueba.execute("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS direccion text NOT NULL DEFAULT ''")
        prueba.execute("ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS telefono text NOT NULL DEFAULT ''")
        prueba.execute("ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS direccion text NOT NULL DEFAULT ''")
        prueba.execute("ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS correo text NOT NULL DEFAULT ''")
        prueba.execute("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS recup_hash text NOT NULL DEFAULT ''")
        prueba.execute("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS recup_expira timestamptz")
        prueba.execute("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS recup_intentos integer NOT NULL DEFAULT 0")
        # Aportes mensuales del ahorro y datos de la solicitud (codeudor, ahorro, saldo a cancelar).
        prueba.execute('''CREATE TABLE IF NOT EXISTS aportes (
            usuario text NOT NULL REFERENCES usuarios(usuario) ON DELETE CASCADE,
            anio integer NOT NULL, mes integer NOT NULL CHECK (mes BETWEEN 1 AND 12),
            valor numeric(16,2) NOT NULL CHECK (valor >= 0),
            PRIMARY KEY (usuario, anio, mes))''')
        prueba.execute("ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS codeudor text NOT NULL DEFAULT ''")
        prueba.execute("ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS ahorro numeric(16,2) NOT NULL DEFAULT 0")
        prueba.execute("ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS saldo_cancelar numeric(16,2) NOT NULL DEFAULT 0")
        prueba.execute("ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS recibido_en timestamptz")
        # Libro del fondo: el Excel guardado en la app (solo lo ve el administrador).
        prueba.execute('''CREATE TABLE IF NOT EXISTS libro_fondo (
            id integer PRIMARY KEY, nombre text NOT NULL, contenido text NOT NULL,
            subido_en timestamptz NOT NULL DEFAULT now(), subido_por text NOT NULL DEFAULT '')''')
        prueba.execute("ALTER TABLE prestamos ADD COLUMN IF NOT EXISTS linea_credito text NOT NULL DEFAULT ''")
        prueba.execute("ALTER TABLE prestamos ADD COLUMN IF NOT EXISTS codeudor text NOT NULL DEFAULT ''")
        # Carga histórica del ahorro: saldo de aportes hasta un mes de corte, digitado a mano por asociado.
        prueba.execute('''CREATE TABLE IF NOT EXISTS ahorro_historico (
            usuario text PRIMARY KEY, monto numeric(16,2) NOT NULL DEFAULT 0,
            hasta_anio integer NOT NULL DEFAULT 0, hasta_mes integer NOT NULL DEFAULT 0)''')
        # Estado de cuenta del fondo (lo registra el administrador; lo ven todos los asociados).
        prueba.execute('''CREATE TABLE IF NOT EXISTS estado_fondo (
            id integer PRIMARY KEY, fecha_corte date, saldo_cuenta numeric(16,2) NOT NULL DEFAULT 0,
            abonos_siguiente_mes numeric(16,2) NOT NULL DEFAULT 0, abonos_num integer NOT NULL DEFAULT 0,
            prestamos_num integer NOT NULL DEFAULT 0, prestamos_total numeric(16,2) NOT NULL DEFAULT 0,
            cdt_monto numeric(16,2) NOT NULL DEFAULT 0, cdt_vence date,
            actualizado_por text NOT NULL DEFAULT '', actualizado_en timestamptz NOT NULL DEFAULT now())''')
        # Historial de créditos cancelados por un retanqueo (conserva el plan anterior).
        prueba.execute('''CREATE TABLE IF NOT EXISTS prestamos_historial (
            id bigserial PRIMARY KEY, usuario text NOT NULL, monto numeric(16,2) NOT NULL,
            plazo integer NOT NULL, tasa_mv numeric(12,10) NOT NULL, cuota numeric(16,2) NOT NULL,
            cancelado_en timestamptz NOT NULL DEFAULT now(), motivo text NOT NULL DEFAULT '',
            plan_json text NOT NULL DEFAULT '[]')''')
    # El pool reconecta solo cuando Neon suspende el cómputo por inactividad.
    return ConnectionPool(
        conninfo=url,
        min_size=1,
        max_size=5,
        kwargs={"row_factory": dict_row},
        open=True,
    )


def _f(valor) -> float:
    return float(valor) if valor is not None else 0.0


def _filas_plan(filas):
    return [
        {
            "cuota_num": int(r["cuota_num"]),
            "mes_anio": r["mes_anio"],
            "intereses": _f(r["intereses"]),
            "capital": _f(r["capital"]),
            "saldo": _f(r["saldo"]),
            "estado": r["estado"],
        }
        for r in filas
    ]


# ---------- usuarios ----------
def get_usuario(usuario: str):
    with _pool().connection() as conn:
        return conn.execute(
            "SELECT usuario, contrasena, nombre, rol, debe_cambiar FROM usuarios WHERE usuario = %s", (usuario,)
        ).fetchone()


def get_foto(usuario: str) -> str:
    """Devuelve la foto de perfil como data URL, o cadena vacía si no tiene."""
    with _pool().connection() as conn:
        row = conn.execute("SELECT foto FROM usuarios WHERE usuario = %s", (usuario,)).fetchone()
    return row["foto"] if row and row["foto"] else ""


def guardar_foto(usuario: str, foto: str):
    """Guarda la foto (data URL). Con cadena vacía se quita la foto."""
    with _pool().connection() as conn:
        conn.execute("UPDATE usuarios SET foto = %s WHERE usuario = %s", (foto, usuario))


def listar_usuarios():
    with _pool().connection() as conn:
        return conn.execute("SELECT usuario, nombre, rol, correo, telefono, direccion FROM usuarios ORDER BY nombre").fetchall()


def guardar_contacto(usuario: str, correo: str, telefono: str, direccion: str):
    """Datos de contacto del asociado: correo, teléfono y dirección de residencia."""
    with _pool().connection() as conn:
        conn.execute("UPDATE usuarios SET correo = %s, telefono = %s, direccion = %s WHERE usuario = %s",
                     (correo or "", telefono or "", direccion or "", usuario))


def get_contacto(usuario: str):
    with _pool().connection() as conn:
        f = conn.execute("SELECT usuario, nombre, correo, telefono, direccion FROM usuarios WHERE usuario = %s",
                         (usuario,)).fetchone()
    return f


def guardar_correo(usuario: str, correo: str):
    with _pool().connection() as conn:
        conn.execute("UPDATE usuarios SET correo = %s WHERE usuario = %s", (correo, usuario))


def iniciar_recuperacion(usuario: str, codigo_hash: str, minutos_validez: int):
    """Guarda el código de recuperación (ya cifrado), con vencimiento y contador de intentos en cero."""
    with _pool().connection() as conn:
        conn.execute(
            "UPDATE usuarios SET recup_hash = %s, recup_expira = now() + make_interval(mins => %s), "
            "recup_intentos = 0 WHERE usuario = %s",
            (codigo_hash, minutos_validez, usuario))


def datos_recuperacion(usuario: str):
    """Correo, código cifrado, vencimiento e intentos. None si el usuario no existe."""
    with _pool().connection() as conn:
        row = conn.execute(
            "SELECT correo, recup_hash, recup_expira, recup_intentos, "
            "(recup_expira IS NOT NULL AND recup_expira > now()) AS vigente "
            "FROM usuarios WHERE usuario = %s", (usuario,)).fetchone()
    return row


def sumar_intento_recuperacion(usuario: str):
    with _pool().connection() as conn:
        conn.execute("UPDATE usuarios SET recup_intentos = recup_intentos + 1 WHERE usuario = %s", (usuario,))


def terminar_recuperacion(usuario: str, contrasena_hash: str):
    """Cambia la contraseña y borra el código de recuperación para que no se pueda reutilizar."""
    with _pool().connection() as conn:
        conn.execute(
            "UPDATE usuarios SET contrasena = %s, debe_cambiar = FALSE, recup_hash = '', "
            "recup_expira = NULL, recup_intentos = 0 WHERE usuario = %s",
            (contrasena_hash, usuario))


def crear_usuario(usuario: str, contrasena_hash: str, nombre: str, rol: str, correo: str = ""):
    """Crea el usuario con una contraseña genérica: al ingresar deberá cambiarla."""
    try:
        with _pool().connection() as conn:
            conn.execute(
                "INSERT INTO usuarios (usuario, contrasena, nombre, rol, debe_cambiar, correo) "
                "VALUES (%s, %s, %s, %s, TRUE, %s)",
                (usuario, contrasena_hash, nombre, rol, correo),
            )
    except psycopg.errors.UniqueViolation:
        raise ValueError(f"Ya existe un usuario con la cédula {usuario}.")


def actualizar_usuario(usuario: str, nombre: str, rol: str, contrasena_hash=None):
    """Cambia nombre y rol. Si se entrega un hash nuevo (restablecimiento por el administrador),
    el usuario deberá cambiar esa contraseña al ingresar."""
    with _pool().connection() as conn:
        if rol != "admin":
            otros_admins = conn.execute(
                "SELECT count(*) AS n FROM usuarios WHERE rol = 'admin' AND usuario <> %s", (usuario,)
            ).fetchone()["n"]
            if otros_admins == 0:
                raise ValueError("Debe quedar al menos un administrador en el sistema.")
        if contrasena_hash:
            conn.execute(
                "UPDATE usuarios SET nombre = %s, rol = %s, contrasena = %s, debe_cambiar = TRUE "
                "WHERE usuario = %s",
                (nombre, rol, contrasena_hash, usuario))
        else:
            conn.execute(
                "UPDATE usuarios SET nombre = %s, rol = %s WHERE usuario = %s",
                (nombre, rol, usuario))


def eliminar_usuario(usuario: str) -> bool:
    """Borra el usuario y, en cascada, su préstamo, cuotas, comprobantes y solicitudes."""
    with _pool().connection() as conn:
        row = conn.execute("SELECT rol FROM usuarios WHERE usuario = %s", (usuario,)).fetchone()
        if not row:
            return False
        if row["rol"] == "admin":
            otros_admins = conn.execute(
                "SELECT count(*) AS n FROM usuarios WHERE rol = 'admin' AND usuario <> %s", (usuario,)
            ).fetchone()["n"]
            if otros_admins == 0:
                raise ValueError("No se puede eliminar al último administrador del sistema.")
        conn.execute("DELETE FROM usuarios WHERE usuario = %s", (usuario,))
        return True


def cambiar_contrasena(usuario: str, contrasena_hash: str):
    """El propio usuario cambia su contraseña; deja de estar marcado para cambio obligatorio."""
    with _pool().connection() as conn:
        conn.execute(
            "UPDATE usuarios SET contrasena = %s, debe_cambiar = FALSE WHERE usuario = %s",
            (contrasena_hash, usuario))


# ---------- préstamos y cuotas ----------
def get_prestamo(usuario: str):
    with _pool().connection() as conn:
        row = conn.execute(
            "SELECT monto, plazo, tasa_mv, cuota, linea_credito, codeudor FROM prestamos WHERE usuario = %s", (usuario,)
        ).fetchone()
    if not row:
        return None
    return {"monto": _f(row["monto"]), "plazo": int(row["plazo"]),
            "tasa_mv": _f(row["tasa_mv"]), "cuota": _f(row["cuota"]),
            "linea_credito": row["linea_credito"] or "", "codeudor": row["codeudor"] or ""}


def listar_prestamistas():
    with _pool().connection() as conn:
        return conn.execute(
            "SELECT p.usuario, u.nombre FROM prestamos p JOIN usuarios u USING (usuario) ORDER BY u.nombre"
        ).fetchall()


def saldo_pendiente(usuario: str):
    """(saldo_capital, tiene_prestamo). El saldo es el de la última cuota pagada,
    o el monto del préstamo si todavía no se ha pagado ninguna cuota."""
    with _pool().connection() as conn:
        prest = conn.execute("SELECT monto FROM prestamos WHERE usuario = %s", (usuario,)).fetchone()
        if not prest:
            return 0.0, False
        fila = conn.execute(
            "SELECT saldo FROM cuotas WHERE usuario = %s AND lower(estado) IN ('pagado', 'pagada') "
            "ORDER BY cuota_num DESC LIMIT 1", (usuario,)
        ).fetchone()
        saldo = _f(fila["saldo"]) if fila else _f(prest["monto"])
    return saldo, True


def tiene_credito_vigente(usuario: str) -> bool:
    saldo, existe = saldo_pendiente(usuario)
    return existe and saldo > 0


def es_codeudor_activo(usuario: str) -> bool:
    """Es codeudor activo si figura como codeudor en un Crédito Ordinario aprobado
    cuyo titular todavía tiene saldo pendiente."""
    with _pool().connection() as conn:
        titulares = conn.execute(
            "SELECT DISTINCT usuario FROM solicitudes WHERE codeudor = %s "
            "AND linea_credito LIKE '%%Ordinario%%' AND estado = 'Aprobado'", (usuario,)
        ).fetchall()
    return any(tiene_credito_vigente(t["usuario"]) for t in titulares)


def creditos_como_codeudor(usuario: str):
    """Créditos vigentes en los que este asociado es codeudor: titular, línea y saldo pendiente del titular."""
    with _pool().connection() as conn:
        titulares = conn.execute(
            "SELECT DISTINCT s.usuario, u.nombre, s.linea_credito FROM solicitudes s "
            "JOIN usuarios u ON u.usuario = s.usuario "
            "WHERE s.codeudor = %s AND s.linea_credito LIKE '%%Ordinario%%' AND s.estado = 'Aprobado'",
            (usuario,)).fetchall()
    vistos, salida = set(), []
    for t in titulares:
        if t["usuario"] in vistos:
            continue
        saldo, tiene = saldo_pendiente(t["usuario"])
        if tiene and saldo > 0:
            vistos.add(t["usuario"])
            salida.append({"usuario": t["usuario"], "nombre": t["nombre"] or t["usuario"],
                           "linea": t["linea_credito"], "saldo": saldo})
    return salida


def motivo_bloqueo_solicitud(usuario: str, codeudor: str = ""):
    """None si la solicitud puede seguir; si no, el motivo en palabras para el asociado o el administrador."""
    if es_codeudor_activo(usuario):
        return ("Usted es codeudor de un crédito vigente. No puede solicitar un préstamo "
                "hasta que ese crédito esté pagado.")
    if codeudor and tiene_credito_vigente(codeudor):
        return "La persona indicada como codeudor tiene un crédito vigente y no puede ser codeudor."
    return None


def get_plan(usuario: str):
    with _pool().connection() as conn:
        filas = conn.execute(
            "SELECT cuota_num, mes_anio, intereses, capital, saldo, estado "
            "FROM cuotas WHERE usuario = %s ORDER BY cuota_num", (usuario,)
        ).fetchall()
    return _filas_plan(filas)


_INSERT_CUOTA = (
    "INSERT INTO cuotas (usuario, cuota_num, mes_anio, intereses, capital, saldo, estado) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s)"
)


def crear_prestamo(usuario: str, monto: float, plazo: int, tasa: float, cuota: float, plan,
                   linea: str = "", codeudor: str = ""):
    """Crea el préstamo y su plan de pagos en una sola transacción."""
    with _pool().connection() as conn:
        conn.execute(
            "INSERT INTO prestamos (usuario, monto, plazo, tasa_mv, cuota, linea_credito, codeudor) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (usuario, monto, plazo, tasa, cuota, linea or "", codeudor or ""),
        )
        with conn.cursor() as cur:
            cur.executemany(_INSERT_CUOTA, [
                (usuario, r["cuota_num"], r["mes_anio"], r["intereses"], r["capital"], r["saldo"], r["estado"])
                for r in plan
            ])


ESTADO_CREDITO_TEXTO = {
    "al_dia": "Al día", "mora": "En mora", "pendiente": "Pendiente este mes",
    "finalizado": "Finalizado", "sin_plan": "Sin plan",
}


def guardar_libro(nombre: str, contenido_b64: str, usuario: str):
    """Guarda el Excel del fondo (reemplaza el anterior)."""
    with _pool().connection() as conn:
        conn.execute(
            "INSERT INTO libro_fondo (id, nombre, contenido, subido_en, subido_por) "
            "VALUES (1, %s, %s, now(), %s) "
            "ON CONFLICT (id) DO UPDATE SET nombre = EXCLUDED.nombre, contenido = EXCLUDED.contenido, "
            "subido_en = now(), subido_por = EXCLUDED.subido_por",
            (nombre, contenido_b64, usuario),
        )


def guardar_estado_fondo(d: dict, usuario: str):
    """Guarda el estado de cuenta del fondo (reemplaza el anterior)."""
    with _pool().connection() as conn:
        conn.execute(
            "INSERT INTO estado_fondo (id, fecha_corte, saldo_cuenta, abonos_siguiente_mes, abonos_num, "
            "prestamos_num, prestamos_total, cdt_monto, cdt_vence, actualizado_por, actualizado_en) "
            "VALUES (1, %s, %s, %s, %s, %s, %s, %s, %s, %s, now()) "
            "ON CONFLICT (id) DO UPDATE SET fecha_corte = EXCLUDED.fecha_corte, "
            "saldo_cuenta = EXCLUDED.saldo_cuenta, abonos_siguiente_mes = EXCLUDED.abonos_siguiente_mes, "
            "abonos_num = EXCLUDED.abonos_num, prestamos_num = EXCLUDED.prestamos_num, "
            "prestamos_total = EXCLUDED.prestamos_total, cdt_monto = EXCLUDED.cdt_monto, "
            "cdt_vence = EXCLUDED.cdt_vence, actualizado_por = EXCLUDED.actualizado_por, "
            "actualizado_en = now()",
            (d["fecha_corte"], d["saldo_cuenta"], d["abonos_siguiente_mes"], d["abonos_num"],
             d["prestamos_num"], d["prestamos_total"], d["cdt_monto"], d["cdt_vence"], usuario),
        )


def get_estado_fondo():
    """Devuelve el estado de cuenta del fondo, o None si aún no se ha registrado."""
    with _pool().connection() as conn:
        f = conn.execute(
            "SELECT to_char(fecha_corte, 'YYYY-MM-DD') AS fecha_corte, saldo_cuenta, "
            "abonos_siguiente_mes, abonos_num, prestamos_num, prestamos_total, cdt_monto, "
            "to_char(cdt_vence, 'YYYY-MM-DD') AS cdt_vence "
            "FROM estado_fondo WHERE id = 1"
        ).fetchone()
    if not f:
        return None
    return {
        "fecha_corte": f["fecha_corte"], "cdt_vence": f["cdt_vence"],
        "saldo_cuenta": float(f["saldo_cuenta"]), "abonos_siguiente_mes": float(f["abonos_siguiente_mes"]),
        "abonos_num": int(f["abonos_num"]), "prestamos_num": int(f["prestamos_num"]),
        "prestamos_total": float(f["prestamos_total"]), "cdt_monto": float(f["cdt_monto"]),
    }


def get_libro():
    with _pool().connection() as conn:
        return conn.execute(
            "SELECT nombre, contenido, subido_por, "
            "to_char(subido_en AT TIME ZONE 'America/Bogota', 'YYYY-MM-DD HH24:MI') AS subido_en "
            "FROM libro_fondo WHERE id = 1"
        ).fetchone()


def resumen_creditos():
    """Un renglón por crédito registrado en la app: cuota actual, saldo y si está al día."""
    with _pool().connection() as conn:
        prestamos = conn.execute(
            "SELECT p.usuario, u.nombre, p.monto, p.plazo, p.cuota FROM prestamos p "
            "JOIN usuarios u ON u.usuario = p.usuario ORDER BY u.nombre"
        ).fetchall()
    hoy = date.today()
    salida = []
    for p in prestamos:
        plan = get_plan(p["usuario"])
        actual = L.cuota_actual(plan)
        saldo, _ = saldo_pendiente(p["usuario"])
        salida.append({
            "usuario": p["usuario"], "nombre": p["nombre"], "monto": _f(p["monto"]),
            "plazo": int(p["plazo"]), "cuota": _f(p["cuota"]),
            "cuota_actual": actual["cuota_num"] if actual else "",
            "mes_cuota": actual["mes_anio"] if actual else "",
            "saldo": saldo,
            "estado": ESTADO_CREDITO_TEXTO.get(L.estado_credito(plan, hoy), ""),
        })
    return salida


def aprobar_retanqueo(solicitud_id: int, tasa: float) -> dict:
    """Activa un retanqueo ya aprobado por el administrador, cuando el asociado confirma que recibió el dinero.
    Cancela el crédito vigente y crea el nuevo por el valor solicitado.

    - El plazo es el de la solicitud; la tasa es la que se maneja en el fondo.
    - El saldo del crédito viejo se cancela; la diferencia (excedente) se le entrega al asociado.
    - El plan anterior se guarda en prestamos_historial.
    Todo ocurre en una sola transacción: si algo falla, no queda nada a medias.
    """
    with _pool().connection() as conn:
        sol = conn.execute(
            "SELECT usuario, linea_credito, valor_solicitado, numero_cuotas, estado, recibido_en AS recibido, "
            "saldo_cancelar, codeudor FROM solicitudes WHERE id = %s FOR UPDATE", (solicitud_id,)
        ).fetchone()
        if not sol:
            raise ValueError("La solicitud no existe.")
        if "Retanqueo" not in sol["linea_credito"] and _f(sol["saldo_cancelar"]) <= 0:
            raise ValueError("Esta solicitud no cancela un crédito vigente.")
        if sol["estado"] != "Aprobado":
            raise ValueError("La solicitud debe estar aprobada por el administrador antes de activarla.")
        if sol["recibido"] is not None:
            raise ValueError("Esta solicitud ya fue activada.")
        usuario = sol["usuario"]
        valor = _f(sol["valor_solicitado"])
        plazo = int(sol["numero_cuotas"])

        prest = conn.execute(
            "SELECT monto, plazo, tasa_mv, cuota FROM prestamos WHERE usuario = %s FOR UPDATE", (usuario,)
        ).fetchone()
        if not prest:
            raise ValueError("El asociado no tiene un crédito vigente para retanquear.")
        fila = conn.execute(
            "SELECT saldo FROM cuotas WHERE usuario = %s AND lower(estado) IN ('pagado', 'pagada') "
            "ORDER BY cuota_num DESC LIMIT 1", (usuario,)
        ).fetchone()
        saldo = _f(fila["saldo"]) if fila else _f(prest["monto"])
        if saldo <= 0:
            raise ValueError("El crédito vigente ya está pagado; no hay saldo que retanquear.")
        if valor <= saldo:
            raise ValueError(f"El valor solicitado debe ser mayor al saldo pendiente ({saldo:,.0f}).")

        plan_viejo = conn.execute(
            "SELECT cuota_num, mes_anio, intereses, capital, saldo, estado FROM cuotas "
            "WHERE usuario = %s ORDER BY cuota_num", (usuario,)
        ).fetchall()
        conn.execute(
            "INSERT INTO prestamos_historial (usuario, monto, plazo, tasa_mv, cuota, motivo, plan_json) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (usuario, _f(prest["monto"]), int(prest["plazo"]), _f(prest["tasa_mv"]), _f(prest["cuota"]),
             f"Retanqueo aprobado (solicitud {solicitud_id})",
             json.dumps(_filas_plan(plan_viejo), default=str)),
        )
        conn.execute("DELETE FROM cuotas WHERE usuario = %s", (usuario,))
        conn.execute("DELETE FROM prestamos WHERE usuario = %s", (usuario,))

        primera = L.sumar_meses(date.today().replace(day=1), 1)
        cuota, plan = L.generar_plan(valor, plazo, tasa, primera)
        conn.execute(
            "INSERT INTO prestamos (usuario, monto, plazo, tasa_mv, cuota, linea_credito, codeudor) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (usuario, valor, plazo, tasa, cuota, sol["linea_credito"], sol["codeudor"] or ""),
        )
        with conn.cursor() as cur:
            cur.executemany(_INSERT_CUOTA, [
                (usuario, r["cuota_num"], r["mes_anio"], r["intereses"], r["capital"], r["saldo"], r["estado"])
                for r in plan
            ])
        conn.execute("UPDATE solicitudes SET recibido_en = now() WHERE id = %s", (solicitud_id,))
    return {"usuario": usuario, "saldo_cancelado": saldo, "excedente": valor - saldo,
            "nuevo_monto": valor, "plazo": plazo, "cuota": cuota}


def regenerar_plan_tasa_fondo(usuario: str) -> dict:
    """Recalcula el plan completo del crédito vigente desde su monto original y plazo, con la tasa fija del fondo.
    Las cuotas que ya estaban pagadas siguen pagadas. El plan anterior queda en prestamos_historial.
    Todo en una sola transacción."""
    with _pool().connection() as conn:
        prest = conn.execute(
            "SELECT monto, plazo, tasa_mv, cuota FROM prestamos WHERE usuario = %s FOR UPDATE", (usuario,)
        ).fetchone()
        if not prest:
            raise ValueError("El asociado no tiene un crédito vigente.")
        plan_viejo = _filas_plan(conn.execute(
            "SELECT cuota_num, mes_anio, intereses, capital, saldo, estado FROM cuotas "
            "WHERE usuario = %s ORDER BY cuota_num", (usuario,)).fetchall())
        primera_fila = next((r for r in plan_viejo if r["cuota_num"] == 1), None)
        fecha_primera = L.parsear_mes(primera_fila["mes_anio"]) if primera_fila else None
        if fecha_primera is None:
            raise ValueError("No se pudo leer el mes de la primera cuota del plan actual.")

        monto = _f(prest["monto"])
        plazo = int(prest["plazo"])
        cuota, plan = L.generar_plan(monto, plazo, L.TASA_MENSUAL_DEFAULT, fecha_primera)
        pagadas = {r["cuota_num"] for r in plan_viejo
                   if r["cuota_num"] > 0 and str(r["estado"]).strip().lower() in L.ESTADOS_PAGADO}
        filas = []
        for r in plan:
            r = dict(r)
            if r["cuota_num"] in pagadas:
                r["estado"] = "Pagado"
            filas.append(r)

        conn.execute(
            "INSERT INTO prestamos_historial (usuario, monto, plazo, tasa_mv, cuota, motivo, plan_json) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (usuario, monto, plazo, _f(prest["tasa_mv"]), _f(prest["cuota"]),
             "Plan regenerado a la tasa fija del fondo (8,7 % E.A.)",
             json.dumps(_filas_plan(plan_viejo), default=str)),
        )
        conn.execute("DELETE FROM cuotas WHERE usuario = %s", (usuario,))
        conn.execute("UPDATE prestamos SET tasa_mv = %s, cuota = %s WHERE usuario = %s",
                     (L.TASA_MENSUAL_DEFAULT, cuota, usuario))
        with conn.cursor() as cur:
            cur.executemany(_INSERT_CUOTA, [
                (usuario, r["cuota_num"], r["mes_anio"], r["intereses"], r["capital"], r["saldo"], r["estado"])
                for r in filas
            ])
    return {"cuota_anterior": _f(prest["cuota"]), "cuota_nueva": float(cuota),
            "pagadas": len(pagadas), "plazo": plazo, "monto": monto}


def actualizar_linea_codeudor(usuario: str, linea: str, codeudor: str):
    """Corrige la línea y el codeudor de un crédito ya registrado."""
    with _pool().connection() as conn:
        conn.execute("UPDATE prestamos SET linea_credito = %s, codeudor = %s WHERE usuario = %s",
                     (linea or "", codeudor or "", usuario))


def registrar_pago(usuario: str, num_cuota: int, interes: float, capital: float, modo: str):
    """Registra un pago y recalcula el plan según el modo, en una sola transacción."""
    with _pool().connection() as conn:
        pr = conn.execute("SELECT tasa_mv FROM prestamos WHERE usuario = %s", (usuario,)).fetchone()
        if not pr:
            raise ValueError("El usuario no tiene préstamo registrado.")
        filas = _filas_plan(conn.execute(
            "SELECT cuota_num, mes_anio, intereses, capital, saldo, estado "
            "FROM cuotas WHERE usuario = %s ORDER BY cuota_num", (usuario,)
        ).fetchall())
        if not filas:
            raise ValueError("El usuario no tiene plan de pagos.")

        nuevo = L.recalcular_tras_pago(filas, num_cuota, interes, capital, modo, tasa=_f(pr["tasa_mv"]))

        conn.execute("DELETE FROM cuotas WHERE usuario = %s", (usuario,))
        with conn.cursor() as cur:
            cur.executemany(_INSERT_CUOTA, [
                (usuario, r["cuota_num"], r["mes_anio"], r["intereses"], r["capital"], r["saldo"], r["estado"])
                for r in nuevo
            ])
        # Guardar en el crédito la nueva cuota (la del próximo mes sin pagar) y el nuevo plazo.
        futuras = [r for r in nuevo if r["cuota_num"] > num_cuota
                   and str(r["estado"]).lower() not in L.ESTADOS_PAGADO]
        plazo_nuevo = max((r["cuota_num"] for r in nuevo if r["cuota_num"] > 0), default=0)
        if futuras:
            proxima = futuras[0]
            cuota_nueva = round(_f(proxima["intereses"]) + _f(proxima["capital"]), 2)
            conn.execute("UPDATE prestamos SET cuota = %s, plazo = %s WHERE usuario = %s",
                         (cuota_nueva, plazo_nuevo, usuario))
        else:
            conn.execute("UPDATE prestamos SET plazo = %s WHERE usuario = %s", (plazo_nuevo, usuario))


# ---------- notificaciones de pago ----------
_FECHA_LOCAL = "to_char(fecha_subida AT TIME ZONE 'America/Bogota', 'YYYY-MM-DD HH24:MI') AS fecha"


def _numero_cuota(mes_cuota: str):
    """Extrae el número de 'Cuota #N ...'. Devuelve None si el texto no lo trae."""
    m = re.search(r"Cuota #(\d+)", mes_cuota or "")
    return int(m.group(1)) if m else None


def insertar_comprobante(usuario: str, nombre: str, mes_cuota: str, observaciones: str) -> str:
    """Crea la notificación.

    Devuelve:
      'creado'               -> se guardó
      'pendiente_existente'  -> ya hay una notificación pendiente para esa cuota (evita duplicados)
      'cuota_pagada'         -> la cuota ya está pagada
    """
    n = _numero_cuota(mes_cuota)
    with _pool().connection() as conn:
        # Bloqueo por asociado: dos clics seguidos se procesan uno después del otro.
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (usuario,))
        if n is not None:
            pagada = conn.execute(
                "SELECT 1 FROM cuotas WHERE usuario = %s AND cuota_num = %s AND lower(estado) IN ('pagado', 'pagada')",
                (usuario, n),
            ).fetchone()
            if pagada:
                return "cuota_pagada"
            existe = conn.execute(
                "SELECT 1 FROM comprobantes WHERE usuario = %s AND estado = 'Pendiente' AND mes_cuota LIKE %s LIMIT 1",
                (usuario, f"Cuota #{n} %"),
            ).fetchone()
        else:
            existe = conn.execute(
                "SELECT 1 FROM comprobantes WHERE usuario = %s AND estado = 'Pendiente' AND mes_cuota = %s LIMIT 1",
                (usuario, mes_cuota),
            ).fetchone()
        if existe:
            return "pendiente_existente"
        conn.execute(
            "INSERT INTO comprobantes (usuario, nombre, mes_cuota, nombre_archivo, tipo_archivo, "
            "archivo_b64, observaciones, estado) VALUES (%s, %s, %s, 'Sin comprobante', 'text/plain', '', %s, 'Pendiente')",
            (usuario, nombre, mes_cuota, observaciones),
        )
        return "creado"


def listar_comprobantes(estado: str):
    with _pool().connection() as conn:
        return conn.execute(
            f"SELECT id, usuario, nombre, mes_cuota, {_FECHA_LOCAL}, observaciones, estado "
            "FROM comprobantes WHERE estado = %s ORDER BY fecha_subida DESC", (estado,)
        ).fetchall()


def aprobar_comprobante(comprobante_id: int) -> bool:
    """Marca el comprobante como aprobado y la cuota notificada como pagada."""
    with _pool().connection() as conn:
        fila = conn.execute(
            "SELECT usuario, mes_cuota FROM comprobantes WHERE id = %s AND estado = 'Pendiente'",
            (comprobante_id,),
        ).fetchone()
        if not fila:
            return False
        conn.execute("UPDATE comprobantes SET estado = 'Aprobado' WHERE id = %s", (comprobante_id,))
        n = _numero_cuota(fila["mes_cuota"])
        if n is not None:
            conn.execute(
                "UPDATE cuotas SET estado = 'Pagado' WHERE usuario = %s AND cuota_num = %s",
                (fila["usuario"], n),
            )
    return True


def _liberar_cuota(conn, usuario: str, mes_cuota: str):
    """Si la cuota ya no tiene ningún pago aprobado, vuelve a quedar pendiente."""
    n = _numero_cuota(mes_cuota)
    if n is None:
        return
    otro = conn.execute(
        "SELECT 1 FROM comprobantes WHERE usuario = %s AND estado = 'Aprobado' AND mes_cuota LIKE %s LIMIT 1",
        (usuario, f"Cuota #{n} %"),
    ).fetchone()
    if not otro:
        conn.execute("UPDATE cuotas SET estado = 'Pendiente' WHERE usuario = %s AND cuota_num = %s", (usuario, n))


def revertir_comprobante(comprobante_id: int) -> bool:
    """Pasa un pago aprobado a pendiente y libera la cuota."""
    with _pool().connection() as conn:
        f = conn.execute("SELECT usuario, mes_cuota, estado FROM comprobantes WHERE id = %s", (comprobante_id,)).fetchone()
        if not f or f["estado"] != "Aprobado":
            return False
        conn.execute("UPDATE comprobantes SET estado = 'Pendiente' WHERE id = %s", (comprobante_id,))
        _liberar_cuota(conn, f["usuario"], f["mes_cuota"])
    return True


def eliminar_comprobante(comprobante_id: int) -> bool:
    """Elimina una notificación. Si era un pago aprobado, libera la cuota."""
    with _pool().connection() as conn:
        f = conn.execute("SELECT usuario, mes_cuota, estado FROM comprobantes WHERE id = %s", (comprobante_id,)).fetchone()
        if not f:
            return False
        conn.execute("DELETE FROM comprobantes WHERE id = %s", (comprobante_id,))
        if f["estado"] == "Aprobado":
            _liberar_cuota(conn, f["usuario"], f["mes_cuota"])
    return True


# ---------- solicitudes de crédito ----------
def insertar_solicitud(usuario: str, nombre: str, linea: str, valor: float, numero_cuotas: int,
                       codeudor: str = "", ahorro: float = 0.0, saldo_cancelar: float = 0.0,
                       correo: str = "", telefono: str = "", direccion: str = ""):
    with _pool().connection() as conn:
        conn.execute(
            "INSERT INTO solicitudes (usuario, nombre, linea_credito, valor_solicitado, numero_cuotas, estado, "
            "codeudor, ahorro, saldo_cancelar, correo, telefono, direccion) "
            "VALUES (%s, %s, %s, %s, %s, 'Pendiente', %s, %s, %s, %s, %s, %s)",
            (usuario, nombre, linea, valor, numero_cuotas, codeudor, ahorro, saldo_cancelar,
             correo or "", telefono or "", direccion or ""),
        )


def listar_solicitudes():
    with _pool().connection() as conn:
        filas = conn.execute(
            "SELECT id, usuario, nombre, linea_credito, valor_solicitado, numero_cuotas, codeudor, "
            "(SELECT cu.nombre FROM usuarios cu WHERE cu.usuario = solicitudes.codeudor) AS codeudor_nombre, "
            "correo, telefono, direccion, "
            "ahorro, saldo_cancelar, "
            "to_char(fecha_solicitud AT TIME ZONE 'America/Bogota', 'YYYY-MM-DD HH24:MI') AS fecha, estado, "
            "to_char(recibido_en AT TIME ZONE 'America/Bogota', 'YYYY-MM-DD HH24:MI') AS recibido "
            "FROM solicitudes ORDER BY fecha_solicitud DESC"
        ).fetchall()
    for f in filas:
        f["valor_solicitado"] = _f(f["valor_solicitado"])
        f["ahorro"] = _f(f["ahorro"])
        f["saldo_cancelar"] = _f(f["saldo_cancelar"])
    return filas


def actualizar_solicitud(solicitud_id: int, estado: str):
    with _pool().connection() as conn:
        conn.execute("UPDATE solicitudes SET estado = %s WHERE id = %s", (estado, solicitud_id))


def eliminar_solicitud(solicitud_id: int):
    """Borra una solicitud. No se borra una aprobada, porque ya cambió un crédito."""
    with _pool().connection() as conn:
        fila = conn.execute("SELECT estado FROM solicitudes WHERE id = %s", (solicitud_id,)).fetchone()
        if not fila:
            raise ValueError("La solicitud no existe.")
        if fila["estado"] == "Aprobado":
            raise ValueError("Una solicitud aprobada no se puede borrar: ya cambió el crédito del asociado.")
        conn.execute("DELETE FROM solicitudes WHERE id = %s", (solicitud_id,))


def confirmar_recepcion(solicitud_id: int, usuario: str):
    """El asociado confirma que recibió el dinero de una solicitud aprobada.
    Un retanqueo se activa aquí (cancela el crédito viejo y crea el nuevo).
    Para Express y Ordinario queda registrada la confirmación; el préstamo se registra desde el administrador."""
    with _pool().connection() as conn:
        sol = conn.execute(
            "SELECT usuario, linea_credito, estado, recibido_en, saldo_cancelar FROM solicitudes WHERE id = %s",
            (solicitud_id,)).fetchone()
    if not sol or sol["usuario"] != usuario:
        raise ValueError("La solicitud no existe.")
    if sol["estado"] != "Aprobado":
        raise ValueError("Esta solicitud todavía no está aprobada.")
    if sol["recibido_en"] is not None:
        raise ValueError("Ya confirmó la recepción de esta solicitud.")
    if "Retanqueo" in sol["linea_credito"] or _f(sol["saldo_cancelar"]) > 0:
        return aprobar_retanqueo(solicitud_id, L.TASA_MENSUAL_DEFAULT)
    with _pool().connection() as conn:
        conn.execute("UPDATE solicitudes SET recibido_en = now() WHERE id = %s", (solicitud_id,))
    return None


def codeudor_del_credito_vigente(usuario: str):
    """Cédula del codeudor del crédito Ordinario aprobado más reciente del asociado. None si no tiene."""
    with _pool().connection() as conn:
        fila = conn.execute(
            "SELECT codeudor FROM solicitudes WHERE usuario = %s AND estado = 'Aprobado' "
            "AND linea_credito LIKE '%%Ordinario%%' AND COALESCE(codeudor, '') <> '' "
            "ORDER BY fecha_solicitud DESC LIMIT 1", (usuario,)).fetchone()
    return fila["codeudor"] if fila else None


def solicitudes_de_usuario(usuario: str):
    """Solicitudes de crédito de un asociado, con su estado."""
    with _pool().connection() as conn:
        filas = conn.execute(
            "SELECT id, linea_credito, valor_solicitado, numero_cuotas, "
            "to_char(fecha_solicitud AT TIME ZONE 'America/Bogota', 'YYYY-MM-DD') AS fecha, estado, "
            "to_char(recibido_en AT TIME ZONE 'America/Bogota', 'YYYY-MM-DD') AS recibido "
            "FROM solicitudes WHERE usuario = %s ORDER BY fecha_solicitud DESC",
            (usuario,),
        ).fetchall()
    for f in filas:
        f["valor_solicitado"] = _f(f["valor_solicitado"])
    return filas


# ---------- ahorro (aportes mensuales) ----------
def ahorro_total(usuario: str) -> float:
    """Ahorro acumulado: carga histórica (hasta el mes de corte) más los aportes mensuales posteriores al corte."""
    with _pool().connection() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(a.valor), 0) AS mensual, "
            "COALESCE((SELECT monto FROM ahorro_historico WHERE usuario = %s), 0) AS historico, "
            "COALESCE((SELECT hasta_anio * 100 + hasta_mes FROM ahorro_historico WHERE usuario = %s), 0) AS corte "
            "FROM aportes a WHERE a.usuario = %s AND (a.anio * 100 + a.mes) > "
            "COALESCE((SELECT hasta_anio * 100 + hasta_mes FROM ahorro_historico WHERE usuario = %s), 0)",
            (usuario, usuario, usuario, usuario),
        ).fetchone()
    return _f(row["historico"]) + _f(row["mensual"])


def guardar_ahorro_historico(anio: int, mes: int, valores: dict):
    """valores: {usuario: monto acumulado hasta anio/mes}. Reemplaza la carga anterior."""
    with _pool().connection() as conn:
        for usuario, monto in valores.items():
            conn.execute(
                "INSERT INTO ahorro_historico (usuario, monto, hasta_anio, hasta_mes) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (usuario) DO UPDATE SET monto = EXCLUDED.monto, "
                "hasta_anio = EXCLUDED.hasta_anio, hasta_mes = EXCLUDED.hasta_mes",
                (usuario, monto, anio, mes),
            )


def get_ahorro_historico():
    """{usuario: monto} de la carga histórica y el corte (anio, mes) si existe."""
    with _pool().connection() as conn:
        filas = conn.execute("SELECT usuario, monto, hasta_anio, hasta_mes FROM ahorro_historico").fetchall()
    montos = {f["usuario"]: _f(f["monto"]) for f in filas}
    corte = (int(filas[0]["hasta_anio"]), int(filas[0]["hasta_mes"])) if filas else None
    return montos, corte


def aportes_del_mes(anio: int, mes: int) -> dict:
    with _pool().connection() as conn:
        filas = conn.execute(
            "SELECT usuario, valor FROM aportes WHERE anio = %s AND mes = %s", (anio, mes)
        ).fetchall()
    return {f["usuario"]: _f(f["valor"]) for f in filas}


def total_aportes_app() -> float:
    """Ahorro acumulado de todos los asociados: carga histórica más aportes posteriores al corte."""
    with _pool().connection() as conn:
        row = conn.execute(
            "SELECT COALESCE((SELECT SUM(monto) FROM ahorro_historico), 0) AS historico, "
            "COALESCE((SELECT SUM(a.valor) FROM aportes a WHERE (a.anio * 100 + a.mes) > "
            "COALESCE((SELECT MAX(hasta_anio * 100 + hasta_mes) FROM ahorro_historico), 0)), 0) AS mensual"
        ).fetchone()
    return _f(row["historico"]) + _f(row["mensual"])


def verificar_aportes_mes(anio: int, mes: int, usuarios: list, monto: float):
    """El admin confirma que estos asociados pagaron el aporte del mes.
    Registra el monto solo si no hay ya un aporte para ese mes (así no se duplica).
    Devuelve (registrados, ya_existian)."""
    registrados, ya_existian = [], []
    with _pool().connection() as conn:
        for usuario in usuarios:
            fila = conn.execute(
                "SELECT valor FROM aportes WHERE usuario = %s AND anio = %s AND mes = %s",
                (usuario, anio, mes)).fetchone()
            if fila:
                ya_existian.append(usuario)
                continue
            conn.execute(
                "INSERT INTO aportes (usuario, anio, mes, valor) VALUES (%s, %s, %s, %s)",
                (usuario, anio, mes, monto))
            registrados.append(usuario)
    return registrados, ya_existian


def guardar_aportes_del_mes(anio: int, mes: int, valores: dict):
    """valores: {usuario: valor}. Crea o actualiza el aporte de cada asociado para ese mes."""
    with _pool().connection() as conn:
        for usuario, valor in valores.items():
            conn.execute(
                "INSERT INTO aportes (usuario, anio, mes, valor) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (usuario, anio, mes) DO UPDATE SET valor = EXCLUDED.valor",
                (usuario, anio, mes, valor),
            )


# ---------- resumen del fondo ----------
def resumen_fondo():
    with _pool().connection() as conn:
        prest = conn.execute(
            "SELECT count(*) AS n, COALESCE(sum(monto), 0) AS total FROM prestamos").fetchone()
        cobro = conn.execute(
            "SELECT count(*) AS n, COALESCE(sum(intereses), 0) AS intereses, COALESCE(sum(capital), 0) AS capital "
            "FROM cuotas WHERE cuota_num > 0 AND lower(estado) IN ('pagado', 'pagada')").fetchone()
        pend = conn.execute(
            "SELECT count(*) AS n FROM comprobantes WHERE estado = 'Pendiente'").fetchone()
    total = _f(prest["total"])
    capital = _f(cobro["capital"])
    return {
        "prestamos": int(prest["n"]),
        "total_prestado": total,
        "cuotas_pagadas": int(cobro["n"]),
        "intereses_cobrados": _f(cobro["intereses"]),
        "capital_cobrado": capital,
        "saldo_por_cobrar": max(0.0, total - capital),
        "comprobantes_pendientes": int(pend["n"]),
    }
