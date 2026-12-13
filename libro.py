"""Lectura de las hojas del Excel del fondo para mostrarlas en la app (solo lectura)."""
import base64
import io
from datetime import date, datetime

import openpyxl
import pandas as pd

# Hojas del libro que se muestran. Las hojas de cada asociado no se muestran.
HOJAS_VISIBLES = ["Aportes 2022-2024", "Aportes 2019 - 2021", "Rentabilidad", "Estado CTA"]
MAX_FILAS = 120
MAX_COLUMNAS = 40


def _texto(valor):
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    if isinstance(valor, int):
        return f"{valor:,}"
    if isinstance(valor, float):
        if valor.is_integer() and 1900 <= valor <= 2100:
            return str(int(valor))  # años
        if valor.is_integer():
            return f"{int(valor):,}"
        return f"{valor:,.2f}" if abs(valor) >= 1 else f"{valor:.6f}"
    if isinstance(valor, (datetime, date)):
        return valor.strftime("%Y-%m-%d")
    return str(valor)


def hoja_a_tabla(contenido_b64: str, hoja: str) -> pd.DataFrame:
    """Devuelve la hoja como tabla de texto, sin encabezado propio, tal como se ve en Excel."""
    libro = openpyxl.load_workbook(io.BytesIO(base64.b64decode(contenido_b64)), data_only=True, read_only=True)
    try:
        if hoja not in libro.sheetnames:
            raise ValueError(f"El libro no tiene la hoja '{hoja}'.")
        filas = [list(f) for f in libro[hoja].iter_rows(max_row=MAX_FILAS, max_col=MAX_COLUMNAS, values_only=True)]
    finally:
        libro.close()
    while filas and all(v is None or str(v).strip() == "" for v in filas[-1]):
        filas.pop()
    if not filas:
        return pd.DataFrame()
    ancho = max(len(f) for f in filas)
    filas = [[_texto(v) for v in f] + [""] * (ancho - len(f)) for f in filas]
    return pd.DataFrame(filas)


def hojas_disponibles(contenido_b64: str):
    libro = openpyxl.load_workbook(io.BytesIO(base64.b64decode(contenido_b64)), read_only=True)
    try:
        return [h for h in HOJAS_VISIBLES if h in libro.sheetnames]
    finally:
        libro.close()


def total_aportes_excel(contenido_b64: str):
    """Total acumulado de aportes que trae el Excel (fila 'Total Aportes', última columna con dato).
    Devuelve None si no lo encuentra."""
    libro = openpyxl.load_workbook(io.BytesIO(base64.b64decode(contenido_b64)), read_only=True, data_only=True)
    try:
        if "Aportes 2022-2024" not in libro.sheetnames:
            return None
        ws = libro["Aportes 2022-2024"]
        resultado = None
        # Hay dos filas con ese nombre: 'Total aportes' (del mes) y 'Total Aportes' (acumulado).
        # El acumulado está más abajo, así que se queda con la última coincidencia.
        for fila in ws.iter_rows(min_row=1, max_row=ws.max_row, values_only=True):
            etiqueta = fila[1] if len(fila) > 1 else None
            if isinstance(etiqueta, str) and etiqueta.strip().lower() == "total aportes":
                numeros = [v for v in fila[2:] if isinstance(v, (int, float))]
                if numeros:
                    resultado = float(numeros[-1])
        return resultado
    finally:
        libro.close()
