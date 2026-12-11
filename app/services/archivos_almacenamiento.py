"""Almacenamiento atómico, consulta y eliminación de archivos en UPLOAD_FOLDER."""

from __future__ import annotations

import os
from enum import Enum
from uuid import uuid4

from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.services.archivos_validacion import (
    ErrorArchivo,
    ErrorArchivoVacio,
    ErrorTamano,
    limite_archivo,
    validar,
    validar_no_vacio,
)


class TiposCarpeta(str, Enum):
    """Subdirectorios estandarizados dentro de UPLOAD_FOLDER."""
    MATERIALES_TAREA = 'materiales'
    MATERIALES_FICHA = 'materiales_ficha'
    ENTREGAS = 'entregas'
    PLANES_MEJORAMIENTO = 'planes_mejoramiento'
    JUSTIFICACIONES = 'justificaciones'
    ACTAS = 'actas'
    COMITE = 'comite'

    def __str__(self) -> str:
        return self.value


class ResultadoGuardar:
    """Objeto inmutable con el resultado de guardar un archivo."""
    __slots__ = ('url', 'ruta', 'nombre_original', 'nombre_archivo', 'tamano')

    def __init__(
        self,
        url: str,
        ruta: str,
        nombre_original: str,
        nombre_archivo: str,
        tamano: int,
    ):
        self.url = url
        self.ruta = ruta
        self.nombre_original = nombre_original
        self.nombre_archivo = nombre_archivo
        self.tamano = tamano


def _borrar_silencioso(ruta: str) -> None:
    """Elimina un archivo temporal ignorando que ya no exista."""
    try:
        os.remove(ruta)
    except OSError:
        pass


def _preparar_directorio(
    carpeta: TiposCarpeta | str,
    subcarpeta: str = '',
    mensaje_error: str = 'El servidor no pudo preparar la carpeta de destino.',
) -> str:
    """Crea y retorna el directorio destino dentro de UPLOAD_FOLDER."""
    partes = [current_app.config['UPLOAD_FOLDER'], str(carpeta)]
    if subcarpeta:
        partes.append(str(subcarpeta))
    directorio = os.path.join(*partes)
    try:
        os.makedirs(directorio, exist_ok=True)
    except OSError as exc:
        current_app.logger.error('No se pudo crear %s: %s', directorio, exc)
        raise ErrorArchivo(mensaje_error) from exc
    return directorio


def _url_relativa(carpeta: TiposCarpeta | str, subcarpeta: str, nombre_archivo: str) -> str:
    """Construye la URL relativa persistida en base de datos."""
    partes = [str(carpeta)]
    if subcarpeta:
        partes.append(str(subcarpeta))
    partes.append(nombre_archivo)
    return '/'.join(partes)


def generar_nombre(archivo: FileStorage, prefijo_extra: str = '') -> str:
    """Genera un nombre único y seguro: [{extra}_]{uuid[:12]}_{nombre_original}."""
    nombre_original = secure_filename(archivo.filename)
    uuid_prefijo = uuid4().hex[:12]
    if prefijo_extra:
        return f'{prefijo_extra}_{uuid_prefijo}_{nombre_original}'
    return f'{uuid_prefijo}_{nombre_original}'


def _escribir_atomico(
    ruta_completa: str,
    escribir_fn,
    mensaje_vacio: str,
    mensaje_os: str,
    limite: int = 0,
) -> int:
    """Ejecuta una escritura atómica en `<ruta>.part` y retorna el tamaño final."""
    ruta_parcial = f'{ruta_completa}.part'
    try:
        escribir_fn(ruta_parcial)
        tamano = os.path.getsize(ruta_parcial)
        if tamano == 0:
            raise ErrorArchivoVacio(mensaje_vacio)
        if limite and tamano > limite:
            raise ErrorTamano(
                f'El archivo pesa {tamano / (1024 * 1024):.1f} MiB y el máximo '
                f'permitido es {limite / (1024 * 1024):.1f} MiB.'
            )
        os.replace(ruta_parcial, ruta_completa)
        return tamano
    except ErrorArchivo:
        _borrar_silencioso(ruta_parcial)
        raise
    except OSError as exc:
        _borrar_silencioso(ruta_parcial)
        current_app.logger.error('Fallo al escribir %s: %s', ruta_completa, exc)
        raise ErrorArchivo(mensaje_os) from exc


def guardar(
    archivo: FileStorage,
    carpeta: TiposCarpeta,
    subcarpeta: str = '',
    prefijo_extra: str = '',
    check_mime: bool = True,
    check_magic: bool = True,
) -> ResultadoGuardar:
    """Valida, genera nombre único y guarda un archivo en disco de forma atómica."""
    validar(archivo, check_mime=check_mime, check_magic=check_magic)

    nombre_original = secure_filename(archivo.filename)
    nombre_archivo = generar_nombre(archivo, prefijo_extra)
    directorio = _preparar_directorio(
        carpeta,
        subcarpeta,
        'El servidor no pudo preparar la carpeta de destino. '
        'Avisa a tu instructor e inténtalo de nuevo.',
    )
    ruta_completa = os.path.join(directorio, nombre_archivo)

    def _escribir(ruta_parcial: str) -> None:
        archivo.stream.seek(0)
        archivo.save(ruta_parcial)

    tamano = _escribir_atomico(
        ruta_completa,
        _escribir,
        'El archivo llegó vacío al servidor. Revisa tu conexión y vuelve a subirlo.',
        'El servidor no pudo guardar el archivo. Inténtalo de nuevo.',
        limite=limite_archivo(archivo),
    )

    return ResultadoGuardar(
        url=_url_relativa(carpeta, subcarpeta, nombre_archivo),
        ruta=ruta_completa,
        nombre_original=nombre_original,
        nombre_archivo=nombre_archivo,
        tamano=tamano,
    )


def guardar_bytes(
    contenido: bytes,
    nombre_archivo_original: str,
    carpeta: TiposCarpeta | str,
    subcarpeta: str = '',
    prefijo_extra: str = '',
) -> ResultadoGuardar:
    """Guarda un documento generado en memoria de forma atómica dentro de UPLOAD_FOLDER."""
    if not contenido:
        raise ErrorArchivoVacio('El contenido del archivo generado está vacío.')

    nombre_original = secure_filename(nombre_archivo_original) or 'documento.bin'
    uuid_prefijo = uuid4().hex[:12]
    nombre_archivo = (
        f'{prefijo_extra}_{uuid_prefijo}_{nombre_original}'
        if prefijo_extra else f'{uuid_prefijo}_{nombre_original}'
    )

    directorio = _preparar_directorio(carpeta, subcarpeta)
    ruta_completa = os.path.join(directorio, nombre_archivo)

    def _escribir(ruta_parcial: str) -> None:
        with open(ruta_parcial, 'wb') as handle:
            handle.write(contenido)

    tamano = _escribir_atomico(
        ruta_completa,
        _escribir,
        'El archivo generado quedó vacío.',
        'El servidor no pudo guardar el archivo generado.',
    )

    return ResultadoGuardar(
        url=_url_relativa(carpeta, subcarpeta, nombre_archivo),
        ruta=ruta_completa,
        nombre_original=nombre_original,
        nombre_archivo=nombre_archivo,
        tamano=tamano,
    )


def guardar_crudo(
    archivo: FileStorage,
    carpeta: str,
    nombre_archivo: str,
) -> str:
    """Guarda un archivo sin la validación de extensión del estándar."""
    validar_no_vacio(archivo)
    destino = _preparar_directorio(
        carpeta,
        mensaje_error='El servidor no pudo guardar el archivo. Inténtalo de nuevo.',
    )
    ruta_completa = os.path.join(destino, nombre_archivo)

    def _escribir(ruta_parcial: str) -> None:
        archivo.stream.seek(0)
        archivo.save(ruta_parcial)

    _escribir_atomico(
        ruta_completa,
        _escribir,
        'El archivo llegó vacío al servidor. Revisa tu conexión y vuelve a subirlo.',
        'El servidor no pudo guardar el archivo. Inténtalo de nuevo.',
    )
    return ruta_completa


def eliminar(url_relativa: str) -> bool:
    """Elimina un archivo del disco dada su URL relativa."""
    ruta = os.path.join(current_app.config['UPLOAD_FOLDER'], url_relativa)
    try:
        if os.path.isfile(ruta):
            os.remove(ruta)
            return True
        return False
    except OSError:
        current_app.logger.warning('No se pudo eliminar el archivo: %s', ruta)
        return False
