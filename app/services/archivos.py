"""
Servicio centralizado de gestión de archivos.

SSOT para toda operación de subida, validación, descarga y eliminación
de archivos en el sistema. Toda ruta que maneje archivos DEBE usar este
servicio y no implementar su propia lógica de validación o almacenamiento.

Uso:
    from app.services.archivos import ArchivoService, TiposCarpeta

    resultado = ArchivoService.guardar(
        archivo=request.files['campo'],
        carpeta=TiposCarpeta.MATERIALES_FICHA,
        subcarpeta=str(ficha_id),
        prefijo_extra=aprendiz.documento,
    )
"""

from __future__ import annotations

import os
import re
import zipfile
from enum import Enum
from pathlib import Path
from uuid import uuid4

from flask import current_app, send_from_directory
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.services import archivos_almacenamiento as _almacenamiento
from app.services import archivos_envio as _envio
from app.services import archivos_validacion as _validacion
from app.services.archivos_almacenamiento import (
    ResultadoGuardar,
    TiposCarpeta,
    _borrar_silencioso,
)
from app.services.archivos_envio import (
    EXTENSIONES_INLINE,
    _MIME_CANONICO,
    _PREFIJO_TECNICO,
    mimetype_de,
    nombre_original_desde_ruta,
    resolver_archivo_subido,
)
from app.services.archivos_validacion import (
    MIME_POR_EXTENSION,
    _MAGIC,
    _MAX_MAGIC_READ,
    ArchivoDuplicado,
    ErrorArchivo,
    ErrorArchivoVacio,
    ErrorExtension,
    ErrorMimeType,
    ErrorTamano,
    _extension_valida,
    _magic_coincide,
)


class ArchivoService:
    """Servicio único para operaciones con archivos subidos."""

    @staticmethod
    def validar_extension(archivo: FileStorage) -> str:
        """Valida que el archivo tenga una extensión permitida."""
        return _validacion.validar_extension(archivo)

    @staticmethod
    def validar_mime(archivo: FileStorage, extension: str) -> None:
        """Valida que el Content-Type coincida con la extensión declarada."""
        _validacion.validar_mime(archivo, extension)

    @staticmethod
    def validar_magic_bytes(archivo: FileStorage, extension: str) -> None:
        """Valida la firma real del archivo contra la extensión y resetea el stream."""
        _validacion.validar_magic_bytes(archivo, extension)

    @staticmethod
    def validar_no_vacio(archivo: FileStorage) -> None:
        """Verifica que el archivo tenga contenido."""
        _validacion.validar_no_vacio(archivo)

    @staticmethod
    def validar(archivo: FileStorage, check_mime: bool = True, check_magic: bool = True) -> str:
        """Valida un archivo completo contra todos los criterios."""
        return _validacion.validar(archivo, check_mime=check_mime, check_magic=check_magic)

    @staticmethod
    def generar_nombre(archivo: FileStorage, prefijo_extra: str = '') -> str:
        """Genera un nombre único y seguro: [{extra}_]{uuid[:12]}_{nombre_original}."""
        return _almacenamiento.generar_nombre(archivo, prefijo_extra=prefijo_extra)

    @staticmethod
    def guardar(
        archivo: FileStorage,
        carpeta: TiposCarpeta,
        subcarpeta: str = '',
        prefijo_extra: str = '',
        check_mime: bool = True,
        check_magic: bool = True,
    ) -> ResultadoGuardar:
        """Valida, genera nombre único y guarda un archivo en disco de forma atómica."""
        return _almacenamiento.guardar(
            archivo=archivo,
            carpeta=carpeta,
            subcarpeta=subcarpeta,
            prefijo_extra=prefijo_extra,
            check_mime=check_mime,
            check_magic=check_magic,
        )

    @staticmethod
    def guardar_bytes(
        contenido: bytes,
        nombre_archivo_original: str,
        carpeta: TiposCarpeta | str,
        subcarpeta: str = '',
        prefijo_extra: str = '',
    ) -> ResultadoGuardar:
        """Guarda un documento generado en memoria de forma atómica dentro de UPLOAD_FOLDER."""
        return _almacenamiento.guardar_bytes(
            contenido=contenido,
            nombre_archivo_original=nombre_archivo_original,
            carpeta=carpeta,
            subcarpeta=subcarpeta,
            prefijo_extra=prefijo_extra,
        )

    @staticmethod
    def guardar_crudo(
        archivo: FileStorage,
        carpeta: str,
        nombre_archivo: str,
    ) -> str:
        """Guarda un archivo sin la validación de extensión del estándar."""
        return _almacenamiento.guardar_crudo(
            archivo=archivo,
            carpeta=carpeta,
            nombre_archivo=nombre_archivo,
        )

    @staticmethod
    def eliminar(url_relativa: str) -> bool:
        """Elimina un archivo del disco dada su URL relativa."""
        return _almacenamiento.eliminar(url_relativa)

    @staticmethod
    def obtener_tamano(url_relativa: str) -> int:
        """Retorna el tamaño en bytes de un archivo subido, o 0 si no existe."""
        return _envio.obtener_tamano(url_relativa)

    @staticmethod
    def existe(url_relativa: str) -> bool:
        """Verifica si un archivo existe en disco."""
        return _envio.existe(url_relativa)

    @staticmethod
    def ruta_absoluta(url_relativa: str) -> str:
        """Convierte URL relativa a ruta absoluta."""
        return _envio.ruta_absoluta(url_relativa)

    @staticmethod
    def enviar(
        raiz,
        relativa: Path,
        nombre_descarga: str = '',
        inline: bool = False,
    ):
        """Devuelve la respuesta de descarga de un archivo ya resuelto."""
        return _envio.enviar(
            raiz=raiz,
            relativa=relativa,
            nombre_descarga=nombre_descarga,
            inline=inline,
        )


__all__ = [
    'ArchivoDuplicado',
    'ArchivoService',
    'EXTENSIONES_INLINE',
    'ErrorArchivo',
    'ErrorArchivoVacio',
    'ErrorExtension',
    'ErrorMimeType',
    'ErrorTamano',
    'MIME_POR_EXTENSION',
    'ResultadoGuardar',
    'TiposCarpeta',
    '_MAGIC',
    '_MAX_MAGIC_READ',
    '_MIME_CANONICO',
    '_PREFIJO_TECNICO',
    '_borrar_silencioso',
    '_extension_valida',
    '_magic_coincide',
    'mimetype_de',
    'nombre_original_desde_ruta',
    'resolver_archivo_subido',
]
