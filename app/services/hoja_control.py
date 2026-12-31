"""Generación de la Hoja de Control GD-F-003 por aprendiz.

La plantilla oficial (Versión 04) ya trae diligenciados la sede, el centro, la
dependencia, la serie y su código. Este servicio solo completa
``IDENTIFICACIÓN DEL EXPEDIENTE`` con la línea del aprendiz, de modo que cada
descarga corresponda al expediente de una persona.
"""

from __future__ import annotations

import copy
import hashlib
import io
import math
import os
import re
import tempfile
import threading
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from xml.sax.saxutils import escape as xml_escape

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
_MARCADOR_EXPEDIENTE = '__MARCA_EXPEDIENTE_GD_F_003__'
_RUTA_HOJA_PRINCIPAL_XML = 'xl/worksheets/sheet1.xml'
_RE_CONTROL_XML = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')


@dataclass(frozen=True)
class _PlantillaBaseHojaControl:
    """Plantilla GD-F-003 preconfigurada en memoria para clonación rápida."""

    clave_stat: tuple[str, int, int]
    entradas_estaticas: tuple[tuple[str, bytes], ...]
    sheet1_xml: str


_LOCK_PLANTILLA_BASE = threading.Lock()
_PLANTILLA_BASE_CACHE: _PlantillaBaseHojaControl | None = None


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


def _obtener_plantilla_base() -> _PlantillaBaseHojaControl:
    """Carga y preajusta la plantilla GD-F-003 una sola vez por versión en disco."""
    global _PLANTILLA_BASE_CACHE
    ruta = ruta_plantilla_gd_f_003()
    stat = ruta.stat()
    clave = (str(ruta.resolve()), stat.st_mtime_ns, stat.st_size)

    with _LOCK_PLANTILLA_BASE:
        if _PLANTILLA_BASE_CACHE is not None and _PLANTILLA_BASE_CACHE.clave_stat == clave:
            return _PLANTILLA_BASE_CACHE

        libro = openpyxl.load_workbook(ruta)
        hoja = libro[HOJA_FORMATO]
        _ajustar_identificacion(hoja, _MARCADOR_EXPEDIENTE)
        _ajustar_impresion(hoja)

        buffer = io.BytesIO()
        libro.save(buffer)
        buffer.seek(0)

        entradas_estaticas: list[tuple[str, bytes]] = []
        sheet1_xml = ''
        with zipfile.ZipFile(buffer, 'r') as zf:
            for nombre in zf.namelist():
                datos = zf.read(nombre)
                if nombre == _RUTA_HOJA_PRINCIPAL_XML:
                    sheet1_xml = datos.decode('utf-8')
                else:
                    entradas_estaticas.append((nombre, datos))

        if not sheet1_xml or _MARCADOR_EXPEDIENTE not in sheet1_xml:
            raise RuntimeError('No se pudo preparar la plantilla base de GD-F-003.')

        _PLANTILLA_BASE_CACHE = _PlantillaBaseHojaControl(
            clave_stat=clave,
            entradas_estaticas=tuple(entradas_estaticas),
            sheet1_xml=sheet1_xml,
        )
        return _PLANTILLA_BASE_CACHE


def _construir_xlsx_desde_base(base: _PlantillaBaseHojaControl, texto: str) -> bytes:
    """Genera un XLSX individual clonando la plantilla base sin reparsear openpyxl."""
    texto_limpio = _RE_CONTROL_XML.sub('', texto or '')
    sheet1_xml = base.sheet1_xml.replace(_MARCADOR_EXPEDIENTE, xml_escape(texto_limpio), 1)
    lineas = max(1, math.ceil(len(texto_limpio) / CARACTERES_POR_LINEA))
    if lineas > LINEAS_RESERVADAS:
        alto = max(ALTO_MINIMO_EXPEDIENTE, ALTO_POR_LINEA * lineas)
        sheet1_xml = sheet1_xml.replace(
            f'<row r="{FILA_EXPEDIENTE}" ht="{ALTO_MINIMO_EXPEDIENTE}"',
            f'<row r="{FILA_EXPEDIENTE}" ht="{alto}"',
            1,
        )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        for nombre, datos in base.entradas_estaticas:
            zf.writestr(nombre, datos)
        zf.writestr(_RUTA_HOJA_PRINCIPAL_XML, sheet1_xml.encode('utf-8'))
    return buffer.getvalue()


def generar_hoja_control(ficha, aprendiz) -> bytes:
    """Devuelve la hoja de control de un aprendiz diligenciada en bytes."""
    base = _obtener_plantilla_base()
    return _construir_xlsx_desde_base(base, linea_expediente(ficha, aprendiz))


def _nombre_archivo(aprendiz) -> str:
    """Nombre de archivo legible y sin caracteres problemáticos para el aprendiz."""
    documento = re.sub(r'[^A-Za-z0-9]+', '', str(getattr(aprendiz, 'documento', '') or ''))
    tipo_raw = str(getattr(aprendiz, 'tipo_documento', None) or '').strip()
    tipo_documento = re.sub(r'[^A-Za-z0-9]+', '', sin_acentos(tipo_raw)).upper() or 'CC'
    nombre_completo = (
        f"{getattr(aprendiz, 'nombre', None) or ''} {getattr(aprendiz, 'apellidos', None) or ''}"
    )
    nombre = ' '.join(nombre_completo.split())
    nombre_limpio = re.sub(
        r'[^A-Za-z0-9]+', '_', sin_acentos(nombre)
    ).strip('_').upper()
    return (
        f'GD-F-003_Hoja_Control_{nombre_limpio or "APRENDIZ"}'
        f'_{tipo_documento}_{documento or "sin_documento"}.xlsx'
    )


def nombre_descarga_hoja_control(aprendiz) -> str:
    """Nombre de descarga de la hoja de control individual."""
    return _nombre_archivo(aprendiz)


def nombre_descarga_paquete(ficha) -> str:
    """Nombre de descarga del paquete con todas las hojas de control de la ficha."""
    codigo = re.sub(
        r'[^A-Za-z0-9_-]+', '_', str(getattr(ficha, 'codigo', None) or '')
    ).strip('_')
    return f'GD-F-003_Hojas_Control_Ficha_{codigo or "ficha"}.zip'


def _escribir_paquete_en_stream(destino, ficha, aprendices: Iterable) -> None:
    """Escribe el paquete ZIP de hojas de control en un stream o ruta."""
    base = _obtener_plantilla_base()
    usados: set[str] = set()
    # Cada .xlsx ya es un contenedor ZIP comprimido; ZIP_STORED evita recomprimirlo
    # y acelera notablemente el empaquetado sin sacrificar compatibilidad.
    with zipfile.ZipFile(destino, 'w', zipfile.ZIP_STORED) as paquete:
        for aprendiz in ordenar_aprendices(aprendices):
            base_nombre = _nombre_archivo(aprendiz)
            nombre = base_nombre
            consecutivo = 2
            while nombre in usados:
                nombre = f'{base_nombre[:-len(".xlsx")]}_{consecutivo}.xlsx'
                consecutivo += 1
            usados.add(nombre)
            contenido_xlsx = _construir_xlsx_desde_base(
                base, linea_expediente(ficha, aprendiz)
            )
            paquete.writestr(nombre, contenido_xlsx)


def generar_paquete_hojas_control(ficha, aprendices: Iterable) -> bytes:
    """Empaqueta en un ZIP la hoja de control individual de cada aprendiz."""
    buffer = io.BytesIO()
    _escribir_paquete_en_stream(buffer, ficha, aprendices)
    return buffer.getvalue()


def huella_paquete_hojas_control(ficha, aprendices: Iterable) -> str:
    """Calcula una huella determinista del paquete según plantilla, ficha y aprendices."""
    stat = ruta_plantilla_gd_f_003().stat()
    hasher = hashlib.sha256()
    partes_ficha = (
        'v2_nombre_tipo_doc',
        str(getattr(ficha, 'id', '') or ''),
        str(getattr(ficha, 'codigo', '') or ''),
        str(getattr(ficha, 'codigo_programa', '') or ''),
        str(getattr(ficha, 'nombre_programa', '') or ''),
        str(stat.st_mtime_ns),
        str(stat.st_size),
    )
    hasher.update('|'.join(partes_ficha).encode('utf-8'))

    for aprendiz in ordenar_aprendices(aprendices):
        partes_ap = (
            str(getattr(aprendiz, 'id', '') or ''),
            str(getattr(aprendiz, 'documento', '') or ''),
            str(getattr(aprendiz, 'tipo_documento', '') or ''),
            str(getattr(aprendiz, 'nombre', '') or ''),
            str(getattr(aprendiz, 'apellidos', '') or ''),
        )
        hasher.update(b'\n')
        hasher.update('|'.join(partes_ap).encode('utf-8'))

    return hasher.hexdigest()


def _limpiar_cache_obsoleta_ficha(directorio: Path, ficha_id, conservar: str) -> None:
    """Elimina versiones previas del paquete ZIP de la misma ficha en caché."""
    prefijo = f'gd_f_003_ficha_{ficha_id}_'
    for archivo in directorio.glob(f'{prefijo}*.zip'):
        if archivo.name != conservar:
            try:
                archivo.unlink()
            except OSError:
                pass


def obtener_o_generar_paquete_hojas_control(
    ficha, aprendices: Iterable, directorio_cache: Path
) -> tuple[Path, bool]:
    """Devuelve la ruta al ZIP en caché (generándolo atómicamente si no existe).

    Retorna ``(ruta_zip, desde_cache)``.
    """
    lista_aprendices = list(aprendices)
    huella = huella_paquete_hojas_control(ficha, lista_aprendices)
    ficha_id = getattr(ficha, 'id', None) or 'sin_id'
    nombre_cache = f'gd_f_003_ficha_{ficha_id}_{huella[:16]}.zip'
    ruta_destino = Path(directorio_cache) / nombre_cache

    if ruta_destino.is_file() and ruta_destino.stat().st_size > 0:
        return ruta_destino, True

    Path(directorio_cache).mkdir(parents=True, exist_ok=True)
    fd, ruta_tmp_str = tempfile.mkstemp(
        prefix=f'.tmp_gd_f_003_{ficha_id}_',
        suffix='.zip',
        dir=str(directorio_cache),
    )
    ruta_tmp = Path(ruta_tmp_str)
    try:
        with os.fdopen(fd, 'wb') as archivo_tmp:
            _escribir_paquete_en_stream(archivo_tmp, ficha, lista_aprendices)
        os.replace(ruta_tmp, ruta_destino)
    except BaseException:
        try:
            ruta_tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    _limpiar_cache_obsoleta_ficha(Path(directorio_cache), ficha_id, nombre_cache)
    return ruta_destino, False


def _registros_documentales_aprendiz(ficha, aprendiz) -> list[tuple[str, str, str]]:
    """Recopila hasta 19 hitos documentales reales (fecha AAAA/MM/DD, tipo, observaciones)."""
    from flask import has_app_context
    if not has_app_context() or not getattr(aprendiz, 'id', None):
        return []
    from app.models.alertas import PlanMejoramiento
    from app.models.comite import RemisionComite
    from app.models.juicio import JuicioEvaluativo
    from app.models.novedades import NovedadAprendiz
    from app.models.tarea import Entrega

    def _fmt(valor) -> str:
        return valor.strftime('%Y/%m/%d') if valor is not None else ''

    filas: list[tuple[str, str, str]] = []
    juicios = JuicioEvaluativo.query.filter_by(ficha_id=ficha.id, aprendiz_id=aprendiz.id).all()
    if juicios:
        aprob = sum(1 for j in juicios if (j.juicio or '').strip().upper() == 'APROBADO')
        fechas_j = [j.fecha_juicio for j in juicios if getattr(j, 'fecha_juicio', None)]
        f_j = _fmt(max(fechas_j)) if fechas_j else _fmt(getattr(ficha, 'fecha_inicio', None))
        filas.append((f_j, 'Reporte de juicios evaluativos', f'{aprob}/{len(juicios)} aprobados'))

    for plan in PlanMejoramiento.query.filter_by(ficha_id=ficha.id, aprendiz_id=aprendiz.id).all():
        filas.append((_fmt(plan.fecha_creacion), 'Plan de mejoramiento', f'Estado: {plan.estado}'))

    for nov in NovedadAprendiz.query.filter_by(ficha_id=ficha.id, aprendiz_id=aprendiz.id).all():
        filas.append((_fmt(nov.fecha_solicitud), f'Novedad: {nov.etiqueta_tipo}', f'Estado: {nov.etiqueta_estado}'))

    for rem in RemisionComite.query.filter_by(ficha_id=ficha.id, aprendiz_id=aprendiz.id).all():
        obs = f'Estado: {rem.etiqueta_estado}'
        if rem.decision:
            obs += f' · Decisión: {rem.decision}'
        filas.append((_fmt(rem.fecha_informe), 'Remisión a comité de evaluación y seguimiento', obs))

    entregas = Entrega.query.filter_by(aprendiz_id=aprendiz.id).order_by(Entrega.fecha_entrega.desc()).all()
    if entregas:
        filas.append((
            _fmt(entregas[0].fecha_entrega),
            'Evidencias entregadas en plataforma',
            f'{len(entregas)} entrega(s) registrada(s)',
        ))
    return filas[:19]


def generar_hoja_control_completa(ficha, aprendiz) -> bytes:
    """Genera el GD-F-003 diligenciando filas documentales reales desde la fila 14 a la 32."""
    libro = openpyxl.load_workbook(ruta_plantilla_gd_f_003())
    hoja = libro[HOJA_FORMATO]
    _ajustar_identificacion(hoja, linea_expediente(ficha, aprendiz))
    _ajustar_impresion(hoja)

    for offset, (fecha_txt, tipo_doc, obs) in enumerate(_registros_documentales_aprendiz(ficha, aprendiz)):
        fila = 14 + offset
        hoja.cell(row=fila, column=2, value=fecha_txt)
        hoja.cell(row=fila, column=3, value=tipo_doc)
        hoja.cell(row=fila, column=6, value='X')
        hoja.cell(row=fila, column=8, value=obs)

    buffer = io.BytesIO()
    libro.save(buffer)
    return buffer.getvalue()
