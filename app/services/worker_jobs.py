"""Procesamiento de trabajos de importación y recálculo para el worker."""

from __future__ import annotations

import json
import logging
import os

from werkzeug.datastructures import FileStorage

from app import db
from app.helpers import utc_now
from app.models import ArchivoFichaVersion, Ficha, ImportacionJob, TIPO_REPORTE_JUICIOS
from app.services.alertas import actualizar_alertas_ficha, notificar_juicios_importados
from app.services.archivos import ErrorArchivo, resolver_archivo_subido
from app.services.importacion_ficha import (
    ErrorImportacion,
    importar_archivo,
    resumen_importacion_texto,
)
from app.services.permisos import configurar_rol_aprendiz
from app.services.ranking import actualizar_participacion_ficha
from app.services.versiones_archivos import actualizar_estado, crear_version

log = logging.getLogger(__name__)


def resultado_resumido(resultado):
    return {
        clave: resultado.get(clave, 0)
        for clave in (
            'nuevos', 'actualizados', 'juicios_nuevos',
            'juicios_actualizados', 'juicios_repetidos', 'sesiones_creadas',
        )
    } | {
        'errores': len(resultado.get('errores', [])),
        'resumen_modal': resultado.get('resumen_modal'),
    }


def _registrar_error_job(job, mensaje_error):
    job.estado = 'error'
    job.error = mensaje_error
    if job.archivo_version_id:
        version = db.session.get(ArchivoFichaVersion, job.archivo_version_id)
        if version:
            version.estado = 'error'
            version.detalle = mensaje_error
    job.terminado_en = utc_now()
    db.session.commit()


def _limpiar_archivo_temporal(flask_app, job, archivo_path, job_id):
    try:
        from pathlib import Path

        version_persistida = (
            db.session.get(ArchivoFichaVersion, job.archivo_version_id)
            if job and job.archivo_version_id
            else None
        )
        es_original = bool(
            version_persistida
            and Path(archivo_path).resolve()
            == (Path(flask_app.config['UPLOAD_FOLDER']) / version_persistida.ruta_archivo).resolve()
        )
        if archivo_path and os.path.isfile(archivo_path) and not es_original:
            os.remove(archivo_path)
    except Exception:
        log.warning('No se pudo eliminar el archivo temporal del trabajo %s', job_id)


def _manejar_error_job_simple(job, exc, contexto_log):
    db.session.rollback()
    job = db.session.get(ImportacionJob, job.id)
    job.estado = 'error'
    job.error = f'{type(exc).__name__}: {exc}'
    log.exception(contexto_log, job.ficha_id)
    return job


def _ejecutar_job_simple(job, contexto_log, fn):
    job.estado = 'procesando'
    job.iniciado_en = utc_now()
    db.session.commit()
    try:
        job.resultado = json.dumps(fn(), ensure_ascii=False)
        job.estado = 'completado'
    except Exception as exc:
        job = _manejar_error_job_simple(job, exc, contexto_log)
    job.terminado_en = utc_now()
    db.session.commit()
    db.session.remove()


def procesar_resumen(job):
    """Genera snapshots persistentes dentro del worker, no en Gunicorn."""
    from app.services.resultados_persistidos import precargar_resultados_ficha

    _ejecutar_job_simple(
        job,
        'Falló el recálculo de resúmenes de la ficha %s',
        lambda: precargar_resultados_ficha(job.ficha_id),
    )


def procesar_indicadores(job, alertas_fn=None, ranking_fn=None):
    """Recalcula alertas, planes vencidos y ranking (global y por corte activo) fuera del hilo web."""
    def _run():
        from app.models.corte import Corte
        from app.services.alertas_planes import vencer_planes_pendientes

        (alertas_fn or actualizar_alertas_ficha)(job.ficha_id)
        vencer_planes_pendientes(ficha_id=job.ficha_id)
        fn_rank = ranking_fn or actualizar_participacion_ficha
        fn_rank(job.ficha_id)
        if ranking_fn is None:
            cortes_activos = Corte.query.filter_by(
                ficha_id=job.ficha_id, estado=Corte.ESTADO_ACTIVO,
            ).all()
            for corte in cortes_activos:
                actualizar_participacion_ficha(job.ficha_id, corte_id=corte.id)
        return {'ok': True, 'ficha_id': job.ficha_id}

    _ejecutar_job_simple(job, 'Falló el recálculo de indicadores de la ficha %s', _run)


def procesar_recuperacion_fuentes(job):
    """Recupera automáticamente fuentes documentales de una ficha desde el worker."""
    from app.services.recuperacion_fuentes import recuperar_fuentes_ficha

    def _run():
        ficha = db.session.get(Ficha, job.ficha_id)
        if not ficha:
            raise RuntimeError(f'La ficha {job.ficha_id} ya no existe.')
        res = recuperar_fuentes_ficha(ficha, job.instructor_id)
        return {
            'ok': bool(res.get('ok', True)),
            'total_nuevas': res.get('total_nuevas', 0),
            'nuevas': res.get('nuevas', []),
            'advertencias': res.get('advertencias', []),
        }

    _ejecutar_job_simple(job, 'Falló la recuperación de fuentes de la ficha %s', _run)


def _procesar_importacion_excel(flask_app, job, job_id, alertas_fn=None, ranking_fn=None):
    archivo_path = job.archivo_path
    job.estado = 'procesando'
    job.iniciado_en = utc_now()
    db.session.commit()
    try:
        es_nueva_ficha = job.tipo_trabajo == 'nueva_ficha'
        ficha = None if es_nueva_ficha else db.session.get(Ficha, job.ficha_id)
        if not es_nueva_ficha and not ficha:
            raise RuntimeError(f'La ficha {job.ficha_id} ya no existe.')
        resolver_archivo_subido(job.archivo_path)
        with open(job.archivo_path, 'rb') as stream:
            archivo = FileStorage(stream=stream, filename=job.nombre_archivo)
            resultado = importar_archivo(
                archivo, ficha, job.instructor_id, crear_ficha=es_nueva_ficha,
            )
            ficha = resultado['ficha']
            if es_nueva_ficha:
                job.ficha_id = ficha.id
                archivo.stream.seek(0)
                version = crear_version(
                    archivo, ficha.id, job.instructor_id, TIPO_REPORTE_JUICIOS,
                    metadata=resultado.get('metadata'), permitir_existente=True,
                )
                actualizar_estado(version, 'procesado', detalle=resumen_importacion_texto(resultado))
                job.archivo_version_id = version.id
        if job.aprendiz_administrativo_id:
            configurar_rol_aprendiz(ficha.id, job.aprendiz_administrativo_id, True)
        notificar_juicios_importados(resultado, commit=False)
        db.session.commit()

        advertencias = []
        for nombre, actualizar in (
            ('alertas', alertas_fn or actualizar_alertas_ficha),
            ('ranking', ranking_fn or actualizar_participacion_ficha),
        ):
            try:
                actualizar(ficha.id)
            except Exception:
                db.session.rollback()
                advertencias.append(f'Los datos quedaron guardados, pero no se pudo actualizar {nombre}.')
                log.exception('La importación %s quedó guardada, pero falló la actualización de %s.', job_id, nombre)

        job.estado = 'completado'
        resumen = resultado_resumido(resultado)
        if es_nueva_ficha:
            resumen['ficha_id'] = ficha.id
            resumen['redirect'] = f'/instructor/fichas/{ficha.id}/aprendices'
        if advertencias:
            resumen['advertencias'] = advertencias
        job.resultado = json.dumps(resumen, ensure_ascii=False)
        if job.archivo_version_id:
            version = db.session.get(ArchivoFichaVersion, job.archivo_version_id)
            if version:
                version.estado = 'procesado'
                version.detalle = resumen_importacion_texto(resultado)
        job.terminado_en = utc_now()
        db.session.commit()
        log.info('Importación #%s completada: %s', job.id, job.resultado)
        try:
            from app.services.resultados_persistidos import precargar_resultados_ficha

            precargar_resultados_ficha(ficha.id)
        except Exception:
            log.exception('La importación #%s quedó lista, pero falló el resumen previo.', job.id)
    except Exception as exc:
        db.session.rollback()
        job = db.session.get(ImportacionJob, int(job_id))
        if job:
            if isinstance(exc, (ErrorImportacion, ErrorArchivo, ValueError)):
                mensaje_error = str(exc).strip() or 'No fue posible validar el archivo cargado.'
            else:
                mensaje_error = (
                    'No fue posible procesar el archivo en segundo plano. '
                    'Verifica el formato del Excel e inténtalo nuevamente.'
                )
            _registrar_error_job(job, mensaje_error)
        log.exception('Falló la importación #%s', job_id)
    finally:
        _limpiar_archivo_temporal(flask_app, job, archivo_path, job_id)
        db.session.remove()


def procesar_job(flask_app, job_id, alertas_fn=None, ranking_fn=None):
    texto_job = job_id.decode('utf-8', errors='replace') if isinstance(job_id, bytes) else str(job_id)
    if texto_job.startswith('carga:'):
        from app.services.cargas_trabajos import procesar_envio

        with flask_app.app_context():
            procesar_envio(texto_job.removeprefix('carga:'))
        return
    try:
        job_id = int(job_id)
        if job_id <= 0:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        log.warning('Se descartó un identificador de trabajo inválido de la cola.')
        return
    with flask_app.app_context():
        job = db.session.get(ImportacionJob, job_id)
        if not job or job.estado != 'encolado':
            return
        if job.tipo_trabajo == 'resumen_ficha':
            procesar_resumen(job)
            return
        if job.tipo_trabajo == 'indicadores_ficha':
            procesar_indicadores(job, alertas_fn=alertas_fn, ranking_fn=ranking_fn)
            return
        if job.tipo_trabajo == 'recuperar_fuentes':
            procesar_recuperacion_fuentes(job)
            return
        _procesar_importacion_excel(flask_app, job, job_id, alertas_fn=alertas_fn, ranking_fn=ranking_fn)
