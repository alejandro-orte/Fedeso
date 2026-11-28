"""Hash de contraseñas con PBKDF2-SHA256 (solo librería estándar)."""
import hashlib
import hmac
import secrets

ITERACIONES = 600_000
PREFIJO = "pbkdf2_sha256"


def hash_password(texto: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", texto.encode("utf-8"), bytes.fromhex(salt), ITERACIONES)
    return f"{PREFIJO}${ITERACIONES}${salt}${dk.hex()}"


MAX_INTENTOS = 5          # intentos fallidos permitidos...
VENTANA_BLOQUEO = 15 * 60  # ...antes de bloquear el usuario por 15 minutos (segundos)
MIN_LONGITUD_CLAVE = 8


class LimitadorIntentos:
    """Bloquea temporalmente un usuario tras varios intentos de ingreso fallidos.

    Vive en memoria del servidor: se reinicia si la app se reinicia.
    """

    def __init__(self, max_intentos=MAX_INTENTOS, ventana=VENTANA_BLOQUEO, reloj=None):
        import threading
        import time
        self._max = max_intentos
        self._ventana = ventana
        self._reloj = reloj or time.monotonic
        self._fallos = {}  # usuario -> (cantidad, momento_del_ultimo_fallo, momento_bloqueo)
        self._lock = threading.Lock()

    def segundos_bloqueado(self, usuario: str) -> int:
        """0 si puede intentar; si no, los segundos que faltan para volver a intentar."""
        with self._lock:
            ahora = self._reloj()
            _, _, bloqueo = self._fallos.get(usuario, (0, 0, None))
            if bloqueo is None:
                return 0
            restante = self._ventana - (ahora - bloqueo)
            if restante <= 0:
                self._fallos.pop(usuario, None)
                return 0
            return int(restante) + 1

    def registrar_fallo(self, usuario: str):
        with self._lock:
            ahora = self._reloj()
            cantidad, _, _ = self._fallos.get(usuario, (0, 0, None))
            cantidad += 1
            bloqueo = ahora if cantidad >= self._max else None
            self._fallos[usuario] = (cantidad, ahora, bloqueo)

    def limpiar(self, usuario: str):
        with self._lock:
            self._fallos.pop(usuario, None)


def clave_es_valida(texto: str) -> bool:
    return len(texto) >= MIN_LONGITUD_CLAVE


def verificar_password(texto: str, almacenado: str) -> bool:
    try:
        prefijo, iteraciones, salt, esperado = almacenado.split("$")
    except ValueError:
        return False
    if prefijo != PREFIJO:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", texto.encode("utf-8"), bytes.fromhex(salt), int(iteraciones))
    return hmac.compare_digest(dk.hex(), esperado)
