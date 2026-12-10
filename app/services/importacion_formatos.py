"""Lectores de formatos Excel (.xls, .xlsx) y tablas HTML de SOFIA Plus."""

from html.parser import HTMLParser
import io
from itertools import chain, islice
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

import openpyxl

from app.services.importacion_lectura import (
    _ErrorApertura,
    _directorio_temporal,
    _parse_rows,
)
from app.services.importacion_metadata import _extraer_metadata
from app.services.importacion_texto import ErrorImportacion


def _resolver_facade(nombre, por_defecto):
    facade = sys.modules.get('app.services.importacion_ficha')
    if facade is not None and hasattr(facade, nombre):
        return getattr(facade, nombre)
    return por_defecto


def _leer_con_xlrd(contenido, solo_metadata=False):
    import xlrd
    stream = io.BytesIO(contenido) if isinstance(contenido, bytes) else contenido
    ruta = getattr(stream, 'name', None)
    temporal = None
    try:
        if not isinstance(ruta, (str, os.PathLike)) or not Path(ruta).is_file():
            temporal = tempfile.NamedTemporaryFile(suffix='.xls', delete=False, dir=_directorio_temporal())
            ruta = temporal.name
            stream.seek(0)
            with temporal:
                shutil.copyfileobj(stream, temporal, length=1024 * 1024)
        try:
            try:
                libro = xlrd.open_workbook(filename=str(ruta), on_demand=True, use_mmap=True)
            except (OSError, ValueError):
                libro = xlrd.open_workbook(filename=str(ruta), on_demand=True, use_mmap=False)
        except Exception as exc:
            raise _ErrorApertura('No se pudo abrir como formato .xls (BIFF)') from exc
        try:
            hoja = libro.sheet_by_index(0)
            limite = min(hoja.nrows, 20) if solo_metadata else hoja.nrows
            filas = (hoja.row_values(i) for i in range(limite))
            primeras = list(islice(filas, 20))
            metadata = _resolver_facade('_extraer_metadata', _extraer_metadata)(primeras)
            return metadata, [] if solo_metadata else _resolver_facade('_parse_rows', _parse_rows)(chain(primeras, filas))
        finally:
            libro.release_resources()
    finally:
        if temporal is not None:
            Path(temporal.name).unlink(missing_ok=True)


def _leer_con_openpyxl(contenido, solo_metadata=False):
    stream = io.BytesIO(contenido) if isinstance(contenido, bytes) else contenido
    stream.seek(0)
    try:
        libro = openpyxl.load_workbook(stream, read_only=True, data_only=True)
    except Exception as exc:
        raise _ErrorApertura('No se pudo abrir como formato .xlsx (OpenXML)') from exc

    try:
        hoja = libro.active
        filas = iter(hoja.iter_rows(max_row=20 if solo_metadata else None, values_only=True))
        primeras = list(islice(filas, 20))
        metadata = _resolver_facade('_extraer_metadata', _extraer_metadata)(primeras)
        return metadata, [] if solo_metadata else _resolver_facade('_parse_rows', _parse_rows)(chain(primeras, filas))
    finally:
        libro.close()


class _TablaHTMLParser(HTMLParser):
    """Extrae filas tabulares de reportes .xls exportados como tabla HTML."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.filas = []
        self._fila_actual = None
        self._celda_actual = None
        self._colspan = 1
        self._ignorar_profundidad = 0

    def handle_starttag(self, tag, attrs):
        etiqueta = tag.lower()
        if etiqueta in ('script', 'style'):
            self._ignorar_profundidad += 1
            return
        if self._ignorar_profundidad:
            return
        if etiqueta == 'tr':
            self._fila_actual = []
        elif etiqueta in ('td', 'th') and self._fila_actual is not None:
            self._celda_actual = []
            self._colspan = 1
            for clave, valor in attrs:
                if clave.lower() == 'colspan' and valor:
                    try:
                        self._colspan = max(1, min(int(valor), 20))
                    except ValueError:
                        self._colspan = 1
        elif etiqueta == 'br' and self._celda_actual is not None:
            self._celda_actual.append(' ')

    def handle_endtag(self, tag):
        etiqueta = tag.lower()
        if etiqueta in ('script', 'style') and self._ignorar_profundidad:
            self._ignorar_profundidad -= 1
            return
        if self._ignorar_profundidad:
            return
        if etiqueta in ('td', 'th') and self._celda_actual is not None and self._fila_actual is not None:
            texto = re.sub(r'\s+', ' ', ''.join(self._celda_actual)).strip()
            self._fila_actual.append(texto)
            for _ in range(self._colspan - 1):
                self._fila_actual.append('')
            self._celda_actual = None
            self._colspan = 1
        elif etiqueta == 'tr' and self._fila_actual is not None:
            if any(celda for celda in self._fila_actual):
                self.filas.append(self._fila_actual)
            self._fila_actual = None

    def handle_data(self, data):
        if not self._ignorar_profundidad and self._celda_actual is not None:
            self._celda_actual.append(data)


def _decodificar_html(crudo):
    for codificacion in ('utf-8-sig', 'utf-8', 'cp1252', 'latin-1'):
        try:
            return crudo.decode(codificacion)
        except UnicodeDecodeError:
            continue
    return crudo.decode('latin-1', errors='replace')


def _leer_como_html_tabla(contenido, solo_metadata=False):
    stream = io.BytesIO(contenido) if isinstance(contenido, bytes) else contenido
    stream.seek(0)
    muestra = stream.read(4096)
    muestra_baja = muestra.lower()
    if b'<table' not in muestra_baja and b'<html' not in muestra_baja and b'<tr' not in muestra_baja:
        raise _ErrorApertura('No parece un reporte HTML tabular')
    stream.seek(0)
    texto = _decodificar_html(stream.read())
    parser = _TablaHTMLParser()
    parser.feed(texto)
    parser.close()
    if not parser.filas:
        raise _ErrorApertura('El archivo HTML no contiene filas tabulares')
    primeras = parser.filas[:20]
    metadata = _resolver_facade('_extraer_metadata', _extraer_metadata)(primeras)
    if solo_metadata:
        return metadata, []
    return metadata, _resolver_facade('_parse_rows', _parse_rows)(parser.filas)


def _leer_archivo(archivo, solo_metadata=False):
    contenido = archivo.stream
    contenido.seek(0)
    extension = (archivo.filename or '').lower().rsplit('.', 1)[-1]
    if extension == 'xls':
        try:
            import xlrd  # noqa: F401
        except ImportError as exc:
            raise RuntimeError('Para cargar reportes .xls instala la dependencia xlrd==2.0.1.') from exc
        intentos = (
            lambda: _leer_con_xlrd(contenido, solo_metadata=solo_metadata),
            lambda: _leer_con_openpyxl(contenido, solo_metadata=solo_metadata),
            lambda: _leer_como_html_tabla(contenido, solo_metadata=solo_metadata),
        )
        mensaje_error = 'El archivo .xls no es válido, está vacío o dañado. Verifica que provenga de SOFIA Plus.'
    else:
        intentos = (
            lambda: _leer_con_openpyxl(contenido, solo_metadata=solo_metadata),
            lambda: _leer_con_xlrd(contenido, solo_metadata=solo_metadata),
            lambda: _leer_como_html_tabla(contenido, solo_metadata=solo_metadata),
        )
        mensaje_error = 'El archivo no es un Excel válido o está dañado. Verifica el formato e inténtalo de nuevo.'

    ultimo_error = None
    for intentar in intentos:
        contenido.seek(0)
        try:
            return intentar()
        except _ErrorApertura as exc:
            ultimo_error = exc
    raise ErrorImportacion(mensaje_error) from ultimo_error


def leer_metadata_archivo(archivo):
    """Lee solo los metadatos oficiales y deja el archivo en su posición original."""
    stream = archivo.stream
    posicion = stream.tell()
    try:
        metadata, _registros = _resolver_facade('_leer_archivo', _leer_archivo)(archivo, solo_metadata=True)
        return metadata
    finally:
        stream.seek(posicion)
