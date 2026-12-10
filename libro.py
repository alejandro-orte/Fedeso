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
