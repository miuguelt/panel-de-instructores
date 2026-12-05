"""Generación de la Hoja de Control GD-F-003 por aprendiz.

La plantilla oficial (Versión 04) ya trae diligenciados la sede, el centro, la
dependencia, la serie y su código. Este servicio solo completa
``IDENTIFICACIÓN DEL EXPEDIENTE`` con la línea del aprendiz, de modo que cada
descarga corresponda al expediente de una persona.
"""

from __future__ import annotations

import copy
import io
import math
import re
import zipfile
from pathlib import Path
from typing import Iterable

import openpyxl
from openpyxl.worksheet.properties import PageSetupProperties

from app.services.expediente_aprendiz import (
    linea_expediente,
    ordenar_aprendices,
    sin_acentos,
)

HOJA_FORMATO = 'Formato GD-F-003'
CELDA_EXPEDIENTE = 'D11'
FILA_EXPEDIENTE = 11

# La plantilla reserva dos líneas (32,25 pt) para la identificación del
# expediente; si la línea del aprendiz es más larga se amplía la fila.
ALTO_MINIMO_EXPEDIENTE = 32.25
ALTO_POR_LINEA = 13.5
LINEAS_RESERVADAS = 2
CARACTERES_POR_LINEA = 105


def ruta_plantilla_gd_f_003() -> Path:
    """Ruta canónica a la plantilla oficial GD-F-003 en docs/Formatos."""
    raiz = Path(__file__).resolve().parents[2]
    return raiz / 'docs' / 'Formatos' / 'GD-F-003_HojaControl.xlsx'


def _ajustar_identificacion(hoja, texto: str) -> None:
    """Escribe la línea del expediente y habilita el ajuste de texto de la celda."""
    celda = hoja[CELDA_EXPEDIENTE]
    celda.value = texto
    alineacion = copy.copy(celda.alignment)
    alineacion.wrap_text = True
    celda.alignment = alineacion

    lineas = max(1, math.ceil(len(texto) / CARACTERES_POR_LINEA))
    if lineas > LINEAS_RESERVADAS:
        hoja.row_dimensions[FILA_EXPEDIENTE].height = max(
            ALTO_MINIMO_EXPEDIENTE, ALTO_POR_LINEA * lineas
        )


def _ajustar_impresion(hoja) -> None:
    """Ajusta la hoja a una sola página; la plantilla no trae la escala configurada."""
    hoja.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    hoja.page_setup.fitToWidth = 1
    hoja.page_setup.fitToHeight = 1


def generar_hoja_control(ficha, aprendiz) -> bytes:
    """Devuelve la hoja de control de un aprendiz diligenciada en bytes."""
    libro = openpyxl.load_workbook(ruta_plantilla_gd_f_003())
    hoja = libro[HOJA_FORMATO]
    _ajustar_identificacion(hoja, linea_expediente(ficha, aprendiz))
    _ajustar_impresion(hoja)

    buffer = io.BytesIO()
    libro.save(buffer)
    return buffer.getvalue()


def _nombre_archivo(aprendiz) -> str:
    """Nombre de archivo legible y sin caracteres problemáticos para el aprendiz."""
    documento = re.sub(r'[^A-Za-z0-9]+', '', str(getattr(aprendiz, 'documento', '') or ''))
    nombre_completo = (
        f"{getattr(aprendiz, 'nombre', None) or ''} {getattr(aprendiz, 'apellidos', None) or ''}"
    )
    nombre = ' '.join(nombre_completo.split())
    nombre_limpio = re.sub(
        r'[^A-Za-z0-9]+', '_', sin_acentos(nombre)
    ).strip('_').upper()
    return f'GD-F-003_Hoja_Control_{documento or "sin_documento"}_{nombre_limpio or "APRENDIZ"}.xlsx'


def nombre_descarga_hoja_control(aprendiz) -> str:
    """Nombre de descarga de la hoja de control individual."""
    return _nombre_archivo(aprendiz)


def nombre_descarga_paquete(ficha) -> str:
    """Nombre de descarga del paquete con todas las hojas de control de la ficha."""
    codigo = re.sub(
        r'[^A-Za-z0-9_-]+', '_', str(getattr(ficha, 'codigo', None) or '')
    ).strip('_')
    return f'GD-F-003_Hojas_Control_Ficha_{codigo or "ficha"}.zip'


def generar_paquete_hojas_control(ficha, aprendices: Iterable) -> bytes:
    """Empaqueta en un ZIP la hoja de control individual de cada aprendiz."""
    buffer = io.BytesIO()
    usados: set[str] = set()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as paquete:
        for aprendiz in ordenar_aprendices(aprendices):
            base = _nombre_archivo(aprendiz)
            nombre = base
            consecutivo = 2
            while nombre in usados:
                nombre = f'{base[:-len(".xlsx")]}_{consecutivo}.xlsx'
                consecutivo += 1
            usados.add(nombre)
            paquete.writestr(nombre, generar_hoja_control(ficha, aprendiz))
    return buffer.getvalue()
