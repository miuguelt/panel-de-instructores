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
import unicodedata
from datetime import date, datetime
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo

import openpyxl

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
ETIQUETAS_TIPO_DOCUMENTO = {'CC': 'C.C', 'TI': 'T.I', 'CE': 'C.E', 'PA': 'P.A'}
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


def _sin_acentos(texto: str) -> str:
    """Normaliza texto para ordenar nombres sin depender de tildes ni mayúsculas."""
    descompuesto = unicodedata.normalize('NFKD', texto)
    return ''.join(caracter for caracter in descompuesto if not unicodedata.combining(caracter)).casefold()


def _clave_orden(valor) -> str:
    return _sin_acentos(' '.join(str(valor or '').split()))


def _normalizar_programa(nombre: str | None) -> str:
    """Quita el punto final y los espacios sobrantes del nombre del programa."""
    return ' '.join(str(nombre or '').split()).rstrip('.').strip()


def _etiqueta_tipo_documento(tipo: str | None) -> str:
    """Convierte el tipo técnico en la etiqueta del formato (CC -> C.C)."""
    clave = str(tipo or '').strip().upper()
    return ETIQUETAS_TIPO_DOCUMENTO.get(clave, clave or 'C.C')


def linea_asunto(ficha, aprendiz) -> str:
    """Texto que identifica la carpeta del aprendiz dentro de la serie documental."""
    programa = _normalizar_programa(getattr(ficha, 'nombre_programa', None))
    codigo_ficha = str(
        getattr(ficha, 'codigo_ficha', None) or getattr(ficha, 'codigo', '') or ''
    ).strip()
    nombre = ' '.join(
        f'{getattr(aprendiz, "nombre", None) or ""} {getattr(aprendiz, "apellidos", None) or ""}'.split()
    )
    tipo = _etiqueta_tipo_documento(getattr(aprendiz, 'tipo_documento', None))
    documento = str(getattr(aprendiz, 'documento', '') or '').strip()
    return f'{programa} / {codigo_ficha} - {nombre} - {tipo} - {documento}'


def filas_inventario(ficha, aprendices: Iterable) -> list[tuple[str, str]]:
    """Devuelve la fila de la serie y una fila por aprendiz, ordenadas por apellidos."""
    ordenados = sorted(
        list(aprendices or []),
        key=lambda aprendiz: (
            _clave_orden(getattr(aprendiz, 'apellidos', None)),
            _clave_orden(getattr(aprendiz, 'nombre', None)),
            _clave_orden(getattr(aprendiz, 'documento', None)),
        ),
    )
    filas = [(CODIGO_TRD, SERIE_DOCUMENTAL)]
    filas.extend((CODIGO_TRD, linea_asunto(ficha, aprendiz)) for aprendiz in ordenados)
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


def _diligenciar_filas(hoja, filas: list[tuple[str, str]]) -> None:
    """Escribe ítem, código y asunto conservando el estilo de las filas modelo."""
    modeladas = {
        FILA_INICIO: [hoja.cell(row=FILA_INICIO, column=columna) for columna in range(1, COLUMNAS + 1)],
        FILA_INICIO + 1: [
            hoja.cell(row=FILA_INICIO + 1, column=columna) for columna in range(1, COLUMNAS + 1)
        ],
    }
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
    filas = filas_inventario(ficha, aprendices)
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

    _diligenciar_filas(hoja, filas)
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
