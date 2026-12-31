"""Generación del Formato Único de Inventario Documental GD-F-004 por ficha.

La plantilla oficial (Versión 06) trae ocho filas de datos y un bloque de firmas.
El inventario de una ficha necesita una fila por aprendiz, así que el servicio
inserta las filas que falten, desplaza el pie de firmas y conserva bordes,
combinaciones y configuración de impresión de la plantilla.

La estructura replica el formato diligenciado del centro: una fila de la serie
documental en negrita y, debajo, el asunto de cada aprendiz dentro de ella.
"""

from __future__ import annotations

import copy
import io
import re
from datetime import date, datetime
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo

import openpyxl

from app.services.expediente_aprendiz import linea_expediente, ordenar_aprendices

HOJA_FORMATO = 'Formato GD-F-004'
FILA_INICIO = 11
FILA_PIE = 19
COLUMNAS = 14
FILAS_PLANTILLA = FILA_PIE - FILA_INICIO
FILAS_PIE = 5

# Datos institucionales del inventario. Un centro, una dependencia o una serie
# distinta solo cambia estas constantes; el algoritmo sirve para cualquier ficha.
CODIGO_TRD = '68.9546.4-37'
SERIE_DOCUMENTAL = 'HISTORIAS ACADÉMICAS-EJECUCIÓN'
SEDE = 'REGIONAL SANTANDER'
UNIDAD_ADMINISTRATIVA = 'CENTRO DE GESTIÓN AGROEMPRESARIAL DEL ORIENTE'
OFICINA_PRODUCTORA = (
    'GRUPO DE FORMACIÓN PROFESIONAL INTEGRAL GESTION EDUCATIVA Y RELACIONES CORPORATIVAS'
)

MESES = (
    'ENERO', 'FEBRERO', 'MARZO', 'ABRIL', 'MAYO', 'JUNIO',
    'JULIO', 'AGOSTO', 'SEPTIEMBRE', 'OCTUBRE', 'NOVIEMBRE', 'DICIEMBRE',
)
ZONA_HORARIA = ZoneInfo('America/Bogota')

ANCHO_MINIMO_ASUNTO = 43.0
ANCHO_MAXIMO_ASUNTO = 120.0
# Calibri 12 ocupa algo más que la unidad de ancho de Excel (medida con Calibri 11).
FACTOR_ANCHO_ASUNTO = 1.15
# Hasta este número de asientos el formato se ajusta a una sola página; con más
# filas se deja correr para no reducir la letra por debajo de unos 7 pt al imprimir.
MAXIMO_FILAS_UNA_PAGINA = 32


def ruta_plantilla_gd_f_004() -> Path:
    """Ruta canónica a la plantilla oficial GD-F-004 en docs/Formatos."""
    raiz = Path(__file__).resolve().parents[2]
    return raiz / 'docs' / 'Formatos' / 'GD-F-004FormatoInventarioDocumental-.xlsx'


def filas_inventario(ficha, aprendices: Iterable) -> list[tuple[str, str]]:
    """Devuelve la fila de la serie y una fila por aprendiz, ordenadas por apellidos."""
    filas = [(CODIGO_TRD, SERIE_DOCUMENTAL)]
    filas.extend(
        (CODIGO_TRD, linea_expediente(ficha, aprendiz))
        for aprendiz in ordenar_aprendices(aprendices)
    )
    return filas


def _copiar_estilo(origen, destino) -> None:
    """Traslada el estilo completo de una celda de la plantilla a su destino."""
    destino.font = copy.copy(origen.font)
    destino.border = copy.copy(origen.border)
    destino.fill = copy.copy(origen.fill)
    destino.alignment = copy.copy(origen.alignment)
    destino.protection = copy.copy(origen.protection)
    destino.number_format = origen.number_format


def _desplazar_pie(hoja, extra: int) -> None:
    """Inserta filas antes del pie de firmas y lo recombina en su nueva posición.

    ``insert_rows`` mueve valores y estilos, pero no las combinaciones de celdas;
    por eso se guardan, se descombinan y se vuelven a combinar desplazadas.
    """
    combinaciones = [
        (rango.min_row, rango.min_col, rango.max_row, rango.max_col)
        for rango in hoja.merged_cells.ranges
        if rango.min_row >= FILA_PIE
    ]
    for fila_inicial, columna_inicial, fila_final, columna_final in combinaciones:
        hoja.unmerge_cells(
            start_row=fila_inicial, start_column=columna_inicial,
            end_row=fila_final, end_column=columna_final,
        )
    hoja.insert_rows(FILA_PIE, extra)
    for fila_inicial, columna_inicial, fila_final, columna_final in combinaciones:
        hoja.merge_cells(
            start_row=fila_inicial + extra, start_column=columna_inicial,
            end_row=fila_final + extra, end_column=columna_final,
        )


def _conteos_documentales_ficha(ficha_id: int | None) -> dict[str, dict[int, int]]:
    """Agrupa conteos de juicios, planes, novedades y remisiones por aprendiz en una sola pasada."""
    vacio: dict[str, dict[int, int]] = {'juicios': {}, 'planes': {}, 'novedades': {}, 'comite': {}}
    if not ficha_id:
        return vacio
    from flask import has_app_context
    if not has_app_context():
        return vacio
    from sqlalchemy import func
    from app import db
    from app.models.alertas import PlanMejoramiento
    from app.models.comite import RemisionComite
    from app.models.juicio import JuicioEvaluativo
    from app.models.novedades import NovedadAprendiz

    for clave, modelo in (
        ('juicios', JuicioEvaluativo),
        ('planes', PlanMejoramiento),
        ('novedades', NovedadAprendiz),
        ('comite', RemisionComite),
    ):
        filas = (
            db.session.query(modelo.aprendiz_id, func.count(modelo.id))
            .filter(modelo.ficha_id == ficha_id)
            .group_by(modelo.aprendiz_id)
            .all()
        )
        vacio[clave] = {ap_id: int(total) for ap_id, total in filas if ap_id is not None}
    return vacio


def _diligenciar_filas(
    hoja,
    filas: list[tuple[str, str]],
    *,
    ficha=None,
    aprendices_ordenados: list | None = None,
    conteos: dict[str, dict[int, int]] | None = None,
) -> None:
    """Escribe ítem, código, asunto, fechas extremas, soporte (col 12) y notas (col 14)."""
    from app.models.aprendiz import ETIQUETAS_ESTADO

    modeladas = {
        FILA_INICIO: [hoja.cell(row=FILA_INICIO, column=columna) for columna in range(1, COLUMNAS + 1)],
        FILA_INICIO + 1: [
            hoja.cell(row=FILA_INICIO + 1, column=columna) for columna in range(1, COLUMNAS + 1)
        ],
    }
    f_ini = getattr(ficha, 'fecha_inicio', None)
    f_fin = getattr(ficha, 'fecha_fin', None)
    f_ini_txt = f_ini.strftime('%Y-%m-%d') if f_ini else ''
    f_fin_txt = f_fin.strftime('%Y-%m-%d') if f_fin else ''
    mapa_conteos = conteos or {'juicios': {}, 'planes': {}, 'novedades': {}, 'comite': {}}
    lista_ap = aprendices_ordenados or []

    for indice, (codigo, texto) in enumerate(filas):
        fila = FILA_INICIO + indice
        modelo = modeladas[FILA_INICIO] if indice == 0 else modeladas[FILA_INICIO + 1]
        for columna in range(1, COLUMNAS + 1):
            _copiar_estilo(modelo[columna - 1], hoja.cell(row=fila, column=columna))
        item = hoja.cell(row=fila, column=1, value=indice + 1)
        alineacion = copy.copy(item.alignment)
        alineacion.horizontal = 'center'
        item.alignment = alineacion
        hoja.cell(row=fila, column=2, value=codigo)
        hoja.cell(row=fila, column=3, value=texto)
        if f_ini_txt:
            hoja.cell(row=fila, column=4, value=f_ini_txt)
        if f_fin_txt:
            hoja.cell(row=fila, column=5, value=f_fin_txt)
        hoja.cell(row=fila, column=12, value='ELECTRÓNICO')
        if indice == 0:
            hoja.cell(row=fila, column=14, value='Expedientes electrónicos de la ficha')
        elif indice - 1 < len(lista_ap):
            ap = lista_ap[indice - 1]
            ap_id = getattr(ap, 'id', None)
            estado_raw = getattr(ap, 'estado_normalizado', None) or getattr(ap, 'estado', '') or ''
            estado_txt = ETIQUETAS_ESTADO.get(estado_raw, estado_raw or 'Sin estado')
            partes = [f'Estado: {estado_txt}']
            for etiqueta, clave in (
                ('Juicios', 'juicios'),
                ('Planes', 'planes'),
                ('Novedades', 'novedades'),
                ('Comité', 'comite'),
            ):
                cantidad = mapa_conteos[clave].get(ap_id, 0) if ap_id is not None else 0
                if cantidad:
                    partes.append(f'{etiqueta}: {cantidad}')
            hoja.cell(row=fila, column=14, value=' · '.join(partes))


def _ajustar_ancho_asunto(hoja, filas: list[tuple[str, str]]) -> None:
    """Ensancha la columna del asunto para que cada fila quede en una sola línea."""
    largo_mayor = max(len(texto) for _, texto in filas)
    ancho = min(
        max(ANCHO_MINIMO_ASUNTO, round(largo_mayor * FACTOR_ANCHO_ASUNTO) + 2),
        ANCHO_MAXIMO_ASUNTO,
    )
    hoja.column_dimensions['C'].width = ancho

    caracteres_por_linea = max(int(ancho) - 2, 10)
    for indice, (_, texto) in enumerate(filas):
        if len(texto) > caracteres_por_linea:
            lineas = -(-len(texto) // caracteres_por_linea)
            hoja.row_dimensions[FILA_INICIO + indice].height = max(15.75, 13.5 * lineas)


def _fecha_de_referencia(fecha: date | None) -> date:
    if fecha is not None:
        return fecha
    return datetime.now(ZONA_HORARIA).date()


def generar_inventario_documental(ficha, aprendices: Iterable, *, fecha: date | None = None) -> bytes:
    """Genera el GD-F-004 diligenciado y devuelve el contenido del libro en bytes."""
    aprendices_ord = ordenar_aprendices(aprendices)
    filas = filas_inventario(ficha, aprendices_ord)
    conteos = _conteos_documentales_ficha(getattr(ficha, 'id', None))
    referencia = _fecha_de_referencia(fecha)

    libro = openpyxl.load_workbook(ruta_plantilla_gd_f_004())
    hoja = libro[HOJA_FORMATO]
    hoja['C5'] = SEDE
    hoja['C6'] = UNIDAD_ADMINISTRATIVA
    hoja['C7'] = OFICINA_PRODUCTORA
    hoja['F7'] = referencia.year
    hoja['H7'] = MESES[referencia.month - 1]

    extra = max(0, len(filas) - FILAS_PLANTILLA)
    if extra:
        _desplazar_pie(hoja, extra)

    _diligenciar_filas(hoja, filas, ficha=ficha, aprendices_ordenados=aprendices_ord, conteos=conteos)
    _ajustar_ancho_asunto(hoja, filas)

    fila_pie = FILA_PIE + extra
    hoja.print_area = f'A1:N{fila_pie + FILAS_PIE - 1}'
    hoja.page_setup.fitToWidth = 1
    hoja.page_setup.fitToHeight = 1 if len(filas) <= MAXIMO_FILAS_UNA_PAGINA else 0

    buffer = io.BytesIO()
    libro.save(buffer)
    return buffer.getvalue()


def nombre_descarga_inventario(ficha) -> str:
    """Nombre de archivo estable para la descarga del inventario de una ficha."""
    codigo = str(
        getattr(ficha, 'codigo', None) or getattr(ficha, 'codigo_ficha', None) or getattr(ficha, 'id', '')
    )
    limpio = re.sub(r'[^A-Za-z0-9_-]+', '_', codigo).strip('_') or 'ficha'
    return f'GD-F-004_Inventario_Documental_Ficha_{limpio}.xlsx'
