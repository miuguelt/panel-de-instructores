"""Carga masiva multi-ficha de reportes de juicios evaluativos SOFIA Plus (.xls/.xlsx/.zip)."""

from __future__ import annotations

import io
import os
import posixpath
import zipfile
from typing import Any, Iterable
from uuid import uuid4

from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app import db
from app.helpers import utc_now
from app.models.archivo_ficha import TIPO_REPORTE_JUICIOS
from app.models.importacion import ImportacionJob
from app.services.archivos import ArchivoService
from app.services.importacion_ficha import ErrorImportacion, importar_archivo, leer_metadata_archivo
from app.services.importacion_jobs import encolar_importacion
from app.services.versiones_archivos import ArchivoDuplicado, actualizar_estado, crear_version

MAX_ARCHIVOS_LOTE = 50
MAX_BYTES_DESCOMPRIMIDOS = 50 * 1024 * 1024
EXTENSIONES_SOFIA = ('.xls', '.xlsx')


def _es_ruta_zip_segura(nombre: str) -> bool:
    normalizado = (nombre or '').replace('\\', '/')
    if not normalizado or normalizado.startswith('/') or '\x00' in normalizado:
        return False
    if ':' in normalizado.split('/')[0]:
        return False
    partes = normalizado.split('/')
    if '..' in partes:
        return False
    colapsado = posixpath.normpath(normalizado)
    return not (colapsado.startswith('..') or colapsado.startswith('/'))


def extraer_archivos_lote_sofia(archivos_subidos: Iterable[Any]) -> tuple[list[FileStorage], list[dict[str, str]]]:
    """Desempaqueta archivos .xls/.xlsx directos y .zip seguros, aislando inválidos."""
    validos: list[FileStorage] = []
    omitidos: list[dict[str, str]] = []
    bytes_totales = 0

    for item in archivos_subidos or ():
        nombre_orig = (getattr(item, 'filename', '') or '').strip()
        if not nombre_orig:
            continue
        nombre_lower = nombre_orig.lower()

        if nombre_lower.endswith(EXTENSIONES_SOFIA):
            if len(validos) >= MAX_ARCHIVOS_LOTE:
                omitidos.append({'archivo': nombre_orig, 'motivo': f'Se superó el límite de {MAX_ARCHIVOS_LOTE} archivos.'})
                continue
            item.stream.seek(0)
            contenido = item.stream.read()
            bytes_totales += len(contenido)
            if bytes_totales > MAX_BYTES_DESCOMPRIMIDOS:
                omitidos.append({'archivo': nombre_orig, 'motivo': 'Se superó el límite de tamaño del lote (50 MB).'})
                continue
            validos.append(FileStorage(stream=io.BytesIO(contenido), filename=os.path.basename(nombre_orig)))
            continue

        if nombre_lower.endswith('.zip'):
            try:
                item.stream.seek(0)
                with zipfile.ZipFile(io.BytesIO(item.stream.read()), 'r') as zf:
                    for info in zf.infolist():
                        if info.is_dir() or '__MACOSX/' in info.filename:
                            continue
                        if not _es_ruta_zip_segura(info.filename):
                            omitidos.append({'archivo': info.filename, 'motivo': 'Ruta no permitida dentro del ZIP.'})
                            continue
                        if not info.filename.lower().endswith(EXTENSIONES_SOFIA):
                            omitidos.append({'archivo': info.filename, 'motivo': 'Extensión no compatible.'})
                            continue
                        if len(validos) >= MAX_ARCHIVOS_LOTE:
                            omitidos.append({'archivo': info.filename, 'motivo': f'Límite de {MAX_ARCHIVOS_LOTE} archivos alcanzado.'})
                            break
                        bytes_totales += info.file_size
                        if bytes_totales > MAX_BYTES_DESCOMPRIMIDOS:
                            omitidos.append({'archivo': info.filename, 'motivo': 'Tamaño descomprimido excede 50 MB.'})
                            break
                        contenido = zf.read(info)
                        validos.append(FileStorage(
                            stream=io.BytesIO(contenido),
                            filename=os.path.basename(info.filename),
                        ))
            except (zipfile.BadZipFile, OSError):
                omitidos.append({'archivo': nombre_orig, 'motivo': 'Archivo ZIP dañado o ilegible.'})
            continue

        omitidos.append({'archivo': nombre_orig, 'motivo': 'Formato no admitido (use .xls, .xlsx o .zip).'})

    return validos, omitidos


def procesar_lote_sofia(
    archivos_subidos: Iterable[Any],
    instructor_id: int,
    *,
    asincrono: bool = False,
    queue_name: str | None = None,
) -> dict[str, Any]:
    """Procesa o encola cada reporte SOFIA del lote aislando fallos por archivo."""
    validos, omitidos = extraer_archivos_lote_sofia(archivos_subidos)
    resultados: list[dict[str, Any]] = [
        {'archivo': o['archivo'], 'estado': 'omitido', 'codigo_ficha': None, 'ficha_id': None, 'job_id': None, 'mensaje': o['motivo']}
        for o in omitidos
    ]
    exitosos = 0
    errores = 0

    for fs in validos:
        nombre_seguro = secure_filename(fs.filename or 'reporte.xlsx') or 'reporte.xlsx'
        try:
            fs.stream.seek(0)
            if asincrono:
                meta = leer_metadata_archivo(fs)
                codigo = meta.get('codigo_ficha')
                if not codigo or not meta.get('nombre_programa'):
                    raise ErrorImportacion('El archivo no contiene cabecera válida de SOFIA Plus.')
                fs.stream.seek(0)
                ruta = ArchivoService.guardar_crudo(
                    fs, carpeta='importaciones_nuevas', nombre_archivo=f'{uuid4().hex}_{nombre_seguro}',
                )
                job = ImportacionJob(
                    ficha_id=None, instructor_id=instructor_id, tipo_trabajo='nueva_ficha',
                    archivo_path=ruta, nombre_archivo=nombre_seguro, estado='encolado',
                )
                db.session.add(job)
                db.session.commit()
                if queue_name:
                    encolar_importacion(job.id, queue_name)
                resultados.append({
                    'archivo': fs.filename, 'estado': 'encolado', 'codigo_ficha': codigo,
                    'ficha_id': None, 'job_id': job.id, 'mensaje': f'Trabajo #{job.id} encolado.',
                })
                exitosos += 1
            else:
                res = importar_archivo(fs, ficha_actual=None, instructor_id=instructor_id, crear_ficha=True)
                ficha = res['ficha']
                db.session.commit()
                try:
                    fs.stream.seek(0)
                    ver = crear_version(
                        fs, ficha.id, instructor_id, TIPO_REPORTE_JUICIOS,
                        metadata=res.get('metadata'), permitir_existente=True,
                    )
                    actualizar_estado(ver, 'procesado', detalle=f'Carga masiva ({fs.filename}).')
                    db.session.commit()
                except ArchivoDuplicado:
                    db.session.rollback()
                resultados.append({
                    'archivo': fs.filename, 'estado': 'ok', 'codigo_ficha': ficha.codigo,
                    'ficha_id': ficha.id, 'job_id': None,
                    'mensaje': f'Ficha {ficha.codigo} actualizada.',
                })
                exitosos += 1
        except Exception as exc:
            db.session.rollback()
            errores += 1
            resultados.append({
                'archivo': fs.filename, 'estado': 'error', 'codigo_ficha': None,
                'ficha_id': None, 'job_id': None, 'mensaje': str(exc) or type(exc).__name__,
            })

    return {
        'procesado_en': utc_now().isoformat(),
        'total': len(resultados),
        'exitosos': exitosos,
        'errores': errores,
        'omitidos': len(omitidos),
        'resultados': resultados,
    }
