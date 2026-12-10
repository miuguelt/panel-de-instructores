"""Resolución de rutas, MIME canónico y envío seguro de archivos al navegador."""

from __future__ import annotations

import os
import re
from pathlib import Path

from flask import current_app, send_from_directory

from app.services.archivos_validacion import MIME_POR_EXTENSION

# Extensiones que el navegador puede abrir embebidas sin riesgo de ejecutar
# script en el origen de la aplicación. Cualquier otra se fuerza como adjunto.
EXTENSIONES_INLINE: set[str] = {'png', 'jpg', 'jpeg', 'pdf'}

# `{prefijo_}{uuid}_{nombre original}`: se usa para devolverle al usuario el
# nombre con el que subió el archivo en vez del nombre técnico del disco.
_PREFIJO_TECNICO = re.compile(r'(?:^|_)v?\d*_*[0-9a-f]{12,32}_')

_MIME_CANONICO: dict[str, str] = {
    'pdf': 'application/pdf',
    'png': 'image/png',
    'jpg': 'image/jpeg',
    'jpeg': 'image/jpeg',
    'zip': 'application/zip',
    'rar': 'application/vnd.rar',
    '7z': 'application/x-7z-compressed',
    'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'xls': 'application/vnd.ms-excel',
    'doc': 'application/msword',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    'ppt': 'application/vnd.ms-powerpoint',
}


def mimetype_de(extension: str) -> str:
    """MIME canónico de una extensión permitida."""
    extension = (extension or '').lower()
    if extension in _MIME_CANONICO:
        return _MIME_CANONICO[extension]
    esperados = MIME_POR_EXTENSION.get(extension)
    if not esperados:
        return 'application/octet-stream'
    return sorted(esperados)[0]


def nombre_original_desde_ruta(nombre_archivo: str) -> str:
    """Recupera el nombre legible quitando el prefijo técnico del disco."""
    valor = Path(str(nombre_archivo or '')).name
    coincidencia = _PREFIJO_TECNICO.search(valor)
    if not coincidencia:
        return valor
    return valor[coincidencia.end():] or valor


def enviar(
    raiz,
    relativa: Path,
    nombre_descarga: str = '',
    inline: bool = False,
):
    """Devuelve la respuesta de descarga de un archivo ya resuelto."""
    extension = relativa.suffix.lstrip('.').lower()
    embebido = bool(inline) and extension in EXTENSIONES_INLINE
    nombre = nombre_descarga or nombre_original_desde_ruta(relativa.name)

    ruta_absoluta = Path(raiz) / relativa
    try:
        if ruta_absoluta.stat().st_size == 0:
            current_app.logger.warning(
                'Descarga de archivo vacío (0 bytes): %s', relativa.as_posix()
            )
    except OSError:
        pass

    respuesta = send_from_directory(
        str(raiz),
        relativa.as_posix(),
        as_attachment=not embebido,
        download_name=nombre,
        mimetype=mimetype_de(extension),
        conditional=True,
        max_age=0,
    )
    respuesta.headers['X-Content-Type-Options'] = 'nosniff'
    respuesta.headers['Cache-Control'] = 'private, max-age=0, must-revalidate'
    return respuesta


def resolver_archivo_subido(filename: str):
    """Resuelve una ruta histórica o actual dentro de ``UPLOAD_FOLDER``.

    Raises:
        FileNotFoundError: Si la ruta sale de uploads o el archivo no existe.
    """
    raiz = Path(current_app.config['UPLOAD_FOLDER']).resolve()
    valor = str(filename or '').strip()
    if not valor:
        raise FileNotFoundError(filename)

    valor_normalizado = valor.replace('\\', os.sep).replace('/', os.sep)
    solicitada = Path(valor_normalizado)
    destino = solicitada.resolve() if solicitada.is_absolute() else (raiz / solicitada).resolve()
    try:
        relativa = destino.relative_to(raiz)
    except ValueError as exc:
        raise FileNotFoundError(filename) from exc
    if '.cargas' in relativa.parts or not destino.is_file():
        raise FileNotFoundError(filename)

    candidatos = {
        valor,
        str(destino),
        str(relativa),
        relativa.as_posix(),
        str(relativa).replace('\\', '/'),
        str(relativa).replace('/', '\\'),
    }
    return raiz, relativa, candidatos


def obtener_tamano(url_relativa: str) -> int:
    """Retorna el tamaño en bytes de un archivo subido, o 0 si no existe."""
    ruta = os.path.join(current_app.config['UPLOAD_FOLDER'], url_relativa)
    try:
        return os.path.getsize(ruta)
    except OSError:
        return 0


def existe(url_relativa: str) -> bool:
    """Verifica si un archivo existe en disco."""
    ruta = os.path.join(current_app.config['UPLOAD_FOLDER'], url_relativa)
    return os.path.isfile(ruta)


def ruta_absoluta(url_relativa: str) -> str:
    """Convierte URL relativa a ruta absoluta."""
    return os.path.join(current_app.config['UPLOAD_FOLDER'], url_relativa)
