"""Generación de la pestaña INSTRUCTIVO del formato GFPI-F-134 Versión 05."""

from __future__ import annotations

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side


_BORDE_FINO = Border(
    left=Side(style='thin', color='BFBFBF'),
    right=Side(style='thin', color='BFBFBF'),
    top=Side(style='thin', color='BFBFBF'),
    bottom=Side(style='thin', color='BFBFBF'),
)
_FONDO_SECCION = PatternFill('solid', fgColor='E8F3E8')
_FONDO_CABECERA = PatternFill('solid', fgColor='D9EAD3')
_FUENTE_TITULO = Font(name='Calibri', size=11, bold=True, color='1B5E20')
_FUENTE_NEGRITA = Font(name='Calibri', size=10, bold=True, color='1F2937')
_FUENTE_NORMAL = Font(name='Calibri', size=10, color='1F2937')


_INSTRUCCIONES_CASILLAS = [
    ('Fecha de Elaboración', 'Fecha en que se elabora la planeación pedagógica', ''),
    (
        'Denominación del Programa de Formación',
        'Denominación del programa como aparece en el diseño curricular publicado en el aplicativo sistema de gestión académico administrativo - con estado en ejecución',
        '',
    ),
    (
        'Código y versión del Programa',
        'Código y versión del programa como aparece en el diseño curricular publicado en el sistema de gestión académico administrativo - con estado en ejecución',
        '',
    ),
    (
        'Nombre del Proyecto',
        'Denominación del Proyecto como aparece en sistema de gestión académico administrativo - con estado en publicado',
        '',
    ),
    (
        'Código del Proyecto',
        'Código del Proyecto como aparece en sistema de gestión académico administrativo - con estado en publicado',
        '',
    ),
    (
        'Equipo de gestión Curricular que elabora la planeación pedagógica',
        'Nombre Completo de los integrantes del Equipo de Gestión Curricular que realizó la planeación pedagógica',
        '',
    ),
    (
        'Regional y Centro de formación',
        'Diligencie los nombres del centro y regional correspondiente al Equipo de Gestión Curricular',
        '',
    ),
    ('Actividad de proyecto formativo (si el programa es titulada)', 'Actividad del proyecto formativo objeto de planeación pedagógica.', ''),
    ('Fase de proyecto formativo (solo titulada)', 'Fase del proyecto formativo a la cual pertenece la actividad de proyecto.', ''),
    ('Competencia', 'Competencia a desarrollar durante esa actividad y fase de proyecto.', ''),
    ('Resultados de aprendizaje', 'Resultados de aprendizaje asociados a la competencia a desarrollar durante esa actividad y fase de proyecto.', ''),
    ('Actividades de aprendizaje a desarrollar', 'Formule la(s) actividad(es) de aprendizaje en correspondencia con las actividades de proyecto.', ''),
    ('Duración actividad de aprendizaje (horas)', 'Colocar la duración de la actividad de aprendizaje.', 'Según la suma de los resultados de aprendizaje que componen la actividad'),
    ('Horas trabajo directo', 'Horas trabajo directo con el instructor para desarrollar la actividad.', ''),
    ('Horas trabajo independiente', 'Horas de trabajo independiente del aprendiz.', ''),
    ('Estrategias didácticas activas', 'De acuerdo a la actividad formulada describa las didácticas activas que utilizará para su ejecución.', ''),
    ('Ambientes de aprendizaje tipificados', 'Registrar el nombre de los ambientes requeridos.', ''),
    ('Ambiente de formación', 'Ambiente de aprendizaje para desarrollar la actividad (aula, laboratorio, unidad productiva); si es virtual el ambiente es el LMS dispuesto por el SENA.', ''),
    ('Materiales de formación', 'Los materiales están descritos en el proyecto formativo. Material de formación es todo recurso consumible o utilizable en el proceso de formación; recuerde citar los materiales adecuados a la modalidad virtual para este tipo de programas.', ''),
    ('Instructores responsables', 'Número de instructores para desarrollar la actividad.', ''),
    ('Criterios de evaluación', 'Criterios de evaluación descritos en el programa de formación para desarrollar la competencia.', ''),
    ('Descripción de la evidencia de aprendizaje', 'Cite si la actividad es de producto, de desempeño o de conocimiento, según conceptos establecidos en la guía de diseño.', ''),
    ('Observaciones', 'Documente las observaciones', ''),
]


def _marca_x(clave_actual: str, esperada: str) -> str:
    return 'X' if clave_actual == esperada else ''


def poblar_hoja_instructivo(hoja, clasificacion: str = 'publica') -> None:
    """Construye la pestaña oficial INSTRUCTIVO de GFPI-F-134 Versión 05."""
    hoja.column_dimensions['A'].width = 42
    hoja.column_dimensions['B'].width = 16
    hoja.column_dimensions['C'].width = 16
    hoja.column_dimensions['D'].width = 18
    hoja.column_dimensions['E'].width = 16
    hoja.column_dimensions['F'].width = 16
    hoja.column_dimensions['G'].width = 36

    filas_cabecera = [
        (1, 'Código:\nGFPI-F-134', 'Versión: 05'),
    ]
    for _f, cod, ver in filas_cabecera:
        hoja.merge_cells('A1:F1')
        hoja['A1'] = 'PROCESO: GESTIÓN DE FORMACIÓN PROFESIONAL INTEGRAL'
        hoja['A1'].font = _FUENTE_TITULO
        hoja['G1'] = f'{cod}  |  {ver}'
        hoja['G1'].font = _FUENTE_NEGRITA
        hoja['G1'].alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)

    hoja.merge_cells('A2:G2')
    hoja['A2'] = 'NOMBRE DEL FORMATO: FORMATO PLANEACIÓN PEDAGÓGICA'
    hoja['A2'].font = _FUENTE_TITULO
    hoja['A2'].fill = _FONDO_CABECERA

    hoja.merge_cells('A3:G3')
    hoja['A3'] = 'CLASIFICACIÓN DE LA INFORMACIÓN'
    hoja['A3'].font = _FUENTE_NEGRITA
    hoja['A3'].fill = _FONDO_SECCION

    hoja['A4'] = 'Pública'
    hoja['B4'] = _marca_x(clasificacion, 'publica')
    hoja['C4'] = 'Pública Clasificada'
    hoja['D4'] = _marca_x(clasificacion, 'publica_clasificada')
    hoja['E4'] = 'Pública Reservada'
    hoja['F4'] = _marca_x(clasificacion, 'publica_reservada')
    hoja['G4'] = 'Marque con (X) según GOR-G-015'
    for col in range(1, 8):
        c = hoja.cell(4, col)
        c.font = _FUENTE_NEGRITA if col in (2, 4, 6) else _FUENTE_NORMAL
        c.alignment = Alignment(horizontal='center', vertical='center')
        c.border = _BORDE_FINO

    hoja.merge_cells('A5:G5')
    hoja['A5'] = 'Instrucciones para el Diligenciamiento del Formato (No Imprimir)'
    hoja['A5'].font = _FUENTE_TITULO

    generalidades = [
        '1. Generalidades',
        'CLASIFICACIÓN DE LA INFORMACIÓN: en cada pestaña marque con una equis (X) la clasificación del documento según los lineamientos establecidos en la GOR-G-015 Guía Etiquetado de Información, que puede ser consultada en la herramienta de gestión del SIGA.',
        'a) Objetivo del formato: Consolidar la información de la Planeación Pedagógica del Proyecto Formativo.',
        'b) PROCEDIMIENTO ACTUALIZACIÓN DEL CATÁLOGO DE PROGRAMAS DE FORMACIÓN PROFESIONAL INTEGRAL PGFPI-P-026.',
        'c) Diligenciado por Equipo de Gestión Curricular del Programa de Formación.',
        'd) Frecuencia de diligenciamiento: Cada vez que se realiza alistamiento del programa de formación.',
        'e) El formato una vez diligenciado y en conjunto con las Guías de Aprendizaje, es enviado para revisión técnica y metodológica por parte del Equipo Pedagógico de Centro.',
        'f) No se requiere imprimir.',
        'g) El formato es guardado en el SVP y en el repositorio establecido por el Centro de Formación.',
    ]
    fila = 6
    for idx, texto in enumerate(generalidades):
        hoja.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=7)
        celda = hoja.cell(fila, 1, texto)
        celda.font = _FUENTE_NEGRITA if idx == 0 else _FUENTE_NORMAL
        celda.alignment = Alignment(wrap_text=True, vertical='center')
        if idx == 0:
            celda.fill = _FONDO_SECCION
        hoja.row_dimensions[fila].height = 28 if idx == 1 else 20
        fila += 1

    hoja.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=7)
    hoja.cell(fila, 1, '2. Instrucciones para diligenciar las casillas').font = _FUENTE_TITULO
    fila += 1

    hoja.cell(fila, 1, 'NOMBRE DE LA CASILLA').font = _FUENTE_NEGRITA
    hoja.merge_cells(start_row=fila, start_column=2, end_row=fila, end_column=6)
    hoja.cell(fila, 2, 'INSTRUCCIONES').font = _FUENTE_NEGRITA
    hoja.cell(fila, 7, 'TENER EN CUENTA').font = _FUENTE_NEGRITA
    for col in range(1, 8):
        c = hoja.cell(fila, col)
        c.fill = _FONDO_CABECERA
        c.border = _BORDE_FINO
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    fila += 1

    for casilla, instruccion, tener_en_cuenta in _INSTRUCCIONES_CASILLAS:
        hoja.cell(fila, 1, casilla).font = _FUENTE_NEGRITA
        hoja.merge_cells(start_row=fila, start_column=2, end_row=fila, end_column=6)
        hoja.cell(fila, 2, instruccion).font = _FUENTE_NORMAL
        hoja.cell(fila, 7, tener_en_cuenta).font = _FUENTE_NORMAL
        for col in range(1, 8):
            c = hoja.cell(fila, col)
            c.border = _BORDE_FINO
            c.alignment = Alignment(wrap_text=True, vertical='center')
        hoja.row_dimensions[fila].height = max(22, 14 * (1 + len(instruccion) // 75))
        fila += 1
