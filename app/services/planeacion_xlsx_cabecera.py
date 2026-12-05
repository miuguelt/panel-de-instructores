"""Estilos y cabecera oficial GFPI-F-134 Versión 05 para la hoja PLANEACION."""

from __future__ import annotations

from datetime import date, datetime

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from app.models.planeacion_pedagogica import REGIONAL_CENTRO_DEFECTO


BORDE_TABLA = Border(
    left=Side(style='thin', color='9CA3AF'),
    right=Side(style='thin', color='9CA3AF'),
    top=Side(style='thin', color='9CA3AF'),
    bottom=Side(style='thin', color='9CA3AF'),
)
FILL_SENA = PatternFill('solid', fgColor='39A900')
FILL_VERDE_CLARO = PatternFill('solid', fgColor='E8F5E0')
FILL_GRIS_CABECERA = PatternFill('solid', fgColor='E5E7EB')
FILL_TOTAL = PatternFill('solid', fgColor='F3F4F6')

FONT_BLANCO = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
FONT_TITULO = Font(name='Calibri', size=11, bold=True, color='111827')
FONT_NEGRITA = Font(name='Calibri', size=10, bold=True, color='111827')
FONT_NORMAL = Font(name='Calibri', size=9, color='1F2937')


def limpiar_xml(valor) -> str:
    import re
    return '' if valor is None else re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(valor))


def aplicar_rango(hoja, min_row: int, min_col: int, max_row: int, max_col: int,
                  *, font=None, fill=None, alignment=None):
    for r in range(min_row, max_row + 1):
        for c in range(min_col, max_col + 1):
            celda = hoja.cell(r, c)
            celda.border = BORDE_TABLA
            if font:
                celda.font = font
            if fill:
                celda.fill = fill
            if alignment:
                celda.alignment = alignment


def fecha_celda(valor):
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor or '').strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y'):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return texto


def escribir_cabecera_v05(hoja, encabezado: dict, equipo: list[dict]) -> int:
    """Escribe el bloque superior oficial de GFPI-F-134 V05 y devuelve la fila de tabla."""
    clasif = encabezado.get('clasificacion_informacion') or 'publica'
    centro = Alignment(horizontal='center', vertical='center', wrap_text=True)
    izq = Alignment(horizontal='left', vertical='center', wrap_text=True)

    hoja.merge_cells('A1:O1')
    hoja['A1'] = 'PROCESO: GESTIÓN DE FORMACIÓN PROFESIONAL INTEGRAL'
    hoja['P1'] = 'Código:\nGFPI-F-134'
    aplicar_rango(hoja, 1, 1, 1, 16, font=FONT_BLANCO, fill=FILL_SENA, alignment=centro)
    hoja.row_dimensions[1].height = 28

    hoja.merge_cells('A2:O2')
    hoja['A2'] = 'NOMBRE DEL FORMATO: FORMATO PLANEACIÓN PEDAGÓGICA'
    hoja['P2'] = 'Versión: 05'
    aplicar_rango(hoja, 2, 1, 2, 16, font=FONT_TITULO, fill=FILL_VERDE_CLARO, alignment=centro)
    hoja.row_dimensions[2].height = 24

    hoja.merge_cells('A3:P3')
    hoja['A3'] = 'CLASIFICACIÓN DE LA INFORMACIÓN'
    aplicar_rango(hoja, 3, 1, 3, 16, font=FONT_NEGRITA, fill=FILL_GRIS_CABECERA, alignment=centro)
    hoja.row_dimensions[3].height = 20

    hoja.merge_cells('A4:D4')
    hoja['A4'] = 'Pública'
    hoja['E4'] = 'X' if clasif == 'publica' else ''
    hoja.merge_cells('F4:I4')
    hoja['F4'] = 'Pública Clasificada'
    hoja['J4'] = 'X' if clasif == 'publica_clasificada' else ''
    hoja.merge_cells('K4:O4')
    hoja['K4'] = 'Pública Reservada'
    hoja['P4'] = 'X' if clasif == 'publica_reservada' else ''
    aplicar_rango(hoja, 4, 1, 4, 16, font=FONT_NEGRITA, alignment=centro)
    hoja.row_dimensions[4].height = 20

    pares_meta = [
        ('Fecha de Elaboración', fecha_celda(encabezado.get('fecha_elaboracion'))),
        ('Denominación del Programa de Formación', encabezado.get('denominacion_programa', '')),
        ('Modalidad de Formación', encabezado.get('modalidad_formacion', 'Presencial')),
        ('Código y versión del Programa de Formación', encabezado.get('codigo_version_programa', '')),
        ('Nombre del Proyecto Formativo (no aplica para complementaria)', encabezado.get('nombre_proyecto', '')),
        ('Código del Proyecto (no aplica para complementaria)', encabezado.get('codigo_proyecto', '')),
    ]
    fila = 5
    for etiqueta, valor in pares_meta:
        hoja.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=4)
        hoja.merge_cells(start_row=fila, start_column=5, end_row=fila, end_column=16)
        hoja.cell(fila, 1, etiqueta)
        celda_val = hoja.cell(fila, 5, valor)
        if isinstance(valor, date):
            celda_val.number_format = 'dd/mm/yyyy'
        aplicar_rango(hoja, fila, 1, fila, 4, font=FONT_NEGRITA, fill=FILL_GRIS_CABECERA, alignment=izq)
        aplicar_rango(hoja, fila, 5, fila, 16, font=FONT_NORMAL, alignment=izq)
        hoja.row_dimensions[fila].height = max(22, 14 * (1 + len(str(valor or '')) // 110))
        fila += 1

    miembros = list(equipo or [])
    while len(miembros) < 2:
        miembros.append({'nombre': '', 'regional_centro': encabezado.get('regional_centro', REGIONAL_CENTRO_DEFECTO)})

    fila_eq_ini, fila_eq_fin = fila, fila + len(miembros)
    hoja.merge_cells(start_row=fila_eq_ini, start_column=1, end_row=fila_eq_fin, end_column=4)
    hoja.cell(
        fila_eq_ini, 1,
        'Nombre Completo de los integrantes del Equipo de Gestión Curricular que realizó la planeación pedagógica',
    )
    aplicar_rango(hoja, fila_eq_ini, 1, fila_eq_fin, 4, font=FONT_NEGRITA, fill=FILL_GRIS_CABECERA, alignment=izq)

    hoja.merge_cells(start_row=fila, start_column=5, end_row=fila, end_column=10)
    hoja.merge_cells(start_row=fila, start_column=11, end_row=fila, end_column=16)
    hoja.cell(fila, 5, 'Nombres y Apellidos')
    hoja.cell(fila, 11, 'Regional y Centro de formación')
    aplicar_rango(hoja, fila, 5, fila, 16, font=FONT_NEGRITA, fill=FILL_VERDE_CLARO, alignment=centro)
    hoja.row_dimensions[fila].height = 22
    fila += 1

    for miembro in miembros:
        hoja.merge_cells(start_row=fila, start_column=5, end_row=fila, end_column=10)
        hoja.merge_cells(start_row=fila, start_column=11, end_row=fila, end_column=16)
        hoja.cell(fila, 5, limpiar_xml(miembro.get('nombre', '')))
        hoja.cell(fila, 11, limpiar_xml(miembro.get('regional_centro') or encabezado.get('regional_centro', '')))
        aplicar_rango(hoja, fila, 5, fila, 16, font=FONT_NORMAL, alignment=izq)
        hoja.row_dimensions[fila].height = 20
        fila += 1

    hoja.row_dimensions[fila].height = 10
    return fila + 1
