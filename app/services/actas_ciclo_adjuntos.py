"""Normalización de compromisos, asistentes y adjuntos gráficos para actas."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from werkzeug.datastructures import FileStorage

from app.services.actas_firmas import (
    FORMATOS_IMAGEN_ACTA,
    MAX_BYTES_FIRMA,
    normalizar_firma,
    normalizar_imagen_anexo,
    validar_nombre_imagen,
)
from app.services.archivos import (
    ArchivoService,
    TiposCarpeta,
    resolver_archivo_subido,
)

EXTENSIONES_IMAGEN_ACTA = set(FORMATOS_IMAGEN_ACTA)


def _leer_contenido(archivo: FileStorage) -> bytes:
    """Lee el archivo subido completo sin exceder el límite de imágenes de actas."""
    stream = archivo.stream
    try:
        stream.seek(0)
    except (AttributeError, OSError):
        pass
    return stream.read(MAX_BYTES_FIRMA + 1)


def _nombre_png(nombre_original: str, respaldo: str) -> str:
    """Nombre de descarga legible con la extensión real del archivo guardado."""
    base = (nombre_original or '').rsplit('.', 1)[0].strip() or respaldo
    return base


def _guardar_firma_acta(archivo: FileStorage, ficha_id: int) -> dict[str, str]:
    """Normaliza la firma (recorte, fondo transparente, lienzo 3:1) y la guarda como PNG."""
    nombre_original = archivo.filename or 'firma.png'
    validar_nombre_imagen(nombre_original)
    contenido = normalizar_firma(_leer_contenido(archivo))
    res = ArchivoService.guardar_bytes(
        contenido=contenido,
        nombre_archivo_original=f"{_nombre_png(nombre_original, 'firma')}.png",
        carpeta=TiposCarpeta.ACTAS,
        subcarpeta=f'ficha_{ficha_id}/firmas',
    )
    return {'ruta': res.url, 'nombre_original': nombre_original}


def _guardar_imagen_acta(archivo: FileStorage, ficha_id: int, subgrupo: str) -> dict[str, str]:
    """Valida un anexo gráfico en cualquier formato admitido y lo guarda en UPLOAD_FOLDER/actas/."""
    nombre_original = archivo.filename or 'anexo.png'
    validar_nombre_imagen(nombre_original)
    contenido, ext = normalizar_imagen_anexo(_leer_contenido(archivo))
    res = ArchivoService.guardar_bytes(
        contenido=contenido,
        nombre_archivo_original=f"{_nombre_png(nombre_original, 'anexo')}.{ext}",
        carpeta=TiposCarpeta.ACTAS,
        subcarpeta=f'ficha_{ficha_id}/{subgrupo}',
    )
    return {'ruta': res.url, 'nombre_original': nombre_original}


def _resolver_firma_fila(
    item: dict[str, Any],
    idx: int,
    existentes: list[dict],
    files_map,
    prefijo_campo: str,
    ficha_id: int,
) -> str:
    """Resuelve la ruta de firma conservando la previa, eliminándola o guardando una nueva."""
    ruta_actual = str(item.get('firma_imagen_ruta') or '').strip()
    if not ruta_actual and idx < len(existentes):
        ruta_actual = str(existentes[idx].get('firma_imagen_ruta') or '').strip()

    if item.get('eliminar_firma'):
        ruta_actual = ''

    archivo = files_map.get(f'{prefijo_campo}_{idx}')
    if archivo and getattr(archivo, 'filename', ''):
        guardado = _guardar_firma_acta(archivo, ficha_id)
        ruta_actual = guardado['ruta']
    return ruta_actual


def _normalizar_compromisos(raw_items: list[dict], existentes: list[dict], files_map, ficha_id: int) -> list[dict]:
    resultado = []
    for idx, item in enumerate(raw_items):
        actividad = str(item.get('actividad') or '').strip()
        fecha = str(item.get('fecha') or '').strip()
        responsable = str(item.get('responsable') or '').strip()
        firma_texto = str(item.get('firma_texto') or '').strip()
        ruta_actual = _resolver_firma_fila(
            item, idx, existentes, files_map, 'compromiso_firma', ficha_id
        )

        if not any((actividad, fecha, responsable, firma_texto, ruta_actual)):
            continue
        resultado.append({
            'actividad': actividad,
            'fecha': fecha,
            'responsable': responsable,
            'firma_texto': firma_texto,
            'firma_imagen_ruta': ruta_actual,
        })
    return resultado


def _normalizar_asistentes(raw_items: list[dict], existentes: list[dict], files_map, ficha_id: int) -> list[dict]:
    resultado = []
    for idx, item in enumerate(raw_items):
        nombre = str(item.get('nombre') or '').strip()
        dependencia = str(item.get('dependencia') or '').strip()
        aprueba = str(item.get('aprueba') or '').strip()
        observacion = str(item.get('observacion') or '').strip()
        firma_texto = str(item.get('firma_texto') or '').strip()
        ruta_actual = _resolver_firma_fila(
            item, idx, existentes, files_map, 'asistente_firma', ficha_id
        )

        if not any((nombre, dependencia, aprueba, observacion, firma_texto, ruta_actual)):
            continue
        resultado.append({
            'nombre': nombre,
            'dependencia': dependencia,
            'aprueba': aprueba,
            'observacion': observacion,
            'firma_texto': firma_texto,
            'firma_imagen_ruta': ruta_actual,
        })
    return resultado


def _parsear_lista_json(raw_value: Any, fallback: list[dict]) -> list[dict]:
    try:
        parsed = json.loads(raw_value or '[]')
    except (ValueError, TypeError):
        return fallback
    return parsed if isinstance(parsed, list) else []


def actualizar_adjuntos_acta(
    datos: dict[str, Any],
    compromisos_previos: list[dict],
    asistentes_previos: list[dict],
    anexos_previos: list[dict],
    form_data: dict[str, Any],
    files_map: Any,
    ficha_id: int,
) -> None:
    """Normaliza compromisos, asistentes y anexos gráficos en el diccionario de datos."""
    comp_raw = _parsear_lista_json(form_data.get('compromisos_json'), compromisos_previos)
    asist_raw = _parsear_lista_json(form_data.get('asistentes_json'), asistentes_previos)
    anexos_exist_raw = _parsear_lista_json(form_data.get('anexos_imagenes_json'), anexos_previos)

    datos['compromisos'] = _normalizar_compromisos(comp_raw, compromisos_previos, files_map, ficha_id)
    datos['asistentes'] = _normalizar_asistentes(asist_raw, asistentes_previos, files_map, ficha_id)

    anexos_imagenes = [
        {
            'titulo': str(a.get('titulo') or '').strip(),
            'ruta': str(a.get('ruta') or '').strip(),
            'nombre_original': str(a.get('nombre_original') or '').strip(),
        }
        for a in anexos_exist_raw
        if str(a.get('ruta') or '').strip() and not a.get('eliminar')
    ]

    if hasattr(files_map, 'getlist'):
        nuevos_anexos = files_map.getlist('nuevos_anexos_imagen')
        titulos_nuevos = form_data.getlist('nuevo_anexo_titulo') if hasattr(form_data, 'getlist') else []
    else:
        nuevos_anexos = []
        titulos_nuevos = []

    for idx, archivo in enumerate(nuevos_anexos):
        if not archivo or not getattr(archivo, 'filename', ''):
            continue
        guardado = _guardar_imagen_acta(archivo, ficha_id, 'anexos')
        titulo = (titulos_nuevos[idx] if idx < len(titulos_nuevos) else '').strip()
        anexos_imagenes.append({
            'titulo': titulo or guardado['nombre_original'],
            'ruta': guardado['ruta'],
            'nombre_original': guardado['nombre_original'],
        })

    datos['anexos_imagenes'] = anexos_imagenes


def resolver_imagen_acta(ruta_relativa: str) -> Path | None:
    """Resuelve de forma segura una imagen de firma o anexo dentro de UPLOAD_FOLDER."""
    if not ruta_relativa:
        return None
    try:
        raiz, relativa, _ = resolver_archivo_subido(ruta_relativa)
        return Path(raiz) / relativa
    except FileNotFoundError:
        return None
