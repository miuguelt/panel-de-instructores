"""Generación del libro Excel oficial GFPI-F-134 Versión 05."""

from __future__ import annotations

import io
import math

import openpyxl
from openpyxl.styles import Alignment, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

from app.services.planeacion_instructivo_v05 import poblar_hoja_instructivo
from app.services.planeacion_xlsx_cabecera import (
    BORDE_TABLA,
    FILL_SENA,
    FILL_TOTAL,
    FONT_BLANCO,
    FONT_NEGRITA,
    FONT_NORMAL,
    aplicar_rango,
    escribir_cabecera_v05,
    limpiar_xml,
)


_ANCHOS_COLUMNAS = {
    1: 16, 2: 28, 3: 28, 4: 34, 5: 42, 6: 42, 7: 42, 8: 36,
    9: 14, 10: 14, 11: 38, 12: 28, 13: 30, 14: 28, 15: 24, 16: 22,
    17: 3.5, 18: 34,
}
_FILL_EXTERNO_HDR = PatternFill('solid', fgColor='334155')
_FILL_EXTERNO_CELDA = PatternFill('solid', fgColor='F8FAFC')


def _altura_estimada(valores: list[str], anchos: dict[int, int]) -> float:
    max_lineas = 1
    for col, texto in enumerate(valores, start=1):
        txt = limpiar_xml(texto)
        if not txt:
            continue
        ancho = max(anchos.get(col, 20) - 2, 8)
        lineas = sum(max(1, math.ceil(len(p) / ancho)) for p in (txt.splitlines() or ['']))
        max_lineas = max(max_lineas, lineas)
    return max(24.0, min(400.0, max_lineas * 13.0 + 8.0))


def _escribir_encabezados_tabla(hoja, fila_hdr: int) -> int:
    alineacion = Alignment(horizontal='center', vertical='center', wrap_text=True)
    columnas_simples = {
        1: 'FASE DE PROYECTO FORMATIVO (Si el programa es de titulada)',
        2: 'ACTIVIDAD DE PROYECTO FORMATIVO (si el programa es titulada)',
        3: 'COMPETENCIA',
        4: 'RESULTADOS DE APRENDIZAJE',
        5: 'SABERES DE CONCEPTOS Y PRINCIPIOS',
        6: 'SABERES DE PROCESO',
        7: 'CRITERIOS DE EVALUACIÓN',
        8: 'ACTIVIDADES DE APRENDIZAJE A DESARROLLAR',
        11: 'DESCRIPCIÓN DE LA EVIDENCIA DE APRENDIZAJE',
        12: 'ESTRATEGIAS DIDÁCTICAS ACTIVAS',
        16: 'OBSERVACIONES',
    }
    for col, titulo in columnas_simples.items():
        hoja.merge_cells(start_row=fila_hdr, start_column=col, end_row=fila_hdr + 1, end_column=col)
        hoja.cell(fila_hdr, col, titulo)

    hoja.merge_cells(start_row=fila_hdr, start_column=9, end_row=fila_hdr, end_column=10)
    hoja.cell(fila_hdr, 9, 'DURACIÓN ACTIVIDAD DE APRENDIZAJE (HORAS)')
    hoja.cell(fila_hdr + 1, 9, 'HORAS TRABAJO DIRECTO')
    hoja.cell(fila_hdr + 1, 10, 'HORAS TRABAJO INDEPENDIENTE')

    hoja.merge_cells(start_row=fila_hdr, start_column=13, end_row=fila_hdr, end_column=15)
    hoja.cell(fila_hdr, 13, 'AMBIENTES DE APRENDIZAJE TIPIFICADOS')
    hoja.cell(fila_hdr + 1, 13, 'AMBIENTE')
    hoja.cell(fila_hdr + 1, 14, 'MATERIALES DE FORMACIÓN')
    hoja.cell(fila_hdr + 1, 15, 'INSTRUCTORES RESPONSABLES')

    aplicar_rango(hoja, fila_hdr, 1, fila_hdr + 1, 16, font=FONT_BLANCO, fill=FILL_SENA, alignment=alineacion)
    hoja.merge_cells(start_row=fila_hdr, start_column=18, end_row=fila_hdr + 1, end_column=18)
    hoja.cell(fila_hdr, 18, 'PROGRAMACIÓN TEMPORAL (TRIMESTRE Y MES — USO INTERNO)')
    aplicar_rango(hoja, fila_hdr, 18, fila_hdr + 1, 18, font=FONT_BLANCO, fill=_FILL_EXTERNO_HDR, alignment=alineacion)
    hoja.row_dimensions[fila_hdr].height = 30
    hoja.row_dimensions[fila_hdr + 1].height = 30
    return fila_hdr + 2


def _combinar_vertical(hoja, fila_inicio: int, filas: list[dict], columna: int, claves_grupo: tuple[str, ...]) -> None:
    if len(filas) < 2:
        return
    inicio = 0
    while inicio < len(filas):
        clave_actual = tuple(str(filas[inicio].get(c) or '').strip() for c in claves_grupo)
        fin = inicio
        while fin + 1 < len(filas):
            clave_sig = tuple(str(filas[fin + 1].get(c) or '').strip() for c in claves_grupo)
            if clave_sig != clave_actual or not clave_actual[-1]:
                break
            fin += 1
        if fin > inicio:
            hoja.merge_cells(
                start_row=fila_inicio + inicio,
                start_column=columna,
                end_row=fila_inicio + fin,
                end_column=columna,
            )
        inicio = fin + 1


def generar_excel_gfpi_f_134_v05(datos: dict) -> bytes:
    """Genera el archivo .xlsx oficial GFPI-F-134 Versión 05 en memoria."""
    encabezado = datos.get('encabezado') or {}
    equipo = datos.get('equipo_curricular') or []
    filas = datos.get('filas') or []

    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.title = 'PLANEACION'

    for col, ancho in _ANCHOS_COLUMNAS.items():
        hoja.column_dimensions[get_column_letter(col)].width = ancho

    fila_hdr = escribir_cabecera_v05(hoja, encabezado, equipo)
    fila_datos = _escribir_encabezados_tabla(hoja, fila_hdr)

    alin_top = Alignment(horizontal='left', vertical='top', wrap_text=True)
    alin_num = Alignment(horizontal='center', vertical='center', wrap_text=True)

    fila_actual = fila_datos
    for item in filas:
        hd = int(item.get('horas_directas') or 0)
        hi = int(item.get('horas_independientes') or 0)
        valores = [
            limpiar_xml(item.get('fase')),
            limpiar_xml(item.get('actividad_proyecto')),
            limpiar_xml(item.get('competencia')),
            limpiar_xml(item.get('resultado_aprendizaje')),
            limpiar_xml(item.get('saberes_conceptos')),
            limpiar_xml(item.get('saberes_proceso')),
            limpiar_xml(item.get('criterios_evaluacion')),
            limpiar_xml(item.get('actividad_aprendizaje')),
            hd,
            hi,
            limpiar_xml(item.get('evidencia')),
            limpiar_xml(item.get('estrategias_didacticas')),
            limpiar_xml(item.get('ambiente')),
            limpiar_xml(item.get('materiales')),
            limpiar_xml(item.get('instructores_responsables')),
            limpiar_xml(item.get('observaciones')),
        ]
        for col, val in enumerate(valores, start=1):
            celda = hoja.cell(fila_actual, col, val)
            celda.border = BORDE_TABLA
            celda.font = FONT_NEGRITA if col in (1, 3, 9, 10) else FONT_NORMAL
            celda.alignment = alin_num if col in (9, 10) else alin_top

        textos_altura = [str(v) if col not in (9, 10) else '' for col, v in enumerate(valores, start=1)]
        hoja.row_dimensions[fila_actual].height = _altura_estimada(textos_altura, _ANCHOS_COLUMNAS)
        celda_ext = hoja.cell(
            fila_actual,
            18,
            limpiar_xml(item.get('trimestre_mes') or item.get('trimestre_sugerido') or ''),
        )
        celda_ext.border = BORDE_TABLA
        celda_ext.fill = _FILL_EXTERNO_CELDA
        celda_ext.font = FONT_NEGRITA
        celda_ext.alignment = alin_num
        fila_actual += 1

    fila_fin_oficial = fila_actual - 1
    if filas:
        _combinar_vertical(hoja, fila_datos, filas, 1, ('fase',))
        _combinar_vertical(hoja, fila_datos, filas, 2, ('fase', 'actividad_proyecto'))
        _combinar_vertical(hoja, fila_datos, filas, 3, ('fase', 'actividad_proyecto', 'competencia'))
        _combinar_vertical(hoja, fila_datos, filas, 18, ('fase', 'actividad_proyecto', 'competencia', 'trimestre_mes'))

        fila_fin = fila_actual - 1
        hoja.merge_cells(start_row=fila_actual, start_column=1, end_row=fila_actual, end_column=7)
        hoja.cell(fila_actual, 8, 'TOTAL HORAS DE FORMACIÓN PLANEADAS')
        hoja.cell(fila_actual, 9, f'=SUM(I{fila_datos}:I{fila_fin})')
        hoja.cell(fila_actual, 10, f'=SUM(J{fila_datos}:J{fila_fin})')
        hoja.merge_cells(start_row=fila_actual, start_column=11, end_row=fila_actual, end_column=16)
        hoja.cell(fila_actual, 11, f'=CONCATENATE("Total combinado: ",I{fila_actual}+J{fila_actual}," horas")')
        aplicar_rango(hoja, fila_actual, 1, fila_actual, 16, font=FONT_NEGRITA, fill=FILL_TOTAL, alignment=alin_num)
        hoja.row_dimensions[fila_actual].height = 24
        fila_fin_oficial = fila_actual

    hoja.print_area = f'A1:P{fila_fin_oficial}'
    hoja.freeze_panes = f'A{fila_datos}'
    hoja.page_setup.orientation = hoja.ORIENTATION_LANDSCAPE
    hoja.page_setup.paperSize = hoja.PAPERSIZE_LETTER
    hoja.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    hoja.page_setup.fitToWidth = 1
    hoja.page_setup.fitToHeight = 0

    hoja_inst = libro.create_sheet('INSTRUCTIVO')
    poblar_hoja_instructivo(hoja_inst, encabezado.get('clasificacion_informacion', 'publica'))

    buffer = io.BytesIO()
    libro.save(buffer)
    return buffer.getvalue()
