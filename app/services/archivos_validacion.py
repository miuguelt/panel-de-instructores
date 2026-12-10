"""Validación de archivos subidos: extensiones, MIME, firmas mágicas y tamaño."""

from __future__ import annotations

import os
import zipfile

from flask import current_app
from werkzeug.datastructures import FileStorage


class ErrorArchivo(Exception):
    """Error controlado en operaciones con archivos."""


class ArchivoDuplicado(ErrorArchivo):
    """El mismo contenido ya fue cargado en el contexto solicitado."""


class ErrorExtension(ErrorArchivo):
    """Extensión de archivo no permitida."""


class ErrorMimeType(ErrorArchivo):
    """Tipo MIME no coincide con la extensión declarada."""


class ErrorTamano(ErrorArchivo):
    """Archivo excede el límite de tamaño."""


class ErrorArchivoVacio(ErrorArchivo):
    """No se envió archivo o está vacío."""


MIME_POR_EXTENSION: dict[str, set[str]] = {
    'pdf': {'application/pdf', 'application/x-pdf'},
    'png': {'image/png'},
    'jpg': {'image/jpeg'},
    'jpeg': {'image/jpeg'},
    'zip': {'application/zip', 'application/x-zip-compressed'},
    'rar': {'application/vnd.rar', 'application/x-rar-compressed', 'application/x-rar'},
    '7z': {'application/x-7z-compressed'},
    'xlsx': {
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'application/vnd.ms-office',
    },
    'xls': {
        'application/vnd.ms-excel',
        'application/msexcel',
        'application/x-msexcel',
        'application/x-ms-excel',
        'application/x-excel',
        'application/x-dos_ms_excel',
        'application/xls',
        'application/vnd.ms-office',
    },
    'doc': {'application/msword'},
    'docx': {'application/vnd.openxmlformats-officedocument.wordprocessingml.document'},
    'pptx': {'application/vnd.openxmlformats-officedocument.presentationml.presentation'},
    'ppt': {'application/vnd.ms-powerpoint'},
}

# (bytes_iniciales, offset, extensiones)
_MAGIC: list[tuple[bytes, int, set[str]]] = [
    (b'%PDF', 0, {'pdf'}),
    (b'\x89PNG\r\n\x1a\n', 0, {'png'}),
    (b'\xff\xd8\xff', 0, {'jpg', 'jpeg'}),
    (b'PK\x03\x04', 0, {'zip', 'xlsx', 'docx', 'pptx'}),
    # Contenedores ZIP sin entradas o divididos en volúmenes: no empiezan con
    # la firma de registro local, pero Office y compresores los generan así.
    (b'PK\x05\x06', 0, {'zip', 'xlsx', 'docx', 'pptx'}),
    (b'PK\x07\x08', 0, {'zip', 'xlsx', 'docx', 'pptx'}),
    (b'Rar!\x1a\x07', 0, {'rar'}),
    (b'Rar!\x1a\x07\x01\x00', 0, {'rar'}),
    (b'7z\xbc\xaf\x27\x1c', 0, {'7z'}),
    (b'\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1', 0, {'xls', 'doc', 'ppt'}),
]

# 1 KB en vez de 32 B: algunos PDF válidos traen basura o un BOM antes de '%PDF'.
_MAX_MAGIC_READ = 1024


def _magic_coincide(contenido: bytes, extension: str) -> bool:
    """Verifica si los primeros bytes del contenido corresponden a la extensión."""
    if extension == 'pdf':
        return b'%PDF' in contenido
    for firma, offset, extensiones in _MAGIC:
        if extension in extensiones:
            start = offset
            end = start + len(firma)
            if contenido[start:end] == firma:
                return True
    return False


def _extension_valida(extension: str) -> bool:
    """Valida contra la whitelist de config."""
    permitidas: set[str] = current_app.config.get('ALLOWED_EXTENSIONS', set())
    return extension in permitidas


def limite_archivo(archivo: FileStorage) -> int:
    """Retorna el límite máximo en bytes aplicable al archivo."""
    return (
        getattr(archivo, '_limite_verificado', None)
        or current_app.config.get('MAX_UPLOAD_BYTES')
        or current_app.config.get('MAX_CONTENT_LENGTH')
        or 0
    )


def validar_extension(archivo: FileStorage) -> str:
    """Valida que el archivo tenga una extensión permitida."""
    if not archivo or not archivo.filename:
        raise ErrorArchivoVacio('No se seleccionó ningún archivo.')

    ext = (
        archivo.filename.rsplit('.', 1)[-1].lower()
        if '.' in archivo.filename
        else ''
    )
    if not ext:
        raise ErrorExtension('El archivo no tiene extensión.')

    if not _extension_valida(ext):
        permitidas = ', '.join(sorted(current_app.config.get('ALLOWED_EXTENSIONS', set())))
        raise ErrorExtension(
            f'El tipo de archivo .{ext} no está permitido. '
            f'Extensiones aceptadas: {permitidas}.'
        )
    return ext


def validar_mime(archivo: FileStorage, extension: str) -> None:
    """Valida que el Content-Type coincida con la extensión declarada."""
    mime_recibido = (archivo.content_type or '').split(';', 1)[0].strip().lower()
    if not mime_recibido or mime_recibido in {'application/octet-stream', 'binary/octet-stream'}:
        return
    esperados = {tipo.lower() for tipo in MIME_POR_EXTENSION.get(extension, set())}
    if extension == 'zip':
        esperados.update({
            'application/octet-stream',
            'application/x-zip',
            'multipart/x-zip',
            'application/x-compressed',
        })
    if esperados and mime_recibido not in esperados:
        raise ErrorMimeType(
            f'El tipo de contenido ({mime_recibido}) no coincide '
            f'con la extensión .{extension}.'
        )


def validar_magic_bytes(archivo: FileStorage, extension: str) -> None:
    """Valida la firma real del archivo contra la extensión y resetea el stream."""
    if extension == 'zip':
        try:
            archivo.stream.seek(0)
            zip_valido = zipfile.is_zipfile(archivo.stream)
        except (OSError, ValueError, zipfile.BadZipFile):
            zip_valido = False
        finally:
            archivo.stream.seek(0)
        if not zip_valido:
            raise ErrorArchivo(
                'El archivo .zip está dañado o incompleto. Vuelve a comprimir '
                'la carpeta y selecciona nuevamente el archivo generado.'
            )
        return

    archivo.stream.seek(0)
    contenido = archivo.stream.read(_MAX_MAGIC_READ)
    archivo.stream.seek(0)

    if not _magic_coincide(contenido, extension):
        raise ErrorArchivo(
            f'El contenido del archivo no corresponde a una extensión .{extension}. '
            'El archivo podría estar corrupto o tener una extensión incorrecta.'
        )


def validar_no_vacio(archivo: FileStorage) -> None:
    """Verifica que el archivo tenga contenido y no exceda el límite."""
    if archivo is None or not archivo.filename:
        raise ErrorArchivoVacio(
            'No se seleccionó ningún archivo. Para enviar una carpeta, comprímela en ZIP.'
        )
    try:
        archivo.stream.seek(0, os.SEEK_END)
        tamano = archivo.stream.tell()
        archivo.stream.seek(0)
    except (OSError, ValueError) as exc:
        raise ErrorArchivo(
            'No fue posible leer el archivo. Selecciónalo nuevamente e inténtalo de nuevo.'
        ) from exc
    if tamano == 0:
        raise ErrorArchivoVacio('El archivo está vacío.')
    limite = limite_archivo(archivo)
    if limite and tamano > limite:
        raise ErrorTamano(
            f'El archivo pesa {tamano / (1024 * 1024):.1f} MiB y el máximo '
            f'permitido es {limite / (1024 * 1024):.1f} MiB. Reduce su tamaño e inténtalo de nuevo.'
        )


def validar(archivo: FileStorage, check_mime: bool = True, check_magic: bool = True) -> str:
    """Valida un archivo completo contra todos los criterios."""
    validar_no_vacio(archivo)
    ext = validar_extension(archivo)
    if check_mime:
        validar_mime(archivo, ext)
    if check_magic:
        validar_magic_bytes(archivo, ext)
    return ext
