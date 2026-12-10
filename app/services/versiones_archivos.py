"""Persistencia y consulta de versiones de archivos de una ficha."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from uuid import uuid4

from flask import current_app
from sqlalchemy import func
from werkzeug.utils import secure_filename

from app import db
from app.models.archivo_ficha import (
    ArchivoFichaVersion,
    TIPO_PLANEACION,
    TIPO_PROGRAMA,
    TIPO_REPORTE_JUICIOS,
)
from app.services.archivos import ArchivoDuplicado, ArchivoService, nombre_original_desde_ruta
from app.services.importacion_ficha import _formatear_fecha_colombia


TIPOS_VERSIONADOS = {TIPO_PLANEACION, TIPO_REPORTE_JUICIOS, TIPO_PROGRAMA}
EXTENSION_POR_TIPO = {TIPO_PROGRAMA: '.pdf'}


def _hash_stream(stream):
    stream.seek(0)
    digest = hashlib.sha256()
    while True:
        bloque = stream.read(1024 * 1024)
        if not bloque:
            break
        digest.update(bloque)
    stream.seek(0)
    return digest.hexdigest()


def crear_version(archivo, ficha_id, instructor_id, tipo, metadata=None, permitir_existente=False,
                  archivos_creados=None):
    """Guarda un archivo en la ruta persistente y crea su registro de versión."""
    if tipo not in TIPOS_VERSIONADOS:
        raise ValueError(f'Tipo de archivo no soportado: {tipo}.')
    predeterminada = EXTENSION_POR_TIPO.get(tipo, '.xlsx')
    nombre_original = secure_filename(archivo.filename or '') or f'{tipo}{predeterminada}'
    extension = Path(nombre_original).suffix.lower() or predeterminada
    ultimo = db.session.query(func.max(ArchivoFichaVersion.version)).filter_by(
        ficha_id=ficha_id, tipo=tipo
    ).scalar() or 0
    numero_version = int(ultimo) + 1
    nombre_disco = f'v{numero_version}_{uuid4().hex}_{nombre_original}'
    carpeta = f'fichas/{ficha_id}/{tipo}'
    hash_sha256 = getattr(archivo, 'hash_sha256_verificado', None) or _hash_stream(archivo.stream)
    existente = ArchivoFichaVersion.query.filter_by(
        ficha_id=ficha_id,
        tipo=tipo,
        hash_sha256=hash_sha256,
    ).order_by(ArchivoFichaVersion.version.desc()).first()
    if existente:
        if permitir_existente:
            archivo.stream.seek(0)
            if not ArchivoService.existe(existente.ruta_archivo):
                ruta = ArchivoService.guardar_crudo(
                    archivo,
                    carpeta=carpeta,
                    nombre_archivo=nombre_disco,
                )
                existente.nombre_archivo = nombre_original
                existente.ruta_archivo = f'{carpeta}/{nombre_disco}'
                existente.tamano_bytes = Path(ruta).stat().st_size
                if archivos_creados is not None:
                    archivos_creados.append(existente.ruta_archivo)
                archivo.stream.seek(0)
            if existente.estado == 'error':
                existente.estado = 'pendiente'
                existente.detalle = None
            if metadata is not None:
                existente.metadata_json = json.dumps(metadata, ensure_ascii=False, default=str)
            db.session.flush()
            return existente
        raise ArchivoDuplicado(
            f'Este archivo ya fue cargado como versión {existente.version}; '
            'no se creó una versión duplicada.'
        )
    ruta = ArchivoService.guardar_crudo(
        archivo,
        carpeta=carpeta,
        nombre_archivo=nombre_disco,
    )
    tamano = Path(ruta).stat().st_size
    metadata_json = json.dumps(metadata or {}, ensure_ascii=False, default=str)
    version = ArchivoFichaVersion(
        ficha_id=ficha_id,
        instructor_id=instructor_id,
        tipo=tipo,
        version=numero_version,
        nombre_archivo=nombre_original,
        ruta_archivo=f'{carpeta}/{nombre_disco}',
        hash_sha256=hash_sha256,
        tamano_bytes=tamano,
        estado='pendiente',
        metadata_json=metadata_json,
    )
    try:
        db.session.add(version)
        db.session.flush()
    except Exception:
        ArchivoService.eliminar(version.ruta_archivo)
        raise
    if archivos_creados is not None:
        archivos_creados.append(version.ruta_archivo)
    archivo.stream.seek(0)
    return version


def actualizar_estado(version, estado, detalle=None, metadata=None):
    version.estado = estado
    version.detalle = detalle
    if metadata is not None:
        version.metadata_json = json.dumps(metadata, ensure_ascii=False, default=str)


from app.services.recuperacion_reportes import (
    asegurar_version_reporte,
    buscar_archivo_reporte_original,
)


def versiones_ficha(ficha_id, tipo=None):
    if tipo is None or tipo == TIPO_REPORTE_JUICIOS:
        asegurar_version_reporte(ficha_id)
    consulta = ArchivoFichaVersion.query.filter_by(ficha_id=ficha_id)
    if tipo:
        consulta = consulta.filter_by(tipo=tipo)
    return consulta.order_by(
        ArchivoFichaVersion.tipo,
        ArchivoFichaVersion.version.desc(),
    ).all()


def ultima_version(ficha_id, tipo, solo_procesadas=False, recuperar_reporte=True):
    """Consulta la versión registrada; permite omitir la recuperación de archivos heredados."""
    if tipo == TIPO_REPORTE_JUICIOS and recuperar_reporte:
        asegurar_version_reporte(ficha_id)
    consulta = ArchivoFichaVersion.query.filter_by(ficha_id=ficha_id, tipo=tipo)
    if solo_procesadas:
        consulta = consulta.filter(ArchivoFichaVersion.estado == 'procesado')
    return consulta.order_by(ArchivoFichaVersion.version.desc()).first()


def ultimas_versiones_por_fichas(ficha_ids, tipos=None, solo_procesadas=True):
    """Retorna un mapa {(ficha_id, tipo): version} en una sola consulta por lote."""
    if not ficha_ids:
        return {}
    consulta = ArchivoFichaVersion.query.filter(ArchivoFichaVersion.ficha_id.in_(ficha_ids))
    if tipos:
        consulta = consulta.filter(ArchivoFichaVersion.tipo.in_(tipos))
    if solo_procesadas:
        consulta = consulta.filter(ArchivoFichaVersion.estado == 'procesado')
    filas = consulta.order_by(
        ArchivoFichaVersion.ficha_id,
        ArchivoFichaVersion.tipo,
        ArchivoFichaVersion.version.desc(),
    ).all()
    resultado = {}
    for version in filas:
        clave = (version.ficha_id, version.tipo)
        if clave not in resultado:
            resultado[clave] = version
    return resultado


def _serializar_ultima_carga(version):
    if not version:
        return None
    inst = version.instructor
    nombre_instructor = (
        (inst.nombre or '').strip()
        if inst else 'Instructor'
    ) or 'Instructor'
    return {
        'fecha': version.creado_en,
        'fecha_texto': _formatear_fecha_colombia(version.creado_en),
        'instructor': nombre_instructor,
        'nombre_archivo': version.nombre_archivo,
        'version': version.version,
    }


def resumen_ultima_carga_juicios(ficha_id):
    """Retorna fecha e instructor de la última carga procesada del reporte de juicios."""
    version = ultima_version(
        ficha_id,
        TIPO_REPORTE_JUICIOS,
        solo_procesadas=True,
        recuperar_reporte=False,
    )
    return _serializar_ultima_carga(version)


def resumenes_ultima_carga_juicios(ficha_ids, versiones_lote=None):
    """Retorna {ficha_id: resumen_ultima_carga} reutilizando versiones ya consultadas si existen."""
    if not ficha_ids:
        return {}
    if versiones_lote is None:
        versiones_lote = ultimas_versiones_por_fichas(
            ficha_ids,
            tipos=[TIPO_REPORTE_JUICIOS],
            solo_procesadas=True,
        )
    return {
        fid: _serializar_ultima_carga(versiones_lote.get((fid, TIPO_REPORTE_JUICIOS)))
        for fid in ficha_ids
        if versiones_lote.get((fid, TIPO_REPORTE_JUICIOS)) is not None
    }


def ruta_version(version):
    raiz = Path(current_app.config['UPLOAD_FOLDER']).resolve()
    ruta = (raiz / version.ruta_archivo).resolve()
    try:
        ruta.relative_to(raiz)
    except ValueError as exc:
        raise FileNotFoundError(version.ruta_archivo) from exc
    if not ruta.is_file():
        raise FileNotFoundError(version.ruta_archivo)
    return raiz, ruta.relative_to(raiz)
