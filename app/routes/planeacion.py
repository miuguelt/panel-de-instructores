"""Vistas de contraste entre planeación pedagógica y juicios evaluativos."""

from __future__ import annotations

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from app import db
from app.models import (
    ArchivoFichaVersion,
    ETIQUETAS_TIPO,
    TIPO_PLANEACION,
    TIPO_PROGRAMA,
    TIPO_REPORTE_JUICIOS,
)
from app.services.archivos import ArchivoService, resolver_archivo_subido
from app.services.carga_documentos import procesar_carga_unificada
from app.services.estado_ficha import fecha_local
from app.services.importacion_jobs import encolar_recalculo_resumen, encolar_recuperacion_fuentes
from app.services.panorama_planeacion import construir_panorama
from app.services.planeacion import parsear_planeacion
from app.services.planeacion_cargas import (
    construir_zip_fuentes,
    procesar_subida_documento_planeacion,
)
from app.services.planeacion_publicacion import obtener_planeacion_vigente
from app.services.recuperacion_fuentes import recuperar_fuentes_ficha
from app.services.recuperacion_planeacion import asegurar_version_planeacion
from app.services.recuperacion_programa import asegurar_version_programa
from app.services.respuestas_planeacion import (
    contexto_panorama,
    ficha_autorizada as _ficha_autorizada,
    mensaje_recuperacion as _mensaje_recuperacion,
    programa_vigente as _programa_vigente,
    respuesta_carga as _respuesta_carga,
)
from app.services.resultados_persistidos import (
    fecha_corte_bogota,
    obtener_contenido_documento,
    obtener_resultado_persistido,
)
from app.services.versiones_archivos import (
    asegurar_version_reporte,
    ultima_version,
    versiones_ficha,
)

planeacion_bp = Blueprint('planeacion', __name__)


@planeacion_bp.route('/fichas/<int:ficha_id>/planeacion')
@login_required
def analisis(ficha_id):
    ficha = _ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))

    version_planeacion = ultima_version(ficha_id, TIPO_PLANEACION, solo_procesadas=True)
    version_reporte = ultima_version(ficha_id, TIPO_REPORTE_JUICIOS, solo_procesadas=True)
    version_programa = ultima_version(ficha_id, TIPO_PROGRAMA, solo_procesadas=True)
    programa = _programa_vigente(version_programa)
    contenido = None
    panorama = None
    error_planeacion = None
    if version_planeacion:
        try:
            contenido = obtener_contenido_documento(
                version_planeacion, parsear_planeacion, parser_version='planeacion-v1',
            )
            fecha_corte = fecha_corte_bogota()
            panorama = obtener_resultado_persistido(
                ficha,
                'panorama',
                fecha_corte,
                [version_planeacion, version_reporte, version_programa],
                lambda: construir_panorama(
                    ficha,
                    contenido,
                    version_planeacion=version_planeacion,
                    version_reporte=version_reporte,
                    programa=programa,
                    hoy=fecha_corte,
                ),
            )
        except (OSError, ValueError, KeyError) as exc:
            error_planeacion = f'No se pudo leer la última planeación: {exc}'
        except Exception:
            current_app.logger.exception(
                'Error inesperado al construir el análisis de la planeación de la ficha %s',
                ficha_id,
            )
            error_planeacion = (
                'No se pudo construir el análisis de la última planeación. '
                'La versión cargada se conserva; revisa el log del servidor o vuelve a cargar el archivo.'
            )

    return render_template(
        'instructor/planeacion.html',
        ficha=ficha,
        **contexto_panorama(panorama),
        fecha_carga_reporte=fecha_local(version_reporte.creado_en) if version_reporte else None,
        programa=programa,
        version_programa=version_programa,
        contenido_planeacion=contenido,
        version_planeacion=version_planeacion,
        version_reporte=version_reporte,
        carga_planeacion=ultima_version(ficha_id, TIPO_PLANEACION),
        carga_reporte=ultima_version(ficha_id, TIPO_REPORTE_JUICIOS),
        carga_programa=ultima_version(ficha_id, TIPO_PROGRAMA),
        planeacion_v05=obtener_planeacion_vigente(ficha_id),
        versiones=versiones_ficha(ficha_id),
        etiquetas_tipo=ETIQUETAS_TIPO,
        error_planeacion=error_planeacion,
        importacion_id=request.args.get('importacion_id', type=int),
    )


@planeacion_bp.route('/fichas/<int:ficha_id>/planeacion/cargar', methods=['POST'])
@login_required
def cargar_planeacion(ficha_id):
    ficha = _ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))
    archivo = request.files.get('archivo_planeacion')
    if not archivo or not archivo.filename.lower().endswith('.xlsx'):
        mensaje = 'Selecciona la planeación pedagógica en formato .xlsx.'
        flash(mensaje, 'error')
        return _respuesta_carga(ficha_id, False, mensaje, status=422)
    ok, categoria, mensaje, status = procesar_subida_documento_planeacion(
        ficha, current_user.id, archivo, TIPO_PLANEACION, encolar_recalculo_fn=encolar_recalculo_resumen,
    )
    flash(mensaje, categoria)
    return _respuesta_carga(ficha_id, ok, mensaje, status=status)


@planeacion_bp.route('/fichas/<int:ficha_id>/planeacion/programa', methods=['POST'])
@login_required
def cargar_programa(ficha_id):
    """Guarda el PDF del diseño curricular oficial que valida la planeación."""
    ficha = _ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))
    archivo = request.files.get('archivo_programa')
    if not archivo or not archivo.filename.lower().endswith('.pdf'):
        mensaje = 'Selecciona el Programa de Formación en formato .pdf.'
        flash(mensaje, 'error')
        return _respuesta_carga(ficha_id, False, mensaje, status=422)
    ok, categoria, mensaje, status = procesar_subida_documento_planeacion(
        ficha, current_user.id, archivo, TIPO_PROGRAMA, encolar_recalculo_fn=encolar_recalculo_resumen,
    )
    flash(mensaje, categoria)
    return _respuesta_carga(ficha_id, ok, mensaje, status=status)


@planeacion_bp.route('/fichas/<int:ficha_id>/planeacion/cargar-todo', methods=['POST'])
@login_required
def cargar_todo(ficha_id):
    """Carga y procesa uno, dos o los tres documentos en una sola acción."""
    ficha = _ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))

    ok, mensaje, status = procesar_carga_unificada(ficha, current_user.id, request.files)
    job_id = g.pop('ultima_importacion_job_id', None)
    flash(mensaje, 'success' if ok else 'error')
    return _respuesta_carga(ficha_id, ok, mensaje, status=status, importacion_id=job_id)


@planeacion_bp.route('/fichas/<int:ficha_id>/planeacion/descargar-todos')
@login_required
def descargar_todos(ficha_id):
    """Descarga en un archivo .zip todas las fuentes vigentes cargadas para la ficha."""
    ficha = _ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))

    buffer, detalle = construir_zip_fuentes(ficha)
    if buffer is None:
        if detalle == 'sin_docs':
            flash('No hay archivos cargados para descargar en esta ficha.', 'warning')
        else:
            flash('No fue posible recuperar los archivos del almacenamiento. Revise las fuentes o vuelva a cargar los originales.', 'error')
        return redirect(url_for('planeacion.analisis', ficha_id=ficha_id))

    return send_file(buffer, mimetype='application/zip', as_attachment=True, download_name=detalle)


@planeacion_bp.route('/fichas/<int:ficha_id>/planeacion/archivos/<int:version_id>/descargar')
@login_required
def descargar_version(ficha_id, version_id):
    ficha = _ficha_autorizada(ficha_id)
    version = db.session.get(ArchivoFichaVersion, version_id)
    if not ficha or not version or version.ficha_id != ficha_id:
        flash('Archivo no encontrado.', 'error')
        return redirect(url_for('planeacion.analisis', ficha_id=ficha_id))

    asegurar = {
        TIPO_REPORTE_JUICIOS: asegurar_version_reporte,
        TIPO_PLANEACION: asegurar_version_planeacion,
        TIPO_PROGRAMA: asegurar_version_programa,
    }.get(version.tipo)
    if asegurar:
        v_act = asegurar(ficha)
        if v_act and v_act.id == version.id:
            version = v_act

    try:
        raiz, relativa, _candidatos = resolver_archivo_subido(version.ruta_archivo)
        nombre = version.nombre_archivo or secure_filename(relativa.name)
        return ArchivoService.enviar(raiz, relativa, nombre_descarga=nombre)
    except FileNotFoundError:
        flash('La versión ya no está disponible en el almacenamiento.', 'error')
        return redirect(url_for('planeacion.analisis', ficha_id=ficha_id))


@planeacion_bp.route('/fichas/<int:ficha_id>/planeacion/recuperar-fuentes', methods=['POST'])
@login_required
def recuperar_fuentes(ficha_id):
    ficha = _ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))

    if current_app.config.get('IMPORTACIONES_ASINCRONAS'):
        job = encolar_recuperacion_fuentes(ficha.id, current_user.id)
        flash(
            'Se inició la recuperación automática de fuentes en segundo plano. '
            'La vista se actualizará al finalizar.',
            'info',
        )
        return redirect(url_for('planeacion.analisis', ficha_id=ficha_id, importacion_id=job.id))

    res = recuperar_fuentes_ficha(ficha, current_user.id)
    msg = _mensaje_recuperacion(res)
    flash(msg, 'success' if res['total_nuevas'] > 0 else 'info')
    for advertencia in res.get('advertencias', []):
        flash(advertencia, 'warning')
    return redirect(url_for('planeacion.analisis', ficha_id=ficha_id))
